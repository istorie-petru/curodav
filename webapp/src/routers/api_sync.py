"""Folder sync over /api/v1, for Curodav for GNOME: the desktop pairs its own Syncthing with the server's and has the server share
its folders, without the user ever opening Syncthing. The server side is the Syncthing that Settings > Connections drives
(syncthing_service.py).

- GET  /api/v1/sync           -> the server's Syncthing: running, device id, sync port, paired devices, folders
- POST /api/v1/sync/start     -> {running}
- POST /api/v1/sync/devices   {device_id, name}          -> {paired}
- POST /api/v1/sync/folders   {folder_id, device_id, kind | volume}  -> {folder_id, name}   a folder the desktop offers, taken
- POST /api/v1/sync/share     {kind, device_id}          -> {folder_id, label, receive_only}  a server folder (or α) offered to it
- POST /api/v1/sync/pair      {code, password, name, public_key, syncthing_id, folders}  -> {computer_id, ...}  home network only
- GET  /api/v1/sync/challenge -> {challenge}   for a paired computer (X-Curodav-Computer), single use, one minute
- GET  /api/v1/sync/trips, POST /api/v1/sync/trips/{folder_id}/{yes|restore}   the server's fuse (sync_fuse.py)
- GET  /api/v1/sync/bin?folder_id=, POST /api/v1/sync/bin/restore {folder_id, since}   the Curodav Bin, 90 days

Sealed shut (canon 5.1, roadmap FS-8): no bearer token reaches these, whatever its scopes. Only a computer paired in person on
the home network (sync_computers.py), signing a fresh challenge with its own device key, does. Everything else answers the
same plain 404 as a missing page, so nobody can tell the routes are here (no token and no signature gets the 401 of every
API address).
canon: 23. Spheres and the ecosystem (Curodav for GNOME)
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import Depends, HTTPException, Request

from .. import access_tokens, api_activity, api_auth, api_contract, sync_computers, sync_fuse
from .. import syncthing_service as st
from ..api_contract import takes
from ..api_models import bodies_sync, bodies_sync_pairing
from ..api_models.sync import SyncFolder, SyncPaired, SyncRunning, SyncShared, SyncStatus
from ..api_models.sync_pairing import SyncAnswered, SyncBin, SyncChallenge, SyncComputerPaired, SyncExpected, SyncLeft, SyncRestored, SyncTrips
from ..deps import get_db
from ..log import get_logger

logger = get_logger(__name__)
router = api_contract.router("/api/v1/sync")
# Syncthing's device id: eight groups of seven base32 letters and digits, with dashes.
DEVICE_ID = re.compile(r"^[A-Z2-7]{7}(-[A-Z2-7]{7}){7}$")


MISSING = HTTPException(404, detail="Not Found")


async def sealed(request: Request, conn=Depends(get_db)) -> dict[str, Any]:
    """The paired computer that signed this call (FS-8), or a refusal: no token and no signature is the 401 of every API address;
    a real token whatever its scopes, or a signature that does not check out, is the plain 404 of a missing page."""
    if request.headers.get("x-curodav-computer"):
        try:
            return sync_computers.verify(conn, request, await request.body())
        except sync_computers.Refused:
            raise MISSING from None
    api_auth.authenticate(request, conn, None)
    raise MISSING


def _own_device(computer: dict[str, Any], device_id: str) -> str:
    """A computer pairs and shares only its own Syncthing device."""
    if device_id != computer.get("syncthing_id"):
        raise MISSING
    return device_id


def _db_path(request: Request):
    return request.app.state.settings.db_path


def _log(conn, token: dict[str, Any], request: Request) -> None:
    if token.get("computer_id"):
        logger.info("Sync: %s %s by %s", request.method, request.url.path, token.get("name"))
        return
    what, where = api_activity.describe_request(conn, request.method, request.url.path, "")
    access_tokens.log_activity(conn, token["uid"], "api", what, where)


def _device(value: Any) -> str:
    device_id = str(value or "").strip().upper()
    if not DEVICE_ID.match(device_id):
        raise HTTPException(422, detail={"error": "invalid", "message": "device_id must be a Syncthing device ID"})
    return device_id


def _run(run, *args, **kwargs):
    try:
        return run(*args, **kwargs)
    except st.SyncthingError as exc:
        raise HTTPException(409, detail={"error": "sync", "message": str(exc)}) from None


@router.get("", response_model=SyncStatus, operation_id="syncStatus")
def sync_status(request: Request, conn=Depends(get_db), token=Depends(sealed)):
    out = st.status(conn, _db_path(request))
    return {"running": out["running"], "installed": out["installed"], "device_id": out["device_id"], "sync_port": st.sync_port(),
            "devices": out["devices"], "folders": out["folders"], "home_shared": out["home_shared"], "error": out["error"],
            "kinds": [{"kind": k, "name": v[0]} for k, v in st.TARGETS.items()]}


@router.post("/start", response_model=SyncRunning, operation_id="syncStart")
def sync_start(request: Request, conn=Depends(get_db), token=Depends(sealed)):
    """Starts the server's Syncthing; it stays on, as the switch in Settings does."""
    if not st.running(conn):
        _run(st.start, conn, _db_path(request))
    _log(conn, token, request)
    return {"running": st.running(conn)}


@router.post("/devices", response_model=SyncPaired, operation_id="syncPairDevice")
def sync_pair_device(request: Request, body: takes(bodies_sync.SyncDeviceBody), conn=Depends(get_db), token=Depends(sealed)):
    device_id = _own_device(token, _device(body.get("device_id")))
    _run(st.accept_device, conn, device_id, str(body.get("name") or "Curodav for GNOME")[:80])
    _log(conn, token, request)
    return {"paired": device_id}


@router.post("/folders", response_model=SyncFolder, operation_id="syncAcceptFolder")
def sync_accept_folder(request: Request, body: takes(bodies_sync.SyncFolderBody), conn=Depends(get_db), token=Depends(sealed)):
    """Takes a folder a paired device offers: as a library kind (music, calibre, pineart...) or, with `volume`, as a volume."""
    folder_id, device_id = str(body.get("folder_id") or "").strip(), _own_device(token, _device(body.get("device_id")))
    kind, volume = str(body.get("kind") or ""), str(body.get("volume") or "").strip()
    if not folder_id or not (kind or volume):
        raise HTTPException(422, detail={"error": "invalid", "message": "folder_id and kind or volume are needed"})
    if volume:
        name = _run(st.accept_volume, conn, _db_path(request), folder_id, device_id, volume)
    else:
        _run(st.accept_folder, conn, _db_path(request), folder_id, device_id, kind)
        name = st.TARGETS[kind][0]
    _log(conn, token, request)
    return {"folder_id": folder_id, "name": name}


@router.post("/share", response_model=SyncShared, operation_id="syncShare")
def sync_share(request: Request, body: takes(bodies_sync.SyncShareBody), conn=Depends(get_db), token=Depends(sealed)):
    """Shares the server's Music, Books, Notes, Videos, Pineart or Photos folder, or with kind "home" α, with a paired device."""
    kind, device_id = str(body.get("kind") or ""), _own_device(token, _device(body.get("device_id")))
    if not sync_computers.may_sync(token, kind):
        raise MISSING
    out = _run(st.share_kind, conn, _db_path(request), kind, device_id)
    _log(conn, token, request)
    return out


# ---------------------------------------------------------------- in-person pairing (sync_computers.py)
def _not_at_home(request: Request, conn=Depends(get_db)) -> None:
    """Checked before the body is read: from outside the home network the pairing address answers like any API address."""
    if not sync_computers.at_home(request):
        _refuse(request, conn)


def _refuse(request: Request, conn) -> None:
    """The answer of any API address to this caller: the 401 without a token, the plain 404 of a missing page with one."""
    api_auth.authenticate(request, conn, None)
    raise MISSING


@router.post("/pair", response_model=SyncComputerPaired, operation_id="syncPairComputer")
def sync_pair_computer(request: Request, body: takes(bodies_sync_pairing.SyncPairBody, optional=True) = None, conn=Depends(get_db),
                       _home=Depends(_not_at_home)):
    """Home network only, with the one-time code from Settings, Connections and the account password. A refusal, for whatever
    reason, is the answer of any API address (`_refuse`), so it says nothing about why."""
    try:
        return _run(sync_computers.pair, conn, request.app.state.settings, request, body or {})
    except sync_computers.Refused:
        _refuse(request, conn)


@router.get("/challenge", response_model=SyncChallenge, operation_id="syncChallenge")
def sync_challenge(request: Request, conn=Depends(get_db)):
    """A fresh challenge, only for a computer on the list (X-Curodav-Computer)."""
    if request.headers.get("x-curodav-computer", "") not in sync_computers.computers(conn):
        api_auth.authenticate(request, conn, None)
        raise MISSING
    return {"challenge": sync_computers.challenge()}


@router.post("/leave", response_model=SyncLeft, operation_id="syncLeave")
def sync_leave(conn=Depends(get_db), token=Depends(sealed)):
    """Disconnect on the computer: off the list, its API connection and its Syncthing device gone, as Remove in Settings does."""
    return {"left": sync_computers.remove(conn, token["computer_id"]) is not None}


# ---------------------------------------------------------------- the server's fuse and the Bin (sync_fuse.py)
@router.get("/trips", response_model=SyncTrips, operation_id="syncTrips")
def sync_trips(conn=Depends(get_db), token=Depends(sealed)):
    """The paused folders shared with the calling computer (not the others')."""
    return {"items": [{"folder_id": k, "label": v.get("label") or k, "reason": v.get("reason", ""), "deleted_count": int(v.get("deleted_count", 0)),
                       "rewritten": int(v.get("rewritten", 0)), "at": int(v.get("at", 0))}
                      for k, v in sync_fuse.trips(conn).items() if sync_computers.owns_folder(conn, token, k)]}


def _own_folder(conn, computer: dict[str, Any], folder_id: str) -> str:
    """A computer answers for, and reads the Bin of, only folders shared with its own device; others look missing."""
    if not sync_computers.owns_folder(conn, computer, folder_id):
        raise MISSING
    return folder_id


@router.post("/trips/{folder_id}/{answer}", response_model=SyncAnswered, operation_id="syncAnswerTrip")
def sync_answer_trip(folder_id: str, answer: str, request: Request, conn=Depends(get_db), token=Depends(sealed)):
    if answer not in ("yes", "restore"):
        raise HTTPException(422, detail={"error": "invalid", "message": "answer is yes or restore"})
    said = _run(sync_fuse.resolve, conn, _own_folder(conn, token, folder_id), answer)
    _log(conn, token, request)
    return {"said": said}


@router.post("/expect", response_model=SyncExpected, operation_id="syncExpect")
def sync_expect(request: Request, body: takes(bodies_sync_pairing.SyncExpectBody), conn=Depends(get_db), token=Depends(sealed)):
    """The computer's own fuse asked and got "Yes, remove": the server's fuse lets exactly these paths through (sync_fuse.expect)."""
    folder_id = _own_folder(conn, token, str(body.get("folder_id") or ""))
    count = sync_fuse.expect(conn, folder_id, token.get("name") or "A computer", list(body.get("deleted") or []), list(body.get("rewritten") or []))
    _log(conn, token, request)
    return {"expected": count}


@router.get("/bin", response_model=SyncBin, operation_id="syncBin")
def sync_bin(folder_id: str, conn=Depends(get_db), token=Depends(sealed)):
    return {"items": _run(sync_fuse.bin_items, conn, _own_folder(conn, token, folder_id))}


@router.post("/bin/restore", response_model=SyncRestored, operation_id="syncRestoreBin")
def sync_restore_bin(request: Request, body: takes(bodies_sync_pairing.SyncRestoreBody), conn=Depends(get_db), token=Depends(sealed)):
    folder_id = _own_folder(conn, token, str(body.get("folder_id") or ""))
    restored = _run(sync_fuse.restore_all, conn, folder_id, float(body.get("since") or 0))
    _log(conn, token, request)
    return {"restored": restored}
