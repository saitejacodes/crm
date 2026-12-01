"""Setup commands. The API itself never writes to the database on startup; these do, on purpose.

    python -m app.manage init                   migrate, create the gym settings, the owner, the 4 plans
    python -m app.manage create-owner           add the owner login (asks for the password)
    python -m app.manage reset-owner-password   set a new owner password (logs out every device)

`init` is safe to run on every deploy: it only adds what is missing. It never deletes or re-seeds.
Passwords are typed at a hidden prompt, so they never land in shell history. For an unattended first
setup (Docker), `init` takes OWNER_PHONE / OWNER_PASSWORD / OWNER_NAME from the environment instead.
"""
import argparse
import getpass
import json
import re
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session

from .auth import end_all_sessions, hash_password, password_problem
from .config import settings
from .db import engine, migration_url
from .models import IclockLog, Plan, User
from .services import ensure_gym

BACKEND = Path(__file__).resolve().parents[1]

# placeholder prices until the owner sets the real ones (Settings -> Plans and prices)
DEFAULT_PLANS = [  # name, days (for sorting), calendar months, price
    ("Monthly", 30, 1, 1000), ("Quarterly", 90, 3, 2700), ("Half-yearly", 180, 6, 5000), ("Yearly", 365, 12, 9000),
]


def alembic_config(connection=None) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def migrate(target: str = "head", bind=None) -> None:
    """Upgrade the schema. A database made by the old create_all (tables but no alembic_version) is
    first marked as the baseline, so nothing is re-created and no data is touched."""
    if bind is None and settings.database_url_direct:
        bind = create_engine(migration_url(), poolclass=NullPool)  # Neon: straight to the database, not the pooler
    with (bind or engine).begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg = alembic_config(conn)
        if "users" in tables and "alembic_version" not in tables:
            print("Existing database from before migrations: marking it as the baseline (0001).")
            command.stamp(cfg, "0001")
        command.upgrade(cfg, target)


def _clean_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits[-10:] if len(digits) == 11 and digits.startswith("0") else digits


def _ask_password(phone: str) -> str:
    while True:
        pw = getpass.getpass("New owner password (hidden): ")
        if problem := password_problem(phone, pw):
            print(problem)
            continue
        if getpass.getpass("Type it again: ") != pw:
            print("The two passwords don't match. Try again.")
            continue
        return pw


def _owner_exists(db: Session) -> bool:
    return db.scalar(select(User.id).where(User.role == "owner").limit(1)) is not None


def _add_owner(db: Session, name: str, phone: str, password: str) -> None:
    if db.scalar(select(User.id).where(User.phone == phone)):
        raise SystemExit(f"{phone} is already used by another login.")
    db.add(User(name=name, phone=phone, password_hash=hash_password(password), role="owner"))
    db.flush()


def create_owner(db: Session, interactive: bool = True) -> bool:
    """Returns True if an owner was created."""
    if interactive:
        name = input("Owner name: ").strip() or settings.owner_name
        phone = _clean_phone(input("Owner mobile number (10 digits): "))
        if not re.fullmatch(r"[6-9]\d{9}", phone):
            raise SystemExit("That isn't a 10-digit mobile number.")
        _add_owner(db, name, phone, _ask_password(phone))
        return True
    phone, password = _clean_phone(settings.owner_phone), settings.owner_password
    if not phone or not password:
        return False
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        raise SystemExit("OWNER_PHONE must be a 10-digit mobile number.")
    if problem := password_problem(phone, password):
        raise SystemExit(f"OWNER_PASSWORD: {problem}")
    _add_owner(db, settings.owner_name, phone, password)
    return True


def init() -> None:
    migrate()
    with Session(engine) as db:
        ensure_gym(db)
        if not db.scalar(select(Plan.id).limit(1)):
            db.add_all(Plan(name=n, duration_days=d, duration_months=mo, price=p, is_active=True) for n, d, mo, p in DEFAULT_PLANS)
            print("Added the 4 standard plans with placeholder prices. Set the real prices in the app.")
        if not _owner_exists(db):
            made = create_owner(db, interactive=False)
            if not made and sys.stdin.isatty():
                print("No owner login yet. Let's create it.")
                made = create_owner(db, interactive=True)
            if not made:
                print("No owner login yet. Run: python -m app.manage create-owner")
        db.commit()
    print("Database is ready.")


def cmd_create_owner() -> None:
    with Session(engine) as db:
        if _owner_exists(db):
            raise SystemExit("An owner already exists. To change the password: python -m app.manage reset-owner-password")
        create_owner(db, interactive=True)
        db.commit()
    print("Owner created. You can log in now.")


def cmd_reset_owner_password() -> None:
    with Session(engine) as db:
        owners = list(db.scalars(select(User).where(User.role == "owner").order_by(User.id)))
        if not owners:
            raise SystemExit("There is no owner yet. Run: python -m app.manage create-owner")
        owner = owners[0]
        if len(owners) > 1:
            phone = _clean_phone(input("Which owner? Mobile number: "))
            owner = next((o for o in owners if o.phone == phone), None)
            if owner is None:
                raise SystemExit("No owner with that number.")
        owner.password_hash = hash_password(_ask_password(owner.phone))
        end_all_sessions(db, owner, "reset_by_command")
        db.commit()
    print("Password changed. Every device that was logged in as the owner has been logged out.")


class _Fake:
    """Swaps real names and machine IDs for made-up ones, the same fake each time a value comes back."""
    def __init__(self):
        self.names: dict[str, str] = {}
        self.pins: dict[str, str] = {}

    def pin(self, v: str) -> str:
        return self.pins.setdefault(v, str(9000 + len(self.pins)))

    def __call__(self, text: str) -> str:
        text = re.sub(r"\b(Name)=([^\t\r\n]*)",
                      lambda m: f"{m.group(1)}=" + (self.names.setdefault(m.group(2), f"PERSON {len(self.names) + 1}")
                                                   if m.group(2) else ""), text)
        text = re.sub(r"\b(PIN|Pin)=([^\t\r\n&]*)", lambda m: f"{m.group(1)}={self.pin(m.group(2))}", text)
        # punch lines start with the machine ID
        return re.sub(r"(?m)^([A-Za-z0-9]{1,20})(\t\d{4}-\d\d-\d\d )", lambda m: self.pin(m.group(1)) + m.group(2), text)


def cmd_iclock_log(out: str | None, keep_names: bool = False) -> None:
    """Write the machine debug log (ICLOCK_DEBUG) as JSON lines, oldest first. Names and machine IDs are
    replaced with made-up ones unless --keep-names, so the file can become a test case without real data."""
    with Session(engine) as db:
        rows = list(db.scalars(select(IclockLog).order_by(IclockLog.id)))
    fake = (lambda t: t) if keep_names else _Fake()
    lines = [json.dumps({"at": r.at.isoformat(), "serial": r.serial, "method": r.method, "path": r.path,
                         "query": fake(r.query), "body": fake(r.body), "reply": fake(r.reply)}, ensure_ascii=False)
             for r in rows]
    text = "\n".join(lines) + ("\n" if lines else "")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Wrote {len(rows)} entries to {out}.")
    else:
        print(text, end="")


def cmd_summary() -> None:
    """Row counts and money totals, to compare a restored backup with the live database."""
    from sqlalchemy import func

    from .models import Payment
    with Session(engine) as db:
        for t in ("members", "memberships", "payments", "attendance", "users", "punches", "device_users", "finger_templates"):
            print(f"{t}: {db.execute(text(f'SELECT COUNT(*) FROM {t}')).scalar()}")
        print("verified payments total:", db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.status == "verified")))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m app.manage", description=__doc__.split("\n")[0])
    p.add_argument("command", choices=["init", "migrate", "create-owner", "reset-owner-password", "iclock-log", "summary"])
    p.add_argument("--out", help="iclock-log: file to write")
    p.add_argument("--keep-names", action="store_true", help="iclock-log: keep real names and machine IDs (never commit that file)")
    args = p.parse_args(argv)
    {"init": init, "migrate": lambda: migrate(), "create-owner": cmd_create_owner,
     "reset-owner-password": cmd_reset_owner_password,
     "iclock-log": lambda: cmd_iclock_log(args.out, args.keep_names), "summary": cmd_summary}[args.command]()


if __name__ == "__main__":
    main()
