"""Initial persistent property/seller schema (pre unit/cadastral identifiers).

Revision ID: 20261205_0001
Revises:
Create Date: 2026-12-05
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "20261205_0001"
down_revision = None
branch_labels = None
depends_on = None

metadata = sa.MetaData()
json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

seller_entities = sa.Table(
    "seller_entities",
    metadata,
    sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
    sa.Column("source", sa.String(80), nullable=False),
    sa.Column("source_account_id", sa.String(200)),
    sa.Column("display_name", sa.String(300)),
    sa.Column("legal_entity_name", sa.String(300)),
    sa.Column("description", sa.Text()),
    sa.Column("contact_fingerprint", sa.String(128)),
    sa.Column("seller_type", sa.String(24), nullable=False),
    sa.Column("classification_confidence", sa.Numeric(4, 3), nullable=False),
    sa.Column("classifier_version", sa.String(80), nullable=False),
    sa.Column("needs_review", sa.Boolean(), nullable=False),
    sa.Column("classification_reasons", json_type, nullable=False),
    sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint("source", "source_account_id", name="uq_seller_source_account"),
)
sa.Index("seller_entities_type_idx", seller_entities.c.seller_type, seller_entities.c.needs_review)
sa.Index("seller_entities_contact_fingerprint_idx", seller_entities.c.contact_fingerprint)

property_objects = sa.Table(
    "property_objects",
    metadata,
    sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
    sa.Column("canonical_key", sa.String(64)),
    sa.Column("property_type", sa.String(20), nullable=False),
    sa.Column("country_code", sa.String(2), nullable=False),
    sa.Column("region", sa.String(160)),
    sa.Column("city", sa.String(160)),
    sa.Column("district", sa.String(160)),
    sa.Column("street", sa.String(200)),
    sa.Column("house_number", sa.String(40)),
    sa.Column("address_raw", sa.Text()),
    sa.Column("latitude", sa.Float()),
    sa.Column("longitude", sa.Float()),
    sa.Column("area_total_m2", sa.Float()),
    sa.Column("area_living_m2", sa.Float()),
    sa.Column("area_kitchen_m2", sa.Float()),
    sa.Column("land_area_sotka", sa.Float()),
    sa.Column("rooms", sa.Integer()),
    sa.Column("floor", sa.Integer()),
    sa.Column("floors_total", sa.Integer()),
    sa.Column("year_built", sa.Integer()),
    sa.Column("attributes", json_type, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint("canonical_key", name="uq_property_canonical_key"),
    sa.CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="ck_property_coordinate_pair"),
    sa.CheckConstraint("floor IS NULL OR floors_total IS NULL OR floor <= floors_total", name="ck_property_floor_bounds"),
)
sa.Index("property_objects_type_city_idx", property_objects.c.property_type, property_objects.c.city)

source_listings = sa.Table(
    "source_listings",
    metadata,
    sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
    sa.Column("property_object_id", sa.Uuid(as_uuid=True), sa.ForeignKey("property_objects.id", ondelete="SET NULL")),
    sa.Column("seller_entity_id", sa.Uuid(as_uuid=True), sa.ForeignKey("seller_entities.id", ondelete="SET NULL")),
    sa.Column("source", sa.String(80), nullable=False),
    sa.Column("source_listing_id", sa.String(200)),
    sa.Column("source_url", sa.Text()),
    sa.Column("deal_type", sa.String(12), nullable=False),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("source_status", sa.String(120)),
    sa.Column("title", sa.String(500)),
    sa.Column("description", sa.Text()),
    sa.Column("price", sa.Numeric(16, 2), nullable=False),
    sa.Column("currency", sa.String(3), nullable=False),
    sa.Column("photo_refs", json_type, nullable=False),
    sa.Column("source_published_at", sa.DateTime(timezone=True)),
    sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("removed_at", sa.DateTime(timezone=True)),
    sa.Column("raw_attributes", json_type, nullable=False),
    sa.UniqueConstraint("source", "source_listing_id", name="uq_source_listing_external_id"),
    sa.CheckConstraint("deal_type IN ('sale', 'rent')", name="ck_source_listing_deal_type"),
    sa.CheckConstraint("price > 0", name="ck_source_listing_price_positive"),
)
sa.Index("source_listings_search_idx", source_listings.c.deal_type, source_listings.c.status, source_listings.c.price)
sa.Index("source_listings_seller_idx", source_listings.c.seller_entity_id)
sa.Index("source_listings_object_idx", source_listings.c.property_object_id)

listing_price_history = sa.Table(
    "listing_price_history",
    metadata,
    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
    sa.Column("source_listing_id", sa.Uuid(as_uuid=True), sa.ForeignKey("source_listings.id", ondelete="CASCADE"), nullable=False),
    sa.Column("price", sa.Numeric(16, 2), nullable=False),
    sa.Column("currency", sa.String(3), nullable=False),
    sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("change_kind", sa.String(24), nullable=False),
    sa.CheckConstraint("price > 0", name="ck_price_history_positive"),
)
sa.Index("listing_price_history_listing_time_idx", listing_price_history.c.source_listing_id, listing_price_history.c.observed_at)

seller_classification_evidence = sa.Table(
    "seller_classification_evidence",
    metadata,
    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
    sa.Column("seller_entity_id", sa.Uuid(as_uuid=True), sa.ForeignKey("seller_entities.id", ondelete="CASCADE"), nullable=False),
    sa.Column("evidence_kind", sa.String(40), nullable=False),
    sa.Column("detail", sa.Text(), nullable=False),
    sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("classifier_version", sa.String(80), nullable=False),
)
sa.Index("seller_evidence_seller_time_idx", seller_classification_evidence.c.seller_entity_id, seller_classification_evidence.c.observed_at)

seller_activity_snapshots = sa.Table(
    "seller_activity_snapshots",
    metadata,
    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
    sa.Column("seller_entity_id", sa.Uuid(as_uuid=True), sa.ForeignKey("seller_entities.id", ondelete="CASCADE"), nullable=False),
    sa.Column("window_days", sa.Integer(), nullable=False),
    sa.Column("unique_properties", sa.Integer(), nullable=False),
    sa.Column("unique_addresses", sa.Integer(), nullable=False),
    sa.Column("unique_regions", sa.Integer(), nullable=False),
    sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("window_days IN (7, 30, 90)", name="ck_seller_snapshot_window"),
    sa.CheckConstraint("unique_properties >= 0 AND unique_addresses >= 0 AND unique_regions >= 0", name="ck_seller_snapshot_nonnegative"),
)
sa.Index("seller_activity_snapshots_lookup_idx", seller_activity_snapshots.c.seller_entity_id, seller_activity_snapshots.c.window_days, seller_activity_snapshots.c.measured_at)


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table in metadata.sorted_tables:
        if table.name not in existing:
            table.create(bind=bind, checkfirst=True)
            existing.add(table.name)

    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION enforce_land_sale_only() RETURNS trigger AS $$
            DECLARE linked_type VARCHAR(20);
            BEGIN
                IF NEW.property_object_id IS NOT NULL THEN
                    SELECT property_type INTO linked_type
                    FROM property_objects WHERE id = NEW.property_object_id;
                    IF linked_type = 'land' AND NEW.deal_type <> 'sale' THEN
                        RAISE EXCEPTION 'Land plots support sale only';
                    END IF;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)
        op.execute("DROP TRIGGER IF EXISTS source_listings_land_sale_guard ON source_listings")
        op.execute("""
            CREATE TRIGGER source_listings_land_sale_guard
            BEFORE INSERT OR UPDATE OF property_object_id, deal_type ON source_listings
            FOR EACH ROW EXECUTE FUNCTION enforce_land_sale_only()
        """)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS source_listings_land_sale_guard ON source_listings")
        op.execute("DROP FUNCTION IF EXISTS enforce_land_sale_only()")

    for table in reversed(metadata.sorted_tables):
        table.drop(bind=bind, checkfirst=True)
