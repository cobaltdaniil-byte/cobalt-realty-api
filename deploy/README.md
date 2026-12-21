> **Важно:** эта инструкция относится к прежнему Python/FastAPI + PostgreSQL развёртыванию. Она не устанавливает новую ветку Next.js + Go + MySQL и не должна использоваться для миграционного стека. Для него используйте `docs/MIGRATION_NEXT_GO_MYSQL.md` и корневой `compose.yaml`. Не запускайте эти старые systemd/backup-скрипты как часть новой миграции.

# Ubuntu/VDS deployment

These files prepare a self-hosted deployment. They do not deploy anything by themselves and do not touch an existing parser or another application. The installer deliberately does not start services until the database URL has been set.

## Requirements

- Ubuntu 24.04 recommended; Python 3.11+ is required.
- A dedicated PostgreSQL database and user. The app does not create or alter PostgreSQL roles/databases.
- A Git checkout of this repository at `/opt/cobalt-realty-api`.
- Nginx (or another reverse proxy) and a DNS name chosen by the operator.

The VDS application is independent of Render. Do not point it at a temporary/test database. Do not enable the legacy direct-Avito startup hooks.

## Install the service files

Clone the approved feature branch into the expected directory using a GitHub credential that has access to this private repository:

```bash
sudo mkdir -p /opt
sudo git clone --branch feature/metrapi-catalog-telegram-2026-12-20 \
  https://github.com/cobaltdaniil-byte/cobalt-realty-api.git /opt/cobalt-realty-api
sudo bash /opt/cobalt-realty-api/deploy/bootstrap-ubuntu.sh
```

The installer installs Python dependencies, creates the dedicated `cobalt-realty` system account, creates a root-only environment file and installs systemd unit files. It does **not** enable or start any service. It preserves an existing `/etc/cobalt-realty-api.env` rather than overwriting secrets.

## Configure PostgreSQL and secrets

By default, use the existing local PostgreSQL server on the VDS (the script creates a separate database and login; it does not touch other databases such as `sky_messenger`):

```bash
sudo bash /opt/cobalt-realty-api/deploy/provision-postgres.sh
```

The script requires a working local PostgreSQL server and stops safely if the database `cobalt_realty` or role `cobalt_realty_app` already exists. It generates a strong URL-safe password and writes the new `DATABASE_URL` into the root-only environment file. If PostgreSQL is not installed yet, install/start the server first. If you use an external PostgreSQL host instead, edit the environment file manually:

```bash
sudoedit /etc/cobalt-realty-api.env
```

For an external database, set `DATABASE_URL` to a dedicated database URL, for example:

```text
DATABASE_URL=postgresql+psycopg://cobalt_user:URL_ENCODED_PASSWORD@db.example.net:5432/cobalt_realty
```

URL-encode reserved characters in the database username and password. The installer generates `APP_ENCRYPTION_KEY`, `SITE_BOOTSTRAP_TOKEN`, `API_WRITE_KEY` and `API_ADMIN_KEY` once. Do not regenerate them on a later deployment:

- `APP_ENCRYPTION_KEY` must be identical for the API and worker. Losing it makes encrypted Metrapi and Telegram credentials unreadable.
- `SITE_BOOTSTRAP_TOKEN` is used only when creating the first administrator account. Read it locally from the server and enter it in the first registration form.
- `API_WRITE_KEY` and `API_ADMIN_KEY` are separate server-side credentials. Keep them out of browser code and GitHub.
- The Metrapi API key and Telegram Bot token are entered later in the protected `/admin` interface; they are encrypted in PostgreSQL.

Keep the environment file root-owned with mode 0600. The services read it through systemd before dropping privileges.

## Start the API and the single background worker

```bash
sudo systemctl enable --now cobalt-realty-api.service
curl -fsS http://127.0.0.1:8010/health/ready
sudo systemctl enable --now cobalt-realty-worker.service
sudo systemctl enable --now cobalt-realty-backup.timer
```

The API applies the Alembic migrations during startup. The worker starts after the API service and shares the same PostgreSQL database and encryption key. Run exactly one worker instance.

Inspect service logs and status:

```bash
sudo systemctl status cobalt-realty-api cobalt-realty-worker
sudo journalctl -u cobalt-realty-api -n 100 --no-pager
sudo journalctl -u cobalt-realty-worker -n 100 --no-pager
sudo systemctl list-timers cobalt-realty-backup.timer
```

The API listens only on `127.0.0.1:8010`; publish it through the reverse proxy. Copy `deploy/nginx/cobalt-realty.conf.example` to the Nginx sites directory, replace `realty.example.com` with the chosen hostname, then run `nginx -t` and reload Nginx. Configure TLS for that hostname separately.

## PostgreSQL backup

The systemd timer runs a compressed custom-format `pg_dump` every day at 02:35 UTC. Backups are stored under `/var/backups/cobalt-realty`, with mode 0600 and 14-day local retention by default. Change `BACKUP_RETENTION_DAYS` in the environment file to alter retention. After changing systemd units or the environment file, reload/restart as appropriate.

Check the client version with `pg_dump --version`; use a PostgreSQL client whose major version is the same as or newer than the server. Test a backup before relying on it:

```bash
sudo systemctl start cobalt-realty-backup.service
sudo journalctl -u cobalt-realty-backup.service -n 50 --no-pager
sudo ls -lh /var/backups/cobalt-realty
```

A restore is destructive to the target database. Restore only into a new/empty database after confirming the destination:

```bash
pg_restore --no-owner --no-acl --dbname=postgresql://USER:PASS@HOST:5432/EMPTY_DATABASE \
  /var/backups/cobalt-realty/NAME.dump
```

The database backup does not include `/etc/cobalt-realty-api.env`. Keep a secure off-server copy of the environment file, especially the persistent encryption key. A backup stored only on the same VDS is not an off-site backup.

## Run the Python and PostgreSQL tests

The GitHub Actions workflow starts a disposable PostgreSQL 16 service and runs the full Python suite, including a test that applies all Alembic migrations through revision `20261220_0009`, exercises the persistence/moderation workflow on PostgreSQL, then drops only its own temporary schema.

For a manual run, use a dedicated disposable test database, never production:

```bash
TEST_DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:5432/cobalt_realty_ci' \
  /opt/cobalt-realty-api/.venv/bin/pytest -q
```

The PostgreSQL test creates a uniquely named schema and removes it when finished. The database user therefore needs permission to create and drop schemas. All other API tests use an isolated in-memory SQLite database.

## Safe deployment notes

- The feature branch and draft PR remain separate from `main`; no merge is performed here.
- The old direct-Avito startup hooks stay disabled (`ENABLE_LEGACY_AVITO_STARTUP_HOOKS=false`).
- Metrapi requests are coordinated by the database-backed rate gate in the worker.
- Do not run two workers against the same database.
- Do not replace `APP_ENCRYPTION_KEY` during code updates or service restarts.
- Do not reuse the short-lived Render test database for this VDS deployment.

## Exact site hostname: avito.cobaltinc.ru

The VDS reverse-proxy template for the requested hostname is `deploy/nginx/avito.cobaltinc.ru.conf.example`. It proxies to the API bound on loopback at `127.0.0.1:8010`; it does not expose Uvicorn directly to the Internet.

Before issuing TLS, verify the existing A/AAAA records for `avito.cobaltinc.ru` at the authoritative DNS provider. Point only the website hostname to the VDS public IP. Do not replace nameservers, edit MX records, or touch unrelated subdomains. The VDS public IP must be taken from the server/provider panel; it is not guessed here.

Install and enable the site after the API is healthy:

```bash
sudo install -m 0644 /opt/cobalt-realty-api/deploy/nginx/avito.cobaltinc.ru.conf.example /etc/nginx/sites-available/avito.cobaltinc.ru
sudo ln -sfn /etc/nginx/sites-available/avito.cobaltinc.ru /etc/nginx/sites-enabled/avito.cobaltinc.ru
sudo nginx -t
sudo systemctl reload nginx
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d avito.cobaltinc.ru --redirect
```

The certificate command must be run only after the hostname resolves to this VDS and inbound TCP ports 80 and 443 are reachable. Certbot adds HTTPS and HTTP-to-HTTPS redirection.

## Updating the VDS after the first installation

The release script fetches the tested feature branch, refuses to overwrite a dirty checkout, takes a PostgreSQL backup, pauses the single worker, updates dependencies, restarts the API, waits for `/health/ready`, then starts the worker. It does not merge into `main`.

```bash
sudo bash /opt/cobalt-realty-api/deploy/update-vds.sh
```

If API readiness fails, the worker stays stopped and the script prints the API status and recent journal. Do not start a second worker while diagnosing.

## Exact site hostname: avito.cobaltinc.ru

The VDS reverse-proxy template for the requested hostname is `deploy/nginx/avito.cobaltinc.ru.conf.example`. It proxies to the API bound on loopback at `127.0.0.1:8010`; it does not expose Uvicorn directly to the Internet.

Before issuing TLS, verify the existing A/AAAA records for `avito.cobaltinc.ru` at the authoritative DNS provider. Point only the website hostname to the VDS public IP. Do not replace nameservers, edit MX records, or touch unrelated subdomains. The VDS public IP must be taken from the server/provider panel; it is not guessed here.

Install and enable the site after the API is healthy:

```bash
sudo install -m 0644 /opt/cobalt-realty-api/deploy/nginx/avito.cobaltinc.ru.conf.example /etc/nginx/sites-available/avito.cobaltinc.ru
sudo ln -sfn /etc/nginx/sites-available/avito.cobaltinc.ru /etc/nginx/sites-enabled/avito.cobaltinc.ru
sudo nginx -t
sudo systemctl reload nginx
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d avito.cobaltinc.ru --redirect
```

The certificate command must be run only after the hostname resolves to this VDS and inbound TCP ports 80 and 443 are reachable. Certbot adds HTTPS and HTTP-to-HTTPS redirection.

## Updating the VDS after the first installation

The release script fetches the tested feature branch, refuses to overwrite a dirty checkout, takes a PostgreSQL backup, pauses the single worker, updates dependencies, restarts the API, waits for `/health/ready`, then starts the worker. It does not merge into `main`.

```bash
sudo bash /opt/cobalt-realty-api/deploy/update-vds.sh
```

If API readiness fails, the worker stays stopped and the script prints the API status and recent journal. Do not start a second worker while diagnosing.

## Enable GitHub Actions deployment to the VDS

The VDS deploy workflow is manual only. It never deploys on every push. The repository is public, but SSH access is protected by a dedicated user with password login locked and sudo rights limited to the single release script.

1. After bootstrap and database configuration, run the API and worker using the commands above.
2. On the VDS, generate a dedicated Ed25519 key pair as root (keep the private key readable only by root):

   ```bash
   sudo ssh-keygen -t ed25519 -C github-actions-cobalt-realty -f /root/cobalt-realty-deploy -N ""
   sudo bash /opt/cobalt-realty-api/deploy/setup-deploy-user.sh
   ```

   When prompted, paste the contents of `/root/cobalt-realty-deploy.pub`. The setup script creates `cobalt-realty-deploy`, locks password login and permits that account to execute only the VDS release script as root.
3. Add these repository secrets under **Settings → Secrets and variables → Actions → New repository secret**:
   - `VDS_HOST`: the VDS public IPv4 address or SSH hostname.
   - `VDS_USER`: `cobalt-realty-deploy`.
   - `VDS_SSH_PORT`: SSH port (usually `22`).
   - `VDS_SSH_PRIVATE_KEY`: complete contents of `/root/cobalt-realty-deploy` (private; never paste it into a chat or commit).
   - `VDS_SSH_KNOWN_HOSTS`: verified SSH host-key line(s) for the VDS. Obtain with `ssh-keyscan -p PORT -H HOST` and compare the fingerprint with the VDS provider console before saving.
4. Open **Actions → Deploy tested feature branch to VDS → Run workflow** and select `feature/metrapi-catalog-telegram-2026-12-20` in the branch selector.

The workflow uses strict SSH host-key checking, performs a PostgreSQL backup, updates the tested branch, waits for `/health/ready` and starts the one worker. If the VDS environment file still contains the placeholder database URL, the backup fails safely and no deployment proceeds.

## GitHub Secrets required for the first remote deploy

The manual deploy workflow runs in this repository and can read only secrets made available to this repository (or organization secrets explicitly granted to it). Secrets stored in a different repository are not automatically shared.

Open **Settings → Secrets and variables → Actions** for `cobalt-realty-api` and add:

- `VDS_HOST`: public IPv4 address or SSH hostname of the HighServer VDS.
- `VDS_USER`: SSH account with root access, or a sudo-enabled account that can run `sudo -n bash -s`.
- `VDS_SSH_PRIVATE_KEY`: complete private SSH key matching the public key authorized for that VDS account.
- `VDS_SSH_KNOWN_HOSTS`: verified host-key entry for the same host and port.
- `VDS_SSH_PORT`: optional SSH port; defaults to 22.

The workflow checks these values without printing them. It must stop before SSH if any required secret is missing. The first-install script verifies that the domain's public A record matches the VDS's outbound IPv4 address before requesting a Let's Encrypt certificate. It never changes DNS records.

After adding the secrets, open **Actions → Install Cobalt Realty and HTTPS on VDS → Run workflow**. The workflow is also configured to run on a push to `main`, but manual dispatch is the safer repeat path after credentials are entered.
