"""Prompt 5: the owner's Today screen. Figures that match the member lists, the Renew soon order, money in
gym time, no query per member, the machine offline warning, member history and the change history."""
import statistics
import time
from datetime import timedelta

from alembic import command
from sqlalchemy import create_engine, event, inspect, select

from app import manage
from app.config import settings
from app.db import SessionLocal, engine
from app.models import (
    Attendance, Device, FingerTemplate, JoinRequest, Member, Membership, Payment, Plan, Punch, User,
)
from app.services import local_day_bounds, now_utc, today_local
from test_flows import add_member, plan_id
from test_join import approve, submitted
from test_import_machine import _register, b64, ddmmyyyy
from test_money import lapse, pay, staff_login

T = today_local()


def dash(client, h):
    r = client.get("/api/dashboard", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def seed(n: int, *, fp_every=2, punches=0, waiting=0) -> list[int]:
    """n members straight into the database: a mix of active, ending soon and ended plans."""
    with SessionLocal() as db:
        plan = db.scalar(select(Plan).where(Plan.name == "Monthly"))
        dev = Device(serial=f"SEED{n}", name="Seed", is_active=True)
        db.add(dev)
        db.flush()
        ids = []
        for i in range(n):
            u = User(name=f"Seed {i:04d}", phone=f"7{n:03d}{i:06d}", password_hash="!", role="member")
            db.add(u)
            db.flush()
            m = Member(user_id=u.id, code=f"S{n}-{i}", joined_on=T - timedelta(days=60), device_pin=f"9{n}{i:05d}")
            db.add(m)
            db.flush()
            end = T + timedelta(days=(i % 60) - 20)  # from ended 20 days ago to ends in 39 days
            db.add(Membership(member_id=m.id, plan_id=plan.id, start_date=end - timedelta(days=29), end_date=end,
                              amount=1000, status="active"))
            if fp_every and i % fp_every == 0:
                db.add(FingerTemplate(member_id=m.id, fid=1, raw="x"))
            ids.append(m.id)
        for i in range(punches):
            db.add(Punch(device_id=dev.id, pin="x", member_id=ids[i], punched_at=now_utc(),
                         result="expired"))
        for i in range(waiting):
            db.add(JoinRequest(token_hash=f"seed{n}-{i}", status="submitted", name=f"Visitor {i}",
                               phone=f"6{n:03d}{i:06d}", submitted_at=now_utc(), preferred_plan_id=plan.id,
                               expires_at=now_utc() + timedelta(hours=1)))
        db.commit()
        return ids


class Count:
    def __init__(self):
        self.n = 0

    def __enter__(self):
        event.listen(engine, "before_cursor_execute", self._hit)
        return self

    def __exit__(self, *a):
        event.remove(engine, "before_cursor_execute", self._hit)

    def _hit(self, *a, **k):
        self.n += 1


# ---------------- figures ----------------

def test_figures_match_member_filters(client, owner):
    ids = {}
    for key, phone in (("active", "9000000001"), ("ending", "9000000002"), ("ended10", "9000000003"),
                       ("ended40", "9000000004"), ("never", "9000000005"), ("left", "9000000006")):
        ids[key] = add_member(client, owner, phone=phone, **({} if key == "never" else {"plan_id": plan_id(client, owner)}))["id"]
    with SessionLocal() as db:  # "ending": ends in 4 days
        ms = db.scalar(select(Membership).where(Membership.member_id == ids["ending"]))
        ms.end_date = T + timedelta(days=4)
        db.commit()
    lapse(ids["ended10"], 10)
    lapse(ids["ended40"], 40)
    lapse(ids["left"], 5)
    assert client.post(f"/api/members/{ids['left']}/left", headers=owner, json={"reason": "moved away"}).status_code == 200

    d = dash(client, owner)
    listed = lambda st: [m["id"] for m in client.get(f"/api/members?status={st}", headers=owner).json()]  # noqa: E731
    assert d["counts"]["active"] == len(listed("active")) == 1
    assert d["counts"]["expiring"] == len(listed("expiring")) == 1
    expired = client.get("/api/members?status=expired", headers=owner).json()
    assert d["counts"]["expired_30d"] == sum(1 for m in expired if m["days_left"] >= -30) == 1
    assert d["counts"]["expired"] == 2 and d["counts"]["new"] == 1
    assert ids["left"] not in [m["member_id"] if "member_id" in m else m["id"] for m in d["renew_soon"]]
    assert d["alert_days"] == 7


def test_renew_soon_order_and_paging(client, owner):
    ids = seed(60, fp_every=0)  # days_left from -20 to 39: due are -20..-1 (20) and 0..7 (8)
    left = ids[19]  # ends in -1 days: leaves, so it must not be listed
    with SessionLocal() as db:
        db.get(Member, left).user.is_active = False
        db.commit()
    d = dash(client, owner)
    assert d["renew_soon_total"] == 27
    first = d["renew_soon"]
    assert len(first) == 20
    keys = [(abs(m["days_left"]), m["status"] == "expired") for m in first]
    assert keys == sorted(keys)
    assert first[0]["days_left"] == 0 and first[1]["days_left"] == 1  # ends today, then ends tomorrow (yesterday left)
    rest = client.get("/api/dashboard/renew-soon?offset=20", headers=owner).json()
    assert rest["total"] == 27 and len(rest["items"]) == 7
    every = [m["id"] for m in first + rest["items"]]
    assert len(set(every)) == 27 and left not in every
    assert all(-30 <= m["days_left"] <= 7 for m in first + rest["items"])
    assert client.get("/api/dashboard/renew-soon?limit=0", headers=owner).status_code == 422


# ---------------- money ----------------

def test_collected_today_matches_payments_summary(client, owner):
    a = add_member(client, owner, phone="9000000011", plan_id=plan_id(client, owner))
    b = add_member(client, owner, phone="9000000012")
    p = pay(client, owner, b["id"]).json()
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"}).status_code == 200
    csv = _register(["Old Member", "9000000013", "", "monthly", ddmmyyyy(T + timedelta(days=9)), "1000"])
    assert client.post("/api/import/commit", headers=owner, json={"filename": "r.csv", "content_b64": b64(csv)}).status_code == 200
    d = dash(client, owner)
    total = client.get(f"/api/payments/summary?start={T}&end={T}", headers=owner).json()["total"]
    assert d["revenue_today"] == total == 1000  # a's plan only: the undone payment and the import add nothing
    assert a["status"] == "active"

    staff = staff_login(client, owner)
    sd = dash(client, staff)
    assert not any(k.startswith("revenue") for k in sd)


def test_revenue_months_use_gym_time(client, owner):
    m = add_member(client, owner, phone="9000000021")
    first_this = T.replace(day=1)
    edge = local_day_bounds(first_this)[0]  # 00:00 IST on the 1st, in UTC
    with SessionLocal() as db:
        pid = db.scalar(select(Plan.id).where(Plan.name == "Monthly"))
        for at, amt in ((edge - timedelta(minutes=10), 111), (edge + timedelta(minutes=10), 222)):
            ms = Membership(member_id=m["id"], plan_id=pid, start_date=None, end_date=None, amount=amt, status="cancelled")
            db.add(ms)
            db.flush()
            db.add(Payment(member_id=m["id"], membership_id=ms.id, amount=amt, method="cash", status="verified",
                           created_at=at, verified_at=at))
        db.commit()
    rev = dash(client, owner)["revenue_by_month"]
    assert rev[-1]["amount"] == 222  # 00:10 IST on the 1st is this month
    assert rev[-2]["amount"] == 111  # 23:50 IST the night before is last month


# ---------------- speed ----------------

def test_dashboard_query_count_is_constant(client, owner):
    seed(20, punches=10, waiting=5)
    with Count() as small:
        dash(client, owner)
    seed(200, punches=10, waiting=5)
    with Count() as big:
        dash(client, owner)
    assert big.n == small.n, (small.n, big.n)


def test_members_list_fingerprint_flag_without_n_plus_one(client, owner):
    ids = seed(10)
    with Count() as small:
        out = client.get("/api/members", headers=owner).json()
    flags = {m["id"]: m["has_fingerprint"] for m in out}
    assert flags[ids[0]] is True and flags[ids[1]] is False
    seed(100)
    with Count() as big:
        client.get("/api/members", headers=owner).json()
    assert big.n == small.n, (small.n, big.n)


def test_dashboard_500_members_fast(client, owner):
    seed(500, fp_every=2, punches=10, waiting=5)
    dash(client, owner)  # warm
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        dash(client, owner)
        times.append(time.perf_counter() - t0)
    med = statistics.median(times)
    print(f"\n/api/dashboard with 500 members: median {med * 1000:.0f} ms ({settings.database_url.split(':')[0]})")
    assert med < 0.5


# ---------------- machine ----------------

def test_machine_offline_after_10_minutes(client, owner):
    m = dash(client, owner)["machine"]
    assert m["has_device"] is False and m["last_seen"] is None and m["offline"] is False
    client.post("/api/devices", headers=owner, json={"serial": "OFF1", "name": "Entrance"})
    m = dash(client, owner)["machine"]
    assert m["has_device"] and m["last_seen"] is None and m["offline"] is False  # never connected: not "offline"
    for mins, offline in ((11, True), (9, False)):
        with SessionLocal() as db:
            db.scalar(select(Device).where(Device.serial == "OFF1")).last_seen = now_utc() - timedelta(minutes=mins)
            db.commit()
        assert dash(client, owner)["machine"]["offline"] is offline
        dev = client.get("/api/devices", headers=owner).json()
        assert dev[0]["online"] is (not offline)


# ---------------- member history ----------------

def test_member_timeline(client, owner):
    m = add_member(client, owner, phone="9000000031", plan_id=plan_id(client, owner),
                   joined_on=str(T - timedelta(days=70)))
    p = pay(client, owner, m["id"]).json()
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "entered twice"}).status_code == 200
    new_end = str(T + timedelta(days=40))
    assert client.post(f"/api/members/{m['id']}/end-date", headers=owner,
                       json={"paid_till": new_end, "reason": "gave 10 days for illness"}).status_code == 200
    assert client.post(f"/api/members/{m['id']}/left", headers=owner, json={"reason": "moved"}).status_code == 200
    assert client.post(f"/api/members/{m['id']}/back", headers=owner, json={"reason": "came back"}).status_code == 200
    last_month = T.replace(day=1) - timedelta(days=1)
    with SessionLocal() as db:
        for day in (T, last_month, last_month - timedelta(days=1)):
            db.add(Attendance(member_id=m["id"], day=day, check_in_at=now_utc(), method="manual"))
        db.commit()
    items = client.get(f"/api/members/{m['id']}/timeline", headers=owner).json()
    kinds = [i["kind"] for i in items]
    ats = [i["at"] for i in items]
    assert ats == sorted(ats, reverse=True)
    assert kinds[-1] == "joined" and items[-1]["source"] == "desk"
    pays = [i["payment"] for i in items if i["kind"] == "payment"]
    assert {x["status"] for x in pays} == {"verified", "void"}
    changes = [i for i in items if i["kind"] == "change"]
    assert [c["action"] for c in changes] == ["member_back", "member_left", "end_date_change"]
    assert changes[-1]["reason"] == "gave 10 days for illness" and changes[-1]["who"] == "Gym Owner"
    visits = {i["month"]: i["count"] for i in items if i["kind"] == "visits"}
    assert visits == {T.isoformat()[:7]: 1, last_month.isoformat()[:7]: 2}


def test_timeline_shows_the_register_entry(client, owner):
    csv = _register(["Old Member", "9000000041", "", "monthly", ddmmyyyy(T + timedelta(days=9)), "1000"])
    assert client.post("/api/import/commit", headers=owner, json={"filename": "r.csv", "content_b64": b64(csv)}).status_code == 200
    mid = client.get("/api/members?q=9000000041", headers=owner).json()[0]["id"]
    items = client.get(f"/api/members/{mid}/timeline", headers=owner).json()
    reg = next(i for i in items if i["kind"] == "register")
    assert reg["paid_till"] == str(T + timedelta(days=9))
    assert items[-1]["kind"] == "joined" and items[-1]["source"] == "import"
    assert not any(i["kind"] == "payment" for i in items)


# ---------------- change history ----------------

def test_audit_log_owner_only_paged_and_private(client, owner):
    jr = submitted(client, owner, health_note="asthma, carries an inhaler")
    assert approve(client, owner, jr["id"]).status_code == 200
    m = add_member(client, owner, phone="9000000051", plan_id=plan_id(client, owner))
    for i in range(3):
        client.post(f"/api/members/{m['id']}/end-date", headers=owner,
                    json={"paid_till": str(T + timedelta(days=40 + i)), "reason": f"change {i}"})
    r = client.get("/api/audit?limit=2", headers=owner).json()
    assert r["more"] is True and len(r["items"]) == 2
    first = r["items"][0]
    assert first["action"] == "end_date_change" and first["who"] == "Gym Owner" and first["reason"] == "change 2"
    assert first["member"]["id"] == m["id"]
    older = client.get(f"/api/audit?before_id={r['items'][-1]['id']}&limit=100", headers=owner).json()
    assert all(x["id"] < r["items"][-1]["id"] for x in older["items"])
    every = r["items"] + older["items"]
    ja = next(x for x in every if x["action"] == "join_approve")
    assert ja["member"] is not None
    assert "asthma" not in str(every) and "health_note" not in str(every)

    staff = staff_login(client, owner)
    assert client.get("/api/audit", headers=staff).status_code == 403


# ---------------- migration ----------------

def test_migration_0007_index(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'i.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "head")
        names = {i["name"] for i in inspect(conn).get_indexes("memberships")}
        assert "ix_memberships_member_status_end" in names
        command.downgrade(manage.alembic_config(conn), "0006")
        names = {i["name"] for i in inspect(conn).get_indexes("memberships")}
        assert "ix_memberships_member_status_end" not in names
        command.upgrade(manage.alembic_config(conn), "head")


def test_renew_soon_paging_with_same_names_never_repeats(client, owner):
    seed(60, fp_every=0)
    with SessionLocal() as db:  # everyone called the same, as after a double import
        for u in db.scalars(select(User).where(User.role == "member")):
            u.name = "Ravi Kumar"
        db.commit()
    first = dash(client, owner)["renew_soon"]
    rest = client.get("/api/dashboard/renew-soon?offset=20", headers=owner).json()["items"]
    every = [m["id"] for m in first + rest]
    assert len(every) == len(set(every)) == 28
