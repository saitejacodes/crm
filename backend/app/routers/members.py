from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..auth import STAFF, STAFF_TRAINER, hash_password, require
from ..db import get_db
from ..models import Attendance, Member, Membership, Payment, Plan, User, WorkoutPlan
from ..schemas import (
    AdmissionOut, AttendanceOut, DeskPaymentIn, MemberCreate, MemberOut, MembershipOut, MemberUpdate,
    PaymentOut, WorkoutIn, WorkoutOut,
)
from ..device import sync_member
from ..pricing import apply_quote, manual_quote, quote
from ..serializers import admission_out, attendance_out, member_out, membership_out, payment_out
from ..services import add_member, audit, get_gym, mark_verified, now_utc, require_found, today_local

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


def record_desk_payment(db: Session, member: Member, body: DeskPaymentIn, staff: User) -> Payment:
    plan = require_found(db.get(Plan, body.plan_id), "Plan")
    if member.id and db.scalar(select(Payment).where(Payment.member_id == member.id, Payment.status == "pending")):
        # taking cash now and confirming their UPI later would give them two plans
        raise HTTPException(409, f"{member.user.name} has a UPI payment waiting. Confirm or reject it under Payments first.")
    utr = body.utr if body.method == "upi" else None
    if utr and db.scalar(select(Payment).where(Payment.utr == utr)):
        raise HTTPException(409, "This UTR was already used for another payment")
    if body.amount is not None and body.amount != plan.price:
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
    p = Payment(member_id=member.id, membership_id=ms.id, amount=amount, method=body.method,
                utr=utr, note=body.note, status="pending")
    p.membership = ms
    db.add(p)
    db.flush()
    mark_verified(db, p, staff.id)
    db.flush()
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
    out = [member_out(m, alert) for m in db.scalars(stmt).unique()]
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
    return admission_out(_get_member(db, member_id, user))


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

