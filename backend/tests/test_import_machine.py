"""Prompt 2: existing members and the machine. Sync modes, reading the machine, linking, the importer,
owner fixes (end date, left, merge), go-live checks and the audit log."""
import base64
import io
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import create_engine, select, text

from app import manage
from app.db import SessionLocal
from app.importer import parse_date, parse_phone
from app.models import AuditLog, DeviceCommand, DeviceUser, Member, Membership, Payment, User
from app.services import today_local
from conftest import login, set_sync_mode
from test_flows import add_member, plan_id
from test_offers_device import SN, _expire, ack_all, device_cmds

T = today_local()


def ddmmyyyy(d):
    return f"{d:%d-%m-%Y}"


def machine(client, owner, users=""):
    """Add the machine, then let it answer the read with these users."""
    r = client.post("/api/devices", headers=owner, json={"serial": SN, "name": "Entrance"})
    assert r.status_code == 201, r.text
    client.get(f"/iclock/cdata?SN={SN}")  # handshake: first read is queued
    if users:
        r = client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content=users)
        assert r.text.startswith("OK"), r.text
    return r


def on_machine_with_finger(client, owner, m):
    """Machine read (empty), the paid member pushed and confirmed, then their finger enrolled at it."""
    machine(client, owner)
    ack_all(client, device_cmds(client))  # the read: nobody there, so the member is pushed
    ack_all(client, device_cmds(client))  # the push
    fp = f"FP PIN={m['device_pin']}\tFID=1\tSize=8\tValid=1\tTMP=QUJD\n"
    assert client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content=fp).text.startswith("OK")


def users_text(*people):
    return "".join(f"USER PIN={pin}\tName={name}\tPri={pri}\tPasswd=\tCard=\tGrp=1\n" for pin, name, pri in people)


def audits(action):
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


def b64(s: str | bytes, enc="utf-8"):
    return base64.b64encode(s.encode(enc) if isinstance(s, str) else s).decode()


# ---------------- sync modes ----------------

def test_off_mode_only_reads_the_machine(client, owner):
    add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    machine(client, owner)
    cmds = device_cmds(client)
    assert "DATA QUERY USERINFO" in cmds and "DATA QUERY FINGERTMP" in cmds
    assert "DATA UPDATE" not in cmds and "DATA DELETE" not in cmds
    with SessionLocal() as db:  # off never marks anyone as on the machine
        assert db.scalar(select(Member.device_enabled)) is None


def test_held_delete_is_never_sent_after_mode_drops(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    on_machine_with_finger(client, owner, m)
    _expire(m["id"])
    client.post("/api/devices/sync", headers=owner)  # queues the DELETE
    set_sync_mode("add_only")
    assert "DATA DELETE" not in device_cmds(client)
    set_sync_mode("off")
    assert "DATA DELETE" not in device_cmds(client)
    with SessionLocal() as db:  # still waiting, not lost
        assert db.scalar(select(DeviceCommand.status).where(DeviceCommand.command.like("DATA DELETE%"))) == "pending"


def test_add_only_never_removes(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    machine(client, owner, users_text((m["device_pin"], "RAVI", 0)) +
            f"FP PIN={m['device_pin']}\tFID=1\tSize=8\tValid=1\tTMP=QUJD\n")
    r = client.put("/api/devices/sync-mode", headers=owner, json={"mode": "add_only"})
    assert r.status_code == 200, r.text
    ack_all(client, device_cmds(client))
    _expire(m["id"])
    assert client.post("/api/devices/sync", headers=owner).json().get("kept_add_only") == 1
    assert "DATA DELETE" not in device_cmds(client)


def test_going_live_needs_the_machine_read_and_full_needs_the_word(client, owner):
    r = client.put("/api/devices/sync-mode", headers=owner, json={"mode": "add_only"})
    assert r.status_code == 400 and "Read the users" in r.json()["detail"]
    machine(client, owner, users_text(("1", "ADMIN", 14)))
    assert client.put("/api/devices/sync-mode", headers=owner, json={"mode": "full"}).status_code == 400
    r = client.put("/api/devices/sync-mode", headers=owner, json={"mode": "full", "confirm": " full ", "reason": "checked"})
    assert r.status_code == 200
    assert client.get("/api/devices/sync-mode", headers=owner).json()["mode"] == "full"
    a = audits("sync_mode_change")
    assert a[-1].before == {"mode": "off"} and a[-1].after == {"mode": "full"} and a[-1].reason == "checked"
    # the settings screen can't change it by accident
    client.put("/api/settings", headers=owner, json={"gym_name": "SV", "expiry_alert_days": 7})
    mach = client.get("/api/dashboard", headers=owner).json()["machine"]
    assert mach["sync_mode"] == "full" and mach["has_device"] is True


def test_preview_lists_who_full_mode_would_remove(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    on_machine_with_finger(client, owner, m)
    set_sync_mode("off")
    _expire(m["id"])
    p = client.get("/api/devices/sync-mode", headers=owner).json()
    assert [x["member_id"] for x in p["would_remove_today"]] == [m["id"]] and p["users_read"] is True


# ---------------- reading the machine ----------------

def test_read_users_links_by_machine_id_and_keeps_unknown_people(client, owner):
    m = add_member(client, owner)
    machine(client, owner, users_text((m["device_pin"], "RAVI K", 0), ("11", "SRINIVAS K", 0), ("500", "ADMIN", 14)))
    client.post(f"/iclock/cdata?SN={SN}&table=FINGERTMP", content="PIN=11\tFID=0\tSize=8\tValid=1\tTMP=QUJD\n")
    users = client.get("/api/devices/users", headers=owner).json()
    assert [u["pin"] for u in users] == [m["device_pin"], "11", "500"]  # in number order
    linked = client.get("/api/devices/users?show=linked", headers=owner).json()
    assert [u["member"]["id"] for u in linked] == [m["id"]]
    unlinked = {u["pin"]: u for u in client.get("/api/devices/users?show=unlinked", headers=owner).json()}
    assert unlinked["11"]["has_fingerprint"] and unlinked["500"]["privilege"] == 14
    d = client.get("/api/devices", headers=owner).json()[0]
    assert (d["users_on_machine"], d["linked"], d["unlinked"], d["with_fingerprint"]) == (3, 1, 2, 1)
    # nobody unknown is ever deleted, in any mode
    for mode in ("add_only", "full"):
        set_sync_mode(mode)
        client.post("/api/devices/sync", headers=owner)
        assert "DATA DELETE" not in device_cmds(client)
    assert client.get("/api/devices/users?q=srini", headers=owner).json()[0]["pin"] == "11"


def test_link_takes_the_machine_id_and_copies_the_fingerprint(client, owner):
    m = add_member(client, owner, name="Srinivas K")
    machine(client, owner, users_text(("11", "SRINIVAS K", 0)) + "FP PIN=11\tFID=3\tSize=8\tValid=1\tTMP=QUJD\n")
    du = client.get("/api/devices/users?show=unlinked", headers=owner).json()[0]
    r = client.post(f"/api/devices/users/{du['id']}/link", headers=owner, json={"member_id": m["id"]})
    assert r.status_code == 200 and r.json()["member"]["id"] == m["id"]
    got = client.get(f"/api/members/{m['id']}", headers=owner).json()
    assert got["device_pin"] == "11" and got["has_fingerprint"] is True
    other = add_member(client, owner, phone="9876500002")
    r = client.post(f"/api/devices/users/{du['id']}/link", headers=owner, json={"member_id": other["id"]})
    assert r.status_code == 409
    r = client.post(f"/api/devices/users/{du['id']}/unlink", headers=owner)
    assert r.json()["member"] is None
    got = client.get(f"/api/members/{m['id']}", headers=owner).json()
    assert got["has_fingerprint"] is True  # backup kept
    assert got["device_pin"] not in (None, "11")  # ID 11 stays with the person on the machine
    r = client.post(f"/api/devices/users/{du['id']}/ignore", headers=owner, json={"ignored": True})
    assert r.json()["ignored"] is True
    assert len(audits("machine_user_link")) == 1 and len(audits("machine_user_unlink")) == 1


def test_new_members_get_machine_ids_above_everyone_on_the_machine(client, owner):
    machine(client, owner, users_text(("57", "OLD MEMBER", 0)))
    assert add_member(client, owner)["device_pin"] == "58"


def test_machine_users_are_owner_only(client, owner):
    client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9000000001", "password": "deskpass1",
                                                     "role": "staff"})
    staff = login(client, "9000000001", "deskpass1")
    assert client.get("/api/devices/users", headers=staff).status_code == 403
    assert client.put("/api/devices/sync-mode", headers=staff, json={"mode": "full"}).status_code == 403
    assert client.post("/api/import/check", headers=staff, json={"rows": []}).status_code == 403


# ---------------- importer ----------------

def test_parsing_register_values():
    assert parse_date("05-03-2026").month == 3 and parse_date("05/03/26").day == 5
    assert parse_date("5.3.2026").month == 3 and parse_date("2026-03-05").day == 5
    assert parse_date(46086) == parse_date("05-03-2026")  # Excel day number
    assert parse_date("15 Jan 2026").month == 1
    with pytest.raises(ValueError):
        parse_date("31-31-2026")
    assert parse_phone("+91 98765 43210") == "9876543210"
    assert parse_phone(9876543210.0) == "9876543210"
    assert parse_phone("9.87654321E+09") == "9876543210"
    assert parse_phone("09876543210") == "9876543210"


def _register(*rows, header="Name,Mobile No,Machine ID,Package,Valid Till,Amount\n"):
    return header + "".join(",".join(r) + "\n" for r in rows)


def test_check_is_a_dry_run_with_clear_row_problems(client, owner):
    paid = ddmmyyyy(T + timedelta(days=20))
    csv = _register(["Ravi Kumar", "98765 43210", "12", "Monthly", paid, "1000"],
                    ["Sita", "12345", "", "Gold", "", ""],
                    ["Gita", "9876543210", "12", "3 months", "31-02-2026", ""])
    r = client.post("/api/import/check", headers=owner, json={"filename": "reg.csv", "content_b64": b64(csv)})
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert rows[0]["plan"] == "Monthly" and rows[0]["phone"] == "9876543210"
    assert any("Machine ID 12 is on more than one row" in e for e in rows[0]["errors"])
    assert any("10-digit" in e for e in rows[1]["errors"]) and any("Gold" in e for e in rows[1]["errors"])
    assert any("Paid till" in e for e in rows[2]["errors"])
    assert any("phone" in w.lower() for w in rows[2]["warnings"])
    with SessionLocal() as db:
        assert db.scalar(select(Member.id)) is None  # nothing saved


def test_commit_is_all_or_nothing(client, owner):
    csv = _register(["Ravi Kumar", "9876543210", "", "Monthly", ddmmyyyy(T), ""], ["X", "", "", "", "", ""])
    r = client.post("/api/import/commit", headers=owner, json={"filename": "reg.csv", "content_b64": b64(csv)})
    assert r.status_code == 400 and r.json()["detail"]["totals"]["errors"] == 1
    with SessionLocal() as db:
        assert db.scalar(select(Member.id)) is None


def test_import_adds_members_with_no_money_and_no_login(client, owner):
    till = T + timedelta(days=20)
    csv = _register(["RAVI KUMAR", "9876543210", "12", "monthly", ddmmyyyy(till), "1000"],
                    ["Sita Devi", "9876543210", "", "Quarterly", ddmmyyyy(T - timedelta(days=3)), ""])
    r = client.post("/api/import/commit", headers=owner, json={"filename": "reg.csv", "content_b64": b64(csv)})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 2
    ms = {m["name"]: m for m in client.get("/api/members", headers=owner).json()}
    ravi, sita = ms["Ravi Kumar"], ms["Sita Devi"]
    assert ravi["source"] == "import" and ravi["device_pin"] == "12" and ravi["end_date"] == str(till)
    assert ravi["status"] == "active" and sita["status"] == "expired"
    assert sita["device_pin"] == "13"  # given after the IDs in the file
    with SessionLocal() as db:
        assert db.scalar(select(Payment.id)) is None
        rows = db.scalars(select(Membership)).all()
        assert {(x.source, x.amount, x.status) for x in rows} == {("import", 0, "active")}
        assert all(u.password_hash == "!" for u in db.scalars(select(User).where(User.role == "member")))
        ravi_ms = db.scalar(select(Membership).where(Membership.member_id == ravi["id"]))
        assert ravi_ms.start_date == till - timedelta(days=29)
        assert "Last paid ₹1000" in db.get(Member, ravi["id"]).notes
    dash = client.get("/api/dashboard", headers=owner).json()
    assert dash["revenue_this_month"] == 0 and dash["new_this_month"] == 0
    assert client.post("/api/auth/login", json={"phone": "9876543210", "password": "!"}).status_code in (401, 403)
    assert len(audits("import")) == 1


def test_import_links_people_already_on_the_machine(client, owner):
    machine(client, owner, users_text(("12", "RAVI", 0)) + "FP PIN=12\tFID=0\tSize=8\tValid=1\tTMP=QUJD\n")
    csv = _register(["Ravi Kumar", "9876543210", "12", "Monthly", ddmmyyyy(T + timedelta(days=5)), ""],
                    ["Gita", "9876500003", "77", "Monthly", ddmmyyyy(T + timedelta(days=5)), ""])
    chk = client.post("/api/import/check", headers=owner, json={"content_b64": b64(csv)}).json()
    assert chk["machine_read"] is True and chk["rows"][0]["machine_name"] == "RAVI"
    assert any("not on the machine" in w for w in chk["rows"][1]["warnings"])
    r = client.post("/api/import/commit", headers=owner, json={"content_b64": b64(csv)})
    assert r.json()["linked_to_machine"] == 1
    ravi = next(m for m in client.get("/api/members", headers=owner).json() if m["device_pin"] == "12")
    assert ravi["has_fingerprint"] is True and ravi["device_enabled"] is True


def test_import_updates_an_existing_member_without_touching_paid_plans(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash", address="Old street")
    before = client.get(f"/api/members/{m['id']}", headers=owner).json()["end_date"]
    rows = [{"name": "Ravi Kumar", "phone": "9876543210", "plan": "Monthly", "paid_till": ddmmyyyy(T + timedelta(days=3)),
             "father_or_husband_name": "Suresh"}]
    chk = client.post("/api/import/check", headers=owner, json={"rows": rows}).json()
    assert chk["rows"][0]["action"] == "update" and chk["rows"][0]["member_id"] == m["id"]
    assert client.post("/api/import/commit", headers=owner, json={"rows": rows}).json()["updated"] == 1
    with SessionLocal() as db:
        mem = db.get(Member, m["id"])
        assert mem.guardian_name == "Suresh" and mem.address == "Old street"  # blanks don't wipe
        assert [x.source for x in mem.memberships] == ["app"]  # the app's later date wins
    assert client.get(f"/api/members/{m['id']}", headers=owner).json()["end_date"] == before


def test_xlsx_and_old_windows_csv(client, owner):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["SV Fitness register"])  # a title row above the header
    ws.append(["Name", "Phone", "Plan", "Paid till"])
    ws.append(["Ravi Kumar", 9876543210, "Monthly", T + timedelta(days=10)])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/import/check", headers=owner, json={"filename": "r.xlsx", "content_b64": b64(buf.getvalue())})
    row = r.json()["rows"][0]
    assert row["errors"] == [] and row["phone"] == "9876543210" and row["paid_till"] == str(T + timedelta(days=10))
    csv = "Name;Phone;Plan;Paid till\nRené;9876543210;Yearly;" + ddmmyyyy(T) + "\n"
    r = client.post("/api/import/check", headers=owner, json={"filename": "r.csv", "content_b64": b64(csv, "cp1252")})
    assert r.json()["rows"][0]["name"] == "René" and r.json()["rows"][0]["plan"] == "Yearly"
    assert client.post("/api/import/check", headers=owner, json={"filename": "r.xls", "content_b64": b64("x")}).status_code == 400
    t = client.get("/api/import/template.csv", headers=owner)
    assert t.status_code == 200 and "machine_user_id" in t.text and "paid_till*" in t.text


# ---------------- owner fixes ----------------

def test_change_end_date(client, owner):
    rows = [{"name": "Ravi Kumar", "phone": "9876543210", "plan": "Monthly", "paid_till": ddmmyyyy(T + timedelta(days=5))}]
    client.post("/api/import/commit", headers=owner, json={"rows": rows})
    mid = client.get("/api/members", headers=owner).json()[0]["id"]
    new = T + timedelta(days=9)
    r = client.post(f"/api/members/{mid}/end-date", headers=owner, json={"paid_till": str(new), "reason": "register said 9th"})
    assert r.status_code == 200 and r.json()["end_date"] == str(new)
    with SessionLocal() as db:
        assert len(db.scalars(select(Membership).where(Membership.member_id == mid)).all()) == 1  # edited in place
    assert client.post(f"/api/members/{mid}/end-date", headers=owner, json={"paid_till": str(new)}).status_code == 422
    # a paid plan is never stretched: the extra days are their own period
    paid = add_member(client, owner, phone="9876500002", plan_id=plan_id(client, owner), payment_method="cash")
    end = T + timedelta(days=40)
    r = client.post(f"/api/members/{paid['id']}/end-date", headers=owner, json={"paid_till": str(end), "reason": "free week"})
    assert r.json()["end_date"] == str(end)
    with SessionLocal() as db:
        assert sorted(x.source for x in db.scalars(select(Membership).where(Membership.member_id == paid["id"]))) == ["adjustment", "app"]
    r = client.post(f"/api/members/{paid['id']}/end-date", headers=owner, json={"paid_till": str(T - timedelta(days=5)), "reason": "oops"})
    assert r.status_code == 400
    assert audits("end_date_change")[0].reason == "register said 9th"


def test_member_left_and_back(client, owner):
    m = add_member(client, owner)
    assert client.post(f"/api/members/{m['id']}/left", headers=owner, json={}).status_code == 422
    r = client.post(f"/api/members/{m['id']}/left", headers=owner, json={"reason": "moved city"})
    assert r.json()["is_active"] is False
    assert client.post(f"/api/members/{m['id']}/back", headers=owner, json={}).status_code == 422
    assert client.post(f"/api/members/{m['id']}/back", headers=owner, json={"reason": "came back"}).json()["is_active"] is True
    assert audits("member_left")[0].reason == "moved city" and len(audits("member_back")) == 1


def test_merge_moves_everything_and_deletes_nothing(client, owner):
    a = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    b = add_member(client, owner, name="Ravi K", phone="9876500002", plan_id=plan_id(client, owner), payment_method="cash")
    client.post(f"/api/attendance/manual/{b['id']}", headers=owner)
    r = client.post(f"/api/members/{a['id']}/merge", headers=owner,
                    json={"other_id": b["id"], "phone_from": "other", "machine_id_from": "other", "reason": "added twice"})
    assert r.status_code == 200, r.text
    kept = r.json()
    assert kept["phone"] == "9876500002" and kept["device_pin"] == b["device_pin"]
    with SessionLocal() as db:
        assert len(db.scalars(select(Payment).where(Payment.member_id == a["id"])).all()) == 2
        other = db.get(Member, b["id"])
        assert other is not None and other.user.is_active is False and "Merged into" in other.notes
    assert len(client.get(f"/api/members/{a['id']}/attendance", headers=owner).json()) == 1
    assert len(audits("member_merge")) == 1


# ---------------- go-live and mismatch ----------------

def test_go_live_and_mismatch(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    machine(client, owner, users_text(("90", "STRANGER", 0)))
    g = client.get("/api/devices/go-live", headers=owner).json()
    assert g["users_read"] and g["unlinked_on_machine"] == 1 and g["would_add"] == 1
    assert [x["id"] for x in g["paid_not_on_machine"]] == [m["id"]]
    client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=f"90\t{T} 06:10:00\t0\t1\t0\n90\t{T} 06:12:00\t0\t1\t0\n")
    mm = client.get(f"/api/devices/mismatch?day={T}", headers=owner).json()
    assert mm["unknown_on_machine"][0]["pin"] == "90" and mm["unknown_on_machine"][0]["punches"] == 2
    assert mm["unknown_on_machine"][0]["machine_name"] == "STRANGER"


# ---------------- audit and phones ----------------

def test_settings_and_custom_price_are_audited(client, owner):
    client.put("/api/settings", headers=owner, json={"gym_name": "SV Fitness", "expiry_alert_days": 5})
    a = audits("settings_change")[-1]
    assert a.after["gym_name"] == "SV Fitness" and a.after["expiry_alert_days"] == 5
    m = add_member(client, owner)
    client.post(f"/api/members/{m['id']}/payments", headers=owner,
                json={"plan_id": plan_id(client, owner), "method": "cash", "amount": 800, "discount_reason": "student"})
    c = audits("custom_price")[0]
    assert c.after["amount"] == 800 and c.reason == "student"


def test_owner_login_works_when_a_member_shares_the_number(client, owner):
    add_member(client, owner, phone="9000000000")  # owner's wife on the owner's phone
    assert client.post("/api/auth/login", json={"phone": "9000000000", "password": "ownerpass"}).status_code == 200


def test_downgrade_refuses_when_members_share_a_phone(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'p.db'}")
    manage.migrate(bind=eng)
    with eng.begin() as conn:
        for i in (1, 2):
            conn.execute(text("INSERT INTO users (id, name, phone, password_hash, role, is_active, created_at) "
                              f"VALUES ({i}, 'P{i}', '9876543210', '!', 'member', 1, '2026-11-30 04:30:00')"))
    with eng.begin() as conn, pytest.raises(Exception, match="share a phone"):
        command.downgrade(manage.alembic_config(conn), "0002")


def test_someone_else_holding_the_machine_id_is_never_overwritten(client, owner):
    """The machine's own admin sits at ID 1 and the app gave ID 1 to a member: no auto-match, no
    write to that ID, and the owner can give the member a fresh ID."""
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    assert m["device_pin"] == "1"
    machine(client, owner, users_text(("1", "ADMIN", 14)))
    assert client.get("/api/devices/users?show=linked", headers=owner).json() == []
    ack_all(client, device_cmds(client))
    assert client.put("/api/devices/sync-mode", headers=owner, json={"mode": "add_only"}).status_code == 200
    assert "PIN=1" not in device_cmds(client)
    clash = client.get("/api/devices/go-live", headers=owner).json()["id_clashes"]
    assert [(c["member_id"], c["machine_name"]) for c in clash] == [(m["id"], "ADMIN")]
    r = client.post(f"/api/members/{m['id']}/new-machine-id", headers=owner,
                    json={"reason": "admin holds 1"})
    assert r.json()["device_pin"] == "2"
    assert "DATA UPDATE USERINFO PIN=2" in device_cmds(client)
    assert client.get("/api/devices/go-live", headers=owner).json()["id_clashes"] == []
    assert len(audits("machine_id_change")) == 1


def test_nothing_is_written_to_a_machine_that_was_not_read(client, owner):
    set_sync_mode("full")
    add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    client.post("/api/devices", headers=owner, json={"serial": SN})
    client.post("/api/devices/sync", headers=owner)
    with SessionLocal() as db:
        assert db.scalars(select(DeviceCommand.command)).all() == []  # not even before the handshake


def test_an_old_delete_never_follows_a_new_machine_id(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    on_machine_with_finger(client, owner, m)
    _expire(m["id"])
    client.post("/api/devices/sync", headers=owner)  # DELETE for the old ID waits
    r = client.post(f"/api/members/{m['id']}/new-machine-id", headers=owner, json={"reason": "typo"})
    assert r.status_code == 200
    old = m["device_pin"]
    assert f"PIN={old}" not in device_cmds(client)
    with SessionLocal() as db:
        c = db.scalar(select(DeviceCommand).where(DeviceCommand.command.like("DATA DELETE%")))
        assert (c.status, c.return_code) == ("failed", "replaced")


def test_machine_admins_keep_their_rights_and_are_never_removed(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner, name="Ravi Kumar", plan_id=plan_id(client, owner), payment_method="cash")
    machine(client, owner, users_text((m["device_pin"], "RAVI", 14)) +
            f"FP PIN={m['device_pin']}\tFID=1\tSize=8\tValid=1\tTMP=QUJD\n")
    ack_all(client, device_cmds(client))
    with SessionLocal() as db:
        assert db.scalar(select(DeviceUser.member_id)) == m["id"]
    _expire(m["id"])
    assert client.post("/api/devices/sync", headers=owner).json().get("machine_admin") == 1
    assert "DATA DELETE" not in device_cmds(client)


def test_switching_on_puts_paid_members_on_the_machine(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    machine(client, owner)
    ack_all(client, device_cmds(client))  # read while off: nothing written
    assert "DATA UPDATE" not in device_cmds(client)
    r = client.put("/api/devices/sync-mode", headers=owner, json={"mode": "add_only"})
    assert r.status_code == 200 and r.json()["sweep"].get("enabled") == 1, r.text
    assert f"DATA UPDATE USERINFO PIN={m['device_pin']}" in device_cmds(client)


def _commit(client, owner, csv, **kw):
    return client.post("/api/import/commit", headers=owner, json={"filename": "r.csv", "content_b64": b64(csv), **kw})


def test_reimport_keeps_a_corrected_end_date_and_can_change_the_machine_id(client, owner):
    till = ddmmyyyy(T + timedelta(days=20))
    assert _commit(client, owner, _register(["Ravi Kumar", "9876543210", "12", "Monthly", till, ""])).status_code == 200
    with SessionLocal() as db:
        mid = db.scalar(select(Member.id))
    fixed = T + timedelta(days=40)
    r = client.post(f"/api/members/{mid}/end-date", headers=owner, json={"paid_till": fixed.isoformat(), "reason": "paid cash"})
    assert r.status_code == 200, r.text
    again = _register(["Ravi Kumar", "9876543210", "15", "Monthly", till, ""])
    rows = client.post("/api/import/check", headers=owner, json={"filename": "r.csv", "content_b64": b64(again)}).json()["rows"]
    assert "Machine ID changes from 12 to 15" in rows[0]["warnings"]
    assert any("already corrected" in w for w in rows[0]["warnings"])
    assert _commit(client, owner, again).status_code == 200
    got = client.get(f"/api/members/{mid}", headers=owner).json()
    assert got["device_pin"] == "15" and got["end_date"] == fixed.isoformat()
    a = audits("import_update")
    assert len(a) == 1 and a[0].before["machine_id"] == "12" and a[0].after["machine_id"] == "15"


def test_skip_errors_saves_only_the_good_rows(client, owner):
    till = ddmmyyyy(T + timedelta(days=20))
    csv = _register(["Ravi Kumar", "9876543210", "", "Monthly", till, ""], ["Bad", "123", "", "Monthly", till, ""])
    assert _commit(client, owner, csv).status_code == 400
    r = _commit(client, owner, csv, skip_errors=True)
    assert r.status_code == 200 and (r.json()["added"], r.json()["skipped"], r.json()["need_fingerprint"]) == (1, 1, 1)


def test_downgrade_refuses_to_lose_machine_and_audit_data(client, owner):
    from app.db import engine
    add_member(client, owner)
    machine(client, owner, users_text(("57", "OLD MEMBER", 0)))
    with engine.connect() as conn:
        with pytest.raises(RuntimeError, match="Can't undo migration 0003"):
            command.downgrade(manage.alembic_config(conn), "0002")
        conn.rollback()


def test_a_birth_year_alone_doesnt_block_the_row(client, owner):
    csv = _register(("Ravi Kumar", "9876543210", "", "Monthly", "31-12-2026", "", "1990"),
                    header="Name,Mobile No,Machine ID,Package,Valid Till,Amount,DOB\n")
    row = client.post("/api/import/check", headers=owner, json={"content_b64": b64(csv)}).json()["rows"][0]
    assert row["errors"] == [] and any("Date of birth '1990'" in w for w in row["warnings"])
    client.post("/api/import/commit", headers=owner, json={"content_b64": b64(csv)})
    m = client.get("/api/members?q=Ravi", headers=owner).json()
    m = m if isinstance(m, list) else m["items"]
    assert "Born 1990" in (client.get(f"/api/members/{m[0]['id']}", headers=owner).json().get("notes") or "")
