"""FastAPI application for Cobalt Realty."""
from __future__ import annotations

import logging
import os
import secrets
import threading
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.classification import classify_seller
from app.database import DATABASE_URL, SessionLocal, get_db, init_db
from app.models import LoginAttempt, PropertyObject, SellerActivitySnapshot, SellerEntity, SourceListing
from app.persistence import create_or_update_listing, listing_to_dict, listing_to_public_dict, save_seller_review, seller_to_dict
from app.smoke_test import run_database_persistence_smoke_test, run_runtime_smoke_test
from app.web import _clear_failed_login, _enforce_login_limit, _login_attempt_key, _record_failed_login, get_current_user, register_web_routes
import app.integration_models  # noqa: F401 — register integration tables before Alembic startup
from app.integrations import register_integration_routes
from app.schemas import (
    APIHealth,
    ListingBatchRequest,
    ListingBatchResponse,
    ListingCreateRequest,
    ListingResponse,
    ListingSearchResponse,
    ListingValidationResult,
    ListingValidateRequest,
    SellerClassificationRequest,
    SellerClassificationResult,
    SellerReviewQueueItem,
    SellerReviewQueueResponse,
    SellerReviewRequest,
    SellerSummary,
)

logger = logging.getLogger(__name__)
_RUNTIME_SMOKE_TEST_RESULT: dict[str, bool | int] | None = None
_POSTGRES_SMOKE_TEST_RESULT: dict[str, bool | int | str] | None = None


def _run_avito_sitemap_probe_once() -> None:
    """Inspect only Avito's sitemap index; never ingest or fetch child maps."""
    from app.sources.avito import AvitoSourceError, probe_avito_sitemap_index

    try:
        result = probe_avito_sitemap_index()
        message = (
            "AVITO_SITEMAP_PROBE status={status} sitemaps={total} realty_named={realty} "
            "item_maps={items} canonical_serp_maps={serps} other_maps={other} "
            "external_rejected={external} robots_item={item_allowed}/{item_checked} "
            "robots_serp={serp_allowed}/{serp_checked} item_head={head_status} "
            "head_http={head_http} head_type={head_type} head_length={head_length} "
            "item_samples={item_samples} serp_samples={serp_samples}"
        ).format(
            status=result.get("status"),
            total=result.get("sitemap_count", 0),
            realty=result.get("realty_named_sitemap_count", 0),
            items=result.get("realty_item_sitemap_count", 0),
            serps=result.get("realty_canonical_serp_sitemap_count", 0),
            other=result.get("realty_other_sitemap_count", 0),
            external=result.get("rejected_external_count", 0),
            item_allowed=result.get("robots_item_allowed_count", 0),
            item_checked=result.get("robots_item_checked_count", 0),
            serp_allowed=result.get("robots_serp_allowed_count", 0),
            serp_checked=result.get("robots_serp_checked_count", 0),
            head_status=result.get("item_head_probe", {}).get("status", "unknown"),
            head_http=result.get("item_head_probe", {}).get("http_status", ""),
            head_type=result.get("item_head_probe", {}).get("content_type", ""),
            head_length=result.get("item_head_probe", {}).get("content_length", ""),
            item_samples=";".join(result.get("realty_item_samples", [])[:6]),
            serp_samples=";".join(result.get("realty_serp_samples", [])[:4]),
        )
        logger.info(message)
        print(message, flush=True)
    except AvitoSourceError as exc:
        message = "AVITO_SITEMAP_PROBE status={status} http_status={http} message={message}".format(
            status=exc.kind, http=exc.status_code, message=str(exc)
        )
        logger.warning(message)
        print(message, flush=True)
    except Exception:
        logger.exception("AVITO_SITEMAP_PROBE failed")
        print(
            "AVITO_SITEMAP_PROBE status=failed exception={}".format(
                type(__import__("sys").exc_info()[1]).__name__
            ),
            flush=True,
        )


def _run_avito_import_once() -> None:
    """Run the optional one-shot Avito probe without holding application startup."""
    from app.sources.avito import AvitoSearchConfig, AvitoSourceError, import_avito_search_page

    try:
        with SessionLocal() as avito_db:
            avito_result = import_avito_search_page(avito_db, AvitoSearchConfig.from_env())
        message = (
            "AVITO_ONE_SHOT_IMPORT status={status} found={found} created={created} "
            "updated={updated} skipped={skipped} rejected={rejected} url={url}"
        ).format(
            status=avito_result.get("status"),
            found=avito_result.get("found", 0),
            created=avito_result.get("created", 0),
            updated=avito_result.get("updated", 0),
            skipped=avito_result.get("skipped", 0),
            rejected=avito_result.get("rejected", 0),
            url=avito_result.get("search_url"),
        )
        logger.info(message)
        print(message, flush=True)
    except AvitoSourceError as exc:
        message = (
            "AVITO_ONE_SHOT_IMPORT status={status} http_status={http_status} message={message}"
        ).format(status=exc.kind, http_status=exc.status_code, message=str(exc))
        logger.warning(message)
        print(message, flush=True)
    except Exception:
        # Never let a marketplace outage interrupt the public catalog.
        logger.exception("AVITO_ONE_SHOT_IMPORT failed")
        print(
            "AVITO_ONE_SHOT_IMPORT status=failed exception={}".format(
                type(__import__("sys").exc_info()[1]).__name__
            ),
            flush=True,
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _RUNTIME_SMOKE_TEST_RESULT, _POSTGRES_SMOKE_TEST_RESULT
    init_db()
    legacy_avito_hooks = os.getenv("ENABLE_LEGACY_AVITO_STARTUP_HOOKS", "").strip().lower() == "true"
    sitemap_probe_enabled = legacy_avito_hooks and os.getenv("AVITO_SITEMAP_PROBE_ON_STARTUP", "").strip().lower() == "true"
    print("LEGACY_AVITO_STARTUP_HOOKS enabled={}".format(legacy_avito_hooks), flush=True)
    print("AVITO_SITEMAP_PROBE_FLAG enabled={}".format(sitemap_probe_enabled), flush=True)
    if sitemap_probe_enabled:
        threading.Thread(
            target=_run_avito_sitemap_probe_once,
            name="avito-sitemap-probe",
            daemon=True,
        ).start()
    avito_import_enabled = legacy_avito_hooks and os.getenv("AVITO_IMPORT_ON_STARTUP", "").strip().lower() == "true"
    logger.warning("AVITO_IMPORT_STARTUP_FLAG enabled=%s", avito_import_enabled)
    print("AVITO_IMPORT_STARTUP_FLAG enabled={}".format(avito_import_enabled), flush=True)
    if avito_import_enabled:
        worker = threading.Thread(
            target=_run_avito_import_once,
            name="avito-one-shot-import",
            daemon=True,
        )
        worker.start()
        logger.warning("AVITO_ONE_SHOT_IMPORT scheduled_in_background=true")
        print("AVITO_ONE_SHOT_IMPORT scheduled_in_background=true", flush=True)
    if os.getenv("RUN_RUNTIME_SMOKE_TEST", "").strip().lower() == "true":
        try:
            _RUNTIME_SMOKE_TEST_RESULT = run_runtime_smoke_test()
            logger.info("RENDER_RUNTIME_SMOKE_TEST=passed details=%s", _RUNTIME_SMOKE_TEST_RESULT)
            if DATABASE_URL.startswith("postgresql"):
                _POSTGRES_SMOKE_TEST_RESULT = run_database_persistence_smoke_test(
                    SessionLocal,
                    expected_dialect="postgresql",
                )
                logger.info(
                    "RENDER_POSTGRES_PERSISTENCE_SMOKE_TEST=passed details=%s",
                    _POSTGRES_SMOKE_TEST_RESULT,
                )
        except Exception:
            logger.exception("RENDER_RUNTIME_SMOKE_TEST=failed")
            raise
    yield


app = FastAPI(
    title="Cobalt Realty API",
    version="0.3.0",
    description=(
        "Independent Cobalt Inc real-estate API. Includes explainable seller "
        "classification, persistent listings, price history and owner-only search."
    ),
    lifespan=lifespan,
)


def require_write_key(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    db: Session = Depends(get_db),
) -> None:
    """Writes remain disabled until an API_WRITE_KEY secret is configured."""
    expected = os.getenv("API_WRITE_KEY")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Listing writes are disabled until API_WRITE_KEY is configured.",
        )
    attempt_key = _login_attempt_key("api-write-key", request)
    _enforce_login_limit(db, attempt_key)
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        _record_failed_login(db, attempt_key)
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
    _clear_failed_login(db, attempt_key)


def require_admin_key(
    request: Request,
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
    db: Session = Depends(get_db),
) -> None:
    """Manual classification decisions require a separate administrator secret."""
    expected = os.getenv("API_ADMIN_KEY")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Seller review is disabled until API_ADMIN_KEY is configured.",
        )
    attempt_key = _login_attempt_key("api-admin-key", request)
    _enforce_login_limit(db, attempt_key)
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        _record_failed_login(db, attempt_key)
        raise HTTPException(status_code=401, detail="Invalid or missing admin key.")
    _clear_failed_login(db, attempt_key)


@app.get("/health", response_model=APIHealth, tags=["system"])
def health() -> APIHealth:
    return APIHealth(version="0.3.0")


@app.get("/health/ready", tags=["system"])
def readiness(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


@app.get("/health/self-test", tags=["system"])
def runtime_self_test_health(db: Session = Depends(get_db)) -> dict:
    """Render test-service health check, including the isolated runtime smoke test."""
    db.execute(text("SELECT 1"))
    if _RUNTIME_SMOKE_TEST_RESULT is None:
        raise HTTPException(
            status_code=503,
            detail="Runtime smoke test is disabled or has not completed.",
        )
    if DATABASE_URL.startswith("postgresql") and _POSTGRES_SMOKE_TEST_RESULT is None:
        raise HTTPException(
            status_code=503,
            detail="PostgreSQL persistence smoke test is disabled or has not completed.",
        )
    return {
        "status": "ok",
        "service": "cobalt-realty-api",
        "version": "0.3.0",
        "database": "ok",
        "database_engine": db.get_bind().dialect.name,
        "runtime_smoke_test": _RUNTIME_SMOKE_TEST_RESULT,
        "postgres_persistence_smoke_test": _POSTGRES_SMOKE_TEST_RESULT,
    }


@app.post(
    "/api/v1/sellers/classify",
    response_model=SellerClassificationResult,
    tags=["sellers"],
)
def classify_seller_endpoint(payload: SellerClassificationRequest) -> SellerClassificationResult:
    return classify_seller(payload)


@app.post(
    "/api/v1/listings/validate",
    response_model=ListingValidationResult,
    tags=["listings"],
)
def validate_listing(payload: ListingValidateRequest) -> ListingValidationResult:
    return ListingValidationResult(property_type=payload.property_type, deal_type=payload.deal_type)


@app.post(
    "/api/v1/listings",
    response_model=ListingResponse,
    tags=["listings"],
    dependencies=[Depends(require_write_key)],
)
def upsert_listing(
    payload: ListingCreateRequest,
    db: Session = Depends(get_db),
) -> dict:
    try:
        listing = create_or_update_listing(db, payload)
    except Exception:
        db.rollback()
        raise
    return listing_to_dict(db, listing)




@app.post(
    "/api/v1/listings/batch",
    response_model=ListingBatchResponse,
    tags=["listings"],
    dependencies=[Depends(require_write_key)],
)
def batch_upsert_listings(
    payload: ListingBatchRequest,
    db: Session = Depends(get_db),
) -> ListingBatchResponse:
    """Upsert up to 100 source ads. Each item commits independently."""
    results = []
    created = 0
    updated = 0
    rejected = 0

    for index, item in enumerate(payload.items):
        action = "created"
        try:
            existing = (
                db.query(SourceListing)
                .filter(
                    SourceListing.source == item.source,
                    SourceListing.source_listing_id == item.source_listing_id,
                )
                .one_or_none()
            )
            action = "updated" if existing is not None else "created"
            listing = create_or_update_listing(db, item)
            results.append({
                "index": index,
                "action": action,
                "listing": listing_to_dict(db, listing),
                "error": None,
            })
            if action == "created":
                created += 1
            else:
                updated += 1
        except Exception:
            db.rollback()
            rejected += 1
            logger.exception(
                "Batch listing ingestion failed (index=%s, source=%s, source_listing_id=%s)",
                index,
                item.source,
                item.source_listing_id,
            )
            results.append({
                "index": index,
                "action": "rejected",
                "listing": None,
                "error": "Listing could not be processed. Check the source payload and retry.",
            })

    return ListingBatchResponse(
        total=len(payload.items),
        created=created,
        updated=updated,
        rejected=rejected,
        items=results,
    )


@app.get(
    "/api/v1/listings",
    response_model=ListingSearchResponse,
    tags=["listings"],
    dependencies=[Depends(get_current_user)],
)
def search_listings(
    db: Session = Depends(get_db),
    property_type: str | None = None,
    deal_type: str | None = None,
    city: str | None = None,
    status: str | None = None,
    seller_type: str | None = None,
    private_owner_only: bool = False,
    min_price: float | None = Query(default=None, gt=0),
    max_price: float | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ListingSearchResponse:
    query = (
        db.query(SourceListing)
        .join(PropertyObject, SourceListing.property_object_id == PropertyObject.id)
        .filter(PropertyObject.merged_into_id.is_(None))
        .outerjoin(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
    )
    if property_type:
        query = query.filter(PropertyObject.property_type == property_type)
    if deal_type:
        query = query.filter(SourceListing.deal_type == deal_type)
    if city:
        query = query.filter(PropertyObject.city.ilike(f"%{city.strip()}%"))
    if status:
        query = query.filter(SourceListing.status == status)
    if min_price is not None:
        query = query.filter(SourceListing.price >= min_price)
    if max_price is not None:
        query = query.filter(SourceListing.price <= max_price)
    if private_owner_only:
        # Strict rule: only a classifier-confirmed owner not awaiting review.
        query = query.filter(
            SellerEntity.seller_type == "private_owner",
            SellerEntity.needs_review.is_(False),
        )
    elif seller_type:
        query = query.filter(SellerEntity.seller_type == seller_type)

    total = query.with_entities(func.count(SourceListing.id)).scalar() or 0
    records = (
        query.order_by(SourceListing.last_seen_at.desc(), SourceListing.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return ListingSearchResponse(
        items=[listing_to_public_dict(db, record) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@app.get(
    "/api/v1/admin/sellers/review-queue",
    response_model=SellerReviewQueueResponse,
    tags=["seller review"],
    dependencies=[Depends(require_admin_key)],
)
def seller_review_queue(
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
) -> SellerReviewQueueResponse:
    pending = (
        db.query(SellerEntity)
        .filter(SellerEntity.needs_review.is_(True), SellerEntity.manual_seller_type.is_(None))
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
        items.append(SellerReviewQueueItem(
            seller=seller_to_dict(seller),
            unique_properties_30d=activity.unique_properties if activity else 0,
            unique_addresses_30d=activity.unique_addresses if activity else 0,
            unique_regions_30d=activity.unique_regions if activity else 0,
            last_seen_at=seller.last_seen_at,
        ))
    return SellerReviewQueueResponse(items=items, total=total, limit=limit)


@app.patch(
    "/api/v1/admin/sellers/{seller_id}/review",
    response_model=SellerSummary,
    tags=["seller review"],
    dependencies=[Depends(require_admin_key)],
)
def review_seller(
    seller_id: UUID,
    payload: SellerReviewRequest,
    db: Session = Depends(get_db),
) -> dict:
    seller = db.get(SellerEntity, seller_id)
    if seller is None:
        raise HTTPException(status_code=404, detail="Seller not found.")
    reviewed = save_seller_review(
        db,
        seller,
        payload.seller_type.value,
        payload.reviewed_by,
        payload.note,
    )
    return seller_to_dict(reviewed)


@app.get(
    "/api/v1/listings/{listing_id}",
    response_model=ListingResponse,
    tags=["listings"],
    dependencies=[Depends(get_current_user)],
)
def get_listing(listing_id: UUID, db: Session = Depends(get_db)) -> dict:
    listing = db.get(SourceListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    return listing_to_public_dict(db, listing)


register_web_routes(app)
register_integration_routes(app)
