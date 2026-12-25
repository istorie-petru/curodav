"""The server's own delete fuse over incoming sync changes (canon 5.1, roadmap FS-6; plan of 2026-12-23).

The desktop's fuse (Curodav for GNOME) holds a big delete before it leaves the computer. This is the second, independent
one: it watches what Syncthing brings in from the devices and, when a device deletes or rewrites too much within ten
minutes, pauses that folder and rings the bell. What was already applied sits in the Curodav Bin (the folder's Syncthing
trash, kept 90 days), and "Restore" puts it back.

Rule, the same as on the desktop: in a 10-minute window, deletes of at least 2% of the folder's files AND at least 20
files; or rewrites of at least 10% and 20 files; or the folder would be left empty.

Syncthing reports each item it pulled (`ItemFinished`); the watcher long-polls its event stream, so a mass delete is
caught within a batch or two. The pure counting lives in `Window`, so tests need no Syncthing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .log import get_logger

logger = get_logger(__name__)

WINDOW_S = 600
DELETE_SHARE, DELETE_MIN = 0.02, 20
REWRITE_SHARE, REWRITE_MIN = 0.10, 20
EXPECT_S = 900  # an approval from the computer covers what arrives within 15 minutes
TRIPS_META = "sync_fuse_trips"  # {folder id: {"reason", "deleted": [paths], "rewritten": n, "at"}}
KEEP_PATHS = 20000  # paths kept per trip for Restore
_TAG = re.compile(r"~\d{8}-\d{6}(?=\.[^.]*$|$)")


@dataclass
class Change:
    at: float
    action: str  # "delete" | "update"
    path: str


class Window:
    """The last ten minutes of changes Syncthing brought in, per folder."""

    def __init__(self, seconds: float = WINDOW_S):
        self.seconds = seconds
        self.changes: dict[str, deque[Change]] = {}
        self.expected: dict[str, dict[str, float]] = {}  # folder -> {path: until}: changes the computer's own fuse already asked about

    def expect(self, folder: str, paths: list[str], seconds: float = EXPECT_S, now: float | None = None) -> None:
        until = (now or time.time()) + seconds
        mine = self.expected.setdefault(folder, {})
        for p in paths[:KEEP_PATHS]:
            mine[p] = until

    def _expected(self, folder: str, now: float) -> set[str]:
        mine = self.expected.get(folder, {})
        for p in [p for p, until in mine.items() if until < now]:
            del mine[p]
        return set(mine)

    def add(self, folder: str, action: str, path: str, at: float | None = None) -> None:
        self.changes.setdefault(folder, deque()).append(Change(at or time.time(), action, path))

    def _recent(self, folder: str, now: float) -> deque[Change]:
        q = self.changes.get(folder, deque())
        while q and now - q[0].at > self.seconds:
            q.popleft()
        return q

    def verdict(self, folder: str, files_now: int, now: float | None = None) -> str:
        """"" when all is well, else why the folder must stop."""
        now = now or time.time()
        q = self._recent(folder, now)
        everything = {c.path for c in q if c.action == "delete"}
        before = files_now + len(everything)
        if everything and files_now == 0 and before >= DELETE_MIN:  # an emptied folder always stops, approved or not
            return f"all {before} files were deleted from a device"
        expected = self._expected(folder, now)
        deleted = everything - expected
        rewritten = {c.path for c in q if c.action == "update"} - everything - expected
        if len(deleted) >= DELETE_MIN and len(deleted) >= DELETE_SHARE * before:
            return f"{len(deleted)} files were deleted from a device within 10 minutes"
        if len(rewritten) >= REWRITE_MIN and len(rewritten) >= REWRITE_SHARE * max(before, 1):
            return f"{len(rewritten)} files were rewritten from a device within 10 minutes"
        return ""

    def deleted(self, folder: str) -> list[str]:
        return sorted({c.path for c in self.changes.get(folder, ()) if c.action == "delete"})

    def rewritten(self, folder: str) -> int:
        return len({c.path for c in self.changes.get(folder, ()) if c.action == "update"})

    def clear(self, folder: str) -> None:
        self.changes.pop(folder, None)


# trips ---------------------------------------------------------------------------------------------------------------
def trips(conn) -> dict:
    from . import db

    try:
        return json.loads(db.get_app_meta(conn, TRIPS_META) or "{}")
    except ValueError:
        return {}


def _save_trips(conn, value: dict) -> None:
    from . import db

    db.set_app_meta(conn, TRIPS_META, json.dumps(value))


def trip(conn, folder_id: str, label: str, reason: str, deleted: list[str], rewritten: int) -> None:
    from . import notifications
    from . import syncthing_service as st

    st.pause_folder(conn, folder_id, True)
    value = trips(conn)
    at = int(time.time())
    value[folder_id] = {"reason": reason, "label": label, "deleted": deleted[:KEEP_PATHS], "deleted_count": len(deleted),
                        "rewritten": rewritten, "at": at}
    _save_trips(conn, value)
    logger.warning("Sync fuse: %s paused, %s", folder_id, reason)
    notifications.notify(conn, "problem", f"Curodav paused {label}", f"{reason[:1].upper()}{reason[1:]}. Remove them here too, or restore them?",
                         url="/settings/connections", key=f"sync-fuse-{folder_id}-{at}")


def _folder(conn, folder_id: str) -> dict:
    from . import syncthing_service as st

    folder = st._call(conn, "GET", st._folder_url(folder_id)) or {}
    if not folder.get("path"):  # an unknown folder: never the process's own working directory
        raise st.SyncthingError("There is no such folder")
    return folder


def versions_dir(folder: dict) -> Path:
    v = folder.get("versioning") or {}
    root = Path(folder.get("path") or ".")
    fs_path = (v.get("fsPath") or "").strip()
    return Path(fs_path) if fs_path else root / ".stversions"


def _in_bin(bin_dir: Path, rel: str) -> Path | None:
    """The kept copy of `rel` in the Bin: the same path, or the newest tagged one (name~YYYYMMDD-HHMMSS.ext)."""
    exact = bin_dir / rel
    if exact.is_file():
        return exact
    parent = exact.parent
    if not parent.is_dir():
        return None
    stem, ext = os.path.splitext(exact.name)
    tagged = sorted(p for p in parent.iterdir() if p.is_file() and _TAG.sub("", p.name) == exact.name)
    return tagged[-1] if tagged else None


def restore_paths(folder: dict, rels: list[str]) -> int:
    """Moves the kept copies of `rels` from the Bin back into the folder. Answers how many came back."""
    root = Path(folder["path"])
    bin_dir = versions_dir(folder)
    back = 0
    for rel in rels:
        rel = rel.replace("\\", "/")
        dest = (root / rel).resolve()
        if not dest.is_relative_to(root.resolve()) or dest.exists():
            continue
        kept = _in_bin(bin_dir, rel)
        if kept is None:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(kept), dest)
        back += 1
    return back


def resolve(conn, folder_id: str, answer: str) -> str:
    """The user's answer: "yes" keeps the folder as the device left it; "restore" brings the deleted files back from the
    Bin (the devices then get them again). Either way the folder syncs again."""
    from . import syncthing_service as st

    value = trips(conn)
    item = value.pop(folder_id, None)
    label = (item or {}).get("label") or folder_id
    said = f"{label} syncs again"
    if answer == "restore" and item:
        back = restore_paths(_folder(conn, folder_id), item.get("deleted") or [])
        said = f"{label}: {back} files brought back from the Bin"
    elif answer not in ("yes", "restore"):
        raise ValueError(answer)
    _save_trips(conn, value)
    st.pause_folder(conn, folder_id, False)
    try:
        st._call(conn, "POST", "/rest/db/scan?folder=" + urllib.parse.quote(folder_id, safe=""))
    except st.SyncthingError:
        pass
    _WINDOW.clear(folder_id)
    return said


def bin_items(conn, folder_id: str, limit: int = 500) -> list[dict]:
    """What the Bin keeps for one folder, newest first."""
    folder = _folder(conn, folder_id)
    bin_dir = versions_dir(folder)
    out = []
    if bin_dir.is_dir():
        for p in bin_dir.rglob("*"):
            if p.is_file():
                st_ = p.stat()
                out.append({"path": _TAG.sub("", str(p.relative_to(bin_dir))), "kept": str(p.relative_to(bin_dir)),
                            "size": st_.st_size, "at": int(st_.st_mtime)})
    out.sort(key=lambda r: -r["at"])
    return out[:limit]


def restore_all(conn, folder_id: str, since: float = 0) -> int:
    folder = _folder(conn, folder_id)
    rels = sorted({r["path"] for r in bin_items(conn, folder_id, limit=10**9) if r["at"] >= since})
    return restore_paths(folder, rels)


# the watcher ---------------------------------------------------------------------------------------------------------
_WINDOW = Window()


def expect(conn, folder_id: str, computer_name: str, deleted: list[str], rewritten: list[str]) -> int:
    """A paired computer's own fuse asked its user about this batch and got "Yes": the server's fuse lets exactly these paths
    through (for 15 minutes) instead of asking a second time. It still tells the bell, quietly, and everything removed sits in
    the Bin for 90 days; an emptied folder still stops."""
    from . import notifications

    paths = [str(p).replace("\\", "/") for p in [*deleted, *rewritten] if p]
    _WINDOW.expect(folder_id, paths)
    if deleted:
        label = (_folder(conn, folder_id).get("label") or folder_id)
        notifications.notify(conn, "reminder", f"{computer_name} removed {len(deleted)} files from {label}",
                             "You said yes on that computer. They stay in the Bin for 90 days if you want them back.",
                             url="/settings/connections", key=f"sync-expect-{folder_id}-{int(time.time())}", push=False)
    return len(paths)


def _events(conn, since: int, timeout: int = 60) -> list[dict]:
    from . import syncthing_service as st

    q = urllib.parse.urlencode({"events": "ItemFinished", "since": since, "timeout": timeout})
    req = urllib.request.Request(f"http://127.0.0.1:{st.gui_port()}/rest/events?{q}", headers={"X-API-Key": st._key(conn)})
    with urllib.request.urlopen(req, timeout=timeout + 15) as resp:  # noqa: S310 (Curodav's own Syncthing on loopback)
        return json.loads(resp.read() or b"[]") or []


def feed(conn, events: list[dict], window: Window | None = None) -> list[str]:
    """Counts pulled items into the window and trips folders that crossed the rule. Answers the tripped folder ids."""
    from . import syncthing_service as st

    window = window or _WINDOW
    touched = set()
    for ev in events:
        data = ev.get("data") or {}
        if data.get("error") or data.get("type") not in ("file", None):
            continue
        action = data.get("action")
        if action in ("delete", "update") and data.get("folder"):
            window.add(data["folder"], action, data.get("item") or "")
            touched.add(data["folder"])
    tripped = []
    held = trips(conn)
    for folder_id in touched:
        if folder_id in held:
            continue
        try:
            files_now = int((st._call(conn, "GET", "/rest/db/status?folder=" + urllib.parse.quote(folder_id, safe="")) or {}).get("localFiles", 0))
        except st.SyncthingError:
            continue
        reason = window.verdict(folder_id, files_now)
        if reason:
            label = (_folder(conn, folder_id).get("label") or folder_id)
            trip(conn, folder_id, label, reason, window.deleted(folder_id), window.rewritten(folder_id))
            tripped.append(folder_id)
    return tripped


def start(db_path, stop_event: threading.Event) -> None:
    """Watches Syncthing's event stream for as long as Curodav runs."""
    from . import db
    from . import syncthing_service as st

    def loop() -> None:
        since = 0
        while not stop_event.is_set():
            try:
                with db.connect(db_path) as conn:
                    if not st.running(conn):
                        stop_event.wait(30)
                        continue
                    events = _events(conn, since)
                    if events:
                        since = max(int(e.get("id", 0)) for e in events)
                        feed(conn, events)
            except (urllib.error.URLError, OSError, ValueError):
                since = 0  # Syncthing restarted: its event ids start again
                stop_event.wait(10)
            except Exception:
                logger.exception("Sync fuse check failed")
                stop_event.wait(30)

    threading.Thread(target=loop, daemon=True, name="sync-fuse").start()
