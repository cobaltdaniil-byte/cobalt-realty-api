"""SQLAlchemy persistence models for listings, properties and seller evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

_JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SellerEntity(Base):
    __tablename__ = "seller_entities"
    __table_args__ = (
        UniqueConstraint("source", "source_account_id", name="uq_seller_source_account"),
        Index("seller_entities_type_idx", "seller_type", "needs_review"),
        Index("seller_entities_contact_fingerprint_idx", "contact_fingerprint"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    source_account_id: Mapped[str | None] = mapped_column(String(200))
    display_name: Mapped[str | None] = mapped_column(String(300))
    legal_entity_name: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    contact_fingerprint: Mapped[str | None] = mapped_column(String(128))
    seller_type: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    classification_confidence: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False, default=0)
    classifier_version: Mapped[str] = mapped_column(String(80), nullable=False, default="seller-rules-0.1.2")
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    classification_reasons: Mapped[list] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    manual_seller_type: Mapped[str | None] = mapped_column(String(24))
    manual_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_reviewed_by: Mapped[str | None] = mapped_column(String(160))
    manual_review_note: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PropertyObject(Base):
    __tablename__ = "property_objects"
    __table_args__ = (
        UniqueConstraint("canonical_key", name="uq_property_canonical_key"),
        Index("property_objects_type_city_idx", "property_type", "city"),
        Index("property_objects_merged_into_idx", "merged_into_id"),
        Index("property_objects_metrapi_group_uidx", "metrapi_group_id", unique=True),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    canonical_key: Mapped[str | None] = mapped_column(String(64))
    metrapi_group_id: Mapped[str | None] = mapped_column(String(120))
    merged_into_id: Mapped[object | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("property_objects.id", ondelete="SET NULL")
    )
    property_type: Mapped[str] = mapped_column(String(20), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, default="RU")
    region: Mapped[str | None] = mapped_column(String(160))
    city: Mapped[str | None] = mapped_column(String(160))
    district: Mapped[str | None] = mapped_column(String(160))
    street: Mapped[str | None] = mapped_column(String(200))
    house_number: Mapped[str | None] = mapped_column(String(40))
    unit_number: Mapped[str | None] = mapped_column(String(40))
    cadastral_number: Mapped[str | None] = mapped_column(String(80))
    address_raw: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    area_total_m2: Mapped[float | None] = mapped_column(Float)
    area_living_m2: Mapped[float | None] = mapped_column(Float)
    area_kitchen_m2: Mapped[float | None] = mapped_column(Float)
    land_area_sotka: Mapped[float | None] = mapped_column(Float)
    rooms: Mapped[int | None] = mapped_column(Integer)
    floor: Mapped[int | None] = mapped_column(Integer)
    floors_total: Mapped[int | None] = mapped_column(Integer)
    year_built: Mapped[int | None] = mapped_column(Integer)
    attributes: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class PropertyMergeAudit(Base):
    """Auditable record of a moderator-confirmed property consolidation."""
    __tablename__ = "property_merge_audits"
    __table_args__ = (
        UniqueConstraint("duplicate_property_id", name="uq_property_merge_audit_duplicate"),
        Index("property_merge_audits_canonical_time_idx", "canonical_property_id", "merged_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    canonical_property_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("property_objects.id"), nullable=False
    )
    duplicate_property_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("property_objects.id"), nullable=False
    )
    reviewed_by: Mapped[str] = mapped_column(String(160), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    moved_listing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    canonical_snapshot: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    duplicate_snapshot: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    merged_fields: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    merged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PartnerFeed(Base):
    """A partner-provided feed with an administrator-recorded rights basis."""
    __tablename__ = "partner_feeds"
    __table_args__ = (
        UniqueConstraint("name", name="uq_partner_feeds_name"),
        Index("partner_feeds_active_idx", "is_active", "last_run_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    partner_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_keys: Mapped[list] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    authorization_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_run")
    last_error: Mapped[str | None] = mapped_column(Text)


class PartnerFeedIngestionRun(Base):
    """Audit summary for a bounded, idempotent partner-feed import batch."""
    __tablename__ = "partner_feed_ingestion_runs"
    __table_args__ = (
        Index("partner_feed_runs_feed_time_idx", "feed_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feed_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("partner_feeds.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[list] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceListing(Base):
    __tablename__ = "source_listings"
    __table_args__ = (
        UniqueConstraint("source", "source_listing_id", name="uq_source_listing_external_id"),
        Index("source_listings_search_idx", "deal_type", "status", "price"),
        Index("source_listings_seller_idx", "seller_entity_id"),
        Index("source_listings_object_idx", "property_object_id"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    property_object_id: Mapped[object | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("property_objects.id", ondelete="SET NULL"))
    seller_entity_id: Mapped[object | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("seller_entities.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    source_listing_id: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(Text)
    deal_type: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    source_status: Mapped[str | None] = mapped_column(String(120))
    title: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="RUB")
    photo_refs: Mapped[list] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_attributes: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)


class ListingPriceHistory(Base):
    __tablename__ = "listing_price_history"
    __table_args__ = (
        Index("listing_price_history_listing_time_idx", "source_listing_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_listing_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("source_listings.id", ondelete="CASCADE"), nullable=False)
    price: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="RUB")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    change_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="observed")


class SellerClassificationEvidence(Base):
    __tablename__ = "seller_classification_evidence"
    __table_args__ = (
        Index("seller_evidence_seller_time_idx", "seller_entity_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    seller_entity_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("seller_entities.id", ondelete="CASCADE"), nullable=False)
    evidence_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    classifier_version: Mapped[str] = mapped_column(String(80), nullable=False)


class SellerActivitySnapshot(Base):
    __tablename__ = "seller_activity_snapshots"
    __table_args__ = (
        Index("seller_activity_snapshots_lookup_idx", "seller_entity_id", "window_days", "measured_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    seller_entity_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("seller_entities.id", ondelete="CASCADE"), nullable=False
    )
    window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    unique_properties: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_addresses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_regions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WebUser(Base):
    __tablename__ = "web_users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_web_users_email"),
        Index("web_users_active_idx", "is_active"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DeveloperSession(Base):
    __tablename__ = "developer_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_developer_sessions_token_hash"),
        Index("developer_sessions_user_expiry_idx", "user_id", "expires_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeveloperAPIKey(Base):
    __tablename__ = "developer_api_keys"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_developer_api_keys_key_hash"),
        Index("developer_api_keys_user_created_idx", "user_id", "created_at"),
        Index("developer_api_keys_prefix_idx", "key_prefix", "revoked_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("web_users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginAttempt(Base):
    """One failed credential attempt; the client/credential scope is stored only as an HMAC."""
    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("login_attempts_key_time_idx", "key_hash", "attempted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SavedSearch(Base):
    __tablename__ = "saved_searches"
    __table_args__ = (
        Index("saved_searches_user_created_idx", "user_id", "created_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[object] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("web_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    filters: Mapped[dict] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
