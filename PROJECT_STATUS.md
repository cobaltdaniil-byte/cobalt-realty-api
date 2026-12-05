# Cobalt Realty — project checkpoint

**Checkpoint:** 0.3.1-dev — Avito public-page importer added behind a one-shot flag; 5 new parser tests pending CI  
**Date:** 2026-12-05  
**Repository:** https://github.com/cobaltdaniil-byte/cobalt-realty-api  
**Branch:** main

## Product direction (confirmed)

Cobalt Realty is a working real-estate data service in the style of Metrapi: a public catalogue where people can browse listings, plus account registration, a customer dashboard and personal API keys so an external website can read the database. Swagger is technical documentation only, not the public product.

## Product features added in 0.3.0

- Main page `/` serves a Cobalt Realty catalogue UI instead of Swagger. It includes filters for city, property category and deal type, listing cards, and a detail-page route.
- The catalogue displays actual persisted listings. It shows an honest empty state when no source records have been imported; it does not invent properties.
- `/login` provides account registration and sign-in.
- `/dashboard` provides a customer account page, multiple named API keys, key-prefix display, last-used information and revocation.
- Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes; browser sessions use random opaque tokens whose hashes are stored in the database. Session cookies are HttpOnly and SameSite=Strict.
- Customer API keys are independent of the internal ingestion/admin secrets. Full keys are returned only once at creation; only a hash and prefix are stored.
- Customer read-only integration endpoints: `GET /api/v1/integrations/listings` and `GET /api/v1/integrations/listings/{id}`, requiring `X-API-Key` or `Authorization: Bearer`. Last-used time is recorded.
- New Alembic migration `20261205_0004` adds `web_users`, `developer_sessions` and `developer_api_keys`; no existing listing rows are rewritten.
- Existing listing ingestion, price history, seller classifier, seller-review workflow, PostgreSQL persistence, and batch upsert are retained.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.## Avito connector — first implementation slice

A conservative Avito HTML search-page importer now exists in `app/sources/avito.py`.

- Makes a single ordinary HTTPS GET to a configurable public search page (default: Ufa apartments for sale).
- Checks Avito `robots.txt` before requesting the page, identifies itself with a Cobalt crawler User-Agent, and uses no cookies, proxies, browser impersonation, fingerprint spoofing, CAPTCHA solvers, retries or challenge bypass.
- Stops on robots denial, HTTP 403/429/439, challenge pages, network errors, unexpected content type or oversized responses.
- Extracts Avito card IDs, original listing URLs, titles, prices, address text, description snippet and photo references from public result-card markers.
- Normalizes only records with a stable source listing ID, original Avito URL and an unambiguous numeric price; unknown property fields remain null rather than guessed.
- Writes through existing idempotent Cobalt persistence, preserving price history and first/last-seen fields.
- Import is disabled by default. `AVITO_IMPORT_ON_STARTUP=true` triggers one page on app startup for a controlled smoke/import run; unset it immediately after that run.

The HTML parser is covered by local fixture tests only. A fixture is not a real listing and is never inserted into the production database. Live Avito response verification is still pending; container DNS cannot resolve `www.avito.ru`, so the next check must run from Render. No public catalog entry is claimed as imported until Render logs confirm created/updated records.

### Part 1 of 5 — current state

- Implemented: one-page request/robots gate/parser/normalizer/persistence hook.
- Pending: live request from Render and actual non-zero real record import.
- Remaining parts: pagination/search coverage; detail-page enrichment; price/status monitoring; scheduler/operational verification.


## Verification completed

- GitHub Actions run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47497692848 completed successfully: **39 passed**, 5 warnings.
- Render deployment `dep-dc9sdtcs728c738a3gn0` for commit `390d00b8fcc3e17333e825dd3019d6661d6faeac` reached `live`.
- Render startup logs confirm PostgreSQL (`PostgresqlImpl`) and successful Alembic upgrade `20261205_0003 -> 20261205_0004`.
- CI exercises registration, login, session cookies, API-key generation, protected external listing reads, key revocation, and logout on an isolated test database.
- Public interactive browser check against Render from this execution environment is still not independently confirmed; the user can open the site links below in their own browser.

## Live test links

- Product home / property catalog: https://cobalt-realty-api-test-4i30.onrender.com/
- Sign in / registration: https://cobalt-realty-api-test-4i30.onrender.com/login
- Customer dashboard: https://cobalt-realty-api-test-4i30.onrender.com/dashboard
- Technical API documentation: https://cobalt-realty-api-test-4i30.onrender.com/docs

## Render test environment

- Service: `cobalt-realty-api-test-4i30`, Frankfurt / Free.
- URL: https://cobalt-realty-api-test-4i30.onrender.com
- Dashboard: https://dashboard.render.com/web/srv-dc9rfvek1f9s73ft5dmg
- Existing PostgreSQL: `cobalt-realty-api-test-db`, PostgreSQL 18, Frankfurt, Free, 1 GB.
- Render reports free database expiry **2027-01-04 07:45:09 UTC**. It has no built-in backups; do not rely on it for durable production data or store important customer records permanently.
- `DATABASE_URL` comes from Render's internal database connection. The PostgreSQL external IP allowlist remains empty.
- Existing test-only `API_WRITE_KEY` and `API_ADMIN_KEY` remain Render secrets and are not committed.
- No paid plans, databases, or third-party resources were added.

## Not implemented yet

- Email verification, password reset and login rate limiting.
- Full production security review and abuse protections before opening public registration widely.
- Source marketplace adapters, ingestion workers, data-rights review and scheduled refresh.
- Moderation UI and property merge-resolution interface.
- Durable production database, backups, VPS migration and production domain.
- API usage quotas, billing/subscriptions and usage analytics.

## Product roadmap

1. Confirm this 0.3.0 vertical slice passes CI and deploys with the new PostgreSQL migration.
2. Finish the catalogue experience: richer filters, map, image gallery, seller/owner presentation and saved searches.
3. Build the moderation workspace for classifying sellers and resolving duplicate properties.
4. Resolve Avito's whole-marketplace data access through a supported partner agreement or a licensed provider that permits downstream re-display; then implement and test the first real Avito import. Do not bypass the internal endpoint's CAPTCHA/firewall.
5. Add API usage analytics, quotas and account-level access controls.
6. Plan migration from temporary Render Free PostgreSQL to an approved durable database. Do not upgrade to paid Render without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint; do not repeat already verified work without a concrete failure.
- Preserve the existing website and Android app unless specifically requested.
- Keep uncertain/professional/conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Do not use Metrapi or a third-party aggregator database as the production source. Verify each connector and the applicable display/processing rights; do not bypass authentication, CAPTCHA, signed gates or rate limits; do not insert synthetic listings.
