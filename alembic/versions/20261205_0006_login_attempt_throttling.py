"""Persist failed customer sign-in attempts for rate limiting."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261205_0006"
down_revision = "20261205_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "login_attempts_key_time_idx",
        "login_attempts",
        ["key_hash", "attempted_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("login_attempts_key_time_idx", table_name="login_attempts")
    op.drop_table("login_attempts")
