import logging
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    COOKIE, STAFF, clear_refresh_cookie, create_access_token, current_session_id, current_user, end_all_sessions,
    hash_password, password_problem, refresh_hash, require, rotate_session, set_refresh_cookie, start_session,
    verify_password,
)
from ..config import settings
from ..db import get_db
from ..models import AuthSession, User, now_utc
from ..ratelimit import client_ip, login_ip, login_phone, recover_phone
from ..schemas import (
    LoginIn, PasswordChange, RecoverIn, RecoveryCodeIn, TokenOut, UserCreate, UserOut, UserUpdate,
)
from ..serializers import user_out
from ..services import audit, require_found

router = APIRouter(prefix="/api", tags=["auth & users"])
log = logging.getLogger("app.auth")

# checked when the number isn't known, so a wrong number takes as long as a wrong password
DUMMY_HASH = hash_password(secrets.token_hex(8))
SIGN_IN_AGAIN = "Please sign in again."
CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
REUSE_GRACE = timedelta(seconds=60)
# The cookie is swapped for a new one at most this often. Between swaps the same cookie is renewed. Fewer swaps
# mean fewer chances that a reply lost on a weak connection leaves the phone with a cookie we've moved past.
ROTATE_AFTER = timedelta(hours=12)


def mask(phone: str) -> str:
    return phone[:2] + "*" * max(0, len(phone) - 4) + phone[-2:] if len(phone) > 4 else "****"


def _token_out(user: User, sid: int) -> TokenOut:
    return TokenOut(token=create_access_token(user, sid), user=user_out(user, check_password=True),
                    expires_in=settings.access_minutes * 60)


def _can_use_app(user: User) -> bool:
    return user.is_active and (user.role != "member" or settings.member_app_enabled)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    login_phone.check(db, body.phone)
    login_ip.check(db, ip)
    # members may share a family phone; the owner/staff login on that number comes first
    user = db.scalars(select(User).where(User.phone == body.phone)
                      .order_by(User.role == "member", User.id)).first()
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        login_phone.hit(db, body.phone)
        login_ip.hit(db, ip)
        log.warning("Failed sign-in for %s from %s", mask(body.phone), ip)
        raise HTTPException(401, "Wrong mobile number or password.")
    if not user.is_active:
        raise HTTPException(403, "Your account is disabled. Please contact the gym.")
    if user.role == "member" and not settings.member_app_enabled:
        raise HTTPException(403, "The member app is coming soon. Please contact the front desk.")
    login_phone.clear(db, body.phone)
    s, raw = start_session(db, user, request)
    db.commit()
    set_refresh_cookie(response, raw)
    return _token_out(user, s.id)


@router.post("/auth/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """Swap the sign-in cookie for a fresh access token (and a fresh cookie)."""
    def refuse():
        clear_refresh_cookie(response)
        db.commit()
        # an HTTPException response is built separately, so the cookie clearing travels with it
        raise HTTPException(401, SIGN_IN_AGAIN, headers={"set-cookie": response.headers.get("set-cookie", "")})

    raw = request.cookies.get(COOKIE)
    if not raw:
        refuse()
    h, now = refresh_hash(raw), now_utc()
    s = db.scalar(select(AuthSession).where(AuthSession.refresh_hash == h))
    reused = False
    if s is None:
        s = db.scalar(select(AuthSession).where(AuthSession.prev_hash == h))
        if s is None:
            refuse()
        reused = True
    if s.revoked_at is not None or s.expires_at <= now:
        refuse()
    user = db.get(User, s.user_id)
    if user is None or not _can_use_app(user):
        refuse()
    if reused:
        if now - s.rotated_at <= REUSE_GRACE:
            # two tabs refreshed at once: the other already has the new cookie
            return _token_out(user, s.id)
        s.revoked_at, s.revoke_reason = now, "reused"
        log.warning("An old sign-in cookie was used again for user %s; that sign-in was ended.", user.id)
        refuse()
    if now - s.rotated_at < ROTATE_AFTER:
        s.last_used_at, s.expires_at = now, now + timedelta(days=settings.session_days)
        db.commit()
        set_refresh_cookie(response, raw)  # same cookie, 30 more days
        return _token_out(user, s.id)
    new_raw = rotate_session(db, s, request, h)
    db.commit()
    if new_raw is not None:  # None: another tab swapped it a moment ago and its reply carries the new cookie
        set_refresh_cookie(response, new_raw)
    return _token_out(user, s.id)


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(COOKIE)
    if raw:
        h = refresh_hash(raw)
        s = db.scalar(select(AuthSession).where(AuthSession.refresh_hash == h)) or \
            db.scalar(select(AuthSession).where(AuthSession.prev_hash == h))
        if s is not None and s.revoked_at is None:
            s.revoked_at, s.revoke_reason = now_utc(), "logout"
            db.commit()
    clear_refresh_cookie(response)
    return {"ok": True}


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user_out(user, check_password=True)


@router.post("/auth/password")
def change_password(body: PasswordChange, user: User = Depends(current_user),
                    sid: int = Depends(current_session_id), db: Session = Depends(get_db)):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong.")
    if problem := password_problem(user.phone, body.new_password):
        raise HTTPException(400, problem)
    user.password_hash = hash_password(body.new_password)
    end_all_sessions(db, user, "password_changed", keep_sid=sid)
    audit(db, user, "password_change", "user", user.id)
    db.commit()
    # every other sign-in ends; this device carries on with a fresh token
    return {"ok": True, "token": create_access_token(user, sid)}


@router.get("/auth/sessions")
def my_sessions(user: User = Depends(current_user), sid: int = Depends(current_session_id),
                db: Session = Depends(get_db)):
    now = now_utc()
    rows = db.scalars(select(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)
        .order_by(AuthSession.last_used_at.desc(), AuthSession.id.desc()))
    return [{"id": s.id, "device": s.device, "created_at": s.created_at, "last_used_at": s.last_used_at,
             "this_device": s.id == sid} for s in rows]


@router.delete("/auth/sessions/{session_id}")
def sign_out_one(session_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(AuthSession, session_id)
    if s is None or s.user_id != user.id or s.revoked_at is not None or s.expires_at <= now_utc():
        raise HTTPException(404, "That sign-in was not found.")
    s.revoked_at, s.revoke_reason = now_utc(), "signed_out_remote"
    db.commit()
    return {"ok": True}


@router.post("/auth/logout-all")
def logout_all(user: User = Depends(current_user), sid: int = Depends(current_session_id),
               db: Session = Depends(get_db)):
    end_all_sessions(db, user, "logout_all", keep_sid=sid)
    audit(db, user, "logout_all", "user", user.id)
    db.commit()
    return {"ok": True, "token": create_access_token(user, sid)}


@router.get("/auth/recovery-code")
def recovery_code_state(owner: User = Depends(require("owner"))):
    return {"has_code": owner.recovery_code_hash is not None, "made_at": owner.recovery_code_at}


def _norm_code(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


@router.post("/auth/recovery-code")
def make_recovery_code(body: RecoveryCodeIn, owner: User = Depends(require("owner")), db: Session = Depends(get_db)):
    """A one-time code the owner writes down; with it he can set a new password from the sign-in page."""
    if not verify_password(body.password, owner.password_hash):
        raise HTTPException(400, "Password is wrong.")
    raw = "".join(secrets.choice(CODE_LETTERS) for _ in range(12))
    owner.recovery_code_hash = hash_password(raw)
    owner.recovery_code_at = now_utc()
    audit(db, owner, "recovery_code_made", "user", owner.id)  # never the code itself
    db.commit()
    return {"code": f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"}


@router.post("/auth/recover", response_model=TokenOut)
def recover(body: RecoverIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    recover_phone.check(db, body.phone)
    login_ip.check(db, ip)
    owner = db.scalar(select(User).where(User.phone == body.phone, User.role == "owner"))
    code_hash = owner.recovery_code_hash if owner is not None else None
    ok = verify_password(_norm_code(body.code), code_hash or DUMMY_HASH)
    if owner is None or code_hash is None or not ok or not owner.is_active:
        recover_phone.hit(db, body.phone)
        login_ip.hit(db, ip)
        log.warning("Failed password recovery for %s from %s", mask(body.phone), ip)
        raise HTTPException(400, "That mobile number and recovery code don't match.")
    if problem := password_problem(owner.phone, body.new_password):
        raise HTTPException(400, problem)  # the code still works
    owner.password_hash = hash_password(body.new_password)
    end_all_sessions(db, owner, "recovered")
    owner.recovery_code_hash = owner.recovery_code_at = None
    audit(db, owner, "password_recovered", "user", owner.id)
    recover_phone.clear(db, body.phone)
    s, raw = start_session(db, owner, request)
    db.commit()
    set_refresh_cookie(response, raw)
    return _token_out(owner, s.id)


# ---------------- the team (owner) ----------------

@router.get("/users", response_model=list[UserOut])
def list_team(role: str | None = None, _: User = Depends(require(*STAFF)), db: Session = Depends(get_db)):
    q = select(User).where(User.role.in_(("owner", "staff", "trainer"))).order_by(User.role, User.name)
    if role:
        q = q.where(User.role == role)
    return [user_out(u) for u in db.scalars(q)]


@router.post("/users", response_model=UserOut, status_code=201)
def create_team_member(body: UserCreate, owner: User = Depends(require("owner")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.phone == body.phone, User.role != "member")):
        raise HTTPException(409, "This phone number is already used by another login")
    if problem := password_problem(body.phone, body.password):
        raise HTTPException(400, problem)
    u = User(name=body.name, phone=body.phone, email=body.email,
             password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.flush()
    audit(db, owner, "team_add", "user", u.id, None, {"name": u.name, "role": u.role})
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
    was_active = u.is_active
    if "password" in data:
        pw = data.pop("password")
        if problem := password_problem(u.phone, pw):
            raise HTTPException(400, problem)
        u.password_hash = hash_password(pw)
        end_all_sessions(db, u, "reset_by_owner")
        audit(db, owner, "team_password_reset", "user", u.id)  # never the password itself
    before = {k: getattr(u, k) for k in data}
    for k, v in data.items():
        setattr(u, k, v)
    if was_active and not u.is_active:
        end_all_sessions(db, u, "disabled")
    if data and before != data:
        audit(db, owner, "team_change", "user", u.id, before, data)
    db.commit()
    return user_out(u)
