"""Add customer accounts, browser sessions and scoped API keys."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261205_0004"
down_revision = "20261205_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_web_users_email"),
    )
    op.create_index("web_users_active_idx", "web_users", ["is_active"], unique=False)

    op.create_table(
        "developer_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_developer_sessions_token_hash"),
    )
    op.create_index(
        "developer_sessions_user_expiry_idx",
        "developer_sessions",
        ["user_id", "expires_at"],
        unique=False,
    )

    op.create_table(
        "developer_api_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("key_prefix", sa.String(length=24), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_developer_api_keys_key_hash"),
    )
    op.create_index(
        "developer_api_keys_user_created_idx",
        "developer_api_keys",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "developer_api_keys_prefix_idx",
        "developer_api_keys",
        ["key_prefix", "revoked_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("developer_api_keys_prefix_idx", table_name="developer_api_keys")
    op.drop_index("developer_api_keys_user_created_idx", table_name="developer_api_keys")
    op.drop_table("developer_api_keys")
    op.drop_index("developer_sessions_user_expiry_idx", table_name="developer_sessions")
    op.drop_table("developer_sessions")
    op.drop_index("web_users_active_idx", table_name="web_users")
    op.drop_table("web_users")
