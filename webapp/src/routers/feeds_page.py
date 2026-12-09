"""The Feeds app's own page and the window of one article (feeds_page.py). Adding a feed or a link and a source's or link's window
stay at /explorer/feeds (routers/explorer_feeds.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request

from .. import feeds, feeds_page
from ..deps import get_db, respond, templates

router = APIRouter(prefix="/feeds", tags=["feeds"])


@router.get("")
def page(request: Request, show: str = "unread", source: str = "", q: str = "", before: str = "", conn=Depends(get_db)):
    return templates.TemplateResponse("feeds_page.html", {"request": request, "active_tab": "feeds",
                                                          **feeds_page.context(conn, show, source.strip(), q.strip(), before.strip())})


@router.get("/article/{uid}")
def article(uid: str, request: Request, conn=Depends(get_db)):
    try:
        item = feeds_page.article(conn, uid)
    except feeds.FeedsError:
        raise HTTPException(404, "Not found") from None
    return templates.TemplateResponse("feeds_article.html", {"request": request, "item": item})


@router.post("/article/{uid}")
def mark(uid: str, starred: str = Form(""), read: str = Form(""), back: str = Form("/feeds"), x_requested_with: str | None = Header(default=None),
         conn=Depends(get_db)):
    fields = {k: v == "1" for k, v in (("starred", starred), ("read", read)) if v}
    try:
        item = feeds.mark_item(conn, uid, fields)
    except feeds.FeedsError:
        raise HTTPException(404, "Not found") from None
    return respond(x_requested_with, back if back.startswith("/feeds") else "/feeds", starred=item["starred"], read=item["read"])


@router.post("/read-all")
def read_all(source: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    done = feeds.mark_all_read(conn, source.strip())
    return respond(x_requested_with, feeds_page.href(source=source.strip()), marked=done["marked"])


@router.post("/refresh")
def refresh(source: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    """Fetches one source, or every source, now."""
    uids = [source.strip()] if source.strip() else [s["uid"] for s in feeds.list_sources(conn)]
    found = 0
    for uid in uids:
        try:
            found += feeds.refresh_source(conn, uid)
        except feeds.FeedsError:
            continue
    return respond(x_requested_with, feeds_page.href(source=source.strip()), found=found)
