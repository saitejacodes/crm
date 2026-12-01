"""Business rules shared by routers."""
import calendar
import json
import hashlib
import hmac
import secrets
import time
from datetime import date, datetime, time as dtime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .models import AuditLog, Counter, DeviceUser, GymSettings, Member, Membership, Payment, now_utc

# ---- time: store UTC (models.now_utc), think in gym time (Asia/Kolkata) ----


def to_local(at: datetime) -> datetime:
    """A stored UTC moment as gym wall-clock time."""
    return at.astimezone(settings.tz)


def today_local() -> date:
    return now_utc().astimezone(settings.tz).date()


def local_day_bounds(d: date, days: int = 1) -> tuple[datetime, datetime]:
    """UTC [start, end) of the gym-local day `d` (or `days` days from it): 30 Nov IST = 29 Nov 18:30 to 30 Nov 18:30 UTC."""
    start = datetime.combine(d, dtime.min, tzinfo=settings.tz)
    end = datetime.combine(d + timedelta(days=days), dtime.min, tzinfo=settings.tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def local_range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """UTC [start, end) covering gym-local dates start..end inclusive."""
    return local_day_bounds(start)[0], local_day_bounds(end)[1]


class GymNotSetUp(HTTPException):
    def __init__(self):
        super().__init__(503, "The gym is not set up yet. Run: python -m app.manage init")


def get_gym(db: Session) -> GymSettings:
    """Read only. The row is created once by `python -m app.manage init`."""
    gym = db.scalar(select(GymSettings).limit(1))
    if gym is None:
        raise GymNotSetUp()
    return gym


def ensure_gym(db: Session) -> GymSettings:
    """Used by `manage init` only."""
    gym = db.scalar(select(GymSettings).limit(1))
    if gym is None:
        gym = GymSettings(checkin_secret=secrets.token_hex(32), gym_name=settings.gym_name,
                          phone=settings.gym_phone, address=settings.gym_address, timings=settings.gym_timings,
                          upi_payee_name=settings.gym_name, expiry_alert_days=7, upi_id="")
        db.add(gym)
        db.flush()
    return gym


# ---- gap-free counters ----

def next_number(db: Session, name: str, start_after=lambda db: 0) -> int:
    """Next value of a named sequence, inside the caller's transaction.
    `UPDATE ... RETURNING` takes a row lock (Postgres) or the write lock (SQLite), so two requests at the
    same moment wait for each other instead of reading the same value. If the caller's transaction rolls
    back, the number is given back too, so the sequence has no gaps. The first use of a name starts it at
    `start_after(db)` (so existing numbers are never reused)."""
    bump = update(Counter).where(Counter.name == name).values(value=Counter.value + 1).returning(Counter.value)
    v = db.execute(bump).scalar()
    if v is not None:
        return v
    try:
        with db.begin_nested():
            db.execute(insert(Counter).values(name=name, value=start_after(db)))
    except IntegrityError:
        pass  # someone else created it at the same moment; fine
    return db.execute(bump).scalar_one()


def financial_year(d: date) -> int:
    """Indian financial year (April to March), named by the year it starts in: 15 Jan 2027 -> 2026."""
    return d.year if d.month >= 4 else d.year - 1


def _receipts_before(db: Session) -> int:
    # receipts from before the counter existed used the payment id; start above them so none repeats
    return int(db.scalar(select(func.max(Payment.id)).where(Payment.receipt_no.is_not(None))) or 0)


def next_receipt_no(db: Session, on: date | None = None) -> str:
    """R{yy}{mm}-{00001}: the number runs on through the financial year and restarts each April."""
    on = on or today_local()
    n = next_number(db, f"receipt:FY{financial_year(on)}", _receipts_before)
    return f"R{on:%y%m}-{n:05d}"


def _members_before(db: Session) -> int:
    return int(db.scalar(select(func.max(Member.id))) or 0)


def current_membership(member: Member, on: date | None = None) -> Membership | None:
    """The active membership covering `on`, else the latest active one."""
    on = on or today_local()
    active = [m for m in member.memberships if m.status == "active" and m.end_date]
    covering = [m for m in active if m.start_date <= on <= m.end_date]
    if covering:
        return max(covering, key=lambda m: m.end_date)
    return max(active, key=lambda m: m.end_date, default=None)


def member_status(member: Member, alert_days: int = 7) -> dict:
    """Returns status: active | expiring | expired | new (never paid)."""
    t = today_local()
    m = current_membership(member, t)
    if m is None:
        return {"status": "new", "end_date": None, "days_left": None, "plan": None}
    # follow back-to-back renewals to get the real "paid till" date
    end = m.end_date
    by_start = {x.start_date: x for x in member.memberships if x.status == "active" and x.start_date}
    while (nxt := by_start.get(end + timedelta(days=1))) is not None:
        end = nxt.end_date
    days_left = (end - t).days
    if m.start_date > t:
        st = "active"  # renewed in advance, starts later
    elif days_left < 0:
        st = "expired"
    elif days_left <= alert_days:
        st = "expiring"
    else:
        st = "active"
    return {"status": st, "end_date": end, "days_left": days_left, "plan": m.plan.name}


def plan_end(plan, start: date) -> date:
    """Last day of a period. Month plans: the day before the same date N months later, or that month's
    last day when the date doesn't exist (15 Jan -> 14 Feb, 31 Jan -> 28 Feb, 31 Mar -> 30 Apr).
    Day plans: start + days - 1. The one rule for every end date the app shows or saves."""
    months = getattr(plan, "duration_months", None)
    if not months:
        return start + timedelta(days=plan.duration_days - 1)
    y, m = divmod(start.month - 1 + months, 12)
    y, m = start.year + y, m + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, start.day) - timedelta(days=1) if start.day <= last else date(y, m, last)


def next_period(db: Session, member_id: int | None, plan, start: date | None = None,
                from_old_end: bool = False) -> tuple[date, date]:
    """When a new period would run. Right after the member's latest active period, or today if lapsed.
    A new member approved from the join form may start on the day they actually joined (`start`).
    `from_old_end` (owner only): a lapsed member's new plan counts from the day after the old one ended."""
    t = today_local()
    latest_end = db.scalar(select(func.max(Membership.end_date)).where(
        Membership.member_id == member_id, Membership.status == "active")) if member_id else None
    if from_old_end:
        if latest_end is None:
            raise HTTPException(400, "They have no earlier plan to continue from.")
        if latest_end >= t:
            raise HTTPException(400, "Their plan is still running, so the new one already starts after it.")
        s = latest_end + timedelta(days=1)
        if plan_end(plan, s) < t:
            raise HTTPException(400, "That period is already over. Start from today instead.")
        return s, plan_end(plan, s)
    s = start or t
    if latest_end and latest_end >= s:
        s = latest_end + timedelta(days=1)
    return s, plan_end(plan, s)


def activate_membership(db: Session, ms: Membership, start: date | None = None, from_old_end: bool = False) -> None:
    if ms.status == "active":
        return
    ms.start_date, ms.end_date = next_period(db, ms.member_id, ms.plan, start, from_old_end)
    ms.status = "active"


def _numeric_pin(p: str | None) -> int:
    return int(p) if p and p.isdigit() and len(p) <= 9 else 0


def next_device_pin(db: Session) -> str:
    """Next free machine user ID: above every ID we hold AND every ID seen on the machine, so a new
    member never lands on an existing person."""
    known = max([0] + [_numeric_pin(p) for p in db.scalars(select(Member.device_pin))]
                + [_numeric_pin(p) for p in db.scalars(select(DeviceUser.pin))])
    n = next_number(db, "device_pin", lambda _db: known)
    if n <= known:  # the machine has users the counter didn't know about yet
        db.execute(update(Counter).where(Counter.name == "device_pin").values(value=known + 1))
        n = known + 1
    return str(n)


def add_member(db: Session, member: Member) -> Member:
    """Insert, then give the next member code (M0001...) from the counter, and a machine user ID unless
    the member already has one (imported from the machine). Existing codes never change."""
    member.code = f"tmp-{secrets.token_hex(6)}"
    db.add(member)
    db.flush()
    member.code = f"M{next_number(db, 'member_code', _members_before):04d}"
    member.device_pin = member.device_pin or next_device_pin(db)
    return member


def period_start(plan, end: date) -> date:
    """First day of a period that ends on `end` (used for imported paid-till dates): the inverse of plan_end."""
    months = getattr(plan, "duration_months", None)
    if not months:
        return end - timedelta(days=plan.duration_days - 1)
    nxt = end + timedelta(days=1)
    y, m = divmod(nxt.month - 1 - months, 12)
    y, m = nxt.year + y, m + 1
    guess = date(y, m, min(nxt.day, calendar.monthrange(y, m)[1]))
    for d in (guess, guess + timedelta(days=1), guess - timedelta(days=1), guess + timedelta(days=2), guess + timedelta(days=3)):
        if plan_end(plan, d) == end:
            return d
    return guess  # an end date no month plan can produce (like 30 Mar): the nearest start


def fingerprint_member_ids(db: Session) -> set[int]:
    """Members with a saved fingerprint, in one query (lists must not look it up member by member)."""
    from .models import FingerTemplate
    return set(db.scalars(select(FingerTemplate.member_id).distinct()))


def audit(db: Session, user, action: str, entity: str, entity_id: int | None = None,
          before: dict | None = None, after: dict | None = None, reason: str | None = None) -> None:
    """Record who changed what and why. The caller commits."""
    def plain(v):  # dates and Decimals become text so they fit a JSON column
        return None if v is None else json.loads(json.dumps(v, default=str))
    db.add(AuditLog(user_id=getattr(user, "id", None), action=action, entity=entity, entity_id=entity_id,
                    before=plain(before), after=plain(after), reason=(reason or None) and reason[:300]))


def is_default_password(user) -> bool:
    """Members start with their mobile number as the password; they must pick their own."""
    from .auth import verify_password
    return user.role == "member" and verify_password(user.phone, user.password_hash)


def mark_verified(db: Session, payment: Payment, by_user_id: int, start: date | None = None,
                  from_old_end: bool = False) -> None:
    payment.status = "verified"
    payment.verified_by = by_user_id
    payment.verified_at = now_utc()
    payment.receipt_no = next_receipt_no(db)
    if payment.membership is not None:
        activate_membership(db, payment.membership, start, from_old_end)


VOID_WINDOW = timedelta(hours=24)


def _later_period(p: Payment) -> Membership | None:
    ms = p.membership
    if ms is None or ms.status != "active" or not ms.start_date:
        return None
    later = [x for x in p.member.memberships
             if x.status == "active" and x.id != ms.id and x.start_date and x.start_date > ms.start_date]
    return min(later, key=lambda x: x.start_date, default=None)


def void_blocker(p: Payment, db: Session | None = None) -> str | None:
    """Why this payment can't be undone, or None if it can (owner, within 24 hours, nothing after it)."""
    if p.status != "verified":
        return "Only a confirmed payment can be undone."
    if not p.verified_at or now_utc() - p.verified_at > VOID_WINDOW:
        return "A payment can only be undone within 24 hours. To fix dates, use \"Change paid-till date\"."
    if (later := _later_period(p)) is not None:
        if later.source in ("adjustment", "import"):
            return "Their paid-till date was changed after this payment, so it can't be undone here."
        r = db.scalar(select(Payment.receipt_no).where(Payment.membership_id == later.id)) if db else None
        return f"Undo the later renewal first{f' ({r})' if r else ''}."
    return None


def void_payment(db: Session, p: Payment, owner, reason: str) -> None:
    """A payment recorded by mistake: kept, marked void, its period cancelled. The receipt number is never
    reused. The transaction ID is freed (kept in the note and the audit row) so it can be recorded again."""
    if (why := void_blocker(p, db)) is not None:
        raise HTTPException(409, why)
    from .device import should_have_access, sync_member, withdraw_unsent_adds  # device imports services
    ms = p.membership
    before = {"status": p.status, "amount": p.amount, "method": p.method, "utr": p.utr, "receipt_no": p.receipt_no,
              "from": ms.start_date if ms else None, "to": ms.end_date if ms else None, "note": p.note}
    utr = p.utr
    p.status, p.voided_at, p.voided_by, p.void_reason = "void", now_utc(), owner.id, reason
    p.utr = None
    # the old note stays; the mistake is added in front of it
    p.note = "; ".join(x for x in (f"Recorded by mistake: {reason}" + (f" (UTR {utr})" if utr else ""), p.note) if x)[:300]
    if ms is not None:
        ms.status = "cancelled"
    db.flush()
    db.refresh(p.member)
    if not should_have_access(p.member):
        withdraw_unsent_adds(db, p.member)  # "wrong member": the add waiting for the machine must not go out
    sync_member(db, p.member)
    audit(db, owner, "payment_void", "payment", p.id, before,
          {"status": "void", "paid_till": member_status(p.member)["end_date"]}, reason)


# ---- rotating check-in token shown on the gym's kiosk screen ----

def checkin_token(secret: str, at: float | None = None) -> str:
    window = int((at if at is not None else time.time()) // settings.checkin_window_seconds)
    return hmac.new(secret.encode(), str(window).encode(), hashlib.sha256).hexdigest()[:16]


def checkin_token_valid(secret: str, token: str) -> bool:
    t = time.time()
    w = settings.checkin_window_seconds
    # accept current and previous window so a QR scanned at the edge still works
    return any(hmac.compare_digest(token, checkin_token(secret, t - k * w)) for k in (0, 1))


# ---- join QR: one random link per visitor, valid for 20 minutes; only its hash is stored ----
JOIN_TTL = timedelta(minutes=20)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_join_token() -> tuple[str, str]:
    t = secrets.token_urlsafe(32)
    return t, hash_token(t)


def join_state(jr) -> str:
    """open | submitted | approved | rejected | cancelled | expired. Only an unfilled link expires: once
    the visitor has sent the form it waits for the owner."""
    if jr.status == "open" and now_utc() >= jr.expires_at:
        return "expired"
    return jr.status


def current_terms(db: Session):
    from .models import TermsVersion
    return db.scalar(select(TermsVersion).order_by(TermsVersion.id.desc()).limit(1))


def require_found(obj, what: str = "Item"):
    if obj is None:
        raise HTTPException(404, f"{what} not found")
    return obj

