"""The Explorer page: folder tree, item list and information pane over notes and library entries (features/explorer.md)."""

from __future__ import annotations

from pathlib import PurePath
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .. import files_tree, art, db, explorer, explorer_apps, explorer_books, explorer_files, explorer_music, explorer_pictures, library_edit, media, modules, tags
from ..deps import get_db, respond, templates, validation_response

router = APIRouter(prefix="/explorer", tags=["explorer"])


APP_FOLDERS = ("contacts", "finance", "vault", "music", "files")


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


def _context_new(folder: str, space: str, tag: str, kind: str, files_path: str, files_writable: bool, vault_open: bool, files_folders: bool = False,
                 file_templates: tuple = ()) -> list[dict]:
    """What a right click on the folder's empty space offers to make, by what the folder holds; the header's + stays general."""
    from .. import modules

    top = folder.split(":")[0]
    note_params = {"label": space} | ({"tag": tag} if tag else {}) if space and space != explorer.UNFILED else {}
    note = {"href": "/notebook/new" + ("?" + urlencode(note_params) if note_params else ""), "label": "Note" + (" in " + (tag or space) if note_params else ""), "icon": "notebook"}
    entry = {"href": "/library/new" + ("?" + urlencode({"type": kind}) if kind else ""), "label": "Library entry", "icon": "library"}
    books = {"href": "/library/add-books", "label": "Add books", "icon": "book-open"}
    upload = {"href": "/explorer/files/upload?" + urlencode({"path": files_path}), "label": "Upload files", "icon": "upload"}
    if top == "music":
        return [{**upload, "href": "/explorer/files/upload?" + urlencode({"path": "Collections/Music"}), "label": "Upload songs"}]
    if files_path in ("Collections/Notes", "Collections/Books", "Collections/Contacts", "Collections/Pictures"):
        own = {"Collections/Notes": [note], "Collections/Books": [books], "Collections/Contacts": [{"href": "/contacts/new", "label": "Contact", "icon": "user-plus"}],
               "Collections/Pictures": [{"href": "/explorer/pictures/upload", "label": "Pictures", "icon": "image"}]}[files_path]
        return own + [{**upload, "label": {"Collections/Notes": "Upload a note file", "Collections/Books": "Upload book files", "Collections/Contacts": "Upload a vCard", "Collections/Pictures": "Upload pictures"}[files_path]}]
    if files_writable:
        return ([{"href": "/explorer/files/new-folder?" + urlencode({"path": files_path}), "label": "Folder", "icon": "folder-plus"}] if files_folders else []) + [
            {"href": "/explorer/files/upload?" + urlencode({"path": files_path}), "label": "Upload files", "icon": "upload"}] + [
            {"href": "/explorer/files/new?" + urlencode({"path": files_path, "template": t["path"]}), "label": "New " + t["name"], "icon": t["icon"]} for t in file_templates]
    if top in ("journal",):
        return [{"form_action": "/notebook/journal/week", "label": "This week's journal", "icon": "calendar"}]
    if top == "terms":
        return [{"href": "/notebook/glossary/new?return_to=/explorer", "label": "Glossary entry", "icon": "tag"}]
    if top in ("notebook", "templates", "pinned", "recent"):
        return [note, {"form_action": "/notebook/journal/week", "label": "This week's journal", "icon": "calendar"}]
    if folder == "pictures":
        return [{"href": "/explorer/pictures/upload", "label": "Upload pictures", "icon": "image"}]
    if top in ("library", "lib"):
        k = folder.split(":", 2)[2] if folder.startswith("library:type:") else ""
        return [{**entry, "href": "/library/new" + ("?" + urlencode({"type": k}) if k else "")}, books]
    if top == "contacts":
        return [{"href": "/contacts/new", "label": "Contact", "icon": "user-plus"}]
    if top == "finance" and modules.is_enabled("finance"):
        account = folder[len("finance:acct:"):] if folder.startswith("finance:acct:") else ""
        return [{"href": "/finance/transactions/new" + ("?" + urlencode({"account": account}) if account else ""), "label": "Transaction", "icon": "receipt"},
                {"href": "/settings/finance/new", "label": "Finance account", "icon": "wallet"}]
    if top == "vault":
        return [{"href": "/accounts/entry/new", "label": "Vault entry", "icon": "key-round"}] if vault_open else []
    if folder:
        return []
    if kind:
        return [entry, books]
    return [note, entry]


def _grouping(folder: str, group: str) -> str:
    app = folder.split(":")[0]
    choices = dict(explorer_apps.GROUPINGS.get(app, ()))
    if folder == "finance:scheduled" or not choices:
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
    path = [{"name": "/", "href": "/explorer"}]
    if explorer_files.in_application(folder):
        path.append({"name": "Applications", "href": explorer_files.APPLICATIONS_HREF})
    if folder.startswith("library:type:"):
        path.append({"name": "Library", "href": "/explorer?folder=library"})
    if ":" in folder and not folder.startswith("library:type:"):
        top = folder.split(":")[0]
        path.append({"name": (names or {}).get(top, top.capitalize()), "href": "/explorer?folder=" + top})
        if folder.startswith("notebook:tag:"):
            space_key = folder[len("notebook:tag:"):].partition("|")[0]
            path.append({"name": (names or {}).get("notebook:space:" + space_key, space_key), "href": "/explorer?" + urlencode({"folder": "notebook:space:" + space_key})})
    return path + [{"name": title, "href": ""}]


def _query(space: str, tag: str, kind: str, sub: bool, view: str, sort: str, q: str) -> str:
    return urlencode({k: v for k, v in (("space", space), ("tag", tag), ("kind", kind), ("sub", "" if sub else "0"), ("view", view), ("sort", sort), ("q", q)) if v})


@router.get("")
def explorer_page(request: Request, space: str = "", tag: str = "", kind: str = "", folder: str = "", sub: str = "1", view: str = "", sort: str = "",
                  q: str = "", limit: int = explorer.PAGE, type: list[str] = Query([]), status: list[str] = Query([]), author: list[str] = Query([]),
                  source: list[str] = Query([]), month: str = "", group: str = "", ctag: list[str] = Query([]), missing: list[str] = Query([]),
                  sensitive: str = "", conn=Depends(get_db)):
    if not request.url.query:
        folder = "files"  # the explorer opens in the root folder
    folder = "files" if folder == "root" else folder
    if folder == "files" or folder.startswith("files:"):
        files_tree.kick(conn)  # a change in the data reaches the folders in the background; this page does not wait for it
    include_sub = sub != "0"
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
    limit = max(page, min(limit, library_edit.MOST if book_table or pictures else 1000))
    token = _vault_token(request)
    app_extra: dict = {}
    books: dict = {}
    if book_table:
        books = explorer_books.listing(conn, table_type, space, q, sort, [s for s in status if s], [m for m in missing if m in dict(library_edit.MISSING)], limit, [t for t in type if t])
        listing, total = books["items"], books["total"]
    elif pictures:
        space = tag = kind = ""
        listing, total = explorer_pictures.listing(conn, q, sensitive == "1", limit)
    elif folder and folder.split(":")[0] in APP_FOLDERS:
        space = tag = kind = ""
        found, app_extra = explorer_apps.items(conn, folder, token, month)
        if folder.startswith("contacts"):
            app_extra["tag_items"] = [{"value": t, "name": t} for t in sorted({t for i in found for t in i["tags"]}, key=str.lower)]
            wanted = {t for t in ctag if t}
            if wanted:
                found = [i for i in found if wanted & set(i["tags"])]
        if sort or folder.startswith("contacts"):
            found = explorer._page(found, q.strip(), sort or "title", 0, 100000)[0]
        else:  # albums keep their track order, files their names, ledgers their dates
            found = [i for i in found if q.strip().lower() in (i["title"] + " " + i["sub"]).lower()]
        listing, total = found[:limit], len(found)
    elif folder:
        space = tag = kind = ""
        found = explorer.special_items(conn, folder, q.strip(), sort or "updated")
        listing, total = found[:limit], len(found)
    else:
        listing, total = explorer.items(conn, space, tag, kind, include_sub, q.strip(), sort or "updated", 0, limit, [t for t in type if t], [s for s in status if s],
                                        [a for a in author if a], [s for s in source if s])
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
    is_files = folder == "files" or folder.startswith("files:")
    special |= {"spaces": "Spaces", "pictures": "Pictures"}
    title = (explorer_files.title(folder) if is_files else explorer_music.title(folder, conn) if folder.startswith("music") else special.get(folder)) or tree_tag or tag or (kind and next((k["name"] for s in tree["spaces"] for k in s["kinds"] if k["key"] == kind), kind)) or (
        "Unfiled" if space == explorer.UNFILED else space_name) or "Files"
    # Where the page is in the file tree, for the sidebar: an application's view counts as its folder in Applications.
    tree_current = explorer_files._rel(folder) if is_files else "Applications" if explorer_files.in_application(folder) else None
    tree["disk"] = explorer_files.tree_nodes(conn, "", tree_current or "", 1)
    return templates.TemplateResponse("explorer.html", {
        "tree_current": tree_current, "tree_open": tree_current is not None,
        "request": request, "active_tab": "explorer", "tree": tree, "items": listing, "total": total, "space": space, "tag": tag, "kind": kind, "folder": folder, "types": [t for t in type if t], "statuses": [s for s in status if s], "authors": [a for a in author if a], "sources": [s for s in source if s],
        "filters": {} if folder or book_table else explorer.filter_options(conn),  # the filter fields show only outside special folders
        # A folder of files counts its folders as items too.
        "summary": _summary(conn, tree, space, kind, folder, title, total + (len(explorer_files.subfolders(conn, folder)) if folder == "files" or folder.startswith("files:") else 0)),
        "book_table": book_table, "book_columns": books.get("columns", {}), "book_types": ([(k, n) for k, n in db.type_options(conn, db.CITATION_TYPES)] if table_type == explorer_books.ALL else []), "book_type_filter": [t for t in type if t], "pictures": pictures, "sensitive": sensitive == "1", "missing": [m for m in missing if m],
        "book_missing": [(key, label, books["counts"][key]) for key, label in library_edit.MISSING] if book_table else [],
        "book_statuses": [("none", "No status")] + [(k, media.status_label(k, "read")) for k in media.STATUS_KEYS], "book_sorts": explorer_books.SORTS,
        "sub": include_sub, "view": view, "sort": sort, "q": q, "folder_title": title, "has_more": len(listing) < total,
        "more_href": "/explorer?" + (urlencode({"folder": folder}) + "&" if folder else "") + _query(space, tag, kind, include_sub, view, sort, q) + "".join(
            "&" + urlencode({k: v}) for k, values in (("status", status), ("missing", missing), ("type", type if book_table else []), ("sensitive", [sensitive])) for v in values if v and (book_table or pictures)) + f"&limit={len(listing) + page}",
        "subfolders": [] if book_table or pictures else _subfolders(conn, tree, folder, space, tag, kind, q.strip()),
        "app": app_extra, "ctags": [t for t in ctag if t], "group": _grouping(folder, group),
        "groupings": explorer_apps.GROUPINGS.get(folder.split(":")[0], ()),
        "groups": _groups(conn, folder, listing, group), "apps_on": {"finance": explorer_apps.modules.is_enabled("finance"), "accounts": explorer_apps.modules.is_enabled("accounts")},
        "vault_open": any(f["key"] == "vault" and not f.get("locked") for f in tree["apps"]),
        "path": explorer_files.path_crumbs(folder) if is_files else _special_path(folder, title, special) if folder else _path(space, space_name, tag, kind, title),
        "files_path": explorer_files._rel(folder) if is_files else ("Collections/Music" if folder.startswith("music") else "Collections/Pictures" if folder == "pictures" else ""),
        "files_writable": (is_files and explorer_files.accepts(explorer_files._rel(folder))) or folder.startswith("music") or folder == "pictures",
        "files_folders": is_files and explorer_files.custom_area(explorer_files._rel(folder)),
        "in_app_of": explorer_files.in_application,
        "parent_href": "" if folder == "spaces" else explorer_files.APPLICATIONS_HREF if folder in explorer_files.APP_FOLDERS else explorer_files.parent(folder) if is_files else explorer_music.parent(folder) if folder.startswith("music") else ("/explorer?" + urlencode({"folder": "notebook:space:" + folder[len("notebook:tag:"):].partition("|")[0]}) if folder.startswith("notebook:tag:")
                        else ("/explorer?folder=" + folder.split(":")[0]) if ":" in folder else "/explorer") if folder else _parent(space, tag, kind),
        "context_new": _context_new(folder, space, tag, kind, explorer_files._rel(folder) if is_files else "", is_files and explorer_files.writable(explorer_files._rel(folder)),
                                    any(f["key"] == "vault" and not f.get("locked") for f in tree["apps"]), is_files and explorer_files.custom_area(explorer_files._rel(folder)),
                                    tuple(explorer_files.templates(conn)) if is_files and explorer_files.writable(explorer_files._rel(folder)) else ()),
        "new_href": "/notebook/new" + ("?" + urlencode({"label": space} | ({"tag": tag} if tag else {})) if space and space != explorer.UNFILED else ""),
        "crumbs": [], "title": "Explorer"})


def _path(space: str, space_name: str, tag: str, kind: str, title: str) -> list[dict[str, str]]:
    """The address bar: / and Spaces then the space (or the root), then Library for a kind folder, then the folder itself; the last has no link."""
    path = [{"name": "Spaces", "href": "/explorer?folder=spaces"}] if space else [{"name": "/", "href": "/explorer"}]
    if space:
        path.append({"name": space_name, "href": "/explorer?" + urlencode({"space": space})})
    if kind:
        path.append({"name": "Library", "href": path[-1]["href"]})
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
        item = explorer_apps.info(conn, type_, uid, _vault_token(request)) if type_ in ("contact", "txn", "scheduled", "vault", "track", "file") else explorer.info(conn, type_, uid)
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


@router.get("/tree")
def tree_branch(request: Request, path: str = "", conn=Depends(get_db)):
    return templates.TemplateResponse("_explorer_branch.html", {"request": request, "nodes": explorer_files.tree_nodes(conn, path.strip("/"))})


def _summary(conn, tree, space: str, kind: str, folder: str, title: str, total: int) -> dict:
    icon = next((s["icon"] for s in tree["spaces"] if s["key"] == space), "folder") if space else "layers"
    summary = explorer.folder_summary(conn, title, icon, total, space, kind, folder)
    summary["agenda"] = None
    if space and space != explorer.UNFILED and not folder:
        from .notebook import _folder_agenda

        summary["agenda"] = _folder_agenda(conn, space)
    return summary


def legacy_page(path: str, params) -> str | None:
    """Where the old Notebook and Library browse pages now open in the explorer, keeping their folder, filters and search."""
    def go(values: dict, multi: tuple[str, ...] = ()) -> str:
        pairs = [(k, v) for k, v in values.items() if v] + [(k, v) for k in multi for v in params.getlist(k) if v]
        return "/explorer" + ("?" + urlencode(pairs) if pairs else "")

    if path == "/notebook":
        return go({})
    if path == "/notebook/folder":
        kind, name = params.get("kind", ""), params.get("name", "")
        if kind == "journal":
            return go({"folder": "journal:" + name if name else "journal"})
        if kind == "unfiled" or not name:
            return go({"space": explorer.UNFILED})
        return go({"space": name, "tag": params.get("tag", "")})
    if path == "/notebook/journal":
        return go({"folder": "journal"})
    if path == "/notebook/templates":
        return go({"folder": "templates"})
    if path == "/notebook/glossary":
        kind, subject = params.get("kind", ""), params.get("subject", "")
        return go({"folder": ("terms:kind:" + kind) if kind else ("terms:subject:" + subject) if subject else "terms", "q": params.get("q", "")})
    if path == "/contacts":
        return go({"folder": "contacts:archived" if params.get("archived") == "1" or params.get("show") == "archived" else "contacts", "q": params.get("q", "")})
    if path in ("/finance", "/finance/transactions"):
        account = params.get("account", "")
        return go({"folder": "finance:acct:" + account if account else "finance", "month": params.get("month", "")})
    if path == "/accounts":
        space, view, health = params.get("space"), params.get("view", ""), params.get("health", "")
        folder = "vault:trash" if view == "trash" else ("vault:health:" + health) if health else ("vault:space:" + ("" if space == "_" else space)) if space is not None else "vault"
        return go({"folder": folder, "q": params.get("q", "")})
    if path == "/library" and not params.get("fragment"):
        return go({"space": params.get("space", ""), "q": params.get("q", ""), "view": "grid" if params.get("layout") == "grid" else ""},
                  ("type", "status", "author", "source"))
    return None
