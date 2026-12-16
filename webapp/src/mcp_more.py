"""AI connector tools for finance, feeds, habits, music, files and pictures. They call the same services as the REST API and the
apps, under the same scopes; a module's own error comes back as a tool error the model can read. Nothing here deletes.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

from . import api_files, api_finance, api_habits, book_stats, clock, modules
from .api_write import EditError

MAX_TEXT_FILE = 200_000
TEXT_SUFFIXES = (".md", ".markdown", ".txt", ".csv", ".json", ".yaml", ".yml", ".tex", ".bib", ".html", ".xml", ".org", ".rst")


def _guard(run: Callable[[], Any]) -> Any:
    """A feeds, music or picture error as an EditError, so the connector answers it as a tool error."""
    from .feeds import FeedsError

    try:
        return run()
    except FeedsError as exc:
        raise EditError(getattr(exc, "code", "invalid"), str(exc)) from None
    except KeyError as exc:
        raise EditError("not_found", f"Nothing found with uid {exc.args[0] if exc.args else ''}") from None
    except ValueError as exc:
        raise EditError("invalid", str(exc)) from None


# ---- Finance ----

def transactions(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import finance

    api_finance._on()
    filters = {k: str(a[k]) for k in ("q", "account_uid", "type", "date_from", "date_to") if a.get(k)}
    limit = max(1, min(int(a.get("limit") or 50), api_finance.MAX_PAGE))
    rows = finance.list_transactions(conn, filters | {"sort": "date", "dir": "desc"}, limit=limit)
    return {"items": [api_finance._transaction(r) for r in rows]}


def save_transaction(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    body = {k: v for k, v in a.items() if k != "uid"}
    if a.get("uid"):
        return api_finance.change_transaction(conn, a["uid"], body)
    return api_finance.add_transaction(conn, body | {"uid": str(uuid.uuid4())})


# ---- Feeds ----

def articles(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return _guard(lambda: feeds.list_items(conn, source=a.get("feed", ""), state=a.get("state") or "unread", q=a.get("q", ""),
                                           before=a.get("cursor", ""), limit=max(1, min(int(a.get("limit") or 30), 100))))


def mark_article(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return _guard(lambda: feeds.mark_item(conn, a["uid"], {k: a[k] for k in ("read", "starred") if k in a}))


def feeds_list(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return {"items": feeds.list_sources(conn)}


def follow_feed(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return _guard(lambda: feeds.add_source(conn, a["url"], {k: a[k] for k in ("title", "keyword", "importance") if k in a}))


def links(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return {"items": feeds.list_links(conn, q=a.get("q", ""), keyword=a.get("keyword", ""), sensitive=False)[:max(1, min(int(a.get("limit") or 50), 200))]}


def save_link(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import feeds

    return _guard(lambda: feeds.save_link(conn, uid=a.get("uid", ""), fields={k: a[k] for k in ("url", "title", "keywords", "note") if k in a}))


# ---- Habits ----

def log_habit(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    return api_habits.set_day(conn, a["uid"], a.get("day") or clock.today().isoformat(), {k: a[k] for k in ("value", "note") if k in a})


# ---- Music ----

def _music_on() -> None:
    if not modules.is_enabled("library"):
        raise EditError("not_found", "The Library (with music) is switched off on this server.")


def playlists(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import music_listening

    _music_on()
    songs = {t["path"]: t for t in music_listening.tracks(conn)}
    out = []
    for p in music_listening.playlists(conn):
        listed = [songs[x] for x in p["tracks"] if x in songs]
        out.append({"uid": p["uid"], "name": p["name"], "description": p["description"], "smart": p["rules"] is not None, "count": len(listed),
                    "songs": [{"id": s["id"], "title": s["title"], "artist": s["artist"], "album": s["album"]} for s in listed[:200]]})
    return {"items": out}


def listening(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import music_listening

    _music_on()
    span = a.get("range") if a.get("range") in ("week", "month", "year", "all") else "year"
    start, end = book_stats.period(span, clock.today())
    return music_listening.stats(conn, start, end)


def add_to_playlist(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import music_listening

    _music_on()
    ids = a.get("song_ids") or []
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        raise EditError("invalid", "song_ids is a list of song ids")
    wanted = set(ids)
    by_id = {t["id"]: t["path"] for t in music_listening.tracks(conn) if t["id"] in wanted}
    target = next((p for p in music_listening.playlists(conn) if p["uid"] == a["playlist_uid"]), None)
    if target is None:
        raise EditError("not_found", f"No playlist with uid {a['playlist_uid']}")
    if target["rules"] is not None:
        raise EditError("invalid", "A smart playlist fills itself from its rules")
    paths = [*target["tracks"], *[by_id[i] for i in ids if i in by_id and by_id[i] not in target["tracks"]]]
    _guard(lambda: music_listening.save_playlist(conn, {"tracks": paths}, target["uid"]))
    return {"uid": target["uid"], "count": len(paths)}


# ---- Files ----

def folder(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    return api_files.list_folder(conn, a.get("path", ""))


def read_file(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    path = api_files.file_path(conn, a["path"])
    if path.suffix.lower() not in TEXT_SUFFIXES:
        raise EditError("invalid", f"Only text files can be read here ({', '.join(TEXT_SUFFIXES)})")
    data = path.read_bytes()[:MAX_TEXT_FILE + 1]
    return {"path": a["path"], "text": data[:MAX_TEXT_FILE].decode("utf-8", errors="replace"), "cut": len(data) > MAX_TEXT_FILE}


# ---- Pictures ----

def pictures(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import art_images

    return _guard(lambda: art_images.page(conn, q=a.get("q", ""), album=a.get("album", ""), cursor=a.get("cursor", ""),
                                          limit=max(1, min(int(a.get("limit") or 60), 100))))


def albums(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import art_images

    return {"items": art_images.albums(conn)}


def tools(Tool: type, s: Callable[..., dict[str, Any]]) -> list[Any]:  # noqa: N803 (the dataclass is passed in)
    """The tool list; `Tool` and the string helper come from mcp_server, which imports this module."""
    arr = lambda what: {"type": "array", "items": {"type": "string"}, "description": what}  # noqa: E731
    num = lambda what: {"type": "integer", "description": what}  # noqa: E731
    flag = lambda what: {"type": "boolean", "description": what}  # noqa: E731
    run = lambda fn: (lambda c, a, _t: fn(c, a))  # noqa: E731
    return [
        Tool("finance_overview", "Finance overview", "Accounts with their balances and currency, and the tags used on money.", {}, (),
             run(lambda c, _a: api_finance.overview(c)), scope="read:finance"),
        Tool("list_transactions", "List transactions",
             "Transactions, newest first. Amounts are whole minor units (cents); type is income, expense or transfer.",
             {"q": s("Words in the description, account or tags."), "account_uid": s("One account."), "type": s("income, expense or transfer."),
              "date_from": s("YYYY-MM-DD."), "date_to": s("YYYY-MM-DD."), "limit": num("At most this many (up to 500).")}, (),
             run(transactions), scope="read:finance"),
        Tool("save_transaction", "Save a transaction",
             "Adds a transaction, or replaces every field of the one with uid. amount is in minor units (12.50 is 1250). Transactions cannot be deleted here.",
             {"uid": s("The transaction to change; left out, a new one is added."), "date": s("YYYY-MM-DD."), "type": s("income, expense or transfer."),
              "amount": num("Minor units, above zero."), "account_uid": s("The account."), "to_account_uid": s("For a transfer: the account it goes to."),
              "description": s("What it was."), "tags": arr("Existing tag names.")}, ("date", "type", "amount", "account_uid"),
             run(save_transaction), scope="write:finance"),
        Tool("list_feeds", "List feeds", "The followed feeds with their keyword, importance and unread count.", {}, (), run(feeds_list), scope="read:feeds"),
        Tool("list_articles", "List articles", "Feed articles, newest first, with title, source, link and summary.",
             {"state": s("unread (default), starred or all."), "feed": s("One feed's uid."), "q": s("Words to look for."),
              "cursor": s("The `next` value of the previous page."), "limit": num("Page size, up to 100.")}, (), run(articles), scope="read:feeds"),
        Tool("mark_article", "Mark an article", "Marks one article read or unread, starred or not.",
             {"uid": s("The article."), "read": flag("Read."), "starred": flag("Starred.")}, ("uid",), run(mark_article), scope="write:feeds"),
        Tool("follow_feed", "Follow a feed", "Follows a feed from a site or feed address; the server finds the feed and reads it.",
             {"url": s("A site or feed address."), "title": s("A name of your own."), "keyword": s("A keyword to group it."),
              "importance": s("high, medium or low.")}, ("url",), run(follow_feed), scope="write:feeds"),
        Tool("list_links", "List saved links", "Saved links, newest first, with title, keywords and note.",
             {"q": s("Words to look for."), "keyword": s("One keyword."), "limit": num("At most this many.")}, (), run(links), scope="read:feeds"),
        Tool("save_link", "Save a link", "Saves a web address, or changes the saved link with uid. Links cannot be deleted here.",
             {"uid": s("The link to change; left out, a new one is saved."), "url": s("http or https address."), "title": s("Title."),
              "keywords": arr("Keywords."), "note": s("A note.")}, (), run(save_link), scope="write:feeds"),
        Tool("list_habits", "List habits", "Habits with this week's days, streak and today's value.", {}, (),
             run(lambda c, _a: api_habits.list_habits(c)), scope="read:calendar"),
        Tool("log_habit", "Log a habit day", "Writes one day of a habit: a value (1 for done) and an optional note; value 0 and no note clears it.",
             {"uid": s("The habit."), "day": s("YYYY-MM-DD; today when left out."), "value": num("The amount, or 1 for done."), "note": s("A note.")},
             ("uid",), run(log_habit), scope="write:calendar"),
        Tool("list_playlists", "List playlists", "Music playlists with their songs (id, title, artist, album). Search finds single songs.", {}, (),
             run(playlists), scope="read:media"),
        Tool("listening_stats", "Listening stats", "Plays, time, top songs, artists and albums over a week, month, year or all time.",
             {"range": s("week, month, year (default) or all.")}, (), run(listening), scope="read:media"),
        Tool("add_to_playlist", "Add songs to a playlist", "Appends songs (by id, from search or list_playlists) to an ordinary playlist; songs already there stay once.",
             {"playlist_uid": s("The playlist."), "song_ids": {"type": "array", "items": {"type": "integer"}, "description": "Song ids."}},
             ("playlist_uid", "song_ids"), run(add_to_playlist), scope="write:media"),
        Tool("list_folder", "List a folder", "The files and folders in one folder of the file tree; the root when path is left out.",
             {"path": s("A folder path such as Home/Projects.")}, (), run(folder), scope="read:files"),
        Tool("read_text_file", "Read a text file", f"The text of one Markdown, text, CSV, JSON or similar file (up to {MAX_TEXT_FILE // 1000} KB).",
             {"path": s("The file's path.")}, ("path",), run(read_file), scope="read:files"),
        Tool("list_pictures", "List pictures", "Pictures, newest first: title, size, colour and tags (no image data).",
             {"q": s("Words in the title, description or tags."), "album": s("An album uid."), "cursor": s("The `next` value of the previous page."),
              "limit": num("Page size, up to 100.")}, (), run(pictures), scope="read:images"),
        Tool("list_picture_albums", "List picture albums", "The picture albums with their count.", {}, (), run(albums), scope="read:images"),
    ]
