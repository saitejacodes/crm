"""Adding a member by QR. The owner shows a QR; the visitor fills the admission form on their own phone;
nothing becomes a member until the owner checks the details, takes the money and approves."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..auth import STAFF, require
from ..config import settings
from ..db import get_db
from ..device import sync_mode
from ..models import JoinRequest, Member, Payment, Plan, User
from ..pricing import quote
from ..ratelimit import client_ip, join_reads, join_submits
from ..routers.members import record_desk_payment
from ..schemas import DeskPaymentIn, JoinApproveIn, JoinRejectIn, JoinSubmitIn
from ..serializers import member_out
from ..services import (
    JOIN_TTL, add_member, new_join_token as new_key, audit, current_terms, get_gym, hash_token, join_state, member_status, new_join_token,
    now_utc, plan_end, require_found, to_local, today_local,
)

router = APIRouter(tags=["join by QR"])

GONE = "This link has expired. Please ask at the reception for a new QR."
FIELDS = ("name", "phone", "gender", "dob", "guardian_name", "address", "height_cm", "weight_kg", "qualification",
          "purpose", "preferred_timings", "emergency_contact_name", "emergency_contact_phone", "preferred_plan_id",
          "utr", "health_note")


def _fmt(d) -> str:
    return f"{d:%d %b %Y}"


def _seconds_left(jr: JoinRequest) -> int:
    return max(0, int((jr.expires_at - now_utc()).total_seconds())) if jr.status == "open" else 0


def warnings(db: Session, jr: JoinRequest) -> dict:
    """Things the owner should look at before approving. None of them block."""
    w: dict = {}
    if jr.phone:
        same = db.scalars(select(Member).join(Member.user).where(User.phone == jr.phone).order_by(Member.id)).all()
        if same:
            w["phone_match"] = [{"member_id": m.id, "code": m.code, "name": m.user.name,
                                 "status": member_status(m)["status"], "end_date": member_status(m)["end_date"]}
                                for m in same]
    if jr.utr:
        p = db.scalar(select(Payment).where(Payment.utr == jr.utr))
        if p is not None:
            w["utr_used"] = f"This transaction ID was already used for {p.member.user.name} on {_fmt(to_local(p.created_at))}."
    if jr.signed_name and jr.name and " ".join(jr.signed_name.lower().split()) != " ".join(jr.name.lower().split()):
        w["name_vs_signature"] = f"Signed as \"{jr.signed_name}\", but the name is \"{jr.name}\"."
    return w


def jr_out(db: Session, jr: JoinRequest) -> dict:
    out = {k: getattr(jr, k) for k in FIELDS}
    out.update(id=jr.id, request_no=jr.id, state=join_state(jr), seconds_left=_seconds_left(jr), edits=jr.edits,
               opened=jr.opened_at is not None,
               created_at=jr.created_at, expires_at=jr.expires_at, submitted_at=jr.submitted_at,
               decided_at=jr.decided_at, member_id=jr.member_id, reject_reason=jr.reject_reason,
               signed_name=jr.signed_name, terms_version_id=jr.terms_version_id,
               preferred_plan=jr.preferred_plan.name if jr.preferred_plan else None,
               warnings=warnings(db, jr) if jr.status == "submitted" else {})
    return out


def _get(db: Session, jr_id: int) -> JoinRequest:
    return require_found(db.get(JoinRequest, jr_id), "Request")


# ---------------- owner ----------------

@router.post("/api/join-requests", status_code=201)
def create(user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    now = now_utc()
    # a new QR replaces this person's QR that nobody has opened yet; a visitor already typing keeps their link
    for old in db.scalars(select(JoinRequest).where(JoinRequest.created_by == user.id, JoinRequest.status == "open",
                                                    JoinRequest.opened_at.is_(None))):
        old.status = "cancelled"
    # links nobody filled in are kept a week, then deleted (they hold no personal details)
    db.execute(delete(JoinRequest).where(JoinRequest.submitted_at.is_(None),
                                         JoinRequest.status.in_(("open", "cancelled")),
                                         JoinRequest.created_at < now - timedelta(days=7)))
    token, h = new_join_token()
    jr = JoinRequest(token_hash=h, created_by=user.id, created_at=now, expires_at=now + JOIN_TTL, status="open")
    db.add(jr)
    db.commit()
    path = f"/join/{token}"
    # the QR must open the real site, even when the owner made it on a preview or local address
    url = settings.public_base_url + path if settings.public_base_url else None
    return {"id": jr.id, "token": token, "path": path, "url": url, "expires_at": jr.expires_at,
            "seconds_left": _seconds_left(jr)}


@router.get("/api/join-requests")
def list_requests(status: str | None = None, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    stmt = select(JoinRequest).order_by(JoinRequest.submitted_at.desc().nulls_last(), JoinRequest.id.desc())
    if status:
        stmt = stmt.where(JoinRequest.status == status)
    else:
        stmt = stmt.where(JoinRequest.submitted_at.is_not(None))
    return [jr_out(db, jr) for jr in db.scalars(stmt.limit(100))]


def _form_info(db: Session) -> dict:
    """Plans (with today's offers) and the current rules: what the form shows."""
    gym = get_gym(db)
    t = today_local()
    plans = []
    for p in db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.duration_days)):
        q = quote(db, p, None, t)
        plans.append({"id": p.id, "name": p.name, "duration_days": p.duration_days,
                      "duration_months": p.duration_months, "price": p.price,
                      "offer_price": q.price if q.price != p.price else None, "offer_name": q.offer_name})
    terms = current_terms(db)
    return {"gym_name": gym.gym_name, "logo": "/logo.png", "timings": gym.timings, "plans": plans,
            "terms": {"version": terms.id, "text": terms.text}}


@router.get("/api/join-requests/form")
def owner_form(_: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    return _form_info(db)


def _save_form(db: Session, jr: JoinRequest, body: JoinSubmitIn) -> None:
    terms = current_terms(db)
    if body.terms_version != terms.id:
        raise HTTPException(409, "The rules were just updated. Please read them again.")
    if body.preferred_plan_id is not None and not db.scalar(
            select(Plan.id).where(Plan.id == body.preferred_plan_id, Plan.is_active.is_(True))):
        raise HTTPException(400, "Pick one of the plans shown.")
    for k in FIELDS:
        setattr(jr, k, getattr(body, k))
    jr.signed_name, jr.terms_version_id, jr.terms_accepted_at = body.signed_name, terms.id, now_utc()
    jr.edits = (jr.edits or 0) + 1


@router.post("/api/join-requests/{jr_id}/fill")
def owner_fill(jr_id: int, body: JoinSubmitIn, user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """No smartphone: the owner types the paper form in. Works even after the QR's 20 minutes."""
    jr = db.scalar(select(JoinRequest).where(JoinRequest.id == jr_id).with_for_update())
    require_found(jr, "Request")
    if jr.status not in ("open", "submitted"):
        raise HTTPException(409, "Already decided.")
    _save_form(db, jr, body)
    if jr.status == "open":
        jr.status, jr.submitted_at = "submitted", now_utc()
    db.commit()
    return jr_out(db, jr)


@router.get("/api/join-requests/{jr_id}")
def get_request(jr_id: int, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    return jr_out(db, _get(db, jr_id))


@router.post("/api/join-requests/{jr_id}/approve")
def approve(jr_id: int, body: JoinApproveIn, user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    """One transaction: the member (or the renewal), the payment, the receipt, the machine queue and the
    audit row are all saved together or not at all."""
    jr = db.scalar(select(JoinRequest).where(JoinRequest.id == jr_id).with_for_update())
    require_found(jr, "Request")
    if jr.status != "submitted":
        raise HTTPException(409, "Already decided." if jr.status != "open" else "They haven't sent the form yet.")
    if body.edits is not None and body.edits != jr.edits:
        raise HTTPException(409, "They changed their details just now. Check them again before approving.")
    submitted = {k: getattr(jr, k) for k in FIELDS}
    if body.fields:
        for k, v in body.fields.model_dump(exclude_unset=True).items():
            if v is None and k in ("name", "phone", "gender"):
                continue
            setattr(jr, k, v)
    t = today_local()
    start = body.start_date or t
    if not t - timedelta(days=31) <= start <= t:
        raise HTTPException(400, "Pick a date in the last month.")
    plan = require_found(db.get(Plan, body.plan_id), "Plan")
    renewed = body.renew_member_id is not None
    if not renewed and plan_end(plan, start) < t:
        raise HTTPException(400, "From that date this plan would already be over. Pick a later start date.")
    if renewed:
        m = require_found(db.get(Member, body.renew_member_id), "Member")
        if not m.user.is_active:
            raise HTTPException(400, f"{m.user.name} is marked as left. Bring them back first.")
    else:
        u = User(name=jr.name, phone=jr.phone, password_hash="!", role="member")  # "!" never matches: no login yet
        db.add(u)
        db.flush()
        emergency = ", ".join(x for x in (jr.emergency_contact_name, jr.emergency_contact_phone) if x) or None
        m = Member(user_id=u.id, joined_on=start, source="qr_join", gender=jr.gender, dob=jr.dob,
                   address=jr.address, guardian_name=jr.guardian_name, qualification=jr.qualification,
                   purpose=jr.purpose, preferred_timings=jr.preferred_timings, height_cm=jr.height_cm,
                   weight_kg=jr.weight_kg, emergency_contact=emergency and emergency[:100],
                   health_note=jr.health_note)
        m.user = u
        add_member(db, m)
    # they agreed to these rules on their phone, either way
    m.signed_name, m.terms_version_id, m.terms_accepted_at = jr.signed_name, jr.terms_version_id, jr.terms_accepted_at
    db.flush()
    # the owner's field wins, even when they cleared it; otherwise the ID the visitor typed
    utr = body.utr if "utr" in body.model_fields_set else (jr.utr if body.method == "upi" else None)
    pay = record_desk_payment(
        db, m, DeskPaymentIn(plan_id=plan.id, method=body.method, utr=utr, amount=body.custom_amount,
                             discount_reason=body.reason), user, start=None if renewed else start,
        source="join")
    jr.status, jr.decided_by, jr.decided_at, jr.member_id = "approved", user.id, now_utc(), m.id
    db.flush()
    db.refresh(m)
    st = member_status(m)
    audit(db, user, "join_approve", "join_request", jr.id, submitted,
          {"member_id": m.id, "code": m.code, "plan": plan.name, "amount": pay.amount, "method": body.method,
           "pin": m.device_pin, "renewed": renewed})
    db.commit()
    return {"member": member_out(m, get_gym(db).expiry_alert_days), "receipt_no": pay.receipt_no,
            "machine_user_id": m.device_pin, "sync_mode": sync_mode(db), "valid_till": st["end_date"],
            "amount": pay.amount, "renewed": renewed}


@router.post("/api/join-requests/{jr_id}/reject")
def reject(jr_id: int, body: JoinRejectIn, user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    jr = require_found(db.scalar(select(JoinRequest).where(JoinRequest.id == jr_id).with_for_update()), "Request")
    if jr.status != "submitted":
        raise HTTPException(409, "Already decided." if jr.status != "open" else "They haven't sent the form yet.")
    jr.status, jr.decided_by, jr.decided_at, jr.reject_reason = "rejected", user.id, now_utc(), body.reason
    audit(db, user, "join_reject", "join_request", jr.id, None, {"name": jr.name}, body.reason)
    db.commit()
    return jr_out(db, jr)


@router.post("/api/join-requests/{jr_id}/cancel")
def cancel(jr_id: int, user: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    jr = require_found(db.scalar(select(JoinRequest).where(JoinRequest.id == jr_id).with_for_update()), "Request")
    if jr.status != "open":
        raise HTTPException(409, "They already sent the form. Approve or reject it instead.")
    jr.status = "cancelled"
    audit(db, user, "join_cancel", "join_request", jr.id)
    db.commit()
    return {"ok": True}


# ---------------- public: the visitor's phone ----------------

def _by_token(db: Session, token: str, lock: bool = False) -> JoinRequest:
    stmt = select(JoinRequest).where(JoinRequest.token_hash == hash_token(token))
    jr = db.scalar(stmt.with_for_update() if lock else stmt) if len(token) < 100 else None
    if jr is None or join_state(jr) not in ("open", "submitted"):
        raise HTTPException(410, GONE)
    return jr


@router.get("/api/public/join/{token}")
def public_form(token: str, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    join_reads.check(db, ip)
    join_reads.hit(db, ip)
    jr = _by_token(db, token)
    if jr.status == "open" and jr.opened_at is None:
        # their 20 minutes start when they open it (at most 40 minutes after the QR was made)
        now = now_utc()
        jr.opened_at = now
        jr.expires_at = max(jr.expires_at, min(now + JOIN_TTL, jr.created_at + 2 * JOIN_TTL))
        db.commit()
    return {**_form_info(db), "state": join_state(jr), "expires_at": jr.expires_at, "seconds_left": _seconds_left(jr)}


@router.post("/api/public/join/{token}")
def public_submit(token: str, body: JoinSubmitIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    join_submits.check(db, ip)
    join_submits.hit(db, ip)
    jr = _by_token(db, token, lock=True)
    key = None
    if jr.status == "submitted":
        # only the person who sent it may edit it; a second person on the same QR is told to get their own
        if not body.edit_key or jr.edit_key_hash != hash_token(body.edit_key):
            raise HTTPException(410, GONE)
    _save_form(db, jr, body)
    jr.client_ip, jr.user_agent = ip[:45], (request.headers.get("user-agent") or "")[:200]
    if jr.status == "open":
        key, jr.edit_key_hash = new_key()
        jr.status, jr.submitted_at = "submitted", now_utc()
    db.commit()
    return {"request_no": jr.id, "first_name": jr.name.split()[0], "edit_key": key or body.edit_key}
