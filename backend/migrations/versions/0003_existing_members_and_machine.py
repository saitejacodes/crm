"""Existing members and the machine: machine user IDs, record sources, machine users mirror,
sync mode, audit log, and members may share a phone.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

from app.models import UTCDateTime

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

LOGIN_ONLY = sa.text("role != 'member'")


def upgrade() -> None:
    with op.batch_alter_table("members") as b:
        b.add_column(sa.Column("device_pin", sa.String(length=20), nullable=True))
        b.add_column(sa.Column("source", sa.String(length=10), nullable=False, server_default="desk"))
        b.add_column(sa.Column("imported_at", UTCDateTime(), nullable=True))
    # existing members are on the machine under their id (that was the old rule)
    op.execute("UPDATE members SET device_pin = CAST(id AS VARCHAR(20))")
    op.execute("UPDATE members SET source = 'qr_join' WHERE terms_accepted_at IS NOT NULL")
    with op.batch_alter_table("members") as b:
        b.create_index("ix_members_device_pin", ["device_pin"], unique=True)

    with op.batch_alter_table("memberships") as b:
        b.add_column(sa.Column("source", sa.String(length=12), nullable=False, server_default="app"))
    with op.batch_alter_table("gym_settings") as b:
        b.add_column(sa.Column("device_sync_mode", sa.String(length=10), nullable=False, server_default="off"))

    with op.batch_alter_table("users") as b:
        b.drop_index("ix_users_phone")
        b.create_index("ix_users_phone", ["phone"], unique=False)
    op.create_index("uq_users_login_phone", "users", ["phone"], unique=True,
                    sqlite_where=LOGIN_ONLY, postgresql_where=LOGIN_ONLY)

    op.create_table(
        "device_users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("pin", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column("privilege", sa.Integer(), nullable=False),
        sa.Column("has_fingerprint", sa.Boolean(), nullable=False),
        sa.Column("template_count", sa.Integer(), nullable=False),
        sa.Column("raw", sa.Text(), nullable=True),
        sa.Column("last_seen_at", UTCDateTime(), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=True),
        sa.Column("ignored", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "pin", name="uq_device_user_pin"),
    )
    op.create_index("ix_device_users_device_id", "device_users", ["device_id"])
    op.create_index("ix_device_users_member_id", "device_users", ["member_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("at", UTCDateTime(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("entity", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_at", "audit_log", ["at"])


def downgrade() -> None:
    bind = op.get_bind()
    # Going back would silently lose who is on the machine, the audit trail, imported plans and machine IDs
    # that differ from the member number. Refuse instead.
    checks = (
        ("SELECT 1 FROM device_users LIMIT 1", "the machine's user list has been read"),
        ("SELECT 1 FROM audit_log LIMIT 1", "the audit log has entries"),
        ("SELECT 1 FROM gym_settings WHERE device_sync_mode <> 'off' LIMIT 1", "machine sync is switched on"),
        ("SELECT 1 FROM memberships WHERE source = 'import' LIMIT 1", "members were brought in from the register"),
        ("SELECT 1 FROM members WHERE device_pin IS NOT NULL AND device_pin <> CAST(id AS VARCHAR(20)) LIMIT 1",
         "some machine IDs differ from the member number"),
    )
    for sql, why in checks:
        if bind.execute(sa.text(sql)).first():
            raise RuntimeError(f"Can't undo migration 0003: {why}. Restore a backup instead.")
    shared = bind.execute(sa.text("SELECT phone FROM users GROUP BY phone HAVING COUNT(*) > 1")).first()
    if shared:
        raise RuntimeError(f"Members share a phone ({shared[0]}); the old schema needs unique phones. "
                           "Change those phones first.")
    op.drop_index("ix_audit_log_at", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_device_users_member_id", table_name="device_users")
    op.drop_index("ix_device_users_device_id", table_name="device_users")
    op.drop_table("device_users")
    op.drop_index("uq_users_login_phone", table_name="users")
    with op.batch_alter_table("users") as b:
        b.drop_index("ix_users_phone")
        b.create_index("ix_users_phone", ["phone"], unique=True)
    with op.batch_alter_table("gym_settings") as b:
        b.drop_column("device_sync_mode")
    with op.batch_alter_table("memberships") as b:
        b.drop_column("source")
    with op.batch_alter_table("members") as b:
        b.drop_index("ix_members_device_pin")
        b.drop_column("imported_at")
        b.drop_column("source")
        b.drop_column("device_pin")
