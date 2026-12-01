"""Signing in (Prompt 7): the HttpOnly sign-in cookie, short access tokens, ending sign-ins, the database
rate limits, password rules and the owner's recovery code."""
import logging
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text

from app import auth as auth_mod
from app import manage
from app.auth import hash_password, password_problem
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, AuthSession, RateHit, User
from app.services import now_utc
from conftest import login

ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
OWNER = {"phone": "9000000000", "password": "ownerpass"}


def bearer(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


def sign_in(client, phone="9000000000", password="ownerpass", ua=None):
    r = client.post("/api/auth/login", json={"phone": phone, "password": password},
                    headers={"user-agent": ua} if ua else {})
    assert r.status_code == 200, r.text
    return r


def device(app_client=None) -> TestClient:
    """Another phone: its own cookie jar."""
    return TestClient(app)


def age_sessions(hours=13):
    """Make every sign-in's cookie old enough to be swapped on the next refresh."""
    with SessionLocal() as db:
        for s in db.scalars(select(AuthSession)):
            s.rotated_at = now_utc() - timedelta(hours=hours)
        db.commit()


def staff_user(client, owner, phone="9111111111", pw="desk-pass-91"):
    r = client.post("/api/users", headers=owner, json={"name": "Desk", "phone": phone, "password": pw, "role": "staff"})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------- cookie and tokens ----------------

def test_login_sets_httponly_refresh_cookie(client):
    r = sign_in(client, ua=ANDROID)
    c = r.headers["set-cookie"]
    assert c.startswith("sv_refresh=") and "HttpOnly" in c and "samesite=lax" in c.lower()
    assert "Path=/api/auth" in c and "Max-Age=2592000" in c and "Secure" not in c
    assert r.json()["expires_in"] == 3600
    raw = client.cookies.get("sv_refresh")
    with SessionLocal() as db:
        s = db.scalars(select(AuthSession)).one()
        assert s.refresh_hash != raw and s.refresh_hash == auth_mod.refresh_hash(raw)
        assert s.device == "Chrome on Android"


def test_refresh_cookie_is_secure_in_production(client, monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    assert "Secure" in sign_in(client).headers["set-cookie"]


def test_device_labels():
    assert auth_mod.device_label(ANDROID) == "Chrome on Android"
    assert auth_mod.device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) AppleWebKit Version/18.0 Mobile Safari/604.1") == "Safari on iPhone"
    assert auth_mod.device_label("Mozilla/5.0 (Windows NT 10.0) Chrome/131.0 Safari/537.36 Edg/131.0") == "Edge on Windows"
    assert auth_mod.device_label("") == "Unknown device"


def test_refresh_within_12h_keeps_cookie_and_extends_it(client):
    sign_in(client)
    first = client.cookies.get("sv_refresh")
    with SessionLocal() as db:
        s = db.scalars(select(AuthSession)).one()
        s.expires_at = now_utc() + timedelta(days=2)
        db.commit()
    r = client.post("/api/auth/refresh")
    assert r.status_code == 200 and "Max-Age=2592000" in r.headers["set-cookie"]
    assert client.cookies.get("sv_refresh") == first
    with SessionLocal() as db:
        assert db.scalars(select(AuthSession)).one().expires_at > now_utc() + timedelta(days=29)


def test_two_refreshes_racing_never_sign_out(client):
    """Two tabs refresh with the same cookie at the same moment: one swaps it, the other carries on."""
    sign_in(client)
    age_sessions()
    raw = client.cookies.get("sv_refresh")
    h = auth_mod.refresh_hash(raw)
    with SessionLocal() as db1, SessionLocal() as db2:
        s1 = db1.scalars(select(AuthSession)).one()
        s2 = db2.scalars(select(AuthSession)).one()  # both read the row before either writes
        req = type("R", (), {"headers": {}, "client": None})()
        won = auth_mod.rotate_session(db1, s1, req, h)
        db1.commit()
        lost = auth_mod.rotate_session(db2, s2, req, h)
        db2.commit()
    assert won is not None and lost is None
    client.cookies.set("sv_refresh", won, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 200  # the winner's cookie still works


def test_refresh_rotates_cookie_and_gives_new_access_token(client):
    sign_in(client)
    age_sessions()
    first = client.cookies.get("sv_refresh")
    r = client.post("/api/auth/refresh")
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"
    assert client.cookies.get("sv_refresh") != first
    assert client.get("/api/auth/me", headers=bearer(r.json()["token"])).status_code == 200


def test_reused_refresh_within_60s_is_allowed_without_new_cookie(client):
    sign_in(client)
    age_sessions()
    old = client.cookies.get("sv_refresh")
    assert client.post("/api/auth/refresh").status_code == 200
    other_tab = device()
    other_tab.cookies.set("sv_refresh", old, path="/api/auth")
    r = other_tab.post("/api/auth/refresh")
    assert r.status_code == 200 and "set-cookie" not in r.headers


def test_reused_refresh_after_60s_ends_that_sign_in(client):
    tok = sign_in(client).json()["token"]
    age_sessions()
    old = client.cookies.get("sv_refresh")
    assert client.post("/api/auth/refresh").status_code == 200
    with SessionLocal() as db:
        s = db.scalars(select(AuthSession)).one()
        s.rotated_at = now_utc() - timedelta(minutes=5)
        db.commit()
    thief = device()
    thief.cookies.set("sv_refresh", old, path="/api/auth")
    assert thief.post("/api/auth/refresh").status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401


def test_expired_access_token_is_401_then_refresh_works(client):
    body = sign_in(client).json()
    claims = jwt.decode(body["token"], settings.jwt_secret, algorithms=["HS256"])
    claims["exp"] = datetime.now(timezone.utc) - timedelta(seconds=5)
    stale = jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=bearer(stale)).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 200


def test_refresh_without_cookie_is_401_and_clears_cookie(client):
    r = client.post("/api/auth/refresh")
    assert r.status_code == 401 and r.json()["detail"] == "Please sign in again."
    assert "sv_refresh=" in r.headers.get("set-cookie", "")


def test_session_expires_after_session_days(client):
    tok = sign_in(client).json()["token"]
    with SessionLocal() as db:
        db.scalars(select(AuthSession)).one().expires_at = now_utc() - timedelta(seconds=1)
        db.commit()
    assert client.post("/api/auth/refresh").status_code == 401
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401


def test_logout_revokes_only_this_session(client):
    other = device()
    other_tok = other.post("/api/auth/login", json=OWNER).json()["token"]
    sign_in(client)
    assert client.post("/api/auth/logout").json() == {"ok": True}
    assert client.post("/api/auth/refresh").status_code == 401
    assert other.get("/api/auth/me", headers=bearer(other_tok)).status_code == 200
    assert other.post("/api/auth/refresh").status_code == 200


# ---------------- ending sign-ins ----------------

def test_password_change_ends_other_sessions_keeps_this_one(client):
    laptop = device()
    laptop_tok = laptop.post("/api/auth/login", json=OWNER).json()["token"]
    tok = sign_in(client).json()["token"]
    r = client.post("/api/auth/password", headers=bearer(tok), json={"old_password": "ownerpass", "new_password": "new-owner-pass"})
    assert r.status_code == 200
    assert laptop.get("/api/auth/me", headers=bearer(laptop_tok)).status_code == 401
    assert laptop.post("/api/auth/refresh").status_code == 401
    assert client.get("/api/auth/me", headers=bearer(r.json()["token"])).status_code == 200
    assert client.post("/api/auth/refresh").status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "password_change")) == "password_change"


@pytest.mark.parametrize("new,why", [("short1", "at least 8"), ("9000000000", "mobile number"),
                                     ("12345678", "too easy"), ("Password123", "too easy")])
def test_password_change_follows_rules(client, owner, new, why):
    r = client.post("/api/auth/password", headers=owner, json={"old_password": "ownerpass", "new_password": new})
    assert r.status_code == 400 and why in r.json()["detail"]
    r = client.post("/api/auth/password", headers=owner, json={"old_password": "wrong", "new_password": "fine-pass-77"})
    assert r.json()["detail"] == "Current password is wrong."


def test_logout_all_keeps_this_device(client):
    phone = device()
    phone_tok = phone.post("/api/auth/login", json=OWNER).json()["token"]
    tok = sign_in(client).json()["token"]
    r = client.post("/api/auth/logout-all", headers=bearer(tok))
    assert r.status_code == 200
    assert phone.get("/api/auth/me", headers=bearer(phone_tok)).status_code == 401
    assert phone.post("/api/auth/refresh").status_code == 401
    assert client.get("/api/auth/me", headers=bearer(r.json()["token"])).status_code == 200


def test_sessions_list_and_sign_out_one(client, owner):
    phone = device()
    phone.post("/api/auth/login", json=OWNER, headers={"user-agent": ANDROID})
    tok = sign_in(client).json()["token"]
    rows = client.get("/api/auth/sessions", headers=bearer(tok)).json()
    assert sum(r["this_device"] for r in rows) == 1 and any(r["device"] == "Chrome on Android" for r in rows)
    android = next(r for r in rows if r["device"] == "Chrome on Android")
    assert client.delete(f"/api/auth/sessions/{android['id']}", headers=bearer(tok)).json() == {"ok": True}
    assert phone.post("/api/auth/refresh").status_code == 401
    # someone else's sign-in can't be touched
    staff_user(client, owner)
    desk = device()
    desk.post("/api/auth/login", json={"phone": "9111111111", "password": "desk-pass-91"})
    with SessionLocal() as db:
        desk_sid = db.scalar(select(AuthSession.id).join(User, User.id == AuthSession.user_id).where(User.role == "staff"))
    assert client.delete(f"/api/auth/sessions/{desk_sid}", headers=bearer(tok)).status_code == 404


def test_owner_resetting_or_disabling_staff_ends_their_sessions(client, owner):
    u = staff_user(client, owner)
    desk = device()
    h = bearer(desk.post("/api/auth/login", json={"phone": "9111111111", "password": "desk-pass-91"}).json()["token"])
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"password": "short"}).status_code == 400
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"password": "new-desk-pass"}).status_code == 200
    assert desk.get("/api/dashboard", headers=h).status_code == 401
    assert desk.post("/api/auth/refresh").status_code == 401
    h = bearer(desk.post("/api/auth/login", json={"phone": "9111111111", "password": "new-desk-pass"}).json()["token"])
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"is_active": False}).status_code == 200
    assert desk.get("/api/dashboard", headers=h).status_code == 401
    assert desk.post("/api/auth/refresh").status_code == 401


def test_manage_reset_owner_password_ends_sessions(client, monkeypatch):
    tok = sign_in(client).json()["token"]
    monkeypatch.setattr(manage.getpass, "getpass", lambda *_: "reset-owner-77")
    manage.cmd_reset_owner_password()
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401
    sign_in(client, password="reset-owner-77")


def test_old_30_day_tokens_are_refused(client):
    sign_in(client)
    legacy = jwt.encode({"sub": "1", "role": "owner", "pv": "abc", "exp": datetime.now(timezone.utc) + timedelta(days=20)},
                        settings.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=bearer(legacy)).status_code == 401


def test_token_without_sid_or_wrong_typ_is_401(client):
    body = sign_in(client).json()
    claims = jwt.decode(body["token"], settings.jwt_secret, algorithms=["HS256"])
    for bad in ({**claims, "typ": "refresh"}, {k: v for k, v in claims.items() if k != "sid"}, {**claims, "sid": 9999}):
        assert client.get("/api/auth/me", headers=bearer(jwt.encode(bad, settings.jwt_secret, algorithm="HS256"))).status_code == 401


def test_only_10_sessions_kept(client):
    for _ in range(11):
        device().post("/api/auth/login", json=OWNER)
    with SessionLocal() as db:
        active = db.scalars(select(AuthSession).where(AuthSession.revoked_at.is_(None))).all()
        assert len(active) == 10


def test_existing_short_password_still_signs_in(client):
    with SessionLocal() as db:
        db.add(User(name="Old desk", phone="9222222222", password_hash=hash_password("pass12"), role="staff"))
        db.commit()
    sign_in(client, phone="9222222222", password="pass12")


# ---------------- rate limits ----------------

def test_login_locks_after_five_wrong_tries(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json=OWNER)
    assert r.status_code == 429 and r.json()["detail"] == "Too many attempts. Try again in 15 minutes."
    # the count is in the database, so a restarted API still refuses
    with SessionLocal() as db:
        assert db.scalar(select(text("count(*)")).select_from(RateHit).where(RateHit.bucket == "login_phone")) == 5
    assert device().post("/api/auth/login", json=OWNER).status_code == 429
    assert client.post("/api/auth/login", json={"phone": "9111111111", "password": "x"}).status_code == 401


def test_login_ip_limit_is_20(client):
    for i in range(20):
        assert client.post("/api/auth/login", json={"phone": f"90000001{i:02d}", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"phone": "9000000199", "password": "nope"}).status_code == 429


def test_limit_window_passes_and_old_rows_go(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"})
    with SessionLocal() as db:
        for h in db.scalars(select(RateHit)):
            h.at = now_utc() - timedelta(minutes=16)
        db.add(RateHit(bucket="login_phone", key="old", at=now_utc() - timedelta(days=2)))
        db.commit()
    sign_in(client)  # the window has passed
    client.post("/api/auth/login", json={"phone": "9000000001", "password": "nope"})  # a new hit sweeps old rows
    with SessionLocal() as db:
        assert db.scalar(select(RateHit.id).where(RateHit.key == "old")) is None


def test_success_clears_phone_count(client):
    for _ in range(4):
        client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"})
    sign_in(client)
    for _ in range(4):
        assert client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"}).status_code == 401


def test_unknown_phone_and_wrong_password_look_the_same(client, monkeypatch):
    calls = []
    real = auth_mod.verify_password
    monkeypatch.setattr("app.routers.auth.verify_password", lambda p, h: calls.append(1) or real(p, h))
    a = client.post("/api/auth/login", json={"phone": "9555555555", "password": "nope"})
    b = client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json() == {"detail": "Wrong mobile number or password."}
    assert len(calls) == 2  # bcrypt ran for the unknown number too


def test_failed_login_logged_with_masked_phone(client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        client.post("/api/auth/login", json={"phone": "9876543210", "password": "secret-guess"})
    assert "98******10" in caplog.text and "9876543210" not in caplog.text and "secret-guess" not in caplog.text


def test_join_reads_rate_limited(client):
    for _ in range(30):
        assert client.get("/api/public/join/forged").status_code == 410
    assert client.get("/api/public/join/forged").status_code == 429


# ---------------- passwords and recovery ----------------

def test_password_rules():
    assert password_problem("9000000000", "short") == "Use at least 8 characters."
    for same in ("9000000000", "+91 90000 00000", "09000000000", "+91-9000000000"):
        assert password_problem("9000000000", same) == "Don't use your mobile number as the password."
    assert password_problem("9000000000", "MyPassword-Horse") is None  # a real phrase that contains a word
    assert password_problem("9000000000", "gym9000000000x") is None
    for weak in ("12345678", "omsairam", "aaaaaaaaa", "Admin@123", "mypassword1"):
        assert password_problem("9000000000", weak) == "That password is too easy to guess. Pick another."
    assert password_problem("9000000000", "blue-dumbbell-42") is None
    assert manage.password_problem is password_problem  # the command line uses the same rule


def test_owner_set_staff_password_follows_rules(client, owner):
    r = client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9111111111", "password": "pass123", "role": "staff"})
    assert r.status_code == 400 and r.json()["detail"] == "Use at least 8 characters."


def test_recovery_code_made_once_hashed_and_owner_only(client, owner):
    assert client.get("/api/auth/recovery-code", headers=owner).json()["has_code"] is False
    assert client.post("/api/auth/recovery-code", headers=owner, json={"password": "wrong"}).json()["detail"] == "Password is wrong."
    code = client.post("/api/auth/recovery-code", headers=owner, json={"password": "ownerpass"}).json()["code"]
    assert len(code) == 14 and code.count("-") == 2
    assert client.get("/api/auth/recovery-code", headers=owner).json()["has_code"] is True
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.role == "owner"))
        assert u.recovery_code_hash and code.replace("-", "") not in u.recovery_code_hash
        rows = db.scalars(select(AuditLog).where(AuditLog.action == "recovery_code_made")).all()
        assert len(rows) == 1 and code not in str(rows[0].after) and code not in str(rows[0].before)
    staff_user(client, owner)
    desk = login(client, "9111111111", "desk-pass-91")
    assert client.post("/api/auth/recovery-code", headers=desk, json={"password": "desk-pass-91"}).status_code == 403


def test_recover_sets_password_ends_sessions_single_use(client, owner):
    code = client.post("/api/auth/recovery-code", headers=owner, json={"password": "ownerpass"}).json()["code"]
    laptop = device()
    laptop.post("/api/auth/login", json=OWNER)
    r = client.post("/api/auth/recover", json={"phone": "9000000000", "code": code.lower().replace("-", " "), "new_password": "fresh-owner-55"})
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=bearer(r.json()["token"])).status_code == 200
    assert client.get("/api/auth/me", headers=owner).status_code == 401
    assert laptop.post("/api/auth/refresh").status_code == 401
    again = client.post("/api/auth/recover", json={"phone": "9000000000", "code": code, "new_password": "other-owner-66"})
    assert again.status_code == 400
    sign_in(client, password="fresh-owner-55")


def test_recover_same_message_for_staff_unknown_phone_wrong_code(client, owner):
    staff_user(client, owner)
    client.post("/api/auth/recovery-code", headers=owner, json={"password": "ownerpass"})
    texts = {client.post("/api/auth/recover", json={"phone": p, "code": "AAAA-BBBB-CCCC", "new_password": "fresh-owner-55"}).json()["detail"]
             for p in ("9111111111", "9555555555", "9000000000")}
    assert texts == {"That mobile number and recovery code don't match."}


def test_recover_rate_limited_after_5(client):
    for _ in range(5):
        assert client.post("/api/auth/recover", json={"phone": "9000000000", "code": "x", "new_password": "fresh-owner-55"}).status_code == 400
    assert client.post("/api/auth/recover", json={"phone": "9000000000", "code": "x", "new_password": "fresh-owner-55"}).status_code == 429


def test_recover_bad_new_password_keeps_code(client, owner):
    code = client.post("/api/auth/recovery-code", headers=owner, json={"password": "ownerpass"}).json()["code"]
    r = client.post("/api/auth/recover", json={"phone": "9000000000", "code": code, "new_password": "9000000000"})
    assert r.status_code == 400 and "mobile number" in r.json()["detail"]
    assert client.post("/api/auth/recover", json={"phone": "9000000000", "code": code, "new_password": "fresh-owner-55"}).status_code == 200


# ---------------- migration ----------------

def test_migration_0009_up_down_up(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 's.db'}")
    h = hash_password("old-owner-pass")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0008")
        conn.execute(text("INSERT INTO users (id, name, phone, password_hash, role, is_active, created_at) "
                          "VALUES (1, 'Owner', '9000000000', :h, 'owner', 1, '2026-11-30 04:30:00')"), {"h": h})
        command.upgrade(manage.alembic_config(conn), "head")
        assert conn.execute(text("SELECT token_version, password_hash FROM users")).one() == (0, h)
        assert {"auth_sessions", "rate_hits"} <= set(inspect(conn).get_table_names())
        command.downgrade(manage.alembic_config(conn), "0008")
        assert not {"auth_sessions", "rate_hits"} & set(inspect(conn).get_table_names())
        assert "token_version" not in {c["name"] for c in inspect(conn).get_columns("users")}
        assert conn.execute(text("SELECT password_hash FROM users")).scalar() == h
        command.upgrade(manage.alembic_config(conn), "head")


def test_team_changes_are_in_change_history(client, owner):
    u = staff_user(client, owner)
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"password": "fresh-desk-55"}).status_code == 200
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"is_active": False}).status_code == 200
    with SessionLocal() as db:
        rows = list(db.scalars(select(AuditLog).where(AuditLog.entity == "user", AuditLog.entity_id == u["id"])
                               .order_by(AuditLog.id)))
    assert [r.action for r in rows] == ["team_add", "team_password_reset", "team_change"]
    assert "fresh-desk-55" not in str([(r.before, r.after) for r in rows])
    assert rows[2].after == {"is_active": False}
