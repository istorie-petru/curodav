"""Bringing an account's photos from Immich into its own Captures, through Immich's REST API. Read only towards Immich.

A person starts it from their own Settings with their Immich address and their own Immich API key; nobody imports into another's
account. The key is kept encrypted (with a key file of the app's own, `immich.key`) only while the import runs, and is never logged.

It runs in a quiet thread of the Captures worker, at the AI's Intensity (when it may work, and how much it rests between photos),
one step at a time, and remembers each Immich asset it has looked at, so it carries on after a restart or a dropped connection.
The steps: the SHA-1 of every photo the account already keeps (Immich's checksum), the named people, the assets (originals, never
previews; the timeline, then the archive), then the albums the person owns. It brings each original with its date, place, camera,
favourite, archive and description, puts named faces aside as hints (ai/work._take_hints makes them real faces once the AI worker
finds a face there), and skips duplicates (still putting them in the imported albums), the trash, other people's assets and albums
shared with the person. Stacks come as their files (Captures has no stacks); a live photo comes as its photo. It stops cleanly when
the account's storage is full. Coded against Immich's OpenAPI description of 2026-12-20 (4.0.0-rc.0; works with 3.x).
canon: 10. Captures (photos)
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ...log import get_logger
from ..kit import accounts, store as kit_store
from . import albums, meta, places, store as captures, upload
from .ai import work as ai_work
from .store import Owner, owner_of

logger = get_logger(__name__)
PAGE = 200
REST = 60  # seconds between tries when Immich cannot be reached, or the Intensity says not now
PAUSE = {"light": 1.0, "normal": 0.2, "strong": 0.0}  # rest between two photos
INDEX_STEP = 300  # existing photos given their SHA-1 per step
MAX_REDIRECTS = 3
TIMEOUT = httpx.Timeout(60.0, connect=10.0)
TRANSPORT: httpx.BaseTransport | None = None  # tests put a fake Immich here
PHASES = ("index", "people", "timeline", "archive", "albums", "done")
RUNNING = "running"


class ImmichError(Exception):
    """Immich said no or could not be reached. `final` ends the import (a key it does not accept); otherwise it tries again."""

    def __init__(self, message: str, final: bool = False, again: bool = False) -> None:
        super().__init__(message)
        self.final, self.again = final, again


class Full(Exception):
    """The account's storage limit is reached."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- the address and the key

def clean_url(text: str) -> str:
    """The Immich address as typed, made into the base of its API: http or https only, a host, no user, query or fragment."""
    text = (text or "").strip()
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Write Immich's address with http:// or https://")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Write only Immich's address, like https://photos.example.org")
    path = parts.path.rstrip("/")
    path = path[:-4] if path.endswith("/api") else path
    return f"{parts.scheme}://{parts.netloc}{path}/api"


def _box(data: Path) -> AESGCM:
    """The app's own key for keeping an Immich key while an import runs (made once, readable by the app's user only)."""
    path = Path(data) / "immich.key"
    if not path.exists():
        path.write_bytes(secrets.token_bytes(32))
        os.chmod(path, 0o600)
    return AESGCM(path.read_bytes())


def seal(data: Path, key: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + _box(data).encrypt(nonce, key.encode(), b"immich")


def unseal(data: Path, sealed: bytes) -> str:
    return _box(data).decrypt(sealed[:12], sealed[12:], b"immich").decode()


# ---------------------------------------------------------------- talking to Immich

class Client:
    """Immich's API with one person's key: JSON calls and downloads, with timeouts, no redirect to another host, and a size limit."""

    def __init__(self, base: str, key: str) -> None:
        self.base = base
        self.origin = urlsplit(base)[:2]
        self.http = httpx.Client(timeout=TIMEOUT, follow_redirects=False, transport=TRANSPORT,
                                 headers={"x-api-key": key, "Accept": "application/json", "User-Agent": "Curodav Captures"})

    def close(self) -> None:
        self.http.close()

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = self.base + path
        for _ in range(MAX_REDIRECTS + 1):
            try:
                request = self.http.build_request(method, url, **kwargs)
                response = self.http.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise ImmichError(f"Immich could not be reached ({type(exc).__name__})", again=True) from None
            if response.status_code in (301, 302, 303, 307, 308):
                response.close()
                url = urljoin(url, response.headers.get("location", ""))
                if urlsplit(url)[:2] != self.origin:
                    raise ImmichError("Immich sent the request to another address; nothing was followed", final=True)
                continue
            if response.status_code in (401, 403):
                response.close()
                raise ImmichError("Immich did not accept this API key", final=True)
            if response.status_code >= 400:
                response.close()
                raise ImmichError(f"Immich answered {response.status_code} to {path.split('?')[0]}")
            return response
        raise ImmichError("Immich sent the request around too many times", final=True)

    def json(self, method: str, path: str, body: Any = None, params: dict[str, Any] | None = None) -> Any:
        response = self._send(method, path, json=body, params=params)
        try:
            response.read()
            return response.json()
        except (ValueError, httpx.HTTPError):
            raise ImmichError(f"Immich's answer to {path} was not JSON") from None
        finally:
            response.close()

    def download(self, asset: str, target: Path, limit: int) -> tuple[str, int]:
        """The asset's original into `target`; its SHA-1 and size. More than `limit` bytes stops it."""
        response = self._send("GET", f"/assets/{asset}/original")
        digest, size = hashlib.sha1(), 0  # noqa: S324  Immich's own checksum, compared, not trusted for anything else
        try:
            with target.open("wb") as out:
                for chunk in response.iter_bytes(1 << 20):
                    size += len(chunk)
                    if size > limit:
                        raise ImmichError("The file is larger than Captures keeps")
                    digest.update(chunk)
                    out.write(chunk)
        except httpx.HTTPError:
            raise ImmichError("The download was cut off", again=True) from None
        finally:
            response.close()
        return digest.hexdigest(), size


def _sha1_hex(checksum: object) -> str:
    try:
        raw = base64.b64decode(str(checksum or ""), validate=True)
    except (binascii.Error, ValueError):
        return ""
    return raw.hex() if len(raw) == 20 else ""


# ---------------------------------------------------------------- starting, stopping, telling

def start(conn: sqlite3.Connection, who: Owner, url: str, key: str) -> None:
    """Checks the address and the key with one read (who the key belongs to) and starts the import in the background."""
    base, key = clean_url(url), (key or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-.=+/]{16,256}", key):
        raise ValueError("Paste the API key Immich made for you (Account settings, API keys)")
    row = conn.execute("SELECT state FROM captures_imports WHERE owner = ?", (who.id,)).fetchone()
    if row and row["state"] == RUNNING:
        raise ValueError("An import from Immich is already running")
    client = Client(base, key)
    try:
        me = client.json("GET", "/users/me")
        version = client.json("GET", "/server/version")
    except ImmichError as exc:
        raise ValueError(str(exc)) from None
    finally:
        client.close()
    label = ".".join(str(version.get(k, "?")) for k in ("major", "minor", "patch")) if isinstance(version, dict) else ""
    conn.execute("INSERT OR REPLACE INTO captures_imports (owner, state, url, secret, phase, mark, version, note, summary, started_at, updated_at) "
                 "VALUES (?, ?, ?, ?, 'index', '', ?, '', ?, ?, ?)",
                 (who.id, RUNNING, base, seal(who.data, key), label, json.dumps({"me": str(me.get("id", "")) if isinstance(me, dict) else ""}), _now(), _now()))
    conn.commit()
    logger.info("Account %s started bringing photos from Immich %s", who.id, label)


def _end(conn: sqlite3.Connection, owner: int, state: str, note: str = "") -> None:
    """Ends an import: the key is deleted at once."""
    conn.execute("UPDATE captures_imports SET state = ?, secret = NULL, note = ?, updated_at = ? WHERE owner = ?", (state, note[:300], _now(), owner))
    conn.commit()


def stop(conn: sqlite3.Connection, who: Owner) -> None:
    row = conn.execute("SELECT state FROM captures_imports WHERE owner = ?", (who.id,)).fetchone()
    if row and row["state"] == RUNNING:
        _end(conn, who.id, "stopped", "Stopped; starting again carries on where it stopped")


def status(conn: sqlite3.Connection, who: Owner) -> dict[str, Any] | None:
    """What Settings shows: the state, the step, the counts so far and, at the end, the summary."""
    row = conn.execute("SELECT * FROM captures_imports WHERE owner = ?", (who.id,)).fetchone()
    if row is None:
        return None
    counts = {r["state"]: r["n"] for r in conn.execute("SELECT state, COUNT(*) AS n FROM captures_import_assets WHERE owner = ? GROUP BY state", (who.id,))}
    failed = [{"name": r["immich"], "note": r["note"]} for r in conn.execute(
        "SELECT immich, note FROM captures_import_assets WHERE owner = ? AND state = 'failed' ORDER BY rowid LIMIT 20", (who.id,))]
    summary = json.loads(row["summary"] or "{}")
    return {"state": row["state"], "phase": row["phase"], "host": urlsplit(row["url"]).netloc, "address": row["url"].removesuffix("/api"), "version": row["version"], "note": row["note"],
            "imported": counts.get("imported", 0), "duplicates": counts.get("duplicate", 0), "others": counts.get("others", 0),
            "trashed": counts.get("trashed", 0), "failed": counts.get("failed", 0), "failures": failed,
            "albums": conn.execute("SELECT COUNT(*) FROM captures_import_albums WHERE owner = ?", (who.id,)).fetchone()[0],
            "people": conn.execute("SELECT COUNT(*) FROM captures_import_people WHERE owner = ?", (who.id,)).fetchone()[0],
            "shared_albums": summary.get("shared_albums", []), "started_at": row["started_at"], "updated_at": row["updated_at"]}


# ---------------------------------------------------------------- the steps

def step(conn: sqlite3.Connection, data: Path) -> bool:
    """One step of the next running import (several photos, or one page). False when there was nothing to do."""
    row = conn.execute("SELECT i.* FROM captures_imports i JOIN accounts a ON a.id = i.owner WHERE i.state = ? AND a.disabled = 0 "
                       "ORDER BY i.updated_at LIMIT 1", (RUNNING,)).fetchone()
    if row is None:
        return False
    who = owner_of(data, accounts.get(conn, row["owner"]))
    try:
        key = unseal(who.data, row["secret"])
    except Exception:  # the key file changed: the person starts again
        _end(conn, who.id, "failed", "The saved key could not be read; start the import again")
        return True
    client = Client(row["url"], key)
    try:
        _phase(conn, who, client, row)
        conn.execute("UPDATE captures_imports SET note = '', updated_at = ? WHERE owner = ? AND state = ?", (_now(), who.id, RUNNING))
        conn.commit()
    except Full:
        _end(conn, who.id, "full", "Stopped: there is no room left in this account; ask the admin for more, then start again")
    except ImmichError as exc:
        if exc.final:
            _end(conn, who.id, "failed", str(exc))
        else:  # it tries again later, where it stopped
            conn.execute("UPDATE captures_imports SET note = ?, updated_at = ? WHERE owner = ?", (str(exc)[:300], _now(), who.id))
            conn.commit()
            return False
    finally:
        client.close()
    return True


def _set(conn: sqlite3.Connection, who: Owner, phase: str, mark: str = "") -> None:
    conn.execute("UPDATE captures_imports SET phase = ?, mark = ?, updated_at = ? WHERE owner = ?", (phase, mark, _now(), who.id))
    conn.commit()


def _phase(conn: sqlite3.Connection, who: Owner, client: Client, row: sqlite3.Row) -> None:
    phase, summary = row["phase"], json.loads(row["summary"] or "{}")
    if phase == "index":
        if not _index(conn, who):
            _set(conn, who, "people")
    elif phase == "people":
        _people(conn, who, client)
        _set(conn, who, "timeline")
    elif phase in ("timeline", "archive"):
        mark = _assets(conn, who, client, summary.get("me", ""), phase, row["mark"])
        _set(conn, who, phase, mark) if mark else _set(conn, who, "archive" if phase == "timeline" else "albums")
    elif phase == "albums":
        shared = _albums(conn, who, client)
        summary["shared_albums"] = shared
        conn.execute("UPDATE captures_imports SET summary = ? WHERE owner = ?", (json.dumps(summary), who.id))
        _set(conn, who, "done")
        _end(conn, who.id, "done")
        logger.info("Account %s finished bringing photos from Immich", who.id)


def _index(conn: sqlite3.Connection, who: Owner) -> int:
    """SHA-1s for up to INDEX_STEP of the account's photos that have none yet; how many were done."""
    rows = conn.execute("SELECT uid, path FROM captures_items WHERE owner = ? AND uid NOT IN (SELECT uid FROM captures_sha1 WHERE owner = ?) LIMIT ?",
                        (who.id, who.id, INDEX_STEP)).fetchall()
    for r in rows:
        path = who.root / r["path"]
        digest = hashlib.sha1()  # noqa: S324  matched against Immich's checksum only
        try:
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            value = digest.hexdigest()
        except OSError:
            value = ""
        conn.execute("INSERT OR REPLACE INTO captures_sha1 (owner, uid, sha1) VALUES (?, ?, ?)", (who.id, r["uid"], value))
    conn.commit()
    return len(rows)


def _people(conn: sqlite3.Connection, who: Owner, client: Client) -> None:
    """Immich's named people become the account's own people (named, hidden as there), waiting for their faces."""
    page = 1
    while True:
        got = client.json("GET", "/people", params={"page": page, "size": 500, "withHidden": "true"})
        for person in got.get("people", []) if isinstance(got, dict) else []:
            name = str(person.get("name") or "").strip()[:200]
            pid = str(person.get("id") or "")
            if not name or not pid or conn.execute("SELECT 1 FROM captures_import_people WHERE owner = ? AND immich = ?", (who.id, pid)).fetchone():
                continue
            ours = conn.execute("INSERT INTO captures_people (owner, name, hidden, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                                (who.id, name, int(bool(person.get("isHidden"))), _now(), _now())).lastrowid
            conn.execute("INSERT INTO captures_import_people (owner, immich, person) VALUES (?, ?, ?)", (who.id, pid, ours))
        conn.commit()
        if not (isinstance(got, dict) and got.get("hasNextPage")) or page >= 200:
            return
        page += 1


def _assets(conn: sqlite3.Connection, who: Owner, client: Client, me: str, visibility: str, mark: str) -> str:
    """One page of the person's timeline or archive; answers the mark of the next page ("" at the end)."""
    body: dict[str, Any] = {"size": PAGE, "withExif": True, "withPeople": True, "visibility": visibility}
    if mark.startswith("cursor:"):
        body["cursor"] = mark[7:]
    else:
        body["page"] = int(mark[5:] or 1) if mark.startswith("page:") else 1
    got = client.json("POST", "/search/metadata", body)
    found = (got or {}).get("assets", {}) if isinstance(got, dict) else {}
    pause = PAUSE.get(ai_work.settings(conn)["intensity"], 0.2)
    for asset in found.get("items", []) or []:
        if isinstance(asset, dict) and asset.get("id"):
            _asset(conn, who, client, me, asset)
            if pause:
                time.sleep(pause)
    if found.get("nextCursor"):
        return "cursor:" + str(found["nextCursor"])
    if found.get("nextPage"):
        return "page:" + str(found["nextPage"])
    return ""


def _note(conn: sqlite3.Connection, who: Owner, asset: str, state: str, uid: str = "", note: str = "") -> None:
    conn.execute("INSERT OR REPLACE INTO captures_import_assets (owner, immich, uid, state, note) VALUES (?, ?, ?, ?, ?)", (who.id, asset, uid, state, note[:300]))
    conn.commit()


def _asset(conn: sqlite3.Connection, who: Owner, client: Client, me: str, asset: dict[str, Any]) -> None:
    aid = str(asset["id"])[:64]
    if conn.execute("SELECT 1 FROM captures_import_assets WHERE owner = ? AND immich = ?", (who.id, aid)).fetchone():
        return  # looked at before this stop
    if me and str(asset.get("ownerId") or "") != me:
        return _note(conn, who, aid, "others")
    if asset.get("isTrashed"):
        return _note(conn, who, aid, "trashed")
    name = captures.clean_name(str(asset.get("originalFileName") or ""))
    if asset.get("type") not in ("IMAGE", "VIDEO") or not captures.kind_of(name):
        return _note(conn, who, aid, "failed", note=f"{name}: not a kind of file Captures keeps")
    sha1 = _sha1_hex(asset.get("checksum"))
    known = conn.execute("SELECT s.uid FROM captures_sha1 s JOIN captures_items i ON i.uid = s.uid WHERE s.owner = ? AND s.sha1 = ? AND i.deleted_at = ''",
                         (who.id, sha1)).fetchone() if sha1 else None
    if known:
        return _note(conn, who, aid, "duplicate", known["uid"])
    exif = asset.get("exifInfo") or {}
    try:
        captures.check_room(conn, who, int(exif.get("fileSizeInByte") or 0))
    except ValueError:
        raise Full() from None
    part = captures.parts(who.data) / f"immich-{uuid.uuid4().hex}.part"
    try:
        got, _size = client.download(aid, part, upload.MAX_BYTES)
        if sha1 and got != sha1:
            return _note(conn, who, aid, "failed", note=f"{name}: the download did not match Immich's checksum")
        try:
            uid, new = captures.add(conn, who, part, name, move=True, source_kind="immich")
        except ValueError as exc:
            if "no room" in str(exc):
                raise Full() from None
            return _note(conn, who, aid, "failed", note=f"{name}: {exc}")
    except ImmichError as exc:
        if exc.final or exc.again:
            raise  # a dropped connection: this asset is tried again on the next step
        return _note(conn, who, aid, "failed", note=f"{name}: {exc}")
    finally:
        part.unlink(missing_ok=True)
    conn.execute("INSERT OR REPLACE INTO captures_sha1 (owner, uid, sha1) VALUES (?, ?, ?)", (who.id, uid, got))
    if not new:
        return _note(conn, who, aid, "duplicate", uid)
    _details(conn, who, uid, asset, exif)
    if asset.get("people"):
        _hints(conn, who, client, aid, uid)
    _note(conn, who, aid, "imported", uid)


def _details(conn: sqlite3.Connection, who: Owner, uid: str, asset: dict[str, Any], exif: dict[str, Any]) -> None:
    """What Immich knew of the photo, which may be more than the file says (a date or place set there)."""
    taken = meta.parse_date(asset.get("localDateTime")) or meta.parse_date(exif.get("dateTimeOriginal"))
    changes: dict[str, Any] = {"favourite": int(bool(asset.get("isFavorite"))),
                               "archived": int(asset.get("visibility") == "archive" or bool(asset.get("isArchived"))),
                               "description": str(exif.get("description") or "")[:4000]}
    if taken:
        changes.update(taken_at=taken, taken_day=taken[:10])
    lat, lon = exif.get("latitude"), exif.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
        changes.update(lat=float(lat), lon=float(lon), place=places.nearest(float(lat), float(lon)))
    maker, model = str(exif.get("make") or "").strip(), str(exif.get("model") or "").strip()
    if model:
        changes["camera"] = model if maker and model.lower().startswith(maker.lower()) else f"{maker} {model}".strip()
    for column, value in changes.items():  # column names from the fixed keys above
        conn.execute(f"UPDATE captures_items SET {column} = ? WHERE uid = ? AND owner = ?", (value, uid, who.id))  # noqa: S608
    conn.commit()


def _hints(conn: sqlite3.Connection, who: Owner, client: Client, aid: str, uid: str) -> None:
    """The boxes of the named people Immich found in the photo, kept as hints for the account's own faces."""
    for face in client.json("GET", "/faces", params={"id": aid}) or []:
        person = (face.get("person") or {}).get("id") if isinstance(face, dict) else None
        mapped = conn.execute("SELECT person FROM captures_import_people WHERE owner = ? AND immich = ?", (who.id, str(person))).fetchone() if person else None
        width, height = face.get("imageWidth") or 0, face.get("imageHeight") or 0
        if not mapped or width <= 0 or height <= 0:
            continue
        box = [face.get("boundingBoxX1", 0) / width, face.get("boundingBoxY1", 0) / height, face.get("boundingBoxX2", 0) / width, face.get("boundingBoxY2", 0) / height]
        box = [min(1.0, max(0.0, float(v))) for v in box]
        if box[2] > box[0] and box[3] > box[1]:
            conn.execute("INSERT INTO captures_face_hints (owner, uid, x1, y1, x2, y2, person) VALUES (?, ?, ?, ?, ?, ?, ?)", (who.id, uid, *box, mapped["person"]))
    conn.commit()


def _albums(conn: sqlite3.Connection, who: Owner, client: Client) -> list[str]:
    """The albums the person owns, as manual albums with their order, cover and every photo brought (duplicates too). Answers the
    names of albums others share with the person, which are not brought."""
    for album in client.json("GET", "/albums", params={"isOwned": "true"}) or []:
        aid = str(album.get("id") or "")
        if not aid:
            continue
        row = conn.execute("SELECT album, done FROM captures_import_albums WHERE owner = ? AND immich = ?", (who.id, aid)).fetchone()
        if row and row["done"]:
            continue
        ours = row["album"] if row else albums.save(conn, who, "", {"name": str(album.get("albumName") or "Immich album")[:200], "kind": "manual",
                                                                  "description": str(album.get("description") or "")[:2000],
                                                                  "sort": "oldest" if album.get("order") == "asc" else "newest"})
        if not row:
            conn.execute("INSERT INTO captures_import_albums (owner, immich, album) VALUES (?, ?, ?)", (who.id, aid, ours))
            conn.commit()
        body: dict[str, Any] = {"size": 1000, "albumIds": [aid], "page": 1}
        for _ in range(1000):
            got = (client.json("POST", "/search/metadata", body) or {}).get("assets", {})
            ids = [str(a.get("id")) for a in got.get("items", []) or [] if isinstance(a, dict)]
            uids = [r["uid"] for i in ids for r in conn.execute("SELECT uid FROM captures_import_assets WHERE owner = ? AND immich = ? AND uid != ''", (who.id, i))]
            if uids:
                albums.change_items(conn, who, ours, uids, [])
            if got.get("nextCursor"):
                body = {"size": 1000, "albumIds": [aid], "cursor": got["nextCursor"]}
            elif got.get("nextPage"):
                body["page"] = int(got["nextPage"])
            else:
                break
        cover = conn.execute("SELECT uid FROM captures_import_assets WHERE owner = ? AND immich = ? AND uid != ''", (who.id, str(album.get("albumThumbnailAssetId") or ""))).fetchone()
        if cover:
            albums.save(conn, who, ours, {"cover": cover["uid"]})
        conn.execute("UPDATE captures_import_albums SET done = 1 WHERE owner = ? AND immich = ?", (who.id, aid))
        conn.commit()
    return [str(a.get("albumName") or "") for a in client.json("GET", "/albums", params={"isOwned": "false"}) or [] if isinstance(a, dict)]


def loop(data: Path, db_path: Path, stop_event: threading.Event | None = None) -> None:
    """The quiet thread: one step after another while an import runs and the Intensity allows it."""
    stop_event = stop_event or threading.Event()
    while not stop_event.is_set():
        did = False
        try:
            conn = kit_store.connect(db_path)
            try:
                level = ai_work.INTENSITY[ai_work.settings(conn)["intensity"]]
                if ai_work.allowed(level["when"]):
                    did = step(conn, data)
            finally:
                conn.close()
        except Exception:
            logger.exception("The Immich import round failed")
        if not did:
            stop_event.wait(REST)
