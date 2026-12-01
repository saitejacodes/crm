"""Join requests: when the visitor opened the link, who may edit it, and how many times it was saved.

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("join_requests") as b:
        b.add_column(sa.Column("opened_at", UTCDateTime(), nullable=True))
        b.add_column(sa.Column("edit_key_hash", sa.String(length=64), nullable=True))
        b.add_column(sa.Column("edits", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    # Safe to drop: a visitor who already sent the form just can't edit it from their phone any more.
    with op.batch_alter_table("join_requests") as b:
        b.drop_column("edits")
        b.drop_column("edit_key_hash")
        b.drop_column("opened_at")
