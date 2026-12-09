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
  (optional, `sudo curodav-ctl texign install`).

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
| Reaching it over the internet | Automated (`network setup`, via Cloudflare Tunnel) | Not automated, you set up the proxy yourself |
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

That pulls the published image and needs no settings. `docker compose up -d --build` builds from your checkout instead.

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
  phone sync reachable from anywhere without a VPN. `curodav-ctl network
  setup` does this through Cloudflare Tunnel, with no port-forwarding and
  no certificates to renew. It also turns on a firewall that leaves only
  SSH open, so from then on you reach the app at `https://your-domain`
  instead of port 8000.

**Don't** forward port 8000 on your router straight to the internet.

## Phone sync

**Curodav Mini** puts your calendar and contacts into the phone's own Calendar
and Contacts apps (and so on a watch). Turn it on in Mini under Contacts.

- Events sync both ways: one you add, change or delete in the phone's calendar
  (in the Curodav calendar) goes to the server. Classes and exam dates stay as
  the web app has them.
- Contacts go one way: the phone shows them, edits are made in Curodav.
- It syncs in the background every few hours, and whenever you open Mini.
- A **Published List** in Settings can be made public: an unguessable,
  read-only `.ics` or `.vcf` link that any calendar app can subscribe to,
  handy for sharing a feed with someone else.
- To reach the server from outside your home network, see
  [`deploy/README.md`](deploy/README.md).

Radicale and DAVx5 were retired in 5.4.1; the update moves anything only they
held into Curodav (see "Leaving Radicale" in `deploy/README.md`).

## Everyday commands

For the `curodav-ctl` install:

| I want to… | Run |
|---|---|
| Update to the latest version | `sudo curodav-update` (or `sudo curodav-ctl update`) |
| Undo the last update, data included | `sudo curodav-update --revert` (or `sudo curodav-ctl revert`) |
| Check that everything is healthy | `curodav-ctl status` |
| See the logs | `sudo curodav-ctl logs core -f` |

`sudo curodav-update` also replaces the installed `curodav-ctl` (with its parts) and the
`curodav-update` shortcut with the copies from the new release and carries on with
them, so one run is enough. `sudo curodav-update --dry-run` shows what an update
would do without deploying it.

For Docker: `git pull && docker compose up -d --build` updates it, and
`docker compose logs -f app` shows the logs.

Forgot your password? Run `sudo curodav-ctl login token` now and keep the
recovery token somewhere safe. If you are ever locked out,
`sudo curodav-ctl login reset` asks for that token and sets a new login.
Anything else broken? See
[Maintenance & Troubleshooting](../../wiki/Maintenance-and-Troubleshooting).

## `curodav-ctl` reference

Every command is `curodav-ctl PART ACTION`, so each part of the server is looked
after on its own: the app (core), the network side, the firewall, the web apps'
host names and the extras. `curodav-ctl help` prints the whole list,
`curodav-ctl list` names the parts. Only `status`, `list` and `help` run without
`sudo`; an unknown command prints the usage and exits with status 2.

All at once:

| Command | What it does |
|---|---|
| `status [PART...]` | One line per part: installed, running, problems. Changes nothing |
| `install all` / `install PART...` | Every extra (library, ocr, voice, texign), or the parts named |
| `restart all` / `restart PART...` | Restarts the services of core, voice and network |
| `remove PART...` / `remove all` | Takes parts away; `all` also removes Curodav and its data, after you type `yes` |

Core, the app itself:

| Command | Options | What it does |
|---|---|---|
| `install` | `--guided`, `--with=PART,PART` | First install, run from a clone: creates the `curodav` user and the folders under `/srv/curodav`, installs uv and the book tools, writes the environment file and the systemd unit, deploys, starts the service, offers an admin login, then installs the parts named with `--with` |
| `update` | `--force`, `--dry-run` | Deploys the latest `main`: adds missing tools, builds the release, tries pending migrations on a copy of the database, snapshots the data, swaps `current` atomically, health-checks, and rolls code and data back on failure. It installs the new `curodav-ctl` with its parts and `curodav-update` and carries on with them, so one run is enough. When the latest release is already running and healthy nothing is redeployed (`--force` does it anyway). `--dry-run` says what would change and tries the migrations on a copy, deploying nothing |
| `revert` | `--yes` skips the question; `--keep-data` swaps the code only | Points `current` back at `previous` and restores the data snapshot taken by the update that made this release current, then restarts and health-checks. Data saved since that update is lost, so it asks first. There is no redo |
| `self-update` | none | Replaces the installed `curodav-ctl`, its parts and `curodav-update` with the repository's, without touching the app |
| `logs PART` | `-f` | The service log of core, voice or network |
| `login reset` | none | Asks for the recovery token, a new username and a new password, then restarts |
| `login token` | `--new` | Prints the recovery token; `--new` replaces it and the old one stops working |
| `adopt` | none | Reads how the server is set up, also what was done by hand (domain, the running tunnel, routed hosts, web app addresses), into `deploy.env`; changes nothing else. The first `update` from 5.4.0 or older runs it once by itself |
| `remove core` | none | Stops and removes the services and the `curodav` user and deletes `/srv/curodav` (releases and data). Asks you to type `yes`. The book library, the network side and the installed script stay |

The other parts:

| Command | Options | What it does |
|---|---|---|
| `network setup` | `--domain=HOST`, `--proxy=cloudflare` (default) or `manual`, `--reconfigure` | Reaching Curodav from outside: the firewall, nginx on 127.0.0.1:8080 and a Cloudflare Tunnel (`manual` skips the tunnel, for your own reverse proxy). A re-run reuses the last answers unless `--reconfigure` |
| `network status` / `remove` | none | Checks nginx, the tunnel and the public address; or takes the network side away |
| `firewall setup` / `status` | none | ufw with only SSH open |
| `apps` / `apps add APP HOST` / `apps remove APP` | APP is `sound`, `pineart` or `captures` | Gives a web app a host name of its own: routes it through the tunnel and sets its address in Curodav |
| `library install` | `--path=DIR` (default `/srv/curodav-library`) | Creates or adopts the book library folder (an existing Calibre library is kept as it is), gives the app write access, sets `CC_LIBRARY_PATH` and restarts. The path must be absolute and outside `/srv/curodav`, so `remove` never deletes books |
| `ocr install` | `--langs=eng+ron` (default `eng`) | Installs `ocrmypdf`, tesseract and a language pack per code, sets `CC_OCR_LANGS`, restarts. Re-run with other languages to add them |
| `voice install` | `--voices=NAME,NAME` (default `en_US-lessac-medium`) | Installs Piper in its own virtualenv, downloads the named voices (Piper names such as `ro_RO-mihai-medium`), creates the `curodav-piper` service on 127.0.0.1:5150, sets `CC_PIPER_URL`, restarts. The first voice is the default one. Re-run to add voices |
| `texign install` | `--dry-run`, `--source=URL\|BUNDLE`, `--ref=REF` | PDF export through Texign: installs TeX Live, Biber, bib2gls, upmendex, Java and the fonts (several GB), fetches Texign into `/srv/curodav/texign`, test-builds it and sets `CC_TEXIGN_DIR`. `update` then keeps it current. Where the packages lack the IBM Plex Math font, that one font is downloaded from IBM's release |

`library`, `ocr`, `voice` and `texign` also have `status` and `remove`; `remove`
never deletes books, and leaves TeX Live and the OCR language packs installed.

`curodav-update` is the short form for the two commands you use most:

| Command | Same as |
|---|---|
| `sudo curodav-update` | `sudo curodav-ctl update` |
| `sudo curodav-update --self` | `sudo curodav-ctl self-update` |
| `sudo curodav-update --dry-run` or `--force` | `sudo curodav-ctl update --dry-run` or `--force` |
| `sudo curodav-update --revert [--yes] [--keep-data]` | `sudo curodav-ctl revert [--yes] [--keep-data]` |

Settings these commands write to `/srv/curodav/shared/.env` (restart with
`sudo curodav-ctl restart core` after editing it by hand):

| Variable | Set by | Meaning |
|---|---|---|
| `CC_LIBRARY_PATH` | `library install` | The Calibre-compatible book folder |
| `CC_OCR_LANGS` | `ocr install` | Tesseract languages, joined with `+` |
| `CC_MAX_UPLOAD_MB` | by hand | The largest single upload. Unset, it follows the free disk space: a quarter of it, between 512 MB and 4 GB. The browser sends big files in 32 MB parts, so a proxy limit such as Cloudflare's 100 MB does not apply to it; other clients are still held to the proxy's limit |
| `CC_PIPER_URL` | `voice install` | Where the Piper read-aloud service listens |
| `CC_TEXIGN_DIR` | `texign install` | Where Texign is, for PDF export |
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
