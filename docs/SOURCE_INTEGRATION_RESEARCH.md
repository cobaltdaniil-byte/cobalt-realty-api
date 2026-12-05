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

## Current implementation state

- Existing Cobalt database, listing models, price history, idempotent batch ingest, public catalogue and customer read API are already present.
- **No external source adapter or scheduled ingestion worker is implemented yet.**
- No live source request has yet been confirmed from the Cobalt runtime.
- No third-party provider has been purchased or connected.
- No synthetic listings are to be inserted.

**No Metrapi API. No paid third-party dependency without explicit approval. No bypass of access controls.**
