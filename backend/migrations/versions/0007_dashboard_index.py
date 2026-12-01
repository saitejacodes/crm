"""Faster Today screen: index on memberships (member, status, end date).

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_memberships_member_status_end", "memberships", ["member_id", "status", "end_date"])


def downgrade() -> None:
    # only an index: no data is touched
    op.drop_index("ix_memberships_member_status_end", table_name="memberships")
