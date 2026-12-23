"""Notebook > Sources (5.9.0): the list of the works notes cite, a source's window (always editable, one field per row), and the
JSON the note editor's citation picker and endnotes ask for. The data and the file are src/sources.py's.
canon: 6.4 Sources
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import citation_formats, db, media, notebook_page, sources, sources_find
from ..deps import get_db, respond, templates, validation_response, wants_json

router = APIRouter(prefix="/notebook/sources", tags=["notebook-sources"])
_CRUMBS = [{"url": "/notebook", "name": "Notebook"}]
_FORM_TEXT = sources.TEXT_FIELDS
_ROWS = (("subtitle", "align-left", "Subtitle"), ("container_title", "book-open", "Container"), ("editors", "users", "Editors"),
         ("edition", "hash", "Edition"), ("series", "layers", "Series"), ("volume", "hash", "Volume"), ("issue", "hash", "Issue"),
         ("pages", "file-text", "Pages"), ("publisher", "building", "Publisher"), ("place", "map-pin", "Place of publication"),
         ("institution", "building", "Institution"), ("degree", "graduation-cap", "Degree"), ("isbn", "barcode", "ISBN"),
         ("issn", "barcode", "ISSN"), ("doi", "link", "DOI"), ("url", "link", "Link"), ("accessed", "calendar", "Accessed"),
         ("language", "languages", "Language"), ("note", "sticky-note", "Note"))


def _authors_text(authors: list[dict]) -> str:
    return "; ".join(", ".join(x for x in (a.get("family") or "", a.get("given") or "") if x) for a in authors)


def _authors_from_text(text: str) -> list[dict[str, str]]:
    """`Family, Given; Family, Given` (a name without a comma is a family name, or `Given Family` when it has spaces)."""
    out = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        if "," in part:
            family, _, given = part.partition(",")
        elif " " in part:
            given, _, family = part.rpartition(" ")
        else:
            family, given = part, ""
        out.append({"family": family.strip(), "given": given.strip()})
    return out


def _fields_from_form(form) -> dict:
    """The details the form sent; one it did not send keeps its value."""
    fields: dict = {}
    for name in (*_FORM_TEXT, "type", "handle"):
        if name in form:
            fields[name] = (form.get(name) or "").strip()
    if "authors_text" in form:
        fields["authors"] = _authors_from_text(form.get("authors_text") or "")
    if form.get("keywords_field") == "1":
        fields["keywords"] = [k.strip() for k in form.getlist("keywords") if k.strip()]
    return fields


def _rows(rec: dict) -> list[dict]:
    return [{"key": key, "icon": icon_name, "label": label, "value": rec.get(key) or ""} for key, icon_name, label in _ROWS]


def _window(request: Request, conn, rec: dict | None, return_to: str = "", q: str = ""):
    types = [{"uid": k, "name": v} for k, v in db.CITATION_TYPES]
    if rec and rec["type"] and not any(t["uid"] == rec["type"] for t in types):
        types.append({"uid": rec["type"], "name": rec["type"].replace("-", " ").capitalize()})
    owned = sources.plack_entry(conn, rec) if rec else None
    ctx = {
        "request": request, "active_tab": "notebook", "s": rec, "rows": _rows(rec or {}), "types": types,
        "ft": media.field_types([t["uid"] for t in types]), "authors_text": _authors_text((rec or {}).get("authors") or []),
        "keyword_items": sorted({k for r in sources.listing(conn) for k in r["keywords"]}),
        "plack": owned, "plack_href": (f"/plack?open={quote(owned['uid'])}" if owned else ""),
        "read_href": (f"/plack/read/{quote(owned['uid'])}" if owned and sources_find.readable(conn, owned) else ""),
        "reference": citation_formats.bibliography(rec, db.get_citation_format(conn)) if rec else "",
        "usage": sources.usage(conn, rec["ref"]) if rec else {}, "notes": db.list_notes_citing(conn, rec["uid"]) if rec else [],
        "return_to": return_to if return_to.startswith("/") and not return_to.startswith("//") else "", "q": q,
    }
    return templates.TemplateResponse("source_view_modal.html", ctx)


# Each type's icon and colour in the Sources view (István 2026-12-22: the table was bland; rows like Notes and Entries).
_LOOKS = {"book": ("book", "teal"), "manga": ("book-image", "teal"), "article-journal": ("file-text", "blue"), "chapter": ("bookmark", "teal"),
          "webpage": ("globe", "violet"), "thesis": ("graduation-cap", "amber"), "report": ("clipboard", "amber"),
          "conference-paper": ("podium", "blue"), "film": ("film", "red"), "tv": ("monitor", "red"), "anime": ("monitor", "red"),
          "game": ("cpu", "red"), "other": ("file", "gray")}


@router.get("")
def sources_page(request: Request, q: str = "", conn=Depends(get_db)):
    """Every source, by title; a row opens its window. The file behind them is read again first if it changed."""
    sources.sync_file(conn)
    items = sources.listing(conn, q)
    names = dict(db.CITATION_TYPES)
    for s in items:
        s["display_authors"] = db.format_citation_authors(s["authors"])
        s["owned"] = bool(s["plack_uid"])
        s["type_name"] = names.get(s["type"], names["other"])
        s["icon"], s["color"] = _LOOKS.get(s["type"], ("file", "gray"))
    order = {key: n for n, (key, _) in enumerate(db.CITATION_TYPES)}
    items.sort(key=lambda s: (order.get(s["type"], len(order)), (s["title"] or "").lower()))  # grouped by type like Entries, then A to Z
    return templates.TemplateResponse("notebook_sources_page.html", {
        "request": request, "active_tab": "notebook", "crumbs": _CRUMBS, "sources": items, "q": q,
        "nb_tabs": notebook_page.app_tabs(conn, "sources")})


@router.get("/search")
def search(q: str = "", limit: int = 20, conn=Depends(get_db)):
    """The citation picker's matches: sources first (by handle too), then books owned in Plack that are no source yet, each
    becoming one the first time it is cited. `uid` is the ref an endnote keeps."""
    return JSONResponse(sources_find.picker(conn, q, limit))


@router.get("/options")
def options(q: str = "", selected: list[str] = Query([]), conn=Depends(get_db)):
    """Options for a server-searched dropdown: the chosen sources plus the best matches."""
    return JSONResponse(sources_find.options(conn, selected, q))


@router.post("/footnote")
async def footnote(request: Request, conn=Depends(get_db)):
    """The text of a generated endnote in the chosen citation format."""
    payload = await request.json()
    kind = payload.get("kind") or "page_citation"

    def pick(key):
        ref = payload.get(key) or ""
        return sources.lookup(conn, ref) if ref else None

    citation = pick("citation") or pick("original")
    if kind != "ibidem" and citation is None:
        return JSONResponse({"error": "source not found"}, status_code=404)
    text = citation_formats.repeated(kind, citation, db.get_citation_format(conn), payload.get("page") or "", secondary=pick("secondary"))
    return JSONResponse({"text": text})


@router.get("/new")
def new_source(request: Request, q: str = "", return_to: str = "", conn=Depends(get_db)):
    """A new source opens as its window with the title row open (holding what was typed in the picker); its first save makes it."""
    return _window(request, conn, None, return_to, q)


@router.post("")
async def create(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    fields = _fields_from_form(form)
    if not fields.get("title"):
        return validation_response({"field": "title", "message": "A source needs a title"}, x_requested_with, "/notebook/sources")
    try:
        ref = sources.create(conn, fields)
    except sources.SourceError as exc:
        return validation_response({"field": "handle", "message": str(exc)}, x_requested_with, "/notebook/sources")
    rec = sources.get(conn, ref)
    return respond(x_requested_with, "/notebook/sources", uid=ref, handle=rec["handle"] if rec else "",
                   view_url=f"/notebook/sources/{quote(ref, safe='@')}")


@router.get("/{ref}")
def view(ref: str, request: Request, return_to: str = "", conn=Depends(get_db)):
    rec = sources.get(conn, ref)
    if rec is None:
        made = sources.from_plack(conn, ref)  # an owned book's old address, or one cited before it had a source
        rec = sources.get(conn, made) if made else None
    if rec is None:
        return RedirectResponse("/notebook/sources", status_code=303)
    if request.headers.get("sec-fetch-mode") == "navigate":  # typed or followed: the list, with this source's window open
        return RedirectResponse(f"/notebook/sources?open={quote(rec['ref'], safe='@')}", status_code=303)
    return _window(request, conn, rec, return_to)


@router.get("/{ref}/readable")
def readable(ref: str, conn=Depends(get_db)):
    """Whether the source's book is owned in Plack with a file, and the reader's address: a note opens it beside itself only then."""
    rec = sources.lookup(conn, ref)
    owned = sources.plack_entry(conn, rec) if rec and "plack_uid" in rec else rec  # a Plack entry nobody cited yet is its own book
    if owned is None or not sources_find.readable(conn, owned):
        return JSONResponse({"readable": False})
    return JSONResponse({"readable": True, "url": f"/library/{quote(owned['uid'])}/read?pane=1"})


@router.post("/{ref}/update")
async def update(ref: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    try:
        rec = sources.update(conn, ref, _fields_from_form(form))
    except sources.SourceError as exc:
        field = "handle" if "handle" in str(exc).lower() else "title"
        return validation_response({"field": field, "message": str(exc)}, x_requested_with, "/notebook/sources")
    return respond(x_requested_with, "/notebook/sources", uid=rec["ref"], handle=rec["handle"])


@router.post("/{ref}/find")
def find_details(ref: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    """Find details: fills the empty details from the owned Plack book, else from the book sources Plack searches (Open Library and
    the like). Nothing already written is changed."""
    filled = sources_find.fill(conn, ref)
    if filled is None:
        return validation_response({"field": "title", "message": "No details were found for it"}, x_requested_with, "/notebook/sources")
    return respond(x_requested_with, "/notebook/sources", uid=ref, filled=filled)


@router.post("/{ref}/delete")
def delete(ref: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    sources.delete(conn, ref)
    if wants_json(x_requested_with):
        return JSONResponse({"ok": True})
    return RedirectResponse("/notebook/sources", status_code=303)
