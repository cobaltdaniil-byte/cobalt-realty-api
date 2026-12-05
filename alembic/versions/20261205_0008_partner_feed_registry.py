"""Add authorized partner feed registry and ingestion run audit."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261205_0008"
down_revision = "20261205_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "partner_feeds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("partner_name", sa.String(length=160), nullable=False),
        sa.Column("source_keys", json_type, nullable=False),
        sa.Column("authorization_reference", sa.String(length=300), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=20), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_partner_feeds_name"),
    )
    op.create_index(
        "partner_feeds_active_idx",
        "partner_feeds",
        ["is_active", "last_run_at"],
        unique=False,
    )
    op.create_table(
        "partner_feed_ingestion_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("feed_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column("errors", json_type, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["feed_id"], ["partner_feeds.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "partner_feed_runs_feed_time_idx",
        "partner_feed_ingestion_runs",
        ["feed_id", "started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("partner_feed_runs_feed_time_idx", table_name="partner_feed_ingestion_runs")
    op.drop_table("partner_feed_ingestion_runs")
    op.drop_index("partner_feeds_active_idx", table_name="partner_feeds")
    op.drop_table("partner_feeds")
