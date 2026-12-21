"""Transaction helpers for persistent property/listing ingestion and search."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.classification import classify_seller
from app.models import (
    ListingPriceHistory,
    PropertyObject,
    SellerActivitySnapshot,
    SellerClassificationEvidence,
    SellerEntity,
    SourceListing,
)
from app.schemas import (
    ListingCreateRequest,
    SellerActivity,
    SellerClassificationRequest,
)


def _clean(value: str | None) -> str:
    if not value:
        return ""
    value = value.casefold().replace("ё", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", value)).strip()


def _canonical_property_key(payload: ListingCreateRequest) -> str | None:
    """Create a key only when the input identifies one physical unit with enough certainty."""
    property_type = payload.property_type.value

    # Address + floor + area is not enough to distinguish apartments in one building.
    unit_number = payload.unit_number
    if not unit_number and payload.address_raw:
        match = re.search(
            r"(?:\bкв(?:артира)?\.?|\bпом(?:ещение)?\.?|\bоф(?:ис)?\.?|\bunit|\bsuite)\s*(?:№|#)?\s*([A-Za-zА-Яа-я0-9/-]+)",
            payload.address_raw,
            flags=re.IGNORECASE,
        )
        if match:
            unit_number = match.group(1)

    if property_type == "land":
        if not payload.cadastral_number:
            return None
        location = f"{payload.country_code}|cad:{_clean(payload.cadastral_number)}"
    elif property_type in ("apartment", "commercial"):
        if not unit_number:
            return None
        if payload.city and payload.street and payload.house_number:
            address = " ".join(
                value for value in (payload.region, payload.city, payload.street, payload.house_number) if value
            )
        elif payload.latitude is not None and payload.longitude is not None:
            address = f"{payload.latitude:.5f}|{payload.longitude:.5f}"
        else:
            # A unit number, street and house without a city can collide across
            # towns. Require city + street + house or exact coordinates.
            return None
        location = f"{payload.country_code}|{_clean(address)}|unit:{_clean(unit_number)}"
    else:
        address = ""
        if payload.city and payload.street and payload.house_number:
            address = f"{payload.street} {payload.house_number}"
        elif payload.city and payload.address_raw and re.search(r"\d", payload.address_raw):
            address = payload.address_raw

        if address:
            location = _clean("|".join((payload.country_code, payload.region or "", payload.city or "", address)))
        elif payload.latitude is not None and payload.longitude is not None:
            location = f"{payload.country_code}|{payload.latitude:.5f}|{payload.longitude:.5f}"
        else:
            return None

    details = "|".join((
        property_type,
        location,
        str(round(payload.area_total_m2, 1)) if payload.area_total_m2 is not None else "",
        str(payload.rooms) if payload.rooms is not None else "",
        str(payload.floor) if payload.floor is not None else "",
        str(round(payload.land_area_sotka, 2)) if payload.land_area_sotka is not None else "",
    ))
    return hashlib.sha256(details.encode("utf-8")).hexdigest()


def _resolve_property_redirect(db: Session, property_obj: PropertyObject) -> PropertyObject:
    """Follow a moderator-created redirect while guarding against accidental cycles."""
    visited: set[str] = set()
    current = property_obj
    while current.merged_into_id is not None:
        current_id = str(current.id)
        if current_id in visited:
            raise RuntimeError("Property merge redirect cycle detected.")
        visited.add(current_id)
        target = db.get(PropertyObject, current.merged_into_id)
        if target is None:
            break
        current = target
    return current


def _upsert_property(
    db: Session,
    payload: ListingCreateRequest,
    existing_listing: SourceListing | None,
) -> PropertyObject:
    key = _canonical_property_key(payload)
    group_id = (payload.attributes.model_dump(exclude_none=True) or {}).get("metrapi_group_id")
    property_obj = db.query(PropertyObject).filter(PropertyObject.canonical_key == key).one_or_none() if key else None
    if group_id:
        group_property = db.query(PropertyObject).filter(PropertyObject.metrapi_group_id == str(group_id)).one_or_none()
        if group_property is not None:
            property_obj = group_property
    redirected_alias = bool(property_obj is not None and property_obj.merged_into_id is not None)
    if property_obj is not None:
        property_obj = _resolve_property_redirect(db, property_obj)

    if property_obj is None and existing_listing and existing_listing.property_object_id:
        current_property = db.get(PropertyObject, existing_listing.property_object_id)
        if current_property is not None and current_property.merged_into_id is not None:
            redirected_alias = True
            current_property = _resolve_property_redirect(db, current_property)
        if current_property and (
            key is None or current_property.canonical_key in (None, key)
        ):
            property_obj = current_property

    if property_obj is None:
        property_obj = PropertyObject(
            canonical_key=key,
            metrapi_group_id=str(group_id) if group_id else None,
            property_type=payload.property_type.value,
            country_code=payload.country_code.upper(),
            attributes=payload.attributes.model_dump(exclude_none=True),
        )
        db.add(property_obj)
        db.flush()

    if key and property_obj.canonical_key is None and not redirected_alias:
        property_obj.canonical_key = key
    if group_id and not property_obj.metrapi_group_id:
        property_obj.metrapi_group_id = str(group_id)

    # Data arriving through a merged alias may conflict with the surviving object.
    # Preserve the survivor's property attributes; source listing metadata still updates.
    if not redirected_alias:
        merged_attributes = dict(property_obj.attributes or {})
        merged_attributes.update(payload.attributes.model_dump(exclude_none=True))
        for field in (
            "region", "city", "district", "street", "house_number", "unit_number", "cadastral_number", "address_raw",
            "latitude", "longitude", "area_total_m2", "area_living_m2", "area_kitchen_m2",
            "land_area_sotka", "rooms", "floor", "floors_total", "year_built",
        ):
            value = getattr(payload, field)
            if value is not None:
                setattr(property_obj, field, value)
        property_obj.country_code = payload.country_code.upper()
        property_obj.attributes = merged_attributes
    property_obj.updated_at = datetime.now(timezone.utc)
    db.flush()
    return property_obj


def _upsert_seller(
    db: Session, payload: ListingCreateRequest, existing_listing: SourceListing | None
) -> SellerEntity:
    source = payload.source
    incoming = payload.seller
    seller = None
    if incoming.source_account_id:
        seller = (
            db.query(SellerEntity)
            .filter(
                SellerEntity.source == source,
                SellerEntity.source_account_id == incoming.source_account_id,
            )
            .one_or_none()
        )
    elif existing_listing and existing_listing.seller_entity_id:
        seller = db.get(SellerEntity, existing_listing.seller_entity_id)

    if seller is None:
        seller = SellerEntity(source=source, source_account_id=incoming.source_account_id)
        db.add(seller)
        db.flush()

    seller.display_name = incoming.profile_name or seller.display_name
    seller.legal_entity_name = incoming.legal_entity_name or seller.legal_entity_name
    seller.description = incoming.description or seller.description
    seller.contact_fingerprint = incoming.contact_fingerprint or seller.contact_fingerprint
    seller.last_seen_at = datetime.now(timezone.utc)
    return seller


def _refresh_seller_classification(
    db: Session,
    seller: SellerEntity,
    payload: ListingCreateRequest,
) -> None:
    since = datetime.now(timezone.utc) - timedelta(days=30)
    activity_rows = (
        db.query(PropertyObject)
        .join(SourceListing, SourceListing.property_object_id == PropertyObject.id)
        .filter(
            SourceListing.seller_entity_id == seller.id,
            SourceListing.last_seen_at >= since,
        )
        .distinct()
        .all()
    )
    unique_properties = len({item.id for item in activity_rows})
    unique_addresses = {
        _clean(item.address_raw or " ".join(
            value for value in (item.city, item.street, item.house_number) if value
        ))
        for item in activity_rows
        if item.address_raw or item.street or item.house_number
    }
    unique_regions = {item.region for item in activity_rows if item.region}

    seller_request = SellerClassificationRequest(
        source=payload.source,
        source_seller_label=payload.seller.source_seller_label,
        profile_name=payload.seller.profile_name,
        legal_entity_name=payload.seller.legal_entity_name,
        description=payload.seller.description,
        activity=SellerActivity(
            unique_properties_30d=unique_properties,
            unique_addresses_30d=len(unique_addresses),
            unique_regions_30d=len(unique_regions),
        ),
    )
    result = classify_seller(seller_request)
    seller.seller_type = result.seller_type.value
    seller.classification_confidence = result.confidence
    seller.needs_review = result.needs_review
    seller.classifier_version = result.classifier_version
    seller.classification_reasons = result.reasons

    # A human-reviewed decision is authoritative and survives every later ingestion refresh.
    if seller.manual_seller_type is not None:
        seller.seller_type = seller.manual_seller_type
        seller.classification_confidence = 1.0
        seller.needs_review = False
        manual_reason = f"Manual review by {seller.manual_reviewed_by or 'reviewer'}"
        if seller.manual_review_note:
            manual_reason += f": {seller.manual_review_note}"
        seller.classification_reasons = [*result.reasons, manual_reason]
    db.add(SellerActivitySnapshot(
        seller_entity_id=seller.id,
        window_days=30,
        unique_properties=unique_properties,
        unique_addresses=len(unique_addresses),
        unique_regions=len(unique_regions),
    ))

    for item in result.evidence:
        db.add(SellerClassificationEvidence(
            seller_entity_id=seller.id,
            evidence_kind=item.kind.value,
            detail=item.detail,
            classifier_version=result.classifier_version,
        ))


def create_or_update_listing(db: Session, payload: ListingCreateRequest) -> SourceListing:
    """Idempotently upsert a source ad and append price history only for real changes."""
    now = datetime.now(timezone.utc)
    listing = None
    if payload.source_listing_id:
        listing = (
            db.query(SourceListing)
            .filter(
                SourceListing.source == payload.source,
                SourceListing.source_listing_id == payload.source_listing_id,
            )
            .one_or_none()
        )

    old_price = float(listing.price) if listing else None
    old_currency = listing.currency if listing else None

    seller = _upsert_seller(db, payload, listing)
    property_obj = _upsert_property(db, payload, listing)

    if listing is None:
        listing = SourceListing(
            source=payload.source,
            source_listing_id=payload.source_listing_id,
            first_seen_at=now,
        )
        db.add(listing)

    listing.property_object_id = property_obj.id
    listing.seller_entity_id = seller.id
    listing.source_url = payload.source_url
    listing.deal_type = payload.deal_type.value
    listing.status = payload.status.value
    listing.title = payload.title
    listing.description = payload.description
    listing.price = payload.price
    listing.currency = payload.currency.upper()
    listing.photo_refs = payload.photos
    listing.source_published_at = payload.source_published_at
    listing.last_seen_at = now
    listing.removed_at = None
    listing.raw_attributes = payload.attributes.model_dump(exclude_none=True)
    db.flush()

    if old_price is None:
        db.add(ListingPriceHistory(
            source_listing_id=listing.id,
            price=payload.price,
            currency=payload.currency.upper(),
            observed_at=now,
            change_kind="initial",
        ))
    elif old_price != float(payload.price) or old_currency != payload.currency.upper():
        db.add(ListingPriceHistory(
            source_listing_id=listing.id,
            price=payload.price,
            currency=payload.currency.upper(),
            observed_at=now,
            change_kind="price_change",
        ))

    db.flush()
    _refresh_seller_classification(db, seller, payload)
    db.commit()
    db.refresh(listing)
    return listing



def backfill_seller_types_from_metrapi_attributes(db: Session) -> dict[str, int]:
    """Reclassify existing sellers from saved source labels, identity text and activity.

    This deliberately makes no HTTP requests. Moderator decisions are immutable.
    Legacy rows without a source label can still be classified from names and activity.
    """
    from app.metrapi_client import _metrapi_seller_type

    sellers = (
        db.query(SellerEntity)
        .filter(SellerEntity.manual_seller_type.is_(None))
        .all()
    )
    seller_ids = [seller.id for seller in sellers]
    if not seller_ids:
        return {"examined": 0, "updated": 0, "without_source_type": 0, "manual_review_preserved": 0}

    source_types: dict[object, str] = {}
    source_rows = (
        db.query(SourceListing.seller_entity_id, SourceListing.raw_attributes)
        .filter(SourceListing.seller_entity_id.in_(seller_ids))
        .order_by(SourceListing.last_seen_at.desc(), SourceListing.id.desc())
        .all()
    )
    for seller_id, raw_attributes in source_rows:
        if seller_id in source_types:
            continue
        seller_type, _ = _metrapi_seller_type(raw_attributes or {})
        if seller_type != "unknown":
            source_types[seller_id] = seller_type

    since = datetime.now(timezone.utc) - timedelta(days=30)
    activity_by_seller: dict[object, dict[str, set]] = {}
    activity_rows = (
        db.query(
            SourceListing.seller_entity_id,
            PropertyObject.id,
            PropertyObject.address_raw,
            PropertyObject.city,
            PropertyObject.street,
            PropertyObject.house_number,
            PropertyObject.region,
        )
        .join(PropertyObject, SourceListing.property_object_id == PropertyObject.id)
        .filter(
            SourceListing.seller_entity_id.in_(seller_ids),
            SourceListing.last_seen_at >= since,
        )
        .distinct()
        .all()
    )
    for seller_id, property_id, address_raw, city, street, house_number, region in activity_rows:
        activity = activity_by_seller.setdefault(
            seller_id, {"properties": set(), "addresses": set(), "regions": set()}
        )
        activity["properties"].add(property_id)
        address = _clean(address_raw or " ".join(
            value for value in (city, street, house_number) if value
        ))
        if address:
            activity["addresses"].add(address)
        if region:
            activity["regions"].add(region)

    updated = 0
    without_source_type = 0
    for seller in sellers:
        source_type = source_types.get(seller.id)
        if not source_type:
            without_source_type += 1
        activity = activity_by_seller.get(
            seller.id, {"properties": set(), "addresses": set(), "regions": set()}
        )
        result = classify_seller(SellerClassificationRequest(
            source=seller.source,
            source_seller_label=source_type,
            profile_name=seller.display_name,
            legal_entity_name=seller.legal_entity_name,
            description=seller.description,
            activity=SellerActivity(
                unique_properties_30d=len(activity["properties"]),
                unique_addresses_30d=len(activity["addresses"]),
                unique_regions_30d=len(activity["regions"]),
            ),
        ))
        changed = (
            seller.seller_type != result.seller_type.value
            or float(seller.classification_confidence) != result.confidence
            or seller.needs_review != result.needs_review
            or seller.classifier_version != result.classifier_version
        )
        if not changed:
            continue
        seller.seller_type = result.seller_type.value
        seller.classification_confidence = result.confidence
        seller.needs_review = result.needs_review
        seller.classifier_version = result.classifier_version
        seller.classification_reasons = result.reasons
        for evidence in result.evidence:
            db.add(SellerClassificationEvidence(
                seller_entity_id=seller.id,
                evidence_kind=evidence.kind.value,
                detail=evidence.detail,
                classifier_version=result.classifier_version,
            ))
        updated += 1

    if updated:
        db.commit()
    return {
        "examined": len(sellers),
        "updated": updated,
        "without_source_type": without_source_type,
        "manual_review_preserved": db.query(SellerEntity).filter(
            SellerEntity.manual_seller_type.is_not(None)
        ).count(),
    }


def seller_to_dict(seller: SellerEntity) -> dict[str, Any]:
    """Serialize a seller including the immutable human-review decision."""
    return {
        "id": seller.id,
        "source": seller.source,
        "source_account_id": seller.source_account_id,
        "display_name": seller.display_name,
        "legal_entity_name": seller.legal_entity_name,
        "seller_type": seller.seller_type,
        "confidence": float(seller.classification_confidence),
        "needs_review": seller.needs_review,
        "exclude_from_private_only_filter": (
            seller.seller_type != "private_owner" or seller.needs_review
        ),
        "classifier_version": seller.classifier_version,
        "reasons": seller.classification_reasons or [],
        "is_manually_reviewed": seller.manual_seller_type is not None,
        "manual_reviewed_at": seller.manual_reviewed_at,
        "manual_reviewed_by": seller.manual_reviewed_by,
        "manual_review_note": seller.manual_review_note,
    }


def save_seller_review(
    db: Session,
    seller: SellerEntity,
    seller_type: str,
    reviewed_by: str,
    note: str | None,
) -> SellerEntity:
    """Persist an auditable human decision that subsequent ingestion cannot overwrite."""
    now = datetime.now(timezone.utc)
    seller.manual_seller_type = seller_type
    seller.manual_reviewed_at = now
    seller.manual_reviewed_by = reviewed_by
    seller.manual_review_note = note
    seller.seller_type = seller_type
    seller.classification_confidence = 1.0
    seller.needs_review = False
    manual_reason = f"Manual review by {reviewed_by}"
    if note:
        manual_reason += f": {note}"
    seller.classification_reasons = [manual_reason]
    db.add(SellerClassificationEvidence(
        seller_entity_id=seller.id,
        evidence_kind="manual_review",
        detail=manual_reason,
        observed_at=now,
        classifier_version=seller.classifier_version,
    ))
    db.commit()
    db.refresh(seller)
    return seller


def listing_to_dict(db: Session, listing: SourceListing) -> dict[str, Any]:
    property_obj = db.get(PropertyObject, listing.property_object_id) if listing.property_object_id else None
    seller = db.get(SellerEntity, listing.seller_entity_id) if listing.seller_entity_id else None
    history = (
        db.query(ListingPriceHistory)
        .filter(ListingPriceHistory.source_listing_id == listing.id)
        .order_by(ListingPriceHistory.observed_at.desc(), ListingPriceHistory.id.desc())
        .all()
    )
    property_data: dict[str, Any] | None = None
    if property_obj:
        property_data = {
            "id": property_obj.id,
            "metrapi_group_id": property_obj.metrapi_group_id,
            "property_type": property_obj.property_type,
            "country_code": property_obj.country_code,
            "region": property_obj.region,
            "city": property_obj.city,
            "district": property_obj.district,
            "street": property_obj.street,
            "house_number": property_obj.house_number,
            "unit_number": property_obj.unit_number,
            "cadastral_number": property_obj.cadastral_number,
            "address_raw": property_obj.address_raw,
            "latitude": property_obj.latitude,
            "longitude": property_obj.longitude,
            "area_total_m2": property_obj.area_total_m2,
            "area_living_m2": property_obj.area_living_m2,
            "area_kitchen_m2": property_obj.area_kitchen_m2,
            "land_area_sotka": property_obj.land_area_sotka,
            "rooms": property_obj.rooms,
            "floor": property_obj.floor,
            "floors_total": property_obj.floors_total,
            "year_built": property_obj.year_built,
            "attributes": property_obj.attributes or {},
        }

    seller_data: dict[str, Any] | None = seller_to_dict(seller) if seller else None
    sibling_rows = (
        db.query(SourceListing)
        .filter(SourceListing.property_object_id == property_obj.id)
        .order_by(SourceListing.price.asc(), SourceListing.last_seen_at.desc())
        .all()
        if property_obj else [listing]
    )
    source_rows = [
        {
            "source": sibling.source,
            "source_listing_id": sibling.source_listing_id,
            "source_url": sibling.source_url,
            "price": float(sibling.price),
            "currency": sibling.currency,
            "price_unit": (sibling.raw_attributes or {}).get("price_unit"),
            "price_period": (sibling.raw_attributes or {}).get("price_period"),
            "status": sibling.status,
            "source_published_at": sibling.source_published_at,
            "first_seen_at": sibling.first_seen_at,
            "last_seen_at": sibling.last_seen_at,
            "metrapi_event_at": (sibling.raw_attributes or {}).get("event_at"),
            "source_last_seen": (sibling.raw_attributes or {}).get("last_seen"),
            "removed_at": sibling.removed_at,
        }
        for sibling in sibling_rows
    ]

    return {
        "id": listing.id,
        "property": property_data,
        "seller": seller_data,
        "source": listing.source,
        "source_listing_id": listing.source_listing_id,
        "source_url": listing.source_url,
        "deal_type": listing.deal_type,
        "status": listing.status,
        "title": listing.title,
        "description": listing.description,
        "price": float(listing.price),
        "currency": listing.currency,
        "price_unit": (listing.raw_attributes or {}).get("price_unit"),
        "price_period": (listing.raw_attributes or {}).get("price_period"),
        "sources": source_rows,
        "sources_count": len(source_rows),
        "photos": listing.photo_refs or [],
        "source_published_at": listing.source_published_at,
        "first_seen_at": listing.first_seen_at,
        "last_seen_at": listing.last_seen_at,
        "price_history": [
            {
                "price": float(item.price),
                "currency": item.currency,
                "observed_at": item.observed_at,
                "change_kind": item.change_kind,
            }
            for item in history
        ],
    }


def listing_to_public_dict(db: Session, listing: SourceListing) -> dict[str, Any]:
    """Serialize a listing for unauthenticated readers without exposing exact coordinates."""
    data = listing_to_dict(db, listing)
    property_data = data.get("property")
    if property_data is None:
        return data

    latitude = property_data.get("latitude")
    longitude = property_data.get("longitude")
    if latitude is None or longitude is None:
        property_data["latitude"] = None
        property_data["longitude"] = None
        return data

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        property_data["latitude"] = None
        property_data["longitude"] = None
        return data

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        property_data["latitude"] = None
        property_data["longitude"] = None
        return data

    # About 100 m of precision: enough to show an area, not a residential entrance.
    property_data["latitude"] = round(latitude, 3)
    property_data["longitude"] = round(longitude, 3)
    return data
