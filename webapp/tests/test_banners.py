"""Banner routes (routers/banners.py, 2026-08-09 onward).

Covers image serving (/banners/image) and the partial rendering paths for
uploaded banners and for legacy remote banners (set while the SearXNG
web-search feature existed). 2026-08-11: the search picker and its
/banners/set route were removed -- upload is the only way to set a new
banner -- but stored remote banners keep rendering, so those paths stay
covered."""

from __future__ import annotations

import base64
import hashlib
import io
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.responses import Response
from starlette.requests import Request

from src import db, deps
from src.routers import banners as banners_router
from src.routers import label_pages
from src.routers import calendar as calendar_router
from src.routers import contacts as contacts_router
from src.routers import dashboard as dashboard_router
from src.routers import labels as labels_router
from src.routers import projects as projects_router
from src.routers import spaces as spaces_router
from src.routers import tasks as tasks_router


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request(path="/", query=b""):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": query, "headers": []})


def _make_label(conn, name):
    db.upsert_label_config(conn, {"name": name, "color": "blue", "created_at": _now()})


class _FakeUploadFile:
    """Duck-types the bits of fastapi.UploadFile routers/banners.py's
    upload_banner actually touches (`.filename`, `.content_type`,
    `.file.read()`) -- calling the route function directly (not through a
    real TestClient/multipart request) needs something UploadFile-shaped,
    not a real UploadFile (which wants an ASGI request to build)."""

    def __init__(self, data: bytes, content_type: str, filename: str = "x.jpg"):
        self.filename = filename
        self.content_type = content_type
        self.file = io.BytesIO(data)


def _set_remote(
    conn, *, cached=False, scope="", image_url="https://cdn.example.com/pic.jpg"
):
    """Store a remote banner directly (bypassing the network fetch) so the
    image-serving/template tests can build the exact state they need."""
    banner = {"kind": "remote", "image_url": image_url}
    if cached:
        data = b"cached-banner-bytes"
        banner.update(
            {
                "image_b64": base64.b64encode(data).decode("ascii"),
                "image_type": "jpeg",
                "version": hashlib.md5(data).hexdigest()[:12],
            }
        )
    db.set_page_banner(conn, scope, banner)
    return banner


class TestBannerImageServesCachedBytes:
    """/banners/image serves the locally-stored bytes for any banner that
    has them -- uploaded, or a legacy remote banner that was downloaded and
    cached at set time -- with the immutable cache header. Hotlink-only
    legacy remote banners 404 here; they were never meant to hit this
    route."""

    def test_serves_cached_remote_bytes(self, conn):
        _set_remote(conn, cached=True)
        resp = banners_router.banner_image(scope="", conn=conn)
        assert isinstance(resp, Response)
        assert resp.body == b"cached-banner-bytes"
        assert resp.media_type == "image/jpeg"
        assert resp.headers["cache-control"] == "public, max-age=31536000, immutable"

    def test_serves_uploaded_bytes(self, conn):
        db.set_page_banner(
            conn,
            "",
            {
                "kind": "upload",
                "image_b64": base64.b64encode(b"uploaded").decode("ascii"),
                "image_type": "png",
                "version": "abc",
            },
        )
        resp = banners_router.banner_image(scope="", conn=conn)
        assert resp.body == b"uploaded"
        assert resp.media_type == "image/png"

    def test_404_for_hotlink_only_remote(self, conn):
        _set_remote(conn, cached=False)
        with pytest.raises(HTTPException) as excinfo:
            banners_router.banner_image(scope="", conn=conn)
        assert excinfo.value.status_code == 404

    def test_404_when_no_banner(self, conn):
        with pytest.raises(HTTPException) as excinfo:
            banners_router.banner_image(scope="", conn=conn)
        assert excinfo.value.status_code == 404


class TestBannerPartialRendering:
    """_page_banner.html / banner_editor.html render a banner with a
    version through /banners/image and only hotlink legacy no-version
    remote banners."""



    def test_editor_preview_uses_served_url_for_cached_remote(self, conn):
        _set_remote(conn, cached=True)
        body = banners_router.banner_editor(_request("/banners/editor"), conn=conn).body.decode()
        assert "/banners/image?scope=" in body
        assert "cdn.example.com" not in body


class TestBannerUploadUsesCropEditor:
    """2026-08-29 (direct request: "add the ability to crop, move, aspect
    ratio modal window after all image uploads") -- the banner upload
    input now wires into the same interactive crop editor
    (static/avatar_cropper.js) contact photos/the profile picture already
    had, instead of the old silent-resize CCBannerUpload.onFile (removed
    from app.js entirely)."""

    def test_upload_input_carries_the_cropper_class(self, conn):
        body = banners_router.banner_editor(_request("/banners/editor"), conn=conn).body.decode()
        assert 'class="banner-upload-input"' in body

    def test_upload_input_no_longer_has_the_old_inline_onchange(self, conn):
        # Checked against the exact removed attribute, not a bare
        # substring -- this template's own comment legitimately mentions
        # CCBannerUpload.onFile in prose while explaining the removal.
        body = banners_router.banner_editor(_request("/banners/editor"), conn=conn).body.decode()
        assert 'onchange="window.CCBannerUpload' not in body
        assert 'class="banner-upload-input"' in body
        assert 'name="banner_file"' in body
        assert "data-upload-zone" in body


class TestBannerUploadImageSniffing:
    """2026-09-07 fix (flagged in an earlier audit): upload_banner used to
    trust the browser-supplied Content-Type header alone -- an
    unauthenticated POST (this app has no auth) could claim "image/jpeg"
    for any bytes at all. Now the actual bytes are sniffed
    (src/image_sniff.py) and must match a real image signature."""

    def test_rejects_bytes_that_dont_match_any_real_image_signature(self, conn):
        fake = _FakeUploadFile(b"not-an-image-at-all", "image/jpeg")
        with pytest.raises(HTTPException) as excinfo:
            banners_router.upload_banner(scope="", page_url="", banner_file=fake, conn=conn)
        assert excinfo.value.status_code == 400
        assert db.get_page_banner(conn, "") is None

    def test_accepts_real_jpeg_magic_bytes(self, conn):
        data = b"\xff\xd8\xff\xe0" + b"rest-of-a-jpeg"
        fake = _FakeUploadFile(data, "image/jpeg")
        banners_router.upload_banner(scope="", page_url="", banner_file=fake, conn=conn)
        banner = db.get_page_banner(conn, "")
        assert banner["kind"] == "upload"
        assert banner["image_type"] == "jpeg"

    def test_stores_the_sniffed_type_even_when_the_header_claims_otherwise(self, conn):
        # Content-Type header says JPEG, bytes are really a PNG -- the
        # sniffed type wins, since the header is just an unverified claim.
        data = b"\x89PNG\r\n\x1a\n" + b"rest-of-a-png"
        fake = _FakeUploadFile(data, "image/jpeg")
        banners_router.upload_banner(scope="", page_url="", banner_file=fake, conn=conn)
        assert db.get_page_banner(conn, "")["image_type"] == "png"


class TestPageBannerDefaultFallback:
    """2026-08-29 (direct request): Home/Project/Space pages with no
    banner of their own now fall back to the single default set in
    Settings > Appearance (since 2026-12-13 the profile's banner, db.PROFILE_BANNER_SCOPE) instead of
    showing no banner at all -- routers/dashboard.py's
    _page_banner_context. A page's own banner (set via its own
    "Add/Change banner" edit-mode button) still overrides the default
    when present."""

    def test_home_falls_back_to_the_default_banner(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        resp = dashboard_router.dashboard_view(_request("/"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/default.jpg"
        assert resp.context["has_own_banner"] is False
        body = resp.body.decode()
        assert "/banners/image?scope=__profile__" in body

    def test_home_own_banner_shows_when_the_profile_has_none(self, conn):
        _set_remote(conn, cached=True, scope="", image_url="https://cdn.example.com/home-own.jpg")
        resp = dashboard_router.dashboard_view(_request("/"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/home-own.jpg"
        assert resp.context["has_own_banner"] is True
        body = resp.body.decode()
        # scope="" -> the querystring param is simply absent, not empty --
        # urlencode('') renders nothing after "scope=".
        assert "/banners/image?scope=&amp;v=" in body

    def test_home_no_default_no_own_banner_means_no_banner_at_all(self, conn):
        resp = dashboard_router.dashboard_view(_request("/"), conn=conn)
        assert resp.context["banner"] is None
        assert resp.context["has_own_banner"] is False
        assert 'class="page-banner"' not in resp.body.decode()

    def test_home_shows_the_profile_banner_over_its_own(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        _set_remote(conn, cached=True, scope="", image_url="https://cdn.example.com/home-own.jpg")
        resp = dashboard_router.dashboard_view(_request("/"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/default.jpg"

    def test_the_earlier_header_banner_becomes_the_profiles_once(self, conn):
        _set_remote(conn, cached=True, scope=db.PAGE_HEADER_BANNER_SCOPE, image_url="https://cdn.example.com/old.jpg")
        db.fold_header_banner(conn)
        db.fold_header_banner(conn)
        assert db.header_banner(conn)["image_url"] == "https://cdn.example.com/old.jpg"
        assert db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE) is None

    def test_the_fold_keeps_a_profile_banner_already_there(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/mine.jpg")
        _set_remote(conn, cached=True, scope=db.PAGE_HEADER_BANNER_SCOPE, image_url="https://cdn.example.com/old.jpg")
        db.fold_header_banner(conn)
        assert db.header_banner(conn)["image_url"] == "https://cdn.example.com/mine.jpg"
        assert db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE) is None

    def test_removing_a_page_own_banner_reverts_to_the_default(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        _set_remote(conn, cached=True, scope="", image_url="https://cdn.example.com/home-own.jpg")
        banners_router.remove_banner(scope="", page_url="/", conn=conn)
        resp = dashboard_router.dashboard_view(_request("/"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/default.jpg"
        assert resp.context["has_own_banner"] is False


class TestBannerForTask:
    """db.banner_for_task -- 2026-08-30 (direct request, tasks/kanban banner
    strip + task detail modal header): resolves which of a task's own
    label(s)/Project/Space banner wins, by priority. No new storage --
    every case below just sets the ordinary per-label banner
    (db.set_page_banner, the same one a label's own generated page shows)
    and checks banner_for_task picks the right one back up."""

    def test_no_banner_anywhere_resolves_to_none(self, conn):
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": [], "created_at": _now()})
        task = db.get_task(conn, "t1")
        assert db.banner_for_task(conn, task) is None

    def test_a_plain_labels_own_banner_wins(self, conn):
        _make_label(conn, "Client call")
        _set_remote(conn, cached=True, scope="Client call", image_url="https://cdn.example.com/label.jpg")
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Client call"], "created_at": _now()})
        task = db.get_task(conn, "t1")
        banner = db.banner_for_task(conn, task)
        assert banner["image_url"] == "https://cdn.example.com/label.jpg"

    def test_falls_back_to_the_project_labels_banner(self, conn):
        db.upsert_label_config(conn, {"name": "Garden", "is_project": 1, "page_type": "sections", "created_at": _now()})
        _set_remote(conn, cached=True, scope="Garden", image_url="https://cdn.example.com/project.jpg")
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Garden"], "created_at": _now()})
        task = db.get_task(conn, "t1")
        banner = db.banner_for_task(conn, task)
        assert banner["image_url"] == "https://cdn.example.com/project.jpg"

    def test_falls_back_to_the_projects_group_banner(self, conn):
        # Slice c (2026-09-25): was the project's parent Space's banner.
        db.upsert_label_config(conn, {"name": "Garden", "is_project": 1, "label_group": "Home", "created_at": _now()})
        _set_remote(conn, cached=True, scope="group:Home", image_url="https://cdn.example.com/space.jpg")
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Garden"], "created_at": _now()})
        task = db.get_task(conn, "t1")
        banner = db.banner_for_task(conn, task)
        assert banner["image_url"] == "https://cdn.example.com/space.jpg"

    def test_a_plain_label_banner_beats_the_project_and_space_banners(self, conn):
        db.upsert_label_config(conn, {"name": "Home", "generate_space": 1, "created_at": _now()})
        db.upsert_label_config(conn, {"name": "Garden", "is_project": 1, "parent_name": "Home", "created_at": _now()})
        _make_label(conn, "Urgent")
        _set_remote(conn, cached=True, scope="Home", image_url="https://cdn.example.com/space.jpg")
        _set_remote(conn, cached=True, scope="Garden", image_url="https://cdn.example.com/project.jpg")
        _set_remote(conn, cached=True, scope="Urgent", image_url="https://cdn.example.com/label.jpg")
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Garden", "Urgent"], "created_at": _now()})
        task = db.get_task(conn, "t1")
        banner = db.banner_for_task(conn, task)
        assert banner["image_url"] == "https://cdn.example.com/label.jpg"

    def test_project_with_no_parent_space_and_no_own_banner_resolves_to_none(self, conn):
        db.upsert_label_config(conn, {"name": "Garden", "is_project": 1, "page_type": "sections", "created_at": _now()})
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Garden"], "created_at": _now()})
        task = db.get_task(conn, "t1")
        assert db.banner_for_task(conn, task) is None


class TestBannerGlobalDefaultFallback:
    """There are no seasonal or monthly banners. A task or event with no label banner of its own takes the global
    default the user set in Settings, if any (db._SEASON_DATE_FIELD lists the types that fall back to it); a contact
    never does."""

    def _task(self, conn, tags=()):
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": list(tags),
                              "due_at": "2026-07-15", "created_at": _now()})
        return db.get_task(conn, "t1")

    def test_a_labels_own_banner_beats_the_global_default(self, conn):
        _make_label(conn, "Client call")
        _set_remote(conn, cached=True, scope="Client call", image_url="https://cdn.example.com/label.jpg")
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        assert db.banner_for_task(conn, self._task(conn, ["Client call"]))["image_url"] == "https://cdn.example.com/label.jpg"

    def test_task_falls_back_to_the_global_default(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        banner = db.banner_for_task(conn, self._task(conn))
        assert banner["image_url"] == "https://cdn.example.com/default.jpg"
        assert banner["scope"] == db.PROFILE_BANNER_SCOPE

    def test_no_default_means_no_banner(self, conn):
        assert db.banner_for_task(conn, self._task(conn)) is None

    def test_event_falls_back_to_the_global_default(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        db.upsert_event(conn, {"uid": "e1", "title": "e1", "description": "", "start_at": "2026-01-10T09:00:00", "status": "active",
                               "all_day": False, "created_at": _now(), "updated_at": _now()})
        assert db.banner_for_object(conn, "event", db.get_event(conn, "e1"))["image_url"] == "https://cdn.example.com/default.jpg"

    def test_contact_never_takes_the_default(self, conn):
        _set_remote(conn, cached=True, scope=db.PROFILE_BANNER_SCOPE, image_url="https://cdn.example.com/default.jpg")
        db.upsert_contact(conn, {"uid": "c1", "full_name": "Ada Lovelace", "created_at": _now(), "updated_at": _now()})
        assert db.banner_for_object(conn, "contact", db.get_contact(conn, "c1")) is None


class TestBannerRendersOnTaskDetailAndKanban:
    """The consumers of db.banner_for_task/db.banner_for_object besides a
    label's own generated page (2026-08-30 direct request for tasks/kanban;
    2026-09-03 direct request generalized the resolution to every detail
    modal's cover banner -- "I like variant B so much I want it to be the
    baseline for all view modal windows"): task_detail.html's (and now
    event_detail.html's/contact_detail.html's) cover banner, and
    project_detail.html's Kanban cards. 2026-09-03: task_detail.html's old
    standalone `.detail-modal-banner` body strip is gone -- the resolved
    image now renders inside the shared `.detail-cover` (`.detail-cover-img`)
    in the header instead, so these two tests assert the new class/location."""

    def test_task_detail_shows_the_gradient_fallback_by_default(self, conn):
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": [], "created_at": _now()})
        resp = tasks_router.task_detail("t1", _request("/tasks/t1"), conn=conn)
        assert resp.context["banner"] is None
        body = resp.body.decode()
        assert 'class="detail-cover-fill"' in body
        assert "detail-cover-img" not in body

    def test_task_detail_shows_the_resolved_label_banner(self, conn):
        # cached=False (the default) -- a hotlink-only legacy remote banner
        # with no local bytes, so the template's own image_url fallback
        # branch is what's under test here (the version/served-bytes
        # branch is covered by test_serves_uploaded_bytes et al above).
        _make_label(conn, "Client call")
        _set_remote(conn, scope="Client call", image_url="https://cdn.example.com/label.jpg")
        db.upsert_task(conn, {"uid": "t1", "title": "t1", "description": "", "status": "active", "tags": ["Client call"], "created_at": _now()})
        resp = tasks_router.task_detail("t1", _request("/tasks/t1"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/label.jpg"
        body = resp.body.decode()
        assert 'class="detail-cover-img"' in body
        assert 'src="https://cdn.example.com/label.jpg"' in body
        assert "detail-cover-fill" not in body

    def test_event_detail_shows_the_resolved_label_banner(self, conn):
        # db.banner_for_object generalized from db.banner_for_task
        # 2026-09-03 -- events now resolve the same way, wired up in
        # routers/calendar.py's event_detail (STATE.md had flagged this as
        # "generalizes, just not wired to event_detail.html yet").
        _make_label(conn, "Work")
        _set_remote(conn, scope="Work", image_url="https://cdn.example.com/work.jpg")
        db.upsert_event(
            conn,
            {
                "uid": "e1", "title": "e1", "description": "", "start_at": "2026-09-04T09:00:00",
                "status": "active", "all_day": False, "created_at": _now(), "updated_at": _now(),
            },
        )
        db.set_object_labels(conn, "event", "e1", ["Work"])
        resp = calendar_router.event_detail("e1", _request("/events/e1"), conn=conn)
        assert resp.context["banner"]["image_url"] == "https://cdn.example.com/work.jpg"
        body = resp.body.decode()
        assert 'class="detail-cover-img"' in body
        assert 'src="https://cdn.example.com/work.jpg"' in body

    def test_contact_detail_falls_back_to_a_stable_color_when_no_banner(self, conn):
        db.upsert_contact(conn, {"uid": "c1", "full_name": "Ada Lovelace", "created_at": _now(), "updated_at": _now()})
        resp = contacts_router.contact_detail("c1", _request("/contacts/c1"), conn=conn)
        assert resp.context["banner"] is None
        body = resp.body.decode()
        assert 'class="detail-cover-fill"' in body
        # deps._stable_color("c1") is deterministic, so this is exact, not
        # just "some cal-accent value is present."
        assert f"--cover-accent:var(--cal-accent-{deps._stable_color('c1')})" in body




class TestNarrowDashboardHeaders:
    """2026-09-25 (ui-cleanup item 2): Home, label and group pages render
    the narrow header (_page_header_narrow.html) instead of the full hero
    banner; each keeps its own uploaded banner as the strip's background
    (Peter: "keep per-page images"), falling back to the Settings default.
    No avatar anywhere."""



    def test_group_page_uses_the_group_key(self, conn):
        db.upsert_label_config(conn, {"name": "Maths", "label_group": "Uni"})
        _set_remote(conn, cached=True, scope="group:Uni")
        body = label_pages.group_page("Uni", _request("/groups/Uni"), conn=conn).body.decode()
        assert "/banners/image?scope=group%3AUni&amp;v=" in body

    def test_home_has_no_avatar_even_with_a_photo(self, conn):
        db.set_profile_photo(conn, base64.b64encode(b"img").decode("ascii"), "jpeg")
        _set_remote(conn, cached=True, scope="")
        body = dashboard_router.dashboard_view(_request("/"), conn=conn).body.decode()
        assert 'class="page-header-narrow has-banner"' in body
        assert "page-banner-avatar" not in body and "avatar-hero" not in body


def test_a_board_reads_each_banner_once_and_its_cards_match_the_single_card(conn):
    db.upsert_label_config(conn, {"name": "Thesis", "is_project": 1})
    db.set_page_banner(conn, "Thesis", {"kind": "remote", "image_url": "https://example.org/a.jpg"})
    for uid in ("a", "b"):
        db.upsert_task(conn, {"uid": uid, "title": uid, "description": "", "status": "active", "tags": ["Thesis", "Reading"],
                              "created_at": "2026-12-01T10:00:00+00:00"})
    tasks = [t for t in db.list_tasks(conn) if t["uid"] in ("a", "b")]
    banners: dict = {}
    strips = [db.card_strip(conn, t, banners) for t in tasks]
    assert strips == [db.card_strip(conn, db.get_task(conn, t["uid"])) for t in tasks]
    assert strips[0]["project"] == "Thesis" and strips[0]["banner"]["scope"] == "Thesis" and list(banners) == ["Thesis"]
