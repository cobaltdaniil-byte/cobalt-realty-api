"""Print aggregate seller-field diagnostics without exposing personal seller data."""

from __future__ import annotations

from collections import Counter
import json

from sqlalchemy import func

from app.database import SessionLocal
from app.integration_models import MetrapiCatalogSeed
from app.models import SellerEntity, SourceListing


def main() -> None:
    with SessionLocal() as db:
        sellers = db.query(SellerEntity).all()
        listings = db.query(SourceListing.raw_attributes, SourceListing.seller_entity_id).all()
        seller_types = Counter(str(row.seller_type or "null") for row in sellers)
        listing_name_counts = db.query(
            func.count(SourceListing.id),
            func.sum(func.case((SellerEntity.display_name.isnot(None), 1), else_=0)),
            func.sum(func.case((SellerEntity.legal_entity_name.isnot(None), 1), else_=0)),
        ).outerjoin(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id).one()
        raw_types: Counter[str] = Counter()
        for attributes, _seller_id in listings:
            data = attributes if isinstance(attributes, dict) else {}
            for key in ("seller_type", "seller_type_name", "seller_type_title", "seller_category", "seller_role"):
                value = data.get(key)
                if value is not None and str(value).strip():
                    raw_types[str(value).strip()[:80]] += 1
                    break
        report = {
            "seller_entities": len(sellers),
            "seller_display_names": sum(bool(row.display_name) for row in sellers),
            "seller_company_names": sum(bool(row.legal_entity_name) for row in sellers),
            "seller_type_distribution": dict(sorted(seller_types.items())),
            "listing_rows": len(listings),
            "listing_rows_with_seller_display_name": int(listing_name_counts[1] or 0),
            "listing_rows_with_seller_company_name": int(listing_name_counts[2] or 0),
            "raw_type_distribution": dict(sorted(raw_types.items())),
            "catalogue_seed_rows": db.query(MetrapiCatalogSeed).count(),
        }
    print("SELLER_DATA_DIAGNOSTICS=" + json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
