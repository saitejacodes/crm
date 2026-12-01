"""Prompt 6: WhatsApp. Messages the owner can word, filled in on the server, links that open WhatsApp with
the text ready (₹, Telugu, emoji and new lines survive), reminder days, a log of what was opened, and the
one-by-one rounds. Nothing is ever sent automatically."""
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, select, text

from app import manage, messaging
from app.config import Settings, production_problems, settings
from app.db import SessionLocal
from app.models import Member, MessageLog, MessageTemplate, Offer
from app.services import now_utc, today_local
from test_dashboard import Count, dash, seed
from test_flows import add_member, plan_id, set_upi
from test_join import approve, submitted
from test_money import lapse, pay, staff_login

T = today_local()


def ends_in(member_id: int, days: int):
    with SessionLocal() as db:
        ms = sorted(db.get(Member, member_id).memberships, key=lambda x: x.end_date)[-1]
        shift = ms.end_date - (T + timedelta(days=days))
        ms.start_date -= shift
        ms.end_date -= shift
        db.commit()


def prep(client, h, **q):
    r = client.get("/api/messages/prepare", headers=h, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def log(client, h, member_id, kind="reminder_before", at=None, status=None):
    r = client.post("/api/messages/log", headers=h, json={"member_id": member_id, "kind": kind, "text": "x"})
    assert r.status_code == 201, r.text
    if at or status:
        with SessionLocal() as db:
            row = db.get(MessageLog, r.json()["id"])
            if at:
                row.opened_at = at
            if status:
                row.status = status
            db.commit()
    return r.json()["id"]


# ---------------- phone numbers and links ----------------

@pytest.mark.parametrize("raw,out", [
    ("98765 43210", "9876543210"), ("+91 98765-43210", "9876543210"), ("09876543210", "9876543210"),
    ("919876543210", "9876543210"), ("0091 9876543210", "9876543210"),
    ("12345", None), ("5876543210", None), ("", None), (None, None),
])
def test_phone_normalisation(raw, out):
    assert messaging.wa_phone(raw) == out


def test_indian_grouping():
    assert [messaging.inr_digits(n) for n in (0, 999, 1000, 125000, 10000000)] == ["0", "999", "1,000", "1,25,000", "1,00,00,000"]


def test_reminder_before_default_text_and_links(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    ends_in(m["id"], 3)
    p = prep(client, owner, kind="reminder", member_id=m["id"])
    end = T + timedelta(days=3)
    assert p["kind"] == "reminder_before" and p["lang"] == "en" and p["problem"] is None
    assert p["text"] == (f"Hi Ravi, your Iron Paradise Monthly plan ends on {end.day} {end:%b %Y}. Renew at the "
                         "reception or pay ₹1,000 by UPI to ironparadise@okaxis. Thank you!")
    assert p["links"]["app"].startswith("https://wa.me/919876543210?text=") and "%E2%82%B9" in p["links"]["app"]
    assert p["links"]["web"].startswith("https://web.whatsapp.com/send?phone=919876543210&text=")


def test_link_encoding_telugu_emoji_newlines(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    body = "నమస్తే {first_name} 💪\nమీ ప్లాన్ {end_date}న ముగుస్తుంది & ₹{price}?"
    assert client.put("/api/messages/templates/reminder_before/te", headers=owner, json={"body": body}).status_code == 200
    assert client.patch(f"/api/members/{m['id']}", headers=owner, json={"msg_lang": "te"}).status_code == 200
    ends_in(m["id"], 3)
    p = prep(client, owner, kind="reminder", member_id=m["id"])
    assert p["lang"] == "te" and "💪\n" in p["text"]
    for link in p["links"].values():
        q = urlsplit(link).query
        assert parse_qs(q)["text"][0] == p["text"]
        assert "%0A" in q and "+" not in q and " " not in q


# ---------------- templates ----------------

@pytest.mark.parametrize("body,why", [
    ("Hi {foo}", "isn't something"), ("Receipt {receipt_no}", "only be used in the receipt"),
    ("Hi {first_name", "Use { and }"), ("   ", "Write the message"), ("x" * 701, "Write the message"),
    ("Renew in the app today", "app is off"),
])
def test_template_validation(client, owner, body, why):
    r = client.put("/api/messages/templates/reminder_before/en", headers=owner, json={"body": body})
    assert r.status_code == 422 and why in r.json()["detail"], r.text


@pytest.mark.parametrize("body", ["Pay by any UPI app to {upi_id}", "PhonePe/GPay app lo pay cheyandi",
                                  "UPI యాప్ ద్వారా చెల్లించండి", "किसी भी UPI ऐप से भुगतान करें"])
def test_upi_app_wording_is_fine(client, owner, body):
    r = client.put("/api/messages/templates/reminder_before/en", headers=owner, json={"body": body})
    assert r.status_code == 200, r.text


def test_saved_app_wording_falls_back_when_app_is_off(client, owner):
    set_upi(client, owner)
    mid = add_member(client, owner, phone="9000000111", plan_id=plan_id(client, owner))["id"]
    ends_in(mid, 3)
    with SessionLocal() as db:
        db.add(MessageTemplate(kind="reminder_before", lang="en", body="Renew in the app, {first_name}"))
        db.commit()
    assert "in the app" not in prep(client, owner, kind="reminder", member_id=mid)["text"]


def test_log_checks_receipt_and_offer(client, owner):
    pid = plan_id(client, owner)
    a = add_member(client, owner, phone="9000000121", plan_id=pid)["id"]
    b = add_member(client, owner, phone="9000000122", plan_id=pid)["id"]
    rb = client.get(f"/api/members/{b}/payments", headers=owner).json()[0]["receipt_no"]
    r = client.post("/api/messages/log", headers=owner, json={"member_id": a, "kind": "receipt", "text": "x", "receipt_no": rb})
    assert r.status_code == 400 and "not this member" in r.json()["detail"]
    r = client.post("/api/messages/log", headers=owner, json={"member_id": a, "kind": "offer", "text": "x", "offer_id": 999})
    assert r.status_code == 404
    r = client.post("/api/messages/log", headers=owner, json={"member_id": b, "kind": "receipt", "text": "x", "receipt_no": rb})
    assert r.status_code == 201


def test_app_word_allowed_when_member_app_is_on(client, owner, member_app):
    r = client.put("/api/messages/templates/reminder_before/en", headers=owner, json={"body": "Renew in the app, {first_name}"})
    assert r.status_code == 200


def test_all_defaults_pass_validation_and_fit_a_link():
    longest = 0
    for kind, by in messaging.DEFAULTS.items():
        for lang, body in by.items():
            messaging.check_template(kind, body, member_app_on=False)
            vals = {w: "Xxxxxxxxxxxx" for w in messaging.PLACEHOLDERS[kind]}
            longest = max(longest, len(messaging.links("9876543210", messaging.render(body, vals))["web"]))
    assert longest < 8000


def test_template_save_reset_owner_only_and_audited(client, owner):
    r = client.put("/api/messages/templates/welcome/en", headers=owner, json={"body": "Welcome {first_name}!"})
    assert r.status_code == 200
    got = {(t["kind"], t["lang"]): t for t in client.get("/api/messages/settings", headers=owner).json()["templates"]}
    assert got[("welcome", "en")]["is_default"] is False and got[("welcome", "en")]["body"] == "Welcome {first_name}!"
    assert len(got) == 15
    r = client.delete("/api/messages/templates/welcome/en", headers=owner)
    assert r.json()["is_default"] is True and r.json()["body"] == messaging.DEFAULTS["welcome"]["en"]
    with SessionLocal() as db:
        from app.models import AuditLog
        assert len(db.scalars(select(AuditLog).where(AuditLog.action == "message_template_change")).all()) == 2
    assert client.put("/api/messages/templates/nope/en", headers=owner, json={"body": "x"}).status_code == 404
    staff = staff_login(client, owner)
    assert client.put("/api/messages/templates/welcome/en", headers=staff, json={"body": "x"}).status_code == 403
    assert client.delete("/api/messages/templates/welcome/en", headers=staff).status_code == 403
    assert client.put("/api/messages/settings", headers=staff, json={}).status_code == 403
    assert client.post("/api/messages/preview", headers=staff, json={"kind": "welcome", "body": "x"}).status_code == 403


def test_preview_sample(client, owner):
    r = client.post("/api/messages/preview", headers=owner,
                    json={"kind": "reminder_before", "lang": "en", "body": "Hi {first_name}, ₹{price}"})
    assert r.json()["text"] == "Hi Ravi, ₹1,000"


def test_settings_validation_and_audit(client, owner):
    for bad in ([61], [3, 3], [1, 2, 3, 4, 5, 6, 7]):
        assert client.put("/api/messages/settings", headers=owner, json={"remind_before": bad}).status_code == 422
    assert client.put("/api/messages/settings", headers=owner, json={"remind_after": [0]}).status_code == 422
    r = client.put("/api/messages/settings", headers=owner, json={"remind_before": [1, 10, 5], "remind_after": [5, 2]})
    assert r.status_code == 200 and r.json()["remind_before"] == [10, 5, 1] and r.json()["remind_after"] == [2, 5]


# ---------------- language and UPI line ----------------

def test_language_choice(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    client.put("/api/messages/settings", headers=owner, json={"msg_lang": "te"})
    assert prep(client, owner, kind="welcome", member_id=m["id"])["lang"] == "te"
    client.patch(f"/api/members/{m['id']}", headers=owner, json={"msg_lang": "hi"})
    assert prep(client, owner, kind="welcome", member_id=m["id"])["lang"] == "hi"
    assert client.get(f"/api/members/{m['id']}", headers=owner).json()["msg_lang"] == "hi"
    client.patch(f"/api/members/{m['id']}", headers=owner, json={"msg_lang": None})
    assert prep(client, owner, kind="welcome", member_id=m["id"])["lang"] == "te"
    assert prep(client, owner, kind="welcome", member_id=m["id"], lang="en")["lang"] == "en"


def test_upi_link_optional(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    ends_in(m["id"], 3)
    # no UPI ID yet: the default text uses {upi_id}, so it can't be opened
    p = prep(client, owner, kind="reminder", member_id=m["id"])
    assert p["problem"] == "upi_id" and p["links"] is None
    assert client.put("/api/messages/settings", headers=owner, json={"upi_link": True}).status_code == 400
    set_upi(client, owner)
    assert "upi://" not in prep(client, owner, kind="reminder", member_id=m["id"])["text"]
    assert client.put("/api/messages/settings", headers=owner, json={"upi_link": True}).status_code == 200
    t = prep(client, owner, kind="reminder", member_id=m["id"])["text"]
    last = t.splitlines()[-1]
    assert last.startswith("Pay by UPI: upi://pay?pa=ironparadise@okaxis") and "am=1000.00" in last
    assert f"tn={m['code']}" in last and "ironparadise@okaxis" in t.splitlines()[0]


def test_bad_phone_problem(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    ends_in(m["id"], 3)
    with SessionLocal() as db:
        db.get(Member, m["id"]).user.phone = "12345"
        db.commit()
    p = prep(client, owner, kind="reminder", member_id=m["id"])
    assert p["problem"] == "phone" and p["links"] is None and p["text"]
    row = next(x for x in dash(client, owner)["renew_soon"] if x["id"] == m["id"])
    assert row["remind"]["problem"] == "phone"


# ---------------- reminder days ----------------

def test_due_point_rules():
    b, a = [7, 3, 1], [1, 3, 7]
    end = T
    for days, due in ((7, True), (3, True), (1, True), (5, True), (4, False), (2, True), (0, True), (-1, True),
                      (-3, True), (-7, True), (-8, True), (-10, False), (6, True), (10, False)):
        assert (messaging.due_point(T + timedelta(days=days), T, b, a) is not None) is due, days
    assert messaging.due_point(None, T, b, a) is None
    assert messaging.due_point(end, T, [], []) is None


def test_reminder_due_and_logging(client, owner):
    set_upi(client, owner)
    ids = {}
    for i, d in enumerate((3, 5, 4, -1, -10)):
        ids[d] = add_member(client, owner, phone=f"90000001{i:02d}", plan_id=plan_id(client, owner))["id"]
        ends_in(ids[d], d)
    # ends in 5: its "7 days before" day was 2 days ago; reminded then, so not due again
    log(client, owner, ids[5], at=now_utc() - timedelta(days=2))
    d = dash(client, owner)
    rows = {x["id"]: x for x in d["renew_soon"]}
    assert rows[ids[3]]["due_today"] is True and rows[ids[-1]]["due_today"] is True
    assert rows[ids[5]]["due_today"] is False and rows[ids[5]]["last_reminded_at"]
    assert rows[ids[4]]["due_today"] is False  # its 7-day point was 3 days ago: missed
    assert d["reminders_due"] == 2
    # Remind: logged, so no longer due; "not sent" brings it back
    lid = log(client, owner, ids[3])
    assert dash(client, owner)["reminders_due"] == 1
    assert client.post(f"/api/messages/{lid}/outcome", headers=owner, json={"status": "skipped"}).status_code == 200
    assert dash(client, owner)["reminders_due"] == 2
    assert client.post(f"/api/messages/{lid}/outcome", headers=owner, json={"status": "sent"}).status_code == 409
    old = log(client, owner, ids[3], at=now_utc() - timedelta(hours=25))
    assert client.post(f"/api/messages/{old}/outcome", headers=owner, json={"status": "sent"}).status_code == 409
    assert client.post("/api/messages/log", headers=owner, json={"member_id": ids[3], "kind": "spam", "text": "x"}).status_code == 422
    assert client.post("/api/messages/log", headers=owner, json={"member_id": 9999, "kind": "welcome", "text": "x"}).status_code == 404


def test_reminded_counts_in_gym_days(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    ends_in(m["id"], 3)  # due point: today
    # 23:50 gym time yesterday is before today's due point; 00:10 today is not
    log(client, owner, m["id"], at=datetime.combine(T - timedelta(days=1), time(23, 50), tzinfo=settings.tz))
    assert dash(client, owner)["reminders_due"] == 1
    log(client, owner, m["id"], at=datetime.combine(T, time(0, 10), tzinfo=settings.tz))
    assert dash(client, owner)["reminders_due"] == 0


def test_hide_reminded_toggle(client, owner):
    set_upi(client, owner)
    ids = []
    # (ends in, reminded days ago): today; 2 days ago and not due (next day is end-3); 3 days ago;
    # 2 days ago but due again today (end-1), so it still shows
    for i, (end, ago) in enumerate(((4, 0), (4, 2), (4, 3), (1, 2))):
        mid = add_member(client, owner, phone=f"90000002{i:02d}", plan_id=plan_id(client, owner))["id"]
        ends_in(mid, end)
        log(client, owner, mid, at=now_utc() - timedelta(days=ago))
        ids.append(mid)
    full = dash(client, owner)
    assert full["renew_soon_total"] == 4
    hid = client.get("/api/dashboard?hide_reminded=true", headers=owner).json()
    assert hid["renew_soon_total"] == 2 and {x["id"] for x in hid["renew_soon"]} == {ids[2], ids[3]}
    assert next(x for x in hid["renew_soon"] if x["id"] == ids[3])["due_today"] is True
    more = client.get("/api/dashboard/renew-soon?hide_reminded=true&offset=0", headers=owner).json()
    assert more["total"] == 2


# ---------------- rounds ----------------

def test_reminder_round(client, owner):
    set_upi(client, owner)
    ids = []
    for i, dd in enumerate((1, 3, -1)):
        mid = add_member(client, owner, phone=f"90000003{i:02d}", plan_id=plan_id(client, owner))["id"]
        ends_in(mid, dd)
        ids.append(mid)
    gone = add_member(client, owner, phone="9000000399", plan_id=plan_id(client, owner))["id"]
    ends_in(gone, 1)
    client.post(f"/api/members/{gone}/left", headers=owner, json={"reason": "moved"})
    log(client, owner, ids[1])
    r = client.get("/api/messages/round?kind=reminders", headers=owner).json()
    got = [x["member"]["id"] for x in r["items"]]
    assert got == [ids[0], ids[2]] and r["total"] == 2  # ends tomorrow, then ended yesterday
    assert all(x["prepared"]["links"] for x in r["items"])
    order = [x["id"] for x in dash(client, owner)["renew_soon"] if x["id"] in got]
    assert order == got


def test_offer_round(client, owner):
    set_upi(client, owner)
    pid = plan_id(client, owner)
    soon = add_member(client, owner, phone="9000000401", plan_id=pid)["id"]
    ends_in(soon, 10)
    lapsed = add_member(client, owner, phone="9000000402", plan_id=pid)["id"]
    lapse(lapsed, 60)
    long_gone = add_member(client, owner, phone="9000000403", plan_id=pid)["id"]
    lapse(long_gone, 120)
    o = client.post("/api/offers", headers=owner, json={
        "name": "Diwali offer", "kind": "percent", "value": 20, "starts_on": str(T), "ends_on": str(T + timedelta(days=5)),
        "plan_ids": [], "code": "DIWALI"}).json()
    r = client.get(f"/api/messages/round?kind=offer&offer_id={o['id']}", headers=owner).json()
    assert sorted(x["member"]["id"] for x in r["items"]) == sorted([soon, lapsed])
    t = next(x for x in r["items"] if x["member"]["id"] == soon)["prepared"]["text"]
    assert "Diwali offer" in t and "₹800 instead of ₹1,000" in t
    assert t.endswith("\nCode: DIWALI")  # a coded offer needs the code at the desk
    client.post("/api/messages/log", headers=owner, json={"member_id": soon, "kind": "offer", "text": t, "offer_id": o["id"]})
    r = client.get(f"/api/messages/round?kind=offer&offer_id={o['id']}", headers=owner).json()
    assert [x["member"]["id"] for x in r["items"]] == [lapsed]
    # new-members-only: everyone here has paid, so nobody
    with SessionLocal() as db:
        db.get(Offer, o["id"]).new_members_only = True
        db.commit()
    assert client.get(f"/api/messages/round?kind=offer&offer_id={o['id']}", headers=owner).json()["total"] == 0


# ---------------- welcome and receipt ----------------

def test_welcome_after_approve(client, owner):
    set_upi(client, owner)
    jr = submitted(client, owner)
    r = approve(client, owner, jr["id"]).json()
    assert r["renewed"] is False
    p = prep(client, owner, kind="welcome", member_id=r["member"]["id"])
    assert r["member"]["code"] in p["text"] and "finger" in p["text"] and "Timings:" in p["text"]
    jr2 = submitted(client, owner, phone="9876500009")
    r2 = approve(client, owner, jr2["id"], renew_member_id=r["member"]["id"]).json()
    assert r2["renewed"] is True


def test_receipt_message(client, owner):
    set_upi(client, owner)
    m = add_member(client, owner)
    p = pay(client, owner, m["id"]).json()
    t = prep(client, owner, kind="receipt", receipt_no=p["receipt_no"])["text"]
    end = datetime.fromisoformat(p["period_end"]).date()
    assert p["receipt_no"] in t and "₹1,000" in t and f"{end.day} {end:%b %Y}" in t
    client.post(f"/api/payments/{p['id']}/void", headers=owner, json={"reason": "wrong member"})
    assert client.get("/api/messages/prepare", headers=owner, params={"kind": "receipt", "receipt_no": p["receipt_no"]}).status_code == 409
    assert client.get("/api/messages/prepare", headers=owner, params={"kind": "receipt", "receipt_no": "R0000"}).status_code == 404


def test_reminder_refused_for_left_or_no_plan(client, owner):
    m = add_member(client, owner)
    r = client.get("/api/messages/prepare", headers=owner, params={"kind": "reminder", "member_id": m["id"]})
    assert r.status_code == 400 and "no plan" in r.json()["detail"]


# ---------------- speed, history, merge ----------------

def test_dashboard_and_round_query_count_constant(client, owner):
    set_upi(client, owner)
    a = seed(20)
    with SessionLocal() as db:
        for mid in a[:5]:
            db.add(MessageLog(member_id=mid, kind="reminder_before", lang="en", text="x", opened_at=now_utc()))
        db.add(Offer(name="Auto", kind="percent", value=10, starts_on=T, ends_on=T, is_active=True))
        db.commit()
    with Count() as small:
        dash(client, owner)
    with Count() as small_round:
        client.get("/api/messages/round?kind=reminders", headers=owner)
    seed(200)
    with Count() as big:
        dash(client, owner)
    with Count() as big_round:
        client.get("/api/messages/round?kind=reminders", headers=owner)
    assert big.n == small.n and big_round.n == small_round.n, (small.n, big.n, small_round.n, big_round.n)


def test_timeline_shows_messages(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner))
    log(client, owner, m["id"])
    log(client, owner, m["id"], status="skipped")
    items = [i for i in client.get(f"/api/members/{m['id']}/timeline", headers=owner).json() if i["kind"] == "message"]
    assert len(items) == 1 and items[0]["who"] == "Gym Owner" and items[0]["message_kind"] == "reminder_before"


def test_merge_moves_message_log(client, owner):
    a = add_member(client, owner, plan_id=plan_id(client, owner))
    b = add_member(client, owner, name="Ravi K", phone="9876500002", plan_id=plan_id(client, owner))
    log(client, owner, b["id"])
    r = client.post(f"/api/members/{a['id']}/merge", headers=owner,
                    json={"other_id": b["id"], "phone_from": "other", "machine_id_from": "other", "reason": "added twice"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert {x.member_id for x in db.scalars(select(MessageLog))} == {a["id"]}


def test_demo_defaults_in_sync():
    demo = Path(__file__).resolve().parents[2] / "frontend" / "src" / "demo" / "messageDefaults.json"
    if not demo.exists():
        pytest.skip("frontend not here")
    assert demo.read_bytes() == (Path(messaging.__file__).parent / "message_defaults.json").read_bytes()


def test_whatsapp_mode_config():
    assert any("WHATSAPP_MODE" in p for p in production_problems(Settings(env={"WHATSAPP_MODE": "cloud"})))
    assert not any("WHATSAPP_MODE" in p for p in production_problems(Settings(env={})))


# ---------------- migration ----------------

def test_migration_0008_up_down_up(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'w.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "head")
        names = set(inspect(conn).get_table_names())
        assert {"message_log", "message_templates"} <= names
        assert "msg_lang" in {c["name"] for c in inspect(conn).get_columns("members")}
        command.downgrade(manage.alembic_config(conn), "0007")
        assert "message_log" not in set(inspect(conn).get_table_names())
        assert "remind_before" not in {c["name"] for c in inspect(conn).get_columns("gym_settings")}
        command.upgrade(manage.alembic_config(conn), "head")


def test_migration_0008_downgrade_refuses_with_history(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'r.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "head")
        conn.execute(text("INSERT INTO message_templates (kind, lang, body, updated_at) "
                          "VALUES ('welcome', 'en', 'Hi', '2026-12-01 04:30:00')"))
    with eng.begin() as conn:
        with pytest.raises(RuntimeError, match="edited messages"):
            command.downgrade(manage.alembic_config(conn), "0007")
    with eng.begin() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM message_templates")).scalar() == 1
