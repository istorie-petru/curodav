"""Every file opens inside the explorer's frame, at /explorer/open/<its real path>: a note in the editor, a book, comic or
PDF in the reader, and pictures, video and text in their viewer over the file's folder.

Feature document: curodav-notes/documentation/features/explorer-hand-off.md
"""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import explorer_frame
from ..deps import get_db

router = APIRouter(prefix="/explorer", tags=["explorer"])


@router.get("/open/{path:path}")
def open_file(path: str, request: Request, conn=Depends(get_db)):
    found = explorer_frame.item(conn, path)
    if found is None:
        raise HTTPException(404, "Not found")
    frame = explorer_frame.context(conn, path)
    source, uid = found.get("source") or "", (found.get("open_url") or "").split("/")
    if source == "note":
        from . import notebook

        return notebook.document_response(request, conn, uid[2], frame=frame)
    if source in ("book-file", "entry-file"):
        from . import media

        if media.paged_source(conn, uid[2], "") is None:
            return RedirectResponse(f"/library/{uid[2]}", status_code=303)  # nothing to read: the entry's own page
        return media.reader_response(request, conn, uid[2], frame=frame)
    if found.get("viewer") == "book":
        from . import media

        return media.file_reader_response(request, conn, path, found["title"], frame=frame)
    if found.get("viewer") in ("text", "image", "video", "audio"):
        from . import explorer

        return explorer.explorer_page(request, folder=frame["folder"], opened=path, type=[], status=[], author=[], source=[], ctag=[], missing=[], conn=conn)
    return RedirectResponse("/explorer/files/open?" + urlencode({"path": path, "download": 1}), status_code=303)


@router.get("/old-map")
def old_map(src: str = "", conn=Depends(get_db)):
    """Where a note's figure of an Atlas map links since Atlas moved to Cphy (AT-22): {"href": its built file in C: > Maps, or ""}."""
    from .. import map_figures

    return {"href": map_figures.link(conn, src)}


@router.get("/note/{uid}")
def open_note(uid: str, conn=Depends(get_db)):
    """A note opened from a list that knows it by id (search, recent, pinned): its file in the frame, or its page."""
    path = explorer_frame.note_path(conn, uid)
    return RedirectResponse(explorer_frame.url(path) if path else f"/notebook/{uid}", status_code=303)


@router.get("/book/{uid}")
def open_book(uid: str, conn=Depends(get_db)):
    """A library entry's book: its file in the frame's reader, the Library reader for a file kept elsewhere, or the entry's
    own page when it has nothing the reader opens."""
    from . import media

    if media.paged_source(conn, uid, "") is None:
        return RedirectResponse(f"/library/{uid}", status_code=303)
    path = explorer_frame.book_path(conn, uid)
    return RedirectResponse(explorer_frame.url(path) if path else f"/library/{uid}/read", status_code=303)
