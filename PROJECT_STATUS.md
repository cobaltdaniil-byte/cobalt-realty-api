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

The first source wave is fixed as: **Avito, Cian, Domclick, Youla and Yandex Realty**.

The catalogue is connected to the existing listings database, but no marketplace source adapter or ingestion job is active yet. For Avito, the public frontend route `/web/1/js/items` is an internal endpoint (not an official public-marketplace API) and is protected by firewall/CAPTCHA; the reviewed Avito Terms of Use prohibit automated extraction/reuse of third-party listing content outside the normal interaction path. The official Business API is account-scoped and does not provide a documented whole-marketplace search/export. A third-party candidate, ApiAd (`GET /api/avito/search`, `GET /api/avito/ads`), does expose real Avito search/feed data but requires a provider API key; its price, data freshness SLA and downstream republication rights have not been verified. Therefore Avito stage 1 is **blocked pending a supported partner or licensed-provider acquisition route**. No real records have been imported, no paid provider has been connected, and no demo properties have been inserted.

Deeper research also found candidate frontend search interfaces on other sites, which remain unverified and must not be used to bypass access controls:

- **Avito:** candidate public frontend search endpoint `https://www.avito.ru/web/1/js/items` (GET), observed in an open-source monitor. Separate from Avito Business API, which is account-oriented.
- **Cian:** candidate public frontend search endpoint `https://api.cian.ru/search-offers/v2/search-offers-desktop/` (POST JSON). This is a frontend search interface, not a documented redistribution contract.
- **Domclick:** candidate JSON catalogue endpoint `https://offers-service.domclick.ru/research/v5/offers/`. A public code example uses it; the endpoint may return 403/429 and is not documented as a stable public developer API.
- **Yandex Realty:** public search HTML embeds initial results in `window.INITIAL_STATE.search.offers.entities` (around 20 results in the observed implementation). Deeper infinite-scroll uses a signed gate API; Cobalt must not bypass that gate or its access controls.
- **Youla:** official XML/YML integration found is an upload mechanism for publishing a user's own inventory to Youla, not an export of the public catalogue. A current third-party API `/api-youla/ads` exists through Rest-App, but that is an external aggregator's database, not Youla's own API. No durable self-operated public read endpoint has yet been confirmed.

### Third-party aggregate feeds found (research only)

- **InPars:** `GET/POST https://inpars.ru/api/v2/estate`, JSON/XML. Its documented source IDs explicitly include Avito=1, Cian=2, Youla=5, Yandex Realty=13 and Domclick=22. Up to 1,000 records/request; 10 requests/min. Paid access is priced by region and sale/rent selection (published price: 3,000 RUB/30 days; Moscow is double). This proves an all-five feed exists commercially, but it is another vendor's collected database, not a source-native feed and not the independent Cobalt ingestion route.
- **Rest-App:** published JSON/XML endpoints for Cian and Youla and a shared account for Avito, Cian, Youla and other sites. Published access: 15-day trial, then from 4,000 RUB/30 days and a shared 10,000-ads/day limit. Domclick and Yandex were not confirmed on that common plan.
- **ADS-API:** advertises a collected database and a REST API, but the API Portal catalogue record is marked updated 29 Oct 2025 and says last data updates were December 2024. Do not use it as a fresh primary source without a successful current-data verification.

The technical references, endpoints and limitations are maintained in `docs/SOURCE_INTEGRATION_RESEARCH.md`. These findings are leads for controlled live smoke tests, not claims that adapters already exist or that the endpoints are guaranteed stable. Public visibility or a reachable frontend endpoint does not by itself grant rights to republish photos, descriptions, contact details or personal data. Do not bypass login, CAPTCHA, signed access gates, rate limits or other technical controls. Do not use Metrapi, InPars, Rest-App or ADS-API as Cobalt's production source unless a separate data licence explicitly permits the intended use.

### What we learned from Metrapi's public documentation

Metrapi states that it automatically collects public-source listings. Its public API reveals a pipeline with separate search/discovery and detail refresh stages: its item-refresh endpoint reopens the original listing page; last_seen is refreshed when a listing reappears in search or the card confirms it is live; its 24 Oct changelog says Avito prices are refreshed during daily validity checks; Yandex description provenance distinguishes search feed from card. The service also exposes crawl zones, price history, delisted/relisted event feeds, and stable cross-source duplicate groups.

This strongly supports a source-specific, continuously scheduled crawler architecture. It does not disclose Metrapi's exact internal URLs, infrastructure, anti-bot methods or permissions. Cobalt's own missing layer is the discovery/detail worker + scheduler; database normalization, history, source IDs, upsert and conservative dedupe already exist. Full reconstruction and citations: docs/SOURCE_INTEGRATION_RESEARCH.md.

The catalogue remains honest and empty until real source records are imported. No synthetic demonstration listings are to be inserted.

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
