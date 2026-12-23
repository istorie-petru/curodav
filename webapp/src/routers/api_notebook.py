"""Routes of /api/v1/notebook, the phone Notes app's surface (src/api_notebook.py). Reading needs read:notes, writing
notes and entries write:notes, writing sources write:library.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations


from fastapi import Body, Depends, HTTPException, Request, Response

from .. import api_contract, access_tokens, api_activity, api_media, api_notebook, db, image_sniff, modules
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies as sent
from ..api_models import notes as m
from ..api_models.common import Uid
from ..api_write import EditError
from ..deps import get_db

router = api_contract.router("/api/v1/notebook")
Read = Depends(require("read:notes"))
Write = Depends(require("write:notes"))
Library = Depends(require("write:library"))
MAX_IMAGE_BYTES = 8 * 1024 * 1024
_STATUS = {"conflict": 409, "not_found": 404, "invalid": 422, "forbidden": 403}


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled("notebook"):
        raise HTTPException(404, detail={"error": "not_found", "message": "The Notebook is switched off on this server."})
    return conn


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except EditError as exc:
        raise HTTPException(_STATUS[exc.code], detail={"error": exc.code, "message": str(exc)}) from None


def _log(conn, token, request: Request) -> None:
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))


@router.get("/index", response_model=m.NotebookIndex, operation_id="notebookIndex")
def index(request: Request, conn=Depends(_ready), token=Read):
    _log(conn, token, request)
    return api_notebook.index(conn)


@router.post("/bodies", response_model=m.NotebookBodies, operation_id="notebookBodies")
def bodies(body: takes(sent.UidsBody), conn=Depends(_ready), token=Read):
    """Body: {"uids": [...]}; the text of up to 100 notes."""
    return _run(api_notebook.bodies, conn, body.get("uids"))


@router.get("/names", response_model=m.NotebookNames, operation_id="notebookNames")
def names(conn=Depends(_ready), token=Read):
    """Note titles, glossary terms, contacts, tasks, events and citation handles, for writing and reading Markdown."""
    from .. import notebook_markdown_names

    found = notebook_markdown_names.from_db(conn)
    return {"notes": found.notes, "entries": found.entries, "contacts": found.contacts, "tasks": found.tasks,
            "events": found.events, "handles": found.handles}


@router.get("/library", response_model=m.NotebookLibrary, operation_id="notebookLibrary")
def library(conn=Depends(_ready), token=Read):
    return api_notebook.library(conn)


@router.get("/sources/{uid}/citation", response_model=m.CitationForms, operation_id="notebookSourceCitation")
def source_citation(uid: str, conn=Depends(_ready), token=Read):
    return _run(api_media.citation, conn, uid)


@router.put("/notes/{uid}", response_model=m.NotebookSaved, operation_id="notebookSaveNote")
def save_note(uid: str, body: takes(sent.NoteBody), conn=Depends(_ready), token=Write):
    """Not logged: the app saves as the user types."""
    return _run(api_notebook.save_note, conn, uid, body, token_uid=token["uid"])


@router.put("/notes/{uid}/sources", response_model=m.NotebookSources, operation_id="notebookSources")
def sources(request: Request, uid: str, body: takes(sent.NoteSourcesBody), conn=Depends(_ready), token=Write):
    result = _run(api_notebook.set_sources, conn, uid, body.get("sources"))
    _log(conn, token, request)
    return result


@router.put("/sources/{uid}", response_model=m.NotebookSourceSaved, operation_id="notebookSaveSource")
def save_source(request: Request, uid: str, body: takes(sent.SourceBody), conn=Depends(_ready), token=Library):
    """Body: {"fields": {...}, "allow_duplicate": false}. 409 names the uid of the source it looks like."""
    result = _run(api_notebook.save_source, conn, uid, body)
    _log(conn, token, request)
    return result


@router.put("/entries/{uid}", response_model=Uid, operation_id="notebookSaveEntry")
def save_entry(request: Request, uid: str, body: takes(sent.EntryBody), conn=Depends(_ready), token=Write):
    result = _run(api_notebook.save_entry, conn, uid, body, token_uid=token["uid"])
    _log(conn, token, request)
    return result


@router.post("/images", status_code=201, response_model=m.NotebookImage, operation_id="notebookUploadImage", **api_contract.takes_bytes())
async def upload_image(request: Request, conn=Depends(_ready), token=Write):
    """A figure's picture as the raw request body; the answer's url is what the note refers to it by."""
    data = await request.body()
    kind = image_sniff.sniff_image_type(data[:32]) if data else None
    if kind is None:
        raise HTTPException(422, detail={"error": "invalid", "message": "Only JPEG, PNG, GIF and WebP images can be added"})
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, detail={"error": "invalid", "message": "That image is too large"})
    image_id = db.store_notebook_image(conn, data, f"image/{kind}")
    conn.commit()
    return {"id": image_id, "url": db.IMAGE_URL_PREFIX + image_id}


@router.get("/images/{image_id}", operation_id="notebookImage", **api_contract.binary("image/jpeg"))
def image(image_id: str, conn=Depends(_ready), token=Read):
    found = db.get_notebook_image(conn, image_id)
    if found is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such image."})
    return Response(found["data"], media_type=found["mime"], headers={"Cache-Control": "private, max-age=31536000, immutable"})
