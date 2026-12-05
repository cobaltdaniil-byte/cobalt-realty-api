# Cobalt Realty — project checkpoint

**Checkpoint:** 0.3.0 — first product surface, accounts and customer API keys implemented in code; CI/deployment verification pending  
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

## Existing listing data and source status

The catalogue is connected to the existing listings database, but no real marketplace source adapters or ingestion jobs are implemented yet. It will show records already present in the database, then populate as permitted source feeds or approved manual imports are connected. No fake demo properties are inserted.

## Verification to complete

- Run GitHub Actions for the account/catalog/key lifecycle tests.
- Verify Render deploy and PostgreSQL migration `20261205_0004` completes successfully.
- Check browser pages `/`, `/login`, `/dashboard` and a listing detail route from the user's browser.
- Verify key creation, server-side API read, last-used timestamp and revocation against the deployed PostgreSQL database.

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
4. Connect approved property data sources and ingestion jobs; start with one permitted feed and verify real records end-to-end.
5. Add API usage analytics, quotas and account-level access controls.
6. Plan migration from temporary Render Free PostgreSQL to an approved durable database. Do not upgrade to paid Render without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint; do not repeat already verified work without a concrete failure.
- Preserve the existing website and Android app unless specifically requested.
- Keep uncertain/professional/conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Never assume marketplace scraping is allowed; review source terms and data rights first.
