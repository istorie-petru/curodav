"""The Atlas page (features/atlas.md): the maps in C: > Maps with their pictures, the map maker (the engine's own, shown inside Curodav
through a proxy to 127.0.0.1), and the builds. Finished maps are uploaded here as they are. The map files themselves are served under
/atlas/maps/<name>, which is also what a note's figure points at."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response

from .. import i18n, notebook_page
from ..deps import get_db, respond, templates
from . import defaults, engine, jobs, maps

router = APIRouter(prefix="/atlas", tags=["atlas"])

VIEWS = {"maps": (i18n.N_("Maps"), "map"), "maker": (i18n.N_("Map maker"), "pencil-ruler")}
BUILDS = "/settings/pdf-engine/builds#maps"
STATES = {"queued": (i18n.N_("Waiting"), "gray"), "running": (i18n.N_("Building"), "blue"), "done": (i18n.N_("Done"), "green"), "failed": (i18n.N_("Failed"), "red")}
# Served SVGs come from uploads too: never let one run a script or load anything, even when opened on its own.
SVG_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; sandbox"


def _views(view: str) -> list[dict]:
    return [{"key": k, "name": n, "icon": i, "href": f"/atlas/{k}", "on": k == view} for k, (n, i) in VIEWS.items()]


def _map_row(m: dict, job: dict | None) -> dict:
    state = STATES.get(job["state"]) if job and job["state"] in ("queued", "running", "failed") else None
    when = " · ".join(p for p in (m["region"].replace("-", " "), m["year"]) if p)
    return {**m, "sub": " · ".join(p for p in (when, "made in the map maker" if m["made"] == "maker" else "uploaded",
                                               ", ".join(f.upper() for f in m["files"]) or "not built yet") if p),
            "state": state, "error": job["error"] if job and job["state"] == "failed" else ""}


def _has(q: str, *texts: str) -> bool:
    """Every word of the header's search in the texts (case and marks ignored)."""
    import unicodedata

    fold = lambda t: "".join(c for c in unicodedata.normalize("NFKD", str(t or "")) if not unicodedata.combining(c)).casefold()
    hay = " ".join(fold(t) for t in texts)
    return all(w in hay for w in fold(q).split())


def _context(conn, view: str, q: str = "") -> dict:
    q = (q or "").strip()
    out = {"view": view, "views": _views(view), "nb_tabs": notebook_page.app_tabs(conn, "atlas"), "title": VIEWS[view][0], "ready": engine.ready(), "q": q}
    if view == "maps":
        last = jobs.latest(conn)
        out["rows"] = [_map_row(m, last.get(m["name"])) for m in maps.listing(conn) if _has(q, m["title"], m["name"], m["region"], m["year"])]
    return out


def build_rows(conn) -> list[dict]:
    """Settings > PDF engine > Builds, its maps half."""
    return [{**j, "kind_label": jobs.KINDS.get(j["kind"], j["kind"]), "state_label": STATES.get(j["state"], (j["state"], "gray"))[0],
             "colour": STATES.get(j["state"], (j["state"], "gray"))[1]} for j in jobs.recent(conn, 50)]


@router.get("")
def workshop(request: Request, conn=Depends(get_db)):
    """The Atlas tab is a workshop (István 2026-12-12): the map maker on the map changed last; without the map engine, the maps."""
    if engine.ready():
        made = sorted((m for m in maps.listing(conn) if m["made"] == "maker"), key=lambda m: m["updated"], reverse=True)
        return RedirectResponse("/atlas/maker" + ("?open=" + made[0]["name"] if made else ""), status_code=303)
    return maps_page(request, "", conn)


@router.get("/maps")
def maps_page(request: Request, q: str = "", conn=Depends(get_db)):
    return templates.TemplateResponse("atlas_page.html", {"request": request, "active_tab": "atlas", **_context(conn, "maps", q)})


@router.get("/used")
def used(name: str = "", conn=Depends(get_db)):
    """The documents and notes that use a map, for the workshop's "Used in"."""
    found = maps.get(conn, name) if name else None
    return {"title": found["title"] if found else "", "items": maps.used_in(conn, name)}


@router.get("/maker")
def maker_page(request: Request, open: str = "", conn=Depends(get_db)):
    """The map maker as a Curodav page (templates/atlas_maker.html); it talks to the engine through /atlas/maker/app/api."""
    views = [{"key": v["key"], "label": v["name"], "url": v["href"], "active": v["on"]} for v in _views("maker")]
    return templates.TemplateResponse("atlas_maker.html", {"request": request, "active_tab": "atlas", "ready": engine.ready(), "views": views, "nb_tabs": notebook_page.app_tabs(conn, "atlas"),
                                                           "mount": engine.MOUNT, "open": open if maps.NAME_RE.match(open or "") else "",
                                                           "defaults": defaults.load(conn)})


@router.get("/upload")
def upload_window(request: Request):
    """The window for uploading a finished map (templates/atlas_upload_modal.html), from the Atlas page's Add."""
    return templates.TemplateResponse("atlas_upload_modal.html", {"request": request, "active_tab": "atlas"})


@router.get("/builds")
def builds_page():
    """The map builds live in Settings > PDF engine > Builds (István 2026-12-12)."""
    return RedirectResponse(BUILDS, status_code=303)


@router.get("/maps.json")
def maps_json(conn=Depends(get_db)):
    """The maps a note can show: built or uploaded ones, newest first."""
    return {"maps": [{"name": m["name"], "title": m["title"], "src": m["src"], "sub": " · ".join(p for p in (m["region"].replace("-", " "), m["year"]) if p)}
                     for m in maps.listing(conn) if m["built"]]}


@router.get("/maps/{name:path}")
def map_file(name: str, file: str = "view", conn=Depends(get_db)):
    if file not in ("view", "print", "svg", "pdf", "png", "bib", "quiz", "thumb"):
        raise HTTPException(404, "Not found")
    path = maps.file_for(conn, name.strip("/"), file)
    if path is None:
        raise HTTPException(404, "This map has no such file yet")
    headers = {"Cache-Control": "no-cache"}
    if path.suffix.lower() == ".svg":
        headers["Content-Security-Policy"] = SVG_POLICY
    download = file in ("pdf", "bib")
    return FileResponse(path, media_type=maps.MEDIA.get(path.suffix.lower(), "application/octet-stream"), headers=headers,
                        filename=f"{name.replace('/', '-')}{path.suffix}" if download else None,
                        content_disposition_type="attachment" if download else "inline")


def _fail(x_requested_with, message: str):
    if x_requested_with:
        return JSONResponse({"error": message}, status_code=422)
    raise HTTPException(422, message)


@router.post("/upload")
async def upload(title: str = Form(""), files: list[UploadFile] = File(...), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    picked = []
    for f in files:
        if f.filename:
            picked.append((f.filename, await f.read(maps.MAX_UPLOAD + 1)))
    try:
        name = maps.upload(conn, title, picked)
    except maps.MapError as exc:
        return _fail(x_requested_with, str(exc))
    return respond(x_requested_with, "/atlas/maps", map=name)


@router.post("/build")
def build(name: str = Form(...), kind: str = Form("build"), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        job = jobs.add(conn, name, kind)
    except maps.MapError as exc:
        return _fail(x_requested_with, str(exc))
    return respond(x_requested_with, BUILDS, job=job["id"])


@router.post("/rename")
def rename(name: str = Form(...), title: str = Form(...), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        maps.rename(conn, name, title)
    except maps.MapError as exc:
        return _fail(x_requested_with, str(exc))
    return respond(x_requested_with, "/atlas/maps")


# --------------------------------------------------------------------------- the map maker, through Curodav

HOP = {"connection", "keep-alive", "transfer-encoding", "content-encoding", "content-length", "server", "date"}


@router.api_route("/maker/app", methods=["GET"])
def maker_root():
    return RedirectResponse(engine.MOUNT + "/", status_code=307)


@router.api_route("/maker/app/{path:path}", methods=["GET", "POST"])
async def maker_proxy(path: str, request: Request):
    """Passes the map maker's requests to the engine on 127.0.0.1; the app's sign-in has already let this request through."""
    url = f"http://127.0.0.1:{engine.port()}/{path}"
    body = await request.body() if request.method == "POST" else None
    headers = {k: v for k, v in request.headers.items() if k.lower() in ("content-type", "accept")}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=3.0)) as client:
            answer = await client.request(request.method, url, params=request.query_params, content=body, headers=headers)
    except httpx.HTTPError:
        message = ("The map maker is starting; open this page again in a moment." if engine.ready()
                   else "Atlas's engine is not installed on the server. On the server run: sudo curodav-ctl atlas install")
        return Response(message, status_code=503, media_type="text/plain; charset=utf-8")
    kept = {k: v for k, v in answer.headers.items() if k.lower() not in HOP and k.lower() != "content-type"}
    return Response(answer.content, status_code=answer.status_code, headers=kept, media_type=answer.headers.get("content-type"))
