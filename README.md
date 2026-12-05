# Cobalt Realty API

Independent backend for Cobalt Inc's real-estate data platform. Render is a temporary test surface; the application is designed to run against PostgreSQL on a self-managed server later.

## Scope (v1)

| Category | Sale | Rent |
|---|---:|---:|
| Apartments | Yes | Yes |
| Houses | Yes | Yes |
| Land plots | Yes | No |
| Commercial property | Yes | Yes |

No room-only, garage-only, parking-only, vehicle or unrelated listings in v1.

## Core data model

A physical property is stored separately from source advertisements. One property can be linked to several source listings. Each source listing retains its own source URL, platform ID, current price/status, photos and price history.

Cross-source matching is deliberately conservative. Houses can be matched by full address or exact coordinates plus property details. Apartments and commercial units require an explicit unit number (or an unambiguous unit marker in the source address); address, floor and area alone are not sufficient. Land plots require the cadastral number. When a reliable unit identifier is missing, listings stay separate rather than risking a false merge. This is a matching aid, not a guarantee of perfect cross-platform deduplication.

## Seller classification

Seller types: `private_owner`, `agent`, `agency`, `developer`, `unknown`.

Classification evidence, confidence, classifier version, review state and reasons are stored with the seller. A rolling 30-day activity snapshot is also retained after each ingestion. Account activity is computed from distinct canonical property records over the last 30 days, not raw listing-row count. A source label claiming "owner" is not sufficient when conflicting professional signals exist.

The `private_owner_only` search filter includes only records where the server-side result is `private_owner` and `needs_review=false`. Unknown, agents, agencies, developers and conflicted accounts are excluded.

## API endpoints

- `GET /health` — process health.
- `GET /health/ready` — database connectivity check.
- `GET /health/self-test` — Render test-service runtime diagnostics; enabled only when `RUN_RUNTIME_SMOKE_TEST=true`. On PostgreSQL, startup also runs a real CRUD/session-reopen test and removes its unique temporary records.
- `POST /api/v1/sellers/classify` — explainable seller classification without persistence.
- `POST /api/v1/listings/validate` — category/deal validation without persistence.
- `POST /api/v1/listings` — create or update a source listing; idempotent on `(source, source_listing_id)`.
- `GET /api/v1/listings` — search with property/deal/city/status/price/seller filters and pagination.
- `GET /api/v1/listings/{id}` — one listing, linked property/seller and price history.
- `GET /api/v1/admin/sellers/review-queue` — list sellers flagged for human review (requires `X-Admin-Key`).
- `PATCH /api/v1/admin/sellers/{id}/review` — record an auditable moderator decision (requires `X-Admin-Key`).

### Create/update a listing

Writes require an `X-API-Key` header. The API returns HTTP 503 for writes until `API_WRITE_KEY` is configured, and HTTP 401 for a missing or incorrect key. This avoids leaving public write endpoints open on the test service.

Example body:

```json
{
  "property_type": "apartment",
  "deal_type": "sale",
  "price": 10000000,
  "currency": "RUB",
  "region": "Башкортостан",
  "city": "Уфа",
  "street": "Ленина",
  "house_number": "10",
  "unit_number": "17",
  "area_total_m2": 45,
  "rooms": 2,
  "floor": 3,
  "floors_total": 9,
  "source": "avito",
  "source_listing_id": "listing-123",
  "source_url": "https://source.example/listing-123",
  "photos": ["https://source.example/photo-1"],
  "seller": {
    "source_account_id": "seller-456",
    "source_seller_label": "Собственник",
    "profile_name": "Иван"
  }
}
```

On first ingestion, the API creates an initial price-history record. Re-ingesting the same source ID updates the existing listing; a new price-history row is added only when price or currency changes. Seller classification is recalculated from stored, deduplicated activity and the current source/profile evidence.

### Search examples

- `GET /api/v1/listings?property_type=apartment&deal_type=sale&city=Уфа`
- `GET /api/v1/listings?private_owner_only=true`
- `GET /api/v1/listings?min_price=5000000&max_price=12000000&limit=20`

## Database and deployment

The application accepts `DATABASE_URL`. PostgreSQL URLs are supported through the psycopg 3 driver. When no URL is supplied, the app uses a local SQLite file for development.

- Local example: `DATABASE_URL=sqlite:///./cobalt-realty-test.db`
- PostgreSQL example: `DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME`
- Configure `API_WRITE_KEY` as a secret before enabling ingestion. Configure a separate `API_ADMIN_KEY` secret before enabling seller-review endpoints. The Render test service runs two startup checks: an isolated in-memory workflow test and, when `DATABASE_URL` points to PostgreSQL, a real PostgreSQL persistence test. The PostgreSQL test creates unique temporary listings, updates a price, performs seller review, closes and reopens a database session to verify persistence, and deletes its temporary rows before returning. Render uses `/health/self-test` as its health-check path. Human decisions are stored as manual overrides and cannot be overwritten by later ingestion refreshes. If `contact_fingerprint` is used, send a one-way privacy-safe fingerprint; do not send or store a raw phone number in this field.

Schema changes are managed with Alembic. The API applies pending migrations at startup before serving requests; they can also be run manually with `alembic upgrade head`. The initial baseline skips tables already created by the earlier MVP, and a follow-up migration adds unit/cadastral identifiers without replacing existing listing rows. Do not rely on the Render free service's local SQLite filesystem for durable data: provision PostgreSQL or use the self-managed server before storing important listings.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[test]"
set API_WRITE_KEY=local-dev-key
uvicorn app.main:app --reload
pytest -q
```

On PowerShell, use `$env:API_WRITE_KEY="local-dev-key"`.

## Data-source boundary

This repository does not scrape any marketplace by default. Source integrations must use permitted APIs, partner feeds/exports or other lawful access methods after checking the relevant source terms and privacy requirements. Photo files are not copied automatically; source photo references and media rights are handled separately.

## Checkpoint

Persistent CRUD/search, price history, seller review and versioned Alembic migrations are implemented. The Render test service is connected to a temporary Free PostgreSQL 18 instance in Frankfurt and has test-only write/admin secrets configured. The free database expires on 2027-01-04 and has no built-in backups; do not use it as permanent production storage. Source adapters, ingestion workers, production credentials and production VPS deployment remain future milestones.
