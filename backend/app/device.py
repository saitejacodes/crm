"""Fingerprint machine sync over the eSSL / ZKTeco ADMS ("push" / iclock) protocol.

The machine calls us (no static IP or PC needed at the gym):
  GET  /iclock/cdata?SN=..            handshake, we reply with options
  POST /iclock/cdata?SN=..&table=ATTLOG    punches  -> attendance
  POST /iclock/cdata?SN=..&table=OPERLOG   user + fingerprint enrolments -> template backup
  GET  /iclock/getrequest?SN=..       it polls for commands (add / remove members)
  POST /iclock/devicecmd?SN=..        it reports command results

Member PIN on the machine = member.device_pin. Existing members keep the user ID they already have
on the machine; new members get the next ID above everything we've seen (services.next_device_pin).

What the app may send depends on the gym's sync mode (GymSettings.device_sync_mode):
  off       only read the machine (DATA QUERY ...). This is the default until the owner goes live.
  add_only  add / update members and restore fingerprints, never delete anyone
  full      also remove expired / disabled members, and only if we hold their fingerprint backup
Members re-enrol never: fingerprints are kept in our DB and pushed back on renewal.
People on the machine who aren't our members (staff, old members) are never deleted.
"""
import json
import re
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, not_, or_, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Attendance, Device, DeviceCommand, DeviceUser, FingerTemplate, Member, Punch
from .services import get_gym, member_status, next_device_pin, now_utc

SWEEP_EVERY = timedelta(hours=1)
ONLINE_WITHIN = timedelta(minutes=10)  # the Machine page and the Today warning use the same window
RESEND_AFTER = timedelta(minutes=10)  # sent but never confirmed (machine rebooted, network dropped)


PIN_RE = re.compile(r"^[A-Za-z0-9]{1,20}$")
READ_COMMANDS = ["DATA QUERY USERINFO", "DATA QUERY FINGERTMP"]  # BIODATA is read if the machine sends it
MODES = ("off", "add_only", "full")


def _member_by_pin(db: Session, pin: str) -> Member | None:
    return db.scalar(select(Member).where(Member.device_pin == pin)) if PIN_RE.match(pin or "") else None


def pin_of(member: Member) -> str | None:
    return member.device_pin


def sync_mode(db: Session) -> str:
    return get_gym(db).device_sync_mode


def allowed(command: str, mode: str) -> bool:
    if mode == "full":
        return True
    if mode == "add_only":
        return not command.startswith("DATA DELETE")
    return command.startswith("DATA QUERY")  # off: reading only


def _clean(v: str) -> str:
    return v.replace("\t", " ").replace("\n", " ").replace("\r", " ")


def active_devices(db: Session) -> list[Device]:
    return list(db.scalars(select(Device).where(Device.is_active.is_(True))))


def queue(db: Session, member: Member | None, command: str, devices: list[Device] | None = None,
          mode: str | None = None) -> bool:
    """Queue a command for the machine(s), unless the sync mode forbids it."""
    if not allowed(command, mode or sync_mode(db)):
        return False
    for d in devices if devices is not None else active_devices(db):
        db.add(DeviceCommand(device_id=d.id, member_id=member.id if member else None, command=command))
    return True


def enable_commands(member: Member, privilege: int = 0) -> list[str]:
    pin = pin_of(member)
    cmds = [f"DATA UPDATE USERINFO PIN={pin}\tName={_clean(member.user.name)[:24]}\tPri={privilege}\tPasswd=\tCard=\tGrp=1\tTZ=0000000000000000\tVerify=0"]
    for t in member.templates:
        table = "FINGERTMP" if t.kind == "FP" else "BIODATA"
        # a backup taken under an older machine ID must go back under the member's current one
        raw = re.sub(r"^(PIN|Pin)=[^\t]*", rf"\g<1>={pin}", t.raw)
        cmds.append(f"DATA UPDATE {table} {raw}")
    return cmds


def device_read(db: Session, d: Device) -> bool:
    """Has the app seen who is on this machine? Until then it writes nothing to it."""
    return (db.scalar(select(DeviceUser.id).where(DeviceUser.device_id == d.id).limit(1)) is not None
            or db.scalar(select(DeviceCommand.id).where(
                DeviceCommand.device_id == d.id, DeviceCommand.command == "DATA QUERY USERINFO",
                DeviceCommand.status == "done").limit(1)) is not None)


def _holder(db: Session, d: Device, pin: str) -> DeviceUser | None:
    return db.scalar(select(DeviceUser).where(DeviceUser.device_id == d.id, DeviceUser.pin == pin))


def writable_devices(db: Session, member: Member, devices: list[Device]) -> list[Device]:
    """Machines where writing this member's ID is safe: already read, and the ID is free there or theirs."""
    out = []
    for d in devices:
        if not device_read(db, d):
            continue
        du = _holder(db, d, member.device_pin)
        if du is not None and du.member_id != member.id:
            continue
        out.append(d)
    return out


def machine_privilege(db: Session, member: Member) -> int:
    """Owner/trainer members can be machine admins; never demote or remove them."""
    return max(db.scalars(select(DeviceUser.privilege).where(DeviceUser.member_id == member.id)), default=0) or 0


def cancel_member_commands(db: Session, member: Member) -> int:
    """The member's machine ID changed or moved: anything still waiting under the old ID must never go out."""
    rows = db.scalars(select(DeviceCommand).where(
        DeviceCommand.member_id == member.id, DeviceCommand.status.in_(("pending", "sent")))).all()
    for c in rows:
        c.status, c.return_code = "failed", "replaced"
    return len(rows)


def withdraw_unsent_adds(db: Session, member: Member) -> int:
    """A payment was undone and the member has no plan now: an add that hasn't gone to the machine yet must
    never go. Only commands still waiting here are stopped (sent ones are already on the machine); nothing is
    deleted. If the machine never confirmed them, they are marked as not on it."""
    rows = db.scalars(select(DeviceCommand).where(
        DeviceCommand.member_id == member.id, DeviceCommand.status == "pending",
        DeviceCommand.command.like("DATA UPDATE USERINFO%"))).all()
    for c in rows:
        c.status, c.return_code = "failed", "payment_undone"
    on_machine = db.scalar(select(DeviceUser.id).where(DeviceUser.member_id == member.id).limit(1)) is not None or \
        db.scalar(select(DeviceCommand.id).where(
            DeviceCommand.member_id == member.id, DeviceCommand.status.in_(("sent", "done")),
            DeviceCommand.command.like("DATA UPDATE USERINFO%")).limit(1)) is not None
    if rows and not on_machine:
        member.device_enabled = None
    return len(rows)


def should_have_access(member: Member) -> bool:
    return member.user.is_active and member_status(member)["status"] in ("active", "expiring")


def sync_member(db: Session, member: Member, devices: list[Device] | None = None, mode: str | None = None) -> str:
    """Bring the machine in line with the member's plan. Returns what happened:
    enabled | disabled | unchanged | needs_fingerprint_backup | kept_add_only | sync_off | no_pin | no_device | pin_taken"""
    devices = devices if devices is not None else active_devices(db)
    if not devices:
        return "no_device"
    mode = mode or sync_mode(db)
    if mode == "off":
        return "sync_off"  # don't touch device_enabled: going live later must still push these members
    if not member.device_pin:
        return "no_pin"
    # never write over, or delete, someone else who holds this ID, or a machine we haven't read yet
    devices = writable_devices(db, member, devices)
    if not devices:
        return "pin_taken"
    want = should_have_access(member)
    pri = machine_privilege(db, member)
    if want and member.device_enabled is not True:
        for c in enable_commands(member, pri):
            queue(db, member, c, devices, mode)
        member.device_enabled = True
        return "enabled"
    if not want and member.device_enabled is True:
        if mode != "full":
            return "kept_add_only"
        if pri > 0:
            return "machine_admin"  # an admin on the machine (owner, trainer): the app never removes them
        if not member.templates:
            # Deleting now would wipe a fingerprint we can't restore; keep them and flag it.
            return "needs_fingerprint_backup"
        queue(db, member, f"DATA DELETE USERINFO PIN={pin_of(member)}", devices, mode)
        member.device_enabled = False
        return "disabled"
    return "unchanged"


def would_remove(member: Member) -> bool:
    """In full mode, would this member be removed from the machine right now?"""
    return member.device_enabled is True and bool(member.device_pin) and not should_have_access(member)


def sweep(db: Session) -> dict:
    """Daily expiry pass (run lazily from device polls, or on demand)."""
    devices = active_devices(db)
    mode = sync_mode(db)
    members = list(db.scalars(select(Member)))
    if mode == "off":
        return {"sync_off": len(members)}
    counts: dict[str, int] = {}
    for m in members:
        r = sync_member(db, m, devices, mode)
        counts[r] = counts.get(r, 0) + 1
    return counts


def push_all_members(db: Session, device: Device) -> int:
    """Put every paid-up member who isn't on this machine yet onto it. Only after the machine has been
    read, only where their ID is free, never while sync is off, never twice."""
    mode = sync_mode(db)
    if mode == "off" or not device.is_active or not device_read(db, device):
        return 0
    waiting = set(db.scalars(select(DeviceCommand.member_id).where(
        DeviceCommand.device_id == device.id, DeviceCommand.status.in_(("pending", "sent")),
        DeviceCommand.command.like("DATA UPDATE USERINFO%"))))
    n = 0
    for m in db.scalars(select(Member)):
        if not (m.device_pin and should_have_access(m)) or m.id in waiting:
            continue
        du = _holder(db, device, m.device_pin)
        if du is not None:
            continue  # already theirs on the machine, or someone else's ID: leave it
        for c in enable_commands(m, machine_privilege(db, m)):
            queue(db, m, c, [device], mode)
        m.device_enabled = True
        n += 1
    return n


# ---------------- protocol handlers ----------------

def get_device(db: Session, serial: str) -> Device:
    """Unknown machines are recorded as inactive until the owner approves them."""
    d = db.scalar(select(Device).where(Device.serial == serial))
    if d is None:
        d = Device(serial=serial, name="New machine", is_active=False, attlog_stamp="0", operlog_stamp="0")
        waiting = db.scalar(select(func.count()).select_from(Device).where(Device.is_active.is_(False))) or 0
        if waiting >= 20:
            return d  # someone is making up serials: answer, but don't store them
        db.add(d)
    d.last_seen = now_utc()
    db.flush()
    return d


def handshake_text(d: Device) -> str:
    return "\n".join([
        f"GET OPTION FROM: {d.serial}",
        f"ATTLOGStamp={d.attlog_stamp}",
        f"OPERLOGStamp={d.operlog_stamp}",
        "ATTPHOTOStamp=None",
        "ErrorDelay=30",
        "Delay=10",
        "TransTimes=00:00;14:05",
        "TransInterval=1",
        "TransFlag=TransData AttLog\tOpLog\tEnrollUser\tChgUser\tEnrollFP\tChgFP",
        "Realtime=1",
        "Encrypt=None",
    ]) + "\n"


def _kv(body: str) -> dict[str, str]:
    out = {}
    for part in body.split("\t"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def handle_attlog(db: Session, d: Device, text: str) -> int:
    n = 0
    seen: set[tuple[int, object]] = set()
    for line in text.splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 2 or not parts[0]:
            continue
        pin, ts = parts[0].strip(), parts[1].strip()
        try:
            # the machine's clock is set to gym time and sends no time zone
            local = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=settings.tz)
        except ValueError:
            continue
        at, day = local.astimezone(timezone.utc), local.date()
        n += 1
        member = _member_by_pin(db, pin)
        if member is None:
            db.add(Punch(device_id=d.id, pin=pin[:20], punched_at=at, result="unknown"))
            continue
        if member.device_enabled is None:
            member.device_enabled = True  # enrolled on the machine before this app: it is on there
        if not member.user.is_active:
            result = "disabled"
        elif member_status(member)["status"] in ("expired", "new"):
            result = "expired"
        else:
            result = "ok"
        db.add(Punch(device_id=d.id, pin=pin, member_id=member.id, punched_at=at, result=result))
        key = (member.id, day)
        if result == "ok" and key not in seen:
            seen.add(key)
            exists = db.scalar(select(Attendance).where(Attendance.member_id == member.id, Attendance.day == day))
            if not exists:
                db.add(Attendance(member_id=member.id, day=day, check_in_at=at, method="finger"))
    return n


TABLE_KIND = {"USERINFO": "USER", "FINGERTMP": "FP", "BIODATA": "BIODATA"}


def _du_raw(du: DeviceUser) -> dict:
    try:
        return json.loads(du.raw) if du.raw else {}
    except ValueError:
        return {}


def _save_template(db: Session, member: Member, kind: str, fid: int, body: str) -> None:
    t = db.scalar(select(FingerTemplate).where(FingerTemplate.member_id == member.id, FingerTemplate.fid == fid))
    if t is None:
        db.add(FingerTemplate(member_id=member.id, fid=fid, kind=kind, raw=body))
        db.flush()
    else:
        t.kind, t.raw = kind, body


def handle_users_upload(db: Session, d: Device, text: str, table: str | None = None) -> int:
    """Users and fingerprints the machine sends: as OPERLOG lines ("USER PIN=..", "FP PIN=..") or as
    table=USERINFO / FINGERTMP / BIODATA uploads (firmware differs). Everything is recorded in our
    mirror of the machine (device_users); fingerprints of linked members are also kept as backups."""
    n = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        head, _, rest = line.partition(" ")
        if head in ("USER", "FP", "BIODATA"):
            kind, body = head, rest
        elif table in TABLE_KIND:
            kind, body = TABLE_KIND[table], line
        else:
            continue
        kv = _kv(body)
        pin = kv.get("PIN") or kv.get("Pin") or ""
        if not PIN_RE.match(pin):
            continue
        du = db.scalar(select(DeviceUser).where(DeviceUser.device_id == d.id, DeviceUser.pin == pin))
        if du is None:
            du = DeviceUser(device_id=d.id, pin=pin, privilege=0, has_fingerprint=False, template_count=0, ignored=False)
            db.add(du)
        raw = _du_raw(du)
        fid = None
        if kind == "USER":
            du.name = (kv.get("Name") or "")[:120] or du.name
            pri = kv.get("Pri") or kv.get("Privilege") or ""
            if pri.isdigit() and len(pri) <= 3:
                du.privilege = int(pri)
            raw["user"] = body
        else:
            fid_s = kv.get("FID") or kv.get("No") or "0"
            if not fid_s.isdigit() or len(fid_s) > 3:
                continue
            fid = int(fid_s)
            raw.setdefault("templates", {})[f"{kind}:{fid}"] = body
            du.template_count = len(raw["templates"])
            du.has_fingerprint = True
        du.raw = json.dumps(raw)
        du.last_seen_at = now_utc()
        db.flush()
        if du.member_id is None and not du.ignored:
            m = _member_by_pin(db, pin)
            # it's them if the names agree, or if the app itself put them there (no name sent with a fingerprint)
            if m is not None and (same_person(du.name, m.user.name) or (not du.name and m.device_enabled is True)):
                du.member_id = m.id
        if du.member_id is not None:
            member = db.get(Member, du.member_id)
            if kind == "USER" or member.device_enabled is None:
                member.device_enabled = True  # they are on the machine
            if fid is not None:
                _save_template(db, member, kind, fid, body)
        n += 1
    return n


def same_person(machine_name: str | None, name: str) -> bool:
    """Machines keep short upper-case names ("PRIYA S"); match on the first word."""
    a, b = (machine_name or "").split(), name.split()
    return bool(a and b) and a[0].lower() == b[0].lower()


def pin_clashes(db: Session) -> list[dict]:
    """Members whose machine ID is held on the machine by somebody else (or somebody not matched yet)."""
    rows = db.execute(select(Member, DeviceUser).join(DeviceUser, DeviceUser.pin == Member.device_pin).where(
        or_(DeviceUser.member_id.is_(None), DeviceUser.member_id != Member.id))).all()
    seen, out = set(), []
    for m, du in rows:
        if m.id not in seen:
            seen.add(m.id)
            out.append({"member_id": m.id, "code": m.code, "name": m.user.name, "pin": m.device_pin,
                        "machine_name": du.name})
    return out


def handle_operlog(db: Session, d: Device, text: str) -> int:
    return handle_users_upload(db, d, text)


def queue_read_users(db: Session, d: Device) -> int:
    """Ask the machine to send every user and fingerprint it holds. Read-only, allowed in every mode."""
    waiting = set(db.scalars(select(DeviceCommand.command).where(
        DeviceCommand.device_id == d.id, DeviceCommand.status.in_(("pending", "sent")))))
    n = 0
    for c in READ_COMMANDS:
        if c not in waiting:
            db.add(DeviceCommand(device_id=d.id, member_id=None, command=c))
            n += 1
    return n


def first_read_if_needed(db: Session, d: Device) -> None:
    """On the handshake of an approved machine we've never read, read it."""
    if d.is_active and not db.scalar(select(DeviceUser.id).where(DeviceUser.device_id == d.id).limit(1)):
        queue_read_users(db, d)


def link_device_user(db: Session, du: DeviceUser, member: Member) -> None:
    """This person on the machine is this member: the member takes the machine's user ID."""
    other = db.scalar(select(Member).where(Member.device_pin == du.pin, Member.id != member.id))
    if other is not None:
        raise HTTPException(409, f"Machine ID {du.pin} is {other.user.name} ({other.code}) in the app. "
                                 f"Give {other.user.name} a new machine ID first.")
    for old in db.scalars(select(DeviceUser).where(DeviceUser.member_id == member.id, DeviceUser.id != du.id)):
        old.member_id = None
    if member.device_pin != du.pin:
        cancel_member_commands(db, member)
    member.device_pin = du.pin
    member.device_enabled = True
    du.member_id, du.ignored = member.id, False
    db.flush()
    for key, body in _du_raw(du).get("templates", {}).items():
        kind, _, fid = key.partition(":")
        if fid.isdigit():
            _save_template(db, member, kind, int(fid), body)


def unlink_device_user(db: Session, du: DeviceUser) -> Member | None:
    """Not this member after all. The ID stays with the person on the machine, so the member gets a new
    free ID. Their fingerprint backups stay. Returns the member if their ID changed."""
    m = db.get(Member, du.member_id) if du.member_id is not None else None
    du.member_id = None
    if m is None or m.device_pin != du.pin:
        return None
    cancel_member_commands(db, m)
    m.device_pin, m.device_enabled = None, None
    db.flush()
    m.device_pin = next_device_pin(db)
    return m


def _requeue_unconfirmed(db: Session, d: Device) -> None:
    """A command the machine took but never confirmed goes out again, unless a newer command for the
    same member has replaced it (re-sending an old "add" after a newer "remove" would let them back in)."""
    stale = db.scalars(select(DeviceCommand).where(
        DeviceCommand.device_id == d.id, DeviceCommand.status == "sent",
        DeviceCommand.sent_at < now_utc() - RESEND_AFTER)).all()
    for c in stale:
        newer = c.member_id is not None and db.scalar(select(DeviceCommand.id).where(
            DeviceCommand.device_id == d.id, DeviceCommand.member_id == c.member_id,
            DeviceCommand.id > c.id).limit(1))
        c.status = "failed" if newer else "pending"
        if newer:
            c.return_code = "replaced"


def next_commands(db: Session, d: Device, limit: int = 20) -> str:
    if d.last_sweep is None or now_utc() - d.last_sweep > SWEEP_EVERY:
        d.last_sweep = now_utc()
        sweep(db)
        db.flush()
    _requeue_unconfirmed(db, d)
    db.flush()
    q = select(DeviceCommand).where(DeviceCommand.device_id == d.id, DeviceCommand.status == "pending")
    # a command queued under an earlier mode waits until the mode allows it (never sent behind the owner's back)
    mode = sync_mode(db)
    if mode == "off":
        q = q.where(DeviceCommand.command.like("DATA QUERY%"))
    elif mode == "add_only":
        q = q.where(not_(DeviceCommand.command.like("DATA DELETE%")))
    cmds = list(db.scalars(q.order_by(DeviceCommand.id).limit(limit)))
    if not cmds:
        return "OK"
    for c in cmds:
        c.status, c.sent_at = "sent", now_utc()
    return "".join(f"C:{c.id}:{c.command}\n" for c in cmds)


def handle_cmd_results(db: Session, d: Device, text: str) -> int:
    n = 0
    for line in text.splitlines():
        fields = dict(p.split("=", 1) for p in line.strip().split("&") if "=" in p)
        if not fields.get("ID", "").isdigit():
            continue
        c = db.get(DeviceCommand, int(fields["ID"]))
        if c is None or c.device_id != d.id:
            continue
        code = fields.get("Return", "")[:20]
        c.return_code = code
        c.status = "done" if code.lstrip("-").isdigit() and int(code) >= 0 else "failed"
        if c.status == "done" and c.command == "DATA QUERY USERINFO":
            db.flush()
            push_all_members(db, d)  # read finished: now it's safe to add who is missing
        elif c.status == "done" and c.command.startswith("DATA DELETE USERINFO") and c.member_id:
            pin = _kv(c.command.split(" ", 3)[-1]).get("PIN")
            for du in db.scalars(select(DeviceUser).where(DeviceUser.device_id == d.id, DeviceUser.pin == pin,
                                                         DeviceUser.member_id == c.member_id)):
                db.delete(du)  # they are off the machine now; keep our copy of the machine true
        n += 1
    return n


def device_summary(db: Session, d: Device) -> dict:
    pending = db.scalar(select(func.count()).select_from(DeviceCommand).where(
        DeviceCommand.device_id == d.id, DeviceCommand.status.in_(("pending", "sent")))) or 0
    online = d.last_seen is not None and now_utc() - d.last_seen < ONLINE_WITHIN
    users = list(db.scalars(select(DeviceUser).where(DeviceUser.device_id == d.id)))
    return {"id": d.id, "serial": d.serial, "name": d.name, "is_active": d.is_active,
            "last_seen": d.last_seen, "online": online, "pending_commands": pending,
            "users_on_machine": len(users), "with_fingerprint": sum(u.has_fingerprint for u in users),
            "linked": sum(u.member_id is not None for u in users),
            "unlinked": sum(u.member_id is None and not u.ignored for u in users)}
