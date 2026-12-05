# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.2.6 — idempotent batch ingestion implemented; Render deployment pending  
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

- `POST /api/v1/listings/batch`: accepts 1–100 validated listings per request; every item must include `source_listing_id`; each item is committed independently and the response reports created/updated/rejected counts. Repeated source IDs update the existing listing and append price history only when price or currency changes.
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

- Workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47496147410
- Tested commit: `a70ccfea2fb08031ad20a8e21e2eb5ac0bc0f9b4`
- Result at version 0.2.5: **34 passed**, 5 dependency/configuration deprecation warnings. No test failures.
- Batch-ingestion commit `05af20bfed26b17516d4b66835aabf28e13c08b3`: workflow run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47496478969 completed successfully with **36 passed**, 5 warnings.
- SQLite runtime tests cover listing create, idempotent update, price history, strict owner filter, seller-review queue and manual-review override persistence.
- A database persistence test also closes and reopens a new SQLAlchemy session, checks stored listing and price history, verifies human-review persistence, and ensures temporary records are removed.

## Render test environment

- Service: `cobalt-realty-api-test-4i30`, Frankfurt / Free.
- URL: https://cobalt-realty-api-test-4i30.onrender.com
- Dashboard: https://dashboard.render.com/web/srv-dc9rfvek1f9s73ft5dmg
- Last confirmed live application commit: `a70ccfea2fb08031ad20a8e21e2eb5ac0bc0f9b4` (version `0.2.5`), deployment `dep-dc9s58cs728c7389rjl0`, status `live`.
- New application commit: `05af20bfed26b17516d4b66835aabf28e13c08b3` (version `0.2.6`), GitHub CI run `47496478969`: **36 passed**. Render deployment `dep-dc9s75ojp5vs739rcf0g` was `build_in_progress` at this checkpoint; do not treat `/api/v1/listings/batch` as live until deployment status and new startup logs confirm it.
- Render Blueprint is in sync; health-check path is `/health/self-test`.
- `DATABASE_URL` is supplied by Render from the internal connection string of the existing PostgreSQL resource; the credential is not stored in Git. External PostgreSQL connections remain blocked by its empty IP allowlist.
- PostgreSQL resource: `cobalt-realty-api-test-db`, PostgreSQL 18, Frankfurt, Free plan, 1 GB. Render reports expiry at **2027-01-04 07:45:09 UTC**. The free instance is temporary and has no built-in backups; do not rely on it for permanent production data.
- Startup logs for the current instance explicitly show `Context impl PostgresqlImpl` and transactional DDL. Alembic migrations `20261205_0001`, `20261205_0002` and `20261205_0003` had already been applied.
- `RUN_RUNTIME_SMOKE_TEST=true` is set. Startup first runs the isolated in-memory workflow test, then a PostgreSQL test that creates unique temporary rows, changes price, records a moderator decision, opens a new session to verify persistence, and removes all test rows. The Render health-check returns success only when both tests finish; the current deployment reached `live`.
- The current service uses PostgreSQL, not the local SQLite fallback. The earlier SQLite-backed deployment was superseded.
- `API_WRITE_KEY` and `API_ADMIN_KEY` are configured as Render secrets; their values are not stored in Git.
- An external curl/browser probe from the execution environment was not completed due DNS restrictions. Do not claim an externally initiated POST request was verified; the evidence is GitHub HTTP tests plus Render's successful runtime health-check.

## Not implemented yet

- PostgreSQL instance and connection secret.
- Marketplace source adapters, ingestion workers and source-specific label validation using real examples.
- Property merge-resolution workflow and a small moderator interface for the review endpoints.
- Production VPS deployment and tested database migration procedure.

## Next steps

1. Verify Render deployment `dep-dc9s75ojp5vs739rcf0g` reaches `live`; then test the public `/health/self-test` and `/api/v1/listings/batch` endpoint.
2. Implement permitted source adapters and ingestion workers after reviewing platform access terms and data rights.
3. Add a property merge-resolution workflow and a small moderator interface for the review endpoints.
4. Plan migration from the temporary Free PostgreSQL instance to the user's own VPS or another approved durable database. Do not upgrade to a paid Render database without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not alter the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown, professional and conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Never treat heuristic address matching as guaranteed duplicate resolution.
