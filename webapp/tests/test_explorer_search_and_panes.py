"""The explorer's search looks below the folder, folders have their own information pane, a note's file shows the note, and
names sort the way people count (report-2 before report-10)."""

from fastapi.testclient import TestClient

from src import db, files_tree, main


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    return TestClient(main.create_app())


def _titles(html: str) -> list[str]:
    return [part.split("<", 1)[0] for part in html.split('class="explorer-item-title">')[1:]]


def test_a_search_finds_files_and_folders_in_every_folder_below(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        docs = tmp_path / "files" / "Collections" / "Notes" / "Documents"
        (docs / "Rome" / "Empire").mkdir(parents=True)
        (docs / "Rome" / "Empire" / "lecture on rome.txt").write_text("x")
        (docs / "Rome" / ".hidden rome.txt").write_text("x")
        (docs / "Greece.txt").write_text("x")
        found = client.get("/explorer", params={"folder": "files", "q": "rome lecture"}).text
        assert _titles(found) == ["lecture on rome.txt"]
        assert "Collections/Notes/Documents/Rome/Empire" in found  # where it is shows beside it
        folders = _titles(client.get("/explorer", params={"folder": "files:Collections/Notes", "q": "rome"}).text)
        assert folders == ["Rome", "lecture on rome.txt"]
        assert _titles(client.get("/explorer", params={"folder": "files:Collections/Notes/Documents/Rome", "q": "greece"}).text) == []


def test_a_folder_has_its_own_information_pane(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        (tmp_path / "files" / "Collections" / "Notes" / "Documents" / "a.txt").write_text("x")
        pane = client.get("/explorer/info", params={"type": "file", "uid": "Collections/Notes/Documents"})
        assert pane.status_code == 200
        assert "Documents" in pane.text and "Your folder" in pane.text and "Collections/Notes/Documents" in pane.text
        assert client.get("/explorer/info", params={"type": "file", "uid": "Collections/Notes/Nowhere"}).status_code == 404


def test_a_note_file_shows_the_note_in_the_pane(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            db.upsert_notebook_document(conn, {"uid": "n1", "title": "Roman roads", "content_json": '{"blocks": []}', "document_type": "note", "note_type": "note",
                                             "created_at": "2026-11-28T00:00:00", "updated_at": "2026-11-28T00:00:00"})
            files_tree.sync(conn)
        pane = client.get("/explorer/info", params={"type": "file", "uid": "Collections/Notes/Unfiled/Roman roads.md"}).text
        assert 'data-type="note"' in pane and "Collections/Notes/Unfiled/Roman roads.md" in pane


def test_names_sort_by_their_numbers(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        docs = tmp_path / "files" / "Collections" / "Notes" / "Documents"
        for n in (10, 2, 1):
            (docs / f"report-{n}.txt").write_text("x")
        assert _titles(client.get("/explorer", params={"folder": "files:Collections/Notes/Documents"}).text) == ["report-1.txt", "report-2.txt", "report-10.txt"]
        by_name = client.get("/explorer", params={"folder": "files:Collections/Notes/Documents", "sort": "title"}).text
        assert _titles(by_name) == ["report-1.txt", "report-2.txt", "report-10.txt"]
        assert "By first tag" not in by_name  # files have no tags to sort by


def test_a_note_file_is_listed_as_the_note(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            db.upsert_notebook_document(conn, {"uid": "n1", "title": "Roman roads", "content_json": '{"blocks": []}', "document_type": "note", "note_type": "note",
                                             "created_at": "2026-11-28T00:00:00", "updated_at": "2026-11-28T00:00:00"})
            files_tree.sync(conn)
        (tmp_path / "files" / "Collections" / "Notes" / "Unfiled" / "loose.md").write_text("x")
        listed = client.get("/explorer", params={"folder": "files:Collections/Notes/Unfiled", "view": "list"}).text
        titles = _titles(listed)
        assert "Roman roads" in titles and "Roman roads.md" not in titles  # the note's title, not its file name
        assert "loose.md" in titles  # a Markdown file that is no note stays a file
