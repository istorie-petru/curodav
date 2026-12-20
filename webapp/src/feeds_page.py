"""The Feeds app's own page (features/rss-reader.md): the views and sources on the left, the articles (or saved links) of the chosen
one on the right. An article opens in a window over the page and is marked read; the window links to the original page.
"""

from __future__ import annotations
from . import i18n

import sqlite3
from typing import Any
from urllib.parse import urlencode

from . import feeds

SHOWS = (("unread", i18n.N_("Unread"), "circle-dot"), ("all", i18n.N_("All articles"), "rss"), ("starred", i18n.N_("Saved"), "star"), ("links", i18n.N_("Links"), "bookmark"))
PAGE = 80


def href(**values: str) -> str:
    pairs = {k: v for k, v in values.items() if v}
    return "/feeds" + ("?" + urlencode(pairs) if pairs else "")


def context(conn: sqlite3.Connection, show: str = "unread", source: str = "", q: str = "", before: str = "") -> dict[str, Any]:
    show = show if show in dict((k, n) for k, n, _ in SHOWS) else "unread"
    sources = feeds.list_sources(conn)
    unread = sum(s["unread"] for s in sources)
    links = feeds.list_links(conn, sensitive=False)
    counts = {"unread": unread, "all": None, "starred": len(feeds.list_items(conn, state="starred", limit=999)["items"]), "links": len(links)}
    picked = next((s for s in sources if s["uid"] == source), None)
    if show == "links":
        rows = [{"kind": "link", "uid": l["uid"], "title": l["title"] or l["url"], "sub": ", ".join(l["keywords"]) or l["url"], "when": l["created_at"],
                 "open": f"/explorer/feeds/view/link/{l['uid']}", "read": True, "link": l["url"]} for l in feeds.list_links(conn, q=q, sensitive=False)]
        more = ""
        title = "Links"
    else:
        state = "all" if picked else show
        page = feeds.list_items(conn, source=picked["uid"] if picked else "", state=state, q=q, before=before, limit=PAGE)
        rows = [{"kind": "article", "uid": i["uid"], "title": i["title"] or "Untitled", "sub": i["source_title"], "when": i["published"],
                 "open": f"/feeds/article/{i['uid']}", "read": i["read"], "starred": i["starred"], "link": i["link"]} for i in page["items"]]
        more = href(show=show if show != "unread" else "", source=source, q=q, before=page["next"]) if page["next"] else ""
        title = picked["title"] if picked else dict((k, n) for k, n, _ in SHOWS)[show]
    return {"shows": [{"key": k, "name": n, "icon": i, "count": counts[k], "href": href(show="" if k == "unread" else k), "on": not picked and show == k}
                      for k, n, i in SHOWS],
            "sources": [{**s, "href": href(source=s["uid"]), "on": picked is not None and s["uid"] == picked["uid"],
                         "edit": f"/explorer/feeds/view/feed/{s['uid']}"} for s in sources],
            "rows": rows, "more": more, "title": title, "show": show, "source": picked, "q": q, "unread": unread}


def article(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """An article for its window; opening it marks it read."""
    return feeds.mark_item(conn, uid, {"read": True})
