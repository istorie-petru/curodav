"""The Feeds page moved into Pineart (István 2026-12-24: one home for articles and links). Its old addresses, in bookmarks, notifications and
the phone, open Pineart's Articles or Bookmarks."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

router = APIRouter(prefix="/feeds", tags=["feeds"])
_TABS = {"all": "#/articles/all", "starred": "#/articles/saved", "links": "#/bookmarks"}


@router.get("")
def page(show: str = "unread"):
    return RedirectResponse("/pineart" + _TABS.get(show, "#/articles"), status_code=301)


@router.get("/article/{uid}")
def article(uid: str):
    return RedirectResponse("/pineart#/articles/all", status_code=301)
