from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, STAFF_TRAINER, end_all_sessions, hash_password, require
from ..db import get_db
from ..models import (
    Attendance, AuditLog, DeviceCommand, MessageLog, DeviceUser, FingerTemplate, Member, Membership, Payment, Plan, Punch, User,
    WorkoutPlan,
)
from ..schemas import (
    AdmissionOut, AttendanceOut, DeskPaymentIn, MemberCreate, MemberOut, MembershipOut, MemberUpdate,
    PaymentOut, WorkoutIn, WorkoutOut,
)
from ..device import cancel_member_commands, sync_member
from ..pricing import apply_quote, manual_quote, quote
from ..serializers import admission_out, attendance_out, member_out, membership_out, payment_out
from ..services import (
    add_member, audit, fingerprint_member_ids, get_gym, local_day_bounds, mark_verified, member_status, next_device_pin, now_utc, require_found, to_local,
    today_local,
)

router = APIRouter(prefix="/api/members", tags=["members"])

MEMBER_LOAD = (
    selectinload(Member.user),
    selectinload(Member.trainer),
    selectinload(Member.memberships).selectinload(Membership.plan),
)


def _get_member(db: Session, member_id: int, user: User) -> Member:
    m = require_found(db.get(Member, member_id), "Member")
    if user.role == "trainer" and m.trainer_id != user.id:
        raise HTTPException(403, "This member is not assigned to you")
    return m


def _validate_trainer(db: Session, trainer_id: int | None):
    if trainer_id is None:
        return
    t = db.get(User, trainer_id)
    if not t or t.role != "trainer":
        raise HTTPException(400, "Selected trainer not found")


def record_desk_payment(db: Session, member: Member, body: DeskPaymentIn, staff: User,
                        start: date | None = None, source: str = "desk") -> Payment:
    plan = require_found(db.get(Plan, body.plan_id), "Plan")
    if member.id:  # one money change per member at a time (an undo running now can't leave a gap)
        db.scalar(select(Member).where(Member.id == member.id).with_for_update())
    if body.from_old_end and staff.role != "owner":
        raise HTTPException(403, "Only the owner can count a plan from the old end date.")
    if member.id and db.scalar(select(Payment).where(Payment.member_id == member.id, Payment.status == "pending")):
        # taking cash now and confirming their UPI later would give them two plans
        raise HTTPException(409, f"{member.user.name} has a UPI payment waiting. Confirm or reject it under Payments first.")
    utr = body.utr if body.method == "upi" else None
    if utr and (used := db.scalar(select(Payment).where(Payment.utr == utr))):
        raise HTTPException(409, f"This transaction ID was already used for {used.member.user.name} "
                                 f"on {to_local(used.created_at):%d %b %Y}.")
    if body.amount is not None:  # a typed price always wins, even the full price while an offer runs
        if staff.role != "owner":
            raise HTTPException(403, "Only the owner can give a custom discount. Use an offer instead.")
        q = manual_quote(plan, body.amount, body.discount_reason)
        custom = True
    else:
        custom = False
        q = quote(db, plan, member, today_local(), body.code)
    amount = q.price
    ms = Membership(member_id=member.id, plan_id=plan.id, status="pending")
    apply_quote(ms, q)
    ms.plan = plan
    db.add(ms)
    db.flush()
    old_end = member_status(member)["end_date"] if body.from_old_end else None
    p = Payment(member_id=member.id, membership_id=ms.id, amount=amount, method=body.method,
                utr=utr, note=body.note, status="pending", source=source)
    p.membership = ms
    db.add(p)
    db.flush()
    mark_verified(db, p, staff.id, start, body.from_old_end)
    db.flush()
    if body.from_old_end:
        audit(db, staff, "renew_from_old_end", "payment", p.id, {"old_end": old_end},
              {"start": ms.start_date, "end": ms.end_date, "plan": plan.name})
    if custom:
        audit(db, staff, "custom_price", "payment", p.id, {"list_price": plan.price},
              {"amount": amount, "plan": plan.name, "member_id": member.id}, body.discount_reason)
    db.refresh(member)
    sync_member(db, member)
    return p


@router.get("", response_model=list[MemberOut])
def list_members(
    q: str | None = None,
    status: str | None = None,  # active | expiring | expired | new | inactive
    user: User = Depends(require(*STAFF_TRAINER)),
    db: Session = Depends(get_db),
):
    stmt = select(Member).join(Member.user).options(*MEMBER_LOAD).order_by(User.name)
    if user.role == "trainer":
        stmt = stmt.where(Member.trainer_id == user.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.phone.ilike(like), Member.code.ilike(like),
                              Member.device_pin == q.strip()))
    alert = get_gym(db).expiry_alert_days
    fp = fingerprint_member_ids(db)
    out = [member_out(m, alert, m.id in fp) for m in db.scalars(stmt).unique()]
    if status == "inactive":
        return [m for m in out if not m.is_active]
    if status:
        out = [m for m in out if m.status == status and m.is_active]
    return out


@router.post("", response_model=MemberOut, status_code=201)
def create_member(body: MemberCreate, staff: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    _validate_trainer(db, body.trainer_id)
    # If staff didn't set a password, the phone number is the first password;
    # the member app nudges them to change it.
    password = body.password or body.phone
    u = User(name=body.name, phone=body.phone, email=body.email,
             password_hash=hash_password(password), role="member")
    db.add(u)
    db.flush()
    m = Member(user_id=u.id, gender=body.gender, dob=body.dob,
               address=body.address, emergency_contact=body.emergency_contact,
               joined_on=body.joined_on or today_local(), trainer_id=body.trainer_id, notes=body.notes)
    m.user = u
    add_member(db, m)
    if body.plan_id:
        record_desk_payment(
            db, m, DeskPaymentIn(plan_id=body.plan_id, method=body.payment_method or "cash", utr=body.utr), staff
        )
    db.commit()
    db.refresh(m)
    return member_out(m, get_gym(db).expiry_alert_days)


@router.get("/phone-check")
def phone_check(phone: str = Query(min_length=10, max_length=15), exclude_id: int | None = None,
                _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """Who else has this mobile number. Families share phones, so this is a heads-up, not a block."""
    stmt = select(Member).join(Member.user).where(User.phone == phone.strip())
    if exclude_id:
        stmt = stmt.where(Member.id != exclude_id)
    return [{"id": m.id, "code": m.code, "name": m.user.name} for m in db.scalars(stmt.order_by(Member.id))]


@router.get("/{member_id}", response_model=MemberOut)
def get_member(member_id: int, user: User = Depends(require(*STAFF_TRAINER)), db: Session = Depends(get_db)):
    return member_out(_get_member(db, member_id, user), get_gym(db).expiry_alert_days)


@router.get("/{member_id}/admission", response_model=AdmissionOut)
def get_admission(member_id: int, user: User = Depends(require(*STAFF_TRAINER)), db: Session = Depends(get_db)):
    return admission_out(_get_member(db, member_id, user), private=user.role == "owner")


@router.patch("/{member_id}", response_model=MemberOut)
def update_member(member_id: int, body: MemberUpdate, staff: User = Depends(require(*STAFF)),
                  db: Session = Depends(get_db)):
    m = require_found(db.get(Member, member_id), "Member")
    was_active = m.user.is_active
    data = body.model_dump(exclude_unset=True)
    for k in ("name", "phone", "is_active", "password"):  # these can't be blanked, only changed
        if data.get(k) is None:
            data.pop(k, None)
    if "trainer_id" in data:
        _validate_trainer(db, data["trainer_id"])
    for k in ("name", "phone", "email", "is_active"):
        if k in data:
            setattr(m.user, k, data.pop(k))
    if "password" in data:
        m.user.password_hash = hash_password(data.pop("password"))
        end_all_sessions(db, m.user, "reset_by_owner")
    if was_active and not m.user.is_active:
        end_all_sessions(db, m.user, "disabled")
    for k, v in data.items():
        setattr(m, k, v)
    if m.user.is_active != was_active:
        audit(db, staff, "member_update", "member", m.id, {"is_active": was_active}, {"is_active": m.user.is_active})
    db.flush()
    sync_member(db, m)
    db.commit()
    return member_out(m, get_gym(db).expiry_alert_days)


@router.get("/{member_id}/memberships", response_model=list[MembershipOut])
def member_memberships(member_id: int, user: User = Depends(require(*STAFF_TRAINER)), db: Session = Depends(get_db)):
    m = _get_member(db, member_id, user)
    rows = db.scalars(select(Membership).where(Membership.member_id == m.id).order_by(Membership.id.desc()))
    return [membership_out(x) for x in rows]


@router.get("/{member_id}/payments", response_model=list[PaymentOut])
def member_payments(member_id: int, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    rows = db.scalars(select(Payment).where(Payment.member_id == member_id).order_by(Payment.id.desc()))
    return [payment_out(p) for p in rows]


TIMELINE_ACTIONS = ("end_date_change", "member_left", "member_back", "machine_id_change", "member_merge",
                    "member_update", "import_update")


@router.get("/{member_id}/timeline")
def member_timeline(member_id: int, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """One history, newest first: payments (undone ones too), the register entry, date changes, left/back,
    machine ID changes, merges, visits per month and the day they joined. At most 100 items."""
    m = require_found(db.get(Member, member_id), "Member")
    names = {u.id: u.name for u in db.scalars(select(User).where(User.role.in_(("owner", "staff"))))}
    items: list[tuple[datetime, dict]] = []

    def end_of_day(d: date) -> datetime:  # a plain date sorts as the end of that gym day
        return local_day_bounds(d)[1] - timedelta(microseconds=1)

    pays = db.scalars(select(Payment).options(selectinload(Payment.membership).selectinload(Membership.plan),
                                              selectinload(Payment.member).selectinload(Member.user))
                      .where(Payment.member_id == m.id))
    for p in pays:
        at = p.verified_at or p.created_at
        items.append((at, {"at": at, "kind": "payment", "payment": payment_out(p).model_dump(mode="json")}))
    for ms in m.memberships:
        if ms.source == "import":
            at = m.imported_at or ms.created_at
            items.append((at, {"at": at, "kind": "register", "paid_till": ms.end_date, "plan": ms.plan.name}))
    for r in db.scalars(select(AuditLog).where(AuditLog.entity == "member", AuditLog.entity_id == m.id,
                                               AuditLog.action.in_(TIMELINE_ACTIONS))):
        items.append((r.at, {"at": r.at, "kind": "change", "action": r.action, "before": r.before,
                             "after": r.after, "reason": r.reason, "who": names.get(r.user_id, "System")}))
    for r, who in db.execute(select(MessageLog, User.name).outerjoin(User, User.id == MessageLog.sent_by).where(
            MessageLog.member_id == m.id, MessageLog.status != "skipped").options(selectinload(MessageLog.payment),
                                                                                    selectinload(MessageLog.offer))):
        items.append((r.opened_at, {"at": r.opened_at, "kind": "message", "message_kind": r.kind, "status": r.status,
                                    "receipt_no": r.payment.receipt_no if r.payment else None,
                                    "offer_name": r.offer.name if r.offer else None, "who": who or "System"}))
    t = today_local()
    idx = t.year * 12 + t.month - 1 - 11  # the first day of the month 11 months ago: 12 months in all
    since = date(idx // 12, idx % 12 + 1, 1)
    visits: dict[str, int] = {}
    for (d,) in db.execute(select(Attendance.day).where(Attendance.member_id == m.id, Attendance.day >= since)):
        visits[d.isoformat()[:7]] = visits.get(d.isoformat()[:7], 0) + 1
    for month, n in visits.items():
        y, mo = map(int, month.split("-"))
        last = date(y + mo // 12, mo % 12 + 1, 1) - timedelta(days=1)
        at = end_of_day(min(last, t))
        items.append((at, {"at": at, "kind": "visits", "month": month, "count": n}))
    joined = local_day_bounds(m.joined_on)[0]  # the start of that day, so that day's payment shows above it
    items.append((joined, {"at": joined, "kind": "joined", "on": m.joined_on, "source": m.source or "desk"}))
    items.sort(key=lambda x: x[0], reverse=True)
    return [i for _, i in items[:100]]


@router.post("/{member_id}/payments", response_model=PaymentOut, status_code=201)
def desk_payment(member_id: int, body: DeskPaymentIn, staff: User = Depends(require(*STAFF)),
                 db: Session = Depends(get_db)):
    """Renew / add a plan, paid at the front desk by cash or UPI. Verified immediately."""
    m = require_found(db.get(Member, member_id), "Member")
    p = record_desk_payment(db, m, body, staff)
    db.commit()
    return payment_out(p)


@router.get("/{member_id}/attendance", response_model=list[AttendanceOut])
def member_attendance(member_id: int, user: User = Depends(require(*STAFF_TRAINER)), db: Session = Depends(get_db)):
    m = _get_member(db, member_id, user)
    rows = db.scalars(select(Attendance).where(Attendance.member_id == m.id).order_by(Attendance.day.desc()).limit(120))
    return [attendance_out(a) for a in rows]


def workout_out(db: Session, member_id: int) -> WorkoutOut:
    w = db.scalar(select(WorkoutPlan).where(WorkoutPlan.member_id == member_id))
    if not w:
        return WorkoutOut(member_id=member_id, trainer_id=None, trainer_name=None, updated_at=None)
    t = db.get(User, w.trainer_id) if w.trainer_id else None
    return WorkoutOut(member_id=member_id, workout=w.workout, diet=w.diet, trainer_id=w.trainer_id,
                      trainer_name=t.name if t else None, updated_at=w.updated_at)


@router.get("/{member_id}/workout", response_model=WorkoutOut)
def get_workout(member_id: int, user: User = Depends(require(*STAFF_TRAINER)), db: Session = Depends(get_db)):
    _get_member(db, member_id, user)
    return workout_out(db, member_id)


@router.put("/{member_id}/workout", response_model=WorkoutOut)
def put_workout(member_id: int, body: WorkoutIn, user: User = Depends(require(*STAFF_TRAINER)),
                db: Session = Depends(get_db)):
    _get_member(db, member_id, user)
    w = db.scalar(select(WorkoutPlan).where(WorkoutPlan.member_id == member_id))
    if not w:
        w = WorkoutPlan(member_id=member_id)
        db.add(w)
    w.workout, w.diet = body.workout, body.diet
    w.trainer_id = user.id
    w.updated_at = now_utc()
    db.commit()
    return workout_out(db, member_id)



# ---------------- owner tools: fix what the register got wrong (all audited) ----------------

Reason = Field(min_length=3, max_length=200)


class EndDateIn(BaseModel):
    paid_till: date
    reason: str = Reason


class ReasonIn(BaseModel):
    reason: str = Reason


class MergeIn(BaseModel):
    other_id: int
    name_from: Literal["this", "other"] = "this"
    phone_from: Literal["this", "other"] = "this"
    machine_id_from: Literal["this", "other"] = "this"
    reason: str = Reason


def _owner_member(db: Session, member_id: int) -> Member:
    return require_found(db.get(Member, member_id), "Member")


@router.post("/{member_id}/end-date", response_model=MemberOut)
def change_end_date(member_id: int, body: EndDateIn, owner: User = Depends(require("owner")),
                    db: Session = Depends(get_db)):
    """Set the paid-till date by hand. Imported and earlier hand-set periods are edited in place; a
    paid period is never stretched: the extra days are added as their own period with no money."""
    m = _owner_member(db, member_id)
    active = [ms for ms in m.memberships if ms.status == "active" and ms.end_date]
    if not active:
        raise HTTPException(400, "No plan yet. Record a payment, or bring them in from the register.")
    last = max(active, key=lambda x: (x.end_date, x.id))
    old_end = member_status(m)["end_date"] or last.end_date
    new = body.paid_till
    if new > today_local() + timedelta(days=800):
        raise HTTPException(400, "That date is more than 2 years away.")
    if new < last.start_date:
        raise HTTPException(400, f"Can't be before this period started ({last.start_date:%d-%m-%Y}).")
    if last.source in ("import", "adjustment") or new < last.end_date:
        last.end_date = new
    elif new > last.end_date:
        db.add(Membership(member_id=m.id, plan_id=last.plan_id, start_date=last.end_date + timedelta(days=1),
                          end_date=new, amount=0, discount=0, status="active", source="adjustment"))
    audit(db, owner, "end_date_change", "member", m.id, {"paid_till": old_end}, {"paid_till": new}, body.reason)
    db.flush()
    db.refresh(m)
    sync_member(db, m)
    db.commit()
    return member_out(m, get_gym(db).expiry_alert_days)


@router.post("/{member_id}/new-machine-id", response_model=MemberOut)
def new_machine_id(member_id: int, body: ReasonIn, owner: User = Depends(require("owner")),
                   db: Session = Depends(get_db)):
    """Their machine ID belongs to someone else on the machine. Give them a free one; nothing on the
    machine is changed until the sync mode allows adding."""
    m = _owner_member(db, member_id)
    old = m.device_pin
    cancel_member_commands(db, m)  # nothing still waiting under the old ID may reach the machine
    for du in db.scalars(select(DeviceUser).where(DeviceUser.member_id == m.id)):
        du.member_id = None
    m.device_pin, m.device_enabled = None, None
    db.flush()
    m.device_pin = next_device_pin(db)
    audit(db, owner, "machine_id_change", "member", m.id, {"pin": old}, {"pin": m.device_pin}, body.reason)
    db.flush()
    sync_member(db, m)
    db.commit()
    return member_out(m, get_gym(db).expiry_alert_days)


@router.post("/{member_id}/left", response_model=MemberOut)
def member_left(member_id: int, body: ReasonIn, owner: User = Depends(require("owner")),
                db: Session = Depends(get_db)):
    """They stopped coming. Kept on record; nothing is deleted."""
    m = _owner_member(db, member_id)
    if not m.user.is_active:
        raise HTTPException(400, "Already marked as left.")
    m.user.is_active = False
    end_all_sessions(db, m.user, "disabled")
    audit(db, owner, "member_left", "member", m.id, {"is_active": True}, {"is_active": False}, body.reason)
    db.flush()
    sync_member(db, m)
    db.commit()
    return member_out(m, get_gym(db).expiry_alert_days)


@router.post("/{member_id}/back", response_model=MemberOut)
def member_back(member_id: int, body: ReasonIn, owner: User = Depends(require("owner")),
                db: Session = Depends(get_db)):
    m = _owner_member(db, member_id)
    if m.user.is_active:
        raise HTTPException(400, "Already active.")
    m.user.is_active = True
    audit(db, owner, "member_back", "member", m.id, {"is_active": False}, {"is_active": True}, body.reason)
    db.flush()
    sync_member(db, m)
    db.commit()
    return member_out(m, get_gym(db).expiry_alert_days)


@router.post("/{member_id}/merge", response_model=MemberOut)
def merge_members(member_id: int, body: MergeIn, owner: User = Depends(require("owner")),
                  db: Session = Depends(get_db)):
    """The same person was added twice. Everything moves to this member; the other is switched off with a
    note, never deleted. Nobody is removed from the machine."""
    keep, other = _owner_member(db, member_id), _owner_member(db, body.other_id)
    if keep.id == other.id:
        raise HTTPException(400, "Pick a different member to merge.")
    before = {"keep": {"code": keep.code, "name": keep.user.name, "phone": keep.user.phone, "pin": keep.device_pin},
              "other": {"code": other.code, "name": other.user.name, "phone": other.user.phone,
                        "pin": other.device_pin}}
    if body.name_from == "other":
        keep.user.name = other.user.name
    if body.phone_from == "other":
        keep.user.phone = other.user.phone
    pin = keep.device_pin if body.machine_id_from == "this" else other.device_pin
    # commands still waiting under either old ID must never reach the machine
    cancel_member_commands(db, other)
    if pin != keep.device_pin:
        cancel_member_commands(db, keep)
    for model in (Membership, Payment, Punch, DeviceCommand, MessageLog):
        for row in db.scalars(select(model).where(model.member_id == other.id)):
            row.member_id = keep.id
    days = set(db.scalars(select(Attendance.day).where(Attendance.member_id == keep.id)))
    for a in db.scalars(select(Attendance).where(Attendance.member_id == other.id)):
        if a.day not in days:  # a same-day duplicate stays on the switched-off record
            a.member_id = keep.id
    fids = set(db.scalars(select(FingerTemplate.fid).where(FingerTemplate.member_id == keep.id)))
    for t in db.scalars(select(FingerTemplate).where(FingerTemplate.member_id == other.id)):
        if t.fid not in fids:
            t.member_id = keep.id
    if db.scalar(select(WorkoutPlan.id).where(WorkoutPlan.member_id == keep.id)) is None:
        for w in db.scalars(select(WorkoutPlan).where(WorkoutPlan.member_id == other.id)):
            w.member_id = keep.id
    # one machine ID for the kept member; the other ID stays on the machine as an unlinked user
    other.device_pin, other.device_enabled = None, None
    db.flush()
    keep.device_pin = pin
    for du in db.scalars(select(DeviceUser).where(DeviceUser.member_id.in_((keep.id, other.id)))):
        du.member_id = keep.id if du.pin == pin else None
    other.user.is_active = False
    end_all_sessions(db, other.user, "disabled")
    note = f"Merged into {keep.code} on {to_local(now_utc()):%d-%m-%Y}: {body.reason}"
    other.notes = f"{other.notes} · {note}" if other.notes else note
    audit(db, owner, "member_merge", "member", keep.id, before,
          {"kept": keep.code, "switched_off": other.code, "name": keep.user.name, "phone": keep.user.phone,
           "pin": pin}, body.reason)
    db.flush()
    db.refresh(keep)
    sync_member(db, keep)
    db.commit()
    return member_out(keep, get_gym(db).expiry_alert_days)
