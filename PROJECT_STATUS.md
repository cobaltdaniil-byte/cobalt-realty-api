# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.2.4 — Render runtime self-test (CI and rollout pending)  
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

- FastAPI app with `/health` and database readiness endpoint `/health/ready`.
- SQLAlchemy persistence for sellers, canonical property objects, source listings, price history, seller-classification evidence and 30-day activity snapshots.
- PostgreSQL connection support through `DATABASE_URL` / psycopg 3 and SQLite fallback for local development.
- Alembic versioned migrations; migrations run automatically before the app starts serving and can also be run with `alembic upgrade head`.
- Initial migration handles tables that may already exist from the earlier MVP; additive migration adds `unit_number` and `cadastral_number`.
- `POST /api/v1/listings`: create/update a source listing, idempotent on `(source, source_listing_id)`.
- `GET /api/v1/listings`: category, deal, city, status, price, seller and pagination filters.
- Strict `private_owner_only` filter: only classifier-confirmed `private_owner` records with `needs_review=false`.
- `GET /api/v1/listings/{id}`: listing, property/seller details and price history.
- Initial price is recorded; later history rows are added only when price or currency changes.
- Seller activity counts distinct canonical property records in the last 30 days, not raw listing rows; activity snapshots and evidence are retained.
- Classifier distinguishes `private_owner`, `agent`, `agency`, `developer`, `unknown`, preserving confidence, version, reasons and review status.
- Safer cross-source matching: houses use address/coordinates and property details; apartments and commercial units require unit number; land plots require cadastral number. Ambiguous ads remain separate.
- Listing writes require `X-API-Key`; they return 503 until `API_WRITE_KEY` is configured and 401 for a wrong key.
- Manual seller review uses a separate `X-Admin-Key` / `API_ADMIN_KEY`. Decisions are stored with reviewer/time/note and persist across future ingestion runs.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Verified CI

- Latest workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47494515310
- Application code commit: `33a456c378c72f072685ff6640501599875778c8`; checkpoint-only follow-up: `8e9e55fc1a11b75d20cb034ec01653c6773ee5ba`.
- Result: **32 passed**, 5 dependency/configuration deprecation warnings. No test failures.
- Earlier migration-only run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47493832714 — 29 passed.

## Render test environment

- Service: `cobalt-realty-api-test-4i30`, Frankfurt / Free.
- URL: https://cobalt-realty-api-test-4i30.onrender.com
- Dashboard: https://dashboard.render.com/web/srv-dc9rfvek1f9s73ft5dmg
- Last confirmed application version: `0.2.3`, code commit `33a456c378c72f072685ff6640501599875778c8`.
- Render deployment `dep-dc9rr8q9lscs739tle60` finished with status `live`.
- Startup logs explicitly confirm Alembic upgrades `20261205_0001`, `20261205_0002` and `20261205_0003`; the third migration adds persistent manual seller-review fields.
- Render reports the service as live and emits `Your service is live`; internal startup/health checks passed.
- Render internal health-check requests returned HTTP 200 after startup.
- No PostgreSQL database has been provisioned; neither `API_WRITE_KEY` nor `API_ADMIN_KEY` has been configured. Write and admin endpoints remain disabled until these secrets are set.
- Without `DATABASE_URL`, the test service uses its local SQLite fallback. Do not store important listings there; this is not durable production storage.
- An external curl/browser probe from the execution environment was not completed due DNS restrictions; internal Render health checks and deployment events were used to verify rollout.

- Runtime smoke test runs on Render startup against an isolated in-memory SQLite database and checks listing creation, idempotent updates, price history, strict owner filter and manual review. Render health checks use `/health/self-test` when this version is deployed.

## Not implemented yet

- PostgreSQL instance and connection secret.
- Secure provisioning of `API_WRITE_KEY` and `API_ADMIN_KEY`.
- Marketplace source adapters, ingestion workers and source-specific label validation using real examples.
- Property merge-resolution workflow; seller review endpoints are implemented.
- Production VPS deployment and tested database migration procedure.

## Next steps

1. Verify the 0.2.4 Render runtime smoke test and health-check route.
2. After explicit approval, provision PostgreSQL and set `DATABASE_URL`, `API_WRITE_KEY` and `API_ADMIN_KEY` as secrets.
3. Run migration `alembic upgrade head` against PostgreSQL and verify database readiness.
4. Implement permitted source adapters and ingestion workers after reviewing platform access terms and data rights.
5. Add a property merge-resolution workflow and a small moderator interface for the review endpoints.
6. Prepare deployment and database migration to the user's own VPS.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not alter the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown, professional and conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Never treat heuristic address matching as guaranteed duplicate resolution.
