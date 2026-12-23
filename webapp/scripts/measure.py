"""Measures Curodav on a throwaway copy of real data: every GET of /api/v1, the main writes, the main pages and the web apps' first
load, startup, the migration check and search. In this process, with a token, so the numbers are the server's own time.

    ./measure.sh                                  copy of ~/curodav-copy.sqlite, music from ~/Music, 5 runs a call
    ./measure.sh --seed 5000                      adds made-up rows (tasks, events, notes, contacts, books, money...) where the copy has few
    ./measure.sh --out base.json                  writes the numbers; --compare base.json flags what got 20 % slower
    ./measure.sh --only api,pages                 api, writes, pages, apps, startup, search

The copy and everything the app makes go to ~/.cache/curodav-measure/<run>/ and are removed afterwards (--keep keeps them). The
source database and the music folder are only read: an audit hook refuses any write under them, under ~/.curodav and
any connection away from this machine, so no mail, push or sync leaves it. canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import socket
import sqlite3
import statistics
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

WEBAPP = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".cache" / "curodav-measure"
REAL_HOME = Path.home()
SLOWER = 1.2  # --compare: what counts as a regression
FAST_ENOUGH_MS = 30  # below this a change is noise, whatever its share


# ---------------------------------------------------------------- safety: read-only sources, no network

_protected: list[str] = []
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _guarded(path: Any) -> bool:
    if not isinstance(path, (str, bytes, os.PathLike)) or isinstance(path, int):
        return False
    real = os.path.realpath(os.fsdecode(path))
    return any(real == p or real.startswith(p + os.sep) for p in _protected)


def _audit(event: str, args: tuple) -> None:
    if event == "open":
        path, mode, flags = args
        writes = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (mode is None and isinstance(flags, int) and flags & _WRITE_FLAGS)
        if writes and _guarded(path):
            raise PermissionError(f"measure: {path} is only read")
    elif event in ("os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime", "os.truncate", "shutil.rmtree"):
        if args and _guarded(args[0]):
            raise PermissionError(f"measure: {args[0]} is only read")
    elif event in ("os.rename", "os.link", "shutil.move", "shutil.copyfile", "shutil.copytree"):
        if any(_guarded(a) for a in args[:2]):
            raise PermissionError(f"measure: {args[:2]} is only read")
    elif event == "os.symlink":
        if _guarded(args[1]):
            raise PermissionError(f"measure: {args[1]} is only read")
    elif event == "socket.connect":
        address = args[1]
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"measure: no connection to {address[0]}")
    elif event == "socket.getaddrinfo":
        if args[0] not in (None, "localhost", "127.0.0.1", "::1", "testserver", b"localhost"):
            raise socket.gaierror(f"measure: no lookup of {args[0]}")


# ---------------------------------------------------------------- the copy

def prepare(source: Path | None, music: Path | None, keep: bool) -> Path:
    run = CACHE / f"run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    data = run / "data"
    data.mkdir(parents=True)
    if source is not None:  # else a new database, which the app makes on its first start
        src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        dst = sqlite3.connect(data / "curodav.sqlite")
        src.backup(dst)  # a consistent copy even while the source is in use
        src.close()
        dst.close()
    home = run / "home"
    home.mkdir()
    os.environ.update({
        "HOME": str(home), "CC_DB_PATH": str(data / "curodav.sqlite"), "CC_BACKUP_DIR": str(data / "backups"), "CC_FILES_DIR": str(data / "files"),
        "CC_PHOTO_CACHE_DIR": str(data / "photo_cache"), "CC_MACHINE_SYNCTHING": "off", "CC_RESTIC_BIN": "", "CC_SKIP_AUTH": "1",
        "CC_DEPLOY_MODE": "local", "CC_MUSIC_DIR": str(music) if music else "", "TMPDIR": str(run / "tmp"),
    })
    for name in [k for k in os.environ if k.startswith("CURODAV_")]:
        del os.environ[name]  # the CURODAV_X names would win over the CC_X ones set here
    (run / "tmp").mkdir()
    _protected.extend(os.path.realpath(p) for p in (*([source] if source else []), REAL_HOME / ".curodav", REAL_HOME / ".command_center_web", *(m for m in [music] if m)))
    _protected.extend(os.path.realpath(str(source) + suffix) for suffix in ("-wal", "-shm") if source)
    sys.addaudithook(_audit)
    return run


def all_modules_on() -> None:
    from src import modules

    os.environ["CC_MODULES"] = ",".join(sorted(modules.MODULES)) if modules.MODULES else "notebook,library,finance,academic"
    for name in ("texign", "captures"):  # their own processes would run outside these guards
        modules.WORKERS.pop(name, None)


# ---------------------------------------------------------------- made-up rows

SEED_TABLES = ("tasks", "events", "notebook_documents", "contacts", "finance_transactions", "citations", "media_entries", "feed_articles")


def _value(column: str, kind: str, n: int, now: str) -> Any:
    kind = (kind or "").upper()
    if column in ("uid", "id") and "INT" not in kind:
        return str(uuid.uuid4())
    if column.endswith(("_at", "_on")) or column in ("date", "day", "start", "end", "published"):
        return now
    if "INT" in kind or "BOOL" in kind:
        return n % 2 if column.startswith(("is_", "has_")) else n
    if "REAL" in kind or "FLOA" in kind:
        return float(n)
    return f"{column.replace('_', ' ')} {n}"


def _made(column: sqlite3.Row, n: int, now: str) -> Any:
    """A value for a column of a table that has no rows to copy: its default where it has one, else one made from its name."""
    name, default = column["name"], column["dflt_value"]
    if name in ("title", "name", "full_name", "description", "type") or default is None:
        return _value(name, column["type"], n, now) if column["notnull"] or name in ("title", "name", "full_name", "description") else None
    if default.startswith("'"):
        return default[1:-1]
    try:
        return float(default) if "." in default else int(default)
    except ValueError:
        return now  # CURRENT_TIMESTAMP and the like


def seed(db_path: Path, rows: int) -> dict[str, int]:
    """Copies each table's own rows (new uids, numbered titles) up to `rows`; a table with none gets rows made from its columns."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    made: dict[str, int] = {}
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    for table in SEED_TABLES:
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        if not info:
            continue
        have = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if have >= rows:
            continue
        unique = {r["name"] for idx in conn.execute(f"PRAGMA index_list({table})").fetchall() if idx["unique"]
                  for r in conn.execute(f"PRAGMA index_info({idx['name']})").fetchall()}
        unique |= {c["name"] for c in info if c["pk"]}
        auto = {c["name"] for c in info if c["pk"] and "INT" in (c["type"] or "").upper()}
        samples = [dict(r) for r in conn.execute(f"SELECT * FROM {table} LIMIT 50")]
        columns = [c["name"] for c in info if c["name"] not in auto]
        batch = []
        for n in range(have, rows):
            base = dict(random.choice(samples)) if samples else {c["name"]: _made(c, n, now) for c in info}
            for c in info:
                name = c["name"]
                if name in unique and name not in auto:
                    base[name] = _value(name, c["type"], n, now) if name not in ("uid", "id") else str(uuid.uuid4())
                elif base.get(name) is None and c["notnull"] and c["dflt_value"] is None:
                    base[name] = _value(name, c["type"], n, now)
                if name == "title" and isinstance(base.get(name), str):
                    base[name] = f"{base[name].split(' #')[0]} #{n}"
            batch.append([base.get(c) for c in columns])
        marks = ", ".join("?" * len(columns))
        try:
            conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})", batch)
            conn.commit()
            made[table] = rows - have
        except sqlite3.Error as exc:
            conn.rollback()
            made[table] = 0
            print(f"seed: {table} skipped ({exc})", file=sys.stderr)
    conn.close()
    return made


# ---------------------------------------------------------------- timing

def _timing(response) -> tuple[float, int]:
    """The server's own numbers from its Server-Timing header: database time and number of queries."""
    found = response.headers.get("server-timing", "")
    db_ms = re.search(r"db;dur=([\d.]+)", found)
    queries = re.search(r'desc="(\d+) queries"', found)
    return (float(db_ms.group(1)) if db_ms else 0.0, int(queries.group(1)) if queries else 0)


def timed(client, method: str, url: str, runs: int, **kwargs) -> dict[str, Any]:
    times, status, size, db_ms, queries = [], 0, 0, 0.0, 0
    first, first_queries = None, 0
    for n in range(max(1, runs)):
        started = time.perf_counter()
        response = client.request(method, url, **kwargs)
        spent = (time.perf_counter() - started) * 1000
        times.append(spent)
        status, size = response.status_code, len(response.content)
        db_ms, queries = _timing(response)
        if first is None:
            first, first_queries = spent, queries
    ordered = sorted(times)
    return {"status": status, "first_ms": round(first, 1), "p50_ms": round(statistics.median(ordered), 1),
            "p95_ms": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 1),
            "best_ms": round(ordered[0], 1), "bytes": size, "db_ms": round(db_ms, 1), "queries": queries,
            "first_queries": first_queries}


def _items(answer: Any) -> list[dict]:
    """The first list of objects in an answer, looked for one level down too."""
    if isinstance(answer, list):
        return [a for a in answer if isinstance(a, dict)]
    if isinstance(answer, dict):
        for value in answer.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return value
        for value in answer.values():
            if isinstance(value, dict):
                found = _items(value)
                if found:
                    return found
    return []


QUERY_DEFAULTS = {"q": "the", "path": "", "name": "a", "title": "a", "start": "2026-01-01", "end": "2026-12-31", "kind": "book", "words": "the",
                  "url": "https://example.com", "text": "the", "range": "year", "days": "30"}
SKIP_CALLS = ("match-songs", "identify", "lyrics/{track_id}/search", "/search/online", "browse", "/discover", "find-new", "/lookup",
              "media/search", "openapi.json")  # ask other services, which the guard refuses anyway


def api_routes(app) -> list[Any]:
    """Every GET of the contract but Captures', whose worker is not started here."""
    from src import api_contract

    return [r for router in api_contract._routers() for r in router.routes if getattr(r, "methods", None) and "GET" in r.methods
            and r.path.startswith("/api/v1") and not r.path.startswith("/api/v1/captures") and not any(s in r.path for s in SKIP_CALLS)]


def _fill(route, known: dict[str, list[dict]]) -> str | None:
    """The route's address with its path parameters taken from a list answer that came before it; None when none fits."""
    path = route.path
    for name in re.findall(r"\{(\w+)(?::\w+)?\}", path):
        head = path.split("{", 1)[0].rstrip("/")
        pool = next((v for k, v in sorted(known.items(), key=lambda kv: -len(kv[0])) if head.startswith(k) or k.startswith(head)), [])
        value = next((str(i[key]) for i in pool for key in (name, "uid", "id", "name", "path") if i.get(key) not in (None, "")), None)
        if value is None:
            return None
        path = re.sub(r"\{" + name + r"(?::\w+)?\}", value.replace("/", "%2F") if ":path" not in route.path else value, path, count=1)
    return path


def measure_api(client, app, token: str, runs: int) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    known: dict[str, list[dict]] = {}
    results: dict[str, Any] = {}
    routes = sorted(api_routes(app), key=lambda r: (r.path.count("{"), r.path))
    for route in routes:
        url = _fill(route, known)
        if url is None:
            results[f"GET {route.path}"] = {"skipped": "nothing to name in it"}
            continue
        required = [p.name for p in route.dependant.query_params if p.field_info.is_required()]
        params = {name: QUERY_DEFAULTS.get(name, "a") for name in required}
        try:
            result = timed(client, "GET", url, runs, headers=headers, params=params)
        except Exception as exc:  # with --check every answer is held to its model (api_contract.STRICT)
            if type(exc).__name__ != "ContractError":
                raise
            results[f"GET {route.path}"] = {"contract": str(exc)}
            continue
        results[f"GET {route.path}"] = result
        if result["status"] == 200 and "{" not in route.path:
            try:
                answer = client.get(url, headers=headers, params=params).json()
            except ValueError:
                continue
            found = _items(answer)
            if found:
                known[route.path] = found[:3]
    return results


WRITES = (
    ("POST", "/api/v1/tasks", {"title": "Measured task"}, "DELETE", "/api/v1/tasks/{uid}"),
    ("POST", "/api/v1/events", {"title": "Measured event", "start_at": "2026-12-30T10:00", "end_at": "2026-12-30T11:00"}, "DELETE", "/api/v1/events/{uid}"),
    ("POST", "/api/v1/notes", {"title": "Measured note", "markdown": "Some words and a [[link]]."}, None, None),
)


def measure_writes(client, token: str, runs: int) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    results: dict[str, Any] = {}
    for method, url, body, undo, undo_url in WRITES:
        times, last = [], None
        for _ in range(max(1, runs)):
            started = time.perf_counter()
            last = client.request(method, url, json=body, headers=headers)
            times.append((time.perf_counter() - started) * 1000)
            made = last.json() if last.status_code < 300 else {}
            if undo and made.get("uid"):
                client.request(undo, undo_url.format(uid=made["uid"]), headers=headers)
        db_ms, queries = _timing(last)
        results[f"{method} {url}"] = {"status": last.status_code, "first_ms": round(times[0], 1), "p50_ms": round(statistics.median(times), 1),
                                      "p95_ms": round(max(times), 1), "bytes": len(last.content), "db_ms": db_ms, "queries": queries}
    return results


PAGES = ("/", "/tasks", "/calendar", "/contacts", "/notebook", "/explorer", "/library", "/settings", "/settings/general", "/settings/data",
         "/settings/backups", "/habits", "/finance", "/university", "/search?q=the", "/labels", "/documents", "/teaching",
         "/sound", "/plack", "/pineart", "/captures")
STATIC = re.compile(r'<(?:script[^>]+src|link[^>]+href)="(/static/[^"]+)"')


def measure_pages(client, runs: int, pages=PAGES) -> dict[str, Any]:
    results: dict[str, Any] = {}
    seen: dict[str, int] = {}
    for page in pages:
        result = timed(client, "GET", page, runs)
        if result["status"] != 200:
            results[f"page {page}"] = result
            continue
        html = client.get(page).text
        files = sorted(set(STATIC.findall(html)))
        sizes = []
        for url in files:
            if url not in seen:
                answer = client.get(url, headers={"Accept-Encoding": "gzip"})
                seen[url] = len(answer.content) if answer.status_code == 200 else 0
            sizes.append(seen[url])
        results[f"page {page}"] = {**result, "static_files": len(files), "static_bytes": sum(sizes)}
    return results


def measure_search(client, token: str, runs: int) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    out = {}
    for words in ("the", "kant", "2026", "a"):
        out[f"search {words!r}"] = timed(client, "GET", "/api/v1/search", runs, headers=headers, params={"q": words})
    out["page search 'the'"] = timed(client, "GET", "/search", runs, params={"q": "the"})
    return out


SINCE_LISTS = ("/api/v1/media/music/tracks", "/api/v1/media/items", "/api/v1/media/art")


def measure_since(client, token: str, runs: int) -> dict[str, Any]:
    """The long lists whole, and asked again with the cursor of the last answer (nothing changed in between)."""
    headers = {"Authorization": f"Bearer {token}"}
    out: dict[str, Any] = {}
    for url in SINCE_LISTS:
        first = client.get(url, headers=headers)
        cursor = first.json().get("cursor") if first.status_code == 200 else None
        if not cursor:
            continue
        out[f"GET {url} whole"] = timed(client, "GET", url, runs, headers=headers)
        out[f"GET {url} since its cursor"] = timed(client, "GET", url, runs, headers=headers, params={"since": cursor})
    return out


def measure_backup(client, app) -> dict[str, Any]:
    """A backup's window (what differs from now), the first time and after: a backup of the copy is made for it."""
    from src import auto_backups

    settings = app.state.settings
    made = auto_backups.make(Path(settings.db_path), Path(settings.backup_dir), "evening")
    url = f"/settings/backups/{made.name}"
    first = timed(client, "GET", url, 1)
    again = timed(client, "GET", url, 3)
    from src import db

    with db.connect(Path(settings.db_path)) as conn:  # something to differ, so the next backup is a new one
        conn.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES ('measure_backup', ?)", (str(time.time()),))
        conn.commit()
    ahead = auto_backups.make(Path(settings.db_path), Path(settings.backup_dir), "morning")
    auto_backups.unpack_ahead(ahead).join()  # as the scheduler does after each backup it makes
    unpacked = timed(client, "GET", f"/settings/backups/{ahead.name}", 1)
    return {"backup window, first open": first, "backup window, opened again": again, "backup window, first open, unpacked ahead": unpacked}


def measure_media(client, token: str) -> dict[str, Any]:
    """What Sound's first screen asks for at once: covers never made before (one after another, then twenty at a time, as a
    grid of albums asks), the start of a stream as a player asks, and artists' pictures."""
    from concurrent.futures import ThreadPoolExecutor

    headers = {"Authorization": f"Bearer {token}"}
    songs = client.get("/api/v1/media/music/tracks", headers=headers).json().get("items", [])
    with_cover = [t for t in songs if t.get("has_cover")]
    out: dict[str, Any] = {}
    if not with_cover:
        return out

    def one(url: str, **kw) -> tuple[float, int, int]:
        started = time.perf_counter()
        answer = client.get(url, headers={**headers, **kw.pop("extra", {})}, **kw)
        return (time.perf_counter() - started) * 1000, answer.status_code, len(answer.content)

    def summary(found: list[tuple[float, int, int]], wall: float | None = None) -> dict[str, Any]:
        times = sorted(f[0] for f in found)
        return {"status": max(f[1] for f in found), "first_ms": round(found[0][0], 1), "p50_ms": round(statistics.median(times), 1),
                "best_ms": round(times[0], 1), "p95_ms": round(times[min(len(times) - 1, int(len(times) * 0.95))], 1),
                "bytes": int(statistics.median(f[2] for f in found)), "n": len(found), **({"wall_ms": round(wall, 1)} if wall else {})}

    step = max(1, len(with_cover) // 60)
    picked = with_cover[::step][:60]
    out["cover, never made, one by one"] = summary([one(f"/api/v1/media/music/tracks/{t['id']}/cover", params={"size": 300}) for t in picked[:20]])
    started = time.perf_counter()
    with ThreadPoolExecutor(20) as pool:
        found = list(pool.map(lambda t: one(f"/api/v1/media/music/tracks/{t['id']}/cover", params={"size": 300}), picked[20:60]))
    out["cover, never made, 20 at once"] = summary(found, (time.perf_counter() - started) * 1000)
    out["cover, made before"] = summary([one(f"/api/v1/media/music/tracks/{t['id']}/cover", params={"size": 300}) for t in picked[:20]])
    others = with_cover[1::step][:25]  # the hub's own route (Explorer, the kit's player), as a list of 25 songs asks at once
    started = time.perf_counter()
    with ThreadPoolExecutor(25) as pool:
        found = list(pool.map(lambda t: one(f"/music/track/{t['id']}/cover", params={"size": 300}), others))
    out["cover, hub route, 25 at once"] = summary(found, (time.perf_counter() - started) * 1000)
    out["cover, hub route, again"] = summary([one(f"/music/track/{t['id']}/cover", params={"size": 300}) for t in others[:10]])
    tags = [client.get(f"/music/track/{t['id']}/cover", params={"size": 300}).headers.get("etag", "") for t in others[:10]]
    out["cover, hub route, browser has it"] = summary([one(f"/music/track/{t['id']}/cover", params={"size": 300}, extra={"If-None-Match": e})
                                                       for t, e in zip(others[:10], tags)])
    out["stream, hub route, first 256 KB"] = summary([one(f"/music/track/{t['id']}/stream", extra={"Range": "bytes=0-262143"}) for t in songs[::max(1, len(songs) // 10)][:10]])
    from src import db, music

    with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:  # the covers made ahead of time, as after a scan
        started = time.perf_counter()
        warm = music.warm_covers(conn)
        if warm is not None:
            warm.join()
        out["covers made ahead, every album"] = {"status": 200, "p50_ms": round((time.perf_counter() - started) * 1000, 1), "first_ms": 0, "best_ms": 0, "p95_ms": 0, "bytes": 0}
        firsts = [r[0] for r in conn.execute("SELECT MIN(id) FROM music_tracks WHERE has_cover = 1 GROUP BY "
                                             "lower(COALESCE(NULLIF(albumartist, ''), artist, '')), lower(COALESCE(album, ''))")]
    asked = {t["id"] for t in picked} | {t["id"] for t in others}
    fresh = [i for i in firsts if i not in asked][:25]
    if fresh:
        started = time.perf_counter()
        with ThreadPoolExecutor(25) as pool:
            found = list(pool.map(lambda i: one(f"/music/track/{i}/cover", params={"size": 300}), fresh))
        out["album covers after the warm-up, 25 at once"] = summary(found, (time.perf_counter() - started) * 1000)
    out["stream, first 256 KB"] = summary([one(f"/api/v1/media/music/tracks/{t['id']}/stream", extra={"Range": "bytes=0-262143"}) for t in songs[::max(1, len(songs) // 10)][:10]])
    artists = list(dict.fromkeys(a for t in songs for a in t.get("artists", [])))[:: max(1, len(songs) // 200)][:20]
    out["artist picture"] = summary([one("/api/v1/media/music/artists/picture", params={"name": a}) for a in artists] or [(0, 0, 0)])
    return out


@contextmanager
def started_app():
    """The app with its startup timed: the first start runs the migrations the copy still needs, a second one only checks them."""
    from fastapi.testclient import TestClient

    from src import main

    numbers = {}
    for label in ("startup with migrations", "startup, migrations checked"):
        app = main.create_app()
        began = time.perf_counter()
        client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000), follow_redirects=False)
        client.__enter__()
        numbers[label] = round((time.perf_counter() - began) * 1000, 1)
        if label.startswith("startup with"):
            client.__exit__(None, None, None)
    from src import db

    began = time.perf_counter()
    with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:
        conn.execute("SELECT 1")
    numbers["database open and schema check"] = round((time.perf_counter() - began) * 1000, 1)
    try:
        yield app, client, numbers
    finally:
        client.__exit__(None, None, None)


def token_for() -> str:
    from src import access_tokens, db

    with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:
        return access_tokens.create_personal_token(conn, "Measure", " ".join(access_tokens.SCOPES))[1]


def scan_music() -> dict[str, Any]:
    from src import db, music

    root, read = music.folder(), music.reader()
    if root is None or read is None:
        return {"skipped": "no music folder or no tag reader"}
    began = time.perf_counter()
    with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:
        found = music.scan(conn, root, read)
    return {"ms": round((time.perf_counter() - began) * 1000), "tracks": (found or {}).get("total", (found or {}).get("added"))}


BUSY = ("file-tree-kick", "library-job", "storage-count", "music-fill", "music-loudness", "integrity-check", "pdf-ocr")


def settle(limit: float = 30.0) -> None:
    """Waits for the app's background work (a file tree rewrite, a scan) to finish, so it is not measured with a page."""
    import threading

    stop = time.monotonic() + limit
    while time.monotonic() < stop and any(t.name in BUSY and t.is_alive() for t in threading.enumerate()):
        time.sleep(0.2)


def profile(client, url: str, token: str, lines: int = 30) -> None:
    """Where the time of one call goes, by function, after a warm-up call."""
    import cProfile
    import pstats

    cold = url.startswith("cold:")  # "cold:/api/v1/search?q=a": the first call, without the warm-up
    url = url.removeprefix("cold:")
    headers = {"Authorization": f"Bearer {token}"} if url.startswith("/api/") else {}
    if "{note}" in url:  # the first note's uid
        url = url.replace("{note}", _items(client.get("/api/v1/notes", headers={"Authorization": f"Bearer {token}"}).json())[0]["uid"])
    if not cold:
        client.get(url, headers=headers)
    settle()
    from src import perf

    counted: dict[str, int] = {}
    callers: dict[str, int] = {}
    original = perf.TimedConnection.execute
    who = os.environ.get("MEASURE_WHO", "")  # a piece of a statement: where in src it is run from, counted

    def counting(self, sql, *rest, **kw):  # which statements run most often: an N+1 shows at the top
        key = " ".join(str(sql).split())[:110]
        counted[key] = counted.get(key, 0) + 1
        if who and who in key:
            import traceback

            frames = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_stack()[:-1]
                      if "/src/" in f.filename and f.name not in ("memo", "<lambda>")]
            where = " < ".join(reversed(frames[-6:]))
            callers[where] = callers.get(where, 0) + 1
        return original(self, sql, *rest, **kw)

    perf.TimedConnection.execute = counting
    profiler = cProfile.Profile()
    profiler.enable()
    answer = client.get(url, headers=headers)
    profiler.disable()
    perf.TimedConnection.execute = original
    for sql, n in sorted(counted.items(), key=lambda x: -x[1])[:8]:
        print(f"{n:6} x {sql}")
    for where, n in sorted(callers.items(), key=lambda x: -x[1])[:12]:
        print(f"{n:6} from {where}")
    print(f"\n---- {url}: {answer.status_code}, {len(answer.content)} bytes, {answer.headers.get('server-timing', '')}")
    stats = pstats.Stats(profiler)
    stats.strip_dirs().sort_stats("cumulative").print_stats(r"^(?!.*(_client|testclient|from_thread|selectors|base_events|events\.py|_tasks|threading|anyio|starlette|fastapi|concurrent|asyncio|_contextvars|<frozen|<built-in method builtins.exec))", lines)


# ---------------------------------------------------------------- output

def table(results: dict[str, Any], top: int = 20) -> str:
    rows = [(k, v) for k, v in results.items() if isinstance(v, dict) and "p50_ms" in v]
    rows.sort(key=lambda kv: -kv[1]["p50_ms"])
    lines = [f"{'what':<58} {'p50 ms':>8} {'p95 ms':>8} {'first':>8} {'queries':>7} {'db ms':>7} {'KB':>8}"]
    for name, v in rows[:top]:
        lines.append(f"{name[:58]:<58} {v['p50_ms']:>8} {v['p95_ms']:>8} {v['first_ms']:>8} {v.get('queries', '-'):>7} {v.get('db_ms', '-'):>7} {v['bytes'] / 1024:>8.1f}")
    return "\n".join(lines)


def compare(now: dict[str, Any], before: dict[str, Any]) -> list[str]:
    """By the best of the runs, which a busy desktop disturbs least (the middle one moves with whatever else runs)."""
    worse = []
    for key, value in now.items():
        old = before.get(key)
        if not (isinstance(value, dict) and isinstance(old, dict) and "p50_ms" in value and "p50_ms" in old):
            continue
        a, b = old.get("best_ms", old["p50_ms"]), value.get("best_ms", value["p50_ms"])
        if b > a * SLOWER and b - a > FAST_ENOUGH_MS / 3 and b > FAST_ENOUGH_MS:
            worse.append(f"slower: {key}: {a} -> {b} ms")
        elif a > b * SLOWER and a > FAST_ENOUGH_MS:
            worse.append(f"faster: {key}: {a} -> {b} ms")
    return worse


BUDGET = WEBAPP / "measure" / "budget.json"
CHECK_SEED, CHECK_RUNS, CHECK_ONLY = 120, 3, "api,pages,search"
LOOSER = 1.3  # --check: time may grow this much (and CHECK_SLACK_MS) before it fails; queries may not grow at all
CHECK_SLACK_MS = 25


def budget_of(results: dict[str, Any]) -> dict[str, Any]:
    """What --check holds every route and page to: its queries exactly, its best time loosely."""
    return {k: {"queries": v.get("queries", 0), "best_ms": v.get("best_ms", v["p50_ms"])}
            for k, v in sorted(results.items()) if isinstance(v, dict) and "p50_ms" in v and v.get("status", 200) < 400}


def over_budget(results: dict[str, Any], budget: dict[str, Any]) -> list[str]:
    out = []
    for key, held in budget.items():
        now = results.get(key)
        if not isinstance(now, dict) or "p50_ms" not in now:
            continue  # a route that went away or was renamed: the budget is written again with --write-budget
        if now.get("queries", 0) > held["queries"]:
            out.append(f"more queries: {key}: {held['queries']} -> {now['queries']}")
        best = now.get("best_ms", now["p50_ms"])
        if best > held["best_ms"] * LOOSER and best - held["best_ms"] > CHECK_SLACK_MS:
            out.append(f"slower: {key}: {held['best_ms']} -> {best} ms")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--copy", default=str(REAL_HOME / "curodav-copy.sqlite"), help="the database to copy (only read); '' for a new one")
    parser.add_argument("--music", default=str(REAL_HOME / "Music"), help="a music folder to read, '' for none")
    parser.add_argument("--seed", type=int, default=0, help="made-up rows up to this many per kind")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--only", default="startup,api,writes,pages,search,media,backup,since")
    parser.add_argument("--out", help="write the numbers as JSON")
    parser.add_argument("--compare", help="a JSON written by --out: flag what got slower or faster")
    parser.add_argument("--keep", action="store_true", help="keep the copy afterwards")
    parser.add_argument("--profile", action="append", default=[], help="an address to profile (after one warm-up call; cold:<address> without it); may be given again")
    parser.add_argument("--check", action="store_true", help=f"the speed guard: a new database seeded with {CHECK_SEED} rows a kind, "
                        f"its API, pages and search held to {BUDGET.name}: no route may run more queries, nor get {LOOSER}x slower")
    parser.add_argument("--write-budget", action="store_true", help=f"with --check: write {BUDGET.name} from this run (after a change that "
                        "rightly adds queries, or makes something faster)")
    args = parser.parse_args()
    if args.check:
        import random

        random.seed(1)  # the same made-up rows every time, so the query counts are comparable
        args.copy, args.music, args.seed, args.runs, args.only = "", "", CHECK_SEED, CHECK_RUNS, CHECK_ONLY

    source = Path(args.copy).expanduser() if args.copy else None
    if source is not None and not source.is_file():
        print(f"No database at {source}", file=sys.stderr)
        return 2
    music = Path(args.music).expanduser() if args.music and Path(args.music).expanduser().is_dir() else None
    run = prepare(source, music, args.keep)
    if args.check:  # every answer fetched must be what its route's model promises, as in the tests (after prepare clears the settings)
        os.environ["CURODAV_API_STRICT"] = "1"
    sys.path.insert(0, str(WEBAPP))
    os.chdir(WEBAPP)
    only = set(args.only.split(","))
    report: dict[str, Any] = {"when": time.strftime("%Y-%m-%d %H:%M"), "runs": args.runs, "seed": args.seed, "music": bool(music)}
    results: dict[str, Any] = {}
    try:
        all_modules_on()
        from src import perf

        perf.start_flusher = lambda _path: __import__("threading").Event()  # nothing written to the copy's timing table while measuring
        from src import music_fill, music_loudness

        music_fill.AUTO = music_loudness.AUTO = False  # their background runs (ffmpeg over every song) would share the processor
        with started_app() as (app, client, numbers):
            report["startup"] = numbers
            if music:
                report["music scan"] = scan_music()
            if args.seed:
                report["seeded"] = seed(Path(os.environ["CC_DB_PATH"]), args.seed)
                from src import db, notes_files

                with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:  # the made-up notes written out as files once, as a server keeps them
                    report["notes written"] = notes_files.sync(conn)
                    from src import files_tree

                    files_tree.sync_if_changed(conn)  # and the generated folders made once, so a page does not start it
            token = token_for()
            for url in args.profile:
                if url.endswith("{backup}"):  # a backup of the copy made now, its window profiled
                    from src import auto_backups

                    made = auto_backups.make(Path(app.state.settings.db_path), Path(app.state.settings.backup_dir), "evening")
                    url = url.replace("{backup}", made.name)
                profile(client, url, token)
            if "api" in only:
                settle()
                results |= measure_api(client, app, token, args.runs)
            if "writes" in only:
                settle()
                results |= measure_writes(client, token, args.runs)
            if "pages" in only:
                settle()
                results |= measure_pages(client, args.runs)
            if "search" in only:
                settle()
                results |= measure_search(client, token, args.runs)
            if "since" in only:
                settle()
                results |= measure_since(client, token, args.runs)
            if "backup" in only:
                settle()
                results |= measure_backup(client, app)
            if "media" in only and music:
                settle()
                results |= measure_media(client, token)
    finally:
        if not args.keep:
            shutil.rmtree(run, ignore_errors=True)
        else:
            print(f"kept: {run}")
    report["results"] = results
    print(json.dumps(report["startup"], indent=1))
    for key in ("music scan", "seeded", "notes written"):
        if key in report:
            print(key, report[key])
    failed = {k: v["status"] for k, v in results.items() if isinstance(v, dict) and v.get("status", 200) >= 500}
    if failed:
        print("failed:", json.dumps(failed, indent=1))
    if args.check:
        if args.write_budget:
            BUDGET.write_text(json.dumps(budget_of(results), indent=1) + "\n")
            print(f"written: {BUDGET}")
            return 0
        found = over_budget(results, json.loads(BUDGET.read_text()))
        wrong = {k: v["contract"] for k, v in results.items() if isinstance(v, dict) and "contract" in v}
        for line in found + [f"not what the API promises: {k}: {v}" for k, v in wrong.items()]:
            print(line)
        print(f"speed check: {len(budget_of(results))} routes and pages, {len(found)} over their budget, {len(wrong)} answers unlike their model")
        return 1 if found or failed or wrong else 0
    print(table(results))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    if args.compare:
        before = json.loads(Path(args.compare).read_text())
        for line in compare(results, before.get("results", {})):
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
