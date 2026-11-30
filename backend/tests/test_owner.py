"""Owner-side robustness: sessions, money, the Excel export, input limits, the fingerprint machine."""
from datetime import timedelta

from app.config import Settings, production_problems
from app.db import SessionLocal
from app.models import DeviceCommand
from app.services import now_local
from conftest import login
from test_flows import add_member, plan_id, set_upi
from test_offers_device import SN, ack_all, device_cmds


def test_password_change_ends_other_logins(client, owner):
    laptop = login(client, "9000000000", "ownerpass")
    r = client.post("/api/auth/password", headers=owner, json={"old_password": "ownerpass", "new_password": "new-owner-pass"})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=laptop).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_owner_resetting_staff_password_ends_their_login(client, owner):
    u = client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9111111111", "password": "pass123", "role": "staff"}).json()
    staff = login(client, "9111111111", "pass123")
    assert client.patch(f"/api/users/{u['id']}", headers=owner, json={"password": "newpass1"}).status_code == 200
    assert client.get("/api/dashboard", headers=staff).status_code == 401


def test_bad_tokens_are_401_not_500(client):
    for t in ("garbage", "a.b.c", ""):
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code in (401, 403)


def test_cash_blocked_while_upi_payment_waits(client, owner):
    set_upi(client, owner)
    pid = plan_id(client, owner)
    m = add_member(client, owner)
    mh = login(client, "9876543210", "9876543210")
    assert client.post("/api/me/payments", headers=mh, json={"plan_id": pid, "utr": "412345678901"}).status_code == 201
    r = client.post(f"/api/members/{m['id']}/payments", headers=owner, json={"plan_id": pid, "method": "cash"})
    assert r.status_code == 409 and "waiting" in r.json()["detail"]


def test_desk_utr_is_normalised_so_duplicates_are_caught(client, owner):
    pid = plan_id(client, owner)
    a = add_member(client, owner, phone="9876500001")
    b = add_member(client, owner, phone="9876500002")
    assert client.post(f"/api/members/{a['id']}/payments", headers=owner,
                       json={"plan_id": pid, "method": "upi", "utr": "abc 123456"}).status_code == 201
    r = client.post(f"/api/members/{b['id']}/payments", headers=owner, json={"plan_id": pid, "method": "upi", "utr": "ABC123456"})
    assert r.status_code == 409


def test_excel_export_defuses_formulas(client, owner):
    pid = plan_id(client, owner)
    client.post("/api/members", headers=owner, json={"name": "=HYPERLINK(\"http://x\")", "phone": "9876500001",
                                                    "plan_id": pid, "payment_method": "cash"})
    text = client.get("/api/payments/export.csv", headers=owner).content.decode("utf-8")
    assert text.startswith("﻿")
    assert "'=HYPERLINK" in text and ",=HYPERLINK" not in text


def test_long_or_blank_input_is_a_clear_422(client, owner):
    m = add_member(client, owner)
    r = client.patch(f"/api/members/{m['id']}", headers=owner, json={"address": "x" * 301})
    assert r.status_code == 422
    r = client.patch(f"/api/members/{m['id']}", headers=owner, json={"name": " "})
    assert r.status_code == 422
    r = client.post("/api/members", headers=owner, json={"name": "Ravi", "phone": "12345"})
    assert r.status_code == 422 and "10-digit" in r.json()["detail"][0]["msg"]
    assert client.post("/api/auth/password", headers=owner, json={"old_password": "ownerpass", "new_password": "x" * 100}).status_code == 422
    # an empty password box keeps the old password
    assert client.patch(f"/api/members/{m['id']}", headers=owner, json={"password": "", "address": ""}).status_code == 200
    assert login(client, "9876543210", "9876543210")


def test_production_refuses_example_secrets():
    s = Settings()
    s.database_url, s.jwt_secret, s.owner_password = "postgresql://x", "change-me-at-least-32-random-characters", "change-me"
    assert len(production_problems(s)) == 2
    s.jwt_secret, s.owner_password = "f" * 64, "a-strong-owner-pass"
    assert production_problems(s) == []


def test_machine_survives_odd_input(client, owner):
    add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    client.post("/api/devices", headers=owner, json={"serial": SN, "name": "Entrance"})
    huge = "9" * 30
    r = client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=f"{huge}\t2026-01-01 06:00:00\t0\t1\t0\n")
    assert r.status_code == 200
    r = client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content="FP PIN=1\tFID=abc\tTMP=QUJD\n")
    assert r.status_code == 200
    assert client.get("/iclock/getrequest?SN=../../etc").status_code == 422
    assert client.get("/iclock/cdata?SN=" + "A" * 80).status_code == 422


def test_unconfirmed_command_is_sent_again_unless_replaced(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    client.post("/api/devices", headers=owner, json={"serial": SN, "name": "Entrance"})
    first = device_cmds(client)
    assert "USERINFO" in first
    assert device_cmds(client) == "OK"  # nothing new while it is in flight
    with SessionLocal() as db:  # the machine rebooted and never confirmed
        for c in db.query(DeviceCommand):
            c.sent_at = now_local() - timedelta(minutes=11)
        db.commit()
    again = device_cmds(client)
    assert "USERINFO" in again
    ack_all(client, again)
    # an old unconfirmed "add" must not be re-sent once a newer command for the member exists
    client.patch(f"/api/members/{m['id']}", headers=owner, json={"is_active": False})
    with SessionLocal() as db:
        db.add(DeviceCommand(device_id=1, member_id=m["id"], command="DATA DELETE USERINFO PIN=1", status="pending"))
        old = db.query(DeviceCommand).order_by(DeviceCommand.id).first()
        old.status, old.sent_at = "sent", now_local() - timedelta(minutes=11)
        db.commit()
    out = device_cmds(client)
    assert "DELETE" in out and "UPDATE USERINFO" not in out
