"""Render runtime smoke test executed against an isolated in-memory SQLite database."""
from __future__ import annotations

from sqlalchemy import create_engine
from uuid import uuid4
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (\n    ListingPriceHistory,\n    PropertyObject,\n    SellerActivitySnapshot,\n    SellerClassificationEvidence,\n    SellerEntity,\n    SourceListing,\n)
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
    source: str = "render-runtime-smoke",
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
        "source": source,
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



def run_database_persistence_smoke_test(
    session_factory,
    *,
    expected_dialect: str | None = None,
) -> dict[str, bool | int | str]:
    """Exercise real database CRUD, cross-session persistence and cleanup.

    Render calls this against its managed PostgreSQL database after Alembic has
    completed. Tests use unique identifiers, reopen a fresh SQLAlchemy session to
    prove persistence, and remove every created row before returning.
    """
    source = "render-postgres-smoke"
    token = uuid4().hex[:16]
    owner_listing_id = f"owner-{token}"
    review_listing_id = f"review-{token}"
    owner_account_id = f"owner-account-{token}"
    review_account_id = f"review-account-{token}"
    owner_unit = f"SMOKE-O-{token}"
    review_unit = f"SMOKE-R-{token}"
    listing_ids = [owner_listing_id, review_listing_id]
    account_ids = [owner_account_id, review_account_id]
    dialect = "unknown"

    try:
        # The first session performs the complete write and moderation workflow.
        with session_factory() as db:
            dialect = db.get_bind().dialect.name
            if expected_dialect and dialect != expected_dialect:
                raise AssertionError(
                    f"Expected database dialect {expected_dialect!r}, got {dialect!r}"
                )

            owner_payload = _payload(
                listing_id=owner_listing_id,
                account_id=owner_account_id,
                street_number=owner_unit,
                seller_label="Собственник",
                profile_name=f"Runtime Smoke Owner {token}",
                source=source,
            )
            owner_listing = create_or_update_listing(db, owner_payload)
            owner_listing_pk = owner_listing.id
            owner_property_pk = owner_listing.property_object_id
            owner_seller_pk = owner_listing.seller_entity_id
            owner_initial = listing_to_dict(db, owner_listing)
            assert owner_initial["seller"]["seller_type"] == "private_owner"
            assert len(owner_initial["price_history"]) == 1

            changed_owner_payload = _payload(
                listing_id=owner_listing_id,
                account_id=owner_account_id,
                street_number=owner_unit,
                seller_label="Собственник",
                profile_name=f"Runtime Smoke Owner {token}",
                price=9_750_000,
                source=source,
            )
            changed_owner = create_or_update_listing(db, changed_owner_payload)
            changed_owner_snapshot = listing_to_dict(db, changed_owner)
            assert changed_owner.id == owner_listing_pk
            assert float(changed_owner.price) == 9_750_000
            assert len(changed_owner_snapshot["price_history"]) == 2

            review_payload = _payload(
                listing_id=review_listing_id,
                account_id=review_account_id,
                street_number=review_unit,
                seller_label="Собственник",
                profile_name=f"Иван риелтор {token}",
                source=source,
            )
            review_listing = create_or_update_listing(db, review_payload)
            review_listing_pk = review_listing.id
            review_property_pk = review_listing.property_object_id
            review_seller = db.get(SellerEntity, review_listing.seller_entity_id)
            assert review_seller is not None
            review_seller_pk = review_seller.id
            assert review_seller.seller_type == "agent"
            assert review_seller.needs_review is True

            owner_only_before_review = (
                db.query(SourceListing)
                .join(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id.in_(listing_ids),
                    SellerEntity.seller_type == "private_owner",
                    SellerEntity.needs_review.is_(False),
                )
                .all()
            )
            assert {item.id for item in owner_only_before_review} == {owner_listing_pk}

            queued_seller = (
                db.query(SellerEntity)
                .filter(
                    SellerEntity.id == review_seller_pk,
                    SellerEntity.needs_review.is_(True),
                    SellerEntity.manual_seller_type.is_(None),
                )
                .one_or_none()
            )
            assert queued_seller is not None

            reviewed = save_seller_review(
                db,
                review_seller,
                seller_type="private_owner",
                reviewed_by="render-postgres-smoke",
                note=f"PostgreSQL persistence smoke {token}",
            )
            assert reviewed.seller_type == "private_owner"
            assert reviewed.needs_review is False
            assert reviewed.manual_seller_type == "private_owner"

            # A conflicting future feed payload must not override human review.
            conflicting_payload = _payload(
                listing_id=review_listing_id,
                account_id=review_account_id,
                street_number=review_unit,
                seller_label="Собственник",
                profile_name=f"Иван риелтор {token}",
                description="Агентство недвижимости",
                price=8_900_000,
                source=source,
            )
            reingested = create_or_update_listing(db, conflicting_payload)
            current_review_snapshot = listing_to_dict(db, reingested)
            assert reingested.id == review_listing_pk
            assert current_review_snapshot["seller"]["seller_type"] == "private_owner"
            assert current_review_snapshot["seller"]["is_manually_reviewed"] is True

        # A brand-new session proves rows and history survived transaction/session close.
        with session_factory() as reopened:
            persisted_owner = (
                reopened.query(SourceListing)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id == owner_listing_id,
                )
                .one()
            )
            persisted_review = (
                reopened.query(SourceListing)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id == review_listing_id,
                )
                .one()
            )
            persisted_owner_data = listing_to_dict(reopened, persisted_owner)
            persisted_review_data = listing_to_dict(reopened, persisted_review)
            assert float(persisted_owner.price) == 9_750_000
            assert len(persisted_owner_data["price_history"]) == 2
            assert float(persisted_review.price) == 8_900_000
            assert persisted_review_data["seller"]["is_manually_reviewed"] is True
            assert persisted_review_data["seller"]["manual_reviewed_by"] == "render-postgres-smoke"

            private_owner_rows = (
                reopened.query(SourceListing)
                .join(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id.in_(listing_ids),
                    SellerEntity.seller_type == "private_owner",
                    SellerEntity.needs_review.is_(False),
                )
                .all()
            )
            assert {item.id for item in private_owner_rows} == {
                persisted_owner.id,
                persisted_review.id,
            }

        return {
            "database_dialect": dialect,
            "listing_create": True,
            "price_history_entries": 2,
            "session_reopen_persistence": True,
            "strict_owner_filter": True,
            "manual_review_persists": True,
            "temporary_records_cleaned": True,
        }
    finally:
        # Delete only this run's unique test data. Children are removed explicitly so
        # cleanup does not depend on database-specific cascade configuration.
        with session_factory() as cleanup:
            matching_listings = (
                cleanup.query(SourceListing)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id.in_(listing_ids),
                )
                .all()
            )
            listing_pks = [item.id for item in matching_listings]
            property_pks = {
                item.property_object_id
                for item in matching_listings
                if item.property_object_id is not None
            }
            seller_pks = {
                item.seller_entity_id
                for item in matching_listings
                if item.seller_entity_id is not None
            }
            seller_pks.update(
                item.id
                for item in cleanup.query(SellerEntity)
                .filter(
                    SellerEntity.source == source,
                    SellerEntity.source_account_id.in_(account_ids),
                )
                .all()
            )

            if listing_pks:
                cleanup.query(ListingPriceHistory).filter(
                    ListingPriceHistory.source_listing_id.in_(listing_pks)
                ).delete(synchronize_session=False)
            if listing_pks:
                cleanup.query(SourceListing).filter(
                    SourceListing.id.in_(listing_pks)
                ).delete(synchronize_session=False)
            if seller_pks:
                cleanup.query(SellerClassificationEvidence).filter(
                    SellerClassificationEvidence.seller_entity_id.in_(seller_pks)
                ).delete(synchronize_session=False)
                cleanup.query(SellerActivitySnapshot).filter(
                    SellerActivitySnapshot.seller_entity_id.in_(seller_pks)
                ).delete(synchronize_session=False)
                cleanup.query(SellerEntity).filter(
                    SellerEntity.id.in_(seller_pks)
                ).delete(synchronize_session=False)
            if property_pks:
                cleanup.query(PropertyObject).filter(
                    PropertyObject.id.in_(property_pks)
                ).delete(synchronize_session=False)
            cleanup.commit()

            remaining_listings = (
                cleanup.query(SourceListing)
                .filter(
                    SourceListing.source == source,
                    SourceListing.source_listing_id.in_(listing_ids),
                )
                .count()
            )
            remaining_sellers = (
                cleanup.query(SellerEntity)
                .filter(
                    SellerEntity.source == source,
                    SellerEntity.source_account_id.in_(account_ids),
                )
                .count()
            )
            if remaining_listings or remaining_sellers:
                raise AssertionError("PostgreSQL smoke-test cleanup left temporary rows")
