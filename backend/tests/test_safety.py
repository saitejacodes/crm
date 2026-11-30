"""Safety fixes: unique receipt and member numbers, login limits, join-form limits, own password."""
from app.services import today_local
from test_flows import add_member, plan_id


def test_receipt_numbers_follow_payment_ids_and_never_repeat(client, owner):
    pid = plan_id(client, owner)
    nos = []
    for i in range(3):
        m = add_member(client, owner, phone=f"98765000{i:02d}", plan_id=pid, payment_method="cash")
        nos.append(client.get(f"/api/members/{m['id']}/payments", headers=owner).json()[0]["receipt_no"])
    assert len(set(nos)) == 3 and all(n.startswith(f"R{today_local():%y%m}-") for n in nos)
    codes = [m["code"] for m in client.get("/api/members", headers=owner).json()]
    assert sorted(codes) == ["M0001", "M0002", "M0003"]


def test_member_must_replace_starting_password(client, owner, member_app):
    add_member(client, owner, phone="9876500001")
    r = client.post("/api/auth/login", json={"phone": "9876500001", "password": "9876500001"})
    assert r.json()["user"]["must_change_password"] is True
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    bad = client.post("/api/auth/password", headers=h, json={"old_password": "9876500001", "new_password": "9876500001"})
    assert bad.status_code == 400
    ok = client.post("/api/auth/password", headers=h, json={"old_password": "9876500001", "new_password": "strong-pass"})
    assert ok.status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401  # the old login ended
    fresh = {"Authorization": f"Bearer {ok.json()['token']}"}
    assert client.get("/api/auth/me", headers=fresh).json()["must_change_password"] is False
    # staff are never forced
    assert client.get("/api/auth/me", headers=owner).json()["must_change_password"] is False


def test_login_locks_after_five_wrong_tries(client, owner):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"phone": "9000000000", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"phone": "9000000000", "password": "ownerpass"})
    assert r.status_code == 429
    # a different number is unaffected
    assert client.post("/api/auth/login", json={"phone": "9111111111", "password": "x"}).status_code == 401


def test_join_form_is_rate_limited(client):
    from test_join import form
    for _ in range(10):
        assert client.post("/api/public/join/forged", json=form()).status_code == 410
    assert client.post("/api/public/join/forged", json=form()).status_code == 429
