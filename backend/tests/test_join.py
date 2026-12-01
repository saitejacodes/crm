"""Adding a member by QR: the visitor fills the form on their phone, the owner approves."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import services
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, DeviceCommand, JoinRequest, Member, Membership, Payment, User
from conftest import login, set_sync_mode
from test_flows import add_member, plan_id
from test_offers_device import SN, add_read_machine, device_cmds

T = services.today_local()


def form(terms_version=1, **over):
    return {"name": "Sai Teja", "guardian_name": "Ramesh", "dob": "2000-05-14", "gender": "male",
            "phone": "9876500001", "address": "Plot 12, Vinayaka Hills, Almasguda", "height_cm": 172,
            "weight_kg": 78, "qualification": "B.Tech", "purpose": "Weight loss", "preferred_timings": "Morning",
            "emergency_contact_name": "Ramesh", "emergency_contact_phone": "9876500009", "utr": "",
            "health_note": "Knee pain", "agree": True, "signed_name": "Sai Teja", "terms_version": terms_version,
            **over}


def new_qr(client, owner):
    r = client.post("/api/join-requests", headers=owner)
    assert r.status_code == 201, r.text
    return r.json()


def submitted(client, owner, **over):
    q = new_qr(client, owner)
    r = client.post(f"/api/public/join/{q['token']}", json=form(**over))
    assert r.status_code == 200, r.text
    return q


def approve(client, owner, jr_id, **body):
    return client.post(f"/api/join-requests/{jr_id}/approve", headers=owner,
                       json={"plan_id": plan_id(client, owner), "method": "cash", **body})


def audits(action):
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


def test_token_is_random_hashed_single_use(client, owner):
    q = submitted(client, owner)
    with SessionLocal() as db:
        jr = db.get(JoinRequest, q["id"])
        assert jr.token_hash == services.hash_token(q["token"]) and q["token"] not in jr.token_hash
    assert approve(client, owner, q["id"]).status_code == 200
    assert client.get(f"/api/public/join/{q['token']}").status_code == 410
    assert client.post(f"/api/public/join/{q['token']}", json=form()).status_code == 410


def test_link_expires_after_20_minutes(client, owner, monkeypatch):
    q = new_qr(client, owner)
    assert client.get(f"/api/public/join/{q['token']}").json()["state"] == "open"
    later = services.now_utc() + timedelta(minutes=21)
    monkeypatch.setattr(services, "now_utc", lambda: later)
    monkeypatch.setattr("app.routers.join.now_utc", lambda: later)
    assert client.get(f"/api/join-requests/{q['id']}", headers=owner).json()["state"] == "expired"
    r = client.get(f"/api/public/join/{q['token']}")
    assert r.status_code == 410 and "ask at the reception" in r.json()["detail"]
    assert client.post(f"/api/public/join/{q['token']}", json=form()).status_code == 410


def test_new_qr_cancels_previous_open_request(client, owner):
    a, b = new_qr(client, owner), new_qr(client, owner)
    assert client.get(f"/api/join-requests/{a['id']}", headers=owner).json()["state"] == "cancelled"
    assert client.get(f"/api/public/join/{a['token']}").status_code == 410
    assert client.get(f"/api/public/join/{b['token']}").status_code == 200


def test_old_unsubmitted_requests_purged(client, owner):
    old = new_qr(client, owner)
    sent = submitted(client, owner)
    with SessionLocal() as db:
        for jr in db.scalars(select(JoinRequest)):
            jr.created_at -= timedelta(days=8)
        db.commit()
    new_qr(client, owner)
    with SessionLocal() as db:
        ids = set(db.scalars(select(JoinRequest.id)))
    assert old["id"] not in ids and sent["id"] in ids


def test_public_get_leaks_nothing(client, owner):
    q = submitted(client, owner)
    r = client.get(f"/api/public/join/{q['token']}")
    assert set(r.json()) == {"gym_name", "logo", "timings", "plans", "terms", "state", "expires_at", "seconds_left"}
    assert "9876500001" not in r.text and "Sai" not in r.text
    assert set(r.json()["plans"][0]) == {"id", "name", "duration_days", "duration_months", "price", "offer_price", "offer_name"}
    assert client.get("/api/public/join/not-a-real-token").status_code == 410


@pytest.mark.parametrize("bad", [
    {"phone": "12345"}, {"dob": f"{T.year - 3}-01-01"}, {"utr": "AB#123"}, {"utr": "AB123"},
    {"name": "<script>x</script>"}, {"address": "a <b> c"}, {"agree": False}, {"gender": "x"},
])
def test_validation(client, owner, bad):
    q = new_qr(client, owner)
    assert client.post(f"/api/public/join/{q['token']}", json=form(**bad)).status_code == 422


def test_empty_utr_is_fine_and_tags_message(client, owner):
    q = new_qr(client, owner)
    r = client.post(f"/api/public/join/{q['token']}", json=form(address="a > b"))
    assert "Please remove < and > from address" in r.text
    assert client.post(f"/api/public/join/{q['token']}", json=form(utr="")).status_code == 200


def test_edit_details_until_decided(client, owner):
    q = new_qr(client, owner)
    key = client.post(f"/api/public/join/{q['token']}", json=form()).json()["edit_key"]
    assert key
    r = client.post(f"/api/public/join/{q['token']}", json=form(name="Sai Teja K", signed_name="Sai Teja K",
                                                                 edit_key=key))
    assert r.status_code == 200 and r.json()["first_name"] == "Sai"
    got = client.get(f"/api/join-requests/{q['id']}", headers=owner).json()
    assert got["name"] == "Sai Teja K" and got["edits"] == 2
    client.post(f"/api/join-requests/{q['id']}/reject", headers=owner, json={"reason": "not joining"})
    assert client.post(f"/api/public/join/{q['token']}", json=form(edit_key=key)).status_code == 410


def test_second_person_on_same_qr_cannot_replace_first(client, owner):
    q = submitted(client, owner)
    r = client.post(f"/api/public/join/{q['token']}", json=form(name="Someone Else", signed_name="Someone Else"))
    assert r.status_code == 410
    r = client.post(f"/api/public/join/{q['token']}", json=form(name="Someone Else", signed_name="Someone Else",
                                                                 edit_key="wrong"))
    assert r.status_code == 410
    assert client.get(f"/api/join-requests/{q['id']}", headers=owner).json()["name"] == "Sai Teja"


def test_approve_refuses_stale_details(client, owner):
    q = new_qr(client, owner)
    key = client.post(f"/api/public/join/{q['token']}", json=form()).json()["edit_key"]
    seen = client.get(f"/api/join-requests/{q['id']}", headers=owner).json()["edits"]
    client.post(f"/api/public/join/{q['token']}", json=form(name="Sai T", signed_name="Sai T", edit_key=key))
    r = approve(client, owner, q["id"], edits=seen)
    assert r.status_code == 409 and "changed their details" in r.json()["detail"]
    assert approve(client, owner, q["id"], edits=seen + 1).status_code == 200


def test_owner_can_clear_visitor_utr(client, owner):
    q = submitted(client, owner, utr="UTR555666")
    r = approve(client, owner, q["id"], method="upi", utr=None)
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.scalar(select(Payment.utr)) is None


def test_backdated_start_that_is_already_over_refused(client, owner):
    trial = client.post("/api/plans", headers=owner, json={"name": "Day pass", "duration_days": 1, "price": 100})
    assert trial.status_code in (200, 201), trial.text
    q = submitted(client, owner)
    r = approve(client, owner, q["id"], plan_id=trial.json()["id"], start_date=(T - timedelta(days=2)).isoformat())
    assert r.status_code == 400 and "already be over" in r.json()["detail"]


def test_custom_price_needs_a_reason(client, owner):
    q = submitted(client, owner)
    assert approve(client, owner, q["id"], custom_amount=500).status_code == 422


def test_owner_fills_form_even_after_expiry(client, owner, monkeypatch):
    q = new_qr(client, owner)
    info = client.get("/api/join-requests/form", headers=owner).json()
    assert info["terms"]["version"] == 1 and info["plans"]
    later = services.now_utc() + timedelta(minutes=50)
    monkeypatch.setattr(services, "now_utc", lambda: later)
    monkeypatch.setattr("app.routers.join.now_utc", lambda: later)
    r = client.post(f"/api/join-requests/{q['id']}/fill", headers=owner, json=form())
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "submitted" and r.json()["name"] == "Sai Teja"
    assert client.post("/api/join-requests/999/fill", headers=owner, json=form()).status_code == 404


def test_new_qr_keeps_an_opened_link(client, owner):
    a = new_qr(client, owner)
    assert client.get(f"/api/public/join/{a['token']}").status_code == 200  # visitor is typing
    new_qr(client, owner)
    assert client.get(f"/api/join-requests/{a['id']}", headers=owner).json()["state"] == "open"


def test_timer_starts_when_opened(client, owner, monkeypatch):
    q = new_qr(client, owner)
    later = services.now_utc() + timedelta(minutes=15)
    monkeypatch.setattr(services, "now_utc", lambda: later)
    monkeypatch.setattr("app.routers.join.now_utc", lambda: later)
    assert client.get(f"/api/public/join/{q['token']}").json()["seconds_left"] > 19 * 60


def test_rate_limits(client, owner):
    q = new_qr(client, owner)
    for _ in range(30):
        assert client.get(f"/api/public/join/{q['token']}").status_code == 200
    assert client.get(f"/api/public/join/{q['token']}").status_code == 429
    for _ in range(10):
        client.post(f"/api/public/join/{q['token']}", json=form())
    assert client.post(f"/api/public/join/{q['token']}", json=form()).status_code == 429


def test_approve_creates_everything(client, owner):
    q = submitted(client, owner)
    start = T - timedelta(days=3)
    r = approve(client, owner, q["id"], start_date=start.isoformat())
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["receipt_no"].endswith("-00001") and out["machine_user_id"] == out["member"]["device_pin"]
    assert out["sync_mode"] == "off" and out["amount"] > 0
    with SessionLocal() as db:
        m = db.get(Member, out["member"]["id"])
        assert m.source == "qr_join" and m.user.password_hash == "!" and m.joined_on == start
        assert m.health_note == "Knee pain" and m.signed_name == "Sai Teja" and m.terms_version_id == 1
        assert m.emergency_contact == "Ramesh, 9876500009"
        ms = db.scalar(select(Membership).where(Membership.member_id == m.id))
        assert ms.start_date == start and ms.status == "active"
        assert db.scalar(select(Payment.status).where(Payment.member_id == m.id)) == "verified"
        assert db.get(JoinRequest, q["id"]).status == "approved"
    assert len(audits("join_approve")) == 1
    assert approve(client, owner, q["id"]).status_code == 409  # never twice
    # the admission card shows the health note to the owner
    assert client.get(f"/api/members/{m.id}/admission", headers=owner).json()["health_note"] == "Knee pain"


def test_start_date_only_within_a_month(client, owner):
    q = submitted(client, owner)
    assert approve(client, owner, q["id"], start_date=(T - timedelta(days=40)).isoformat()).status_code == 400
    assert approve(client, owner, q["id"], start_date=(T + timedelta(days=1)).isoformat()).status_code == 400


def test_approve_is_atomic(client, owner, monkeypatch):
    q = submitted(client, owner)
    pid = plan_id(client, owner)

    def boom(_db):
        raise RuntimeError("receipt counter down")
    monkeypatch.setattr(services, "next_receipt_no", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post(f"/api/join-requests/{q['id']}/approve", headers=owner, json={"plan_id": pid, "method": "cash"})
    assert r.status_code == 500
    with SessionLocal() as db:
        assert db.scalar(select(Member).join(Member.user).where(User.phone == "9876500001")) is None
        assert db.get(JoinRequest, q["id"]).status == "submitted"
        assert db.scalar(select(Payment)) is None


def test_duplicate_phone_warns_and_renews(client, owner):
    m = add_member(client, owner, name="Sai Teja", phone="9876500001", plan_id=plan_id(client, owner),
                   payment_method="cash")
    end = client.get(f"/api/members/{m['id']}", headers=owner).json()["end_date"]
    q = submitted(client, owner)
    w = client.get(f"/api/join-requests/{q['id']}", headers=owner).json()["warnings"]
    assert w["phone_match"][0]["member_id"] == m["id"] and w["phone_match"][0]["code"] == m["code"]
    r = approve(client, owner, q["id"], renew_member_id=m["id"])
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.scalar(select(Member).where(Member.id != m["id"])) is None  # no second member
        starts = sorted(ms.start_date for ms in db.scalars(select(Membership).where(Membership.member_id == m["id"])))
    assert starts[-1].isoformat() > end  # carries on after their current plan


def test_shared_phone_new_member_allowed(client, owner):
    add_member(client, owner, name="Lakshmi", phone="9876500001")
    q = submitted(client, owner)
    r = approve(client, owner, q["id"])
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert len(db.scalars(select(User).where(User.phone == "9876500001")).all()) == 2


def test_utr_optional_and_unique_message(client, owner):
    m = add_member(client, owner, name="Ravi Kumar", phone="9876500002")
    client.post(f"/api/members/{m['id']}/payments", headers=owner,
                json={"plan_id": plan_id(client, owner), "method": "upi", "utr": "UTR123456"})
    q = submitted(client, owner, utr="UTR123456")
    w = client.get(f"/api/join-requests/{q['id']}", headers=owner).json()["warnings"]
    assert w["utr_used"].startswith("This transaction ID was already used for Ravi Kumar on ")
    r = approve(client, owner, q["id"], method="upi")
    assert r.status_code == 409 and "already used for Ravi Kumar on" in r.json()["detail"]
    assert approve(client, owner, q["id"], method="upi", utr="NEWUTR9876").status_code == 200


def test_custom_price_owner_only(client, owner):
    client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9111111111", "password": "staff123",
                                                     "role": "staff"})
    staff = login(client, "9111111111", "staff123")
    q = submitted(client, owner)
    r = approve(client, staff, q["id"], custom_amount=500, reason="friend")
    assert r.status_code == 403
    r = approve(client, owner, q["id"], custom_amount=500, reason="student")
    assert r.status_code == 200 and r.json()["amount"] == 500


def test_machine_queue_per_sync_mode(client, owner):
    add_read_machine(client, owner)
    q = submitted(client, owner)
    assert approve(client, owner, q["id"]).status_code == 200
    assert "USERINFO" not in device_cmds(client)  # off: nothing written
    set_sync_mode("add_only")
    q = submitted(client, owner, phone="9876500003", name="Ravi", signed_name="Ravi")
    pin = approve(client, owner, q["id"]).json()["machine_user_id"]
    with SessionLocal() as db:
        cmds = db.scalars(select(DeviceCommand.command).where(DeviceCommand.command.like("DATA UPDATE USERINFO%"))).all()
    assert len(cmds) == 1 and f"PIN={pin}\t" in cmds[0]


def test_reject_and_cancel_audited(client, owner):
    q = submitted(client, owner)
    assert client.post(f"/api/join-requests/{q['id']}/reject", headers=owner, json={"reason": "duplicate"}).status_code == 200
    q2 = new_qr(client, owner)
    assert client.post(f"/api/join-requests/{q2['id']}/cancel", headers=owner).status_code == 200
    assert audits("join_reject")[0].reason == "duplicate" and len(audits("join_cancel")) == 1


def test_terms_versioning(client, owner):
    q = new_qr(client, owner)
    t = client.get("/api/settings/terms", headers=owner).json()
    assert t["version"] == 1 and "Dress code" in t["text"]
    r = client.put("/api/settings/terms", headers=owner, json={"text": t["text"] + "\nNo shoes on the mats."})
    assert r.json()["version"] == 2
    assert client.put("/api/settings/terms", headers=owner, json={"text": r.json()["text"]}).json()["version"] == 2
    assert client.post(f"/api/public/join/{q['token']}", json=form(terms_version=1)).status_code == 409
    assert client.post(f"/api/public/join/{q['token']}", json=form(terms_version=2)).status_code == 200
    assert len(audits("terms_change")) == 1


def test_dashboard_lists_waiting_requests(client, owner):
    q = submitted(client, owner)
    w = client.get("/api/dashboard", headers=owner).json()["waiting_approval"]
    assert [x["id"] for x in w] == [q["id"]] and w[0]["name"] == "Sai Teja"
    assert client.get("/api/join-requests?status=submitted", headers=owner).json()[0]["id"] == q["id"]
