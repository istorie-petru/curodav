# curodav-ctl, Radicale's retirement. Radicale (CalDAV/CardDAV for DAVx5) went in 5.4.1: Curodav Mini puts the calendar
# and contacts into Android itself. 'update' calls radicale_retire once on a server that still has Radicale.
# Sourced by scripts/curodav-ctl, never run on its own.

RADICALE_RETIRED_MARKER="${SHARED_DIR}/radicale_retired"

radicale_present() { has_unit radicale || [ -d "${RADICALE_BASE}/collections" ]; }

# Takes the /radicale locations out of nginx's site, keeping a copy; reloads only when nginx accepts the result.
radicale_drop_nginx_route() {
  { [ -f "$NGINX_SITE" ] && grep -q 'location[^{]*/radicale' "$NGINX_SITE"; } || return 0
  local backup tmp
  backup="$(dirname "$(dirname "$NGINX_SITE")")/curodav-site.bak-$(date +%Y%m%d-%H%M%S)"
  tmp="$(mktemp)"
  cp -p "$NGINX_SITE" "$backup"
  # drops each 'location ... /radicale... { ... }' block, counting braces so nested ones go with it
  awk '
    skip == 0 && /^[[:space:]]*location[^{]*\/radicale/ { skip = 1; depth = 0 }
    skip == 1 {
      line = $0; opens = gsub(/\{/, "{", line); closes = gsub(/\}/, "}", line)
      depth += opens - closes
      if (depth <= 0 && (opens > 0 || closes > 0)) skip = 0
      next
    }
    { print }
  ' "$backup" > "$tmp"
  cat "$tmp" > "$NGINX_SITE"
  rm -f "$tmp"
  # the rate-limit zone only served /radicale/; it goes when nothing enabled names it any more
  grep -rqs 'zone=curodav_radicale' /etc/nginx/sites-enabled/ || rm -f /etc/nginx/conf.d/"${APP_NAME}"-ratelimit.conf
  if nginx -t >/dev/null 2>&1; then
    systemctl reload nginx 2>/dev/null || true
    log "  nginx no longer routes /radicale/; the old site is kept as ${backup}."
  else
    cat "$backup" > "$NGINX_SITE"
    nginx -t >/dev/null 2>&1 && { systemctl reload nginx 2>/dev/null || true; }
    warn "  nginx did not accept the site without /radicale/; the old one is back. Remove its /radicale/ blocks by hand."
  fi
}

# Once per server: brings over what only Radicale holds, keeps all of it as a backup file, then takes the service away.
# /srv/radicale itself stays on disk. A failed step leaves Radicale running and is tried again on the next update.
radicale_retire() {
  [ -e "$RADICALE_RETIRED_MARKER" ] && return 0
  if ! radicale_present; then
    touch "$RADICALE_RETIRED_MARKER" 2>/dev/null || true
    return 0
  fi
  require_root
  log "Retiring Radicale (Curodav Mini now syncs the calendar and contacts with Android)..."
  local archive copy key
  mkdir -p "$BACKUP_DIR"
  archive="${BACKUP_DIR}/radicale-retired-$(date +%Y%m%d-%H%M%S).tar.gz"
  if ! tar -czf "$archive" -C "$(dirname "$RADICALE_BASE")" "$(basename "$RADICALE_BASE")" 2>/dev/null; then
    rm -f "$archive"
    warn "  Could not pack ${RADICALE_BASE}; Radicale stays as it is and this is tried again on the next update."
    return 0
  fi
  chown "$APP_USER:$APP_USER" "$archive" 2>/dev/null || true
  chmod 600 "$archive"
  log "  Everything Radicale held is packed in ${archive}."

  if [ -d "${RADICALE_BASE}/collections" ]; then
    copy="$(mktemp -d)"
    cp -a "${RADICALE_BASE}/collections/." "$copy/"
    chown -R "$APP_USER:$APP_USER" "$copy"
    chmod 700 "$copy"
    if ! runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.radicale_import "$3" --out "$4"' \
        _ "$ENV_FILE" "$CURRENT_LINK" "$copy" "$BACKUP_DIR"; then
      rm -rf "$copy"
      warn "  The import did not finish; Radicale stays as it is and this is tried again on the next update."
      return 0
    fi
    rm -rf "$copy"
  fi

  if has_unit radicale; then
    systemctl disable --now radicale.service 2>/dev/null || true
    rm -f /etc/systemd/system/radicale.service
    systemctl daemon-reload
    log "  radicale.service is stopped and removed."
  fi
  radicale_drop_nginx_route
  for key in CC_RADICALE_URL CC_RADICALE_USER CC_RADICALE_PASSWORD CC_RADICALE_PUBLIC_URL; do
    if [ -f "$ENV_FILE" ] && [ -n "$(env_var "$key")" ]; then unset_env_var "$key"; fi
  done
  if [ -f "$DEPLOY_ENV_FILE" ]; then sed -i '/^RADICALE_USER=/d' "$DEPLOY_ENV_FILE"; fi
  touch "$RADICALE_RETIRED_MARKER"
  log "Radicale is retired. ${RADICALE_BASE} is left in place; 'rm -r ${RADICALE_BASE}' deletes it once you no longer want it."
  log "On the phone: remove the DAVx5 account, then turn on Calendar and Contacts in Curodav Mini."
}
