"""What the hub offers every app beside it (SP-6): its spaces and tags, the links registry, and the changes feed.

- GET    /api/v1/spaces                          -> {items}        any token: every app shows spaces and tags
- GET    /api/v1/tags?space=                     -> {items}
- GET    /api/v1/app-links/{app}?kind=&tag=&space=&day=&cursor=&limit=  -> {items, next}     read:<the app's area>
- GET    /api/v1/app-links/{app}/{kind}/{item}       -> the link
- PUT    /api/v1/app-links/{app}/{kind}/{item}       -> the link, made or changed              write:<the app's area>
- DELETE /api/v1/app-links/{app}/{kind}/{item}       -> {gone}
- POST   /api/v1/app-links/{app}/batch           -> {kept, gone, refused}   up to 500 of each, as a worker sends them after a scan
- POST   /api/v1/app-notifications/{app}         -> {told}         a bell notification from the app        write:<the app's area>
- GET    /api/v1/changes?since=&areas=&limit=    -> {cursor, reset, more, items}  spaces and tags for any token, links and the
                                                    organiser for a token that may read them

canon: 3. Spaces and tags, 23. Spheres and the ecosystem
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Request

from .. import access_tokens, api_activity, api_contract, change_feed, hub_links, tags
from ..api_auth import require_token
from ..api_contract import takes
from ..api_models import bodies
from ..api_models.hub import AppLink, AppLinkGone, AppLinkPage, AppLinksKept, AppNotified, Changes, Spaces, Tags
from ..deps import get_db

router = api_contract.router("/api/v1")
Limit = Annotated[int, Query(ge=1, le=hub_links.MAX_PAGE)]
# Captures' data was "images" before it had an app; a token for its pictures may hold either.
_ALSO = {"images": "media"}


def _log(conn, token: dict[str, Any], request: Request) -> None:
    if token.get("kind") == "app":
        return  # an app's own worker keeping its links in step, not a program the user connected
    what, where = api_activity.describe_request(conn, request.method, request.url.path, "")
    access_tokens.log_activity(conn, token["uid"], "api", what, where)


def _may(token: dict[str, Any], app: str, verb: str) -> bool:
    area = hub_links.APPS.get(app)
    return bool(area) and any(access_tokens.has_scope(token, f"{verb}:{a}") for a in (area, _ALSO.get(area)) if a)


def _app(token: dict[str, Any], app: str, verb: str) -> None:
    if app not in hub_links.APPS:
        raise HTTPException(404, detail={"error": "unknown_app", "message": f"{app} does not keep links in Curodav"})
    if not _may(token, app, verb):
        raise HTTPException(403, detail={"error": "insufficient_scope", "message": f"This token may not {verb} {app}'s links"})


def _refused(exc: Exception) -> HTTPException:
    if isinstance(exc, tags.SpaceConflict):
        return HTTPException(409, detail={"error": "space_conflict", "message": str(exc)})
    return HTTPException(422, detail={"error": getattr(exc, "error", "invalid"), "message": str(exc)})


@router.get("/spaces", response_model=Spaces, operation_id="listSpaces")
def list_spaces(request: Request, conn=Depends(get_db), token=Depends(require_token)):
    _log(conn, token, request)
    return {"items": hub_links.spaces(conn)}


@router.get("/tags", response_model=Tags, operation_id="listTags")
def list_tags(request: Request, space: str = "", conn=Depends(get_db), token=Depends(require_token)):
    _log(conn, token, request)
    return {"items": hub_links.tag_list(conn, space)}


@router.get("/app-links/{app}", response_model=AppLinkPage, operation_id="listAppLinks")
def list_links(request: Request, app: str, kind: str = "", tag: str = "", space: str = "", day: str = "", cursor: str = "",
               limit: Limit = 100, conn=Depends(get_db), token=Depends(require_token)):
    _app(token, app, "read")
    _log(conn, token, request)
    return hub_links.listing(conn, app, kind=kind, tag=tag, space=space, day=day, after=cursor, limit=limit)


@router.get("/app-links/{app}/{kind}/{item}", response_model=AppLink, operation_id="getAppLink")
def get_link(request: Request, app: str, kind: str, item: str, conn=Depends(get_db), token=Depends(require_token)):
    _app(token, app, "read")
    _log(conn, token, request)
    found = hub_links.get(conn, app, kind, item)
    if not found:
        raise HTTPException(404, detail={"error": "not_found", "message": "Curodav has no link to this item"})
    return found


@router.put("/app-links/{app}/{kind}/{item}", response_model=AppLink, operation_id="keepAppLink")
def keep_link(request: Request, app: str, kind: str, item: str, body: takes(bodies.AppLinkBody), conn=Depends(get_db),
              token=Depends(require_token)):
    _app(token, app, "write")
    _log(conn, token, request)
    names = body.get("tags")
    try:
        kept = hub_links.keep(conn, app, kind, item, title=str(body.get("title") or ""), url=str(body.get("url") or ""),
                              day=str(body.get("day") or ""), space=body.get("space") if isinstance(body.get("space"), str) else None,
                              names=[str(n) for n in names] if isinstance(names, list) else None)
    except (hub_links.LinkError, tags.SpaceConflict) as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return kept


@router.delete("/app-links/{app}/{kind}/{item}", response_model=AppLinkGone, operation_id="forgetAppLink")
def forget_link(request: Request, app: str, kind: str, item: str, conn=Depends(get_db), token=Depends(require_token)):
    _app(token, app, "write")
    _log(conn, token, request)
    gone = hub_links.forget(conn, app, kind, item)
    conn.commit()
    return {"gone": gone}


@router.post("/app-links/{app}/batch", response_model=AppLinksKept, operation_id="keepAppLinks")
def keep_links(request: Request, app: str, body: takes(bodies.AppLinksBody), conn=Depends(get_db), token=Depends(require_token)):
    _app(token, app, "write")
    _log(conn, token, request)
    items, gone = body.get("items") or [], body.get("gone") or []
    if not isinstance(items, list) or not isinstance(gone, list) or not all(isinstance(x, dict) for x in items + gone):
        raise HTTPException(422, detail={"error": "invalid", "message": "items and gone are lists of links"})
    try:
        return hub_links.keep_many(conn, app, items, gone)
    except hub_links.LinkError as exc:
        raise _refused(exc) from None


def _areas(token: dict[str, Any]) -> list[str]:
    """The feed's areas this token may follow."""
    areas = ["space", "tag"]
    if _link_apps(token):
        areas.append("link")
    if access_tokens.has_scope(token, "read:calendar"):
        areas += ["task", "event"]
    return areas


def _link_apps(token: dict[str, Any]) -> list[str]:
    return [app for app in hub_links.APPS if _may(token, app, "read")]


@router.get("/changes", response_model=Changes, operation_id="listChanges")
def list_changes(request: Request, since: str = "", areas: str = "", limit: Annotated[int, Query(ge=1, le=change_feed.MAX_PAGE)] = 500,
                 conn=Depends(get_db), token=Depends(require_token)):
    _log(conn, token, request)
    allowed = _areas(token)
    asked = [a.strip() for a in areas.split(",") if a.strip()] or allowed
    return change_feed.read(conn, since, [a for a in asked if a in allowed], limit, _link_apps(token))


@router.post("/app-notifications/{app}", response_model=AppNotified, operation_id="notifyFromApp")
def notify_from_app(request: Request, app: str, body: takes(bodies.AppNotificationBody), conn=Depends(get_db), token=Depends(require_token)):
    _app(token, app, "write")
    _log(conn, token, request)
    try:
        return {"told": hub_links.notify(conn, app, key=body.get("key") or "", kind=body.get("kind") or "", title=body.get("title") or "",
                                         body=body.get("body") or "", url=body.get("url") or "")}
    except hub_links.LinkError as exc:
        raise _refused(exc) from None
