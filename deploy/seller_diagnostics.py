"""Print aggregate seller-field diagnostics without exposing personal seller data."""

from __future__ import annotations

from collections import Counter, defaultdict
import json

from app.catalog_config import CATALOG_CITIES, canonical_catalog_city
from app.database import SessionLocal
from app.integration_models import MetrapiCatalogSeed
from app.models import PropertyObject, SellerEntity, SourceListing


def main() -> None:
    with SessionLocal() as db:
        sellers = db.query(SellerEntity).all()
        listings = db.query(SourceListing.raw_attributes, SourceListing.seller_entity_id).all()
        seller_types = Counter(str(row.seller_type or "null") for row in sellers)
        seller_by_id = {row.id: row for row in sellers}
        listing_sellers = [seller_by_id.get(seller_id) for _attributes, seller_id in listings]
        raw_types: Counter[str] = Counter()
        for attributes, _seller_id in listings:
            data = attributes if isinstance(attributes, dict) else {}
            for key in ("seller_type", "seller_type_name", "seller_type_title", "seller_category", "seller_role"):
                value = data.get(key)
                if value is not None and str(value).strip():
                    raw_types[str(value).strip()[:80]] += 1
                    break

        by_city: dict[str, dict] = defaultdict(lambda: {
            "seller_ids": set(),
            "named_seller_ids": set(),
            "company_seller_ids": set(),
            "unknown_seller_ids": set(),
            "unknown_named_seller_ids": set(),
        })
        joined_rows = (
            db.query(
                PropertyObject.city,
                SellerEntity.id,
                SellerEntity.seller_type,
                SellerEntity.display_name,
                SellerEntity.legal_entity_name,
            )
            .join(SourceListing, SourceListing.property_object_id == PropertyObject.id)
            .join(SellerEntity, SourceListing.seller_entity_id == SellerEntity.id)
            .filter(PropertyObject.merged_into_id.is_(None))
            .all()
        )
        for city_name, seller_id, seller_type, display_name, company_name in joined_rows:
            city = canonical_catalog_city(city_name)
            if city not in CATALOG_CITIES:
                continue
            stat = by_city[city]
            stat["seller_ids"].add(str(seller_id))
            if display_name:
                stat["named_seller_ids"].add(str(seller_id))
            if company_name:
                stat["company_seller_ids"].add(str(seller_id))
            if seller_type == "unknown":
                stat["unknown_seller_ids"].add(str(seller_id))
                if display_name or company_name:
                    stat["unknown_named_seller_ids"].add(str(seller_id))

        city_report = {}
        for city in CATALOG_CITIES:
            stats = by_city[city]
            city_report[city] = {
                "sellers": len(stats["seller_ids"]),
                "with_display_name": len(stats["named_seller_ids"]),
                "with_company_name": len(stats["company_seller_ids"]),
                "unknown_type": len(stats["unknown_seller_ids"]),
                "unknown_with_name_or_company": len(stats["unknown_named_seller_ids"]),
            }

        unknown_sellers = [row for row in sellers if row.seller_type == "unknown"]
        report = {
            "seller_entities": len(sellers),
            "seller_display_names": sum(bool(row.display_name) for row in sellers),
            "seller_company_names": sum(bool(row.legal_entity_name) for row in sellers),
            "unknown_seller_entities": len(unknown_sellers),
            "unknown_with_display_name": sum(bool(row.display_name) for row in unknown_sellers),
            "unknown_with_company_name": sum(bool(row.legal_entity_name) for row in unknown_sellers),
            "seller_type_distribution": dict(sorted(seller_types.items())),
            "listing_rows": len(listings),
            "listing_rows_with_seller_display_name": sum(bool(row and row.display_name) for row in listing_sellers),
            "listing_rows_with_seller_company_name": sum(bool(row and row.legal_entity_name) for row in listing_sellers),
            "raw_type_distribution": dict(sorted(raw_types.items())),
            "cities": city_report,
            "catalogue_seed_rows": db.query(MetrapiCatalogSeed).count(),
        }
    print("SELLER_DATA_DIAGNOSTICS=" + json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
