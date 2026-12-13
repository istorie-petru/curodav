"""A big folder of files opens with its first page only and the rest comes in pages (offset); Settings, Appearance can leave the
folders other apps show (Music, Photos, Pictures) out of the explorer's lists, tree and search."""

from fastapi.testclient import TestClient

from src import db, explorer, files_tree, main


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    return TestClient(main.create_app())


def _titles(html: str) -> list[str]:
    return [part.split("<", 1)[0] for part in html.split('class="explorer-item-title">')[1:]]


def test_a_big_folder_comes_in_pages_folders_first(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        big = tmp_path / "files" / "Home" / "Big"
        for i in range(3):
            (big / f"folder {i}").mkdir(parents=True)
        for i in range(explorer.PAGE + 10):
            (big / f"file {i}.txt").write_text("x")
        params = {"folder": "files:Home/Big", "view": "list"}
        first = client.get("/explorer", params=params).text
        titles = _titles(first)
        assert len(titles) == explorer.PAGE and titles[:4] == ["folder 0", "folder 1", "folder 2", "file 0.txt"]
        assert 'class="explorer-more"' in first and f"limit={2 * explorer.PAGE}" in first
        rest = _titles(client.get("/explorer", params={**params, "offset": explorer.PAGE, "limit": 2 * explorer.PAGE}).text)
        assert rest == [f"file {i}.txt" for i in range(explorer.PAGE - 3, explorer.PAGE + 10)]  # 3 folders + 70 files in all
        assert "explorer-more" not in client.get("/explorer", params={**params, "offset": explorer.PAGE}).text


def test_a_later_page_of_notes_leaves_out_the_rows_shown(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            for i in range(explorer.PAGE + 5):
                db.upsert_notebook_document(conn, {"uid": f"n{i}", "title": f"Note {i:03}", "content_json": '{"blocks": []}', "document_type": "note",
                                                   "note_type": "note", "created_at": "2026-11-28T00:00:00", "updated_at": f"2026-11-28T00:{i // 60:02}:{i % 60:02}"})
        first = _titles(client.get("/explorer", params={"space": "~", "view": "list"}).text)
        later = _titles(client.get("/explorer", params={"space": "~", "view": "list", "offset": explorer.PAGE}).text)
        assert len(later) == 5 and not set(first) & set(later)


def test_app_folders_can_be_hidden_from_the_explorer(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        for name in ("Music", "Photos", "Pictures"):
            (tmp_path / "files" / "Collections" / name).mkdir(parents=True, exist_ok=True)
            (tmp_path / "files" / "Collections" / name / f"{name.lower()} sample.txt").write_text("x")
        shown = _titles(client.get("/explorer", params={"folder": "files:Collections", "view": "list"}).text)
        assert {"Music", "Photos", "Pictures", "Books"} <= set(shown)
        page = client.get("/settings/appearance").text
        assert 'action="/settings/appearance/hide-app-folders"' in page
        client.post("/settings/appearance/hide-app-folders", data={"hide": "1"})
        shown = _titles(client.get("/explorer", params={"folder": "files:Collections", "view": "list"}).text)
        assert not {"Music", "Photos", "Pictures"} & set(shown) and "Books" in shown
        nodes = client.get("/explorer/tree.json", params={"path": "Collections"}).json()["nodes"]
        assert "Music" not in {n["name"] for n in nodes} and "Books" in {n["name"] for n in nodes}
        assert _titles(client.get("/explorer", params={"folder": "files:Collections", "q": "sample"}).text) == []
        client.post("/settings/appearance/hide-app-folders", data={})
        assert "Music" in _titles(client.get("/explorer", params={"folder": "files:Collections", "view": "list"}).text)
