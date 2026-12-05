"""Notebook templates live as Markdown files in Templates/Notes, with the database keeping a copy under the same id."""

import json
import os

import pytest

from src import db, files_tree, note_templates


@pytest.fixture
def conn(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    with db.connect(tmp_path / "c.sqlite") as c:
        c.root, c.data = tmp_path / "files", tmp_path
        yield c


def _folder(tmp_path):
    return tmp_path / "files" / "Templates" / "Notes"


@pytest.fixture
def folder(conn, tmp_path):
    return _folder(tmp_path)


def _template(conn, uid="t1", title="Lecture"):
    content = {"blocks": [{"type": "header", "data": {"text": "Summary", "level": 2}}]}
    db.upsert_notebook_document(conn, {"uid": uid, "title": title, "content_json": json.dumps(content), "document_type": "full", "note_type": "notes",
                                       "is_template": 1, "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00",
                                       "properties": [{"key": "room", "value": ""}]})


def _list(conn):
    return {d["uid"]: d for d in db.list_notebook_documents(conn, scope="templates")}


def _later(path, text):
    path.write_text(text, encoding="utf-8")
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))


def test_an_existing_template_becomes_a_file_and_keeps_its_content(conn, folder):
    _template(conn)
    before = db.get_notebook_document_content(conn, "t1")
    assert list(_list(conn)) == ["t1"]
    text = (folder / "Lecture.md").read_text()
    assert "uid: t1" in text and "type: notes" in text and "room:" in text and "## Summary" in text
    assert db.get_notebook_document_content(conn, "t1") == before
    assert json.loads((conn.data / "template-backups" / "original-t1.json").read_text())["content"] == before
    assert (folder.parent / "Markdown note.md").is_file()  # the starters are there too


def test_a_file_edited_added_or_removed_is_the_template_edited_added_or_removed(conn, folder):
    _template(conn)
    _list(conn)
    _later(folder / "Lecture.md", (folder / "Lecture.md").read_text().replace("## Summary", "## Questions"))
    _list(conn)
    assert db.get_notebook_document_content(conn, "t1")["blocks"][0]["data"]["text"] == "Questions"
    assert db.get_notebook_document(conn, "t1")["properties"][0]["key"] == "room"  # an empty field stays
    (folder / "Meeting.md").write_text("---\ntype: meeting\nwho:\n---\n\n## Agenda\n")
    added = [d for d in _list(conn).values() if d["title"] == "Meeting"][0]
    assert added["note_type"] == "meeting" and added["properties"][0]["key"] == "who"
    (folder / "Lecture.md").unlink()
    assert "t1" not in _list(conn)
    assert any("Questions" in p.read_text() for p in (conn.data / "template-backups").iterdir())


def test_renaming_the_file_keeps_the_same_template(conn, folder):
    _template(conn)
    _list(conn)
    (folder / "Lecture.md").rename(folder / "Class.md")
    assert list(_list(conn)) == ["t1"] and (folder / "Class.md").is_file() and not (folder / "Lecture.md").exists()


def test_a_change_in_the_app_is_written_to_the_file(conn, folder):
    _template(conn)
    _list(conn)
    db.set_notebook_document_content(conn, "t1", {"blocks": [{"type": "paragraph", "data": {"text": "From the editor"}}]})
    conn.execute("UPDATE notebook_documents SET title = 'Seminar' WHERE uid = 't1'")
    _list(conn)
    assert "From the editor" in (folder / "Seminar.md").read_text() and not (folder / "Lecture.md").exists()
    db.delete_notebook_document(conn, "t1")
    assert _list(conn) == {} and not (folder / "Seminar.md").exists()


def test_losing_the_whole_folder_deletes_nothing(conn, folder):
    _template(conn)
    _list(conn)
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()
    assert list(_list(conn)) == ["t1"] and (folder / "Lecture.md").is_file()


def test_a_copy_for_an_ordinary_folder_is_not_a_template():
    assert note_templates.plain_copy("---\nuid: x\ntitle: T\ntemplate: true\n---\n\nbody") == "---\ntitle: T\n---\n\nbody"
