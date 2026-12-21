"""Customer account, API-key management and first product web pages."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import String, cast, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas import ListingBatchRequest, ListingCreateRequest
from app.sources.yrl import YRLFeedError, parse_yrl_feed

from app.database import get_db
from app.image_cache import ImageCacheError, get_optimized_image
from app.models import DeveloperAPIKey, DeveloperSession, LoginAttempt, PartnerFeed, PartnerFeedIngestionRun, PropertyMergeAudit, PropertyObject, SavedSearch, SellerActivitySnapshot, SellerEntity, SourceListing, WebUser
from app.integration_models import MetrapiCatalogSeed, MetrapiFeedScope, RealtyWorkerState
from app.persistence import create_or_update_listing, listing_to_dict, listing_to_public_dict, save_seller_review, seller_to_dict

SESSION_COOKIE = "cobalt_session"
SESSION_TTL = timedelta(days=14)
MODERATOR_COOKIE = "cobalt_moderator"
MODERATOR_TTL = timedelta(hours=8)
PASSWORD_ITERATIONS = 310_000
LOGIN_ATTEMPT_WINDOW = timedelta(minutes=15)
LOGIN_ATTEMPT_LIMIT = 8
LOGIN_ATTEMPT_RETENTION = timedelta(days=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _login_attempt_key(email: str, request: Request) -> str:
    """Return a keyed digest for the normalized email/client-IP pair."""
    client_ip = request.client.host if request.client else "unknown"
    pepper = (
        os.getenv("AUTH_RATE_LIMIT_PEPPER")
        or os.getenv("API_ADMIN_KEY")
        or os.getenv("API_WRITE_KEY")
        or "cobalt-login-rate-limit-v1"
    )
    value = f"{email.strip().lower()}\\0{client_ip}"
    return hmac.new(pepper.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()


def _enforce_login_limit(db: Session, key_hash: str) -> None:
    """Reject repeated failed attempts for the same email and client IP pair."""
    now = _now()
    cutoff = now - LOGIN_ATTEMPT_WINDOW
    attempts = db.query(func.count(LoginAttempt.id)).filter(
        LoginAttempt.key_hash == key_hash,
        LoginAttempt.attempted_at >= cutoff,
    ).scalar() or 0
    if attempts >= LOGIN_ATTEMPT_LIMIT:
        oldest = db.query(LoginAttempt.attempted_at).filter(
            LoginAttempt.key_hash == key_hash,
            LoginAttempt.attempted_at >= cutoff,
        ).order_by(LoginAttempt.attempted_at.asc()).first()
        oldest_at = oldest[0] if oldest else now
        if oldest_at.tzinfo is None:
            oldest_at = oldest_at.replace(tzinfo=timezone.utc)
        retry_after = max(1, int((oldest_at + LOGIN_ATTEMPT_WINDOW - now).total_seconds()) + 1)
        raise HTTPException(
            status_code=429,
            detail="Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def _record_failed_login(db: Session, key_hash: str) -> None:
    now = _now()
    # Keep the table bounded without retaining old attempt metadata indefinitely.
    db.query(LoginAttempt).filter(
        LoginAttempt.attempted_at < now - LOGIN_ATTEMPT_RETENTION
    ).delete(synchronize_session=False)
    db.add(LoginAttempt(key_hash=key_hash, attempted_at=now))
    db.commit()


def _clear_failed_login(db: Session, key_hash: str) -> None:
    """Forget previous failures for one client/credential scope after success."""
    db.query(LoginAttempt).filter(
        LoginAttempt.key_hash == key_hash
    ).delete(synchronize_session=False)
    db.commit()


def _moderator_token(secret: str) -> str:
    payload = str(int(_now().timestamp())) + "." + secrets.token_urlsafe(24)
    signature = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return payload + "." + signature


def _verify_moderator_token(raw: str | None, secret: str) -> bool:
    if not raw:
        return False
    try:
        payload, signature = raw.rsplit(".", 1)
        issued_text, nonce = payload.split(".", 1)
        issued_at = int(issued_text)
        if not nonce or issued_at > int(_now().timestamp()) + 60:
            return False
        if int(_now().timestamp()) - issued_at > int(MODERATOR_TTL.total_seconds()):
            return False
        expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected)
    except (ValueError, TypeError):
        return False


def require_moderator_session(request: Request) -> None:
    secret = os.getenv("API_ADMIN_KEY")
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="Seller moderation is disabled until API_ADMIN_KEY is configured.",
        )
    raw = request.cookies.get(MODERATOR_COOKIE)
    if not _verify_moderator_token(raw, secret):
        raise HTTPException(status_code=401, detail="A valid moderator session is required.")


def _password_hash(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "pbkdf2_sha256:" + str(PASSWORD_ITERATIONS) + ":" + base64.urlsafe_b64encode(salt).decode("ascii") + ":" + base64.urlsafe_b64encode(digest).decode("ascii")


def _verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt_text, digest_text = stored.split(":", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False



def get_current_user(request: Request, db: Session = Depends(get_db)) -> WebUser:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise HTTPException(status_code=401, detail="Authentication required.")
    session = db.query(DeveloperSession).filter(
        DeveloperSession.token_hash == _token_hash(raw)
    ).one_or_none()
    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Session is not valid.")
    account = db.get(WebUser, session.user_id)
    if account is None or not account.is_active:
        raise HTTPException(status_code=401, detail="Account is disabled.")
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= _now():
        raise HTTPException(status_code=401, detail="Session has expired.")
    user = db.get(WebUser, session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is not active.")
    return user


def require_developer_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> DeveloperAPIKey:
    raw = x_api_key
    if not raw and authorization and authorization.lower().startswith("bearer "):
        raw = authorization[7:].strip()
    if not raw:
        raise HTTPException(status_code=401, detail="A customer API key is required.")
    key = db.query(DeveloperAPIKey).filter(
        DeveloperAPIKey.key_prefix == raw[:24],
        DeveloperAPIKey.revoked_at.is_(None),
    ).one_or_none()
    if key is None or not hmac.compare_digest(key.key_hash, _token_hash(raw)):
        raise HTTPException(status_code=401, detail="Invalid or revoked API key.")
    key.last_used_at = _now()
    db.commit()
    return key


class LoginPayload(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class AdminLoginPayload(BaseModel):
    # "login" supports accounts created with a username/display name.
    # "email" remains accepted for existing administrator accounts.
    login: str | None = Field(default=None, max_length=320)
    email: str | None = Field(default=None, max_length=320)
    password: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def require_login_identifier(self):
        if not any(value and value.strip() for value in (self.login, self.email)):
            raise ValueError("Укажите логин администратора.")
        return self


class RegistrationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=320)
    display_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=10, max_length=200)


class APIKeyCreatePayload(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class ModeratorLoginPayload(BaseModel):
    admin_key: str = Field(min_length=1, max_length=1024)


class ModeratorReviewPayload(BaseModel):
    seller_type: Literal["private_owner", "agent", "agency", "developer", "unknown"]
    reviewed_by: str = Field(min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=1000)


class PropertyMergePayload(BaseModel):
    canonical_property_id: UUID
    duplicate_property_id: UUID
    reviewed_by: str = Field(min_length=2, max_length=160)
    note: str | None = Field(default=None, max_length=1000)


class PartnerFeedCreatePayload(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    partner_name: str = Field(min_length=2, max_length=160)
    source_keys: list[Literal["avito", "cian", "domclick", "yandex", "yandex_realty", "youla"]] = Field(min_length=1, max_length=6)
    authorization_reference: str = Field(min_length=8, max_length=300)

    @model_validator(mode="after")
    def unique_source_keys(self):
        if len(set(self.source_keys)) != len(self.source_keys):
            raise ValueError("Source keys must be unique.")
        return self


class PartnerFeedUpdatePayload(BaseModel):
    is_active: bool


class PartnerYRLImportPayload(BaseModel):
    source: Literal["avito", "cian", "domclick", "yandex", "yandex_realty", "youla"]
    xml: str = Field(min_length=10, max_length=5 * 1024 * 1024)


class SavedSearchFilters(BaseModel):
    city: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=160)
    district: str | None = Field(default=None, max_length=120)
    metro: str | None = Field(default=None, max_length=120)
    microdistrict: str | None = Field(default=None, max_length=120)
    property_type: Literal["apartment", "house", "land", "commercial"] | None = None
    deal_type: Literal["sale", "rent"] | None = None
    min_price: float | None = Field(default=None, gt=0)
    max_price: float | None = Field(default=None, gt=0)
    min_area: float | None = Field(default=None, gt=0)
    max_area: float | None = Field(default=None, gt=0)
    rooms: int | None = Field(default=None, ge=1, le=50)
    floor_min: int | None = Field(default=None, ge=0, le=300)
    floor_max: int | None = Field(default=None, ge=0, le=300)
    floors_min: int | None = Field(default=None, ge=1, le=300)
    floors_max: int | None = Field(default=None, ge=1, le=300)
    build_year_min: int | None = Field(default=None, ge=1600, le=2100)
    build_year_max: int | None = Field(default=None, ge=1600, le=2100)
    land_area_min: float | None = Field(default=None, gt=0)
    land_area_max: float | None = Field(default=None, gt=0)
    published_days: int | None = Field(default=None, ge=1, le=3650)
    source: str | None = Field(default=None, max_length=40)
    seller_type: Literal["private", "agency", "developer"] | None = None
    with_photo: bool = False
    land_status: str | None = Field(default=None, max_length=80)
    commercial_type: str | None = Field(default=None, max_length=80)
    rent_period: Literal["long"] | None = None
    private_owner_only: bool = False
    sort_by: Literal["recent", "price_asc", "price_desc"] = "recent"

    @model_validator(mode="after")
    def validate_filter_combinations(self):
        if not any((self.city and self.city.strip(), self.region and self.region.strip())):
            raise ValueError("Укажите населённый пункт или регион для автоматического мониторинга.")
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("Minimum price cannot exceed maximum price.")
        if self.min_area is not None and self.max_area is not None and self.min_area > self.max_area:
            raise ValueError("Minimum area cannot exceed maximum area.")
        for lower, upper, label in (
            (self.floor_min, self.floor_max, "floor"),
            (self.floors_min, self.floors_max, "floors"),
            (self.build_year_min, self.build_year_max, "build year"),
            (self.land_area_min, self.land_area_max, "land area"),
        ):
            if lower is not None and upper is not None and lower > upper:
                raise ValueError(f"Minimum {label} cannot exceed maximum {label}.")
        if self.property_type == "land" and self.deal_type == "rent":
            raise ValueError("Land listings can be filtered for sale only.")
        return self


class SavedSearchCreatePayload(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    filters: SavedSearchFilters = Field(default_factory=SavedSearchFilters)


def _public_user(user: WebUser) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "is_admin": bool(user.is_admin),
        "created_at": user.created_at,
    }


def _api_key_item(key: DeveloperAPIKey) -> dict:
    return {
        "id": str(key.id),
        "name": key.name,
        "prefix": key.key_prefix,
        "created_at": key.created_at,
        "last_used_at": key.last_used_at,
        "revoked_at": key.revoked_at,
        "active": key.revoked_at is None,
    }


def _merge_text(value: str | None) -> str:
    if not value:
        return ""
    normalized = value.casefold().replace("ё", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalized)).strip()


def _property_merge_identity(property_obj: PropertyObject) -> tuple[str, ...] | None:
    """Return a strong identity only when the category has enough exact address data."""
    property_type = property_obj.property_type
    country = (property_obj.country_code or "").upper()
    if property_type == "land":
        cadastral = _merge_text(property_obj.cadastral_number)
        return ("land", country, cadastral) if cadastral else None

    region = _merge_text(property_obj.region)
    city = _merge_text(property_obj.city)
    street = _merge_text(property_obj.street)
    house_number = _merge_text(property_obj.house_number)
    if not city or not street or not house_number:
        return None

    identity = (property_type, country, region, city, street, house_number)
    if property_type in ("apartment", "commercial"):
        unit = _merge_text(property_obj.unit_number)
        return identity + ("unit", unit) if unit else None
    if property_type == "house":
        return identity
    return None


def _property_merge_snapshot(property_obj: PropertyObject) -> dict:
    fields = (
        "property_type", "country_code", "region", "city", "district", "street",
        "house_number", "unit_number", "cadastral_number", "address_raw",
        "latitude", "longitude", "area_total_m2", "area_living_m2",
        "area_kitchen_m2", "land_area_sotka", "rooms", "floor", "floors_total",
        "year_built", "attributes",
    )
    snapshot = {"id": str(property_obj.id), "canonical_key": property_obj.canonical_key}
    for field in fields:
        value = getattr(property_obj, field)
        snapshot[field] = dict(value) if isinstance(value, dict) else value
    return snapshot


def _property_merge_preview(property_obj: PropertyObject, listing_count: int) -> dict:
    return {
        "id": str(property_obj.id),
        "property_type": property_obj.property_type,
        "country_code": property_obj.country_code,
        "region": property_obj.region,
        "city": property_obj.city,
        "district": property_obj.district,
        "street": property_obj.street,
        "house_number": property_obj.house_number,
        "unit_number": property_obj.unit_number,
        "cadastral_number": property_obj.cadastral_number,
        "area_total_m2": property_obj.area_total_m2,
        "rooms": property_obj.rooms,
        "floor": property_obj.floor,
        "year_built": property_obj.year_built,
        "listing_count": listing_count,
    }


def _partner_feed_item(feed: PartnerFeed) -> dict:
    return {
        "id": str(feed.id),
        "name": feed.name,
        "partner_name": feed.partner_name,
        "source_keys": feed.source_keys or [],
        "authorization_reference": feed.authorization_reference,
        "is_active": feed.is_active,
        "created_at": feed.created_at,
        "updated_at": feed.updated_at,
        "last_run_at": feed.last_run_at,
        "last_success_at": feed.last_success_at,
        "last_status": feed.last_status,
        "last_error": feed.last_error,
    }


def _partner_feed_run_item(run: PartnerFeedIngestionRun) -> dict:
    return {
        "id": run.id,
        "feed_id": str(run.feed_id),
        "status": run.status,
        "total_items": run.total_items,
        "created_count": run.created_count,
        "updated_count": run.updated_count,
        "rejected_count": run.rejected_count,
        "errors": run.errors or [],
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


def _saved_search_item(item: SavedSearch) -> dict:
    # Old saved searches may still contain a Metrapi zone code. Drop it on read:
    # zone selection is no longer part of the product and searches span all zones.
    filters = dict(item.filters or {})
    filters.pop("city_code", None)
    filters.pop("metrapi_city_code", None)
    return {
        "id": str(item.id),
        "name": item.name,
        "filters": filters,
        "created_at": item.created_at,
    }


def _known_catalog_backfill_regions(db: Session) -> list[str]:
    """Return each distinct Russian region represented in the catalogue directory."""
    rows = (
        db.query(PropertyObject.region, func.count(PropertyObject.id))
        .filter(
            PropertyObject.merged_into_id.is_(None),
            PropertyObject.country_code == "RU",
            PropertyObject.region.isnot(None),
            PropertyObject.region != "",
        )
        .group_by(PropertyObject.region)
        .all()
    )
    canonical: dict[str, tuple[str, int]] = {}
    for region_name, count in rows:
        key = _location_key(region_name)
        if not key:
            continue
        previous = canonical.get(key)
        if previous is None or int(count or 0) > previous[1]:
            canonical[key] = (region_name, int(count or 0))
    # The catalogue's initial market is Bashkortostan. Keep a useful default
    # even before the first listing has been imported into PostgreSQL.
    if not canonical:
        return ["Башкортостан"]
    return sorted((entry[0] for entry in canonical.values()), key=str.casefold)


def _queue_catalog_backfill(db: Session, city: str | None, region: str | None) -> dict | None:
    """Queue all-types historical imports; an unfiltered 'all cities' view covers known regions."""
    locality = (city or "").strip()
    region_name = (region or "").strip()
    if locality and _location_key(locality) == "уфа":
        # Ufa is intentionally disabled as a catalogue-import direction.
        # Existing records remain stored and are not deleted.
        return None

    all_regions = not locality and not region_name
    if locality:
        scopes = [("locality", locality, locality)]
    elif region_name:
        scopes = [("region", region_name, region_name)]
    else:
        scopes = [("region", item, item) for item in _known_catalog_backfill_regions(db)]

    worker_state = db.get(RealtyWorkerState, 1)
    worker_error = worker_state.last_error if worker_state else None
    results = []
    for filter_name, value, label in scopes:
        filters = {filter_name: value, "realty_type": ["flat", "house", "land", "commercial"]}
        scope_hash = hashlib.sha256(
            json.dumps(filters, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        seed = db.get(MetrapiCatalogSeed, scope_hash)
        if seed is None:
            seed = MetrapiCatalogSeed(scope_hash=scope_hash, filters=filters, seeded=False)
            db.add(seed)

        # The same geographic scope also receives ongoing change-feed updates after
        # its initial historical snapshot has been paginated into PostgreSQL.
        feed = db.get(MetrapiFeedScope, scope_hash)
        if feed is None:
            db.add(MetrapiFeedScope(scope_hash=scope_hash, filters=filters))
        visible_error = seed.last_error or (worker_error if not seed.seeded else None)
        results.append({
            "location": label,
            "status": "error" if visible_error else ("complete" if seed.seeded else "pending"),
            "last_error": visible_error,
        })

    db.commit()
    if not all_regions:
        return results[0]
    pending = any(item["status"] == "pending" for item in results)
    errors = [item["last_error"] for item in results if item["last_error"]]
    return {
        "location": "все города",
        "status": "error" if errors else ("pending" if pending else "complete"),
        "last_error": errors[0] if errors else None,
    }


def _apply_filters(
    query,
    property_type: str | None,
    deal_type: str | None,
    city: str | None,
    district: str | None,
    min_price: float | None,
    max_price: float | None,
    min_area: float | None,
    max_area: float | None,
    rooms: int | None,
    private_owner_only: bool,
    *,
    floor_min: int | None = None,
    floor_max: int | None = None,
    floors_min: int | None = None,
    floors_max: int | None = None,
    build_year_min: int | None = None,
    build_year_max: int | None = None,
    land_area_min: float | None = None,
    land_area_max: float | None = None,
    published_days: int | None = None,
    source: str | None = None,
    region: str | None = None,
    seller_type: str | None = None,
    with_photo: bool = False,
    land_status: str | None = None,
    commercial_type: str | None = None,
    rent_period: str | None = None,
    metro: str | None = None,
    microdistrict: str | None = None,
    exclude_unit_prices: bool = False,
):
    query = query.join(PropertyObject, SourceListing.property_object_id == PropertyObject.id)
    query = query.filter(PropertyObject.merged_into_id.is_(None))
    if property_type:
        query = query.filter(PropertyObject.property_type == property_type)
    if deal_type:
        query = query.filter(SourceListing.deal_type == deal_type)
    if city:
        # A dropdown is an exact locality selector, not a free-text substring search.
        query = query.filter(PropertyObject.city.ilike(city.strip()))
    if district:
        query = query.filter(PropertyObject.district.ilike("%{}%".format(district.strip())))
    if metro:
        query = query.filter(PropertyObject.attributes["metro"].as_string() == metro)
    if microdistrict:
        query = query.filter(PropertyObject.attributes["microdistrict"].as_string() == microdistrict)
    if region:
        # Some feeds omit the administrative prefix (e.g. "Башкортостан" vs
        # "Республика Башкортостан"). Match both the entered form and its base name.
        region_text = region.strip()
        region_base = re.sub(r"^(?:республика|респ\.?)\s+", "", region_text, flags=re.IGNORECASE).strip()
        region_terms = {term for term in (region_text, region_base) if term}
        query = query.filter(or_(*[
            PropertyObject.region.ilike("%{}%".format(term))
            for term in region_terms
        ]))
    if min_price is not None:
        query = query.filter(SourceListing.price >= min_price)
    if max_price is not None:
        query = query.filter(SourceListing.price <= max_price)
    if exclude_unit_prices or min_price is not None or max_price is not None:
        query = query.filter(SourceListing.raw_attributes["price_unit"].as_string().is_(None))
        query = query.filter(
            or_(
                SourceListing.raw_attributes["price_period"].as_string().is_(None),
                SourceListing.raw_attributes["price_period"].as_string() != "в год",
            )
        )
    if min_area is not None:
        query = query.filter(PropertyObject.area_total_m2 >= min_area)
    if max_area is not None:
        query = query.filter(PropertyObject.area_total_m2 <= max_area)
    if rooms is not None:
        query = query.filter(PropertyObject.rooms == rooms)
    if floor_min is not None:
        query = query.filter(PropertyObject.floor >= floor_min)
    if floor_max is not None:
        query = query.filter(PropertyObject.floor <= floor_max)
    if floors_min is not None:
        query = query.filter(PropertyObject.floors_total >= floors_min)
    if floors_max is not None:
        query = query.filter(PropertyObject.floors_total <= floors_max)
    if build_year_min is not None:
        query = query.filter(PropertyObject.year_built >= build_year_min)
    if build_year_max is not None:
        query = query.filter(PropertyObject.year_built <= build_year_max)
    if land_area_min is not None:
        query = query.filter(PropertyObject.land_area_sotka >= land_area_min)
    if land_area_max is not None:
        query = query.filter(PropertyObject.land_area_sotka <= land_area_max)
    if published_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=published_days)
        query = query.filter(func.coalesce(SourceListing.source_published_at, SourceListing.first_seen_at) >= cutoff)
    if source:
        query = query.filter(SourceListing.source == source)
    if with_photo:
        dialect = query.session.get_bind().dialect.name
        photo_count = func.jsonb_array_length(SourceListing.photo_refs) if dialect == "postgresql" else func.json_array_length(SourceListing.photo_refs)
        query = query.filter(photo_count > 0)
    if land_status:
        query = query.filter(PropertyObject.attributes["land_status"].as_string() == land_status)
    if commercial_type:
        query = query.filter(cast(PropertyObject.attributes["commercial_types"], String).ilike("%{}%".format(commercial_type)))
    if rent_period:
        query = query.filter(SourceListing.raw_attributes["rent_period"].as_string() == rent_period)
    if private_owner_only or seller_type:
        query = query.outerjoin(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
        if private_owner_only:
            query = query.filter(
                SellerEntity.seller_type == "private_owner",
                SellerEntity.needs_review.is_(False),
            )
        elif seller_type:
            mapped_seller = {"private": "private_owner", "agency": "agency", "developer": "developer"}.get(seller_type, seller_type)
            query = query.filter(SellerEntity.seller_type == mapped_seller)
    return query


PRODUCT_HTML = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cobalt Realty — недвижимость нового уровня</title>
<style>
:root{--ink:#17243d;--muted:#718096;--blue:#2763e8;--line:#e6ebf2;--paper:#f5f7fb}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 Inter,system-ui,sans-serif}
a{color:inherit;text-decoration:none}button,input,select{font:inherit}.top{background:#101c36;color:white}
.nav{max-width:1180px;margin:auto;padding:17px 22px;display:flex;align-items:center;gap:26px}
.brand{font-weight:850;font-size:19px;letter-spacing:-.4px}.mark{display:inline-grid;place-items:center;width:34px;height:34px;border-radius:11px;background:linear-gradient(135deg,#29c2cc,#4778f2);margin-right:9px}
.links{display:flex;align-items:center;gap:20px;margin-left:auto;color:#d4deef;font-size:14px}.navbtn{border:1px solid #53617b;border-radius:10px;padding:8px 14px}.wrap{max-width:1180px;margin:auto;padding:0 22px}
.hero{background:radial-gradient(ellipse at 80% 10%,#293f76,transparent 42%),linear-gradient(120deg,#101c36,#182c55);color:white;padding:58px 0 64px}
.hero h1{font-size:clamp(34px,5vw,52px);line-height:1.07;letter-spacing:-1.9px;max-width:680px;margin:0 0 16px}
.hero p{color:#c4d2e8;max-width:640px;margin:0 0 28px;font-size:17px}
.search{display:grid;grid-template-columns:1.3fr 1fr 1fr auto;gap:10px;background:white;padding:10px;border-radius:15px;max-width:920px}
.search input,.search select{min-width:0;border:1px solid var(--line);border-radius:9px;padding:12px;color:var(--ink);background:white}
.btn{border:0;border-radius:10px;background:var(--blue);color:white;padding:11px 18px;font-weight:700;cursor:pointer}
.section{padding:36px 0 70px}.heading{display:flex;align-items:end;justify-content:space-between;margin-bottom:20px}
h2{margin:0;font-size:26px;letter-spacing:-.7px}.muted{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
.card{background:white;border:1px solid #e8edf4;border-radius:15px;overflow:hidden}.cover{height:205px;background:linear-gradient(135deg,#e1e9f5,#f3f6fa);overflow:hidden}
.cover img{width:100%;height:100%;object-fit:cover}.body{padding:16px}.price{font-size:22px;font-weight:800}.title{font-weight:650;margin:3px 0}.spec{font-size:12px;color:#5d6b80;padding-top:12px;border-top:1px solid #edf0f5}
.empty{grid-column:1/-1;background:white;border:1px dashed #cbd5e1;border-radius:15px;padding:38px;text-align:center}.page{min-height:65vh;padding:38px 0 70px}
.panel{background:white;border:1px solid var(--line);border-radius:16px;padding:24px;max-width:650px;margin:24px auto}
.field{display:grid;gap:6px;margin:14px 0}.field label{font-size:13px;font-weight:650}.field input{border:1px solid #dce3ed;border-radius:9px;padding:12px}
.key{padding:14px 0;border-bottom:1px solid var(--line)}.detailgrid{display:grid;grid-template-columns:1.2fr .8fr;gap:24px}.detailphoto{width:100%;height:400px;object-fit:cover;background:#e5ebf3;border-radius:14px}.detailfacts{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-top:18px}.fact{background:#f5f7fb;padding:12px;border-radius:10px}.fact small{display:block;color:var(--muted);font-size:12px}.fact b{font-size:15px}.badge{font-size:11px;padding:4px 8px;border-radius:20px;background:#eaf8f1;color:#087b52}.badge.off{background:#f0f2f5;color:#687487}.error{color:#b42318;background:#fff2f0;padding:10px 12px;border-radius:9px;margin:12px 0}.success{color:#087b52;background:#edfcf5;padding:11px 13px;border-radius:9px;margin:12px 0;overflow-wrap:anywhere}.btn.ghost{background:#f0f3f8;color:#35445d}.notice{font-size:13px;color:var(--muted)}
.footer{border-top:1px solid var(--line);padding:24px 0;color:var(--muted);font-size:13px}.hidden{display:none}
.filter-box{background:white;color:var(--ink);padding:16px;border-radius:16px;max-width:980px;box-shadow:0 16px 40px rgba(4,16,38,.22)}
.filter-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:11px}
.filter-field{display:grid;gap:6px;color:#526078;font-size:12px;font-weight:700}
.filter-field input,.filter-field select{width:100%;min-width:0;border:1px solid #dfe5ee;border-radius:9px;padding:11px 12px;color:var(--ink);background:#fff;font-size:14px}
.advanced-filter-group{margin-top:13px;border-top:1px solid #edf0f5;padding-top:10px}
.advanced-filter-group summary{cursor:pointer;color:#34445f;font-size:13px;font-weight:700;user-select:none;padding:5px 0}
.advanced-filter-grid{margin-top:10px}
.filter-bottom{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-top:14px}
.toggle{display:flex;align-items:center;gap:9px;color:#526078;font-size:13px}.toggle input{width:17px;height:17px;accent-color:var(--blue)}
.filter-actions,.saved-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.btn.ghost{background:#edf2fa;color:#35445d}.text-btn{background:transparent;color:#53627b;padding:9px 10px}
.load-more-wrap{text-align:center;padding:24px 0}.saved-search{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:15px 0;border-bottom:1px solid var(--line)}
.saved-search:last-child{border-bottom:0}.saved-actions .btn{font-size:13px;padding:8px 12px}
.detail-panel{max-width:none}.detail-gallery{display:grid;gap:10px}.gallery-main{position:relative}
.location-card{margin-top:20px;padding:16px;border:1px solid var(--line);border-radius:13px;background:#fbfcfe}
.location-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:12px}
.location-heading h3{margin:0;font-size:16px}.location-heading p{margin:4px 0 0;font-size:13px}
.location-approx{flex:0 0 auto;padding:4px 8px;border-radius:20px;background:#eef2f8;color:#526078;font-size:11px;font-weight:700}
.location-map{display:block;width:100%;height:310px;border:0;border-radius:10px;background:#e6ecf4}
.location-footer{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;padding-top:10px;font-size:11px;color:var(--muted)}
.location-footer a{color:var(--blue);font-weight:650}
@media(max-width:580px){.location-map{height:240px}.location-card{padding:13px}.location-footer{gap:7px 11px}}
.detailphoto{display:block;width:100%;height:440px;object-fit:cover;background:#e6ecf4;border-radius:14px}
.photo-counter{position:absolute;right:13px;bottom:13px;padding:5px 10px;border-radius:20px;background:rgba(16,28,54,.78);color:#fff;font-size:12px}
.card-badges{position:absolute;left:11px;right:11px;top:11px;display:flex;gap:6px;flex-wrap:wrap;pointer-events:none}
.listing-badge{display:inline-flex;align-items:center;padding:5px 9px;border-radius:30px;font-size:10px;font-weight:750;box-shadow:0 2px 8px rgba(16,28,54,.12);backdrop-filter:blur(8px)}
.seller-confirmed{background:rgba(231,247,239,.96);color:#087b52}
.seller-neutral{background:rgba(255,255,255,.94);color:#526078}
.photo-count-badge{background:rgba(16,28,54,.78);color:white;margin-left:auto}
.photo-thumbs{display:flex;gap:9px;overflow-x:auto;padding:2px 1px 8px}
.photo-thumb{width:82px;height:66px;flex:0 0 82px;padding:0;border:2px solid transparent;border-radius:9px;overflow:hidden;background:#e6ecf4;cursor:pointer}
.photo-thumb.active{border-color:var(--blue)}.photo-thumb img{width:100%;height:100%;object-fit:cover}
.no-photo{display:grid;place-items:center;padding:24px;color:var(--muted);font-size:14px;text-align:center}
.seller-card,.history-card{margin-top:20px;padding:16px;border:1px solid var(--line);border-radius:13px;background:#fbfcfe}
.seller-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.seller-heading h3,.history-card h3{margin:0;font-size:16px}
.seller-name{font-weight:750;font-size:18px;margin-top:12px}.seller-meta{font-size:13px;color:var(--muted);margin-top:5px}
.seller-pill{font-size:11px;font-weight:700;border-radius:30px;padding:5px 9px;white-space:nowrap}
.seller-pill.verified{background:#e7f7ef;color:#087b52}.seller-pill.pending{background:#fff5df;color:#946200}
.history-row{display:flex;align-items:center;justify-content:space-between;gap:12px;border-top:1px solid var(--line);padding:9px 0;font-size:13px}
.history-row:first-of-type{margin-top:10px}.history-row span{color:var(--muted)}.description-text{white-space:pre-line}
.partner-feed-wrap{max-width:1120px}.feed-create{max-width:none;margin:18px 0 24px}
.feed-create-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.feed-sources{display:flex;flex-wrap:wrap;gap:8px 14px;padding:12px 0}
.feed-source{display:flex;align-items:center;gap:7px;font-size:13px;color:#42516a}
.feed-source input{accent-color:var(--blue)}.feed-hint{font-size:12px;color:var(--muted);max-width:850px}
.feed-list{display:grid;gap:16px}.feed-card{background:#fff;border:1px solid var(--line);border-radius:15px;padding:20px}
.feed-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px}.feed-head h2{font-size:19px;margin:0}
.feed-meta{color:var(--muted);font-size:12px;margin-top:4px}.feed-chips{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
.feed-chip{padding:4px 8px;border-radius:20px;background:#eef2f8;color:#40516d;font-size:11px}
.feed-status{padding:5px 9px;border-radius:20px;background:#eef2f8;color:#40516d;font-size:11px;font-weight:700;white-space:nowrap}
.feed-status.succeeded{background:#e8f7ef;color:#087b52}.feed-status.partial{background:#fff5e6;color:#9a5c00}.feed-status.failed{background:#fff0ee;color:#b42318}
.feed-stats{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:12px;color:var(--muted);margin:12px 0}
.feed-actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
.feed-import{border-top:1px solid var(--line);padding-top:14px;margin-top:14px}
.feed-import textarea{width:100%;min-height:145px;border:1px solid #dfe5ee;border-radius:10px;padding:12px;font:12px/1.5 ui-monospace,monospace;resize:vertical}
.feed-import button{margin-top:9px}.feed-run-result{font-size:12px;margin-top:10px}
.feed-history{border-top:1px solid var(--line);margin-top:14px;padding-top:12px}
.feed-history-row{padding:10px 0;border-bottom:1px solid #edf0f5;font-size:12px}
.feed-history-errors{color:#b42318;margin:5px 0 0;padding-left:17px}
@media(max-width:680px){.feed-create-grid{grid-template-columns:1fr}.feed-head{flex-direction:column}.feed-card{padding:15px}}
.property-merge-wrap{max-width:1120px}.merge-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:16px 0}
.merge-side{background:#fbfcfe;border:1px solid var(--line);border-radius:13px;padding:16px;min-width:0}
.merge-side h3{margin:0 0 12px;font-size:16px}.merge-facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.merge-fact{background:#f1f4f9;border-radius:9px;padding:9px;min-width:0}.merge-fact span{display:block;color:var(--muted);font-size:11px}.merge-fact b{display:block;font-size:13px;overflow-wrap:anywhere}
.merge-choice{display:flex;align-items:flex-start;gap:8px;margin-top:12px;font-size:13px;font-weight:700;cursor:pointer}
.merge-form{border-top:1px solid var(--line);padding-top:14px;display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:end}
.merge-form .merge-note{grid-column:1/-1}.merge-form textarea{border:1px solid #dfe5ee;border-radius:9px;padding:11px 12px;font:inherit;resize:vertical}
.merge-form button{justify-self:start}.merge-history{margin-top:30px;background:white;border:1px solid var(--line);border-radius:14px;padding:18px}
.merge-history-row{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--line);font-size:12px}
.merge-status{font-size:12px;color:var(--muted)}.merge-match{font-size:12px;color:var(--muted);margin:6px 0}
@media(max-width:700px){.merge-pair{grid-template-columns:1fr}.merge-form{grid-template-columns:1fr}.merge-form .merge-note{grid-column:auto}.merge-history-row{flex-direction:column}}
.moderation-wrap{max-width:980px}.moderation-summary{display:flex;align-items:baseline;gap:10px;padding:14px 18px;background:#eef3fb;border-radius:12px;margin:18px 0 22px}
.moderation-summary b{font-size:26px}.moderation-summary span{font-size:13px;color:var(--muted)}
.moderation-list{display:grid;gap:16px}.review-card{padding:20px;background:white;border:1px solid var(--line);border-radius:15px}
.review-card-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}.review-card-head h2{font-size:20px;margin:0}
.review-card-head p{margin:4px 0 0;font-size:13px}.review-metrics{display:flex;flex-wrap:wrap;gap:8px 18px;margin:15px 0;font-size:12px;color:var(--muted)}
.review-reasons{padding:12px 14px;background:#f6f8fb;border-radius:10px;font-size:13px}.review-reasons ul{margin:6px 0 0;padding-left:18px}
.review-form{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:16px;align-items:end}
.review-form .review-note{grid-column:1/-1}.review-form .review-note textarea{border:1px solid #dfe5ee;border-radius:9px;padding:11px 12px;font:inherit;resize:vertical}
.review-form button{justify-self:start}.review-status{font-size:12px}
@media(max-width:580px){.review-form{grid-template-columns:1fr}.review-form .review-note{grid-column:auto}.review-card-head{flex-direction:column}}
@media(max-width:850px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.search{grid-template-columns:1fr 1fr}.filter-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.detailgrid{grid-template-columns:1fr}}
@media(max-width:580px){.nav{padding:14px 16px}.links{gap:10px;font-size:12px}.wrap{padding:0 16px}.hero{padding:42px 0}.search,.grid,.filter-grid{grid-template-columns:1fr}.cover{height:220px}.filter-bottom{align-items:flex-start;flex-direction:column}.filter-actions{width:100%}.filter-actions .btn{flex:1}.saved-search{align-items:flex-start;flex-direction:column;width:100%}}
</style><link rel="stylesheet" href="/static/luxury.css?v=6"></head>
<body><header class="top"><nav class="nav"><a class="brand" href="/"><span class="mark">C</span>COBALT REALTY</a>
<div class="links"><a href="/">Каталог</a><a href="/docs">API</a><a href="/dashboard">Кабинет</a><a href="/moderation">Модерация</a><a href="/moderation/properties">Дубли объектов</a><a href="/moderation/feeds">Партнёрские ленты</a><a id="auth" class="navbtn" href="/login">Войти</a><a id="registerNav" class="nav-cta" href="/register">Регистрация</a></div></nav></header>
<main id="root"></main><footer class="footer"><div class="wrap">© Cobalt Realty · Каталог недвижимости и API для интеграций</div></footer>
<script src="/static/product.js?v=0.3.37"></script></body></html>"""




def _location_key(value: str | None) -> str:
    normalized = re.sub(r"\s+", " ", (value or "").casefold().replace("ё", "е")).strip()
    return re.sub(r"^(?:республика|респ\.?)\s+", "", normalized).strip()


def register_web_routes(app: FastAPI) -> None:
    app.mount(
        "/static",
        StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
        name="static",
    )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/login", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/register", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/admin/login", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/moderation", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/moderation/properties", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/moderation/feeds", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/listing/{listing_id}", response_class=HTMLResponse, include_in_schema=False)
    def product_page() -> HTMLResponse:
        return HTMLResponse(PRODUCT_HTML)

    @app.post("/api/v1/account/register", tags=["accounts"])
    def register_account(
        payload: RegistrationPayload,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ) -> dict:
        email = payload.email.strip().lower()
        display_name = payload.display_name.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(status_code=422, detail="Укажите корректный e-mail.")
        if len(display_name) < 2:
            raise HTTPException(status_code=422, detail="Имя должно содержать минимум два символа.")
        attempt_key = _login_attempt_key(email, request)
        _enforce_login_limit(db, attempt_key)
        if db.query(WebUser.id).filter(func.lower(WebUser.email) == email).first():
            _record_failed_login(db, attempt_key)
            raise HTTPException(status_code=409, detail="Аккаунт с таким e-mail уже существует. Войдите в него.")
        user = WebUser(
            email=email,
            display_name=display_name,
            password_hash=_password_hash(payload.password),
            is_active=True,
            is_admin=False,
        )
        raw = secrets.token_urlsafe(48)
        try:
            db.add(user)
            db.flush()
            db.add(DeveloperSession(
                user_id=user.id, token_hash=_token_hash(raw), expires_at=_now() + SESSION_TTL
            ))
            db.commit()
            db.refresh(user)
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="Аккаунт с таким e-mail уже существует. Войдите в него.") from exc
        response.set_cookie(
            SESSION_COOKIE, raw, max_age=int(SESSION_TTL.total_seconds()),
            httponly=True, secure=request.url.scheme == "https",
            samesite="strict", path="/",
        )
        return {"user": _public_user(user)}

    @app.post("/api/v1/account/login", tags=["accounts"])
    def login_account(
        payload: LoginPayload,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ) -> dict:
        email = payload.email.strip().lower()
        attempt_key = _login_attempt_key(email, request)
        _enforce_login_limit(db, attempt_key)
        user = db.query(WebUser).filter(func.lower(WebUser.email) == email).one_or_none()
        if user is None or not user.is_active or not _verify_password(payload.password, user.password_hash):
            _record_failed_login(db, attempt_key)
            raise HTTPException(status_code=401, detail="Неверный e-mail или пароль.")
        if user.is_admin:
            _record_failed_login(db, attempt_key)
            raise HTTPException(status_code=403, detail="Это аккаунт администратора. Войдите через отдельную страницу администратора.")
        # A successful sign-in clears this client's previous failures for this account.
        db.query(LoginAttempt).filter(
            LoginAttempt.key_hash == attempt_key
        ).delete(synchronize_session=False)
        raw = secrets.token_urlsafe(48)
        db.add(DeveloperSession(
            user_id=user.id, token_hash=_token_hash(raw), expires_at=_now() + SESSION_TTL
        ))
        db.commit()
        response.set_cookie(
            SESSION_COOKIE, raw, max_age=int(SESSION_TTL.total_seconds()),
            httponly=True, secure=request.url.scheme == "https",
            samesite="strict", path="/",
        )
        return {"user": _public_user(user)}


    @app.post("/api/v1/admin/login", tags=["admin authentication"])
    def login_admin(
        payload: AdminLoginPayload,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ) -> dict:
        identifier = (payload.login or "").strip() or (payload.email or "").strip()
        normalized_identifier = identifier.casefold()
        attempt_key = _login_attempt_key(normalized_identifier, request)
        _enforce_login_limit(db, attempt_key)

        # Keep older email-based accounts working. Older registration flows may
        # have stored the chosen login in the email's local part instead.
        user = db.query(WebUser).filter(
            func.lower(WebUser.email) == normalized_identifier
        ).one_or_none()
        if user is None:
            active_admins = db.query(WebUser).filter(
                WebUser.is_admin.is_(True),
                WebUser.is_active.is_(True),
            ).all()
            matching_admins = [
                candidate for candidate in active_admins
                if candidate.display_name.strip().casefold() == normalized_identifier
                or candidate.email.partition("@")[0].strip().casefold() == normalized_identifier
            ]
            user = matching_admins[0] if len(matching_admins) == 1 else None

        if user is None or not user.is_active or not user.is_admin or not _verify_password(payload.password, user.password_hash):
            _record_failed_login(db, attempt_key)
            raise HTTPException(status_code=401, detail="Неверный логин или пароль администратора.")
        db.query(LoginAttempt).filter(LoginAttempt.key_hash == attempt_key).delete(synchronize_session=False)
        raw = secrets.token_urlsafe(48)
        db.add(DeveloperSession(
            user_id=user.id,
            token_hash=_token_hash(raw),
            expires_at=_now() + SESSION_TTL,
        ))
        db.commit()
        response.set_cookie(
            SESSION_COOKIE, raw, max_age=int(SESSION_TTL.total_seconds()),
            httponly=True, secure=request.url.scheme == "https",
            samesite="strict", path="/",
        )
        return {"user": _public_user(user), "admin": True}

    @app.post("/api/v1/account/logout", tags=["accounts"])
    def logout_account(
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ) -> dict:
        raw = request.cookies.get(SESSION_COOKIE)
        if raw:
            session = db.query(DeveloperSession).filter(
                DeveloperSession.token_hash == _token_hash(raw)
            ).one_or_none()
            if session and session.revoked_at is None:
                session.revoked_at = _now()
                db.commit()
        response.delete_cookie(
            SESSION_COOKIE, path="/", httponly=True, samesite="strict"
        )
        return {"status": "logged_out"}

    @app.post("/api/v1/moderation/session", tags=["seller moderation"])
    def moderator_login(
        payload: ModeratorLoginPayload,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ) -> dict:
        secret = os.getenv("API_ADMIN_KEY")
        if not secret:
            raise HTTPException(
                status_code=503,
                detail="Seller moderation is disabled until API_ADMIN_KEY is configured.",
            )
        attempt_key = _login_attempt_key("api-admin-key", request)
        _enforce_login_limit(db, attempt_key)
        if not hmac.compare_digest(payload.admin_key, secret):
            _record_failed_login(db, attempt_key)
            raise HTTPException(status_code=401, detail="Invalid administrator key.")
        _clear_failed_login(db, attempt_key)
        response.set_cookie(
            MODERATOR_COOKIE,
            _moderator_token(secret),
            max_age=int(MODERATOR_TTL.total_seconds()),
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/",
        )
        return {"authenticated": True, "expires_in": int(MODERATOR_TTL.total_seconds())}

    @app.get("/api/v1/moderation/session", tags=["seller moderation"])
    def moderator_session(_: None = Depends(require_moderator_session)) -> dict:
        return {"authenticated": True, "expires_in": int(MODERATOR_TTL.total_seconds())}

    @app.delete("/api/v1/moderation/session", tags=["seller moderation"])
    def moderator_logout(response: Response) -> dict:
        response.delete_cookie(
            MODERATOR_COOKIE,
            path="/",
            httponly=True,
            samesite="strict",
        )
        return {"authenticated": False}

    @app.get("/api/v1/moderation/sellers", tags=["seller moderation"])
    def moderation_seller_queue(
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict:
        pending = (
            db.query(SellerEntity)
            .filter(
                SellerEntity.needs_review.is_(True),
                SellerEntity.manual_seller_type.is_(None),
            )
            .order_by(SellerEntity.last_seen_at.desc())
        )
        total = pending.count()
        sellers = pending.limit(limit).all()
        items = []
        for seller in sellers:
            activity = (
                db.query(SellerActivitySnapshot)
                .filter(SellerActivitySnapshot.seller_entity_id == seller.id)
                .order_by(SellerActivitySnapshot.measured_at.desc())
                .first()
            )
            items.append({
                "seller": seller_to_dict(seller),
                "unique_properties_30d": activity.unique_properties if activity else 0,
                "unique_addresses_30d": activity.unique_addresses if activity else 0,
                "unique_regions_30d": activity.unique_regions if activity else 0,
                "last_seen_at": seller.last_seen_at,
            })
        return {"items": items, "total": total, "limit": limit}

    @app.patch("/api/v1/moderation/sellers/{seller_id}", tags=["seller moderation"])
    def moderation_review_seller(
        seller_id: UUID,
        payload: ModeratorReviewPayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        seller = db.get(SellerEntity, seller_id)
        if seller is None:
            raise HTTPException(status_code=404, detail="Seller not found.")
        reviewed = save_seller_review(
            db,
            seller,
            payload.seller_type,
            payload.reviewed_by,
            payload.note,
        )
        return seller_to_dict(reviewed)

    @app.get("/api/v1/moderation/feeds", tags=["partner feeds"])
    def moderation_list_partner_feeds(
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict:
        feeds = (
            db.query(PartnerFeed)
            .order_by(PartnerFeed.created_at.desc(), PartnerFeed.id.desc())
            .limit(limit)
            .all()
        )
        items = []
        for feed in feeds:
            item = _partner_feed_item(feed)
            latest = (
                db.query(PartnerFeedIngestionRun)
                .filter(PartnerFeedIngestionRun.feed_id == feed.id)
                .order_by(PartnerFeedIngestionRun.started_at.desc(), PartnerFeedIngestionRun.id.desc())
                .first()
            )
            item["latest_run"] = _partner_feed_run_item(latest) if latest else None
            items.append(item)
        return {"items": items, "total": len(items), "limit": limit}

    @app.post("/api/v1/moderation/feeds", tags=["partner feeds"])
    def moderation_create_partner_feed(
        payload: PartnerFeedCreatePayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        name = payload.name.strip()
        # SQLite's built-in lower() is ASCII-only, so it does not normalize
        # Cyrillic partner names consistently with PostgreSQL/Python.
        existing_names = db.query(PartnerFeed.name).all()
        existing = next(
            (stored_name for (stored_name,) in existing_names
             if stored_name.casefold() == name.casefold()),
            None,
        )
        if existing is not None:
            raise HTTPException(status_code=409, detail="A partner feed with this name already exists.")
        feed = PartnerFeed(
            name=name,
            partner_name=payload.partner_name.strip(),
            source_keys=payload.source_keys,
            authorization_reference=payload.authorization_reference.strip(),
        )
        db.add(feed)
        db.commit()
        db.refresh(feed)
        return {"item": _partner_feed_item(feed)}

    @app.patch("/api/v1/moderation/feeds/{feed_id}", tags=["partner feeds"])
    def moderation_update_partner_feed(
        feed_id: UUID,
        payload: PartnerFeedUpdatePayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        feed = db.get(PartnerFeed, feed_id)
        if feed is None:
            raise HTTPException(status_code=404, detail="Partner feed not found.")
        feed.is_active = payload.is_active
        feed.updated_at = _now()
        db.commit()
        db.refresh(feed)
        return {"item": _partner_feed_item(feed)}

    @app.get("/api/v1/moderation/feeds/{feed_id}/runs", tags=["partner feeds"])
    def moderation_list_partner_feed_runs(
        feed_id: UUID,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> dict:
        feed = db.get(PartnerFeed, feed_id)
        if feed is None:
            raise HTTPException(status_code=404, detail="Partner feed not found.")
        runs = (
            db.query(PartnerFeedIngestionRun)
            .filter(PartnerFeedIngestionRun.feed_id == feed.id)
            .order_by(PartnerFeedIngestionRun.started_at.desc(), PartnerFeedIngestionRun.id.desc())
            .limit(limit)
            .all()
        )
        return {"items": [_partner_feed_run_item(run) for run in runs], "limit": limit}

    @app.post("/api/v1/moderation/feeds/{feed_id}/runs", tags=["partner feeds"])
    def moderation_ingest_partner_feed(
        feed_id: UUID,
        payload: ListingBatchRequest,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        feed = db.get(PartnerFeed, feed_id)
        if feed is None:
            raise HTTPException(status_code=404, detail="Partner feed not found.")
        if not feed.is_active:
            raise HTTPException(status_code=409, detail="This partner feed is disabled.")
        allowed_sources = set(feed.source_keys or [])
        started = _now()
        run = PartnerFeedIngestionRun(
            feed_id=feed.id,
            status="running",
            total_items=len(payload.items),
            started_at=started,
        )
        feed.last_run_at = started
        feed.last_status = "running"
        feed.last_error = None
        db.add(run)
        db.commit()
        db.refresh(run)

        created_count = 0
        updated_count = 0
        rejected_count = 0
        errors = []

        for index, item in enumerate(payload.items):
            if item.source not in allowed_sources:
                rejected_count += 1
                if len(errors) < 50:
                    errors.append({
                        "index": index,
                        "source": item.source,
                        "error": "Source is not approved for this partner feed.",
                    })
                continue
            try:
                existing = (
                    db.query(SourceListing)
                    .filter(
                        SourceListing.source == item.source,
                        SourceListing.source_listing_id == item.source_listing_id,
                    )
                    .one_or_none()
                )
                create_or_update_listing(db, item)
                if existing is None:
                    created_count += 1
                else:
                    updated_count += 1
            except Exception:
                db.rollback()
                rejected_count += 1
                if len(errors) < 50:
                    errors.append({
                        "index": index,
                        "source": item.source,
                        "error": "Listing could not be processed; check the normalized fields and source ID.",
                    })
                # The per-listing upsert commits independently. Reload the persisted
                # run/feed rows after rollback before updating the final summary.
                db.expire_all()

        run = db.get(PartnerFeedIngestionRun, run.id)
        feed = db.get(PartnerFeed, feed_id)
        completed = _now()
        run.created_count = created_count
        run.updated_count = updated_count
        run.rejected_count = rejected_count
        run.errors = errors
        run.completed_at = completed
        if rejected_count == 0:
            run.status = "succeeded"
        elif created_count + updated_count:
            run.status = "partial"
        else:
            run.status = "failed"
        feed.last_run_at = completed
        feed.last_status = run.status
        if created_count + updated_count:
            feed.last_success_at = completed
        feed.last_error = (
            f"{rejected_count} of {len(payload.items)} item(s) were rejected."
            if rejected_count else None
        )
        feed.updated_at = completed
        db.commit()
        db.refresh(run)
        db.refresh(feed)
        return {"run": _partner_feed_run_item(run), "feed": _partner_feed_item(feed)}

    @app.post("/api/v1/moderation/feeds/{feed_id}/runs/yrl/preview", tags=["partner feeds"])
    def moderation_preview_partner_yrl_feed(
        feed_id: UUID,
        payload: PartnerYRLImportPayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        """Validate a partner YRL file without writing a run or listing."""
        feed = db.get(PartnerFeed, feed_id)
        if feed is None:
            raise HTTPException(status_code=404, detail="Partner feed not found.")
        if not feed.is_active:
            raise HTTPException(status_code=409, detail="This partner feed is disabled.")
        if payload.source not in set(feed.source_keys or []):
            raise HTTPException(status_code=409, detail="This source is not approved for this partner feed.")

        try:
            parsed = parse_yrl_feed(payload.xml, payload.source)
        except YRLFeedError as exc:
            return {
                "valid": False,
                "total_offers": 0,
                "valid_count": 0,
                "rejected_count": 1,
                "items": [],
                "errors": [{"index": 0, "source": payload.source, "error": str(exc)[:240]}],
            }

        preview_items = []
        for item in parsed.items[:10]:
            preview_items.append({
                "source_listing_id": item.source_listing_id,
                "property_type": item.property_type.value,
                "deal_type": item.deal_type.value,
                "price": item.price,
                "currency": item.currency,
                "city": item.city,
                "district": item.district,
                "street": item.street,
                "house_number": item.house_number,
                "unit_number": item.unit_number,
                "area_total_m2": item.area_total_m2,
                "rooms": item.rooms,
                "photo_count": len(item.photos),
            })
        return {
            "valid": bool(parsed.items),
            "total_offers": parsed.total_offers,
            "valid_count": len(parsed.items),
            "rejected_count": len(parsed.errors),
            "items": preview_items,
            "errors": parsed.errors[:50],
        }
    @app.post("/api/v1/moderation/feeds/{feed_id}/runs/yrl", tags=["partner feeds"])
    def moderation_ingest_partner_yrl_feed(
        feed_id: UUID,
        payload: PartnerYRLImportPayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        feed = db.get(PartnerFeed, feed_id)
        if feed is None:
            raise HTTPException(status_code=404, detail="Partner feed not found.")
        if not feed.is_active:
            raise HTTPException(status_code=409, detail="This partner feed is disabled.")
        if payload.source not in set(feed.source_keys or []):
            raise HTTPException(status_code=409, detail="This source is not approved for this partner feed.")

        try:
            parsed = parse_yrl_feed(payload.xml, payload.source)
        except YRLFeedError as exc:
            completed = _now()
            message = str(exc)[:240]
            run = PartnerFeedIngestionRun(
                feed_id=feed.id,
                status="failed",
                total_items=1,
                rejected_count=1,
                errors=[{"index": 0, "source": payload.source, "error": message}],
                started_at=completed,
                completed_at=completed,
            )
            feed.last_run_at = completed
            feed.last_status = "failed"
            feed.last_error = message
            feed.updated_at = completed
            db.add(run)
            db.commit()
            db.refresh(run)
            db.refresh(feed)
            return {"run": _partner_feed_run_item(run), "feed": _partner_feed_item(feed)}

        if not parsed.items:
            completed = _now()
            errors = parsed.errors[:50] or [{
                "index": 0,
                "source": payload.source,
                "error": "The YRL feed contained no valid offers.",
            }]
            run = PartnerFeedIngestionRun(
                feed_id=feed.id,
                status="failed",
                total_items=parsed.total_offers,
                rejected_count=parsed.total_offers,
                errors=errors,
                started_at=completed,
                completed_at=completed,
            )
            feed.last_run_at = completed
            feed.last_status = "failed"
            feed.last_error = f"{parsed.total_offers} of {parsed.total_offers} YRL offer(s) were rejected."
            feed.updated_at = completed
            db.add(run)
            db.commit()
            db.refresh(run)
            db.refresh(feed)
            return {"run": _partner_feed_run_item(run), "feed": _partner_feed_item(feed)}

        # Namespace upstream internal IDs by partner feed. Retain the original
        # ID and feed reference as raw attributes for traceability.
        feed_prefix = feed.id.hex[:16]
        normalized_items = []
        for item in parsed.items:
            original_id = item.source_listing_id or ""
            digest = hashlib.sha256(original_id.encode("utf-8")).hexdigest()[:32]
            partner_scoped_id = f"pf_{feed_prefix}_{digest}"
            attributes = item.attributes.model_copy(update={
                "partner_feed_id": str(feed.id),
                "partner_internal_id": original_id,
            })
            normalized_items.append(item.model_copy(update={
                "source_listing_id": partner_scoped_id,
                "attributes": attributes,
            }))

        imported = moderation_ingest_partner_feed(
            feed_id,
            ListingBatchRequest(items=normalized_items),
            None,
            db,
        )
        run = db.get(PartnerFeedIngestionRun, imported["run"]["id"])
        feed = db.get(PartnerFeed, feed_id)
        if parsed.errors:
            run.errors = (run.errors or []) + parsed.errors[:max(0, 50 - len(run.errors or []))]
            run.rejected_count += len(parsed.errors)
            run.total_items = parsed.total_offers
            run.status = "partial" if run.created_count + run.updated_count else "failed"
            feed.last_status = run.status
            feed.last_error = f"{run.rejected_count} of {run.total_items} YRL offer(s) were rejected."
            feed.updated_at = _now()
            db.commit()
            db.refresh(run)
            db.refresh(feed)
        return {
            "run": _partner_feed_run_item(run),
            "feed": _partner_feed_item(feed),
            "parser_errors": len(parsed.errors),
        }

    @app.get("/api/v1/moderation/properties/merge-candidates", tags=["property moderation"])
    def moderation_property_merge_candidates(
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict:
        properties = (
            db.query(PropertyObject)
            .filter(PropertyObject.merged_into_id.is_(None))
            .order_by(PropertyObject.updated_at.desc(), PropertyObject.id.desc())
            .limit(5000)
            .all()
        )
        groups: dict[tuple[str, ...], list[PropertyObject]] = {}
        for property_obj in properties:
            identity = _property_merge_identity(property_obj)
            if identity is not None:
                groups.setdefault(identity, []).append(property_obj)

        counts = {}
        property_ids = [item.id for item in properties]
        if property_ids:
            rows = (
                db.query(SourceListing.property_object_id, func.count(SourceListing.id))
                .filter(SourceListing.property_object_id.in_(property_ids))
                .group_by(SourceListing.property_object_id)
                .all()
            )
            counts = {str(property_id): count for property_id, count in rows}

        items = []
        for identity, group in groups.items():
            if len(group) < 2:
                continue
            ordered = sorted(
                group,
                key=lambda item: (item.updated_at, str(item.id)),
                reverse=True,
            )[:10]
            for index, left in enumerate(ordered):
                for right in ordered[index + 1:]:
                    items.append({
                        "left": _property_merge_preview(left, counts.get(str(left.id), 0)),
                        "right": _property_merge_preview(right, counts.get(str(right.id), 0)),
                        "match_type": "cadastral_number" if identity[0] == "land" else "strong_address_and_unit",
                    })
        items.sort(
            key=lambda item: (
                item["left"]["listing_count"] + item["right"]["listing_count"],
                item["left"]["id"],
                item["right"]["id"],
            ),
            reverse=True,
        )
        return {"items": items[:limit], "total": len(items), "limit": limit}

    @app.post("/api/v1/moderation/properties/merge", tags=["property moderation"])
    def moderation_merge_properties(
        payload: PropertyMergePayload,
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
    ) -> dict:
        if payload.canonical_property_id == payload.duplicate_property_id:
            raise HTTPException(status_code=422, detail="Choose two different properties.")
        canonical = db.get(PropertyObject, payload.canonical_property_id)
        duplicate = db.get(PropertyObject, payload.duplicate_property_id)
        if canonical is None or duplicate is None:
            raise HTTPException(status_code=404, detail="Property not found.")
        if canonical.merged_into_id is not None or duplicate.merged_into_id is not None:
            raise HTTPException(status_code=409, detail="A merged property cannot be selected again.")

        canonical_identity = _property_merge_identity(canonical)
        duplicate_identity = _property_merge_identity(duplicate)
        if canonical_identity is None or canonical_identity != duplicate_identity:
            raise HTTPException(
                status_code=409,
                detail="These properties do not share the required exact address and unit identifier.",
            )

        canonical_snapshot = _property_merge_snapshot(canonical)
        duplicate_snapshot = _property_merge_snapshot(duplicate)
        fillable_fields = (
            "region", "city", "district", "street", "house_number", "unit_number",
            "cadastral_number", "address_raw", "latitude", "longitude",
            "area_total_m2", "area_living_m2", "area_kitchen_m2", "land_area_sotka",
            "rooms", "floor", "floors_total", "year_built",
        )
        merged_fields = {}
        for field in fillable_fields:
            if getattr(canonical, field) is None and getattr(duplicate, field) is not None:
                setattr(canonical, field, getattr(duplicate, field))
                merged_fields[field] = getattr(canonical, field)

        canonical_attributes = dict(canonical.attributes or {})
        duplicate_attributes = dict(duplicate.attributes or {})
        merged_attributes = {**duplicate_attributes, **canonical_attributes}
        if merged_attributes != canonical_attributes:
            canonical.attributes = merged_attributes
            merged_fields["attributes"] = {
                "added_keys": sorted(set(merged_attributes) - set(canonical_attributes))
            }

        moved_listing_count = (
            db.query(func.count(SourceListing.id))
            .filter(SourceListing.property_object_id == duplicate.id)
            .scalar()
            or 0
        )
        db.query(SourceListing).filter(
            SourceListing.property_object_id == duplicate.id
        ).update(
            {SourceListing.property_object_id: canonical.id},
            synchronize_session=False,
        )

        # Keep the old row and its unique canonical key as a redirect alias.
        duplicate.merged_into_id = canonical.id
        canonical.updated_at = _now()
        db.add(PropertyMergeAudit(
            canonical_property_id=canonical.id,
            duplicate_property_id=duplicate.id,
            reviewed_by=payload.reviewed_by.strip(),
            note=payload.note.strip() if payload.note else None,
            moved_listing_count=int(moved_listing_count),
            canonical_snapshot=canonical_snapshot,
            duplicate_snapshot=duplicate_snapshot,
            merged_fields=merged_fields,
            merged_at=_now(),
        ))
        db.commit()
        return {
            "status": "merged",
            "canonical_property_id": str(canonical.id),
            "duplicate_property_id": str(duplicate.id),
            "moved_listing_count": int(moved_listing_count),
            "reviewed_by": payload.reviewed_by.strip(),
            "merged_fields": merged_fields,
        }

    @app.get("/api/v1/moderation/properties/merge-history", tags=["property moderation"])
    def moderation_property_merge_history(
        _: None = Depends(require_moderator_session),
        db: Session = Depends(get_db),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict:
        records = (
            db.query(PropertyMergeAudit)
            .order_by(PropertyMergeAudit.merged_at.desc(), PropertyMergeAudit.id.desc())
            .limit(limit)
            .all()
        )
        return {
            "items": [{
                "id": item.id,
                "canonical_property_id": str(item.canonical_property_id),
                "duplicate_property_id": str(item.duplicate_property_id),
                "reviewed_by": item.reviewed_by,
                "note": item.note,
                "moved_listing_count": item.moved_listing_count,
                "merged_at": item.merged_at,
            } for item in records],
            "limit": limit,
        }

    @app.get("/api/v1/account/me", tags=["accounts"])
    def account_me(user: WebUser = Depends(get_current_user)) -> dict:
        return _public_user(user)

    @app.get("/api/v1/account/api-keys", tags=["accounts"])
    def list_api_keys(
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        items = db.query(DeveloperAPIKey).filter(
            DeveloperAPIKey.user_id == user.id
        ).order_by(DeveloperAPIKey.created_at.desc()).all()
        return {"items": [_api_key_item(item) for item in items]}

    @app.get("/api/v1/account/saved-searches", tags=["accounts"])
    def list_saved_searches(
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        items = db.query(SavedSearch).filter(
            SavedSearch.user_id == user.id
        ).order_by(SavedSearch.created_at.desc(), SavedSearch.id.desc()).all()
        return {"items": [_saved_search_item(item) for item in items]}

    @app.post("/api/v1/account/saved-searches", tags=["accounts"])
    def create_saved_search(
        payload: SavedSearchCreatePayload,
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        name = payload.name.strip()
        if len(name) < 2:
            raise HTTPException(status_code=422, detail="Saved search name must contain at least two characters.")
        existing_count = db.query(func.count(SavedSearch.id)).filter(
            SavedSearch.user_id == user.id
        ).scalar() or 0
        if existing_count >= 25:
            raise HTTPException(status_code=409, detail="You can save up to 25 searches.")
        record = SavedSearch(
            user_id=user.id,
            name=name,
            filters=payload.filters.model_dump(exclude_none=True),
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"item": _saved_search_item(record)}

    @app.delete("/api/v1/account/saved-searches/{search_id}", tags=["accounts"])
    def delete_saved_search(
        search_id: UUID,
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        record = db.query(SavedSearch).filter(
            SavedSearch.id == search_id,
            SavedSearch.user_id == user.id,
        ).one_or_none()
        if record is None:
            raise HTTPException(status_code=404, detail="Saved search not found.")
        db.delete(record)
        db.commit()
        return {"status": "deleted", "id": str(record.id)}

    @app.post("/api/v1/account/api-keys", tags=["accounts"])
    def create_api_key(
        payload: APIKeyCreatePayload,
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        raw = "cbr_live_" + secrets.token_urlsafe(32)
        record = DeveloperAPIKey(
            user_id=user.id,
            name=payload.name.strip(),
            key_prefix=raw[:24],
            key_hash=_token_hash(raw),
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"item": _api_key_item(record), "api_key": raw}

    @app.delete("/api/v1/account/api-keys/{key_id}", tags=["accounts"])
    def revoke_api_key(
        key_id: UUID,
        user: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict:
        record = db.query(DeveloperAPIKey).filter(
            DeveloperAPIKey.id == key_id,
            DeveloperAPIKey.user_id == user.id,
        ).one_or_none()
        if record is None:
            raise HTTPException(status_code=404, detail="API key not found.")
        if record.revoked_at is None:
            record.revoked_at = _now()
            db.commit()
        return {"status": "revoked", "id": str(record.id)}

    @app.get("/api/v1/catalog/locations", tags=["web catalog"])
    def catalog_locations(db: Session = Depends(get_db)) -> dict:
        """Return city and region dropdown options from real, already imported property objects."""
        region_rows = (
            db.query(PropertyObject.region, func.count(PropertyObject.id))
            .filter(
                PropertyObject.merged_into_id.is_(None),
                PropertyObject.country_code == "RU",
                PropertyObject.region.isnot(None),
                PropertyObject.region != "",
            )
            .group_by(PropertyObject.region)
            .all()
        )
        city_rows = (
            db.query(PropertyObject.city, PropertyObject.region, func.count(PropertyObject.id))
            .filter(
                PropertyObject.merged_into_id.is_(None),
                PropertyObject.country_code == "RU",
                PropertyObject.city.isnot(None),
                PropertyObject.city != "",
                PropertyObject.region.isnot(None),
                PropertyObject.region != "",
            )
            .group_by(PropertyObject.city, PropertyObject.region)
            .all()
        )

        region_groups: dict[str, dict] = {}
        for region_name, count in region_rows:
            key = _location_key(region_name)
            if not key:
                continue
            group = region_groups.setdefault(key, {"labels": {}, "count": 0})
            group["labels"][region_name] = group["labels"].get(region_name, 0) + int(count or 0)
            group["count"] += int(count or 0)

        canonical_regions = {
            key: max(group["labels"], key=group["labels"].get)
            for key, group in region_groups.items()
        }
        bashkortostan_key = _location_key("Башкортостан")
        if bashkortostan_key not in canonical_regions:
            canonical_regions[bashkortostan_key] = "Башкортостан"
            region_groups[bashkortostan_key] = {"labels": {"Башкортостан": 0}, "count": 0}

        city_groups: dict[tuple[str, str], dict] = {}
        for city_name, region_name, count in city_rows:
            region_key = _location_key(region_name)
            city_key = re.sub(r"\s+", " ", city_name.casefold().replace("ё", "е")).strip()
            if not region_key or not city_key or region_key not in canonical_regions:
                continue
            group = city_groups.setdefault(
                (region_key, city_key), {"labels": {}, "count": 0}
            )
            group["labels"][city_name] = group["labels"].get(city_name, 0) + int(count or 0)
            group["count"] += int(count or 0)

        # Always offer these Bashkortostan cities even before the first
        # Metrapi rows for them have been imported.
        for city_name in ("Ишимбай", "Салават"):
            city_key = re.sub(r"\s+", " ", city_name.casefold().replace("ё", "е")).strip()
            group = city_groups.setdefault(
                (bashkortostan_key, city_key), {"labels": {}, "count": 0}
            )
            group["labels"].setdefault(city_name, 0)

        regions = [
            {"value": canonical_regions[key], "count": int(group["count"])}
            for key, group in region_groups.items()
        ]
        regions.sort(key=lambda item: item["value"].casefold())
        cities = []
        for (region_key, _), group in city_groups.items():
            cities.append({
                "value": max(group["labels"], key=group["labels"].get),
                "region": canonical_regions[region_key],
                "count": int(group["count"]),
            })
        # Ufa is disabled for this catalogue. Do not remove its existing rows
        # from PostgreSQL; simply stop offering it as a new search/import scope.
        cities = [item for item in cities if _location_key(item["value"]) != "уфа"]
        cities.sort(key=lambda item: (item["region"].casefold(), item["value"].casefold()))
        return {"regions": regions, "cities": cities}

    @app.get("/web/listings", tags=["web catalog"], dependencies=[Depends(get_current_user)])
    def web_search(
        property_type: str | None = None,
        deal_type: str | None = None,
        city: str | None = Query(default=None, max_length=120),
        district: str | None = Query(default=None, max_length=120),
        metro: str | None = Query(default=None, max_length=120),
        microdistrict: str | None = Query(default=None, max_length=120),
        region: str | None = Query(default=None, max_length=160),
        min_price: float | None = Query(default=None, gt=0),
        max_price: float | None = Query(default=None, gt=0),
        min_area: float | None = Query(default=None, gt=0),
        max_area: float | None = Query(default=None, gt=0),
        rooms: int | None = Query(default=None, ge=1, le=50),
        floor_min: int | None = Query(default=None, ge=0, le=300),
        floor_max: int | None = Query(default=None, ge=0, le=300),
        floors_min: int | None = Query(default=None, ge=1, le=300),
        floors_max: int | None = Query(default=None, ge=1, le=300),
        build_year_min: int | None = Query(default=None, ge=1600, le=2100),
        build_year_max: int | None = Query(default=None, ge=1600, le=2100),
        land_area_min: float | None = Query(default=None, gt=0),
        land_area_max: float | None = Query(default=None, gt=0),
        published_days: int | None = Query(default=None, ge=1, le=3650),
        source: str | None = Query(default=None, max_length=40),
        seller_type: str | None = None,
        with_photo: bool = False,
        land_status: str | None = Query(default=None, max_length=80),
        commercial_type: str | None = Query(default=None, max_length=80),
        rent_period: str | None = None,
        private_owner_only: bool = False,
        sort_by: Literal["recent", "price_asc", "price_desc"] = "recent",
        limit: int = Query(default=30, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        db: Session = Depends(get_db),
    ) -> dict:
        if min_price is not None and max_price is not None and min_price > max_price:
            raise HTTPException(status_code=422, detail="Minimum price cannot exceed maximum price.")
        if min_area is not None and max_area is not None and min_area > max_area:
            raise HTTPException(status_code=422, detail="Minimum area cannot exceed maximum area.")
        if property_type == "land" and deal_type == "rent":
            raise HTTPException(status_code=422, detail="Land listings can be filtered for sale only.")

        # Browse filters remain local-DB-only. Selecting a geography merely queues
        # its all-types historical snapshot for the background worker.
        catalog_population = _queue_catalog_backfill(db, city, region)

        for lower, upper, label in (
            (floor_min, floor_max, "floor"),
            (floors_min, floors_max, "floors"),
            (build_year_min, build_year_max, "build year"),
            (land_area_min, land_area_max, "land area"),
        ):
            if lower is not None and upper is not None and lower > upper:
                raise HTTPException(status_code=422, detail=f"Minimum {label} cannot exceed maximum {label}.")
        query = _apply_filters(
            db.query(SourceListing), property_type, deal_type, city, district,
            min_price, max_price, min_area, max_area, rooms, private_owner_only,
            floor_min=floor_min, floor_max=floor_max,
            floors_min=floors_min, floors_max=floors_max,
            build_year_min=build_year_min, build_year_max=build_year_max,
            land_area_min=land_area_min, land_area_max=land_area_max,
            published_days=published_days, source=source, seller_type=seller_type,
            with_photo=with_photo, land_status=land_status,
            commercial_type=commercial_type, rent_period=rent_period,
            region=region, metro=metro, microdistrict=microdistrict,
            exclude_unit_prices=sort_by in {"price_asc", "price_desc"},
        )
        if sort_by == "price_asc":
            ordering = (SourceListing.price.asc(), SourceListing.id.asc())
        elif sort_by == "price_desc":
            ordering = (SourceListing.price.desc(), SourceListing.id.desc())
        else:
            ordering = (SourceListing.last_seen_at.desc(), SourceListing.id.desc())
        # Select one representative publication per canonical property, while
        # retaining every source publication inside its detail payload.
        ranked = query.with_entities(
            SourceListing.id.label("listing_id"),
            func.row_number().over(
                partition_by=func.coalesce(SourceListing.property_object_id, SourceListing.id),
                order_by=ordering,
            ).label("source_rank"),
        ).subquery()
        grouped_query = db.query(SourceListing).join(
            ranked, SourceListing.id == ranked.c.listing_id
        ).filter(ranked.c.source_rank == 1)
        total = grouped_query.with_entities(func.count(SourceListing.id)).scalar() or 0
        items = grouped_query.order_by(*ordering).offset(offset).limit(limit).all()
        return {
            "items": [listing_to_public_dict(db, item) for item in items],
            "total": total, "limit": limit, "offset": offset,
            "sort_by": sort_by,
            "source": "local_database",
            "refresh_interval_seconds": 180,
            "catalog_population": catalog_population,
        }

    @app.get("/web/listings/{listing_id}", tags=["web catalog"], dependencies=[Depends(get_current_user)])
    def web_listing(listing_id: UUID, db: Session = Depends(get_db)) -> dict:
        item = db.get(SourceListing, listing_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Listing not found.")
        return listing_to_public_dict(db, item)

    @app.get("/media/listings/{listing_id}/{photo_index}", include_in_schema=False)
    def optimized_listing_photo(
        listing_id: UUID,
        photo_index: int,
        request: Request,
        _: WebUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Response:
        """Serve a bounded WebP derivative; source URL stays in PostgreSQL, bytes do not."""
        listing = db.get(SourceListing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail="Listing not found.")
        photos = listing.photo_refs if isinstance(listing.photo_refs, list) else []
        if photo_index < 0 or photo_index >= len(photos):
            raise HTTPException(status_code=404, detail="Photo not found.")
        source_url = photos[photo_index]
        if not isinstance(source_url, str) or not source_url.startswith("https://"):
            raise HTTPException(status_code=404, detail="Photo source is unavailable.")
        try:
            cached = get_optimized_image(source_url)
        except ImageCacheError as exc:
            raise HTTPException(status_code=502, detail="Не удалось обработать фотографию источника.") from exc
        etag = '"' + cached.etag + '"'
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=86400, stale-while-revalidate=3600",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Vary": "Cookie",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(content=cached.content, media_type="image/webp", headers=headers)

    @app.get("/api/v1/integrations/listings", tags=["customer integrations"])
    def integration_search(
        key: DeveloperAPIKey = Depends(require_developer_api_key),
        property_type: str | None = None,
        deal_type: str | None = None,
        city: str | None = Query(default=None, max_length=120),
        district: str | None = Query(default=None, max_length=120),
        metro: str | None = Query(default=None, max_length=120),
        microdistrict: str | None = Query(default=None, max_length=120),
        region: str | None = Query(default=None, max_length=160),
        min_price: float | None = Query(default=None, gt=0),
        max_price: float | None = Query(default=None, gt=0),
        min_area: float | None = Query(default=None, gt=0),
        max_area: float | None = Query(default=None, gt=0),
        rooms: int | None = Query(default=None, ge=1, le=50),
        floor_min: int | None = Query(default=None, ge=0, le=300),
        floor_max: int | None = Query(default=None, ge=0, le=300),
        floors_min: int | None = Query(default=None, ge=1, le=300),
        floors_max: int | None = Query(default=None, ge=1, le=300),
        build_year_min: int | None = Query(default=None, ge=1600, le=2100),
        build_year_max: int | None = Query(default=None, ge=1600, le=2100),
        land_area_min: float | None = Query(default=None, gt=0),
        land_area_max: float | None = Query(default=None, gt=0),
        published_days: int | None = Query(default=None, ge=1, le=3650),
        source: str | None = Query(default=None, max_length=40),
        seller_type: str | None = None,
        with_photo: bool = False,
        land_status: str | None = Query(default=None, max_length=80),
        commercial_type: str | None = Query(default=None, max_length=80),
        rent_period: str | None = None,
        private_owner_only: bool = False,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        db: Session = Depends(get_db),
    ) -> dict:
        if min_price is not None and max_price is not None and min_price > max_price:
            raise HTTPException(status_code=422, detail="Minimum price cannot exceed maximum price.")
        if min_area is not None and max_area is not None and min_area > max_area:
            raise HTTPException(status_code=422, detail="Minimum area cannot exceed maximum area.")
        if property_type == "land" and deal_type == "rent":
            raise HTTPException(status_code=422, detail="Land listings can be filtered for sale only.")
        for lower, upper, label in (
            (floor_min, floor_max, "floor"),
            (floors_min, floors_max, "floors"),
            (build_year_min, build_year_max, "build year"),
            (land_area_min, land_area_max, "land area"),
        ):
            if lower is not None and upper is not None and lower > upper:
                raise HTTPException(status_code=422, detail=f"Minimum {label} cannot exceed maximum {label}.")
        query = _apply_filters(
            db.query(SourceListing), property_type, deal_type, city, district,
            min_price, max_price, min_area, max_area, rooms, private_owner_only,
            floor_min=floor_min, floor_max=floor_max,
            floors_min=floors_min, floors_max=floors_max,
            build_year_min=build_year_min, build_year_max=build_year_max,
            land_area_min=land_area_min, land_area_max=land_area_max,
            published_days=published_days, source=source, seller_type=seller_type,
            with_photo=with_photo, land_status=land_status,
            commercial_type=commercial_type, rent_period=rent_period,
            region=region, metro=metro, microdistrict=microdistrict,
        )
        total = query.with_entities(func.count(SourceListing.id)).scalar() or 0
        items = query.order_by(
            SourceListing.last_seen_at.desc(), SourceListing.id.desc()
        ).offset(offset).limit(limit).all()
        return {
            "items": [listing_to_dict(db, item) for item in items],
            "total": total, "limit": limit, "offset": offset,
            "integration": {"key_id": str(key.id), "key_name": key.name},
        }

    @app.get("/api/v1/integrations/listings/{listing_id}", tags=["customer integrations"])
    def integration_listing(
        listing_id: UUID,
        key: DeveloperAPIKey = Depends(require_developer_api_key),
        db: Session = Depends(get_db),
    ) -> dict:
        item = db.get(SourceListing, listing_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Listing not found.")
        return listing_to_dict(db, item)
