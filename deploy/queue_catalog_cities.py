"""Idempotently queue the initial Metrapi catalogue import for the three configured cities.

This only writes local PostgreSQL queue rows. It never calls Metrapi; the worker
uses the shared 30-second request pacing and paginates each city in the background.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session

from app.catalog_config import CATALOG_CITIES
from app.database import SessionLocal
from app.integration_models import MetrapiCatalogSeed, MetrapiFeedScope


REALTY_TYPES = ["flat", "house", "land", "commercial"]


def _scope_hash(filters: dict) -> str:
    payload = json.dumps(
        filters,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def queue_catalogue_cities(db: Session) -> dict:
    """Create missing history/feed scopes; preserve existing cursors and progress."""
    created_seeds = 0
    created_feeds = 0

    for city in CATALOG_CITIES:
        filters = {"locality": city, "realty_type": list(REALTY_TYPES)}
        scope_hash = _scope_hash(filters)

        seed = db.get(MetrapiCatalogSeed, scope_hash)
        if seed is None:
            db.add(MetrapiCatalogSeed(
                scope_hash=scope_hash,
                filters=filters,
                seeded=False,
            ))
            created_seeds += 1
        elif seed.filters != filters:
            # Normalize only a mismatched legacy scope. Never reset a completed
            # or partially imported city just because deployment runs again.
            seed.filters = filters
            seed.items_cursor = None
            seed.seeded = False
            seed.last_sync_at = None
            seed.last_error = None
            db.add(seed)

        feed = db.get(MetrapiFeedScope, scope_hash)
        if feed is None:
            db.add(MetrapiFeedScope(scope_hash=scope_hash, filters=filters))
            created_feeds += 1
        elif feed.filters != filters:
            feed.filters = filters
            feed.cursor = None
            feed.last_polled_at = None
            feed.last_error = None
            db.add(feed)

    db.commit()

    seeds = db.query(MetrapiCatalogSeed).all()
    feeds = db.query(MetrapiFeedScope).all()
    configured_hashes = {
        _scope_hash({"locality": city, "realty_type": list(REALTY_TYPES)})
        for city in CATALOG_CITIES
    }
    selected_seeds = [row for row in seeds if row.scope_hash in configured_hashes]
    selected_feeds = [row for row in feeds if row.scope_hash in configured_hashes]
    return {
        "cities": list(CATALOG_CITIES),
        "created_history_scopes": created_seeds,
        "pending_history_scopes": sum(not row.seeded for row in selected_seeds),
        "total_history_scopes": len(selected_seeds),
        "created_feed_scopes": created_feeds,
        "total_feed_scopes": len(selected_feeds),
    }


def main() -> None:
    with SessionLocal() as db:
        result = queue_catalogue_cities(db)
    print("CATALOG_CITY_IMPORT_QUEUE=" + json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
