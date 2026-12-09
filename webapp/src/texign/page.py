"""The Documents page, Texign as an app (features/texign.md): the builds with what their checks found, the saved recipes, the document themes
with their colours, and the details a cover and a colophon print. The Export window stays the way to start a build from notes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request

from .. import i18n, notebook_export
from ..deps import get_db, respond, templates
from . import jobs, library, settings, spec as specs, themes

router = APIRouter(prefix="/documents", tags=["texign"])

VIEWS = {"builds": (i18n.N_("Builds"), "file-down"), "recipes": (i18n.N_("Recipes"), "file-json"), "themes": (i18n.N_("Themes"), "palette"), "cover": (i18n.N_("Cover details"), "book-image")}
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


def _context(conn, view: str, theme: str, q: str = "") -> dict:
    q = (q or "").strip()
    out = {"q": q, "search_in": view if view in ("builds", "recipes") else "builds", "view": view, "views": [{"key": k, "name": n, "icon": i, "href": f"/documents/{k}", "on": k == view} for k, (n, i) in VIEWS.items()],
           "title": VIEWS[view][0], "ready": notebook_export.texign_ready(conn)}
    if view == "builds":
        out["rows"] = [r for r in (_build_row(j) for j in jobs.recent(conn, 50)) if _has(q, r["title"], r["sub"])]
    elif view == "recipes":
        out["rows"] = [{"name": r["name"], "path": r["path"], "sub": " · ".join(p for p in (r["spec"].get("doc_class", "").capitalize(), _sources(r["spec"])) if p)}
                       for r in library.recipes(conn) if _has(q, r["name"], _sources(r["spec"]))]
    elif view == "themes":
        listing = themes.listing(conn)
        chosen = next((t for t in listing if t["key"] == theme), listing[0])
        out["themes"] = [{**t, "on": t["key"] == chosen["key"], "href": f"/documents/themes?theme={t['key']}",
                          "swatches": [t["colors"][k] for k in ("accent", "ink", "rule", "example")]} for t in listing]
        out["theme"] = {**chosen, "rows": [{"key": k, "label": COLOUR_LABELS[k], "value": chosen["colors"][k]} for k in themes.TOKENS]}
        out["default_theme"] = settings.get(conn)["theme"]
    else:
        stored = settings.front(conn)
        out["front"] = [{"key": k, "label": FRONT_LABELS[k], "value": stored[k]} for k in settings.FRONT]
    return out


@router.get("")
def home():
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/documents/builds", status_code=303)


@router.get("/{view}")
def page(view: str, request: Request, theme: str = "", q: str = "", conn=Depends(get_db)):
    if view not in VIEWS:
        raise HTTPException(404, "Not found")
    return templates.TemplateResponse("documents_page.html", {"request": request, "active_tab": "documents", **_context(conn, view, theme, q)})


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
        queued = jobs.add(conn, specs.normalize(conn, job["spec"]))
    except specs.SpecError as exc:
        return _fail(x_requested_with, "/documents/builds", str(exc))
    return respond(x_requested_with, "/documents/builds", job=queued["id"])


@router.post("/recipes/{name}/build")
def build_recipe(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        queued = jobs.add(conn, specs.normalize(conn, library.recipe(conn, name)["spec"]))
    except specs.SpecError as exc:
        return _fail(x_requested_with, "/documents/recipes", str(exc))
    return respond(x_requested_with, "/documents/builds", job=queued["id"])


@router.post("/recipes/{name}/delete")
def delete_recipe(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        library.delete_recipe(conn, name)
    except specs.SpecError as exc:
        return _fail(x_requested_with, "/documents/recipes", str(exc))
    return respond(x_requested_with, "/documents/recipes")


@router.post("/themes/new")
def new_theme(name: str = Form(...), base: str = Form(themes.PLAIN), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    name = name.strip().lower().replace(" ", "-")
    if name in themes.custom(conn) or name == themes.PLAIN:
        return _fail(x_requested_with, "/documents/themes", f"There is already a theme called {name}")
    try:
        themes.save(conn, name, {}, base)
    except themes.ThemeError as exc:
        return _fail(x_requested_with, "/documents/themes", str(exc))
    return respond(x_requested_with, f"/documents/themes?theme={name}")


@router.post("/themes/{name}")
async def save_theme(name: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    colours = {k: str(form.get(k)) for k in themes.TOKENS if form.get(k)}
    try:
        themes.save(conn, name, colours)
    except themes.ThemeError as exc:
        return _fail(x_requested_with, f"/documents/themes?theme={name}", str(exc))
    return respond(x_requested_with, f"/documents/themes?theme={name}")


@router.post("/themes/{name}/default")
def default_theme(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        settings.update(conn, {"theme": name})
    except ValueError as exc:
        return _fail(x_requested_with, "/documents/themes", str(exc))
    return respond(x_requested_with, f"/documents/themes?theme={name}")


@router.post("/themes/{name}/delete")
def delete_theme(name: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        themes.delete(conn, name)
        if settings.get(conn)["theme"] == name:
            settings.update(conn, {"theme": themes.PLAIN})
    except themes.ThemeError as exc:
        return _fail(x_requested_with, "/documents/themes", str(exc))
    return respond(x_requested_with, "/documents/themes")


@router.post("/cover")
async def save_cover(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    try:
        settings.update_front(conn, {k: str(form.get(k) or "") for k in settings.FRONT if k in form})
    except ValueError as exc:
        return _fail(x_requested_with, "/documents/cover", str(exc))
    return respond(x_requested_with, "/documents/cover")
