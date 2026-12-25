# shellcheck shell=bash
# The host under Curodav, for a server that runs a year with nobody looking: security updates (and cloudflared's, which Cloudflare
# supports for one year), the clock, and the watchdog that restarts Curodav when it stops answering or a background job of it stops.
#
#   system status               automatic updates, the clock, the watchdog, the disk
#   system autoupdate on|off    Debian's security updates and cloudflared's, installed by themselves each day; never a reboot
#   system watchdog             one look (the curodav-watchdog timer runs it every 5 minutes)

WATCHDOG_UNIT="${APP_NAME}-watchdog"
WATCHDOG_STATE="/var/lib/${APP_NAME}-watchdog"
WATCHDOG_MISSES=3                 # looks in a row without a good answer before a restart (15 minutes)
WATCHDOG_JOB_RESTART_HOURS=6      # a stopped background job restarts the app at most this often; a frozen app always
UNATTENDED_CONF="/etc/apt/apt.conf.d/52${APP_NAME}-unattended"
PIPER_DROPIN="/etc/systemd/system/${APP_NAME}-piper.service.d/backoff.conf"

system_usage() {
  err "Usage: curodav-ctl system status | autoupdate on|off | watchdog"
}

# Written on every install and update: the timer that looks at the app every 5 minutes, and a restart policy for the read-aloud
# voices that waits longer after each crash (up to an hour) instead of starting again every 3 seconds for ever.
install_watchdog() {
  install -d -m 0755 "$WATCHDOG_STATE"
  cat > "/etc/systemd/system/${WATCHDOG_UNIT}.service" <<EOF
# ${WATCHDOG_UNIT} -- managed by curodav-ctl: restarts ${APP_NAME} when it stops answering or one of its background jobs stopped.
[Unit]
Description=Curodav watchdog (one look)
After=${APP_NAME}.service

[Service]
Type=oneshot
ExecStart=${INSTALLED_CTL} system watchdog
EOF
  cat > "/etc/systemd/system/${WATCHDOG_UNIT}.timer" <<EOF
# ${WATCHDOG_UNIT} -- managed by curodav-ctl.
[Unit]
Description=Curodav watchdog, every 5 minutes

[Timer]
OnBootSec=10min
OnUnitActiveSec=5min
AccuracySec=30s

[Install]
WantedBy=timers.target
EOF
  if has_unit "${APP_NAME}-piper"; then
    install -d -m 0755 "$(dirname "$PIPER_DROPIN")"
    cat > "$PIPER_DROPIN" <<EOF
# managed by curodav-ctl: a voice service that keeps failing waits longer each time (5 s up to an hour) and is never given up.
[Unit]
StartLimitIntervalSec=0

[Service]
Restart=on-failure
RestartSec=5
RestartSteps=10
RestartMaxDelaySec=1h
EOF
  fi
  systemctl daemon-reload
  systemctl enable --now "${WATCHDOG_UNIT}.timer" >/dev/null 2>&1 || warn "The watchdog timer could not be switched on."
}

remove_watchdog() {
  systemctl disable --now "${WATCHDOG_UNIT}.timer" 2>/dev/null || true
  rm -f "/etc/systemd/system/${WATCHDOG_UNIT}.service" "/etc/systemd/system/${WATCHDOG_UNIT}.timer"
  rm -rf "$WATCHDOG_STATE"
  systemctl daemon-reload
}

# One look. It does nothing while the app is stopped on purpose, while an update or revert holds the lock, or in the first minutes
# after a start; otherwise three looks in a row with no answer (frozen) or with a stopped job (503) restart it.
system_watchdog() {
  local misses=0 code since now last_job=0 kind
  require_root
  [ -L "$CURRENT_LINK" ] || return 0
  install -d -m 0755 "$WATCHDOG_STATE"
  systemctl is-active --quiet "${APP_NAME}.service" || { echo 0 > "${WATCHDOG_STATE}/misses"; return 0; }
  if [ -e "$LOCK_FILE" ] && ! flock -n "$LOCK_FILE" true 2>/dev/null; then return 0; fi
  since="$(systemctl show -p ActiveEnterTimestampMonotonic --value "${APP_NAME}.service" 2>/dev/null || echo 0)"
  now="$(awk '{printf "%d", $1 * 1000000}' /proc/uptime)"
  if [ "${since:-0}" -gt 0 ] && [ $(( (now - since) / 1000000 )) -lt 300 ]; then return 0; fi
  [ -f "${WATCHDOG_STATE}/misses" ] && misses="$(cat "${WATCHDOG_STATE}/misses" 2>/dev/null || echo 0)"
  [ -f "${WATCHDOG_STATE}/last-job-restart" ] && last_job="$(cat "${WATCHDOG_STATE}/last-job-restart" 2>/dev/null || echo 0)"
  code="$(http_code "http://127.0.0.1:${TARGET_PORT}${HEALTH_PATH}?deep=1" 30)"
  case "$code" in
    200) echo 0 > "${WATCHDOG_STATE}/misses"; return 0 ;;
    503) kind=job ;;
    *) kind=frozen ;;
  esac
  misses=$((misses + 1))
  echo "$misses" > "${WATCHDOG_STATE}/misses"
  logger -t "${WATCHDOG_UNIT}" "Look ${misses} of ${WATCHDOG_MISSES} failed (${kind}, HTTP ${code})"
  [ "$misses" -ge "$WATCHDOG_MISSES" ] || return 0
  if [ "$kind" = job ] && [ $(( $(date +%s) - last_job )) -lt $((WATCHDOG_JOB_RESTART_HOURS * 3600)) ]; then
    logger -t "${WATCHDOG_UNIT}" "A background job of ${APP_NAME} stopped, but it was restarted for that less than ${WATCHDOG_JOB_RESTART_HOURS} hours ago; waiting"
    return 0
  fi
  [ "$kind" = job ] && date +%s > "${WATCHDOG_STATE}/last-job-restart"
  echo 0 > "${WATCHDOG_STATE}/misses"
  logger -t "${WATCHDOG_UNIT}" "Restarting ${APP_NAME} (${kind}); sign-ins stay valid"
  date -Is > "${WATCHDOG_STATE}/last-restart"
  systemctl restart "${APP_NAME}.service"
}

cloudflared_origin() {
  # unattended-upgrades names a repository by its origin and suite; Cloudflare's apt repository says them in its Release file
  local release
  release="$(ls /var/lib/apt/lists/pkg.cloudflare.com_cloudflared_dists_*_Release 2>/dev/null | head -n1)"
  [ -n "$release" ] || return 1
  sed -n 's/^Origin: //p' "$release" | head -n1
}

system_autoupdate() {
  local mode="${1:-}" origin
  case "$mode" in
    on | off) ;;
    *) err "Usage: curodav-ctl system autoupdate on | off"; exit 2 ;;
  esac
  require_root
  if [ "$mode" = off ]; then
    rm -f "$UNATTENDED_CONF"
    log "Automatic updates are off (Debian's own settings, if any, stay as they were)."
    return 0
  fi
  if ! dpkg -s unattended-upgrades >/dev/null 2>&1; then
    log "Installing unattended-upgrades..."
    apt-get update -qq || true
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends unattended-upgrades || { err "unattended-upgrades could not be installed."; exit 1; }
  fi
  origin="$(cloudflared_origin || true)"
  {
    echo "// managed by curodav-ctl ('system autoupdate'): security updates and cloudflared, every day, never a reboot."
    echo 'APT::Periodic::Update-Package-Lists "1";'
    echo 'APT::Periodic::Unattended-Upgrade "1";'
    echo 'APT::Periodic::AutocleanInterval "7";'
    echo 'Unattended-Upgrade::Origins-Pattern {'
    echo '  "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";'
    [ -n "$origin" ] && echo "  \"origin=${origin}\";"
    echo '};'
    echo 'Unattended-Upgrade::Automatic-Reboot "false";'
    echo 'Unattended-Upgrade::Remove-Unused-Dependencies "true";'
    echo 'Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";'
  } > "$UNATTENDED_CONF"
  chmod 0644 "$UNATTENDED_CONF"
  systemctl enable --now apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true
  if unattended-upgrade --dry-run >/dev/null 2>&1; then
    log "Automatic updates are on: Debian security updates${origin:+ and cloudflared (${origin})}, daily; the server is never rebooted by them."
  else
    warn "unattended-upgrade --dry-run reported a problem; see 'sudo unattended-upgrade --dry-run -d'."
  fi
  [ -n "$origin" ] || { has_unit cloudflared && warn "cloudflared's repository was not found in apt's lists, so cloudflared is not included; run 'sudo apt-get update' and this again."; }
}

system_status() {
  local synced zone free pct last
  if [ -f "$UNATTENDED_CONF" ]; then
    if has_unit cloudflared && ! grep -qi 'cloudflare' "$UNATTENDED_CONF"; then
      row updates problem "security updates on, but not cloudflared's; 'sudo curodav-ctl system autoupdate on' again"
    else
      row updates running "security updates$(grep -qi cloudflare "$UNATTENDED_CONF" && echo " and cloudflared") install by themselves daily"
    fi
  else
    row updates off "nothing updates by itself; cloudflared older than a year may stop: 'sudo curodav-ctl system autoupdate on'"
  fi
  synced="$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo "")"
  zone="$(timedatectl show -p Timezone --value 2>/dev/null || echo "")"
  case "$synced" in
    yes) row clock running "synchronised, $(date '+%Y-%m-%d %H:%M') ${zone}" ;;
    no) row clock problem "not synchronised (reminders and two-step codes need the right time); 'sudo timedatectl set-ntp true'" ;;
    *) row clock "?" "timedatectl does not say" ;;
  esac
  if systemctl is-active --quiet "${WATCHDOG_UNIT}.timer" 2>/dev/null; then
    last="$(cat "${WATCHDOG_STATE}/last-restart" 2>/dev/null || true)"
    row watchdog running "looks every 5 minutes${last:+; last restart ${last}}"
  else
    row watchdog off "'sudo curodav-ctl update' sets it up"
  fi
  if [ -d "$SHARED_DIR" ]; then
    free="$(df -h --output=avail "$SHARED_DIR" | tail -n1 | tr -d ' ')"
    pct="$(df --output=pcent "$SHARED_DIR" | tail -n1 | tr -d ' %')"
    if [ "${pct:-0}" -ge 90 ]; then row disk problem "${free} free (${pct}% used)"; else row disk running "${free} free (${pct}% used)"; fi
  fi
}
