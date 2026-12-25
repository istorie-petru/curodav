# curodav-ctl, common part: the layout, the messages and the small helpers every other part uses.
# Sourced by scripts/curodav-ctl, never run on its own.
# release files must stay readable by the app user on hosts with a strict root umask
umask 022

APP_NAME="curodav"
APP_USER="curodav"
GIT_BRANCH="main"
TARGET_PORT=8000
# 2026-09-17 (design-system unification pass, deploy alignment with
# sibling app Pineart's artboard-ctl, which already checks /api/health):
# was "/", which happened to work (any 2xx counts) but isn't a real
# liveness signal -- a half-broken app can still render a page shell at
# "/". src/main.py now exposes a dedicated GET /health for this.
HEALTH_PATH="/health"
KEEP_RELEASES=5
UV_INSTALL_DIR="/usr/local/bin"
INSTALLED_CTL="/usr/local/bin/${APP_NAME}-ctl"
INSTALLED_UPDATE="/usr/local/bin/${APP_NAME}-update"

BASE_DIR="/srv/${APP_NAME}"
RELEASES_DIR="${BASE_DIR}/releases"
SHARED_DIR="${BASE_DIR}/shared"
DATA_DIR="${SHARED_DIR}/data"
CURRENT_LINK="${BASE_DIR}/current"
PREVIOUS_LINK="${BASE_DIR}/previous"
DB_FILE="${DATA_DIR}/cache.sqlite"
BACKUP_DIR="${DATA_DIR}/backups"
# "<snapshot file>|<release dir it was taken for>": which data snapshot belongs to the release that is current
SNAPSHOT_FILE="${SHARED_DIR}/last_update_snapshot"
KEEP_SNAPSHOTS=5
LOCK_FILE="/run/lock/${APP_NAME}-ctl.lock"
# free space an update needs beyond two copies of the database, in KB
MIN_FREE_KB=1048576
ENV_FILE="${SHARED_DIR}/.env"
REPO_URL_FILE="${SHARED_DIR}/repo_url"
UNIT_FILE="/etc/systemd/system/${APP_NAME}.service"
# Read-aloud voices ('voice install'): Piper in its own venv and service, listening on this machine only.
PIPER_DIR="${BASE_DIR}/piper"
PIPER_VOICES_DIR="${SHARED_DIR}/voices"
PIPER_PORT=5150
PIPER_VERSION="${CURODAV_PIPER_VERSION:-1.9.2}"  # piper-tts, pinned (voice install)
PIPER_UNIT_FILE="/etc/systemd/system/${APP_NAME}-piper.service"

# Texign ('texign install'): Curodav carries its own Texign in every release (texign/ beside webapp/); the standalone repository is archived.
# The marker file says Texign is on here and holds the fingerprint of the Texign last test-built. TEXIGN_BASE held the old separate clones.
TEXIGN_BASE="${BASE_DIR}/texign"
TEXIGN_SOURCE_FILE="${SHARED_DIR}/texign_source"
TEXIGN_PACKAGES=(texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-luatex texlive-bibtex-extra
  texlive-binaries texlive-fonts-extra texlive-pictures texlive-plain-generic texlive-lang-european texlive-lang-french biber default-jre-headless pandoc)
TEXIGN_COMMANDS=(lualatex biber bib2gls upmendex java pandoc)
TEXIGN_FILES=(biblatex-chicago.sty footnotehyper.sty xltabular.sty tracklang.sty hyph-ro.tex IBMPlexSerif-Regular.otf IBMPlexSans-Regular.otf
  IBMPlexSansCondensed-Regular.otf IBMPlexMono-Regular.otf IBMPlexMath-Regular.otf)
# An older TeX Live (Debian 12's) predates IBM Plex Math; where the packages lack it, that one font comes from IBM's own release (SIL Open Font License), pinned.
PLEX_MATH_URL="https://github.com/IBM/plex/releases/download/%40ibm%2Fplex-math%401.1.0/ibm-plex-math.zip"
PLEX_MATH_SHA256="d85ed404394ced3a79a519af24611acdee9cc0483363c07cd5ac0656c06db42a"
PLEX_MATH_DIR="/usr/local/share/texmf/fonts/opentype/ibm/plex"

# The public side ('network setup', 'apps add'): DOMAIN_APP, TUNNEL_NAME, PROXY_MODE, EXTRA_DOMAINS.
DEPLOY_ENV_FILE="${SHARED_DIR}/deploy.env"
NGINX_PORT=8080
NGINX_SITE="/etc/nginx/sites-available/${APP_NAME}"
CLOUDFLARED_CONFIG="/etc/cloudflared/config.yml"
# Where an old Radicale (retired in 5.4.1, see radicale.sh) kept its data.
RADICALE_BASE="/srv/radicale"
LIBRARY_DEFAULT="/srv/${APP_NAME}-library"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
# plain text when the output goes to a file or a pipe
if [ ! -t 1 ]; then RED=''; GREEN=''; YELLOW=''; NC=''; fi
log()  { echo -e "${GREEN}==>${NC} $*"; }
warn() { echo -e "${YELLOW}==>${NC} $*"; }
err()  { echo -e "${RED}==>${NC} $*" >&2; }

# Debian 13 (trixie) is the oldest release supported. An older Debian stops here unless CURODAV_ALLOW_OLD_OS=1; other systems get a warning.
check_os() {
  local id="" version="" name=""
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    id="$(. /etc/os-release; echo "${ID:-}")"; version="$(. /etc/os-release; echo "${VERSION_ID:-}")"; name="$(. /etc/os-release; echo "${PRETTY_NAME:-}")"
  fi
  if [ "$id" = "debian" ] && [ "${version%%.*}" -lt 13 ] 2>/dev/null; then
    if [ "${CURODAV_ALLOW_OLD_OS:-}" = "1" ]; then
      warn "${name} is older than Debian 13, the minimum supported; going on because CURODAV_ALLOW_OLD_OS=1."
    else
      err "${name} is too old: Curodav needs Debian 13 (trixie) or newer. Upgrade the host, or set CURODAV_ALLOW_OLD_OS=1 to try anyway, unsupported."
      exit 1
    fi
  elif [ "$id" != "debian" ]; then
    warn "${name:-This system} is not Debian; Curodav is tested on Debian 13 only, so some steps may need doing by hand."
  fi
}

require_root() {
  check_os
  if [ "$(id -u)" -ne 0 ]; then
    err "curodav-ctl must run as root (sudo)."
    exit 1
  fi
}

prompt_default() {
  local prompt="$1" default="$2" reply
  if [ -n "$default" ]; then
    read -r -p "    ${prompt} [${default}]: " reply
    echo "${reply:-$default}"
  else
    read -r -p "    ${prompt}: " reply
    echo "$reply"
  fi
}

looks_like_hostname() {
  [[ "$1" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$ ]]
}

# Uncomments/sets a KEY=VALUE line in ENV_FILE, or appends it if absent.
set_env_var() {
  local key="$1" value="$2" tmp
  if [ ! -f "$ENV_FILE" ]; then
    warn "${ENV_FILE} doesn't exist yet -- skipping ${key} (run 'curodav-ctl install' first)."
    return 1
  fi
  local escaped
  escaped="$(printf '%s' "$value" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
  tmp="$(mktemp)"
  # ENVIRON (not awk -v) so backslashes in $value aren't re-interpreted.
  # Only the first matching KEY= line is rewritten; any further duplicate is dropped.
  SETENV_KEY="$key" SETENV_VALUE="$escaped" awk '
    BEGIN { k = ENVIRON["SETENV_KEY"]; v = ENVIRON["SETENV_VALUE"]; found = 0 }
    {
      line = $0
      sub(/^#[ \t]*/, "", line)
      if (line ~ ("^" k "=")) {
        if (!found) { print k "=\"" v "\""; found = 1 }
      } else {
        print $0
      }
    }
    END { if (!found) print k "=\"" v "\"" }
  ' "$ENV_FILE" > "$tmp"
  chown --reference="$ENV_FILE" "$tmp"
  chmod --reference="$ENV_FILE" "$tmp"
  mv "$tmp" "$ENV_FILE"
}

# not "list-unit-files | grep -q": under pipefail the early exit of grep can read as "no such unit"
has_unit() {
  grep -q "^$1\.service" <<<"$(systemctl list-unit-files 2>/dev/null)"
}

# A KEY's value in a KEY=VALUE file (the app's .env or deploy.env), quotes taken off; empty when the file or the key is missing.
file_var() {
  local file="$1" key="$2"
  [ -r "$file" ] || return 0
  grep -E "^${key}=" "$file" | tail -n1 | cut -d= -f2- | sed -e 's/^"\(.*\)"$/\1/' || true
}

env_var() { file_var "$ENV_FILE" "$1"; }
deploy_var() { file_var "$DEPLOY_ENV_FILE" "$1"; }

# Takes KEY out of the app's .env (the app falls back to its default). Missing file or key: nothing to do.
unset_env_var() {
  local key="$1" tmp
  [ -f "$ENV_FILE" ] && grep -qE "^${key}=" "$ENV_FILE" || return 0
  tmp="$(mktemp)"
  grep -vE "^${key}=" "$ENV_FILE" > "$tmp" || true
  chown --reference="$ENV_FILE" "$tmp"
  chmod --reference="$ENV_FILE" "$tmp"
  mv "$tmp" "$ENV_FILE"
}

# Sets KEY=VALUE in deploy.env, which only root writes (0600). The other lines, also ones added by hand, are kept.
deploy_set() {
  local key="$1" value="$2" tmp
  if [ -e "$DEPLOY_ENV_FILE" ] && ! trusted_file "$DEPLOY_ENV_FILE"; then
    err "${DEPLOY_ENV_FILE} does not belong to root; check its contents, then 'chown root:root' it."
    exit 1
  fi
  tmp="$(mktemp)"
  { [ -f "$DEPLOY_ENV_FILE" ] && grep -vE "^${key}=" "$DEPLOY_ENV_FILE" || echo "# The public side of curodav, written by curodav-ctl."; } > "$tmp" || true
  printf '%s="%s"\n' "$key" "$value" >> "$tmp"
  chmod 0600 "$tmp"
  mv "$tmp" "$DEPLOY_ENV_FILE"
}

# Restarts the app, when it is installed, so a changed .env applies. Logins survive a restart.
restart_app() {
  if has_unit "${APP_NAME}"; then
    systemctl restart "${APP_NAME}.service"
  fi
}

need_env_file() {
  if [ ! -f "$ENV_FILE" ]; then
    err "${ENV_FILE} not found -- run 'sudo curodav-ctl install' first."
    exit 1
  fi
}

# "running", "stopped" or "none" for a systemd unit.
unit_state() {
  has_unit "$1" || { echo none; return 0; }
  if systemctl is-active --quiet "$1.service"; then echo running; else echo stopped; fi
}

# The HTTP status of a GET, 000 when nothing answers.
http_code() {
  curl -s -o /dev/null -w '%{http_code}' --max-time "${2:-5}" "$1" 2>/dev/null || true
}


detect_repo_url_from_self() {
  local script_dir
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if git -C "$script_dir" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$script_dir" remote get-url origin 2>/dev/null || true
  fi
}

resolve_repo_url_for_install() {
  if [ -n "${CURODAV_REPO_URL:-}" ]; then
    echo "$CURODAV_REPO_URL"
    return
  fi
  local detected
  detected="$(detect_repo_url_from_self)"
  if [ -n "$detected" ]; then
    echo "$detected"
    return
  fi
  err "Could not determine the app repo's URL."
  err "Run this from inside a git clone of the app repo, e.g.:"
  err "    git clone <repo-url> /tmp/bootstrap && sudo /tmp/bootstrap/scripts/curodav-ctl install"
  err "or set it explicitly:"
  err "    sudo CURODAV_REPO_URL=<repo-url> -E curodav-ctl install"
  exit 1
}

# Files root acts on live in a folder the app user can write to (sticky), so only root's own are believed.
trusted_file() {
  [ -f "$1" ] && [ ! -L "$1" ] && [ "$(stat -c %u "$1")" = "0" ]
}

load_repo_url() {
  if [ -n "${CURODAV_REPO_URL:-}" ]; then
    echo "$CURODAV_REPO_URL"
    return
  fi
  if trusted_file "$REPO_URL_FILE"; then
    cat "$REPO_URL_FILE"
    return
  fi
  if [ -e "$REPO_URL_FILE" ]; then
    err "${REPO_URL_FILE} does not belong to root, so it is not believed. If it names the right repository:"
    err "    sudo chown root:root ${REPO_URL_FILE}"
  else
    err "${REPO_URL_FILE} not found -- has 'install' been run yet?"
  fi
  exit 1
}

ensure_user() {
  if ! id -u "$APP_USER" >/dev/null 2>&1; then
    log "Creating system user '$APP_USER'..."
    useradd --system --home-dir "$SHARED_DIR" --shell /usr/sbin/nologin "$APP_USER"
  fi
}

# The app user owns its data; the code and the files root acts on are root's. Hosts installed before 5.3.1 are moved over once.
secure_layout() {
  [ -d "$SHARED_DIR" ] || return 0
  local f
  # not yet sticky, whoever owns it: a folder already root's would otherwise keep files nobody believes
  if [ ! -k "$SHARED_DIR" ]; then
    log "Making the release folders and the installer's own files root-owned..."
    for f in "$REPO_URL_FILE" "$DEPLOY_ENV_FILE" "${SHARED_DIR}/texign_source" "$SNAPSHOT_FILE"; do
      if [ -f "$f" ] && [ ! -L "$f" ]; then chown root:root "$f"; fi
    done
  fi
  # the app rewrites .env by renaming over it, which a sticky folder allows only to the file's owner
  if [ -f "$ENV_FILE" ] && [ ! -L "$ENV_FILE" ]; then chown "$APP_USER":"$APP_USER" "$ENV_FILE"; fi
  chown root:"$APP_USER" "$SHARED_DIR"
  chmod 1775 "$SHARED_DIR"
  if [ -d "$RELEASES_DIR" ]; then
    chown -R -h root:root "$RELEASES_DIR"
    # releases made before 5.3.1 are closed to everyone but their owner, which was the app user
    chmod 0755 "$BASE_DIR" "$RELEASES_DIR"
    find "$RELEASES_DIR" -mindepth 1 -maxdepth 1 -type d -exec chmod 0755 {} +
  fi
  if [ -d "$PIPER_DIR" ]; then chown -R -h root:root "$PIPER_DIR"; fi
}

ensure_dirs() {
  log "Creating directory layout under ${BASE_DIR}..."
  install -d -m 0755 "$BASE_DIR" "$RELEASES_DIR"
  [ -d "$SHARED_DIR" ] || install -d -m 1775 -o root -g "$APP_USER" "$SHARED_DIR"
  local dir
  # an existing folder (or a link to another disk) is left as it is
  for dir in "$DATA_DIR" "$BACKUP_DIR"; do
    [ -e "$dir" ] || install -d -o "$APP_USER" -g "$APP_USER" "$dir"
  done
  secure_layout
}

take_lock() {
  exec 9>"$LOCK_FILE"
  if ! flock -n 9; then
    err "Another curodav-ctl update or revert is running."
    exit 1
  fi
}

ensure_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    log "Installing uv (system-wide, ${UV_INSTALL_DIR})..."
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$UV_INSTALL_DIR" sh
  fi
}

# What install and update themselves run. Without these nothing can be deployed, so a failure stops.
missing_base_tools() {
  local c
  for c in git curl rsync openssl python3; do
    command -v "$c" >/dev/null 2>&1 || echo "$c"
  done
  [ -f /etc/ssl/certs/ca-certificates.crt ] || echo ca-certificates
  # A package with no ready-made build for this Python is compiled on the server (cutlet's mojimoji on 3.13, 5.7.1): that needs
  # a C++ compiler and Python's headers.
  command -v g++ >/dev/null 2>&1 || echo g++
  if command -v python3 >/dev/null 2>&1 && ! python3 -c 'import os, sys, sysconfig; sys.exit(not os.path.exists(os.path.join(sysconfig.get_paths()["include"], "Python.h")))' 2>/dev/null; then
    echo python3-dev
  fi
}

ensure_base_tools() {
  local missing
  missing="$(missing_base_tools)"
  [ -z "$missing" ] && return 0
  if ! command -v apt-get >/dev/null 2>&1; then
    err "Install these by hand first: $(echo $missing)"
    exit 1
  fi
  log "Installing $(echo $missing)..."
  apt-get update -qq || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $missing
}

ocr_langs() {
  [ -r "$ENV_FILE" ] || return 0
  grep -E '^CC_OCR_LANGS=' "$ENV_FILE" | tail -n1 | cut -d= -f2- | tr -d '"' | tr -cd 'a-z+_' || true
}

# Debian packages of the tools the app shells out to that are not on this host, one per line: Calibre's ebook-convert (Word,
# OpenDocument, RTF and text books to EPUB), LibreOffice Writer (an old .doc first becomes a .docx), poppler's pdftotext
# (searching PDFs), ocrmypdf with tesseract and the languages of CC_OCR_LANGS, espeak-ng (reading aloud), Syncthing (brings
# music and books from the user's computer), ffmpeg with ffprobe (Sound's videos), Chromaprint's fpcalc (songs recognised by
# their sound) and restic (backups that keep only differences).
missing_book_tools() {
  command -v ebook-convert >/dev/null 2>&1 || echo calibre
  command -v soffice >/dev/null 2>&1 || command -v libreoffice >/dev/null 2>&1 || echo libreoffice-writer
  command -v pdftotext >/dev/null 2>&1 || echo poppler-utils
  command -v ocrmypdf >/dev/null 2>&1 || echo ocrmypdf
  command -v tesseract >/dev/null 2>&1 || printf '%s\n' tesseract-ocr tesseract-ocr-eng
  command -v espeak-ng >/dev/null 2>&1 || echo espeak-ng
  command -v syncthing >/dev/null 2>&1 || echo syncthing
  { command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; } || echo ffmpeg
  command -v fpcalc >/dev/null 2>&1 || echo libchromaprint-tools
  command -v restic >/dev/null 2>&1 || echo restic
  if command -v tesseract >/dev/null 2>&1; then
    local code have
    have="$(tesseract --list-langs 2>/dev/null || true)"
    for code in $(ocr_langs | tr '+' ' '); do
      grep -qx "$code" <<<"$have" || echo "tesseract-ocr-${code//_/-}"
    done
  fi
}

# Installs the missing ones and checks again. A failure only warns, so an update never stops on it.
ensure_book_tools() {
  local missing package
  missing="$(missing_book_tools)"
  [ -z "$missing" ] && return 0
  if ! command -v apt-get >/dev/null 2>&1; then
    warn "Books in Word, OpenDocument or RTF form and PDF search need these installed by hand: $(echo $missing)"
    return 0
  fi
  log "Installing $(echo $missing) for the book reader (Calibre and LibreOffice are large downloads)..."
  apt-get update -qq || true
  if ! DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $missing; then
    # one at a time, so a package this release does not have cannot hold back the others
    for package in $missing; do
      DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$package" || true
    done
  fi
  missing="$(missing_book_tools)"
  if [ -n "$missing" ]; then
    warn "Still missing: $(echo $missing). The features that need them stay off until they are installed."
  fi
}

atomic_symlink() {
  local target="$1" link="$2" tmp
  tmp="$(mktemp -u "${link}.XXXXXX")"
  ln -s "$target" "$tmp"
  mv -T "$tmp" "$link"
}


# One line of 'status': the part, its state and a detail. Problems show in yellow.
row() {
  local color="$GREEN"
  case "$2" in
    problem | missing | stopped | "?") color="$YELLOW" ;;
    "not set up" | off | "no host") color="$NC" ;;
  esac
  printf "  %-10s ${color}%-11s${NC} %s\n" "$1" "$2" "${3:-}"
}

# The deploy/ folder with the network installers: the running release's, else the one beside this script.
deploy_dir() {
  local release
  release="$(readlink -f "$CURRENT_LINK" 2>/dev/null || true)"
  if [ -n "$release" ] && [ -d "${release}/deploy" ]; then
    echo "${release}/deploy"
  elif [ -d "$(dirname "$(dirname "$CTL_PARTS")")/deploy" ]; then
    echo "$(dirname "$(dirname "$CTL_PARTS")")/deploy"
  else
    err "No deploy/ folder found -- run 'sudo curodav-ctl install' first."
    exit 1
  fi
}

yes_no() { [[ "$1" =~ ^[Yy]([Ee][Ss])?$ ]]; }
