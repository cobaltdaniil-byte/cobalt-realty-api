# Migration: Next.js static export + Go/Gin + GORM + MySQL

Status: **functional migration branch under validation; not deployed and not connected to production data**. The production FastAPI/PostgreSQL site remains the live system until a separately approved migration and cutover.

## Target runtime

- Frontend: Next.js 16.5.3, React 19, TypeScript, App Router and `output: "export"`. Browser receives static files only. No SSR, Server Actions, Next API routes or server-side page rendering.
- API: Go 1.27.5, Gin 1.12, GORM 1.31 and MySQL 8.4.
- Nginx serves the static export and forwards `/api/*` to Go. The browser never connects directly to Metrapi.
- Separate Go worker processes handle Metrapi polling, reconciliation and Telegram delivery/link updates. Browser requests must not trigger provider polling.

## Data and security boundaries

1. Existing FastAPI/PostgreSQL app and production database remain untouched during migration.
2. New MySQL schema starts empty. No production users, passwords, balances, Telegram accounts, API keys, listing contacts or personal data are copied into test environments.
3. Production credentials are not committed. Metrapi, SMTP and Telegram secrets must be injected through protected server settings and encrypted before database storage.
4. Production PostgreSQL-to-MySQL transformation needs a separate reviewed migration, backup, reconciliation and rollback plan.
5. Property objects and source listings are separate. One physical object can retain several portal publications and price history per publication.
6. Financial operations use unique idempotency keys and transactions. Retries/callbacks must never double-credit or double-pay.
7. Government eligibility is strict: apartment sale, exactly one room, confirmed private owner, build year from 2000 through the current calendar year inclusive. Unknown seller type never qualifies.

## Routes and flows to implement

Registration-gated catalogue/search/map/detail, CRM integration, privacy and terms; account registration/login/logout/email verification/password reset/profile/theme/city; saved searches/favorites/subscription/balance; partner referral dashboard and payouts; ticket conversations; Telegram linking/preferences/bot/proxy; admin users/admins/listings/balances/partners/payouts/support/integrations/queues; CRM API and other authenticated integrations.

## Migration phases

### Phase 1 — technical foundation (current branch)
- Static Next.js layout and catalogue screen with filters, pagination, loading/empty/error states.
- Static login, registration, listing detail, dashboard, admin login/dashboard and document route shells.
- Go API foundation: MySQL/GORM, account register/login/logout/me, listing feed/detail, saved searches, favorites and initial ticket create/list routes.
- GORM entities for users/sessions, objects/source listings/price history, saved searches, favorites, tickets/messages, referrals, idempotency ledger, payouts, encrypted integration settings and Telegram notification outbox.
- AES-GCM helper for integration secrets and unit tests for password hashing, token hashing and government filter rules.
- Docker Compose/Nginx and CI workflow.

### Phase 2 — ingestion and preservation
Implement Metrapi adapter with a global request scheduler, provider Retry-After, cursors, caching, source mapping, deduplication and audited delistings. Import only authorized data. Build and validate a separate production PostgreSQL-to-MySQL migration; test deployments must not contain personal data.

### Phase 3 — full account and commercial logic
Email confirmation/reset, profile settings, subscription entitlements, wallet ledger, referral accruals, bank selection, payout approval and idempotent callbacks; full ticket conversations and admin replies.

### Phase 4 — Telegram, integrations and administration
Link Telegram by username and one-use code; notification preference; dedicated worker with persistent outbox, deduplication and bounded exponential backoff; bot menu, proxy settings, delivery queue and diagnostics; SMTP/Telegram connection tests; admin console and CRM compatibility.

### Phase 5 — parity and cutover
Capture original desktop/mobile behavior, compare all page states, run disposable-account end-to-end flows, test the government rule in Sterlitamak/Salavat/Ishimбай, verify payout idempotency, back up and rehearse rollback. Switch the domain only after acceptance.

## Implemented in the migration branch

- Go API and MySQL persistence, separate API and worker processes, static Next.js export and Nginx reverse proxy.
- Metrapi-backed saved-search polling with a database-wide request gate, cursor/lease protection, reconciliation and a persistent Telegram delivery queue. Each saved search is rescheduled no faster than 20 seconds, including continuation pages; the worker's lightweight database scheduler wakes once per second. Browser requests do not start provider polling.
- Account registration, verified-email sessions, verification/resend and password-reset flows; SMTP integration settings are encrypted at rest and have an admin diagnostic.
- Saved-search create/edit/delete, favorites, Telegram linking/preferences, partner referral attribution and payout requests, support conversations, CRM API keys and protected CRM listing endpoints.
- Admin bootstrap, admin role management, user/subscription controls, balance ledger/top-ups, payouts/referrals, support, integration settings and worker/notification diagnostics.
- Filtered catalogue, detail pages, price history, photo gallery and map/radius search. Public map coordinates are rounded; CRM API coordinates are exact.
- Browser catalogue, map and direct listing-detail endpoints require a valid session for an active account with a confirmed email. CRM endpoints remain separately protected by customer API keys.

## Remaining release blockers

- Real source data can be activated only through an authorized API or a partner feed with documented rights. No Avito scraping, security-challenge bypass or invented/test listings are permitted. A successful provider connection and actual imported records still need to be verified.
- SMTP credentials must be configured on the target server and a real delivery test completed.
- The target MySQL environment, migration from the current production PostgreSQL database, backup/restore rehearsal and rollback plan are not complete.
- Billing/payment-provider selection and a production checkout flow are not implemented; subscriptions can currently be managed by an administrator.
- Full production security/abuse review, legal review of privacy/terms copy, responsive acceptance and end-to-end testing against approved real source data remain before cutover.
- The original host was not accessible to visual inspection during the initial pass, so pixel-perfect parity cannot yet be certified.
