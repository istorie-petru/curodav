<img src="./.github/assets/icon.png" alt="Curodav icon" width="96" height="96">

# Curodav

A self-hosted **personal organiser** for one person, which you run on your
own server and open in any browser. It joins a home dashboard with widgets, a
calendar, tasks, habit tracking, contacts, a Notebook and finance under one
structure of spaces, shelves and tags. You can install it on your phone as an
app (a PWA), and it keeps working offline.

No cloud account, no subscription, no telemetry. Your data stays in one file
on a machine you control.

The name is two halves: "curo" from curator, and "dav" from WebDAV.

|                                                          |                                                          |
| -------------------------------------------------------- | -------------------------------------------------------- |
| ![Dashboard](./.github/assets/screenshots/dashboard.png) | ![Calendar](./.github/assets/screenshots/calendar.png)   |
| ![Tasks](./.github/assets/screenshots/tasks.png)         | ![Habits](./.github/assets/screenshots/habits.png)       |

**Contents:** [Is this for you?](#is-this-for-you) ·
[What's inside](#whats-inside) ·
[Try it in 2 minutes](#try-it-in-2-minutes) ·
[Install it on a server](#install-it-on-a-server) ·
[Before you expose it to a network](#before-you-expose-it-to-a-network) ·
[Phone sync](#phone-sync-what-it-does-and-doesnt-do) ·
[Everyday commands](#everyday-commands) ·
[Documentation](#documentation)

## Is this for you?

A good fit if:

- You want **one private place** for your calendar, to-dos, habits,
  contacts and notes, and you're the only user. There are no shared accounts and no
  team features, by design.
- You're comfortable **running a few commands over SSH** on a Linux box (a
  spare PC, a Raspberry Pi, a small VPS, or a Proxmox VM/LXC) and reading a
  log file when something goes wrong.

Probably not a fit if:

- You need several people to share it, or real-time collaboration.
- You expect your phone's built-in calendar app to be the main way you edit
  things. The app is browser-first. Phone calendar sync exists, but it only
  goes one way (see [Phone sync](#phone-sync-what-it-does-and-doesnt-do)).
- You'd rather not run a server at all. There's no hosted version.

## What's inside

- Home, shelves and spaces can each show as the Secretariat (what is due
  today and this week, with empty sections hidden), as sections, or as a
  dashboard of widgets.
- The Planner schedules work sessions for tasks, with an hours estimate and
  a difficulty for each.
- The Notebook is a block editor with tables and simple formulas, mentions of
  contacts, tasks and events, footnotes, a bibliography, a glossary, links
  between notes, undo, and find and replace across all notes.
- Sound, a web app of its own at `/sound`, plays your music, films and series.
- Pineart, at `/pineart`, keeps your pictures with boards, links and a tag graph.
- Notes and Markdown files become PDF articles or books with real citations through [Texign](https://github.com/istorie-petru/texign)
  (optional, `sudo curodav-ctl install --texign`).

## Try it in 2 minutes

This runs on your own computer, touches nothing outside the project folder,
and gets deleted along with that folder. It's fine for evaluating the app,
**but it isn't meant for real use**: it has no login and uses throwaway
test credentials.

You need [Python 3.12+](https://www.python.org/downloads/) and
[`uv`](https://docs.astral.sh/uv/getting-started/installation/), a Python
package manager that installs everything else for you.

```bash
git clone https://github.com/istorie-petru/curodav.git
cd curodav/webapp
./run.sh
```

Open <http://127.0.0.1:8000> in a browser, and press `Ctrl+C` in the
terminal to stop it. If you reach it from the same computer, `./run.sh
skipauth` also skips the login screen. To remove it completely, delete the `curodav` folder.

## Install it on a server

You can install it in two ways. Both run the same app, so pick whichever
matches how you already manage servers.

| | **`curodav-ctl` (systemd)** | **Docker Compose** |
|---|---|---|
| Runs on | Debian 13 (bare metal, VM or LXC) | Any host with Docker |
| Updates | One command, with an automatic rollback if the new version fails its health check | `git pull` + rebuild, no automatic rollback |
| Phone sync over the internet | Automated (`install --dav`, via Cloudflare Tunnel) | Not automated, you set up the proxy yourself |
| Best if | You want the most hands-off, supported path | You already run everything in containers |

### Option A: `curodav-ctl` (recommended)

SSH into a **Debian 13** machine where you have `sudo`, then run:

```bash
git clone https://github.com/istorie-petru/curodav.git /tmp/bootstrap
sudo /tmp/bootstrap/scripts/curodav-ctl install
rm -rf /tmp/bootstrap
```

The installer creates a dedicated system user, installs the app under
`/srv/curodav`, and registers it as a systemd service, so it starts on boot
and restarts itself if it crashes. Along the way it asks two optional
questions (an admin username, and phone sync); pressing Enter to skip both
is fine. New to this? `sudo curodav-ctl install --guided` asks three plain questions first and then needs nothing more.

### Option B: Docker Compose

```bash
git clone https://github.com/istorie-petru/curodav.git
cd curodav/deploy/docker
docker compose up -d
```

That pulls the published image and needs no settings. Phone calendar and contacts through Radicale are optional: see `docker-compose.radicale.yml`. `docker compose up -d --build` builds from your checkout instead.

Settings can be written as `CURODAV_...`; the older `CC_...` names still work. The login secret is made on first start; set `CURODAV_AUTH_SECRET` (for example from `openssl rand -hex 32`) only to choose your own.

### Then: create your login

Open `http://<your-server-ip>:8000` (for Docker, use the `APP_PORT` you set).
The first visit shows a one-time **setup page** where you choose a username
and password. After that, the app asks you to log in.

The full guides, covering what each step does, every `curodav-ctl` command,
configuration options and troubleshooting, are on the Wiki:
[Deploying with curodav-ctl](../../wiki/Deploying-with-curodav-ctl) and
[Deploying with Docker](../../wiki/Deploying-with-Docker).

### Then: bring your books and music

Curodav runs its own Syncthing, which `curodav-ctl` installs. Turn it on in Settings, Connections, add the server on your computer, accept the computer, then share your Calibre library folder and your music folder and tell Curodav which is which. The folders sync both ways. When a sync finishes, new books and songs are imported in the background, and the server keeps what a sync deletes or replaces for 30 days. Settings, Library, Books has a job that looks up missing covers and authors.

The `curodav-ctl` firewall opens only SSH, so Syncthing connects through its public relays, which can be slow for a large first sync. To connect directly, open port 22000 (TCP and UDP) yourself, for example `sudo ufw allow 22000`.

## Before you expose it to a network

The login page keeps strangers out of the app, but **the app doesn't encrypt
traffic itself**. It speaks plain HTTP. Choose one of these:

- **Tailscale (easiest, recommended).** [Tailscale](https://tailscale.com/)
  is a free private network between your own devices. Install it on the
  server and on your phone and laptop, then open the app at the server's
  Tailscale address. Nothing is exposed to the public internet, and you
  don't need a domain or a certificate.
- **A public domain with HTTPS.** You need this only if you want the app or
  phone sync reachable from anywhere without a VPN. `curodav-ctl install
  --dav` sets this up through Cloudflare Tunnel, with no port-forwarding and
  no certificates to renew. It also turns on a firewall that leaves only
  SSH open, so from then on you reach the app at `https://your-domain`
  instead of port 8000.

**Don't** forward port 8000 on your router straight to the internet.

## Phone sync: what it does and doesn't do

You edit your data in the app, either in a browser or in the installed PWA,
which also works offline. To get events, tasks or contacts into your
**phone's own calendar or contacts app**, you create a **Published List** in
Settings. A Published List is a shelf or tag filter, such as "everything tagged
Work", that turns into a calendar or address-book feed your phone can
subscribe to with [DAVx5](https://www.davx5.com/) on Android or the built-in
account settings on iOS.

- The sync is **one-way**: changes made on the phone don't come back into
  the app.
- It needs **Radicale**, a small CalDAV/CardDAV server. The Docker setup
  includes it. On the `curodav-ctl` path, the installer asks whether to set
  it up, and you can add it later with `sudo curodav-ctl install --dav`. You
  can skip Radicale if you only use the browser.
- A Published List can also be made **public**, which gives it an
  unguessable link that the app serves directly, with no Radicale needed.
  This is handy for sharing a feed with someone else.
- To reach it from outside your home network, see
  [`deploy/README.md`](deploy/README.md). It has the Cloudflare Tunnel setup
  and the exact DAVx5 fields to fill in.

## Everyday commands

For the `curodav-ctl` install:

| I want to… | Run |
|---|---|
| Update to the latest version | `sudo curodav-update` (or `sudo curodav-ctl update`) |
| Undo the last update, data included | `sudo curodav-update --revert` (or `sudo curodav-ctl revert`) |
| Check that everything is healthy | `curodav-ctl status` |
| See the logs | `sudo journalctl -u curodav -f` |

`sudo curodav-update` also replaces the installed `curodav-ctl` script and the
`curodav-update` shortcut with the copies from the new release and carries on with
them, so one run is enough. `sudo curodav-update --dry-run` shows what an update
would do without deploying it.

For Docker: `git pull && docker compose up -d --build` updates it, and
`docker compose logs -f app` shows the logs.

Forgot your password? Run `sudo curodav-ctl token` now and keep the
recovery token somewhere safe. If you are ever locked out,
`sudo curodav-ctl password-reset` asks for that token and sets a new login.
Anything else broken? See
[Maintenance & Troubleshooting](../../wiki/Maintenance-and-Troubleshooting).

## `curodav-ctl` reference

Every command, option and what it touches. Commands marked *root* need `sudo`.
Only `status` runs as a normal user. `curodav-ctl` with no or an unknown command
prints the usage line and exits with status 2.

| Command | Options | What it does | Root |
|---|---|---|---|
| `install` | none | First install, run from a clone: creates the `curodav` user and the folders under `/srv/curodav`, installs uv and the book tools, writes the environment file and the systemd unit, deploys, starts the service, then offers an admin login and the DAV setup | yes |
| `install --dav` | `--proxy=cloudflare` (default) or `--proxy=manual`; `--reconfigure` | Adds or changes public CalDAV/CardDAV (Radicale). `manual` skips Cloudflare Tunnel, for your own reverse proxy. `--reconfigure` asks again for the domain, tunnel name and Radicale user, and rotates the Radicale password. A plain re-run reuses the last answers | yes |
| `install --library` | `--path=DIR` (default `/srv/curodav-library`) | Creates or adopts the book library folder (an existing Calibre library is kept as it is), gives the app write access, sets `CC_LIBRARY_PATH` and restarts. The path must be absolute and outside `/srv/curodav`, so `remove` never deletes books | yes |
| `install --ocr` | `--langs=eng+ron` (default `eng`) | Installs `ocrmypdf`, tesseract and a language pack per code, sets `CC_OCR_LANGS`, restarts. Re-run with other languages to add them | yes |
| `install --voice` | `--voices=NAME,NAME` (default `en_US-lessac-medium`) | Installs Piper in its own virtualenv, downloads the named voices (Piper names such as `ro_RO-mihai-medium`), creates the `curodav-piper` service on 127.0.0.1:5150, sets `CC_PIPER_URL`, restarts. The first voice is the default one. Re-run to add voices | yes |
| `install --texign` | `--dry-run`, `--source=URL\|BUNDLE`, `--ref=REF` | PDF export through Texign: installs TeX Live, Biber, bib2gls, upmendex, Java and the fonts (several GB), fetches Texign into `/srv/curodav/texign`, test-builds it and sets `CC_TEXIGN_DIR`. `update` then keeps it current. The PDF format appears only once this works. Where the packages lack the IBM Plex Math font, that one font is downloaded from IBM's release | yes |
| `update` | `--force`, `--dry-run` | Deploys the latest `main`: adds missing tools, builds the release, tries pending migrations on a copy of the database, snapshots the data, swaps `current` atomically, health-checks, and rolls code and data back on failure. It installs the new `curodav-ctl` and `curodav-update` and carries on with them, so one run is enough. When the latest release is already running and healthy nothing is redeployed (`--force` does it anyway). `--dry-run` says what would change and tries the migrations on a copy, deploying nothing | yes |
| `self-update` | none | Replaces the installed `curodav-ctl` and `curodav-update` with the repository's, without touching the app. If the installed script is too old to know it, download `scripts/curodav-ctl` from the repository and `sudo install -m 0755 curodav-ctl /usr/local/bin/curodav-ctl` | yes |
| `status` | none | Shows the running release, the services and any missing tool, and checks Radicale. Changes nothing | no |
| `revert` | `--yes` skips the question; `--keep-data` swaps the code only | Points `current` back at `previous` and restores the data snapshot taken by the update that made this release current, then restarts and health-checks. Data saved since that update is lost, so it asks first. There is no redo | yes |
| `password-reset` | none | Asks for the recovery token, a new username and a new password, then restarts | yes |
| `token` | `--new` | Prints the recovery token; `--new` replaces it and the old one stops working | yes |
| `remove` | none | Stops and removes the services and the `curodav` user and deletes `/srv/curodav` (releases and data). Asks you to type `yes`. The book library and the installed script stay | yes |

`curodav-update` is the short form for the two commands you use most:

| Command | Same as |
|---|---|
| `sudo curodav-update` | `sudo curodav-ctl update` |
| `sudo curodav-update --self` | `sudo curodav-ctl self-update` |
| `sudo curodav-update --dry-run` or `--force` | `sudo curodav-ctl update --dry-run` or `--force` |
| `sudo curodav-update --revert [--yes] [--keep-data]` | `sudo curodav-ctl revert [--yes] [--keep-data]` |

Settings these commands write to `/srv/curodav/shared/.env` (restart with
`sudo systemctl restart curodav` after editing it by hand):

| Variable | Set by | Meaning |
|---|---|---|
| `CC_LIBRARY_PATH` | `install --library` | The Calibre-compatible book folder |
| `CC_OCR_LANGS` | `install --ocr` | Tesseract languages, joined with `+` |
| `CC_MAX_UPLOAD_MB` | by hand | The largest single upload. Unset, it follows the free disk space: a quarter of it, between 512 MB and 4 GB. The browser sends big files in 32 MB parts, so a proxy limit such as Cloudflare's 100 MB does not apply to it; other clients are still held to the proxy's limit |
| `CC_PIPER_URL` | `install --voice` | Where the Piper read-aloud service listens |
| `CC_TEXIGN_DIR` | `install --texign` | Where Texign is, for PDF export |
| `CC_AUTH_USERNAME`, `CC_AUTH_PASSWORD` | `install` (admin prompt) | Login set at install time |

Releases and the installer's own files (`repo_url`, `deploy.env`) belong to root;
the app owns only its data and `.env`.

Where things live: releases in `/srv/curodav/releases`, the live one at
`/srv/curodav/current`, the data and backups under `/srv/curodav/shared/data`.
More detail on each step is in
[Deploying with curodav-ctl](../../wiki/Deploying-with-curodav-ctl).

## Documentation

The rest of the documentation lives on the **[project Wiki](../../wiki)**,
which is split into two tracks:

- **Running it:** [Getting Started](../../wiki/Getting-Started) ·
  [Deploying with curodav-ctl](../../wiki/Deploying-with-curodav-ctl) ·
  [Deploying with Docker](../../wiki/Deploying-with-Docker) ·
  [Configuration](../../wiki/Configuration) ·
  [Maintenance & Troubleshooting](../../wiki/Maintenance-and-Troubleshooting)
- **Changing the code:** [Architecture](../../wiki/Architecture) (read this
  first) · [Feature Map](../../wiki/Feature-Map) ·
  [Code Style & Structure](../../wiki/Code-Style-and-Structure) ·
  [UI Design Guide](../../wiki/UI-Design-Guide)

Built with Python (FastAPI), server-rendered Jinja templates, vanilla
JavaScript and SQLite. There's no frontend framework and no build step.
Contributions are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md).
To report a security issue, see [`SECURITY.md`](SECURITY.md).

## Versioning and license

The current version is in [`VERSION`](VERSION), and it matches the latest
`vX.Y.Z` git tag. [`CHANGELOG.md`](CHANGELOG.md) has one entry per release.
Curodav is licensed under **AGPL-3.0** (see [`LICENSE`](LICENSE)).
