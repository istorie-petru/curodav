"""A note is stored as Markdown only (migration 182): the migration writes every note's Markdown again from its old block
list, with a backup first, keeps what its names point at, sets aside blocks Markdown would lose, and drops the block column.
Every save writes the Markdown with the current names of what the note points at."""

from __future__ import annotations

import json

from src import db, migrations


def _note(conn, uid, title, text):
    db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [{"type": "paragraph", "data": {"text": text}}],
                                       "document_type": "full", "note_type": "", "is_template": 0})


def _markdown(conn, uid):
    return conn.execute("SELECT content_md FROM notebook_documents WHERE uid = ?", (uid,)).fetchone()[0]


def _old_database(path, notes):
    """A database as it was before migration 182: the block column holds each note, its Markdown is stale or empty."""
    with db.connect(path) as conn:
        conn.execute("ALTER TABLE notebook_documents ADD COLUMN content_json TEXT NOT NULL DEFAULT '{\"blocks\": []}'")
        for uid, title, blocks in notes:
            conn.execute("INSERT INTO notebook_documents (uid, title, content_json, content_md) VALUES (?, ?, ?, 'stale')",
                         (uid, title, json.dumps({"blocks": blocks})))
        conn.execute("DELETE FROM note_refs")
        conn.execute("DELETE FROM schema_migrations WHERE number = 182")
        conn.commit()
    db.core._initialized.clear()


def test_the_migration_writes_markdown_from_the_blocks_keeps_link_targets_and_drops_the_column(tmp_path):
    path = tmp_path / "old.sqlite"
    link = '<span class="cdx-wikilink" data-target-uid="t" data-target-title="Target">Target</span>'
    _old_database(path, [("t", "Target", []), ("n1", "Plan", [{"type": "paragraph", "data": {"text": "Hello <strong>there</strong>, see " + link}}])])
    with db.connect(path) as conn:
        assert "content_json" not in {r[1] for r in conn.execute("PRAGMA table_info(notebook_documents)")}
        assert _markdown(conn, "n1") == "Hello **there**, see [[Target]]\n"
        assert [tuple(r) for r in conn.execute("SELECT kind, name, target FROM note_refs WHERE note_uid = 'n1'")] == [("note", "Target", "t")]
        assert conn.execute("SELECT COUNT(*) FROM notebook_json_archive").fetchone()[0] == 0
        db.set_notebook_title(conn, "t", "Renamed")  # the link follows a rename
        text = db.get_notebook_document_content(conn, "n1")["blocks"][0]["data"]["text"]
        assert 'data-target-uid="t"' in text
    assert list(tmp_path.glob("old.sqlite.before-migration-0182-*"))


def test_a_note_markdown_cannot_hold_keeps_its_blocks_aside(tmp_path):
    path = tmp_path / "old.sqlite"
    _old_database(path, [("n1", "Odd", [{"type": "warning", "data": {"title": "Careful", "message": "Old editor block"}}])])
    with db.connect(path) as conn:
        kept = conn.execute("SELECT uid, content_json, reason FROM notebook_json_archive").fetchall()
        assert [r["uid"] for r in kept] == ["n1"] and "Old editor block" in kept[0]["content_json"] and kept[0]["reason"]


def test_a_renamed_target_is_written_with_its_new_name_later(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        _note(conn, "n2", "Old title", "x")
        link = '<span class="cdx-wikilink" data-target-uid="n2" data-target-title="Old title">Old title</span>'
        _note(conn, "n1", "Essay", "See " + link)
        db.set_notebook_title(conn, "n2", "New title")
        assert _markdown(conn, "n1") == "See [[Old title]]\n"
        assert db.refresh_renamed_references(conn) == 1
        assert _markdown(conn, "n1") == "See [[New title]]\n"
        assert db.refresh_renamed_references(conn) == 0


def test_each_save_writes_the_markdown_with_current_names(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        _note(conn, "n2", "Old title", "x")
        link = '<span class="cdx-wikilink" data-target-uid="n2" data-target-title="Old title">Old title</span>'
        _note(conn, "n1", "Essay", "See " + link)
        assert _markdown(conn, "n1") == "See [[Old title]]\n"
        _note(conn, "n2", "New title", "x")
        db.set_notebook_document_content(conn, "n1", {"blocks": [{"type": "paragraph", "data": {"text": "See " + link}}]})
        assert _markdown(conn, "n1") == "See [[New title]]\n"


def test_the_migrations_are_numbered_in_order():
    numbers = [m.number for m in migrations.MIGRATIONS]
    assert numbers.index(98) == numbers.index(97) + 1 and numbers.index(182) > numbers.index(98)
