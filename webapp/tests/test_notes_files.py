"""Notes are Markdown files in Collections/Notes: written from the Notebook, read back when the file changes, and known by
path, inode, content or name rather than by an id in the file."""

import base64
import io
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from src import db, files_tree, main, migrations_files, note_versions, notes_files, tags

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture
def client(monkeypatch, tmp_path):
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_FILES_DIR": str(tmp_path / "files")}.items():
        monkeypatch.setenv(name, value)
    with TestClient(main.create_app()) as c:
        c.root = tmp_path / "files"
        c.notes = c.root / "Collections" / "Notes"
        c.db = tmp_path / "c.sqlite"
        yield c


def _note(client, uid, title, text="Words.", space="", tag="", link="", sync=True):
    blocks = [{"type": "paragraph", "data": {"text": text}}]
    if link:
        blocks.append({"type": "paragraph", "data": {"text": f'<span class="cdx-wikilink" data-target-uid="{link}" data-target-title="x">x</span>'}})
    with db.connect(client.db) as conn:
        if tag:
            tags.add_tag(conn, tag, space=space)
        elif space:
            conn.execute("INSERT OR IGNORE INTO label_groups (name, color, created_at) VALUES (?, 'gray', datetime('now'))", (space,))
        db.upsert_notebook_document(conn, {"uid": uid, "title": title, "content_json": json.dumps({"blocks": blocks}), "document_type": "full",
                                           "note_type": "", "is_template": 0, "created_at": "2026-12-01T10:00:00+00:00",
                                           "updated_at": "2026-12-01T10:00:00+00:00", "tags": [tag] if tag else []})
        if space:
            tags.set_item_space(conn, "notebook", uid, space)
        conn.commit()
        if sync:
            notes_files.sync(conn)


def _sync(client):
    with db.connect(client.db) as conn:
        return notes_files.sync(conn)


def _doc(client, uid):
    with db.connect(client.db) as conn:
        doc = notes_files._note_row(conn, uid)
        return doc and {**doc, "blocks": db.get_notebook_document_content(conn, uid)["blocks"],
                        "versions": len(note_versions.list_versions(conn, uid))}


def _later(path, text):
    path.write_text(text, encoding="utf-8")
    later = time.time() + 5
    os.utime(path, (later, later))


def test_a_note_is_its_file_with_a_short_header_and_no_id(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    path = client.notes / "Work" / "Greeks" / "Plato.md"
    text = path.read_text()
    assert text.startswith("---\ntags: [Greeks]\ncreated: ") and "n1" not in text and "Words." in text
    assert _sync(client)["written"] == 0  # nothing changed, nothing written


def test_no_tag_is_the_space_folder_and_no_space_is_unfiled(client):
    _note(client, "n1", "Loose", space="Work")
    _note(client, "n2", "Lost")
    assert (client.notes / "Work" / "Loose.md").is_file() and (client.notes / "Unfiled" / "Lost.md").is_file()


def test_editing_the_file_changes_the_note_and_keeps_the_old_text(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    path = client.notes / "Work" / "Greeks" / "Plato.md"
    _later(path, path.read_text().replace("Words.", "Other words."))
    assert _sync(client)["read"] == 1
    doc = _doc(client, "n1")
    assert doc["blocks"][0]["data"]["text"] == "Other words." and doc["versions"] == 1


def test_renaming_the_file_renames_the_note_and_links_to_it_follow(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    _note(client, "n2", "Reading list", space="Work", link="n1")
    assert "[[Plato]]" in (client.notes / "Work" / "Reading list.md").read_text()
    (client.notes / "Work" / "Greeks" / "Plato.md").rename(client.notes / "Work" / "Greeks" / "Platon.md")
    _sync(client)
    assert _doc(client, "n1")["title"] == "Platon"
    assert "[[Platon]]" in (client.notes / "Work" / "Reading list.md").read_text()


def test_moving_the_file_changes_neither_tags_nor_space(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    _note(client, "n0", "Other", space="Work", tag="Romans")
    greeks = client.notes / "Work" / "Greeks" / "Plato.md"
    greeks.rename(client.notes / "Work" / "Romans" / "Plato.md")
    _sync(client)
    assert _doc(client, "n1")["tags"] == ["Greeks"]
    (client.notes / "Hobby").mkdir()
    (client.notes / "Work" / "Romans" / "Plato.md").rename(client.notes / "Hobby" / "Plato.md")
    _sync(client)
    doc = _doc(client, "n1")
    assert doc["space"] == "Work" and doc["tags"] == ["Greeks"] and _sync(client)["written"] == 0
    assert (client.notes / "Hobby" / "Plato.md").is_file()  # the file stays where it was put


def test_a_note_without_tags_keeps_its_space_in_the_header(client):
    _note(client, "n1", "Loose", space="Work")
    text = (client.notes / "Work" / "Loose.md").read_text()
    assert "space: Work" in text
    (client.notes / "Work" / "Loose.md").rename(client.notes / "Loose.md")
    _sync(client)
    assert _doc(client, "n1")["space"] == "Work"


def test_a_tagged_note_has_no_space_line(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    assert "space:" not in (client.notes / "Work" / "Greeks" / "Plato.md").read_text()


def test_a_changed_tag_keeps_the_file_where_it_is(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    _note(client, "n0", "Other", space="Work", tag="Romans")
    with db.connect(client.db) as conn:
        from src import tags as tags_mod

        tags_mod.set_object_tags(conn, "notebook", "n1", ["Romans"])
        conn.execute("UPDATE notebook_documents SET updated_at = '2030-01-01T00:00:00' WHERE uid = 'n1'")
        conn.commit()
    _sync(client)
    path = client.notes / "Work" / "Greeks" / "Plato.md"
    assert path.is_file() and "tags: [Romans]" in path.read_text()


def test_a_note_placed_in_a_folder_starts_there(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks", sync=False)
    (client.notes / "Teaching" / "History 9").mkdir(parents=True)
    with db.connect(client.db) as conn:
        rel = notes_files.place(conn, "n1", "Collections/Notes/Teaching/History 9")
    assert rel == "Collections/Notes/Teaching/History 9/Plato.md"
    _sync(client)
    assert (client.notes / "Teaching" / "History 9" / "Plato.md").is_file() and not (client.notes / "Work").exists()


def test_a_moved_and_edited_file_is_still_the_same_note(client):
    _note(client, "n1", "Plato", space="Work", tag="Greeks")
    old = client.notes / "Work" / "Greeks" / "Plato.md"
    text = old.read_text()
    old.unlink()  # a sync that removes and writes again: a new inode, the same name
    (client.notes / "Unfiled").mkdir(exist_ok=True)
    (client.notes / "Unfiled" / "Plato.md").write_text(text.replace("Words.", "Moved."))
    _sync(client)
    with db.connect(client.db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_documents").fetchone()[0] == 1
    assert _doc(client, "n1")["blocks"][0]["data"]["text"] == "Moved."


def test_a_new_file_is_a_new_note_and_a_deleted_one_deletes_it(client):
    (client.notes / "Unfiled").mkdir(parents=True, exist_ok=True)
    (client.notes / "Unfiled" / "Fresh idea.md").write_text("---\ntype: idea\n---\n\nHello\n")
    assert _sync(client)["new"] == 1
    with db.connect(client.db) as conn:
        uid, note_type = conn.execute("SELECT uid, note_type FROM notebook_documents WHERE title = 'Fresh idea'").fetchone()
    assert note_type == "idea"
    (client.notes / "Unfiled" / "Fresh idea.md").unlink()
    assert _sync(client)["removed"] == 1 and _doc(client, uid) is None
    with db.connect(client.db) as conn:
        assert note_versions.list_versions(conn, uid)  # what it held is kept


def test_a_note_deleted_in_the_app_puts_its_file_in_the_bin(client):
    _note(client, "n1", "Plato", space="Work")
    with db.connect(client.db) as conn:
        db.delete_notebook_document(conn, "n1")
    assert _sync(client)["binned"] == 1
    assert not (client.notes / "Work" / "Plato.md").exists()
    assert list((client.root / "System" / "Bin").glob("*/Plato.md"))


def test_both_changed_the_later_wins_and_the_other_is_a_version(client):
    _note(client, "n1", "Plato", space="Work")
    path = client.notes / "Work" / "Plato.md"
    with db.connect(client.db) as conn:
        db.set_notebook_document_content(conn, "n1", {"blocks": [{"type": "paragraph", "data": {"text": "From the app."}}]})
    _later(path, path.read_text().replace("Words.", "From the file."))
    _sync(client)
    doc = _doc(client, "n1")
    assert doc["blocks"][0]["data"]["text"] == "From the file." and doc["versions"] == 1
    with db.connect(client.db) as conn:
        version = note_versions.get_version(conn, note_versions.list_versions(conn, "n1")[0]["uid"])
    assert "From the app." in version["content_json"]


def test_a_sync_conflict_copy_becomes_a_version_and_temp_files_are_ignored(client):
    _note(client, "n1", "Plato", space="Work")
    folder = client.notes / "Work"
    (folder / "Plato.sync-conflict-20261208-101010-ABCDEFG.md").write_text("Conflicting words.\n")
    (folder / ".syncthing.Plato.md.tmp").write_text("half")
    (folder / ".stversions").mkdir()
    (folder / ".stversions" / "Plato~20261208.md").write_text("old")
    assert _sync(client)["conflicts"] == 1
    assert not (folder / "Plato.sync-conflict-20261208-101010-ABCDEFG.md").exists()
    doc = _doc(client, "n1")
    assert doc["versions"] == 1 and doc["blocks"][0]["data"]["text"] == "Words."
    with db.connect(client.db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_documents").fetchone()[0] == 1


def test_pictures_sit_in_a_hidden_attachments_folder_beside_the_note(client):
    with db.connect(client.db) as conn:
        image = db.store_notebook_image(conn, PNG, "image/png")
    blocks = [{"type": "image", "data": {"images": [{"src": db.IMAGE_URL_PREFIX + image, "alt": "dot"}], "caption": "", "width": 100}}]
    with db.connect(client.db) as conn:
        db.upsert_notebook_document(conn, {"uid": "n1", "title": "Pic", "content_json": json.dumps({"blocks": blocks}), "document_type": "full",
                                           "note_type": "", "is_template": 0, "created_at": "2026-12-01", "updated_at": "2026-12-01"})
        notes_files.sync(conn)
    text = (client.notes / "Unfiled" / "Pic.md").read_text()
    assert f"![dot](.attachments/{image[:16]}.png)" in text and (client.notes / "Unfiled" / ".attachments" / f"{image[:16]}.png").read_bytes() == PNG
    other = PNG[:-1] + b"\x83"  # a picture added beside a new note
    (client.notes / "Unfiled" / ".attachments" / "mine.png").write_bytes(other)
    (client.notes / "Unfiled" / "New.md").write_text("![me](.attachments/mine.png)\n")
    _sync(client)
    with db.connect(client.db) as conn:
        uid = conn.execute("SELECT uid FROM notebook_documents WHERE title = 'New'").fetchone()[0]
        src = db.get_notebook_document_content(conn, uid)["blocks"][0]["data"]["images"][0]["src"]
        assert db.get_notebook_image(conn, src[len(db.IMAGE_URL_PREFIX):])["data"] == other


def test_the_explorer_opens_a_note_file_in_the_notebook_and_takes_new_ones(client):
    _note(client, "n1", "Plato", space="Work")
    page = client.get("/explorer", params={"folder": "files:Collections/Notes/Work"}).text
    assert "/notebook/n1" in page
    saved = client.post("/explorer/files/upload", data={"path": "Collections/Notes/Work"},
                        files=[("files", ("Idea.md", io.BytesIO(b"An idea\n"), "text/markdown"))], headers={"Origin": "http://testserver"})
    assert saved.status_code in (200, 303)
    with db.connect(client.db) as conn:
        uid = conn.execute("SELECT uid FROM notebook_documents WHERE title = 'Idea'").fetchone()[0]
    assert _doc(client, uid)["space"] in ("", None)  # the folder says nothing about the note
    assert (client.notes / "Work" / "Idea.md").is_file()


def test_the_migration_replaces_the_old_copies_and_runs_twice_the_same(client):
    old = client.notes / "Work" / "Plato.md"
    old.parent.mkdir(parents=True)
    old.write_text("read-only copy")
    with db.connect(client.db) as conn:
        files_tree._schema(conn)
        conn.execute("INSERT INTO file_tree (path, source, uid, digest) VALUES ('Collections/Notes/Work/Plato.md', 'note', 'n1', 'x')")
        conn.commit()
    _note(client, "n1", "Plato", space="Work", sync=False)
    with db.connect(client.db) as conn:
        migrations_files.notes_become_files(conn)
        migrations_files.notes_become_files(conn)
        assert conn.execute("SELECT COUNT(*) FROM notebook_documents").fetchone()[0] == 1
        assert not conn.execute("SELECT 1 FROM file_tree WHERE source = 'note'").fetchone()
    assert "Words." in (client.notes / "Work" / "Plato.md").read_text()


def test_opening_a_note_reads_its_changed_file_first(client, monkeypatch):
    _note(client, "n1", "Plato", space="Work")
    path = client.notes / "Work" / "Plato.md"
    _later(path, path.read_text().replace("Words.", "Changed in the file."))
    monkeypatch.setattr(notes_files, "ACTIVE", True)
    got = client.get("/notebook/n1/content").json()
    assert got["blocks"][0]["data"]["text"] == "Changed in the file."


def test_a_pass_with_nothing_changed_reads_nothing(client):
    _note(client, "n1", "Plato", space="Work")
    with db.connect(client.db) as conn:
        notes_files.sync_if_changed(conn)
        assert notes_files.sync_if_changed(conn) is None  # the check of what changed gave a new answer on every call


def test_a_saved_note_is_the_only_one_rendered_again(client):
    from src import perf

    for i in range(30):
        _note(client, f"n{i}", f"Note {i}", space="Work", sync=False)
    _sync(client)
    others = {p: p.stat().st_mtime_ns for p in (client.notes / "Work").glob("*.md") if p.name != "Note 3.md"}
    with db.connect(client.db) as conn:
        notes_files.sync_if_changed(conn)
        db.set_notebook_document_content(conn, "n3", {"blocks": [{"type": "paragraph", "data": {"text": "Saved again."}}]})
        stats = {"queries": 0, "db_ms": 0.0}
        token = perf.request_stats.set(stats)
        try:
            assert notes_files.sync_if_changed(conn)["written"] == 1
        finally:
            perf.request_stats.reset(token)
    assert "Saved again." in (client.notes / "Work" / "Note 3.md").read_text()
    assert {p: p.stat().st_mtime_ns for p in others} == others
    assert stats["queries"] < 60  # was several queries for every note


def test_a_title_changed_in_the_app_reaches_the_links_in_other_files(client):
    _note(client, "n1", "Plato", space="Work")
    _note(client, "n2", "Reading list", space="Work", link="n1")
    with db.connect(client.db) as conn:
        notes_files.sync_if_changed(conn)
        conn.execute("UPDATE notebook_documents SET title = 'Platon', updated_at = '2026-12-02T10:00:00+00:00' WHERE uid = 'n1'")
        conn.commit()
        notes_files.sync_if_changed(conn)
    assert "[[Platon]]" in (client.notes / "Work" / "Reading list.md").read_text()


def test_warming_up_after_a_start_writes_nothing_and_makes_the_first_pass_cheap(client):
    from src import perf

    for i in range(20):
        _note(client, f"n{i}", f"Note {i}", space="Work", sync=False)
    _sync(client)
    before = {p: p.stat().st_mtime_ns for p in (client.notes / "Work").glob("*.md")}
    notes_files._rendered.clear()  # as after a restart
    notes_files._seen.clear()
    with db.connect(client.db) as conn:
        notes_files.warm(conn)
        stats = {"queries": 0, "db_ms": 0.0}
        token = perf.request_stats.set(stats)
        try:
            assert not any(notes_files.sync_if_changed(conn).values())
        finally:
            perf.request_stats.reset(token)
    assert {p: p.stat().st_mtime_ns for p in before} == before
    assert stats["queries"] < 40
