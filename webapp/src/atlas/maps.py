"""The maps in C: > Maps. A map is a folder: one the map maker made (map.yaml, its build in build/svg/) or a finished map uploaded as it is
(map.svg, map.pdf, map.png and an optional sources.bib, with its title in atlas.json). Notes point at a map by its folder name
(`/atlas/maps/<name>`), so a map built again shows its new look everywhere it is used."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import engine

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}(/[a-z0-9][a-z0-9-]{0,59})?$")  # the engine's rule: one sub-folder at most
OUTPUTS = ("build/svg", "build", "")  # where a map's files are looked for, the newest place first
VIEW = (".svg", ".png", ".jpg", ".jpeg", ".webp")
PRINT = (".pdf", ".png", ".jpg", ".jpeg")  # LaTeX cannot place an SVG
UPLOADS = (".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bib")
MAX_UPLOAD = 60 * 1024 * 1024
MEDIA = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".pdf": "application/pdf", ".bib": "text/plain; charset=utf-8", ".json": "application/json"}


class MapError(ValueError):
    pass


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", plain)).strip("-")[:60] or "map"


def _folder(conn: sqlite3.Connection, name: str) -> Path | None:
    root = engine.maps_dir(conn)
    if root is None or not NAME_RE.match(name or ""):
        return None
    path = root / name
    return path if path.is_dir() else None


def _files(path: Path) -> dict[str, Path]:
    """The map's outputs by extension, the build first, then files laid in the folder itself."""
    found: dict[str, Path] = {}
    for sub in OUTPUTS:
        where = path / sub if sub else path
        for ext in (".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp"):
            candidate = where / ("map" + ext)
            if ext not in found and candidate.is_file():
                found[ext] = candidate
    if not found:  # an upload of older days or a folder made by hand: its first picture
        for item in sorted(path.iterdir()):
            if item.is_file() and item.suffix.lower() in VIEW + (".pdf",) and item.suffix.lower() not in found:
                found[item.suffix.lower()] = item
    return found


def _bib(path: Path) -> Path | None:
    for sub in OUTPUTS:
        candidate = (path / sub if sub else path) / "sources.bib"
        if candidate.is_file():
            return candidate
    return None


def _scalar(text: str) -> str:
    text = re.sub(r"\s+#.*$", "", text.strip())
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"" else text


def _yaml(path: Path) -> dict:
    """The title, region and year of a map maker's map.yaml (Curodav reads no more of it; the engine reads the rest)."""
    try:
        text = (path / "map.yaml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    out: dict = {}
    top = re.search(r"^map:\s*\n((?:[ \t]+.*\n?)+)", text, re.M)
    title = re.search(r"^[ \t]+title:[ \t]*(.+)$", top.group(1), re.M) if top else re.search(r"^map:\s*\{.*?title:\s*([^,}]+)", text, re.M)
    if title:
        out["map"] = {"title": _scalar(title.group(1))}
    for key in ("region", "year"):
        m = re.search(rf"^{key}:[ \t]*(.+)$", text, re.M)
        if m:
            out[key] = _scalar(m.group(1))
    return out


def _year(value) -> str:
    try:
        y = int(value)
    except (TypeError, ValueError):
        return ""
    return f"{-y} BC" if y < 0 else str(y)


def _info(root: Path, path: Path) -> dict:
    name = path.relative_to(root).as_posix()
    made = (path / "map.yaml").is_file()
    cfg = _yaml(path) if made else {}
    meta = {}
    if (path / "atlas.json").is_file():
        try:
            meta = json.loads((path / "atlas.json").read_text(encoding="utf-8"))
        except (ValueError, OSError):
            meta = {}
    files = _files(path)
    title = ((cfg.get("map") or {}).get("title") if isinstance(cfg.get("map"), dict) else "") or meta.get("title") or name
    stamps = [p.stat().st_mtime for p in [*files.values(), path / "map.yaml"] if p.exists()]
    region = cfg.get("region") or ""
    quiz = path / "build" / "quiz" / "places.json"
    return {"name": name, "title": str(title), "made": "maker" if made else "upload", "region": str(region) if isinstance(region, str) else "",
            "year": _year(cfg.get("year")), "files": sorted(e.lstrip(".") for e in files), "built": bool(files),
            "bib": _bib(path) is not None, "quiz": quiz.is_file(),
            "updated": datetime.fromtimestamp(max(stamps), timezone.utc).isoformat() if stamps else "",
            "src": f"/atlas/maps/{name}"}


def _candidates(root: Path):
    for first in sorted(root.iterdir()):
        if not first.is_dir() or first.name.startswith("."):
            continue
        if (first / "map.yaml").is_file() or _files(first):
            yield first
            continue
        for second in sorted(first.iterdir()):  # a group folder, such as orient-1/egipt
            if second.is_dir() and not second.name.startswith(".") and second.name != "build" and ((second / "map.yaml").is_file() or _files(second)):
                yield second


def listing(conn: sqlite3.Connection) -> list[dict]:
    root = engine.maps_dir(conn)
    if root is None:
        return []
    out = [_info(root, p) for p in _candidates(root) if NAME_RE.match(p.relative_to(root).as_posix())]
    return sorted(out, key=lambda m: m["updated"], reverse=True)


def get(conn: sqlite3.Connection, name: str) -> dict | None:
    path = _folder(conn, name)
    return _info(engine.maps_dir(conn), path) if path else None


def file_for(conn: sqlite3.Connection, name: str, want: str = "view") -> Path | None:
    """The file to show (`view`: SVG first), to print (`print`: PDF first), one by its extension (`svg`, `pdf`, `png`), the sources
    (`bib`) or the blank map of a worksheet (`quiz`)."""
    path = _folder(conn, name)
    if path is None:
        return None
    if want == "bib":
        return _bib(path)
    if want == "thumb":
        return thumbnail(conn, name)
    if want == "quiz":
        quiz = path / "build" / "quiz" / "map.png"
        return quiz if quiz.is_file() else None
    files = _files(path)
    order = VIEW if want == "view" else PRINT if want == "print" else ("." + want,)
    return next((files[e] for e in order if e in files), None)


def thumbnail(conn: sqlite3.Connection, name: str) -> Path | None:
    """A small picture of the map for the Atlas page, made from its PNG (or JPEG, WebP) and kept beside the build; None for a map
    that has only an SVG or a PDF."""
    path = _folder(conn, name)
    if path is None:
        return None
    files = _files(path)
    source = next((files[e] for e in (".png", ".jpg", ".jpeg", ".webp") if e in files), None)
    if source is None:
        return None
    thumb = path / "build" / "thumb.jpg" if (path / "build").is_dir() else path / ".thumb.jpg"
    if thumb.is_file() and thumb.stat().st_mtime >= source.stat().st_mtime:
        return thumb
    from PIL import Image

    try:
        with Image.open(source) as image:
            image.thumbnail((640, 420))
            image.convert("RGB").save(thumb, "JPEG", quality=82)
    except (OSError, ValueError):
        return None
    return thumb


def quiz_places(conn: sqlite3.Connection, name: str) -> dict | None:
    """The blank map's places (the engine's build/quiz/places.json), or None until it is made."""
    path = _folder(conn, name)
    if path is None or not (path / "build" / "quiz" / "places.json").is_file():
        return None
    try:
        return json.loads((path / "build" / "quiz" / "places.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


def name_from_src(src: str) -> str:
    """The map a note's picture points at (`/atlas/maps/<name>`), or ""."""
    m = re.match(r"^/atlas/maps/([a-z0-9][a-z0-9/-]*?)/?(?:\?.*)?$", src or "")
    return m.group(1) if m and NAME_RE.match(m.group(1)) else ""


def upload(conn: sqlite3.Connection, title: str, files: list[tuple[str, bytes]]) -> str:
    """Keeps a finished map as a folder of its own; returns its name. Takes SVG, PDF, PNG, JPEG and WebP (one of each) and a sources.bib."""
    root = engine.maps_dir(conn)
    if root is None:
        raise MapError("Files has no folder on this server")
    title = (title or "").strip()
    picked: dict[str, bytes] = {}
    for filename, data in files:
        ext = Path(filename or "").suffix.lower()
        if ext not in UPLOADS:
            raise MapError(f"{filename} is not a map file: give SVG, PDF, PNG, JPEG or WebP, and a .bib of its sources")
        if len(data) > MAX_UPLOAD:
            raise MapError(f"{filename} is larger than 60 MB")
        picked.setdefault(".jpg" if ext == ".jpeg" else ext, data)
        title = title or Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    if not any(e != ".bib" for e in picked):
        raise MapError("Give the map itself: an SVG, PDF, PNG, JPEG or WebP file")
    base = slug(title)
    name, n = base, 2
    while (root / name).exists():
        name, n = f"{base[:56]}-{n}", n + 1
    folder = root / name
    folder.mkdir(parents=True)
    for ext, data in picked.items():
        (folder / ("sources.bib" if ext == ".bib" else "map" + ext)).write_bytes(data)
    (folder / "atlas.json").write_text(json.dumps({"title": title or name}, ensure_ascii=False) + "\n", encoding="utf-8")
    return name


def rename(conn: sqlite3.Connection, name: str, title: str) -> None:
    """A new title for an uploaded map (a map maker map takes its title from the map maker)."""
    path = _folder(conn, name)
    if path is None:
        raise MapError("No such map")
    if (path / "map.yaml").is_file():
        raise MapError("Change the title of this map in the map maker")
    title = (title or "").strip()
    if not title:
        raise MapError("Give the map a title")
    (path / "atlas.json").write_text(json.dumps({"title": title}, ensure_ascii=False) + "\n", encoding="utf-8")


def for_print(conn: sqlite3.Connection):
    """What Texign needs of the maps a note shows: name -> (file bytes, its extension, its sources.bib text), or None."""

    def one(name: str) -> tuple[bytes, str, str] | None:
        path = file_for(conn, name, "print")
        if path is None:
            return None
        bib = file_for(conn, name, "bib")
        return path.read_bytes(), path.suffix.lower().lstrip(".").replace("jpeg", "jpg"), bib.read_text(encoding="utf-8", errors="replace") if bib else ""

    return one


def used_in(conn: sqlite3.Connection, name: str) -> list[dict]:
    """Where a map is used (the Atlas workshop's "Used in"): documents with a Map part on it, and notes whose figure shows it."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9/-]{0,120}", name or ""):
        return []
    src = f"/atlas/maps/{name}"
    out: list[dict] = []
    try:
        from ..texign import designer
        for d in designer.listing(conn):
            try:
                doc = designer.load(conn, d["path"])
            except designer.DocumentError:
                continue
            if any(m.get("type") == "map" and (m.get("src") or "").rstrip("/") == src for m in doc.get("modules") or []):
                out.append({"kind": "document", "title": d["title"], "href": "/documents/edit?path=" + quote(d["path"])})
    except ImportError:
        pass
    like = "%" + src.replace("_", "\\_") + "%"  # a map's name has only letters, digits, - and /
    for uid, title in conn.execute("SELECT uid, title FROM notebook_documents WHERE is_template = 0 AND content_json LIKE ? ESCAPE '\\' "
                                   "ORDER BY title COLLATE NOCASE", (like,)).fetchall():
        out.append({"kind": "note", "title": title or "Untitled", "href": f"/notebook/{uid}/window"})
    return out
