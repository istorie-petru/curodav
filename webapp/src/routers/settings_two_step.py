"""Settings > Your Profile > Sign-in: turning two-step sign-in on and off, and new backup codes (src/two_step.py).

Turning it on shows a QR code of a waiting key and asks for one code from it; only a correct code turns it on, and the
answer is the backup codes window. Backup codes are shown once: the POST keeps them in memory for a few minutes and the
window takes them out, so they never travel in a URL or land on disk unhashed. Nothing here ends a session.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

import segno
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup

from .. import auth, two_step
from ..deps import get_db, templates, wants_json

router = APIRouter(tags=["settings-two-step"])

PAGE = "/settings/your-profile"
PATH = "/settings/two-step"


def _redirect(url: str, **msg) -> RedirectResponse:
    return RedirectResponse(url=url + ("?" + urlencode(msg, quote_via=quote) if msg else ""), status_code=303)


def _take_codes(request: Request) -> list[str] | None:
    # A fetch that only follows the redirect must not use up the one showing.
    return None if wants_json(request.headers.get("x-requested-with")) else two_step.take_shown_codes()


def _account(request: Request, conn) -> str:
    settings = request.app.state.settings
    return getattr(settings, "auth_username", None) or (auth.get_persisted_credentials(conn) or ("",))[0] or "Curodav"


def context(conn) -> dict:
    """What the Sign-in card shows about two-step sign-in."""
    return {"two_step_on": two_step.is_on(conn), "backup_codes_left": two_step.backup_codes_left(conn)}


@router.get(PATH + "/on")
def turn_on_window(request: Request, conn=Depends(get_db)):
    if two_step.is_on(conn):
        return _redirect(PAGE)
    key = two_step.pending_key(conn) or two_step.start(conn)
    link = two_step.otpauth_link(key, _account(request, conn))
    # Black on white in both themes: scanners need the contrast. Drawn here, so the key goes to no other service.
    qr = segno.make(link, error="m").svg_inline(scale=4, border=4, dark="#000", light="#fff", omitsize=True)
    grouped = " ".join(key[i:i + 4] for i in range(0, len(key), 4))
    return templates.TemplateResponse(request, "settings_two_step_on_modal.html", {
        "qr": Markup(qr), "key": grouped, "link": link,
    })


@router.post(PATH + "/on")
def turn_on(code: str = Form(""), conn=Depends(get_db)):
    codes = two_step.confirm(conn, code)
    if codes is None:
        raise HTTPException(400, "That code is not correct. Check the time on your phone and try the newest code.")
    two_step.keep_shown_codes(codes)
    return _redirect(PATH + "/backup-codes")


@router.get(PATH + "/backup-codes")
def backup_codes_window(request: Request):
    return templates.TemplateResponse(request, "settings_two_step_codes_modal.html", {"codes": _take_codes(request)})


@router.post(PATH + "/backup-codes")
def new_backup_codes(conn=Depends(get_db)):
    if not two_step.is_on(conn):
        return _redirect(PAGE)
    two_step.keep_shown_codes(two_step.new_backup_codes(conn))
    return _redirect(PATH + "/backup-codes")


@router.get(PATH + "/off")
def turn_off_window(request: Request, conn=Depends(get_db)):
    if not two_step.is_on(conn):
        return _redirect(PAGE)
    return templates.TemplateResponse(request, "settings_two_step_off_modal.html", {})


@router.post(PATH + "/off")
def turn_off(code: str = Form(""), conn=Depends(get_db)):
    """Asks for a code once more, so a browser left signed in cannot quietly take the second step away."""
    if not two_step.check(conn, code):
        raise HTTPException(400, "That code is not correct.")
    two_step.turn_off(conn)
    return _redirect(PAGE, note="Two-step sign-in is off.")
