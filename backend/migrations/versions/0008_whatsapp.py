"""WhatsApp: message wording the owner edits, a log of messages opened, reminder settings, member language.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("gym_settings") as b:
        b.add_column(sa.Column("msg_lang", sa.String(length=2), nullable=False, server_default="en"))
        b.add_column(sa.Column("remind_before", sa.String(length=40), nullable=False, server_default="7,3,1"))
        b.add_column(sa.Column("remind_after", sa.String(length=40), nullable=False, server_default="1,3,7"))
        b.add_column(sa.Column("upi_link_in_reminder", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("members") as b:
        b.add_column(sa.Column("msg_lang", sa.String(length=2), nullable=True))
    op.create_table(
        "message_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("lang", sa.String(length=2), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.UniqueConstraint("kind", "lang", name="uq_message_template_kind_lang"),
    )
    op.create_table(
        "message_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("lang", sa.String(length=2), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False, server_default="wa_link"),
        sa.Column("status", sa.String(length=10), nullable=False, server_default="opened"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("sent_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("opened_at", UTCDateTime(), nullable=False),
        sa.Column("outcome_at", UTCDateTime(), nullable=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id"), nullable=True),
        sa.Column("offer_id", sa.Integer(), sa.ForeignKey("offers.id"), nullable=True),
    )
    op.create_index("ix_message_log_member_kind_at", "message_log", ["member_id", "kind", "opened_at"])


def downgrade() -> None:
    conn = op.get_bind()
    sent = conn.execute(sa.text("SELECT COUNT(*) FROM message_log")).scalar() or 0
    edited = conn.execute(sa.text("SELECT COUNT(*) FROM message_templates")).scalar() or 0
    if sent or edited:
        raise RuntimeError(f"Going back would delete the WhatsApp history ({sent} messages) and your edited "
                           f"messages ({edited}). Nothing was changed.")
    op.drop_index("ix_message_log_member_kind_at", table_name="message_log")
    op.drop_table("message_log")
    op.drop_table("message_templates")
    with op.batch_alter_table("members") as b:
        b.drop_column("msg_lang")
    with op.batch_alter_table("gym_settings") as b:
        b.drop_column("upi_link_in_reminder")
        b.drop_column("remind_after")
        b.drop_column("remind_before")
        b.drop_column("msg_lang")
