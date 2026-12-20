# curodav-ctl, network part: reaching Curodav from outside (nginx on 127.0.0.1:8080, a Cloudflare Tunnel or your own proxy)
# and the firewall. The separate web apps have their own part and only lean on this one.
# Sourced by scripts/curodav-ctl, never run on its own.

network_usage() {
  err "Usage: curodav-ctl network setup [--domain=HOST] [--proxy=cloudflare|manual] [--reconfigure] | status | remove"
  exit 2
}

# DOMAIN_APP, TUNNEL_NAME and PROXY_MODE in deploy.env: given as options, kept from the last run, or asked once.
network_collect() {
  local domain="$1" proxy="$2" reconfigure="$3" tunnel
  if [ -e "$DEPLOY_ENV_FILE" ] && ! trusted_file "$DEPLOY_ENV_FILE"; then
    err "${DEPLOY_ENV_FILE} does not belong to root; check its contents, then 'chown root:root' it."
    exit 1
  fi
  [ -n "$proxy" ] || proxy="$(deploy_var PROXY_MODE)"
  [ -n "$proxy" ] || proxy=cloudflare
  if [ -z "$domain" ]; then
    domain="$(deploy_var DOMAIN_APP)"
    if [ -z "$domain" ] || [ "$reconfigure" -eq 1 ]; then
      while true; do
        domain="$(prompt_default "Public hostname, for example curodav.example.com" "$domain")"
        looks_like_hostname "$domain" && break
        warn "That does not look like a hostname -- try again."
      done
    else
      log "Reusing ${DEPLOY_ENV_FILE}: ${domain} through ${proxy} (--reconfigure to change it)."
    fi
  fi
  looks_like_hostname "$domain" || { err "'${domain}' is not a hostname."; exit 2; }
  tunnel="$(deploy_var TUNNEL_NAME)"
  if [ "$proxy" = cloudflare ] && { [ -z "$tunnel" ] || [ "$reconfigure" -eq 1 ]; }; then
    tunnel="$(prompt_default "Cloudflare Tunnel name" "${tunnel:-$APP_NAME}")"
  fi
  deploy_set DOMAIN_APP "$domain"
  deploy_set PROXY_MODE "$proxy"
  deploy_set TUNNEL_NAME "${tunnel:-$APP_NAME}"
  grep -q '^EXTRA_DOMAINS=' "$DEPLOY_ENV_FILE" || deploy_set EXTRA_DOMAINS ""
}

# The tunnel's routes follow deploy.env: DOMAIN_APP and every host of EXTRA_DOMAINS. Re-run after 'apps add' or 'apps remove'.
network_route() {
  local deploy
  deploy="$(deploy_dir)"
  if [ "$(deploy_var PROXY_MODE)" = manual ]; then
    log "Your own proxy: point $(echo "$(deploy_var DOMAIN_APP) $(deploy_var EXTRA_DOMAINS)") at http://127.0.0.1:${NGINX_PORT}, with TLS on your side."
    return 0
  fi
  log "Setting up the Cloudflare Tunnel (the first time it waits for a browser login)..."
  DEPLOY_ENV_FILE="$DEPLOY_ENV_FILE" bash "${deploy}/cloudflared/install-cloudflared.sh"
}

network_setup() {
  local domain="" proxy="" reconfigure=0 arg deploy
  for arg in "$@"; do
    case "$arg" in
      --domain=?*) domain="${arg#--domain=}" ;;
      --proxy=cloudflare | --proxy=manual) proxy="${arg#--proxy=}" ;;
      --reconfigure) reconfigure=1 ;;
      *) network_usage ;;
    esac
  done
  require_root
  deploy="$(deploy_dir)"
  # a host set up before this curodav-ctl: what is there is written down first, so the rewrite keeps it
  [ -e "$ADOPT_MARKER" ] || adopt_host
  network_collect "$domain" "$proxy" "$reconfigure"
  firewall_setup
  log "Installing nginx on 127.0.0.1:${NGINX_PORT}, in front of Curodav..."
  bash "${deploy}/nginx/install-nginx.sh"
  network_route
  log "Curodav is at https://$(deploy_var DOMAIN_APP)/ once DNS has caught up. 'curodav-ctl apps add sound sound.<your domain>' adds a web app."
  network_status
}

network_status() {
  local domain proxy code state
  if [ -f "$DEPLOY_ENV_FILE" ] && [ ! -r "$DEPLOY_ENV_FILE" ]; then
    row network "?" "run with sudo to see"
    return 0
  fi
  domain="$(deploy_var DOMAIN_APP)"
  proxy="$(deploy_var PROXY_MODE)"
  if [ -z "$domain" ]; then
    row network "not set up" "reachable on this network only; 'network setup' reaches it from outside"
    return 0
  fi
  state="$(unit_state nginx | sed 's/^none$/not installed/')"
  code="$(http_code "http://127.0.0.1:${NGINX_PORT}${HEALTH_PATH}")"
  if [ "$state" = running ] && [ "$code" = 200 ]; then row nginx running "127.0.0.1:${NGINX_PORT} answers"
  else row nginx problem "${state}, 127.0.0.1:${NGINX_PORT} gives HTTP ${code}; 'curodav-ctl logs network'"; fi
  if [ "${proxy:-cloudflare}" = cloudflare ]; then
    state="$(unit_state cloudflared | sed 's/^none$/not installed/')"
    if [ "$state" = running ]; then row tunnel running "$(deploy_var TUNNEL_NAME)"; else row tunnel problem "cloudflared is ${state}"; fi
  else
    row proxy manual "your own proxy, pointed at 127.0.0.1:${NGINX_PORT}"
  fi
  code="$(http_code "https://${domain}${HEALTH_PATH}" 10)"
  if [ "$code" = 200 ]; then row public running "https://${domain}/"; else row public problem "https://${domain}/ gives HTTP ${code}"; fi
  tls_check "$domain"
}

# The certificate the public address shows (days left) and whether it still accepts TLS 1.0 or 1.1. Read only: it opens a
# few connections to the address, as any browser would. OpenSSL refuses the old versions itself unless asked with
# SECLEVEL=0, so a "refused" here means the server refused them.
tls_check() {
  local host="$1" end now days old="" v
  if ! command -v openssl >/dev/null 2>&1; then row tls "?" "openssl is not installed"; return 0; fi
  end="$(timeout 10 openssl s_client -connect "${host}:443" -servername "$host" </dev/null 2>/dev/null \
    | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)"
  if [ -z "$end" ]; then row tls problem "no certificate answered on ${host}:443"; return 0; fi
  now="$(date +%s)"
  days=$(( ($(date -d "$end" +%s) - now) / 86400 ))
  for v in "tls1 TLS 1.0" "tls1_1 TLS 1.1"; do
    if timeout 10 openssl s_client -connect "${host}:443" -servername "$host" "-${v%% *}" -cipher 'DEFAULT@SECLEVEL=0' </dev/null >/dev/null 2>&1; then
      old="${old:+$old and }${v#* }"
    fi
  done
  if [ "$days" -lt 14 ]; then row tls problem "certificate ends in ${days} days (${end})"
  elif [ -n "$old" ]; then row tls problem "certificate good for ${days} days, but ${old} is still accepted; turn it off at your proxy"
  else row tls running "certificate good for ${days} days; TLS 1.0 and 1.1 refused"; fi
}

network_remove() {
  require_root
  if [ ! -f "$NGINX_SITE" ] && ! has_unit cloudflared; then log "The network side is not set up; nothing to do."; return 0; fi
  warn "Curodav and its web apps will no longer be reachable from outside; this network keeps working."
  read -r -p "Type 'yes' to confirm: " confirm
  [ "$confirm" = yes ] || { err "Aborted."; exit 1; }
  if has_unit cloudflared; then
    systemctl disable --now cloudflared.service 2>/dev/null || true
    rm -f /etc/systemd/system/cloudflared.service
    systemctl daemon-reload
  fi
  rm -f /etc/nginx/sites-enabled/"${APP_NAME}" "$NGINX_SITE" /etc/nginx/conf.d/"${APP_NAME}"-ratelimit.conf
  if has_unit nginx; then systemctl reload nginx 2>/dev/null || true; fi
  log "Removed. ${DEPLOY_ENV_FILE} is kept, so 'network setup' brings the same names back; the firewall stays as it is."
  log "The tunnel and its DNS records stay in your Cloudflare account; delete them there if you no longer want them."
}

firewall_setup() {
  require_root
  log "Locking the firewall down to ssh..."
  # firewall.sh refuses when sshd is not on 22, rather than lock the host out:
  #   sudo FIREWALL_SSH_PORT=<port> curodav-ctl firewall setup
  bash "$(deploy_dir)/firewall.sh"
}

firewall_status() {
  if ! command -v ufw >/dev/null 2>&1; then row firewall "not set up" "'firewall setup' allows ssh only"; return 0; fi
  if [ "$(id -u)" -ne 0 ]; then row firewall "?" "run with sudo to see"; return 0; fi
  if ufw status 2>/dev/null | grep -q '^Status: active'; then row firewall running "ufw, $(ufw status 2>/dev/null | grep -c ALLOW) allow rules"
  else row firewall off "ufw is installed but inactive"; fi
}

# A site installed before 5.1.4 stops uploads at 50 MB; only that line of the installed nginx configuration is changed.
ensure_upload_limit() {
  [ -f "$NGINX_SITE" ] && grep -q "client_max_body_size 50M;" "$NGINX_SITE" || return 0
  log "Raising nginx's upload limit..."
  sed -i "s/client_max_body_size 50M;/client_max_body_size 4100M;/" "$NGINX_SITE"
  if nginx -t >/dev/null 2>&1; then
    systemctl reload nginx || warn "Could not reload nginx; the new limit applies after 'systemctl restart nginx'."
  else
    warn "nginx rejects its configuration; check 'nginx -t'."
  fi
}
