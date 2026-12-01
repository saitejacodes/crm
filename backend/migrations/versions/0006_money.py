"""Money: plans may run in calendar months, payments say where they came from and can be undone.

- plans.duration_months: when set it wins over duration_days (15 Jan -> 14 Feb). Only the 4 standard
  plans are switched (name AND days must match); existing periods keep their dates.
- payments.source: desk | join | member_upi (backfilled from history).
- payments.voided_*: a payment recorded by mistake is marked void, never deleted.

Revision ID: 0006
Revises: 0005
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

STANDARD = [("monthly", 30, 1), ("quarterly", 90, 3), ("half-yearly", 180, 6), ("yearly", 365, 12)]


def upgrade() -> None:
    with op.batch_alter_table("plans") as b:
        b.add_column(sa.Column("duration_months", sa.Integer(), nullable=True))
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("source", sa.String(length=10), nullable=False, server_default="desk"))
        b.add_column(sa.Column("voided_at", UTCDateTime(), nullable=True))
        b.add_column(sa.Column("voided_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("void_reason", sa.String(length=200), nullable=True))
        b.create_foreign_key("fk_payments_voided_by_users", "users", ["voided_by"], ["id"])
        b.create_index("ix_payments_verified_at", ["verified_at"])

    conn = op.get_bind()
    now = datetime.now(timezone.utc)
    add_audit = sa.text(
        "INSERT INTO audit_log (user_id, action, entity, entity_id, before, after, reason, at) "
        "VALUES (NULL, 'plan_length_months', 'plan', :id, :b, :a, 'migration 0006', :t)"
    ).bindparams(sa.bindparam("b", type_=sa.JSON), sa.bindparam("a", type_=sa.JSON), sa.bindparam("t", type_=UTCDateTime()))
    for name, days, months in STANDARD:
        rows = conn.execute(sa.text("SELECT id FROM plans WHERE lower(name) = :n AND duration_days = :d"),
                            {"n": name, "d": days}).scalars().all()
        for pid in rows:
            conn.execute(sa.text("UPDATE plans SET duration_months = :m WHERE id = :id"), {"m": months, "id": pid})
            conn.execute(add_audit, {"id": pid, "b": {"duration_days": days}, "a": {"duration_months": months}, "t": now})

    # where each payment came from: a member's own UPI (staff confirmed or rejected it), the first payment
    # of a member who joined by the QR form, otherwise the desk
    conn.execute(sa.text(
        "UPDATE payments SET source = 'member_upi' WHERE status IN ('pending', 'rejected') OR id IN ("
        "SELECT entity_id FROM audit_log WHERE entity = 'payment' AND action IN ('payment_verify', 'payment_reject'))"))
    conn.execute(sa.text(
        "UPDATE payments SET source = 'join' WHERE source = 'desk' AND id IN ("
        " SELECT MIN(p.id) FROM payments p JOIN members m ON m.id = p.member_id"
        " WHERE m.source = 'qr_join' GROUP BY p.member_id)"))


def downgrade() -> None:
    conn = op.get_bind()
    if conn.execute(sa.text("SELECT COUNT(*) FROM payments WHERE status = 'void'")).scalar():
        raise RuntimeError("Some payments were undone (marked 'recorded by mistake'). Going back would lose "
                           "that record, so this downgrade is refused.")
    # a month plan the owner made (say 2 months) would silently turn into days
    std = " OR ".join(f"(lower(name) = '{n}' AND duration_days = {d} AND duration_months = {m})" for n, d, m in STANDARD)
    if conn.execute(sa.text(f"SELECT COUNT(*) FROM plans WHERE duration_months IS NOT NULL AND NOT ({std})")).scalar():
        raise RuntimeError("Some plans run in months and aren't one of the 4 standard plans. Going back would "
                           "change their length, so this downgrade is refused.")
    with op.batch_alter_table("payments") as b:
        b.drop_index("ix_payments_verified_at")
        b.drop_constraint("fk_payments_voided_by_users", type_="foreignkey")
        b.drop_column("void_reason")
        b.drop_column("voided_by")
        b.drop_column("voided_at")
        b.drop_column("source")
    with op.batch_alter_table("plans") as b:
        b.drop_column("duration_months")
