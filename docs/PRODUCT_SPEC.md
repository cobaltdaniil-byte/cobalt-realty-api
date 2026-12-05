# Cobalt Realty API — product specification

## Category and deal matrix

| Category | Sale | Rent |
|---|---:|---:|
| Apartment | Yes | Yes |
| House | Yes | Yes |
| Land | Yes | No |
| Commercial | Yes | Yes |

Only these four categories are supported in v1.

## Core entities

### Property object
A canonical physical property, with structured/raw address, coordinates, category-specific attributes and timestamps.

### Source listing
A publication on a source platform. It stores source name, source listing ID, URL, price, currency, status, description, photo references, publication/observation dates and seller link. Multiple source listings may point to one canonical property.

### Seller entity
A source account or a safely resolved seller identity. Stores display/organization names, source account key, seller class, confidence, review state and classifier version. Contact matching must use privacy-preserving fingerprints and a lawful basis.

### Histories and evidence
Price history is retained per source listing. Seller-classification evidence and activity rollups are timestamped and auditable.

## Common property/listing fields

- Category and deal type.
- Price and currency.
- Structured address plus original address text.
- Coordinates as a latitude/longitude pair.
- Total, living and kitchen areas where applicable.
- Room count, floor, total building floors, building year where known.
- Photo references, description, original source URL.
- Seller, seller class, confidence and review flag.
- Source status, first/last seen timestamps and publication date.

Unknown data remains null. Do not invent a year, floor, coordinate or seller type.

## Category-specific attributes

- Apartment: apartment type, room count, total/living/kitchen area, floor, building floors, building type, new-build/secondary, renovation and year built.
- House: house area, plot area, rooms, floors, year built, material, heating, utilities and permitted plot use.
- Land: area in sotkas/hectares, land category, permitted use, utilities and road access. Sale only.
- Commercial: usable/total area, purpose, floor, building floors, year built, fit-out, utilities, ceiling height and access.

## Status values

Canonical values: `active`, `reserved`, `sold`, `rented`, `withdrawn`, `expired`, `unknown`. Preserve the source's original status as well as the normalized status.

## API first milestone

- `GET /health`
- `POST /api/v1/sellers/classify`
- `POST /api/v1/listings/validate`

Planned after PostgreSQL integration:
- `GET /api/v1/listings`
- `GET /api/v1/listings/{id}`
- `GET /api/v1/sellers/{id}`
- `GET /api/v1/metadata/filters`

## Seller filter invariant

The "private owners only" filter includes only `private_owner` sellers where `needs_review=false`. Agent, agency, developer and unknown sellers are excluded. The classification decision, evidence, confidence and model/rule version are retained for audit.

## Source and media policy

Each source needs an adapter with its own field mappings and source-status mapping. Integrations are implemented only for permitted APIs, partner feeds/exports or other lawful access methods after checking the relevant source terms and privacy requirements. Photo references are stored initially; copying images requires a separate rights review.
