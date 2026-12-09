# curodav-ctl, adopt part: a host set up by an older curodav-ctl, or partly by hand, is read once and written down in
# deploy.env, so the parts that rewrite configuration (network setup, apps add) keep what is there. It only reads the
# services and changes nothing but deploy.env. 'update' runs it by itself the first time; 'curodav-ctl adopt' runs it again.
# Sourced by scripts/curodav-ctl, never run on its own.

ADOPT_MARKER="${SHARED_DIR}/ctl_adopted"

# "hostname service" for each rule of a cloudflared config, one per line.
cloudflared_rules() {
  [ -r "$1" ] || return 0
  python3 -I - "$1" <<'PY'
import re, sys
host = None
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    line = line.split("#", 1)[0]
    found = re.match(r"\s*-\s*hostname:\s*['\"]?([^'\"\s]+)", line)
    if found:
        host = found.group(1)
        continue
    found = re.match(r"\s*-?\s*service:\s*['\"]?([^'\"\s]+)", line)
    if found:
        if host:
            print(host, found.group(1))
        host = None
PY
}

# The tunnel's name for the id in the config, asked of cloudflared; empty when it cannot tell.
tunnel_name_of() {
  command -v cloudflared >/dev/null 2>&1 || return 0
  cloudflared tunnel list -o json 2>/dev/null | python3 -I -c '
import json, sys
try:
    tunnels = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
for t in tunnels:
    if t.get("id") == sys.argv[1]:
        print(t.get("name", ""))
' "$1" 2>/dev/null || true
}

# A web app's address as Curodav keeps it (Settings, Web apps), as a bare host name; empty without one.
app_address_host() {
  [ -f "${CURRENT_LINK}/webapp/scripts/web_app_address.py" ] && [ -f "$ENV_FILE" ] || return 0
  web_app_address "$1" 2>/dev/null | sed -E 's#^[a-z]+://##; s#[:/].*$##' || true
}

cmd_adopt() {
  [ $# -eq 0 ] || { err "Usage: curodav-ctl adopt"; exit 2; }
  require_root
  adopt_host
}

# Reads the host and records it. Prints what it found, part by part.
adopt_host() {
  local domain proxy tunnel id extra host service key found=() foreign=() changed=0 first
  if [ -e "$DEPLOY_ENV_FILE" ] && ! trusted_file "$DEPLOY_ENV_FILE"; then
    warn "${DEPLOY_ENV_FILE} does not belong to root; adopt left it alone."
    return 0
  fi
  log "Reading how this server is set up..."
  domain="$(deploy_var DOMAIN_APP)"
  proxy="$(deploy_var PROXY_MODE)"
  tunnel="$(deploy_var TUNNEL_NAME)"
  extra="$(deploy_var EXTRA_DOMAINS)"

  # the network side: a tunnel config says Cloudflare, an nginx site alone says your own proxy
  if [ -f "$CLOUDFLARED_CONFIG" ]; then
    [ -n "$proxy" ] || { proxy=cloudflare; deploy_set PROXY_MODE cloudflare; changed=1; }
    id="$(sed -nE 's/^tunnel:[[:space:]]*([^[:space:]]+).*/\1/p' "$CLOUDFLARED_CONFIG" | head -n1)"
    # the tunnel that runs is the truth: a name in deploy.env that does not match it would make 'network setup' create another
    local running=""
    [ -n "$id" ] && running="$(tunnel_name_of "$id")"
    if [ -n "$running" ] && [ "$running" != "$tunnel" ]; then
      [ -n "$tunnel" ] && warn "  deploy.env named the tunnel '${tunnel}', but the one running is '${running}'; using '${running}'."
      tunnel="$running"; deploy_set TUNNEL_NAME "$tunnel"; changed=1
    fi
    while read -r host service; do
      [ -n "$host" ] || continue
      if [ "$service" != "http://127.0.0.1:${NGINX_PORT}" ] && [ "$service" != "http://localhost:${NGINX_PORT}" ]; then
        foreign+=("${host} -> ${service}")
        continue
      fi
      if [ -z "$domain" ]; then domain="$host"; deploy_set DOMAIN_APP "$host"; changed=1; continue; fi
      [ "$host" = "$domain" ] && continue
      case " $extra " in *" $host "*) ;; *) extra="$(echo $extra $host)"; changed=1 ;; esac
    done < <(cloudflared_rules "$CLOUDFLARED_CONFIG")
    deploy_set EXTRA_DOMAINS "$extra"
  elif [ -f "$NGINX_SITE" ] && [ -z "$proxy" ]; then
    proxy=manual; deploy_set PROXY_MODE manual; changed=1
  fi

  # the web apps: a host of their own from the app's own setting, else from a name that starts with the app's
  for key in "${WEB_APPS[@]}"; do
    host="$(deploy_var "APP_${key^^}")"
    if [ -z "$host" ]; then
      host="$(app_address_host "$key")"
      if [ -z "$host" ]; then
        for first in $extra; do [ "${first%%.*}" = "$key" ] && host="$first"; done
      fi
      # recorded as it is; only a name the tunnel already routes is routed, so an address on the home network stays off it
      if [ -n "$host" ] && [ "$host" != "$domain" ] && looks_like_hostname "$host"; then
        deploy_set "APP_${key^^}" "$host"; changed=1
      fi
    fi
    [ -n "$host" ] && found+=("${key} at ${host}")
  done

  chmod 0600 "$DEPLOY_ENV_FILE" 2>/dev/null || true
  date -Is > "$ADOPT_MARKER"

  if [ -n "$domain" ]; then log "  Main address: https://${domain}/ (${proxy:-cloudflare}${tunnel:+, tunnel ${tunnel}})"
  else log "  Main address: this network only (no domain set up)"; fi
  [ ${#found[@]} -gt 0 ] && log "  Web apps: $(IFS=,; echo "${found[*]}" | sed 's/,/, /g')"
  if [ ${#foreign[@]} -gt 0 ]; then
    warn "  The tunnel also routes elsewhere: $(IFS=,; echo "${foreign[*]}" | sed 's/,/, /g'). 'network setup' and 'apps add' keep these routes."
  fi
  if [ "$changed" -eq 1 ]; then log "  Written down in ${DEPLOY_ENV_FILE}; no service was touched."
  elif [ -f "$DEPLOY_ENV_FILE" ]; then log "  ${DEPLOY_ENV_FILE} already said all of this; nothing changed."
  else log "  Nothing to write down; no service was touched."; fi
}

# What changed for someone used to the flag forms; shown once, right after the update that brings this curodav-ctl.
adopt_news() {
  cat <<'EOF'

  curodav-ctl now works part by part: 'curodav-ctl PART ACTION'. 'curodav-ctl help' lists everything.
    curodav-ctl status                 every part at a glance (no sudo needed)
    install --dav                  ->  network setup (Radicale is gone: Curodav Mini syncs the phone)
    install --library/--ocr/--voice/--texign  ->  library install, ocr install, voice install, texign install
    password-reset, token          ->  login reset, login token
    remove                         ->  remove core, or remove all
    new: apps add sound sound.<domain>, restart all, logs core -f, install all
EOF
}

# Once per host, after an update: adopt, then the short news. A failure only warns, the update stands.
adopt_once() {
  [ -e "$ADOPT_MARKER" ] && return 0
  adopt_host || { warn "Could not read the whole setup; run 'sudo curodav-ctl adopt' to try again."; return 0; }
  adopt_news
  echo
  cmd_status || true
}
