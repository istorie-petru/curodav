"""The bell in the header (templates/_header_bell.html, static/notifications.js): stored notifications and the process list,
from src/notifications.py.

- GET  /notifications/summary          -> unread count, running count, the newest unread and the last finished process
- GET  /notifications/panel            -> the panel's HTML (Notifications and Processes tabs)
- GET  /notifications/{id}/open        -> marks it read and goes to its page
- POST /notifications/{id}/read        -> marks one read (a click opens its card in the panel)
- POST /notifications/quiet            -> keeps a quiet toast in the list (static/ui/kit/feedback.js), already read
- POST /notifications/read             -> all read
- POST /notifications/clear            -> the whole list removed, unread ones too
- POST /notifications/processes/clear  -> finished processes removed
- GET  /notifications/processes/{id}   -> one run, for the corner toast that follows it
- POST /notifications/processes/{id}/clear -> one finished run removed
- POST /notifications/processes/{id}/stop  -> asks a running run to stop (ok false when it cannot be stopped)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import notifications
from ..deps import get_db, templates

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/summary")
def summary(conn=Depends(get_db)):
    return JSONResponse(notifications.summary(conn), headers={"Cache-Control": "no-store"})


@router.get("/panel")
def panel(request: Request, tab: str = "notifications", conn=Depends(get_db)):
    return templates.TemplateResponse(
        "_notifications_panel.html",
        {"request": request, "tab": "processes" if tab == "processes" else "notifications",
         "items": notifications.latest(conn), "processes": notifications.processes(conn)},
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{ident}/open")
def open_one(ident: int, conn=Depends(get_db)):
    url = notifications.open_url(conn, ident)
    return RedirectResponse(url if url.startswith("/") and not url.startswith("//") else "/", status_code=303)


@router.post("/{ident}/read")
def read_one(ident: int, conn=Depends(get_db)):
    notifications.mark_read(conn, ident)
    return {"ok": True}


@router.post("/quiet")
async def keep_quiet(request: Request, conn=Depends(get_db)):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    notifications.quiet(conn, str(data.get("title") or ""), str(data.get("body") or ""), str(data.get("url") or ""))
    return {"ok": True}


@router.post("/read")
def read_all(conn=Depends(get_db)):
    notifications.mark_read(conn)
    return {"ok": True}


@router.post("/clear")
def clear(conn=Depends(get_db)):
    notifications.clear_all(conn)
    return {"ok": True}


@router.post("/processes/clear")
def clear_processes(conn=Depends(get_db)):
    notifications.clear_finished(conn)
    return {"ok": True}


@router.get("/processes/{ident}")
def one_process(ident: int, conn=Depends(get_db)):
    row = notifications.process(conn, ident)
    return JSONResponse(row or {"gone": True}, status_code=200 if row else 404, headers={"Cache-Control": "no-store"})


@router.post("/processes/{ident}/clear")
def clear_one_process(ident: int, conn=Depends(get_db)):
    notifications.clear_process(conn, ident)
    return {"ok": True}


@router.post("/processes/{ident}/stop")
def stop_process(ident: int, conn=Depends(get_db)):
    return {"ok": notifications.stop(conn, ident)}
