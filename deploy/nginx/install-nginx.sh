#!/usr/bin/env bash
# Installs nginx as the loopback-only router in front of curodav. Idempotent: re-running just re-copies the
# config and reloads. Run by 'curodav-ctl network setup', before the tunnel.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "==> install-nginx.sh must run as root (sudo)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SITE_FILE="/etc/nginx/sites-available/curodav"

if ! command -v nginx >/dev/null 2>&1; then
  echo "==> Installing nginx..."
  apt-get update -y
  apt-get install -y nginx
else
  echo "==> nginx already installed ($(nginx -v 2>&1))."
fi

echo "==> Installing curodav's path-router site..."
# a site changed by hand is kept beside it (not enabled), so nothing edited there is lost without a copy
if [ -f "$SITE_FILE" ] && ! cmp -s "${SCRIPT_DIR}/curodav.nginx.conf.template" "$SITE_FILE"; then
  backup="/etc/nginx/curodav-site.bak-$(date +%Y%m%d-%H%M%S)"
  cp -p "$SITE_FILE" "$backup"
  echo "==> The installed site differed from Curodav's; the old one is kept as ${backup}."
fi
cp "${SCRIPT_DIR}/curodav.nginx.conf.template" "$SITE_FILE"
ln -sf "$SITE_FILE" /etc/nginx/sites-enabled/curodav

# The rate-limit zone only served Radicale (retired in 5.4.1); an old copy goes.
rm -f /etc/nginx/conf.d/curodav-ratelimit.conf

if [ -e /etc/nginx/sites-enabled/default ]; then
  echo "==> Removing the stock default site..."
  rm -f /etc/nginx/sites-enabled/default
fi

echo "==> Validating nginx config..."
nginx -t

echo "==> Restarting nginx..."
systemctl enable nginx
systemctl restart nginx

sleep 1
if systemctl is-active --quiet nginx; then
  echo "==> nginx.service is running (loopback :8080 only)."
else
  echo "==> nginx.service failed to start -- check 'journalctl -u nginx -e'." >&2
  exit 1
fi

echo "==> Done. Everything -> :8000, loopback-only."
