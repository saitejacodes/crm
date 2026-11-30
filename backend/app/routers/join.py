"""New-member admission form. The owner shows a QR; the person fills the form on their own phone."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import STAFF, hash_password, require
from ..db import get_db
from ..models import Member, User
from ..ratelimit import client_ip, join_submits
from ..schemas import JoinIn
from ..services import JOIN_TTL_SECONDS, get_gym, join_token, join_token_valid, now_utc, today_local, add_member

router = APIRouter(prefix="/api/join", tags=["admission form"])


@router.get("/link")
def join_link(_: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    token, _exp = join_token(get_gym(db).checkin_secret)
    return {"token": token, "expires_in": JOIN_TTL_SECONDS}


@router.get("/check")
def check(token: str, db: Session = Depends(get_db)):
    gym = get_gym(db)
    return {"valid": join_token_valid(gym.checkin_secret, token), "gym_name": gym.gym_name}


@router.post("", status_code=201)
def submit(body: JoinIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    join_submits.check(ip)
    join_submits.hit(ip)
    gym = get_gym(db)
    if not join_token_valid(gym.checkin_secret, body.token):
        raise HTTPException(400, "This form link has expired. Ask the gym to show a new QR code.")
    if not body.agree:
        raise HTTPException(400, "Please accept the terms and conditions")
    if db.scalar(select(User).where(User.phone == body.phone)):
        raise HTTPException(409, "This mobile number is already a member. Please ask at the reception.")
    # first password = mobile number; the app makes them set their own on first login
    u = User(name=body.name, phone=body.phone, password_hash=hash_password(body.phone), role="member")
    db.add(u)
    db.flush()
    m = Member(
        user_id=u.id, joined_on=today_local(), gender=body.gender, dob=body.dob,
        address=body.address, guardian_name=body.guardian_name, qualification=body.qualification,
        purpose=body.purpose, preferred_timings=body.preferred_timings, height_cm=body.height_cm,
        weight_kg=body.weight_kg, photo=body.photo, signature=body.signature, terms_accepted_at=now_utc(),
        source="qr_join",
    )
    add_member(db, m)
    db.commit()
    return {"code": m.code, "name": u.name, "phone": u.phone}
