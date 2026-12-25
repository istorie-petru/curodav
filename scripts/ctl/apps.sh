# curodav-ctl, apps part: the separate web apps (Sound, Pineart, Plack, Captures), each on a host name of its own beside the main one.
# 'apps add' records the host in deploy.env (APP_<KEY> and EXTRA_DOMAINS), routes it through the tunnel and gives the app that
# address in Curodav, so its link in the profile menu points there. Sourced by scripts/curodav-ctl, never run on its own.

WEB_APPS=(sound pineart plack captures)

apps_usage() {
  err "Usage: curodav-ctl apps [list] | apps add {$(IFS='|'; echo "${WEB_APPS[*]}")} HOST | apps remove APP"
  exit 2
}

is_web_app() {
  local a
  for a in "${WEB_APPS[@]}"; do [ "$a" = "$1" ] && return 0; done
  return 1
}

# EXTRA_DOMAINS with HOST added or taken out; the other hosts in it, also ones added by hand, stay.
extra_domains_with() {
  local change="$1" host="$2" h out=""
  for h in $(deploy_var EXTRA_DOMAINS); do
    [ "$h" = "$host" ] || out="${out} ${h}"
  done
  [ "$change" = add ] && out="${out} ${host}"
  echo $out
}

# Runs webapp/scripts/web_app_address.py with the app's environment, as the app user.
web_app_address() {
  runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" scripts/web_app_address.py "${@:3}"' \
    _ "$ENV_FILE" "$CURRENT_LINK" "$@"
}

apps_list() {
  local key host main code
  main="$(deploy_var DOMAIN_APP)"
  if [ -f "$DEPLOY_ENV_FILE" ] && [ ! -r "$DEPLOY_ENV_FILE" ]; then
    row apps "?" "run with sudo to see"
    return 0
  fi
  if [ -n "$main" ]; then row main on "https://${main}/"; else row main on "this network only, port ${TARGET_PORT}"; fi
  for key in "${WEB_APPS[@]}"; do
    host="$(deploy_var "APP_${key^^}")"
    if [ -z "$host" ]; then
      row "$key" "no host" "opens at /${key} on the main address; 'apps add ${key} ${key}.<your domain>' gives it its own"
      continue
    fi
    code="$(http_code "https://${host}${HEALTH_PATH}" 10)"
    if [ "$code" = 200 ]; then row "$key" on "https://${host}/"; else row "$key" problem "https://${host}/ gives HTTP ${code}"; fi
  done
}

apps_add() {
  local key="${1:-}" host="${2:-}" old
  [ $# -eq 2 ] && is_web_app "$key" || apps_usage
  host="${host,,}"
  looks_like_hostname "$host" || { err "'${host}' is not a host name such as ${key}.example.com."; exit 2; }
  require_root
  need_env_file
  [ -e "$ADOPT_MARKER" ] || adopt_host
  [ "$host" = "$(deploy_var DOMAIN_APP)" ] && { err "${host} is the main address; give the app a name of its own."; exit 2; }
  old="$(deploy_var "APP_${key^^}")"
  if [ -n "$old" ]; then deploy_set EXTRA_DOMAINS "$(extra_domains_with remove "$old")"; fi
  deploy_set EXTRA_DOMAINS "$(extra_domains_with add "$host")"
  deploy_set "APP_${key^^}" "$host"
  log "${key} gets ${host}${old:+ (was ${old})}."
  if [ -n "$(deploy_var DOMAIN_APP)" ] && [ -f "$NGINX_SITE" ]; then
    network_route
  else
    warn "Not reachable from outside yet: 'sudo curodav-ctl network setup' routes ${host} along with the main address."
  fi
  web_app_address "$key" "https://${host}" || { err "Could not give ${key} its address in Curodav; set it in Settings, Web apps."; exit 1; }
  restart_app
  log "${key} opens at https://${host}/ once DNS has caught up, and the profile menu links there."
}

apps_remove() {
  local key="${1:-}" host
  [ $# -eq 1 ] && is_web_app "$key" || apps_usage
  require_root
  need_env_file
  [ -e "$ADOPT_MARKER" ] || adopt_host
  host="$(deploy_var "APP_${key^^}")"
  [ -n "$host" ] || { log "${key} has no host of its own; nothing to do."; return 0; }
  deploy_set EXTRA_DOMAINS "$(extra_domains_with remove "$host")"
  deploy_set "APP_${key^^}" ""
  if [ -n "$(deploy_var DOMAIN_APP)" ] && [ -f "$NGINX_SITE" ]; then
    network_route
  fi
  web_app_address "$key" "" || warn "Could not clear ${key}'s address in Curodav; clear it in Settings, Web apps."
  restart_app
  log "${key} opens at /${key} on the main address again. The DNS record for ${host} stays in Cloudflare; delete it there."
}

# 'apps split captures': Captures became an app of its own (5.9); its pictures move out of Curodav's database and libraries/Photos
# into data/apps/captures (webapp/src/apps/captures/split.py). --dry-run checks and plans with Curodav running and changes nothing;
# the real split and --revert stop Curodav, run as the app user, and start it again.
# Captures' local AI: the Python packages (the "ai" extra, kept in later releases) and Immich's ONNX models from Hugging Face, each
# file checked against its published hash, in Captures' data folder. 'remove' deletes the models and drops the packages again.
apps_captures_ai() {
  local action="${1:-}"
  case "$action" in install|remove|status) ;; *) err "Usage: curodav-ctl apps captures ai install|remove|status [clip|faces]"; exit 2 ;; esac
  shift
  local run_models='set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.apps.captures.ai.models "${@:3}"'
  if [ "$action" = status ]; then
    runuser -u "$APP_USER" -- bash -c "$run_models" _ "$ENV_FILE" "$CURRENT_LINK" status
    return
  fi
  require_root
  need_env_file
  local cache
  cache="$(mktemp -d)"
  if [ "$action" = install ]; then
    touch "${SHARED_DIR}/captures-ai"
    log "Adding the AI packages (onnxruntime, numpy, tokenizers, onnx)..."
    (cd "${CURRENT_LINK}/webapp" && UV_CACHE_DIR="$cache" uv sync --frozen --no-dev --extra ai --link-mode=copy --python "${CURRENT_LINK}/.venv/bin/python") \
      || { rm -rf "$cache"; err "The packages could not be added; nothing else changed."; exit 1; }
    rm -rf "$cache"
    log "Downloading the models (about 1.1 GB) into Captures' data folder; buffalo_l (faces) is for non-commercial use only."
    runuser -u "$APP_USER" -- bash -c "$run_models" _ "$ENV_FILE" "$CURRENT_LINK" install "$@"
    log "Captures starts looking at pictures within 15 minutes (Captures, Settings, Smart search and faces)."
  else
    runuser -u "$APP_USER" -- bash -c "$run_models" _ "$ENV_FILE" "$CURRENT_LINK" remove "$@"
    if [ $# -eq 0 ]; then
      rm -f "${SHARED_DIR}/captures-ai"
      (cd "${CURRENT_LINK}/webapp" && UV_CACHE_DIR="$cache" uv sync --frozen --no-dev --link-mode=copy --python "${CURRENT_LINK}/.venv/bin/python") || warn "The AI packages stay until the next update."
    fi
    rm -rf "$cache"
    log "Removed. Smart search, people and look-alikes by look are hidden again; what was found stays in Captures' database."
  fi
}

apps_split() {
  case "${1:-}" in
    captures) ;;
    sound|plack|pineart)
      # Only the dry run exists for these until their split is built (SP-10): it reads, plans and changes nothing, so Curodav keeps running.
      local app="$1"; shift
      case " $* " in *" --dry-run "*) ;; *) err "Only the dry run exists for $app for now: curodav-ctl apps split $app --dry-run [--checksums]"; exit 2 ;; esac
      runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.apps.split_plan "${@:3}"' \
        _ "$ENV_FILE" "$CURRENT_LINK" "$app" "$@"
      return ;;
    *) err "Usage: curodav-ctl apps split captures [--dry-run | --revert [MOVELIST]] | apps split sound|plack|pineart --dry-run [--checksums]"; exit 2 ;;
  esac
  shift
  local dry=0 a status=0
  for a in "$@"; do [ "$a" = --dry-run ] && dry=1; done
  [ "$dry" = 1 ] || systemctl stop "${APP_NAME}.service" || true
  runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.apps.captures.split "${@:3}"' \
    _ "$ENV_FILE" "$CURRENT_LINK" "$@" || status=$?
  [ "$dry" = 1 ] || systemctl start "${APP_NAME}.service" || warn "systemd could not start ${APP_NAME}.service."
  return "$status"
}
