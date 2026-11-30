"""Timestamps become timezone-aware UTC; add the counters table for receipt numbers and member codes.

Before this, some columns were written by the database clock (UTC) and others by the app in naive
India time. Each column is converted according to who wrote it:
  - written by the DB (`now()`), treated as UTC: *.created_at
  - written by the app in gym time, converted from IST: payments.verified_at, attendance.check_in_at,
    punches.punched_at (machine clock), members.terms_accepted_at, workout_plans.updated_at,
    devices.last_seen, devices.last_sweep, device_commands.sent_at
Defaults move from the database (`now()`) to the app (models.now_utc).

Revision ID: 0002
Revises: 0001
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# (table, column, written as, nullable, had a DB default)
COLUMNS = [
    ("users", "created_at", "utc", False, True),
    ("memberships", "created_at", "utc", False, True),
    ("payments", "created_at", "utc", False, True),
    ("offers", "created_at", "utc", False, True),
    ("device_commands", "created_at", "utc", False, True),
    ("payments", "verified_at", "local", True, False),
    ("attendance", "check_in_at", "local", False, False),
    ("punches", "punched_at", "local", False, False),
    ("members", "terms_accepted_at", "local", True, False),
    ("workout_plans", "updated_at", "local", False, True),
    ("devices", "last_seen", "local", True, False),
    ("devices", "last_sweep", "local", True, False),
    ("device_commands", "sent_at", "local", True, False),
]


def _offset_minutes() -> int:
    # Asia/Kolkata has no daylight saving, so one offset is right for every stored value (SQLite only;
    # Postgres converts with the zone name)
    return int(datetime.now(settings.tz).utcoffset().total_seconds() // 60)


def _convert(to_utc: bool) -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    for table, col, written, nullable, had_default in COLUMNS:
        zone = "UTC" if written == "utc" else settings.timezone
        if pg:
            # naive -> timestamptz: "AT TIME ZONE zone" reads the naive value as that zone's wall clock;
            # timestamptz -> naive: gives that zone's wall clock back
            op.alter_column(
                table, col,
                type_=sa.DateTime(timezone=to_utc), existing_type=sa.DateTime(timezone=not to_utc),
                existing_nullable=nullable, postgresql_using=f"{col} AT TIME ZONE '{zone}'",
                **({"server_default": None if to_utc else sa.func.now(),
                    "existing_server_default": sa.func.now() if to_utc else None} if had_default else {}),
            )
            continue
        # SQLite has no time zones: shift the wall-clock values that were written in gym time
        if written == "local":
            sign = "-" if to_utc else "+"
            bind.execute(sa.text(
                f"UPDATE {table} SET {col} = datetime({col}, '{sign}{_offset_minutes()} minutes') "
                f"WHERE {col} IS NOT NULL"))
        if had_default:
            with op.batch_alter_table(table) as b:
                b.alter_column(col, existing_type=sa.DateTime(), existing_nullable=nullable,
                               server_default=None if to_utc else sa.func.now())


def upgrade() -> None:
    _convert(to_utc=True)
    op.create_table(
        "counters",
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("name"),
    )
    # Start above the numbers already given out, so none is ever reused:
    # member codes were M{id}, receipts were R{yymm}-{payment id}.
    bind = op.get_bind()
    members = bind.execute(sa.text("SELECT MAX(id) FROM members")).scalar() or 0
    receipts = bind.execute(sa.text("SELECT MAX(id) FROM payments WHERE receipt_no IS NOT NULL")).scalar() or 0
    today = datetime.now(settings.tz).date()
    fy = today.year if today.month >= 4 else today.year - 1
    counters = sa.table("counters", sa.column("name", sa.String), sa.column("value", sa.Integer))
    rows = [{"name": "member_code", "value": members}]
    if receipts:
        rows.append({"name": f"receipt:FY{fy}", "value": receipts})
    op.bulk_insert(counters, rows)


def downgrade() -> None:
    op.drop_table("counters")
    _convert(to_utc=False)
