"""Owner: bring in existing members. `check` changes nothing; `commit` saves every row or none."""
import csv
import io
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import device as dev
from ..auth import require
from ..db import get_db
from ..importer import MAX_ROWS, TEMPLATE_COLUMNS, FileProblem, Row, parse_row, read_file
from ..models import AuditLog, DeviceUser, Member, Membership, Plan, User
from ..services import add_member, audit, now_utc, period_start, today_local

router = APIRouter(prefix="/api/import", tags=["bring in members"])


class ImportRowIn(BaseModel):
    """One typed-in row. Everything is text and checked by the same rules as a file row."""
    name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    machine_user_id: str | None = Field(default=None, max_length=40)
    plan: str | None = Field(default=None, max_length=60)
    paid_till: str | None = Field(default=None, max_length=30)
    joined_on: str | None = Field(default=None, max_length=30)
    sex: str | None = Field(default=None, max_length=20)
    father_or_husband_name: str | None = Field(default=None, max_length=200)
    dob: str | None = Field(default=None, max_length=30)
    height_cm: str | None = Field(default=None, max_length=10)
    weight_kg: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=400)
    preferred_timing: str | None = Field(default=None, max_length=80)
    purpose: str | None = Field(default=None, max_length=300)
    last_amount_paid: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=600)


class ImportIn(BaseModel):
    filename: str | None = Field(default=None, max_length=200)
    content_b64: str | None = None
    rows: list[ImportRowIn] | None = Field(default=None, max_length=MAX_ROWS)
    skip_errors: bool = False  # save the good rows, leave the ones in red out


def _raw_rows(body: ImportIn) -> list[dict]:
    if body.rows is not None:
        return [r.model_dump() for r in body.rows]
    if not body.content_b64:
        raise HTTPException(400, "Choose a file or type the members in.")
    try:
        return read_file(body.filename or "", body.content_b64)
    except FileProblem as e:
        raise HTTPException(400, str(e))


def _check(db: Session, raw_rows: list[dict]) -> tuple[list[Row], bool]:
    plans = list(db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.duration_days)))
    rows = [parse_row(i + 2, raw, plans) for i, raw in enumerate(raw_rows)]  # row 1 is the header
    if not rows:
        raise HTTPException(400, "There are no members in this file.")
    members = list(db.scalars(select(Member).options(selectinload(Member.user))))
    by_pin = {m.device_pin: m for m in members if m.device_pin}
    by_phone_name: dict[tuple[str, str], Member] = {}
    phone_count = Counter(m.user.phone for m in members)
    for m in members:
        by_phone_name.setdefault((m.user.phone, m.user.name.lower()), m)
    machine = {}
    for du in db.scalars(select(DeviceUser)):
        machine.setdefault(du.pin, du)
    machine_read = bool(machine) or any(dev.device_read(db, d) for d in dev.active_devices(db))
    corrected = set(db.scalars(select(AuditLog.entity_id).where(AuditLog.action == "end_date_change")))
    corrected |= set(db.scalars(select(Membership.member_id).where(Membership.source == "adjustment")))
    pins_in_file = Counter(r.machine_user_id for r in rows if r.machine_user_id)
    phones_in_file = Counter(r.phone for r in rows if r.phone)
    seen_people = Counter((r.phone, r.name.lower()) for r in rows if r.phone and r.name)
    today = today_local()
    for r in rows:
        if r.machine_user_id and pins_in_file[r.machine_user_id] > 1:
            r.errors.append(f"Machine ID {r.machine_user_id} is on more than one row")
        if r.phone and r.name and seen_people[(r.phone, r.name.lower())] > 1:
            r.errors.append("This person is on more than one row")
        existing = by_pin.get(r.machine_user_id) if r.machine_user_id else None
        same_person = by_phone_name.get((r.phone, r.name.lower()))
        if existing and same_person and existing.id != same_person.id:
            r.errors.append(f"Machine ID {r.machine_user_id} is already {existing.user.name} ({existing.code})")
        elif existing and existing.user.name.lower() != r.name.lower() and not same_person:
            r.errors.append(f"Machine ID {r.machine_user_id} is already {existing.user.name} ({existing.code})")
        else:
            m = existing or same_person
            if m is not None:
                r.action, r.member_id = "update", m.id
                if r.machine_user_id and m.device_pin and m.device_pin != r.machine_user_id:
                    if m.device_pin in machine:
                        r.errors.append(f"{m.user.name} ({m.code}) already has machine ID {m.device_pin} on the machine")
                    else:
                        r.warnings.append(f"Machine ID changes from {m.device_pin} to {r.machine_user_id}")
                if m.id in corrected:
                    r.keep_dates = True
                    r.warnings.append("Paid till not changed: you already corrected their end date in the app")
        if r.phone and (phones_in_file[r.phone] > 1 or phone_count[r.phone] > (1 if r.action == "update" else 0)):
            r.warnings.append("Shares this phone with another member (family?)")
        if r.paid_till:
            if r.paid_till < today - timedelta(days=183):
                r.warnings.append("Plan ended more than 6 months ago: will show as expired")
            elif r.paid_till > today + timedelta(days=800):
                r.errors.append("Paid till is more than 2 years away. Check the date")
            elif r.paid_till > today + timedelta(days=396):
                r.warnings.append("Paid till is more than a year away. Check the date")
        if r.joined_on and r.paid_till and r.joined_on > r.paid_till:
            r.errors.append("Joined on is after paid till")
        if r.machine_user_id and machine_read:
            du = machine.get(r.machine_user_id)
            if du is None:
                r.warnings.append(f"Machine ID {r.machine_user_id} is not on the machine")
            else:
                r.machine_name = du.name
                if du.name and r.name and du.name.split()[0].lower() != r.name.split()[0].lower():
                    r.warnings.append(f"On the machine, ID {r.machine_user_id} is '{du.name}'")
        elif not r.machine_user_id and machine_read:
            r.warnings.append("No machine ID: if they are on the machine, match them on the Machine page later")
    return rows, machine_read


def _out(rows: list[Row], machine_read: bool) -> dict:
    return {
        "rows": [{"row": r.row, "name": r.name, "phone": r.phone, "machine_user_id": r.machine_user_id or None,
                  "machine_name": r.machine_name, "plan": r.plan_name, "paid_till": r.paid_till,
                  "action": r.action, "member_id": r.member_id, "errors": r.errors, "warnings": r.warnings}
                 for r in rows],
        "totals": {"rows": len(rows), "add": sum(r.action == "add" and not r.errors for r in rows),
                   "update": sum(r.action == "update" and not r.errors for r in rows),
                   "errors": sum(bool(r.errors) for r in rows), "warnings": sum(bool(r.warnings) for r in rows)},
        "machine_read": machine_read,
    }


@router.post("/check")
def check(body: ImportIn, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    rows, machine_read = _check(db, _raw_rows(body))
    return _out(rows, machine_read)


def _set_paid_till(db: Session, m: Member, r: Row) -> None:
    """An imported period: no money, ends on the register's paid-till date. App-made plans are left alone."""
    plan = db.get(Plan, r.plan_id)
    start = period_start(plan, r.paid_till)
    if r.joined_on and r.joined_on > start:
        start = r.joined_on
    imp = [ms for ms in m.memberships if ms.source == "import"]
    app_rows = [ms for ms in m.memberships if ms.source != "import" and ms.status == "active" and ms.end_date]
    if imp:
        ms = max(imp, key=lambda x: x.id)
        ms.plan_id, ms.start_date, ms.end_date = plan.id, start, r.paid_till
        return
    if app_rows and max(x.end_date for x in app_rows) >= r.paid_till:
        return  # the app already knows a later date
    db.add(Membership(member_id=m.id, plan_id=plan.id, start_date=start, end_date=r.paid_till, amount=0,
                      discount=0, status="active", source="import"))


def _snapshot(m: Member) -> dict:
    return {"name": m.user.name, "phone": m.user.phone, "machine_id": m.device_pin,
            "paid_till": max((ms.end_date for ms in m.memberships if ms.status == "active" and ms.end_date), default=None)}


@router.post("/commit")
def commit(body: ImportIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    rows, machine_read = _check(db, _raw_rows(body))
    bad = [r for r in rows if r.errors]
    if bad and not body.skip_errors:
        raise HTTPException(400, jsonable_encoder({"message": "Fix the rows marked in red first. Nothing was saved.",
                                                   **_out(rows, machine_read)}))
    rows = [r for r in rows if not r.errors]
    if not rows:
        raise HTTPException(400, "Every row has a mistake. Nothing was saved.")
    before: dict[int, dict] = {}
    now = now_utc()
    added, updated = [], []
    pins_given = {r.machine_user_id for r in rows if r.machine_user_id}
    # rows that bring their machine ID go first, so IDs given to the others never clash with them
    for r in sorted(rows, key=lambda r: (not r.machine_user_id, r.row)):
        if r.action == "update":
            m = db.get(Member, r.member_id)
            before[m.id] = _snapshot(m)
            m.user.name, m.user.phone = r.name, r.phone
            for k, v in r.extra.items():
                setattr(m, k, v)  # only what the file filled in
            if r.joined_on:
                m.joined_on = r.joined_on
            if r.machine_user_id and m.device_pin != r.machine_user_id:
                # the check allowed this only when the old ID isn't on the machine
                dev.cancel_member_commands(db, m)
                for du in db.scalars(select(DeviceUser).where(DeviceUser.member_id == m.id)):
                    du.member_id = None
                m.device_pin, m.device_enabled = r.machine_user_id, None
            m.imported_at = now
            updated.append(m)
        else:
            u = User(name=r.name, phone=r.phone, password_hash="!", role="member")  # "!" never matches: no login
            db.add(u)
            db.flush()
            plan = db.get(Plan, r.plan_id)
            m = Member(user_id=u.id, joined_on=r.joined_on or period_start(plan, r.paid_till), source="import",
                       imported_at=now, device_pin=r.machine_user_id or None, **r.extra)
            m.user = u
            add_member(db, m)
            added.append(m)
        db.flush()
        db.refresh(m)
        if not r.keep_dates:
            _set_paid_till(db, m, r)
    db.flush()
    linked = 0
    devices = dev.active_devices(db)
    from_file = {r.member_id or 0: r.machine_user_id for r in rows}
    for m in added + updated:
        db.refresh(m)
        if m.device_pin and (m in added and m.device_pin in pins_given or from_file.get(m.id) == m.device_pin):
            # the owner wrote this machine ID down: whoever has it on the machine is this member
            for du in db.scalars(select(DeviceUser).where(DeviceUser.pin == m.device_pin, DeviceUser.member_id.is_(None))):
                dev.link_device_user(db, du, m)
                linked += 1
        dev.sync_member(db, m, devices)
    for m in updated:
        db.refresh(m)
        after = _snapshot(m)
        if after != before[m.id]:
            audit(db, user, "import_update", "member", m.id, before[m.id], after)
    need_finger = sum(1 for m in added + updated if not m.templates)
    summary = {"added": len(added), "updated": len(updated), "linked_to_machine": linked,
               "skipped": len(bad), "need_fingerprint": need_finger}
    audit(db, user, "import", "member", None, None, {**summary, "file": body.filename or "typed in"})
    db.commit()
    return summary


@router.get("/template.csv")
def template(_: User = Depends(require("owner"))):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(TEMPLATE_COLUMNS)
    w.writerow(["Ravi Kumar", "9876543210", "12", "Monthly", "31-12-2026", "01-06-2025", "M", "Suresh Kumar",
                "15-08-1995", "172", "70", "Almasguda", "6-7 am", "Weight loss", "1000", ""])
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="members-template.csv"'})
