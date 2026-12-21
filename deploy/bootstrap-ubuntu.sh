#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash /opt/cobalt-realty-api/deploy/bootstrap-ubuntu.sh" >&2
  exit 1
fi

APP_DIR="${APP_DIR:-/opt/cobalt-realty-api}"
ENV_FILE="/etc/cobalt-realty-api.env"
SERVICE_USER="cobalt-realty"
SERVICE_GROUP="cobalt-realty"

if [[ ! -f "$APP_DIR/pyproject.toml" ]]; then
  echo "Repository not found at $APP_DIR. Clone the approved branch there first." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends python3 python3-venv python3-pip postgresql-client sudo

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 or newer is required. Use Ubuntu 24.04 or install a newer Python and set PYTHON_BIN." >&2
  exit 1
fi

if ! getent group "$SERVICE_GROUP" >/dev/null; then
  groupadd --system "$SERVICE_GROUP"
fi
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --gid "$SERVICE_GROUP" --home-dir /var/lib/cobalt-realty \
    --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi

install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 0750 /var/lib/cobalt-realty
install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 0700 /var/backups/cobalt-realty

if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
fi
"$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -e "$APP_DIR"

if [[ ! -f "$ENV_FILE" ]]; then
  tmp_env="$(mktemp)"
  "$APP_DIR/.venv/bin/python" - > "$tmp_env" <<'PY'
import secrets
from cryptography.fernet import Fernet

print("DATABASE_URL=postgresql+psycopg://DB_USER:URL_ENCODED_PASSWORD@127.0.0.1:5432/cobalt_realty")
print(f"APP_ENCRYPTION_KEY={Fernet.generate_key().decode('ascii')}")
print(f"SITE_BOOTSTRAP_TOKEN={secrets.token_urlsafe(36)}")
print(f"API_WRITE_KEY={secrets.token_urlsafe(48)}")
print(f"API_ADMIN_KEY={secrets.token_urlsafe(48)}")
print("BACKUP_RETENTION_DAYS=14")
print("ENABLE_LEGACY_AVITO_STARTUP_HOOKS=false")
print("RUN_RUNTIME_SMOKE_TEST=false")
PY
  install -o root -g root -m 0600 "$tmp_env" "$ENV_FILE"
  rm -f "$tmp_env"
  echo "Created $ENV_FILE with unique persistent secrets and a placeholder DATABASE_URL."
else
  chown root:root "$ENV_FILE"
  chmod 0600 "$ENV_FILE"
  echo "Preserved existing $ENV_FILE; no existing secrets were changed."
fi

install -o root -g root -m 0644 "$APP_DIR/deploy/systemd/cobalt-realty-api.service.example" \
  /etc/systemd/system/cobalt-realty-api.service
install -o root -g root -m 0644 "$APP_DIR/deploy/systemd/cobalt-realty-worker.service.example" \
  /etc/systemd/system/cobalt-realty-worker.service
install -o root -g root -m 0644 "$APP_DIR/deploy/systemd/cobalt-realty-backup.service.example" \
  /etc/systemd/system/cobalt-realty-backup.service
install -o root -g root -m 0644 "$APP_DIR/deploy/systemd/cobalt-realty-backup.timer.example" \
  /etc/systemd/system/cobalt-realty-backup.timer

systemctl daemon-reload

cat <<'EOF'

Cobalt Realty server files are installed. No service has been started or enabled.

Next:
  1. Edit /etc/cobalt-realty-api.env and replace DATABASE_URL with the dedicated PostgreSQL URL.
  2. Keep APP_ENCRYPTION_KEY unchanged and back it up securely.
  3. Start the API:    systemctl enable --now cobalt-realty-api
  4. Check readiness:  curl -fsS http://127.0.0.1:8010/health/ready
  5. Start one worker: systemctl enable --now cobalt-realty-worker
  6. Enable backups:   systemctl enable --now cobalt-realty-backup.timer

The first-admin token is stored in /etc/cobalt-realty-api.env. Read it locally on the server
and enter it only in the first registration form. Do not paste secrets into chat or GitHub.
EOF
