"""Feeds and saved links over /api/v1 (read:feeds, write:feeds): the sources, the articles and the links; the Feeds app reads and marks them.

Feature document: curodav-notes/documentation/features/rss-reader.md
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Body, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse

from .. import api_contract, access_tokens, api_activity, art, art_edit, feeds
from ..log import get_logger
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies
from ..api_models import feeds as m
from ..deps import get_db

logger = get_logger(__name__)
router = api_contract.router("/api/v1")
_STATUS = {"conflict": 409, "not_found": 404, "invalid": 422}
Limit = Annotated[int, Query(ge=1, le=200)]


def _run(run, *args, **kwargs):
    try:
        return run(*args, **kwargs)
    except feeds.FeedsError as exc:
        raise HTTPException(status_code=_STATUS[exc.code], detail={"error": exc.code, "message": str(exc)}) from None


def _with_cover(conn, link: dict[str, Any], old_url: str = "") -> dict[str, Any]:
    """A link saved with a new address gets the preview picture of its page; failing to get one never fails the save."""
    if link["cover"] or link["url"] == old_url:
        return link
    try:
        return {**link, "cover": art_edit.fetch_link_cover(conn, link["uid"])}
    except Exception:  # noqa: BLE001 (a picture is optional)
        logger.exception("No preview picture for the link %s", link["uid"])
        return link


def _log(conn, token, request: Request) -> None:
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))


@router.get("/feeds", response_model=m.FeedSources, operation_id="listFeeds")
def list_feeds(request: Request, conn=Depends(get_db), token=Depends(require("read:feeds"))):
    _log(conn, token, request)
    return {"items": feeds.list_sources(conn)}


@router.post("/feeds", status_code=201, response_model=m.FeedSource, operation_id="addFeed")
def add_feed(request: Request, body: takes(bodies.NewFeedBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    """Body: {"url": a feed or a page that has one, and optionally title, keyword, importance, keep_limit}."""
    _log(conn, token, request)
    return _run(feeds.add_source, conn, str(body.get("url") or ""), body)


@router.get("/feeds/items", response_model=m.FeedItems, operation_id="listFeedItems")
def list_items(request: Request, source: str = "", state: str = "all", q: str = "", before: str = "", importance: str = "", limit: Limit = 50,
               conn=Depends(get_db), token=Depends(require("read:feeds"))):
    _log(conn, token, request)
    return _run(feeds.list_items, conn, source=source, state=state, q=q, before=before, importance=importance, limit=limit)


@router.post("/feeds/items/read", response_model=m.FeedMarked, operation_id="markFeedsRead")
def mark_all_read(request: Request, body: takes(bodies.FeedReadBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return feeds.mark_all_read(conn, str(body.get("source") or ""), str(body.get("before") or ""))


@router.patch("/feeds/items/{uid}", response_model=m.FeedItem, operation_id="markFeedItem")
def mark_item(request: Request, uid: str, body: takes(bodies.FeedItemBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _run(feeds.mark_item, conn, uid, body)


@router.get("/feeds/opml", operation_id="exportOpml", **api_contract.binary("text/x-opml"))
def export_opml(request: Request, conn=Depends(get_db), token=Depends(require("read:feeds"))):
    _log(conn, token, request)
    return Response(feeds.export_opml(conn), media_type="text/x-opml")


@router.post("/feeds/opml", response_model=m.FeedImported, operation_id="importOpml", **api_contract.takes_bytes("text/x-opml"))
async def import_opml(request: Request, conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _run(feeds.import_opml, conn, await request.body())


@router.patch("/feeds/{uid}", response_model=m.FeedSource, operation_id="changeFeed")
def change_feed(request: Request, uid: str, body: takes(bodies.FeedBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _run(feeds.change_source, conn, uid, body)


@router.post("/feeds/{uid}/refresh", response_model=m.FeedRefreshed, operation_id="refreshFeed")
def refresh_feed(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    added = _run(feeds.refresh_source, conn, uid)
    return {**feeds.get_source(conn, uid), "added": added}


@router.delete("/feeds/{uid}", response_model=m.FeedDeleted, operation_id="deleteFeed")
def delete_feed(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _run(feeds.delete_source, conn, uid)


@router.get("/links", response_model=m.FeedLinks, operation_id="listLinks")
def list_links(request: Request, q: str = "", conn=Depends(get_db), token=Depends(require("read:feeds"))):
    _log(conn, token, request)
    return {"items": feeds.list_links(conn, q, sensitive=False)}


@router.post("/links", status_code=201, response_model=m.FeedLink, operation_id="createLink")
def create_link(request: Request, body: takes(bodies.LinkBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _with_cover(conn, _run(feeds.save_link, conn, fields=body))


@router.patch("/links/{uid}", response_model=m.FeedLink, operation_id="changeLink")
def change_link(request: Request, uid: str, body: takes(bodies.LinkBody), conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    old = next((x["url"] for x in feeds.list_links(conn) if x["uid"] == uid), "")
    return _with_cover(conn, _run(feeds.save_link, conn, uid=uid, fields=body), old)


@router.get("/links/{uid}/cover", operation_id="linkCover", **api_contract.binary("image/jpeg"))
def link_cover(request: Request, uid: str, size: int = 0, conn=Depends(get_db), token=Depends(require("read:feeds"))):
    """The preview picture of a link; `size` asks for a smaller copy."""
    _log(conn, token, request)
    try:
        path = art.link_cover_path(conn, uid, size)
    except KeyError:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "That link has no picture."}) from None
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


@router.delete("/links/{uid}", response_model=m.FeedDeleted, operation_id="deleteLink")
def delete_link(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:feeds"))):
    _log(conn, token, request)
    return _run(feeds.delete_link, conn, uid)
