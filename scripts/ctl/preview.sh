# curodav-ctl, preview part: the server leaves the release for a while to try the next release's candidate (the 'preview' branch,
# which git-push.sh --preview writes from the prepared release commit) on the real data, and comes back to the release with its
# data as it was when it left. A candidate is tried as its update would run: its own packages, the same checks and refreshes.
# Sourced by scripts/curodav-ctl, never run on its own.
#
# The way back is fixed when the server leaves the release and never moves while a preview runs:
#   - PREVIEW_FILE (root's) names the release it left, its revert point, the data snapshot and the copy of the notes;
#   - that snapshot is a pre-preview-*.sqlite, which prune_snapshots never touches, and the release is kept by prune_releases;
#   - a preview never installs its own curodav-ctl, so the scripts that bring the server back are the released ones;
#   - 'update' and 'revert' refuse while a preview runs, so nothing else moves the server in between.
# Going back always puts the release's data back: everything saved during the preview is discarded, after a copy of it is kept.

PREVIEW_BRANCH="preview"
PREVIEW_FILE="${SHARED_DIR}/preview"
# copies of the data a preview leaves behind, kept after 'back' for a look by hand
KEEP_PREVIEW_DATA=3

preview_active() { trusted_file "$PREVIEW_FILE"; }
preview_var() { file_var "$PREVIEW_FILE" "$1"; }

# Everything that moves the server but a preview stops here while one runs.
refuse_during_preview() {
  preview_active || return 0
  err "A preview is running (since $(preview_var since)). Go back to the release first:"
  err "    sudo curodav-update --back"
  err "Nothing changed."
  exit 1
}

# Where the files tree lives: the app's own setting, else beside the database.
files_root() {
  local dir
  dir="$(env_var CURODAV_FILES_DIR)"
  [ -n "$dir" ] || dir="$(env_var CC_FILES_DIR)"
  [ -n "$dir" ] || dir="$(dirname "$DB_FILE")/files"
  echo "$dir"
}

# The numbers of the migrations a database has, one per line; nothing for a database without them.
applied_migrations() {
  [ -f "$1" ] || return 0
  runuser -u "$APP_USER" -- python3 -I - "$1" <<'PY'
import sqlite3, sys
conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone():
    for (number,) in conn.execute("SELECT number FROM schema_migrations ORDER BY number"):
        print(number)
PY
}

# A copy of every note (.md) in the files tree, as the app user. Photos, music and books are not copied: nothing touches them.
copy_notes() {
  local root target="$2"
  root="$1"
  [ -d "$root" ] || { warn "No files tree at ${root}; no notes to copy."; return 0; }
  runuser -u "$APP_USER" -- rsync -a --prune-empty-dirs --include='*/' --include='*.md' --exclude='*' "${root}/" "${target}/" \
    || { err "Copying the notes failed."; return 1; }
  log "Notes copied to ${target}"
}

write_preview_file() {
  local tmp
  tmp="$(mktemp "${PREVIEW_FILE}.XXXXXX")"
  {
    echo "since=$(date '+%Y-%m-%d %H:%M')"
    echo "release=$1"
    echo "previous=$2"
    echo "record=$3"
    echo "snapshot=$4"
    echo "notes=$5"
    echo "migrations=$(applied_migrations "$4" | tr '\n' ' ')"
  } > "$tmp"
  chown root:root "$tmp"
  chmod 0644 "$tmp"
  mv -T "$tmp" "$PREVIEW_FILE"
}

# Preview builds other than the one current: a preview keeps only the build it runs.
prune_previews() {
  local dir current
  current="$(readlink -f "$CURRENT_LINK" 2>/dev/null || true)"
  for dir in "${RELEASES_DIR}"/preview_*; do
    [ -d "$dir" ] || continue
    [ "$(readlink -f "$dir")" = "$current" ] && continue
    rm -rf "$dir"
  done
}

prune_preview_data() {
  # shellcheck disable=SC2012
  { ls -1t "${BACKUP_DIR}"/preview-data-*.sqlite 2>/dev/null || true; } | tail -n +$((KEEP_PREVIEW_DATA + 1)) | while read -r old; do rm -f "$old"; done
}

# The packages the candidate's own curodav-ctl asks for, installed (or with --dry-run only named) by its own common part, in a
# subshell: a release candidate is tried as its update will run, so a package it adds is caught now and not on release day.
# Installing packages only adds; the way back does not depend on it. Its other parts are never run.
candidate_tools() {
  local parts="$1/scripts/ctl" mode="$2"
  if [ ! -f "$parts/common.sh" ] || ! bash -n "$parts/common.sh"; then
    warn "The candidate's curodav-ctl is missing or does not parse; the installed one checks the packages."
    parts="$CTL_PARTS"
  fi
  (
    # shellcheck source=/dev/null
    source "$parts/common.sh"
    if [ "$mode" = list ]; then
      echo $(missing_base_tools; missing_book_tools; command -v uv >/dev/null 2>&1 || echo uv)
    else
      ensure_base_tools && ensure_book_tools
    fi
  )
}

# 'update --preview [--dry-run | --force | --yes]': runs the head of the preview branch, a release candidate.
cmd_preview() {
  local force=0 dry=0 assume_yes=0 arg
  for arg in "$@"; do
    case "$arg" in
      --force) force=1 ;;
      --dry-run) dry=1 ;;
      --yes) assume_yes=1 ;;
      *) err "Usage: curodav-update --preview [--dry-run | --force | --yes]"; exit 2 ;;
    esac
  done
  require_root
  take_lock
  trap cleanup_update EXIT

  if [ ! -L "$CURRENT_LINK" ]; then
    err "Nothing is deployed yet; install a release first."
    exit 1
  fi
  if [ "$dry" -eq 0 ]; then
    secure_layout
    ensure_uv
  fi

  local repo_url
  repo_url="$(load_repo_url)"
  UPDATE_TMP="$(mktemp -d)"
  log "Cloning ${repo_url} (${PREVIEW_BRANCH})..."
  if ! git clone -q --depth 1 --branch "$PREVIEW_BRANCH" "$repo_url" "$UPDATE_TMP" 2>/dev/null; then
    err "There is no '${PREVIEW_BRANCH}' branch at ${repo_url} (or GitHub is not reachable). Nothing changed."
    exit 1
  fi
  # This clone's scripts/ are deliberately not installed: the way back runs the release's curodav-ctl.

  local hash current running_preview=0
  hash="$(git -C "$UPDATE_TMP" rev-parse --short HEAD)"
  current="$(readlink -f "$CURRENT_LINK")"
  preview_active && running_preview=1

  if [ "$dry" -eq 1 ]; then
    local needed
    needed="$(candidate_tools "$UPDATE_TMP" list)"
    echo "Dry run: nothing is installed or deployed."
    echo "Running: $(release_version "$CURRENT_LINK") ($(release_hash)). Candidate: $(release_version "$UPDATE_TMP") (${hash})."
    echo "Packages the candidate (and so the release) would install: ${needed:-none}"
    if [ -n "$needed" ]; then
      err "The candidate cannot be built for a try until they are there; 'sudo curodav-update --preview' installs them."
      exit 1
    fi
    check_free_space
    UPDATE_RELEASE="${RELEASES_DIR}/dryrun_$$"
    log "Building it aside to try the migrations..."
    build_release "$UPDATE_TMP" "$UPDATE_RELEASE" || exit 1
    check_migrations "$UPDATE_RELEASE" || exit 1
    if [ "$running_preview" -eq 1 ]; then
      echo "A preview would replace the running one; the way back stays the release of $(preview_var since)."
    else
      echo "A preview would snapshot the data and copy the notes, then run it. 'sudo curodav-update --back' returns to"
      echo "$(release_version "$current") with the data as it is now; anything saved during the preview is discarded."
    fi
    return 0
  fi

  if [ "$force" -eq 0 ] && [ "$running_preview" -eq 1 ] && [ "$hash" = "$(release_hash)" ] \
      && curl -fsS -o /dev/null --max-time 10 "http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH}"; then
    log "This preview (${hash}) is already running and healthy; nothing redeployed (--force to do it anyway)."
    return 0
  fi

  if [ "$running_preview" -eq 0 ]; then
    if [ ! -x "${current}/.venv/bin/python" ]; then
      err "The running release ${current} is missing or broken, so there would be no way back. Nothing changed."
      exit 1
    fi
    if [ "$assume_yes" -eq 0 ]; then
      warn "The server leaves $(release_version "$current") to run the preview ${hash}."
      warn "Going back ('sudo curodav-update --back') puts today's data back: what you save during the preview is discarded."
      warn "Continue? [y/N]"
      local answer
      read -r answer
      yes_no "$answer" || { err "Cancelled, nothing changed."; exit 1; }
    fi
  fi

  candidate_tools "$UPDATE_TMP" install || { err "The packages the candidate needs could not be installed; the release would fail the same way. Nothing swapped."; exit 1; }
  check_free_space
  local release_name release_dir
  release_name="preview_$(date +%Y%m%d_%H%M%S)_${hash}"
  # a second preview within the same second never builds into the folder that is running
  while [ -e "${RELEASES_DIR}/${release_name}" ]; do sleep 1; release_name="preview_$(date +%Y%m%d_%H%M%S)_${hash}"; done
  release_dir="${RELEASES_DIR}/${release_name}"
  log "Building preview ${release_name}..."
  UPDATE_RELEASE="$release_dir"
  build_release "$UPDATE_TMP" "$release_dir" || exit 1

  # A preview before this one may have run migrations that this one numbers or shapes differently. Only the data of the release
  # itself is known to be right, so then this preview starts again from it (the earlier preview's data is kept aside).
  local restart_from_release=0
  if [ "$running_preview" -eq 1 ] && [ -f "$DB_FILE" ] \
      && [ "$(applied_migrations "$DB_FILE" | tr '\n' ' ')" != "$(preview_var migrations)" ]; then
    restart_from_release=1
    log "The earlier preview changed the database; this one starts again from the release's data."
    if ! su -s /bin/bash "$APP_USER" -c "cd '${release_dir}/webapp' && '${release_dir}/.venv/bin/python' -m src.migrations check '$(preview_var snapshot)'"; then
      err "The migration check failed on the release's data -- aborting, nothing swapped and the data is untouched."
      exit 1
    fi
  else
    check_migrations "$release_dir" || exit 1
  fi

  local old_previous="" old_record="" snapshot step_snapshot notes=""
  if [ -L "$PREVIOUS_LINK" ]; then old_previous="$(readlink -f "$PREVIOUS_LINK")"; fi
  if trusted_file "$SNAPSHOT_FILE"; then old_record="$(cat "$SNAPSHOT_FILE")"; fi

  log "Stopping ${APP_NAME}.service for the data snapshot..."
  SERVICE_STOPPED=1
  systemctl stop "${APP_NAME}.service"
  if [ "$running_preview" -eq 0 ]; then
    # The way back, fixed once: the data, the notes and where the release's links pointed.
    snapshot="${BACKUP_DIR}/pre-preview-$(date +%Y%m%d_%H%M%S).sqlite"
    [ -f "$DB_FILE" ] || snapshot=""
    if [ -n "$snapshot" ]; then snapshot_db "$snapshot" || exit 1; fi
    notes="${BACKUP_DIR}/pre-preview-$(date +%Y%m%d_%H%M%S)-notes"
    copy_notes "$(files_root)" "$notes" || exit 1
    write_preview_file "$current" "$old_previous" "$old_record" "$snapshot" "$notes"
    step_snapshot="$snapshot"
  else
    snapshot="$(preview_var snapshot)"
    step_snapshot="${BACKUP_DIR}/preview-data-$(date +%Y%m%d_%H%M%S).sqlite"
    snapshot_db "$step_snapshot" || exit 1
    prune_preview_data
    if [ "$restart_from_release" -eq 1 ]; then
      restore_db "$snapshot" || exit 1
      log "The earlier preview's data is kept in ${step_snapshot}."
    fi
  fi

  log "Swapping current -> ${release_name}..."
  atomic_symlink "$release_dir" "$CURRENT_LINK"
  log "Restarting ${APP_NAME}.service..."
  SERVICE_STOPPED=0
  systemctl restart "${APP_NAME}.service" || warn "systemd could not restart ${APP_NAME}.service."

  log "Health-checking http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH} ..."
  if health_check; then
    log "Health check passed."
    UPDATE_RELEASE=""
    prune_previews
    # what the release's update does after a healthy start, so the candidate is tried the same way
    ensure_upload_limit
    refresh_texign
    atlas_cleanup_later
    log "Preview running: $(release_version "$release_dir") (${release_name})."
    log "Back to the release: sudo curodav-update --back"
  else
    err "Health check FAILED. Rolling back..."
    systemctl stop "${APP_NAME}.service" || true
    if [ -n "$step_snapshot" ]; then
      restore_db "$step_snapshot" || err "The data could not be restored; the snapshot is ${step_snapshot}."
    fi
    atomic_symlink "$current" "$CURRENT_LINK"
    if [ "$running_preview" -eq 0 ]; then
      rm -f "$PREVIEW_FILE"
      [ -n "$notes" ] && rm -rf "$notes"
    fi
    systemctl start "${APP_NAME}.service" || true
    if health_check; then
      err "Back on $(basename "$current"), which is answering again."
    else
      err "Back on $(basename "$current"), but it does not answer -- see 'journalctl -u ${APP_NAME} -e'."
    fi
    exit 1
  fi
}

# 'update --back [--yes] [--restore-notes]': the release the server left, with the data from that moment.
cmd_back() {
  local assume_yes=0 restore_notes=0 arg
  for arg in "$@"; do
    case "$arg" in
      --yes) assume_yes=1 ;;
      --restore-notes) restore_notes=1 ;;
      *) err "Usage: curodav-update --back [--yes] [--restore-notes]"; exit 2 ;;
    esac
  done
  require_root
  take_lock
  if ! preview_active; then
    if [ -e "$PREVIEW_FILE" ]; then
      err "${PREVIEW_FILE} does not belong to root, so it is not believed. Nothing changed."
    else
      err "No preview is running; the server is on its release. Nothing changed."
    fi
    exit 1
  fi

  local release previous record snapshot notes since
  release="$(preview_var release)"
  previous="$(preview_var previous)"
  record="$(preview_var record)"
  snapshot="$(preview_var snapshot)"
  notes="$(preview_var notes)"
  since="$(preview_var since)"
  # Everything is checked before anything moves.
  if [ ! -x "${release}/.venv/bin/python" ]; then
    err "The release to go back to (${release}) is missing or broken. Nothing changed."
    err "'sudo curodav-update --back' cannot help; ask for help before anything else."
    exit 1
  fi
  if [ -n "$snapshot" ] && [ ! -f "$snapshot" ]; then
    err "The data snapshot ${snapshot} is missing. Nothing changed."
    exit 1
  fi
  if [ "$restore_notes" -eq 1 ] && [ ! -d "$notes" ]; then
    err "The copy of the notes ${notes} is missing. Nothing changed."
    exit 1
  fi

  if [ "$assume_yes" -eq 0 ]; then
    warn "Back to $(release_version "$release") with the data from ${since}. Everything saved since then is discarded;"
    warn "a copy of the preview's data is kept first."
    if [ "$restore_notes" -eq 1 ]; then
      warn "The notes also go back to how they were on ${since} (notes added since then stay)."
    fi
    warn "Continue? [y/N]"
    local answer
    read -r answer
    yes_no "$answer" || { err "Cancelled, nothing changed."; exit 1; }
  fi

  trap cleanup_update EXIT
  log "Stopping ${APP_NAME}.service..."
  SERVICE_STOPPED=1
  systemctl stop "${APP_NAME}.service" || true
  if [ -n "$snapshot" ]; then
    local kept="${BACKUP_DIR}/preview-data-$(date +%Y%m%d_%H%M%S).sqlite"
    snapshot_db "$kept" || exit 1
    restore_db "$snapshot" || exit 1
    log "The preview's data is kept in ${kept}."
  fi
  if [ "$restore_notes" -eq 1 ]; then
    runuser -u "$APP_USER" -- rsync -a --checksum "${notes}/" "$(files_root)/" || { err "Putting the notes back failed; the copy is ${notes}."; exit 1; }
    log "Notes put back from ${notes}."
  fi
  atomic_symlink "$release" "$CURRENT_LINK"
  if [ -n "$previous" ]; then atomic_symlink "$previous" "$PREVIOUS_LINK"; else rm -f "$PREVIOUS_LINK"; fi
  rm -f "$SNAPSHOT_FILE"
  if [ -n "$record" ]; then record_snapshot "${record%%|*}" "${record##*|}"; fi
  SERVICE_STOPPED=0
  systemctl start "${APP_NAME}.service" || warn "systemd could not start ${APP_NAME}.service."

  log "Health-checking http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH} ..."
  if health_check; then
    rm -f "$PREVIEW_FILE"
    prune_previews
    prune_preview_data
    if [ -n "$snapshot" ]; then rm -f "$snapshot"; fi
    if [ -n "$notes" ]; then rm -rf "$notes"; fi
    log "Back on $(release_version "$release") ($(basename "$release")) and healthy."
  else
    # The preview stays recorded, so a second '--back' tries again from the same point.
    err "Back on $(basename "$release"), but the health check failed -- see 'journalctl -u ${APP_NAME} -e'."
    err "Nothing was deleted; 'sudo curodav-update --back' can be run again."
    exit 1
  fi
}

preview_status() {
  if preview_active; then
    row preview running "$(release_version "$CURRENT_LINK") since $(preview_var since); back with: sudo curodav-update --back"
  fi
}
