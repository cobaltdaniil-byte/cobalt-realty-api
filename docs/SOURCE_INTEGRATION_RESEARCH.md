# Marketplace source integration research

**Checked:** 2026-12-05  
**Product:** Cobalt Realty  
**Confirmed first wave:** Avito, Cian, Domclick, Youla, Yandex Realty  
**Goal:** Build Cobalt's own property ingestion pipeline. Metrapi is a product reference only, never a data source.

## What Metrapi discloses about its collection model

Metrapi's current API documentation describes a normalized database of advertisements collected from eight external sources. Its public offer says advertisements are collected automatically from open/public sources. Its item refresh endpoint explicitly reopens the original source page and reparses listing fields. This is strong evidence for an independently operated collection-and-normalization pipeline, rather than a single universal first-party feed. It does not disclose their private implementation code.

References:
- https://metrapi.ru/api-docs.html
- https://metrapi.ru/offer.html

## Avito: stage-1 acquisition decision

**Requested result:** ingest all real-estate advertisements visible in the public Avito marketplace, not only advertisements owned by a connected seller.

### What the interfaces actually mean

- The observed `GET https://www.avito.ru/web/1/js/items` route is an internal frontend-search endpoint, not a documented public developer API.
- Avito's documented Business API exposes account-scoped operations: item status, price integration, promotion and statistics for the authorised account's own inventory. The reviewed public API catalogue did not reveal a supported public search/export endpoint for all sellers' marketplace inventory.
- Technical reports from 2026 describe `403` and `439` firewall/CAPTCHA responses on the internal search route. Some public parsers handle those responses using special cookies, TLS/browser fingerprint impersonation, proxy rotation or firewall challenge solving.
- Avito's current Terms of Use (the 30 Sep 2026 edition, as reviewed by current secondary sources) prohibit technical collection of published content in a way that bypasses normal interaction, and prohibit extracting database material for use outside a transaction concerning the listed item. Clauses cited in the reviewed sources include 6.4, 6.6 and 6.8.

### Decision

Do **not** implement the internal endpoint with CAPTCHA/firewall bypass, harvested cookies, TLS impersonation, proxy rotation or challenge solvers. Do not treat the mere fact that a URL returns JSON as an authorised source contract. A direct scrape of arbitrary third-party listings into a competing public catalogue is not a supported Avito Business API use case under the published materials reviewed.

The compliant path for the full public marketplace is an explicitly authorised Avito partner/data-access arrangement, or a separately licensed data provider whose contract explicitly permits storing, normalising and publicly re-displaying the listings in Cobalt Realty. The official Business API can only be used as a separate optional connector for a connected seller's own ads; that alone does not meet the requested all-marketplace scope.

### Third-party feed candidate: ApiAd (not approved/connected)

ApiAd publicly documents:
- `GET https://apiad.ru/api/avito/search` for current search in Avito categories including real estate (requires an API key; returns source ID, canonical URL, title, description, price, city/address, seller label, date and image).
- `GET https://apiad.ru/api/avito/ads` for a paginated feed of advertisements already processed by ApiAd (requires an API key; up to 100 records per page).
- Search requests may take 5–90 seconds; pagination reaches about 1,500 results per search according to the provider docs.

This is a third-party service, not an Avito-native API and not Cobalt's independent collector. Public documentation inspected did not establish the current tariff, freshness SLA, right to retain/re-display data, or permission to build a competing downstream catalogue. Do not connect or pay for it until those points are confirmed and the user explicitly approves.

### Stage-1 status

**Blocked pending a supported acquisition route.** No real Avito listing has been imported into Cobalt from this research. Do not add demo listings or pretend a smoke-test fixture is a live import.

References:
- Avito Terms of Use: https://www.avito.ru/legal/rules/terms-of-use
- Avito Business API catalogue: https://developers.avito.ru/api-catalog
- Avito API item scope (third-party copy of the official guide): https://github.com/MissiaL/avito-api/blob/main/references/sections/item.md
- Internal endpoint and 2026 firewall/CAPTCHA behaviour: https://github.com/Egor01KKK/avito-parser
- Independent 2026 review of clauses 6.4, 6.6 and 6.8: https://claudebase.ru/stati/parser-avito-claude-code/
- ApiAd API docs: https://apiad.ru/

## Metrapi architecture reconstruction (public evidence)

**Checked:** 2026-12-05. This section separates what Metrapi states publicly from engineering inferences. Its private source code and exact source requests are not published in the reviewed materials.

### What Metrapi explicitly discloses

1. **The collection is automated from public source websites.** Its offer says listings are automatically collected from public, generally accessible sources. The service states that it stores the original source link for every listing.
2. **It has a source discovery/search stage.** Its API describes regional "crawl zones": a city plus nearby settlements or an entire subject. The /v1/cities directory of crawl zones and active counts is refreshed hourly.
3. **It has a separate detail-page refresh stage.** POST /v1/item/{source}/{source_id}/refresh explicitly reopens the original listing page and reparses property areas, house features, amenities, photos, description, seller and dates. The docs say ordinary feed refresh does not necessarily reparse every stored listing page.
4. **It monitors source visibility.** last_seen is advanced when a source displays the ad in search results or the listing card confirms it is still live. The API exposes delisting and relisting as separate events.
5. **It checks Avito prices daily.** The 24 Oct changelog says Avito price changes are detected during daily validity checks and written to the current price, previous price and price history.
6. **It uses source-specific extraction paths.** The 2 Dec changelog adds description_source for Yandex Realty: feed means the search results, card means the listing card. This is direct evidence that the collector can use different representations depending on the source/field.
7. **It normalizes and deduplicates after collection.** A stable group_id links advertisements for one property across sources; group_spread_m measures the distance between the most distant coordinates in a group. It has separate change streams for new records/price changes and for delisted/relisted ads.
8. **It enriches geography.** Its public docs describe address/municipality classification using the Russian address registry (ГАР), and OpenStreetMap boundary data where available.

### What can be inferred, but is not confirmed

The public evidence is consistent with a source-specific crawler pipeline:
- scheduled searches for source × crawl zone × property category × sale/rent;
- pagination through result pages to discover source IDs and listing URLs;
- a queue that fetches full listing cards for new or incomplete records;
- a normalizer that maps each site's vocabulary into a common property schema;
- periodic revisit/validity checks, with daily price refresh for Avito;
- cross-source object resolution and event generation.

This is an engineering reconstruction, not proof of the exact URLs, browser stack, network routing, crawl frequency, or whether Metrapi has private permissions/arrangements. The public docs do not disclose their internal endpoint list, parser source code, infrastructure, proxy configuration or any anti-bot method. We must not claim that they use the exact candidate Avito/Cian/Domclick endpoints listed elsewhere in this document.

### What this means for Cobalt Realty

The core lesson is that the product is built around a **continuous ingestion pipeline**, not a one-off API call and not a static XML upload:
- discover IDs/URLs from source search;
- fetch and normalize details;
- persist the original source identity and URL;
- keep a source-observation timeline (first_seen, last_seen);
- track price history and delisted/relisted states;
- deduplicate property objects across sources;
- expose a stable internal API to the catalogue and customer integrations.

Cobalt already has source_listings, property_objects, listing_price_history, source IDs/URLs, first/last-seen and removal fields, idempotent batch ingest, plus conservative canonical matching. The missing layer is the source-specific discovery/detail workers and their scheduler/queues.

### Avito first-wave engineering plan (no paid aggregators)

1. Start with one narrow public real-estate search query and inspect only the ordinary response returned to a normal unauthenticated visitor. Verify that the response contains genuine listing IDs, canonical URLs and pagination.
2. If the source returns a normal public response, design a conservative source adapter around that response contract, with a low request rate, explicit attribution and a stop-on-challenge policy.
3. Fetch listing detail pages only through the ordinary publicly available page route; parse source fields and record what is absent rather than guessing.
4. Add daily source-observation checks, price history and conservative removal detection. Missing from one page is not sufficient to mark a listing removed.
5. Never add cookies from other users, spoof browser/TLS fingerprints, rotate proxies to evade blocks, solve CAPTCHAs, reuse signed tokens or bypass access gates.
6. Before publishing copied descriptions, photos or personal data in a competing public catalog, verify the applicable source terms and rights. Metrapi's claim that it collects public data does not by itself establish the rights basis for Cobalt to republish that content.

**Important:** a direct HTTP request from the current research container could not resolve www.avito.ru (DNS resolution failure). Therefore we have not yet performed a live Avito smoke test from Cobalt's Render service, and no real Avito listing has been imported.

### Public Metrapi references reviewed

- API documentation and refresh endpoint: https://metrapi.ru/api-docs.html
- Public offer describing automated collection: https://metrapi.ru/offer.html
- Main page describing source coverage and freshness: https://metrapi.ru/
- Public changelog entries are embedded in the API docs (Avito daily validity/price refresh 24 Oct 2026; Yandex description source 2 Dec 2026; crawl zones updated hourly).

## Candidate source-native/frontend interfaces

These are observed public frontend routes or page data structures, not guaranteed supported developer APIs. Their purpose here is to identify technical entry points for controlled, read-only smoke tests.

| Source | Candidate interface | Method / response | Status and limitation |
|---|---|---|---|
| Avito | `https://www.avito.ru/web/1/js/items` | GET, JSON search response | Described by an open-source monitor as public search without account cookies. It is an internal frontend endpoint, not an official supported public-marketplace API. |
| Cian | `https://api.cian.ru/search-offers/v2/search-offers-desktop/` | POST, JSON body containing `jsonQuery` | Described by an open-source monitor as frontend search without login. Internal frontend contract; can change. |
| Domclick | `https://offers-service.domclick.ru/research/v5/offers/` | GET, JSON | Found in a public code example. Example uses offer/category/deal/address/price/offset/limit. The code treats HTTP 403/429 as BLOCKED. Not an official stable developer contract. |
| Yandex Realty | Public search page HTML, initial `window.INITIAL_STATE.search.offers.entities` | GET HTML / SSR state | Open-source monitor reports about 20 initial results in HTML. Deeper infinite scroll uses a signed `crc` gate API; do not bypass its gate. |
| Youla | No current durable source-native read endpoint confirmed | — | Official XML/YML documentation describes uploading an agency's own advertisements to Youla, not exporting the full public catalogue. |

Technical references:
- Avito/Cian/Yandex open-source monitor: https://github.com/Miraines/real-estate-parser
- Domclick endpoint example: https://github.com/BRKME/dacha/blob/main/domclick.py
- Youla official feed direction: https://help.youla.ru/level-3/avtozagruzka-obyavleniy

### Operational rules for these interfaces

1. Make a read-only smoke test per source and record HTTP status, response shape, listing ID, canonical source URL and observed time.
2. Respect each site's published limits and robots/terms. On 403, 429, CAPTCHA, a signed gate, or an authentication wall, mark the source blocked and stop. No proxy rotation, TLS fingerprint spoofing, CAPTCHA solving, signed-token bypass or other access-control evasion.
3. Do not assume the frontend endpoint will remain stable. Version each parser and validate response schemas before ingestion.
4. Initially retain only fields needed for property search and source attribution. Do not harvest or republish phone numbers or other personal data without a documented lawful basis.
5. Before public re-display of descriptions, photographs or contact information, confirm the applicable rights and source terms. Public accessibility alone is not a licence.

## Third-party aggregate APIs (reference only; not Cobalt's production data source)

These services prove there is a market for aggregate listing feeds, but they already operate their own collection databases. They are not native feeds from the portals and should not be mistaken for an independent Cobalt collector.

### InPars

- API base endpoint: `https://inpars.ru/api/v2/estate` (GET/POST; JSON or XML).
- Source IDs: Avito=1, Cian=2, Youla=5, Yandex Realty=13, Domclick=22.
- Default list size 500; maximum 1,000; 10 requests/min.
- URL refresh task endpoint: `https://inpars.ru/api/v2/estate/task`; up to 10 URLs/request; currently supports Avito, Cian, Youla and Domclick for this URL-task function (not Yandex).
- Published tariff: 500 RUB/3 days or 3,000 RUB/30 days for one region and one deal type (sale/rent); Moscow rate is doubled. This is paid and is not approved as a Cobalt data dependency.
- API documentation and tariff:
  - https://inpars.ru/content/api
  - https://inpars.ru/pay/api

### Rest-App

- Offers `/api-cian/ads` and `/api-youla/ads` JSON/XML endpoints and common access to Avito, Cian, Youla and other sources.
- Published access: 15-day trial; from 4,000 RUB per 30 days; shared limit of 10,000 advertisements/day; up to 1,000/request.
- No confirmation that Domclick and Yandex are included in that same access.
- These endpoints return the vendor's collected base, not source-native portal feeds.
- References:
  - https://rest-app.net/api-cian
  - https://rest-app.net/api-youla
  - https://rest-app.net/connect

### ADS-API

- Advertises an API to a separately collected database, with advertised access to Avito, Yandex Realty, Cian, Youla and other portals.
- API price page lists 3,000 RUB/month standard, 2,000 without phones, and 5,000 for one-second polling; 14-day test access.
- A catalogue record last updated 29 Oct 2025 states the dataset's last additions were December 2024. Treat feed freshness as unverified; not a current primary source.
- References:
  - https://ads-api.ru/apiorder
  - https://ads-api.ru/price
  - https://apiportal.ru/catalog/dostup-k-baze-cherez-api-integratsiya-s-bazoy-obektov-nedvizhimosti-dlya-sistem-tipa-crm-saytov-i-t-/

## Implementation direction

Do not write five guessed collectors and claim they work. Build independent, source-specific adapters using the existing Cobalt ingestion path:

1. **Avito first:** run a read-only request against the public search interface with a narrow real-estate query; confirm JSON shape, pagination, source item ID, fields and original URL.
2. **Cian second:** same smoke-test discipline for the public search endpoint; stop on a challenge/block response.
3. **Domclick third:** validate request parameters and response schema; treat 403/429 as blocked, not as a prompt to evade controls.
4. **Yandex fourth:** parse only the initial public SSR result set; do not call or bypass the signed gate API.
5. **Youla fifth:** find a current self-operated read path or a source-approved feed. The official YML/XML help page only covers uploading one's own ads; do not substitute a third-party vendor database without explicit approval.

Each adapter should:
- have a stable source key and external listing ID;
- normalize into the existing `ListingCreateRequest` / `POST /api/v1/listings/batch` contract;
- persist source URL, observed timestamp, photos only where allowed, raw non-sensitive attributes and source status;
- use conservative cross-source object matching;
- track new, price-changed, relisted, removed and stale listings;
- expose health, last-success time, error state and rate-limit backoff.

## Current implementation state (updated 5 Dec 2026)

- Existing Cobalt database, listing models, price history, idempotent batch ingest, public catalogue, customer read API and seller/property moderation are implemented.
- **Partner-feed registry, audited normalized JSON batch ingestion and administrator UI are implemented in checkpoints 0.3.14–0.3.15.** At `/moderation/feeds`, an administrator records the partner/authorization reference, explicitly allows source keys, enables/disables a feed and submits a bounded batch. Each run stores counts and bounded error details; unauthorized source keys are rejected.
- This is an ingestion transport/API for inventory a partner is permitted to transmit. It does not crawl portals and does not establish that Cobalt has a legal basis merely because a feed was registered.
- No partner feed has been registered or connected yet; no live portal data has been imported through it.
- No source-specific XML/YML parser, external pull adapter or scheduled ingestion worker is implemented yet.
- No third-party provider has been purchased or connected. No synthetic listings are to be inserted.

### YRL/XML partner file format

- Yandex's official real-estate feed documentation identifies the residential format as YRL (XML), with a `realty-feed` root and one `offer` per property, using `internal-id`, `type`, `category`, `location`, `sales-agent`, `price`, and property-detail elements.
- Cobalt's bounded residential YRL parser, protected partner-feed upload endpoint, browser file picker and preview-before-import flow are verified in checkpoints 0.3.18–0.3.24. Later checkpoints add conservative street/house extraction, cadastral land identity, required YRL field checks, room `living-space` fallback and city-qualified property identity. They process only files a partner is permitted to provide, not a crawler or an automatic Yandex connection. CI at 0.3.28: 84 passed, 5 warnings; the YRL preview→confirm-import end-to-end regression passes. Render deployment dep-dc9vku8ae00c73dej4dg for the same flow reached live at 2026-12-05 11:51:32 UTC.
- The YRL residential specification permits room offers to provide `living-space` instead of `area`; Cobalt now supports this fallback and prefers `room-space` when present.
- References: https://www.yandex.ru/support/realty/ru/feed/content-requirements ; https://yandex.ru/support/realty/ru/feed/requirements-sale-housing

## Public location precision

- Public REST listing list/detail routes and public web catalogue list/detail routes use `listing_to_public_dict`, which rounds valid coordinate pairs to three decimal places. Missing, partial or invalid pairs are omitted.
- The internal write response and personal-API-key customer integration routes retain exact source precision; these are not the public unauthenticated read routes.
- The OpenStreetMap detail iframe also uses the rounded location, not the exact source coordinates.
- Regression tests cover the four public read routes and verify that the internal ingestion response remains exact. GitHub Actions run 47516079250: 84 passed, 5 warnings. Render deployment dep-dc9virfpdutc73fufjtg reached live at 2026-12-05 11:47:32 UTC.
**No Metrapi API. No paid third-party dependency without explicit approval. No bypass of access controls.**
