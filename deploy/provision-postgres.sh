#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/provision-postgres.sh" >&2
  exit 1
fi

ENV_FILE="/etc/cobalt-realty-api.env"
DB_NAME="cobalt_realty"
DB_USER="cobalt_realty_app"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE. Run deploy/bootstrap-ubuntu.sh first." >&2
  exit 1
fi
if ! grep -q '^DATABASE_URL=postgresql+psycopg://DB_USER:URL_ENCODED_PASSWORD@' "$ENV_FILE"; then
  echo "DATABASE_URL is already configured. Refusing to replace it." >&2
  exit 1
fi
if ! command -v psql >/dev/null 2>&1 || ! command -v runuser >/dev/null 2>&1; then
  echo "PostgreSQL server/client and runuser are required." >&2
  exit 1
fi
if ! runuser -u postgres -- psql -d postgres -v ON_ERROR_STOP=1 -tAc 'SELECT 1' >/dev/null; then
  echo "Cannot access the local PostgreSQL server as its postgres OS user." >&2
  exit 1
fi

role_exists="$(runuser -u postgres -- psql -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname = '$DB_USER'")"
database_exists="$(runuser -u postgres -- psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'")"
if [[ "$role_exists" == "1" || "$database_exists" == "1" ]]; then
  echo "Database or role already exists ($DB_NAME / $DB_USER). Refusing to alter existing data." >&2
  exit 1
fi

db_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
runuser -u postgres -- psql -d postgres -v ON_ERROR_STOP=1 -v app_password="$db_password" <<'SQL'
CREATE ROLE cobalt_realty_app LOGIN PASSWORD :'app_password';
CREATE DATABASE cobalt_realty OWNER cobalt_realty_app;
SQL

database_url="postgresql+psycopg://${DB_USER}:${db_password}@127.0.0.1:5432/${DB_NAME}"
python3 - "$ENV_FILE" "$database_url" <<'PY'
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
database_url = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
updated = []
replaced = False

for line in lines:
    if line.startswith("DATABASE_URL="):
        if replaced:
            continue
        updated.append(f"DATABASE_URL={database_url}")
        replaced = True
    else:
        updated.append(line)

if not replaced:
    updated.append(f"DATABASE_URL={database_url}")

payload = "\n".join(updated) + "\n"
fd, temp_name = tempfile.mkstemp(prefix=".cobalt-realty-env-", dir=str(path.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temp_name, 0o600)
    os.replace(temp_name, path)
finally:
    if os.path.exists(temp_name):
        os.unlink(temp_name)
PY

unset db_password database_url
echo "Created a separate PostgreSQL database and role for Cobalt Realty."
echo "DATABASE_URL was saved to $ENV_FILE (root-only, mode 0600)."
echo "The existing databases and roles were not changed."
