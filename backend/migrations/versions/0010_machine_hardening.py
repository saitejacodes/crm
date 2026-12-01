"""Machine hardening: how many times each command was sent, a 7-day debug log of what the machine sends
(only while ICLOCK_DEBUG is on), and an index so a re-sent batch of punches is spotted quickly.

Going back drops these. The attempt counts and the debug log are working data; no gym data is lost.

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("device_commands") as b:
        b.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "iclock_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", UTCDateTime(), nullable=False),
        sa.Column("serial", sa.String(length=40), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=40), nullable=False),
        sa.Column("query", sa.String(length=400), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False),
    )
    op.create_index("ix_iclock_log_at", "iclock_log", ["at"])
    op.create_index("ix_punches_device_pin_at", "punches", ["device_id", "pin", "punched_at"])


def downgrade() -> None:
    op.drop_index("ix_punches_device_pin_at", table_name="punches")
    op.drop_index("ix_iclock_log_at", table_name="iclock_log")
    op.drop_table("iclock_log")
    with op.batch_alter_table("device_commands") as b:
        b.drop_column("attempts")
