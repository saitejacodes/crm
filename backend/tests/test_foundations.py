"""Prompt 1: migrations, UTC time, production config guard, member app switch, gap-free counters."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text

from app import manage
from app.config import Settings, production_problems
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Member, Membership, Payment, User
from app.services import (
    financial_year, local_day_bounds, next_number, next_receipt_no, today_local,
)
from conftest import SQLITE, login
from test_flows import add_member, plan_id

IST = Settings().tz


def ist(d: date, hh: int, mm: int) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)


# ---------------- config ----------------

def test_production_refuses_unsafe_settings():
    good = {"ENV": "production", "DATABASE_URL": "postgresql://x", "JWT_SECRET": "f" * 64,
            "CORS_ORIGINS": "https://gym.example.com", "PUBLIC_BASE_URL": "https://gym.example.com"}
    assert production_problems(Settings(good)) == []
    assert production_problems(Settings({**good, "JWT_SECRET": "dev-secret-change-me" + "x" * 20}))  # example value
    assert production_problems(Settings({**good, "JWT_SECRET": "short"}))
    assert production_problems(Settings({k: v for k, v in good.items() if k != "JWT_SECRET"}))  # default
    assert any("SQLite" in p for p in production_problems(Settings({**good, "DATABASE_URL": "sqlite:///x.db"})))
    assert any("CORS" in p for p in production_problems(Settings({**good, "CORS_ORIGINS": " "})))
    assert production_problems(Settings({**good, "ENV": "staging"}))
    # forgot ENV=production but points at a real database: the weak secret is still refused
    assert production_problems(Settings({"DATABASE_URL": "postgresql://x"}))
    # local development on SQLite needs nothing
    assert production_problems(Settings({})) == []


def test_settings_flags_and_owner_password_not_needed_at_startup():
    assert Settings({}).member_app_enabled is False
    assert Settings({"MEMBER_APP_ENABLED": "true"}).member_app_enabled is True
    assert Settings({}).owner_password == ""  # no built-in admin123 any more
    assert manage.password_problem("9000000000", "9000000000")
    assert manage.password_problem("9000000000", "short")
    assert manage.password_problem("9000000000", "admin12345")
    assert manage.password_problem("9000000000", "a-good-owner-pass") is None


# ---------------- migrations ----------------

def _temp_engine(tmp_path, name="m.db"):
    return create_engine(f"sqlite:///{tmp_path / name}")


def test_upgrade_downgrade_upgrade(tmp_path):
    eng = _temp_engine(tmp_path)
    with eng.begin() as conn:
        cfg = manage.alembic_config(conn)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        assert set(inspect(conn).get_table_names()) <= {"alembic_version"}
        command.upgrade(cfg, "head")
        assert "counters" in inspect(conn).get_table_names()


def test_migrations_match_the_models(tmp_path):
    eng = _temp_engine(tmp_path)
    manage.migrate(bind=eng)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_old_create_all_database_is_adopted_and_times_converted(tmp_path):
    """A database made before Alembic keeps its data: it is stamped, then upgraded; times written in
    India time become UTC; numbering continues above the old numbers."""
    eng = _temp_engine(tmp_path)
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0001")
        conn.execute(text("DROP TABLE alembic_version"))  # what an old create_all database looks like
        conn.execute(text("INSERT INTO users (id, name, phone, password_hash, role, is_active, created_at) "
                          "VALUES (7, 'Ravi', '9876543210', 'x', 'member', 1, '2026-11-30 04:30:00')"))
        conn.execute(text("INSERT INTO members (id, user_id, code, joined_on) VALUES (7, 7, 'M0007', '2026-11-01')"))
        conn.execute(text("INSERT INTO payments (id, member_id, amount, method, status, receipt_no, created_at, verified_at) "
                          "VALUES (12, 7, 1000, 'cash', 'verified', 'R2611-00012', '2026-11-30 04:30:00', '2026-11-30 10:00:00')"))
    manage.migrate(bind=eng)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0010"
        assert conn.execute(text("SELECT device_pin, source FROM members WHERE id = 7")).one() == ("7", "desk")
        row = conn.execute(text("SELECT created_at, verified_at FROM payments WHERE id = 12")).one()
        assert str(row.created_at).startswith("2026-11-30 04:30:00")  # was already UTC
        assert str(row.verified_at).startswith("2026-11-30 04:30:00")  # 10:00 IST -> 04:30 UTC
        counters = dict(conn.execute(text("SELECT name, value FROM counters")).all())
    assert counters["member_code"] == 7
    fy = financial_year(today_local())
    assert counters[f"receipt:FY{fy}"] == 12
    # downgrade puts the India-time value back
    with eng.begin() as conn:
        command.downgrade(manage.alembic_config(conn), "0001")
        assert str(conn.execute(text("SELECT verified_at FROM payments")).scalar()).startswith("2026-11-30 10:00:00")


def test_startup_never_writes_to_the_database(tmp_path):
    if not SQLITE:
        pytest.skip("checks the SQLite file")
    engine.dispose()
    db_file = engine.url.database
    if os.path.exists(db_file):
        os.remove(db_file)
    with TestClient(app) as c:  # runs the startup code
        r = c.get("/api/health")  # health only reads: a database that was never set up says so
        assert r.status_code == 503 and r.json()["schema"] == "not_set_up"
    engine.dispose()
    assert not os.path.exists(db_file) or inspect(create_engine(f"sqlite:///{db_file}")).get_table_names() == []


def test_gym_not_set_up_is_a_clear_message(client):
    with SessionLocal() as db:
        db.execute(text("DELETE FROM gym_settings"))
        db.commit()
    r = client.get("/api/public/gym")
    assert r.status_code == 503 and "manage init" in r.json()["detail"]


def test_init_is_safe_to_run_again(client, owner):
    add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    manage.init()
    with SessionLocal() as db:
        assert len(db.scalars(select(User).where(User.role == "owner")).all()) == 1
        assert len(db.scalars(select(Member)).all()) == 1
    assert len(client.get("/api/plans", headers=owner).json()) == 4


# ---------------- time ----------------

def test_local_day_bounds_are_ist_midnights():
    start, end = local_day_bounds(date(2026, 11, 30))
    assert start == datetime(2026, 11, 29, 18, 30, tzinfo=timezone.utc)
    assert end == datetime(2026, 11, 30, 18, 30, tzinfo=timezone.utc)
    assert financial_year(date(2027, 3, 31)) == 2026 and financial_year(date(2027, 4, 1)) == 2027


def _payment(db, member_id, amount, at):
    db.add(Payment(member_id=member_id, amount=amount, method="cash", status="verified",
                   created_at=at, verified_at=at))


def test_money_around_midnight_lands_on_the_gym_day(client, owner):
    """23:50 IST belongs to that day and 00:10 IST to the next, whatever the server clock says."""
    mid = add_member(client, owner)["id"]  # no plan, no payment
    t = today_local()
    with SessionLocal() as db:
        _payment(db, mid, 111, ist(t, 0, 10))  # just after midnight today
        _payment(db, mid, 222, ist(t - timedelta(days=1), 23, 50))  # just before midnight yesterday
        db.commit()
    assert client.get("/api/dashboard", headers=owner).json()["revenue_today"] == 111
    todays = client.get(f"/api/payments?start={t}&end={t}", headers=owner).json()
    assert [p["amount"] for p in todays] == [111]
    yday = t - timedelta(days=1)
    assert [p["amount"] for p in client.get(f"/api/payments?start={yday}&end={yday}", headers=owner).json()] == [222]
    # API sends UTC with an offset; the CSV shows gym time
    assert todays[0]["verified_at"].endswith(("Z", "+00:00"))
    csv = client.get("/api/payments/export.csv", headers=owner).text
    assert f"{t:%d-%m-%Y},00:10" in csv and f"{yday:%d-%m-%Y},23:50" in csv


def test_naive_datetimes_are_refused():
    with SessionLocal() as db:
        db.add(Payment(member_id=1, amount=1, method="cash", status="verified", created_at=datetime(2026, 1, 1)))
        with pytest.raises(Exception, match="naive datetime"):
            db.flush()


# ---------------- member app switch ----------------

def test_member_app_is_off(client, owner):
    add_member(client, owner, phone="9876500001")
    r = client.post("/api/auth/login", json={"phone": "9876500001", "password": "9876500001"})
    assert r.status_code == 403 and "coming soon" in r.json()["detail"] and "token" not in r.json()
    assert client.get("/api/me", headers=owner).json()["detail"] == "Member app coming soon"
    assert client.get("/api/public/gym").json()["member_app"] is False
    # owner features keep working without it
    assert client.get("/api/dashboard", headers=owner).status_code == 200


def test_member_app_can_be_switched_on(client, owner, member_app):
    add_member(client, owner, phone="9876500001")
    h = login(client, "9876500001", "9876500001")
    assert client.get("/api/me", headers=h).status_code == 200
    assert client.get("/api/public/gym").json()["member_app"] is True


# ---------------- counters ----------------

def test_20_confirmations_at_once_get_20_gap_free_receipts(client, owner):
    mid = add_member(client, owner)["id"]
    pid = plan_id(client, owner)
    with SessionLocal() as db:
        ids = []
        for i in range(20):
            ms = Membership(member_id=mid, plan_id=pid, amount=1000, status="pending")
            db.add(ms)
            db.flush()
            p = Payment(member_id=mid, membership_id=ms.id, amount=1000, method="upi", status="pending",
                        utr=f"UTR{i:09d}")
            db.add(p)
            db.flush()
            ids.append(p.id)
        db.commit()
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda i: client.post(f"/api/payments/{i}/verify", headers=owner), ids))
    assert all(r.status_code == 200 for r in results), [r.text for r in results if r.status_code != 200]
    nos = sorted(r.json()["receipt_no"] for r in results)
    prefix = f"R{today_local():%y%m}-"
    assert nos == [f"{prefix}{n:05d}" for n in range(1, 21)]


def test_numbers_are_given_back_on_rollback_and_restart_each_april(client):
    with SessionLocal() as db:
        first = next_number(db, "test")
        db.rollback()
        assert next_number(db, "test") == first  # nothing was saved, so no gap
        db.commit()
        assert next_receipt_no(db, date(2027, 3, 31)).startswith("R2703-")
        assert next_receipt_no(db, date(2027, 4, 1)) == "R2704-00001"  # new financial year
        db.commit()


def test_member_codes_continue_after_old_codes(client, owner):
    a = add_member(client, owner, phone="9876500001")
    with SessionLocal() as db:  # an old row whose code came from its id
        db.execute(text("UPDATE counters SET value = 41 WHERE name = 'member_code'"))
        db.commit()
    b = add_member(client, owner, phone="9876500002")
    assert a["code"] == "M0001" and b["code"] == "M0042"
