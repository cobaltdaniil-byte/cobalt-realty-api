"""Typed API schemas and validation rules for Cobalt Realty."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PropertyType(StrEnum):
    APARTMENT = "apartment"
    HOUSE = "house"
    LAND = "land"
    COMMERCIAL = "commercial"


class DealType(StrEnum):
    SALE = "sale"
    RENT = "rent"


class ListingStatus(StrEnum):
    ACTIVE = "active"
    RESERVED = "reserved"
    SOLD = "sold"
    RENTED = "rented"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


class SellerType(StrEnum):
    PRIVATE_OWNER = "private_owner"
    AGENT = "agent"
    AGENCY = "agency"
    DEVELOPER = "developer"
    UNKNOWN = "unknown"


class EvidenceKind(StrEnum):
    SOURCE_LABEL = "source_label"
    PROFILE_TEXT = "profile_text"
    DESCRIPTION_TEXT = "description_text"
    ACTIVITY_VOLUME = "activity_volume"
    MULTI_LOCATION_ACTIVITY = "multi_location_activity"
    COMPANY_IDENTITY = "company_identity"
    CONFLICT = "conflict"


class SellerActivity(BaseModel):
    """Rolling activity, counted after duplicate properties are consolidated."""
    unique_properties_30d: int = Field(default=0, ge=0)
    unique_addresses_30d: int = Field(default=0, ge=0)
    unique_regions_30d: int = Field(default=0, ge=0)


class SellerClassificationRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=80)
    source_seller_label: str | None = Field(default=None, max_length=120)
    profile_name: str | None = Field(default=None, max_length=300)
    legal_entity_name: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    activity: SellerActivity = Field(default_factory=SellerActivity)


class ClassificationEvidence(BaseModel):
    kind: EvidenceKind
    detail: str


class SellerClassificationResult(BaseModel):
    seller_type: SellerType
    confidence: float = Field(ge=0, le=1)
    needs_review: bool
    exclude_from_private_only_filter: bool
    reasons: list[str]
    evidence: list[ClassificationEvidence]
    classifier_version: str


class PropertyAttributes(BaseModel):
    """Category-specific optional fields; unknown source attributes are preserved."""
    model_config = ConfigDict(extra="allow")

    apartment_type: str | None = None
    building_type: str | None = None
    new_build: bool | None = None
    renovation: str | None = None
    house_material: str | None = None
    heating: str | None = None
    communications: list[str] = Field(default_factory=list)
    land_category: str | None = None
    permitted_use: str | None = None
    commercial_purpose: str | None = None
    ceiling_height_m: float | None = Field(default=None, gt=0)


class ListingValidateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    property_type: PropertyType
    deal_type: DealType
    price: float = Field(gt=0)
    currency: str = Field(default="RUB", min_length=3, max_length=3)
    country_code: str = Field(default="RU", min_length=2, max_length=2)
    region: str | None = None
    city: str | None = None
    district: str | None = None
    street: str | None = None
    house_number: str | None = None
    unit_number: str | None = Field(default=None, max_length=40)
    cadastral_number: str | None = Field(default=None, max_length=80)
    address_raw: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    area_total_m2: float | None = Field(default=None, gt=0)
    area_living_m2: float | None = Field(default=None, gt=0)
    area_kitchen_m2: float | None = Field(default=None, gt=0)
    land_area_sotka: float | None = Field(default=None, gt=0)
    rooms: int | None = Field(default=None, ge=0)
    floor: int | None = Field(default=None, ge=0)
    floors_total: int | None = Field(default=None, gt=0)
    year_built: int | None = Field(default=None, ge=1600, le=2100)
    photos: list[str] = Field(default_factory=list)
    description: str | None = None
    source: str = Field(min_length=1, max_length=80)
    source_listing_id: str | None = None
    source_url: str | None = None
    source_published_at: datetime | None = None
    seller_type: SellerType = SellerType.UNKNOWN
    attributes: PropertyAttributes = Field(default_factory=PropertyAttributes)

    @model_validator(mode="after")
    def validate_property_rules(self) -> "ListingValidateRequest":
        if self.property_type == PropertyType.LAND and self.deal_type != DealType.SALE:
            raise ValueError("Land plots support sale only; rental listings are not accepted.")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        if self.floor is not None and self.floors_total is not None and self.floor > self.floors_total:
            raise ValueError("floor cannot exceed floors_total")
        return self


class APIHealth(BaseModel):
    status: str = "ok"
    service: str = "cobalt-realty-api"
    version: str = "0.2.6"


class ListingValidationResult(BaseModel):
    valid: bool = True
    property_type: PropertyType
    deal_type: DealType
    message: str = "Listing category and deal type are valid."


class SellerInput(BaseModel):
    """Seller identity signals supplied by a source adapter; activity is computed server-side."""
    model_config = ConfigDict(str_strip_whitespace=True)

    source_account_id: str | None = Field(default=None, max_length=200)
    source_seller_label: str | None = Field(default=None, max_length=120)
    profile_name: str | None = Field(default=None, max_length=300)
    legal_entity_name: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    contact_fingerprint: str | None = Field(default=None, max_length=128)


class ListingCreateRequest(ListingValidateRequest):
    """A normalized source listing plus seller signals for persistent ingestion."""
    title: str | None = Field(default=None, max_length=500)
    status: ListingStatus = ListingStatus.UNKNOWN
    seller: SellerInput


class PropertySummary(BaseModel):
    id: UUID
    property_type: PropertyType
    country_code: str
    region: str | None = None
    city: str | None = None
    district: str | None = None
    street: str | None = None
    house_number: str | None = None
    unit_number: str | None = None
    cadastral_number: str | None = None
    address_raw: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    area_total_m2: float | None = None
    area_living_m2: float | None = None
    area_kitchen_m2: float | None = None
    land_area_sotka: float | None = None
    rooms: int | None = None
    floor: int | None = None
    floors_total: int | None = None
    year_built: int | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class SellerSummary(BaseModel):
    id: UUID
    source: str
    source_account_id: str | None = None
    display_name: str | None = None
    legal_entity_name: str | None = None
    seller_type: SellerType
    confidence: float
    needs_review: bool
    exclude_from_private_only_filter: bool
    classifier_version: str
    reasons: list[str] = Field(default_factory=list)
    is_manually_reviewed: bool = False
    manual_reviewed_at: datetime | None = None
    manual_reviewed_by: str | None = None
    manual_review_note: str | None = None


class SellerReviewRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    seller_type: SellerType
    reviewed_by: str = Field(min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=1000)


class SellerReviewQueueItem(BaseModel):
    seller: SellerSummary
    unique_properties_30d: int = 0
    unique_addresses_30d: int = 0
    unique_regions_30d: int = 0
    last_seen_at: datetime


class SellerReviewQueueResponse(BaseModel):
    items: list[SellerReviewQueueItem]
    total: int
    limit: int


class PriceHistoryItem(BaseModel):
    price: float
    currency: str
    observed_at: datetime
    change_kind: str


class ListingResponse(BaseModel):
    id: UUID
    property: PropertySummary | None = None
    seller: SellerSummary | None = None
    source: str
    source_listing_id: str | None = None
    source_url: str | None = None
    deal_type: DealType
    status: ListingStatus
    title: str | None = None
    description: str | None = None
    price: float
    currency: str
    photos: list[str] = Field(default_factory=list)
    source_published_at: datetime | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    price_history: list[PriceHistoryItem] = Field(default_factory=list)


class ListingBatchRequest(BaseModel):
    """A bounded feed batch. Each item needs a stable source ID for idempotency."""
    items: list[ListingCreateRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def require_source_listing_ids(self) -> "ListingBatchRequest":
        missing = [index for index, item in enumerate(self.items) if not item.source_listing_id]
        if missing:
            raise ValueError(
                "Every batch item must include source_listing_id for safe idempotent ingestion."
            )
        return self


class ListingBatchItemResult(BaseModel):
    index: int
    action: Literal["created", "updated", "rejected"]
    listing: ListingResponse | None = None
    error: str | None = None


class ListingBatchResponse(BaseModel):
    total: int
    created: int
    updated: int
    rejected: int
    items: list[ListingBatchItemResult]


class ListingSearchResponse(BaseModel):
    items: list[ListingResponse]
    total: int
    limit: int
    offset: int
