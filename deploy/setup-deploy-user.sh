#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/setup-deploy-user.sh" >&2
  exit 1
fi

APP_DIR="${APP_DIR:-/opt/cobalt-realty-api}"
DEPLOY_USER="cobalt-realty-deploy"
SUDOERS_FILE="/etc/sudoers.d/cobalt-realty-deploy"

if [[ ! -x "$APP_DIR/deploy/update-vds.sh" ]]; then
  echo "Missing $APP_DIR/deploy/update-vds.sh. Bootstrap the application first." >&2
  exit 1
fi
if ! command -v visudo >/dev/null 2>&1; then
  echo "visudo is required (install sudo package)." >&2
  exit 1
fi

read -r -p "Paste the SSH PUBLIC key for GitHub Actions (ssh-ed25519 or ssh-rsa): " public_key
if [[ -z "$public_key" ]]; then
  echo "No public key supplied." >&2
  exit 1
fi

tmp_key="$(mktemp)"
trap 'rm -f "$tmp_key"' EXIT
printf '%s\n' "$public_key" > "$tmp_key"
ssh-keygen -l -f "$tmp_key" >/dev/null || {
  echo "The supplied public key is invalid." >&2
  exit 1
}

if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/$DEPLOY_USER" --shell /bin/bash "$DEPLOY_USER"
fi
passwd -l "$DEPLOY_USER" >/dev/null 2>&1 || true
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" -m 0700 "/home/$DEPLOY_USER/.ssh"
install -o "$DEPLOY_USER" -g "$DEPLOY_USER" -m 0600 "$tmp_key" "/home/$DEPLOY_USER/.ssh/authorized_keys"

tmp_sudoers="$(mktemp)"
trap 'rm -f "$tmp_key" "$tmp_sudoers"' EXIT
printf '%s ALL=(root) NOPASSWD: /usr/bin/bash %s/deploy/update-vds.sh\n' "$DEPLOY_USER" "$APP_DIR" > "$tmp_sudoers"
chmod 0440 "$tmp_sudoers"
visudo -cf "$tmp_sudoers"
install -o root -g root -m 0440 "$tmp_sudoers" "$SUDOERS_FILE"
visudo -cf "$SUDOERS_FILE"

echo "Created restricted SSH deploy user: $DEPLOY_USER"
echo "Allowed root command: /usr/bin/bash $APP_DIR/deploy/update-vds.sh"
echo "No password login was enabled. The GitHub Actions private key remains in GitHub Secrets."
