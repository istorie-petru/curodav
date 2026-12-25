"""Captures' Settings page (/captures/settings), drawn in Captures' own frame with the avatar menu (captures_frame.html): the signed-in account's own (name, language, password, two-step, the room it uses)
and, for the admin, the accounts: make one (a setup code to hand over), give a new setup code, set its storage limit, turn it off;
and the AI: the admin's switch, intensity and features for the server, and every account's own choices for its photos. Each account
brings its own photos from Immich here (immich.py); nobody, the admin neither, can start one for another account.

Accounts are never removed here: turning one off keeps its pictures. A setup code, a recovery password or a two-step key is shown
once on the page that made it (it cannot outlive a redirect without being kept readable); everything else redirects. No SQL here.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3
from typing import Any

import segno
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup

from ..kit import accounts, devices, look
from ..kit.signin import account, admin, connection
from . import immich, sharing, store, timeline, videos
from .ai import client as ai_client, models as ai_models, work as ai_work
from .store import owner_of

router = APIRouter(prefix="/captures/settings", tags=["captures-settings"])
GB = 1024 ** 3


def _page(request: Request, conn: sqlite3.Connection, user: dict[str, Any], status: int = 200, **extra):
    data = request.app.state.data
    people = []
    if user["admin"]:
        for a in accounts.listing(conn):
            who = owner_of(data, a)
            people.append({**a, "used": store.used(conn, who), "count": timeline.kept(conn, who)["shown"]})
    me = owner_of(data, user)
    ai = {**ai_work.progress(conn, data), "running": ai_client.running()} if user["admin"] else None
    my_ai = None
    if ai_models.installed(data, "clip") or ai_models.installed(data, "faces"):
        chosen = ai_work.settings(conn)
        my_ai = {"prefs": ai_work.prefs(conn, me), "server": {
            "search": chosen["on"] and chosen["search"] and ai_models.installed(data, "clip"),
            "faces": chosen["on"] and chosen["faces"] and ai_models.installed(data, "faces")}}
    return request.app.state.pages.TemplateResponse(request, "captures_settings.html", {
        "account": user, "used": store.used(conn, me), "people": people, "GB": GB, "ai": ai, "my_ai": my_ai,
        "partners": sharing.partners(conn, me), "others": sharing.people(conn, me), "videos": _videos(conn) if user["admin"] else None,
        "immich": immich.status(conn, me), "devices": devices.listing(conn, user["id"]), "look": look.of(conn, user, "/captures"), **extra}, status_code=status)


def _videos(conn: sqlite3.Connection) -> dict[str, Any]:
    """The admin's Videos section: the switch, whether ffmpeg is there and which encoder it would use, and how far it is."""
    found = videos.tools()
    name = videos.encoder() if found else ""
    return {**videos.settings(conn), "tools": found, "encoder": videos.label(name), **videos.progress(conn)}


def _back(anchor: str = "") -> RedirectResponse:
    return RedirectResponse(f"/captures/settings{anchor}", status_code=303)


def _limit(text: str) -> int:
    text = (text or "").strip().replace(",", ".")
    if not text:
        return 0
    try:
        value = float(text)
    except ValueError:
        raise accounts.AccountError("Write the storage limit in GB, or leave it empty for none") from None
    if value < 0:
        raise accounts.AccountError("Write the storage limit in GB, or leave it empty for none")
    return int(value * GB)


@router.get("")
def page(request: Request, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    return _page(request, conn, user)


@router.post("/me")
def change_me(name: str = Form(""), language: str = Form(""), conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    accounts.change(conn, user["id"], name=name, language=language)
    return _back()


@router.post("/password")
def change_password(request: Request, current: str = Form(""), password: str = Form(""), again: str = Form(""),
                    conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    if password != again:
        return _page(request, conn, user, 400, error="The two passwords are not the same.")
    try:
        recovery = accounts.change_password(conn, user["id"], current, password)
    except accounts.AccountError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _page(request, conn, user, shown={"title": "Your password is changed", "secret": recovery,
                                             "text": "This is your new recovery password. Write it down: it is shown only now."})


@router.post("/two-step")
def two_step_start(request: Request, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    if user["admin"]:
        return _back()
    key, link = accounts.two_step_start(conn, user["id"], "Curodav Captures")
    qr = Markup(segno.make(link, error="m").svg_inline(scale=4, border=4, dark="#000", light="#fff", omitsize=True))
    return _page(request, conn, user, two_step={"key": key, "qr": qr})


@router.post("/two-step/confirm")
def two_step_confirm(request: Request, code: str = Form(""), conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    try:
        accounts.two_step_confirm(conn, user["id"], code)
    except accounts.AccountError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _back()


@router.post("/two-step/off")
def two_step_off(request: Request, code: str = Form(""), conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    try:
        accounts.two_step_off(conn, user["id"], code)
    except accounts.AccountError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _back()


@router.post("/accounts")
def new_account(request: Request, username: str = Form(""), name: str = Form(""), limit: str = Form(""),
                conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(admin)):
    try:
        made, code = accounts.create(conn, username, name, _limit(limit))
    except accounts.AccountError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _page(request, conn, user, shown=_setup_shown(request, made, code))


def _setup_shown(request: Request, made: dict[str, Any], code: str) -> dict[str, str]:
    where = f"{request.url.scheme}://{request.headers.get('host', '')}/captures/setup"
    return {"title": f"Setup code for {made['username']}", "secret": code,
            "text": f"Hand this code to {made['name']}. It works once, for {accounts.SETUP_DAYS} days, at {where}"}


@router.post("/accounts/{account_id}/setup-code")
def setup_code(request: Request, account_id: int, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(admin)):
    try:
        code = accounts.new_setup_code(conn, account_id)
    except (KeyError, accounts.AccountError) as exc:
        return _page(request, conn, user, 400, error=str(exc) if isinstance(exc, accounts.AccountError) else "No such account.")
    return _page(request, conn, user, shown=_setup_shown(request, accounts.get(conn, account_id), code))


@router.post("/accounts/{account_id}")
def change_account(request: Request, account_id: int, limit: str = Form(""), disabled: str = Form(""),
                   conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(admin)):
    try:
        accounts.change(conn, account_id, storage_limit=_limit(limit), disabled=disabled == "1")
    except (KeyError, accounts.AccountError) as exc:
        return _page(request, conn, user, 400, error=str(exc) if isinstance(exc, accounts.AccountError) else "No such account.")
    return _back("#accounts")


@router.post("/ai")
def change_ai(request: Request, on: str = Form("1"), intensity: str = Form("normal"), search: str = Form("1"), faces: str = Form("1"),
              conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(admin)):
    """The admin's choices for the whole server: on, intensity, and smart search and faces each on or off; the AI worker starts,
    stops or starts again at the new intensity to match."""
    try:
        ai_work.save_settings(conn, on == "1", intensity, search == "1", faces == "1")
    except ValueError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    ai_client.ensure(request.app.state.data, request.app.state.db_path)
    return _back("#ai")


@router.post("/my-ai")
def change_my_ai(request: Request, search: str = Form("1"), faces: str = Form("1"), alike: str = Form("ai"),
                 conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """The signed-in account's own choices for its photos; turning a feature off deletes what was found for it."""
    try:
        ai_work.save_prefs(conn, owner_of(request.app.state.data, user), search == "1", faces == "1", alike)
    except ValueError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _back("#my-ai")


@router.post("/partners")
def share_my_photos(request: Request, partner: str = Form(""), since: str = Form(""),
                    conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Shares the signed-in account's photos with another account on this Captures, all of them or from a day on."""
    try:
        sharing.share_with(conn, owner_of(request.app.state.data, user), partner, since)
    except ValueError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    return _back("#sharing")


@router.post("/partners/{account_id}/stop")
def stop_sharing(request: Request, account_id: int, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Stops sharing the account's photos with that account, at once."""
    sharing.stop_sharing(conn, owner_of(request.app.state.data, user), account_id)
    return _back("#sharing")


@router.post("/partners/{account_id}/shown")
def show_partner(request: Request, account_id: int, shown: str = Form("0"),
                 conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Whether the photos another account shares with this one show in its own timeline."""
    try:
        sharing.show_in_timeline(conn, owner_of(request.app.state.data, user), account_id, shown == "1")
    except KeyError:
        return _page(request, conn, user, 404, error="No one shares photos with you by that name")
    return _back("#shared-with-me")


@router.post("/devices/{device_id}/remove")
def remove_device(device_id: int, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Signs one of the account's phones out at once."""
    devices.remove(conn, user["id"], device_id)
    return _back("#devices")


@router.post("/immich")
def immich_start(request: Request, url: str = Form(""), key: str = Form(""), conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Starts bringing the signed-in account's own photos from Immich, with its own address and API key (never logged)."""
    try:
        immich.start(conn, owner_of(request.app.state.data, user), url, key)
    except ValueError as exc:
        return _page(request, conn, user, 400, error=str(exc), immich_url=url)
    return _back("#immich")


@router.post("/immich/stop")
def immich_stop(request: Request, conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(account)):
    """Stops the account's import; its key is deleted at once. Starting again carries on where it stopped."""
    immich.stop(conn, owner_of(request.app.state.data, user))
    return _back("#immich")


@router.post("/videos")
def change_videos(request: Request, on: str = Form("0"), intensity: str = Form(""), conn: sqlite3.Connection = Depends(connection), user: dict[str, Any] = Depends(admin)):
    """The admin's switch for playable copies of videos, and the intensity it shares with the AI."""
    try:
        videos.save_settings(conn, on == "1", intensity or None)
    except ValueError as exc:
        return _page(request, conn, user, 400, error=str(exc))
    ai_client.ensure(request.app.state.data, request.app.state.db_path)  # a new intensity: the AI worker starts again with it
    return _back("#videos")
