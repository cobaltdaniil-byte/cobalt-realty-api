from fastapi import FastAPI

from app.classification import classify_seller
from app.schemas import (
    APIHealth,
    ListingValidationResult,
    ListingValidateRequest,
    SellerClassificationRequest,
    SellerClassificationResult,
)

app = FastAPI(
    title="Cobalt Realty API",
    version="0.1.0",
    description=(
        "Independent Cobalt Inc real-estate data API foundation. "
        "Includes category/deal validation and explainable seller classification."
    ),
)


@app.get("/health", response_model=APIHealth, tags=["system"])
def health() -> APIHealth:
    return APIHealth()


@app.post("/api/v1/sellers/classify", response_model=SellerClassificationResult, tags=["sellers"])
def classify_seller_endpoint(payload: SellerClassificationRequest) -> SellerClassificationResult:
    return classify_seller(payload)


@app.post("/api/v1/listings/validate", response_model=ListingValidationResult, tags=["listings"])
def validate_listing(payload: ListingValidateRequest) -> ListingValidationResult:
    return ListingValidationResult(property_type=payload.property_type, deal_type=payload.deal_type)
