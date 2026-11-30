"""Business rules shared by routers."""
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


def activate_membership(db: Session, ms: Membership, start: date | None = None) -> None:
    """Start right after the member's latest active period ends, or today if lapsed. A new member approved
    from the join form may start on the day they actually joined (`start`, up to a month back)."""
    if ms.status == "active":
        return
    latest_end = db.scalar(
        select(func.max(Membership.end_date)).where(
            Membership.member_id == ms.member_id, Membership.status == "active"
        )
    )
    start = start or today_local()
    if latest_end and latest_end >= start:
        start = latest_end + timedelta(days=1)
    ms.start_date = start
    ms.end_date = start + timedelta(days=ms.plan.duration_days - 1)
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
    """First day of a period that ends on `end` (used for imported paid-till dates).
    The single place to change if plans move to calendar months."""
    return end - timedelta(days=plan.duration_days - 1)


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


def mark_verified(db: Session, payment: Payment, by_user_id: int, start: date | None = None) -> None:
    payment.status = "verified"
    payment.verified_by = by_user_id
    payment.verified_at = now_utc()
    payment.receipt_no = next_receipt_no(db)
    if payment.membership is not None:
        activate_membership(db, payment.membership, start)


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

