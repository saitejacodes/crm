"""Prompt 4: renewals, receipts, money. Calendar-month plans, dates from the server, a reason for every
custom price, undoing a payment recorded by mistake, receipts, totals and the downloads."""
import io
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from alembic import command
from sqlalchemy import create_engine, select, text

from app import manage
from app.db import SessionLocal
from app.models import AuditLog, DeviceCommand, Member, Membership, Offer, Payment, Plan
from app.services import now_utc, period_start, plan_end, today_local
from conftest import login, set_sync_mode
from test_flows import add_member, plan_id
from test_import_machine import ack_all, device_cmds, on_machine_with_finger
from test_join import approve, submitted

T = today_local()
M = lambda n: SimpleNamespace(duration_months=n, duration_days=30 * n)  # noqa: E731
D = lambda n: SimpleNamespace(duration_months=None, duration_days=n)  # noqa: E731


def audits(action):
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


def pay(client, h, member_id, **body):
    return client.post(f"/api/members/{member_id}/payments", headers=h,
                       json={"plan_id": plan_id(client, h), "method": "cash", **body})


def staff_login(client, owner):
    client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9111111111", "password": "staff123",
                                                     "role": "staff"})
    return login(client, "9111111111", "staff123")


def lapse(member_id, days_ago):
    """Move the member's periods back so their plan ended `days_ago` days ago."""
    with SessionLocal() as db:
        mss = list(db.scalars(select(Membership).where(Membership.member_id == member_id)))
        shift = max(x.end_date for x in mss) - (T - timedelta(days=days_ago))
        for ms in mss:
            ms.start_date -= shift
            ms.end_date -= shift
        db.commit()


# ---------------- plan length ----------------

@pytest.mark.parametrize("start,months,end", [
    (date(2027, 1, 15), 1, date(2027, 2, 14)),
    (date(2027, 1, 31), 1, date(2027, 2, 28)),
    (date(2028, 1, 31), 1, date(2028, 2, 29)),
    (date(2027, 3, 31), 1, date(2027, 4, 30)),
    (date(2028, 2, 29), 12, date(2029, 2, 28)),
    (date(2027, 11, 30), 3, date(2028, 2, 29)),
    (date(2027, 12, 1), 1, date(2027, 12, 31)),
])
def test_plan_end_month_ends_and_leap_years(start, months, end):
    assert plan_end(M(months), start) == end


def test_day_plans_unchanged_and_period_start_is_the_inverse():
    assert plan_end(D(15), date(2027, 1, 1)) == date(2027, 1, 15)
    assert period_start(D(15), date(2027, 1, 15)) == date(2027, 1, 1)
    for s in (date(2027, 1, 15), date(2027, 2, 1), date(2027, 4, 1), date(2027, 6, 30)):
        for n in (1, 3, 12):
            assert plan_end(M(n), period_start(M(n), plan_end(M(n), s))) == plan_end(M(n), s)


def test_standard_plans_run_in_months(client, owner):
    plans = {p["name"]: p for p in client.get("/api/plans", headers=owner).json()}
    assert [plans[n]["duration_months"] for n in ("Monthly", "Quarterly", "Half-yearly", "Yearly")] == [1, 3, 6, 12]
    # a 15-day trial is still counted in days
    r = client.post("/api/plans", headers=owner, json={"name": "Trial", "duration_days": 15, "price": 300})
    assert r.status_code == 201 and r.json()["duration_months"] is None
    r = client.post("/api/plans", headers=owner, json={"name": "Two months", "duration_months": 2, "price": 1900})
    assert r.status_code == 201 and r.json()["duration_days"] == 60
    assert client.post("/api/plans", headers=owner, json={"name": "Nothing", "price": 1}).status_code == 422


def test_migration_converts_only_standard_plans(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0005")
        for i, (name, days) in enumerate([("Monthly", 30), ("Monthly", 31), ("Monthly special", 30),
                                          ("15-day trial", 15), ("yearly", 365)], 1):
            conn.execute(text(f"INSERT INTO plans (id, name, duration_days, price, is_active) "
                              f"VALUES ({i}, '{name}', {days}, 100, 1)"))
        command.upgrade(manage.alembic_config(conn), "0006")
        got = dict(conn.execute(text("SELECT id, duration_months FROM plans")).all())
        assert got == {1: 1, 2: None, 3: None, 4: None, 5: 12}
        assert conn.execute(text("SELECT COUNT(*) FROM audit_log WHERE action = 'plan_length_months'")).scalar() == 2


def test_migration_backfills_source_and_downgrade_refuses_void(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 's.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0005")
        conn.execute(text("INSERT INTO users (id, name, phone, password_hash, role, is_active, created_at) VALUES "
                          "(1, 'A', '9876500001', '!', 'member', 1, '2026-11-30 04:30:00'), "
                          "(2, 'B', '9876500002', '!', 'member', 1, '2026-11-30 04:30:00')"))
        conn.execute(text("INSERT INTO members (id, user_id, code, joined_on, device_pin, source) VALUES "
                          "(1, 1, 'M0001', '2026-11-01', '1', 'desk'), (2, 2, 'M0002', '2026-11-01', '2', 'qr_join')"))
        for pid, mid in ((1, 1), (2, 1), (3, 2), (4, 2)):
            conn.execute(text("INSERT INTO payments (id, member_id, amount, method, status, created_at) "
                              f"VALUES ({pid}, {mid}, 100, 'upi', 'verified', '2026-11-30 04:30:00')"))
        conn.execute(text("INSERT INTO audit_log (at, action, entity, entity_id) "
                          "VALUES ('2026-11-30 04:30:00', 'payment_verify', 'payment', 2)"))
        command.upgrade(manage.alembic_config(conn), "0006")
        got = dict(conn.execute(text("SELECT id, source FROM payments")).all())
        assert got == {1: "desk", 2: "member_upi", 3: "join", 4: "desk"}
        conn.execute(text("UPDATE payments SET status = 'void' WHERE id = 1"))
        with pytest.raises(RuntimeError, match="undone"):
            command.downgrade(manage.alembic_config(conn), "0005")


# ---------------- dates come from the server ----------------

def test_quotes_carry_server_dates(client, owner):
    q = {x["plan_name"]: x for x in client.get("/api/quotes", headers=owner).json()}
    assert q["Monthly"]["start_date"] == str(T) and q["Monthly"]["end_date"] == str(plan_end(M(1), T))
    back = T - timedelta(days=5)
    q = {x["plan_name"]: x for x in client.get(f"/api/quotes?start={back}", headers=owner).json()}
    assert q["Monthly"]["start_date"] == str(back)
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    end = plan_end(M(1), T)
    q = {x["plan_name"]: x for x in client.get(f"/api/quotes?member_id={m['id']}", headers=owner).json()}
    assert q["Quarterly"]["start_date"] == str(end + timedelta(days=1))  # stacks after the running plan
    assert q["Quarterly"]["end_date"] == str(plan_end(M(3), end + timedelta(days=1)))
    lapse(m["id"], 10)
    q = {x["plan_name"]: x for x in client.get(f"/api/quotes?member_id={m['id']}", headers=owner).json()}
    assert q["Monthly"]["start_date"] == str(T)  # lapsed: from today
    q = {x["plan_name"]: x for x in client.get(f"/api/quotes?member_id={m['id']}&from_old_end=true", headers=owner).json()}
    assert q["Monthly"]["start_date"] == str(T - timedelta(days=9))


def test_continue_from_old_end(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    r = pay(client, owner, m["id"], from_old_end=True)
    assert r.status_code == 400 and "still running" in r.json()["detail"]
    lapse(m["id"], 10)
    staff = staff_login(client, owner)
    assert pay(client, staff, m["id"], from_old_end=True).status_code == 403
    r = pay(client, owner, m["id"], from_old_end=True)
    assert r.status_code == 201, r.text
    assert r.json()["period_start"] == str(T - timedelta(days=9))
    a = audits("renew_from_old_end")
    assert len(a) == 1 and a[0].before == {"old_end": str(T - timedelta(days=10))}
    # a plan that would already be over by today is refused
    trial = client.post("/api/plans", headers=owner, json={"name": "Week", "duration_days": 7, "price": 300}).json()
    lapse(m["id"], 20)
    r = pay(client, owner, m["id"], from_old_end=True, plan_id=trial["id"])
    assert r.status_code == 400 and "already over" in r.json()["detail"]


# ---------------- prices ----------------

def test_custom_price_needs_a_reason(client, owner):
    m = add_member(client, owner)
    assert pay(client, owner, m["id"], amount=800).status_code == 422
    assert pay(client, owner, m["id"], amount=800, discount_reason="ok").status_code == 422
    r = pay(client, owner, m["id"], amount=800, discount_reason="student")
    assert r.status_code == 201 and r.json()["amount"] == 800 and r.json()["discount_note"] == "student"
    q = submitted(client, owner)
    assert approve(client, owner, q["id"], custom_amount=500).status_code == 422
    assert approve(client, owner, q["id"], custom_amount=500, reason="family").status_code == 200


def test_custom_full_price_beats_a_running_offer(client, owner):
    pid = plan_id(client, owner)
    client.post("/api/offers", headers=owner, json={
        "name": "Diwali", "kind": "percent", "value": 20, "starts_on": str(T), "ends_on": str(T + timedelta(days=5)),
        "plan_ids": [], "code": None, "new_members_only": False, "is_active": True})
    m = add_member(client, owner)
    r = pay(client, owner, m["id"], amount=1000, discount_reason="no offer for staff family")
    assert r.status_code == 201 and r.json()["amount"] == 1000
    with SessionLocal() as db:
        assert db.scalar(select(Membership.offer_id).where(Membership.member_id == m["id"])) is None
    assert pid


# ---------------- undoing a payment recorded by mistake ----------------

def test_void_reverses_period_and_frees_utr(client, owner):
    a = add_member(client, owner)
    b = add_member(client, owner, name="Sita", phone="9876500002")
    r = pay(client, owner, a["id"], method="upi", utr="UTR998877")
    p = r.json()
    assert p["can_void"] is True and p["source"] == "desk"
    before_rev = client.get("/api/dashboard", headers=owner).json()["revenue_today"]
    r = client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["status"] == "void" and v["utr"] is None and "UTR998877" in v["note"] and v["void_reason"] == "wrong member"
    assert client.get(f"/api/members/{a['id']}", headers=owner).json()["status"] == "new"
    assert client.get("/api/dashboard", headers=owner).json()["revenue_today"] == before_rev - 1000
    # the same transaction ID can now go on the right member; the receipt number is never reused
    r = pay(client, owner, b["id"], method="upi", utr="UTR998877")
    assert r.status_code == 201 and r.json()["receipt_no"] != p["receipt_no"]
    a_ = audits("payment_void")
    assert len(a_) == 1 and a_[0].reason == "wrong member" and a_[0].before["utr"] == "UTR998877"
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "again"}).status_code == 409


def test_void_owner_only_with_a_reason(client, owner):
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    staff = staff_login(client, owner)
    assert client.post(f"/api/payments/{p['id']}/void", headers=staff, json={"reason": "oops"}).status_code == 403
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": ""}).status_code == 422


def test_void_after_24_hours_refused(client, owner):
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    with SessionLocal() as db:
        db.get(Payment, p["id"]).verified_at = now_utc() - timedelta(hours=25)
        db.commit()
    assert client.get(f"/api/members/{m['id']}/payments", headers=owner).json()[0]["can_void"] is False
    r = client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "late"})
    assert r.status_code == 409 and "24 hours" in r.json()["detail"]


def test_void_refused_when_a_later_period_exists(client, owner):
    m = add_member(client, owner)
    first = pay(client, owner, m["id"]).json()
    second = pay(client, owner, m["id"]).json()
    r = client.post(f"/api/payments/{first['id']}/void", headers=owner, json={"reason": "twice"})
    assert r.status_code == 409 and second["receipt_no"] in r.json()["detail"]
    assert client.post(f"/api/payments/{second['id']}/void", headers=owner, json={"reason": "twice"}).status_code == 200
    assert client.post(f"/api/payments/{first['id']}/void", headers=owner, json={"reason": "wrong"}).status_code == 200


def test_void_resyncs_the_machine_per_mode(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    on_machine_with_finger(client, owner, m)
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"}).status_code == 200
    assert "DATA DELETE USERINFO" in device_cmds(client)  # full mode, fingerprint backed up


def test_void_in_add_only_never_removes(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    on_machine_with_finger(client, owner, m)
    set_sync_mode("add_only")
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"}).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(DeviceCommand).where(DeviceCommand.command.like("DATA DELETE%"))) is None


# ---------------- receipts, lists, totals ----------------

def test_receipt(client, owner):
    m = add_member(client, owner)
    p = pay(client, owner, m["id"], amount=900, discount_reason="student", method="upi", utr="UTR123123").json()
    r = client.get(f"/api/payments/receipt/{p['receipt_no']}", headers=owner)
    assert r.status_code == 200
    got = r.json()
    assert got["member_name"] == "Ravi Kumar" and got["amount"] == 900 and got["custom_reason"] == "student"
    assert got["period_end"] == str(plan_end(M(1), T)) and got["utr"] == "UTR123123" and got["status"] == "verified"
    assert "9876543210" not in r.text  # no phone on the receipt
    client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "entered twice"})
    got = client.get(f"/api/payments/receipt/{p['receipt_no']}", headers=owner).json()
    assert got["status"] == "void" and got["void_reason"] == "entered twice"
    assert client.get("/api/payments/receipt/R0000-00000", headers=owner).status_code == 404
    assert client.get(f"/api/payments/receipt/{p['receipt_no']}").status_code == 401


def test_list_filters_and_summary(client, owner):
    a = add_member(client, owner)
    pay(client, owner, a["id"], method="upi", utr="UTR111222")
    pay(client, owner, a["id"], amount=500, discount_reason="family")
    v = pay(client, owner, a["id"]).json()
    client.post(f"/api/payments/{v['id']}/void", headers=owner, json={"reason": "twice"})
    got = client.get(f"/api/payments?status=verified&start={T}&end={T}&method=cash", headers=owner).json()
    assert [x["amount"] for x in got] == [500]
    assert len(client.get("/api/payments?status=verified,void", headers=owner).json()) == 3
    assert client.get("/api/payments?status=bogus", headers=owner).status_code == 400
    s = client.get(f"/api/payments/summary?start={T}&end={T}", headers=owner).json()
    assert s == {"total": 1500, "upi": 1000, "cash": 500, "discounts": 500, "count": 2, "cash_today": 500}
    assert client.get("/api/payments/summary", headers=staff_login(client, owner)).status_code == 403


def test_csv_columns_and_opening_balance(client, owner):
    a = add_member(client, owner, name="=HYPERLINK(1)")
    pay(client, owner, a["id"])
    with SessionLocal() as db:  # someone brought in from the paper register
        m = db.get(Member, a["id"])
        m.imported_at = now_utc()
        plan = db.scalar(select(Plan).where(Plan.name == "Monthly"))
        db.add(Membership(member_id=m.id, plan_id=plan.id, start_date=T - timedelta(days=60),
                          end_date=T - timedelta(days=31), amount=0, status="active", source="import"))
        db.commit()
    csv = client.get("/api/payments/export.csv", headers=owner).text.lstrip("﻿").splitlines()
    assert csv[0].split(",")[:4] == ["Receipt", "Date", "Time", "Member code"] and "Recorded by" in csv[0]
    assert "'=HYPERLINK(1)" in csv[1] and ",Gym Owner," in csv[1] and csv[1].endswith("Paid")
    assert csv[2].startswith("Opening balance") and "From the register (not counted)" in csv[2]
    assert csv[-1].startswith("Total") and ",1000," in csv[-1]
    assert client.get("/api/payments/export.csv", headers=staff_login(client, owner)).status_code == 403


def test_xlsx_opens_and_defuses_formulas(client, owner):
    from openpyxl import load_workbook
    a = add_member(client, owner, name="=1+1")
    pay(client, owner, a["id"])
    r = client.get(f"/api/payments/export.xlsx?start={T}&end={T}", headers=owner)
    assert r.status_code == 200 and f"payments_{T}_to_{T}.xlsx" in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "Receipt" and rows[1][4] == "'=1+1" and rows[1][12] == 1000
    assert rows[-1][0] == "Total" and rows[-1][12] == 1000


def test_join_payment_source(client, owner):
    q = submitted(client, owner)
    out = approve(client, owner, q["id"]).json()
    pays = client.get(f"/api/members/{out['member']['id']}/payments", headers=owner).json()
    assert pays[0]["source"] == "join"


def test_offer_use_excludes_void(client, owner):
    client.post("/api/offers", headers=owner, json={
        "name": "Diwali", "kind": "percent", "value": 20, "starts_on": str(T), "ends_on": str(T + timedelta(days=5)),
        "plan_ids": [], "code": None, "new_members_only": False, "is_active": True})
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    used = lambda: client.get("/api/offers", headers=owner).json()[0]["times_used"]  # noqa: E731
    assert used() == 1
    client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"})
    assert used() == 0
    assert Offer


# ---------------- checker fixes ----------------

def test_undo_stops_an_add_still_waiting_for_the_machine(client, owner):
    """Wrong member: their add hasn't gone to the machine yet, so it must never go."""
    from test_offers_device import add_read_machine
    add_read_machine(client, owner)
    set_sync_mode("full")
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    with SessionLocal() as db:
        assert db.scalar(select(DeviceCommand.status).where(DeviceCommand.command.like("DATA UPDATE USERINFO%"))) == "pending"
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"}).status_code == 200
    assert "USERINFO" not in device_cmds(client)
    with SessionLocal() as db:
        assert db.get(Member, m["id"]).device_enabled is None
        assert db.scalar(select(DeviceCommand.return_code).where(DeviceCommand.command.like("DATA UPDATE USERINFO%"))) == "payment_undone"


def test_undo_reason_cant_be_blank_and_old_note_is_kept(client, owner):
    m = add_member(client, owner)
    p = client.post(f"/api/members/{m['id']}/payments", headers=owner,
                    json={"plan_id": plan_id(client, owner), "method": "cash", "note": "paid by brother"}).json()
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "     "}).status_code == 422
    assert client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": " a  "}).status_code == 422
    v = client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"}).json()
    assert v["note"] == "Recorded by mistake: wrong member; paid by brother"
    assert audits("payment_void")[0].before["note"] == "paid by brother"


def test_undo_blocked_by_a_changed_paid_till_says_so(client, owner):
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    with SessionLocal() as db:
        plan = db.scalar(select(Plan).where(Plan.name == "Monthly"))
        end = db.scalar(select(Membership.end_date).where(Membership.member_id == m["id"]))
        db.add(Membership(member_id=m["id"], plan_id=plan.id, start_date=end + timedelta(days=1),
                          end_date=end + timedelta(days=5), amount=0, status="active", source="adjustment"))
        db.commit()
    r = client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"})
    assert r.status_code == 409 and "paid-till date was changed" in r.json()["detail"]


def test_undone_rows_add_nothing_in_the_download(client, owner):
    m = add_member(client, owner)
    pay(client, owner, m["id"], method="upi", utr="UTR445566")
    v = pay(client, owner, m["id"]).json()
    client.post(f"/api/payments/{v['id']}/void", headers=owner, json={"reason": "twice"})
    rows = client.get("/api/payments/export.csv", headers=owner).text.lstrip("﻿").splitlines()
    undone = next(r for r in rows if "Recorded by mistake" in r)
    assert ",,CASH," in undone and "1,000" in undone  # amount column empty, the amount in the status text


def test_xlsx_keeps_real_dates(client, owner):
    from openpyxl import load_workbook
    m = add_member(client, owner, name="+91 Ravi")
    pay(client, owner, m["id"])
    ws = load_workbook(io.BytesIO(client.get("/api/payments/export.xlsx", headers=owner).content)).active
    row = list(ws.iter_rows(values_only=True))[1]
    assert row[4] == "+91 Ravi" and row[1].date() == T and row[6].date() == T


def test_quotes_hide_a_backdated_plan_that_is_already_over(client, owner):
    client.post("/api/plans", headers=owner, json={"name": "Day pass", "duration_days": 1, "price": 100})
    q = {x["plan_name"]: x for x in client.get(f"/api/quotes?start={T - timedelta(days=3)}", headers=owner).json()}
    assert q["Day pass"]["end_date"] is None and q["Monthly"]["end_date"] is not None


def test_register_two_months_matches_a_two_month_plan(client, owner):
    from app.importer import match_plan
    two = client.post("/api/plans", headers=owner, json={"name": "Two months", "duration_months": 2, "price": 1900}).json()
    with SessionLocal() as db:
        assert match_plan("2 months", db.scalars(select(Plan)).all())[0] == two["id"]


def test_migration_marks_waiting_upi_and_downgrade_keeps_custom_month_plans(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'w.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0005")
        conn.execute(text("INSERT INTO users (id, name, phone, password_hash, role, is_active, created_at) VALUES "
                          "(1, 'A', '9876500001', '!', 'member', 1, '2026-11-30 04:30:00')"))
        conn.execute(text("INSERT INTO members (id, user_id, code, joined_on, device_pin, source) VALUES "
                          "(1, 1, 'M0001', '2026-11-01', '1', 'desk')"))
        conn.execute(text("INSERT INTO payments (id, member_id, amount, method, utr, status, created_at) "
                          "VALUES (1, 1, 100, 'upi', 'UTR1234567', 'pending', '2026-11-30 04:30:00')"))
        command.upgrade(manage.alembic_config(conn), "0006")
        assert conn.execute(text("SELECT source FROM payments")).scalar() == "member_upi"
        conn.execute(text("INSERT INTO plans (name, duration_days, duration_months, price, is_active) "
                          "VALUES ('Two months', 60, 2, 1900, 1)"))
        with pytest.raises(RuntimeError, match="aren't one of the 4 standard"):
            command.downgrade(manage.alembic_config(conn), "0005")
