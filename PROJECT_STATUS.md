# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.2.4 — Render runtime smoke-test passed  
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

## Implemented

- FastAPI app with `/health`, `/health/ready` and test-service diagnostics at `/health/self-test`.
- SQLAlchemy persistence for sellers, canonical property objects, source listings, price history, seller-classification evidence and 30-day activity snapshots.
- PostgreSQL connection support through `DATABASE_URL` / psycopg 3 and SQLite fallback for local development.
- Alembic versioned migrations; migrations run automatically before the app starts serving and can also be run with `alembic upgrade head`.
- Initial migration handles tables that may already exist from the earlier MVP; additive migrations add unit/cadastral identifiers and persistent manual seller-review fields.
- `POST /api/v1/listings`: create/update a source listing, idempotent on `(source, source_listing_id)`.
- `GET /api/v1/listings`: category, deal, city, status, price, seller and pagination filters.
- Strict `private_owner_only` filter: only classifier-confirmed `private_owner` records with `needs_review=false`.
- `GET /api/v1/listings/{id}`: listing, property/seller details and price history.
- Initial price is recorded; later history rows are added only when price or currency changes.
- Seller activity counts distinct canonical property records in the last 30 days, not raw listing rows; activity snapshots and evidence are retained.
- Classifier distinguishes `private_owner`, `agent`, `agency`, `developer`, `unknown`, preserving confidence, version, reasons and review status.
- Safer cross-source matching: houses use address/coordinates and property details; apartments and commercial units require unit number; land plots require cadastral number. Ambiguous ads remain separate.
- Listing writes require `X-API-Key`; Render test service has a test key configured.
- Manual seller review uses a separate `X-Admin-Key` / `API_ADMIN_KEY`; Render test service has a test admin key configured. Decisions retain reviewer/time/note and persist across future ingestion runs.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Verified CI

- Workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47495006422
- Tested commit: `2831a08336096eb1ee2fb11ecd735b850e1e378a`
- Result: **33 passed**, 5 dependency/configuration deprecation warnings. No test failures.
- Runtime smoke-test covers listing create, idempotent update, price history, strict owner filter, seller-review queue and manual-review override persistence.

## Render test environment

- Service: `cobalt-realty-api-test-4i30`, Frankfurt / Free.
- URL: https://cobalt-realty-api-test-4i30.onrender.com
- Dashboard: https://dashboard.render.com/web/srv-dc9rfvek1f9s73ft5dmg
- Current code commit: `2831a08336096eb1ee2fb11ecd735b850e1e378a`.
- Deployment: `dep-dc9ruqu7bikc7395ipbg`, status `live`.
- Render Blueprint is in sync; health-check path is `/health/self-test`.
- `RUN_RUNTIME_SMOKE_TEST=true` is set in the test Blueprint. On startup, the service executes the smoke scenario against an isolated in-memory SQLite database. The scenario leaves no sample listings in the running service's working database.
- The Render deployment reached `live` with `/health/self-test` configured as its health-check path. This endpoint checks the service database connection and returns success only after the runtime smoke scenario has completed.
- The runtime smoke-test logic also passed in GitHub CI as part of the 33 passing tests.
- `API_WRITE_KEY` and `API_ADMIN_KEY` were set as Render secrets; their values are not stored in Git.
- No PostgreSQL database has been provisioned. Without `DATABASE_URL`, the test service uses its local SQLite fallback; do not store important listings there because the Free service filesystem is not durable.
- An external curl/browser probe from the execution environment was not completed due DNS restrictions. Do not claim an externally initiated POST request was verified; the evidence is GitHub HTTP tests plus Render's successful runtime health-check.

## Not implemented yet

- PostgreSQL instance and connection secret.
- Marketplace source adapters, ingestion workers and source-specific label validation using real examples.
- Property merge-resolution workflow and a small moderator interface for the review endpoints.
- Production VPS deployment and tested database migration procedure.

## Next steps

1. After explicit approval, provision PostgreSQL and set `DATABASE_URL` as a Render secret.
2. Run migration `alembic upgrade head` against PostgreSQL and verify database readiness.
3. Implement permitted source adapters and ingestion workers after reviewing platform access terms and data rights.
4. Add a property merge-resolution workflow and a small moderator interface for the review endpoints.
5. Prepare deployment and database migration to the user's own VPS.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not alter the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown, professional and conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Never treat heuristic address matching as guaranteed duplicate resolution.
