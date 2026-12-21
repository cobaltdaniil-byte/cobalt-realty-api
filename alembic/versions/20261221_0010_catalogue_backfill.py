"""Add persistent city and region catalogue history backfill queue."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261221_0010"
down_revision = "20261220_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "metrapi_catalog_seeds",
        sa.Column("scope_hash", sa.String(length=64), nullable=False),
        sa.Column("filters", json_type, nullable=False),
        sa.Column("items_cursor", sa.Text(), nullable=True),
        sa.Column("seeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("scope_hash"),
    )
    op.create_index(
        "metrapi_catalog_seeds_pending_idx",
        "metrapi_catalog_seeds",
        ["seeded", "last_sync_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("metrapi_catalog_seeds_pending_idx", table_name="metrapi_catalog_seeds")
    op.drop_table("metrapi_catalog_seeds")
