"""Syncthing run by Curodav to bring the user's music, Calibre library and Pineart data from their computer to the server (Settings, Libraries),
and volumes: any other folder a device shares, shown in the explorer as a folder of its own (`Volumes/<name>`, István 2026-12-02).

Curodav starts its own Syncthing with its own home (`syncthing/` next to the database), a GUI that answers only on the loopback
address, and an API key Curodav makes, so the browser never talks to Syncthing. Folders sync both ways (István, 2026-11-28, as
he ran Calibre-Web before): books added or tags edited in Curodav reach the computer too. Folders land where Curodav reads them: `libraries/Music` and `libraries/Calibre` next to the database. Pairing: the user adds the server's device ID in Syncthing
on their computer, then accepts the computer on the page; a folder the computer offers is accepted as Music or Calibre.
"""

from __future__ import annotations
from . import i18n

import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import supervise
from .log import get_logger

logger = get_logger(__name__)

TARGETS = {"music": ("Music", "Music"), "videos": ("Videos", "Videos"), "notes": ("Notes", "Notes"), "calibre": ("Books", "Calibre"),
           "pineart": ("Pineart", "Pineart"), "photos": ("Photos", "Photos")}  # kind -> (label, folder name)
IN_TREE = ("videos", "notes")  # folders that live in the file tree itself, under Collections
IGNORES = ["(?d).DS_Store", "(?d)Thumbs.db", "(?d)desktop.ini", "(?d)*.tmp", "(?d)~$*", "(?d).~lock.*#", "(?d)*.lock", "(?d)*.swp",
           "metadata.db", "metadata_db_prefs_backup.json", "*.opf"]  # what other programs leave beside notes and books
NOTES_OPTIONS = {"fsWatcherDelayS": 30, "order": "newestFirst"}  # the Notes folder: wait for typing to pause, newest note first
VOLUMES_META = "syncthing_volumes"  # {folder id: {"name": shown name}}; a volume's files live in libraries/Volumes/<folder id>
SERVER_IS_SOURCE = {"music", "calibre", "videos"}  # canon 5.1: made by share_kind, these send only; a desktop keeps a read-only copy
RECEIVE_ONLY = {"pineart", "photos"}  # folders Curodav only reads from the computer: Pineart's own data, and the pictures a computer sends to Photos
HOME_ID = "curodav-home"  # α, the user's own volume on the server (Home before 2026-12-17), offered by Curodav to the devices the user picks
KEY_META = "syncthing_api_key"
ON_META = "syncthing_on"
BIN_DAYS = "90"  # canon 5.1: the Curodav Bin keeps what a sync deletes or replaces on the server 90 days
VERSIONS = {"type": "trashcan", "params": {"cleanoutDays": BIN_DAYS}}
_process: subprocess.Popen | None = None
_lock = threading.Lock()


class SyncthingError(Exception):
    pass


def binary() -> str | None:
    return os.environ.get("CC_SYNCTHING_BIN") or shutil.which("syncthing")


def _no_probing(exe: str) -> list[str]:
    """The flag that keeps `generate` from looking for free ports, under the name this Syncthing knows; none when it has no such flag."""
    help_text = subprocess.run([exe, "generate", "--help"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    return next(([flag] for flag in ("--no-port-probing", "--skip-port-probing") if flag in help_text), [])  # 2.x and late 1.x differ


def data_dir(db_path: str | Path) -> Path:
    return Path(db_path).parent


def home(db_path: str | Path) -> Path:
    return data_dir(db_path) / "syncthing"


def libraries_dir(db_path: str | Path) -> Path:
    return data_dir(db_path) / "libraries"


def target(db_path: str | Path, kind: str) -> Path:
    tree = Path(os.environ.get("CC_FILES_DIR", "").strip() or Path(db_path).parent / "files").expanduser() / "Collections"
    if kind in IN_TREE:  # videos and notes live in the file tree itself, where the explorer, Sound and the Notebook read them
        return tree / TARGETS[kind][1]
    if kind == "photos":  # the Captures admin's folder: in the app's own data folder once the split moved it there (canon 23)
        from . import captures

        return captures.folder(db_path)
    if kind == "calibre" and (tree / "Books" / ".curodav-books").exists():  # the books left Calibre (book_store.py)
        return tree / "Books"
    return libraries_dir(db_path) / TARGETS[kind][1]


def volume_path(db_path: str | Path, folder_id: str) -> Path:
    from . import files_tree

    return libraries_dir(db_path) / "Volumes" / files_tree.safe_name(folder_id, "volume")


def volumes(conn) -> dict[str, dict]:
    """The volumes: folders shared by the user's devices that show in the explorer as their own folder, by Syncthing folder id."""
    from . import db

    try:
        return json.loads(db.get_app_meta(conn, VOLUMES_META) or "{}")
    except ValueError:
        return {}


def _save_volumes(conn, value: dict) -> None:
    from . import db

    db.set_app_meta(conn, VOLUMES_META, json.dumps(value, sort_keys=True))


def _volume_name(conn, name: str, keep: str = "") -> str:
    from . import files_tree

    clean = files_tree.safe_name(name, "")
    if not clean or clean.startswith("."):
        raise SyncthingError("Choose a name for the volume")
    if any(v["name"].lower() == clean.lower() for k, v in volumes(conn).items() if k != keep):
        raise SyncthingError(f"A volume called {clean} already exists")
    return clean


def gui_port() -> int:
    return int(os.environ.get("CC_SYNCTHING_GUI_PORT", "8385"))


def sync_port() -> int:
    return int(os.environ.get("CC_SYNCTHING_PORT", "22000"))


def _key(conn) -> str:
    from . import secret_store

    key = secret_store.get(conn, KEY_META)
    if not key:
        key = secrets.token_urlsafe(32)
        secret_store.put(conn, KEY_META, key)
    return key


def running(conn=None) -> bool:
    """Curodav's Syncthing runs: the process it started, or (after Curodav itself restarted) one still answering with its key."""
    if _process is not None and _process.poll() is None:
        return True
    if conn is None:
        return False
    try:
        _call(conn, "GET", "/rest/system/ping")
        return True
    except SyncthingError:
        return False


def start(conn, db_path: str | Path) -> None:
    """Starts Curodav's Syncthing (making its keys the first time) and remembers that it should run."""
    global _process
    from . import db

    exe = binary()
    if not exe:
        raise SyncthingError("Syncthing is not installed on the server")
    with _lock:
        if running(conn):
            db.set_app_meta(conn, ON_META, "1")
            return
        folder = home(db_path)
        if not (folder / "config.xml").is_file():
            folder.mkdir(parents=True, exist_ok=True)
            done = subprocess.run([exe, "generate", f"--home={folder}", *_no_probing(exe)], capture_output=True, timeout=60)
            if done.returncode != 0:
                raise SyncthingError("Syncthing could not set itself up: " + done.stderr.decode("utf-8", "replace")[-300:])
        log_dir = data_dir(db_path) / "services"
        log_dir.mkdir(parents=True, exist_ok=True)
        supervise.cap_log(log_dir / "syncthing.log")
        with open(log_dir / "syncthing.log", "ab") as log:
            _process = subprocess.Popen([exe, "serve", f"--home={folder}", f"--gui-address=127.0.0.1:{gui_port()}", f"--gui-apikey={_key(conn)}",
                                         "--no-browser", "--no-restart"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                        start_new_session=True)
        db.set_app_meta(conn, ON_META, "1")
    for _ in range(60):
        try:
            _call(conn, "GET", "/rest/system/ping")
            break
        except SyncthingError:
            time.sleep(0.5)
    else:
        raise SyncthingError("Syncthing started but does not answer")
    _settle(conn)


def stop(conn=None) -> None:
    global _process
    from . import db

    if (_process is None or _process.poll() is not None) and conn is not None and running(conn):
        try:
            _call(conn, "POST", "/rest/system/shutdown")
        except SyncthingError:
            pass
    with _lock:
        if _process is not None and _process.poll() is None:
            _process.terminate()
            try:
                _process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _process.kill()
        _process = None
    if conn is not None:
        db.set_app_meta(conn, ON_META, "")


_restarts = supervise.Backoff()


def _bring_back(conn, db_path: str | Path) -> None:
    """Syncthing should run but stopped (it crashed, or was killed for memory): start it again, waiting longer after each failure."""
    if not wanted(conn) or not binary() or not _restarts.ready():
        return
    try:
        logger.warning("Syncthing stopped while it should run; starting it again")
        start(conn, db_path)
        _restarts.succeeded()
    except Exception as exc:  # noqa: BLE001  told below, tried again later
        failures = _restarts.failed()
        logger.warning("Syncthing did not come back (%d in a row): %s", failures, exc)
        if failures == supervise.TELL_AFTER:
            from . import notifications

            notifications.problem(conn, "Syncthing stopped and does not start again", str(exc)[:300], "/settings/connections",
                                  key="syncthing:down")


def wanted(conn) -> bool:
    from . import db

    return db.get_app_meta(conn, ON_META) == "1"


def _call(conn, method: str, path: str, body=None):
    request = urllib.request.Request(f"http://127.0.0.1:{gui_port()}{path}", method=method, headers={"X-API-Key": _key(conn), "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:  # noqa: S310 (Curodav's own Syncthing on the loopback address)
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise SyncthingError(f"Syncthing refused that ({exc.code})") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise SyncthingError("Syncthing is not running") from exc
    return json.loads(raw) if raw.strip() else None


def _settle(conn) -> None:
    """Server-side settings Curodav wants: its own sync port, no usage reports, no self-upgrade, no default folder."""
    options = {"listenAddresses": [f"tcp://:{sync_port()}", f"quic://:{sync_port()}", "dynamic+https://relays.syncthing.net/endpoint"],
               "urAccepted": -1, "autoUpgradeIntervalH": 0, "startBrowser": False}
    _call(conn, "PATCH", "/rest/config/options", options)
    for f in _call(conn, "GET", "/rest/config/folders") or []:
        if f.get("id") == "default":
            _call(conn, "DELETE", "/rest/config/folders/default")
        elif not (f.get("versioning") or {}).get("type"):  # folders accepted before 5.1.4
            _call(conn, "PATCH", "/rest/config/folders/" + urllib.request.quote(f["id"], safe=""), {"versioning": VERSIONS})
        elif f["versioning"].get("type") == "trashcan" and (f["versioning"].get("params") or {}).get("cleanoutDays") != BIN_DAYS:
            versioning = {**f["versioning"], "params": {**(f["versioning"].get("params") or {}), "cleanoutDays": BIN_DAYS}}  # 30 -> 90 days
            _call(conn, "PATCH", "/rest/config/folders/" + urllib.request.quote(f["id"], safe=""), {"versioning": versioning})
    _books_folder(conn)


def _books_folder(conn) -> None:
    """Once the books left Calibre, the folder that brought the Calibre library brings Collections/Books, labelled Books."""
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    books, old = target(db_path, "calibre"), libraries_dir(db_path) / TARGETS["calibre"][1]
    if not db_path or books == old:
        return
    for f in _call(conn, "GET", "/rest/config/folders") or []:
        if Path(f["path"]).resolve() == old.resolve():
            (books / ".stfolder").mkdir(parents=True, exist_ok=True)  # without its marker Syncthing stops the folder ("folder marker missing")
            _call(conn, "PATCH", _folder_url(f["id"]), {"path": str(books), "label": "Books"})
            _call(conn, "POST", "/rest/db/ignores?folder=" + urllib.request.quote(f["id"], safe=""), {"ignore": IGNORES})


def status(conn, db_path: str | Path) -> dict:
    """What the Libraries page shows: whether Syncthing runs, the server's ID, the paired computers, offers waiting and folder progress."""
    out = {"installed": bool(binary()), "running": running(conn), "wanted": wanted(conn), "device_id": "", "devices": [], "pending_devices": [],
           "pending_folders": [], "folders": [], "volumes": [], "home_shared": False, "error": ""}
    if not out["running"]:
        return out
    try:
        me = _call(conn, "GET", "/rest/system/status")["myID"]
        out["device_id"] = me
        connections = (_call(conn, "GET", "/rest/system/connections") or {}).get("connections", {})
        out["devices"] = [{"id": d["deviceID"], "name": d.get("name") or d["deviceID"][:7], "connected": connections.get(d["deviceID"], {}).get("connected", False)}
                          for d in _call(conn, "GET", "/rest/config/devices") if d["deviceID"] != me]
        out["pending_devices"] = [{"id": k, "name": v.get("name") or k[:7], "address": v.get("address", "")}
                                  for k, v in (_call(conn, "GET", "/rest/cluster/pending/devices") or {}).items()]
        for folder_id, offer in (_call(conn, "GET", "/rest/cluster/pending/folders") or {}).items():
            for device_id, info in (offer.get("offeredBy") or {}).items():
                out["pending_folders"].append({"id": folder_id, "label": info.get("label") or folder_id, "device": device_id,
                                               "device_name": next((d["name"] for d in out["devices"] if d["id"] == device_id), device_id[:7]),
                                               "joins": folder_id if folder_id in volumes(conn) else ""})  # the same folder from a second device joins its volume
        shared = volumes(conn)
        from . import syncthing_hold

        held = syncthing_hold.held_folders(conn)
        names = {d["id"]: d["name"] for d in out["devices"]}
        for f in _call(conn, "GET", "/rest/config/folders") or []:
            kind = next((k for k in TARGETS if Path(f["path"]).resolve() == target(db_path, k).resolve()), "")
            kind = "volume" if not kind and (f["id"] in shared or f["id"] == HOME_ID) else kind
            state = _call(conn, "GET", "/rest/db/status?folder=" + f["id"]) or {}
            total, need = state.get("globalBytes", 0), state.get("needBytes", 0)
            out["folders"].append({"id": f["id"], "label": f.get("label") or f["id"], "kind": kind, "path": f["path"], "state": state.get("state", ""),
                                   "files": state.get("localFiles", 0), "done": 100 if not total else round(100 * (total - need) / total),
                                   "error": state.get("error", ""), "name": "α" if f["id"] == HOME_ID else shared.get(f["id"], {}).get("name", ""), "home": f["id"] == HOME_ID,
                                   "receive_only": f.get("type") == "receiveonly", "paused": bool(f.get("paused")), "held": f["id"] in held, "devices": [names.get(d["deviceID"], d["deviceID"][:7]) for d in f.get("devices", []) if d["deviceID"] != me],
                                   "device_ids": [d["deviceID"] for d in f.get("devices", [])]})
        out["volumes"] = [f for f in out["folders"] if f["kind"] == "volume"]
        out["home_shared"] = any(f["home"] for f in out["volumes"])
    except SyncthingError as exc:
        out["error"] = str(exc)
    return out


def accept_device(conn, device_id: str, name: str = "") -> None:
    _call(conn, "PUT", "/rest/config/devices/" + urllib.request.quote(device_id), {"deviceID": device_id, "name": name or "My computer", "autoAcceptFolders": False})


def remove_device(conn, device_id: str) -> None:
    _call(conn, "DELETE", "/rest/config/devices/" + urllib.request.quote(device_id))


def accept_folder(conn, db_path: str | Path, folder_id: str, device_id: str, kind: str) -> None:
    """Takes a folder the computer offers as the Music, Calibre or Pineart folder, at the place Curodav reads it from. Music
    and Calibre sync both ways; Pineart only comes in."""
    if kind not in TARGETS:
        raise SyncthingError("Choose Music, Videos, Notes, Calibre library, Pineart or Photos")
    path = target(db_path, kind)
    taken = [f for f in _call(conn, "GET", "/rest/config/folders") or [] if Path(f["path"]).resolve() == path.resolve()]
    if taken:
        raise SyncthingError(f"{TARGETS[kind][0]} already comes from another folder")
    path.mkdir(parents=True, exist_ok=True)
    _call(conn, "PUT", "/rest/config/folders/" + urllib.request.quote(folder_id, safe=""), {
        "id": folder_id, "label": TARGETS[kind][0], "path": str(path), "type": "receiveonly" if kind in RECEIVE_ONLY else "sendreceive",
        "devices": [{"deviceID": device_id}], "rescanIntervalS": 3600, "fsWatcherEnabled": True, "ignorePerms": True, "versioning": VERSIONS,
        **(NOTES_OPTIONS if kind == "notes" else {})})
    if kind in ("notes", "calibre"):
        _call(conn, "POST", "/rest/db/ignores?folder=" + urllib.request.quote(folder_id, safe=""), {"ignore": IGNORES})


def scan_notes(conn, rels: list[str] = ()) -> None:
    """After Curodav wrote notes: Syncthing looks at just those files at once, instead of waiting for its watcher."""
    if not running(conn):
        return
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    notes = target(db_path, "notes").resolve()
    for f in _call(conn, "GET", "/rest/config/folders") or []:
        if Path(f["path"]).resolve() == notes:
            for rel in list(rels)[:50] or [""]:
                _call(conn, "POST", "/rest/db/scan?folder=" + urllib.request.quote(f["id"], safe="") + ("&sub=" + urllib.request.quote(rel) if rel else ""))


def remove_folder(conn, folder_id: str, db_path: str | Path | None = None) -> str:
    """Stops syncing a folder; the files already on the server stay. A volume's files move into α, under its name; returns where."""
    _call(conn, "DELETE", "/rest/config/folders/" + urllib.request.quote(folder_id, safe=""))
    shared = volumes(conn)
    if folder_id not in shared or db_path is None:
        return ""
    name = shared.pop(folder_id)["name"]
    _save_volumes(conn, shared)
    from . import files_tree

    path = volume_path(db_path, folder_id)
    root = files_tree.root_for(conn)
    if not path.is_dir() or root is None:
        return ""
    home = root / files_tree.ALPHA
    home.mkdir(parents=True, exist_ok=True)
    dest, n = home / name, 1
    while dest.exists():
        n += 1
        dest = home / f"{name} ({n})"
    shutil.move(str(path), str(dest))
    return files_tree.ALPHA + "/" + dest.name


def _folder_url(folder_id: str) -> str:
    return "/rest/config/folders/" + urllib.request.quote(folder_id, safe="")


def accept_volume(conn, db_path: str | Path, folder_id: str, device_id: str, name: str) -> str:
    """Takes a folder a device offers as a new volume, synced both ways, or adds the device to the volume with that folder id."""
    shared = volumes(conn)
    if folder_id in shared:
        add_volume_device(conn, folder_id, device_id)
        return shared[folder_id]["name"]
    clean = _volume_name(conn, name)
    path = volume_path(db_path, folder_id)
    path.mkdir(parents=True, exist_ok=True)
    _call(conn, "PUT", _folder_url(folder_id), {
        "id": folder_id, "label": clean, "path": str(path), "type": "sendreceive", "devices": [{"deviceID": device_id}],
        "rescanIntervalS": 3600, "fsWatcherEnabled": True, "ignorePerms": True, "versioning": VERSIONS})
    shared[folder_id] = {"name": clean}
    _save_volumes(conn, shared)
    return clean


def home_path(conn) -> Path | None:
    """α on disk: the folder Curodav offers as the user's own volume."""
    from . import files_tree

    root = files_tree.root_for(conn)
    return root / files_tree.ALPHA if root is not None else None


def _alpha_folder(conn, path: Path) -> dict | None:
    """The Syncthing folder that already syncs α (the Home folder pointed there, or the Notes folder), if any."""
    real = path.resolve()
    return next((f for f in _call(conn, "GET", "/rest/config/folders") or [] if Path(f["path"]).resolve() == real), None)


def home_folder(conn) -> dict | None:
    """Syncthing's folder for Home (before it moved into α), when Curodav's Syncthing has one. Raises SyncthingError when
    Syncthing should run but does not answer; None when it is off or has no such folder."""
    if not wanted(conn):
        return None
    return next((f for f in _call(conn, "GET", "/rest/config/folders") or [] if f["id"] == HOME_ID), None)


def pause_folder(conn, folder_id: str, paused: bool) -> None:
    try:
        _call(conn, "PATCH", _folder_url(folder_id), {"paused": paused})
    except SyncthingError:
        logger.warning("Syncthing folder %s could not be %s", folder_id, "paused" if paused else "resumed")


def home_to_alpha(conn, folder: dict, alpha: Path) -> None:
    """After Home moved into α: the Home folder syncs α, with the same files at the same places inside it. When another folder
    syncs α already (Notes), Home's devices join that one and the Home folder goes (the devices keep their copies)."""
    try:
        (alpha / ".stfolder").mkdir(parents=True, exist_ok=True)  # without its marker Syncthing stops the folder
        other = _alpha_folder(conn, alpha)
        if other is not None and other["id"] != folder["id"]:
            for device in folder.get("devices") or []:
                add_volume_device(conn, other["id"], device["deviceID"])
            _call(conn, "DELETE", _folder_url(folder["id"]))
            return
        _call(conn, "PATCH", _folder_url(folder["id"]), {"path": str(alpha), "label": "α", "paused": False})
    except SyncthingError:
        logger.exception("Syncthing's Home folder could not be pointed at α")
        pause_folder(conn, folder["id"], False)


def share_home(conn, device_id: str) -> None:
    """Curodav offers α, the user's own volume, to a paired device by itself; the device accepts it where it likes. Shared
    already (by this folder or the Notes folder), the device is added to it."""
    if not any(d["deviceID"] == device_id for d in _call(conn, "GET", "/rest/config/devices") or []):
        raise SyncthingError("That device is not paired")
    path = home_path(conn)
    if path is None:
        raise SyncthingError("The file tree is off")
    existing = _alpha_folder(conn, path) if path.exists() else None
    existing = existing or next((f for f in _call(conn, "GET", "/rest/config/folders") or [] if f["id"] == HOME_ID), None)
    if existing is not None:
        add_volume_device(conn, existing["id"], device_id)
        return
    path.mkdir(parents=True, exist_ok=True)
    (path / ".stfolder").mkdir(exist_ok=True)
    _call(conn, "PUT", _folder_url(HOME_ID), {
        "id": HOME_ID, "label": "α", "path": str(path), "type": "sendreceive", "devices": [{"deviceID": device_id}],
        "rescanIntervalS": 3600, "fsWatcherEnabled": True, "ignorePerms": True, "versioning": VERSIONS, **NOTES_OPTIONS})
    _call(conn, "POST", "/rest/db/ignores?folder=" + urllib.request.quote(HOME_ID, safe=""), {"ignore": IGNORES})


def rename_volume(conn, folder_id: str, name: str) -> str:
    """Renames the volume in Curodav; the device keeps its own folder name."""
    shared = volumes(conn)
    if folder_id not in shared:
        raise SyncthingError("That volume is gone")
    shared[folder_id]["name"] = _volume_name(conn, name, keep=folder_id)
    _save_volumes(conn, shared)
    return shared[folder_id]["name"]


def set_volume_direction(conn, folder_id: str, receive_only: bool) -> None:
    if folder_id not in volumes(conn) and folder_id != HOME_ID:
        raise SyncthingError("That volume is gone")
    _call(conn, "PATCH", _folder_url(folder_id), {"type": "receiveonly" if receive_only else "sendreceive"})


def share_kind(conn, db_path: str | Path, kind: str, device_id: str) -> dict:
    """Shares the server's folder for a kind (or α, kind "home") with a paired device, making the folder when there is none; the
    device then adds a folder with the same id wherever it likes, so nothing waits on either side (Curodav for GNOME, api_sync.py)."""
    if kind == "home":
        share_home(conn, device_id)
        path = home_path(conn)
        home = (_alpha_folder(conn, path) if path is not None and path.exists() else None) or {"id": HOME_ID}
        return {"folder_id": home["id"], "label": "α", "receive_only": False}
    if kind not in TARGETS:
        raise SyncthingError("Choose one of: " + ", ".join([*TARGETS, "home"]))
    if not any(d["deviceID"] == device_id for d in _call(conn, "GET", "/rest/config/devices") or []):
        raise SyncthingError("That device is not paired")
    path = target(db_path, kind)
    existing = next((f for f in _call(conn, "GET", "/rest/config/folders") or [] if Path(f["path"]).resolve() == path.resolve()), None)
    if existing is not None:
        add_volume_device(conn, existing["id"], device_id)
        return {"folder_id": existing["id"], "label": existing.get("label") or TARGETS[kind][0], "receive_only": existing.get("type") == "receiveonly"}
    folder_id = "curodav-" + kind
    path.mkdir(parents=True, exist_ok=True)
    (path / ".stfolder").mkdir(exist_ok=True)
    _call(conn, "PUT", _folder_url(folder_id), {
        "id": folder_id, "label": TARGETS[kind][0], "path": str(path),
        "type": "receiveonly" if kind in RECEIVE_ONLY else "sendonly" if kind in SERVER_IS_SOURCE else "sendreceive",
        "devices": [{"deviceID": device_id}], "rescanIntervalS": 3600, "fsWatcherEnabled": True, "ignorePerms": True, "versioning": VERSIONS,
        **(NOTES_OPTIONS if kind == "notes" else {})})
    if kind in ("notes", "calibre"):
        _call(conn, "POST", "/rest/db/ignores?folder=" + urllib.request.quote(folder_id, safe=""), {"ignore": IGNORES})
    return {"folder_id": folder_id, "label": TARGETS[kind][0], "receive_only": kind in RECEIVE_ONLY}


def add_volume_device(conn, folder_id: str, device_id: str) -> None:
    """Shares the volume with one more paired device."""
    folder = next((f for f in _call(conn, "GET", "/rest/config/folders") or [] if f["id"] == folder_id), None)
    if folder is None:
        raise SyncthingError("That volume is gone")
    devices = folder.get("devices") or []
    if not any(d["deviceID"] == device_id for d in devices):
        _call(conn, "PATCH", _folder_url(folder_id), {"devices": devices + [{"deviceID": device_id}]})


def ignore_folder(conn, folder_id: str, device_id: str, label: str = "") -> None:
    """A folder the user never wants stops being offered by that device."""
    device = next((d for d in _call(conn, "GET", "/rest/config/devices") or [] if d["deviceID"] == device_id), None)
    if device is None:
        raise SyncthingError("That device is not paired")
    ignored = device.get("ignoredFolders") or []
    if not any(i.get("id") == folder_id for i in ignored):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _call(conn, "PATCH", "/rest/config/devices/" + urllib.request.quote(device_id), {"ignoredFolders": ignored + [{"id": folder_id, "label": label, "time": stamp}]})


def after_sync(conn, db_path: str | Path) -> list[str]:
    """When a folder has finished a sync that changed it: starts the music scan or the book import in the background. Returns those folders."""
    from . import db, media_calibre_audit

    try:
        seen = json.loads(db.get_app_meta(conn, "syncthing_sequences") or "{}")
    except ValueError:
        seen = {}
    done = []
    for f in status(conn, db_path)["folders"]:
        try:
            sequence = (_call(conn, "GET", "/rest/db/status?folder=" + f["id"]) or {}).get("sequence", 0)
        except SyncthingError:
            continue
        if f["state"] != "idle" or f["done"] != 100 or seen.get(f["id"]) == sequence:
            continue
        if f["kind"] == "pineart":
            from . import art_import

            # Left unseen when it cannot be read yet, so it is read at the next look.
            if art_import.sync_folder(conn, target(db_path, "pineart")) is None:
                continue
        elif f["kind"] == "notes":
            from . import notes_files

            notes_files.sync(conn)
        elif f["kind"] and f["kind"] != "videos":  # Sound reads the videos folder when it is opened
            media_calibre_audit.start_job(conn, "music_scan" if f["kind"] == "music" else "sync_books", queue=True)
        seen[f["id"]] = sequence
        done.append(f["id"])
    db.set_app_meta(conn, "syncthing_sequences", json.dumps(seen))
    return done


def start_scheduler(db_path) -> threading.Event:
    """Starts Syncthing with Curodav when it was on, and rescans what it brings in; stopped with the app."""
    from . import db

    stop_event = threading.Event()

    def loop():
        try:
            with db.connect(db_path, reuse_schema=True) as conn:
                from . import syncthing_hold

                syncthing_hold.recover(conn)  # folders a move left paused when Curodav stopped half way stay paused, and the user is told
                if wanted(conn) and binary():
                    start(conn, db_path)
        except Exception:
            logger.exception("Syncthing did not start")
        from . import heartbeat

        while not stop_event.wait(60):
            heartbeat.beat("syncthing", 60)
            try:
                with db.connect(db_path, reuse_schema=True) as conn:
                    if not running(conn):
                        _bring_back(conn, db_path)
                        continue
                    _restarts.succeeded()
            except Exception:
                continue
            supervise.cap_log(data_dir(db_path) / "services" / "syncthing.log")
            try:
                with db.connect(db_path, reuse_schema=True) as conn:
                    after_sync(conn, db_path)
            except Exception:
                logger.exception("Syncthing check failed")
        heartbeat.forget("syncthing")

    threading.Thread(target=loop, daemon=True, name="syncthing").start()
    from . import sync_fuse

    sync_fuse.start(db_path, stop_event)  # the server's own delete fuse over what devices send (FS-6)
    return stop_event
