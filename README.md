# Cobalt Realty

## Go / MySQL static application migration

The isolated migration branch `migration/next-go-mysql-static-2026-12-21` contains the new target stack: a Next.js / React / TypeScript frontend built with static export, a Go / Gin / GORM API, MySQL 8.4 storage, and independent feed, Telegram-delivery and reconciliation workers. It is not the active production deployment until a separately approved cutover and data migration are completed.

### Initial administrator setup

1. Generate a one-time bootstrap secret on the server: `openssl rand -hex 32`.
2. Set it as `ADMIN_BOOTSTRAP_TOKEN` in the server's environment (Compose reads it from `.env`). Never put this value in the frontend or commit it to Git.
3. Open `/admin/setup/` and enter the bootstrap secret to create the first administrator. Possession of this server-only secret verifies the bootstrap administrator account, so it can sign in immediately.
4. Sign in at `/admin/login/`, configure encrypted SMTP settings in the administrator integration page, and use **Проверить почту** to confirm delivery.
5. Remove `ADMIN_BOOTSTRAP_TOKEN` from the server environment and restart the API service. MySQL also records completion under a locked one-time bootstrap row, so subsequent requests cannot create another first administrator. Later administrators and normal users must confirm their email before signing in.
6. Additional administrators can be created or have their roles changed from the protected Administrators section.

The first bootstrap administrator is immediately email-verified because setup requires the server-only bootstrap token and can sign in before SMTP is configured. Additional administrator accounts and ordinary users must confirm their email; configure SMTP first so their verification links can be delivered.

The initial-admin endpoint is disabled when `ADMIN_BOOTSTRAP_TOKEN` is absent and refuses to run after bootstrap completion. The existing production site remains unchanged by work on this branch.

Cobalt Realty is a real-estate data product: a public property catalog, customer account area and a read API for connecting external websites and applications.

## Product surface

- `/` — property catalogue after verified-account sign-in, with city, region, address, property type, deal type, price and area ranges, room count, year built, source, seller and government-criteria filters. Matching objects receive a **Подходит под ГОС** badge; it is a data filter, not a guarantee of state-program approval.
- `/register`, `/login`, `/verify-email`, `/forgot-password`, `/reset-password` — account registration, sign-in and email recovery.
- `/map` and `/listing?id=...` — map search and authenticated listing details.
- `/dashboard`, `/profile`, `/partner` — saved searches, Telegram, CRM API keys, support conversations, profile, referral rewards and payout requests.
- `/admin/setup`, `/admin/login`, `/admin` — one-time first-admin setup and protected site administration.
- `/privacy` and `/terms` — legal-document placeholders that must be reviewed and completed before public launch.

The catalog uses real records in the database. It intentionally displays an empty state until permitted source feeds or manually supplied records are connected; it does not fabricate sample properties.

## Catalogue card badges

Cards distinguish confirmed private owners from agents, agencies, developers and unknown/review-needed seller records. Only a non-reviewed-risk `private_owner` label is presented as confirmed. Cards also show the number of usable source photos when multiple photos exist. Current unsaved filter values can be saved directly without first running the search.

## Listing detail pages

Listing details include the available source photos in a thumbnail gallery, property facts, seller classification/review status, and recorded price history. When a source supplies valid coordinates, the detail page embeds an OpenStreetMap view centred on a rounded approximate area; unauthenticated REST and web catalogue reads also round valid coordinates server-side to three decimal places. Exact source coordinates remain in the database, internal ingestion responses and customer integrations authenticated with a personal API key. The page does not geocode text-only addresses. Catalogue cards show structured street and house number when available. A seller is only labelled a confirmed private owner when the stored classifier says `private_owner` and the record is not flagged for review. Unknown or review-needed sellers remain explicitly unconfirmed.

> **Legacy documentation boundary:** the sections below describe features and endpoints from the previous Python/FastAPI + PostgreSQL implementation. They are retained as historical reference only; they are not a claim that those routes or admin tools have already been ported to the Go/MySQL branch. For the new stack, use `docs/MIGRATION_NEXT_GO_MYSQL.md` and `docs/DEPLOY_NEXT_GO_MYSQL.md`.

## Legacy Python/PostgreSQL — seller moderation

Administrators can use `/moderation` to review sellers flagged by the automatic classifier. Enter the configured `API_ADMIN_KEY` once; the server issues an eight-hour signed, HttpOnly, SameSite=Strict session cookie. The raw admin key is not stored in browser storage or sent with later review actions.

- `POST /api/v1/moderation/session` — exchange the admin key for a short-lived browser session.
- `GET /api/v1/moderation/session` / `DELETE /api/v1/moderation/session` — check or end the session.
- `GET /api/v1/moderation/sellers` — list pending sellers with classifier reasons and activity counters.
- `PATCH /api/v1/moderation/sellers/{seller_id}` — save a reviewed seller type, reviewer and audit note.

Manual decisions use the same persistent review path as the existing administrator API and take precedence over future automatic ingestion.

## Saved searches

Signed-in users can save up to 25 named search filters, reopen them from the dashboard on any device, and delete them. The filter set includes city, district, category, deal type, price and total-area ranges, room count, confirmed-private-owner-only and sort order.

- `GET /api/v1/account/saved-searches` — list the current user's saved searches.
- `POST /api/v1/account/saved-searches` — save a named filter set.
- `DELETE /api/v1/account/saved-searches/{search_id}` — delete one of the current user's saved searches.

Saved searches are private to the account that created them.

## Customer API keys

Each customer can create separate keys for their own websites or services. A new key is shown once at creation. Only a SHA-256 hash and a short prefix are stored. Keys can be revoked independently.

Read listings from a server-side integration:

```http
GET /api/v1/integrations/listings?city=Уфа&property_type=apartment&deal_type=sale
X-API-Key: cbr_live_...
```

The same endpoint accepts `Authorization: Bearer cbr_live_...`. Optional search parameters include `city`, `district`, `property_type`, `deal_type`, `min_price`, `max_price`, `min_area`, `max_area`, `rooms` and `private_owner_only`. Listing reads are paginated (up to 100 records per request). A key's last-used timestamp is updated on successful authentication. Do not put an API key in browser JavaScript or a mobile app; keep it on the external server.

## Accounts and sessions

- `POST /api/v1/account/register` — create an account (email, display name and password).
- `POST /api/v1/account/login` — sign in.
- `POST /api/v1/account/logout` — revoke the current browser session.
- `GET /api/v1/account/me` — current account.
- `GET/POST /api/v1/account/api-keys` — list or create named integration keys.
- `DELETE /api/v1/account/api-keys/{id}` — revoke a key.

Passwords are stored as PBKDF2-HMAC-SHA256 hashes with per-user random salts. Browser sessions use opaque random tokens; only token hashes are persisted. Session cookies are HttpOnly and SameSite=Strict, with Secure enabled for HTTPS requests. Customer sign-in, moderator administrator-key login, and internal `X-Admin-Key`/`X-API-Key` credentials are limited to 8 failed attempts per 15 minutes per client-IP/credential scope; successful authentication clears the corresponding failures; a blocked request returns HTTP 429 with `Retry-After`. Only a keyed HMAC digest is stored for rate-limit tracking, not the raw email or IP.

## Listing scope and data model

| Category | Sale | Rent |
|---|---:|---:|
| Apartments | Yes | Yes |
| Houses | Yes | Yes |
| Land plots | Yes | No |
| Commercial property | Yes | Yes |

A physical property is stored separately from source advertisements. One property can be linked to several source listings. Each source listing retains its source URL, platform ID, current price/status, photo references and price history.

Cross-source matching is deliberately conservative. Houses can be matched by a city-qualified full address or exact coordinates plus property details; street and house number without a city do not form an address key. Apartments and commercial units require an explicit unit number **and** either city + street + house number or both exact coordinates. A city name and unit number alone, or street + house without city, never form a canonical key. Land plots require a cadastral number. Ambiguous listings stay separate rather than risking a false merge.

Seller classification distinguishes `private_owner`, `agent`, `agency`, `developer` and `unknown`. The `private_owner_only` filter only includes confirmed private owners whose records do not need review. Manual moderation decisions are retained across future ingestion runs.

## Internal ingestion API

The operator-side `API_WRITE_KEY` remains separate from customer read keys:
- `POST /api/v1/listings` — create/update one source listing.
- `POST /api/v1/listings/batch` — idempotently ingest up to 100 source listings.
- `GET /api/v1/listings` and `GET /api/v1/listings/{id}` — internal catalogue reads.
- `GET /api/v1/admin/sellers/review-queue` and `PATCH /api/v1/admin/sellers/{id}/review` — moderation, protected by a separate `API_ADMIN_KEY`.

Source integrations must use permitted APIs, partner feeds, exports or other lawful access methods after checking the relevant source terms and privacy requirements. No marketplace scraping is assumed.

## Authorized partner feeds

The administrator can register a partner feed after recording the contractual/permission reference. A feed is restricted to the source keys selected at registration, and can be disabled without deleting its audit history.

- `POST /api/v1/moderation/feeds` — register a partner and its permitted source keys plus the authorization reference.
- `GET /api/v1/moderation/feeds` — list feeds and their latest run status.
- `PATCH /api/v1/moderation/feeds/{feed_id}` — enable or disable a feed.
- `POST /api/v1/moderation/feeds/{feed_id}/runs` — submit a normalized batch of up to 100 authorized listing records.
- `POST /api/v1/moderation/feeds/{feed_id}/runs/yrl` — upload a partner-supplied YRL/XML file (max 5 MiB, 100 offers) for an approved source on an active feed.
- `GET /api/v1/moderation/feeds/{feed_id}/runs` — inspect ingestion history.

All routes require the existing administrator browser session. Each run records created/updated/rejected counts and bounded error details; each listing uses the existing idempotent source/source-listing-ID key and price history. Items from sources not approved on that feed are rejected. JSON batches and partner-supplied YRL/XML files use this audited ingestion path; it is not a crawler or an automatic connection to Avito/Cian/Domclick/Yandex/Youla. Do not register a source until the partner's right to transmit and Cobalt's right to process/display the data have been verified.

The administrator interface for this workflow is available at `/moderation/feeds`. It can register and pause feeds, accept a pasted normalized JSON batch or a partner-supplied YRL/XML file, and show each feed's recent ingestion history. For YRL, the administrator selects the portal from the feed's allow-list and chooses a local file; Cobalt does not download the portal feed itself. The authorization reference is an audit field only; a person must verify the underlying permission documents before enabling a feed.

## Partner YRL format support

A bounded parser for partner-supplied residential YRL XML files accepts a `realty-feed` document, maps supported fields and validates each offer, including required address-or-coordinate location, creation date and seller phone (stored only as a SHA-256 fingerprint). For room offers it accepts `living-space` without an `area` element, per YRL. Cross-source apartment/office identity additionally requires city + street + house + unit, or exact coordinates + unit; house identity requires a city-qualified address or exact coordinates. It conservatively derives street/house number from clear YRL address forms and maps cadastral numbers for land. Apartment and commercial cross-source identity needs a unit number plus either street/house number or both exact coordinates; city plus unit alone is insufficient. The `/moderation/feeds` page lets an administrator select a local XML file for an active feed and approved portal, preview parsed records and validation errors without writing to the database, then explicitly confirm import. If the selected file or source changes after preview, the confirmation is invalidated and the file must be checked again. The end-to-end regression verifies that preview writes nothing, while confirmation imports only valid offers and audits rejected ones. Cobalt does not fetch files from external websites.

## Metrapi catalogue and automatic synchronization

The integrated Metrapi source is the primary catalogue feed for apartments, houses, land plots and commercial property. It is an API client, not a direct Avito/Cian crawler.

- /admin — site administration: Metrapi key, Telegram bot/proxy and the two account slots.
- / — public catalogue with Metrapi crawl-zone selector, exact locality and region, property category, sale/rent, price, floor, building age, land size, commercial purpose, sources, seller and publication-age filters.
- /dashboard — each account's saved searches and personal Telegram connection.
- POST /api/v1/account/saved-searches — saves the current user's filters; a geographic scope (crawl zone, locality or region) is required for background monitoring.
- GET /api/v1/metrapi/cities and GET /api/v1/metrapi/facets — cached Metrapi reference directories. Metrapi documents these reference endpoints as public; the API key is never sent to the browser.

The Metrapi key, Telegram Bot Token and SOCKS5 credentials are encrypted with Fernet before storage in PostgreSQL. APP_ENCRYPTION_KEY must be a persistent Fernet key shared by the web service and worker. Losing or rotating it makes previously stored credentials unreadable; back it up separately and do not commit it.

### First account and two-user limit

Set SITE_BOOTSTRAP_TOKEN in the server environment before first registration. The first account is the site administrator and must provide this token in the registration form. After the first account exists, public registration is closed. The administrator creates the second account in /admin. The application allows at most two active accounts; disabling the second account frees its active slot.

### Worker

Run exactly one worker process against the same PostgreSQL database and the same APP_ENCRYPTION_KEY as the web service. The worker applies the existing Alembic migrations, seeds each saved search via /v1/items, then polls independent /v1/feed cursors for each distinct geography and the shared /v1/feed/delisted cursor. All keyed Metrapi reads pass through one database-backed rate gate, at least 2.2 seconds apart. A cursor-expiry 410 triggers an idempotent resynchronization without generating a burst of initial Telegram notifications.

Telegram uses one bot for the application, but each account links its own private chat with a single-use 20-minute link. New events are matched against that account's saved searches. Outgoing notifications are stored in a PostgreSQL outbox and retried after temporary Bot API/proxy errors. Overlapping saved searches do not send the same event twice to one user.

Example systemd unit: deploy/systemd/cobalt-realty-worker.service.example. Adjust the user, repository path and environment file to the actual VDS deployment.

Set these server-side environment variables (never in browser configuration):

| Variable | Purpose |
| --- | --- |
| DATABASE_URL | Shared PostgreSQL connection string |
| APP_ENCRYPTION_KEY | Persistent Fernet key for stored credentials |
| SITE_BOOTSTRAP_TOKEN | One-time first-admin registration token |
| API_WRITE_KEY | Existing internal listing-write API secret |
| API_ADMIN_KEY | Existing moderation API secret |

Enter the Metrapi key at /admin after signing in as the site administrator. Enter the shared Telegram Bot Token and, when needed, SOCKS5 host/port/user/password there as well. Each user then connects their own Telegram chat from the dashboard. Do not send any of these values in chat, source code, issue comments or commits.

The Go API additionally uses the encrypted SMTP settings in `/admin` (`smtp_host`, `smtp_port`, `smtp_username`, `smtp_password`, `smtp_from`). Port 465 uses implicit TLS; other ports must advertise STARTTLS. Account registration sends a 24-hour email-verification link. Password recovery sends a single-use reset link valid for one hour. SMTP credentials remain encrypted in MySQL and are never returned to the browser. Use the **Проверить почту** action in the admin integration panel to send a diagnostic email to the signed-in administrator.

The older optional direct-Avito sitemap/import startup hooks are disabled unless ENABLE_LEGACY_AVITO_STARTUP_HOOKS=true is explicitly set. Metrapi synchronization does not need those hooks.

## Database and deployment

The app uses PostgreSQL through `DATABASE_URL` and SQLite for local development. Alembic migrations run on startup. Render currently hosts the test service in Frankfurt, connected to a temporary Free PostgreSQL database. That free database expires on **2027-01-04** and has no built-in backups; it is not permanent production storage. No paid resources have been added.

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


> **Metrapi quota safety (Next.js/Go migration branch):** the shared worker limiter defaults to 500 requests per rolling 24 hours through `METRAPI_DAILY_REQUEST_BUDGET`. Lower this setting if the provider account plan allows fewer requests.
