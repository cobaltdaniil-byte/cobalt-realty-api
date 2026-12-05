import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.classification import classify_seller
from app.main import app
from app.schemas import (
    ListingValidateRequest,
    SellerActivity,
    SellerClassificationRequest,
    SellerType,
)

client = TestClient(app)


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
