"""New-member admission form opened from the owner's QR."""
import time

from app.services import JOIN_TTL_SECONDS, join_token
from conftest import login

SIG = "data:image/png;base64," + "iVBORw0KGgo" * 20


def form(token, **over):
    return {
        "token": token, "name": "Sai Teja", "guardian_name": "Ramesh", "dob": "2000-05-14",
        "qualification": "B.Tech", "purpose": "Weight loss", "preferred_timings": "Morning",
        "address": "Plot 12, Vinayaka Hills, Almasguda", "phone": "9876500001", "gender": "male",
        "height_cm": 172, "weight_kg": 78, "signature": SIG, "agree": True, **over,
    }


def link(client, owner):
    r = client.get("/api/join/link", headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["expires_in"] == JOIN_TTL_SECONDS
    return r.json()["token"]


def test_join_creates_member_who_logs_in_with_mobile(client, owner, member_app):
    t = link(client, owner)
    assert client.get("/api/join/check", params={"token": t}).json()["valid"] is True
    r = client.post("/api/join", json=form(t))
    assert r.status_code == 201, r.text
    assert r.json()["code"] == "M0001"

    # shows up on Today as a new join waiting for a plan
    dash = client.get("/api/dashboard", headers=owner).json()
    assert [m["name"] for m in dash["new_joins"]] == ["Sai Teja"]
    assert dash["new_joins"][0]["admission_done"] is True

    # owner sees the full form, including signature
    mid = dash["new_joins"][0]["id"]
    adm = client.get(f"/api/members/{mid}/admission", headers=owner).json()
    assert adm["guardian_name"] == "Ramesh" and adm["height_cm"] == 172 and adm["signature"] == SIG
    assert adm["photo"] is None and adm["terms_accepted_at"]

    # member logs in with the same mobile number (first password = the number) and sees their details
    h = login(client, "9876500001", "9876500001")
    mine = client.get("/api/me/admission", headers=h).json()
    assert mine["purpose"] == "Weight loss" and mine["preferred_timings"] == "Morning"


def test_join_rejects_expired_or_forged_link(client, owner):
    old, _ = join_token("whatever", now=time.time() - JOIN_TTL_SECONDS - 5)
    assert client.post("/api/join", json=form(old)).status_code == 400
    t = link(client, owner)
    exp, _, _sig = t.partition(".")
    assert client.post("/api/join", json=form(f"{exp}.forgedsignature000")).status_code == 400
    assert client.get("/api/join/check", params={"token": "nope"}).json()["valid"] is False


def test_join_requires_fields_signature_and_terms(client, owner):
    t = link(client, owner)
    assert client.post("/api/join", json=form(t, guardian_name="  ")).status_code == 422
    assert client.post("/api/join", json=form(t, signature="")).status_code == 422
    assert client.post("/api/join", json=form(t, agree=False)).status_code == 400
    assert client.post("/api/join", json=form(t, phone="12345")).status_code == 422
    # photo is optional but must be an image if given
    assert client.post("/api/join", json=form(t, photo="javascript:alert(1)")).status_code == 422


def test_join_refuses_existing_number(client, owner):
    t = link(client, owner)
    assert client.post("/api/join", json=form(t)).status_code == 201
    r = client.post("/api/join", json=form(t, name="Someone Else"))
    assert r.status_code == 409


def test_join_link_is_staff_only(client):
    assert client.get("/api/join/link").status_code == 401


def test_new_join_with_upi_waiting_is_not_listed_twice(client, owner, member_app):
    t = link(client, owner)
    assert client.post("/api/join", json=form(t)).status_code == 201
    client.put("/api/settings", headers=owner, json={
        "gym_name": "SV Fitness Gym", "upi_id": "sv@okaxis", "upi_payee_name": "SV", "expiry_alert_days": 7})
    h = login(client, "9876500001", "9876500001")
    pid = client.get("/api/plans", headers=h).json()[0]["id"]
    assert client.post("/api/me/payments", headers=h, json={"plan_id": pid, "utr": "431200009999"}).status_code == 201
    dash = client.get("/api/dashboard", headers=owner).json()
    assert dash["new_joins"] == []  # it's in "Payments to confirm" instead
