# curodav-ctl, atlas part: what Atlas left on a server. Sourced by scripts/curodav-ctl, never run on its own.
#
# Atlas moved to Cphy (github.com/istorie-petru/cphy) on 2026-12-20 (roadmap AT-22); Curodav keeps the maps it built as ordinary
# files in C: > Maps. A server that had Atlas still holds its Python environment in ${ATLAS_DIR}, two lines in the app's .env and
# its data folder (${ATLAS_DATA_DEFAULT} by default). 'atlas remove' takes them away now, asking before it deletes the data;
# an update from ${ATLAS_CLEANUP_FROM} on takes the environment and the .env lines by itself. The data is never deleted unasked.

ATLAS_DIR="${BASE_DIR}/atlas"
ATLAS_DATA_DEFAULT="/srv/${APP_NAME}-atlas"
ATLAS_CLEANUP_FROM="6.0.0"  # the first release whose update removes the leftover environment without being asked
ATLAS_MOVED="Atlas moved to Cphy (github.com/istorie-petru/cphy) on 2026-12-20; the maps it built stay in C: > Maps."

# The data folder Atlas used: the one the .env names, else the default when it is there.
atlas_data() {
  local data=""
  [ -r "$ENV_FILE" ] && data="$(env_var CC_ATLAS_DATA)"
  if [ -z "$data" ] && [ -d "$ATLAS_DATA_DEFAULT" ]; then data="$ATLAS_DATA_DEFAULT"; fi
  echo "$data"
}

atlas_leftovers() {
  [ -d "$ATLAS_DIR" ] || { [ -r "$ENV_FILE" ] && grep -qE "^CC_ATLAS_(PYTHON|DATA|PORT)=" "$ENV_FILE"; }
}

atlas_install() {
  err "$ATLAS_MOVED"
  err "Nothing to install. 'sudo curodav-ctl atlas remove' takes away what an earlier Atlas left on this server."
  exit 2
}

atlas_status() {
  local data
  data="$(atlas_data)"
  if atlas_leftovers; then
    row atlas leftover "moved to Cphy; its environment is still in ${ATLAS_DIR}: 'sudo curodav-ctl atlas remove'"
  elif [ -n "$data" ] && [ -d "$data" ]; then
    row atlas leftover "moved to Cphy; its data is still in ${data}: 'sudo curodav-ctl atlas remove' or delete it by hand"
  else
    row atlas gone "moved to Cphy; maps stay in C: > Maps"
  fi
}

# The environment and the .env lines; restarts the app only when the .env changed. Quiet when there is nothing.
atlas_drop_environment() {
  local changed=0
  if [ -d "$ATLAS_DIR" ]; then
    log "Removing Atlas's Python environment (${ATLAS_DIR})..."
    rm -rf "$ATLAS_DIR"
  fi
  if [ -f "$ENV_FILE" ] && grep -qE "^CC_ATLAS_(PYTHON|DATA|PORT)=" "$ENV_FILE"; then
    unset_env_var CC_ATLAS_PYTHON
    unset_env_var CC_ATLAS_DATA
    unset_env_var CC_ATLAS_PORT
    changed=1
  fi
  if [ "$changed" -eq 1 ]; then restart_app; fi
}

atlas_remove() {
  local yes=0 data reply=""
  for arg in "$@"; do
    case "$arg" in
      --yes) yes=1 ;;
      *) err "Usage: curodav-ctl atlas remove [--yes]"; exit 2 ;;
    esac
  done
  require_root
  data="$(atlas_data)"
  log "$ATLAS_MOVED"
  atlas_drop_environment
  if [ -z "$data" ] || [ ! -d "$data" ]; then
    log "Atlas's leftovers are gone."
    return 0
  fi
  case "$data/" in
    "${BASE_DIR}/"* | / | /srv/ | /home/) warn "Not deleting ${data}: it is not a folder of Atlas's own."; return 0 ;;
  esac
  if [ "$yes" -eq 0 ]; then
    if [ -t 0 ]; then
      read -r -p "Delete Atlas's data in ${data} ($(du -sh "$data" 2>/dev/null | cut -f1))? The maps in C: > Maps stay. [y/N] " reply
    fi
    case "$reply" in
      y | Y | yes | Yes) ;;
      *) log "Atlas's data stays in ${data}; delete that folder by hand to free the space, or run 'sudo curodav-ctl atlas remove --yes'."; return 0 ;;
    esac
  fi
  log "Deleting ${data}..."
  rm -rf -- "$data"
  log "Atlas's leftovers are gone. The maps it built stay in C: > Maps."
}

# After an update: from ATLAS_CLEANUP_FROM on the leftover environment goes by itself (never the data); before, one line says
# how to take it away now. Quiet on a server that never had Atlas.
atlas_cleanup_later() {
  local version data
  data="$(atlas_data)"
  if ! atlas_leftovers; then
    if [ -n "$data" ] && [ -d "$data" ]; then log "Atlas's old data is still in ${data}; delete it by hand or with 'sudo curodav-ctl atlas remove'."; fi
    return 0
  fi
  version="$(release_version "$CURRENT_LINK")"
  if [ "$version" != "?" ] && [ "$(printf '%s\n%s\n' "$ATLAS_CLEANUP_FROM" "$version" | sort -V | head -n1)" = "$ATLAS_CLEANUP_FROM" ]; then
    log "$ATLAS_MOVED"
    atlas_drop_environment
    if [ -n "$data" ] && [ -d "$data" ]; then log "Atlas's data stays in ${data}; delete it by hand, or 'sudo curodav-ctl atlas remove' asks and deletes it."; fi
  else
    log "Atlas moved to Cphy; its leftover environment goes with the ${ATLAS_CLEANUP_FROM} update, or now with 'sudo curodav-ctl atlas remove'."
  fi
  return 0
}
