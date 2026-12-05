# Cobalt Realty — project checkpoint

**Checkpoint:** 0.3.0 — catalog, account registration and customer API keys deployed to Render; 39 tests passing  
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

## Confirmed first marketplace source scope (2026-12-05)

The first source wave is fixed as: **Avito, Cian, Domclick, Youla and Yandex Realty**. The user's spoken name "Yoa" is interpreted as Youla, consistent with the earlier source list.

The catalogue is connected to the existing listings database, but no marketplace source adapter or ingestion job is active yet. The initial source research found no documented public read API that lets an independent service download the entire public property marketplace across these platforms:

- **Avito:** the documented Business API is account-oriented (the seller's own inventory); a general public-marketplace search/export API has not been confirmed.
- **Cian:** the public API requires an account-specific access key requested from Cian support. Its API terms restrict automated collection/copying/distribution through that interface without prior permission. This is not a general public-marketplace feed.
- **Domclick:** the public developer API found during research is for agency chats; the API/statistics material concerns the publisher's own listings. XML feeds are for submitting a partner's inventory to Domclick, not downloading all public listings.
- **Youla:** the official help describes mass publication of one's own advertisements through a tariff; no public read/search API for the full catalogue was found.
- **Yandex Realty:** XML integration is for submitting a partner's inventory. The current terms expressly restrict automated copying, reproduction and commercial/public redistribution of service data without prior written permission.

This is a technical source-access checkpoint, not a legal opinion. Do not treat public visibility as permission to copy/rehost listing descriptions, photographs, seller contact details or personal data. Do not bypass authentication, CAPTCHA, rate limits or other access controls. For each connector, record the exact permitted access basis before activating collection. The product must not use Metrapi's API or database as its source.

The catalogue remains honest and empty until real source records are imported. No synthetic demonstration listings are to be inserted. The detailed source-by-source findings and next integration steps are in docs/SOURCE_INTEGRATION_RESEARCH.md.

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
4. Implement the first source connector for the confirmed five-platform scope, beginning with the first source for which a valid read/redistribution channel is confirmed; verify genuine records end-to-end.
5. Add API usage analytics, quotas and account-level access controls.
6. Plan migration from temporary Render Free PostgreSQL to an approved durable database. Do not upgrade to paid Render without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint; do not repeat already verified work without a concrete failure.
- Preserve the existing website and Android app unless specifically requested.
- Keep uncertain/professional/conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Do not use Metrapi as a data source. Verify and record a permitted read/redistribution channel for each of Avito, Cian, Domclick, Youla and Yandex Realty before enabling it; never bypass access controls or insert synthetic listings.
