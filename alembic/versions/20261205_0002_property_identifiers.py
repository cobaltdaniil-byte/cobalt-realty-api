"""Add unit and cadastral identifiers to canonical property records.

Revision ID: 20261205_0002
Revises: 20261205_0001
Create Date: 2026-12-05
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261205_0002"
down_revision = "20261205_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("property_objects")}
    if "unit_number" not in columns:
        op.add_column("property_objects", sa.Column("unit_number", sa.String(40), nullable=True))
    if "cadastral_number" not in columns:
        op.add_column("property_objects", sa.Column("cadastral_number", sa.String(80), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("property_objects")}
    if "cadastral_number" in columns:
        op.drop_column("property_objects", "cadastral_number")
    if "unit_number" in columns:
        op.drop_column("property_objects", "unit_number")
