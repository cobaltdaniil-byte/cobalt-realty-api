"""FastAPI application for Cobalt Realty."""
from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.classification import classify_seller
from app.database import get_db, init_db
from app.models import PropertyObject, SellerEntity, SourceListing
from app.persistence import create_or_update_listing, listing_to_dict
from app.schemas import (
    APIHealth,
    ListingCreateRequest,
    ListingResponse,
    ListingSearchResponse,
    ListingValidationResult,
    ListingValidateRequest,
    SellerClassificationRequest,
    SellerClassificationResult,
)

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Cobalt Realty API",
    version="0.2.0",
    description=(
        "Independent Cobalt Inc real-estate API. Includes explainable seller "
        "classification, persistent listings, price history and owner-only search."
    ),
    lifespan=lifespan,
)


def require_write_key(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> None:
    """Writes remain disabled until an API_WRITE_KEY secret is configured."""
    expected = os.getenv("API_WRITE_KEY")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Listing writes are disabled until API_WRITE_KEY is configured.",
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


@app.get("/health", response_model=APIHealth, tags=["system"])
def health() -> APIHealth:
    return APIHealth(version="0.2.0")


@app.get("/health/ready", tags=["system"])
def readiness(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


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


@app.get(
    "/api/v1/listings",
    response_model=ListingSearchResponse,
    tags=["listings"],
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
        items=[listing_to_dict(db, record) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@app.get(
    "/api/v1/listings/{listing_id}",
    response_model=ListingResponse,
    tags=["listings"],
)
def get_listing(listing_id: UUID, db: Session = Depends(get_db)) -> dict:
    listing = db.get(SourceListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    return listing_to_dict(db, listing)
