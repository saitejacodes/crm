from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import create_token, current_user, hash_password, require, verify_password, STAFF
from ..config import settings
from ..db import get_db
from ..models import User
from ..schemas import LoginIn, PasswordChange, TokenOut, UserCreate, UserOut, UserUpdate
from ..serializers import user_out
from ..ratelimit import client_ip, login_failures, login_failures_ip
from ..services import require_found

router = APIRouter(prefix="/api", tags=["auth & users"])


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = f"ip:{client_ip(request)}"
    login_failures.check(body.phone)
    login_failures_ip.check(ip)
    # members may share a family phone; the owner/staff login on that number comes first
    user = db.scalars(select(User).where(User.phone == body.phone)
                      .order_by(User.role == "member", User.id)).first()
    if not user or not verify_password(body.password, user.password_hash):
        login_failures.hit(body.phone)
        login_failures_ip.hit(ip)
        raise HTTPException(401, "Wrong phone number or password")
    if not user.is_active:
        raise HTTPException(403, "Your account is disabled. Please contact the gym.")
    if user.role == "member" and not settings.member_app_enabled:
        raise HTTPException(403, "The member app is coming soon. Please contact the front desk.")
    login_failures.clear(body.phone)
    return TokenOut(token=create_token(user), user=user_out(user, check_password=True))


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user_out(user, check_password=True)


@router.post("/auth/password")
def change_password(body: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    if user.role == "member" and body.new_password == user.phone:
        raise HTTPException(400, "Pick a password that isn't your mobile number")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    # every other login ends; this device carries on with a fresh token
    return {"ok": True, "token": create_token(user)}


@router.get("/users", response_model=list[UserOut])
def list_team(role: str | None = None, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    q = select(User).where(User.role.in_(("owner", "staff", "trainer"))).order_by(User.role, User.name)
    if role:
        q = q.where(User.role == role)
    return [user_out(u) for u in db.scalars(q)]


@router.post("/users", response_model=UserOut, status_code=201)
def create_team_member(body: UserCreate, _: User = Depends(require("owner")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.phone == body.phone, User.role != "member")):
        raise HTTPException(409, "This phone number is already used by another login")
    u = User(name=body.name, phone=body.phone, email=body.email,
             password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.commit()
    return user_out(u)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_team_member(user_id: int, body: UserUpdate, owner: User = Depends(require("owner")),
                       db: Session = Depends(get_db)):
    u = require_found(db.get(User, user_id), "User")
    if u.role == "member":
        raise HTTPException(400, "Edit members from the Members page")
    if u.id == owner.id and body.is_active is False:
        raise HTTPException(400, "You can't disable your own account")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "email"}
    if "password" in data:
        u.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        setattr(u, k, v)
    db.commit()
    return user_out(u)
