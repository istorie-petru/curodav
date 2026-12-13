"""The Explorer page: folder tree, item list and information pane over notes and library entries (features/explorer.md)."""

from __future__ import annotations
from .. import i18n

from pathlib import PurePath
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from .. import files_tree, art, db, explorer, explorer_apps, explorer_new, explorer_books, explorer_feeds, explorer_files, explorer_music, explorer_pictures, library_edit, media, modules, tags
from ..deps import get_db, respond, templates, validation_response

router = APIRouter(prefix="/explorer", tags=["explorer"])


APP_FOLDERS = ("contacts", "finance", "vault", "music", "files", "feeds")
# An app's folder from before the apps had their own pages again (sidebar_apps.py) opens that page.
APP_PAGES = {"notebook": "/notebook", "journal": "/notebook?view=journal", "templates": "/notebook?view=templates", "terms": "/notebook?view=terms",
             "pinned": "/notebook?view=pinned", "recent": "/notebook?view=recent", "library": "/library", "contacts": "/contacts",
             "finance": "/finance/transactions", "vault": "/accounts", "feeds": "/feeds", "feeds:sources": "/feeds", "feeds:links": "/feeds?show=links",
             "music": "/sound", "pictures": "/pineart"}


def _subfolders(conn, tree: dict, folder: str, space: str, tag: str, kind: str, q: str = "") -> list[dict]:
    """The folders inside the current one, listed before its items: spaces at the top, a space's tags and library kinds, and the
    children of the Notebook and application folders. A folder that can take dropped items carries where they go."""
    def fold(name, href, count, icon="folder", color="", drop_space="", drop_tag=""):
        return {"name": name, "href": href, "count": count or 0, "icon": icon, "color": color, "drop_space": drop_space, "drop_tag": drop_tag}

    if folder == "files" or folder.startswith("files:"):
        return [f for f in explorer_files.subfolders(conn, folder) if q.lower() in f["name"].lower()]
    if folder.startswith("music"):
        return [f for f in explorer_music.subfolders(conn, folder) if q.lower() in (f["name"] + " " + f["sub"]).lower()]
    if q:
        return []
    if folder:
        top = folder.split(":")[0]
        if ":" in folder and top != "terms":
            return []
        for group in ("apps", "notebook"):
            for node in tree.get(group, []):
                if node["key"] == folder:
                    return [fold(c["name"], "/explorer?" + urlencode({"folder": c["key"]}), c.get("count") if isinstance(c.get("count"), int) else 0, c.get("icon") or "folder")
                            for c in node.get("children", [])]
        return []
    if not space:
        return ([fold(f["name"], "/explorer?" + urlencode({"folder": f["key"]}), f["count"] if isinstance(f.get("count"), int) else 0, f["icon"])
                   for f in tree.get("apps", [])])
    if tag or kind:
        return []
    node = next((s for s in tree["spaces"] if s["key"] == space), None)
    if node is None:
        return []
    return ([fold(t["name"], "/explorer?" + urlencode({"space": space, "tag": t["name"]}), t["count"], "folder", t["color"] or "gray", space, t["name"]) for t in node["tags"]]
            + [fold(k["name"], "/explorer?" + urlencode({"space": space, "kind": k["key"]}), k["count"], k["icon"]) for k in node["kinds"]])


def _grouping(folder: str, group: str) -> str:
    app = folder.split(":")[0]
    choices = dict(explorer_apps.GROUPINGS.get(app, ()))
    if not choices:
        return ""
    return group if group in choices else ("letter" if app == "contacts" else "type")


def _groups(conn, folder: str, listing: list, group: str) -> list:
    mode = _grouping(folder, group)
    if not mode:
        return [{"name": "", "rows": listing, "total": ""}]
    currency = ""
    if folder.startswith("finance"):
        accounts = explorer_apps.finance.list_accounts(conn)
        uid = folder[len("finance:acct:"):] if folder.startswith("finance:acct:") else ""
        currency = next((a["currency"] for a in accounts if a["uid"] == uid), accounts[0]["currency"] if accounts else "")
    return explorer_apps.group(listing, folder.split(":")[0], mode, currency)


def _vault_token(request: Request) -> str | None:
    from .. import vault_session

    return request.cookies.get(vault_session.COOKIE)


def _special_path(folder: str, title: str, names: dict | None = None) -> list[dict[str, str]]:
    if folder == "spaces":
        return [{"name": "Spaces", "href": ""}]
    path = [] if explorer_files.in_application(folder) else [{"name": "/", "href": "/explorer"}]  # an application's view starts at the application
    if folder.startswith("library:type:"):
        path.append({"name": i18n.N_("Library"), "href": "/explorer?folder=library"})
    if ":" in folder and not folder.startswith("library:type:"):
        top = folder.split(":")[0]
        path.append({"name": (names or {}).get(top, top.capitalize()), "href": "/explorer?folder=" + top})
        if folder.startswith("notebook:tag:"):
            space_key = folder[len("notebook:tag:"):].partition("|")[0]
            path.append({"name": (names or {}).get("notebook:space:" + space_key, space_key), "href": "/explorer?" + urlencode({"folder": "notebook:space:" + space_key})})
    return path + [{"name": title, "href": ""}]


@router.get("")
def explorer_page(request: Request, space: str = "", tag: str = "", kind: str = "", folder: str = "", sub: str = "1", view: str = "", sort: str = "",
                  q: str = "", limit: int = explorer.PAGE, type: list[str] = Query([]), status: list[str] = Query([]), author: list[str] = Query([]),
                  source: list[str] = Query([]), month: str = "", group: str = "", ctag: list[str] = Query([]), missing: list[str] = Query([]),
                  sensitive: str = "", opened: str = "", offset: int = 0, conn=Depends(get_db)):
    if not request.url.query and not opened:
        folder = "files"  # the explorer opens in the root folder
    folder = "files" if folder == "root" else folder
    if folder == "files:Applications" or folder.startswith("files:Applications/"):
        return RedirectResponse("/explorer?folder=files", status_code=303)  # the applications open from the sidebar now
    if folder in APP_PAGES and set(request.query_params) == {"folder"}:
        return RedirectResponse(APP_PAGES[folder], status_code=303)  # the apps have their own pages again, outside the explorer
    if folder == "files" or folder.startswith("files:"):
        files_tree.kick(conn)  # a change in the data reaches the folders in the background; this page does not wait for it
    include_sub = sub != "0"
    file_hits = explorer_files.search(conn, folder, q.strip()) if (folder == "files" or folder.startswith("files:")) and q.strip() else None
    table_type = explorer_books.table_type(folder, kind) if modules.is_enabled("library") and not tag else ""
    book_table = bool(table_type)
    pictures = folder == explorer_pictures.FOLDER and modules.is_enabled("library")
    sort = sort if sort in dict(explorer.SORTS) else ""  # empty: the folder's own order (Modified for notes and entries)
    view_key = "explorer_view:" + (folder or f"{space}|{tag}|{kind}")
    if view in ("list", "grid"):
        if db.get_app_meta(conn, view_key) != view:
            db.set_app_meta(conn, view_key, view)  # each folder remembers its own view
    else:
        view = db.get_app_meta(conn, view_key) or ""
    page = explorer_books.PAGE if book_table else explorer_pictures.PAGE if pictures else explorer.PAGE
    # The list comes in pages while it scrolls (static/explorer.js): `offset` asks for the rows after the ones shown, up to `limit`.
    offset = max(0, offset)
    limit = offset + page if offset else max(page, min(limit, library_edit.MOST if book_table or pictures else 1000))
    is_files = folder == "files" or folder.startswith("files:")
    windowed = is_files and file_hits is None and not sort  # a folder of files reads only the rows of the page
    token = _vault_token(request)
    app_extra: dict = {}
    books: dict = {}
    if book_table:
        books = explorer_books.listing(conn, table_type, space, q, sort, [s for s in status if s], [m for m in missing if m in dict(library_edit.MISSING)], limit, [t for t in type if t])
        listing, total = books["items"], books["total"]
    elif pictures:
        space = tag = kind = ""
        listing, total = explorer_pictures.listing(conn, q, sensitive == "1", limit)
    elif windowed:
        space = tag = kind = ""
        window_folders, listing, total = explorer_files.window(conn, folder, offset, limit)
    elif folder and folder.split(":")[0] in APP_FOLDERS:
        space = tag = kind = ""
        found, app_extra = explorer_apps.items(conn, folder, token, month)
        if file_hits is not None:
            found = file_hits[0]  # a search in a folder of files looks in every folder below it
        if folder.startswith("contacts"):
            app_extra["tag_items"] = [{"value": t, "name": t} for t in sorted({t for i in found for t in i["tags"]}, key=str.lower)]
            wanted = {t for t in ctag if t}
            if wanted:
                found = [i for i in found if wanted & set(i["tags"])]
        needle = "" if file_hits is not None else q.strip()  # the file search has matched already
        if sort or folder.startswith("contacts"):
            found = explorer._page(found, needle, sort or "title", 0, 100000)[0]
        else:  # albums keep their track order, files their names, ledgers their dates
            found = [i for i in found if needle.lower() in (i["title"] + " " + i["sub"]).lower()]
        listing, total = found[:limit], len(found)
    elif folder:
        space = tag = kind = ""
        found = explorer.special_items(conn, folder, q.strip(), sort or "updated")
        listing, total = found[:limit], len(found)
    else:
        listing, total = explorer.items(conn, space, tag, kind, include_sub, q.strip(), sort or "updated", 0, limit, [t for t in type if t], [s for s in status if s],
                                        [a for a in author if a], [s for s in source if s])
    if offset and not windowed:
        listing = listing[offset:]  # the rows already shown are left out of a later page
    if folder != "files" and not book_table:
        files_held = explorer_books.readable(conn)
        for i in listing:
            if i.get("type") == "entry":
                i["read"] = explorer_books.read_url(files_held, i["uid"])
    if pictures:
        view = "grid"
    elif book_table and view not in ("list", "grid"):
        view = "list"
    view = view if view in ("list", "grid") else ("grid" if kind or folder == "music:albums" or folder.startswith(("music:artist:", "music:genre:")) else "list")
    tree = explorer.tree(conn)
    tree["apps"] = tree["apps"] + explorer_apps.tree(conn, token)
    space_name = next((s["name"] for s in tree["spaces"] if s["key"] == space), space)
    if folder.startswith("notebook:tag:"):
        tree_tag = folder.partition("|")[2]
    else:
        tree_tag = ""
    special = {f["key"]: f["name"] for f in tree["special"]} | {f["key"]: f["name"] for f in tree["notebook"]} | {f["key"]: f["name"] for f in tree["library"]} | {
        f["key"]: f["name"] for f in tree["apps"]} | {c["key"]: c["name"] for f in tree["apps"] for c in f["children"]} | {
        c["key"]: c["name"] for f in tree["notebook"] for c in f["children"]}
    special |= {"spaces": "Spaces", "pictures": "Pictures"}
    title = (explorer_files.title(folder, conn) if is_files else explorer_music.title(folder, conn) if folder.startswith("music") else special.get(folder)) or tree_tag or tag or (kind and next((k["name"] for s in tree["spaces"] for k in s["kinds"] if k["key"] == kind), kind)) or (
        "Unfiled" if space == explorer.UNFILED else space_name) or "Files"
    tree_current = explorer_files._rel(folder) if is_files else None  # where the page is in the file tree, for the sidebar
    app_tab = explorer_files.app_tab(folder)
    tree["disk"] = explorer_files.tree_nodes(conn, "", tree_current or "", 1) if not app_tab else []
    # A folder of files counts its folders as items too; a search counts what it found. A later page of a list holds rows only.
    vault_open = any(f["key"] == "vault" and not f.get("locked") for f in tree["apps"])
    if windowed:
        shown_folders = explorer_new.for_rows(window_folders, vault_open)
        count_all = total
        shown = offset + len(shown_folders) + len(listing)
    else:
        shown_folders = [] if book_table or pictures or offset else explorer_new.for_rows(
            file_hits[1] if file_hits is not None else _subfolders(conn, tree, folder, space, tag, kind, q.strip()), vault_open)
        count_all = total + (len(shown_folders) if is_files else 0)
        shown = offset + len(listing)
    return templates.TemplateResponse("explorer.html", {
        "tree_current": tree_current, "tree_open": tree_current is not None, "opened": opened,
        "request": request, "active_tab": app_tab or "explorer", "tree": tree, "items": listing, "total": total, "space": space, "tag": tag, "kind": kind, "folder": folder, "types": [t for t in type if t], "statuses": [s for s in status if s], "authors": [a for a in author if a], "sources": [s for s in source if s],
        "filters": {} if folder or book_table else explorer.filter_options(conn),  # the filter fields show only outside special folders
        "summary": _summary(conn, tree, space, kind, folder, title, count_all),
        "book_table": book_table, "book_columns": books.get("columns", {}), "book_types": ([(k, n) for k, n in db.type_options(conn, db.CITATION_TYPES)] if table_type == explorer_books.ALL else []), "book_type_filter": [t for t in type if t], "pictures": pictures, "sensitive": sensitive == "1", "missing": [m for m in missing if m],
        "book_missing": [(key, label, books["counts"][key]) for key, label in library_edit.MISSING] if book_table else [],
        "book_statuses": [("none", "No status")] + [(k, media.status_label(k, "read")) for k in media.STATUS_KEYS], "book_sorts": explorer_books.SORTS,
        "sub": include_sub, "view": view, "sort": sort, "q": q, "folder_title": title, "has_more": shown < total, "offset": offset,
        "more_href": _more_href(request, folder, shown + page),
        "subfolders": shown_folders, "count_all": count_all,
        "app": app_extra, "ctags": [t for t in ctag if t], "group": _grouping(folder, group),
        "groupings": explorer_apps.GROUPINGS.get(folder.split(":")[0], ()),
        "groups": _groups(conn, folder, listing, group), "apps_on": {"finance": explorer_apps.modules.is_enabled("finance"), "accounts": explorer_apps.modules.is_enabled("accounts")},
        "vault_open": any(f["key"] == "vault" and not f.get("locked") for f in tree["apps"]),
        "path": explorer_files.path_crumbs(folder, conn) if is_files else _special_path(folder, title, special) if folder else _path(space, space_name, tag, kind, title),
        "files_path": explorer_files._rel(folder) if is_files else ("Collections/Music" if folder.startswith("music") else "Collections/Pictures" if folder == "pictures" else ""),
        "files_writable": (is_files and explorer_files.accepts(explorer_files._rel(folder))) or folder.startswith("music") or folder == "pictures",
        "files_folders": is_files and explorer_files.custom_area(explorer_files._rel(folder)),
        "parent_href": "" if folder == "spaces" or folder in explorer_files.APP_FOLDERS else explorer_files.parent(folder) if is_files else explorer_music.parent(folder) if folder.startswith("music") else ("/explorer?" + urlencode({"folder": "notebook:space:" + folder[len("notebook:tag:"):].partition("|")[0]}) if folder.startswith("notebook:tag:")
                        else ("/explorer?folder=" + folder.split(":")[0]) if ":" in folder else "/explorer") if folder else _parent(space, tag, kind),
        "context_new": explorer_new.offers(folder, space, tag, kind, explorer_files._rel(folder) if is_files else "", is_files and explorer_files.writable(explorer_files._rel(folder)),
                                    any(f["key"] == "vault" and not f.get("locked") for f in tree["apps"]), is_files and explorer_files.custom_area(explorer_files._rel(folder)),
                                    tuple(explorer_files.templates(conn)) if is_files and explorer_files.writable(explorer_files._rel(folder)) else ()),
        "new_href": "/notebook/new" + ("?" + urlencode({"label": space} | ({"tag": tag} if tag else {})) if space and space != explorer.UNFILED else ""),
        "crumbs": [], "title": "Explorer"})


def _more_href(request: Request, folder: str, limit: int) -> str:
    """The address of the list's next page: the page's own query (folder, search, filters, sort) with the rows wanted; the page's
    script adds the offset of the rows it holds."""
    kept = [(k, v) for k, v in request.query_params.multi_items() if k not in ("folder", "limit", "offset", "opened")]
    return "/explorer?" + urlencode(([("folder", folder)] if folder else []) + kept + [("limit", str(limit))])


def _path(space: str, space_name: str, tag: str, kind: str, title: str) -> list[dict[str, str]]:
    """The address bar: / and Spaces then the space (or the root), then Library for a kind folder, then the folder itself; the last has no link."""
    path = [{"name": "Spaces", "href": "/explorer?folder=spaces"}] if space else [{"name": "/", "href": "/explorer"}]
    if space:
        path.append({"name": space_name, "href": "/explorer?" + urlencode({"space": space})})
    if kind:
        path.append({"name": i18n.N_("Library"), "href": path[-1]["href"]})
    if tag or kind:
        path.append({"name": title, "href": ""})
    path[-1] = {**path[-1], "href": ""}
    return path


def _parent(space: str, tag: str, kind: str) -> str:
    if tag or kind:
        return "/explorer?" + urlencode({"space": space}) if space else "/explorer"
    return "/explorer" if space else ""


def _info_context(conn, request: Request, type_: str, uid: str):
    if type_ == "binned":
        item = explorer_files.binned_item(conn, uid)
    elif type_ == "picture":
        item = explorer_pictures.info(conn, uid) if modules.is_enabled("library") else None
    else:
        item = explorer_apps.info(conn, type_, uid, _vault_token(request)) if type_ in ("contact", "txn", "vault", "track", "file", "feed", "link") else explorer.info(conn, type_, uid)
    if item is None:
        raise HTTPException(404, "Not found")
    path = ""
    if type_ == "file":
        # A file Curodav keeps from an item (a book card, a note, a contact) shows that item, not only its size and date.
        source, ref = item.get("ref") or ("", "")
        kind = {"entry": "entry", "entry-file": "entry", "book-file": "entry", "note": "note", "contact": "contact"}.get(source)
        rich = (explorer_apps.info(conn, kind, ref, None) if kind == "contact" else explorer.info(conn, kind, ref)) if kind else None
        if rich:
            item, type_, uid, path = rich, kind, ref, uid
    if type_ == "entry":
        item["read"] = explorer_books.read_url(explorer_books.readable(conn), uid)
    return {"request": request, "item": item, "file_path": path}


@router.get("/pictures/upload")
def upload_pictures_modal(request: Request):
    return templates.TemplateResponse("picture_upload_modal.html", {"request": request, "accept": ",".join(sorted({f".{ext}" for ext, _ in art.FORMATS.values()} | {".jpeg"}))})


@router.post("/pictures/upload")
async def upload_pictures(files: list[UploadFile] = File([]), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    problems, added = [], 0
    for f in files:
        if not f.filename:
            continue
        try:
            _, new = art.add(conn, await f.read(art.MAX_BYTES + 1), title=PurePath(f.filename).stem.replace("_", " "))
            added += 1 if new else 0
        except ValueError as exc:
            problems.append(f'"{f.filename}": {exc}')
    conn.commit()
    if problems and not added:
        return validation_response({"field": "files", "message": "; ".join(problems[:3])}, x_requested_with, "/explorer?folder=pictures")
    return respond(x_requested_with, "/explorer?folder=pictures", added=added)


@router.get("/pictures/{uid}/image")
def picture_image(uid: str, size: int = 0, conn=Depends(get_db)):
    headers = {"Cache-Control": "private, max-age=31536000"}
    try:
        if size:
            return FileResponse(art.thumbnail(conn, uid, size), headers=headers)
        path, mime = art.file_of(conn, uid)
    except KeyError:
        raise HTTPException(404, "Not found") from None
    return FileResponse(path, media_type=mime, headers=headers)


@router.get("/pictures/{uid}/view")
def picture_view(uid: str, request: Request, conn=Depends(get_db)):
    item = explorer_pictures.info(conn, uid)
    if item is None:
        raise HTTPException(404, "Not found")
    return templates.TemplateResponse("picture_view_modal.html", {"request": request, "item": item})


@router.get("/info")
def info_pane(request: Request, type: str = "", uid: str = "", conn=Depends(get_db)):
    return templates.TemplateResponse("_explorer_info.html", _info_context(conn, request, type, uid))


@router.post("/{type_}/{uid}/update-field")
async def update_field(type_: str, uid: str, request: Request, conn=Depends(get_db)):
    """In-place edit from the information pane, in the shape static/view_inline.js sends: {field, value}."""
    payload = await request.json()
    before = None
    try:
        if type_ == "picture":
            explorer_pictures.update_field(conn, uid, payload.get("field") or "", payload.get("value"))
        elif type_ == "entry" and payload.get("field") in library_edit.FIELDS and payload.get("field") != "cover":
            if db.get_citation_raw(conn, uid) is None:
                raise KeyError(uid)
            before = library_edit.apply(conn, {uid: {payload["field"]: payload.get("value") or ""}})
        elif type_ in ("feed", "link"):
            explorer_feeds.update_field(conn, type_, uid, payload.get("field") or "", payload.get("value"))
        elif type_ == "track":
            from .. import music

            music.write_tags(conn, int(uid) if uid.isdigit() else -1, {payload.get("field") or "": payload.get("value")})
        else:
            explorer.update_field(conn, type_, uid, payload.get("field") or "", payload.get("value"))
    except KeyError:
        return JSONResponse({"error": "not found"}, status_code=404)
    except (tags.SpaceConflict, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True} if before is None else {"ok": True, "before": before})


def _picked(payload) -> list[dict[str, str]]:
    return [{"type": str(p.get("type") or ""), "uid": str(p.get("uid") or "")} for p in (payload.get("items") or []) if isinstance(p, dict)][:500]


@router.post("/delete")
async def delete_items(request: Request, conn=Depends(get_db)):
    """Deletes the selected items. The page asks first."""
    payload = await request.json()
    picked = _picked(payload)
    refused: list[str] = []
    done = explorer.delete_items(conn, picked) + explorer_apps.delete(conn, picked, _vault_token(request), refused)
    return JSONResponse({"ok": True, "deleted": done, "reason": refused[0] if refused else ""})


@router.post("/move")
async def move_items(request: Request, conn=Depends(get_db)):
    """Drag and drop onto a folder: a tag folder retags notes (Ctrl keeps their other tags), a space folder moves notes and entries into that space."""
    payload = await request.json()
    try:
        picked = _picked(payload)
        moved = explorer.move_items(conn, picked, str(payload.get("space") or ""), str(payload.get("tag") or ""), bool(payload.get("keep")))
        if not payload.get("tag"):
            moved += explorer_apps.move(conn, picked, str(payload.get("space") or ""), _vault_token(request))
    except (tags.SpaceConflict, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "moved": moved})


@router.get("/tree.json")
def tree_branch(path: str = "", open: str = "", conn=Depends(get_db)):
    """The folders under one folder of the tree (the root: the volumes and the Bin), for static/explorer_tree.js; with `open`, the
    way down to that folder is filled in too."""
    rel = path.strip("/")
    if rel and explorer_files.resolve(conn, rel) is None:
        return JSONResponse({"nodes": []})
    return JSONResponse({"nodes": explorer_files.tree_nodes(conn, rel, open.strip("/"), 0 if rel else 1)})


def _summary(conn, tree, space: str, kind: str, folder: str, title: str, total: int) -> dict:
    icon = next((s["icon"] for s in tree["spaces"] if s["key"] == space), "folder") if space else "layers"
    summary = explorer.folder_summary(conn, title, icon, total, space, kind, folder)
    summary["agenda"] = None
    if space and space != explorer.UNFILED and not folder:
        from .notebook import _folder_agenda

        summary["agenda"] = _folder_agenda(conn, space)
    return summary


def legacy_page(path: str, params) -> str | None:
    """Where the old Notebook sub-pages open now: the Notebook page's views. Contacts, Finance, Accounts and the Library have their
    own pages again (sidebar_apps.py)."""
    def go(values: dict) -> str:
        pairs = [(k, v) for k, v in values.items() if v]
        return "/notebook" + ("?" + urlencode(pairs) if pairs else "")

    if path == "/notebook/folder":
        kind, name = params.get("kind", ""), params.get("name", "")
        if kind == "journal":
            return go({"view": "journal"})
        return go({"space": explorer.UNFILED if kind == "unfiled" or not name else name, "tag": params.get("tag", "")})
    if path == "/notebook/journal":
        return go({"view": "journal"})
    if path == "/notebook/templates":
        return go({"view": "templates"})
    if path == "/notebook/glossary":
        return go({"view": "terms", "q": params.get("q", "")})
    return None
