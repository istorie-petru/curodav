"""Syncthing folders stay still while Curodav moves files (FS-4, after the books loss of 2026-12-08).

A folder Syncthing shares sends every file that leaves it to the other devices as a deletion. On 2026-12-08 a migration moved the
books out of the PC's synced Calibre folder and the server's copy was emptied (restored 2026-12-13). So a migration or a job that
moves files in or out of a folder runs inside `hold`:

    with syncthing_hold.hold(conn, [source, dest], "Books leave the Calibre library") as held:
        held.moved(source, dest)  # the folder that synced `source` syncs `dest` afterwards
        ...move the files...

Every Syncthing on this machine is asked: Curodav's own and the machine's own (the user's desktop Syncthing on the PC, found by its
config.xml). Each folder whose path holds or sits inside one of the paths is paused before the first file moves; paused here, the
folder sends nothing, so the other devices see no change at all. A running Syncthing is paused through its REST API, a stopped one in
its config.xml, so it starts paused.

Afterwards each folder follows the move (`moved`) and is resumed only when it still holds its files: at most 2% fewer bytes than
before (leaving out what the folders never sync, like Calibre's metadata.db), and not empty when it had files. A folder that lost more stays paused, and the user is told which and why (a notification
pointing to Settings > Connections, where Resume is). A move that dies half way leaves its folders paused too: `recover` finds
them at the next start. Dry runs of migrations on a copy leave Syncthing alone.
"""

from __future__ import annotations

import fnmatch
import json
import os
import ssl
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from .log import get_logger

logger = get_logger(__name__)

HELD_META = "syncthing_held"  # {"<instance>|<folder id>": {"label", "path", "reason", "since", "kept"}}
KEEP_SHARE = 0.98  # a folder resumes when it still holds this share of its bytes
OWN, MACHINE = "curodav", "machine"


class Instance:
    """One Syncthing on this machine, reached through its REST API when it runs, or through its config.xml when it does not."""

    def __init__(self, name: str, config: Path | None, address: str = "", key: str = "", tls: bool = False):
        self.name, self.config, self.address, self.key, self.tls = name, config, address, key, tls
        self.live = bool(address and key) and self._ping()

    def _call(self, method: str, path: str, body=None):
        url = ("https://" if self.tls else "http://") + self.address + path
        request = urllib.request.Request(url, method=method, headers={"X-API-Key": self.key, "Content-Type": "application/json"},
                                         data=json.dumps(body).encode() if body is not None else None)
        context = ssl._create_unverified_context() if self.tls else None  # the GUI's own self-signed certificate, on the loopback address
        with urllib.request.urlopen(request, timeout=10, context=context) as resp:  # noqa: S310
            raw = resp.read()
        return json.loads(raw) if raw.strip() else None

    def _ping(self) -> bool:
        try:
            self._call("GET", "/rest/system/ping")
            return True
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def folders(self) -> list[dict]:
        if self.live:
            return self._call("GET", "/rest/config/folders") or []
        if self.config is None or not self.config.is_file():
            return []
        root = ET.parse(self.config).getroot()
        return [{"id": f.get("id"), "label": f.get("label") or f.get("id"), "path": f.get("path") or "", "paused": (f.findtext("paused") or "").strip() == "true"}
                for f in root.findall("folder")]

    def patch(self, folder_id: str, change: dict) -> None:
        """Changes `paused` and `path` of one folder."""
        if self.live:
            self._call("PATCH", "/rest/config/folders/" + urllib.request.quote(folder_id, safe=""), change)
            return
        if self.config is None:
            return
        tree = ET.parse(self.config)
        for f in tree.getroot().findall("folder"):
            if f.get("id") == folder_id:
                if "paused" in change:  # a child element in Syncthing's file, while id, label and path are attributes
                    paused = f.find("paused")
                    paused = ET.SubElement(f, "paused") if paused is None else paused
                    paused.text = "true" if change["paused"] else "false"
                if "path" in change:
                    f.set("path", change["path"])
        tmp = self.config.with_name(self.config.name + ".curodav")
        tree.write(tmp, encoding="utf-8", xml_declaration=True)
        os.replace(tmp, self.config)


def _own(conn) -> Instance | None:
    from . import syncthing_service as st

    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    config = st.home(db_path) / "config.xml" if db_path else None
    if not st.wanted(conn) and (config is None or not config.is_file()):
        return None
    return Instance(OWN, config, f"127.0.0.1:{st.gui_port()}", st._key(conn))


def _machine_configs() -> list[Path]:
    """The machine's own Syncthing config: CC_MACHINE_SYNCTHING names it (or `off`), else the places Syncthing keeps it."""
    named = os.environ.get("CC_MACHINE_SYNCTHING", "").strip()
    if named:
        return [] if named == "off" else [Path(named).expanduser()]
    homes = [Path(os.environ["XDG_STATE_HOME"]) / "syncthing"] if os.environ.get("XDG_STATE_HOME") else []
    homes += [Path.home() / ".local" / "state" / "syncthing", Path.home() / ".config" / "syncthing"]
    return [h / "config.xml" for h in homes if (h / "config.xml").is_file()][:1]


def _machine(own: Instance | None) -> Instance | None:
    for config in _machine_configs():
        if own is not None and own.config is not None and own.config.resolve() == config.resolve():
            return None
        try:
            gui = ET.parse(config).getroot().find("gui")
        except (ET.ParseError, OSError):
            logger.warning("The Syncthing settings at %s could not be read", config)
            return None
        if gui is None:
            return Instance(MACHINE, config)
        address = (gui.findtext("address") or "").strip()
        address = address.replace("0.0.0.0", "127.0.0.1").replace("[::]", "[::1]")
        return Instance(MACHINE, config, address, (gui.findtext("apikey") or "").strip(), gui.get("tls") == "true")
    return None


def instances(conn) -> list[Instance]:
    own = _own(conn)
    return [i for i in (own, _machine(own)) if i is not None]


def _overlaps(folder: Path, paths: list[Path]) -> bool:
    return any(folder == p or folder.is_relative_to(p) or p.is_relative_to(folder) for p in paths)


def _real(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _ignored(name: str) -> bool:
    """What Curodav's folders never sync (Calibre's metadata.db and .opf files, editor leftovers) does not count either."""
    from . import syncthing_service as st

    return any(fnmatch.fnmatch(name, pattern.removeprefix("(?d)")) for pattern in st.IGNORES)


def _size(path: Path) -> tuple[int, int]:
    """Files and bytes in a synced folder, leaving out Syncthing's own (.stfolder, .stversions, .stignore) and `_ignored` ones."""
    files = total = 0
    if not path.is_dir():
        return 0, 0
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith(".st")]
        for name in filenames:
            if name.startswith(".st") or _ignored(name):
                continue
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
                files += 1
            except OSError:
                pass
    return files, total


def _held(conn) -> dict:
    from . import db

    try:
        return json.loads(db.get_app_meta(conn, HELD_META) or "{}")
    except ValueError:
        return {}


def _save_held(conn, value: dict) -> None:
    from . import db

    db.set_app_meta(conn, HELD_META, json.dumps(value, sort_keys=True))


@dataclass
class _Paused:
    instance: Instance
    folder_id: str
    label: str
    path: Path
    files: int
    size: int


@dataclass
class Held:
    """The folders one `hold` paused, and where moved folders go."""
    conn: object
    reason: str
    paused: list[_Paused] = field(default_factory=list)
    moves: dict[Path, Path] = field(default_factory=dict)

    def moved(self, old: str | Path, new: str | Path) -> None:
        """The folder that synced `old` syncs `new` once the move is done."""
        self.moves[_real(old)] = _real(new)

    def _pause(self, paths: list[Path]) -> None:
        held = _held(self.conn)
        for instance in instances(self.conn):
            try:
                folders = instance.folders()
            except (urllib.error.URLError, OSError, ValueError, ET.ParseError):
                logger.warning("Syncthing (%s) could not be asked about its folders before files move", instance.name)
                continue
            for f in folders:
                path = _real(f["path"]) if f.get("path") else None
                if path is None or f.get("paused") or not _overlaps(path, paths):
                    continue  # a folder paused already is left as it is, and stays paused
                files, size = _size(path)
                held[f"{instance.name}|{f['id']}"] = {"label": f.get("label") or f["id"], "path": str(path), "reason": self.reason,
                                                      "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kept": False}
                _save_held(self.conn, held)  # written down first, so `recover` finds a folder paused by a run that died here
                self.paused.append(_Paused(instance, f["id"], f.get("label") or f["id"], path, files, size))
                instance.patch(f["id"], {"paused": True})
                logger.info("Syncthing (%s) folder %s paused: %s", instance.name, f["id"], self.reason)

    def _release(self) -> None:
        from . import notifications

        held = _held(self.conn)
        for p in self.paused:
            key = f"{p.instance.name}|{p.folder_id}"
            path = self.moves.get(p.path, p.path)
            try:
                if path != p.path:
                    (path / ".stfolder").mkdir(parents=True, exist_ok=True)  # without its marker Syncthing stops the folder
                    p.instance.patch(p.folder_id, {"path": str(path)})
                files, size = _size(path)
                if size >= p.size * KEEP_SHARE and (files or not p.files):
                    p.instance.patch(p.folder_id, {"paused": False})
                    held.pop(key, None)
                    logger.info("Syncthing (%s) folder %s resumed after: %s", p.instance.name, p.folder_id, self.reason)
                    continue
            except (urllib.error.URLError, OSError, ValueError, ET.ParseError):
                logger.exception("Syncthing (%s) folder %s could not be pointed on or resumed", p.instance.name, p.folder_id)
                files, size = _size(path)
            held.setdefault(key, {"label": p.label, "path": str(path), "reason": self.reason})
            held[key].update(path=str(path), kept=True)
            lost = max(p.files - files, 0)
            logger.warning("Syncthing (%s) folder %s stays paused: %d of %d files left %s during %s", p.instance.name, p.folder_id, lost, p.files, path, self.reason)
            where = "Resume it in Settings > Connections" if p.instance.name == OWN else "Resume it in Syncthing on this computer"
            notifications.problem(self.conn, f"Syncing paused: {p.label}",
                                  f"{self.reason} moved {lost} of {p.files} files out of {path}. Syncing them now would delete them on your other "
                                  f"devices, so the folder stays paused. Check where the files are, then: {where}.",
                                  url="/settings/connections", key=f"syncthing-held-{key}-{held[key].get('since', '')}")
        _save_held(self.conn, held)


@contextmanager
def hold(conn, paths, reason: str) -> Iterator[Held]:
    """Pauses every Syncthing folder on this machine that holds or sits inside one of `paths` while the block moves files."""
    from . import migrations

    held = Held(conn, reason)
    if migrations.DRY_RUN:  # a dry run on a copy moves nothing and must not touch the real Syncthing
        yield held
        return
    try:
        held._pause([_real(p) for p in paths])  # when one folder cannot be paused, nothing moves and those paused already are resumed
        yield held
    finally:
        held._release()


def held_folders(conn) -> dict:
    """Curodav's own folders a move left paused, by folder id (Settings > Connections shows them with Resume)."""
    return {k.split("|", 1)[1]: v for k, v in _held(conn).items() if k.startswith(OWN + "|")}


def resume(conn, folder_id: str) -> None:
    """The user checked the folder: it syncs again."""
    from . import syncthing_service as st

    st._call(conn, "PATCH", "/rest/config/folders/" + urllib.request.quote(folder_id, safe=""), {"paused": False})
    held = _held(conn)
    held.pop(f"{OWN}|{folder_id}", None)
    _save_held(conn, held)


def recover(conn) -> None:
    """At start: a move that died half way left folders paused and unchecked; they stay paused and the user is told."""
    from . import notifications

    held = _held(conn)
    for key, entry in held.items():
        if entry.get("kept"):
            continue
        entry["kept"] = True
        where = "Settings > Connections" if key.startswith(OWN + "|") else "Syncthing on this computer"
        notifications.problem(conn, f"Syncing paused: {entry.get('label', key)}",
                              f"Curodav stopped while files moved ({entry.get('reason', '')}), so the folder stays paused. Check {entry.get('path', '')}, then resume it in {where}.",
                              url="/settings/connections", key=f"syncthing-held-{key}-{entry.get('since', '')}")
    if held:
        _save_held(conn, held)
