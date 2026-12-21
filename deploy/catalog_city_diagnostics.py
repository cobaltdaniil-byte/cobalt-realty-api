"""Read-only diagnostics for each configured city's Metrapi import progress.

This script reads PostgreSQL only. It never calls Metrapi or prints credentials,
seller names, listing URLs, phone numbers, or listing descriptions.
"""

from __future__ import annotations

import json

from sqlalchemy import func

from app.catalog_config import CATALOG_CITIES, CATALOG_REGION, canonical_catalog_city
from app.database import SessionLocal
from app.integration_models import MetrapiCatalogSeed, MetrapiFeedScope, RealtyWorkerState
from app.models import PropertyObject, SourceListing


REALTY_TYPES = ["flat", "house", "land", "commercial"]


def _scope_hash(city: str) -> str:
    import hashlib

    import json as json_module

    filters = {"locality": city, "realty_type": list(REALTY_TYPES)}
    serialized = json_module.dumps(
        filters, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _iso(value):
    return value.isoformat() if value is not None else None


def main() -> None:
    with SessionLocal() as db:
        object_rows = (
            db.query(PropertyObject.city, func.count(PropertyObject.id))
            .filter(
                PropertyObject.merged_into_id.is_(None),
                PropertyObject.region == CATALOG_REGION,
            )
            .group_by(PropertyObject.city)
            .all()
        )
        listing_rows = (
            db.query(PropertyObject.city, func.count(SourceListing.id))
            .join(SourceListing, SourceListing.property_object_id == PropertyObject.id)
            .filter(
                PropertyObject.merged_into_id.is_(None),
                PropertyObject.region == CATALOG_REGION,
            )
            .group_by(PropertyObject.city)
            .all()
        )

        object_counts = {city: 0 for city in CATALOG_CITIES}
        listing_counts = {city: 0 for city in CATALOG_CITIES}
        for city_name, count in object_rows:
            canonical = canonical_catalog_city(city_name)
            if canonical:
                object_counts[canonical] += int(count or 0)
        for city_name, count in listing_rows:
            canonical = canonical_catalog_city(city_name)
            if canonical:
                listing_counts[canonical] += int(count or 0)

        city_status = {}
        for city in CATALOG_CITIES:
            scope = db.get(MetrapiCatalogSeed, _scope_hash(city))
            feed = db.get(MetrapiFeedScope, _scope_hash(city))
            city_status[city] = {
                "property_objects": object_counts[city],
                "source_listings": listing_counts[city],
                "history": {
                    "status": "missing" if scope is None else ("complete" if scope.seeded else "pending"),
                    "last_page_at": _iso(scope.last_sync_at) if scope else None,
                    "cursor_present": bool(scope and scope.items_cursor),
                    "last_error": scope.last_error if scope else None,
                },
                "live_feed": {
                    "status": "missing" if feed is None else ("started" if feed.cursor else "not_started"),
                    "last_poll_at": _iso(feed.last_polled_at) if feed else None,
                    "last_error": feed.last_error if feed else None,
                },
            }

        pending_seeds = [
            row for row in db.query(MetrapiCatalogSeed).filter(MetrapiCatalogSeed.seeded.is_(False)).all()
            if canonical_catalog_city((row.filters or {}).get("locality") or (row.filters or {}).get("city"))
        ]

        def candidate_priority(row):
            city = canonical_catalog_city((row.filters or {}).get("locality") or (row.filters or {}).get("city"))
            last_sync = row.last_sync_at
            if last_sync is None:
                synced_key = ""
            elif last_sync.tzinfo is None:
                from datetime import timezone
                synced_key = last_sync.replace(tzinfo=timezone.utc).isoformat()
            else:
                from datetime import timezone
                synced_key = last_sync.astimezone(timezone.utc).isoformat()
            objects = object_counts.get(city, 0)
            return (0 if objects == 0 else 1, synced_key, city or "", row.scope_hash)

        priority_order = []
        for row in sorted(pending_seeds, key=candidate_priority):
            city = canonical_catalog_city((row.filters or {}).get("locality") or (row.filters or {}).get("city"))
            priority_order.append({
                "city": city,
                "property_objects": object_counts.get(city, 0),
                "cursor_present": bool(row.items_cursor),
                "last_page_at": _iso(row.last_sync_at),
            })

        worker = db.get(RealtyWorkerState, 1)
        report = {
            "cities": city_status,
            "next_history_priority": priority_order,
            "worker": {
                "next_channel": worker.next_channel if worker else None,
                "last_error": worker.last_error if worker else None,
                "last_worker_at": _iso(worker.last_worker_at) if worker else None,
                "last_metrapi_request_at": _iso(worker.last_metrapi_request_at) if worker else None,
            },
            "seed_rows_total": db.query(MetrapiCatalogSeed).count(),
            "feed_scope_rows_total": db.query(MetrapiFeedScope).count(),
        }

    print("CATALOG_CITY_IMPORT_DIAGNOSTICS=" + json.dumps(
        report, ensure_ascii=False, sort_keys=True
    ))


if __name__ == "__main__":
    main()
