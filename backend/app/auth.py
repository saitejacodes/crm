"""Passwords, sign-in sessions and the access token.

A sign-in is a row in auth_sessions. The browser keeps its secret in an HttpOnly cookie (`sv_refresh`, sent
only to /api/auth) and swaps it for a short access token, kept in the page's memory and sent as
`Authorization: Bearer`. Changing a password or switching an account off raises `token_version` and ends
every sign-in at once."""
import hashlib
import re
import secrets
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from .config import settings
from .ratelimit import client_ip
from .db import get_db
from .models import AuthSession, User, now_utc

bearer = HTTPBearer(auto_error=False)
COOKIE = "sv_refresh"
COOKIE_PATH = "/api/auth"
MAX_SESSIONS = 10


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


# passwords people pick first; checked lowercased
COMMON = {
    "12345678", "123456789", "1234567890", "0123456789", "password", "password1", "password12", "password123",
    "passw0rd", "qwerty12", "qwerty123", "qwertyuiop", "iloveyou", "iloveyou1", "11111111", "00000000",
    "99999999", "88888888", "12121212", "87654321", "abcd1234", "abc12345", "abcdefgh", "admin123", "admin@123",
    "welcome1", "welcome123", "welcome@123", "gym12345", "gym@1234", "gym@12345", "fitness1", "fitness123",
    "india123", "india@123", "sairam123", "omsairam", "jaihind1", "9999999999", "letmein1", "trustno1",
}


WEAK_WORDS = {"password", "mypassword", "passw", "qwerty", "qwertyuiop", "admin", "welcome", "gym", "fitness",
              "india", "sairam", "omsairam", "iloveyou", "letmein", "abc", "abcd", "abcdefgh", "changeme"}


def password_problem(phone: str, password: str) -> str | None:
    """The rule every new password must pass (app and `manage`). None when it's fine."""
    if len(password) < 8:
        return "Use at least 8 characters."
    digits = re.sub(r"\D", "", password)
    # the number itself, also written +91 98765 43210 or 098765-43210
    if phone and digits.endswith(phone[-10:]) and not re.sub(r"[\d\s+()-]", "", password):
        return "Don't use your mobile number as the password."
    low = password.lower()
    word = re.sub(r"[^a-z]", "", low)  # "Admin@123" -> "admin"; "MyPassword-Horse" stays a real phrase
    if low in COMMON or word in WEAK_WORDS or "123456" in low or len(set(password)) == 1:
        return "That password is too easy to guess. Pick another."
    return None


# ---------------- access token ----------------

def create_access_token(user: User, sid: int) -> str:
    now = now_utc()
    payload = {"sub": str(user.id), "sid": sid, "tv": user.token_version, "role": user.role, "typ": "access",
               "iat": now, "exp": now + timedelta(minutes=settings.access_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def _expired() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, please log in again")


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=["HS256"],
                             options={"require": ["exp", "sub", "sid", "tv"]})
        user_id, sid, tv = int(payload["sub"]), int(payload["sid"]), int(payload["tv"])
        if payload.get("typ") != "access":
            raise ValueError
    except (jwt.PyJWTError, ValueError, TypeError):
        raise _expired()
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account disabled")
    if tv != user.token_version:
        raise _expired()  # password changed or every sign-in was ended
    s = db.get(AuthSession, sid)
    if s is None or s.user_id != user.id or s.revoked_at is not None or s.expires_at <= now_utc():
        raise _expired()
    request.state.session_id = sid
    return user


def current_session_id(request: Request, _: User = Depends(current_user)) -> int:
    return request.state.session_id


def require(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have access to this")
        return user
    dep.roles = roles  # read by the route-role test
    return dep


STAFF = ("owner", "staff")
STAFF_TRAINER = ("owner", "staff", "trainer")


# ---------------- sessions ----------------

def refresh_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_refresh() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, refresh_hash(raw)


def device_label(ua: str | None) -> str:
    """"Chrome on Android", from the browser's user agent. Good enough to tell phones apart."""
    ua = ua or ""
    browser = ("Edge" if "Edg/" in ua else "Samsung Internet" if "SamsungBrowser" in ua
               else "Chrome" if ("Chrome/" in ua or "CriOS" in ua) else "Firefox" if ("Firefox/" in ua or "FxiOS" in ua)
               else "Safari" if "Safari/" in ua else "")
    os_ = ("Android" if "Android" in ua else "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua
           else "Windows" if "Windows" in ua else "Mac" if "Macintosh" in ua else "Linux" if "Linux" in ua else "")
    if not browser and not os_:
        return "Unknown device"
    return f"{browser or 'Browser'} on {os_ or 'a computer'}"


def _client(request: Request) -> tuple[str | None, str | None]:
    ua = (request.headers.get("user-agent") or "")[:200] or None
    ip = client_ip(request)[:45] if request.client or settings.trusted_proxy_header else None
    return ua, ip


def start_session(db: Session, user: User, request: Request) -> tuple[AuthSession, str]:
    now = now_utc()
    raw, h = new_refresh()
    ua, ip = _client(request)
    s = AuthSession(user_id=user.id, refresh_hash=h, device=device_label(ua), user_agent=ua, ip=ip,
                    created_at=now, last_used_at=now, rotated_at=now,
                    expires_at=now + timedelta(days=settings.session_days))
    db.add(s)
    db.flush()
    active = list(db.scalars(select(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)
        .order_by(AuthSession.last_used_at.desc(), AuthSession.id.desc())))
    for old in active[MAX_SESSIONS:]:
        old.revoked_at, old.revoke_reason = now, "too_many"
    old_cut = now - timedelta(days=90)
    db.execute(delete(AuthSession).where(or_(AuthSession.revoked_at < old_cut, AuthSession.expires_at < old_cut)))
    return s, raw


def rotate_session(db: Session, s: AuthSession, request: Request, old_hash: str) -> str | None:
    """Swap the sign-in cookie for a new one. Only one of two requests racing with the same cookie wins;
    the other gets None (its tab carries on with the cookie the winner set)."""
    now = now_utc()
    raw, h = new_refresh()
    ua, ip = _client(request)
    done = db.execute(update(AuthSession).where(AuthSession.id == s.id, AuthSession.refresh_hash == old_hash)
                      .values(prev_hash=old_hash, refresh_hash=h, rotated_at=now, last_used_at=now,
                              expires_at=now + timedelta(days=settings.session_days), user_agent=ua, ip=ip))
    return raw if done.rowcount == 1 else None


def end_all_sessions(db: Session, user: User, reason: str, keep_sid: int | None = None) -> None:
    """Every sign-in of this person ends (except `keep_sid`, the device that asked)."""
    user.token_version = (user.token_version or 0) + 1
    q = update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    if keep_sid is not None:
        q = q.where(AuthSession.id != keep_sid)
    db.execute(q.values(revoked_at=now_utc(), revoke_reason=reason))


def set_refresh_cookie(resp: Response, raw: str) -> None:
    resp.set_cookie(COOKIE, raw, max_age=settings.session_days * 86400, httponly=True,
                    secure=settings.cookie_secure, samesite="lax", path=COOKIE_PATH)


def clear_refresh_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, secure=settings.cookie_secure, samesite="lax")
