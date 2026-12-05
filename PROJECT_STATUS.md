# Cobalt Realty — project checkpoint

**Checkpoint:** 0.3.2-dev — Avito HTML parser regression fixed; CI run 47502688830 passed; live import not yet verified  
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
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Avito connector — first implementation slice

A conservative Avito HTML search-page importer exists in `app/sources/avito.py`.

- Makes one ordinary HTTPS GET to a configurable public Avito search page (default: Ufa apartments for sale).
- Checks `robots.txt` before requesting the page and identifies itself with a Cobalt crawler User-Agent.
- Does not use cookies, proxies, browser/TLS impersonation, fingerprint spoofing, CAPTCHA solvers, retries or challenge bypass.
- Stops on a robots denial, HTTP 403/429/439, challenge page, network error, unexpected content type or oversized response.
- Extracts listing IDs, source URLs, titles, prices, address text, description snippets and publicly present photo references from result-card HTML.
- Normalizes only records with a stable Avito ID, original Avito URL and unambiguous numeric price; unknown property fields stay empty rather than being guessed.
- Writes through existing idempotent Cobalt persistence, including price-history and first/last-seen updates.
- The one-shot import is opt-in via `AVITO_IMPORT_ON_STARTUP=true`; default is off. A controlled one-time probe deployment was attempted and the flag was returned to `false`. Render application logs did not show an importer result, so the actual outcome could not be confirmed.
- The import now runs in a daemon background thread so a slow source request cannot hold FastAPI application startup.

### Part 1 of 5 — checkpoint

- Implemented: one-page request, robots gate, HTML parser, normalizer and database persistence hook.
- Added parser/normalization regression coverage, including two adjacent listing cards containing `<img>` void elements; CI run 47502688830 completed successfully.
- Not yet verified: a successful live Avito response from Render and a non-zero import of real Avito listings. The controlled one-time probe did not produce observable `AVITO_*` output in Render logs. No demo records were inserted.
- Not yet implemented: pagination across result pages, detailed-card enrichment, daily price/status checks and a recurring scheduler.

The one-time probe produced no observable `AVITO_*` result line in Render logs. The environment flag has been returned to `false`. Treat the Avito source as **not yet connected** until a log confirms the number of real records created or updated. The Render PostgreSQL external IP allowlist is intentionally empty; no change was made to open it for an external database query.


## Verification completed

- GitHub Actions run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47497692848 completed successfully: **39 passed**, 5 warnings.
- Avito HTML parser fix commit `0aa664d1e4aaf972fe31956ed81c5658675ef38d` passed GitHub Actions run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47502688830.
- Parser fix: HTML void elements such as `img` are no longer left on the card stack; a regression test checks that adjacent cards with images remain separate.
- Render code deployment for `0aa664d` reached `live` as deployment `dep-dc9t9acipgvc739nph3g`. A controlled startup probe was attempted with the environment flag temporarily enabled. A follow-up deployment returned it to `false` and reached `live` as `dep-dc9tb3uk1f9s7382o200`.
- Render logs did not expose the `AVITO_*` importer diagnostics; therefore the probe's HTTP result and any imported row count remain unverified. The PostgreSQL IP allowlist remains empty and was not changed. No confirmed live Avito records have been imported.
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
- Avito pagination, detail-page enrichment, price/status monitoring and scheduled refresh; connectors for Cian, Domclick, Youla and Yandex Realty.
- Moderation UI and property merge-resolution interface.
- Durable production database, backups, VPS migration and production domain.
- API usage quotas, billing/subscriptions and usage analytics.

## Product roadmap

1. Confirm this 0.3.0 vertical slice passes CI and deploys with the new PostgreSQL migration.
2. Finish the catalogue experience: richer filters, map, image gallery, seller/owner presentation and saved searches.
3. Build the moderation workspace for classifying sellers and resolving duplicate properties.
4. Complete Avito stages: confirm a permitted live public-page response, import the first real batch, add pagination, detail enrichment and price/status refresh. Do not use paid aggregators or bypass robots/CAPTCHA/firewall controls.
5. Add API usage analytics, quotas and account-level access controls.
6. Plan migration from temporary Render Free PostgreSQL to an approved durable database. Do not upgrade to paid Render without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint; do not repeat already verified work without a concrete failure.
- Preserve the existing website and Android app unless specifically requested.
- Keep uncertain/professional/conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Do not use Metrapi or a third-party aggregator database as the production source. Verify each connector and the applicable display/processing rights; do not bypass authentication, CAPTCHA, signed gates or rate limits; do not insert synthetic listings.
