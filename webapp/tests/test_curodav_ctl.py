"""curodav-ctl: the command tree, the old forms gone, and the helpers that edit deploy.env and the app's .env.

Nothing here needs root or touches /srv: the commands tried only parse, print or report, and the helpers are sourced with the
files pointed at a temporary folder.
"""

import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
CTL = SCRIPTS / "curodav-ctl"


def _ctl(*args):
    return subprocess.run(["bash", str(CTL), *args], capture_output=True, text=True, timeout=60)


def _helpers(tmp_path, script):
    """Runs a bash snippet with the parts sourced and deploy.env and .env in tmp_path; root ownership is not asked for."""
    prelude = f"""
set -euo pipefail
CTL_PARTS='{SCRIPTS / "ctl"}'
for part in common core network radicale apps extras adopt; do source "$CTL_PARTS/$part.sh"; done
DEPLOY_ENV_FILE='{tmp_path / "deploy.env"}'
ENV_FILE='{tmp_path / ".env"}'
ADOPT_MARKER='{tmp_path / "ctl_adopted"}'
trusted_file() {{ [ -f "$1" ] && [ ! -L "$1" ]; }}
"""
    done = subprocess.run(["bash", "-c", prelude + script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_every_part_file_parses():
    for path in [CTL, SCRIPTS / "curodav-update", *sorted((SCRIPTS / "ctl").glob("*.sh"))]:
        done = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        assert done.returncode == 0, f"{path.name}: {done.stderr}"


def test_help_names_each_part():
    done = _ctl("help")
    assert done.returncode == 0
    for words in ("network setup", "apps add", "voice install", "install all", "restart all", "login token"):
        assert words in done.stdout
    assert "radicale" not in done.stdout.lower()


def test_status_reports_every_part_without_root():
    done = _ctl("status")
    assert done.returncode == 0, done.stderr
    names = [line.split()[0] for line in done.stdout.splitlines() if line.strip()]
    for part in ("core", "firewall", "library", "ocr", "voice", "texign", "sound", "pineart", "captures"):
        assert part in names
    assert "radicale" not in names


def test_the_old_forms_are_gone():
    for args in (("install", "--dav"), ("install", "--voice"), ("install", "--library"), ("password-reset",), ("token",)):
        done = _ctl(*args)
        assert done.returncode == 2, args


def test_radicale_commands_say_it_was_retired():
    for args in (("radicale", "install"), ("radicale", "status"), ("radicale", "password")):
        done = _ctl(*args)
        assert done.returncode == 2 and "retired in 5.4.1" in done.stderr, args


def test_unknown_parts_and_actions_are_refused():
    assert _ctl("status", "nope").returncode == 2
    assert _ctl("install", "nope").returncode == 2
    assert _ctl("remove").returncode == 2
    assert _ctl("voice", "start").returncode == 2
    assert _ctl("apps", "add", "music", "music.example.com").returncode == 2
    assert _ctl("logs", "library").returncode == 2


def test_deploy_set_keeps_the_other_lines(tmp_path):
    (tmp_path / "deploy.env").write_text('DOMAIN_APP=app.example.org\nTUNNEL_NAME=curodav\n# a note\nEXTRA_DOMAINS="sound.example.org"\n')
    out = _helpers(tmp_path, 'deploy_set TUNNEL_NAME home; deploy_set APP_SOUND sound.example.org; '
                             'echo "$(deploy_var DOMAIN_APP)|$(deploy_var TUNNEL_NAME)|$(deploy_var EXTRA_DOMAINS)|$(deploy_var APP_SOUND)"')
    assert out.strip() == "app.example.org|home|sound.example.org|sound.example.org"
    text = (tmp_path / "deploy.env").read_text()
    assert "# a note" in text and text.count("TUNNEL_NAME=") == 1
    assert oct((tmp_path / "deploy.env").stat().st_mode & 0o777) == "0o600"


def test_extra_domains_keep_hosts_added_by_hand(tmp_path):
    (tmp_path / "deploy.env").write_text('EXTRA_DOMAINS="files.example.org sound.example.org"\n')
    out = _helpers(tmp_path, 'echo "$(extra_domains_with add pineart.example.org)"; echo "$(extra_domains_with add sound.example.org)"; '
                             'echo "$(extra_domains_with remove sound.example.org)"')
    assert out.splitlines() == ["files.example.org sound.example.org pineart.example.org",
                                "files.example.org sound.example.org", "files.example.org"]


def test_env_vars_are_set_and_taken_out(tmp_path):
    (tmp_path / ".env").write_text('CC_DB_PATH=/x.sqlite\n# CC_PIPER_URL=\nCC_OCR_LANGS="eng+ron"\n')
    out = _helpers(tmp_path, 'set_env_var CC_PIPER_URL http://127.0.0.1:5150; unset_env_var CC_OCR_LANGS; '
                             'echo "$(env_var CC_PIPER_URL)|$(env_var CC_OCR_LANGS)|$(env_var CC_DB_PATH)"')
    assert out.strip() == "http://127.0.0.1:5150||/x.sqlite"


def test_apps_add_and_remove_follow_deploy_env(tmp_path):
    (tmp_path / "deploy.env").write_text('DOMAIN_APP=app.example.org\nEXTRA_DOMAINS="files.example.org"\n')
    (tmp_path / ".env").write_text("CC_DB_PATH=/x.sqlite\n")
    (tmp_path / "site").write_text("")
    stubs = (f'require_root() {{ :; }}; restart_app() {{ :; }}; NGINX_SITE={tmp_path / "site"}; '
             'network_route() { echo "route $(deploy_var EXTRA_DOMAINS)"; }; web_app_address() { echo "address $*"; }; ')
    out = _helpers(tmp_path, stubs + "apps_add sound sound.example.org; apps_add sound music.example.org; apps_add pineart PINEART.example.org; "
                                     "apps_remove sound; echo \"$(deploy_var APP_SOUND)|$(deploy_var APP_PINEART)\"")
    lines = [line for line in out.splitlines() if line.startswith(("route", "address")) or "|" in line]
    assert lines == ["route files.example.org sound.example.org", "address sound https://sound.example.org",
                     "route files.example.org music.example.org", "address sound https://music.example.org",
                     "route files.example.org music.example.org pineart.example.org", "address pineart https://pineart.example.org",
                     "route files.example.org pineart.example.org", "address sound ", "|pineart.example.org"]


def test_apps_add_refuses_the_main_address(tmp_path):
    (tmp_path / "deploy.env").write_text("DOMAIN_APP=app.example.org\n")
    (tmp_path / ".env").write_text("")
    out = _helpers(tmp_path, 'require_root() { :; }; (apps_add sound app.example.org) 2>&1 || echo "refused $?"')
    assert "refused 2" in out


def test_web_app_address_sets_reads_and_clears(tmp_path, monkeypatch, capsys):
    import importlib.util

    from src import web_apps

    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.sqlite"))
    spec = importlib.util.spec_from_file_location("web_app_address", Path(__file__).resolve().parents[1] / "scripts" / "web_app_address.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.main(["sound", "https://sound.example.org"]) == 0
    assert script.main(["sound"]) == 0
    assert capsys.readouterr().out.strip() == "https://sound.example.org"
    assert web_apps.is_on(tmp_path / "t.sqlite", "sound")
    assert script.main(["sound", ""]) == 0 and script.main(["sound"]) == 0
    assert capsys.readouterr().out.strip() == ""
    assert script.main(["music", "x"]) == 2
    assert script.main(["sound", "ftp://x"]) == 2


def test_adopt_writes_down_a_host_set_up_by_hand(tmp_path):
    """A 5.4.0 host: deploy.env without PROXY_MODE, a tunnel renamed, a route added by hand and one to another service."""
    (tmp_path / "deploy.env").write_text('DOMAIN_APP=cd.example.org\nTUNNEL_NAME=curodav\nEXTRA_DOMAINS=""\n')
    (tmp_path / ".env").write_text("CC_RADICALE_USER=curodav\n")
    (tmp_path / "config.yml").write_text(
        "tunnel: abc-123\ningress:\n  - hostname: cd.example.org\n    service: http://127.0.0.1:8080\n"
        "  - hostname: sound.example.org\n    service: http://127.0.0.1:8080\n"
        "  - hostname: music.example.org   # by hand\n    service: http://127.0.0.1:8080\n"
        "  - hostname: ssh.example.org\n    service: ssh://localhost:22\n  - service: http_status:404\n")
    stubs = (f'require_root() {{ :; }}; CLOUDFLARED_CONFIG={tmp_path / "config.yml"}; ADOPT_MARKER={tmp_path / "adopted"}; '
             'tunnel_name_of() { echo home; }; '
             'app_address_host() { [ "$1" = pineart ] && echo art.example.org || true; }; ')
    out = _helpers(tmp_path, stubs + 'adopt_host 2>&1; for k in PROXY_MODE TUNNEL_NAME EXTRA_DOMAINS APP_SOUND APP_PINEART RADICALE_USER; '
                                     'do echo "$k=$(deploy_var $k)"; done')
    assert "PROXY_MODE=cloudflare" in out and "TUNNEL_NAME=home" in out
    assert "EXTRA_DOMAINS=sound.example.org music.example.org" in out
    assert "APP_SOUND=sound.example.org" in out and "APP_PINEART=art.example.org" in out
    assert "RADICALE_USER=\n" in out  # Radicale is retired: its user is no longer written down
    assert "ssh.example.org -> ssh://localhost:22" in out
    assert (tmp_path / "adopted").exists()
    # a second run finds nothing new
    again = _helpers(tmp_path, stubs + "adopt_host 2>&1")
    assert "nothing changed" in again


# --------------------------------------------------------------------- #
# Radicale's retirement on update (scripts/ctl/radicale.sh)
# --------------------------------------------------------------------- #

_OLD_SITE = """server {
    listen 127.0.0.1:8080;
    client_max_body_size 4100M;

    location = /radicale {
        return 301 /radicale/;
    }

    location /radicale/ {
        limit_req zone=curodav_radicale burst=40 nodelay;
        proxy_pass http://127.0.0.1:5232;
        proxy_set_header X-Script-Name /radicale;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        # added by hand
        proxy_read_timeout 300s;
    }
}
"""


def test_the_radicale_blocks_leave_nginx_and_everything_else_stays(tmp_path):
    site = tmp_path / "sites-available" / "curodav"
    site.parent.mkdir()
    site.write_text(_OLD_SITE)
    stubs = f'NGINX_SITE={site}; nginx() {{ :; }}; systemctl() {{ :; }}; '
    _helpers(tmp_path, stubs + "radicale_drop_nginx_route")
    left = site.read_text()
    assert "radicale" not in left
    assert "location / {" in left and "proxy_read_timeout 300s;" in left and left.count("{") == left.count("}")
    assert [p.read_text() for p in tmp_path.glob("curodav-site.bak-*")] == [_OLD_SITE]


def test_a_site_nginx_refuses_is_put_back(tmp_path):
    site = tmp_path / "sites-available" / "curodav"
    site.parent.mkdir()
    site.write_text(_OLD_SITE)
    out = _helpers(tmp_path, f'NGINX_SITE={site}; nginx() {{ return 1; }}; systemctl() {{ :; }}; radicale_drop_nginx_route 2>&1')
    assert site.read_text() == _OLD_SITE and "the old one is back" in out


def _retire(tmp_path, runuser_ok=True):
    """A server with Radicale's folder: the import runs for real against a database in tmp_path."""
    from src import db

    with db.connect(tmp_path / "curodav.sqlite"):
        pass
    calendar = tmp_path / "radicale" / "collections" / "collection-root" / "curodav" / "calendar"
    calendar.mkdir(parents=True)
    (calendar / "a.ics").write_text(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\nBEGIN:VEVENT\r\nUID:from-phone\r\nDTSTAMP:20261201T100000Z\r\n"
        "LAST-MODIFIED:20261120T080000Z\r\nDTSTART:20261210T090000\r\nDTEND:20261210T100000\r\nSUMMARY:Dentist\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    (tmp_path / ".env").write_text(f"CC_DB_PATH={tmp_path / 'curodav.sqlite'}\nCC_RADICALE_URL=http://127.0.0.1:5232/curodav/\nCC_AUTH_SECRET=keep\n")
    (tmp_path / "deploy.env").write_text("DOMAIN_APP=cd.example.org\nRADICALE_USER=curodav\n")
    runner = 'shift 3; "$@"' if runuser_ok else "return 1"
    stubs = (f'RADICALE_BASE={tmp_path / "radicale"}; BACKUP_DIR={tmp_path / "backups"}; '
             f'RADICALE_RETIRED_MARKER={tmp_path / "radicale_retired"}; CURRENT_LINK={SCRIPTS.parent}; NGINX_SITE={tmp_path / "none"}; '
             f'require_root() {{ :; }}; chown() {{ :; }}; has_unit() {{ return 1; }}; runuser() {{ {runner}; }}; ')
    return _helpers(tmp_path, stubs + "radicale_retire 2>&1")


def test_retiring_imports_packs_and_marks_once(tmp_path):
    from src import db

    out = _retire(tmp_path)
    assert "Radicale is retired" in out
    with db.connect(tmp_path / "curodav.sqlite") as conn:
        assert db.get_event(conn, "from-phone")["title"] == "Dentist"
    assert len(list((tmp_path / "backups").glob("radicale-retired-*.tar.gz"))) == 1
    assert (tmp_path / "backups" / "radicale-import.txt").exists()
    assert (tmp_path / "radicale" / "collections").is_dir()  # the folder itself is kept
    assert (tmp_path / ".env").read_text() == f"CC_DB_PATH={tmp_path / 'curodav.sqlite'}\nCC_AUTH_SECRET=keep\n"
    assert "RADICALE_USER" not in (tmp_path / "deploy.env").read_text()
    assert (tmp_path / "radicale_retired").exists()
    assert "Retiring" not in _retire_again(tmp_path)


def _retire_again(tmp_path):
    stubs = f'RADICALE_RETIRED_MARKER={tmp_path / "radicale_retired"}; '
    return _helpers(tmp_path, stubs + "radicale_retire 2>&1")


def test_a_failed_import_leaves_radicale_alone_and_tries_again(tmp_path):
    out = _retire(tmp_path, runuser_ok=False)
    assert "tried again on the next update" in out
    assert not (tmp_path / "radicale_retired").exists()
    assert "CC_RADICALE_URL" in (tmp_path / ".env").read_text()


def _tls(tmp_path, days, old_versions):
    """network status's TLS row with openssl stubbed: a certificate ending in `days`, and these old versions accepted."""
    stub = (f'openssl() {{ case "$*" in *x509*) echo "notAfter=$(date -u -d "+{days} days 12 hours" "+%b %d %H:%M:%S %Y GMT")" ;; '
            f'*-tls1_1*) [ {int("1.1" in old_versions)} = 1 ] ;; *-tls1\\ *) [ {int("1.0" in old_versions)} = 1 ] ;; '
            '*) echo cert ;; esac; }; timeout() { shift; "$@"; }; ')
    return _helpers(tmp_path, stub + "tls_check app.example.org")


def test_tls_check_reports_days_left_and_old_versions(tmp_path):
    assert "good for 60 days; TLS 1.0 and 1.1 refused" in _tls(tmp_path, 60, ())
    assert "TLS 1.0 and TLS 1.1 is still accepted" in _tls(tmp_path, 60, ("1.0", "1.1"))
    assert "ends in 5 days" in _tls(tmp_path, 5, ())


BACKUP_STUBS = 'require_root() { :; }; restic_python() { echo "restic_python $*"; }; install() { shift 5; mkdir -p "$1"; }; restic() { :; }; '


def _backup(tmp_path, command):
    """A backup command on a pretend host; its exit code and what it said."""
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "current").mkdir(exist_ok=True)
    if not (tmp_path / "link").is_symlink():
        (tmp_path / "link").symlink_to(tmp_path / "current")
    out = _helpers(tmp_path, f"DATA_DIR='{tmp_path / 'data'}'; CURRENT_LINK='{tmp_path / 'link'}'; {BACKUP_STUBS} "
                             f"code=0; ( cmd_backup {command} ) 2>&1 || code=$?; echo \"exit $code\"")
    lines = out.strip().splitlines()
    return int(lines[-1].split()[1]), "\n".join(lines[:-1])


def test_differences_only_backups_are_set_up_listed_and_restored(tmp_path):
    assert _backup(tmp_path, "setup") == (0, "restic_python setup")
    assert _backup(tmp_path, "setup --existing") == (0, "restic_python setup --existing")
    assert _backup(tmp_path, "snapshots") == (0, "restic_python snapshots")
    assert _backup(tmp_path, "password") == (0, "restic_python password")
    assert _backup(tmp_path, "now") == (0, "restic_python now")
    code, said = _backup(tmp_path, "restore abc --live")
    assert code == 0 and said.endswith("restic_python restore abc --live") and "snapshot of now is made first" in said
    assert _backup(tmp_path, "restore latest") == (0, "restic_python restore latest")
    target = tmp_path / "other" / "back"
    assert _backup(tmp_path, f"restore abcd1234 --to '{target}'") == (0, f"restic_python restore abcd1234 --to {target}")
    for wrong in ("setup now", "restore", "restore a b", "restore a --to", "snapshots x", "password x"):
        assert _backup(tmp_path, wrong)[0] == 2, wrong


def test_a_snapshot_is_never_restored_into_the_live_data(tmp_path):
    code, said = _backup(tmp_path, f"restore latest --to '{tmp_path / 'data' / 'files' / 'x'}'")
    assert code == 1 and "live data" in said and "restic_python" not in said
    assert not (tmp_path / "data" / "files").exists()
