from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, current_user, require
from ..config import settings
from ..db import get_db
from ..models import Attendance, Device, JoinRequest, Member, Membership, Offer, Payment, Punch, TermsVersion, User
from ..schemas import GymSettingsIn, GymSettingsOut, TermsIn
from ..serializers import member_out
from ..services import audit, current_terms, get_gym, local_day_bounds, today_local

router = APIRouter(prefix="/api", tags=["dashboard & settings"])


def _month_start(d: date, back: int = 0) -> date:
    """First day of the month `back` months before d (negative = future)."""
    idx = d.year * 12 + (d.month - 1) - back
    return date(idx // 12, idx % 12 + 1, 1)


@router.get("/dashboard")
def dashboard(user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    gym = get_gym(db)
    t = today_local()
    members = db.scalars(
        select(Member).join(Member.user).where(User.is_active.is_(True)).options(
            selectinload(Member.user), selectinload(Member.trainer),
            selectinload(Member.memberships).selectinload(Membership.plan))
    ).unique().all()
    outs = [member_out(m, gym.expiry_alert_days) for m in members]
    counts = {k: 0 for k in ("active", "expiring", "expired", "new")}
    for o in outs:
        counts[o.status] += 1

    expiring = sorted([o for o in outs if o.status == "expiring"], key=lambda o: o.days_left)
    recently_expired = sorted(
        [o for o in outs if o.status == "expired" and o.days_left is not None and o.days_left >= -30],
        key=lambda o: -o.days_left,
    )
    checkins_today = db.scalar(select(func.count()).select_from(Attendance).where(Attendance.day == t)) or 0
    pending_payments = db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "pending")) or 0

    data = {
        "gym_name": gym.gym_name,
        "total_members": len(outs),
        "counts": counts,
        "checkins_today": checkins_today,
        "pending_payments": pending_payments,
        "expiring": [o.model_dump(mode="json") for o in expiring[:50]],
        "recently_expired": [o.model_dump(mode="json") for o in recently_expired[:50]],
        "new_this_month": sum(1 for m in members if m.joined_on >= _month_start(t) and m.source != "import"),
        # filled the QR form, waiting for the owner; oldest first so nobody waits at the desk
        "waiting_approval": [
            {"id": jr.id, "name": jr.name, "phone": jr.phone, "submitted_at": jr.submitted_at.isoformat(),
             "preferred_plan": jr.preferred_plan.name if jr.preferred_plan else None}
            for jr in db.scalars(select(JoinRequest).where(JoinRequest.status == "submitted")
                                 .order_by(JoinRequest.submitted_at).limit(20))],
    }

    if user.role == "owner":  # money numbers for the owner only
        revenue = []
        for back in range(5, -1, -1):
            s = _month_start(t, back)
            e = _month_start(t, back - 1)
            total = db.scalar(
                select(func.coalesce(func.sum(Payment.amount), 0)).where(
                    Payment.status == "verified",
                    Payment.verified_at >= local_day_bounds(s)[0],
                    Payment.verified_at < local_day_bounds(e)[0],
                )
            )
            revenue.append({"month": s.strftime("%b %Y"), "amount": int(total or 0)})
        today_rev = db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.status == "verified",
                Payment.verified_at >= local_day_bounds(t)[0],
                Payment.verified_at < local_day_bounds(t)[1],
            )
        )
        data["revenue_by_month"] = revenue
        data["revenue_this_month"] = revenue[-1]["amount"]
        data["revenue_today"] = int(today_rev or 0)

    # fingerprint punches today from people whose plan has ended
    blocked = db.scalars(
        select(Punch).where(Punch.result.in_(("expired", "disabled")),
                            Punch.punched_at >= local_day_bounds(t)[0]).order_by(Punch.punched_at.desc())
    ).all()
    seen, blocked_out = set(), []
    for p in blocked:
        if p.member_id in seen:
            continue
        seen.add(p.member_id)
        m = db.get(Member, p.member_id)
        blocked_out.append({"member_id": m.id, "name": m.user.name, "code": m.code, "phone": m.user.phone,
                            "at": p.punched_at.isoformat()})
    data["blocked_punches_today"] = blocked_out
    data["machine"] = {"sync_mode": get_gym(db).device_sync_mode,
                       "has_device": db.scalar(select(Device.id).where(Device.is_active.is_(True)).limit(1)) is not None}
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
