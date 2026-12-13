#!/usr/bin/env bash
# One-command launch of the web app on http://127.0.0.1:8000 with your own data.
#
#   ./run.sh                   the app (contacts and calendar reach phones through Curodav Mini)
#   ./run.sh skipauth          no login for this run (loopback only); the saved account and password are untouched
#   ./run.sh preview [PORT]    a throwaway copy for checking work: its own seeded database in /tmp, all modules on,
#                              no login, first free port from 8100. It never reads or writes ~/.curodav, never uses
#                              port 8000, and never touches a running server or its login.
#   ./run.sh atlas-setup [DIR] once: Atlas's map engine for local runs (its own venv and data in ~/.local/share/curodav-atlas).
#                              DIR is a Cartobench data folder to reuse (default ~/.local/share/cartobench, if there);
#                              without one the data packs are downloaded (about 270 MB). Every run after finds it.
set -euo pipefail
cd "$(dirname "$0")"

ATLAS_HOME="${CURODAV_ATLAS_HOME:-$HOME/.local/share/curodav-atlas}"

# Atlas's engine for local runs: a venv of its own, and its data folder; packs and the data library of an earlier Cartobench
# are linked in, not copied.
atlas_setup() {
  local from="${1:-$HOME/.local/share/cartobench}" part
  echo "==> Atlas: map engine in $ATLAS_HOME"
  mkdir -p "$ATLAS_HOME/data/cartobench" "$ATLAS_HOME/config" "$ATLAS_HOME/cache"
  [[ -x "$ATLAS_HOME/venv/bin/python" ]] || uv venv --quiet "$ATLAS_HOME/venv"
  uv pip install --quiet --python "$ATLAS_HOME/venv/bin/python" -r ../atlas/requirements.txt
  if [[ -d "$from" ]]; then
    for part in packs data db; do
      if [[ -e "$from/$part" && ! -e "$ATLAS_HOME/data/cartobench/$part" ]]; then
        ln -s "$(cd "$from/$part" && pwd)" "$ATLAS_HOME/data/cartobench/$part"
        echo "    linked $from/$part"
      fi
    done
  fi
  echo "==> Fetching the data packs that are missing (Natural Earth, Pleiades ...)"
  PYTHONPATH=../atlas XDG_DATA_HOME="$ATLAS_HOME/data" XDG_CONFIG_HOME="$ATLAS_HOME/config" XDG_CACHE_HOME="$ATLAS_HOME/cache" \
    CARTOBENCH_LOCK="$ATLAS_HOME/sources.lock" "$ATLAS_HOME/venv/bin/python" -m cartobench.cli fetch
  atlas_db_build
  echo "==> Done. ./run.sh, skipauth and preview now start Atlas's engine (turn the Atlas module on in Settings > Modules)."
}

# The place database (Settings > PDF engine > Place database) is built from the packs once; Wikidata adds names and dates
# when it can be reached, else the packs alone make it.
atlas_db_build() {
  [[ -e "$ATLAS_HOME/data/cartobench/db/index.sqlite" ]] && return 0
  echo "==> Building the place database (a few minutes the first time)"
  local run=(env PYTHONPATH=../atlas XDG_DATA_HOME="$ATLAS_HOME/data" XDG_CONFIG_HOME="$ATLAS_HOME/config" XDG_CACHE_HOME="$ATLAS_HOME/cache"
    CARTOBENCH_LOCK="$ATLAS_HOME/sources.lock" "$ATLAS_HOME/venv/bin/python" -m cartobench.cli db build)
  "${run[@]}" || { echo "    Wikidata could not be asked; building from the packs alone"; "${run[@]}" --no-wikidata; }
}

# Every run finds the engine atlas-setup made, unless CC_ATLAS_PYTHON says otherwise.
if [[ -z "${CC_ATLAS_PYTHON:-}" && -x "$ATLAS_HOME/venv/bin/python" ]]; then
  export CC_ATLAS_PYTHON="$ATLAS_HOME/venv/bin/python" CC_ATLAS_DATA="${CC_ATLAS_DATA:-$ATLAS_HOME}"
fi

if [[ "${1:-}" == "atlas-setup" ]]; then
  atlas_setup "${2:-}"
  exit 0
fi

PREVIEW=0
PREVIEW_PORT=""
for arg in "$@"; do
  case "$arg" in
    skipauth|--skipauth|--skip-auth) export CC_SKIP_AUTH=1; echo "==> Login skipped for this run (loopback only)." ;;
    preview|--preview) PREVIEW=1 ;;
    [0-9]*) PREVIEW_PORT="$arg" ;;
    *) echo "Unknown option: $arg (supported: skipauth, preview [PORT], atlas-setup [DIR])" >&2; exit 2 ;;
  esac
done

port_taken() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# 5.4.1 dropped caldav, whose urllib3-future shared the urllib3 folder; uninstalling it can leave urllib3 half gone.
repair_urllib3() { uv run python -c "import urllib3" 2>/dev/null || uv sync --quiet --reinstall-package urllib3; }

if [[ "$PREVIEW" == 1 ]]; then
  PORT="${PREVIEW_PORT:-8100}"
  if [[ -z "$PREVIEW_PORT" ]]; then
    while port_taken "$PORT"; do PORT=$((PORT + 1)); done
  elif port_taken "$PORT"; then
    echo "!!> Port $PORT is already in use." >&2; exit 1
  fi
  [[ "$PORT" != 8000 ]] || { echo "!!> Port 8000 is the real app's; pick another." >&2; exit 1; }
  DATA="/tmp/curodav-preview-$PORT"
  mkdir -p "$DATA"
  unset CC_AUTH_USERNAME CC_AUTH_PASSWORD CC_AUTH_SECRET CC_ENV_FILE CC_FILES_DIR CC_MUSIC_DIR CC_BACKUP_DIR CC_PHOTO_CACHE_DIR \
        CURODAV_AUTH_USERNAME CURODAV_AUTH_PASSWORD CURODAV_AUTH_SECRET CURODAV_ENV_FILE CURODAV_FILES_DIR CURODAV_MUSIC_DIR \
        CURODAV_DB_PATH CURODAV_BACKUP_DIR CURODAV_PHOTO_CACHE_DIR
  export CC_DB_PATH="$DATA/curodav.sqlite" CC_SKIP_AUTH=1 CC_DEPLOY_MODE=local
  export CC_MODULES="${CC_MODULES:-notebook,library,finance,academic,teaching,captures,accounts,texign,atlas}"
  uv sync --quiet
  repair_urllib3
  uv run --quiet python scripts/build_static_bundle.py
  if [[ ! -f "$CC_DB_PATH" ]]; then
    echo "==> Seeding a new preview database in $DATA ..."
    PYTHONPATH=src uv run --quiet python scripts/seed_preview.py "$CC_DB_PATH"
  fi
  echo "==> Preview on http://127.0.0.1:$PORT (data in $DATA, delete the folder to start fresh)"
  exec uv run --quiet uvicorn src.main:app --host 127.0.0.1 --port "$PORT"
fi

# A leftover server on :8000 would keep answering (with its old login
# setting) while the new one fails to bind, so refuse to start instead.
if port_taken 8000; then
  echo "!!> Port 8000 is already in use (an earlier run still going?). Stop it and retry." >&2
  exit 1
fi

echo "==> Syncing dependencies (uv sync)..."
uv sync
repair_urllib3
uv run python scripts/build_static_bundle.py

echo "==> Starting web app on http://127.0.0.1:8000 ..."
uv run python -m src.main
