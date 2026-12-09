# Public deployment: Cloudflare Tunnel

How Curodav on your server becomes reachable from the internet, so phones and
the web apps work away from home. Everything here is scripts and config, run
once on the server. The [Deploying with curodav-ctl](../../../wiki/Deploying-with-curodav-ctl)
wiki page is the short version.

This assumes the app is already deployed on the same host with
[`scripts/curodav-ctl`](../scripts/curodav-ctl) (see the root `README.md`):
`curodav.service` listens on `127.0.0.1:8000`.

Phones get the calendar and contacts through Curodav Mini, over the same
address. Radicale and DAVx5 are gone since 5.4.1; see "Leaving Radicale" below.

## How it fits together

```
Internet
   |  Cloudflare's edge (TLS, DDoS protection)
   v
cloudflared   (an outbound tunnel from this host; no inbound port is opened)
   |
   v
https://DOMAIN_APP  -->  127.0.0.1:8080 (nginx)  -->  127.0.0.1:8000 (curodav)
```

- `cloudflared` connects out to Cloudflare, which terminates TLS and sends the
  traffic down the tunnel. There is no certificate to renew and no port to open.
- nginx only listens on loopback. It sets the upload limit and passes everything
  to the app, and it gives `--proxy=manual` setups one fixed address to point at.
- `firewall.sh` closes everything but SSH.

## Prerequisites

1. A domain whose nameservers point at Cloudflare (the free "add a site" flow).
   No DNS records by hand: the installer creates the tunnel's CNAME.
2. Root SSH access to the Debian 13 host that runs Curodav.
3. A browser on any device for the one-time `cloudflared tunnel login` link.

## Setup: one command (recommended)

```bash
sudo curodav-ctl network setup --domain=app.example.com
```

It asks for a tunnel name the first time, then runs `firewall.sh`,
`nginx/install-nginx.sh` and `cloudflared/install-cloudflared.sh` in that
order. The first run pauses for `cloudflared tunnel login`: open the link it
prints, sign in to Cloudflare and pick the zone that owns your domain. That
authorization is kept, so later runs skip it.

- Answers are kept in `/srv/curodav/shared/deploy.env`, so re-running asks
  nothing. `--reconfigure` changes the domain or tunnel name.
- Files edited by hand are kept before a rewrite
  (`/etc/cloudflared/config.yml.bak-*`, `/etc/nginx/curodav-site.bak-*`), and
  tunnel routes to other services are carried over.
- `curodav-ctl adopt` writes a host set up by hand into `deploy.env`.
- `sudo curodav-ctl apps add sound sound.example.com` (also `pineart`,
  `captures`) gives a web app its own host name.
- `curodav-ctl status` shows each piece; `curodav-ctl network status` only this one.

## Setup by hand

Useful to run pieces one at a time or to debug.

```bash
cd deploy
cp deploy.env.example deploy.env
nano deploy.env                             # DOMAIN_APP, TUNNEL_NAME

sudo ./firewall.sh                          # ssh only
sudo ./nginx/install-nginx.sh               # loopback router in front of :8000
sudo ./cloudflared/install-cloudflared.sh   # cloudflared, the tunnel, DNS, the service
```

## Bringing your own reverse proxy

```bash
sudo curodav-ctl network setup --proxy=manual
```

This runs the firewall and nginx steps and skips Cloudflare. Afterwards:

1. Point your proxy at `127.0.0.1:8080` under your public host name. A proxy
   on another machine needs a port opened to it alone, not to everyone.
2. Terminate TLS yourself (Let's Encrypt through Caddy or nginx is the usual way).

The choice is kept in `deploy.env` as `PROXY_MODE`.

## Leaving Radicale (5.4.1)

Until 5.4.1 a server could run Radicale for DAVx5. Curodav's own database has
held tasks, events and contacts since 1.0.0; Radicale only held copies. The
first `curodav-ctl update` to 5.4.1 retires it once, by itself:

1. Packs `/srv/radicale` into `data/backups/radicale-retired-<date>.tar.gz`.
2. Imports what a phone changed through DAVx5 after 2026-08-07 and Curodav does
   not have (`python -m src.radicale_import`). Curodav's own copy always wins,
   and items deleted in Curodav stay deleted.
3. Writes older missing items to `data/backups/radicale-leftovers.ics` and
   `.vcf` (Settings > Data > Import reads them) and a report to
   `data/backups/radicale-import.txt`.
4. Stops and removes `radicale.service`, takes the `/radicale/` blocks out of
   nginx's site (the old one is kept as a `.bak`) and drops the
   `CC_RADICALE_*` lines from `.env`.

`/srv/radicale` stays on disk; `sudo rm -r /srv/radicale` deletes it once you
no longer want it. If a step fails, Radicale keeps running and the next update
tries again. On the phone, remove the DAVx5 account and turn on Calendar and
Contacts in Curodav Mini.

Published lists keep their public link: a read-only `.ics` or `.vcf` served by
Curodav itself, which any calendar app can subscribe to.

## Troubleshooting

- `nginx -t` checks nginx's config; `journalctl -u nginx -e` and
  `journalctl -u cloudflared -e` show the rest.
- `cloudflared tunnel route dns` fails when a record for that host name already
  points elsewhere. The installer warns and carries on; check the zone's DNS tab.

## Files in this directory

| File | Purpose |
|---|---|
| `deploy.env.example` | Copy to `deploy.env` and fill in your domain |
| `firewall.sh` | ufw: only ssh open from outside |
| `nginx/curodav.nginx.conf.template` | The loopback router: everything to `:8000` |
| `nginx/install-nginx.sh` | Installs nginx and the site, restarts it |
| `cloudflared/config.yml.template` | Tunnel ingress (one host name to nginx) |
| `cloudflared/cloudflared.service` | systemd unit for the tunnel |
| `cloudflared/install-cloudflared.sh` | Installs cloudflared, creates or reuses the tunnel, routes DNS, starts it |
| `docker/` | The Docker Compose alternative to curodav-ctl |
