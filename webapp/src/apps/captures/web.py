"""Curodav Captures in the browser: its one page. What the page reads, changes and shows is /api/v1/captures (api.py), with a token
and a media cookie of its own (kit/signin.py). No SQL here.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..kit import look
from ..kit.signin import account, connection

router = APIRouter(prefix="/captures", tags=["captures"])


@router.get("")
def page(request: Request, conn=Depends(connection), user: dict[str, Any] = Depends(account)):
    return request.app.state.pages.TemplateResponse(request, "captures.html", {"account": user, "look": look.of(conn, user, "/captures")})
