"""What the Explorer's New menus offer to make, decided in one place.

Every folder holds one kind of thing, and its New entries are only that kind: songs go into Music, contacts into Contacts,
notes into Notes. Plain file entries (a new folder, an uploaded file, a Markdown or text file) belong only where plain files
belong: Home, a volume and the Templates folder. Collections offers the kinds its folders hold, a folder inside Books, Music,
Pictures, Photos or Videos also offers a new folder, and the Files root offers nothing. A right click on a folder row offers what the folder offers.
Feature document: curodav-notes/documentation/features/files-explorer.md
"""

from __future__ import annotations
from . import i18n

from urllib.parse import parse_qs, urlencode, urlsplit

from . import explorer, explorer_files, modules


def _on(module: str) -> bool:
    return not module or modules.is_enabled(module)


def _note(space: str = "", tag: str = "") -> dict:
    params = {"label": space} | ({"tag": tag} if tag else {}) if space and space != explorer.UNFILED else {}
    return {"href": "/notebook/new" + ("?" + urlencode(params) if params else ""), "label": "Note" + (" in " + (tag or space) if params else ""), "icon": "notebook"}


def _entry(kind: str = "", space: str = "") -> dict:
    params = {k: v for k, v in (("type", kind), ("space", space if space != explorer.UNFILED else "")) if v}
    return {"href": "/library/new" + ("?" + urlencode(params) if params else ""), "label": "Add to the library", "icon": "library"}


BOOKS = _entry("book")
CONTACT = {"href": "/contacts/new", "label": "Contact", "icon": "user-plus"}
PICTURES = {"href": "/explorer/pictures/upload", "label": "Upload pictures", "icon": "image"}
JOURNAL = {"form_action": "/notebook/journal/week", "label": "This week's journal", "icon": "calendar"}
FEED = {"href": "/explorer/feeds/new?kind=feed", "label": "Feed", "icon": "rss"}
LINK = {"href": "/explorer/feeds/new?kind=link", "label": "Link", "icon": "bookmark"}
VAULT_ENTRY = {"href": "/accounts/entry/new", "label": "Vault entry", "icon": "key-round"}
GLOSSARY = {"href": "/notebook/glossary/new?return_to=/explorer", "label": "Glossary entry", "icon": "tag"}
FINANCE_ACCOUNT = {"href": "/settings/finance/new", "label": "Finance account", "icon": "wallet"}


def _transaction(account: str = "") -> dict:
    return {"href": "/finance/transactions/new" + ("?" + urlencode({"account": account}) if account else ""), "label": "Transaction", "icon": "receipt"}


def _upload(path: str, label: str) -> dict:
    return {"href": "/explorer/files/upload?" + urlencode({"path": path}), "label": label, "icon": "upload"}


def _songs(path: str = "Collections/Music") -> dict:
    return _upload(path, "Upload songs")


def _videos(path: str = "Collections/Videos") -> dict:
    return _upload(path, "Upload videos")


def _photos(path: str = "Collections/Photos") -> dict:
    return _upload(path, "Upload photos")


def _folder(rel: str) -> dict:
    return {"href": "/explorer/files/new-folder?" + urlencode({"path": rel}), "label": i18n.N_("Folder"), "icon": "folder-plus"}


def _collection(name: str, rel: str) -> list[dict]:
    """The Collections folder `name`, at any depth inside it (`rel` is the folder)."""
    if name == "Notes":  # a note made in a space's or a tag's folder is filed there
        from . import notes_files

        space, tag, _journal = notes_files.where(rel.strip("/") + "/x.md")
        return [_note(space, tag), _upload(rel, "Upload a note file")]
    if name == "Books":
        return [BOOKS, _upload(rel, "Upload book files")]
    if name == "Pictures":
        return [PICTURES] if rel.strip("/") == "Collections/Pictures" else [_upload(rel, "Upload pictures")]
    if name == "Music":
        return [_songs(rel)]
    if name == "Videos":
        return [_videos(rel)]
    if name == "Photos":
        return [_photos(rel)]
    return []


def _collections_root() -> list[dict]:
    made = [_note()] if _on("notebook") else []
    made += [BOOKS] if _on("library") else []
    made += [PICTURES, _songs(), _videos()] if _on("library") else []
    return made + ([_photos()] if _on("captures") else [])


def _plain_files(rel: str, folders: bool, templates: tuple) -> list[dict]:
    return ([_folder(rel)] if folders else []) + [
        _upload(rel, "Upload files")] + [{"href": "/explorer/files/new?" + urlencode({"path": rel, "template": t["path"]}), "label": "New " + t["name"], "icon": t["icon"]}
                                          for t in templates]


def offers(folder: str, space: str, tag: str, kind: str, rel: str, writable: bool, vault_open: bool, folders: bool = False, templates: tuple = ()) -> list[dict]:
    """The entries of the New menu for a folder: `folder` is its key, `rel` its path when it is a file folder."""
    top = folder.split(":")[0]
    if folder == "files" or folder.startswith("files:"):
        parts = [p for p in rel.strip("/").split("/") if p]
        if not parts:
            return []
        if parts[0] == "Collections":
            return _collections_root() if len(parts) == 1 else ([_folder(rel)] if folders else []) + _collection(parts[1], rel)
        return _plain_files(rel, folders, templates) if writable else []
    if top == "music":
        return [_songs()]
    if top == "journal":
        return [JOURNAL]
    if top == "terms":
        return [GLOSSARY]
    if top in ("notebook", "templates", "pinned", "recent"):
        return [_note(), JOURNAL]
    if folder == "pictures":
        return [PICTURES]
    if top == "feeds":
        return [FEED, LINK]
    if top in ("library", "lib"):
        return [_entry(folder.split(":", 2)[2] if folder.startswith("library:type:") else "")]
    if top == "contacts":
        return [CONTACT]
    if top == "finance":
        return [_transaction(folder[len("finance:acct:"):] if folder.startswith("finance:acct:") else ""), FINANCE_ACCOUNT] if _on("finance") else []
    if top == "vault":
        return [VAULT_ENTRY] if vault_open else []
    if folder:
        return []
    if kind:
        return [_entry(kind, space)]
    return [_note(space, tag), _entry("", space)]


def for_rows(rows: list[dict], vault_open: bool) -> list[dict]:
    """Each folder row says what can be made in it, for its right-click menu: the same offers as a right click inside it."""
    for row in rows:
        query = parse_qs(urlsplit(row.get("href") or "").query)

        def one(name: str) -> str:
            return (query.get(name) or [""])[0]

        key = one("folder")
        files = key == "files" or key.startswith("files:")
        rel = explorer_files._rel(key) if files else ""
        offered = offers(key, one("space"), one("tag"), one("kind"), rel, files and explorer_files.writable(rel), vault_open, files and explorer_files.custom_area(rel))
        row["new"] = [{"href": o["href"], "label": o["label"], "icon": o["icon"]} for o in offered if o.get("href")]
    return rows
