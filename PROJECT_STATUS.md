# Cobalt Realty API — project checkpoint

**Checkpoint:** 0.1.1 — first test deployment  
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
- Render Blueprint configured for a Free web service in Frankfurt, with `/health` health check and deploys gated on successful GitHub checks.
- GitHub Actions workflow runs tests for pushes and pull requests.

## Verified CI

- Successful workflow run: https://github.com/cobaltdaniil-byte/cobalt-realty-api/actions/runs/47492243263
- Tested commit: `d99ebf90850b9f76c8f27789c8b13aeed26ecca9`
- Result: **20 passed**, 2 warnings.

## Render test deployment

- Blueprint: `exs-dc9rff0u01pc73b49ukg`
- Service: `cobalt-realty-api-test-4i30` (`srv-dc9rfvek1f9s73ft5dmg`)
- Public URL: https://cobalt-realty-api-test-4i30.onrender.com
- Region/plan: Frankfurt / Free
- Deployed commit: `d99ebf90850b9f76c8f27789c8b13aeed26ecca9`
- First build: succeeded.
- First deploy: succeeded; Render reports service state `live`.
- Configured health check: `/health`.
- A separate external curl probe was not completed because DNS resolution was unavailable from the execution environment; do not describe that probe as passed.

## Not implemented yet

- No PostgreSQL database has been provisioned and no database migration has been applied.
- No persistent listing/seller CRUD or search endpoints.
- No real marketplace source adapters or ingestion workers.
- No validated source-specific seller-label mappings from live samples.
- No API-key management or external client authentication.
- No production VPS deployment.
- Existing `dom.cobaltinc.ru` website and Android app remain untouched.

## Next steps

1. Implement PostgreSQL persistence and seller activity rollups in a portable way, so the database can later be migrated to the user's own server.
2. Add listing search/filters, including a strict confirmed-private-owner-only filter.
3. Add source adapters only after reviewing each source's access terms and data rights.
4. Add API-key management and external client authentication before public client integrations.
5. Plan and test migration to the user's own VPS; Render remains a temporary test surface.

## Operating rules

- Do not claim a feature is complete until committed and verified.
- Keep this file updated at each meaningful checkpoint.
- Do not change the existing real-estate website or Android wrapper unless specifically requested.
- Keep unknown sellers out of the "private owners only" filter.
- Do not classify sellers from raw listing-row counts; deduplicate properties first.
