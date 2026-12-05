# Cobalt Realty API

Independent backend foundation for Cobalt Inc's real-estate data platform.

## Scope (v1)

| Category | Sale | Rent |
|---|---:|---:|
| Apartments | Yes | Yes |
| Houses | Yes | Yes |
| Land plots | Yes | No |
| Commercial property | Yes | Yes |

No room-only, garage-only, parking-only, vehicle or unrelated listings in v1.

## Core product model

A physical property is separate from each listing that publishes it. One property can have several source listings. Every source listing retains its own source URL, platform ID, price/status history and seller relationship. Deduplication links source listings to a canonical property; it does not erase source records.

## Seller classification is a first-class feature

Canonical seller types:

- `private_owner` — verified private owner.
- `agent` — individual realtor / broker.
- `agency` — real-estate agency.
- `developer` — developer / builder.
- `unknown` — insufficient or conflicting evidence.

The classifier records evidence, confidence, review status and classifier version. The `private_owner_only` filter must include only confirmed private owners; agents, agencies, developers and unknown/unreviewed sellers are excluded.

Activity is measured as **unique properties per source account over a rolling 30-day window, after deduplication**. Raw listing rows are never used as a seller-volume count. Eighteen or more unique properties is a strong professional-activity signal, not proof by itself. Source labels and conflicting signals are retained for audit.

## Initial endpoints

- `GET /health`
- `POST /api/v1/sellers/classify`
- `POST /api/v1/listings/validate` — validates category/deal rules without persisting data yet.

Interactive OpenAPI docs: `/docs`.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[test]"
uvicorn app.main:app --reload
pytest -q
```

## Deploy on Render

The repository includes `render.yaml`. In Render, create a **Blueprint** from this repository and deploy the `cobalt-realty-api` web service. The health check is `/health`. No database or external listing source is required for the initial API process.

## Data-source boundary

This repository does not scrape any marketplace by default. Source integrations must use permitted APIs, partner feeds/exports or other lawful access methods after checking the relevant source terms and privacy requirements. Photo files are not copied automatically; source photo references and media rights are handled separately.

## Checkpoint

Current milestone: foundation and explainable seller-classification prototype. PostgreSQL schema design is included, but a production database, ingestion workers, external source adapters, authentication/API keys and production data are not yet connected.