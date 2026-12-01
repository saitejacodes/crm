"""Machine hardening (Prompt 8): names in GBK or UTF-8, punches sent twice, what the machine's error codes
mean, at most 3 tries, the Rule 3 check just before a removal is sent, the owner's Retry and "Test one
member", and the 7-day debug log."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect, select, text

from app import manage
from app.config import settings
from app.db import SessionLocal
from app.models import Attendance, DeviceCommand, FingerTemplate, IclockLog, Punch
from app.services import now_utc, today_local
from conftest import login, set_sync_mode
from test_flows import add_member, plan_id
from test_offers_device import SN, _expire, ack_all, add_read_machine, device_cmds

FIXTURES = Path(__file__).parent / "fixtures" / "iclock"


def answer(client, text, code):
    """The machine answers every command in `text` with this return code."""
    ids = [line.split(":")[1] for line in text.strip().splitlines() if line.startswith("C:")]
    body = "\n".join(f"ID={i}&Return={code}&CMD=DATA" for i in ids)
    assert client.post(f"/iclock/devicecmd?SN={SN}", content=body).text == "OK"
    return [int(i) for i in ids]


def paid_member_on_machine(client, owner, mode="add_only"):
    set_sync_mode(mode)
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    add_read_machine(client, owner)
    return m


def wait_retry():
    """Let the few minutes between tries pass."""
    with SessionLocal() as db:
        for c in db.query(DeviceCommand).filter(DeviceCommand.sent_at.is_not(None)):
            c.sent_at = c.sent_at - timedelta(minutes=6)
        db.commit()


def cmd(cid):
    with SessionLocal() as db:
        c = db.get(DeviceCommand, cid)
        db.expunge(c)
        return c


# ---------------- what the machine sends ----------------

def test_gbk_and_utf8_names_are_read(client, owner):
    client.post("/api/devices", headers=owner, json={"serial": SN})
    gbk = "PIN=7\tName=张伟\tPri=0\n".encode("gbk")
    assert client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content=gbk).text == "OK: 1"
    utf = "PIN=8\tName=రవి Kumar\tPri=0\n".encode("utf-8")
    assert client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content=utf).text == "OK: 1"
    names = {u["pin"]: u["name"] for u in client.get("/api/devices/users", headers=owner).json()}
    assert names == {"7": "张伟", "8": "రవి Kumar"}


def test_too_large_upload_is_refused(client, owner):
    client.post("/api/devices", headers=owner, json={"serial": SN})
    big = b"x" * (10 * 1024 * 1024 + 1)
    assert client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=big).status_code == 413


def test_duplicate_punch_batch_is_stored_once(client, owner):
    m = paid_member_on_machine(client, owner)
    batch = f"{m['id']}\t{today_local()} 06:10:00\t0\t1\t0\n" * 2  # twice in one batch, too
    assert client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=batch).text == "OK: 1"
    assert client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=batch).text == "OK: 0"  # sent again
    with SessionLocal() as db:
        assert db.query(Punch).count() == 1 and db.query(Attendance).count() == 1


def test_attlog_ist_to_utc_and_gym_local_day(client, owner):
    m = paid_member_on_machine(client, owner)
    day = today_local()
    client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=f"{m['id']}\t{day} 00:30:00\t0\t1\t0\n")
    with SessionLocal() as db:
        p = db.scalars(select(Punch)).one()
        a = db.scalars(select(Attendance)).one()
    assert p.punched_at == datetime(day.year, day.month, day.day, 0, 30, tzinfo=settings.tz).astimezone(timezone.utc)
    assert p.punched_at.date() == day - timedelta(days=1)  # 19:00 UTC the evening before
    assert a.day == day  # but it's today in the gym


def test_recorded_bodies_parse(client, owner):
    """Every captured body (public samples now; the gym's own after day 1) is read without errors."""
    client.post("/api/devices", headers=owner, json={"serial": SN})
    files = sorted(FIXTURES.glob("*.txt"))
    assert files
    for f in files:
        lines = f.read_text(encoding="utf-8").splitlines()
        table = lines[0].split("table=")[1].split()[0]  # first line: "# sample, not from the gym · table=ATTLOG"
        body = "\n".join(line for line in lines[1:] if not line.startswith("#")) + "\n"
        r = client.post(f"/iclock/cdata?SN={SN}&table={table}", content=body.encode())
        assert r.status_code == 200 and r.text.startswith("OK: ") and int(r.text[4:]) > 0, (f.name, r.text)


# ---------------- error codes and tries ----------------

def test_failed_command_explained_and_retried_three_times(client, owner):
    m = paid_member_on_machine(client, owner)
    for n in range(3):
        out = device_cmds(client)
        assert "DATA UPDATE USERINFO" in out, n
        ids = answer(client, out, -1003)  # busy: worth trying again
        assert device_cmds(client) == "OK"  # but not straight away: a few minutes later
        wait_retry()
    assert device_cmds(client) == "OK"  # gave up after the third try
    c = cmd(ids[0])
    assert c.status == "failed" and c.attempts == 3 and c.return_code == "-1003"
    rows = client.get("/api/devices/commands", headers=owner).json()
    assert rows[0]["meaning"] == "The machine was busy" and rows[0]["attempts"] == 3
    assert rows[0]["what"] == "Add to machine" and rows[0]["member"]["id"] == m["id"]


def test_paid_member_left_off_is_tried_again_by_the_hourly_check(client, owner):
    m = paid_member_on_machine(client, owner)
    for _ in range(3):
        answer(client, device_cmds(client), -1003)
        wait_retry()
    assert device_cmds(client) == "OK"
    from app.models import Member
    with SessionLocal() as db:
        assert db.get(Member, m["id"]).device_enabled is None  # not on the machine as far as we know
    client.post("/api/devices/sync", headers=owner)  # what the hourly check does
    assert "DATA UPDATE USERINFO" in device_cmds(client)


def test_unconfirmed_add_with_fingerprint_is_sent_again_with_it(client, owner):
    """The add and its fingerprint went out together and neither was confirmed: both go again."""
    set_sync_mode("add_only")
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    with SessionLocal() as db:
        db.add(FingerTemplate(member_id=m["id"], fid=1, kind="FP", raw=f"PIN={m['id']}\tFID=1\tTMP=QUJD"))
        db.commit()
    add_read_machine(client, owner)
    first = device_cmds(client)
    assert "DATA UPDATE USERINFO" in first and "DATA UPDATE FINGERTMP" in first
    with SessionLocal() as db:
        for c in db.query(DeviceCommand).filter_by(status="sent"):
            c.sent_at = now_utc() - timedelta(minutes=16)
        db.commit()
    again = device_cmds(client)
    assert "DATA UPDATE USERINFO" in again and "DATA UPDATE FINGERTMP" in again


def test_add_not_sent_after_the_plan_ended(client, owner):
    """Queued while the machine was offline; the plan ended before it came back."""
    m = paid_member_on_machine(client, owner)
    _expire(m["id"])
    assert "USERINFO" not in device_cmds(client)
    from app.models import Member
    with SessionLocal() as db:
        c = db.scalars(select(DeviceCommand).where(DeviceCommand.command.like("DATA UPDATE USERINFO%"))).one()
        assert (c.status, c.return_code) == ("failed", "not_needed")
        assert db.get(Member, m["id"]).device_enabled is None  # it never reached the machine
    assert client.get("/api/devices/commands", headers=owner).json() == []  # nothing for the owner to do


def test_repeated_read_answer_adds_nobody_twice(client, owner):
    set_sync_mode("add_only")
    add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    client.post("/api/devices", headers=owner, json={"serial": SN})
    client.get(f"/iclock/cdata?SN={SN}")
    out = device_cmds(client)
    read_id = next(line.split(":")[1] for line in out.splitlines() if "QUERY USERINFO" in line)
    ack_all(client, out)
    ack_all(client, device_cmds(client))  # the adds went and were done
    client.post(f"/iclock/devicecmd?SN={SN}", content=f"ID={read_id}&Return=0&CMD=DATA")  # the same answer again
    with SessionLocal() as db:
        assert db.query(DeviceCommand).filter(DeviceCommand.command.like("DATA UPDATE USERINFO%")).count() == 1


def test_late_removal_answer_after_renewal_keeps_our_copy(client, owner):
    m = backed_up_and_expired(client, owner)
    client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content=f"PIN={m['id']}\tName=Ravi\tPri=0\n")
    client.post("/api/devices/sync", headers=owner)
    out = device_cmds(client)
    del_id = int(next(line.split(":")[1] for line in out.splitlines() if "DELETE" in line))
    with SessionLocal() as db:  # renewed while the machine was quiet
        from app.models import Membership
        for ms in db.query(Membership).filter_by(member_id=m["id"]):
            ms.start_date += timedelta(days=40)
            ms.end_date += timedelta(days=40)
        db.get(DeviceCommand, del_id).sent_at = now_utc() - timedelta(minutes=16)
        db.commit()
    client.post("/api/devices/sync", headers=owner)
    ack_all(client, device_cmds(client))  # the renewal's add is done
    client.post(f"/iclock/devicecmd?SN={SN}", content=f"ID={del_id}&Return=0&CMD=DATA")  # then the old removal's answer
    from app.models import DeviceUser
    with SessionLocal() as db:
        assert [(u.pin, u.member_id) for u in db.scalars(select(DeviceUser))] == [(str(m["id"]), m["id"])]


def test_machine_full_is_not_retried(client, owner):
    paid_member_on_machine(client, owner)
    ids = answer(client, device_cmds(client), -1001)
    assert device_cmds(client) == "OK"
    c = cmd(ids[0])
    assert c.status == "failed" and c.attempts == 1
    assert client.get("/api/devices/commands", headers=owner).json()[0]["meaning"] == "The machine is full"


def test_unconfirmed_command_gives_up_after_three_sends(client, owner):
    paid_member_on_machine(client, owner)
    for n in range(3):
        assert "DATA UPDATE USERINFO" in device_cmds(client), n
        with SessionLocal() as db:
            for c in db.query(DeviceCommand).filter_by(status="sent"):
                c.sent_at = now_utc() - timedelta(minutes=16)  # never confirmed, and the wait between tries passed
            db.commit()
    assert device_cmds(client) == "OK"
    rows = client.get("/api/devices/commands", headers=owner).json()
    assert rows and rows[0]["meaning"] == "The machine never answered"


def test_late_success_counts_but_late_failure_changes_nothing(client, owner):
    paid_member_on_machine(client, owner)
    ids = answer(client, device_cmds(client), -1001)  # failed for good
    answer(client, "".join(f"C:{i}:X\n" for i in ids), 0)  # then the machine says it did it after all
    assert cmd(ids[0]).status == "done"
    answer(client, "".join(f"C:{i}:X\n" for i in ids), -1003)
    assert cmd(ids[0]).status == "done"


def test_never_more_than_20_commands_per_poll(client, owner):
    add_read_machine(client, owner)
    with SessionLocal() as db:
        db.add_all([DeviceCommand(device_id=1, command="DATA QUERY USERINFO") for _ in range(25)])
        db.commit()
    assert device_cmds(client).count("C:") == 20
    assert device_cmds(client).count("C:") == 5


# ---------------- removing: Rule 3, again at the last moment ----------------

def backed_up_and_expired(client, owner):
    m = paid_member_on_machine(client, owner, mode="full")
    ack_all(client, device_cmds(client))
    client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content=f"FP PIN={m['id']}\tFID=6\tTMP=QUJDREVG\n")
    _expire(m["id"])
    return m


def test_delete_of_missing_user_counts_as_done(client, owner):
    m = backed_up_and_expired(client, owner)
    client.post("/api/devices/sync", headers=owner)
    out = device_cmds(client)
    assert f"DATA DELETE USERINFO PIN={m['id']}" in out
    ids = answer(client, out, -10)  # "not on the machine": the job is done
    assert cmd(ids[0]).status == "done"


def test_send_time_guard_never_deletes_unknown_or_unbacked(client, owner):
    set_sync_mode("full")
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    add_read_machine(client, owner)
    ack_all(client, device_cmds(client))
    _expire(m["id"])
    # someone on the machine who isn't a member
    client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content="PIN=99\tName=STAFF RAJU\tPri=0\n")
    with SessionLocal() as db:  # removals that got into the queue somehow
        db.add(DeviceCommand(device_id=1, member_id=None, command="DATA DELETE USERINFO PIN=99"))
        db.add(DeviceCommand(device_id=1, member_id=m["id"], command=f"DATA DELETE USERINFO PIN={m['id']}"))
        db.commit()
    assert "DELETE" not in device_cmds(client)
    with SessionLocal() as db:
        rows = db.scalars(select(DeviceCommand).where(DeviceCommand.command.like("DATA DELETE%"))).all()
        assert {(c.status, c.return_code) for c in rows} == {("failed", "not_safe")}


def test_delete_not_sent_after_renewal_or_mode_change(client, owner):
    m = backed_up_and_expired(client, owner)
    client.post("/api/devices/sync", headers=owner)
    set_sync_mode("add_only")
    set_sync_mode("full")
    with SessionLocal() as db:  # renewed in the meantime (the dates moved back)
        from app.models import Membership
        for ms in db.query(Membership).filter_by(member_id=m["id"]):
            ms.start_date += timedelta(days=40)
            ms.end_date += timedelta(days=40)
        db.commit()
    out = device_cmds(client)
    assert "DELETE" not in out


def test_retry_refused_when_delete_no_longer_safe(client, owner):
    m = backed_up_and_expired(client, owner)
    client.post("/api/devices/sync", headers=owner)
    ids = answer(client, device_cmds(client), -1001)
    del_id = next(i for i in ids if "DELETE" in cmd(i).command)
    set_sync_mode("add_only")
    r = client.post(f"/api/devices/commands/{del_id}/retry", headers=owner)
    assert r.status_code == 409 and r.json()["detail"] == "Not needed any more: the app only adds people right now."
    set_sync_mode("full")
    r = client.post(f"/api/devices/commands/{del_id}/retry", headers=owner)
    assert r.status_code == 200 and cmd(del_id).status == "pending" and cmd(del_id).attempts == 0
    assert client.post(f"/api/devices/commands/{del_id}/retry", headers=owner).status_code == 409  # not stuck now
    assert f"DATA DELETE USERINFO PIN={m['id']}" in device_cmds(client)


def test_retry_an_add(client, owner):
    paid_member_on_machine(client, owner)
    ids = answer(client, device_cmds(client), -1001)
    assert client.post(f"/api/devices/commands/{ids[0]}/retry", headers=owner).status_code == 200
    assert "DATA UPDATE USERINFO" in device_cmds(client)


def test_failed_list_hides_app_cancelled(client, owner):
    add_read_machine(client, owner)
    with SessionLocal() as db:
        db.add(DeviceCommand(device_id=1, command="DATA QUERY USERINFO", status="failed", return_code="replaced"))
        db.add(DeviceCommand(device_id=1, command="DATA QUERY USERINFO", status="failed", return_code="-1002"))
        db.commit()
    rows = client.get("/api/devices/commands", headers=owner).json()
    assert [r["meaning"] for r in rows] == ["This machine doesn't support that"]


# ---------------- test one member ----------------

def test_test_member_pushes_one_and_never_deletes(client, owner):
    m = add_member(client, owner, plan_id=plan_id(client, owner), payment_method="cash")
    add_read_machine(client, owner)
    r = client.post("/api/devices/test-member", headers=owner, json={"member_id": m["id"]})
    assert r.status_code == 400 and "Machine sync is off" in r.json()["detail"]
    set_sync_mode("add_only")
    ack_all(client, device_cmds(client))
    with SessionLocal() as db:
        db.add(FingerTemplate(member_id=m["id"], fid=1, kind="FP", raw="PIN=1\tFID=1\tTMP=QUJD"))
        db.commit()
    r = client.post("/api/devices/test-member", headers=owner, json={"member_id": m["id"]})
    assert r.status_code == 200 and r.json()["fingerprints"] == 1
    out = device_cmds(client)
    assert out.count("C:") == 2 and "DELETE" not in out and "DATA UPDATE FINGERTMP" in out
    ack_all(client, out)
    st = client.get(f"/api/devices/commands?ids={','.join(map(str, r.json()['command_ids']))}", headers=owner).json()
    assert {s["status"] for s in st} == {"done"}
    _expire(m["id"])
    r = client.post("/api/devices/test-member", headers=owner, json={"member_id": m["id"]})
    assert r.status_code == 400 and "plan isn't paid" in r.json()["detail"]
    with SessionLocal() as db:
        from app.models import GymSettings
        assert db.query(GymSettings).one().device_sync_mode == "add_only"  # never changed


def test_machine_tools_owner_only(client, owner):
    client.post("/api/users", headers=owner, json={"name": "Desk", "phone": "9111111111", "password": "desk-pass-91", "role": "staff"})
    staff = login(client, "9111111111", "desk-pass-91")
    assert client.get("/api/devices/commands", headers=staff).status_code == 403
    assert client.post("/api/devices/commands/1/retry", headers=staff).status_code == 403
    assert client.post("/api/devices/test-member", headers=staff, json={"member_id": 1}).status_code == 403


# ---------------- the debug log ----------------

def test_iclock_debug_log_records_redacts_and_expires(client, owner, monkeypatch):
    client.post("/api/devices", headers=owner, json={"serial": SN})
    tmpl = "FP PIN=7\tFID=1\tTMP=" + "A" * 500 + "\n"
    client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content=tmpl)
    with SessionLocal() as db:
        assert db.query(IclockLog).count() == 0  # off unless ICLOCK_DEBUG is set
    monkeypatch.setattr(settings, "iclock_debug", True)
    with SessionLocal() as db:
        db.add(IclockLog(serial=SN, method="GET", path="/iclock/cdata", query="", body="", reply="",
                         at=now_utc() - timedelta(days=8)))
        db.commit()
    client.post(f"/iclock/cdata?SN={SN}&table=OPERLOG", content=tmpl)
    with SessionLocal() as db:
        rows = db.scalars(select(IclockLog)).all()
    assert len(rows) == 1  # the 8-day-old one went
    assert "TMP=<500 chars>" in rows[0].body and "A" * 40 not in rows[0].body
    assert rows[0].reply == "OK: 1" and "table=OPERLOG" in rows[0].query
    client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content="PIN=7\tName=RAVI\tPasswd=4321\tCard=99887766\n")
    with SessionLocal() as db:
        body = db.scalars(select(IclockLog).order_by(IclockLog.id.desc())).first().body
    assert "4321" not in body and "99887766" not in body and "Passwd=<hidden>" in body


def test_iclock_log_export_hides_names_and_ids(client, owner, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings, "iclock_debug", True)
    client.post("/api/devices", headers=owner, json={"serial": SN})
    client.post(f"/iclock/cdata?SN={SN}&table=USERINFO", content="PIN=7\tName=RAVI KUMAR\tPri=0\n")
    client.post(f"/iclock/cdata?SN={SN}&table=ATTLOG", content=f"7\t{today_local()} 06:10:00\t0\t1\t0\n")
    out = tmp_path / "log.jsonl"
    manage.main(["iclock-log", "--out", str(out)])
    text = out.read_text(encoding="utf-8")
    assert "RAVI" not in text and "PERSON 1" in text
    assert "PIN=9000" in text and f"9000\\t{today_local()}" in text  # the same fake ID in both places


def test_migration_0010_up_down_up(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with eng.begin() as conn:
        command.upgrade(manage.alembic_config(conn), "0009")
        conn.execute(text("INSERT INTO devices (id, serial, name, is_active, attlog_stamp, operlog_stamp) "
                          "VALUES (1, 'X1', 'Entrance', 1, '0', '0')"))
        conn.execute(text("INSERT INTO device_commands (id, device_id, command, status, created_at) "
                          "VALUES (1, 1, 'DATA QUERY USERINFO', 'pending', '2026-11-30 04:30:00')"))
        command.upgrade(manage.alembic_config(conn), "head")
        assert conn.execute(text("SELECT attempts FROM device_commands")).scalar() == 0
        assert "iclock_log" in inspect(conn).get_table_names()
        command.downgrade(manage.alembic_config(conn), "0009")
        assert "iclock_log" not in inspect(conn).get_table_names()
        assert "attempts" not in {c["name"] for c in inspect(conn).get_columns("device_commands")}
        assert conn.execute(text("SELECT command FROM device_commands")).scalar() == "DATA QUERY USERINFO"
        command.upgrade(manage.alembic_config(conn), "head")
