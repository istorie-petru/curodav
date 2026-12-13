# curodav-ctl, atlas part: the map engine (Curodav's Atlas, which began as Cartobench), with install, status and remove.
# Sourced by scripts/curodav-ctl, never run on its own.
#
# The engine's code ships with Curodav (atlas/ in the release); this part gives it its own virtual environment in ${ATLAS_DIR}
# and a data folder in ${ATLAS_DATA_DEFAULT} (data packs, the data library, the place database), outside ${BASE_DIR} so that
# 'remove' keeps it. The app's Atlas worker runs the engine as ${APP_USER}; maps are folders in C: > Maps. QGIS is never used here.

ATLAS_DIR="${BASE_DIR}/atlas"
ATLAS_DATA_DEFAULT="/srv/${APP_NAME}-atlas"
ATLAS_PACKAGES=(libcairo2)

EXTRA_PARTS+=(atlas)

atlas_env() {
  local data="$1"
  echo PYTHONPATH="${CURRENT_LINK}/atlas" XDG_DATA_HOME="${data}/data" XDG_CONFIG_HOME="${data}/config" \
    XDG_CACHE_HOME="${data}/cache" CARTOBENCH_LOCK="${data}/sources.lock"
}

atlas_install() {
  local dry=0 data="$ATLAS_DATA_DEFAULT"
  for arg in "$@"; do
    case "$arg" in
      --dry-run) dry=1 ;;
      --data=*) data="${arg#--data=}" ;;
      *) err "Usage: curodav-ctl atlas install [--data=${ATLAS_DATA_DEFAULT}] [--dry-run]"; exit 2 ;;
    esac
  done
  case "$data" in
    /*) ;;
    *) err "Give the full path of the Atlas data folder."; exit 2 ;;
  esac
  case "$data/" in
    "${BASE_DIR}/"*) err "Keep the Atlas data outside ${BASE_DIR}, which 'remove' deletes."; exit 2 ;;
  esac
  if [ "$dry" -eq 1 ]; then
    log "Dry run, nothing is changed. 'atlas install' would:"
    log "  install ${ATLAS_PACKAGES[*]} (drawing PDFs and PNGs)"
    log "  make Atlas's own Python environment in ${ATLAS_DIR}/.venv from ${CURRENT_LINK}/atlas/requirements.txt"
    log "  make ${data} for the data packs and download them (about 270 MB: Natural Earth, Pleiades, Cliopatria ...)"
    log "  build the place database from the packs, once (Wikidata adds names and dates when it can be reached)"
    log "  set CC_ATLAS_PYTHON and CC_ATLAS_DATA in ${ENV_FILE} and restart the app; the Atlas page then makes and builds maps"
    return 0
  fi
  require_root
  need_env_file
  ensure_uv
  if command -v apt-get >/dev/null 2>&1; then
    log "Installing ${ATLAS_PACKAGES[*]}..."
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${ATLAS_PACKAGES[@]}" >/dev/null
  else
    warn "No apt-get: install the cairo library by hand if building a map says it is missing."
  fi
  install -d "$ATLAS_DIR"
  log "Making Atlas's Python environment in ${ATLAS_DIR}..."
  uv venv --allow-existing --python /usr/bin/python3 "${ATLAS_DIR}/.venv"
  uv pip install --python "${ATLAS_DIR}/.venv/bin/python" --upgrade -r "${CURRENT_LINK}/atlas/requirements.txt"
  chown -R -h root:root "$ATLAS_DIR"
  install -d -m 0750 -o "$APP_USER" -g "$APP_USER" "$data"
  log "Downloading the data packs into ${data} (this takes a while the first time)..."
  # shellcheck disable=SC2046
  if ! runuser -u "$APP_USER" -- env HOME="$data" $(atlas_env "$data") "${ATLAS_DIR}/.venv/bin/python" -m cartobench.cli fetch; then
    err "The data packs did not all download; run 'sudo curodav-ctl atlas install' again (it continues where it stopped)."
    exit 1
  fi
  if [ ! -e "${data}/data/cartobench/db/index.sqlite" ]; then
    log "Building the place database (a few minutes the first time)..."
    # shellcheck disable=SC2046
    runuser -u "$APP_USER" -- env HOME="$data" $(atlas_env "$data") "${ATLAS_DIR}/.venv/bin/python" -m cartobench.cli db build \
      || runuser -u "$APP_USER" -- env HOME="$data" $(atlas_env "$data") "${ATLAS_DIR}/.venv/bin/python" -m cartobench.cli db build --no-wikidata \
      || warn "The place database could not be built; maps still work. Run 'sudo curodav-ctl atlas install' again later."
  fi
  set_env_var CC_ATLAS_PYTHON "${ATLAS_DIR}/.venv/bin/python"
  set_env_var CC_ATLAS_DATA "$data"
  restart_app
  log "Atlas is ready. Open Atlas in Curodav to make a map; maps are kept in C: > Maps."
}

# After an update: the engine's requirements may have changed. Quiet when Atlas was never installed.
refresh_atlas() {
  [ -x "${ATLAS_DIR}/.venv/bin/python" ] || return 0
  log "Checking Atlas's Python environment..."
  uv pip install --quiet --python "${ATLAS_DIR}/.venv/bin/python" -r "${CURRENT_LINK}/atlas/requirements.txt" \
    || warn "Atlas's environment could not be brought up to date; maps may fail to build until 'curodav-ctl atlas install' succeeds."
}

atlas_status() {
  local data
  if [ ! -x "${ATLAS_DIR}/.venv/bin/python" ]; then
    row atlas "not set up" "maps in Curodav; 'atlas install' adds the map engine and its data (about 270 MB)"
    return 0
  fi
  if [ -e "$ENV_FILE" ] && [ ! -r "$ENV_FILE" ]; then row atlas "?" "run with sudo to see"; return 0; fi
  data="$(env_var CC_ATLAS_DATA)"
  if [ -z "$data" ] || [ ! -d "${data}/data/cartobench/packs" ]; then
    row atlas problem "the data packs are missing; 'sudo curodav-ctl atlas install' downloads them"
  else
    row atlas installed "engine in ${ATLAS_DIR}, data in ${data}; it updates with Curodav"
  fi
}

# The engine's environment goes; the data folder and the maps (C: > Maps) stay.
atlas_remove() {
  require_root
  local data
  data="$(env_var CC_ATLAS_DATA)"
  if [ ! -d "$ATLAS_DIR" ] && [ -z "$data" ]; then log "Atlas is not set up; nothing to do."; return 0; fi
  rm -rf "$ATLAS_DIR"
  unset_env_var CC_ATLAS_PYTHON
  unset_env_var CC_ATLAS_DATA
  restart_app
  log "Atlas is off. Your maps stay in C: > Maps${data:+ and the data packs in ${data} (delete that folder to free the space)}."
}
