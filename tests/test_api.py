import pytest
from uuid import UUID
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.classification import classify_seller
from app.persistence import backfill_seller_types_from_metrapi_attributes
from app.database import Base, get_db
from app.main import app
from app import web as web_module
from app import models  # noqa: F401 - register all tables
from app.integration_models import MetrapiCatalogSeed, MetrapiFeedScope, RealtyWorkerState
from app.schemas import (
    ListingValidateRequest,
    SellerActivity,
    SellerClassificationRequest,
    SellerType,
)

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=TEST_ENGINE, autoflush=False, expire_on_commit=False)


def override_get_db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_database(monkeypatch):
    monkeypatch.setenv("SITE_BOOTSTRAP_TOKEN", "test-initial-admin-code")
    client.cookies.clear()
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    yield


def seed_account(email, display_name, password, *, is_admin=False, sign_in=True):
    with TestingSessionLocal() as db:
        account = models.WebUser(
            email=email.strip().lower(),
            display_name=display_name,
            password_hash=web_module._password_hash(password),
            is_active=True,
            is_admin=is_admin,
        )
        db.add(account)
        db.commit()
    if sign_in:
        endpoint = "/api/v1/admin/login" if is_admin else "/api/v1/account/login"
        response = client.post(endpoint, json={"email": email, "password": password})
        assert response.status_code == 200, response.text


def listing_payload(**overrides):
    payload = {
        "property_type": "apartment",
        "deal_type": "sale",
        "price": 10000000,
        "currency": "RUB",
        "country_code": "RU",
        "region": "Башкортостан",
        "city": "Стерлитамак",
        "street": "Ленина",
        "house_number": "10",
        "unit_number": "17",
        "area_total_m2": 45,
        "rooms": 2,
        "floor": 3,
        "floors_total": 9,
        "source": "avito",
        "source_listing_id": "avito-001",
        "source_url": "https://example.test/avito-001",
        "photos": ["https://img.example.test/1.jpg"],
        "seller": {
            "source_account_id": "avito-user-1",
            "source_seller_label": "Собственник",
            "profile_name": "Иван",
        },
    }
    payload.update(overrides)
    return payload


def create_listing(payload=None, *, api_key="test-write-key"):
    import os
    os.environ["API_WRITE_KEY"] = api_key
    return client.post(
        "/api/v1/listings",
        json=payload or listing_payload(),
        headers={"X-API-Key": api_key},
    )


@pytest.mark.parametrize(
    ("property_type", "deal_type", "valid"),
    [
        ("apartment", "sale", True),
        ("apartment", "rent", True),
        ("house", "sale", True),
        ("house", "rent", True),
        ("land", "sale", True),
        ("land", "rent", False),
        ("commercial", "sale", True),
        ("commercial", "rent", True),
    ],
)
def test_supported_category_deal_pairs(property_type, deal_type, valid):
    payload = dict(property_type=property_type, deal_type=deal_type, price=100000, source="test")
    if valid:
        ListingValidateRequest(**payload)
    else:
        with pytest.raises(ValidationError):
            ListingValidateRequest(**payload)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "cobalt-realty-api"
    assert response.json()["version"] == "0.3.0"


def test_validate_endpoint_accepts_house_rent():
    response = client.post("/api/v1/listings/validate", json={
        "property_type": "house", "deal_type": "rent", "price": 50000, "source": "test"
    })
    assert response.status_code == 200
    assert response.json()["valid"] is True


def test_source_explicitly_says_realtor():
    result = classify_seller(SellerClassificationRequest(source="avito", source_seller_label="Риелтор"))
    assert result.seller_type == SellerType.AGENT
    assert result.confidence >= 0.99
    assert result.exclude_from_private_only_filter is True


def test_source_explicitly_says_private_owner():
    result = classify_seller(SellerClassificationRequest(source="avito", source_seller_label="Собственник"))
    assert result.seller_type == SellerType.PRIVATE_OWNER
    assert result.exclude_from_private_only_filter is False


def test_high_unique_listing_volume_flags_agent():
    result = classify_seller(SellerClassificationRequest(
        source="avito",
        activity=SellerActivity(unique_properties_30d=18, unique_addresses_30d=16, unique_regions_30d=3),
    ))
    assert result.seller_type == SellerType.AGENT
    assert result.confidence >= 0.9


def test_owner_label_conflicts_with_high_activity_and_is_reviewed():
    result = classify_seller(SellerClassificationRequest(
        source="avito",
        source_seller_label="Собственник",
        activity=SellerActivity(unique_properties_30d=18, unique_addresses_30d=18, unique_regions_30d=2),
    ))
    assert result.seller_type == SellerType.AGENT
    assert result.needs_review is True
    assert result.exclude_from_private_only_filter is True


def test_agency_in_profile_is_detected_as_agency_not_individual_agent():
    result = classify_seller(SellerClassificationRequest(
        source="cian", profile_name="Агентство недвижимости Дом",
    ))
    assert result.seller_type == SellerType.AGENCY


def test_owner_label_conflicts_with_realtor_phrase():
    result = classify_seller(SellerClassificationRequest(
        source="avito",
        source_seller_label="Собственник",
        profile_name="Иван, риелтор",
    ))
    assert result.seller_type == SellerType.AGENT
    assert result.needs_review is True
    assert result.exclude_from_private_only_filter is True


@pytest.mark.parametrize("profile", [
    "Иван Realtor", "Realty Expert", "Best Realt", "ООО Real Estate Agency",
    "Риэлт недвижимость", "Анна, риэлтор",
])
def test_realtor_and_realty_profile_spellings_are_classified(profile):
    result = classify_seller(SellerClassificationRequest(source="avito", profile_name=profile))
    assert result.seller_type in {SellerType.AGENT, SellerType.AGENCY}
    if "Realty Expert" in profile or "Best Realt" in profile:
        assert result.seller_type == SellerType.AGENT
    assert result.exclude_from_private_only_filter is True


def test_developer_is_not_misclassified_as_agent():
    result = classify_seller(SellerClassificationRequest(
        source="cian", source_seller_label="Застройщик", activity=SellerActivity(unique_properties_30d=120)
    ))
    assert result.seller_type == SellerType.DEVELOPER


def test_unknown_is_excluded_from_private_only_filter():
    result = classify_seller(SellerClassificationRequest(source="avito"))
    assert result.seller_type == SellerType.UNKNOWN
    assert result.exclude_from_private_only_filter is True


def test_negative_realtor_phrase_is_not_agent_evidence():
    result = classify_seller(SellerClassificationRequest(
        source="avito", description="Собственник, риелторов не беспокоить"
    ))
    assert result.seller_type == SellerType.PRIVATE_OWNER


def test_land_rent_endpoint_returns_validation_error():
    response = client.post("/api/v1/listings/validate", json={
        "property_type": "land", "deal_type": "rent", "price": 1000, "source": "test"
    })
    assert response.status_code == 422


def test_listing_writes_require_configured_api_key(monkeypatch):
    monkeypatch.delenv("API_WRITE_KEY", raising=False)
    response = client.post("/api/v1/listings", json=listing_payload())
    assert response.status_code == 503


def test_listing_create_search_and_price_history(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    created = client.post(
        "/api/v1/listings", json=listing_payload(), headers={"X-API-Key": "test-write-key"}
    )
    assert created.status_code == 200, created.text
    first = created.json()
    assert first["seller"]["seller_type"] == "private_owner"
    assert first["seller"]["exclude_from_private_only_filter"] is False
    assert len(first["price_history"]) == 1
    listing_id = first["id"]

    # Re-ingesting the same source ID updates one record and appends only a real price change.
    updated_payload = listing_payload(price=9750000)
    updated = client.post(
        "/api/v1/listings", json=updated_payload, headers={"X-API-Key": "test-write-key"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["id"] == listing_id
    assert updated.json()["price"] == 9750000
    assert len(updated.json()["price_history"]) == 2

    seed_account("catalog-reader-1@example.test", "Покупатель", "secure-catalog-password")
    detail = client.get(f"/api/v1/listings/{listing_id}")
    assert detail.status_code == 200
    assert detail.json()["property"]["city"] == "Стерлитамак"

    owner_results = client.get("/api/v1/listings", params={"private_owner_only": "true"})
    assert owner_results.status_code == 200
    assert owner_results.json()["total"] == 1
    assert owner_results.json()["items"][0]["id"] == listing_id


def test_listing_without_owner_evidence_is_excluded(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    payload = listing_payload(source_listing_id="avito-unknown")
    payload["seller"] = {"source_account_id": "unknown-account"}
    response = client.post(
        "/api/v1/listings", json=payload, headers={"X-API-Key": "test-write-key"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["seller"]["seller_type"] == "unknown"
    assert response.json()["seller"]["exclude_from_private_only_filter"] is True

    seed_account("catalog-reader-2@example.test", "Покупатель", "secure-catalog-password")
    results = client.get("/api/v1/listings", params={"private_owner_only": "true"})
    assert results.json()["total"] == 0


def test_cross_source_same_address_uses_one_canonical_property(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first = client.post(
        "/api/v1/listings", json=listing_payload(), headers={"X-API-Key": "test-write-key"}
    )
    second_payload = listing_payload(
        source="cian",
        source_listing_id="cian-999",
        source_url="https://example.test/cian-999",
    )
    second_payload["seller"] = {
        "source_account_id": "cian-user-2",
        "source_seller_label": "Собственник",
    }
    second = client.post(
        "/api/v1/listings", json=second_payload, headers={"X-API-Key": "test-write-key"}
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] == second.json()["property"]["id"]


def test_eighteen_distinct_objects_move_conflicted_owner_out_of_owner_filter(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    for number in range(18):
        payload = listing_payload(
            source_listing_id=f"avito-many-{number}",
            street=f"Улица {number}",
        )
        response = client.post(
            "/api/v1/listings", json=payload, headers={"X-API-Key": "test-write-key"}
        )
        assert response.status_code == 200, response.text

    last = response.json()
    assert last["seller"]["seller_type"] == "agent"
    assert last["seller"]["needs_review"] is True
    seed_account("catalog-reader-3@example.test", "Покупатель", "secure-catalog-password")
    results = client.get("/api/v1/listings", params={"private_owner_only": "true"})
    assert results.json()["total"] == 0


def test_apartments_same_building_are_not_merged_without_same_unit_number(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first = client.post(
        "/api/v1/listings",
        json=listing_payload(unit_number="17"),
        headers={"X-API-Key": "test-write-key"},
    )
    second = client.post(
        "/api/v1/listings",
        json=listing_payload(source="cian", source_listing_id="cian-flat-18", unit_number="18"),
        headers={"X-API-Key": "test-write-key"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] != second.json()["property"]["id"]


def test_apartments_without_full_address_or_coordinates_are_not_merged(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first_payload = listing_payload(street=None, house_number=None, latitude=None, longitude=None)
    second_payload = listing_payload(
        source="cian",
        source_listing_id="cian-same-city-same-unit",
        street=None,
        house_number=None,
        latitude=None,
        longitude=None,
    )
    first = client.post(
        "/api/v1/listings", json=first_payload, headers={"X-API-Key": "test-write-key"}
    )
    second = client.post(
        "/api/v1/listings", json=second_payload, headers={"X-API-Key": "test-write-key"}
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] != second.json()["property"]["id"]


def test_apartments_with_exact_coordinates_and_same_unit_can_merge(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    coordinates = {"street": None, "house_number": None, "latitude": 54.7355, "longitude": 55.9587}
    first = client.post(
        "/api/v1/listings",
        json=listing_payload(**coordinates),
        headers={"X-API-Key": "test-write-key"},
    )
    second = client.post(
        "/api/v1/listings",
        json=listing_payload(
            source="cian", source_listing_id="cian-coordinate-unit",
            **coordinates,
        ),
        headers={"X-API-Key": "test-write-key"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] == second.json()["property"]["id"]




def test_apartments_without_city_or_coordinates_are_not_merged(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first = client.post(
        "/api/v1/listings",
        json=listing_payload(city=None, street="Ленина", house_number="10", latitude=None, longitude=None),
        headers={"X-API-Key": "test-write-key"},
    )
    second = client.post(
        "/api/v1/listings",
        json=listing_payload(
            source="cian", source_listing_id="cian-no-city-apartment",
            city=None, street="Ленина", house_number="10", latitude=None, longitude=None,
        ),
        headers={"X-API-Key": "test-write-key"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] != second.json()["property"]["id"]


def test_houses_without_city_or_coordinates_are_not_merged(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    address = {
        "property_type": "house",
        "city": None,
        "street": "Ленина",
        "house_number": "10",
        "unit_number": None,
        "latitude": None,
        "longitude": None,
    }
    first = client.post(
        "/api/v1/listings",
        json=listing_payload(**address),
        headers={"X-API-Key": "test-write-key"},
    )
    second = client.post(
        "/api/v1/listings",
        json=listing_payload(source="cian", source_listing_id="cian-no-city-house", **address),
        headers={"X-API-Key": "test-write-key"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] != second.json()["property"]["id"]


def test_apartments_without_unit_number_are_not_automatically_deduplicated(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first_payload = listing_payload()
    first_payload.pop("unit_number")
    second_payload = listing_payload(source="cian", source_listing_id="cian-no-unit")
    second_payload.pop("unit_number")
    first = client.post(
        "/api/v1/listings", json=first_payload, headers={"X-API-Key": "test-write-key"}
    )
    second = client.post(
        "/api/v1/listings", json=second_payload, headers={"X-API-Key": "test-write-key"}
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["property"]["id"] != second.json()["property"]["id"]


def test_land_deduplication_uses_cadastral_number(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    base = {
        "property_type": "land",
        "deal_type": "sale",
        "price": 2500000,
        "region": "Башкортостан",
        "city": "Уфа",
        "land_area_sotka": 8,
        "source": "avito",
        "source_listing_id": "land-avito-1",
        "cadastral_number": "02:55:010101:123",
        "seller": {"source_account_id": "land-owner-1", "source_seller_label": "Собственник"},
    }
    second = dict(base, source="cian", source_listing_id="land-cian-1")
    first = client.post("/api/v1/listings", json=base, headers={"X-API-Key": "test-write-key"})
    second_response = client.post("/api/v1/listings", json=second, headers={"X-API-Key": "test-write-key"})
    assert first.status_code == 200, first.text
    assert second_response.status_code == 200, second_response.text
    assert first.json()["property"]["id"] == second_response.json()["property"]["id"]

    third = dict(second, source_listing_id="land-cian-2", cadastral_number="02:55:010101:124")
    different = client.post("/api/v1/listings", json=third, headers={"X-API-Key": "test-write-key"})
    assert different.status_code == 200, different.text
    assert different.json()["property"]["id"] != first.json()["property"]["id"]



def test_alembic_migrations_upgrade_legacy_schema_and_are_idempotent(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    database_path = tmp_path / "alembic-migration-test.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)

    # Simulate the original schema, which existed before unit/cadastral columns were added.
    command.upgrade(config, "20261205_0001")
    engine = create_engine(database_url)
    old_columns = {column["name"] for column in inspect(engine).get_columns("property_objects")}
    assert "unit_number" not in old_columns
    assert "cadastral_number" not in old_columns
    engine.dispose()

    # Upgrade legacy database to head, then run again to prove it is safe to repeat.
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    property_columns = {column["name"] for column in inspector.get_columns("property_objects")}
    assert {"unit_number", "cadastral_number", "merged_into_id"} <= property_columns
    assert {
        "seller_entities",
        "property_objects",
        "source_listings",
        "listing_price_history",
        "seller_classification_evidence",
        "seller_activity_snapshots",
        "web_users",
        "developer_sessions",
        "developer_api_keys",
        "login_attempts",
        "property_merge_audits",
        "partner_feeds",
        "partner_feed_ingestion_runs",
        "alembic_version",
    } <= set(inspector.get_table_names())
    metrapi_indexes = {index["name"]: index for index in inspector.get_indexes("property_objects")}
    assert metrapi_indexes["property_objects_metrapi_group_uidx"]["unique"] == 1
    seller_columns = {column["name"] for column in inspector.get_columns("seller_entities")}
    assert {
        "manual_seller_type",
        "manual_reviewed_at",
        "manual_reviewed_by",
        "manual_review_note",
    } <= seller_columns
    engine.dispose()



def test_metrapi_saved_seller_type_backfill_restores_private_and_realtor_labels_without_api(monkeypatch):
    cases = (
        ("private", "private_owner", "seller-backfill-private"),
        ("agency", "agency", "seller-backfill-agency"),
    )
    for raw_type, expected, seller_id in cases:
        payload = listing_payload(
            source_listing_id=seller_id,
            seller={
                "source_account_id": seller_id,
                "profile_name": "Профиль продавца",
            },
            attributes={"seller_type": raw_type},
        )
        created = create_listing(payload)
        assert created.status_code == 200, created.text
        assert created.json()["seller"]["seller_type"] == "unknown"

    with TestingSessionLocal() as db:
        result = backfill_seller_types_from_metrapi_attributes(db)
        assert result["updated"] == 2
        updated = {}
        for raw_type, expected, seller_id in cases:
            listing = db.query(models.SourceListing).filter(
                models.SourceListing.source_listing_id == seller_id
            ).one()
            seller = db.get(models.SellerEntity, listing.seller_entity_id)
            updated[raw_type] = seller.seller_type
        assert updated == {"private": "private_owner", "agency": "agency"}


def test_seller_backfill_uses_saved_profile_when_metrapi_type_is_missing():
    payload = listing_payload(
        source_listing_id="seller-backfill-profile-only",
        seller={
            "source_account_id": "seller-profile-only",
            "profile_name": "Риелтор Анна",
        },
        attributes={"rooms": 2},
    )
    created = create_listing(payload)
    assert created.status_code == 200, created.text

    with TestingSessionLocal() as db:
        listing = db.query(models.SourceListing).filter(
            models.SourceListing.source_listing_id == "seller-backfill-profile-only"
        ).one()
        seller = db.get(models.SellerEntity, listing.seller_entity_id)
        seller.seller_type = "unknown"
        seller.classification_confidence = 0
        seller.needs_review = True
        seller.classifier_version = "seller-rules-legacy"
        db.commit()

        result = backfill_seller_types_from_metrapi_attributes(db)
        db.refresh(seller)
        assert result["without_source_type"] == 1
        assert result["updated"] == 1
        assert seller.seller_type == "agent"
        assert seller.needs_review is False


def test_seller_review_requires_a_separate_admin_key(monkeypatch):
    monkeypatch.delenv("API_ADMIN_KEY", raising=False)
    response = client.get("/api/v1/admin/sellers/review-queue")
    assert response.status_code == 503


def test_manual_seller_review_persists_across_future_ingestion(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    monkeypatch.setenv("API_ADMIN_KEY", "test-admin-key")

    payload = listing_payload(source_listing_id="avito-review-1")
    payload["seller"] = {
        "source_account_id": "seller-awaiting-review",
        "profile_name": "Иван",
    }
    created = client.post(
        "/api/v1/listings", json=payload, headers={"X-API-Key": "test-write-key"}
    )
    assert created.status_code == 200, created.text
    seller = created.json()["seller"]
    assert seller["seller_type"] == "unknown"
    assert seller["needs_review"] is True

    queue = client.get(
        "/api/v1/admin/sellers/review-queue",
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert queue.status_code == 200, queue.text
    assert queue.json()["total"] == 1
    assert queue.json()["items"][0]["seller"]["id"] == seller["id"]

    reviewed = client.patch(
        f"/api/v1/admin/sellers/{seller['id']}/review",
        headers={"X-Admin-Key": "test-admin-key"},
        json={
            "seller_type": "private_owner",
            "reviewed_by": "moderator-1",
            "note": "Проверен вручную по карточке источника",
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["seller_type"] == "private_owner"
    assert reviewed.json()["needs_review"] is False
    assert reviewed.json()["is_manually_reviewed"] is True

    # Later feed data must not overwrite an explicit moderator decision.
    payload["seller"]["description"] = "Агентство недвижимости"
    payload["price"] = 9900000
    reingested = client.post(
        "/api/v1/listings", json=payload, headers={"X-API-Key": "test-write-key"}
    )
    assert reingested.status_code == 200, reingested.text
    assert reingested.json()["seller"]["seller_type"] == "private_owner"
    assert reingested.json()["seller"]["is_manually_reviewed"] is True
    assert reingested.json()["seller"]["manual_reviewed_by"] == "moderator-1"

    seed_account("catalog-reader-4@example.test", "Покупатель", "secure-catalog-password")
    owner_results = client.get("/api/v1/listings", params={"private_owner_only": "true"})
    assert owner_results.json()["total"] == 1
    cleared_queue = client.get(
        "/api/v1/admin/sellers/review-queue",
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert cleared_queue.json()["total"] == 0


def test_moderator_browser_session_is_http_only_and_can_review_seller(monkeypatch):
    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "moderation-test-secret")
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")

    page = client.get("/moderation")
    assert page.status_code == 200
    assert "Модерация" in page.text

    unauthenticated = client.get("/api/v1/moderation/sellers")
    assert unauthenticated.status_code == 401

    wrong_login = client.post("/api/v1/moderation/session", json={
        "admin_key": "incorrect",
    })
    assert wrong_login.status_code == 401
    assert "cobalt_moderator" not in client.cookies

    login = client.post("/api/v1/moderation/session", json={
        "admin_key": "moderation-test-secret",
    })
    assert login.status_code == 200, login.text
    assert login.json()["authenticated"] is True
    assert "cobalt_moderator" in client.cookies
    set_cookie = login.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie
    assert "max-age=28800" in set_cookie

    session = client.get("/api/v1/moderation/session")
    assert session.status_code == 200

    payload = listing_payload(source_listing_id="moderation-cookie-001")
    payload["seller"] = {
        "source_account_id": "moderation-cookie-seller",
        "profile_name": "Профиль на проверку",
    }
    created = create_listing(payload)
    assert created.status_code == 200, created.text
    seller_id = created.json()["seller"]["id"]
    assert created.json()["seller"]["needs_review"] is True

    queue = client.get("/api/v1/moderation/sellers")
    assert queue.status_code == 200, queue.text
    assert queue.json()["total"] == 1
    assert queue.json()["items"][0]["seller"]["id"] == seller_id

    reviewed = client.patch(
        "/api/v1/moderation/sellers/" + seller_id,
        json={
            "seller_type": "agency",
            "reviewed_by": "Модератор",
            "note": "Профиль подтверждает агентство",
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["seller_type"] == "agency"
    assert reviewed.json()["is_manually_reviewed"] is True
    assert reviewed.json()["manual_reviewed_by"] == "Модератор"

    queue_after_review = client.get("/api/v1/moderation/sellers")
    assert queue_after_review.status_code == 200
    assert queue_after_review.json()["total"] == 0

    logout = client.delete("/api/v1/moderation/session")
    assert logout.status_code == 200
    assert "cobalt_moderator" not in client.cookies
    assert client.get("/api/v1/moderation/sellers").status_code == 401


def test_wrong_admin_key_is_rejected(monkeypatch):
    monkeypatch.setenv("API_ADMIN_KEY", "correct-admin-key")
    response = client.get(
        "/api/v1/admin/sellers/review-queue",
        headers={"X-Admin-Key": "incorrect"},
    )
    assert response.status_code == 401



def test_runtime_smoke_test_exercises_persistence_history_owner_filter_and_manual_review():
    from app.smoke_test import run_runtime_smoke_test

    result = run_runtime_smoke_test()
    assert result["database_schema"] is True
    assert result["listing_create"] is True
    assert result["idempotent_update"] is True
    assert result["price_history_entries"] == 2
    assert result["strict_owner_filter"] is True
    assert result["review_queue"] is True
    assert result["manual_override_persists"] is True
    assert result["owner_records_after_manual_review"] == 2



def test_database_persistence_smoke_test_reopens_session_and_cleans_temporary_rows():
    from app.smoke_test import run_database_persistence_smoke_test

    result = run_database_persistence_smoke_test(TestingSessionLocal, expected_dialect="sqlite")
    assert result["database_dialect"] == "sqlite"
    assert result["listing_create"] is True
    assert result["price_history_entries"] == 2
    assert result["session_reopen_persistence"] is True
    assert result["strict_owner_filter"] is True
    assert result["manual_review_persists"] is True
    assert result["temporary_records_cleaned"] is True



def test_batch_ingestion_is_idempotent_and_records_price_history(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    first = listing_payload(source_listing_id="avito-batch-001")
    second = listing_payload(
        source_listing_id="avito-batch-002",
        unit_number="18",
    )
    changed_first = {**first, "price": 9_900_000}

    response = client.post(
        "/api/v1/listings/batch",
        json={"items": [first, second, changed_first]},
        headers={"X-API-Key": "test-write-key"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total"] == 3
    assert result["created"] == 2
    assert result["updated"] == 1
    assert result["rejected"] == 0
    assert [item["action"] for item in result["items"]] == [
        "created",
        "created",
        "updated",
    ]

    first_listing = result["items"][0]["listing"]
    last_listing = result["items"][2]["listing"]
    assert first_listing["id"] == last_listing["id"]
    assert first_listing["price"] == 10_000_000
    assert last_listing["price"] == 9_900_000
    assert len(last_listing["price_history"]) == 2

    seed_account("catalog-reader-5@example.test", "Покупатель", "secure-catalog-password")
    search = client.get("/api/v1/listings", params={"limit": 10})
    assert search.status_code == 200, search.text
    assert search.json()["total"] == 2


def test_batch_ingestion_requires_source_listing_ids(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    payload = listing_payload()
    payload.pop("source_listing_id")
    response = client.post(
        "/api/v1/listings/batch",
        json={"items": [payload]},
        headers={"X-API-Key": "test-write-key"},
    )
    assert response.status_code == 422



def test_product_account_api_key_lifecycle_and_integration_access(monkeypatch):
    # The browser surface is a real catalog shell, not the Swagger docs page.
    home = client.get("/")
    assert home.status_code == 200
    assert "COBALT REALTY" in home.text
    assert "/static/product.js?v=0.3.39" in home.text
    browser_bundle = client.get("/static/product.js?v=0.3.39")
    assert browser_bundle.status_code == 200
    assert "Сохранить поиск" in browser_bundle.text
    assert "Показать ещё" in browser_bundle.text
    assert "Зона сбора Metrapi" not in browser_bundle.text
    assert "city_code" not in browser_bundle.text
    assert "/api/v1/metrapi/cities" not in browser_bundle.text
    assert 'id="citySelect"' in browser_bundle.text
    assert 'id="regionSelect"' in browser_bundle.text
    assert '<select name="city"' in browser_bundle.text
    assert '<select name="region"' in browser_bundle.text
    assert "Сохранённые поиски" in browser_bundle.text
    assert "detailMainPhoto" in browser_bundle.text
    assert "function addressLabel(property)" in browser_bundle.text
    assert "sellerName ||" in browser_bundle.text
    assert "listing-card-seller" in browser_bundle.text
    luxury_css = client.get("/static/luxury.css?v=8")
    assert luxury_css.status_code == 200
    assert "floatLuxury" in luxury_css.text
    assert "prefers-reduced-motion" in luxury_css.text
    assert "seller-card" in browser_bundle.text
    assert "История цены" in browser_bundle.text
    assert "Частник" in browser_bundle.text
    assert "seller-confirmed" in browser_bundle.text
    assert "photo-count-badge" in browser_bundle.text
    assert "function locationMap(property)" in browser_bundle.text
    assert "openstreetmap.org/export/embed.html" in browser_bundle.text
    assert "Положение округлено до примерной области" in browser_bundle.text
    assert "Источник не передал координаты" in browser_bundle.text
    assert "activeFilters = readForm()" in browser_bundle.text
    assert 'name="district"' in browser_bundle.text
    assert 'name="min_area"' in browser_bundle.text
    assert 'name="rooms"' in browser_bundle.text
    assert "Модерация продавцов" in browser_bundle.text
    assert "/api/v1/moderation/session" in browser_bundle.text

    with TestingSessionLocal() as db:
        admin = models.WebUser(
            email="admin@cobaltinc.example",
            display_name="Администратор",
            password_hash=web_module._password_hash("secure-admin-password"),
            is_active=True,
            is_admin=True,
        )
        db.add(admin)
        db.commit()

    admin_login = client.post(
        "/api/v1/admin/login",
        json={"email": "admin@cobaltinc.example", "password": "secure-admin-password"},
    )
    assert admin_login.status_code == 200, admin_login.text
    user_created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "Buyer@example.test",
            "display_name": "Покупатель",
            "password": "secure-test-password",
        },
    )
    assert user_created.status_code == 200, user_created.text
    assert user_created.json()["item"]["email"] == "buyer@example.test"
    assert user_created.json()["item"]["is_admin"] is False

    client.post("/api/v1/account/logout")
    user_login = client.post(
        "/api/v1/account/login",
        json={"email": "Buyer@example.test", "password": "secure-test-password"},
    )
    assert user_login.status_code == 200, user_login.text
    assert user_login.json()["user"]["email"] == "buyer@example.test"
    assert user_login.json()["user"]["is_admin"] is False
    assert "cobalt_session" in client.cookies

    me = client.get("/api/v1/account/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Покупатель"

    # Existing ingestion remains a separate internal write credential.
    created = create_listing(listing_payload(
        source_listing_id="web-catalog-001",
        district="Центр",
        area_total_m2=45,
        rooms=2,
    ))
    assert created.status_code == 200, created.text

    no_key = client.get("/api/v1/integrations/listings")
    assert no_key.status_code == 401

    new_key = client.post(
        "/api/v1/account/api-keys",
        json={"name": "Основной сайт"},
    )
    assert new_key.status_code == 200, new_key.text
    plain_key = new_key.json()["api_key"]
    assert plain_key.startswith("cbr_live_")
    key_id = new_key.json()["item"]["id"]

    # Customer-facing integration endpoint accepts either the API-key header or Bearer auth.
    integrated = client.get(
        "/api/v1/integrations/listings",
        params={
            "district": "Цент",
            "min_area": 40,
            "max_area": 50,
            "rooms": 2,
        },
        headers={"Authorization": "Bearer " + plain_key},
    )
    assert integrated.status_code == 200, integrated.text
    assert integrated.json()["total"] == 1
    assert integrated.json()["items"][0]["property"]["district"] == "Центр"
    assert integrated.json()["integration"]["key_name"] == "Основной сайт"

    listed_keys = client.get("/api/v1/account/api-keys")
    assert listed_keys.status_code == 200
    assert listed_keys.json()["items"][0]["prefix"] == new_key.json()["item"]["prefix"]
    assert plain_key not in str(listed_keys.json())

    revoked = client.delete("/api/v1/account/api-keys/" + key_id)
    assert revoked.status_code == 200
    rejected_after_revoke = client.get(
        "/api/v1/integrations/listings",
        headers={"X-API-Key": plain_key},
    )
    assert rejected_after_revoke.status_code == 401

    logout = client.post("/api/v1/account/logout")
    assert logout.status_code == 200
    signed_out = client.get("/api/v1/account/me")
    assert signed_out.status_code == 401



def test_temporary_admin_registration_and_bootstrap_are_removed(monkeypatch):
    monkeypatch.setenv("COBALT_TEMP_ADMIN_REGISTRATION", "true")
    assert client.get("/admin/register").status_code == 404

    bootstrap = client.post(
        "/api/v1/admin/bootstrap",
        json={
            "email": "not-used@cobaltinc.example",
            "display_name": "Not used",
            "password": "temporary-admin-password",
        },
    )
    assert bootstrap.status_code == 404
    rejected_admin_signup = client.post(
        "/api/v1/account/register",
        json={
            "email": "not-used@cobaltinc.example",
            "display_name": "Not used",
            "password": "temporary-admin-password",
            "bootstrap_token": "test-initial-admin-code",
        },
    )
    assert rejected_admin_signup.status_code == 422
    assert client.get("/api/v1/account/me").status_code == 401


def test_admin_and_user_authentication_are_separate():
    assert client.get("/admin/login").status_code == 200
    assert client.get("/login").status_code == 200
    browser_bundle = client.get("/static/product.js?v=0.3.39")
    assert browser_bundle.status_code == 200
    assert "Вход администратора" in browser_bundle.text
    assert "Вход пользователя" in browser_bundle.text

    with TestingSessionLocal() as db:
        admin = models.WebUser(
            email="admin@cobaltinc.example",
            display_name="Администратор",
            password_hash=web_module._password_hash("secure-admin-password"),
            is_active=True,
            is_admin=True,
        )
        db.add(admin)
        db.commit()

    admin_login = client.post(
        "/api/v1/admin/login",
        json={"email": "admin@cobaltinc.example", "password": "secure-admin-password"},
    )
    assert admin_login.status_code == 200, admin_login.text
    assert admin_login.json()["user"]["is_admin"] is True

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.test",
            "display_name": "Покупатель",
            "password": "secure-user-password",
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["item"]["is_admin"] is False
    client.post("/api/v1/account/logout")

    user_login = client.post(
        "/api/v1/account/login",
        json={"email": "buyer@example.test", "password": "secure-user-password"},
    )
    assert user_login.status_code == 200, user_login.text
    assert user_login.json()["user"]["is_admin"] is False
    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.post(
        "/api/v1/admin/login",
        json={"email": "buyer@example.test", "password": "secure-user-password"},
    ).status_code == 401

    client.post("/api/v1/account/logout")
    assert client.post(
        "/api/v1/account/login",
        json={"email": "admin@cobaltinc.example", "password": "secure-admin-password"},
    ).status_code == 403
    assert client.get("/api/v1/admin/integrations/status").status_code == 401


def test_admin_login_accepts_account_login_without_email_input():
    username = "CobaltRoot"
    password = "secure-admin-password"
    with TestingSessionLocal() as db:
        db.add(models.WebUser(
            email="cobaltroot@cobaltinc.example",
            display_name="Основной администратор",
            password_hash=web_module._password_hash(password),
            is_active=True,
            is_admin=True,
        ))
        db.commit()

    browser_bundle = client.get("/static/product.js?v=0.3.39")
    assert browser_bundle.status_code == 200
    assert "Логин администратора" in browser_bundle.text
    assert 'name="login" type="text"' in browser_bundle.text

    login = client.post(
        "/api/v1/admin/login",
        json={"login": "cobalTroot", "password": password},
    )
    assert login.status_code == 200, login.text
    assert login.json()["admin"] is True
    assert login.json()["user"]["is_admin"] is True
    assert client.get("/api/v1/admin/users").status_code == 200


def test_gov_suitability_note_only_marks_one_room_apartment_sales_after_2000():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    script = (root / "app" / "static" / "product.js").read_text(encoding="utf-8")
    styles = (root / "app" / "static" / "luxury.css").read_text(encoding="utf-8")
    assert 'item.deal_type === "sale"' in script
    assert 'property.property_type === "apartment"' in script
    assert 'const rooms = Number(property.rooms)' in script
    assert 'Number.isInteger(rooms) && rooms === 1' in script
    assert 'Number.isInteger(buildYear) && buildYear > 2000' in script
    assert 'gov-eligibility-card-note">Подходит под ГОС' in script
    assert 'gov-eligibility-detail">Подходит под ГОС' in script
    assert 'gov-eligibility-badge' not in script
    assert '.gov-eligibility-card-note' in styles
    assert 'color:#ff777d' in styles


def test_catalogue_frontend_hides_results_until_registered_user_signs_in():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "product.js").read_text(
        encoding="utf-8"
    )
    assert 'await api("/api/v1/account/me")' in script
    assert "Каталог недвижимости —" in script
    assert '"/web/listings?"' in script
    assert 'window.location.replace("/login?next="' in script


def test_listing_browser_uses_russian_seller_and_build_status_labels():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "product.js").read_text(
        encoding="utf-8"
    )
    assert 'private_owner: "Частник"' in script
    assert 'agent: "Агент"' in script
    assert 'agency: "Агентство"' in script
    assert 'build_status: "Тип жилья"' in script
    assert 'secondary: "Вторичное жильё"' in script
    assert 'new: "Новостройка"' in script


def test_listing_detail_api_exposes_photo_gallery_seller_review_and_price_history(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    payload = listing_payload(
        source_listing_id="detail-gallery-001",
        photos=[
            "https://img.example.test/1.jpg",
            "https://img.example.test/2.jpg",
            "https://img.example.test/3.jpg",
        ],
        latitude=54.7355,
        longitude=55.9587,
    )
    created = create_listing(payload)
    assert created.status_code == 200, created.text
    listing_id = created.json()["id"]

    seed_account("catalog-reader-6@example.test", "Покупатель", "secure-catalog-password")
    detail = client.get("/web/listings/" + listing_id)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert data["photos"] == payload["photos"]
    assert created.json()["property"]["latitude"] == 54.7355
    assert created.json()["property"]["longitude"] == 55.9587
    assert data["property"]["latitude"] == 54.736
    assert data["property"]["longitude"] == 55.959
    assert data["seller"]["seller_type"] == "private_owner"
    assert data["seller"]["needs_review"] is False
    assert data["seller"]["display_name"] == "Иван"
    assert len(data["price_history"]) == 1


def test_listing_results_require_a_registered_account_and_round_coordinates(monkeypatch):
    payload = listing_payload(
        source_listing_id="public-location-precision-001",
        city="Стерлитамак",
        latitude=54.7355,
        longitude=55.9587,
    )
    created = create_listing(payload)
    assert created.status_code == 200, created.text
    listing_id = created.json()["id"]

    protected_responses = [
        client.get("/api/v1/listings", params={"city": "Стерлитамак"}),
        client.get("/api/v1/listings/" + listing_id),
        client.get("/web/listings", params={"city": "Стерлитамак"}),
        client.get("/web/listings/" + listing_id),
        client.get("/api/v1/metrapi/facets"),
    ]
    assert [response.status_code for response in protected_responses] == [401, 401, 401, 401, 401]

    seed_account("catalog-reader-7@example.test", "Покупатель", "secure-catalog-password")
    public_responses = [
        client.get("/api/v1/listings", params={"city": "Стерлитамак"}),
        client.get("/api/v1/listings/" + listing_id),
        client.get("/web/listings", params={"city": "Стерлитамак"}),
        client.get("/web/listings/" + listing_id),
    ]
    for response in public_responses:
        assert response.status_code == 200, response.text
        body = response.json()
        listing = body["items"][0] if "items" in body else body
        assert listing["property"]["latitude"] == 54.736
        assert listing["property"]["longitude"] == 55.959
        assert listing["property"]["latitude"] != payload["latitude"]
        assert listing["property"]["longitude"] != payload["longitude"]



def test_saved_searches_are_account_scoped_and_persistent():
    assert client.get("/api/v1/account/saved-searches").status_code == 401
    seed_account("search-owner@example.test", "Владелец поиска", "secure-test-password", is_admin=True)

    created = client.post("/api/v1/account/saved-searches", json={
        "name": "Уфа до 12 млн",
        "filters": {
            "city": "Уфа", "property_type": "apartment", "deal_type": "sale",
            "max_price": 12000000, "private_owner_only": True, "sort_by": "price_asc",
        },
    })
    assert created.status_code == 200, created.text
    saved = created.json()["item"]
    assert saved["name"] == "Уфа до 12 млн"
    assert saved["filters"]["city"] == "Уфа"
    assert saved["filters"]["max_price"] == 12000000
    search_id = saved["id"]

    listed = client.get("/api/v1/account/saved-searches")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["id"] == search_id

    second_user = client.post("/api/v1/admin/users", json={
        "email": "other-user@example.test", "display_name": "Другой пользователь",
        "password": "secure-test-password",
    })
    assert second_user.status_code == 200
    assert client.post("/api/v1/account/logout").status_code == 200
    second_login = client.post("/api/v1/account/login", json={
        "email": "other-user@example.test", "password": "secure-test-password",
    })
    assert second_login.status_code == 200
    assert client.get("/api/v1/account/saved-searches").json()["items"] == []
    assert client.delete("/api/v1/account/saved-searches/" + search_id).status_code == 404

    assert client.post("/api/v1/account/logout").status_code == 200
    owner_login = client.post("/api/v1/admin/login", json={
        "email": "search-owner@example.test", "password": "secure-test-password",
    })
    assert owner_login.status_code == 200
    owner_list = client.get("/api/v1/account/saved-searches")
    assert [item["id"] for item in owner_list.json()["items"]] == [search_id]
    assert client.delete("/api/v1/account/saved-searches/" + search_id).status_code == 200
    assert client.get("/api/v1/account/saved-searches").json()["items"] == []



def test_saved_search_validation_and_limit_fields():
    seed_account("validation@example.test", "Проверка", "secure-test-password")
    assert client.post("/api/v1/account/saved-searches", json={
        "name": "Поиск без города",
        "filters": {"property_type": "apartment", "deal_type": "sale"},
    }).status_code == 422
    assert client.post("/api/v1/account/saved-searches", json={
        "name": "Поиск только по старой зоне",
        "filters": {"city_code": "bashkortostan"},
    }).status_code == 422
    assert client.post("/api/v1/account/saved-searches", json={
        "name": "Неверная цена",
        "filters": {"min_price": 5000000, "max_price": 1000000},
    }).status_code == 422
    assert client.post("/api/v1/account/saved-searches", json={
        "name": "Неверная площадь",
        "filters": {"min_area": 100, "max_area": 40},
    }).status_code == 422
    assert client.post("/api/v1/account/saved-searches", json={
        "name": "Аренда земли",
        "filters": {"property_type": "land", "deal_type": "rent"},
    }).status_code == 422


def test_catalog_location_directory_returns_city_and_region_dropdown_values():
    create_ufa = create_listing(listing_payload(
        source_listing_id="location-directory-ufa",
        city="Уфа",
        region="Башкортостан",
        unit_number="LOC-UFA-1",
    ))
    create_sterlitamak = create_listing(listing_payload(
        source_listing_id="location-directory-sterlitamak",
        city="Стерлитамак",
        region="Республика Башкортостан",
        unit_number="LOC-STER-1",
    ))
    assert create_ufa.status_code == 200, create_ufa.text
    assert create_sterlitamak.status_code == 200, create_sterlitamak.text

    response = client.get("/api/v1/catalog/locations")
    assert response.status_code == 200, response.text
    data = response.json()
    bashkortostan = next(
        region for region in data["regions"]
        if region["value"] in {"Башкортостан", "Республика Башкортостан"}
    )
    assert bashkortostan["count"] == 1
    city_names = {
        item["value"] for item in data["cities"]
        if item["region"] == bashkortostan["value"]
    }
    assert city_names == {"Стерлитамак", "Ишимбай", "Салават"}
    city_counts = {
        item["value"]: item["count"] for item in data["cities"]
        if item["region"] == bashkortostan["value"]
    }
    assert city_counts == {"Стерлитамак": 1, "Ишимбай": 0, "Салават": 0}


def test_city_catalogue_search_queues_all_categories_without_calling_metrapi(monkeypatch):
    from app.metrapi_client import MetrapiClient

    def unexpected_upstream_call(*args, **kwargs):
        raise AssertionError("Selecting a city must queue DB backfill, not call Metrapi in the web request.")

    monkeypatch.setattr(MetrapiClient, "get", unexpected_upstream_call)
    seed_account("catalog-backfill-reader@example.test", "Покупатель", "secure-backfill-password")

    response = client.get("/web/listings", params={
        "city": "Ишимбай",
        "region": "Башкортостан",
        "property_type": "apartment",
        "deal_type": "sale",
    })
    assert response.status_code == 200, response.text
    assert response.json()["source"] == "local_database"
    assert response.json()["catalog_population"]["location"] == "Ишимбай"
    assert response.json()["catalog_population"]["status"] == "pending"

    with TestingSessionLocal() as db:
        seed = db.query(MetrapiCatalogSeed).one()
        assert seed.filters["locality"] == "Ишимбай"
        assert seed.filters["realty_type"] == ["flat", "house", "land", "commercial"]
        assert "deal_type" not in seed.filters
        feed = db.get(MetrapiFeedScope, seed.scope_hash)
        assert feed is not None
        assert feed.filters == seed.filters


def test_all_cities_catalogue_search_queues_only_three_selected_cities(monkeypatch):
    from app.metrapi_client import MetrapiClient

    def unexpected_upstream_call(*args, **kwargs):
        raise AssertionError("All-cities browsing must queue database imports, not call Metrapi in the web request.")

    monkeypatch.setattr(MetrapiClient, "get", unexpected_upstream_call)
    assert create_listing(listing_payload(
        source_listing_id="all-cities-sterlitamak",
        city="Стерлитамак",
        region="Республика Башкортостан",
        unit_number="ALL-STER-1",
    )).status_code == 200
    assert create_listing(listing_payload(
        source_listing_id="all-cities-kazan",
        city="Казань",
        region="Татарстан",
        unit_number="ALL-KAZAN-1",
    )).status_code == 200
    seed_account("all-cities-reader@example.test", "Покупатель", "secure-all-cities-password")

    response = client.get("/web/listings", params={
        "property_type": "apartment",
        "deal_type": "sale",
    })
    assert response.status_code == 200, response.text
    population = response.json()["catalog_population"]
    assert population["location"] == "все города"
    assert population["status"] == "pending"
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["property"]["city"] == "Стерлитамак"

    with TestingSessionLocal() as db:
        seeds = db.query(MetrapiCatalogSeed).all()
        by_city = {seed.filters["locality"]: seed for seed in seeds}
        assert set(by_city) == {"Салават", "Ишимбай", "Стерлитамак"}
        for seed in seeds:
            assert seed.filters["realty_type"] == ["flat", "house", "land", "commercial"]
            assert "deal_type" not in seed.filters
            assert "region" not in seed.filters
            feed = db.get(MetrapiFeedScope, seed.scope_hash)
            assert feed is not None
            assert feed.filters == seed.filters


def test_catalogue_status_surfaces_global_metrapi_pause():
    seed_account("catalog-rate-limit-reader@example.test", "Покупатель", "secure-rate-limit-password")
    with TestingSessionLocal() as db:
        db.add(RealtyWorkerState(
            id=1,
            next_channel="feed",
            last_error="Metrapi ограничил частоту запросов.",
        ))
        db.commit()

    response = client.get("/web/listings", params={"city": "Салават"})
    assert response.status_code == 200, response.text
    population = response.json()["catalog_population"]
    assert population["location"] == "Салават"
    assert population["status"] == "error"
    assert "ограничил частоту запросов" in population["last_error"]


def test_catalogue_history_worker_retains_rate_limit_and_retries_after_cooldown(monkeypatch):
    from app import worker as worker_module
    from app.metrapi_client import MetrapiError

    filters = {"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]}
    scope_hash = "s" * 64
    calls = []

    with TestingSessionLocal() as db:
        db.add(MetrapiCatalogSeed(scope_hash=scope_hash, filters=filters, seeded=False))
        db.commit()

        def throttled(*args, **kwargs):
            calls.append("throttled")
            raise MetrapiError(
                "Metrapi ограничил частоту запросов.",
                status_code=429,
                retry_after=120,
            )

        monkeypatch.setattr(worker_module, "_api_get", throttled)
        with pytest.raises(MetrapiError):
            worker_module._seed_one_catalog_scope(db, object())

        db.expire_all()
        paused = db.get(MetrapiCatalogSeed, scope_hash)
        assert paused.seeded is False
        assert "ограничил частоту запросов" in paused.last_error
        assert worker_module._seed_one_catalog_scope(db, object()) is False
        assert calls == ["throttled"]

        paused.last_sync_at = worker_module._utcnow() - worker_module.timedelta(seconds=181)
        db.add(paused)
        db.commit()

        monkeypatch.setattr(
            worker_module,
            "_api_get",
            lambda *args, **kwargs: {"items": [], "next_cursor": None},
        )
        assert worker_module._seed_one_catalog_scope(db, object()) is True
        db.expire_all()
        completed = db.get(MetrapiCatalogSeed, scope_hash)
        assert completed.seeded is True
        assert completed.last_error is None


def test_only_configured_cities_are_available_and_queue_history_imports():
    seed_account("ufa-disabled-reader@example.test", "Покупатель", "secure-ufa-disabled-password")
    response = client.get("/web/listings", params={
        "city": "Уфа",
        "region": "Башкортостан",
    })
    assert response.status_code == 200, response.text
    assert response.json()["catalog_population"] is None
    with TestingSessionLocal() as db:
        assert db.query(MetrapiCatalogSeed).count() == 0

    from app.worker import _is_supported_city_filter
    assert _is_supported_city_filter({"city": "Уфа"}) is False
    assert _is_supported_city_filter({"locality": "г. Салават"}) is True
    assert _is_supported_city_filter({"city": "Ишимбай"}) is True
    assert _is_supported_city_filter({"city": "Казань"}) is False


def test_metrapi_worker_uses_slow_shared_request_and_feed_intervals():
    from app import worker as worker_module

    assert worker_module.WORKER_TICK_INTERVAL_SECONDS == 5.0
    assert worker_module.REQUEST_INTERVAL_SECONDS == 30.0
    assert worker_module.METRAPI_FEED_POLL_INTERVAL_SECONDS == 600.0
    assert worker_module.METRAPI_DELISTED_POLL_INTERVAL_SECONDS == 1800.0
    assert worker_module.SEED_PAGE_LIMIT == 1000
    assert worker_module.FEED_PAGE_LIMIT == 1000
    assert worker_module.DELISTED_PAGE_LIMIT == 1000


def test_new_city_feed_cursor_is_initialized_before_stale_due_feed(monkeypatch):
    from app import worker as worker_module
    from datetime import timedelta

    with TestingSessionLocal() as db:
        new_city = MetrapiFeedScope(
            scope_hash="a" * 64,
            filters={"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]},
            cursor=None,
            last_polled_at=worker_module._utcnow(),
        )
        old_city = MetrapiFeedScope(
            scope_hash="b" * 64,
            filters={"locality": "Ишимбай", "realty_type": ["flat", "house", "land", "commercial"]},
            cursor="old-cursor",
            last_polled_at=worker_module._utcnow() - timedelta(hours=1),
        )
        db.add_all([new_city, old_city])
        db.commit()

        calls = []
        def fake_api_get(session, api_client, path, params):
            calls.append((path, dict(params)))
            return {"items": [], "next_cursor": "live-from-now"}

        monkeypatch.setattr(worker_module, "_api_get", fake_api_get)
        assert worker_module._poll_one_feed_scope(db, object(), None) is True
        db.expire_all()
        refreshed = db.get(MetrapiFeedScope, "a" * 64)
        untouched = db.get(MetrapiFeedScope, "b" * 64)
        assert refreshed.cursor == "live-from-now"
        assert untouched.cursor == "old-cursor"

    assert calls == [("/v1/feed", {
        "locality": "Салават",
        "realty_type": ["flat", "house", "land", "commercial"],
        "limit": worker_module.FEED_PAGE_LIMIT,
    })]


def test_feed_scope_cleanup_removes_broad_region_and_unconfigured_cities():
    from app import worker as worker_module

    with TestingSessionLocal() as db:
        db.add_all([
            MetrapiCatalogSeed(
                scope_hash="r" * 64,
                filters={"region": "Башкортостан", "realty_type": ["flat", "house", "land", "commercial"]},
                seeded=False,
            ),
            MetrapiCatalogSeed(
                scope_hash="k" * 64,
                filters={"locality": "Казань", "realty_type": ["flat", "house", "land", "commercial"]},
                seeded=False,
            ),
            MetrapiCatalogSeed(
                scope_hash="s" * 64,
                filters={"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]},
                seeded=False,
            ),
        ])
        db.add_all([
            MetrapiFeedScope(scope_hash="r" * 64, filters={"region": "Башкортостан"}),
            MetrapiFeedScope(scope_hash="k" * 64, filters={"locality": "Казань"}),
            MetrapiFeedScope(scope_hash="s" * 64, filters={"locality": "Салават"}),
        ])
        db.commit()

        worker_module._ensure_feed_scopes(db, [])
        seeds = db.query(MetrapiCatalogSeed).all()
        feeds = db.query(MetrapiFeedScope).all()
        assert [row.filters["locality"] for row in seeds] == ["Салават"]
        assert [row.filters["locality"] for row in feeds] == ["Салават"]


def test_catalogue_history_worker_prioritizes_selected_city_over_broad_region(monkeypatch):
    from app import worker as worker_module

    with TestingSessionLocal() as db:
        db.add(MetrapiCatalogSeed(
            scope_hash="b" * 64,
            filters={"region": "Башкортостан", "realty_type": ["flat", "house", "land", "commercial"]},
            seeded=False,
        ))
        db.add(MetrapiCatalogSeed(
            scope_hash="z" * 64,
            filters={"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]},
            seeded=False,
        ))
        db.commit()

        calls = []
        def fake_api_get(session, api_client, path, params):
            calls.append(dict(params))
            return {"items": [], "next_cursor": None}

        monkeypatch.setattr(worker_module, "_api_get", fake_api_get)
        assert worker_module._seed_one_catalog_scope(db, object()) is True

    assert calls[0]["locality"] == "Салават"
    assert "region" not in calls[0]


def test_catalogue_history_worker_paginates_all_city_types(monkeypatch):
    from app import worker as worker_module

    filters = {"locality": "Ишимбай", "realty_type": ["flat", "house", "land", "commercial"]}
    scope_hash = "u" * 64
    calls = []

    with TestingSessionLocal() as db:
        db.add(MetrapiCatalogSeed(scope_hash=scope_hash, filters=filters, seeded=False))
        db.commit()

        pages = [
            {"items": [], "next_cursor": "page-2"},
            {"items": [], "next_cursor": None},
        ]

        def fake_api_get(session, api_client, path, params):
            calls.append((path, dict(params)))
            return pages.pop(0)

        monkeypatch.setattr(worker_module, "_api_get", fake_api_get)
        assert worker_module._seed_one_catalog_scope(db, object()) is True
        db.expire_all()
        queued = db.get(MetrapiCatalogSeed, scope_hash)
        assert queued.seeded is False
        assert queued.items_cursor == "page-2"

        assert worker_module._seed_one_catalog_scope(db, object()) is True
        db.expire_all()
        complete = db.get(MetrapiCatalogSeed, scope_hash)
        assert complete.seeded is True
        assert complete.items_cursor is None

    assert len(calls) == 2
    assert all(path == "/v1/items" for path, _ in calls)
    assert all(params["locality"] == "Ишимбай" for _, params in calls)
    assert all(params["realty_type"] == ["flat", "house", "land", "commercial"] for _, params in calls)
    assert calls[0][1]["limit"] == 1000
    assert calls[1][1]["cursor"] == "page-2"


def test_catalogue_region_filter_matches_republic_prefix_variant():
    seed_account("sterlitamak-reader@example.test", "Покупатель", "secure-sterlitamak-password")
    created = create_listing(listing_payload(
        source_listing_id="sterlitamak-region-alias",
        city="Стерлитамак",
        region="Башкортостан",
    ))
    assert created.status_code == 200, created.text

    response = client.get("/web/listings", params={
        "city": "Стерлитамак",
        "region": "Республика Башкортостан",
    })
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1


def test_catalogue_supports_price_area_room_district_filters_and_sorting(monkeypatch):
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    expensive = create_listing(listing_payload(
        source_listing_id="catalog-price-high", city="Стерлитамак", price=12000000, unit_number="101",
        district="Центр", area_total_m2=78, rooms=3,
    ))
    affordable = create_listing(listing_payload(
        source_listing_id="catalog-price-low", city="Стерлитамак", price=8000000, unit_number="102",
        district="Сипайлово", area_total_m2=42, rooms=1,
    ))
    assert expensive.status_code == 200, expensive.text
    assert affordable.status_code == 200, affordable.text

    seed_account("catalog-reader-8@example.test", "Покупатель", "secure-catalog-password")
    sorted_results = client.get("/web/listings", params={"sort_by": "price_asc"})
    assert sorted_results.status_code == 200, sorted_results.text
    assert [item["price"] for item in sorted_results.json()["items"]] == [8000000, 12000000]

    ranged = client.get("/web/listings", params={
        "min_price": 9000000,
        "max_price": 13000000,
        "private_owner_only": "true",
        "district": "Цент",
        "min_area": 70,
        "max_area": 90,
        "rooms": 3,
    })
    assert ranged.status_code == 200, ranged.text
    assert ranged.json()["total"] == 1
    assert ranged.json()["items"][0]["price"] == 12000000
    assert ranged.json()["items"][0]["property"]["district"] == "Центр"

    invalid_price = client.get("/web/listings", params={
        "min_price": 13000000,
        "max_price": 9000000,
    })
    assert invalid_price.status_code == 422
    invalid_area = client.get("/web/listings", params={
        "min_area": 90,
        "max_area": 50,
    })
    assert invalid_area.status_code == 422



def test_duplicate_registration_and_invalid_password_are_rejected():
    seed_account("same@example.test", "Test User", "secure-test-password", is_admin=True)
    duplicate = client.post("/api/v1/admin/users", json={
        "email": "same@example.test", "display_name": "Duplicate",
        "password": "another-secure-password",
    })
    assert duplicate.status_code == 409
    invalid_password = client.post("/api/v1/admin/users", json={
        "email": "new@example.test", "display_name": "New User", "password": "short",
    })
    assert invalid_password.status_code == 422
    weak_registration = client.post("/api/v1/account/register", json={
        "email": "public@example.test", "display_name": "Public",
        "password": "short",
    })
    assert weak_registration.status_code == 422




def test_public_registration_creates_standard_user_and_starts_session():
    response = client.post("/api/v1/account/register", json={
        "email": "new-customer@example.test",
        "display_name": "Новый клиент",
        "password": "secure-public-password",
    })
    assert response.status_code == 200, response.text
    assert response.json()["user"]["is_admin"] is False
    assert response.json()["user"]["email"] == "new-customer@example.test"
    assert client.get("/api/v1/account/me").status_code == 200
    assert client.get("/api/v1/account/saved-searches").json()["items"] == []
    assert client.post("/api/v1/admin/login", json={
        "email": "new-customer@example.test", "password": "secure-public-password",
    }).status_code == 401


def test_public_catalog_ui_has_registration_but_no_admin_login_link():
    page = client.get("/login")
    assert page.status_code == 200
    assert 'href="/admin/login"' not in page.text
    bundle = client.get("/static/product.js?v=0.3.39")
    assert bundle.status_code == 200
    assert 'href="/register?next=' in bundle.text
    assert 'href="/admin/login">Вход администратора' not in bundle.text


def test_catalog_search_reads_only_local_database(monkeypatch):
    from app.metrapi_client import MetrapiClient

    def unexpected_upstream_call(*args, **kwargs):
        raise AssertionError("Catalog browsing must never call Metrapi.")

    monkeypatch.setattr(MetrapiClient, "get", unexpected_upstream_call)
    seed_account("catalog-reader-ufa@example.test", "Покупатель", "secure-ufa-password")
    created = create_listing(listing_payload(
        source_listing_id="local-only-sterlitamak-city",
        city="Стерлитамак",
        region="Башкортостан",
        unit_number="LOCAL-STER-1",
    ))
    assert created.status_code == 200, created.text

    response = client.get("/web/listings", params={"city": "Стерлитамак"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 1
    assert data["source"] == "local_database"
    assert data["refresh_interval_seconds"] == 180
    assert "metrapi" not in data

    unsupported = client.get("/web/listings", params={"city": "Уфа"})
    assert unsupported.status_code == 200, unsupported.text
    assert unsupported.json()["total"] == 0
    assert unsupported.json()["source"] == "local_database"


def test_catalog_filter_facets_are_built_from_local_records(monkeypatch):
    from app.metrapi_client import MetrapiClient

    def unexpected_upstream_call(*args, **kwargs):
        raise AssertionError("Local filter suggestions must never call Metrapi.")

    monkeypatch.setattr(MetrapiClient, "get", unexpected_upstream_call)
    seed_account("catalog-facets@example.test", "Покупатель", "secure-facets-password")
    payload = listing_payload(
        source_listing_id="local-facets-ufa",
        city="Уфа",
        district="Кировский район",
        attributes={
            "metro": "Площадь Тукая",
            "microdistrict": "Центр",
            "land_status": "ИЖС",
            "mcd": "Нет",
        },
    )
    created = create_listing(payload)
    assert created.status_code == 200, created.text

    response = client.get("/api/v1/catalog/facets", params={"locality": "Уфа", "deal_type": "sale"})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert {row["value"] for row in items["districts"]} == {"Кировский район"}
    assert {row["value"] for row in items["metros"]} == {"Площадь Тукая"}
    assert {row["value"] for row in items["microdistricts"]} == {"Центр"}
    assert {row["value"] for row in items["land_statuses"]} == {"ИЖС"}
    assert response.json()["source"] == "local_database"


def test_listing_photos_are_served_as_webp_from_file_cache_not_database(monkeypatch):
    from types import SimpleNamespace

    source_url = "https://img.example.test/property/original.jpg"
    created = create_listing(listing_payload(
        source_listing_id="photo-cache-route-001",
        photos=[source_url],
    ))
    assert created.status_code == 200, created.text
    listing_id = created.json()["id"]
    endpoint = f"/media/listings/{listing_id}/0"

    # Photo delivery is private because catalogue access requires an account.
    assert client.get(endpoint).status_code == 401

    seed_account("photo-reader@example.test", "Покупатель", "secure-photo-password")
    calls = []

    def fake_image_cache(url):
        calls.append(url)
        return SimpleNamespace(content=b"RIFF-webp-data", etag="photo-etag-001", cache_hit=False)

    monkeypatch.setattr(web_module, "get_optimized_image", fake_image_cache)
    response = client.get(endpoint)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"].startswith("private")
    assert response.headers["etag"] == '"photo-etag-001"'
    assert response.content == b"RIFF-webp-data"
    assert calls == [source_url]

    not_modified = client.get(endpoint, headers={"If-None-Match": '"photo-etag-001"'})
    assert not_modified.status_code == 304

    detail = client.get("/web/listings/" + listing_id)
    assert detail.status_code == 200, detail.text
    assert detail.json()["photos"] == [source_url]

    client.post("/api/v1/account/logout")
    assert client.get(endpoint).status_code == 401


def test_metrapi_feed_scope_is_polled_at_ten_minute_intervals(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.integration_models import MetrapiFeedScope
    from app.worker import _poll_one_feed_scope

    calls = []

    def fake_api_get(db, client, path, params):
        calls.append((path, dict(params)))
        return {"items": [], "next_cursor": "feed-cursor-1"}

    monkeypatch.setattr("app.worker._api_get", fake_api_get)
    with TestingSessionLocal() as db:
        scope = MetrapiFeedScope(
            scope_hash="a" * 64,
            filters={"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]},
        )
        db.add(scope)
        db.commit()

        assert _poll_one_feed_scope(db, object(), None) is True
        assert len(calls) == 1
        assert calls[0][0] == "/v1/feed"

        assert _poll_one_feed_scope(db, object(), None) is False
        assert len(calls) == 1

        scope = db.get(MetrapiFeedScope, "a" * 64)
        scope.last_polled_at = datetime.now(timezone.utc) - timedelta(seconds=601)
        db.commit()

        assert _poll_one_feed_scope(db, object(), None) is True
        assert len(calls) == 2
        assert calls[1][1]["cursor"] == "feed-cursor-1"


def test_metrapi_delisted_feed_is_polled_at_thirty_minute_intervals(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.integration_models import RealtyWorkerState
    from app.worker import _process_delisted

    calls = []

    def fake_api_get(db, client, path, params):
        calls.append((path, dict(params)))
        return {"items": [], "next_cursor": "delisted-cursor-1"}

    monkeypatch.setattr("app.worker._api_get", fake_api_get)
    with TestingSessionLocal() as db:
        db.add(RealtyWorkerState(id=1, next_channel="feed"))
        db.commit()

        assert _process_delisted(db, object()) is True
        assert len(calls) == 1
        assert calls[0][0] == "/v1/feed/delisted"

        assert _process_delisted(db, object()) is False
        assert len(calls) == 1

        state = db.get(RealtyWorkerState, 1)
        state.last_worker_at = datetime.now(timezone.utc) - timedelta(seconds=1801)
        db.commit()

        assert _process_delisted(db, object()) is True
        assert len(calls) == 2
        assert calls[1][1]["cursor"] == "delisted-cursor-1"


def test_login_uses_password_hash_and_sets_session_cookie():
    email, password = "login@example.test", "another-secure-password"
    seed_account(email, "Login User", password, sign_in=False)
    wrong = client.post("/api/v1/account/login", json={"email": email, "password": "incorrect-password"})
    assert wrong.status_code == 401
    correct = client.post("/api/v1/account/login", json={"email": email, "password": password})
    assert correct.status_code == 200
    assert correct.json()["user"]["is_admin"] is False
    assert client.get("/api/v1/account/me").status_code == 200



def test_login_limits_repeated_failures_and_returns_retry_after(monkeypatch):
    from app.models import LoginAttempt
    monkeypatch.setattr(web_module, "LOGIN_ATTEMPT_LIMIT", 2)
    email, password = "throttle@example.test", "secure-throttle-password"
    seed_account(email, "Throttle User", password, sign_in=False)
    wrong_payload = {"email": email, "password": "wrong-password"}
    assert client.post("/api/v1/account/login", json=wrong_payload).status_code == 401
    assert client.post("/api/v1/account/login", json=wrong_payload).status_code == 401
    blocked = client.post("/api/v1/account/login", json={"email": email, "password": password})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert "cobalt_session" not in blocked.headers.get("set-cookie", "")
    with TestingSessionLocal() as db:
        attempts = db.query(LoginAttempt).all()
        assert len(attempts) == 2
        assert len(attempts[0].key_hash) == 64
        assert email not in attempts[0].key_hash
        assert "testclient" not in attempts[0].key_hash



def test_successful_login_clears_failed_attempt_bucket(monkeypatch):
    from app.models import LoginAttempt
    monkeypatch.setattr(web_module, "LOGIN_ATTEMPT_LIMIT", 2)
    email, password = "clear-throttle@example.test", "secure-throttle-password"
    seed_account(email, "Clear Throttle", password, sign_in=False)
    wrong_payload = {"email": email, "password": "wrong-password"}
    assert client.post("/api/v1/account/login", json=wrong_payload).status_code == 401
    assert client.post("/api/v1/account/login", json={"email": email, "password": password}).status_code == 200
    with TestingSessionLocal() as db:
        assert db.query(LoginAttempt).count() == 0
    assert client.post("/api/v1/account/logout").status_code == 200
    assert client.post("/api/v1/account/login", json=wrong_payload).status_code == 401


def test_property_merge_requires_moderator_and_records_redirect_audit(monkeypatch):
    from app.models import PropertyMergeAudit, PropertyObject, SourceListing

    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "merge-admin-secret")
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")

    first_payload = listing_payload(source_listing_id="merge-avito-001", city="Стерлитамак", area_total_m2=45, district=None)
    second_payload = listing_payload(
        source="cian",
        source_listing_id="merge-cian-001",
        city="Стерлитамак",
        area_total_m2=49,
        district="Кировский",
    )
    first = create_listing(first_payload)
    second = create_listing(second_payload)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    canonical_id = first.json()["property"]["id"]
    duplicate_id = second.json()["property"]["id"]
    assert canonical_id != duplicate_id

    unauthorized = client.get("/api/v1/moderation/properties/merge-candidates")
    assert unauthorized.status_code == 401
    login = client.post("/api/v1/moderation/session", json={"admin_key": "merge-admin-secret"})
    assert login.status_code == 200, login.text

    candidates = client.get("/api/v1/moderation/properties/merge-candidates")
    assert candidates.status_code == 200, candidates.text
    assert candidates.json()["total"] == 1
    assert candidates.json()["items"][0]["match_type"] == "strong_address_and_unit"

    same = client.post("/api/v1/moderation/properties/merge", json={
        "canonical_property_id": canonical_id,
        "duplicate_property_id": canonical_id,
        "reviewed_by": "Модератор",
    })
    assert same.status_code == 422

    merged = client.post("/api/v1/moderation/properties/merge", json={
        "canonical_property_id": canonical_id,
        "duplicate_property_id": duplicate_id,
        "reviewed_by": "Модератор",
        "note": "Сопоставлен точный адрес и номер квартиры",
    })
    assert merged.status_code == 200, merged.text
    assert merged.json()["moved_listing_count"] == 1

    seed_account("catalog-reader-10@example.test", "Покупатель", "secure-catalog-password")
    catalogue = client.get("/web/listings", params={"city": "Стерлитамак"})
    assert catalogue.status_code == 200
    assert catalogue.json()["total"] == 1
    assert catalogue.json()["items"][0]["sources_count"] == 2

    detail = client.get(f"/api/v1/listings/{second.json()['id']}")
    assert detail.status_code == 200
    assert detail.json()["property"]["id"] == canonical_id
    assert detail.json()["property"]["area_total_m2"] == 45
    assert detail.json()["property"]["district"] == "Кировский"

    db = TestingSessionLocal()
    try:
        duplicate = db.get(PropertyObject, UUID(duplicate_id))
        assert duplicate is not None
        assert str(duplicate.merged_into_id) == canonical_id
        audit = db.query(PropertyMergeAudit).one()
        assert str(audit.canonical_property_id) == canonical_id
        assert str(audit.duplicate_property_id) == duplicate_id
        assert audit.moved_listing_count == 1
        assert audit.duplicate_snapshot["area_total_m2"] == 49
        assert audit.reviewed_by == "Модератор"
        moved = db.query(SourceListing).filter(
            SourceListing.property_object_id == UUID(canonical_id)
        ).count()
        assert moved == 2
    finally:
        db.close()

    candidates_after = client.get("/api/v1/moderation/properties/merge-candidates")
    assert candidates_after.status_code == 200
    assert candidates_after.json()["total"] == 0
    history = client.get("/api/v1/moderation/properties/merge-history")
    assert history.status_code == 200
    assert history.json()["items"][0]["duplicate_property_id"] == duplicate_id

    duplicate_reingested = create_listing(second_payload)
    assert duplicate_reingested.status_code == 200, duplicate_reingested.text
    assert duplicate_reingested.json()["property"]["id"] == canonical_id
    assert duplicate_reingested.json()["property"]["area_total_m2"] == 45
    assert client.get("/api/v1/listings").json()["total"] == 2


def test_property_merge_candidates_exclude_different_apartment_units(monkeypatch):
    monkeypatch.setenv("API_ADMIN_KEY", "merge-admin-secret")
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")
    client.cookies.delete("cobalt_moderator")

    first = create_listing(listing_payload(source_listing_id="merge-unit-001", unit_number="17"))
    second = create_listing(listing_payload(
        source="cian", source_listing_id="merge-unit-002", unit_number="18"
    ))
    assert first.status_code == 200
    assert second.status_code == 200

    login = client.post("/api/v1/moderation/session", json={"admin_key": "merge-admin-secret"})
    assert login.status_code == 200
    candidates = client.get("/api/v1/moderation/properties/merge-candidates")
    assert candidates.status_code == 200
    assert candidates.json()["total"] == 0



def test_property_duplicate_moderation_browser_screen_is_routed_and_served():
    page = client.get("/moderation/properties")
    assert page.status_code == 200
    assert "Дубли объектов" in page.text
    assert "product.js?v=0.3.39" in page.text

    bundle = client.get("/static/product.js?v=0.3.39")
    assert bundle.status_code == 200
    assert "async function propertyModeration()" in bundle.text
    assert "/api/v1/moderation/properties/merge-candidates" in bundle.text
    assert "/api/v1/moderation/properties/merge-history" in bundle.text



def test_partner_feed_registry_and_audited_idempotent_ingestion(monkeypatch):
    from app.models import PartnerFeed, PartnerFeedIngestionRun, SourceListing

    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "partner-feed-admin-secret")
    monkeypatch.setenv("API_WRITE_KEY", "test-write-key")

    assert client.get("/api/v1/moderation/feeds").status_code == 401
    login = client.post("/api/v1/moderation/session", json={
        "admin_key": "partner-feed-admin-secret",
    })
    assert login.status_code == 200

    created = client.post("/api/v1/moderation/feeds", json={
        "name": "Уфа — агентство Альфа",
        "partner_name": "Агентство Альфа",
        "source_keys": ["avito", "cian"],
        "authorization_reference": "contract-alpha-2026-12",
    })
    assert created.status_code == 200, created.text
    feed = created.json()["item"]
    feed_id = feed["id"]
    assert feed["source_keys"] == ["avito", "cian"]
    assert feed["last_status"] == "not_run"

    duplicate = client.post("/api/v1/moderation/feeds", json={
        "name": "уфа — агентство альфа",
        "partner_name": "Агентство Альфа",
        "source_keys": ["avito"],
        "authorization_reference": "contract-alpha-2026-12",
    })
    assert duplicate.status_code == 409

    unauthorized_source = listing_payload(
        source="domclick",
        source_listing_id="partner-domclick-not-approved",
    )
    avito_listing = listing_payload(
        source="avito",
        source_listing_id="partner-avito-001",
    )
    first_run = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs",
        json={"items": [avito_listing, unauthorized_source]},
    )
    assert first_run.status_code == 200, first_run.text
    first = first_run.json()["run"]
    assert first["status"] == "partial"
    assert first["total_items"] == 2
    assert first["created_count"] == 1
    assert first["updated_count"] == 0
    assert first["rejected_count"] == 1
    assert first["errors"][0]["index"] == 1

    changed_listing = dict(avito_listing, price=9_750_000)
    second_run = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs",
        json={"items": [changed_listing]},
    )
    assert second_run.status_code == 200, second_run.text
    second = second_run.json()["run"]
    assert second["status"] == "succeeded"
    assert second["created_count"] == 0
    assert second["updated_count"] == 1
    assert second["rejected_count"] == 0

    db = TestingSessionLocal()
    try:
        feed_record = db.get(PartnerFeed, UUID(feed_id))
        assert feed_record is not None
        assert feed_record.last_status == "succeeded"
        assert feed_record.last_success_at is not None
        assert db.query(PartnerFeedIngestionRun).filter(
            PartnerFeedIngestionRun.feed_id == UUID(feed_id)
        ).count() == 2
        listing = db.query(SourceListing).filter(
            SourceListing.source == "avito",
            SourceListing.source_listing_id == "partner-avito-001",
        ).one()
        assert float(listing.price) == 9_750_000
    finally:
        db.close()

    run_history = client.get(f"/api/v1/moderation/feeds/{feed_id}/runs")
    assert run_history.status_code == 200
    assert len(run_history.json()["items"]) == 2

    disabled = client.patch(
        f"/api/v1/moderation/feeds/{feed_id}",
        json={"is_active": False},
    )
    assert disabled.status_code == 200
    blocked = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs",
        json={"items": [avito_listing]},
    )
    assert blocked.status_code == 409


def test_partner_feed_rejects_duplicate_source_keys_and_short_rights_reference(monkeypatch):
    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "partner-feed-admin-secret")
    assert client.post("/api/v1/moderation/session", json={
        "admin_key": "partner-feed-admin-secret",
    }).status_code == 200

    duplicate_sources = client.post("/api/v1/moderation/feeds", json={
        "name": "Некорректный источник",
        "partner_name": "Партнёр",
        "source_keys": ["avito", "avito"],
        "authorization_reference": "contract-123456",
    })
    assert duplicate_sources.status_code == 422

    missing_rights = client.post("/api/v1/moderation/feeds", json={
        "name": "Нет основания",
        "partner_name": "Партнёр",
        "source_keys": ["avito"],
        "authorization_reference": "short",
    })
    assert missing_rights.status_code == 422



def test_partner_feed_moderation_browser_screen_is_routed_and_served():
    page = client.get("/moderation/feeds")
    assert page.status_code == 200
    assert "Партнёрские ленты" in page.text
    assert "product.js?v=0.3.39" in page.text

    bundle = client.get("/static/product.js?v=0.3.39")
    assert bundle.status_code == 200
    assert "async function partnerFeeds()" in bundle.text
    assert "/api/v1/moderation/feeds" in bundle.text
    assert "/api/v1/moderation/feeds/" in bundle.text



def test_partner_yrl_upload_uses_feed_scoped_ids_and_audits_partial_rows(monkeypatch):
    from app.models import PartnerFeedIngestionRun, SourceListing

    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "yrl-upload-admin-secret")
    assert client.post("/api/v1/moderation/session", json={
        "admin_key": "yrl-upload-admin-secret",
    }).status_code == 200

    feed_response = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL партнёр — тест",
        "partner_name": "Агентство YRL",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-yrl-2026",
    })
    assert feed_response.status_code == 200, feed_response.text
    feed_id = feed_response.json()["item"]["id"]

    xml = """<realty-feed xmlns="http://webmaster.yandex.ru/schemas/feed/realty/2010-06">
      <offer internal-id="external-001">
        <type>продажа</type><property-type>жилая</property-type><category>квартира</category>
        <creation-date>2026-12-01T10:00:00+03:00</creation-date>
        <location><country>Россия</country><locality-name>Уфа</locality-name><address>Ленина, 10</address><apartment>17</apartment></location>
        <sales-agent><category>agency</category><name>Партнёр</name><phone>+79990001122</phone></sales-agent>
        <price><value>60000</value><currency>RUR</currency><unit>кв. м</unit></price>
        <area><value>45</value><unit>кв. м</unit></area><rooms>2</rooms>
        <url>https://partner.example.test/external-001</url>
      </offer>
      <offer internal-id="">
        <type>продажа</type><category>квартира</category>
      </offer>
    </realty-feed>"""

    upload = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl",
        json={"source": "yandex_realty", "xml": xml},
    )
    assert upload.status_code == 200, upload.text
    run = upload.json()["run"]
    assert run["status"] == "partial"
    assert run["total_items"] == 2
    assert run["created_count"] == 1
    assert run["updated_count"] == 0
    assert run["rejected_count"] == 1
    assert run["errors"][0]["index"] == 1

    db = TestingSessionLocal()
    try:
        listing = db.query(SourceListing).filter(
            SourceListing.source == "yandex_realty"
        ).one()
        assert listing.source_listing_id.startswith(f"pf_{UUID(feed_id).hex[:16]}_")
        assert listing.raw_attributes["partner_internal_id"] == "external-001"
        assert listing.raw_attributes["partner_feed_id"] == feed_id
        assert float(listing.price) == 2_700_000
        assert db.query(PartnerFeedIngestionRun).filter(
            PartnerFeedIngestionRun.feed_id == UUID(feed_id)
        ).count() == 1
    finally:
        db.close()

    retry = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl",
        json={"source": "yandex_realty", "xml": xml},
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["run"]["created_count"] == 0
    assert retry.json()["run"]["updated_count"] == 1

    second_feed = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL партнёр — второй",
        "partner_name": "Второе агентство",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-yrl-2026-second",
    })
    assert second_feed.status_code == 200
    second_id = second_feed.json()["item"]["id"]
    second_upload = client.post(
        f"/api/v1/moderation/feeds/{second_id}/runs/yrl",
        json={"source": "yandex_realty", "xml": xml},
    )
    assert second_upload.status_code == 200, second_upload.text
    assert second_upload.json()["run"]["created_count"] == 1

    db = TestingSessionLocal()
    try:
        listings = db.query(SourceListing).filter(
            SourceListing.source == "yandex_realty"
        ).all()
        assert len(listings) == 2
        assert len({item.source_listing_id for item in listings}) == 2
    finally:
        db.close()


def test_partner_yrl_upload_requires_moderator_and_feed_allowlist(monkeypatch):
    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "yrl-upload-admin-secret")
    feed = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL restricted",
        "partner_name": "YRL",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-yrl-2026",
    })
    assert feed.status_code == 401

    assert client.post("/api/v1/moderation/session", json={
        "admin_key": "yrl-upload-admin-secret",
    }).status_code == 200
    feed = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL restricted",
        "partner_name": "YRL",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-yrl-2026",
    })
    assert feed.status_code == 200
    feed_id = feed.json()["item"]["id"]

    denied = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl",
        json={"source": "cian", "xml": "<realty-feed/>"},
    )
    assert denied.status_code == 409

    malformed = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl",
        json={"source": "yandex_realty", "xml": "<realty-feed><offer>"},
    )
    assert malformed.status_code == 200
    assert malformed.json()["run"]["status"] == "failed"
    assert malformed.json()["run"]["rejected_count"] == 1



def test_partner_feed_browser_has_native_yrl_file_picker():
    page = client.get("/moderation/feeds")
    assert page.status_code == 200
    assert "product.js?v=0.3.39" in page.text

    bundle = client.get("/static/product.js?v=0.3.39")
    assert bundle.status_code == 200
    assert "feed-yrl-import" in bundle.text
    assert r'type=\"file\"' in bundle.text
    assert r'accept=\".xml,text/xml,application/xml\"' in bundle.text
    assert "/runs/yrl" in bundle.text



def test_partner_yrl_preview_is_side_effect_free_and_uses_feed_allowlist(monkeypatch):
    from app.models import PartnerFeed, PartnerFeedIngestionRun, SourceListing

    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "yrl-preview-admin-secret")
    feed_response = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL preview partner",
        "partner_name": "Агентство Preview",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-preview-2026",
    })
    assert feed_response.status_code == 401

    assert client.post("/api/v1/moderation/session", json={
        "admin_key": "yrl-preview-admin-secret",
    }).status_code == 200
    feed_response = client.post("/api/v1/moderation/feeds", json={
        "name": "YRL preview partner",
        "partner_name": "Агентство Preview",
        "source_keys": ["yandex_realty"],
        "authorization_reference": "partner-contract-preview-2026",
    })
    assert feed_response.status_code == 200, feed_response.text
    feed_id = feed_response.json()["item"]["id"]

    xml = """<realty-feed xmlns="http://webmaster.yandex.ru/schemas/feed/realty/2010-06">
      <offer internal-id="preview-001">
        <type>продажа</type><property-type>жилая</property-type><category>квартира</category>
        <creation-date>2026-12-01T10:00:00+03:00</creation-date>
        <location><country>Россия</country><locality-name>Уфа</locality-name><address>Ленина, 10</address><apartment>17</apartment></location>
        <sales-agent><category>agency</category><phone>+79990001122</phone></sales-agent>
        <price><value>60000</value><currency>RUR</currency><unit>кв. м</unit></price>
        <area><value>45</value><unit>кв. м</unit></area><rooms>2</rooms>
      </offer>
      <offer internal-id="">
        <type>продажа</type><category>квартира</category>
      </offer>
    </realty-feed>"""

    denied = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl/preview",
        json={"source": "cian", "xml": xml},
    )
    assert denied.status_code == 409

    preview = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl/preview",
        json={"source": "yandex_realty", "xml": xml},
    )
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert result["valid"] is True
    assert result["total_offers"] == 2
    assert result["valid_count"] == 1
    assert result["rejected_count"] == 1
    assert result["items"][0]["city"] == "Уфа"
    assert result["items"][0]["price"] == 2_700_000

    db = TestingSessionLocal()
    try:
        feed = db.get(PartnerFeed, UUID(feed_id))
        assert feed.last_status == "not_run"
        assert db.query(SourceListing).filter(
            SourceListing.source == "yandex_realty"
        ).count() == 0
        assert db.query(PartnerFeedIngestionRun).filter(
            PartnerFeedIngestionRun.feed_id == UUID(feed_id)
        ).count() == 0
    finally:
        db.close()

    malformed_preview = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl/preview",
        json={"source": "yandex_realty", "xml": "<realty-feed><offer>"},
    )
    assert malformed_preview.status_code == 200
    assert malformed_preview.json()["valid"] is False
    assert malformed_preview.json()["valid_count"] == 0

    # Confirmation of the exact previewed file now imports the valid row.
    confirmed = client.post(
        f"/api/v1/moderation/feeds/{feed_id}/runs/yrl",
        json={"source": "yandex_realty", "xml": xml},
    )
    assert confirmed.status_code == 200, confirmed.text
    run = confirmed.json()["run"]
    assert run["status"] == "partial"
    assert run["total_items"] == 2
    assert run["created_count"] == 1
    assert run["updated_count"] == 0
    assert run["rejected_count"] == 1

    db = TestingSessionLocal()
    try:
        feed = db.get(PartnerFeed, UUID(feed_id))
        assert feed.last_status == "partial"
        assert db.query(SourceListing).filter(
            SourceListing.source == "yandex_realty"
        ).count() == 1
        assert db.query(PartnerFeedIngestionRun).filter(
            PartnerFeedIngestionRun.feed_id == UUID(feed_id)
        ).count() == 1
    finally:
        db.close()



def test_partner_feed_browser_has_non_destructive_yrl_preview_step():
    page = client.get("/moderation/feeds")
    assert page.status_code == 200
    assert "product.js?v=0.3.39" in page.text

    bundle = client.get("/static/product.js?v=0.3.39")
    assert bundle.status_code == 200
    assert "/runs/yrl/preview" in bundle.text
    assert "Предварительно проверить YRL" in bundle.text
    assert "Подтвердить импорт" in bundle.text
    assert "yrl-confirm-import" in bundle.text
    assert "Файл или площадка изменились" in bundle.text



def test_admin_key_attempts_are_rate_limited_across_header_and_moderator_login(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models import LoginAttempt

    client.cookies.delete("cobalt_moderator")
    monkeypatch.setenv("API_ADMIN_KEY", "shared-admin-rate-limit-secret")
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(web_module, "_now", lambda: now)

    for _ in range(4):
        response = client.get(
            "/api/v1/admin/sellers/review-queue",
            headers={"X-Admin-Key": "wrong"},
        )
        assert response.status_code == 401

    for _ in range(4):
        response = client.post(
            "/api/v1/moderation/session",
            json={"admin_key": "wrong"},
        )
        assert response.status_code == 401

    blocked_browser = client.post(
        "/api/v1/moderation/session",
        json={"admin_key": "shared-admin-rate-limit-secret"},
    )
    assert blocked_browser.status_code == 429
    assert int(blocked_browser.headers["Retry-After"]) > 0

    blocked_header = client.get(
        "/api/v1/admin/sellers/review-queue",
        headers={"X-Admin-Key": "shared-admin-rate-limit-secret"},
    )
    assert blocked_header.status_code == 429

    now = now + timedelta(minutes=16)
    successful_login = client.post(
        "/api/v1/moderation/session",
        json={"admin_key": "shared-admin-rate-limit-secret"},
    )
    assert successful_login.status_code == 200, successful_login.text

    db = TestingSessionLocal()
    try:
        assert db.query(LoginAttempt).count() == 0
    finally:
        db.close()


def test_write_api_key_attempts_are_rate_limited_and_success_clears_them(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models import LoginAttempt

    monkeypatch.setenv("API_WRITE_KEY", "shared-write-rate-limit-secret")
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(web_module, "_now", lambda: now)

    for _ in range(8):
        response = client.post(
            "/api/v1/listings",
            json=listing_payload(source_listing_id="bad-write-key"),
            headers={"X-API-Key": "wrong"},
        )
        assert response.status_code == 401

    blocked = client.post(
        "/api/v1/listings",
        json=listing_payload(source_listing_id="blocked-write-key"),
        headers={"X-API-Key": "shared-write-rate-limit-secret"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0

    now = now + timedelta(minutes=16)
    successful = client.post(
        "/api/v1/listings",
        json=listing_payload(source_listing_id="valid-write-after-window"),
        headers={"X-API-Key": "shared-write-rate-limit-secret"},
    )
    assert successful.status_code == 200, successful.text

    db = TestingSessionLocal()
    try:
        assert db.query(LoginAttempt).count() == 0
    finally:
        db.close()



def test_first_admin_requires_one_time_bootstrap_token(monkeypatch):
    monkeypatch.setenv("SITE_BOOTSTRAP_TOKEN", "one-time-test-code")
    assert client.get("/admin/register").status_code == 404
    assert client.post("/api/v1/admin/bootstrap", json={
        "email": "owner@example.test", "display_name": "Владелец",
        "password": "secure-owner-password",
    }).status_code == 404
    rejected_admin_signup = client.post("/api/v1/account/register", json={
        "email": "owner@example.test", "display_name": "Владелец",
        "password": "secure-owner-password", "bootstrap_token": "one-time-test-code",
    })
    assert rejected_admin_signup.status_code == 422
    assert client.get("/api/v1/account/me").status_code == 401



def test_public_registration_and_admin_user_management_are_separate():
    seed_account("owner-two@example.test", "Владелец", "secure-owner-password", is_admin=True)
    registered = client.post("/api/v1/account/register", json={
        "email": "stranger@example.test", "display_name": "Посторонний",
        "password": "secure-stranger-password",
    })
    assert registered.status_code == 200, registered.text
    assert registered.json()["user"]["is_admin"] is False
    registered_id = registered.json()["user"]["id"]
    assert client.post("/api/v1/account/logout").status_code == 200
    assert client.post("/api/v1/admin/login", json={
        "email": "owner-two@example.test", "password": "secure-owner-password",
    }).status_code == 200
    # The project intentionally caps active accounts at two, so the admin
    # deactivates the public signup before creating the replacement user.
    deactivated = client.patch("/api/v1/admin/users/" + registered_id, json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text
    created = client.post("/api/v1/admin/users", json={
        "email": "second-user@example.test", "display_name": "Второй пользователь",
        "password": "secure-second-password",
    })
    assert created.status_code == 200, created.text
    second_id = created.json()["item"]["id"]
    assert client.post("/api/v1/account/logout").status_code == 200
    assert client.post("/api/v1/account/login", json={
        "email": "second-user@example.test", "password": "secure-second-password",
    }).status_code == 200
    assert client.get("/api/v1/account/me").json()["is_admin"] is False
    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.post("/api/v1/account/logout").status_code == 200
    assert client.post("/api/v1/admin/login", json={
        "email": "owner-two@example.test", "password": "secure-owner-password",
    }).status_code == 200
    assert client.patch(f"/api/v1/admin/users/{second_id}", json={"is_active": False}).status_code == 200
    assert client.post("/api/v1/account/logout").status_code == 200
    assert client.post("/api/v1/account/login", json={
        "email": "second-user@example.test", "password": "secure-second-password",
    }).status_code == 401


def test_admin_metrapi_key_is_encrypted_and_not_returned(monkeypatch):
    from cryptography.fernet import Fernet
    from app.integration_models import IntegrationSettings
    from app.secret_store import decrypt_secret

    monkeypatch.setenv("APP_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    seed_account("secret-owner@example.test", "Администратор", "secure-admin-password", is_admin=True)

    raw_key = "metrapi_test_private_key"
    saved = client.put(
        "/api/v1/admin/integrations/metrapi",
        json={"api_key": raw_key},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["secret_returned"] is False
    assert raw_key not in saved.text

    db = TestingSessionLocal()
    try:
        config = db.get(IntegrationSettings, 1)
        assert config is not None
        assert config.metrapi_key_enc != raw_key
        assert decrypt_secret(config.metrapi_key_enc) == raw_key
    finally:
        db.close()


def test_admin_telegram_bot_and_socks5_are_encrypted(monkeypatch):
    from cryptography.fernet import Fernet
    from app.integration_models import IntegrationSettings
    from app.secret_store import decrypt_secret

    monkeypatch.setenv("APP_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    seed_account("telegram-owner@example.test", "Администратор", "secure-admin-password", is_admin=True)

    bot_token = "123456789:telegram-test-token"
    proxy_password = "private-proxy-password"
    saved = client.put(
        "/api/v1/admin/integrations/telegram",
        json={
            "bot_token": bot_token,
            "proxy_host": "proxy.example.test",
            "proxy_port": 1080,
            "proxy_username": "proxy-user",
            "proxy_password": proxy_password,
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["credentials_returned"] is False
    assert bot_token not in saved.text
    assert proxy_password not in saved.text

    db = TestingSessionLocal()
    try:
        config = db.get(IntegrationSettings, 1)
        assert decrypt_secret(config.telegram_bot_token_enc) == bot_token
        proxy = decrypt_secret(config.telegram_proxy_enc)
        assert proxy == "socks5h://proxy-user:private-proxy-password@proxy.example.test:1080"
    finally:
        db.close()


def test_saved_search_ignores_legacy_zone_code_and_uses_locality():
    from app.metrapi_client import search_filters

    seed_account("city-code@example.test", "Пользователь", "secure-city-code-password")
    created = client.post("/api/v1/account/saved-searches", json={
        "name": "Стерлитамак — квартиры",
        "filters": {
            "city": "Стерлитамак",
            "region": "Республика Башкортостан",
            "city_code": "bashkortostan",
            "property_type": "apartment",
            "deal_type": "sale",
        },
    })
    assert created.status_code == 200, created.text
    filters = created.json()["item"]["filters"]
    assert "city_code" not in filters
    translated = search_filters(filters)
    assert translated["locality"] == "Стерлитамак"
    assert "city" not in translated
    assert "region" not in translated



def test_admin_dashboard_reports_real_database_metrics_and_luxury_shell(monkeypatch):
    seed_account(
        "dashboard-admin@example.test",
        "Главный администратор",
        "secure-dashboard-password",
        is_admin=True,
    )
    created = create_listing(listing_payload(
        source_listing_id="dashboard-metric-001",
        source="avito",
        city="Уфа",
        property_type="apartment",
        area_total_m2=42,
        price=7500000,
    ))
    assert created.status_code == 200, created.text

    page = client.get("/admin")
    assert page.status_code == 200
    assert "COBALT" in page.text
    assert "CONTROL ROOM" in page.text
    assert "logout-action" in page.text
    assert 'href="#storage"' in page.text
    assert "/static/admin.js?v=5" in page.text
    admin_script = client.get("/static/admin.js?v=5")
    assert admin_script.status_code == 200
    assert "Использование хранилища" in admin_script.text
    assert "Только ссылка" in admin_script.text

    status = client.get("/api/v1/admin/integrations/status")
    assert status.status_code == 200, status.text
    overview = status.json()["overview"]
    assert overview["total_listings"] == 1
    assert overview["new_listings_today"] == 1
    assert overview["total_properties"] == 1
    assert overview["total_users"] == 1
    assert overview["active_users"] == 1
    assert overview["property_types"][0]["type"] == "apartment"
    assert overview["source_breakdown"][0] == {"source": "avito", "count": 1}
    storage = status.json()["storage"]
    assert storage["database"]["engine"] == "sqlite"
    assert storage["photo_links"]["count"] == 1
    assert storage["photo_links"]["stored_as"] == "URL only"
    assert storage["image_cache"]["max_bytes"] == 512 * 1024 * 1024
    assert storage["image_cache"]["ttl_seconds"] == 7 * 24 * 60 * 60
    assert storage["disk"]["total_bytes"] >= storage["disk"]["free_bytes"]
    assert overview["recent_listings"][0]["source"] == "avito"




def test_product_theme_matches_cobalt_blue_violet_glass_design():
    from pathlib import Path

    styles = (Path(__file__).resolve().parents[1] / "app" / "static" / "luxury.css").read_text(
        encoding="utf-8"
    )
    assert "--paper:#060a14" in styles
    assert "rgba(255,255,255,.055)" in styles
    assert "linear-gradient(135deg,#4f8cff,#7a4dff)" in styles
    assert ".hero-luxury .wrap{display:grid" in styles
    assert "backdrop-filter:blur(26px)" in styles
    assert "background:#1b1e1a" not in styles
    assert "linear-gradient(118deg,#171b18" not in styles



def test_catalogue_bootstrap_queues_all_three_city_imports_idempotently():
    from deploy.queue_catalog_cities import queue_catalogue_cities
    from app.catalog_config import CATALOG_CITIES

    with TestingSessionLocal() as db:
        first = queue_catalogue_cities(db)
        assert first["cities"] == list(CATALOG_CITIES)
        assert first["created_history_scopes"] == 3
        assert first["pending_history_scopes"] == 3
        assert first["total_history_scopes"] == 3
        assert first["created_feed_scopes"] == 3
        assert first["total_feed_scopes"] == 3

        second = queue_catalogue_cities(db)
        assert second["created_history_scopes"] == 0
        assert second["created_feed_scopes"] == 0
        assert second["pending_history_scopes"] == 3
        assert db.query(MetrapiCatalogSeed).count() == 3
        assert db.query(MetrapiFeedScope).count() == 3

        scopes = {row.filters["locality"]: row for row in db.query(MetrapiCatalogSeed).all()}
        assert set(scopes) == {"Салават", "Ишимбай", "Стерлитамак"}
        for row in scopes.values():
            assert row.filters["realty_type"] == ["flat", "house", "land", "commercial"]


def test_catalogue_history_worker_prioritizes_city_without_imported_objects(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app import worker as worker_module

    now = datetime.now(timezone.utc)
    with TestingSessionLocal() as db:
        # The populated cities have older cursors. The empty city must still
        # receive the next request so its first page is not starved.
        db.add(models.PropertyObject(
            property_type="apartment",
            country_code="RU",
            region="Башкортостан",
            city="Салават",
            canonical_key="test-salavat-existing-object",
        ))
        db.add(models.PropertyObject(
            property_type="apartment",
            country_code="RU",
            region="Башкортостан",
            city="Стерлитамак",
            canonical_key="test-sterlitamak-existing-object",
        ))
        db.add(MetrapiCatalogSeed(
            scope_hash="a" * 64,
            filters={"locality": "Салават", "realty_type": ["flat", "house", "land", "commercial"]},
            items_cursor="salavat-page-2",
            last_sync_at=now - timedelta(hours=2),
            seeded=False,
        ))
        db.add(MetrapiCatalogSeed(
            scope_hash="b" * 64,
            filters={"locality": "Ишимбай", "realty_type": ["flat", "house", "land", "commercial"]},
            last_sync_at=now,
            seeded=False,
        ))
        db.add(MetrapiCatalogSeed(
            scope_hash="c" * 64,
            filters={"locality": "Стерлитамак", "realty_type": ["flat", "house", "land", "commercial"]},
            items_cursor="sterlitamak-page-2",
            last_sync_at=now - timedelta(hours=1),
            seeded=False,
        ))
        db.commit()

        calls = []

        def fake_api_get(session, api_client, path, params):
            calls.append(dict(params))
            return {"items": [], "next_cursor": None}

        monkeypatch.setattr(worker_module, "_api_get", fake_api_get)
        assert worker_module._seed_one_catalog_scope(db, object()) is True

    assert calls[0]["locality"] == "Ишимбай"
    assert "cursor" not in calls[0]
