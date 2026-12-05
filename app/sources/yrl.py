"""Safe, bounded parser for partner-supplied residential YRL/XML feeds."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from app.schemas import ListingCreateRequest

MAX_YRL_BYTES = 5 * 1024 * 1024
MAX_YRL_OFFERS = 100
ALLOWED_SOURCES = {"avito", "cian", "domclick", "yandex", "yandex_realty", "youla"}


class YRLFeedError(ValueError):
    """The supplied document is not a bounded YRL feed."""


@dataclass(frozen=True)
class YRLParseResult:
    items: list[ListingCreateRequest]
    errors: list[dict[str, Any]]
    total_offers: int


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child(node: ET.Element | None, name: str) -> ET.Element | None:
    if node is None:
        return None
    return next((part for part in list(node) if _local(part.tag) == name), None)


def _text(node: ET.Element | None, name: str) -> str | None:
    item = _child(node, name)
    value = (item.text or "").strip() if item is not None else ""
    return value or None


def _number(node: ET.Element | None, name: str, *, integer: bool = False) -> int | float | None:
    raw = _text(node, name)
    if raw is None:
        return None
    try:
        value = float(raw.replace(" ", "").replace(",", "."))
    except ValueError as exc:
        raise ValueError(f"{name}: expected a number") from exc
    if value < 0 or (integer and not value.is_integer()):
        raise ValueError(f"{name}: invalid numeric value")
    return int(value) if integer else value


def _measure(node: ET.Element | None, name: str) -> tuple[float | None, str | None]:
    item = _child(node, name)
    if item is None:
        return None, None
    raw = _text(item, "value") or (item.text or "").strip()
    if not raw:
        return None, _text(item, "unit")
    try:
        value = float(raw.replace(" ", "").replace(",", "."))
    except ValueError as exc:
        raise ValueError(f"{name}: expected a number") from exc
    if value <= 0:
        raise ValueError(f"{name}: value must be positive")
    return value, _text(item, "unit")


def _url(raw: str | None) -> str | None:
    if not raw:
        return None
    parts = urlsplit(raw.strip())
    return raw.strip() if parts.scheme.lower() in {"http", "https"} and parts.netloc else None


def _category(raw: str | None) -> tuple[str, str | None]:
    value = (raw or "").strip().casefold()
    if value in {"квартира", "flat"}:
        return "apartment", None
    if value in {"комната", "room"}:
        return "apartment", "room"
    if value in {"участок", "lot"}:
        return "land", None
    if value in {"дом", "house", "коттедж", "cottage", "дом с участком", "house with lot", "часть дома", "таунхаус", "townhouse", "дуплекс", "duplex", "дача"}:
        return "house", None
    raise ValueError(f"unsupported YRL category: {raw or 'missing'}")


HOUSE_NUMBER_RE = re.compile(
    r"^(?:д(?:ом)?\.?\s*(?:№|#)?\s*)?"
    r"(?P<number>\d+[A-Za-zА-Яа-я]?(?:[-/]\d+[A-Za-zА-Яа-я]?)?"
    r"(?:\s*(?:к|корп(?:ус)?\.?|стр(?:оение)?\.?|с)\s*[\dA-Za-zА-Яа-я-]+)?"
    r"(?:\s*(?:лит(?:ера)?\.?)\s*[A-Za-zА-Яа-я])?)$",
    re.IGNORECASE,
)


def _geo_key(value: str | None) -> str:
    if not value:
        return ""
    normalized = value.casefold().replace("ё", "е").strip()
    normalized = re.sub(r"^(?:г(?:ород)?|р-н|район)\.?\s*", "", normalized)
    normalized = re.sub(r"\s+(?:р-н|район|область|край)$", "", normalized)
    return re.sub(r"[^0-9a-zа-я]+", "", normalized)


def _split_yrl_address(
    address: str | None,
    *,
    region: str | None,
    city: str | None,
    district: str | None,
) -> tuple[str | None, str | None]:
    """Split only a clearly delimited house number; leave ambiguous addresses raw."""
    if not address or not address.strip():
        return None, None
    raw = re.sub(r"\s+", " ", address).strip()
    pieces = [part.strip() for part in raw.split(",") if part.strip()]
    house_number = None
    street_text = None

    if len(pieces) >= 2:
        match = HOUSE_NUMBER_RE.fullmatch(pieces[-1])
        if match:
            house_number = match.group("number").strip()
            street_text = ", ".join(pieces[:-1])

    if house_number is None:
        match = re.search(
            r"(?P<house>(?:д(?:ом)?\.?\s*(?:№|#)?\s*)?\d+[A-Za-zА-Яа-я]?(?:[-/]\d+[A-Za-zА-Яа-я]?)?(?:\s*(?:к|корп(?:ус)?\.?|стр(?:оение)?\.?|с)\s*[\dA-Za-zА-Яа-я-]+)?(?:\s*(?:лит(?:ера)?\.?)\s*[A-Za-zА-Яа-я])?)$",
            raw,
            flags=re.IGNORECASE,
        )
        if match:
            house_match = HOUSE_NUMBER_RE.fullmatch(match.group("house"))
            if house_match:
                house_number = house_match.group("number").strip()
                street_text = raw[:match.start()].strip(" ,")

    if not house_number or not street_text:
        return None, None

    geo_keys = {_geo_key(region), _geo_key(city), _geo_key(district)}
    geo_keys.discard("")
    street_parts = [part.strip() for part in street_text.split(",") if part.strip()]
    while street_parts and _geo_key(street_parts[0]) in geo_keys:
        street_parts.pop(0)
    street = ", ".join(street_parts).strip(" ,")
    if not street or not re.search(r"[A-Za-zА-Яа-я]", street):
        return None, None
    if _geo_key(street) in geo_keys:
        return None, None
    return street, house_number


def _parse_offer(offer: ET.Element, source: str) -> ListingCreateRequest:
    internal_id = (offer.attrib.get("internal-id") or "").strip()
    if not internal_id:
        raise ValueError("offer is missing internal-id")

    type_value = (_text(offer, "type") or "").casefold()
    deal_type = {"продажа": "sale", "sale": "sale", "аренда": "rent", "rent": "rent"}.get(type_value)
    if deal_type is None:
        raise ValueError("type must be продажа or аренда")
    marker = _text(offer, "property-type")
    if marker and marker.casefold() not in {"жилая", "living"}:
        raise ValueError("only residential YRL offers are supported")

    category = _text(offer, "category")
    property_type, apartment_type = _category(category)
    location = _child(offer, "location")
    if location is None:
        raise ValueError("location is required")
    country = (_text(location, "country") or "Россия").casefold()
    if country not in {"россия", "russia", "ru", "российская федерация"}:
        raise ValueError("only Russian YRL locations are supported")
    region = _text(location, "region")
    city = _text(location, "locality-name")
    district = _text(location, "sub-locality-name")
    address_raw = _text(location, "address")
    lat_raw, lon_raw = _text(location, "latitude"), _text(location, "longitude")
    if (lat_raw is None) != (lon_raw is None):
        raise ValueError("location latitude and longitude must be provided together")
    latitude = float(lat_raw.replace(",", ".")) if lat_raw else None
    longitude = float(lon_raw.replace(",", ".")) if lon_raw else None
    if not address_raw and latitude is None:
        raise ValueError("location requires address or both latitude and longitude")
    street, house_number = _split_yrl_address(
        address_raw, region=region, city=city, district=district
    )

    price_node = _child(offer, "price")
    if price_node is None:
        raise ValueError("price is required")
    raw_price = _text(price_node, "value")
    if raw_price is None:
        raise ValueError("price/value is required")
    try:
        price = float(raw_price.replace(" ", "").replace(",", "."))
    except ValueError as exc:
        raise ValueError("price/value must be numeric") from exc
    if price <= 0:
        raise ValueError("price/value must be positive")
    currency = (_text(price_node, "currency") or "RUB").upper()
    currency = "RUB" if currency == "RUR" else currency
    if currency not in {"RUB", "EUR", "USD"}:
        raise ValueError(f"unsupported currency: {currency}")

    area_total, _ = _measure(offer, "area")
    area_living, _ = _measure(offer, "living-space")
    area_kitchen, _ = _measure(offer, "kitchen-space")
    lot_area, lot_unit = _measure(offer, "lot-area")
    if property_type == "land":
        if lot_area is None:
            raise ValueError("lot-area is required for land")
        unit = (lot_unit or "").casefold()
        if unit in {"гектар", "hectare"}:
            lot_area *= 100
        elif unit not in {"сотка", "сотки", "соток"}:
            raise ValueError("lot-area unit must be сотка or гектар")
        area_total = None
    elif apartment_type == "room":
        # YRL allows a room to be represented by living-space alone instead
        # of the total apartment area element.
        room_area, _ = _measure(offer, "room-space")
        area_total = room_area or area_living or area_total
        if area_total is None:
            raise ValueError("room-space or living-space is required for rooms")
    elif area_total is None:
        raise ValueError("area is required for apartments and houses")

    price_unit = (_text(price_node, "unit") or "").casefold()
    if price_unit:
        if price_unit in {"кв. м", "кв.м", "м²", "sq. m", "sq m"}:
            multiplier = area_total
        elif price_unit in {"сотка", "сотки", "соток"}:
            multiplier = lot_area
        elif price_unit in {"гектар", "hectare"}:
            multiplier = lot_area / 100 if lot_area is not None else None
        else:
            raise ValueError(f"unsupported price unit: {price_unit}")
        if multiplier is None:
            raise ValueError("price is per area unit but the corresponding area is missing")
        price *= multiplier

    creation_date = _text(offer, "creation-date")
    if not creation_date:
        raise ValueError("creation-date is required")
    try:
        published_at = datetime.fromisoformat(creation_date.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("creation-date must be ISO 8601") from exc
    if published_at.tzinfo is None:
        raise ValueError("creation-date timezone is required")

    sales_agent = _child(offer, "sales-agent")
    if sales_agent is None:
        raise ValueError("sales-agent is required")
    phone = _text(sales_agent, "phone")
    if not phone:
        raise ValueError("sales-agent/phone is required")
    contact_fingerprint = hashlib.sha256(phone.encode("utf-8")).hexdigest()

    photos = []
    for part in list(offer):
        if _local(part.tag) == "image":
            link = _url((part.text or "").strip())
            if link and link not in photos:
                photos.append(link)

    attributes: dict[str, Any] = {}
    if apartment_type:
        attributes["apartment_type"] = apartment_type
    for source_name, target_name in (
        ("building-type", "building_type"), ("renovation", "renovation"),
        ("deal-status", "deal_status"), ("category", "source_category"),
    ):
        value = _text(offer, source_name)
        if value:
            attributes[target_name] = value
    period = _text(price_node, "period")
    if period:
        attributes["rent_period"] = period
    if _text(price_node, "unit"):
        attributes["source_price_unit"] = _text(price_node, "unit")

    return ListingCreateRequest.model_validate({
        "property_type": property_type, "deal_type": deal_type,
        "price": price, "currency": currency, "country_code": "RU",
        "region": region, "city": city,
        "district": district, "street": street, "house_number": house_number,
        "unit_number": _text(location, "apartment"),
        "cadastral_number": _text(offer, "cadastral-number"),
        "address_raw": address_raw, "latitude": latitude, "longitude": longitude,
        "area_total_m2": area_total, "area_living_m2": area_living, "area_kitchen_m2": area_kitchen,
        "land_area_sotka": lot_area, "rooms": _number(offer, "rooms", integer=True),
        "floor": _number(offer, "floor", integer=True), "floors_total": _number(offer, "floors-total", integer=True),
        "year_built": _number(offer, "built-year", integer=True), "photos": photos,
        "description": _text(offer, "description"), "source": source, "source_listing_id": internal_id,
        "source_url": _url(_text(offer, "url")), "source_published_at": published_at,
        "seller": {
            "source_seller_label": _text(sales_agent, "category") or "не указан",
            "profile_name": _text(sales_agent, "name"), "legal_entity_name": _text(sales_agent, "organization"),
            "contact_fingerprint": contact_fingerprint,
        },
        "attributes": attributes,
    })


def parse_yrl_feed(xml_text: str, source: str) -> YRLParseResult:
    """Parse up to 100 offers from a partner-supplied YRL residential file."""
    if source not in ALLOWED_SOURCES:
        raise YRLFeedError("source is not an allowed Cobalt portal key")
    if not isinstance(xml_text, str):
        raise YRLFeedError("YRL feed must be UTF-8 text")
    raw = xml_text.encode("utf-8")
    if len(raw) > MAX_YRL_BYTES:
        raise YRLFeedError("YRL feed exceeds the 5 MiB limit")
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", raw, flags=re.IGNORECASE):
        raise YRLFeedError("DTD and entity declarations are not allowed")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise YRLFeedError(f"invalid XML: {exc}") from exc
    if _local(root.tag) != "realty-feed":
        raise YRLFeedError("root element must be realty-feed")
    offers = [node for node in list(root) if _local(node.tag) == "offer"]
    if not offers:
        raise YRLFeedError("feed contains no offer elements")
    if len(offers) > MAX_YRL_OFFERS:
        raise YRLFeedError("feed exceeds the 100-offer batch limit")
    items, errors = [], []
    for index, offer in enumerate(offers):
        try:
            items.append(_parse_offer(offer, source))
        except (ValueError, TypeError) as exc:
            errors.append({"index": index, "source": source, "error": str(exc)[:240]})
    return YRLParseResult(items=items, errors=errors, total_offers=len(offers))
