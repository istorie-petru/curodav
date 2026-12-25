"""FastAPI entrypoint. Wires together config, the SQLite database, the
background schedulers, and the routers (calendar, tasks,
contacts). Styling deliberately deferred -- see webapp/README.md -- this
is about full CRUD functionality first."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from .log import get_logger
from . import banner_files, db, modules, perf, release, reminders, response_gzip, tags, uploads
from .auth import AuthMiddleware, CSRFMiddleware
from .config import apply_persisted_timezone, load_settings
from .security_headers import SecurityHeadersMiddleware

logging.basicConfig(level=logging.INFO)
logger = get_logger(__name__)

_BASE_DIR = Path(__file__).resolve().parent

_PICTURES_DIR = _BASE_DIR.parent.parent / "assets"
_DEFAULT_MEDIA_SEEDED_KEY = "default_media_seeded_v1"
_DEFAULT_AVATAR_FILE = "avatar.jpg"
_DEFAULT_NICKNAME = "William"
_DEFAULT_MEDIA_V3_KEY = "default_media_v3_william"
# Defaults shipped earlier, so the swap only replaces an image that is still one of them, never one the user chose:
# md5 of the avatar bytes (the first jpeg, the penguin) and the first 12 hex of a banner's md5 (the first banner, the mountain).
_OLD_AVATAR_MD5S = {"1e851bfa496ecc97cca6bbb3beea5842", "4c8f7c2e53f2960d4b2b66cc8d5f6ad1"}
_OLD_BANNER_VERSIONS = {"612f265a2fa9", "91a7029381d5"}
_OLD_NICKNAMES = {"Penguin"}


def _seed_default_media(conn: sqlite3.Connection, pictures_dir: Path = _PICTURES_DIR) -> None:
    """Gives a fresh install its profile picture and nickname, once. There are no default banners: a page without a
    banner shows the accent color.

    Gated on a one-time app_meta flag, checked and set unconditionally so this only ever attempts the seed once per
    database -- a value the user has since edited or removed in Settings is never re-applied. A missing or unreadable
    file is skipped with a warning rather than aborting startup."""
    if db.get_app_meta(conn, _DEFAULT_MEDIA_SEEDED_KEY):
        return
    avatar_path = pictures_dir / _DEFAULT_AVATAR_FILE
    try:
        db.set_profile_photo(conn, base64.b64encode(avatar_path.read_bytes()).decode("ascii"), "jpeg")
    except OSError:
        logger.warning("Default media seed: could not read %s, skipping", avatar_path)
    _set_default_nickname(conn)
    db.set_app_meta(conn, _DEFAULT_MEDIA_SEEDED_KEY, "1")
    db.set_app_meta(conn, _DEFAULT_MEDIA_V3_KEY, "1")


def _set_default_nickname(conn: sqlite3.Connection) -> None:
    from .routers.dashboard import DISPLAY_NAME_KEY

    if db.get_app_meta(conn, DISPLAY_NAME_KEY) in (None, "", *_OLD_NICKNAMES):
        db.set_app_meta(conn, DISPLAY_NAME_KEY, _DEFAULT_NICKNAME)


def _drop_banner(conn: sqlite3.Connection, key: str) -> None:
    """Empties one stored banner, and deletes its image file when no other banner still uses it."""
    import json

    try:
        banner = json.loads(db.get_app_meta(conn, key) or "{}")
    except (ValueError, TypeError):
        banner = {}
    db.set_app_meta(conn, key, "")
    name = banner.get("image_file") if isinstance(banner, dict) else None
    directory = banner_files.banners_dir(conn)
    if not name or directory is None:
        return
    if conn.execute("SELECT 1 FROM app_meta WHERE key LIKE ? AND value LIKE ? LIMIT 1", ("page_banner_%", f'%"{name}"%')).fetchone():
        return
    (directory / Path(name).name).unlink(missing_ok=True)


def _upgrade_default_media(conn: sqlite3.Connection, pictures_dir: Path = _PICTURES_DIR) -> None:
    """Once per database that was seeded with the earlier defaults: the seasonal and monthly banners go, the default
    page banner goes where it is still an earlier default, the portrait and the nickname William replace the earlier
    defaults where those are still in place."""
    if db.get_app_meta(conn, _DEFAULT_MEDIA_V3_KEY) or not db.get_app_meta(conn, _DEFAULT_MEDIA_SEEDED_KEY):
        return
    for (key,) in conn.execute("SELECT key FROM app_meta WHERE key LIKE 'page_banner___season_%' OR key LIKE 'page_banner___month_%'").fetchall():
        _drop_banner(conn, key)
    header = db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE)
    if header and header.get("version") in _OLD_BANNER_VERSIONS:
        _drop_banner(conn, "page_banner_" + db.PAGE_HEADER_BANNER_SCOPE)
    photo = db.get_profile_photo(conn)
    avatar_path = pictures_dir / _DEFAULT_AVATAR_FILE
    if photo and avatar_path.exists():
        try:
            if hashlib.md5(base64.b64decode(photo["photo_b64"])).hexdigest() in _OLD_AVATAR_MD5S:
                db.set_profile_photo(conn, base64.b64encode(avatar_path.read_bytes()).decode("ascii"), "jpeg")
        except ValueError:
            pass
    _set_default_nickname(conn)
    db.set_app_meta(conn, _DEFAULT_MEDIA_V3_KEY, "1")


class _VersionedStaticFiles(StaticFiles):
    """Plain StaticFiles sets no Cache-Control at all, so browsers fall
    back to heuristic caching -- inconsistent across browsers and the
    reason a hard refresh used to be needed to see a CSS/JS change. Every
    static URL is now cache-busted (deps.py's `static_url()` appends the
    file's mtime as `?v=...`), which makes a long, aggressive cache
    completely safe: the URL itself changes whenever the file's content
    does, so a stale cached response can never be served under the URL a
    freshly-rendered page actually asks for. `immutable` additionally
    tells supporting browsers not to even revalidate (no conditional GET)
    for the lifetime of that specific `?v=...` URL."""

    async def get_response(self, path: str, scope: Scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    boot = time.perf_counter()
    steps: dict[str, float] = {}
    settings = load_settings()

    with db.connect(settings.db_path) as _conn:
        apply_persisted_timezone(_conn)
        try:
            _seed_default_media(_conn)
            _upgrade_default_media(_conn)
            db.fold_header_banner(_conn)
        except Exception:
            logger.exception("Default media seed failed; continuing without it")
        from . import auth as auth_core

        auth_core.ensure_recovery_token(_conn)
        from . import modules as _modules

        _modules.load_stored(_conn)
    from . import module_workers

    module_workers.start_enabled()
    module_workers.start_autostart_services(settings.db_path)
    app.state.settings = settings
    steps["database"] = time.perf_counter() - boot

    from . import notifications

    with db.connect(settings.db_path, reuse_schema=True) as conn:
        notifications.end_interrupted(conn)
    _reminder_thread, reminder_stop = reminders.start_scheduler(settings.db_path)
    perf_stop = perf.start_flusher(settings.db_path)
    from . import auto_backups

    backup_stop = auto_backups.start_scheduler(settings.db_path, settings.backup_dir)
    from . import files_tree

    tree_stop = files_tree.start_scheduler(settings.db_path)
    from . import syncthing_service

    syncthing_stop = syncthing_service.start_scheduler(settings.db_path)
    from . import feeds

    feeds_stop = feeds.start_scheduler(settings.db_path)
    from . import maintenance

    care_stop = maintenance.start_scheduler(settings.db_path)
    from . import outside

    outside.bind(Path(settings.db_path).parent)
    system_temp = tempfile.tempdir
    if not os.environ.get("TMPDIR"):
        tempfile.tempdir = str(uploads.temp_dir())  # an upload is spooled to disk beside the data: /tmp may be held in memory

    total_ms = (time.perf_counter() - boot) * 1000
    breakdown = ", ".join(f"{name} {round(seconds * 1000)} ms" for name, seconds in steps.items())
    perf.record("startup", "ready", total_ms, breakdown)
    logger.info("Ready to serve after %d ms (%s)", round(total_ms), breakdown)
    for name, seconds in steps.items():
        perf.record("startup", name, seconds * 1000)

    yield

    module_workers.stop_all()
    module_workers.stop_all_services()
    reminder_stop.set()
    perf_stop.set()
    backup_stop.set()
    tree_stop.set()
    syncthing_stop.set()
    feeds_stop.set()
    care_stop.set()
    syncthing_service.stop()
    tempfile.tempdir = system_temp


def create_app() -> FastAPI:
    app = FastAPI(title="Curodav", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)  # the API is described only to someone signed in (routers/api_clients.py)

    # Every page here is server-rendered HTML built fresh from the SQLite
    # cache on each request (Tasks/Contacts/Calendar all read live DB
    # state) -- deliberately NOT cached at the HTTP level the way
    # /static now is (_VersionedStaticFiles below), since a cached page
    # would mean editing a task and then seeing the old version on the
    # next load until the cache expired. That staleness risk is the
    # actual reason full-page caching isn't the fix here, even though
    # these pages can get large (a Tasks table with ~15 rows -- each with
    # its own inline status/importance/urgency <select> full of <option>s
    # plus a handful of inline <svg> icons -- runs to ~75KB uncompressed,
    # confirmed by measuring one directly).
    #
    # gzip is the right lever instead: it doesn't cache anything (every
    # request still hits the DB and re-renders), it just shrinks what's
    # actually sent over the wire before the browser can start painting.
    # HTML/SVG compress very well (highly repetitive markup, as above) --
    # typically 70-85% smaller -- which directly cuts the transfer time
    # behind the "large page = brief blank screen" symptom without any of
    # caching's staleness risk. `minimum_size` skips compressing the tiny
    # JSON responses (e.g. /tasks/{uid}/update-field) where gzip's own
    # overhead would net-lose.
    # Level 6 is nearly as small as 9 for HTML at a fraction of the time; files that are compressed already go out as they are.
    app.add_middleware(response_gzip.TextGZipMiddleware, minimum_size=1024, compresslevel=6)

    @app.middleware("http")
    async def _remember_request(request, call_next):
        from . import terminology

        token = terminology.current_request.set(request)
        try:
            return await call_next(request)
        finally:
            terminology.current_request.reset(token)

    app.add_middleware(uploads.ChunkedUploadMiddleware)  # added first, so sign-in and CSRF run before it

    app.add_middleware(CSRFMiddleware)

    app.add_middleware(AuthMiddleware)

    app.add_middleware(SecurityHeadersMiddleware)

    app.add_middleware(perf.TimingMiddleware)

    from .apps.forward import AppForwardMiddleware

    app.add_middleware(AppForwardMiddleware)  # outermost: an app beside the hub (Captures) signs its own people in

    from .api_log import ApiFailureMiddleware

    app.add_middleware(ApiFailureMiddleware)  # around all of it, so every failed API call is written down with its reason

    app.mount("/static", _VersionedStaticFiles(directory=_BASE_DIR / "static"), name="static")

    from .routers import auth, banners, calendar, contacts, dashboard, defaults, export, habits, label_pages, labels, perf as perf_router, projects,  push, pwa, quick_capture, search, secretariat_page, settings, spaces, sync_api, tasks, taxonomy, time_allocations, timeline

    @app.exception_handler(StarletteHTTPException)
    async def http_error_page(request: Request, exc: StarletteHTTPException):
        wants_html = "text/html" in request.headers.get("accept", "") and request.headers.get("x-requested-with") != "fetch"
        if exc.status_code == 404 and wants_html and not request.url.path.startswith("/static"):
            from .deps import templates

            return templates.TemplateResponse(request, "not_found.html", {}, status_code=404)
        return await http_exception_handler(request, exc)

    @app.exception_handler(tags.SpaceConflict)
    async def space_conflict(request: Request, exc: tags.SpaceConflict):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        api = request.url.path.startswith("/api/")
        if api and (isinstance(exc, FileNotFoundError) or (isinstance(exc, RuntimeError) and "does not exist" in str(exc))):
            # a file removed or moved by a sync between finding it and sending it: the phone apps get a plain "not found"
            logger.warning("File gone while answering %s %s", request.method, request.url.path)
            return JSONResponse({"detail": {"error": "not_found", "message": "The file is missing on the server."}}, status_code=404)
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        if api:
            return JSONResponse({"detail": {"error": "server_error", "message": "Something went wrong. It was logged."}}, status_code=500)
        return JSONResponse({"detail": "Something went wrong. It was logged."}, status_code=500)

    @app.get("/health")
    def health(deep: int = 0):
        """Answers while the app serves. `?deep=1` adds the background jobs (heartbeat.py) and answers 503 while one has stopped:
        the server's watchdog restarts the app then, which brings every job back."""
        if not deep:
            return {"status": "ok", "version": release.VERSION}
        from . import heartbeat

        stopped = heartbeat.stopped()
        body = {"status": "stopped jobs" if stopped else "ok", "version": release.VERSION, "stopped": stopped, "jobs": heartbeat.status()}
        return JSONResponse(body, status_code=503 if stopped else 200)

    app.include_router(auth.router)
    from .routers import settings_api_access, settings_backups, settings_language, settings_two_step, settings_web_apps

    app.include_router(settings_api_access.router)
    app.include_router(settings_two_step.router)
    app.include_router(settings_backups.router)
    app.include_router(settings_language.router)
    from .routers import api_art, api_clients, api_contacts, api_crashes, api_feeds, api_hub, api_images, api_music, api_music_care, api_habits, api_notebook, api_notifications, api_plack, api_sync, api_teaching, api_v1, api_video, picker, mcp as mcp_router, oauth, sync_pipe, web_tokens

    app.include_router(oauth.router)
    app.include_router(web_tokens.router)
    app.include_router(api_clients.router)
    app.include_router(api_v1.router)
    app.include_router(api_crashes.router)
    app.include_router(api_contacts.router)
    app.include_router(api_feeds.router)
    app.include_router(api_music.router)
    app.include_router(api_music_care.router)
    app.include_router(api_video.router)
    app.include_router(api_plack.router)
    app.include_router(api_habits.router)
    app.include_router(api_teaching.router)
    app.include_router(api_art.router)
    app.include_router(api_images.router)
    app.include_router(picker.router)
    app.include_router(api_notebook.router)
    app.include_router(api_notifications.router)
    app.include_router(api_hub.router)
    app.include_router(api_sync.router)
    app.include_router(sync_pipe.router)  # the Curodav pipe, outside /api/v1 (canon 5.1, FS-9)
    app.include_router(mcp_router.router)
    app.include_router(dashboard.router)
    app.include_router(search.router)
    app.include_router(sync_api.router)
    app.include_router(pwa.router)
    app.include_router(time_allocations.router)
    app.include_router(calendar.router)
    app.include_router(calendar.events_router)
    # timeline.router's literal routes (/tasks/timeline, /tasks/timeline/
    # create) must be registered BEFORE tasks.router -- tasks.router
    # defines a catch-all GET /tasks/{uid} (task_detail) that would
    # otherwise match "/tasks/timeline" first (uid="timeline") and shadow
    # this router's own /tasks/timeline entirely, since FastAPI tries
    # routes in registration order across routers, not just within one.
    # Confirmed the hard way: without this ordering, GET /tasks/timeline
    # silently rendered task_detail.html's "Task not found" page instead
    # of the Timeline view.
    app.include_router(timeline.router)
    app.include_router(tasks.router)
    app.include_router(contacts.router)
    app.include_router(quick_capture.router)
    app.include_router(taxonomy.router)

    from .routers import sound

    app.middleware("http")(sound.host_home)

    from . import module_apps  # noqa: F401  (declares the core apps' routers and file types)

    modules.mount(app)

    app.include_router(taxonomy.settings_router)
    app.include_router(taxonomy.calendar_router)
    app.include_router(labels.router)
    app.include_router(labels.projects_settings_router)
    app.include_router(label_pages.groups_settings_router)
    app.include_router(label_pages.router)
    app.include_router(label_pages.group_router)
    app.include_router(spaces.router)
    app.include_router(projects.router)
    app.include_router(habits.router)
    app.include_router(defaults.router)
    app.include_router(push.router)
    from .routers import notifications_page

    app.include_router(notifications_page.router)
    app.include_router(perf_router.router)
    app.include_router(banners.router)
    app.include_router(settings_web_apps.router)
    app.include_router(settings.router)
    app.include_router(export.router)
    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run("src.main:app", host=listen_host(load_settings()), port=8000, reload=False)


def listen_host(settings) -> str:
    """`CC_HOST` when set. Else a local run without a login is reachable from this machine only."""
    from . import secret_store

    if os.environ.get("CC_HOST"):
        return os.environ["CC_HOST"]
    login = (settings.auth_username and settings.auth_password) or secret_store.has_login(settings.db_path)
    return "0.0.0.0" if settings.deploy_mode != "local" or login else "127.0.0.1"


if __name__ == "__main__":
    main()
