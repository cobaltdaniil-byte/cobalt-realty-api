# Personal MetraPi Catalogue — project direction

Status: implementation plan, not a deployed integration.

## Product

Build a private, single-owner real-estate catalogue for the owner's own use. The primary web address is intended to be `avito.cobaltinc.ru`; the former `dom.cobaltinc.ru` website is a visual and interaction reference, not a source of code or data unless separately reviewed.

The catalogue must support four property groups:
- Apartments
- Houses and cottages
- Land plots
- Commercial property

The site is not a public marketplace, does not accept seller listings, and does not resell data. Keep the data provider's permitted-use, retention, display, and attribution requirements intact.

## Product experience

- Fast catalogue landing page with a prominent search bar and city selector.
- Category-specific filters; avoid displaying apartment-only fields for land or commercial property.
- Result cards with photo, price, location, key characteristics, source badge, last-updated time, and source link.
- Full listing view with all fields returned by the provider, photo gallery where permitted, map when coordinates are supplied, source metadata, and price observations.
- Sorting, pagination, responsive desktop/mobile layouts, and URL-shareable filters.
- Saved searches represented as named independent feeds/streams.
- New-result notifications to Telegram for matches in saved feeds.
- A personal dashboard for saved streams, notification settings, sync history, source health, and API connection status.
- Single-owner/private access by default. Do not expose public registration unless explicitly requested.

## MetraPi API integration

The MetraPi credential is a production secret and must never be committed to Git, printed in logs, placed in frontend JavaScript, or pasted into chat.

Before implementation:
1. Read the actual API documentation supplied with the user's account.
2. Confirm endpoints, category and city identifiers, pagination/cursors, filtering syntax, response fields, image/source-link rules, rate limits, plan quota, and retention conditions.
3. Confirm which API operations consume quota: search, list/detail, history, forced refresh, etc.
4. Implement a server-side adapter only for documented endpoints.
5. Keep the API key in a VDS environment file or a protected secret store, readable only by the service account.
6. Redact Authorization headers, API keys, and sensitive URLs from logs.

Do not infer undocumented endpoints or claim availability of fields absent from the actual response schema.

## Synchronization pipeline

- Each saved feed has a canonical query definition and a sync cursor/checkpoint when the provider supports it.
- Run a quota-aware scheduler; stagger feed syncs and obey provider retry/rate-limit instructions.
- Store source records idempotently using provider listing ID + source identifier.
- Record each observation and price change instead of overwriting history.
- Track last_seen, last_successful_sync, provider update time, status, and source errors separately.
- A missing result in one search response must not automatically mark an item as removed. Only use an explicit provider status or a documented confirmation flow.
- A failed feed must not stop other feeds.
- Keep an operator-visible sync ledger with counts and errors.

## Saved feeds and Telegram

Each saved feed stores:
- Name
- City/region
- Property category
- Deal type (sale/rent where applicable)
- Price and category-specific parameters
- Notification enabled/disabled
- Last successful sync and last processed watermark

Telegram notifications should be sent only for newly discovered matching listings, not every repeat sync. Store a notification fingerprint/idempotency key to prevent duplicate alerts. Include a short summary, price, city/address where available, photo if permitted, and link to the original provider listing.

Bot token and chat ID are secrets stored on the VDS only. Provide a test-notification action and delivery status in the private settings area.

## Data model

Reuse and extend the existing API's separate PropertyObject and SourceListing design:
- PropertyObject: normalized property identity and category-specific facts.
- SourceListing: provider ID, URL, current source price/status, allowed source fields and image references.
- PriceObservation: append-only price history.
- SavedSearch: private named feed and filters.
- FeedSyncRun: run start/end, status, requested/returned/created/updated counts and bounded error details.
- NotificationDelivery: feed, source listing, dedupe fingerprint, sent time, Telegram message ID and delivery status.

Cross-source matching stays conservative. Do not merge records solely because city, price, or area match. Use category-specific identity keys and keep ambiguous candidates separate for review.

## Application architecture

- Existing repository remains the canonical backend and web product.
- PostgreSQL remains the persistent database.
- FastAPI serves the web catalogue and JSON API.
- MetraPi API integration runs server-side.
- A separate Android client can later consume the same authenticated REST API; no scraping logic or MetraPi secret belongs in the Android app.
- The existing `Nedvizhimost-Android` repository is the starting place to inspect for the future Android client; it currently documents a WebView wrapper for `dom.cobaltinc.ru`, so a genuinely native client will require new native screens rather than embedding the API key.

## Deployment boundaries

- Target: existing VDS and `avito.cobaltinc.ru`.
- Reuse the domain and TLS certificate; replace the old Avito Monitor application only after checking active Nginx configuration.
- Do not install the new site over Sky Messenger paths or databases.
- Keep backups before moving or replacing any service.
- Do not deploy the current test Render database as production. Use the VDS PostgreSQL database for persistent production data.
- The old DUF89 parser and its panel have been moved into a private VDS backup during uninstall; the uninstall workflow's final Nginx scan reported another matching configuration reference and needs a targeted active-config inspection before the new virtual host is installed.

## Current implementation base

The existing codebase already includes:
- FastAPI application and PostgreSQL models for apartments, houses, land, and commercial property.
- Separate property and source-listing records.
- Price history and conservative deduplication rules.
- A web catalogue, listing detail page, saved searches, account routes, and moderation tools.
- An internal ingestion API and audited partner-feed import workflow.

This file defines the MetraPi personal catalogue direction. It does not claim that the MetraPi API has been connected or that the new domain is deployed.
