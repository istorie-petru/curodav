"""curodav-ctl system: the watchdog that restarts a frozen Curodav (or one whose background job stopped), automatic security
updates and the host's status rows. Nothing here needs root: systemctl, curl and the rest are stubbed in a temporary folder."""

from __future__ import annotations

import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
CTL = SCRIPTS / "curodav-ctl"


def _run(tmp_path, script: str) -> str:
    prelude = f"""
set -euo pipefail
CTL_PARTS='{SCRIPTS / "ctl"}'
for part in common core network radicale apps extras atlas adopt preview system; do source "$CTL_PARTS/$part.sh"; done
WATCHDOG_STATE='{tmp_path / "wd"}'
LOCK_FILE='{tmp_path / "lock"}'
CURRENT_LINK='{tmp_path / "current"}'
UNATTENDED_CONF='{tmp_path / "52unattended"}'
require_root() {{ :; }}
logger() {{ shift 2; echo "LOG: $*"; }}
systemctl() {{
  case "$*" in
    *is-active*) [ "${{ACTIVE:-1}}" = 1 ] ;;
    *ActiveEnterTimestampMonotonic*) echo 1 ;;
    restart*) echo "RESTARTED"; ;;
    *) : ;;
  esac
}}
http_code() {{ echo "${{CODE:-200}}"; }}
"""
    (tmp_path / "current").mkdir(exist_ok=True)
    link = tmp_path / "current_link"
    if not link.is_symlink():
        link.symlink_to(tmp_path / "current")
    done = subprocess.run(["bash", "-c", prelude + f"CURRENT_LINK='{link}'\n" + script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _looks(tmp_path, n: int, code: str, active: int = 1) -> str:
    return _run(tmp_path, f"for i in $(seq 1 {n}); do ACTIVE={active} CODE={code} system_watchdog; done")


def test_a_frozen_app_is_restarted_after_three_looks_in_a_row(tmp_path):
    out = _looks(tmp_path, 2, "000")
    assert "RESTARTED" not in out and "Look 2 of 3 failed (frozen" in out
    out = _looks(tmp_path, 1, "000")
    assert "RESTARTED" in out and (tmp_path / "wd" / "last-restart").exists()
    assert (tmp_path / "wd" / "misses").read_text().strip() == "0"


def test_one_good_answer_starts_the_count_again(tmp_path):
    _looks(tmp_path, 2, "000")
    _looks(tmp_path, 1, "200")
    assert "RESTARTED" not in _looks(tmp_path, 2, "000")


def test_a_stopped_background_job_restarts_the_app_at_most_every_six_hours(tmp_path):
    assert "RESTARTED" in _looks(tmp_path, 3, "503")
    out = _looks(tmp_path, 3, "503")
    assert "RESTARTED" not in out and "waiting" in out
    assert "RESTARTED" in _looks(tmp_path, 3, "000")  # a frozen app is always restarted


def test_an_app_stopped_on_purpose_or_in_an_update_is_left_alone(tmp_path):
    assert "RESTARTED" not in _looks(tmp_path, 5, "000", active=0)
    out = _run(tmp_path, f"exec 9>'{tmp_path / 'lock'}'; flock 9; for i in 1 2 3 4; do CODE=000 system_watchdog; done")
    assert "RESTARTED" not in out and "Look" not in out


def test_autoupdate_writes_security_and_cloudflared_origins_and_never_reboots(tmp_path):
    lists = tmp_path / "lists"
    lists.mkdir()
    out = _run(tmp_path, f"""
dpkg() {{ return 0; }}; apt-get() {{ :; }}; unattended-upgrade() {{ return 0; }}
cloudflared_origin() {{ echo cloudflared; }}
system_autoupdate on
cat "$UNATTENDED_CONF"
""")
    assert "label=Debian-Security" in out and '"origin=cloudflared";' in out and 'Automatic-Reboot "false"' in out
    assert "Automatic updates are on" in out


def test_status_names_updates_clock_watchdog_and_disk(tmp_path):
    out = _run(tmp_path, """
timedatectl() { case "$*" in *NTPSynchronized*) echo no ;; *) echo Europe/Bucharest ;; esac; }
has_unit() { return 1; }
SHARED_DIR=/tmp
system_status
""")
    names = [line.split()[0] for line in out.splitlines() if line.strip()]
    assert names == ["updates", "clock", "watchdog", "disk"]
    assert "not synchronised" in out and "autoupdate on" in out


def test_help_and_dispatch_know_the_system_part():
    done = subprocess.run(["bash", str(CTL), "help"], capture_output=True, text=True, timeout=60)
    assert "system autoupdate on | off" in done.stdout
    done = subprocess.run(["bash", str(CTL), "system", "nonsense"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "system status" in done.stderr


def test_the_voice_service_gets_a_growing_wait_and_a_pinned_version():
    text = (SCRIPTS / "ctl" / "system.sh").read_text() + (SCRIPTS / "ctl" / "extras.sh").read_text()
    assert "RestartSteps=10" in text and "RestartMaxDelaySec=1h" in text and "StartLimitIntervalSec=0" in text
    assert '"piper-tts[http]==${PIPER_VERSION}"' in text and "--upgrade \"piper-tts" not in text
