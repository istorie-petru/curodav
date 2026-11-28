"""Exporting notes and printing them: the export window, the Texign, LaTeX and Markdown downloads, and the print views behind the
simple PDF (features/notebook-export.md). Mounted before the notebook router, whose /{uid} would catch these addresses."""

from __future__ import annotations

import json
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from markupsafe import Markup

from .. import db
from .. import tags as tag_store
from ..deps import get_db, templates

router = APIRouter(prefix="/notebook", tags=["notebook-export"])


_EXPORT_DEFAULTS = "notebook_export_defaults"


def _export_choices(conn) -> dict:
    stored = {}
    try:
        stored = json.loads(db.get_app_meta(conn, _EXPORT_DEFAULTS) or "{}")
    except ValueError:
        pass
    return {"format": "texign", "together": "1", "doc_class": "article", "lang": "ro", "notes": "foot", "citations": "academia", "sides": "two", "title": "", **stored}


@router.get("/export")
def export_modal(request: Request, uids: str = "", all: int = 0, conn=Depends(get_db)):
    """The export window for one note or many: format, one document or one file each, and the Texign document options."""
    from .. import notebook_export, notebook_latex

    picked = [u for u in uids.split(",") if u][:500]
    if all and not picked:
        from ..db import notebook as db_notebook

        picked = [r["uid"] for r in db_notebook.notebook_rows(conn)][:500]
    ready = notebook_export.texign_root(conn) is not None
    formats = [(k, v) for k, v in notebook_export.FORMATS.items() if (k != "texign" or ready) and (k != "print" or len(picked) <= 50)]
    chosen = _export_choices(conn)
    if chosen["format"] not in dict(formats):
        chosen["format"] = formats[0][0]
    return templates.TemplateResponse("notebook_export_modal.html", {
        "request": request, "uids": picked, "formats": formats, "classes": list(notebook_latex.CLASSES.items()), "langs": list(notebook_latex.LANGS.items()),
        "notes_modes": list(notebook_latex.NOTES.items()), "citations": list(notebook_latex.CITATIONS.items()), "chosen": chosen, "texign_ready": ready})


@router.post("/export")
async def export_notes(request: Request, conn=Depends(get_db)):
    """Builds the export and sends the file; the simple PDF answers with the print view's address instead."""
    from .. import notebook_export, notebook_latex

    form = await request.form()
    uids = [u for u in form.getlist("uids") if isinstance(u, str) and u][:500]
    values = {k: (form.get(k) or "") for k in ("format", "together", "doc_class", "lang", "notes", "citations", "sides", "title")}
    fmt = values["format"]
    together = values["together"] != "0"
    db.set_app_meta(conn, _EXPORT_DEFAULTS, json.dumps({k: v for k, v in values.items() if k != "title"}))
    if fmt == "print":
        return JSONResponse({"print_url": "/notebook/print-many?" + urlencode([("uids", ",".join(uids))])})
    try:
        data, name, mime = notebook_export.export(conn, uids, fmt, together, notebook_latex.Options.from_form(values), values["title"].strip())
    except notebook_export.ExportError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/print-many")
def print_many(request: Request, uids: str = "", conn=Depends(get_db)):
    """Several notes as one printable page, each starting on a new page."""
    from .. import notebook_html

    parts = []
    for uid in [u for u in uids.split(",") if u][:50]:
        doc = db.get_notebook_document(conn, uid)
        if doc is None:
            continue
        blocks = (db.get_notebook_document_content(conn, uid) or {}).get("blocks", [])
        parts.append({"doc": doc, "body": Markup(notebook_html.blocks_to_html(blocks)), "space": tag_store.item_space(conn, "notebook", uid) or ""})
    if not parts:
        raise HTTPException(404, "Not found")
    return templates.TemplateResponse("notebook_print.html", {"request": request, "notes": parts, "auto_print": request.query_params.get("print") != "0"})


@router.get("/{uid}/print")
def print_document(uid: str, request: Request, conn=Depends(get_db)):
    """The note as a clean page to print or save as PDF; it opens the print dialog by itself."""
    from .. import notebook_html

    doc = db.get_notebook_document(conn, uid)
    if doc is None:
        raise HTTPException(404, "Not found")
    blocks = (db.get_notebook_document_content(conn, uid) or {}).get("blocks", [])
    return templates.TemplateResponse("notebook_print.html", {
        "request": request, "notes": [{"doc": doc, "body": Markup(notebook_html.blocks_to_html(blocks)), "space": tag_store.item_space(conn, "notebook", uid) or ""}],
        "auto_print": request.query_params.get("print") != "0"})


