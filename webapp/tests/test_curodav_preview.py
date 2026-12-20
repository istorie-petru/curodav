"""curodav-update --preview and --back on a pretend host in a temporary folder.

The whole flow runs for real: a git repository with a 'preview' branch is cloned, the database is snapshotted and restored with
SQLite, and the notes are copied with rsync. Only what needs root or a live service is stood in for: systemd, the build, the
migration check and the health check (a file says whether it passes).
"""

import sqlite3
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _host(tmp_path):
    """A host on release 5.7.1 with a database, one note, and a repository whose 'preview' branch holds 5.7.1-preview."""
    base = tmp_path / "srv"
    release = base / "releases" / "release_20261201_000000_aaaaaaa"
    (release / ".venv" / "bin").mkdir(parents=True)
    (release / ".venv" / "bin" / "python").write_text("")
    (release / ".venv" / "bin" / "python").chmod(0o755)
    (release / "VERSION").write_text("5.7.1\n")
    (base / "current").symlink_to(release)
    data = base / "shared" / "data"
    (data / "backups").mkdir(parents=True)
    (data / "files" / "Notes").mkdir(parents=True)
    (data / "files" / "Notes" / "plan.md").write_text("release text\n")
    (data / "files" / "photo.jpg").write_bytes(b"jpg")
    with sqlite3.connect(data / "cache.sqlite") as conn:
        conn.execute("CREATE TABLE schema_migrations (number INTEGER PRIMARY KEY, name TEXT, applied_at TEXT)")
        conn.execute("INSERT INTO schema_migrations VALUES (175, 'x', 'now')")
        conn.execute("CREATE TABLE notes (title TEXT)")
        conn.execute("INSERT INTO notes VALUES ('saved on the release')")
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "VERSION").write_text("5.7.1-preview.1\n")
    subprocess.run([*git, "add", "VERSION"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "p"], check=True)
    subprocess.run([*git, "branch", "preview"], check=True)
    (tmp_path / "healthy").write_text("")
    return base


def _run(tmp_path, command):
    base = tmp_path / "srv"
    prelude = f"""
set -euo pipefail
CTL_PARTS='{SCRIPTS / "ctl"}'
for part in common core network radicale apps extras atlas adopt preview; do source "$CTL_PARTS/$part.sh"; done
APP_USER=$(id -un)
BASE_DIR='{base}'; RELEASES_DIR="$BASE_DIR/releases"; SHARED_DIR="$BASE_DIR/shared"; DATA_DIR="$SHARED_DIR/data"
CURRENT_LINK="$BASE_DIR/current"; PREVIOUS_LINK="$BASE_DIR/previous"; DB_FILE="$DATA_DIR/cache.sqlite"
BACKUP_DIR="$DATA_DIR/backups"; SNAPSHOT_FILE="$SHARED_DIR/last_update_snapshot"; ENV_FILE="$SHARED_DIR/.env"
PREVIEW_FILE="$SHARED_DIR/preview"; LOCK_FILE='{tmp_path / "lock"}'
export CURODAV_REPO_URL='{tmp_path / "repo"}'
trusted_file() {{ [ -f "$1" ] && [ ! -L "$1" ]; }}
require_root() {{ :; }}; ensure_base_tools() {{ :; }}; secure_layout() {{ :; }}; ensure_uv() {{ :; }}; ensure_book_tools() {{ :; }}
check_free_space() {{ :; }}; chown() {{ :; }}; su() {{ :; }}; check_migrations() {{ :; }}
candidate_tools() {{ echo "candidate_tools $*" >> '{tmp_path / "tools.log"}'; }}
ensure_upload_limit() {{ :; }}; refresh_texign() {{ :; }}; atlas_cleanup_later() {{ :; }}
runuser() {{ shift 3; "$@"; }}
systemctl() {{ echo "systemctl $*" >> '{tmp_path / "systemctl.log"}'; }}
health_check() {{ [ -e '{tmp_path / "healthy"}' ]; }}
curl() {{ return 1; }}
build_release() {{ rsync -a --exclude .git "$1/" "$2/" && mkdir -p "$2/.venv/bin" && : > "$2/.venv/bin/python" && chmod +x "$2/.venv/bin/python"; }}
"""
    return subprocess.run(["bash", "-c", prelude + command], capture_output=True, text=True, timeout=120)


def _notes(base):
    with sqlite3.connect(base / "shared" / "data" / "cache.sqlite") as conn:
        return [row[0] for row in conn.execute("SELECT title FROM notes")]


def _write(base, title, migration=None):
    """What the preview's app would do: save something, maybe run a migration of its own."""
    with sqlite3.connect(base / "shared" / "data" / "cache.sqlite") as conn:
        conn.execute("INSERT INTO notes VALUES (?)", (title,))
        if migration:
            conn.execute("INSERT INTO schema_migrations VALUES (?, 'dev', 'now')", (migration,))


def test_a_preview_and_the_way_back_leave_the_release_and_its_data_as_they_were(tmp_path):
    base = _host(tmp_path)
    release = (base / "current").resolve()
    done = _run(tmp_path, "cmd_preview --yes 2>&1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (base / "current").resolve().name.startswith("preview_")
    record = (base / "shared" / "preview").read_text()
    assert f"release={release}" in record and "migrations=175 " in record
    assert len(list((base / "shared" / "data" / "backups").glob("pre-preview-*.sqlite"))) == 1
    assert "install" in (tmp_path / "tools.log").read_text()  # the candidate's own packages, as its update would add them

    # the preview saves data, changes a note and migrates; while it runs nothing else moves the server
    _write(base, "saved on the preview", migration=176)
    (base / "shared" / "data" / "files" / "Notes" / "plan.md").write_text("preview text\n")
    for other in ("cmd_update", "cmd_revert --yes"):
        refused = _run(tmp_path, f"{other} 2>&1")
        assert refused.returncode == 1 and "curodav-update --back" in refused.stdout, other

    done = _run(tmp_path, "cmd_back --yes 2>&1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (base / "current").resolve() == release
    assert _notes(base) == ["saved on the release"]
    assert not (base / "shared" / "preview").exists()
    assert not list((base / "releases").glob("preview_*"))
    kept = list((base / "shared" / "data" / "backups").glob("preview-data-*.sqlite"))
    assert len(kept) == 1  # the preview's data is kept aside
    assert (base / "shared" / "data" / "files" / "Notes" / "plan.md").read_text() == "preview text\n"  # notes only on request
    assert (base / "shared" / "data" / "files" / "photo.jpg").exists()


def test_back_with_restore_notes_puts_the_notes_back_and_keeps_new_ones(tmp_path):
    base = _host(tmp_path)
    assert _run(tmp_path, "cmd_preview --yes").returncode == 0
    notes = base / "shared" / "data" / "files" / "Notes"
    (notes / "plan.md").write_text("preview text\n")
    (notes / "new.md").write_text("written during the preview\n")
    done = _run(tmp_path, "cmd_back --yes --restore-notes 2>&1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (notes / "plan.md").read_text() == "release text\n"
    assert (notes / "new.md").exists()


def test_a_preview_that_fails_its_health_check_leaves_the_release_running(tmp_path):
    base = _host(tmp_path)
    release = (base / "current").resolve()
    (tmp_path / "healthy").unlink()
    done = _run(tmp_path, "cmd_preview --yes 2>&1")
    assert done.returncode == 1
    assert (base / "current").resolve() == release
    assert not (base / "shared" / "preview").exists()
    assert not list((base / "releases").glob("preview_*"))
    assert _notes(base) == ["saved on the release"]


def test_a_newer_preview_after_one_that_migrated_starts_from_the_release_data(tmp_path):
    base = _host(tmp_path)
    assert _run(tmp_path, "cmd_preview --yes").returncode == 0
    _write(base, "saved on the first preview", migration=176)
    repo = tmp_path / "repo"
    (repo / "VERSION").write_text("5.7.1-preview.2\n")
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "p2"], check=True)
    subprocess.run(["git", "-C", str(repo), "branch", "-f", "preview"], check=True)
    done = _run(tmp_path, "cmd_preview 2>&1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _notes(base) == ["saved on the release"]
    assert (base / "current").resolve().joinpath("VERSION").read_text() == "5.7.1-preview.2\n"
    assert len(list((base / "releases").glob("preview_*"))) == 1
    assert "release=" + str(base / "releases" / "release_20261201_000000_aaaaaaa") in (base / "shared" / "preview").read_text()


def test_a_newer_preview_without_migrations_keeps_the_preview_data(tmp_path):
    base = _host(tmp_path)
    assert _run(tmp_path, "cmd_preview --yes").returncode == 0
    _write(base, "saved on the first preview")
    done = _run(tmp_path, "cmd_preview --force 2>&1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _notes(base) == ["saved on the release", "saved on the first preview"]


def test_back_without_a_preview_changes_nothing(tmp_path):
    base = _host(tmp_path)
    done = _run(tmp_path, "cmd_back --yes 2>&1")
    assert done.returncode == 1 and "No preview is running" in done.stdout
    assert (base / "current").resolve().name.startswith("release_")


def test_the_commands_reach_the_preview_part():
    for args in (["--preview", "--nope"], ["--back", "--nope"], ["--dry-run", "--preview", "--nope"]):
        done = subprocess.run(["bash", str(SCRIPTS / "curodav-ctl"), "update", *args], capture_output=True, text=True, timeout=60)
        assert done.returncode == 2 and ("--preview" in done.stderr or "--back" in done.stderr), args


def test_the_candidate_names_the_packages_its_own_ctl_asks_for(tmp_path):
    """candidate_tools reads the candidate's common part, not the installed one: a package added in the release shows now."""
    parts = tmp_path / "cand" / "scripts" / "ctl"
    parts.mkdir(parents=True)
    (parts / "common.sh").write_text("missing_base_tools() { echo g++; }\nmissing_book_tools() { :; }\n")
    done = subprocess.run(["bash", "-c", f"source '{SCRIPTS / 'ctl' / 'common.sh'}'; source '{SCRIPTS / 'ctl' / 'preview.sh'}'; "
                           f"candidate_tools '{tmp_path / 'cand'}' list"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.split()[0] == "g++", done.stderr
