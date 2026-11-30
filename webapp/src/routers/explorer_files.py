"""The Files folder's actions: open a file, upload, new folder, rename, move and delete into the bin (explorer_files.py)."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from .. import explorer_files
from ..deps import get_db, templates

router = APIRouter(prefix="/explorer/files", tags=["explorer"])
SANDBOX = {"Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'unsafe-inline'"}


def _back(rel: str, **extra) -> RedirectResponse:
    return RedirectResponse("/explorer?" + urlencode({"folder": "files:" + rel if rel else "files", **extra}), status_code=303)


@router.get("/open")
def open_file(path: str = "", download: int = 0, conn=Depends(get_db)):
    target = explorer_files.resolve(conn, path)
    if target is None or not target.is_file():
        raise HTTPException(404, "Not found")
    ext = target.suffix.lower().lstrip(".")
    kind = explorer_files.INLINE.get(ext)
    if kind and not download:
        scriptable = kind.startswith("text/") or kind == "image/svg+xml"  # PDFs, pictures and media are not pages; a sandbox would block the PDF viewer
        return FileResponse(target, media_type=kind, headers=SANDBOX if scriptable else {}, content_disposition_type="inline")
    return FileResponse(target, filename=target.name, headers=SANDBOX)


@router.get("/view")
def view(request: Request, path: str = "", conn=Depends(get_db)):
    """The viewer window for a file: the text editor, the picture editor or the video player."""
    target = explorer_files.resolve(conn, path)
    if target is None or not target.is_file():
        raise HTTPException(404, "Not found")
    viewer = explorer_files.VIEWERS.get(target.suffix.lower().lstrip("."), "")
    ctx = {"request": request, "path": path, "name": target.name, "src": "/explorer/files/open?" + urlencode({"path": path}),
           "writable": explorer_files.writable(path) and not target.is_symlink(), "ext": target.suffix.lower().lstrip(".")}
    if viewer == "text":
        try:
            ctx["text"], ctx["writable"] = explorer_files.read_text(conn, path)
        except ValueError as exc:
            ctx["error"] = str(exc)
        return templates.TemplateResponse("viewer_text_modal.html", ctx)
    if viewer == "image":
        return templates.TemplateResponse("viewer_image_modal.html", ctx)
    if viewer == "video":
        return templates.TemplateResponse("viewer_video_modal.html", ctx)
    if viewer == "book":
        return templates.TemplateResponse("viewer_book_modal.html", ctx)
    raise HTTPException(404, "No viewer for this file")


@router.get("/read")
def read(request: Request, path: str = "", conn=Depends(get_db)):
    """The book and PDF reader page, shown inside the viewer window (security_headers lets this one path be framed)."""
    target = explorer_files.resolve(conn, path)
    ext = target.suffix.lower().lstrip(".") if target else ""
    if target is None or not target.is_file() or explorer_files.VIEWERS.get(ext) != "book":
        raise HTTPException(404, "Not found")
    return templates.TemplateResponse("explorer_reader.html", {"request": request, "name": target.name, "kind": "book" if ext in ("epub", "mobi", "azw3", "fb2") else "fixed",
                                                               "src": "/explorer/files/open?" + urlencode({"path": path, "download": 1})})


@router.post("/save-text")
async def save_text(request: Request, conn=Depends(get_db)):
    payload = await request.json()
    try:
        explorer_files.write_text(conn, str(payload.get("path") or ""), str(payload.get("text") or ""))
    except (PermissionError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True})


@router.post("/save-image")
def save_image(path: str = Form(""), mode: str = Form("copy"), file: UploadFile = File(...), conn=Depends(get_db)):
    try:
        saved = explorer_files.save_image(conn, path, file.file, mode == "replace")
    except (PermissionError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "path": saved})


@router.get("/new-folder")
def new_folder_modal(request: Request, path: str = ""):
    return templates.TemplateResponse("explorer_files_modal.html", {"request": request, "mode": "folder", "path": path})


@router.post("/new-folder")
def new_folder(path: str = Form(""), name: str = Form(""), conn=Depends(get_db)):
    try:
        explorer_files.make_folder(conn, path, name)
    except (PermissionError, ValueError) as exc:
        return _back(path, error=str(exc))
    return _back(path)


@router.get("/upload")
def upload_modal(request: Request, path: str = ""):
    return templates.TemplateResponse("explorer_files_modal.html", {"request": request, "mode": "upload", "path": path})


@router.post("/upload")
def upload(request: Request, path: str = Form(""), files: list[UploadFile] = File([]), conn=Depends(get_db)):
    """The upload window posts a form; a drop from the desktop posts with fetch and gets JSON back."""
    fetched = request.headers.get("x-requested-with") == "fetch"
    saved = []
    try:
        for f in files:
            if f.filename:
                saved.append(explorer_files.save_upload(conn, path, f.filename, f.file))
    except (PermissionError, ValueError) as exc:
        return JSONResponse({"error": str(exc), "saved": saved}, status_code=400) if fetched else _back(path, error=str(exc))
    return JSONResponse({"ok": True, "saved": saved}) if fetched else _back(path)


@router.get("/rename")
def rename_modal(request: Request, path: str = ""):
    return templates.TemplateResponse("explorer_files_modal.html", {"request": request, "mode": "rename", "path": path, "name": path.rsplit("/", 1)[-1]})


@router.post("/rename")
def rename(path: str = Form(""), name: str = Form(""), conn=Depends(get_db)):
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    try:
        explorer_files.rename(conn, path, name)
    except (PermissionError, ValueError) as exc:
        return _back(folder, error=str(exc))
    return _back(folder)


@router.post("/move")
async def move(request: Request, conn=Depends(get_db)):
    payload = await request.json()
    moved = 0
    try:
        for rel in payload.get("paths") or []:
            explorer_files.move(conn, str(rel), str(payload.get("to") or ""))
            moved += 1
    except (PermissionError, ValueError) as exc:
        return JSONResponse({"error": str(exc), "moved": moved}, status_code=400)
    return JSONResponse({"ok": True, "moved": moved})


@router.get("/bin")
def bin_modal(request: Request, conn=Depends(get_db)):
    from .. import api_files

    rows = api_files.trash_list(conn)["items"]
    for r in rows:
        r["icon"] = "folder" if r["type"] == "folder" else explorer_files.ICONS.get(r["name"].rsplit(".", 1)[-1].lower() if "." in r["name"] else "", "file")
        r["from"] = r["origin"].rsplit("/", 1)[0] if "/" in r["origin"] else "Home"
        r["day"] = r["deleted"][:10]
    return templates.TemplateResponse("explorer_bin_modal.html", {"request": request, "rows": rows})


@router.post("/bin/{trash_id}/restore")
def bin_restore(trash_id: str, conn=Depends(get_db)):
    from .. import api_files
    from ..api_write import EditError

    try:
        api_files.trash_restore(conn, trash_id)
    except EditError as exc:
        return RedirectResponse("/explorer/files/bin?" + urlencode({"error": str(exc)}), status_code=303)
    return RedirectResponse("/explorer/files/bin?" + urlencode({"note": "Restored"}), status_code=303)


@router.post("/bin/{trash_id}/purge")
def bin_purge(trash_id: str, conn=Depends(get_db)):
    from .. import api_files
    from ..api_write import EditError

    try:
        api_files.trash_purge(conn, trash_id)
    except EditError as exc:
        return RedirectResponse("/explorer/files/bin?" + urlencode({"error": str(exc)}), status_code=303)
    return RedirectResponse("/explorer/files/bin?" + urlencode({"note": "Deleted for good"}), status_code=303)


@router.get("/thumbnail")
def thumbnail(path: str = "", size: int = 256, conn=Depends(get_db)):
    from fastapi.responses import Response

    from .. import api_files
    from ..api_write import EditError

    try:
        data = api_files.thumbnail(conn, path, size)
    except (EditError, OSError):
        raise HTTPException(404) from None
    return Response(data, media_type="image/png" if data.startswith(b"\x89PNG") else "image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
