"""The promise: putting old data back never lets anyone back in, nor locks a phone out. A token revoked since the backup stays
revoked and a phone paired since keeps working, both after a restore in Settings and after `curodav-ctl revert`."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest

from src import access_tokens, auto_backups
from tests.trust.conftest import Data

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def _restore(data: Data, tmp_path: Path):
    """A restore of the whole database, as Settings does it."""
    name = auto_backups.make(data.db, data.backups, "manual").name
    return lambda: auto_backups.restore_all(data.db, data.backups, name)


def _revert(data: Data, tmp_path: Path):
    """`curodav-ctl revert` on a pretend host whose update took its snapshot now; only systemd, root and the health check are stood in for."""
    base = tmp_path / "srv"
    for release in ("old", "new"):
        (base / "releases" / release).mkdir(parents=True)
    (base / "current").symlink_to(base / "releases" / "new")
    (base / "previous").symlink_to(base / "releases" / "old")
    snapshot = data.backups / "pre-update-1.sqlite"
    prelude = f"""
set -euo pipefail
CTL_PARTS='{SCRIPTS / "ctl"}'
for part in common core network radicale apps extras atlas adopt preview; do source "$CTL_PARTS/$part.sh"; done
APP_USER=$(id -un); BASE_DIR='{base}'; SHARED_DIR="$BASE_DIR"; DATA_DIR='{data.base}'; DB_FILE='{data.db}'; BACKUP_DIR='{data.backups}'
CURRENT_LINK="$BASE_DIR/current"; PREVIOUS_LINK="$BASE_DIR/previous"; SNAPSHOT_FILE="$BASE_DIR/record"; PREVIEW_FILE="$BASE_DIR/preview"
ENV_FILE="$BASE_DIR/.env"; LOCK_FILE="$BASE_DIR/lock"
trusted_file() {{ [ -f "$1" ]; }}
require_root() {{ :; }}; systemctl() {{ :; }}; health_check() {{ :; }}; runuser() {{ shift 3; "$@"; }}
"""

    def run(command: str) -> None:
        done = subprocess.run(["bash", "-c", prelude + command], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr

    run(f"snapshot_db '{snapshot}'")
    (base / "record").write_text(f"{snapshot}|{base / 'releases' / 'new'}")

    def back() -> None:
        run("cmd_revert --yes")
        assert (base / "current").resolve().name == "old"

    return back


@pytest.mark.parametrize("way", [_restore, _revert], ids=["restore in Settings", "curodav-ctl revert"])
def test_tokens_and_paired_phones_stay_as_they_are_now(data, tmp_path, way):
    with data.conn() as conn:
        lost_uid, lost = access_tokens.create_app_token(conn, "mini")
        kept = access_tokens.create_app_token(conn, "sound")[1]
        conn.execute("UPDATE tasks SET title = 'before'")
        conn.commit()
    put_back = way(data, tmp_path)
    with data.conn() as conn:
        assert access_tokens.revoke_token(conn, lost_uid)
        paired = access_tokens.create_app_token(conn, "purse")[1]
        conn.execute("UPDATE tasks SET title = 'after'")
        conn.commit()
    put_back()
    with data.conn() as conn:
        assert {r[0] for r in conn.execute("SELECT title FROM tasks")} == {"before"}, "the data did go back"
        assert access_tokens.check_token(conn, lost, None) is None, "revoked since: stays out"
        assert access_tokens.check_token(conn, paired, None), "paired since: stays in"
        assert access_tokens.check_token(conn, kept, None), "untouched: stays in"


@pytest.mark.parametrize("way", [_restore, _revert], ids=["restore in Settings", "curodav-ctl revert"])
def test_a_claude_connection_revoked_since_the_backup_stays_revoked(data, tmp_path, way):
    with data.conn() as conn:
        conn.execute("INSERT INTO oauth_clients (client_id, client_name, created_at) VALUES ('c1', 'Claude', '2026-11-01')")
        conn.execute("INSERT INTO api_tokens (uid, name, kind, client_id, token_hash, refresh_hash, created_at) VALUES ('t1', '', 'oauth', 'c1', 'h', 'r', '2026-11-01')")
        conn.commit()
    put_back = way(data, tmp_path)
    with data.conn() as conn:
        access_tokens.revoke_token(conn, "t1")
        conn.execute("INSERT INTO oauth_spent_refresh (refresh_hash, token_uid, expires_at) VALUES ('used', 't1', '2027-01-01')")
        conn.commit()
    put_back()
    with data.conn() as conn:
        assert conn.execute("SELECT revoked_at FROM api_tokens WHERE uid = 't1'").fetchone()[0]
        assert conn.execute("SELECT count(*) FROM oauth_spent_refresh").fetchone()[0] == 1, "a used refresh token stays used"


@pytest.mark.parametrize("way", [_restore, _revert], ids=["restore in Settings", "curodav-ctl revert"])
def test_a_backup_whose_token_table_lacks_a_newer_column_still_takes_todays_tokens(data, tmp_path, way):
    with sqlite3.connect(data.db) as conn:
        conn.execute("ALTER TABLE api_tokens DROP COLUMN last_used_at")
    conn.close()
    put_back = way(data, tmp_path)
    with sqlite3.connect(data.db) as conn:
        conn.execute("ALTER TABLE api_tokens ADD COLUMN last_used_at TEXT")
    conn.close()
    with data.conn() as conn:
        paired = access_tokens.create_app_token(conn, "purse")[0]
    put_back()
    with sqlite3.connect(data.db) as conn:
        assert [r[0] for r in conn.execute("SELECT uid FROM api_tokens")] == [paired]
    conn.close()
