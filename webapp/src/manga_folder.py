"""One manga from a folder (István 2026-12-17): chapter files (.cbz), a details.json (Mihon/Tachiyomi's local format) and a
cover image, with or without volumes, become ONE entry with ONE file. The chapters are joined into a single .cbz, so the
rule "1 library entry = 1 file" holds and Calibre, OPDS, the phone apps and the reader take it as any other comic.

Inside the joined file every chapter is a folder of its pages ("0001/0001.jpg"), in chapter order, and
`curodav-contents.json` names each folder's chapter number, title and volume; the reader builds its contents from it
(volumes, then chapters). A ComicInfo.xml with a bookmark per chapter is written too, for other comic readers.

Which volume holds a chapter is learnt, in this order, from the chapter's own ComicInfo.xml (Volume), its file name
("Vol.3 Ch.17"), or a folder it sits in ("Volume 03/"); for chapters still without one, MangaDex is asked (István
2026-12-17), unless that source is switched off in Settings, Library. A chapter none of these place is "not in a volume
yet"; when the same chapter is added again later with a volume (once the volume is out), it moves under that volume. Chapters added later join
the same file in chapter order; pages already in it are kept as they are.
"""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.parse
import shutil
import zipfile
from pathlib import Path, PurePath
from typing import Any, Callable
from xml.etree import ElementTree
from xml.sax.saxutils import escape

CONTENTS = "curodav-contents.json"
PAGES = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".avif", ".jxl")
_MAX_JSON = 512 * 1024
_MAX_XML = 256 * 1024
_TAGS = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
_CHAPTER = re.compile(r"(?<![a-z])(?:chapter|chap|ch|c)[\s.#:-]*(\d{1,4}(?:\.\d{1,2})?)(?![\d])", re.I)
_VOLUME = re.compile(r"(?<![a-z])(?:volume|vol|tome|v)[\s.#:-]*(\d{1,3})(?![\d])", re.I)
_LONE = re.compile(r"(?<![\d.])(\d{1,4}(?:\.\d{1,2})?)(?![\d])")


def _number(text: Any) -> str:
    try:
        value = float(str(text).strip())
    except ValueError:
        return ""
    return f"{value:g}" if 0 <= value < 10000 else ""


def _clean(name: str) -> str:
    return " ".join(_TAGS.sub(" ", name.replace("_", " ")).split())


# ---- details.json ----

def read_details(data: bytes) -> dict[str, Any]:
    """{"title", "authors", "summary", "genres"} from a Mihon/Tachiyomi details.json; {} when it is not one."""
    if len(data) > _MAX_JSON:
        return {}
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}

    def text(key: str) -> str:
        value = raw.get(key)
        return " ".join(str(value).split()) if isinstance(value, (str, int, float)) else ""

    names: list[str] = []
    for key in ("author", "artist"):
        for name in re.split(r"\s*[,;&]\s*", text(key)):
            if name and name.casefold() not in {n.casefold() for n in names} and name.casefold() not in ("unknown", "n/a"):
                names.append(name)
    genres = raw.get("genre")
    if isinstance(genres, str):
        genres = re.split(r"\s*,\s*", genres)
    genres = [" ".join(str(g).split()) for g in genres or [] if isinstance(g, (str, int)) and str(g).strip()] if isinstance(genres, list) else []
    summary = str(raw.get("description") or "").strip() if isinstance(raw.get("description"), str) else ""
    found = {"title": text("title"), "authors": names, "summary": summary[:20000], "genres": genres[:30]}
    return {k: v for k, v in found.items() if v}


# ---- chapters ----

def _comic_info(z: zipfile.ZipFile) -> dict[str, str]:
    name = next((n for n in z.namelist() if PurePath(n).name.lower() == "comicinfo.xml"), None)
    if name is None:
        return {}
    try:
        with z.open(name) as f:
            raw = f.read(_MAX_XML + 1)
        if len(raw) > _MAX_XML or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            return {}
        root = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, OSError, RuntimeError, ValueError, NotImplementedError, zipfile.BadZipFile):
        return {}
    return {tag: (root.findtext(tag) or "").strip() for tag in ("Number", "Volume", "Title")}


def from_name(name: str) -> dict[str, str]:
    """{"number", "volume", "title"} from a chapter's file name such as "Vol.3 Ch.17 - The Sea.cbz" or "c017.cbz"."""
    stem = _clean(PurePath(name).stem if PurePath(name).suffix.lower() in (".cbz", ".zip") else name)
    found: dict[str, str] = {}
    vol = _VOLUME.search(stem)
    if vol:
        found["volume"] = _number(vol.group(1))
    ch = _CHAPTER.search(stem)
    end = 0
    if ch:
        found["number"], end = _number(ch.group(1)), ch.end()
    else:
        start = vol.end() if vol else 0
        lone = list(_LONE.finditer(stem, start))
        if lone:
            pick = lone[0] if vol else lone[-1]
            found["number"], end = _number(pick.group(1)), pick.end()
    if found.get("number") and end:
        rest = stem[end:].strip(" -–:.")
        if rest and not _VOLUME.match(rest):
            found["title"] = rest
    return {k: v for k, v in found.items() if v}


def describe(path: Path, name: str, folders: list[str]) -> dict[str, Any]:
    """What one chapter file holds: its pages (in reading order), number, volume and title. Raises ValueError when it is no
    comic or has no pages. `folders` are the folders it sat in below the manga's own folder, outermost first."""
    try:
        with zipfile.ZipFile(path) as z:
            info = _comic_info(z)
            pages = sorted((n for n in z.namelist() if not n.endswith("/") and PurePath(n).suffix.lower() in PAGES
                            and not PurePath(n).name.startswith(".")), key=_natural)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f'"{name}" is not a .cbz comic') from exc
    if not pages:
        raise ValueError(f'"{name}" holds no pages')
    named = from_name(name)
    number = _number(info.get("Number")) or named.get("number", "")
    volume = _number(info.get("Volume"))
    if volume and (float(volume) < 1 or float(volume) >= 1900):
        volume = ""
    if not volume:
        volume = named.get("volume", "")
    if not volume:
        for folder in reversed(folders):
            v = _VOLUME.search(_clean(folder))
            if v:
                volume = _number(v.group(1))
                break
    title = named.get("title", "")
    if info.get("Title"):
        inner = from_name(info["Title"])
        title = inner.get("title") or ("" if _CHAPTER.search(info["Title"]) else info["Title"])
        number = number or inner.get("number", "")
        volume = volume or inner.get("volume", "")
    return {"number": number, "volume": volume, "title": title[:200], "pages": pages, "name": PurePath(name).name}


def _natural(text: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", text)]


def _order(chapter: dict[str, Any]) -> tuple[Any, ...]:
    number = chapter.get("number")
    return (0, float(number), _natural(chapter.get("name") or "")) if number else (1, 0.0, _natural(chapter.get("name") or ""))


# ---- the joined file ----

def contents(path: Path) -> dict[str, Any]:
    """The chapters list a joined file carries; {"chapters": []} for any other comic."""
    try:
        with zipfile.ZipFile(path) as z:
            if CONTENTS not in z.namelist():
                return {"chapters": []}
            raw = json.loads(z.read(CONTENTS)[:_MAX_JSON])
    except (zipfile.BadZipFile, OSError, ValueError, KeyError):
        return {"chapters": []}
    return raw if isinstance(raw, dict) and isinstance(raw.get("chapters"), list) else {"chapters": []}


def join(chapters: list[tuple[Path, str, list[str]]], out: Path, title: str = "", details: dict[str, Any] | None = None,
         existing: Path | None = None, ask: Callable[[str, str], tuple[str, dict[str, str]]] | None = None) -> dict[str, Any]:
    """Writes one .cbz at `out` from chapter files [(path, name, folders)], with the chapters of `existing` (an earlier joined
    file) kept. A chapter number already there keeps its pages; only a volume newly learnt is taken. `ask(title, known id)`
    -> (id, {chapter number: volume}) places the chapters still without a volume (mangadex_volumes). Returns the counts:
    {"chapters", "added", "moved", "volumes", "placed"}."""
    old = contents(existing) if existing else {"chapters": []}
    kept: dict[str, dict[str, Any]] = {}
    if old["chapters"]:
        with zipfile.ZipFile(existing) as z:
            names = sorted((n for n in z.namelist() if PurePath(n).suffix.lower() in PAGES), key=_natural)
        for c in old["chapters"]:
            if isinstance(c, dict) and isinstance(c.get("dir"), str):
                pages = [n for n in names if n.startswith(c["dir"] + "/")]
                kept[c.get("number") or "dir:" + c["dir"]] = {**c, "pages": pages, "from": existing}
    added = moved = 0
    for path, name, folders in chapters:
        c = describe(path, name, folders)
        key = c["number"] or "name:" + c["name"]
        if key in kept:
            if c["volume"] and kept[key].get("volume") != c["volume"]:
                kept[key]["volume"] = c["volume"]
                moved += 1
            continue
        kept[key] = {**c, "from": path}
        added += 1
    if not kept:
        raise ValueError("The folder holds no chapters")
    source_id, placed = str(old.get("mangadex") or ""), 0
    if ask and any(c.get("number") and not c.get("volume") for c in kept.values()):
        source_id, known = ask(title, source_id)
        for c in kept.values():
            if c.get("number") and not c.get("volume") and known.get(c["number"]):
                c["volume"] = known[c["number"]]
                placed += 1
    ordered = sorted(kept.values(), key=_order)
    rows: list[dict[str, Any]] = []
    bookmarks: list[tuple[int, str]] = []
    count = 0
    out.parent.mkdir(parents=True, exist_ok=True)
    sources: dict[Path, zipfile.ZipFile] = {}
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for i, c in enumerate(ordered, 1):
                src = c["from"]
                if src not in sources:
                    sources[src] = zipfile.ZipFile(src)
                folder = f"{i:04d}"
                pages = c["pages"]
                bookmarks.append((count, label(c)))
                for n, page in enumerate(pages, 1):
                    with sources[src].open(page) as f, z.open(f"{folder}/{n:04d}{PurePath(page).suffix.lower()}", "w") as w:
                        shutil.copyfileobj(f, w, 1024 * 1024)
                count += len(pages)
                rows.append({"dir": folder, "number": c.get("number") or "", "volume": c.get("volume") or "", "title": c.get("title") or "",
                             "pages": len(pages)})
            z.writestr(CONTENTS, json.dumps({"version": 1, "title": title, "mangadex": source_id, "chapters": rows}, ensure_ascii=False, indent=1))
            z.writestr("ComicInfo.xml", _comic_info_xml(title, details or {}, count, bookmarks))
    finally:
        for s in sources.values():
            s.close()
    return {"chapters": len(rows), "added": added, "moved": moved, "volumes": len({r["volume"] for r in rows if r["volume"]}), "placed": placed}


def label(c: dict[str, Any]) -> str:
    head = f"Chapter {c['number']}" if c.get("number") else PurePath(c.get("name") or "").stem or "Chapter"
    return f"{head} · {c['title']}" if c.get("title") else head


def _comic_info_xml(title: str, details: dict[str, Any], count: int, bookmarks: list[tuple[int, str]]) -> str:
    parts = ['<?xml version="1.0" encoding="utf-8"?>', "<ComicInfo>"]
    for tag, value in (("Series", title), ("Writer", ", ".join(details.get("authors") or [])), ("Summary", details.get("summary", "")),
                       ("Genre", ", ".join(details.get("genres") or []))):
        if value:
            parts.append(f"  <{tag}>{escape(value)}</{tag}>")
    parts += ["  <Manga>Yes</Manga>", f"  <PageCount>{count}</PageCount>", "  <Pages>"]
    marks = dict(bookmarks)
    parts += [f'    <Page Image="{n}"' + (f' Bookmark="{escape(marks[n], {chr(34): "&quot;"})}"' if n in marks else "") + " />" for n in range(count)]
    parts += ["  </Pages>", "</ComicInfo>"]
    return "\n".join(parts)


def summary(path: Path) -> dict[str, Any]:
    """How many chapters and volumes a joined file holds, and how many chapters are not in a volume yet."""
    rows = contents(path)["chapters"]
    return {"chapters": len(rows), "volumes": len({r.get("volume") for r in rows if r.get("volume")}),
            "loose": sum(1 for r in rows if not r.get("volume"))}



# ---- MangaDex: which volume holds each chapter ----
MANGADEX = "https://api.mangadex.org"


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode() or str(text or "")
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold()).split())


def _titles(attributes: dict[str, Any]) -> set[str]:
    names = list((attributes.get("title") or {}).values())
    for alt in attributes.get("altTitles") or []:
        if isinstance(alt, dict):
            names += list(alt.values())
    return {_fold(n) for n in names if isinstance(n, str) and n.strip()}


def mangadex_id(title: str, get: Callable[[str], Any]) -> str:
    """The MangaDex id of the manga whose title, or one of its other titles, is `title`; "" when none is that title
    (a near match is never taken: a wrong series would put chapters in wrong volumes)."""
    query = urllib.parse.urlencode({"title": title, "limit": 10, "contentRating[]": ["safe", "suggestive", "erotica", "pornographic"]}, doseq=True)
    want = _fold(title)
    for item in (get(f"{MANGADEX}/manga?{query}") or {}).get("data") or []:
        if isinstance(item, dict) and want in _titles(item.get("attributes") or {}):
            return str(item.get("id") or "")
    return ""


def mangadex_volumes(title: str, known_id: str, get: Callable[[str], Any]) -> tuple[str, dict[str, str]]:
    """(MangaDex id, {chapter number: volume}) from the manga's aggregate, every language together. ("", {}) when MangaDex
    does not know the title. `get(url)` answers parsed JSON (media_metadata._json)."""
    manga = known_id if re.fullmatch(r"[0-9a-f-]{36}", known_id or "") else mangadex_id(title, get)
    if not manga:
        return "", {}
    found: dict[str, str] = {}
    volumes = (get(f"{MANGADEX}/manga/{manga}/aggregate") or {}).get("volumes") or {}
    for key, volume in (volumes.items() if isinstance(volumes, dict) else []):
        number = _number((volume or {}).get("volume") or key) if key != "none" else ""
        if not number or float(number) < 1:
            continue
        chapters = (volume or {}).get("chapters") or {}
        for ch_key, ch in (chapters.items() if isinstance(chapters, dict) else []):
            chapter = _number((ch or {}).get("chapter") or ch_key)
            if chapter:
                found.setdefault(chapter, number)
    return manga, found
