"""Folder sync for Curodav for GNOME (src/routers/api_sync.py, canon 5.1): sealed shut. No bearer token reaches it, whatever its
scopes; until the in-person device pairing (FS-8) is built, every call is the plain 404 of a missing page. The server side of
sharing (syncthing_service.share_kind) is ready for it."""

from __future__ import annotations

import pytest

from src import access_tokens, syncthing_service as st
from tests.test_api_access import _bearer, _conn, app_client  # noqa: F401
from tests.test_syncthing_libraries import FakeSyncthing

DESKTOP = "ABCDEFG-HIJKLMN-OPQRSTU-VWXYZ23-4567ABC-DEFGHIJ-KLMNOPQ-RSTUVWX"


@pytest.fixture
def fake(monkeypatch):
    fake = FakeSyncthing()
    monkeypatch.setattr(st, "_call", fake)
    monkeypatch.setattr(st, "running", lambda conn=None: True)
    return fake


def test_no_token_reaches_the_sync_routes_and_they_look_missing(app_client, fake):
    with _conn(app_client) as conn:
        every = _bearer(access_tokens.create_personal_token(conn, "Everything", " ".join(access_tokens.SCOPES))[1])
    missing = app_client.get("/api/v1/no-such-thing", headers=every)
    assert missing.status_code == 404
    assert app_client.get("/api/v1/sync", headers=every).json() == missing.json()
    for path, body in (("start", {}), ("devices", {"device_id": DESKTOP}), ("folders", {"bad": 1}), ("share", {"kind": "home", "device_id": DESKTOP})):
        answer = app_client.post(f"/api/v1/sync/{path}", json=body, headers=every)
        assert answer.status_code == 404 and answer.json() == missing.json(), path
        assert app_client.post(f"/api/v1/sync/{path}", json=body).status_code == 401, "no token: like every API address"
    assert len(fake.devices) == 1 and fake.folders == [], "nothing was paired or shared"
    assert not any("sync" in s for s in access_tokens.SCOPES), "no scope in Settings opens them"
    assert not any("GNOME" in a["name"] for a in access_tokens.APPS.values()), "no plain token for the desktop"


def test_the_server_shares_a_folder_with_a_paired_device_and_refuses_an_unpaired_one(app_client, fake):
    with _conn(app_client) as conn:
        db_path = app_client.app.state.settings.db_path
        with pytest.raises(st.SyncthingError):
            st.share_kind(conn, db_path, "music", DESKTOP)
        fake.devices.append({"deviceID": DESKTOP})
        assert st.share_kind(conn, db_path, "music", DESKTOP) == {"folder_id": "curodav-music", "label": "Music", "receive_only": False}
        assert [d["deviceID"] for d in fake.folders[0]["devices"]] == [DESKTOP]
        assert st.share_kind(conn, db_path, "photos", DESKTOP)["receive_only"] is True
        with pytest.raises(st.SyncthingError, match="home"):
            st.share_kind(conn, db_path, "everything", DESKTOP)
