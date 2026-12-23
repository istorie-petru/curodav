"""Answers several /api/v1 routes share.

canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import HTTPException, Request, Response


def etagged(request: Request, found: Any) -> Response:
    """JSON with an ETag: a client that kept the last answer asks with If-None-Match, and an unchanged one is a short 304."""
    body = json.dumps(found, ensure_ascii=False, separators=(",", ":")).encode()
    tag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if tag in request.headers.get("if-none-match", ""):  # a proxy that compresses may mark it weak (W/)
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def tagged(response: Response, item: dict[str, Any]) -> dict[str, Any]:
    """The item, with an ETag of when it last changed: `updated_at` of a task or an event, `modified` of a file."""
    if stamp := _stamp(item):
        response.headers["ETag"] = f'"{stamp}"'
    return item


def _stamp(item: dict[str, Any]) -> str:
    return str(item.get("updated_at") or item.get("modified") or "")


def expected(if_match: str, body: dict[str, Any] | None = None) -> str:
    """The moment a change was made from: If-Match, or `expected_updated` in the body. "" when the call names none, or any ("*")."""
    said = if_match.strip().removeprefix("W/").strip('"') or str((body or {}).get("expected_updated") or "")
    return "" if said == "*" else said


def still(seen: str, item: dict[str, Any] | None, what: str, *, moved: bool = False) -> None:
    """Refuses a change made from an older copy: 409 with the item as it is now. Without `seen` nothing is compared, and an item that
    is gone is left to the call itself."""
    if seen and item is not None and (moved or seen != _stamp(item)):
        raise HTTPException(409, detail={"error": "conflict", "message": f"The {what} changed since it was read", "current": item})
