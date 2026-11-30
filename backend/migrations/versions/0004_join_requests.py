"""QR join requests the owner approves, versioned terms, and the member's private health note and typed
signature.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# copied from the paper admission form (frontend/src/terms.ts); the owner edits it in Settings
TERMS = "\n".join([
    "Dress code: track or T-shirt and lower is a must.",
    "Chewing tobacco, gutkha and bubblegum are strictly prohibited.",
    "Payment should be made within the due date.",
    "If any damage is caused by the member, a person related to them, or anyone handling the equipment, "
    "they will be held responsible and charged for the replacement.",
    "Passing comments and disturbing others will lead to cancellation of membership without any prior notice.",
    "Membership fee is not refundable.",
    "During festivals and on Sundays, only the morning session will be open.",
    "The management reserves the right to change the fee structure.",
    "Heart (cardiac) patients must consult a doctor and exercise as per the doctor's advice. "
    "If not, the gym is not responsible.",
    "Anyone applying for membership should sign this application only after agreeing to the rules above.",
    "The gym is not responsible for any kind of health hazard during the time spent in the gym.",
    "Any health problems should be told to the instructor before joining, or else the management is not responsible.",
    "If other members are waiting for the treadmills (joggers), please make way for them after fifteen minutes.",
])


def upgrade() -> None:
    op.create_table(
        "terms_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.execute(sa.text("INSERT INTO terms_versions (id, text, created_at) VALUES (1, :t, CURRENT_TIMESTAMP)")
               .bindparams(t=TERMS))
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SELECT setval(pg_get_serial_sequence('terms_versions', 'id'), 1)")
    op.create_table(
        "join_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.Column("phone", sa.String(length=15), nullable=True),
        sa.Column("gender", sa.String(length=10), nullable=True),
        sa.Column("dob", sa.Date(), nullable=True),
        sa.Column("guardian_name", sa.String(length=80), nullable=True),
        sa.Column("address", sa.String(length=300), nullable=True),
        sa.Column("height_cm", sa.Integer(), nullable=True),
        sa.Column("weight_kg", sa.Integer(), nullable=True),
        sa.Column("qualification", sa.String(length=80), nullable=True),
        sa.Column("purpose", sa.String(length=120), nullable=True),
        sa.Column("preferred_timings", sa.String(length=40), nullable=True),
        sa.Column("emergency_contact_name", sa.String(length=80), nullable=True),
        sa.Column("emergency_contact_phone", sa.String(length=15), nullable=True),
        sa.Column("preferred_plan_id", sa.Integer(), sa.ForeignKey("plans.id"), nullable=True),
        sa.Column("utr", sa.String(length=30), nullable=True),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("health_note", sa.String(length=300), nullable=True),
        sa.Column("signed_name", sa.String(length=80), nullable=True),
        sa.Column("terms_version_id", sa.Integer(), sa.ForeignKey("terms_versions.id"), nullable=True),
        sa.Column("terms_accepted_at", UTCDateTime(), nullable=True),
        sa.Column("submitted_at", UTCDateTime(), nullable=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", UTCDateTime(), nullable=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=True),
        sa.Column("reject_reason", sa.String(length=200), nullable=True),
        sa.Column("client_ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
    )
    op.create_index("ix_join_requests_token_hash", "join_requests", ["token_hash"], unique=True)
    op.create_index("ix_join_requests_status", "join_requests", ["status"])
    op.create_index("ix_join_requests_phone", "join_requests", ["phone"])
    with op.batch_alter_table("members") as b:
        b.add_column(sa.Column("health_note", sa.Text(), nullable=True))
        b.add_column(sa.Column("signed_name", sa.String(length=80), nullable=True))
        b.add_column(sa.Column("terms_version_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_members_terms_version_id", "terms_versions", ["terms_version_id"], ["id"])


def downgrade() -> None:
    bind = op.get_bind()
    for sql, why in (
        ("SELECT 1 FROM join_requests WHERE status <> 'open' LIMIT 1", "join requests have been filled in"),
        ("SELECT 1 FROM members WHERE health_note IS NOT NULL OR signed_name IS NOT NULL LIMIT 1",
         "members have a health note or signature"),
        ("SELECT 1 FROM terms_versions WHERE id > 1 LIMIT 1", "the terms were edited"),
    ):
        if bind.execute(sa.text(sql)).first():
            raise RuntimeError(f"Can't undo migration 0004: {why}. Restore a backup instead.")
    with op.batch_alter_table("members") as b:
        b.drop_constraint("fk_members_terms_version_id", type_="foreignkey")
        b.drop_column("terms_version_id")
        b.drop_column("signed_name")
        b.drop_column("health_note")
    op.drop_index("ix_join_requests_phone", table_name="join_requests")
    op.drop_index("ix_join_requests_status", table_name="join_requests")
    op.drop_index("ix_join_requests_token_hash", table_name="join_requests")
    op.drop_table("join_requests")
    op.drop_table("terms_versions")
