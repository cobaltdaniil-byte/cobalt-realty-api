"""The deliberately narrow geography served by the private Cobalt Realty catalogue."""

from __future__ import annotations

import re

CATALOG_CITIES: tuple[str, ...] = ("Салават", "Ишимбай", "Стерлитамак")
CATALOG_REGION = "Башкортостан"


def city_key(value: str | None) -> str:
    normalized = re.sub(r"\s+", " ", (value or "").casefold().replace("ё", "е")).strip()
    normalized = re.sub(r"^(?:г\.?\s*|город\s+)", "", normalized).strip()
    return normalized


_CITY_BY_KEY = {city_key(value): value for value in CATALOG_CITIES}


def canonical_catalog_city(value: str | None) -> str | None:
    """Return one of the three allowed catalogue cities, ignoring harmless prefixes."""
    return _CITY_BY_KEY.get(city_key(value))


def is_catalog_city(value: str | None) -> bool:
    return canonical_catalog_city(value) is not None


def is_catalog_region(value: str | None) -> bool:
    normalized = re.sub(r"\s+", " ", (value or "").casefold().replace("ё", "е")).strip()
    normalized = re.sub(r"^(?:республика|респ\.?)\s+", "", normalized).strip()
    return normalized == city_key(CATALOG_REGION)
