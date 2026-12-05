# Marketplace source integration research

**Checked:** 2026-12-05  
**Product:** Cobalt Realty  
**Confirmed first wave:** Avito, Cian, Domclick, Youla, Yandex Realty  
**Goal:** Build an independent property catalogue and ingestion pipeline. Metrapi is a product reference only, never a data source.

## Why source direction matters

Several official marketplace integrations found during research are designed to publish an agency/developer's own XML inventory *to* a portal. That is the opposite direction from Cobalt Realty's requirement: reading public marketplace advertisements *from* a portal into Cobalt Realty. An upload feed must not be mistaken for an export API.

## Source-by-source status

| Source | Official interfaces found | What they provide | General public listing read API |
|---|---|---|---|
| Avito | Avito Business API / developer catalogue | Account-oriented operations for an authorised seller's own advertisements | Not confirmed |
| Cian | Public API at public-api.cian.ru; account access key requested via import@cian.ru | Account-level API functionality; API terms govern use and restrict automated collection/copying/distribution through the API without prior permission | Not confirmed |
| Domclick | Public agency chat API; API statistics material; XML feed integration | Agency chats/statistics for publisher inventory; partner XML is an upload route | Not confirmed |
| Youla | Official Help Center and paid-tariff bulk publication | Publishing the account holder's own advertisements in bulk | Not found |
| Yandex Realty | XML/partner feed; official service terms | Submitting a partner's own listings; current terms restrict automated copying and commercial/public redistribution without prior written permission | Not found |

## Primary references

- Avito developer API catalogue: https://developers.avito.ru/api-catalog
- Avito Business API entry point: https://developers.avito.ru/
- Cian API documentation: https://public-api.cian.ru/docs/latest
- Cian API usage terms: https://www.cian.ru/legal-documents/usloviya_ispolzovaniya_servisa_api_855
- Domclick public agency chat API: https://public-api.domclick.ru/chats/swagger
- Domclick API statistics for publisher listings: https://domclick.ru/fs/public/docs/Статистика_API_Домклик.pdf
- Youla Help Center, bulk publication: https://help.youla.ru/level-2/podacha
- Yandex Realty partner feed information: https://realty.yandex.ru/promotion/
- Yandex Realty current terms: https://yandex.ru/legal/realty_termsofuse/ru/

## Engineering decision

Do not write five guessed scrapers against page internals and pretend that they are durable integrations. Such code would be brittle, and for some sources the current published terms explicitly restrict automated copying or redistribution.

Build the Cobalt Realty ingestion core independently of any one provider:

1. One adapter per source with its own credentials/configuration, paging, rate limits, health state and last-success timestamp.
2. A normalized listing contract feeding the existing idempotent /api/v1/listings/batch persistence path.
3. Per-source external IDs and canonical property matching so one property advertised on several portals can be represented as one property with multiple source listings.
4. Source status transitions for active, withdrawn, expired and unavailable records, plus price-history observations.
5. Retain the source URL and observed timestamps. Store photographs, descriptions, seller names and contact details only when the applicable channel grants the required rights and data-processing basis.
6. Do not enable a connector until its read access and onward display/use rights are confirmed. Never bypass login, CAPTCHA, rate limits, or other technical access controls.

## Next implementation order

1. Confirm a working read channel for Avito that covers the intended public inventory, not merely one authorised seller account.
2. Use that confirmed contract to implement and test the first end-to-end adapter against the existing database.
3. Reuse the proven adapter/normalization pattern for Cian, Domclick, Youla and Yandex Realty, each only when its own read channel is confirmed.
4. Run a small real-data validation before enabling scheduled collection: source IDs, listing fields, original links, duplicate behaviour, price history and stale/removed listing handling.

**No demo properties. No Metrapi API. No paid services or infrastructure without explicit approval.**