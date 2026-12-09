#!/usr/bin/env bash
# Installs cloudflared, creates (or reuses) a named Tunnel, routes
# DOMAIN_APP's DNS at it, and runs it as a systemd service.
# EXTRA_DOMAINS (optional, space-separated) names more hosts for the same
# server, such as sound.<zone> and pineart.<zone> ('curodav-ctl apps add').
# Idempotent except the interactive login (skipped if already authorized).
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "==> install-cloudflared.sh must run as root (sudo)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(dirname "$SCRIPT_DIR")"
ENV_FILE="${DEPLOY_ENV_FILE:-${DEPLOY_DIR}/deploy.env}"
CF_DIR="/etc/cloudflared"
ROOT_CF_DIR="/root/.cloudflared"

if [ ! -f "$ENV_FILE" ]; then
  echo "==> ${ENV_FILE} not found -- copy deploy.env.example to deploy.env and fill it in first." >&2
  exit 1
fi
# shellcheck disable=SC1090
source "$ENV_FILE"

for var in DOMAIN_APP TUNNEL_NAME; do
  if [ -z "${!var:-}" ] || [[ "${!var}" == *example.com* ]]; then
    echo "==> ${var} is unset or still a placeholder in deploy.env -- edit it first." >&2
    exit 1
  fi
done

for host in ${EXTRA_DOMAINS:-}; do
  if ! [[ "$host" =~ ^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ ]]; then
    echo "==> EXTRA_DOMAINS holds '${host}', which is not a hostname -- fix it in ${ENV_FILE}." >&2
    exit 1
  fi
done

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "==> Installing cloudflared from Cloudflare's official apt repo..."
  if ! command -v gpg >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
    apt-get update -y
    apt-get install -y gpg curl ca-certificates
  fi
  mkdir -p --mode=0755 /usr/share/keyrings
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg \
    | gpg --yes --dearmor -o /usr/share/keyrings/cloudflare-main.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared $(. /etc/os-release && echo "${VERSION_CODENAME:-bookworm}") main" \
    > /etc/apt/sources.list.d/cloudflared.list
  apt-get update -y
  apt-get install -y cloudflared
else
  echo "==> cloudflared already installed ($(cloudflared --version))."
fi

if [ ! -f "${ROOT_CF_DIR}/cert.pem" ]; then
  echo "==> Not yet authorized against your Cloudflare account."
  echo "    Running 'cloudflared tunnel login' -- open the printed URL in a"
  echo "    browser, log in, and pick the zone that owns DOMAIN_APP. Waiting..."
  cloudflared tunnel login
  if [ ! -f "${ROOT_CF_DIR}/cert.pem" ]; then
    echo "==> Login didn't complete (no ${ROOT_CF_DIR}/cert.pem) -- re-run this script after authorizing." >&2
    exit 1
  fi
else
  echo "==> Already authorized (${ROOT_CF_DIR}/cert.pem exists)."
fi

tunnel_id() {
  # cloudflared's JSON returns deleted_at as the Go zero-value timestamp
  # ("0001-01-01T00:00:00Z"), not null/absent, for tunnels that are NOT
  # deleted -- a plain truthiness check on deleted_at treats every tunnel
  # as deleted and always returns empty, causing 'tunnel create' to be
  # (wrongly) retried against a name that already exists.
  cloudflared tunnel list -o json 2>/dev/null | python3 -c "
import json, sys
name = sys.argv[1]
try:
    tunnels = json.load(sys.stdin)
except json.JSONDecodeError:
    sys.exit(0)
for t in tunnels:
    deleted_at = t.get('deleted_at') or ''
    is_deleted = bool(deleted_at) and not deleted_at.startswith('0001-01-01')
    if t.get('name') == name and not is_deleted:
        print(t['id'])
        break
" "$TUNNEL_NAME"
}

TUNNEL_ID="$(tunnel_id)"
if [ -z "$TUNNEL_ID" ]; then
  echo "==> Creating tunnel '${TUNNEL_NAME}'..."
  cloudflared tunnel create "$TUNNEL_NAME"
  TUNNEL_ID="$(tunnel_id)"
  if [ -z "$TUNNEL_ID" ]; then
    echo "==> Tunnel creation didn't leave a matching entry in 'cloudflared tunnel list' -- aborting." >&2
    exit 1
  fi
else
  echo "==> Reusing existing tunnel '${TUNNEL_NAME}' (${TUNNEL_ID})."
fi

CRED_FILE="${ROOT_CF_DIR}/${TUNNEL_ID}.json"
if [ ! -f "$CRED_FILE" ]; then
  echo "==> Expected credentials file ${CRED_FILE} not found -- was this tunnel created on a different machine? Delete it from the Cloudflare dashboard and re-run to create a fresh one on THIS host." >&2
  exit 1
fi

echo "==> Routing DNS for ${DOMAIN_APP} at this tunnel..."
cloudflared tunnel route dns "$TUNNEL_NAME" "$DOMAIN_APP" || echo "    (already routed, or needs manual attention -- see output above)"
for host in ${EXTRA_DOMAINS:-}; do
  echo "==> Routing DNS for ${host} at this tunnel..."
  cloudflared tunnel route dns "$TUNNEL_NAME" "$host" || echo "    (already routed, or needs manual attention -- see output above)"
done

echo "==> Creating 'cloudflared' system user..."
if ! id cloudflared >/dev/null 2>&1; then
  useradd --system --home-dir "$CF_DIR" --shell /usr/sbin/nologin cloudflared
fi

echo "==> Installing config + credentials to ${CF_DIR}..."
mkdir -p "$CF_DIR"
cp "$CRED_FILE" "${CF_DIR}/${TUNNEL_ID}.json"
extra="$(mktemp)"
for host in ${EXTRA_DOMAINS:-}; do
  printf '  - hostname: %s\n    service: http://127.0.0.1:8080\n' "$host" >> "$extra"
done
# A config edited by hand is backed up first, and its routes to other services (not nginx) are carried over, so a
# re-run never drops them. Options written under such a route are not carried over; the backup still has them.
if [ -f "${CF_DIR}/config.yml" ]; then
  backup="${CF_DIR}/config.yml.bak-$(date +%Y%m%d-%H%M%S)"
  cp -p "${CF_DIR}/config.yml" "$backup"
  echo "==> The old config is kept as ${backup}."
  python3 -I - "${CF_DIR}/config.yml" "$DOMAIN_APP" ${EXTRA_DOMAINS:-} <<'PY' >> "$extra"
import re, sys
ours = set(sys.argv[2:])
host = None
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    line = line.split("#", 1)[0]
    found = re.match(r"\s*-\s*hostname:\s*['\"]?([^'\"\s]+)", line)
    if found:
        host = found.group(1)
        continue
    found = re.match(r"\s*-?\s*service:\s*['\"]?([^'\"\s]+)", line)
    if found and host:
        service = found.group(1)
        if host not in ours and service not in ("http://127.0.0.1:8080", "http://localhost:8080"):
            print(f"  - hostname: {host}\n    service: {service}")
            print(f"==> Keeping the route {host} -> {service}.", file=sys.stderr)
    host = None if found else host
PY
  ls -1t "${CF_DIR}"/config.yml.bak-* 2>/dev/null | tail -n +6 | xargs -r rm -f
fi
sed -e "s/{{TUNNEL_ID}}/${TUNNEL_ID}/g" \
    -e "s/{{DOMAIN_APP}}/${DOMAIN_APP}/g" \
    -e "/{{EXTRA_INGRESS}}/{" -e "r ${extra}" -e "d" -e "}" \
    "${SCRIPT_DIR}/config.yml.template" > "${CF_DIR}/config.yml"
rm -f "$extra"

cloudflared tunnel --config "${CF_DIR}/config.yml" ingress validate

chown -R cloudflared:cloudflared "$CF_DIR"
chmod 700 "$CF_DIR"
chmod 600 "${CF_DIR}/config.yml" "${CF_DIR}/${TUNNEL_ID}.json"

echo "==> Installing systemd unit..."
cp "${SCRIPT_DIR}/cloudflared.service" /etc/systemd/system/cloudflared.service
systemctl daemon-reload
systemctl enable cloudflared
systemctl restart cloudflared

sleep 2
if systemctl is-active --quiet cloudflared; then
  echo "==> cloudflared.service is running."
else
  echo "==> cloudflared.service failed to start -- check 'journalctl -u cloudflared -e'." >&2
  exit 1
fi

echo "==> Done. Once DNS has propagated:"
echo "      https://${DOMAIN_APP}/          -> localhost:8080 (nginx) -> localhost:8000 (curodav)"
for host in ${EXTRA_DOMAINS:-}; do
  echo "      https://${host}/ -> localhost:8080 (nginx) -> localhost:8000 (curodav)"
done
