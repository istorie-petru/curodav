"""main._seed_default_media and _upgrade_default_media: a fresh install gets the portrait and the nickname William and no
banners; a database seeded with the earlier defaults loses the seasonal, monthly and default banners and swaps the
earlier avatar and nickname, but only where they are still the earlier defaults. Both are plain (conn, pictures_dir)
functions, covered without booting the app."""

from __future__ import annotations

import base64
import hashlib

import pytest

from src import banner_files, db, main
from src.routers.dashboard import DISPLAY_NAME_KEY


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _pictures(tmp_path, names=("avatar.jpg",)):
    pics = tmp_path / "pictures"
    pics.mkdir(parents=True, exist_ok=True)
    for name in names:
        (pics / name).write_bytes(f"bytes-for-{name}".encode())
    return pics


class TestFreshInstall:
    def test_seeds_the_portrait_and_the_nickname(self, conn, tmp_path):
        main._seed_default_media(conn, _pictures(tmp_path))
        assert db.get_profile_photo(conn)["photo_type"] == "jpeg"
        assert db.get_app_meta(conn, DISPLAY_NAME_KEY) == "William"

    def test_seeds_no_banner(self, conn, tmp_path):
        main._seed_default_media(conn, _pictures(tmp_path))
        assert db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE) is None

    def test_does_not_reseed_once_the_flag_is_set(self, conn, tmp_path):
        pics = _pictures(tmp_path)
        main._seed_default_media(conn, pics)
        db.set_profile_photo(conn, "dXNlci1jaG9zZW4=", "png")
        main._seed_default_media(conn, pics)
        assert db.get_profile_photo(conn)["photo_type"] == "png"

    def test_missing_pictures_directory_does_not_raise(self, conn, tmp_path):
        main._seed_default_media(conn, tmp_path / "does-not-exist")
        assert db.get_profile_photo(conn) is None
        assert db.get_app_meta(conn, DISPLAY_NAME_KEY) == "William"


class TestUpgradeFromEarlierDefaults:
    def _old_install(self, conn, photo: bytes | None, header_version: str):
        db.set_app_meta(conn, main._DEFAULT_MEDIA_SEEDED_KEY, "1")
        if photo:
            db.set_profile_photo(conn, base64.b64encode(photo).decode(), "jpeg")
        header = {"kind": "upload", **banner_files.store(conn, b"header", "jpeg")}
        db.set_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE, {**header, "version": header_version})
        db.set_page_banner(conn, "__season_summer__", {"kind": "upload", **banner_files.store(conn, b"summer", "jpeg")})
        db.set_page_banner(conn, "__month_july__", {"kind": "upload", **banner_files.store(conn, b"july", "jpeg")})

    def test_earlier_defaults_are_replaced_and_seasonal_banners_removed(self, conn, tmp_path, monkeypatch):
        monkeypatch.setattr(main, "_OLD_AVATAR_MD5S", {hashlib.md5(b"old-avatar").hexdigest()})
        self._old_install(conn, b"old-avatar", next(iter(main._OLD_BANNER_VERSIONS)))
        db.set_app_meta(conn, DISPLAY_NAME_KEY, "Penguin")
        main._upgrade_default_media(conn, _pictures(tmp_path))
        assert base64.b64decode(db.get_profile_photo(conn)["photo_b64"]) == b"bytes-for-avatar.jpg"
        assert db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE) is None
        assert db.get_page_banner(conn, "__season_summer__") is None
        assert db.get_page_banner(conn, "__month_july__") is None
        assert db.get_app_meta(conn, DISPLAY_NAME_KEY) == "William"

    def test_a_photo_banner_and_nickname_the_user_chose_are_kept(self, conn, tmp_path):
        self._old_install(conn, b"mine", "abc123abc123")
        db.set_app_meta(conn, DISPLAY_NAME_KEY, "Ada")
        main._upgrade_default_media(conn, _pictures(tmp_path))
        assert base64.b64decode(db.get_profile_photo(conn)["photo_b64"]) == b"mine"
        assert db.get_page_banner(conn, db.PAGE_HEADER_BANNER_SCOPE)["version"] == "abc123abc123"
        assert db.get_app_meta(conn, DISPLAY_NAME_KEY) == "Ada"
        assert db.get_page_banner(conn, "__season_summer__") is None

    def test_runs_once(self, conn, tmp_path):
        self._old_install(conn, None, "abc123abc123")
        pics = _pictures(tmp_path)
        main._upgrade_default_media(conn, pics)
        db.set_app_meta(conn, DISPLAY_NAME_KEY, "Penguin")
        main._upgrade_default_media(conn, pics)
        assert db.get_app_meta(conn, DISPLAY_NAME_KEY) == "Penguin"
