"""Large uploads: the limit follows the free disk space, and a big request arrives in parts behind the sign-in and CSRF checks."""

import pytest
from fastapi.testclient import TestClient

from src import auth, db, files_tree, main, uploads

ID = "0123456789abcdef" * 2
HEADERS = {"Origin": "http://testserver", "X-Requested-With": "fetch"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.delenv("CC_MAX_UPLOAD_MB", raising=False)
    with TestClient(main.create_app(), headers=HEADERS) as c:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        yield c


@pytest.mark.parametrize("free_gb, expected_mb", [(0.1, 512), (6, 1536), (500, 4096)])
def test_the_limit_follows_free_disk_between_512_mb_and_4_gb(monkeypatch, free_gb, expected_mb):
    monkeypatch.delenv("CC_MAX_UPLOAD_MB", raising=False)
    monkeypatch.setattr(uploads, "free_bytes", lambda: int(free_gb * 1024 * uploads.MB))
    assert uploads.max_bytes() == expected_mb * uploads.MB
    monkeypatch.setenv("CC_MAX_UPLOAD_MB", "800")
    assert uploads.max_bytes() == 800 * uploads.MB


def _multipart(data: bytes) -> bytes:
    return (b'--b\r\nContent-Disposition: form-data; name="path"\r\n\r\nCollections/Notes\r\n'
            b'--b\r\nContent-Disposition: form-data; name="files"; filename="big.bin"\r\n\r\n' + data + b"\r\n--b--\r\n")


def test_a_file_sent_in_parts_arrives_whole(client, tmp_path):
    data = bytes(range(256)) * 20000
    body = _multipart(data)
    for at in range(0, len(body), 1_000_000):
        assert client.put(f"/uploads/parts/{ID}?offset={at}", content=body[at:at + 1_000_000]).status_code == 200
    assert client.put(f"/uploads/parts/{ID}?offset=1000000", content=body[1_000_000:]).json()["size"] == len(body)  # a retried part
    done = client.post("/explorer/files/upload", headers={"X-Upload-Id": ID, "Content-Type": "multipart/form-data; boundary=b"})
    assert done.json()["saved"] == ["Collections/Notes/big.bin"]
    assert next(tmp_path.rglob("big.bin")).read_bytes() == data
    assert not list(uploads.temp_dir().glob("*.part"))


def test_a_gap_a_bad_name_and_a_lost_upload_are_refused(client):
    assert client.put(f"/uploads/parts/{ID}?offset=5", content=b"x").status_code == 409
    assert client.put("/uploads/parts/..%2Fx?offset=0", content=b"x").status_code in (400, 404)
    assert client.post("/explorer/files/upload", headers={"X-Upload-Id": ID}).status_code == 400


def test_parts_need_the_sign_in_and_the_same_origin(client, monkeypatch):
    monkeypatch.setattr(auth, "auth_enabled", lambda settings: True)
    client.cookies.set(auth.SESSION_COOKIE, "someone")
    foreign = {"Origin": "http://elsewhere.test"}
    monkeypatch.setattr(auth, "skip_auth_applies", lambda settings, scope: False)
    monkeypatch.setattr(auth.AuthMiddleware, "_configured", lambda self, settings, scope: True)
    assert client.put(f"/uploads/parts/{ID}?offset=0", content=b"x").status_code == 401
    monkeypatch.setattr(auth, "skip_auth_applies", lambda settings, scope: True)
    assert client.put(f"/uploads/parts/{ID}?offset=0", content=b"x", headers=foreign).status_code == 403
    assert not list(uploads.temp_dir().glob("*.part"))


def test_a_file_over_the_limit_is_refused(client, monkeypatch):
    monkeypatch.setenv("CC_MAX_UPLOAD_MB", "1")
    answer = client.post("/explorer/files/upload", data={"path": "Collections/Notes"}, files={"files": ("two.bin", b"0" * (2 * uploads.MB))})
    assert answer.status_code == 400 and "at most 1 MB" in answer.json()["error"]
