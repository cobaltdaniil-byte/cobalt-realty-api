"""Print aggregate seller-field diagnostics without exposing personal seller data."""

from __future__ import annotations

from collections import Counter
import json

from app.database import SessionLocal
from app.integration_models import MetrapiCatalogSeed
from app.models import SellerEntity, SourceListing


def main() -> None:
    with SessionLocal() as db:
        sellers = db.query(SellerEntity).all()
        listings = db.query(SourceListing.raw_attributes, SourceListing.seller_entity_id).all()
        seller_types = Counter(str(row.seller_type or "null") for row in sellers)
        names = sum(bool(row.display_name) for row in sellers)
        companies = sum(bool(row.legal_entity_name) for row in sellers)
        raw_types: Counter[str] = Counter()
        raw_names = 0
        raw_companies = 0
        for attributes, _seller_id in listings:
            data = attributes if isinstance(attributes, dict) else {}
            for key in ("seller_type", "seller_type_name", "seller_type_title", "seller_category", "seller_role"):
                value = data.get(key)
                if value is not None and str(value).strip():
                    raw_types[str(value).strip()[:80]] += 1
                    break
            raw_names += bool(data.get("seller_name"))
            raw_companies += bool(data.get("seller_company"))
        report = {
            "seller_entities": len(sellers),
            "seller_display_names": names,
            "seller_company_names": companies,
            "seller_type_distribution": dict(sorted(seller_types.items())),
            "listing_rows": len(listings),
            "raw_type_distribution": dict(sorted(raw_types.items())),
            "listing_rows_with_seller_name": raw_names,
            "listing_rows_with_seller_company": raw_companies,
            "catalogue_seed_rows": db.query(MetrapiCatalogSeed).count(),
        }
    print("SELLER_DATA_DIAGNOSTICS=" + json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
