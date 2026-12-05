"""Render runtime smoke test executed against an isolated in-memory SQLite database."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import PropertyObject, SellerEntity, SourceListing
from app.persistence import (
    create_or_update_listing,
    listing_to_dict,
    save_seller_review,
)
from app.schemas import ListingCreateRequest


def _payload(
    *,
    listing_id: str,
    account_id: str,
    street_number: str,
    seller_label: str | None,
    profile_name: str,
    description: str | None = None,
    price: float = 10_000_000,
) -> ListingCreateRequest:
    seller = {
        "source_account_id": account_id,
        "profile_name": profile_name,
    }
    if seller_label:
        seller["source_seller_label"] = seller_label
    if description:
        seller["description"] = description

    return ListingCreateRequest.model_validate({
        "property_type": "apartment",
        "deal_type": "sale",
        "price": price,
        "currency": "RUB",
        "country_code": "RU",
        "region": "Runtime Smoke Region",
        "city": "Runtime Smoke City",
        "street": "Runtime Smoke Street",
        "house_number": "1",
        "unit_number": street_number,
        "area_total_m2": 44,
        "rooms": 2,
        "floor": 3,
        "floors_total": 9,
        "source": "render-runtime-smoke",
        "source_listing_id": listing_id,
        "source_url": f"https://smoke.invalid/{listing_id}",
        "photos": [],
        "seller": seller,
    })


def run_runtime_smoke_test() -> dict[str, bool | int]:
    """Exercise persistence, price history, strict owner search and manual review.

    All writes occur in an isolated in-memory database. The test never writes to the
    Render service's working SQLite database and leaves no sample listings behind.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    db = session_factory()

    try:
        # Create a confirmed owner listing, then ingest a price change for the same source ID.
        owner_payload = _payload(
            listing_id="owner-001",
            account_id="smoke-owner-account",
            street_number="11",
            seller_label="Собственник",
            profile_name="Runtime Smoke Owner",
        )
        owner_listing = create_or_update_listing(db, owner_payload)
        owner_id = owner_listing.id
        first_snapshot = listing_to_dict(db, owner_listing)
        assert first_snapshot["seller"]["seller_type"] == "private_owner"
        assert first_snapshot["seller"]["exclude_from_private_only_filter"] is False
        assert len(first_snapshot["price_history"]) == 1

        updated_owner_payload = _payload(
            listing_id="owner-001",
            account_id="smoke-owner-account",
            street_number="11",
            seller_label="Собственник",
            profile_name="Runtime Smoke Owner",
            price=9_750_000,
        )
        updated_owner = create_or_update_listing(db, updated_owner_payload)
        updated_snapshot = listing_to_dict(db, updated_owner)
        assert updated_owner.id == owner_id
        assert float(updated_owner.price) == 9_750_000
        assert len(updated_snapshot["price_history"]) == 2

        # Create a conflicting seller. It must not pass the private-owner filter.
        review_payload = _payload(
            listing_id="review-001",
            account_id="smoke-review-account",
            street_number="12",
            seller_label="Собственник",
            profile_name="Иван, риелтор",
        )
        review_listing = create_or_update_listing(db, review_payload)
        review_seller = db.get(SellerEntity, review_listing.seller_entity_id)
        assert review_seller is not None
        assert review_seller.seller_type == "agent"
        assert review_seller.needs_review is True

        owner_only_before_review = (
            db.query(SourceListing)
            .join(PropertyObject, SourceListing.property_object_id == PropertyObject.id)
            .join(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
            .filter(
                SellerEntity.seller_type == "private_owner",
                SellerEntity.needs_review.is_(False),
            )
            .all()
        )
        assert owner_listing.id in {item.id for item in owner_only_before_review}
        assert review_listing.id not in {item.id for item in owner_only_before_review}

        # Check the manual-review queue and save an explicit moderator decision.
        pending = (
            db.query(SellerEntity)
            .filter(
                SellerEntity.id == review_seller.id,
                SellerEntity.needs_review.is_(True),
                SellerEntity.manual_seller_type.is_(None),
            )
            .one_or_none()
        )
        assert pending is not None
        reviewed = save_seller_review(
            db,
            review_seller,
            seller_type="private_owner",
            reviewed_by="render-runtime-smoke",
            note="Automated Render runtime smoke test",
        )
        assert reviewed.seller_type == "private_owner"
        assert reviewed.needs_review is False
        assert reviewed.manual_seller_type == "private_owner"

        # Conflicting future feed evidence must not overwrite the moderator decision.
        reingested_payload = _payload(
            listing_id="review-001",
            account_id="smoke-review-account",
            street_number="12",
            seller_label="Собственник",
            profile_name="Иван, риелтор",
            description="Агентство недвижимости",
            price=8_900_000,
        )
        reingested = create_or_update_listing(db, reingested_payload)
        reviewed_snapshot = listing_to_dict(db, reingested)
        assert reingested.id == review_listing.id
        assert reviewed_snapshot["seller"]["seller_type"] == "private_owner"
        assert reviewed_snapshot["seller"]["is_manually_reviewed"] is True
        assert reviewed_snapshot["seller"]["manual_reviewed_by"] == "render-runtime-smoke"

        owner_only_after_review = (
            db.query(SourceListing)
            .join(PropertyObject, SourceListing.property_object_id == PropertyObject.id)
            .join(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
            .filter(
                SellerEntity.seller_type == "private_owner",
                SellerEntity.needs_review.is_(False),
            )
            .all()
        )
        included_ids = {item.id for item in owner_only_after_review}
        assert owner_listing.id in included_ids
        assert review_listing.id in included_ids

        return {
            "database_schema": True,
            "listing_create": True,
            "idempotent_update": True,
            "price_history_entries": len(updated_snapshot["price_history"]),
            "strict_owner_filter": True,
            "review_queue": True,
            "manual_override_persists": True,
            "owner_records_after_manual_review": len(included_ids),
        }
    finally:
        db.close()
        engine.dispose()
