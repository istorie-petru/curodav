"""Exporting notes and printing them: the export choices of Settings > Notebook, the Texign, LaTeX and Markdown downloads, and the print views behind the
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


def export_options(conn) -> dict:
    """The export settings shown in Settings > Notebook: each choice with its options and the stored value."""
    from .. import notebook_export, notebook_latex

    ready = notebook_export.texign_root(conn) is not None
    chosen = _export_choices(conn)
    formats = [(k, v) for k, v in notebook_export.FORMATS.items() if k != "texign" or ready]
    if chosen["format"] not in dict(formats):
        chosen["format"] = formats[0][0]
    rows = [("format", "Format", formats, "file-down", ""), ("together", "Several notes", [("1", "One document"), ("0", "One file per note")], "files", ""),
            ("doc_class", "Document", list(notebook_latex.CLASSES.items()), "file-text", "texign"), ("lang", "Language", list(notebook_latex.LANGS.items()), "languages", "texign"),
            ("notes", "Notes placed as", list(notebook_latex.NOTES.items()), "list", "texign"), ("citations", "Citations", list(notebook_latex.CITATIONS.items()), "quote", "texign"),
            ("sides", "Pages", [("two", "Two-sided"), ("one", "One-sided")], "book-open", "book")]
    return {"texign_ready": ready, "format": chosen["format"], "doc_class": chosen["doc_class"],
            "rows": [{"key": k, "label": label, "items": [{"uid": v, "name": n} for v, n in items], "value": chosen.get(k, ""), "icon": icon, "only": only}
                     for k, label, items, icon, only in rows]}


@router.get("/export")
def export_window_gone():
    """The export window became the Export section of Settings > Notebook; exporting a selection uses those choices."""
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/settings/notebook#export", status_code=303)


@router.post("/export-defaults")
async def save_export_defaults(request: Request, conn=Depends(get_db)):
    from fastapi.responses import RedirectResponse

    form = await request.form()
    chosen = _export_choices(conn)
    chosen.update({k: str(form.get(k)) for k in ("format", "together", "doc_class", "lang", "notes", "citations", "sides") if form.get(k)})
    db.set_app_meta(conn, _EXPORT_DEFAULTS, json.dumps({k: v for k, v in chosen.items() if k != "title"}))
    return RedirectResponse("/settings/notebook#export", status_code=303)


@router.post("/export")
async def export_notes(request: Request, conn=Depends(get_db)):
    """Builds the export and sends the file; the simple PDF answers with the print view's address instead."""
    from .. import notebook_export, notebook_latex

    form = await request.form()
    uids = [u for u in form.getlist("uids") if isinstance(u, str) and u][:500]
    if form.get("all") and not uids:
        from ..db import notebook as db_notebook

        uids = [r["uid"] for r in db_notebook.notebook_rows(conn)][:500]
    stored = _export_choices(conn)  # a choice the request leaves out is the one kept in Settings > Notebook
    values = {k: str(form.get(k) or stored.get(k, "")) for k in ("format", "together", "doc_class", "lang", "notes", "citations", "sides", "title")}
    if values["format"] == "print" and len(uids) > 50:
        return JSONResponse({"error": "The simple PDF prints at most 50 notes at a time"}, status_code=422)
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


@router.get("/{uid}/sources.bib")
def note_sources_bib(uid: str, conn=Depends(get_db)):
    """The sources this note cites, as a BibLaTeX file keyed by their handles."""
    from .. import biblatex

    if db.get_notebook_document(conn, uid) is None:
        raise HTTPException(404)
    from .. import citation_handles

    return Response(biblatex.bib(conn, citation_handles.note_refs(conn, uid)), media_type="application/x-bibtex",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('sources.bib')}"})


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


