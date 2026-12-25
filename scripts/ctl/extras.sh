# curodav-ctl, extras part: library, ocr, voice and texign, each with install, status and remove.
# Sourced by scripts/curodav-ctl, never run on its own.

# The book library: an existing Calibre library is used as it is, an empty
# folder becomes one on the app's first visit to the Library. Safe to re-run.
library_install() {
  require_root
  ensure_book_tools
  local path="$LIBRARY_DEFAULT"
  for arg in "$@"; do
    case "$arg" in
      --path=*) path="${arg#--path=}" ;;
      *) err "Usage: curodav-ctl library install [--path=/srv/${APP_NAME}-library]"; exit 2 ;;
    esac
  done
  case "$path" in
    /*) ;;
    *) err "Give the full path of the library folder."; exit 2 ;;
  esac
  case "$path/" in
    "${BASE_DIR}/"*) err "Keep the library outside ${BASE_DIR}, which 'remove' deletes."; exit 2 ;;
  esac
  need_env_file
  if [ -e "$path" ] && [ ! -f "$path/metadata.db" ] && [ -n "$(ls -A "$path" 2>/dev/null)" ]; then
    err "${path} holds other files and no Calibre library; choose an empty folder or a Calibre library."
    exit 1
  fi
  install -d -m 0750 -o "$APP_USER" -g "$APP_USER" "$path"
  if [ -f "$path/metadata.db" ]; then
    log "Using the Calibre library in ${path}; giving ${APP_USER} write access to it..."
    chown -R "$APP_USER":"$APP_USER" "$path"
  fi
  set_env_var CC_LIBRARY_PATH "$path"
  restart_app
  log "Book library: ${path}. Open Settings, Library to see it; 'remove' leaves this folder alone."
}

# OCR for scanned PDFs: ocrmypdf with tesseract and the language packs asked for (tesseract codes joined with +, English by
# default), and CC_OCR_LANGS in the environment file so the app uses the same languages. Safe to re-run with other languages.
ocr_install() {
  require_root
  local langs="eng"
  for arg in "$@"; do
    case "$arg" in
      --langs=*) langs="${arg#--langs=}" ;;
      *) err "Usage: curodav-ctl ocr install [--langs=eng+ron]"; exit 2 ;;
    esac
  done
  case "$langs" in
    *[!a-z+_]* | "") err "Give tesseract language codes joined with +, for example eng+ron."; exit 2 ;;
  esac
  need_env_file
  if ! command -v apt-get >/dev/null 2>&1; then
    err "Install ocrmypdf and tesseract with the language packs for ${langs} by hand, then set CC_OCR_LANGS=${langs} in ${ENV_FILE}."
    exit 1
  fi
  local pkgs=(ocrmypdf tesseract-ocr) code
  for code in ${langs//+/ }; do
    pkgs+=("tesseract-ocr-${code//_/-}")
  done
  log "Installing ${pkgs[*]}..."
  apt-get update -qq || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${pkgs[@]}"
  local have
  have="$(tesseract --list-langs 2>/dev/null || true)"
  for code in ${langs//+/ }; do
    grep -qx "$code" <<<"$have" || { err "tesseract still has no '${code}' language; CC_OCR_LANGS was not changed."; exit 1; }
  done
  set_env_var CC_OCR_LANGS "$langs"
  restart_app
  log "OCR is ready for: ${langs}. Open a PDF without text in the reader and use 'Make it searchable'."
}

# Natural read-aloud voices for the book reader: Piper (piper-tts) in its own venv under ${PIPER_DIR}, the voices asked for in
# ${PIPER_VOICES_DIR}, and a ${APP_NAME}-piper service that keeps them loaded and answers only on 127.0.0.1:${PIPER_PORT}.
# CC_PIPER_URL tells the app where it is. Voice names are Piper's, for example en_US-lessac-medium or ro_RO-mihai-medium (the full
# list: https://huggingface.co/rhasspy/piper-voices). Safe to re-run, also to add voices. espeak-ng stays the fallback.
voice_install() {
  require_root
  ensure_uv
  local voices="en_US-lessac-medium" name
  for arg in "$@"; do
    case "$arg" in
      --voices=*) voices="${arg#--voices=}" ;;
      *) err "Usage: curodav-ctl voice install [--voices=en_US-lessac-medium,ro_RO-mihai-medium]"; exit 2 ;;
    esac
  done
  local list=()
  IFS=, read -r -a list <<<"$voices"
  for name in "${list[@]}"; do
    if ! [[ "$name" =~ ^[a-z]{2,3}_[A-Z]{2}-[a-z0-9_]+-(x_low|low|medium|high)$ ]]; then
      err "'${name}' is not a Piper voice name such as ro_RO-mihai-medium."
      exit 2
    fi
  done
  need_env_file
  install -d "$PIPER_DIR"
  [ -e "$PIPER_VOICES_DIR" ] || install -d -o "$APP_USER" -g "$APP_USER" "$PIPER_VOICES_DIR"
  chown -R -h root:root "$PIPER_DIR"
  log "Installing Piper into ${PIPER_DIR}..."
  # the system's python: one that uv put under /root would be out of the service's reach
  uv venv --allow-existing --python /usr/bin/python3 "${PIPER_DIR}/.venv"
  # a pinned version: a repair a year from now installs what was tested, not whatever is newest then
  uv pip install --python "${PIPER_DIR}/.venv/bin/python" "piper-tts[http]==${PIPER_VERSION}"
  log "Downloading the voices: ${list[*]}..."
  runuser -u "$APP_USER" -- env HOME="$SHARED_DIR" "${PIPER_DIR}/.venv/bin/python" -m piper.download_voices "${list[@]}" --data-dir "$PIPER_VOICES_DIR"
  cat > "$PIPER_UNIT_FILE" <<EOF
# ${APP_NAME}-piper -- read-aloud voices for ${APP_NAME}, managed by curodav-ctl ('voice install').
[Unit]
Description=Curodav read-aloud voices (Piper)
After=network.target

[Service]
Type=simple
User=${APP_USER}
Group=${APP_USER}
ExecStart=${PIPER_DIR}/.venv/bin/python -m piper.http_server --data-dir ${PIPER_VOICES_DIR} -m ${list[0]} --host 127.0.0.1 --port ${PIPER_PORT}
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=${PIPER_VOICES_DIR}

[Install]
WantedBy=multi-user.target
EOF
  install_watchdog  # also writes the voices' restart backoff
  systemctl enable "${APP_NAME}-piper.service" >/dev/null
  systemctl restart "${APP_NAME}-piper.service"
  sleep 3
  systemctl is-active --quiet "${APP_NAME}-piper.service" || { err "${APP_NAME}-piper.service did not stay up -- see 'journalctl -u ${APP_NAME}-piper -e'."; exit 1; }
  set_env_var CC_PIPER_URL "http://127.0.0.1:${PIPER_PORT}"
  restart_app
  log "Read-aloud voices ready: ${list[*]}. The reader uses them for books in those languages, and espeak-ng for the rest."
}

# What Texign needs and this host does not have, one name per line.
texign_missing() {
  local c f
  for c in "${TEXIGN_COMMANDS[@]}"; do
    command -v "$c" >/dev/null 2>&1 || echo "$c"
  done
  for f in "${TEXIGN_FILES[@]}"; do
    kpsewhich "$f" >/dev/null 2>&1 || echo "$f"
  done
}

ensure_plex_math() {
  command -v kpsewhich >/dev/null 2>&1 || return 0
  kpsewhich IBMPlexMath-Regular.otf >/dev/null 2>&1 && return 0
  local tmp
  tmp="$(mktemp -d)" || return 1
  log "This Debian has no IBM Plex Math font; fetching it from IBM's release (2 MB)..."
  if ! curl -fsSL -o "$tmp/plex-math.zip" "$PLEX_MATH_URL"; then
    err "Could not download ${PLEX_MATH_URL}."
    rm -rf "$tmp"
    return 1
  fi
  if ! sha256sum -c --status <<<"${PLEX_MATH_SHA256}  $tmp/plex-math.zip"; then
    err "The downloaded font archive is not the expected one; nothing was installed from it."
    rm -rf "$tmp"
    return 1
  fi
  python3 -I - "$tmp/plex-math.zip" "$PLEX_MATH_DIR" <<'PY' || { rm -rf "$tmp"; return 1; }
import os, sys, zipfile
archive, target = zipfile.ZipFile(sys.argv[1]), sys.argv[2]
os.makedirs(target, exist_ok=True)
for member, name in (("ibm-plex-math/fonts/complete/otf/IBMPlexMath-Regular.otf", "IBMPlexMath-Regular.otf"),
                     ("ibm-plex-math/LICENSE.txt", "IBMPlexMath-LICENSE.txt")):
    with open(os.path.join(target, name), "wb") as out:
        out.write(archive.read(member))
PY
  rm -rf "$tmp"
  mktexlsr >/dev/null 2>&1 || return 1
}

# The fingerprint of the Texign a release carries, so an update test-builds it again only when it changed.
texign_fingerprint() {
  (cd "$1" && find tex tools -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
}

# Installs the tools and test-builds the Texign of the current release as the app user; only then is Texign marked on.
# Every step checks its own result: 'update' calls this with '||', where 'set -e' does not apply.
setup_texign() {
  local root="${CURRENT_LINK}/texign" missing tmp print changed=0
  [ -x "$root/tools/texign-build" ] || [ -f "$root/tools/texign-build" ] || { err "This Curodav release carries no Texign (${root}); update Curodav first."; return 1; }
  missing="$(texign_missing)"
  if [ -n "$missing" ]; then
    if ! command -v apt-get >/dev/null 2>&1; then
      err "Install these by hand first: $(echo $missing)"
      return 1
    fi
    log "Installing TeX Live and the other Texign tools (several gigabytes)..."
    apt-get update -qq || true
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${TEXIGN_PACKAGES[@]}" || return 1
    ensure_plex_math || return 1
    missing="$(texign_missing)"
    if [ -n "$missing" ]; then
      err "Still missing after installing the packages: $(echo $missing)"
      err "This Debian release may be too old for Texign. Texign stays off."
      return 1
    fi
  fi

  print="$(texign_fingerprint "$root")" || return 1
  if trusted_file "$TEXIGN_SOURCE_FILE" && [ "$(sed -n 2p "$TEXIGN_SOURCE_FILE")" = "$print" ]; then
    log "Texign ${print} was already test-built here."
  else
    tmp="$(mktemp -d)" || return 1
    mkdir "$tmp/check" && cp -R "$root/tests/install/." "$tmp/check/" && chmod 0755 "$tmp" && chown -R "$APP_USER":"$APP_USER" "$tmp/check" \
      || { err "This Texign has no test document."; rm -rf "$tmp"; return 1; }
    log "Test build with Curodav's Texign as ${APP_USER} (the first one prepares the font cache and is slow)..."
    if ! runuser -u "$APP_USER" -- env HOME="$SHARED_DIR" bash "$root/tools/texign-build" "$tmp/check/check.tex" || [ ! -s "$tmp/check/check.pdf" ]; then
      err "Curodav's Texign could not build its test document; PDF export stays as it was."
      rm -rf "$tmp"
      return 1
    fi
    rm -rf "$tmp"
    log "Texign ${print} builds."
  fi

  rm -f "$TEXIGN_SOURCE_FILE"
  printf '%s\n%s\n' "bundled" "$print" > "$TEXIGN_SOURCE_FILE" || return 1
  # the separate clones of the archived standalone Texign are no longer read
  if grep -q '^CC_TEXIGN_DIR=' "$ENV_FILE" 2>/dev/null; then
    unset_env_var CC_TEXIGN_DIR || return 1
    changed=1
  fi
  if [ -d "$TEXIGN_BASE" ]; then
    rm -rf "$TEXIGN_BASE"
    log "Removed the old separate Texign in ${TEXIGN_BASE}; Curodav uses its own."
  fi
  [ "$changed" -eq 1 ] && restart_app
  return 0
}

texign_install() {
  local dry=0 arg
  for arg in "$@"; do
    case "$arg" in
      --dry-run) dry=1 ;;
      *) err "Usage: curodav-ctl texign install [--dry-run]"; exit 2 ;;
    esac
  done

  if [ "$dry" -eq 1 ]; then
    local missing
    missing="$(texign_missing)"
    echo "Dry run, nothing is changed."
    if [ -n "$missing" ]; then
      echo "Missing: $(echo $missing)"
      echo "Would run: apt-get install -y --no-install-recommends ${TEXIGN_PACKAGES[*]}"
      echo "Would fetch IBM Plex Math from ${PLEX_MATH_URL} if the packages do not have it (older Debian)."
    else
      echo "All tools and fonts are already here."
    fi
    echo "Would test-build Curodav's own Texign (${CURRENT_LINK}/texign) as ${APP_USER} and turn PDF export on."
    return 0
  fi

  require_root
  need_env_file
  secure_layout
  setup_texign || exit 1
  log "Texign is ready. It updates with Curodav."
}

# On every update of a host that has Texign: any missing tool, and a test build when the release's Texign changed. A failure only warns.
refresh_texign() {
  trusted_file "$TEXIGN_SOURCE_FILE" || return 0
  log "Checking Texign..."
  setup_texign || warn "Texign could not be checked; PDF export may fail until 'curodav-ctl texign install' succeeds."
}

# The extras, in the order 'install all' brings them. Network asks questions, so it is never part of "all".
EXTRA_PARTS=(library ocr voice texign)

is_extra() {
  local p
  for p in "${EXTRA_PARTS[@]}"; do [ "$p" = "$1" ] && return 0; done
  return 1
}

library_status() {
  local path
  if [ -e "$ENV_FILE" ] && [ ! -r "$ENV_FILE" ]; then row library "?" "run with sudo to see"; return 0; fi
  path="$(env_var CC_LIBRARY_PATH)"
  if [ -z "$path" ]; then
    row library "not set up" "the app keeps books in its own folder; 'library install' picks another"
  elif [ -f "$path/metadata.db" ]; then
    row library installed "${path}, a Calibre library"
  elif [ -d "$path" ]; then
    row library installed "${path}, becomes a Calibre library on the first visit to the Library"
  else
    row library problem "${path} does not exist"
  fi
}

# Forgets the folder; the books in it stay where they are.
library_remove() {
  require_root
  need_env_file
  local path
  path="$(env_var CC_LIBRARY_PATH)"
  [ -n "$path" ] || { log "No library folder is set; nothing to do."; return 0; }
  unset_env_var CC_LIBRARY_PATH
  restart_app
  log "Curodav no longer uses ${path}; the books in it were kept. A folder chosen in Settings, Library still applies."
}

ocr_status() {
  local langs have
  if ! command -v ocrmypdf >/dev/null 2>&1 || ! command -v tesseract >/dev/null 2>&1; then
    row ocr missing "ocrmypdf or tesseract is not installed; 'sudo curodav-ctl update' or 'ocr install' adds them"
    return 0
  fi
  have="$(tesseract --list-langs 2>/dev/null | tail -n +2 | grep -vx osd | tr '\n' ' ' || true)"
  langs="$(ocr_langs)"
  row ocr installed "languages: ${langs:-eng}; installed: ${have:-none}"
}

# Back to English only. The language packs stay installed, since other programs may use them.
ocr_remove() {
  require_root
  need_env_file
  unset_env_var CC_OCR_LANGS
  restart_app
  log "OCR reads English only again. The language packs stay; 'apt-get remove tesseract-ocr-<code>' takes one away."
}

voice_status() {
  local state voices
  state="$(unit_state "${APP_NAME}-piper")"
  if [ "$state" = none ]; then
    row voice "not set up" "the reader uses espeak-ng; 'voice install' adds natural voices"
    return 0
  fi
  voices="$(find "$PIPER_VOICES_DIR" -maxdepth 1 -name '*.onnx' -printf '%f ' 2>/dev/null | sed 's/\.onnx//g' || true)"
  if [ "$state" = running ]; then row voice running "${voices:-no voices}"; else row voice problem "${APP_NAME}-piper is stopped; 'curodav-ctl logs voice'"; fi
}

voice_remove() {
  require_root
  if ! has_unit "${APP_NAME}-piper" && [ ! -d "$PIPER_DIR" ]; then log "No read-aloud voices are installed; nothing to do."; return 0; fi
  systemctl disable --now "${APP_NAME}-piper.service" 2>/dev/null || true
  rm -f "$PIPER_UNIT_FILE"
  rm -rf "${PIPER_UNIT_FILE}.d"
  systemctl daemon-reload
  rm -rf "$PIPER_DIR" "$PIPER_VOICES_DIR"
  unset_env_var CC_PIPER_URL
  restart_app
  log "Piper and its voices are gone; the reader reads aloud with espeak-ng."
}

texign_status() {
  local missing
  if [ ! -e "$TEXIGN_SOURCE_FILE" ]; then
    row texign "not set up" "PDF export of notes; 'texign install' adds TeX Live (several GB)"
    return 0
  fi
  missing="$(texign_missing)"
  if [ -n "$missing" ]; then
    row texign problem "Curodav's Texign, missing: $(echo $missing)"
  else
    row texign installed "Curodav's Texign, every tool there; it updates with Curodav"
  fi
}

# Texign goes; TeX Live stays, since it is a large download other programs may use.
texign_remove() {
  require_root
  if [ ! -e "$TEXIGN_SOURCE_FILE" ] && [ ! -d "$TEXIGN_BASE" ]; then log "Texign is not set up; nothing to do."; return 0; fi
  rm -rf "$TEXIGN_BASE"
  rm -f "$TEXIGN_SOURCE_FILE"
  unset_env_var CC_TEXIGN_DIR
  restart_app
  log "PDF export is off. TeX Live stays; to free its space:"
  log "    sudo apt-get remove ${TEXIGN_PACKAGES[*]}"
}
