"""Add Metrapi sync, encrypted integration config and per-user Telegram links."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261220_0009"
down_revision = "20261205_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.add_column(
        "web_users",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE web_users SET is_admin = TRUE WHERE id = "
        "(SELECT id FROM web_users ORDER BY created_at ASC LIMIT 1) "
        "AND NOT EXISTS (SELECT 1 FROM web_users WHERE is_admin = TRUE)"
    )
    op.add_column("property_objects", sa.Column("metrapi_group_id", sa.String(length=120), nullable=True))
    op.create_unique_constraint(
        "uq_property_objects_metrapi_group_id", "property_objects", ["metrapi_group_id"]
    )

    op.create_table(
        "integration_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("metrapi_key_enc", sa.Text(), nullable=True),
        sa.Column("telegram_bot_token_enc", sa.Text(), nullable=True),
        sa.Column("telegram_proxy_enc", sa.Text(), nullable=True),
        sa.Column("telegram_bot_username", sa.String(length=80), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "metrapi_search_cursors",
        sa.Column("saved_search_id", sa.Uuid(), nullable=False),
        sa.Column("filter_snapshot", json_type, nullable=False),
        sa.Column("items_cursor", sa.Text(), nullable=True),
        sa.Column("items_started", sa.Boolean(), nullable=False),
        sa.Column("seeded", sa.Boolean(), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["saved_search_id"], ["saved_searches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("saved_search_id"),
    )
    op.create_table(
        "metrapi_feed_scopes",
        sa.Column("scope_hash", sa.String(length=64), nullable=False),
        sa.Column("filters", json_type, nullable=False),
        sa.Column("cursor", sa.Text(), nullable=True),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("scope_hash"),
    )
    op.create_index(
        "metrapi_feed_scopes_poll_idx", "metrapi_feed_scopes", ["last_polled_at"], unique=False
    )
    op.create_table(
        "realty_worker_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("feed_cursor", sa.Text(), nullable=True),
        sa.Column("feed_scope_hash", sa.String(length=64), nullable=True),
        sa.Column("delisted_cursor", sa.Text(), nullable=True),
        sa.Column("telegram_update_offset", sa.BigInteger(), nullable=True),
        sa.Column("next_channel", sa.String(length=20), nullable=False),
        sa.Column("last_metrapi_request_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_worker_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "telegram_links",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.String(length=80), nullable=False),
        sa.Column("username", sa.String(length=80), nullable=True),
        sa.Column("first_name", sa.String(length=120), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("chat_id", name="uq_telegram_links_chat_id"),
    )
    op.create_index("telegram_links_enabled_idx", "telegram_links", ["enabled"], unique=False)
    op.create_table(
        "telegram_link_tokens",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_index(
        "telegram_link_tokens_user_expiry_idx",
        "telegram_link_tokens",
        ["user_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "telegram_deliveries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("saved_search_id", sa.Uuid(), nullable=False),
        sa.Column("event_seq", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column("message_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["saved_search_id"], ["saved_searches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "saved_search_id", "event_seq", name="uq_telegram_delivery_event"),
    )
    op.create_index("telegram_deliveries_sent_idx", "telegram_deliveries", ["sent_at"], unique=False)
    op.create_index("telegram_deliveries_due_idx", "telegram_deliveries", ["status", "next_attempt_at"], unique=False)


def downgrade() -> None:
    op.drop_index("telegram_deliveries_due_idx", table_name="telegram_deliveries")
    op.drop_index("telegram_deliveries_sent_idx", table_name="telegram_deliveries")
    op.drop_table("telegram_deliveries")
    op.drop_index("telegram_link_tokens_user_expiry_idx", table_name="telegram_link_tokens")
    op.drop_table("telegram_link_tokens")
    op.drop_index("telegram_links_enabled_idx", table_name="telegram_links")
    op.drop_table("telegram_links")
    op.drop_table("realty_worker_state")
    op.drop_index("metrapi_feed_scopes_poll_idx", table_name="metrapi_feed_scopes")
    op.drop_table("metrapi_feed_scopes")
    op.drop_table("metrapi_search_cursors")
    op.drop_table("integration_settings")
    op.drop_constraint("uq_property_objects_metrapi_group_id", "property_objects", type_="unique")
    op.drop_column("property_objects", "metrapi_group_id")
    op.drop_column("web_users", "is_admin")
