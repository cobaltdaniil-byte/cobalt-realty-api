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
7. The ГОС filter/badge is a data-screening aid: apartment sale, exactly one room, source-normalized seller type `private_owner`, build year from 2000 through the current calendar year inclusive. It is not a legal eligibility decision or proof of seller identity; unknown seller type never qualifies.

## Target routes and flows

Registration-gated catalogue/search/map/detail, CRM integration, privacy and terms; account registration/login/logout/email verification/password reset/profile/theme/city; saved searches/favorites/subscription/balance; partner referral dashboard and payouts; ticket conversations; Telegram linking/preferences/bot/proxy; admin users/admins/listings/balances/partners/payouts/support/integrations/queues; CRM API and other authenticated integrations.

## Migration phases

### Phase 1 — technical foundation (implemented in this branch)
- Static Next.js layout and catalogue screen with filters, pagination, loading/empty/error states.
- Static login, registration, listing detail, dashboard, admin login/dashboard and document route shells.
- Go API foundation: MySQL/GORM, account register/login/logout/me, listing feed/detail, saved searches, favorites and initial ticket create/list routes.
- GORM entities for users/sessions, objects/source listings/price history, saved searches, favorites, tickets/messages, referrals, idempotency ledger, payouts, encrypted integration settings and Telegram notification outbox.
- AES-GCM helper for integration secrets and unit tests for password hashing, token hashing and government filter rules.
- Docker Compose/Nginx and CI workflow.

### Phase 2 — ingestion and preservation (worker code implemented; live data and production migration pending)
The Metrapi adapter, global request scheduler, provider Retry-After handling, feed cursors, leases, reconciliation, source mapping, deduplication and persistent notification outbox are implemented. Actual source credentials/permission and a real-data import still need verification. The production PostgreSQL-to-MySQL migration and its backup/rollback validation are not implemented.

### Phase 3 — account and commercial logic (implemented except online checkout)
Email confirmation/reset, profile settings, admin-managed subscription entitlements, wallet ledger, referral accruals, payout requests/approval/refunds with idempotent ledger entries, and ticket conversations/admin replies are implemented. Online checkout is pending selection of a payment provider.

### Phase 4 — Telegram, integrations and administration (code implemented; live credentials pending)
Telegram account linking by one-use code, notification preferences, persistent outbox, deduplication, bounded retries, proxy settings, queue diagnostics, encrypted integration settings, SMTP/Telegram/Metrapi diagnostic endpoints, admin console and CRM API keys are implemented. A real Telegram and SMTP delivery test still requires credentials configured on the target environment.

### Phase 5 — parity and cutover (not completed)
Capture and compare original desktop/mobile behavior, complete responsive acceptance, run disposable-account end-to-end flows on authorised real data, test the government rule in Sterlitamak/Salavat/Стерлитамак, verify payout idempotency, prepare a production data migration, back up and rehearse rollback. Switch the domain only after acceptance and explicit approval.

## Implemented in the migration branch

- Go API and MySQL persistence, separate API and worker processes, static Next.js export and Nginx reverse proxy.
- Metrapi-backed saved-search polling with a database-wide request gate, cursor/lease protection, reconciliation and a persistent Telegram delivery queue. The shared gate enforces both the provider's 2.2-second minimum and a configurable hard cap of 500 requests in any rolling 24 hours by default (about one request every 172.8 seconds). The cap is shared by feed and reconciliation workers through the MySQL state row; a second container cannot bypass it. Browser requests do not start provider polling.
- Account registration, verified-email sessions, verification/resend and password-reset flows; SMTP integration settings are encrypted at rest and have an admin diagnostic.
- Saved-search create/edit/delete, favorites, Telegram linking/preferences, partner referral attribution and payout requests, support conversations, CRM API keys and protected CRM listing endpoints.
- Admin bootstrap, admin role management, user/subscription controls, balance ledger/top-ups, payouts/referrals, support, integration settings and worker/notification diagnostics.
- Filtered catalogue, detail pages, price history, photo gallery and map/radius search. Public map coordinates are rounded; CRM API coordinates are exact.
- Browser catalogue, map and direct listing-detail endpoints require a valid session for an active account with a confirmed email. CRM endpoints remain separately protected by customer API keys.

## Remaining release blockers

- Real source data can be activated only through an authorized API or a partner feed with documented rights. No Avito scraping, security-challenge bypass or invented/test listings are permitted. A successful provider connection and actual imported records still need to be verified.
- The default Metrapi request budget is 500 per rolling 24 hours. Confirm the actual account quota in the provider cabinet and lower `METRAPI_DAILY_REQUEST_BUDGET` in `.env` before enabling the key if the plan limit is lower. No production key has been activated and no real listing import has been verified.
- SMTP credentials must be configured on the target server and a real delivery test completed.
- The target MySQL environment, migration from the current production PostgreSQL database, backup/restore rehearsal and rollback plan are not complete.
- Billing/payment-provider selection and a production checkout flow are not implemented; subscriptions can currently be managed by an administrator.
- Full production security/abuse review, legal review of privacy/terms copy, responsive acceptance and end-to-end testing against approved real source data remain before cutover.
- The original host was not accessible to visual inspection during the initial pass, so pixel-perfect parity cannot yet be certified.
