"""Documents, Texign as an app (features/texign.md). /documents lists the documents made in the designer (designer.py) and opens one in
it; the builds with what their checks found, the saved recipes, the document themes and the cover details live in Settings > Documents
(Settings > PDF engine, /settings/pdf-engine/<view>, István 2026-12-12). The Export window stays the way to start a build from notes."""

from __future__ import annotations

import contextlib
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .. import i18n, notebook_export, notebook_page, teaching_docs
from ..deps import get_db, respond, templates
from . import cover_rules, designer, jobs, library, settings, spec as specs, themes

router = APIRouter(prefix="/documents", tags=["texign"])
settings_router = APIRouter(prefix="/settings/pdf-engine", tags=["texign"])
SETTINGS = "/settings/pdf-engine"

VIEWS = {"recipes": (i18n.N_("Recipes"), "file-json"), "themes": (i18n.N_("Themes"), "palette"), "cover": (i18n.N_("Cover details"), "book-image")}
FRONT_LABELS = {"author": i18n.N_("Author"), "organization": i18n.N_("Organization"), "department": i18n.N_("Department"), "role": i18n.N_("Role"), "contact": i18n.N_("Contact"),
                "version": i18n.N_("Version"), "status": i18n.N_("Status"), "location": i18n.N_("Place"), "copyright": i18n.N_("Copyright year"), "docid": i18n.N_("Document ID")}
COLOUR_LABELS = {"ink": "Text", "muted": "Labels and secondary text", "rule": "Lines", "accent": "Accent", "example": "Examples",
                 "remark": "Notes", "warning": "Warnings", "source": "Primary sources"}
STATES = {"queued": ("Waiting", "gray"), "running": ("Building", "blue"), "done": ("Done", "green"), "failed": ("Failed", "red")}


def _sources(spec: dict) -> str:
    names = [s.partition(":")[2] or s for s in spec.get("sources") or []]
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _build_row(job: dict) -> dict:
    spec = job["spec"]
    found = (job.get("checks") or {}).get("problems") or []
    label, colour = STATES.get(job["state"], (job["state"], "gray"))
    length = job.get("checks") or {}
    return {"id": job["id"], "title": spec.get("title") or (job["file"].rsplit("/", 1)[-1] if job["file"] else _sources(spec)),
            "sub": " · ".join(p for p in (spec.get("doc_class", "").capitalize(), _sources(spec),
                                          f"{length['words']} words" if length.get("words") else "") if p),
            "state": label, "colour": colour, "problems": found, "error": job["error"], "file": job["file"], "when": job["finished_at"] or job["created_at"]}


def _has(q: str, *texts: str) -> bool:
    """Every word of the header's search in the texts (case and marks ignored)."""
    import unicodedata

    fold = lambda t: "".join(c for c in unicodedata.normalize("NFKD", str(t or "")) if not unicodedata.combining(c)).casefold()
    hay = " ".join(fold(t) for t in texts)
    return all(w in hay for w in fold(q).split())


def build_rows(conn) -> list[dict]:
    """Settings > PDF engine > Builds, its documents half."""
    return [_build_row(j) for j in jobs.recent(conn, 50)]


def _context(conn, view: str, theme: str, q: str = "") -> dict:
    q = (q or "").strip()
    out = {"q": q, "view": view, "title": VIEWS[view][0], "view_icon": VIEWS[view][1], "ready": notebook_export.texign_ready(conn)}
    if view == "recipes":
        out["rows"] = [{"name": r["name"], "path": r["path"], "sub": " · ".join(p for p in (r["spec"].get("doc_class", "").capitalize(), _sources(r["spec"])) if p)}
                       for r in library.recipes(conn) if _has(q, r["name"], _sources(r["spec"]))]
    elif view == "themes":
        listing = themes.listing(conn)
        chosen = next((t for t in listing if t["key"] == theme), listing[0])
        out["themes"] = [{**t, "on": t["key"] == chosen["key"], "href": f"{SETTINGS}/themes?theme={t['key']}",
                          "swatches": [t["colors"][k] for k in ("accent", "ink", "rule", "example")]} for t in listing]
        out["theme"] = {**chosen, "rows": [{"key": k, "label": COLOUR_LABELS[k], "value": chosen["colors"][k]} for k in themes.TOKENS]}
        out["default_theme"] = settings.get(conn)["theme"]
    else:
        stored = settings.front(conn)
        out["front"] = [{"key": k, "label": FRONT_LABELS[k], "value": stored[k]} for k in settings.FRONT]
        out["cover_options"] = cover_rules.options(conn)
    return out


def _templates() -> list[dict]:
    """The starts of the Open a document window; an exam from the bank only while the Teaching module is on."""
    return [{"key": k, "name": v[0], "kinds": [designer.MODULES[x] for x in dict.fromkeys(v[1])]} for k, v in designer.TEMPLATES.items()
            if k != "exam" or teaching_docs.on()]


@router.get("")
def workshop(request: Request, conn=Depends(get_db)):
    """The Documents tab is a workshop (István 2026-12-12): it opens the document changed last; with none yet, the list's empty page."""
    teaching_docs.migrate(conn)
    docs = designer.listing(conn)
    if docs:
        return RedirectResponse("/documents/edit?path=" + quote(docs[0]["path"]), status_code=303)
    return documents_list(request, "", conn)


@router.get("/open")
def open_window(request: Request, current: str = "", conn=Depends(get_db)):
    """The Open a document window: a new one from a template, or one of yours."""
    teaching_docs.migrate(conn)
    return templates.TemplateResponse("documents_open_modal.html", {"request": request, "active_tab": "documents", "rows": designer.listing(conn), "current": current,
                                                                    "templates": _templates()})


@router.get("/all")
def documents_list(request: Request, q: str = "", conn=Depends(get_db)):
    q = (q or "").strip()
    teaching_docs.migrate(conn)
    rows = [{**d, "kinds_text": ", ".join(str(i18n.gettext(designer.MODULES[k][0])) for k in dict.fromkeys(d["kinds"]) if k in designer.MODULES)}
            for d in designer.listing(conn) if _has(q, d["title"], d["subtitle"])]
    return templates.TemplateResponse("documents_list.html", {"request": request, "active_tab": "documents", "rows": rows, "q": q, "nb_tabs": notebook_page.app_tabs(conn, "documents"),
                                                              "templates": _templates(),
                                                              "ready": notebook_export.texign_ready(conn)})


@router.get("/new")
def new_document_window(request: Request):
    return templates.TemplateResponse("documents_new_modal.html", {"request": request, "active_tab": "documents",
                                                                   "templates": [{"uid": t["key"], "name": t["name"]} for t in _templates()]})


@router.post("/new")
def new_document(title: str = Form(""), template: str = Form("blank"), kind: str = Form(""), open_it: str = Form("", alias="open"),
                 x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    """New is always a blank document (István 2026-12-12): a worksheet titled Untitled with a Title part, opened at once; its kind,
    style and theme are picked in the Document panel."""
    try:
        path = designer.create(conn, title or i18n.gettext("Untitled"), template, kind or ("worksheet" if template == "blank" else ""))
    except (designer.DocumentError, PermissionError) as exc:
        return _fail(x_requested_with, "/documents", str(exc))
    href = "/documents/edit?path=" + quote(path)
    if open_it:  # the New document window follows the redirect into the designer
        return RedirectResponse(href, status_code=303)
    return respond(x_requested_with, href, path=path)


@router.get("/edit")
def edit_document(request: Request, path: str = "", question: str = "", conn=Depends(get_db)):
    try:
        doc = designer.load(conn, path)
    except designer.DocumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    return templates.TemplateResponse("documents_designer.html", {"request": request, "active_tab": "documents", "path": path, "doc": doc,
                                                                  "nb_tabs": notebook_page.app_tabs(conn, "documents"),
                                                                  "ready": notebook_export.texign_ready(conn), "options": settings.allowed(conn),
                                                                  "labels": {"doc_class": notebook_latex_labels()["doc_class"]}, "question": question,
                                                                  "teaching": teaching_docs.on()})


def notebook_latex_labels() -> dict:
    from .. import notebook_latex

    return {"doc_class": notebook_latex.CLASSES, "lang": notebook_latex.LANGS, "notes": notebook_latex.NOTES, "citations": notebook_latex.CITATIONS,
            "cover": settings.COVERS, "sides": {"two": "Two-sided", "one": "One-sided"}}


def _doc_error(exc: Exception) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=422)


@router.get("/doc")
def document_json(path: str, conn=Depends(get_db)):
    try:
        return {"doc": designer.load(conn, path), "path": path}
    except designer.DocumentError as exc:
        return _doc_error(exc)


@router.post("/doc")
def document_save(data: dict = Body(...), conn=Depends(get_db)):
    try:
        mine = {k: v for k, v in (data.get("doc") or {}).items() if k != "ai"}  # saved in the editor: István's own now
        return {"doc": designer.save(conn, str(data.get("path") or ""), mine)}
    except (designer.DocumentError, PermissionError, ValueError) as exc:
        return _doc_error(exc)


@router.get("/doc/choices")
def document_choices(conn=Depends(get_db)):
    out = designer.choices(conn)
    labels = notebook_latex_labels()
    out["design"] = {k: [{"uid": v, "name": i18n.gettext(labels[k].get(v, v)) if k in labels else v} for v in values]
                     for k, values in settings.allowed(conn).items() if k in designer.DESIGN}
    out["details"] = [{"key": k, "label": FRONT_LABELS[k]} for k in settings.FRONT]
    out["front"] = settings.front(conn)
    out["look"] = {k: [{"uid": v, "name": i18n.gettext(n)} for v, n in values.items()] for k, values in designer.LOOK_CHOICES.items()}
    out["modules"] = [{**m, "label": i18n.gettext(m["label"]), "about": i18n.gettext(m["about"])} for m in out["modules"]]
    out.update(cover_rules.options(conn))
    return out


@router.post("/doc/look-default")
def document_look_default(data: dict = Body(...), conn=Depends(get_db)):
    """Use this look for new documents of its kind (the Document panel's ⋯ menu), or go back to Texign's own for a kind."""
    kind = str(data.get("kind") or "")
    if data.get("reset") and kind in designer.KINDS:
        designer.reset_default_look(conn, kind)
    else:
        designer.save_default_look(conn, data.get("look") or {}, kind)
    starts = {k: {"style": v["style"], "density": v["density"]} for k, v in ((k, designer.default_look(conn, k)) for k in designer.KINDS)}
    return {"ok": True, "defaults": designer.defaults_table(conn), "starts": starts}


@router.post("/doc/preview")
def document_preview(request: Request, data: dict = Body(...), conn=Depends(get_db)):
    try:
        doc = designer.normalize(conn, data.get("doc") or {})
        view = designer.preview(conn, doc, bool(data.get("answers")), int(data.get("variant") or 0))
    except designer.DocumentError as exc:
        return _doc_error(exc)
    # the paper speaks the document's language (Nume, Clasă, Adevărat...), as the print does, whatever the interface's
    lang = doc["design"].get("lang")
    with i18n.using(lang) if lang in i18n.LANGS else contextlib.nullcontext():
        return templates.TemplateResponse("_document_preview.html", {"request": request, **view})


@router.post("/doc/build")
def document_build(data: dict = Body(...), conn=Depends(get_db)):
    try:
        mine = {k: v for k, v in data["doc"].items() if k != "ai"} if isinstance(data.get("doc"), dict) and data["doc"] else None
        doc = designer.mark_printed(conn, str(data.get("path") or ""), mine)
        spec = {"document": str(data.get("path")), "title": doc["title"], "doc_class": doc["design"]["doc_class"]}
        if data.get("what") == "answers":
            spec["variant"] = "answers"
        elif data.get("what") == "exam":
            spec["exam"] = "1"
        job = jobs.add(conn, spec)
    except (designer.DocumentError, PermissionError, ValueError) as exc:
        return _doc_error(exc)
    return {"job": job["id"], "printed": doc["printed"]}


@router.get("/doc/bank")
def document_bank(q: str = "", qtype: str = "", conn=Depends(get_db)):
    """The question bank for the designer's "From the question bank" list (Teaching module)."""
    if not teaching_docs.on():
        return {"rows": []}
    return {"rows": [{**r, "type_name": i18n.gettext(r["type_name"])} for r in teaching_docs.bank_rows(conn, q, qtype)]}


@router.post("/doc/bank/summary")
def document_bank_summary(data: dict = Body(...), conn=Depends(get_db)):
    """How many questions of the bank fit each bank part, and where the exam's variants run short."""
    if not teaching_docs.on():
        return {"parts": {}, "shortages": []}
    try:
        return teaching_docs.summaries(conn, designer.normalize(conn, data.get("doc") or {}))
    except designer.DocumentError as exc:
        return _doc_error(exc)


@router.get("/doc/export")
def document_export(path: str, format: str = "tex", conn=Depends(get_db)):
    try:
        doc = designer.load(conn, path)
        if format == "md":
            body, ext, media = designer.markdown(conn, doc).encode(), "md", "text/markdown; charset=utf-8"
        else:
            body, ext, media = designer.tex_zip(conn, doc), "zip", "application/zip"
    except designer.DocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    name = quote(f"{designer.file_name(doc)}.{ext}")
    return Response(body, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


@router.post("/doc/duplicate")
def document_duplicate(path: str = Form(...), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        new = designer.duplicate(conn, path)
    except (designer.DocumentError, PermissionError) as exc:
        return _fail(x_requested_with, "/documents", str(exc))
    return respond(x_requested_with, "/documents/edit?path=" + quote(new), path=new)


@router.post("/doc/delete")
def document_delete(path: str = Form(...), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        designer.remove(conn, path)
    except designer.DocumentError as exc:
        return _fail(x_requested_with, "/documents", str(exc))
    return respond(x_requested_with, "/documents")


@router.get("/{view}")
def old_view(view: str):
    """Builds, recipes, themes and cover details moved to Settings > PDF engine."""
    if view not in VIEWS and view != "builds":
        raise HTTPException(404, "Not found")
    return RedirectResponse(view_url(view), status_code=303)


def view_url(view: str) -> str:
    """Themes is a view of Settings > PDF engine; recipes and cover details live under its Documents view."""
    return f"{SETTINGS}/themes" if view == "themes" else f"{SETTINGS}/builds" if view == "builds" else f"{SETTINGS}/documents/{view}"


@settings_router.get("/themes")
def themes_page(request: Request, theme: str = "", conn=Depends(get_db)):
    return _settings_page("themes", request, theme, "", conn)


@settings_router.get("/documents/{view}")
def page(view: str, request: Request, theme: str = "", q: str = "", conn=Depends(get_db)):
    if view not in VIEWS or view == "themes":
        raise HTTPException(404, "Not found")
    return _settings_page(view, request, theme, q, conn)


def _settings_page(view: str, request: Request, theme: str, q: str, conn):
    return templates.TemplateResponse("settings_pdf_engine_view.html", {"request": request, "active_tab": "settings_pdf_engine",
                                                                        "crumbs": [{"url": "/settings", "name": "Settings"}],
                                                                        **_context(conn, view, theme, q)})


def _fail(x_requested_with, back: str, message: str):
    if x_requested_with:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": message}, status_code=422)
    raise HTTPException(422, message)


@router.post("/jobs/{job_id}/again")
def build_again(job_id: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    job = jobs.get(conn, job_id)
    if job is None:
        raise HTTPException(404, "No such build")
    try:
        queued = jobs.add(conn, job["spec"] if job["spec"].get("document") else specs.normalize(conn, job["spec"]))
    except specs.SpecError as exc:
        return _fail(x_requested_with, view_url("builds"), str(exc))
    return respond(x_requested_with, view_url("builds"), job=queued["id"])


@router.post("/recipes/{name}/build")
def build_recipe(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        queued = jobs.add(conn, specs.normalize(conn, library.recipe(conn, name)["spec"]))
    except specs.SpecError as exc:
        return _fail(x_requested_with, view_url("recipes"), str(exc))
    return respond(x_requested_with, view_url("builds"), job=queued["id"])


@router.post("/recipes/{name}/delete")
def delete_recipe(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        library.delete_recipe(conn, name)
    except specs.SpecError as exc:
        return _fail(x_requested_with, view_url("recipes"), str(exc))
    return respond(x_requested_with, view_url("recipes"))


@router.post("/themes/new")
def new_theme(name: str = Form(...), base: str = Form(themes.PLAIN), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    name = name.strip().lower().replace(" ", "-")
    if name in themes.custom(conn) or name == themes.PLAIN:
        return _fail(x_requested_with, f"{SETTINGS}/themes", f"There is already a theme called {name}")
    try:
        themes.save(conn, name, {}, base)
    except themes.ThemeError as exc:
        return _fail(x_requested_with, f"{SETTINGS}/themes", str(exc))
    return respond(x_requested_with, f"{SETTINGS}/themes?theme={name}")


@router.post("/themes/{name}")
async def save_theme(name: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    colours = {k: str(form.get(k)) for k in themes.TOKENS if form.get(k)}
    try:
        themes.save(conn, name, colours)
    except themes.ThemeError as exc:
        return _fail(x_requested_with, f"{SETTINGS}/themes?theme={name}", str(exc))
    return respond(x_requested_with, f"{SETTINGS}/themes?theme={name}")


@router.post("/themes/{name}/default")
def default_theme(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        settings.update(conn, {"theme": name})
    except ValueError as exc:
        return _fail(x_requested_with, f"{SETTINGS}/themes", str(exc))
    return respond(x_requested_with, f"{SETTINGS}/themes?theme={name}")


@router.post("/themes/{name}/delete")
def delete_theme(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        themes.delete(conn, name)
        if settings.get(conn)["theme"] == name:
            settings.update(conn, {"theme": themes.PLAIN})
    except themes.ThemeError as exc:
        return _fail(x_requested_with, f"{SETTINGS}/themes", str(exc))
    return respond(x_requested_with, f"{SETTINGS}/themes")


@router.post("/cover")
async def save_cover(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    try:
        settings.update_front(conn, {k: str(form.get(k) or "") for k in settings.FRONT if k in form})
    except ValueError as exc:
        return _fail(x_requested_with, view_url("cover"), str(exc))
    return respond(x_requested_with, view_url("cover"))
