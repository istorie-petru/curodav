"""Pages and data are sent compressed; songs, videos, pictures and archives go out as they are, so a Range request stays one."""

from __future__ import annotations

from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route
from starlette.testclient import TestClient

from src.response_gzip import TextGZipMiddleware, stored


def _client():
    def page(request):
        return Response("<p>words</p>" * 500, media_type="text/html")

    def song(request):
        return Response(b"\x00\x01" * 5000, status_code=206, media_type="audio/mpeg", headers={"Content-Range": "bytes 0-9999/10000"})

    def drawing(request):
        return Response("<svg></svg>" * 500, media_type="image/svg+xml")

    app = Starlette(routes=[Route("/page", page), Route("/song", song), Route("/drawing", drawing)])
    app.add_middleware(TextGZipMiddleware, minimum_size=1024, compresslevel=6)
    return TestClient(app)


def test_a_page_is_compressed():
    r = _client().get("/page", headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and r.text.startswith("<p>words")


def test_a_song_goes_out_as_it_is_with_its_length():
    r = _client().get("/song", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in r.headers
    assert r.status_code == 206 and r.headers["content-length"] == "10000" and len(r.content) == 10000


def test_svg_is_text_and_is_compressed():
    assert _client().get("/drawing", headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"


def test_which_types_are_stored():
    assert stored("audio/flac") and stored("video/mp4") and stored("image/jpeg") and stored("application/zip; charset=binary")
    assert not stored("image/svg+xml") and not stored("text/html; charset=utf-8") and not stored("application/json")
