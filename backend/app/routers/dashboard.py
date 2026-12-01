from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, current_user, require
from ..config import settings
from ..db import get_db
from ..device import ONLINE_WITHIN
from ..models import Attendance, AuditLog, Device, JoinRequest, Member, Membership, Offer, Payment, Punch, TermsVersion, User
from ..schemas import GymSettingsIn, GymSettingsOut, TermsIn
from ..serializers import member_out
from ..services import (
    audit, current_terms, fingerprint_member_ids, get_gym, local_day_bounds, now_utc, to_local, today_local,
)

router = APIRouter(prefix="/api", tags=["dashboard & settings"])


def _month_start(d: date, back: int = 0) -> date:
    """First day of the month `back` months before d (negative = future)."""
    idx = d.year * 12 + (d.month - 1) - back
    return date(idx // 12, idx % 12 + 1, 1)


def _members(db: Session, gym) -> list:
    """Every member who hasn't left, as MemberOut, in a fixed number of queries."""
    members = db.scalars(
        select(Member).join(Member.user).where(User.is_active.is_(True)).options(
            selectinload(Member.user), selectinload(Member.trainer),
            selectinload(Member.memberships).selectinload(Membership.plan))
    ).unique().all()
    fp = fingerprint_member_ids(db)
    return members, [member_out(m, gym.expiry_alert_days, m.id in fp) for m in members]


def _page(db: Session, gym, members: list, outs: list, offset: int, limit: int, hide_reminded: bool):
    """One page of Renew soon, each row with its WhatsApp reminder ready, plus how many are due a reminder
    today. A fixed number of queries however many members there are."""
    from .. import messaging as msg
    last = msg.last_reminders(db)
    due = _renew_soon(outs)
    if hide_reminded:
        cutoff = today_local() - timedelta(days=msg.HIDE_DAYS)
        # someone due again today always shows, even if reminded 2 days ago
        due = [o for o in due if not (last.get(o.id) and to_local(last[o.id]).date() >= cutoff)
               or (o.end_date and msg.is_due(o.end_date, last.get(o.id), gym))]
    reminders_due = sum(1 for o in outs if o.end_date and msg.is_due(o.end_date, last.get(o.id), gym))
    by_id = {m.id: m for m in members}
    templates, offers = msg.load_templates(db), msg.auto_offers(db)
    items = []
    for o in due[offset:offset + limit]:
        m = by_id[o.id]
        items.append({**o.model_dump(mode="json"),
                      "remind": msg.prepare(db, gym, m, msg.reminder_kind(m, gym.expiry_alert_days),
                                            templates=templates, offers=offers, last_reminded=last.get(o.id)),
                      "last_reminded_at": last[o.id].isoformat() if o.id in last else None,
                      "due_today": msg.is_due(o.end_date, last.get(o.id), gym)})
    return items, len(due), reminders_due


def _renew_soon(outs: list) -> list:
    """Ending within the alert days, or ended in the last 30. Closest to the end date first, on either side;
    on a tie the one still active comes first."""
    due = [o for o in outs if o.status == "expiring" or (o.status == "expired" and o.days_left >= -30)]
    return sorted(due, key=lambda o: (abs(o.days_left), o.status == "expired", o.name.lower(), o.id))


@router.get("/dashboard")
def dashboard(hide_reminded: bool = Query(False), user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    gym = get_gym(db)
    t = today_local()
    members, outs = _members(db, gym)
    counts = {k: 0 for k in ("active", "expiring", "expired", "new")}
    for o in outs:
        counts[o.status] += 1
    counts["expired_30d"] = sum(1 for o in outs if o.status == "expired" and o.days_left >= -30)
    page, total, reminders_due = _page(db, gym, members, outs, 0, 20, hide_reminded)
    checkins_today = db.scalar(select(func.count()).select_from(Attendance).where(Attendance.day == t)) or 0
    pending_payments = db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "pending")) or 0

    data = {
        "gym_name": gym.gym_name,
        "alert_days": gym.expiry_alert_days,
        "total_members": len(outs),
        "counts": counts,
        "checkins_today": checkins_today,
        "pending_payments": pending_payments,
        "renew_soon": page,
        "renew_soon_total": total,
        "reminders_due": reminders_due,
        "new_this_month": sum(1 for m in members if m.joined_on >= _month_start(t) and m.source != "import"),
        # filled the QR form, waiting for the owner; oldest first so nobody waits at the desk
        "waiting_approval": [
            {"id": jr.id, "name": jr.name, "phone": jr.phone, "submitted_at": jr.submitted_at.isoformat(),
             "preferred_plan": jr.preferred_plan.name if jr.preferred_plan else None}
            for jr in db.scalars(select(JoinRequest).options(selectinload(JoinRequest.preferred_plan))
                                 .where(JoinRequest.status == "submitted")
                                 .order_by(JoinRequest.submitted_at).limit(20))],
    }

    if user.role == "owner":  # money numbers for the owner only
        # one query; months and days are the gym's, not UTC (Rule 5). Undone payments aren't "verified".
        first = _month_start(t, 5)
        rows = db.execute(select(Payment.verified_at, Payment.amount).where(
            Payment.status == "verified", Payment.verified_at >= local_day_bounds(first)[0])).all()
        by_month: dict[tuple[int, int], int] = {}
        today_rev = 0
        for at, amount in rows:
            loc = to_local(at)
            by_month[(loc.year, loc.month)] = by_month.get((loc.year, loc.month), 0) + amount
            if loc.date() == t:
                today_rev += amount
        revenue = []
        for back in range(5, -1, -1):
            s = _month_start(t, back)
            revenue.append({"month": s.strftime("%b %Y"), "amount": by_month.get((s.year, s.month), 0)})
        data["revenue_by_month"] = revenue
        data["revenue_this_month"] = revenue[-1]["amount"]
        data["revenue_today"] = today_rev

    # fingerprint punches today from people whose plan has ended: one query, newest first, one row each
    blocked = db.execute(
        select(Punch.member_id, Punch.punched_at, Member.code, User.name, User.phone)
        .join(Member, Member.id == Punch.member_id).join(User, User.id == Member.user_id)
        .where(Punch.result.in_(("expired", "disabled")), Punch.punched_at >= local_day_bounds(t)[0])
        .order_by(Punch.punched_at.desc())
    ).all()
    seen, blocked_out = set(), []
    for mid, at, code, name, phone in blocked:
        if mid not in seen:
            seen.add(mid)
            blocked_out.append({"member_id": mid, "name": name, "code": code, "phone": phone, "at": at.isoformat()})
    data["blocked_punches_today"] = blocked_out

    # the machine: never connected is not "offline"; offline only after ONLINE_WITHIN without a word
    last_seen = db.scalar(select(func.max(Device.last_seen)).where(Device.is_active.is_(True)))
    has_device = db.scalar(select(Device.id).where(Device.is_active.is_(True)).limit(1)) is not None
    data["machine"] = {"sync_mode": gym.device_sync_mode, "has_device": has_device,
                       "last_seen": last_seen.isoformat() if last_seen else None,
                       "offline": bool(has_device and last_seen and now_utc() - last_seen > ONLINE_WITHIN)}
    data["running_offers"] = [
        {"id": o.id, "name": o.name, "ends_on": o.ends_on.isoformat(), "code": o.code}
        for o in db.scalars(select(Offer).where(Offer.is_active.is_(True), Offer.starts_on <= t, Offer.ends_on >= t))
    ]

    # attendance last 14 days
    since = t - timedelta(days=13)
    rows = db.execute(
        select(Attendance.day, func.count()).where(Attendance.day >= since).group_by(Attendance.day)
    ).all()
    by_day = {d: c for d, c in rows}
    data["attendance_14d"] = [
        {"day": (since + timedelta(days=i)).isoformat(), "count": by_day.get(since + timedelta(days=i), 0)}
        for i in range(14)
    ]
    return data


@router.get("/dashboard/renew-soon")
def renew_soon(offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50), hide_reminded: bool = Query(False),
               _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """More of Today's "Renew soon" list, in the same order."""
    gym = get_gym(db)
    members, outs = _members(db, gym)
    items, total, _due = _page(db, gym, members, outs, offset, limit, hide_reminded)
    return {"items": items, "total": total}


# ---- change history (owner) ----

HIDDEN_KEYS = {"health_note"}  # private to the member's file, never shown in a list of changes


def _clean(d):
    if not isinstance(d, dict):
        return d
    return {k: v for k, v in d.items() if k not in HIDDEN_KEYS}


@router.get("/audit")
def change_history(before_id: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100),
                   _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """Every change to money, dates, members and the machine. Newest first; page with before_id."""
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit + 1)
    if before_id:
        q = q.where(AuditLog.id < before_id)
    rows = db.scalars(q).all()
    more, rows = len(rows) > limit, rows[:limit]
    users = {u.id: u.name for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))}
    # which member each row is about, in two batch lookups
    pay_ids = {r.entity_id for r in rows if r.entity == "payment" and r.entity_id}
    pay_member = dict(db.execute(select(Payment.id, Payment.member_id).where(Payment.id.in_(pay_ids))).all()) if pay_ids else {}

    def member_id(r):
        if r.entity == "member":
            return r.entity_id
        if r.entity == "payment":
            return pay_member.get(r.entity_id)
        if r.entity == "join_request" and isinstance(r.after, dict):
            return r.after.get("member_id")
        return None

    mids = {x for x in map(member_id, rows) if x}
    mems = {m.id: {"id": m.id, "code": m.code, "name": n} for m, n in db.execute(
        select(Member, User.name).join(User, User.id == Member.user_id).where(Member.id.in_(mids))).all()} if mids else {}
    return {"more": more, "items": [
        {"id": r.id, "at": r.at.isoformat(), "who": users.get(r.user_id, "System"), "action": r.action,
         "entity": r.entity, "entity_id": r.entity_id, "member": mems.get(member_id(r)), "reason": r.reason,
         "before": _clean(r.before), "after": _clean(r.after)} for r in rows]}


@router.get("/settings", response_model=GymSettingsOut)
def read_settings(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return get_gym(db)


@router.put("/settings", response_model=GymSettingsOut)
def write_settings(body: GymSettingsIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    gym = get_gym(db)
    new = body.model_dump()
    before = {k: getattr(gym, k) for k in new}
    for k, v in new.items():
        setattr(gym, k, v)
    changed = {k for k in new if before[k] != new[k]}
    if changed:
        audit(db, user, "settings_change", "gym_settings", gym.id,
              {k: before[k] for k in changed}, {k: new[k] for k in changed})
    db.commit()
    return gym


@router.get("/settings/terms")
def read_terms(_: User = Depends(current_user), db: Session = Depends(get_db)):
    t = current_terms(db)
    return {"version": t.id, "text": t.text}


@router.put("/settings/terms")
def write_terms(body: TermsIn, user: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """A change is a new version; members who already agreed keep the version they agreed to."""
    old = current_terms(db)
    text = "\n".join(line.rstrip() for line in body.text.strip().splitlines())
    if text != old.text:
        new = TermsVersion(text=text, created_by=user.id)
        db.add(new)
        db.flush()
        audit(db, user, "terms_change", "terms_versions", new.id, {"version": old.id, "text": old.text},
              {"version": new.id, "text": text})
        db.commit()
        old = new
    return {"version": old.id, "text": old.text}


@router.get("/public/gym")
def public_gym(db: Session = Depends(get_db)):
    gym = get_gym(db)
    return {"gym_name": gym.gym_name, "phone": gym.phone, "address": gym.address, "timings": gym.timings,
            "member_app": settings.member_app_enabled}
