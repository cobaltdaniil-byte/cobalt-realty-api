"""Add auditable property merge redirects for manual duplicate resolution."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261205_0007"
down_revision = "20261205_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("property_objects") as batch:
        batch.add_column(sa.Column("merged_into_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_property_objects_merged_into_id",
            "property_objects",
            ["merged_into_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("property_objects_merged_into_idx", ["merged_into_id"])

    audit_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "property_merge_audits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("canonical_property_id", sa.Uuid(), nullable=False),
        sa.Column("duplicate_property_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_by", sa.String(length=160), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("moved_listing_count", sa.Integer(), nullable=False),
        sa.Column("canonical_snapshot", audit_json, nullable=False),
        sa.Column("duplicate_snapshot", audit_json, nullable=False),
        sa.Column("merged_fields", audit_json, nullable=False),
        sa.Column("merged_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["canonical_property_id"], ["property_objects.id"]),
        sa.ForeignKeyConstraint(["duplicate_property_id"], ["property_objects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("duplicate_property_id", name="uq_property_merge_audit_duplicate"),
    )
    op.create_index(
        "property_merge_audits_canonical_time_idx",
        "property_merge_audits",
        ["canonical_property_id", "merged_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("property_merge_audits_canonical_time_idx", table_name="property_merge_audits")
    op.drop_table("property_merge_audits")
    with op.batch_alter_table("property_objects") as batch:
        batch.drop_index("property_objects_merged_into_idx")
        batch.drop_constraint("fk_property_objects_merged_into_id", type_="foreignkey")
        batch.drop_column("merged_into_id")
