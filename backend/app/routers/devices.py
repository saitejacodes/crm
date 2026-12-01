import hmac
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import device as dev
from ..auth import STAFF, require
from ..config import settings
from ..db import get_db
from ..models import Device, DeviceCommand, DeviceUser, Member, Membership, Punch, User
from ..schemas import DeviceIn, DeviceOut, DeviceUserOut
from ..services import audit, local_day_bounds, require_found, today_local

# ---------- what the fingerprint machine talks to (no login; identified by serial) ----------
iclock = APIRouter(prefix="/iclock", tags=["fingerprint machine"])
# Machines send their serial as ?SN=. Anything else is not a machine; refuse it before touching the database.
Serial = Query(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


MAX_BODY = 10 * 1024 * 1024  # a full fingerprint read of a few thousand people is well under this


def _text(s: str) -> PlainTextResponse:
    return PlainTextResponse(s)


async def _body(request: Request) -> str:
    """Machines send UTF-8, or GBK on older Chinese firmware. Read both; only mangle as a last resort."""
    length = request.headers.get("content-length") or "0"
    if not length.isdigit() or int(length) > MAX_BODY:
        raise HTTPException(413, "Too large")
    chunks, size = [], 0
    async for chunk in request.stream():  # stop early, even when no length was sent
        size += len(chunk)
        if size > MAX_BODY:
            raise HTTPException(413, "Too large")
        chunks.append(chunk)
    return dev.decode_body(b"".join(chunks))


def _log(db: Session, d: Device, request: Request, body: str, reply: str) -> str:
    dev.debug_log(db, d, request.method, request.url.path, request.url.query, body, reply)
    return reply


@iclock.get("/cdata")
def handshake(request: Request, SN: str = Serial, db: Session = Depends(get_db)):
    d = dev.get_device(db, SN)
    dev.first_read_if_needed(db, d)
    reply = _log(db, d, request, "", dev.handshake_text(d))
    db.commit()
    return _text(reply)


@iclock.post("/cdata")
async def upload(request: Request, SN: str = Serial, table: str = "", Stamp: str | None = None,
                 OpStamp: str | None = None, db: Session = Depends(get_db)):
    body = await _body(request)
    d = dev.get_device(db, SN)
    if not d.is_active:  # not approved by the owner yet: accept and drop
        _log(db, d, request, body, "OK")
        db.commit()
        return _text("OK")
    n = 0
    if table == "ATTLOG":
        n = dev.handle_attlog(db, d, body)
        if Stamp:
            d.attlog_stamp = Stamp[:20]
    elif table == "OPERLOG":
        n = dev.handle_operlog(db, d, body)
        if OpStamp or Stamp:
            d.operlog_stamp = (OpStamp or Stamp)[:20]
    elif table in dev.TABLE_KIND:  # answer to DATA QUERY USERINFO / FINGERTMP
        n = dev.handle_users_upload(db, d, body, table)
    reply = _log(db, d, request, body, f"OK: {n}")
    db.commit()
    return _text(reply)


@iclock.get("/getrequest")
def getrequest(request: Request, SN: str = Serial, db: Session = Depends(get_db)):
    d = dev.get_device(db, SN)
    out = _log(db, d, request, "", dev.next_commands(db, d) if d.is_active else "OK")
    db.commit()
    return _text(out)


@iclock.post("/devicecmd")
async def devicecmd(request: Request, SN: str = Serial, db: Session = Depends(get_db)):
    body = await _body(request)
    d = dev.get_device(db, SN)
    dev.handle_cmd_results(db, d, body)
    _log(db, d, request, body, "OK")
    db.commit()
    return _text("OK")


# ---------- the hourly check, called by an outside timer (GitHub Actions; Vercel's free plan runs crons daily) ----------
cron = APIRouter(prefix="/api/cron", tags=["fingerprint machine"])


@cron.post("/sweep")
def cron_sweep(request: Request, db: Session = Depends(get_db)):
    """The same check the machine's own polls run every hour (sync mode and Rule 3 apply as always)."""
    if not settings.cron_secret:
        raise HTTPException(404, "Not Found")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {settings.cron_secret}".encode()):
        raise HTTPException(401, "Wrong secret")
    r = dev.sweep(db)
    db.commit()
    return {"ok": True, "result": r}


# ---------- owner screens ----------
router = APIRouter(prefix="/api/devices", tags=["fingerprint machine"])


@router.get("", response_model=list[DeviceOut])
def list_devices(_: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    return [dev.device_summary(db, d) for d in db.scalars(select(Device).order_by(Device.id))]


@router.get("/setup")
def machine_setup(_: User = Depends(require("owner"))):
    """What to type into the machine's Cloud Server menu. Set by PUBLIC_MACHINE_HOST (see docs/DEPLOY.md):
    the machine may need a different address from the website (plain HTTP on port 80)."""
    return {"host": settings.public_machine_host or None, "port": settings.public_machine_port,
            "https": settings.public_machine_https, "ready": bool(settings.public_machine_host),
            "production": settings.is_production}


@router.post("", response_model=DeviceOut, status_code=201)
def add_device(body: DeviceIn, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    serial = body.serial.strip()
    d = db.scalar(select(Device).where(Device.serial == serial))
    if d and d.is_active:
        raise HTTPException(409, "This machine is already added")
    if d is None:
        d = Device(serial=serial)
        db.add(d)
    d.name, d.is_active = body.name.strip() or "Entrance", True
    db.flush()
    dev.push_all_members(db, d)
    db.commit()
    return dev.device_summary(db, d)


@router.delete("/{device_id}")
def remove_device(device_id: int, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    d = require_found(db.get(Device, device_id), "Machine")
    d.is_active = False
    db.commit()
    return {"ok": True}


@router.post("/sync")
def sync_now(_: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Check every member's plan now and queue add/remove commands."""
    r = dev.sweep(db)
    db.commit()
    return r


# ---------- changes the machine refused, Retry, and testing one member ----------

def _cmd_out(db: Session, c: DeviceCommand) -> dict:
    m = db.get(Member, c.member_id) if c.member_id else None
    d = db.get(Device, c.device_id)
    return {"id": c.id, "machine": d.name if d else "", "what": dev.command_what(c.command), "status": c.status,
            "attempts": c.attempts or 0, "meaning": dev.result_text(c.return_code) if c.status == "failed" else "",
            "at": c.sent_at or c.created_at,
            "member": {"id": m.id, "code": m.code, "name": m.user.name} if m else None}


@router.get("/commands")
def machine_commands(status: str = Query("failed", pattern="^failed$"), ids: str = Query("", max_length=400),
                     _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Changes the machine refused (after its tries), or, with ids=, how a few commands are going."""
    if ids.strip():
        wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()][:50]
        rows = db.scalars(select(DeviceCommand).where(DeviceCommand.id.in_(wanted)).order_by(DeviceCommand.id))
    else:
        found = db.scalars(select(DeviceCommand).where(
            DeviceCommand.status == status,
            or_(DeviceCommand.return_code.is_(None), DeviceCommand.return_code.not_in(dev.APP_CANCELLED)))
            .order_by(DeviceCommand.id.desc()).limit(300))
        rows, shown = [], set()
        for c in found:  # newest first: one line per change, and only changes still worth sending
            key = (c.device_id, c.member_id, dev.command_what(c.command))
            if key in shown or not dev.still_wanted(db, c)[0] or _settled_later(db, c):
                continue
            shown.add(key)
            rows.append(c)
            if len(rows) == 50:
                break
    return [_cmd_out(db, c) for c in rows]


def _settled_later(db: Session, c: DeviceCommand) -> bool:
    """The same change went through later (the hourly check tried again), so this old failure is history."""
    return db.scalar(select(DeviceCommand.id).where(
        DeviceCommand.device_id == c.device_id, DeviceCommand.member_id == c.member_id,
        DeviceCommand.command == c.command, DeviceCommand.id > c.id,
        DeviceCommand.status.in_(("pending", "sent", "done"))).limit(1)) is not None


@router.post("/commands/{command_id}/retry")
def retry_command(command_id: int, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    c = require_found(db.get(DeviceCommand, command_id), "Machine change")
    if c.status != "failed":
        raise HTTPException(409, "This change isn't stuck.")
    ok, why = dev.still_wanted(db, c)
    if not ok:
        raise HTTPException(409, f"Not needed any more: {why}.")
    before = {"status": c.status, "return_code": c.return_code, "attempts": c.attempts}
    c.status, c.return_code, c.attempts, c.sent_at = "pending", None, 0, None
    audit(db, user, "machine_command_retry", "device_command", c.id, before, {"status": "pending"})
    db.commit()
    return _cmd_out(db, c)


class TestMemberIn(BaseModel):
    member_id: int


@router.post("/test-member")
def test_member(body: TestMemberIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Send one paid-up member (and their saved fingerprints) to the machine again, to see it work.
    It only ever adds; it never removes anyone and never changes the sync mode."""
    if dev.sync_mode(db) == "off":
        raise HTTPException(400, "Machine sync is off. Switch to 'Add paid members' in the Go-live checklist first.")
    m = require_found(db.get(Member, body.member_id), "Member")
    name = m.user.name
    if not dev.should_have_access(m):
        raise HTTPException(400, f"{name}'s plan isn't paid. Test with a member who has paid.")
    if not m.device_pin:
        raise HTTPException(400, f"{name} has no machine ID.")
    devices = dev.active_devices(db)
    if not devices:
        raise HTTPException(400, "Add the machine first.")
    devices = dev.writable_devices(db, m, devices)
    if not devices:
        raise HTTPException(400, f"Machine ID {m.device_pin} is used by someone else on the machine, "
                                 "or the users haven't been read from the machine yet.")
    cmds = [DeviceCommand(device_id=d.id, member_id=m.id, command=text)
            for d in devices for text in dev.enable_commands(m, dev.machine_privilege(db, m))]
    db.add_all(cmds)
    m.device_enabled = True
    audit(db, user, "machine_test_member", "member", m.id, None, {"machines": len(devices)})
    db.commit()
    return {"command_ids": [c.id for c in cmds], "fingerprints": len(m.templates)}


@router.get("/punches")
def recent_punches(limit: int = 50, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    rows = db.scalars(select(Punch).order_by(Punch.punched_at.desc()).limit(max(1, min(limit, 500))))
    out = []
    for p in rows:
        m = db.get(Member, p.member_id) if p.member_id else None
        out.append({"id": p.id, "pin": p.pin, "member_id": p.member_id, "member_name": m.user.name if m else None,
                    "member_code": m.code if m else None, "punched_at": p.punched_at, "result": p.result})
    return out


@router.get("/attention")
def needs_attention(_: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """Members whose plan ended but who can't be removed yet (no fingerprint backup),
    and paid members who have never given a fingerprint."""
    members = db.scalars(select(Member).options(
        selectinload(Member.user), selectinload(Member.templates),
        selectinload(Member.memberships).selectinload(Membership.plan))).all()
    stuck, not_enrolled = [], []
    for m in members:
        has_access = dev.should_have_access(m)
        if not has_access and m.device_enabled and not m.templates:
            stuck.append({"id": m.id, "code": m.code, "name": m.user.name, "pin": dev.pin_of(m)})
        if has_access and not m.templates:
            not_enrolled.append({"id": m.id, "code": m.code, "name": m.user.name, "pin": dev.pin_of(m)})
    return {"cannot_block": stuck, "not_enrolled": not_enrolled}


# ---------- sync mode: what the app may do to the machine ----------

class SyncModeIn(BaseModel):
    mode: str = Field(pattern="^(off|add_only|full)$")
    confirm: str | None = Field(default=None, max_length=20)
    reason: str | None = Field(default=None, max_length=200)


def _removal_preview(db: Session) -> tuple[list[dict], int]:
    members = db.scalars(select(Member).options(
        selectinload(Member.user), selectinload(Member.templates),
        selectinload(Member.memberships).selectinload(Membership.plan))).all()
    would, no_backup = [], 0
    for m in members:
        if not dev.would_remove(m):
            continue
        if not m.templates:
            no_backup += 1
            continue
        ends = [ms.end_date for ms in m.memberships if ms.end_date]
        why = "account switched off" if not m.user.is_active else "plan ended"
        would.append({"member_id": m.id, "code": m.code, "name": m.user.name, "pin": m.device_pin,
                      "end_date": max(ends) if ends else None, "why": why})
    return would, no_backup


def _users_read(db: Session) -> bool:
    """Every approved machine has been read (and there is at least one)."""
    devices = dev.active_devices(db)
    return bool(devices) and all(dev.device_read(db, d) for d in devices)


@router.get("/sync-mode")
def get_sync_mode(_: User = Depends(require("owner")), db: Session = Depends(get_db)):
    would, no_backup = _removal_preview(db)
    return {"mode": dev.sync_mode(db), "users_read": _users_read(db),
            "would_remove_today": would, "cannot_remove_no_backup": no_backup}


@router.put("/sync-mode")
def set_sync_mode(body: SyncModeIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    gym = dev.get_gym(db)
    before = gym.device_sync_mode
    if body.mode != "off" and not _users_read(db):
        raise HTTPException(400, "Read the users from the machine first.")
    if body.mode == "full" and (body.confirm or "").strip().upper() != "FULL":
        raise HTTPException(400, "Type FULL to confirm.")
    gym.device_sync_mode = body.mode
    audit(db, user, "sync_mode_change", "gym_settings", gym.id, {"mode": before}, {"mode": body.mode}, body.reason)
    db.flush()
    r = dev.sweep(db) if body.mode != "off" else {}
    db.commit()
    return {"mode": body.mode, "sweep": r}


# ---------- people on the machine ----------

@router.post("/{device_id}/read-users")
def read_users(device_id: int, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    d = require_found(db.get(Device, device_id), "Machine")
    if not d.is_active:
        raise HTTPException(400, "Add the machine first.")
    n = dev.queue_read_users(db, d)
    db.commit()
    return {"queued": n}


def _du_out(db: Session, du: DeviceUser) -> dict:
    m = db.get(Member, du.member_id) if du.member_id else None
    return {"id": du.id, "device_id": du.device_id, "pin": du.pin, "name": du.name, "privilege": du.privilege,
            "has_fingerprint": du.has_fingerprint, "template_count": du.template_count,
            "last_seen_at": du.last_seen_at, "ignored": du.ignored,
            "member": {"id": m.id, "code": m.code, "name": m.user.name} if m else None}


@router.get("/users", response_model=list[DeviceUserOut])
def machine_users(show: str = Query("all", pattern="^(all|linked|unlinked)$"), q: str = Query("", max_length=60),
                  _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    stmt = select(DeviceUser)
    if show == "linked":
        stmt = stmt.where(DeviceUser.member_id.is_not(None))
    elif show == "unlinked":
        stmt = stmt.where(DeviceUser.member_id.is_(None))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(DeviceUser.pin.like(like), DeviceUser.name.ilike(like)))
    rows = db.scalars(stmt.order_by(DeviceUser.device_id, DeviceUser.pin)).all()
    rows = sorted(rows, key=lambda u: (int(u.pin) if u.pin.isdigit() else 10**9, u.pin))
    return [_du_out(db, u) for u in rows]


class LinkIn(BaseModel):
    member_id: int


class IgnoreIn(BaseModel):
    ignored: bool


@router.post("/users/{du_id}/link", response_model=DeviceUserOut)
def link_user(du_id: int, body: LinkIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    du = require_found(db.get(DeviceUser, du_id), "Machine user")
    m = require_found(db.get(Member, body.member_id), "Member")
    before = {"member_id": du.member_id, "member_pin": m.device_pin}
    dev.link_device_user(db, du, m)
    audit(db, user, "machine_user_link", "device_user", du.id, before, {"member_id": m.id, "pin": du.pin})
    db.commit()
    return _du_out(db, du)


@router.post("/users/{du_id}/unlink", response_model=DeviceUserOut)
def unlink_user(du_id: int, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    du = require_found(db.get(DeviceUser, du_id), "Machine user")
    before = {"member_id": du.member_id, "pin": du.pin}
    m = dev.unlink_device_user(db, du)
    audit(db, user, "machine_user_unlink", "device_user", du.id, before,
          {"member_id": None, "member_new_pin": m.device_pin if m else None})
    if m is not None:
        dev.sync_member(db, m)
    db.commit()
    return _du_out(db, du)


@router.post("/users/{du_id}/ignore", response_model=DeviceUserOut)
def ignore_user(du_id: int, body: IgnoreIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    du = require_found(db.get(DeviceUser, du_id), "Machine user")
    audit(db, user, "machine_user_ignore", "device_user", du.id, {"ignored": du.ignored}, {"ignored": body.ignored})
    du.ignored = body.ignored
    db.commit()
    return _du_out(db, du)


# ---------- going live: is the app's list the same as the machine's? ----------

def _all_members(db: Session) -> list[Member]:
    return list(db.scalars(select(Member).options(
        selectinload(Member.user), selectinload(Member.templates),
        selectinload(Member.memberships).selectinload(Membership.plan))))


@router.get("/go-live")
def go_live(_: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """The checklist before letting the app add (and later remove) people on the machine."""
    devices = list(db.scalars(select(Device).where(Device.is_active.is_(True))))
    users = list(db.scalars(select(DeviceUser)))
    on_machine = {u.pin for u in users}
    members = _all_members(db)
    paid = [m for m in members if dev.should_have_access(m)]
    would, no_backup = _removal_preview(db)
    return {
        "mode": dev.sync_mode(db),
        "machine_added": bool(devices),
        "machine_online": any(dev.device_summary(db, d)["online"] for d in devices),
        "users_read": bool(users),
        "users_on_machine": len(users),
        "unlinked_on_machine": sum(u.member_id is None and not u.ignored for u in users),
        "members": len(members),
        "imported": sum(m.source == "import" for m in members),
        "paid_now": len(paid),
        "paid_not_on_machine": [{"id": m.id, "code": m.code, "name": m.user.name, "pin": m.device_pin}
                                for m in paid if m.device_pin not in on_machine][:200],
        "would_add": sum(1 for m in paid if m.device_pin and m.device_pin not in on_machine),
        "would_remove_today": would,
        "cannot_remove_no_backup": no_backup,
        "id_clashes": dev.pin_clashes(db),
    }


@router.get("/mismatch")
def mismatch(day: date | None = None, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """For one day: who punched without being known to the app, and who got in on an ended plan."""
    day = day or today_local()
    start, end = local_day_bounds(day)
    punches = list(db.scalars(select(Punch).where(Punch.punched_at >= start, Punch.punched_at < end)
                              .order_by(Punch.punched_at)))
    names = {u.pin: u.name for u in db.scalars(select(DeviceUser))}
    unknown: dict[str, dict] = {}
    expired: dict[int, dict] = {}
    for p in punches:
        if p.member_id is None:
            u = unknown.setdefault(p.pin, {"pin": p.pin, "machine_name": names.get(p.pin), "punches": 0,
                                           "first": p.punched_at, "last": p.punched_at})
            u["punches"] += 1
            u["last"] = p.punched_at
        elif p.result in ("expired", "disabled"):
            m = db.get(Member, p.member_id)
            e = expired.setdefault(m.id, {"member_id": m.id, "code": m.code, "name": m.user.name, "pin": p.pin,
                                          "why": "account switched off" if p.result == "disabled" else "plan ended",
                                          "punches": 0, "last": p.punched_at})
            e["punches"] += 1
            e["last"] = p.punched_at
    return {"day": day, "punches": len(punches), "unknown_on_machine": list(unknown.values()),
            "got_in_without_plan": list(expired.values())}
