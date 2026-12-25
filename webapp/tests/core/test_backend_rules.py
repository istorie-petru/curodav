"""Core tests for the backend rules (rules/backend-conventions.md): routers hold no SQL, nothing but the clock helper
reads the wall clock, and every route requires a session unless it is allow-listed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from src import auth, main
from tests.route_walk import every_route

ROUTERS = Path(__file__).resolve().parents[2] / "src" / "routers"
PUBLIC_ROUTE_PREFIXES = ("/static", "/public/")
PUBLIC_ROUTES = {"/login", "/health"}
# OAuth discovery, registration and token exchange are public by design (RFC 8414, 9728, 7591, 6749); every other API
# path answers 401 without a bearer token, which the walk below already accepts.
OAUTH_PUBLIC_ROUTES = {"/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp",
                       "/.well-known/oauth-authorization-server", "/oauth/register", "/oauth/token"}


def _code(path: Path) -> str:
    """The module's source without comments and docstrings, so only real calls are searched."""
    text = re.sub(r'""".*?"""', "", path.read_text(encoding="utf-8"), flags=re.S)
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


@pytest.mark.parametrize("router", sorted(ROUTERS.glob("*.py")), ids=lambda p: p.name)
def test_routers_run_no_sql(router):
    assert not re.search(r"\.(execute|executemany|executescript)\(", _code(router)), \
        f"{router.name} must call a db accessor instead of running SQL"


@pytest.mark.parametrize("router", sorted(ROUTERS.glob("*.py")), ids=lambda p: p.name)
def test_routers_do_not_read_the_wall_clock(router):
    assert not re.search(r"date\.today\(\)|datetime\.(now|utcnow)\(|time\.time\(\)", _code(router)), \
        f"{router.name} must use src.clock"


@pytest.fixture(scope="module")
def locked_client(tmp_path_factory):
    import os

    os.environ["CC_DB_PATH"] = str(tmp_path_factory.mktemp("auth") / "cache.sqlite")
    os.environ["CC_AUTH_USERNAME"] = "alice"
    os.environ["CC_AUTH_PASSWORD"] = "s3cret-pass"
    os.environ.pop("CC_SKIP_AUTH", None)
    try:
        with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as client:
            yield client
    finally:
        os.environ.pop("CC_AUTH_USERNAME", None)
        os.environ.pop("CC_AUTH_PASSWORD", None)


def test_every_route_requires_a_session_unless_allow_listed(locked_client):
    open_routes = []
    walked = every_route(locked_client.app)
    assert len(walked) > 500, "the walk reaches the routes inside included routers"
    for method, path in walked:
        if "{" in path or path in PUBLIC_ROUTES or path in OAUTH_PUBLIC_ROUTES or path.startswith(PUBLIC_ROUTE_PREFIXES):
            continue
        response = locked_client.request(method, path)
        if response.status_code not in (302, 303, 401, 403, 404) or (  # 404: a module that is off hides its routes
            response.status_code in (302, 303) and "/login" not in response.headers.get("location", "")
            and "/setup" not in response.headers.get("location", "")
        ):
            open_routes.append((method, path, response.status_code))
    assert not open_routes, f"Routes reachable without a session: {open_routes}"


SRC = Path(__file__).resolve().parents[2] / "src"
MAX_MODULE_LINES = 2200
OVERSIZED: set[str] = set()


def test_no_module_is_over_the_size_limit():
    over = {
        str(path.relative_to(SRC)): len(path.read_text(encoding="utf-8").splitlines())
        for path in SRC.rglob("*.py")
        if "__pycache__" not in path.parts
    }
    over = {name: lines for name, lines in over.items() if lines > MAX_MODULE_LINES and name not in OVERSIZED}
    assert not over, f"Split these modules (limit {MAX_MODULE_LINES} lines): {over}"


def test_logging_goes_through_the_one_helper():
    """No print and no ad hoc logger outside `log.py`; the helper hides secret values at runtime."""
    import re

    src = Path(__file__).resolve().parents[2] / "src"
    offenders = []
    for path in sorted(src.rglob("*.py")):
        if path.name == "log.py" or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*print\(|logging\.getLogger\(", text, re.M):
            offenders.append(path.name)
    assert not offenders, f"use src/log.py's get_logger: {offenders}"


SRC = Path(__file__).resolve().parents[2] / "src"
# Reviewed 2026-10-25: every f-string SQL in these files interpolates a table, column or placeholder list taken from a
# fixed code-side list or from an allow-listed sync field set, never a request value. New files must not be added here
# without the same review.
F_STRING_SQL_FILES = {
    "db/citation_library.py", "db/contacts.py", "db/core.py", "db/events.py", "db/labels.py", "db/notebook.py", "db/pages.py", "db/sync.py", "db/tasks.py", "api_activity.py", "api_history.py", "auto_backups.py", "api_service.py", "finance.py", "migrations.py", "migrations_citations.py", "migrations_library.py", "migrations_media.py", "db/media.py", "calibre_library.py", "offline_sync.py", "search_index.py", "secret_store.py", "citation_handles.py",
    "db/allocations.py", "migrations_time.py", "music_loudness.py",  # reviewed 2026-12-22: "?" placeholder lists, a fixed column list and literal fragments
    "sources.py", "migrations_sources.py", "notebook_markdown_names.py",  # reviewed 2026-12-22: a fixed column list and "LIKE ?" fragments joined in code, every value bound; PRAGMA of fixed table names
    "db/organisations.py",  # reviewed 2026-12-18: placeholder lists and a fixed CASE fragment only
    "study_page.py", "tags.py", "tags_legacy.py", "university_plan.py", "book_annotations.py",
    "music.py", "explorer_music.py", "files_tree.py", "explorer_files.py",  # reviewed 2026-11-28: fixed table/column lists and code-side WHERE fragments only
    "feeds.py",  # reviewed 2026-12-06: column names come from a fixed tuple and WHERE fragments are literals joined in code, every value is bound
    "art_edit.py", "art_import.py", "art_images.py",  # reviewed 2026-12-01: table and column names are the modules' own tuples and dict keys, never request keys
    "apps/captures/store.py", "apps/captures/timeline.py", "apps/captures/albums.py",  # reviewed 2026-12-07: only "?" placeholder lists and code-side WHERE fragments built from literals; every value is bound
    "apps/captures/search.py", "apps/captures/folders.py",  # reviewed 2026-12-08: code-side WHERE fragments and the shown filter only; every value is bound
    "apps/captures/similar.py",  # reviewed 2026-12-09, again 2026-12-20 with `owner = ?` in every one: every value is bound
    "apps/captures/split.py",  # reviewed 2026-12-20: table names from its own COPIED tuple or sqlite_master, columns from PRAGMA table_info; values bound
    "apps/captures/ai/people.py", "apps/captures/ai/smart.py",  # reviewed 2026-12-20: the fixed SHOWN condition and "?" lists; values bound
    "apps/captures/ai/work.py",  # reviewed 2026-12-20: SHOWN and a task name checked against TASKS; values bound
    "apps/captures/sharing.py",  # reviewed 2026-12-20: SHOWN and conditions built here from album rules (albums.rules_where); values bound
    "apps/captures/immich.py",  # reviewed 2026-12-20: column names from a fixed dict of Immich details; values bound
    "apps/captures/videos.py",  # reviewed 2026-12-20: _LEFT is a fixed condition with the TRIES constant; values bound
    "stable_ids.py",  # reviewed 2026-12-21: table and column names are literals of its callers in code; every value is bound
    "hub_links.py",  # reviewed 2026-12-23: WHERE fragments are literals joined in code; every value is bound
    "apps/split_plan.py",  # reviewed 2026-12-23: table names from table_owners and sqlite_master, column counts from PRAGMA; read-only hub
    "module_kit.py",  # reviewed 2026-12-06: only "?" placeholder lists and code-side WHERE and ORDER fragments; every value is bound
}


def test_f_string_sql_is_limited_to_reviewed_files():
    pattern = re.compile(r"\.(execute|executemany|executescript)\(\s*f[\"']")
    found = {str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if pattern.search(_code(p))}
    assert found <= F_STRING_SQL_FILES, f"unreviewed f-string SQL in {sorted(found - F_STRING_SQL_FILES)}"
