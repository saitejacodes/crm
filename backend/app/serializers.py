from .models import Attendance, Member, Membership, Payment, User
from .schemas import AdmissionOut, AttendanceOut, MemberOut, MembershipOut, PaymentOut, UserOut
from .services import is_default_password, member_status, void_blocker


def user_out(u: User, check_password: bool = False) -> UserOut:
    """check_password: also report whether a member still uses the starting password (costs one bcrypt)."""
    return UserOut(
        id=u.id, name=u.name, phone=u.phone, email=u.email, role=u.role,
        is_active=u.is_active, member_id=u.member.id if u.member else None,
        must_change_password=check_password and is_default_password(u),
    )


def member_out(m: Member, alert_days: int = 7, has_fp: bool | None = None) -> MemberOut:
    """`has_fp`: pass it for lists (from fingerprint_member_ids) so each member doesn't cost a query."""
    st = member_status(m, alert_days)
    return MemberOut(
        id=m.id, user_id=m.user_id, code=m.code, name=m.user.name, phone=m.user.phone,
        email=m.user.email, gender=m.gender, dob=m.dob, address=m.address,
        emergency_contact=m.emergency_contact, joined_on=m.joined_on, trainer_id=m.trainer_id,
        trainer_name=m.trainer.name if m.trainer else None, notes=m.notes,
        is_active=m.user.is_active, device_enabled=m.device_enabled,
        device_pin=m.device_pin, source=m.source or "desk",
        has_fingerprint=bool(m.templates) if has_fp is None else has_fp, msg_lang=m.msg_lang, admission_done=m.terms_accepted_at is not None, **st,
    )


def admission_out(m: Member, private: bool = False) -> AdmissionOut:
    """`private`: the health note is for the owner only."""
    return AdmissionOut(
        member_id=m.id, code=m.code, name=m.user.name, phone=m.user.phone, guardian_name=m.guardian_name,
        dob=m.dob, qualification=m.qualification, purpose=m.purpose, preferred_timings=m.preferred_timings,
        address=m.address, gender=m.gender, height_cm=m.height_cm, weight_kg=m.weight_kg, photo=m.photo,
        signature=m.signature, joined_on=m.joined_on, terms_accepted_at=m.terms_accepted_at,
        signed_name=m.signed_name, emergency_contact=m.emergency_contact,
        health_note=m.health_note if private else None,
    )


def membership_out(ms: Membership) -> MembershipOut:
    return MembershipOut(
        id=ms.id, plan_id=ms.plan_id, plan_name=ms.plan.name, start_date=ms.start_date,
        end_date=ms.end_date, amount=ms.amount, list_price=ms.list_price, discount=ms.discount or 0,
        discount_note=ms.discount_note, status=ms.status, created_at=ms.created_at,
        source=ms.source or "app",
    )


def payment_out(p: Payment) -> PaymentOut:
    return PaymentOut(
        id=p.id, member_id=p.member_id, member_name=p.member.user.name, member_code=p.member.code,
        amount=p.amount, method=p.method, utr=p.utr, status=p.status, note=p.note,
        receipt_no=p.receipt_no, plan_name=p.membership.plan.name if p.membership else None,
        list_price=p.membership.list_price if p.membership else None,
        discount=(p.membership.discount or 0) if p.membership else 0,
        discount_note=p.membership.discount_note if p.membership else None,
        created_at=p.created_at, verified_at=p.verified_at, source=p.source or "desk",
        period_start=p.membership.start_date if p.membership else None,
        period_end=p.membership.end_date if p.membership else None,
        can_void=void_blocker(p) is None, void_reason=p.void_reason, voided_at=p.voided_at,
    )


def attendance_out(a: Attendance) -> AttendanceOut:
    return AttendanceOut(
        id=a.id, member_id=a.member_id, member_name=a.member.user.name, member_code=a.member.code,
        day=a.day, check_in_at=a.check_in_at, method=a.method,
    )

