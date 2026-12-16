"""The Feeds folder of the explorer: adding a feed or a link, and the window of one source or link (features/rss-reader.md)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Header, Request
from fastapi.responses import FileResponse

from .. import art, explorer_feeds, feeds
from ..deps import get_db, respond, templates, validation_response

router = APIRouter(prefix="/explorer/feeds", tags=["explorer"])
_KINDS = {"feed": "Add a feed", "link": "Save a link"}


@router.get("/new")
def new_modal(request: Request, kind: str = "feed", conn=Depends(get_db)):
    if kind not in _KINDS:
        raise HTTPException(404, "Not found")
    defaults = feeds.new_defaults(conn)
    if kind == "feed":
        keywords = sorted({s["keyword"] for s in feeds.list_sources(conn) if s["keyword"]}, key=str.lower)
    else:
        keywords = sorted({k for link in feeds.list_links(conn, sensitive=False) for k in link["keywords"]}, key=str.lower)
    return templates.TemplateResponse("explorer_feeds_modal.html", {"request": request, "kind": kind, "title": _KINDS[kind], "keywords": keywords,
                                                                    "importances": feeds.IMPORTANCE, "importance": defaults["importance"],
                                                                    "keep_choices": feeds.KEEP_CHOICES, "keep_limit": defaults["keep_limit"]})


@router.post("/new")
def create(kind: str = Form("feed"), url: str = Form(""), title: str = Form(""), keyword: str = Form(""), keyword_new: str = Form(""),
           keywords: list[str] = Form([]), note: str = Form(""), importance: str = Form(""), keep_limit: str = Form(""),
           x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    back = "/feeds" if kind == "feed" else "/feeds?show=links"
    if kind not in _KINDS or not url.strip():
        return validation_response({"field": "url", "message": "An address is needed"}, x_requested_with, back)
    try:
        if kind == "feed":
            fields: dict = {"keyword": keyword_new.strip() or keyword}  # a typed keyword wins over the picked one
            if title.strip():
                fields["title"] = title  # else the feed's own title
            if importance:
                fields["importance"] = importance  # else Settings > Feeds
            if keep_limit.strip().isdigit():
                fields["keep_limit"] = int(keep_limit)
            made = feeds.add_source(conn, url, fields)
        else:
            made = feeds.save_link(conn, fields={"url": url.strip(), "keywords": keywords + keyword.split(","), "note": note,
                                                 **({"title": title.strip()} if title.strip() else {})})
            explorer_feeds.add_cover(conn, made["uid"])
    except feeds.FeedsError as exc:
        return validation_response({"field": "url", "message": str(exc)}, x_requested_with, back)
    return respond(x_requested_with, back, status_code=201, uid=made["uid"])


@router.get("/view/{kind}/{uid}")
def view(kind: str, uid: str, request: Request, conn=Depends(get_db)):
    item = explorer_feeds.info(conn, kind, uid) if kind in _KINDS else None
    if item is None:
        raise HTTPException(404, "Not found")
    return templates.TemplateResponse("explorer_feeds_view.html", {"request": request, "item": item})


@router.get("/link/{uid}/cover")
def link_cover(uid: str, size: int = 0, conn=Depends(get_db)):
    try:
        path = art.link_cover_path(conn, uid, size)
    except KeyError:
        raise HTTPException(404, "Not found") from None
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
