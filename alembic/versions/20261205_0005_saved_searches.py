"""Add account-owned saved searches for the property catalogue."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261205_0005"
down_revision = "20261205_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    filters_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "saved_searches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("filters", filters_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["web_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "saved_searches_user_created_idx",
        "saved_searches",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("saved_searches_user_created_idx", table_name="saved_searches")
    op.drop_table("saved_searches")
