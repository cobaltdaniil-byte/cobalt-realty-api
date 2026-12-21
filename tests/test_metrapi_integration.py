from __future__ import annotations

from cryptography.fernet import Fernet

from app.classification import classify_seller
from app.metrapi_client import (
    item_matches_filters,
    item_to_listing_payload,
    search_filters,
    union_search_filters,
)
from app.secret_store import decrypt_secret, encrypt_secret
from app.schemas import SellerClassificationRequest
from app.telegram_client import build_socks5_url


def sample_metrapi_item(**overrides):
    item = {
        "source": "avito",
        "source_id": "avito-9001",
        "url": "https://www.avito.ru/sterlitamak/kvartira_9001",
        "title": "2-комнатная квартира",
        "description": "Светлая квартира",
        "price": 5_500_000,
        "price_prev": 5_700_000,
        "realty_type": "flat",
        "deal_type": "sale",
        "region": "Республика Башкортостан",
        "city": "bashkortostan",
        "locality": "Стерлитамак",
        "district": "Центр",
        "address": "ул. Артёма, 133",
        "lat": 53.624,
        "lon": 55.950,
        "area_total": 54.2,
        "area_living": 32.1,
        "area_kitchen": 9.0,
        "rooms": 2,
        "floor": 4,
        "floors_total": 9,
        "build_year": 2012,
        "photos": ["https://images.example.test/1.jpg"],
        "seller_type": "private",
        "seller_name": "Продавец",
        "group_id": "metrapi-group-777",
        "group_spread_m": 12,
        "phone": "+79990000000",
        "phones": ["+79990000000"],
        "price_history": [{"old": 5_700_000, "new": 5_500_000, "at": "2026-12-20T10:00:00Z"}],
    }
    item.update(overrides)
    return item


def test_metrapi_429_honors_retry_after_response_header(monkeypatch):
    import pytest
    from app.metrapi_client import MetrapiClient, MetrapiError

    class RateLimitedResponse:
        status_code = 429
        headers = {"Retry-After": "137"}
        text = "Too many requests"

        def json(self):
            raise ValueError("not a JSON response")

    class FakeHttpClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return RateLimitedResponse()

    monkeypatch.setattr("app.metrapi_client.httpx.Client", FakeHttpClient)
    with pytest.raises(MetrapiError) as error:
        MetrapiClient("test-api-key").get("/v1/items", {"locality": "Салават"})

    assert error.value.status_code == 429
    assert error.value.retry_after == 137


def test_metrapi_filter_mapping_searches_locality_across_all_zones():
    filters = search_filters({
        "city": "Стерлитамак",
        "region": "Республика Башкортостан",
        "city_code": "bashkortostan",  # legacy saved value must be ignored
        "property_type": "apartment",
        "deal_type": "sale",
        "min_price": 2_000_000,
        "max_price": 6_000_000,
        "min_area": 40,
        "max_area": 70,
        "rooms": 2,
        "district": "Центр",
    })
    assert filters == {
        "locality": "Стерлитамак",
        "realty_type": "flat",
        "deal_type": "sale",
        "price_min": 2_000_000,
        "price_max": 6_000_000,
        "area_min": 40,
        "area_max": 70,
        "rooms": 2,
        "district": "Центр",
    }
    # With no selected locality, the default search is not constrained by a zone.
    assert search_filters({}) == {
        "realty_type": ["flat", "house", "land", "commercial"]
    }


def test_metrapi_union_scope_combines_cities_and_categories_without_price_limits():
    scope = union_search_filters([
        {"city_code": "ufa-zone", "city": "Уфа", "property_type": "apartment", "deal_type": "sale", "max_price": 5_000_000},
        {"city_code": "sterlitamak-zone", "city": "Стерлитамак", "property_type": "house", "deal_type": "sale"},
    ])
    assert "city" not in scope
    assert scope["locality"] == ["Стерлитамак", "Уфа"]
    assert scope["realty_type"] == ["flat", "house"]
    assert scope["deal_type"] == ["sale"]
    assert "price_max" not in scope


def test_metrapi_saved_search_matching_applies_all_per_user_filters():
    item = sample_metrapi_item()
    filters = {
        "city": "Стерлитамак",
        "region": "Башкортостан",
        "property_type": "apartment",
        "deal_type": "sale",
        "min_price": 5_000_000,
        "max_price": 6_000_000,
        "min_area": 50,
        "max_area": 60,
        "rooms": 2,
        "district": "Центр",
    }
    assert item_matches_filters(item, filters)
    assert not item_matches_filters(item, {**filters, "max_price": 5_000_000})
    assert not item_matches_filters(item, {**filters, "rooms": 3})


def test_metrapi_item_maps_to_existing_cobalt_ingestion_schema_without_personal_phones():
    payload = item_to_listing_payload(sample_metrapi_item())
    assert payload is not None
    assert payload["source"] == "avito"
    assert payload["source_listing_id"] == "avito-9001"
    assert payload["property_type"] == "apartment"
    assert payload["city"] == "Стерлитамак"
    assert payload["price"] == 5_500_000
    assert payload["attributes"]["metrapi_group_id"] == "metrapi-group-777"
    assert "phone" not in payload["attributes"]
    assert "phones" not in payload["attributes"]
    assert payload["seller"]["source_seller_label"] == "private_owner"


def test_metrapi_maps_houses_land_and_commercial_but_rejects_land_rent():
    for realty_type, expected in (("house", "house"), ("land", "land"), ("commercial", "commercial")):
        payload = item_to_listing_payload(sample_metrapi_item(
            source_id=f"listing-{realty_type}", realty_type=realty_type
        ))
        assert payload is not None
        assert payload["property_type"] == expected
    assert item_to_listing_payload(sample_metrapi_item(realty_type="land", deal_type="rent")) is None


def test_metrapi_seller_type_is_taken_from_source_and_normalized():
    cases = (
        ("private", "private_owner"),
        ("private_owner", "private_owner"),
        ("частное лицо", "private_owner"),
        ("realtor", "agent"),
        ("риэлтор", "agent"),
        ("agency", "agency"),
        ("realty", "agent"),
        ("real estate agency", "agency"),
        ("developer", "developer"),
    )
    for source_value, expected in cases:
        payload = item_to_listing_payload(sample_metrapi_item(seller_type=source_value))
        assert payload is not None
        assert payload["seller_type"] == expected
        assert payload["seller"]["source_seller_label"] == expected
        classified = classify_seller(SellerClassificationRequest(
            source="avito",
            source_seller_label=payload["seller"]["source_seller_label"],
        ))
        assert classified.seller_type.value == expected



def test_metrapi_seller_and_build_status_source_fields_are_preserved_for_display():
    item = sample_metrapi_item(seller_type="private", build_status="secondary")
    payload = item_to_listing_payload(item)
    assert payload is not None
    assert payload["seller_type"] == "private_owner"
    assert payload["attributes"]["seller_type"] == "private"
    assert payload["attributes"]["build_status"] == "secondary"

def test_metrapi_reads_named_seller_type_field_when_code_is_missing():
    payload = item_to_listing_payload(sample_metrapi_item(
        seller_type=None, seller_type_name="Частный собственник"
    ))
    assert payload is not None
    assert payload["seller_type"] == "private_owner"
    assert payload["seller"]["source_seller_label"] == "private_owner"


def test_secret_store_encrypts_credentials_and_requires_persistent_key(monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("APP_ENCRYPTION_KEY", key)
    secret = "metrapi_test_private_key"
    encrypted = encrypt_secret(secret)
    assert encrypted != secret
    assert decrypt_secret(encrypted) == secret
    monkeypatch.delenv("APP_ENCRYPTION_KEY")
    import pytest
    from app.secret_store import SecretStoreError
    with pytest.raises(SecretStoreError):
        decrypt_secret(encrypted)


def test_socks5_url_supports_dns_and_url_encoded_credentials():
    proxy = build_socks5_url("proxy.example.test", 1080, "user+name", "p@ss word")
    assert proxy == "socks5h://user%2Bname:p%40ss%20word@proxy.example.test:1080"
    assert build_socks5_url(None, None) is None


def test_socks5_url_rejects_partial_or_invalid_configuration():
    import pytest
    with pytest.raises(ValueError):
        build_socks5_url("proxy.example.test", None)
    with pytest.raises(ValueError):
        build_socks5_url("proxy.example.test", 70000)


def test_empty_property_type_includes_commercial_and_all_supported_categories():
    filters = search_filters({"city": "Стерлитамак"})
    assert filters["realty_type"] == ["flat", "house", "land", "commercial"]
    for realty_type in ("flat", "house", "land", "commercial"):
        assert item_matches_filters(
            sample_metrapi_item(realty_type=realty_type),
            {"city": "Стерлитамак"},
        )


def test_metrapi_total_price_filters_do_not_match_square_meter_or_yearly_rates():
    filters = {"property_type": "commercial", "max_price": 5_000_000}
    assert item_matches_filters(sample_metrapi_item(
        realty_type="commercial", price=4_000_000, price_unit=None, price_period=None
    ), filters)
    assert not item_matches_filters(sample_metrapi_item(
        realty_type="commercial", price=4_000_000, price_unit="за м²", price_period="в год"
    ), filters)


def test_metrapi_extended_filters_match_floors_land_area_publication_and_seller():
    item = sample_metrapi_item(
        realty_type="house",
        floors_total=2,
        land_area=8.5,
        land_status="ИЖС",
        seller_type="private",
        published_at="2026-12-19",
    )
    filters = {
        "property_type": "house",
        "floor_min": 1,
        "floor_max": 4,
        "floors_min": 1,
        "floors_max": 2,
        "land_area_min": 7,
        "land_area_max": 10,
        "land_status": "ИЖС",
        "seller_type": "private",
        "with_photo": True,
        "published_days": 30,
    }
    assert item_matches_filters(item, filters)
    assert not item_matches_filters(item, {**filters, "land_area_min": 9})


def test_geographic_feed_scope_searches_locality_without_a_zone_code():
    from app.worker import _search_feed_scope

    scope = _search_feed_scope({
        "city_code": "bashkortostan",  # old saved value is ignored
        "city": "Стерлитамак",
        "region": "Республика Башкортостан",
    })
    assert "city" not in scope
    assert scope["locality"] == "Стерлитамак"
    assert "region" not in scope
    assert scope["realty_type"] == ["flat", "house", "land", "commercial"]


def test_source_city_metadata_and_event_times_survive_metrapi_normalization():
    item = sample_metrapi_item(
        city="bashkortostan",
        locality="Стерлитамак",
        first_seen="2026-12-19T10:00:00Z",
        event_at="2026-12-20T12:30:00Z",
        last_seen="2026-12-20T12:15:00Z",
    )
    payload = item_to_listing_payload(item)
    assert payload is not None
    assert payload["attributes"]["city"] == "bashkortostan"
    assert payload["attributes"]["event_at"] == "2026-12-20T12:30:00Z"
    assert payload["attributes"]["first_seen"] == "2026-12-19T10:00:00Z"
    assert payload["attributes"]["last_seen"] == "2026-12-20T12:15:00Z"


def test_invalid_numeric_metrapi_fields_do_not_crash_saved_search_matching():
    item = sample_metrapi_item(area_total="not-a-number", floor="unknown")
    assert not item_matches_filters(item, {"min_area": 40})
    assert not item_matches_filters(item, {"floor_min": 2})


def test_telegram_notification_keeps_commercial_price_unit_and_period():
    from app.worker import _format_notification

    message = _format_notification(sample_metrapi_item(
        realty_type="commercial",
        price=1200,
        price_unit="за м²",
        price_period="в год",
    ), "new")
    assert "1 200 ₽" in message
    assert "за м²" in message
    assert "в год" in message
