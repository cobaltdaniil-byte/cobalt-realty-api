# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.2.1 — safer cross-source property matching  
**Date:** 2026-12-05  
**Repository:** https://github.com/cobaltdaniil-byte/cobalt-realty-api  
**Branch:** main

## Locked product scope

| Category | Sale | Rent |
|---|---:|---:|
| Apartments | Yes | Yes |
| Houses | Yes | Yes |
| Land plots | Yes | No |
| Commercial property | Yes | Yes |

## Implemented and committed

- FastAPI application with `/health` and database readiness endpoint `/health/ready`.
- SQLAlchemy persistence models for sellers, canonical property objects, source listings, price history, seller-classification evidence and 30-day seller activity snapshots.
- PostgreSQL connection support through `DATABASE_URL` using psycopg 3; SQLite file fallback for local development.
- `POST /api/v1/listings`: create or update source listings; idempotency key is `(source, source_listing_id)`.
- `GET /api/v1/listings`: filters by category, deal, city, status and price, pagination, seller type and strict `private_owner_only`.
- `GET /api/v1/listings/{id}`: listing, property/seller details and price history.
- Price history records the initial observation and only appends a row when price or currency actually changes.
- Seller activity in the rolling 30-day window is computed from distinct linked property records, not raw listing rows; activity snapshots and classification evidence are retained.
- Seller classes: `private_owner`, `agent`, `agency`, `developer`, `unknown`; conflict and review flags are preserved.
- Conservative cross-source canonical key: houses use address/coordinates and property details; apartments and commercial units require a unit number; land plots require cadastral number. Ambiguous ads remain separate rather than being auto-merged.
- Listing writes are protected by `X-API-Key`; they return 503 until the `API_WRITE_KEY` secret is configured. Reads and health checks remain available.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Verified CI

- Successful workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47492963843
- Tested commit: `99aeb197855fc99fb5bc62a3ce22434cc6214778`
- Result: **25 passed**, 2 dependency deprecation warnings.

## Render test deployment

- Blueprint: `exs-dc9rff0u01pc73b49ukg`
- Service: `cobalt-realty-api-test-4i30` (`srv-dc9rfvek1f9s73ft5dmg`)
- Public URL: https://cobalt-realty-api-test-4i30.onrender.com
- Region/plan: Frankfurt / Free
- Previously verified deployment: commit `d99ebf90850b9f76c8f27789c8b13aeed26ecca9`, build and deploy succeeded.
- Render reports the 0.2.0 API deployment as live and internal health checks return HTTP 200.
- No Render PostgreSQL database has been provisioned. Without `DATABASE_URL`, the service uses its local SQLite file; the Render free service filesystem is not a durable data store.
- Write endpoints remain disabled on Render until `API_WRITE_KEY` is configured.

## Not implemented yet

- PostgreSQL instance and production database connection.
- Versioned Alembic migrations; the current MVP creates missing tables from SQLAlchemy metadata on startup.
- Provisioning and secure delivery of the Render `API_WRITE_KEY`.
- Source adapters, lawful ingestion feeds, scheduled ingestion workers and source-specific label validation against real examples.
- Human review tools for disputed seller classifications and manual property-merge workflow.
- Production VPS deployment and tested database migration.

## Next steps

1. Verify the 0.2.0 Render deployment and health/readiness endpoints.
2. Agree on and provision a PostgreSQL database, then set `DATABASE_URL` and `API_WRITE_KEY` as Render secrets. Do not store important listings in Render's local SQLite file.
3. Add Alembic migrations before changing the deployed database schema beyond this initial model.
4. Implement source ingestion adapters only after checking each source's access terms and data rights.
5. Build seller review and duplicate-resolution tools, then prepare the portable VPS deployment.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not change the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown, professional and conflicted sellers out of the confirmed-private-owner filter.
- Do not infer professional activity from raw listing-row counts; count distinct canonical property records.
- Do not treat heuristic address/coordinate matching as guaranteed duplicate resolution.
