"""Add persistent human seller review decisions.

Revision ID: 20261205_0003
Revises: 20261205_0002
Create Date: 2026-12-05
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261205_0003"
down_revision = "20261205_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("seller_entities")}
    if "manual_seller_type" not in columns:
        op.add_column("seller_entities", sa.Column("manual_seller_type", sa.String(24), nullable=True))
    if "manual_reviewed_at" not in columns:
        op.add_column("seller_entities", sa.Column("manual_reviewed_at", sa.DateTime(timezone=True), nullable=True))
    if "manual_reviewed_by" not in columns:
        op.add_column("seller_entities", sa.Column("manual_reviewed_by", sa.String(160), nullable=True))
    if "manual_review_note" not in columns:
        op.add_column("seller_entities", sa.Column("manual_review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("seller_entities")}
    for name in ("manual_review_note", "manual_reviewed_by", "manual_reviewed_at", "manual_seller_type"):
        if name in columns:
            op.drop_column("seller_entities", name)
