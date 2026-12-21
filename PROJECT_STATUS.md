# Cobalt Realty — project checkpoint

**Checkpoint:** 0.3.30-dev — Avito bounded public-search pagination; **89 tests pass**; no Avito listings imported yet  
**Date:** 2026-12-05  
**Repository:** https://github.com/cobaltdaniil-byte/cobalt-realty-api  
**Branch:** main



## Avito bounded public-search pagination — 0.3.30-dev

- `app/sources/avito.py` now follows the next numbered `p=` result link only when it stays on the same HTTPS Avito host and the exact same search path. External links, other searches, previous pages and duplicate URLs are ignored.
- The collector defaults to at most 10 result pages, configurable with `AVITO_MAX_PAGES` (hard-capped at 50), and waits 3 seconds between pages by default (`AVITO_PAGE_DELAY_SECONDS` can adjust the delay).
- Each page is normalized and saved through the existing idempotent persistence path. If a later page returns a block/challenge/network error, the run is marked `partial` and earlier successfully saved listings remain; a block on page one is still surfaced as an error. RSS remains a one-document import.
- Added regression tests for safe next-page URL selection, bounded multi-page import and preserving the first page when page two returns HTTP 429.
- Code commit: `a526e707be58f33408273b9c14d9bcca381ede90`. Test commit: `13ce7dee344b0ecf03a878993ce4ab0d81bc5230`.
- GitHub Actions run 47517296689 completed successfully: **89 passed, 5 warnings**.
- This is a parser/collector improvement, not proof of live access. The earlier real Render probes returned HTTP 429 for the public HTML search and a security challenge instead of XML for RSS. No new Avito network probe was made in this checkpoint; **no real Avito listings have been imported and no demo listings were inserted**.
- Next step: perform a single controlled live import only when an ordinary first-page request is permitted/reachable; stop immediately on HTTP 429 or a challenge rather than retrying or evading the restriction.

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

## Product catalogue update — 0.3.6-dev

- The homepage catalogue search exposes city, district, property type, deal type, minimum/maximum price, minimum/maximum total area, exact room count, sort order (newest / cheapest / most expensive), and a strict confirmed-private-owner filter.
- Catalogue requests support offset pagination; the UI loads the next 30 results without discarding the current batch.
- Search parameters are reflected in the page URL and restored on browser back/forward, so a filter set can be bookmarked or shared.
- Signed-in customers can save named searches to their account and reopen them from the dashboard on another device. Saved searches are stored in PostgreSQL in a new `saved_searches` table, scoped to the owning user, limited to 25 per user, and can be deleted by that owner only.
- Customer saved-search endpoints: `GET/POST /api/v1/account/saved-searches` and `DELETE /api/v1/account/saved-searches/{search_id}`. Unauthenticated access is rejected. Filter validation rejects inverted price ranges and the unsupported land-rent combination.
- New migration `20261205_0005` extends the existing accounts schema without modifying existing user, API-key or listing rows.
- The frontend bundle URL is versioned as `/static/product.js?v=0.3.6` for this milestone; a later detail-page update advances it to 0.3.7.
- Tests verify price filters/sorting, private-owner filtering, saved-search creation/listing/deletion, account isolation, validation, and the served JavaScript bundle. CI run 47507452195 and final test-only run 47507668743 both passed **54 tests, 5 warnings**.
- Render application deployment `dep-dc9u3doae00c73dd1g4g` reached `live` at 2026-12-05 10:05:38 UTC. Startup logs confirmed PostgreSQL and migration `20261205_0004 -> 20261205_0005`. The sitemap probe and Avito startup importer were both confirmed `enabled=False`.
- The catalogue still shows an honest empty state until real, permitted property records are available. No mock properties were added; no Avito listing records have been imported.

## Listing detail update — 0.3.7-dev

- Listing detail pages present all source photo references in a gallery: one main photo, scrollable thumbnail buttons, selected-photo state, and a photo counter. The UI safely ignores unusable non-HTTP(S) photo references and shows a clear empty state if no photos are supplied.
- Seller information is a separate detail card. It displays the provided seller/legal-entity name, source classification and its review status. Only a `private_owner` classification that is not flagged for review is displayed as a confirmed private owner; records needing review or with unknown type remain explicitly unconfirmed.
- The detail page shows structured property facts already present in `PropertyObject`, including district, living/kitchen area, land size, address and cadastral number when available.
- Price history is displayed as a chronological list of observed prices when the source listing has more than one observation. No values are inferred or fabricated.
- Frontend asset version is `/static/product.js?v=0.3.7` to avoid stale cached gallery markup.
- Test coverage checks listing detail returns all photo URLs, source seller classification and price history; the served bundle contains gallery, seller-card and price-history UI markers.
- Initial CI run 47508098030 for commit `d73f0640f05d7df9a0766bff14cd49635745b4a1` failed only because two UI tests still expected the old `0.3.6` bundle URL. The application code compiled; the failure was a stale cache-version assertion.
- Follow-up commit `d4164c0558ecd890c3619256e7e0b79a34465471` corrected both test assertions. CI run 47508170033 completed successfully: **55 passed, 5 warnings**.
- Render deployment `dep-dc9u79s9v7es73f6b6o0` for `d4164c0558ecd890c3619256e7e0b79a34465471` reached `live` at 2026-12-05 10:13:52 UTC. Startup logs show PostgreSQL and both Avito flags `enabled=False`.
- Detail gallery/seller metadata relies entirely on fields already present in listing records; this step added no DB schema migration and inserted no records.

## Catalogue card update — 0.3.8-dev

- Catalogue cards now show the seller classification at a glance. A green "Собственник подтверждён" badge appears only when the stored seller type is `private_owner` and the record is not flagged for review. Agents, agencies, developers and unknown/review-needed sellers receive neutral text labels; unknown sellers are never presented as owners.
- Cards show the number of usable source photos when more than one exists.
- The "Save search" action now reads the current filter form before sending the saved-search request. The user no longer has to click "Find" first for their current unsent filter values to be saved.
- The static bundle cache key is now `/static/product.js?v=0.3.8`.
- Tests verify the current bundle cache version, seller status badge, photo-count badge and read-current-form behavior. CI run 47508515133 completed successfully: **55 passed, 5 warnings**.
- Application code commit: `2e6514302d71664c19a90a77f62dbeaf108ee0f9`. Render auto-deploy was queued as deployment `dep-dc9u9648srqc73bidjcg` at 2026-12-05 10:16:57 UTC; confirm its eventual state before claiming 0.3.8 is live.
- This update adds no database migration and no records. No synthetic listings were added. Avito sitemap probe and import remain disabled.


## Property detail filters — 0.3.9-dev

- Added optional catalogue filters for district, exact room count, minimum total area and maximum total area.
- The advanced filter controls are grouped under "Площадь, комнаты и район" so the main search remains compact. Filters are reflected in URL query parameters, restored by browser navigation and persisted in saved searches.
- Server-side validation rejects inverted area ranges. Area and room filters operate on actual `PropertyObject` values and do not infer missing data.
- The same filter capabilities are now exposed by both `GET /web/listings` and the customer-key endpoint `GET /api/v1/integrations/listings`; existing API-key authentication and account scoping are unchanged.
- Saved-search schema accepts `district`, `rooms`, `min_area` and `max_area` as additional optional fields. No database migration was necessary because saved-search filters already use JSONB/JSON.
- Frontend cache version is `/static/product.js?v=0.3.9`.
- Initial CI run 47508703199 failed because `_apply_filters` was extended while the customer integration endpoint still passed its previous argument list. Commit `a96564ec1bb4f7320dd06bad0952f9acd7b9d860` updated that endpoint and extended the API-key integration test.
- CI run 47508847059 passed: **55 passed, 5 warnings**.
- Render deployment `dep-dc9uaus0916s73d19icg` for `a96564ec1bb4f7320dd06bad0952f9acd7b9d860` reached `live` at 2026-12-05 10:21:56 UTC. Startup logs confirmed PostgreSQL and `AVITO_SITEMAP_PROBE_FLAG enabled=False`, `AVITO_IMPORT_STARTUP_FLAG enabled=False`.
- This update adds no database migration and no records. No synthetic listings were added.


## YRL required-field validation — 0.3.21-dev

- YRL offers are rejected when both address and complete latitude/longitude coordinates are absent. A half-specified coordinate pair is rejected instead of silently discarded.
- For `комната` offers, the parser accepts `living-space` without `area`, as allowed by the YRL specification; `room-space` still takes precedence when present. Added a regression test for the living-space-only form.
- The first CI run 47514484286 exposed two older test feeds (land and room) that omitted both address and coordinates; their fixtures now include valid address elements. Dedicated negative tests still verify missing/partial location rejection.
- `creation-date` is now required and must be timezone-aware ISO 8601.
- `sales-agent/phone` is required under the published residential YRL schema. The importer stores only a SHA-256 contact fingerprint, never the clear phone number.
- Added parser tests for missing address/coordinates, partial coordinate pairs, missing creation date and missing seller phone. CI/Render verification pending.
- Source: Yandex official residential YRL specification, sections “Расположение” and “Информация о продавце или арендодателе”: https://yandex.ru/support/realty/ru/feed/requirements-sale-housing.


## Approximate listing location map — 0.3.26

- Listing detail pages embed an OpenStreetMap view only when the persisted property record contains a valid latitude/longitude pair.
- The public marker is rounded to three decimal places to show an approximate area rather than expose the exact source coordinates of a residential property.
- If coordinates are missing or invalid, the page explains that the source did not supply them; it does not geocode a text address or invent a pin.
- Catalogue cards now show structured street and house number when those fields are present.
- The map includes OpenStreetMap attribution, a link to open the view on OpenStreetMap, and a map-issue link.
- Static bundle cache version advanced to 0.3.19. GitHub Actions run 47515761050 for commit `42d42463f033ad8b5b055e23b839daf00ea2a295` completed successfully: **83 passed, 5 warnings**. Render deployment dep-dc9vh28jp5vs739tma20 reached live at 2026-12-05 11:43:09 UTC.

## Operator credential rate limiting — 0.3.29-dev

- Applied the existing 8-failures-per-15-minutes limiter to both `X-Admin-Key` and `X-API-Key` endpoints. The moderator browser login shares the same admin-key/IP bucket as `X-Admin-Key`, so switching entry points cannot bypass the limit.
- Failed-attempt identifiers remain HMACs; no raw credential or IP address is added to the database.
- A successful authentication clears failures for that credential scope and client IP.
- Reuses the existing `login_attempts` table; no migration or schema change.
- Added tests for cross-entrypoint admin throttling, write-key throttling, Retry-After and successful-reset behavior. CI/Render verification pending.

## Public coordinate precision — 0.3.27

- Public unauthenticated listing reads (REST list/detail and web catalogue list/detail) now use a dedicated serializer that rounds valid coordinates to three decimal places.
- Internal write responses and customer integration endpoints authenticated by personal API key are unchanged.
- Missing, partial or invalid coordinate pairs are returned as absent; no geocoding or coordinate inference is performed.
- Regression tests cover all four public read routes and confirm ingestion responses still retain the original coordinate precision.
- GitHub Actions run 47516079250 for commit `9b1e9c48e9162c26ac15c3e1c9c11cecc340b15c` passed: **84 passed, 5 warnings**.
- Render deployment `dep-dc9virfpdutc73fufjtg` for the same commit reached **live** at 2026-12-05 11:47:32 UTC.

## Non-destructive YRL preview — 0.3.24

- Added moderator-protected `POST /api/v1/moderation/feeds/{feed_id}/runs/yrl/preview`. It validates the active feed, allowed source key and partner XML, then returns valid/rejected counts and up to 10 sample rows.
- Preview performs no writes: it creates no ingestion run, does not update feed status and does not create/update listings.
- The `/moderation/feeds` page now shows valid/rejected counts and sample rows, followed by a separate confirmation button. Confirmation sends the exact XML text and source value which were previewed.
- Added API regressions for moderator session, source allow-list, malformed XML and the no-side-effects guarantee, plus browser test for both preview and confirmation controls.
- Added an end-to-end API test that previews a mixed-validity XML, verifies no listings or runs exist, then explicitly confirms the same XML and verifies one valid listing plus one audited partial run.
- GitHub Actions run 47516446917 passed: **84 passed, 5 warnings**. Render deployment `dep-dc9vku8ae00c73dej4dg` for commit `992a533a5431dbde71705852e4614920891114df` reached **live** at 2026-12-05 11:51:32 UTC.
- Stale previews are invalidated when the selected file or source changes. The UI checks the original file and source immediately before import.
- No partner has been connected and no external listings have been collected; the full confirm-after-preview flow is covered by an API end-to-end test.

## YRL address and cadastral identity — 0.3.19-dev

- The YRL residential feed puts city/street/building together inside `location/address`. The parser now conservatively splits a clear final house-number component into `street` and `house_number`, while retaining the original `address_raw`.
- Exact leading city/region/district components are stripped from the parsed street value. If the address does not contain a clear street plus house number (for example only city, district and a number), both structured fields remain empty so the source cannot accidentally create an unsafe apartment merge key.
- Added mapping of YRL `cadastral-number`, allowing land listings to use the existing cadastral identity key.
- Initial CI run 47513872150 passed 73 tests but showed that the ambiguous-address test still contained exact coordinates; coordinates plus unit number correctly produce a separate safe identity. The fixture now removes coordinates to test the intended no-key fallback.
- The existing apartment identity rule was also tightened: apartment/commercial identity now needs a unit number plus street + house number or both exact coordinates. A city name plus an apartment number alone can no longer merge unrelated buildings.
- Regression coverage includes no-address/no-coordinate non-merge and exact-coordinate same-unit merge. Manual merge candidates intentionally remain stricter and are offered only when the full structured address is present.
- GitHub Actions run 47514177610 for commit `3ab49f6c5e731821e637aabbd22b7a1e85e5d3a2` passed: **76 passed, 5 warnings**.
- Render deployment `dep-dc9v8ae7bikc7398kii0` for the same commit reached **live** at 2026-12-05 11:24:27 UTC.
- Official Yandex residential YRL documentation describes `address` as city, street and building number, with latitude/longitude as the alternative and `apartment` as the unit field: https://yandex.ru/support/realty/ru/feed/requirements-sale-housing.

## YRL partner-file upload UI — 0.3.18-dev

- Added a native XML file picker to each registered partner feed, with a portal selector limited to that feed's approved source keys.
- The browser checks the 5 MiB file limit, reads the selected file locally and sends it only after an explicit submit to the protected `/runs/yrl` endpoint.
- Per-run totals and parser/import errors use the same audit display as JSON batch uploads. Inactive feeds cannot submit.
- Added a browser regression test for the file picker, accepted XML MIME/extensions and protected endpoint link; static bundle cache version advanced to 0.3.16.
- YRL required-field validation (0.3.21), room `living-space` fallback (0.3.22) and city-qualified address identity (0.3.23) are covered by CI. Latest GitHub Actions run 47514890783 for `aa20c7df52ebc6c881a4846920a8e91323c4599f`: **81 passed, 5 warnings**.
- Render deployment `dep-dc9vca68bjmc738mjvfg` for the same commit reached **live** at 2026-12-05 11:33:03 UTC.
- GitHub Actions run 47513435667 for commit `bcb8231ffbe8993f92ffb4d00f70ff9f2940ba86` passed: **72 passed, 5 warnings**.
- Render deployment `dep-dc9v498ae00c73de296g` for the same commit reached **live** at 2026-12-05 11:15:35 UTC. Service URL: `https://cobalt-realty-api-test-4i30.onrender.com`; health-check path configured as `/health/self-test`.
- No partner feed has been registered or used with a real source file yet.

## YRL upload integration — 0.3.17-dev

- Added protected `POST /api/v1/moderation/feeds/{feed_id}/runs/yrl`. It accepts a partner-supplied XML document only for an active registered feed and a source key explicitly allowed by that feed.
- Valid parser offers are imported through the same idempotent listing upsert and price-history pipeline as JSON batches; parser failures and per-offer validation failures are recorded in the existing ingestion-run audit. Mixed files are marked partial.
- Partner `internal-id` values are namespaced by partner-feed UUID in the database uniqueness key, while the original ID and feed ID are retained in non-sensitive raw attributes. This prevents two partners using the same portal's internal ID from overwriting one another.
- Initial CI run 47512893338 passed 70 tests but the unauthenticated-route test inherited a moderator cookie from the preceding test. The test now explicitly clears that cookie before asserting the 401 response.
- Added end-to-end tests for allow-list enforcement, invalid XML audit, partial success, same-feed retries and cross-feed ID collision protection. GitHub Actions run 47512955313 for commit `64b8d2ea45d2d86c5ee11bfe20e1fbe9b87c92c2` passed: **71 passed, 5 warnings**.
- The `/moderation/feeds` page includes a native XML file selector and portal dropdown restricted to the feed's approved source keys. The administrator must choose and submit a partner-provided file; no automatic portal download or polling occurs.
- No partner has been connected and no external portal data has been collected. This enables importing a file supplied under an approved partner arrangement; it is not an automatic Yandex/Avito crawler.

## Partner YRL parser — 0.3.16-dev

- Added a pure parser for partner-supplied residential YRL/XML feeds. It handles namespaced `realty-feed` documents, stable `internal-id`, offer category/type, location, seller signals, price/currency, area, room/floor/building attributes, photos, description and source URL.
- Area-based YRL prices are converted to a total listing price only when the corresponding unit area is present. Rental period and original category/price unit are retained in property attributes.
- Contact phone is never copied into the normalized listing. A SHA-256 contact fingerprint is used for classification matching.
- The parser rejects DTD/entity declarations, non-YRL roots, non-Russian locations, unsupported categories, invalid URLs/dates, feeds over 5 MiB and batches over 100 offers. Invalid individual offers are returned as per-row errors while valid offers remain available.
- It performs no network access. The protected `POST /api/v1/moderation/feeds/{feed_id}/runs/yrl` endpoint connects it to registered active partner feeds; the administrator selects an allowed portal and uploads the file from `/moderation/feeds`.
- Source format is based on Yandex's published YRL documentation: `https://www.yandex.ru/support/realty/ru/feed/content-requirements` and `https://yandex.ru/support/realty/ru/feed/requirements-sale-housing`.
- Initial CI run 47512468098 passed 68 tests but exposed a malformed test fixture that concatenated two standalone XML documents; the parser correctly rejected it. The fixture is being corrected to include both offers under one `realty-feed` root.
- Parser tests cover apartments, rooms, land, price-per-area conversion, seller fingerprint privacy, per-offer errors, XML hardening and size/count bounds. GitHub Actions run 47512527676 for commit `e599c203e33ec2a68b463884d1979082357fb1a9` passed: **69 passed, 5 warnings**. Render deployment `dep-dc9uvd3tqb8s73ffc48g` reached live at 2026-12-05 11:05:21 UTC.

## Partner-feed management browser UI — 0.3.15-dev

- Added `/moderation/feeds` under the existing 8-hour moderator session. Administrators can register a partner, record an authorization reference, select permitted source keys, and enable/disable feeds.
- Each feed card shows latest status, timestamps, created/updated/rejected counts and the last bounded errors. The page exposes up to 20 historical runs per feed.
- Added a bounded JSON batch editor supporting either an array or an `{ "items": [...] }` object. The UI rejects invalid JSON and batches outside 1–100 items before sending them to the protected endpoint.
- The screen explicitly warns that the authorization reference is recorded metadata, not proof of legal rights; the administrator must verify permission to transmit, process and display source data.
- Added browser route/static-bundle regression coverage and cache-busted the script at `/static/product.js?v=0.3.15`.
- GitHub Actions run 47512052780 for commit `2d70bd82dc829df0b1eaafbbd73ba90d630b571d` passed: **64 passed, 5 warnings**.
- Render deployment `dep-dc9usr49v7es73f6uqf0` for the same commit reached **live** at 2026-12-05 10:59:42 UTC.

## Authorized partner feed registry — 0.3.14-dev

- Added an administrator-only partner feed registry. A feed records the partner name, source keys it may submit, an authorization/contract reference, active state and latest run/success/error status.
- Added bounded normalized JSON batch ingestion for up to 100 listings per run. Each item's source must be in the feed's allow-list; mismatches are rejected and recorded rather than silently imported.
- Every run is audited with total/created/updated/rejected counts, completion time and bounded errors. Each accepted item goes through the existing idempotent source/source-listing-ID upsert and price-history logic. Partial success is explicit.
- Administrators can list feeds, disable a feed and inspect its run history. The routes reuse the existing moderator session; no new public endpoint or partner credential is created.
- Alembic migration `20261205_0008` creates `partner_feeds` and `partner_feed_ingestion_runs`.
- This is a partner-supplied JSON transport, not a portal crawler. No partner feed has been connected and no external listing has been imported through this feature. XML/YML parsing, source adapters and scheduling remain separate tasks.
- Initial CI run 47511646753 exposed SQLite's ASCII-only `lower()` behavior for Cyrillic feed names (62 passed, 1 failed). The duplicate-name check now uses Python Unicode `casefold()` consistently, and the regression test checks differently cased Cyrillic names.
- GitHub Actions run 47511732017 for commit `63ea2115ad067b7018833823cc81d7db26ea5ead` passed: **63 passed, 5 warnings**.
- Render deployment `dep-dc9uqve7bikc739872k0` for the same commit reached **live** at 2026-12-05 10:55:52 UTC. Startup logs confirmed PostgreSQL migration `20261205_0007 -> 20261205_0008`; both Avito startup flags remained disabled.
- Partner-feed browser management interface is being added in 0.3.15-dev.

## Duplicate-property moderation browser UI — 0.3.13-dev

- Added a dedicated `/moderation/properties` screen using the existing 8-hour administrator session. It displays each strict-match pair side by side, including address, unit/cadastral identity, area, rooms, floor and attached listing counts.
- The moderator explicitly chooses which side survives, records their name and an optional note, and confirms the merge before the browser posts to the protected API.
- The page includes merge-history rows and a link back to seller moderation. No moderation API actions are available without an administrator session.
- Added a route/static-bundle regression test and bumped the cache-busting asset version to 0.3.13. JavaScript syntax check passed.
- GitHub Actions run 47511203776 for commit `6ee7dd22112567340e2f0fd37136dd5899108c99` passed: **61 passed, 5 warnings**.
- Render deployment `dep-dc9unve8bjmc738m03tg` for the same commit reached **live** at 2026-12-05 10:49:30 UTC.

## Duplicate-property merge backend — 0.3.12-dev

- Added a moderator-only candidate queue. Apartments and commercial units require the same normalized full address and unit number; houses require the same structured full address; land requires the same cadastral number. Missing or ambiguous identifiers are excluded.
- Added an explicit merge endpoint where the moderator chooses the surviving property. Listings are reassigned, missing canonical fields may be filled, and both pre-merge property snapshots are retained in an audit record with reviewer, note and moved-listing count.
- Duplicate rows and their unique canonical keys are retained as redirect aliases, not physically deleted. Future ingestion follows the alias to the surviving object, protects the survivor's property attributes from conflicting old-alias data, and public catalogue/API queries hide redirect rows.
- Added a protected merge-history endpoint and Alembic migration `20261205_0007` for redirect references and the audit table.
- Added regression coverage for moderator authorization, strict candidate matching, field preservation, listing reassignment, retained audit, hidden aliases and duplicate re-ingestion.
- GitHub Actions run 47510843742 for commit `080b9973a52625edeb25e41084867dec000e34bc` passed: **60 passed, 5 warnings**.
- Render deployment `dep-dc9ulsu7bikc73981k4g` for the same commit reached **live** at 2026-12-05 10:44:57 UTC; startup logs confirmed PostgreSQL migration `20261205_0006 -> 20261205_0007`.
- Browser moderation screen for reviewing and confirming merges is being added in 0.3.13-dev.

## Login protection — 0.3.11-dev

- Customer sign-in now limits repeated failures to 8 per 15 minutes for each normalized email/client-IP pair.
- The limit is persisted in PostgreSQL so a Render restart does not reset it. Only a keyed HMAC digest is stored; raw email and client IP are not written to the attempt table.
- After the limit is reached, the login endpoint returns HTTP 429 with a `Retry-After` header. Successful sign-in clears that pair's failed-attempt bucket.
- Alembic migration `20261205_0006` creates the indexed `login_attempts` table. Old attempt rows older than one day are pruned on subsequent failed attempts.
- Added regression tests for throttling, retry metadata, identifier privacy and successful-login reset.
- GitHub Actions run 47510181508 for commit `1ae792ed4b9557318225246ceffef6d823f3bd08` passed: **58 passed, 5 warnings**.
- Render deployment `dep-dc9ui63bc2fs73dtadh0` for commit `1ae792ed4b9557318225246ceffef6d823f3bd08` reached **live** at 2026-12-05 10:37:15 UTC. Startup logs confirmed PostgreSQL and Alembic upgrade `20261205_0005 -> 20261205_0006`.
- The migration adds only the failed-login attempt table and index; existing accounts and listing rows were not rewritten. Avito sitemap probe and importer remained disabled.

## Browser moderation workspace — 0.3.10-dev

- Added the protected `/moderation` page and a navigation link.
- The administrator enters the existing `API_ADMIN_KEY` once. The server verifies it and issues an 8-hour signed moderator session cookie with `HttpOnly`, `SameSite=Strict`, and `Secure` on HTTPS. The admin key is not returned to JavaScript, localStorage or any page markup; subsequent queue and review requests use the cookie.
- Added moderator session endpoints: `POST /api/v1/moderation/session`, `GET /api/v1/moderation/session`, and `DELETE /api/v1/moderation/session`.
- Added protected review endpoints: `GET /api/v1/moderation/sellers` and `PATCH /api/v1/moderation/sellers/{seller_id}`.
- The queue shows profile/source, automated seller type, confidence, classifier reasons, and 30-day activity counters. A moderator can choose `private_owner`, `agent`, `agency`, `developer` or `unknown`, identify the reviewer and leave a note.
- Manual decisions reuse the existing `save_seller_review` persistence path; the audit metadata is retained and a future ingestion does not overwrite the manual decision.
- No database migration was necessary. Moderator sessions are signed and time-limited, not stored as permanent account records.
- Initial CI run 47509303498 failed because the first GitHub tree contained an earlier HTML-shell blob, so the browser page still served the old nav/cache URL. The HTML source was corrected in `465444f56e5d5a4777c45fb9793b253bbe1bde33`.
- CI run 47509430031 completed successfully: **56 passed, 5 warnings**.
- Render deployment `dep-dc9ue4ks728c738bvga0` for `465444f56e5d5a4777c45fb9793b253bbe1bde33` reached `live` at 2026-12-05 10:28:26 UTC. Startup logs confirmed PostgreSQL and both Avito flags `enabled=False`.
- The new moderation UI and session endpoints do not create or alter any listing records. No synthetic data was added.


## Avito connector — first implementation slice

A conservative Avito public-search importer exists in `app/sources/avito.py`. It supports two ordinary public response formats: HTML result pages and RSS/Atom feeds.

- HTML mode: one standard HTTPS GET to a configurable public Avito search page (default: Ufa apartments for sale).
- RSS mode: enabled by setting `AVITO_SEARCH_URL` to a URL containing `format=rss` or a path containing `/rss/`; uses a standard HTTPS GET and accepts only XML/RSS/Atom responses.
- Both modes check `robots.txt` before making the request and identify themselves with a Cobalt crawler User-Agent.
- Neither mode uses cookies, proxies, browser/TLS impersonation, fingerprint spoofing, CAPTCHA solvers, retries or challenge bypass.
- Both modes stop on robots denial, HTTP 403/429/439, challenge page, network error, unexpected content type or oversized response.
- HTML mode extracts Avito result-card IDs, source URLs, titles, prices, address text, description snippets and publicly present photo references.
- RSS/Atom mode extracts entry IDs, Avito canonical links, titles, explicit or description-derived prices, address/seller fields when present and images when present.
- Normalization requires a stable Avito ID, an Avito source URL and an unambiguous numeric price; unknown property fields stay empty rather than being guessed.
- Writes through existing idempotent Cobalt persistence, including price-history and first/last-seen updates.
- The one-shot import is opt-in via `AVITO_IMPORT_ON_STARTUP=true`; default is off. A successful/failed one-shot result is printed to stdout for visible Render diagnostics.
- The import runs in a daemon background thread so a slow source request cannot hold FastAPI application startup.

### Part 1 of 5 — checkpoint

- Implemented: HTML request and parser, RSS/Atom request and parser, robots gate, normalizer and database persistence hook.
- Regression tests cover multiple adjacent HTML cards containing void image tags and RSS extraction/normalization, malformed RSS and rejection of non-Avito links.
- GitHub Actions run 47503943577 for commit `dbbe7e8f15992e3bdd237ea76787197e4b3561f5` completed successfully: **48 passed, 5 warnings**.
- A real ordinary HTML search request from Render was executed on 2026-12-05 at 09:17:44 UTC. Avito returned **HTTP 429**. The importer correctly stopped; zero real Avito records were imported.
- Following both probes, Render was restored to the original search URL `https://www.avito.ru/ufa/kvartiry/prodam` with `AVITO_IMPORT_ON_STARTUP=false`. Deployment `dep-dc9thf97lnhs739nvblg` reached `live`, and startup logs confirmed `enabled=False`.
- A controlled RSS request from Render was executed on 2026-12-05 at approximately 09:26:09 UTC. Avito returned HTTP 200 but served a browser/security challenge page instead of RSS/XML; the importer detected the challenge and stopped. No records were imported. RSS is therefore not a usable source in this environment.
- No demo records were inserted.

Not yet implemented: pagination across result pages, detailed-card enrichment, daily price/status checks and a recurring scheduler. No RSS endpoint is considered connected until a Render log confirms a successful XML response and at least one valid real Avito listing imported into PostgreSQL.

### Live source probe outcome — 2026-12-05

- HTML search URL `https://www.avito.ru/ufa/kvartiry/prodam`: ordinary GET from Render received HTTP 429; importer stopped without writing listings.
- RSS test URL `https://www.avito.ru/ufa/kvartiry/prodam?format=rss`: ordinary GET received HTTP 200, but body was Avito's security/browser challenge page rather than an XML feed; importer stopped without writing listings.
- Neither response is treated as usable real-estate source data. The site catalogue remains empty unless real records are imported from an actually accessible, permitted source.
- Final Render config restored: `AVITO_SEARCH_URL=https://www.avito.ru/ufa/kvartiry/prodam` and `AVITO_IMPORT_ON_STARTUP=false`. The service is live on deployment `dep-dc9thf97lnhs739nvblg`; the latest startup log explicitly confirmed `enabled=False`.
- Do not retry HTML/RSS in a loop or evade rate limiting/security challenges. Sitemap robots checks do allow all classified candidate URLs, but Avito's current published terms still restrict automated extraction into third-party databases; no child map has been fetched. Next step must establish an applicable permitted basis before extracting listing data.

### Avito sitemap index inspection — 2026-12-05

- Implemented a read-only sitemap index parser/probe in `app/sources/avito.py`; a single optional startup diagnostic is controlled by `AVITO_SITEMAP_PROBE_ON_STARTUP` and is off by default. It checks `robots.txt`, downloads only `https://www.avito.ru/sitemap/index.xml`, and does not request any child sitemap.
- The ordinary sitemap-index request from Render succeeded. Render reported **8,781** Avito sitemap entries, of which **57** had real-estate-related file names: **38 `item_*`** (individual-listing map candidates), **17 `canonical_serp_*`** (search/result page maps), and **2 other**. No external sitemap hosts were present.
- Samples included `item_doma_dachi_kottedzhi_25_*.xml.gz`, `item_dlya_doma_i_dachi_2_0.xml.gz`, and `canonical_serp_kvartiry_24_*.xml.gz`. These names indicate potential individual-item maps, but child files were not fetched or parsed. No listing URL or property record has been imported from the sitemap.
- A follow-up check ran Python's robots rules against every child-map URL in the index without requesting any child file: **38/38 item-map URLs and 17/17 canonical SERP map URLs are allowed for the Cobalt crawler User-Agent**. This only records the robots.txt decision; it does not fetch the map contents or authorize database reuse.
- This confirms a publicly reachable sitemap index and 38 named item-map candidates only. It does **not** establish that the child maps are usable as a bulk data feed, or that their content may be copied into a third-party property database.
- Published Avito terms were reviewed via current secondary copies/reports: they restrict automated collection and use of platform content to populate other databases. Therefore Cobalt must not turn these publicly indexed sitemap URLs into an unlicensed competing listing database. No child-shard crawl, listing-page collection, CAPTCHA/firewall bypass, cookies, proxies, TLS/browser impersonation or automated retry was implemented.
- HTML search probe previously returned HTTP 429; RSS-shaped URL returned a browser/security challenge page (HTTP 200, not XML). Neither produced a listing. **Zero actual Avito listings have been imported. No demo records were inserted.**
- After the one-time sitemap-index probe, Render was restored to `AVITO_SITEMAP_PROBE_ON_STARTUP=false`, `AVITO_IMPORT_ON_STARTUP=false`, and `AVITO_SEARCH_URL=https://www.avito.ru/ufa/kvartiry/prodam`. Deployment `dep-dc9to5t9el5s73fj4pk0` reached `live`; startup logs at 2026-12-05 09:41:51 UTC confirmed both flags `enabled=False`.
- CI run 47505211830 for commit `394e5ee186cb145e690007fd598e6483e725bf26` passed: **50 passed, 5 warnings**.
- The one-time sitemap-index probe reported `robots_item=38/38` and `robots_serp=17/17` (2026-12-05 09:47:38 UTC). This check evaluates only robots.txt rules for the discovered child URLs; it does not download any child XML/GZIP file.
- After this second probe, Render was restored to `AVITO_SITEMAP_PROBE_ON_STARTUP=false`, `AVITO_IMPORT_ON_STARTUP=false`, and the original search URL. Deployment `dep-dc9trlrrjlhs7386p430` reached `live`; startup logs at 2026-12-05 09:49:01 UTC confirmed both flags `enabled=False`.
- CI run 47505808828 for commit `92322f3249d2c900333a6087312562be5c703001` completed successfully (50 tests, 5 warnings).

### Avito item sitemap metadata check — 2026-12-05

- Added a one-request metadata-only `HEAD` probe for one representative housing item-map URL. The probe verifies the URL is HTTPS on Avito, checks the URL against the already-read `robots.txt` rules, and reads response headers only. It never reads the response body and does not retry or fall back to GET.
- Render result for `https://www.avito.ru/sitemap/site/item_doma_dachi_kottedzhi_25_0.xml.gz`: **HTTP 200**, `Content-Type: application/x-gzip`, `Content-Length: 2,228,543` bytes. This confirms the item-map file exists and is served as GZIP metadata; its contents were not downloaded, decompressed, parsed or imported.
- Existing robots results remain: `item_*=38/38` and `canonical_serp_*=17/17` allowed for the Cobalt crawler User-Agent. These are robots policy checks, not a licence to reuse content.
- CI run 47506441672 for commit `d35fd64873eef1bb258505e64102e46dd340f7fa` passed: **51 passed, 5 warnings**.
- The one-time diagnostic was switched off, and the original `AVITO_SEARCH_URL=https://www.avito.ru/ufa/kvartiry/prodam` restored. Render deployment `dep-dc9tvkdg1s2s739usc5g` reached **live** at 2026-12-05 09:57:33 UTC. Startup logs at 09:57:27 explicitly confirmed `AVITO_SITEMAP_PROBE_FLAG enabled=False` and `AVITO_IMPORT_STARTUP_FLAG enabled=False`; the importer did not run. The later docs-only checkpoint commit changes no application code.
- No Avito listing records were imported and no demo records were inserted.

## Verification completed

- GitHub Actions run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47497692848 completed successfully: **39 passed**, 5 warnings.
- Avito HTML parser regression fix commit `0aa664d1e4aaf972fe31956ed81c5658675ef38d` passed CI run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47502688830.
- Explicit importer stdout diagnostics were added in commit `b8becd5b162f8ef757eca98808deb53b1ac20772`; CI run 47503216730 passed (45 passed, 5 warnings).
- A controlled HTML import probe from Render returned HTTP 429 at 2026-12-05 09:17:44 UTC; no listing records were imported. The one-shot flag was restored to `false`; the safe Render deployment `dep-dc9tdhvlk1mc738dlm40` reached `live` and confirmed `enabled=False`.
- RSS/Atom parser and conservative RSS request mode were added in commits `c5704d6`, `4c36555`, `016647c` and `dbbe7e8`. Final CI run 47503943577 passed: **48 passed, 5 warnings**.
- The RSS-capable code was deployed on Render; the one-time probe returned a challenge page (HTTP 200, not XML). The importer stopped without writing any records. No actual Avito listing has been imported.
- Avito sitemap diagnostic commit `a940b4d7e76067e810135a2d823de6311cf32d0a` passed CI run 47504691669; it reads only the sitemap index after checking robots.txt.
- Avito item-map metadata-only HEAD probe commit `d35fd64873eef1bb258505e64102e46dd340f7fa` passed CI run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47506441672 (**51 passed, 5 warnings**); a single `item_*` URL returned HTTP 200 / `application/x-gzip` / 2,228,543-byte Content-Length, with no response body read.
- Documentation checkpoint commit `1578ca755dfee742014d5b60c21f5cea8154f46a` passed CI run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47506860696; the run completed successfully. Its only source change is `PROJECT_STATUS.md`.
- Gallery and seller-detail update commit `d4164c0558ecd890c3619256e7e0b79a34465471` passed CI run https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47508170033 (**55 passed, 5 warnings**). Render deployment `dep-dc9u79s9v7es73f6b6o0` reached `live`; startup confirmed `AVITO_SITEMAP_PROBE_FLAG enabled=False` and `AVITO_IMPORT_STARTUP_FLAG enabled=False`.
- Item/search sitemap shard classification commits `6206f2877e25a613435d182c1cf512cef120184f` and `394e5ee186cb145e690007fd598e6483e725bf26`; final CI run 47505211830 passed **50 tests**. The first run failed on a test fixture count only; the count was corrected in the next commit.
- Live Render sitemap index result: 8,781 entries; 57 real-estate-named (38 item maps, 17 canonical SERP maps, 2 other). No child sitemaps fetched and no listings ingested.
- Render final state is safe: both `AVITO_SITEMAP_PROBE_ON_STARTUP=false` and `AVITO_IMPORT_ON_STARTUP=false`; original Avito search URL restored; latest rollback deployment `dep-dc9trlrrjlhs7386p430` is live.
- Render PostgreSQL external IP allowlist remains empty; it was not opened for external inspection. No paid resources were created. After the RSS probe, the temporary RSS URL was removed and the original Avito search URL restored; automatic import remains disabled.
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

- Full production security review and abuse protections before opening public registration widely.
- The YRL parser, protected partner-feed upload endpoint and `/moderation/feeds` XML file selector are implemented in 0.3.16–0.3.18. Required location/date/seller validation, room `living-space` fallback and city-qualified property identity are verified in 0.3.21–0.3.23. No authorized partner feed has been registered or used with a real source file. Other source-specific parsers/adapters, polling/scheduling, price/status monitoring and detail enrichment remain.
- Email verification and password reset (requires an approved transactional email provider).
- Durable production database, backups, VPS migration and production domain.
- API usage quotas, billing/subscriptions and usage analytics.

## Product roadmap

1. Confirm this 0.3.0 vertical slice passes CI and deploys with the new PostgreSQL migration.
2. Catalogue search, account-owned saved searches, listing detail gallery, seller-review badges and approximate coordinate-based map are implemented. Public read APIs now round coordinates server-side in 0.3.27; only source-provided coordinates are used, with no geocoding of missing addresses.
3. Seller moderation workspace, duplicate-property matching, manual merge API, audit storage and browser controls are implemented. The candidate queue deliberately requires a complete structured address.
3a. Customer sign-in now has a persistent failed-attempt limit; email verification and password reset remain blocked on selecting a transactional email provider.
4. Partner-feed registry/admin UI, JSON batch import, YRL/XML parser and protected file-upload UI are implemented in 0.3.14–0.3.18. YRL address/cadastral normalization, required-field validation, room-area fallback and city-qualified property identity are verified in 0.3.19–0.3.23. Next validate one genuinely authorized partner file end to end; do not activate any source without documented rights and a real partner-supplied file. Complete Avito stages only through a permitted source/authorization path: the sitemap index is reachable, but child maps and listing data are not yet imported because Avito's published terms restrict automated extraction into third-party databases. Do not crawl child item maps or ad pages without an applicable permission/legal basis; do not use paid aggregators or bypass CAPTCHA/firewall/rate limits.
5. Add API usage analytics, quotas and account-level access controls.
6. Plan migration from temporary Render Free PostgreSQL to an approved durable database. Do not upgrade to paid Render without explicit approval.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint; do not repeat already verified work without a concrete failure.
- Preserve the existing website and Android app unless specifically requested.
- Keep uncertain/professional/conflicted sellers out of the confirmed-private-owner filter.
- Count distinct canonical properties, not listing rows, for seller activity.
- Do not use Metrapi or a third-party aggregator database as the production source. Verify each connector and the applicable display/processing rights; do not bypass authentication, CAPTCHA, signed gates or rate limits; do not insert synthetic listings.


## Mandatory save and recovery protocol — 2026-12-05

This repository, not chat memory, is the source of truth for project progress.

- Break implementation into small, independently testable slices. During active implementation, create a Git commit at least every two minutes; do not accumulate a long uncommitted work session.
- At every checkpoint, update this file with the commit SHA, files changed, behavior completed, focused test result, any blocker, and the exact next step.
- After each commit, verify the returned commit SHA and re-fetch the changed file or inspect the commit. Never say "saved" unless the commit is confirmed on the intended branch.
- Before starting another slice or resuming after a chat interruption, inspect the current `main` head, this checkpoint file, and the relevant code/tests. Do not repeat completed work without evidence of a concrete regression.
- If a change cannot be committed or verified, stop accumulating changes and tell the user exactly what failed. Never substitute a verbal promise or chat summary for a repository checkpoint.
- Do not silently change unrelated application code, configuration, infrastructure, deployment settings, or automation.

### Current data-ingestion restart point

- The catalogue must contain real persisted listings only; synthetic/demo property records are not acceptable.
- The Avito public-page importer exists, but the documented controlled probes returned HTTP 429 for HTML and a security challenge page for RSS. No Avito listings were imported.
- The YRL XML preview/confirmation importer and partner-feed management interface exist, but no real authorized partner feed is connected or imported.
- The current project goal is multiple independent source collectors/adapters for Avito, Yandex Realty, Cian and Domclick, not synchronizing only the authenticated owner's Avito account.
- Do not bypass authentication, CAPTCHA, signed gates, firewall controls or rate limits; do not represent partial results as a complete platform-wide catalogue.
- Next work must prioritize acquiring/importing real source records and making them visible in the public catalogue, not unrelated catalogue features.


## Isolated Next.js + Go + MySQL migration checkpoint — 2026-12-21

This is a separate migration track. It does not replace the legacy Python/FastAPI + PostgreSQL implementation on main.

- **Migration branch:** migration/next-go-mysql-static-2026-12-21
- **Latest code commit at this checkpoint:** b246cb8089f75a61dfe48ea3d245a920857b0cbe
- **Observed legacy main head:** 092b6c671c37f0687e8ad603b96de74fcab69d60
- **Production/deployment:** no deployment, DNS change, database migration or branch merge was performed.

### Implemented and committed

- Static Next.js frontend and Go/Gin API with MySQL 8.4; independent feed, Telegram and reconciliation workers.
- Registration, verified-email sessions, email verification/resend and password reset; encrypted SMTP/Metrapi/Telegram integration secrets; one-time first-admin bootstrap and admin role controls.
- Saved searches with create/edit/delete, Telegram link/preferences and a persistent deduplicated delivery outbox with retry handling.
- CRM API keys with hash-only storage, single-view token creation, revocation, protected read-only listing endpoints and CORS support for Authorization / X-API-Key.
- Account dashboard, profile/support conversations, referral tracking, payout requests, ledger-based top-ups/refunds and admin-managed subscription status/expiry.
- Filtered catalogue, authenticated map/listing details, public approximate coordinates, source photos and price history; listing results are hidden from anonymous visitors at both API and frontend level.
- A server-calculated **Подходит под ГОС** badge shared with the search rule: one-room apartment sale, confirmed private_owner, build year 2000 through current year. It is a screening aid, not confirmation of legal eligibility.
- Metrapi feed cadence is at least 20 seconds per saved search; the shared provider request gate is 2.2 seconds across workers. The client reads detail.retry_after from JSON 429 responses. Cooldown persistence is transactionally locked so it cannot overwrite another worker's last-request timestamp.
- The common Metrapi worker-state row is seeded during migration; workers wait until that row exists before starting.
- Russian labels are applied to account/admin statuses, property and deal types, saved-search filter names, seller classes, data sources and payout banks.
- Telegram linking opens its blank tab synchronously before the API call, then redirects to the one-time link; a visible fallback link remains available when the browser blocks popups.
- The first bootstrap administrator's email-verification exception is documented accurately; subsequent admins and users require email confirmation.
- .env.example no longer assumes the live hostname; Compose requires an explicit PUBLIC_BASE_URL. Isolated staging deployment steps are documented in docs/DEPLOY_NEXT_GO_MYSQL.md; legacy VDS instructions are marked as legacy.

### Validation at this checkpoint

- Latest code commit: b246cb8089f75a61dfe48ea3d245a920857b0cbe.
- GitHub Actions run 50807894320 completed with **success** for both jobs: frontend `npm run typecheck` and `npm run build`; backend `go test ./...`, `go vet ./...`, `go build ./cmd/api` and `go build ./cmd/worker`, using MySQL 8.4.
- The worker rate-limit regression now confirms cooldown writes do not overwrite the shared request timestamp. The common worker-state row is seeded during schema migration and workers wait for it before starting.
- An earlier test failure was fixed: test timestamps now match MySQL's second-precision DATETIME, and the fixture updates the pre-seeded state row instead of trying to insert a duplicate.

### Remaining release blockers

- No actual Metrapi production key/authorized partner feed has been activated and no real listing import has been verified. No synthetic/demo properties were inserted.
- Live SMTP and Telegram deliveries still require real protected credentials and end-to-end testing on the target staging host.
- A PostgreSQL-to-MySQL transformation for existing production accounts, balances, saved searches and listings is not implemented; MySQL starts empty.
- No payment provider or online checkout is selected; subscription changes are administrator-managed.
- Privacy/terms content needs legal review; full responsive acceptance and pixel-parity review against the original host remain incomplete.
- Production backup/restore and rollback rehearsal, security review and explicit cutover approval remain mandatory.

### Exact next step

The application code on this branch is CI-validated and ready for an isolated staging deployment. Before any staging test, configure the separate host, TLS, MySQL volume, integration credentials and an authorised real source. A production release still requires data migration, legal/security review, backup/restore and rollback rehearsal, plus explicit cutover approval. Keep the existing live deployment unchanged.


## Metrapi quota protection and VDS deployment checkpoint — 2026-12-21

- **Code commit:** `57f5b170336bb586e4e3423274c9049b9d1fc1be` — shared Metrapi pacing and daily budget.
- **Test-only follow-up:** `387b14de88e6d98976ab64ced42e30833ebcf1e7` — integration tests use the provider's 2.2-second minimum rather than waiting through the production daily budget.
- **GitHub Actions run 50816176018:** completed successfully. Frontend typecheck/build and backend tests, vet and API/worker builds passed.

### Metrapi safety

- `METRAPI_DAILY_REQUEST_BUDGET=500` is the conservative default for the combined feed and reconciliation workers.
- The worker derives a global request interval from the daily budget: with 500/day, at least 172.8 seconds between requests. The provider minimum of 2.2 seconds always remains in force.
- The shared pacing timestamp is stored in MySQL under a row lock, so the feed and reconciliation containers cannot each spend a separate allowance.
- The hard cap applies to all attempts, including 429 responses, because the request slot is reserved before sending the request.
- Before enabling the production key, verify the exact quota in the Metrapi account and lower `METRAPI_DAILY_REQUEST_BUDGET` in the VDS `.env` if the account allows fewer than 500 calls per day. The account-specific quota cannot be inferred from the API key name or from this repository.

### VDS deployment status

- **Not deployed to the VDS.** The connected GitHub integration can update code and inspect Actions but cannot open an SSH session, read secret values, or execute remote VDS commands.
- No SSH deployment workflow exists in this repository yet. The available Render integration deploys to Render, not to the user's VDS; it was not used as a substitute.
- Existing `main`, the previous test/production site, DNS and databases were not changed.
- A safe VDS rollout must use a separate directory and MySQL volume, a dedicated HTTPS hostname (not the existing `avito.cobaltinc.ru` site), and a GitHub Actions SSH deployment using repository secrets. Do not copy production data or activate Metrapi until the actual plan quota is set.

### Exact next step

Set up the GitHub Actions SSH deployment bridge with the existing VDS host/user/private-key secret names and a free HTTPS staging hostname. Never paste private-key or API-key values into chat. Only after the SSH bridge is confirmed should the isolated Compose stack be installed and its HTTPS health check verified.
