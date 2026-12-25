# curodav-ctl, core part: the app itself -- install, update, revert, remove, restart, logs and the login.
# Sourced by scripts/curodav-ctl, never run on its own.

# A consistent copy of the database (SQLite's own backup, so pages still in the WAL are included).
# Runs as the app user, so root never writes into a folder the app controls. Fails unless the copy passes SQLite's own check.
snapshot_db() {
  local target="$1"
  [ -f "$DB_FILE" ] || return 0
  runuser -u "$APP_USER" -- python3 -I - "$DB_FILE" "$target" <<'PY' || { err "The data snapshot failed."; return 1; }
import os, sqlite3, sys
os.umask(0o077)
os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True)
source = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
target = sqlite3.connect(sys.argv[2])
source.backup(target)
ok = target.execute("PRAGMA quick_check").fetchone()[0] == "ok"
target.close()
source.close()
sys.exit(0 if ok else 1)
PY
  log "Data snapshot: ${target}"
}

# Puts a snapshot back as the database. The service must be stopped.
restore_db() {
  local snapshot="$1"
  [ -f "$snapshot" ] || { err "Snapshot ${snapshot} is missing -- the data was not restored."; return 1; }
  runuser -u "$APP_USER" -- bash -c 'rm -f "$2-wal" "$2-shm" && install -m 0640 "$1" "$2"' _ "$snapshot" "$DB_FILE" || return 1
  log "Restored the data from $(basename "$snapshot")."
}

# The API tokens and connected apps of the data that was replaced go into the restored database: one revoked since the snapshot
# stays revoked, a phone paired since keeps working. The service must be stopped. Only columns both databases have are copied.
keep_tokens() {
  local from="$1"
  runuser -u "$APP_USER" -- python3 -I - "$from" "$DB_FILE" <<'PY' || { err "The API tokens are those of the snapshot, not today's: look at them in Settings, API access."; return 1; }
import sqlite3, sys
now, back = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True), sqlite3.connect(sys.argv[2])
def columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
for table in ("api_tokens", "oauth_clients", "oauth_codes", "oauth_spent_refresh"):
    both = [c for c in columns(now, table) if c in columns(back, table)]
    if not both:
        continue  # a release from before API tokens has nothing to keep them in
    names, marks = ", ".join(both), ", ".join("?" * len(both))
    back.execute(f"DELETE FROM {table}")
    back.executemany(f"INSERT INTO {table} ({names}) VALUES ({marks})", now.execute(f"SELECT {names} FROM {table}").fetchall())
back.commit()
back.close()
now.close()
PY
  log "API tokens and paired phones are kept as they were just now."
}

prune_snapshots() {
  # shellcheck disable=SC2012
  { ls -1t "${BACKUP_DIR}"/pre-update-*.sqlite 2>/dev/null || true; } | tail -n +$((KEEP_SNAPSHOTS + 1)) | while read -r old; do rm -f "$old"; done
}

# True when the curodav-ctl, its parts and curodav-update in a scripts/ folder all parse.
ctl_parses() {
  local f
  [ -f "$1/curodav-ctl" ] && [ -d "$1/ctl" ] || return 1
  for f in "$1/curodav-ctl" "$1"/ctl/*.sh "$1/curodav-update"; do
    [ -f "$f" ] || continue
    bash -n "$f" || return 1
  done
}

# True when the scripts/ folder holds a curodav-ctl other than the installed one.
ctl_differs() {
  ! cmp -s "$1/curodav-ctl" "$INSTALLED_CTL" || ! diff -rq "$1/ctl" "$INSTALLED_PARTS" >/dev/null 2>&1
}

# Installs curodav-ctl, its parts (to ${INSTALLED_PARTS}) and curodav-update from a scripts/ folder: a clone, a release or the
# folder this script runs from. The parts are swapped as a whole, so a run never mixes old and new ones.
install_ctl_from() {
  local src="$1" tmp
  if [ "$(readlink -f "$src/ctl")" != "$(readlink -f "$INSTALLED_PARTS" 2>/dev/null)" ]; then
    install -d -m 0755 "$(dirname "$INSTALLED_PARTS")"
    tmp="$(mktemp -d "${INSTALLED_PARTS}.new.XXXXXX")"
    install -m 0644 "$src"/ctl/*.sh "$tmp"/
    chmod 0755 "$tmp"
    rm -rf "${INSTALLED_PARTS}.old"
    if [ -d "$INSTALLED_PARTS" ]; then mv "$INSTALLED_PARTS" "${INSTALLED_PARTS}.old"; fi
    mv "$tmp" "$INSTALLED_PARTS"
    rm -rf "${INSTALLED_PARTS}.old"
  fi
  if ! [ "$src/curodav-ctl" -ef "$INSTALLED_CTL" ]; then
    install -m 0755 "$src/curodav-ctl" "$INSTALLED_CTL"
  fi
  if [ -f "$src/curodav-update" ] && ! [ "$src/curodav-update" -ef "$INSTALLED_UPDATE" ]; then
    install -m 0755 "$src/curodav-update" "$INSTALLED_UPDATE"
  fi
}

# Run from a clone or a release, the commands are installed from there; run as the installed command, nothing to do.
self_install() {
  [ "$(readlink -f "$CTL_PARTS")" = "$(readlink -f "$INSTALLED_PARTS" 2>/dev/null)" ] && return 0
  log "Installing curodav-ctl to ${INSTALLED_CTL} (its parts to ${INSTALLED_PARTS})..."
  install_ctl_from "$(dirname "$CTL_PARTS")"
}

write_env_template() {
  if [ -f "$ENV_FILE" ]; then
    warn ".env already exists at ${ENV_FILE}, leaving it untouched."
    return
  fi
  log "Generating ${ENV_FILE} with a random auth-session secret..."
  local secret
  secret="$(openssl rand -hex 32)"
  install -m 0660 -o "$APP_USER" -g "$APP_USER" /dev/null "$ENV_FILE"
  cat > "$ENV_FILE" <<EOF
# curodav configuration -- generated by curodav-ctl install on $(date -Is)

CC_DB_PATH=${DATA_DIR}/cache.sqlite
CC_BACKUP_DIR=${DATA_DIR}/backups

# Forces the first-run /setup flow until an account exists. Do not unset
# on a deploy reachable off localhost.
CC_DEPLOY_MODE=production

CC_AUTH_SECRET=${secret}

# Uncomment to pre-provision the single-user login instead of using /setup:
# CC_AUTH_USERNAME=you
# CC_AUTH_PASSWORD=change-me
EOF
}

write_unit() {
  local repo_url
  repo_url="$(load_repo_url)"
  log "Writing systemd unit to ${UNIT_FILE}..."
  cat > "$UNIT_FILE" <<EOF
# curodav -- managed by curodav-ctl. Re-generated on every 'install';
# use a drop-in at ${UNIT_FILE}.d/ for local overrides.
[Unit]
Description=Curodav -- personal organiser PWA
Documentation=${repo_url}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${APP_USER}
Group=${APP_USER}
WorkingDirectory=${CURRENT_LINK}
EnvironmentFile=${ENV_FILE}
Environment=CC_ENV_FILE=${ENV_FILE}
ExecStart=${CURRENT_LINK}/.venv/bin/python -m uvicorn src.main:app --host 0.0.0.0 --port ${TARGET_PORT} --proxy-headers --app-dir ${CURRENT_LINK}/webapp
Restart=always
RestartSec=3

NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=${SHARED_DIR}

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
}

health_check() {
  local url="http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH}"
  # 90s budget (45 attempts x 2s): main.py's lifespan runs a synchronous
  # full_refresh() before uvicorn binds the port at all (one CalDAV/
  # CardDAV round trip per published-list member, sequential -- see
  # sync.py/published_lists.py) -- until that finishes, every attempt
  # here gets connection-refused, not a slow response. The old 10s
  # budget (10 x 1s) was tuned for an empty/small dataset and started
  # false-positive rolling back healthy deploys once published lists grew
  # (confirmed 2026-09-13: rolled back a release health-checking was still
  # mid-startup-sync). This is a timing workaround, not a fix -- the real
  # fix is moving full_refresh off uvicorn's startup critical path (see
  # STATE.md).
  local attempts=45
  for _ in $(seq 1 "$attempts"); do
    if curl -fsS -o /dev/null "$url"; then
      return 0
    fi
    sleep 2
  done
  return 1
}
prune_releases() {
  log "Pruning old releases (keeping last ${KEEP_RELEASES})..."
  # shellcheck disable=SC2012
  ls -1dt "${RELEASES_DIR}"/release_* 2>/dev/null | tail -n +$((KEEP_RELEASES + 1)) | \
    while read -r old; do
      # Never delete whatever current/previous still point at.
      if [ "$(readlink -f "$CURRENT_LINK" 2>/dev/null)" = "$(readlink -f "$old")" ]; then continue; fi
      if [ "$(readlink -f "$PREVIOUS_LINK" 2>/dev/null)" = "$(readlink -f "$old")" ]; then continue; fi
      rm -rf "$old"
    done
}

# The first install, from a clone: the app, its service and its login. Extras come with --with=PART,PART or later on their own.
cmd_install() {
  local with="" arg part
  GUIDED=0
  for arg in "$@"; do
    case "$arg" in
      --guided) GUIDED=1 ;;
      --with=*) with="${arg#--with=}" ;;
      *) err "Usage: curodav-ctl install [--guided] [--with=library,ocr,voice,texign,network]"; exit 2 ;;
    esac
  done
  for part in ${with//,/ }; do
    is_extra "$part" || [ "$part" = network ] || { err "'${part}' cannot come with the install; give some of: $(echo "${EXTRA_PARTS[@]}") network"; exit 2; }
  done
  require_root
  self_install

  # --guided: the three questions come first and the long install runs without asking more.
  local g_user="" g_pass="" g_public="N" g_extras="N" g_pdf="N"
  if [ "${GUIDED:-0}" -eq 1 ]; then
    guided_questions
    g_user="$GUIDED_USER"; g_pass="$GUIDED_PASS"; g_public="$GUIDED_PUBLIC"; g_extras="$GUIDED_EXTRAS"; g_pdf="$GUIDED_PDF"
  fi

  ensure_base_tools
  ensure_user
  ensure_dirs

  if [ ! -f "$REPO_URL_FILE" ]; then
    local repo_url
    repo_url="$(resolve_repo_url_for_install)"
    log "Using repo URL: ${repo_url}"
    printf '%s\n' "$repo_url" > "$REPO_URL_FILE"
    chmod 0644 "$REPO_URL_FILE"
  else
    warn "Repo URL already recorded at ${REPO_URL_FILE}, reusing it."
  fi

  ensure_uv
  write_env_template
  write_unit
  cmd_update --from-install
  systemctl enable --now "${APP_NAME}.service"
  log "Installed and started ${APP_NAME}.service."
  log "Edit ${ENV_FILE} then 'systemctl restart ${APP_NAME}' if you need to change config."

  local admin_user
  if [ "${GUIDED:-0}" -eq 1 ]; then
    admin_user="$g_user"
  else
    admin_user="$(prompt_default "Set an admin username now? Leave blank to use the web /setup flow instead" "")"
  fi
  if [ -n "$admin_user" ]; then
    local admin_pass admin_pass_confirm
    if [ "${GUIDED:-0}" -eq 1 ]; then
      admin_pass="$g_pass"; admin_pass_confirm="$g_pass"
    else
    while true; do
      read -r -s -p "    Password for '${admin_user}': " admin_pass; echo
      read -r -s -p "    Confirm: " admin_pass_confirm; echo
      if [ -z "$admin_pass" ]; then
        warn "Password can't be empty -- try again."
      elif [ "$admin_pass" != "$admin_pass_confirm" ]; then
        warn "Didn't match -- try again."
      else
        break
      fi
    done
    fi
    set_env_var CC_AUTH_USERNAME "$admin_user"
    set_env_var CC_AUTH_PASSWORD "$admin_pass"
    unset admin_pass admin_pass_confirm
    systemctl restart "${APP_NAME}.service"
    log "Admin login set for '${admin_user}'."
  else
    log "Skipped -- visit /setup on first load to create the account instead."
  fi

  if [ "${GUIDED:-0}" -eq 1 ]; then
    [[ "$g_public" =~ ^[Yy]([Ee][Ss])?$ ]] && with="${with},network"
    [[ "$g_extras" =~ ^[Yy]([Ee][Ss])?$ ]] && with="${with},library,ocr,voice"
    [[ "$g_pdf" =~ ^[Yy]([Ee][Ss])?$ ]] && with="${with},texign"
  fi
  for part in ${with//,/ }; do
    part_install "$part"
  done
  if [ -z "$with" ]; then
    log "Add more any time: 'sudo curodav-ctl network setup' to reach it from outside, 'curodav-ctl list' for the extras."
  fi
  if [ "${GUIDED:-0}" -eq 1 ]; then
    local ip
    ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
    log "Done. Open http://${ip:-this-machine}:${TARGET_PORT}/ and sign in; a short guide opens on your first visit."
  fi
}

# The three questions of 'install --guided'; the answers land in the GUIDED_* variables.
guided_questions() {
  echo
  echo "  Three questions, then Curodav installs itself."
  echo
  echo "  1. Who are you? This is the name and password you sign in with."
  GUIDED_USER="$(prompt_default "Username" "")"
  while [ -z "$GUIDED_USER" ]; do warn "A username is needed."; GUIDED_USER="$(prompt_default "Username" "")"; done
  local confirm
  while true; do
    read -r -s -p "    Password: " GUIDED_PASS; echo
    read -r -s -p "    Confirm: " confirm; echo
    if [ -z "$GUIDED_PASS" ]; then warn "Password can't be empty -- try again."
    elif [ "$GUIDED_PASS" != "$confirm" ]; then warn "Didn't match -- try again."
    else break; fi
  done
  echo "  2. Should it be reachable away from home, over the internet? (needs a domain; can be added later)"
  GUIDED_PUBLIC="$(prompt_default "Reach it from outside [y/N]" "N")"
  echo "  3. What else should it bring? Both are big downloads and can be added later."
  GUIDED_EXTRAS="$(prompt_default "Book tools and read-aloud voice (Calibre, OCR, Piper) [y/N]" "N")"
  GUIDED_PDF="$(prompt_default "PDF export for notes (TeX Live, several GB) [y/N]" "N")"
}

release_hash() {
  local current
  [ -L "$CURRENT_LINK" ] || return 0
  current="$(readlink -f "$CURRENT_LINK")"
  echo "${current##*_}"
}

release_version() {
  cat "$1/VERSION" 2>/dev/null || echo "?"
}

# Free space for the new release and two copies of the database.
check_free_space() {
  local free db=0
  free="$(df -Pk "$BASE_DIR" | awk 'NR==2 {print $4}')"
  [ -f "$DB_FILE" ] && db="$(du -k "$DB_FILE" | cut -f1)"
  if [ "$free" -lt $((MIN_FREE_KB + 2 * db)) ]; then
    err "Only $((free / 1024)) MB free under ${BASE_DIR}; an update needs $(( (MIN_FREE_KB + 2 * db) / 1024 )) MB. Nothing changed."
    exit 1
  fi
}

# The Python the app is built with: the system's when it is one the locked packages support, else a 3.13 that uv fetches.
# Left to itself uv takes the newest Python there is, which the locked packages may have no build for yet.
app_python() {
  if /usr/bin/python3 -c 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))' 2>/dev/null; then
    echo /usr/bin/python3
  else
    echo 3.13
  fi
}

# Copies the clone into releases/, builds it as the app user and leaves it root-owned. Every step is checked here: callers
# use '||', where 'set -e' does not apply. Packages are copied, not hardlinked, out of uv's cache, which the app user owns.
build_release() {
  local source="$1" release_dir="$2"
  local python extras=""
  python="$(app_python)"
  # Captures' AI packages (onnxruntime, numpy, tokenizers) stay in every release once 'apps captures ai install' asked for them.
  [ -e "${SHARED_DIR}/captures-ai" ] && extras="--extra ai"
  rsync -a --exclude .git "$source/" "$release_dir/" || return 1
  chmod 0755 "$release_dir" || return 1
  chown -R "$APP_USER":"$APP_USER" "$release_dir" || return 1
  su -s /bin/bash "$APP_USER" -c "
    set -euo pipefail
    export HOME='${SHARED_DIR}'
    cd '${release_dir}/webapp'
    uv sync --frozen --no-dev ${extras} --compile-bytecode --link-mode=copy --python '${python}'
  " || { err "Building the release failed -- aborting, nothing swapped."; return 1; }
  chown -R -h root:root "$release_dir" || return 1
  if [ ! -x "${release_dir}/.venv/bin/python" ]; then
    err "Build did not produce ${release_dir}/.venv/bin/python -- aborting, nothing swapped."
    return 1
  fi
}

check_migrations() {
  local release_dir="$1"
  [ -f "$DB_FILE" ] || return 0
  log "Trying the pending migrations on a copy of the database..."
  if ! su -s /bin/bash "$APP_USER" -c "cd '${release_dir}/webapp' && '${release_dir}/.venv/bin/python' -m src.migrations check '${DB_FILE}'"; then
    err "The migration check failed -- aborting, nothing swapped and the data is untouched."
    return 1
  fi
}

record_snapshot() {
  rm -f "$SNAPSHOT_FILE"
  echo "$1|$2" > "$SNAPSHOT_FILE"
}

# Whatever an update or a dry run left behind, also after an error or a lost connection.
UPDATE_TMP=""
UPDATE_RELEASE=""
SERVICE_STOPPED=0
cleanup_update() {
  if [ "$SERVICE_STOPPED" -eq 1 ]; then
    warn "Starting ${APP_NAME}.service again..."
    systemctl start "${APP_NAME}.service" || err "Could not start ${APP_NAME}.service -- see 'journalctl -u ${APP_NAME} -e'."
    SERVICE_STOPPED=0
  fi
  if [ -n "$UPDATE_RELEASE" ] && [ "$(readlink -f "$CURRENT_LINK" 2>/dev/null)" != "$UPDATE_RELEASE" ]; then
    rm -rf "$UPDATE_RELEASE"
  fi
  UPDATE_RELEASE=""
  if [ -n "$UPDATE_TMP" ]; then rm -rf "$UPDATE_TMP"; fi
  UPDATE_TMP=""
}

cmd_update() {
  local force=0 dry=0 from_install=0 arg
  local args=("$@")
  for arg in "$@"; do
    case "$arg" in
      --force) force=1 ;;
      --dry-run) dry=1 ;;
      --from-install) from_install=1 ;;
      *) err "Usage: curodav-ctl update [--force | --dry-run]"; exit 2 ;;
    esac
  done
  require_root
  refuse_during_preview
  take_lock
  trap cleanup_update EXIT

  if [ "$dry" -eq 0 ]; then
    ensure_base_tools
    secure_layout
    ensure_uv
  else
    local needed
    needed="$(missing_base_tools; command -v uv >/dev/null 2>&1 || echo uv)"
    if [ -n "$needed" ]; then
      err "A dry run installs nothing, and these are needed to try the update: $(echo $needed)"
      exit 1
    fi
  fi

  local repo_url
  repo_url="$(load_repo_url)"

  UPDATE_TMP="$(mktemp -d)"
  log "Cloning ${repo_url} (${GIT_BRANCH})..."
  git clone -q --depth 1 --branch "$GIT_BRANCH" "$repo_url" "$UPDATE_TMP"

  # /usr/local/bin gets this release's curodav-ctl and its parts, and an update hands over to it at once, so one run is enough.
  local fresh="${UPDATE_TMP}/scripts"
  if [ "$dry" -eq 0 ] && [ -f "$fresh/curodav-ctl" ]; then
    if ctl_parses "$fresh"; then
      # compared before installing: the running script may be the very file replaced
      local differs=0
      ctl_differs "$fresh" && differs=1
      install_ctl_from "$fresh"
      if [ "$from_install" -eq 0 ] && [ -z "${CURODAV_CTL_REEXEC:-}" ] && [ "$differs" -eq 1 ]; then
        log "Continuing with this release's curodav-ctl..."
        cleanup_update
        trap - EXIT
        exec 9>&-
        CURODAV_CTL_REEXEC=1 exec "$INSTALLED_CTL" update "${args[@]}"
      fi
    else
      warn "The new release's curodav-ctl does not parse or lacks its parts; keeping the installed one."
    fi
  fi

  local hash release_name release_dir
  hash="$(git -C "$UPDATE_TMP" rev-parse --short HEAD)"

  if [ "$dry" -eq 1 ]; then
    local needed
    needed="$(missing_book_tools)"
    echo "Dry run: nothing is installed or deployed."
    echo "Running: $(release_version "$CURRENT_LINK") ($(release_hash)). Latest: $(release_version "$UPDATE_TMP") (${hash})."
    needed="$(echo $needed)"
    echo "Packages that would be installed: ${needed:-none}"
    if [ "$hash" = "$(release_hash)" ]; then
      echo "The latest release is already deployed."
      return 0
    fi
    check_free_space
    UPDATE_RELEASE="${RELEASES_DIR}/dryrun_$$"
    log "Building it aside to try the migrations..."
    build_release "$UPDATE_TMP" "$UPDATE_RELEASE" || exit 1
    check_migrations "$UPDATE_RELEASE" || exit 1
    echo "An update would deploy $(release_version "$UPDATE_TMP") after a data snapshot, and roll back if the health check fails."
    [ -e "$ADOPT_MARKER" ] || echo "Afterwards curodav-ctl reads how this server is set up into deploy.env once ('curodav-ctl adopt'); no service is touched."
    return 0
  fi

  ensure_book_tools
  ensure_upload_limit

  if [ "$force" -eq 0 ] && [ "$from_install" -eq 0 ] && [ "$hash" = "$(release_hash)" ] \
      && curl -fsS -o /dev/null --max-time 10 "http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH}"; then
    log "Already on the latest release ($(release_version "$CURRENT_LINK"), ${hash}) and healthy; nothing redeployed (--force to do it anyway)."
    refresh_texign
    atlas_cleanup_later
    adopt_once
    radicale_retire
    install_watchdog
    return 0
  fi

  check_free_space
  release_name="release_$(date +%Y%m%d_%H%M%S)_${hash}"
  release_dir="${RELEASES_DIR}/${release_name}"

  log "Building release ${release_name}..."
  UPDATE_RELEASE="$release_dir"
  build_release "$UPDATE_TMP" "$release_dir" || exit 1
  check_migrations "$release_dir" || exit 1

  local old_current="" old_previous="" old_record="" same_code=0
  if [ -L "$CURRENT_LINK" ]; then
    old_current="$(readlink -f "$CURRENT_LINK")"
    [ "${old_current##*_}" = "$hash" ] && same_code=1
  fi
  if [ -L "$PREVIOUS_LINK" ]; then old_previous="$(readlink -f "$PREVIOUS_LINK")"; fi
  if trusted_file "$SNAPSHOT_FILE"; then old_record="$(cat "$SNAPSHOT_FILE")"; fi

  # Stopped while the snapshot is taken and the code swapped, so the snapshot is exactly the data the old release leaves behind.
  local snapshot=""
  if [ -f "$DB_FILE" ]; then
    snapshot="${BACKUP_DIR}/pre-update-${release_name}.sqlite"
    log "Stopping ${APP_NAME}.service for the data snapshot..."
    SERVICE_STOPPED=1
    systemctl stop "${APP_NAME}.service"
    snapshot_db "$snapshot" || exit 1
  fi

  log "Swapping current -> ${release_name}..."
  atomic_symlink "$release_dir" "$CURRENT_LINK"
  # Recorded before the health check, so an update cut off here can still be reverted with its data. Redeploying the same
  # code keeps the revert point of the update that brought it, so 'revert' still goes back to the release before.
  if [ "$same_code" -eq 1 ]; then
    if [ "${old_record##*|}" = "$old_current" ]; then record_snapshot "${old_record%%|*}" "$release_dir"; fi
  elif [ -n "$old_current" ]; then
    atomic_symlink "$old_current" "$PREVIOUS_LINK"
    if [ -n "$snapshot" ]; then record_snapshot "$snapshot" "$release_dir"; fi
  fi

  log "Restarting ${APP_NAME}.service..."
  SERVICE_STOPPED=0
  systemctl restart "${APP_NAME}.service" || warn "systemd could not restart ${APP_NAME}.service."

  log "Health-checking http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH} ..."
  if health_check; then
    log "Health check passed."
    UPDATE_RELEASE=""
    prune_snapshots
    prune_releases
    log "Deploy complete: $(release_version "$release_dir") (${release_name})"
    refresh_texign
    atlas_cleanup_later
    adopt_once
    radicale_retire
    install_watchdog
  else
    err "Health check FAILED. Rolling back..."
    systemctl stop "${APP_NAME}.service" || true
    if [ -n "$old_current" ]; then
      if [ -n "$snapshot" ]; then
        restore_db "$snapshot" || err "The data could not be restored; the snapshot is ${snapshot}."
      fi
      atomic_symlink "$old_current" "$CURRENT_LINK"
      # the revert point of before this attempt
      if [ -n "$old_previous" ]; then atomic_symlink "$old_previous" "$PREVIOUS_LINK"; else rm -f "$PREVIOUS_LINK"; fi
      rm -f "$SNAPSHOT_FILE"
      if [ -n "$old_record" ]; then record_snapshot "${old_record%%|*}" "${old_record##*|}"; fi
      systemctl start "${APP_NAME}.service" || true
      if health_check; then
        err "Rolled back to previous release ($(basename "$old_current")), which is answering again."
      else
        err "Rolled back to previous release ($(basename "$old_current")), but it does not answer -- see 'journalctl -u ${APP_NAME} -e'."
      fi
    else
      rm -f "$CURRENT_LINK"
      err "No previous release to roll back to (this was the first deploy)."
    fi
    exit 1
  fi
}

# The way back when the installed script is old or wrong: no clone by hand, no deploy.
cmd_self_update() {
  require_root
  take_lock
  trap cleanup_update EXIT
  ensure_base_tools
  secure_layout
  local repo_url
  repo_url="$(load_repo_url)"
  UPDATE_TMP="$(mktemp -d)"
  git clone -q --depth 1 --branch "$GIT_BRANCH" "$repo_url" "$UPDATE_TMP"
  if ! ctl_parses "${UPDATE_TMP}/scripts"; then
    err "The repository's curodav-ctl does not parse or lacks its parts; keeping the installed one."
    exit 1
  fi
  install_ctl_from "${UPDATE_TMP}/scripts"
  log "curodav-ctl and curodav-update are those of $(release_version "$UPDATE_TMP") ($(git -C "$UPDATE_TMP" rev-parse --short HEAD)); the app was not touched."
}

cmd_revert() {
  require_root
  # Points current at previous and, when the update that made this release current took a data snapshot, puts that snapshot
  # back: older code cannot run on a database a newer release has migrated (the app refuses to start on one). Data written since
  # that update is lost, so it asks first (--yes skips the question, --keep-data keeps the data and only swaps the code).
  # A second consecutive run re-points current at the same release; there is no redo.
  local assume_yes=0 keep_data=0 arg
  for arg in "$@"; do
    case "$arg" in
      --yes) assume_yes=1 ;;
      --keep-data) keep_data=1 ;;
      *) err "Usage: curodav-ctl revert [--yes] [--keep-data]"; exit 2 ;;
    esac
  done
  take_lock
  refuse_during_preview
  if [ ! -L "$PREVIOUS_LINK" ]; then
    err "No ${PREVIOUS_LINK} symlink -- nothing to revert to (only one deploy has happened, or 'remove' was already run)."
    exit 1
  fi
  local target
  target="$(readlink -f "$PREVIOUS_LINK")"
  if [ ! -d "$target" ]; then
    err "${PREVIOUS_LINK} points at ${target}, which no longer exists -- nothing to revert to."
    exit 1
  fi

  local snapshot="" snapshot_release=""
  if trusted_file "$SNAPSHOT_FILE"; then
    local recorded
    recorded="$(cat "$SNAPSHOT_FILE")"
    snapshot="${recorded%%|*}"
    snapshot_release="${recorded##*|}"
  fi
  local restore=0
  if [ "$keep_data" -eq 0 ] && [ -n "$snapshot" ] && [ -f "$snapshot" ] && [ "$snapshot_release" = "$(readlink -f "$CURRENT_LINK")" ]; then
    restore=1
    if [ "$assume_yes" -eq 0 ]; then
      warn "Reverting also restores the data from before the update ($(basename "$snapshot")). Everything saved since then is lost;"
      warn "a copy of the current data is kept first. Continue? [y/N]"
      read -r answer
      [ "$answer" = "y" ] || { err "Cancelled, nothing changed."; exit 1; }
    fi
  elif [ "$keep_data" -eq 0 ]; then
    warn "No data snapshot belongs to this release; reverting the code only. If the new release migrated the data, the old code will refuse it."
  fi

  log "Reverting current -> $(basename "$target")..."
  trap cleanup_update EXIT
  SERVICE_STOPPED=1
  systemctl stop "${APP_NAME}.service" || true
  if [ "$restore" -eq 1 ]; then
    local replaced="${BACKUP_DIR}/before-revert-$(date +%Y%m%d_%H%M%S).sqlite"
    snapshot_db "$replaced" || exit 1
    restore_db "$snapshot" || exit 1
    if [ -f "$replaced" ]; then keep_tokens "$replaced" || true; fi
    rm -f "$SNAPSHOT_FILE"
  fi
  atomic_symlink "$target" "$CURRENT_LINK"
  SERVICE_STOPPED=0
  systemctl start "${APP_NAME}.service" || warn "systemd could not start ${APP_NAME}.service."
  log "Health-checking http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH} ..."
  if health_check; then
    log "Reverted to $(basename "$target") and healthy."
  else
    err "Reverted, but the health check still failed -- check 'journalctl -u ${APP_NAME} -e'."
    exit 1
  fi
}

# Tears the app down: service, user, releases and data. The book library and the network side are left alone.
cmd_remove_core() {
  require_root
  warn "This stops ${APP_NAME}, deletes its services, removes the '${APP_USER}' system user"
  warn "and wipes ${BASE_DIR}: all releases AND ALL DATA."
  read -r -p "Type 'yes' to confirm: " confirm
  if [ "$confirm" != "yes" ]; then
    err "Aborted."
    exit 1
  fi

  systemctl stop "${APP_NAME}.service" "${APP_NAME}-piper.service" 2>/dev/null || true
  systemctl disable "${APP_NAME}.service" "${APP_NAME}-piper.service" 2>/dev/null || true
  rm -f "$UNIT_FILE" "$PIPER_UNIT_FILE"
  rm -rf "${PIPER_UNIT_FILE}.d"
  remove_watchdog

  if id -u "$APP_USER" >/dev/null 2>&1; then
    userdel "$APP_USER" 2>/dev/null || true
  fi

  rm -rf "$BASE_DIR"
  [ -d "$LIBRARY_DEFAULT" ] && log "The book library in ${LIBRARY_DEFAULT} was kept."
  { has_unit cloudflared || [ -f "$NGINX_SITE" ]; } && log "The network side was kept: 'sudo curodav-ctl network remove' takes it away."
  log "Removed ${APP_NAME}. The command itself stays: 'rm ${INSTALLED_CTL} ${INSTALLED_UPDATE}; rm -r $(dirname "$INSTALLED_PARTS")' if you want it gone too."
}


cmd_login_reset() {
  require_root
  if [ ! -f "$ENV_FILE" ] || [ ! -d "$CURRENT_LINK" ]; then
    err "No deployment found -- has 'install' been run yet?"
    exit 1
  fi
  # Runs webapp/scripts/password_reset.py as the app user with the app's own
  # environment, so it opens the same database. It asks for the recovery
  # token (`curodav-ctl login token` prints it), a new username and a new password.
  if runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" scripts/password_reset.py' _ "$ENV_FILE" "$CURRENT_LINK"; then
    log "Restarting ${APP_NAME} so the new login applies..."
    systemctl restart "$APP_NAME"
  else
    err "Password reset did not complete; nothing was restarted."
    exit 1
  fi
}

cmd_login_token() {
  require_root
  if [ ! -f "$ENV_FILE" ] || [ ! -d "$CURRENT_LINK" ]; then
    err "No deployment found -- has 'install' been run yet?"
    exit 1
  fi
  # Prints the recovery token (the app never shows it in the browser).
  # `login token --new` replaces it; the old one stops working.
  local flag="--show-token"
  case "${1:-}" in
    "") ;;
    --new) flag="--new-token" ;;
    *) err "Usage: curodav-ctl login token [--new]"; exit 2 ;;
  esac
  runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" scripts/password_reset.py "$3"' _ "$ENV_FILE" "$CURRENT_LINK" "$flag"
}

cmd_login() {
  case "${1:-}" in
    reset) cmd_login_reset ;;
    token) cmd_login_token "${2:-}" ;;
    *) err "Usage: curodav-ctl login reset | login token [--new]"; exit 2 ;;
  esac
}


# 'backup rehearse | status | copy | disk MOUNT_POINT | disk --off' (roadmap SV-1): the app's own backups, checked by
# restoring the newest into a throw-away copy, and copied to a second disk. The work is src/backup_watch.py, run as the app.
# 'backup now | password | setup [--existing] | snapshots | restore SNAPSHOT [--to DIR | --live]' (SV-13): backups that keep only differences, in
# restic repositories on this disk and the second one. The app starts them by itself; the work is src/restic_backup.py, run as the app.
backup_usage() {
  err "Usage: curodav-ctl backup rehearse | status | copy | disk MOUNT_POINT | disk --off"
  err "       curodav-ctl backup now | password | setup [--existing] | snapshots | restore SNAPSHOT [--to DIR | --live]"
  exit 2
}

backup_module() {
  [ -L "$CURRENT_LINK" ] || { err "Nothing is deployed yet."; exit 1; }
  runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m "$3" "${@:4}"' \
    _ "$ENV_FILE" "$CURRENT_LINK" "$@"
}
backup_python() { backup_module src.backup_watch "$@"; }
restic_python() { backup_module src.restic_backup "$@"; }

cmd_backup() {
  local action="${1:-}"
  [ $# -gt 0 ] && shift
  case "$action" in
    rehearse | status | copy) [ $# -eq 0 ] || backup_usage; require_root; backup_python "$action" ;;
    disk) [ $# -eq 1 ] || backup_usage; require_root; backup_disk "$1" ;;
    setup) [ $# -eq 0 ] || [ "$*" = --existing ] || backup_usage; require_root; backup_setup "$@" ;;
    now | snapshots | password) [ $# -eq 0 ] || backup_usage; require_root; restic_python "$action" ;;
    restore)
      if [ $# -eq 2 ] && [ "$2" = --live ]; then
        require_root
        log "Putting snapshot $1 back over the live data. A snapshot of now is made first; files made since stay."
        restic_python restore "$1" --live
      else
        [ $# -eq 1 ] || { [ $# -eq 3 ] && [ "$2" = --to ]; } || backup_usage
        require_root
        backup_restore "$1" "${3:-}"
      fi
      ;;
    *) backup_usage ;;
  esac
}

# The app does this by itself at its first backup; this makes it happen now, installs restic when it is missing, and repairs.
backup_setup() {
  [ -L "$CURRENT_LINK" ] || { err "Nothing is deployed yet."; exit 1; }
  if ! command -v restic >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || { err "Install restic by hand first."; exit 1; }
    log "Installing restic..."
    apt-get update -qq || true
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends restic || { err "restic could not be installed."; exit 1; }
  fi
  restic_python setup "$@"
}

# Restores a snapshot into a new folder, never the live data. A folder named with --to is made for the app's user here, since
# it may be on a disk only root can write to; the app then checks it again and refuses anything that is not new and empty.
backup_restore() {
  local snapshot="$1" dir="${2:-}" made=0
  if [ -z "$dir" ]; then
    restic_python restore "$snapshot"
    return
  fi
  dir="$(realpath -m "$dir")"
  if [ ! -e "$dir" ]; then
    case "$dir/" in
      "$(realpath -m "$DATA_DIR")"/*) err "${dir} is part of the live data; choose a folder outside it."; exit 1 ;;
    esac
    install -d -m 0700 -o "$APP_USER" "$dir"
    made=1
  fi
  if ! restic_python restore "$snapshot" --to "$dir"; then
    [ "$made" -eq 0 ] || rmdir "$dir" 2>/dev/null || true
    exit 1
  fi
}

# The second disk: a mounted disk that is not the data's. Its folder curodav-backups/ holds a marker, so the app writes nothing
# when the disk is not mounted (the folder would then be on the system disk).
backup_disk() {
  local mount target
  if [ "$1" = --off ]; then
    backup_python disk --off
    return
  fi
  mount="$(realpath -e "$1" 2>/dev/null)" || { err "${1} does not exist."; exit 1; }
  if ! mountpoint -q "$mount"; then
    err "${mount} is not a mount point. Mount the second disk there first, and add it to /etc/fstab with the 'nofail' option"
    err "so the server still starts without it."
    exit 1
  fi
  if [ "$(stat -c %d "$mount")" = "$(stat -c %d "$DATA_DIR")" ]; then
    err "${mount} is on the same disk as ${DATA_DIR}: a copy there would be lost with the data."
    exit 1
  fi
  target="${mount}/curodav-backups"
  install -d -m 0700 "$target"
  touch "${target}/.curodav-backup-disk"
  chown -R "${APP_USER}:" "$target"
  backup_python disk "$target"
  log "Everything goes there with the next backup, encrypted. Keep its password off this server: sudo curodav-ctl backup password"
}

# Teaching's classes move into Academic (step 3 of the merge, src/academic_merge.py). The dry run reads only, with Curodav running. The move
# stops Curodav, copies the database aside, moves, and puts the copy back if the move fails; once done it says so and does nothing again.
academic_merge() {
  local dry=0 a status=0 copy
  for a in "$@"; do
    case "$a" in
      --dry-run) dry=1 ;;
      *) err "Usage: curodav-ctl academic merge [--dry-run]"; exit 2 ;;
    esac
  done
  require_root
  if [ "$dry" = 1 ]; then
    runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.academic_merge --dry-run' _ "$ENV_FILE" "$CURRENT_LINK"
    return
  fi
  copy="${BACKUP_DIR}/before-academic-merge-$(date +%Y%m%d_%H%M%S).sqlite"
  systemctl stop "${APP_NAME}.service" || true
  snapshot_db "$copy" || { systemctl start "${APP_NAME}.service" || true; err "Could not copy the database aside; nothing moved."; exit 1; }
  runuser -u "$APP_USER" -- bash -c 'set -a; . "$1"; set +a; cd "$2/webapp" && exec "$2/.venv/bin/python" -m src.academic_merge' _ "$ENV_FILE" "$CURRENT_LINK" || status=$?
  if [ "$status" -ne 0 ]; then
    warn "The move failed; putting back the database from before it (${copy})."
    restore_db "$copy" || err "Could not put the copy back: restore ${copy} by hand."
  else
    log "The database from before the move is kept in ${copy}."
  fi
  systemctl start "${APP_NAME}.service" || warn "systemd could not start ${APP_NAME}.service."
  return "$status"
}
