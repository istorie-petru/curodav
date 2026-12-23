"""Films and series over /api/v1/media/videos, for the Plack phone app: the Videos folder with each file's Library entry,
the file itself (seekable), subtitles, a poster frame and where playback stopped. Reading needs read:media, saving the
place write:media. Nothing is transcoded: a file the phone cannot play is prepared once (repackaged) on request.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Annotated

from fastapi import BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .. import api_contract, modules, stable_ids, video, video_library
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies_media
from ..api_models import media as m
from ..deps import get_db

router = api_contract.router("/api/v1/media/videos")
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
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


def _video(video_id: str, token=Read, conn=Depends(_ready)) -> int:
    """A video by its uid, or by its number until 6.0. The token is checked first, so nobody without one learns which videos exist."""
    return _run(stable_ids.number, conn, "video_files", video_id)


Video = Annotated[int, Depends(_video)]


@router.get("", response_model=m.VideoList, operation_id="videoList")
def videos(request: Request, tasks: BackgroundTasks, entry: str = "", conn=Depends(_ready), token=Read):
    """Every film and episode, or only those of one Library entry; `entry` on each item is its entry's uid or ""."""
    video.scan(conn)
    tasks.add_task(video.probe_pending, request.app.state.settings.db_path)
    return {"items": video_library.listing(conn, entry)}


@router.get("/{video_id}", response_model=m.VideoDetail, operation_id="videoItem")
def one(video_id: Video, conn=Depends(_ready), token=Read):
    _run(video.read_now, conn, video_id)
    return {**_run(video_library.one, conn, video_id), "state": _run(video.prepared, conn, video_id)[1]}


@router.post("/{video_id}/prepare", response_model=m.VideoState, operation_id="videoPrepare")
def prepare(video_id: Video, conn=Depends(_ready), token=Read):
    """Starts repackaging a file the phone cannot play as it is; answers its state (ready, running or why it failed)."""
    return {"state": _run(video.prepare, conn, video_id)}


@router.get("/{video_id}/file", operation_id="videoFile", **api_contract.binary("video/mp4", page=True))
def file(video_id: Video, original: bool = False, conn=Depends(_ready), token=Read):
    """The playable copy; `original=true` sends the file as it is, for a player that opens MKV and other containers itself."""
    if original:
        path = _run(video.file_of, conn, video_id)[1]
        return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "video/mp4"))
    path, state = _run(video.prepared, conn, video_id)
    if state != "ready":
        raise _fail(409, "not_ready", "This video is being prepared; ask again in a moment.")
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "video/mp4"))  # answers Range requests


@router.get("/{video_id}/subtitles/{which}", operation_id="videoSubtitles", **api_contract.binary("text/vtt", page=True))
def subtitles(video_id: Video, which: str, conn=Depends(_ready), token=Read):
    return Response(_run(video.subtitles, conn, video_id, which), media_type="text/vtt; charset=utf-8")


@router.get("/{video_id}/poster", operation_id="videoPoster", **api_contract.binary("image/jpeg", page=True))
def poster(video_id: Video, conn=Depends(_ready), token=Read):
    return FileResponse(_run(video.poster, conn, video_id), headers={"Cache-Control": "private, max-age=86400"})


@router.put("/{video_id}/place", response_model=m.Video, operation_id="videoPlace")
def place(video_id: Video, body: takes(bodies_media.VideoPlaceBody), conn=Depends(_ready), token=Write):
    """{"position", "duration"} in seconds, or {"watched": true|false}. Playing to the end marks the Library entry on."""
    if "watched" in body:
        return _run(video_library.set_watched, conn, video_id, bool(body["watched"]))
    return _run(video_library.save_place, conn, video_id, body.get("position") or 0, body.get("duration") or 0)
