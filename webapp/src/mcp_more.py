"""AI connector tools for the day (today, time allocations), finance, feeds, habits, Plack, music, files, pictures, backups and the server. They call the same services as the REST API and the
apps, under the same scopes; a module's own error comes back as a tool error the model can read. Nothing here deletes.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

from . import access_tokens, api_calendar, api_files, api_finance, api_habits, api_service, book_stats, clock, modules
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
                    "songs": [{"id": s["uid"], "title": s["title"], "artist": s["artist"], "album": s["album"]} for s in listed[:200]]})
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
    if not isinstance(ids, list) or not ids or not all(isinstance(i, (int, str)) for i in ids):
        raise EditError("invalid", "song_ids is a list of song ids")
    by_id = {name: t["path"] for t in music_listening.tracks(conn) for name in (t["uid"], t["id"], str(t["id"]))}  # the number until 6.0
    target = next((p for p in music_listening.playlists(conn) if p["uid"] == a["playlist_uid"]), None)
    if target is None:
        raise EditError("not_found", f"No playlist with uid {a['playlist_uid']}")
    if target["rules"] is not None:
        raise EditError("invalid", "A smart playlist fills itself from its rules")
    paths = [*target["tracks"], *[by_id[i] for i in ids if i in by_id and by_id[i] not in target["tracks"]]]
    _guard(lambda: music_listening.save_playlist(conn, {"tracks": paths}, target["uid"]))
    return {"uid": target["uid"], "count": len(paths)}


def new_playlist(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import music_listening

    _music_on()
    ids = a.get("song_ids") or []
    by_id = {name: t["path"] for t in music_listening.tracks(conn) for name in (t["uid"], t["id"], str(t["id"]))} if ids else {}
    paths = list(dict.fromkeys(by_id[i] for i in ids if i in by_id))
    body = {"name": a["name"], "tracks": paths} | ({"description": a["description"]} if a.get("description") else {})
    uid = _guard(lambda: music_listening.save_playlist(conn, body | {"uid": str(uuid.uuid4())}))
    return {"uid": uid, "name": a["name"], "count": len(paths), "not_found": [i for i in ids if i not in by_id]}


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


# ---- The day ----

def _day(value: Any) -> str:
    from datetime import date

    try:
        return date.fromisoformat(str(value)).isoformat() if value else clock.today().isoformat()
    except ValueError:
        raise EditError("bad_day", "day is YYYY-MM-DD") from None


def today(conn: sqlite3.Connection, a: dict[str, Any], token: dict[str, Any]) -> dict[str, Any]:
    """One day as the secretary sees it: events, open tasks due by then (late ones marked), tasks in progress, habits, time
    allocations, and with read:university the next class and exam."""
    from datetime import date, timedelta

    day = _day(a.get("day"))
    after = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    events = api_service.list_events(conn, start=day, end=day + "T23:59:59", limit=api_service.MAX_LIMIT)["items"]
    open_tasks = [t for t in api_service.list_tasks(conn, limit=api_service.MAX_LIMIT)["items"] if t.get("status") not in ("done", "archived")]
    due = [t | {"late": (t["due_at"] or "")[:10] < day} for t in open_tasks if t.get("due_at") and t["due_at"][:10] < after]
    listed = {t["uid"] for t in due}
    doing = [t for t in open_tasks if t.get("status") == "in_progress" and t["uid"] not in listed]
    out: dict[str, Any] = {"day": day, "weekday": date.fromisoformat(day).strftime("%A"), "events": events, "tasks_due": due, "tasks_in_progress": doing,
                           "habits": api_habits.list_habits(conn)["items"] if day == clock.today().isoformat() else [],
                           "time_allocations": api_calendar.list_allocations(conn, day)["items"]}
    if modules.is_enabled("university") and access_tokens.has_scope(token or {"scopes": "read"}, "read:university"):
        out["academic_next"] = api_service.university_next(conn)
    return out


def allocations(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    return api_calendar.list_allocations(conn, _day(a.get("start")), _day(a.get("end")) if a.get("end") else "")


# ---- Plack ----

def _plack_on() -> None:
    if not modules.is_enabled("library"):
        raise EditError("not_found", "Plack is switched off on this server.")


def book_marks(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import api_media

    _plack_on()
    return _guard(lambda: api_media.reading(conn, a["uid"]))


def collections(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import api_media, plack_collections

    _plack_on()
    items = api_media.catalogue(conn)["items"]
    titles = {i["uid"]: i.get("title") or "" for i in items}
    return {"items": [{"uid": c["uid"], "name": c["name"], "description": c["description"], "smart": bool(c["rules"]), "count": len(c["entries"]),
                       "items": [{"uid": u, "title": titles.get(u, "")} for u in c["entries"][:200]]}
                      for c in plack_collections.listing(conn, items)]}


def add_to_collection(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_collections

    _plack_on()
    return _guard(lambda: plack_collections.add(conn, a["collection_uid"], [str(u) for u in a["item_uids"]]))


def plack_details(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_web

    _plack_on()
    return _guard(lambda: plack_web.edit(conn, a["uid"], {k: v for k, v in a.items() if k != "uid"}))


def plack_many_genres(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return _guard(lambda: plack_care.set_genres(conn, a.get("items") or []))


def plack_genre_list(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_genres

    _plack_on()
    return {"genres": plack_genres.genre_list(conn)}


def note_on_item(conn: sqlite3.Connection, a: dict[str, Any], token: dict[str, Any]) -> dict[str, Any]:
    """A new note about one Plack item, with the item in its bibliography (as Plack's own New note), and the AI's Markdown as its body."""
    from . import api_write, db, notes_files, tags

    _plack_on()
    c = db_citation(conn, a["uid"])
    space = c.get("space") or ""
    tag = a.get("tag") if a.get("tag") is not None else (space if space and tags.get_tag(conn, space) else "")
    made = api_write.create_note(conn, title=a.get("title") or f"Notes on {c['title']}", tag=tag, markdown=a.get("markdown") or "",
                                 source="mcp", token_uid=(token or {}).get("uid", ""))
    db.attach_notebook_citation(conn, made["uid"], a["uid"])
    conn.commit()
    if notes_files.ACTIVE:
        notes_files.sync_if_changed(conn)
    return made | {"item": {"uid": a["uid"], "title": c["title"]}}


def db_citation(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    from . import db

    c = db.get_citation_raw(conn, uid)
    if c is None:
        raise EditError("not_found", f"No Plack item with uid {uid}")
    return c


def plack_listing(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    """list_plack: api_service's page with what organising needs beside each item."""
    from . import db, plack_care

    page = api_service.list_citations(conn, **a)
    lacking = {m["uid"]: m["lacks"] for m in plack_care.missing(conn)}
    member: dict[str, list[str]] = {}
    for c in db.plack_collections(conn):
        for u in c["entries"]:
            member.setdefault(u, []).append(c["name"])
    for item in page["items"]:
        raw = db.get_citation_raw(conn, item["uid"]) or {}
        item |= {"series": raw.get("series") or "", "genres": raw.get("genres") or [], "collections": member.get(item["uid"], []),
                 "has_file": not item.get("cited_work"), "lacks": lacking.get(item["uid"], [])}
    return page


def save_collection(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_collections

    _plack_on()
    body = {k: a[k] for k in ("name", "description", "icon", "rules", "entries") if k in a}
    return _guard(lambda: plack_collections.save(conn, body, a.get("uid") or ""))


def care(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    """What Plack's Library care sees: counts, what each item lacks, authors spelled more than one way, items that look doubled,
    found details waiting in Review, and the last changes with their Undo."""
    from . import plack_care

    _plack_on()
    view = plack_care.overview(conn)
    return {k: view[k] for k in ("total", "complete", "without_cover", "without_genres", "duplicates")} | {
        "lacking": plack_care.missing(conn)[:300],
        "authors_spelled_differently": [{"key": p["key"], "names": p["names"], "sure": p["sure"]} for p in view["proposals"] if p["kind"] == "authors"],
        "look_doubled": [{"key": p["key"], "items": p["entries"]} for p in view["proposals"] if p["kind"] == "duplicate"],
        "files": view["files"], "skipped": view["skipped"], "run": view["job"],
        "waiting_in_review": sum(1 for p in view["proposals"] if p["kind"] == "details"),
        "changes": [{"uid": c["uid"], "summary": c.get("summary", ""), "at": c.get("at", ""), "undone": bool(c.get("undone_at"))}
                    for c in plack_care.history(conn)[:20]]}


def care_files(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return {"items": plack_care.files(conn)}


def care_add_books(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return plack_care.add_unlisted(conn)


def care_tidy(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return _guard(lambda: plack_care.tidy_folders(conn, [str(u) for u in a["books"]]))


def care_run(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    uids = [str(u) for u in a["item_uids"]] if a.get("item_uids") else None
    return _guard(lambda: plack_care.start(_settings().db_path, uids))


def care_skip(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return plack_care.skip(conn, [str(k) for k in a.get("keys") or []], a.get("skip") is not False)


def look_up(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    uids = [str(u) for u in a["item_uids"]]
    found = _guard(lambda: plack_care.find(conn, uids))
    if a.get("genres_from_keywords"):
        plack_care.suggest_genres(conn, uids)
    return found


def review_list(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return {"items": [p for p in plack_care.overview(conn)["proposals"] if p["kind"] == "details"]}


def accept(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    picks = a.get("picks") or []
    if not all(isinstance(p, dict) and isinstance(p.get("uid"), str) for p in picks):
        raise EditError("invalid", "picks is a list of {uid, fields}")
    done = _guard(lambda: plack_care.apply(conn, picks))
    if a.get("dismiss"):
        plack_care.dismiss(conn, [str(u) for u in a["dismiss"]])
    return done


def merge_authors(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return _guard(lambda: plack_care.merge_authors(conn, a["names"], a["into"]))


def care_undo(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import plack_care

    _plack_on()
    return {"undone": _guard(lambda: plack_care.undo(conn, a["change_uid"]))}


# ---- Finance, more ----

def add_account(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    return api_finance.add_account(conn, a | {"uid": str(uuid.uuid4())})


def year_insights(conn: sqlite3.Connection, a: dict[str, Any]) -> dict[str, Any]:
    from . import finance_pages

    api_finance._on()
    year = a.get("year") or clock.today().year
    if not 1900 <= year <= 2200:
        raise EditError("invalid", "year is a year such as 2026")
    data = finance_pages.insights(conn, year, str(a.get("currency") or ""), clock.today())
    return {k: v for k, v in data.items() if not str(k).endswith("_url")}


# ---- Backups and the server ----

def _settings() -> Any:
    from .mcp_server import SETTINGS

    found = SETTINGS.get()
    if found is None:
        from .config import load_settings

        found = load_settings()
    return found


def backups(conn: sqlite3.Connection, _a: dict[str, Any]) -> dict[str, Any]:
    """What Settings > Backups says, read only: the newest database backups, the snapshots in each place, the last restore check and
    second-disk copy, and what is wrong now. Starting or restoring a backup is not offered here."""
    from . import auto_backups, backup_watch

    backup_dir = _settings().backup_dir
    kept = auto_backups.list_backups(backup_dir)
    watch = backup_watch.status(backup_dir)
    return {"newest": [{"day": b["day"], "time": b["time"], "kind": b["label"], "size": b["size_label"]} for b in kept[:5]], "count": len(kept),
            "snapshots": {"installed": watch["restic"]["installed"], "set_up": watch["restic"]["set_up"],
                          "places": [{k: v for k, v in r.items() if k not in ("repo", "path")} for r in watch["restic"]["repos"]],
                          "password_written_down": watch["restic"]["written_down"]},
            "restore_check": watch["rehearsal"], "second_disk": {"set_up": bool(watch["disk"]), "last_copy": watch["copy"]},
            "problems": [{"title": w["title"], "detail": w["body"]} for w in watch["warnings"]], "running": watch["running"]}


def server(conn: sqlite3.Connection, token: dict[str, Any]) -> dict[str, Any]:
    from . import release
    from .mcp_server import visible_tools

    held = (token or {}).get("scopes") or ""
    return {"name": "Curodav", "version": release.VERSION, "title": getattr(release, "TITLE", ""),
            "apps_on": [{"key": m.key, "title": m.title} for m in modules.MODULES.values() if modules.is_enabled(m.key)],
            "scopes": [s for s in access_tokens.SCOPES if access_tokens.has_scope(token or {"scopes": "read"}, s)] if held else [],
            "tools": len(visible_tools(token)), "today": clock.today().isoformat(),
            "rules": ["Nothing is deleted through these tools (notes, entries, tasks, events, sources, transactions, items).",
                      "Nothing is ever shared with people without an account."]}


def tools(Tool: type, s: Callable[..., dict[str, Any]]) -> list[Any]:  # noqa: N803 (the dataclass is passed in)
    """The tool list; `Tool` and the string helper come from mcp_server, which imports this module."""
    arr = lambda what: {"type": "array", "items": {"type": "string"}, "description": what}  # noqa: E731
    num = lambda what: {"type": "integer", "description": what}  # noqa: E731
    flag = lambda what: {"type": "boolean", "description": what}  # noqa: E731
    run = lambda fn: (lambda c, a, _t: fn(c, a))  # noqa: E731
    return [
        Tool("server_info", "About this Curodav", "The server's version, which apps are on, what this connection may read and change, and today's date.",
             {}, (), lambda c, _a, t: server(c, t), scope="read"),
        Tool("today", "Today at a glance",
             "One day as a secretary sees it: its events, the open tasks due by then (late ones marked), tasks in progress, habits (today only), "
             "time allocations (Work, Leisure, Sleep, Transport) and, with Academic, the next class and exam. Start here for what is on.",
             {"day": s("YYYY-MM-DD; today when left out.")}, (), lambda c, a, t: today(c, a, t), scope="read:calendar"),
        Tool("list_time_allocations", "List time allocations",
             "Time set aside on each day from start to end (at most 42 days): Work, Leisure, Sleep or Transport, from weekly rules or made by hand, "
             "with the aim and the tasks of Work and Leisure time. Not events and not tasks.",
             {"start": s("YYYY-MM-DD; today when left out."), "end": s("YYYY-MM-DD; start when left out.")}, (), run(allocations), scope="read:calendar"),
        Tool("add_time_allocation", "Set time aside",
             "Sets time aside on one day: kind work, leisure, sleep or transport, start and end HH:MM, and for work and leisure an aim and task uids. "
             "It takes its hours out of a weekly rule's time that day. Allocations cannot be deleted here.",
             {"kind": s("work, leisure, sleep or transport."), "day": s("YYYY-MM-DD."), "start": s("HH:MM."), "end": s("HH:MM, after start."),
              "aim": s("What the time is for (work and leisure)."), "tasks": arr("Task uids to do in it (work and leisure).")},
             ("kind", "day", "start", "end"), run(lambda c, a: api_calendar.add_allocation(c, a)), scope="write:calendar"),
        Tool("backup_status", "Backup status",
             "Read only: the newest database backups, the snapshots in each place with their last run, the last restore check, the second disk's "
             "last copy, and any problem now. Backups cannot be started or restored here.", {}, (), run(backups), scope="read"),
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
              "to_amount": num("For a transfer between currencies: what arrives, in the other account's minor units."),
              "description": s("What it was."), "tags": arr("Existing tag names.")}, ("date", "type", "amount", "account_uid"),
             run(save_transaction), scope="write:finance"),
        Tool("add_finance_account", "Add a money account",
             "Adds an account to Finance. type: cash, bank, savings or credit_card; currency a code such as RON or EUR (the default one when left out); "
             "opening_balance in minor units, below zero for a debt; opening_date YYYY-MM-DD (today when left out). Accounts cannot be deleted here.",
             {"name": s("The account's name."), "type": s("cash, bank, savings or credit_card."), "currency": s("A currency code."),
              "abbreviation": s("A short name."), "opening_balance": num("Minor units (12.50 is 1250)."), "opening_date": s("YYYY-MM-DD.")},
             ("name", "type"), run(add_account), scope="write:finance"),
        Tool("set_spending_limit", "Set a monthly limit",
             "Sets how much may be spent on one tag in a month, in one currency (the default one when left out); amount in minor units. "
             "A limit already there is changed.",
             {"tag": s("An existing tag name."), "amount": num("Minor units, above zero."), "currency": s("A currency code.")}, ("tag", "amount"),
             run(lambda c, a: api_finance.set_limit(c, a)), scope="write:finance"),
        Tool("finance_year", "A year of money",
             "Finance Insights for one year in one currency: income, spending, net and savings per month, and spending per tag with its share and limit.",
             {"year": num("The year; this one when left out."), "currency": s("A currency code; the default one when left out.")}, (),
             run(year_insights), scope="read:finance"),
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
             {"playlist_uid": s("The playlist."), "song_ids": {"type": "array", "items": {"type": ["string", "integer"]}, "description": "Song ids."}},
             ("playlist_uid", "song_ids"), run(add_to_playlist), scope="write:media"),
        Tool("new_playlist", "Make a playlist", "Makes an ordinary playlist with a name, an optional description and songs (ids from search or list_playlists).",
             {"name": s("The playlist's name."), "description": s("A few words on it."),
              "song_ids": {"type": "array", "items": {"type": ["string", "integer"]}, "description": "Song ids, in order."}}, ("name",),
             run(new_playlist), scope="write:media"),
        Tool("book_highlights", "A book's highlights and bookmarks",
             "The highlights (quote, note, colour, chapter) and bookmarks the user made reading one Plack item, and where reading stopped. "
             "Useful for turning highlights into notes with create_note or edit_note.",
             {"uid": s("The Plack item's uid, from list_plack.")}, ("uid",), run(book_marks), scope="read:media"),
        Tool("plack_edit_details", "Edit a Plack item's details",
             "Changes the details Plack shows for one item, as its details panel does: title, authors (names such as \"Ursula K. Le Guin\" or {family, given}), "
             "year, series, volume, publisher, isbn, summary, keywords, genres (up to three from plack_genres), started_on and finished_on (YYYY-MM-DD or empty). "
             "Only the details given change; a book's folder follows. Answers the item as the panel shows it.",
             {"uid": s("The Plack item's uid."), "title": s("Title."), "authors": {"type": "array", "items": {"type": ["string", "object"]}, "description": "Authors."},
              "year": s("Year."), "series": s("Series."), "volume": s("Volume or number in the series."), "publisher": s("Publisher."), "isbn": s("ISBN."),
              "summary": s("A summary."), "keywords": arr("Keywords."), "genres": arr("Up to three genres from plack_genres."),
              "started_on": s("YYYY-MM-DD or empty."), "finished_on": s("YYYY-MM-DD or empty.")}, ("uid",), run(plack_details), scope="write:media"),
        Tool("plack_set_genres", "Set genres on many Plack items",
             "Sets the genres of many Plack items in one call (up to 500): each item's list (up to three from plack_genres) replaces its genres, "
             "an empty list leaves it with none. One Undo for the whole call (plack_undo with change_uid). Items the user locked with "
             "\"Keep my own details\" are left alone. Answers only counts: changed, already_so, locked uids and failed [{uid, why}], never the items, "
             "so prefer it to plack_edit_details whenever more than one item's genres change.",
             {"items": {"type": "array", "description": "The items and their genres.",
                        "items": {"type": "object", "properties": {"uid": s("The Plack item's uid, from list_plack."),
                                                                   "genres": arr("Up to three genres from plack_genres.")},
                                  "required": ["uid", "genres"]}}},
             ("items",), run(plack_many_genres), scope="write:media"),
        Tool("plack_genres", "List Plack genres", "The genres a Plack item can have (the user's list).", {}, (), run(plack_genre_list), scope="read:media"),
        Tool("note_on_plack_item", "Write a note on a Plack item",
             "Makes a new note about one Plack item (\"Notes on <title>\" unless title is given), with the item in the note's bibliography and in its "
             "space's tag, and markdown as its body. Quote with a footnote citing it: [^1] in the text and [^1]: [@uid, page] (see edit_note). "
             "Read the book with book_contents, search_book and read_book first; add to the note later with edit_note.",
             {"uid": s("The Plack item's uid."), "title": s("The note's title."), "markdown": s("The body as Markdown."),
              "tag": s("An existing tag name; the item's space when left out, empty for none.")}, ("uid",),
             lambda c, a, t: note_on_item(c, a, t), scope="write:notes"),
        Tool("save_plack_collection", "Make or change a collection",
             "Makes a Plack collection (no uid) or changes the one with uid: name, description, an icon name, and either entries (a hand-picked "
             "list of item uids, in order, replacing the whole list; the items themselves always stay in Plack) or rules that fill it by themselves: {view: books|comics|shows, genre, status, "
             "author, year_from, year_to, order, limit}. rules {} makes it hand-picked again. Collections cannot be deleted here.",
             {"uid": s("The collection to change."), "name": s("Its name."), "description": s("A few words."), "icon": s("An icon name such as book-open."),
              "entries": arr("Item uids, in order (hand-picked only)."), "rules": {"type": "object", "description": "Rules for a smart collection."}},
             (), run(save_collection), scope="write:media"),
        Tool("plack_care", "Plack's library care",
             "What needs care in Plack, as its Library care page shows: what each item lacks (author, year, cover, genres), author names spelled "
             "more than one way, items that look doubled, how many found details wait in Review, and the last care changes with their uids for "
             "plack_undo. Start here to tidy the library.", {}, (), run(care), scope="read:media"),
        Tool("plack_files", "Plack's book files",
             "Book files beside the items: new (a book with no item yet), gone (an item whose book file is missing) and moved (a folder not named "
             "Author/Title after the item's details), each with its book id.", {}, (), run(care_files), scope="read:media"),
        Tool("plack_add_new_books", "Add the new books", "Gives every book file that has no item yet its own item, in the background (as Settings does).",
             {}, (), run(care_add_books), scope="write:media"),
        Tool("plack_tidy_folders", "Name book folders after their details",
             "Moves the picked books (book ids from plack_files, kind moved) to the Author/Title folder their details give, as one care change with one Undo. "
             "Nothing is deleted.", {"books": arr("Book ids.")}, ("books",), run(care_tidy), scope="write:media"),
        Tool("plack_care_run", "Run Library care",
             "Starts Library care in the background, on the whole library or only on item_uids: sure matches from the online sources are written as one "
             "change with one Undo, unsure ones wait in Review. Progress and Stop are in the bell; plack_care shows the run.",
             {"item_uids": arr("Only these items; the whole library when left out.")}, (), run(care_run), scope="write:media"),
        Tool("plack_skip", "Skip a care proposal",
             "Hides proposals from plack_care (their keys: authors spelled differently, items that look doubled, or details:<uid>) until shown again; "
             "skip false with no keys shows every skipped one again.",
             {"keys": arr("Proposal keys."), "skip": flag("true (default) hides, false shows again.")}, (), run(care_skip), scope="write:media"),
        Tool("plack_look_up", "Look items up online",
             "Looks up to 25 items in the online sources Plack uses (Open Library, AniList, TMDB...) and keeps what would fill their empty details "
             "in Review; nothing is written yet. genres_from_keywords also proposes genres from the items' keywords. Then plack_review and plack_accept.",
             {"item_uids": arr("Item uids, at most 25."), "genres_from_keywords": flag("Also propose genres from keywords.")}, ("item_uids",),
             run(look_up), scope="write:media"),
        Tool("plack_review", "Found details waiting", "The details found online that wait in Review: per item, what the source matched, why, the "
             "proposed fields and what the item has now.", {}, (), run(review_list), scope="read:media"),
        Tool("plack_accept", "Accept found details",
             "Writes the picked proposals from plack_review ({uid, fields: [names]}), only into details still empty, as one care change with one Undo; "
             "dismiss lets other items' proposals go. To set a detail to something else, use plack_edit_details.",
             {"picks": {"type": "array", "items": {"type": "object"}, "description": "Each {uid, fields: [field names]}."}, "dismiss": arr("Item uids whose proposals go.")},
             ("picks",), run(accept), scope="write:media"),
        Tool("plack_merge_authors", "Merge author names",
             "Makes every item that names one of names name into instead (such as 'Hobsbawm, E.' and 'E. J. Hobsbawm' into 'Eric Hobsbawm'): one care change with one Undo.",
             {"names": arr("The spellings to replace."), "into": s("The name to keep.")}, ("names", "into"), run(merge_authors), scope="write:media"),
        Tool("plack_undo", "Undo a care change", "Undoes one Plack care change (uid from plack_care's changes): merged authors or accepted details go back.",
             {"change_uid": s("The change's uid.")}, ("change_uid",), run(care_undo), scope="write:media"),
        Tool("list_plack_collections", "List Plack collections", "Plack's collections, hand-picked and smart (filled by rules), with their items.", {}, (),
             run(collections), scope="read:media"),
        Tool("add_to_plack_collection", "Add to a collection",
             "Puts Plack items at the end of a hand-picked collection; items already there stay where they are. Smart collections fill themselves.",
             {"collection_uid": s("The collection."), "item_uids": arr("Plack item uids.")}, ("collection_uid", "item_uids"),
             run(add_to_collection), scope="write:media"),
        Tool("list_folder", "List a folder", "The files and folders in one folder of the file tree; the root when path is left out.",
             {"path": s("A folder path such as Home/Projects.")}, (), run(folder), scope="read:files"),
        Tool("read_text_file", "Read a text file", f"The text of one Markdown, text, CSV, JSON or similar file (up to {MAX_TEXT_FILE // 1000} KB).",
             {"path": s("The file's path.")}, ("path",), run(read_file), scope="read:files"),
        Tool("list_pictures", "List pictures", "Pictures, newest first: title, size, colour and tags (no image data).",
             {"q": s("Words in the title, description or tags."), "album": s("An album uid."), "cursor": s("The `next` value of the previous page."),
              "limit": num("Page size, up to 100.")}, (), run(pictures), scope="read:images"),
        Tool("list_picture_albums", "List picture albums", "The picture albums with their count.", {}, (), run(albums), scope="read:images"),
    ]
