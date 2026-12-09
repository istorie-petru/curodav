"""Films and series over /api/v1/media/videos, for the Plack phone app: the Videos folder with each file's Library entry,
the file itself (seekable), subtitles, a poster frame and where playback stopped. Reading needs read:media, saving the
place write:media. Nothing is transcoded: a file the phone cannot play is prepared once (repackaged) on request.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .. import modules, video, video_library
from ..api_auth import require
from ..deps import get_db

router = APIRouter(prefix="/api/v1/media/videos", tags=["api-v1"])
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
Body_ = Annotated[dict[str, Any], Body()]
TYPES = {".webm": "video/webm", ".mkv": "video/x-matroska"}


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message})


def _run(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise _fail(404, "not_found", "No video has that id; the folder may have changed, so read the list again.") from None
    except (ValueError, TypeError) as exc:
        raise _fail(422, "invalid", str(exc)) from None


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled("library"):
        raise _fail(404, "not_found", "The Library is switched off on this server.")
    if video.folder(conn) is None:
        raise _fail(404, "not_found", "This server has no Videos folder.")
    return conn


@router.get("")
def videos(request: Request, tasks: BackgroundTasks, entry: str = "", conn=Depends(_ready), token=Read):
    """Every film and episode, or only those of one Library entry; `entry` on each item is its entry's uid or ""."""
    video.scan(conn)
    tasks.add_task(video.probe_pending, request.app.state.settings.db_path)
    return {"items": video_library.listing(conn, entry)}


@router.get("/{video_id}")
def one(video_id: int, conn=Depends(_ready), token=Read):
    _run(video.read_now, conn, video_id)
    return {**_run(video_library.one, conn, video_id), "state": _run(video.prepared, conn, video_id)[1]}


@router.post("/{video_id}/prepare")
def prepare(video_id: int, conn=Depends(_ready), token=Read):
    """Starts repackaging a file the phone cannot play as it is; answers its state (ready, running or why it failed)."""
    return {"state": _run(video.prepare, conn, video_id)}


@router.get("/{video_id}/file")
def file(video_id: int, original: bool = False, conn=Depends(_ready), token=Read):
    """The playable copy; `original=true` sends the file as it is, for a player that opens MKV and other containers itself."""
    if original:
        path = _run(video.file_of, conn, video_id)[1]
        return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "video/mp4"))
    path, state = _run(video.prepared, conn, video_id)
    if state != "ready":
        raise _fail(409, "not_ready", "This video is being prepared; ask again in a moment.")
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "video/mp4"))  # answers Range requests


@router.get("/{video_id}/subtitles/{which}")
def subtitles(video_id: int, which: str, conn=Depends(_ready), token=Read):
    return Response(_run(video.subtitles, conn, video_id, which), media_type="text/vtt; charset=utf-8")


@router.get("/{video_id}/poster")
def poster(video_id: int, conn=Depends(_ready), token=Read):
    return FileResponse(_run(video.poster, conn, video_id), headers={"Cache-Control": "private, max-age=86400"})


@router.put("/{video_id}/place")
def place(video_id: int, body: Body_, conn=Depends(_ready), token=Write):
    """{"position", "duration"} in seconds, or {"watched": true|false}. Playing to the end marks the Library entry on."""
    if "watched" in body:
        return _run(video_library.set_watched, conn, video_id, bool(body["watched"]))
    return _run(video_library.save_place, conn, video_id, body.get("position") or 0, body.get("duration") or 0)
