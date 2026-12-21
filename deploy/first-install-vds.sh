#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "This installer must run as root." >&2
  exit 1
fi

APP_DIR="/opt/cobalt-realty-api"
BRANCH="feature/metrapi-catalog-telegram-2026-12-20"
DOMAIN="avito.cobaltinc.ru"
REPO_URL="https://github.com/cobaltdaniil-byte/cobalt-realty-api.git"

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  git curl ca-certificates nginx certbot python3-certbot-nginx \
  postgresql postgresql-client sudo openssl

systemctl enable --now postgresql

if [[ -d "$APP_DIR/.git" ]]; then
  if [[ "$(git -C "$APP_DIR" remote get-url origin)" != "$REPO_URL" ]]; then
    echo "$APP_DIR is already a Git checkout of a different repository. Refusing to overwrite it." >&2
    exit 1
  fi
  if [[ -n "$(git -C "$APP_DIR" status --porcelain)" ]]; then
    echo "The existing Cobalt Realty checkout has local modifications. Refusing to overwrite." >&2
    exit 1
  fi
  git -C "$APP_DIR" fetch --prune origin "$BRANCH"
  git -C "$APP_DIR" switch "$BRANCH" 2>/dev/null || \
    git -C "$APP_DIR" switch --track -c "$BRANCH" "origin/$BRANCH"
  git -C "$APP_DIR" pull --ff-only origin "$BRANCH"
elif [[ -e "$APP_DIR" ]]; then
  echo "$APP_DIR exists but is not a Git checkout. Refusing to replace it." >&2
  exit 1
else
  install -d -o root -g root -m 0755 /opt
  git clone --branch "$BRANCH" --single-branch "$REPO_URL" "$APP_DIR"
fi

bash "$APP_DIR/deploy/bootstrap-ubuntu.sh"

# Re-runs must preserve an already provisioned database and all existing secrets.
if grep -q '^DATABASE_URL=postgresql+psycopg://DB_USER:URL_ENCODED_PASSWORD@' /etc/cobalt-realty-api.env; then
  bash "$APP_DIR/deploy/provision-postgres.sh"
else
  echo "Preserving the existing configured DATABASE_URL and PostgreSQL data."
fi

install -o root -g root -m 0644 \
  "$APP_DIR/deploy/nginx/avito.cobaltinc.ru.conf.example" \
  /etc/nginx/sites-available/avito.cobaltinc.ru
ln -sfn /etc/nginx/sites-available/avito.cobaltinc.ru \
  /etc/nginx/sites-enabled/avito.cobaltinc.ru

# Preserve every existing Nginx site, including the default site.
# The explicit server_name below is sufficient to route this domain.
nginx -t
systemctl enable --now nginx
systemctl reload nginx

systemctl enable --now cobalt-realty-api.service
api_ready=0
for attempt in $(seq 1 45); do
  if curl --silent --show-error --fail http://127.0.0.1:8010/health/ready >/dev/null; then
    api_ready=1
    break
  fi
  sleep 2
done
if [[ "$api_ready" -ne 1 ]]; then
  echo "Cobalt Realty API did not become ready. Worker will not be started." >&2
  systemctl --no-pager --full status cobalt-realty-api.service || true
  journalctl -u cobalt-realty-api.service -n 120 --no-pager || true
  exit 1
fi

# Let HTTP become available first. Do not request a certificate until DNS is verified.
DNS_A="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u || true)"
PUBLIC_IP="$(curl -4 --max-time 15 --silent --show-error --fail https://api.ipify.org || true)"
if [[ -z "$PUBLIC_IP" || -z "$DNS_A" ]]; then
  echo "Could not verify the public IPv4 address or DNS A record for $DOMAIN." >&2
  echo "Public IP: ${PUBLIC_IP:-unavailable}; DNS A: ${DNS_A:-missing}" >&2
  echo "API is running on loopback and HTTP Nginx is configured; SSL was not requested." >&2
  exit 20
fi
if ! grep -Fxq "$PUBLIC_IP" <<< "$DNS_A"; then
  echo "DNS for $DOMAIN does not point to this VDS. No DNS records were changed." >&2
  echo "VDS public IPv4: $PUBLIC_IP" >&2
  echo "Current DNS A answer(s): $DNS_A" >&2
  echo "Update only the A record for $DOMAIN, then rerun this installer." >&2
  exit 21
fi

# Certbot validates domain control over HTTP-01. It will fail safely if port 80
# is blocked, CAA forbids Let's Encrypt, or another vhost answers the challenge.
certbot --nginx --non-interactive --agree-tos \
  --register-unsafely-without-email --redirect -d "$DOMAIN"

nginx -t
systemctl reload nginx

# Verify the served certificate and application response using the real hostname.
curl --silent --show-error --fail "https://$DOMAIN/health/ready"
echo
openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" \
  -verify_return_error </dev/null 2>&1 | grep -E 'Verify return code: 0|Verification: OK' >/dev/null

systemctl enable --now cobalt-realty-worker.service
systemctl enable --now cobalt-realty-backup.timer

echo
echo "Cobalt Realty is live: https://$DOMAIN"
echo "API and worker are running; TLS certificate was verified."
echo "Initial admin bootstrap token is stored in /etc/cobalt-realty-api.env."
echo "Read it locally on the VDS; do not put it into GitHub or chat."
