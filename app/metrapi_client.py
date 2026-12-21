"""Small, server-side Metrapi REST client. Never exposes the API key to browsers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
import time
import re
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

BASE_URL = "https://api.metrapi.ru"


class MetrapiError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def reserve_request_slot(db: Session, interval_seconds: float = 2.2) -> None:
    """Reserve the one shared read slot for this API key across web and worker processes."""
    from app.integration_models import RealtyWorkerState

    if db.in_transaction():
        db.commit()
    with db.begin():
        state = db.query(RealtyWorkerState).filter(
            RealtyWorkerState.id == 1
        ).with_for_update().one_or_none()
        if state is None:
            state = RealtyWorkerState(id=1, next_channel="feed")
            db.add(state)
            db.flush()
        now = datetime.now(timezone.utc)
        slot = now
        if state.last_metrapi_request_at is not None:
            previous = state.last_metrapi_request_at
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
            earliest = previous + timedelta(seconds=interval_seconds)
            if earliest > slot:
                slot = earliest
        state.last_metrapi_request_at = slot
    delay = (slot - datetime.now(timezone.utc)).total_seconds()
    if delay > 0:
        time.sleep(delay)


class MetrapiClient:
    def __init__(self, api_key: str, timeout: float = 25.0):
        self.api_key = api_key.strip()
        if not self.api_key:
            raise MetrapiError("Metrapi API key is not configured.")
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        safe_path = "/" + path.lstrip("/")
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False) as client:
                response = client.get(
                    BASE_URL + safe_path,
                    params=params or {},
                    headers={"X-Api-Key": self.api_key, "Accept": "application/json"},
                )
        except httpx.TimeoutException as exc:
            raise MetrapiError("Metrapi не ответил вовремя.", retry_after=15) from exc
        except httpx.HTTPError as exc:
            raise MetrapiError("Временная ошибка соединения с Metrapi.", retry_after=15) from exc
        if response.status_code == 429:
            retry_after = None
            reason = None
            try:
                detail = response.json().get("detail", {})
                if isinstance(detail, dict):
                    reason = detail.get("reason")
                    if detail.get("retry_after") is not None:
                        retry_after = int(detail["retry_after"])
            except (TypeError, ValueError, AttributeError):
                pass
            # Metrapi may publish the cooldown only in the HTTP header.
            # Honor both the numeric-seconds and HTTP-date forms of Retry-After.
            if retry_after is None:
                header_value = response.headers.get("Retry-After")
                if header_value:
                    try:
                        retry_after = max(1, int(header_value.strip()))
                    except (TypeError, ValueError):
                        try:
                            retry_at = parsedate_to_datetime(header_value)
                            if retry_at.tzinfo is None:
                                retry_at = retry_at.replace(tzinfo=timezone.utc)
                            retry_after = max(
                                1, int((retry_at - datetime.now(timezone.utc)).total_seconds())
                            )
                        except (TypeError, ValueError, OverflowError):
                            retry_after = None
            body_text = response.text.casefold()
            daily_quota = (
                reason in {"daily_limit_exceeded", "daily_quota_exceeded", "quota_exceeded"}
                or "daily limit" in body_text
                or "daily quota" in body_text
                or "quota exceeded" in body_text
            )
            if daily_quota:
                moscow_now = datetime.now(ZoneInfo("Europe/Moscow"))
                reset = moscow_now.replace(hour=3, minute=0, second=0, microsecond=0)
                if reset <= moscow_now:
                    reset += timedelta(days=1)
                retry_after = max(60, int((reset - moscow_now).total_seconds()))
            elif retry_after is None:
                # Unknown 429 responses get a conservative cooldown; never tight-loop.
                retry_after = 60
            raise MetrapiError(
                "Дневная квота Metrapi исчерпана." if daily_quota else "Metrapi ограничил частоту запросов.",
                status_code=429,
                retry_after=retry_after,
            )
        if response.status_code in (401, 403):
            raise MetrapiError(
                "Metrapi не принял API-ключ или доступ не входит в тариф.",
                status_code=response.status_code,
                retry_after=300,
            )
        if response.status_code == 410:
            raise MetrapiError("Курсор Metrapi устарел. Требуется повторная начальная загрузка.", status_code=410)
        if response.status_code >= 400:
            detail = "ошибка API"
            try:
                body = response.json()
                detail = str(body.get("detail", body.get("message", detail)))[:300]
            except ValueError:
                detail = response.text[:300]
            retry_after = 60 if response.status_code >= 500 else 30
            raise MetrapiError(
                f"Metrapi HTTP {response.status_code}: {detail}",
                status_code=response.status_code,
                retry_after=retry_after,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise MetrapiError("Metrapi вернул некорректный JSON.") from exc
        if not isinstance(payload, dict):
            raise MetrapiError("Metrapi вернул неожиданный формат ответа.")
        return payload

    def test_key(self) -> dict[str, Any]:
        payload = self.get("/v1/items", {"limit": 1})
        items = payload.get("items")
        if not isinstance(items, list):
            raise MetrapiError("Ключ принят, но ответ /v1/items имеет неожиданный формат.")
        return {"ok": True, "sample_count": len(items), "reported_count": payload.get("count")}


def facets_directory(
    locality: str | None = None,
    deal_type: str | None = None,
    timeout: float = 15.0,
) -> dict[str, list[dict[str, Any]]]:
    """Return optional filter suggestions for a locality without restricting Metrapi zones."""
    params: dict[str, Any] = {}
    if locality:
        params["locality"] = locality
    if deal_type in {"sale", "rent"}:
        params["deal_type"] = deal_type
    with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        response = client.get(BASE_URL + "/v1/facets", params=params, headers={"Accept": "application/json"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise MetrapiError("Metrapi вернул неожиданный формат справочника фильтров.")

    def normalize(name: str) -> list[dict[str, Any]]:
        values = payload.get(name) or []
        result: list[dict[str, Any]] = []
        for row in values:
            if isinstance(row, str):
                value, count = row, None
            elif isinstance(row, dict):
                value = row.get("value") or row.get("name") or row.get("title") or row.get("code")
                count = row.get("count")
            else:
                continue
            if value:
                result.append({"value": str(value), "count": count})
        return result

    return {
        "districts": normalize("districts"),
        "metros": normalize("metros"),
        "microdistricts": normalize("microdistricts"),
        "land_statuses": normalize("land_statuses"),
        "mcd": normalize("mcd"),
    }


def search_filters(filters: dict[str, Any]) -> dict[str, Any]:
    """Translate Cobalt saved-search filters to Metrapi's parameter names."""
    result: dict[str, Any] = {}
    # Search by the user's locality across every Metrapi collection zone.
    # A specific city is already a sufficiently precise geographic selector;
    # do not send a second, brittle region label that can differ by prefix.
    city_name = filters.get("city") or filters.get("locality")
    if city_name:
        result["locality"] = str(city_name).strip()
    elif filters.get("region"):
        result["region"] = str(filters["region"]).strip()
    type_map = {"apartment": "flat", "house": "house", "land": "land", "commercial": "commercial"}
    property_type = filters.get("property_type")
    if property_type in type_map:
        result["realty_type"] = type_map[property_type]
    elif not property_type:
        # Metrapi omits commercial properties from its implicit default category set.
        result["realty_type"] = ["flat", "house", "land", "commercial"]
    if filters.get("deal_type") in {"sale", "rent"}:
        result["deal_type"] = filters["deal_type"]
    for source, target in (
        ("min_price", "price_min"), ("max_price", "price_max"),
        ("min_area", "area_min"), ("max_area", "area_max"),
        ("rooms", "rooms"), ("district", "district"),
        ("metro", "metro"), ("microdistrict", "microdistrict"),
        ("published_days", "published_days"), ("source", "source"),
        ("floor_min", "floor_min"), ("floor_max", "floor_max"),
        ("floors_min", "floors_min"), ("floors_max", "floors_max"),
        ("build_year_min", "build_year_min"), ("build_year_max", "build_year_max"),
        ("land_area_min", "land_area_min"), ("land_area_max", "land_area_max"),
        ("land_status", "land_status"), ("commercial_type", "commercial_type"),
        ("rent_period", "rent_period"), ("seller_type", "seller_type"),
    ):
        value = filters.get(source)
        if value not in (None, ""):
            result[target] = value
    if filters.get("with_photo") in (True, "true", "1", 1):
        result["with_photo"] = 1
    # Keep a bounded first page for trial keys; cursor pagination is handled by the worker.
    return result


def union_search_filters(searches: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the smallest supported shared feed scope for all currently saved searches."""
    result: dict[str, Any] = {}
    for key in ("city", "locality", "region", "realty_type", "deal_type", "source"):
        values: set[str] = set()
        for filters in searches:
            translated = search_filters(filters)
            value = translated.get(key)
            if value:
                values.update(str(x) for x in value) if isinstance(value, list) else values.add(str(value))
        if values:
            result[key] = sorted(values)
    # A national unfiltered feed is intentionally disabled: every saved search must have a city or region.
    return result


def parse_iso_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _geo_key(value: Any) -> str:
    """Normalize common Russian locality/region prefixes before exact matching."""
    ignored = {"республика", "респ", "город", "г"}
    tokens = re.findall(r"[a-zа-яё0-9]+", str(value or "").casefold().replace("ё", "е"))
    return " ".join(token for token in tokens if token not in ignored)


def _same_geo_name(actual: Any, expected: Any) -> bool:
    actual_key = _geo_key(actual)
    expected_key = _geo_key(expected)
    return bool(actual_key and expected_key and actual_key == expected_key)


def item_matches_filters(item: dict[str, Any], filters: dict[str, Any]) -> bool:
    translated = search_filters(filters)
    locality = filters.get("city") or filters.get("locality")
    if locality and not _same_geo_name(item.get("locality") or item.get("city_name"), locality):
        return False
    region = filters.get("region")
    if region and not _same_geo_name(item.get("region"), region):
        return False
    if translated.get("realty_type"):
        wanted_types = translated["realty_type"]
        if not isinstance(wanted_types, list):
            wanted_types = [wanted_types]
        if item.get("realty_type") not in wanted_types:
            return False
    if translated.get("deal_type") and item.get("deal_type") != translated["deal_type"]:
        return False
    # Metrapi itself excludes unit/year-based offers from total-price bounds.
    if ("price_min" in translated or "price_max" in translated) and (
        item.get("price_unit") or item.get("price_period") == "в год"
    ):
        return False
    if translated.get("land_status") and str(item.get("land_status") or "").casefold() != str(translated["land_status"]).casefold():
        return False
    if translated.get("commercial_type"):
        item_types = item.get("commercial_types") or []
        if isinstance(item_types, str):
            item_types = [item_types]
        wanted_types = translated["commercial_type"]
        if isinstance(wanted_types, str):
            wanted_types = [wanted_types]
        if not set(map(str.casefold, map(str, item_types))).intersection(set(map(str.casefold, map(str, wanted_types)))):
            return False
    if translated.get("rent_period") and str(item.get("rent_period") or "").casefold() != str(translated["rent_period"]).casefold():
        return False
    checks = (
        ("price", "price_min", lambda v, b: float(v) >= float(b)),
        ("price", "price_max", lambda v, b: float(v) <= float(b)),
        ("area_total", "area_min", lambda v, b: float(v) >= float(b)),
        ("area_total", "area_max", lambda v, b: float(v) <= float(b)),
        ("rooms", "rooms", lambda v, b: int(v) == int(b)),
        ("floor", "floor_min", lambda v, b: int(v) >= int(b)),
        ("floor", "floor_max", lambda v, b: int(v) <= int(b)),
        ("floors_total", "floors_min", lambda v, b: int(v) >= int(b)),
        ("floors_total", "floors_max", lambda v, b: int(v) <= int(b)),
        ("build_year", "build_year_min", lambda v, b: int(v) >= int(b)),
        ("build_year", "build_year_max", lambda v, b: int(v) <= int(b)),
        ("land_area", "land_area_min", lambda v, b: float(v) >= float(b)),
        ("land_area", "land_area_max", lambda v, b: float(v) <= float(b)),
    )
    for field, bound, compare in checks:
        if bound in translated:
            value = item.get(field)
            if value is None:
                return False
            try:
                if not compare(value, translated[bound]):
                    return False
            except (TypeError, ValueError, OverflowError):
                return False
    if translated.get("district") and str(item.get("district") or "").casefold() != str(translated["district"]).casefold():
        return False
    if translated.get("metro") and str(item.get("metro") or "").casefold() != str(translated["metro"]).casefold():
        return False
    if translated.get("microdistrict") and str(item.get("microdistrict") or "").casefold() != str(translated["microdistrict"]).casefold():
        return False
    if translated.get("source") and item.get("source") not in ([translated["source"]] if not isinstance(translated["source"], list) else translated["source"]):
        return False
    if translated.get("seller_type") and item.get("seller_type") != translated["seller_type"]:
        return False
    if translated.get("with_photo") and not (item.get("photos") or []):
        return False
    if translated.get("published_days"):
        observed = parse_iso_datetime(item.get("published_at") or item.get("first_seen"))
        if observed is None or observed < datetime.now(timezone.utc) - timedelta(days=int(translated["published_days"])):
            return False
    return True


def _metrapi_seller_type(item: dict[str, Any]) -> tuple[str, str | None]:
    """Normalize Metrapi's source-provided seller role and retain its original label."""
    raw_values: list[str] = []
    for key in ("seller_type", "seller_type_name", "seller_type_title", "seller_category", "seller_role"):
        value = item.get(key)
        if isinstance(value, dict):
            value = value.get("name") or value.get("title") or value.get("value") or value.get("code")
        if value is not None and str(value).strip():
            raw_values.append(str(value).strip())

    aliases = {
        "private_owner": "private_owner", "private owner": "private_owner",
        "private": "private_owner", "owner": "private_owner", "individual": "private_owner",
        "person": "private_owner", "private person": "private_owner",
        "собственник": "private_owner", "частник": "private_owner",
        "частное лицо": "private_owner", "частный продавец": "private_owner",
        "частный собственник": "private_owner",
        "владелец": "private_owner", "от собственника": "private_owner",
        "agent": "agent", "realtor": "agent", "realt": "agent", "realty": "agent",
        "real estate agent": "agent", "estate agent": "agent",
        "rielt": "agent", "риелт": "agent", "риэлт": "agent",
        "rieltor": "agent", "риелтор": "agent", "риэлтор": "agent",
        "агент": "agent", "маклер": "agent",
        "agency": "agency", "realty agency": "agency", "real estate agency": "agency",
        "realty company": "agency", "real estate company": "agency",
        "риэлти": "agency", "агентство": "agency", "агентство недвижимости": "agency",
        "developer": "developer", "builder": "developer",
        "застройщик": "developer", "девелопер": "developer",
    }
    source_label = raw_values[0] if raw_values else None
    for raw in raw_values:
        normalized = re.sub(r"\s+", " ", raw.casefold().replace("ё", "е").replace("_", " ").replace("-", " ")).strip()
        canonical = aliases.get(normalized)
        if canonical:
            return canonical, raw
    return "unknown", source_label


def item_to_listing_payload(item: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Metrapi source publication to Cobalt's normalized ingestion schema."""
    from app.schemas import ListingCreateRequest
    from app.catalog_config import canonical_catalog_city

    source = str(item.get("source") or "").strip().lower()
    source_id = str(item.get("source_id") or "").strip()
    realty_type = str(item.get("realty_type") or "").lower()
    deal_type = str(item.get("deal_type") or "").lower()
    types = {"flat": "apartment", "house": "house", "land": "land", "commercial": "commercial"}
    if not source or not source_id or realty_type not in types or deal_type not in {"sale", "rent"}:
        return None
    if types[realty_type] == "land" and deal_type == "rent":
        return None
    price = item.get("price")
    try:
        price_value = float(price)
    except (TypeError, ValueError):
        return None
    if price_value <= 0:
        return None

    seller_type, seller_raw = _metrapi_seller_type(item)
    photos = [p for p in (item.get("photos") or []) if isinstance(p, str) and p.startswith(("https://", "http://"))]
    photos = photos[:50]
    published_at = parse_iso_datetime(item.get("published_at"))
    location = item.get("address") or None
    raw_phone_fields = {"phone", "phones", "phone_redirect", "phone_ads_count", "phone_checked_at"}
    private_or_transport_fields = {
        "seller_name", "seller_company", "source", "source_id", "url",
        "event", "event_seq", "group_id", "group_spread_m",
        "photos", "price_history", "sources",
    }
    extra = {
        k: v for k, v in item.items()
        if k not in raw_phone_fields and k not in private_or_transport_fields
    }
    payload = {
        "property_type": types[realty_type],
        "deal_type": deal_type,
        "price": price_value,
        "currency": "RUB",
        "region": item.get("region"),
        "city": canonical_catalog_city(item.get("locality") or item.get("city_name")) or (item.get("locality") or item.get("city_name") or None),
        "district": item.get("district"),
        "address_raw": location,
        "latitude": item.get("lat"),
        "longitude": item.get("lon"),
        "area_total_m2": item.get("area_total"),
        "area_living_m2": item.get("area_living"),
        "area_kitchen_m2": item.get("area_kitchen"),
        "land_area_sotka": item.get("land_area"),
        "rooms": item.get("rooms"),
        "floor": item.get("floor"),
        "floors_total": item.get("floors_total"),
        "year_built": item.get("build_year"),
        "photos": photos,
        "description": item.get("description"),
        "title": item.get("title"),
        "source": source,
        "source_listing_id": source_id,
        "source_url": item.get("url"),
        "source_published_at": published_at,
        "seller_type": seller_type,
        "status": "withdrawn" if item.get("delisted_at") else "active",
        "seller": {
            "source_seller_label": seller_type if seller_type != "unknown" else seller_raw,
            "profile_name": item.get("seller_name"),
            "legal_entity_name": item.get("seller_company"),
        },
        "attributes": {**extra, "metrapi_group_id": item.get("group_id"), "group_spread_m": item.get("group_spread_m")},
    }
    # Validate in the same schema as manual and partner ingestion.
    try:
        validated = ListingCreateRequest.model_validate(payload)
    except Exception:
        return None
    return validated.model_dump(mode="json")


def item_to_search_params(item: dict[str, Any]) -> dict[str, Any]:
    """Presentation-safe canonical record returned to the local catalogue."""
    return {
        "source": item.get("source"),
        "source_id": item.get("source_id"),
        "group_id": item.get("group_id"),
        "title": item.get("title"),
        "url": item.get("url"),
        "price": item.get("price"),
        "price_prev": item.get("price_prev"),
        "deal_type": item.get("deal_type"),
        "realty_type": item.get("realty_type"),
    }
