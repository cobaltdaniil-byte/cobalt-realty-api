"""Reclassify existing sellers using Metrapi fields already stored in PostgreSQL."""

from __future__ import annotations

import json

from app.database import SessionLocal
from app.persistence import backfill_seller_types_from_metrapi_attributes


def main() -> None:
    with SessionLocal() as db:
        result = backfill_seller_types_from_metrapi_attributes(db)
    print("METRAPI_SELLER_BACKFILL=" + json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
