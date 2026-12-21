#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="${APP_DIR:-/opt/cobalt-realty-api}"
ENV_FILE="/etc/cobalt-realty-api.env"
BRANCH="feature/metrapi-catalog-telegram-2026-12-20"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo bash $0" >&2
  exit 1
fi
if [[ ! -d "$APP_DIR/.git" || ! -x "$APP_DIR/.venv/bin/python" ]]; then
  echo "Cobalt Realty is not bootstrapped at $APP_DIR" >&2
  exit 1
fi
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE; stop without changing the app." >&2
  exit 1
fi
if [[ -n "$(git -C "$APP_DIR" status --porcelain)" ]]; then
  echo "The checkout has local changes. Commit or save them before updating." >&2
  exit 1
fi

git -C "$APP_DIR" fetch --prune origin "$BRANCH"
git -C "$APP_DIR" switch "$BRANCH" 2>/dev/null || \
  git -C "$APP_DIR" switch --track -c "$BRANCH" "origin/$BRANCH"
git -C "$APP_DIR" pull --ff-only origin "$BRANCH"

# Read the root-only server environment for the backup utility.
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

echo "Creating a PostgreSQL backup before updating services..."
"$APP_DIR/.venv/bin/python" "$APP_DIR/deploy/backup_postgres.py"

echo "Stopping the single background worker during the API upgrade..."
systemctl stop cobalt-realty-worker.service || true

echo "Installing the code version from $BRANCH..."
"$APP_DIR/.venv/bin/python" -m pip install --upgrade "$APP_DIR"

echo "Restarting API; Alembic migrations run on API startup..."
systemctl restart cobalt-realty-api.service

ready=0
for attempt in $(seq 1 30); do
  if curl --silent --show-error --fail http://127.0.0.1:8010/health/ready >/dev/null; then
    ready=1
    break
  fi
  sleep 2
done

if [[ "$ready" -ne 1 ]]; then
  echo "API did not become ready. Worker remains stopped. Inspect:" >&2
  systemctl --no-pager --full status cobalt-realty-api.service || true
  journalctl -u cobalt-realty-api.service -n 100 --no-pager || true
  exit 1
fi

systemctl start cobalt-realty-worker.service
echo "Deployment ready:"
curl --silent --show-error --fail http://127.0.0.1:8010/health/ready
echo
git -C "$APP_DIR" rev-parse --short HEAD
