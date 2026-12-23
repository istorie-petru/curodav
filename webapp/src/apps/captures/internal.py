"""The hub's own calls to Captures, signed with the secret it started the worker with: the global search, the counts on its Settings
page and a scan after the Explorer changed the admin's folder. They act for the admin, the hub's owner, and never for anyone else.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import importlib.util
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Request

from ..kit import accounts
from ..kit.signin import connection, hub_call
from . import index as captures_index, search as captures_search, store, timeline
from .store import owner_of

router = APIRouter(prefix="/captures/internal", tags=["captures-internal"])


@router.get("/search")
def search(request: Request, q: str = "", limit: int = 5, conn: sqlite3.Connection = Depends(connection), admin: dict[str, Any] = Depends(hub_call)):
    return {"hits": captures_search.hits(conn, owner_of(request.app.state.data, admin), q, max(1, min(limit, 20)))}


@router.get("/stats")
def stats(request: Request, conn: sqlite3.Connection = Depends(connection), admin: dict[str, Any] = Depends(hub_call)):
    who = owner_of(request.app.state.data, admin)
    return {**timeline.kept(conn, who), "folder": str(who.root), "accounts": len(accounts.listing(conn)), "heic": store.HEIC,
            "rawpy": importlib.util.find_spec("rawpy") is not None}


@router.post("/scan")
def scan(request: Request, conn: sqlite3.Connection = Depends(connection), admin: dict[str, Any] = Depends(hub_call)):
    return captures_index.scan(conn, owner_of(request.app.state.data, admin))
