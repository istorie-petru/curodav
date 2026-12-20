"""Exporting notes and printing them: the export choices of Settings > Notebook, the Texign, LaTeX and Markdown downloads, and the print views behind the
simple PDF (features/notebook-export.md). Mounted before the notebook router, whose /{uid} would catch these addresses."""

from __future__ import annotations
from .. import i18n

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from markupsafe import Markup

from .. import db
from .. import modules
from .. import tags as tag_store
from ..deps import get_db, templates
from ..texign import jobs as texign_jobs
from ..texign import settings as texign_settings
from ..texign import spec as texign_spec
from ..texign import themes

router = APIRouter(prefix="/notebook", tags=["notebook-export"])


def export_options(conn) -> dict:
    """The export settings shown in Settings > Notebook: each choice with its options and the stored value."""
    from .. import notebook_export, notebook_latex

    ready = notebook_export.texign_ready(conn)
    chosen = texign_settings.get(conn)
    formats = [(k, v) for k, v in notebook_export.FORMATS.items() if k != "texign" or ready]
    if chosen["format"] not in dict(formats):
        chosen["format"] = formats[0][0]
    rows = [("format", "Format", formats, "file-down", ""), ("together", i18n.N_("Several notes"), [("1", "One document"), ("0", "One file per note")], "files", ""),
            ("doc_class", "Document", list(notebook_latex.CLASSES.items()), "file-text", "texign"), ("lang", i18n.N_("Language"), list(notebook_latex.LANGS.items()), "languages", "texign"),
            ("notes", i18n.N_("Notes placed as"), list(notebook_latex.NOTES.items()), "list", "texign"), ("citations", i18n.N_("Citations"), list(notebook_latex.CITATIONS.items()), "quote", "texign"),
            ("sides", i18n.N_("Pages"), [("two", "Two-sided"), ("one", "One-sided")], "book-open", "book"),
            ("notenumbers", i18n.N_("Note numbers"), list(notebook_latex.NOTENUMBERS.items()), "list-ordered", "book"),
            ("endnotes", i18n.N_("Endnotes at"), list(notebook_latex.ENDNOTES.items()), "list-end", "book"),
            ("theme", "Theme", list(themes.names(conn).items()), "palette", "texign"),
            ("cover", i18n.N_("Cover"), list(texign_settings.COVERS.items()), "book-image", "texign")]
    from .. import modules

    return {"texign_ready": ready, "documents_on": modules.is_enabled("texign"), "format": chosen["format"], "doc_class": chosen["doc_class"],
            "rows": [{"key": k, "label": label, "items": [{"uid": v, "name": n} for v, n in items], "value": chosen.get(k, ""), "icon": icon, "only": only}
                     for k, label, items, icon, only in rows if k != "theme" or len(items) > 1]}


@router.get("/export")
def export_modal(request: Request, uids: str = "", back: str = "", conn=Depends(get_db)):
    """The Export window for a selection: its sources and this export's choices, starting from the ones last used."""
    from ..texign import sources

    selected = [u if ":" in u else f"note:{u}" for u in uids.split(",") if u]
    settings = export_options(conn)
    return templates.TemplateResponse("notebook_export_modal.html", {
        "request": request, "export": settings, "chosen": texign_settings.get(conn), "selected": selected,
        "source_items": [{"uid": c["uid"], "name": c["name"]} for c in sources.choices(conn, selected)],
        "back": back if back.startswith("/notebook/") else ""})


@router.post("/export-defaults")
async def save_export_defaults(request: Request, conn=Depends(get_db)):
    from fastapi.responses import RedirectResponse

    form = await request.form()
    try:
        texign_settings.update(conn, {k: str(form.get(k)) for k in texign_settings.DEFAULTS if form.get(k)})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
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
    stored = {**texign_settings.get(conn), "title": ""}  # a choice the request leaves out is the one kept in Settings > Notebook
    values = {k: str(form.get(k) or stored.get(k, "")) for k in (*texign_settings.DEFAULTS, "title")}
    if values["format"] == "print" and len(uids) > 50:
        return JSONResponse({"error": "The simple PDF prints at most 50 notes at a time"}, status_code=422)
    fmt = values["format"]
    together = values["together"] != "0"
    allowed = texign_settings.allowed(conn)
    texign_settings.update(conn, {k: v for k, v in values.items() if k in allowed and v in allowed[k]})
    if fmt == "print":
        return JSONResponse({"print_url": "/notebook/print-many?" + urlencode([("uids", ",".join(uids))])})
    if fmt == "texign" and modules.is_enabled(texign_jobs.MODULE):
        try:
            job = texign_jobs.add(conn, texign_spec.normalize(conn, {"sources": uids, "title": values["title"].strip(), **{k: values[k] for k in texign_spec.OPTIONS}}))
        except texign_spec.SpecError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse({"job": job["id"]}, status_code=202)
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

    from ..texign import sources

    try:
        notes = sources.resolve(conn, [u for u in uids.split(",") if u])[:50]
    except sources.SourceError as exc:
        raise HTTPException(404, str(exc)) from exc
    parts = [{"doc": n["doc"], "body": Markup(notebook_html.blocks_to_html(n["blocks"])),
              "space": (tag_store.item_space(conn, "notebook", n["uid"]) or "") if n["uid"] else ""} for n in notes]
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


