# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.1.0 foundation  
**Date:** 2026-12-05  
**Repository:** https://github.com/cobaltdaniil-byte/cobalt-realty-api  
**Branch:** main

## Locked product scope

| Category | Sale | Rent |
|---|---:|---:|
| Apartments | Yes | Yes |
| Houses | Yes | Yes |
| Land plots | Yes | No |
| Commercial property | Yes | Yes |

## Implemented and committed

- FastAPI application with `/health`.
- `POST /api/v1/sellers/classify` for explainable seller classification.
- `POST /api/v1/listings/validate` for category/deal validation.
- Pydantic schemas with land-rental rejection, coordinate-pair validation and floor consistency checks.
- PostgreSQL schema proposal separating canonical property objects from source listings.
- Seller entities, seller evidence, 30-day activity snapshots and listing price history.
- Seller classes: `private_owner`, `agent`, `agency`, `developer`, `unknown`.
- Distinguishes an agency from an individual realtor.
- Owner-label conflicts with professional evidence are flagged for review and excluded from the confirmed-owner filter.
- Negative phrases such as "риелторов не беспокоить" are not treated as evidence that the author is a realtor.
- Volume counts are based on unique properties after deduplication, not raw listing rows.
- Render Blueprint configured for a Free web service and `/health` health check.
- GitHub Actions workflow runs tests for pushes and pull requests.

## Verified CI

- Successful workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47490772379
- Tested commit: `717dfd6f020882609d7fd4619b567d631d754fd6`
- Result: **20 passed**.

## Not implemented yet

- No production PostgreSQL instance or migration has been applied.
- No persistent listing/seller CRUD or search endpoints.
- No real marketplace source adapters or ingestion workers.
- No validated source-specific seller-label mappings from live samples.
- No API-key management or external client authentication.
- No Render service/Blueprint has been applied or deployed.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Next steps

1. Confirm the intended Render workspace.
2. Create and review the Render Blueprint plan; do not approve resources before reviewing the proposed service and cost plan.
3. Deploy the free API service and test `/health`, OpenAPI docs and classification endpoint.
4. Implement PostgreSQL persistence and seller activity rollups.
5. Add listing search/filters and source adapters after reviewing each source's access terms and data rights.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not change the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown sellers out of the "private owners only" filter.
- Do not classify sellers from raw listing-row counts; deduplicate properties first.
