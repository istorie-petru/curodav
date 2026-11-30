"""Every note keeps its body as Markdown beside the block list: the migration fills it for notes that exist, with a backup
first, and every save writes it with the current names of what the note points at."""

from __future__ import annotations

import json

from src import db, migrations


def _note(conn, uid, title, text):
    db.upsert_notebook_document(conn, {"uid": uid, "title": title, "content_json": json.dumps({"blocks": [{"type": "paragraph", "data": {"text": text}}]}),
                                       "document_type": "full", "note_type": "", "is_template": 0})


def _markdown(conn, uid):
    return conn.execute("SELECT content_md FROM notebook_documents WHERE uid = ?", (uid,)).fetchone()[0]


def test_existing_notes_get_their_markdown_with_a_backup_taken_first(tmp_path):
    path = tmp_path / "old.sqlite"
    with db.connect(path) as conn:
        _note(conn, "n1", "Plan", "Hello <strong>there</strong>")
        conn.execute("ALTER TABLE notebook_documents DROP COLUMN content_md")
        conn.execute("DELETE FROM schema_migrations WHERE number = 98")
        conn.commit()
    db.core._initialized.clear()
    with db.connect(path) as conn:
        assert _markdown(conn, "n1") == "Hello **there**\n"
    assert list(tmp_path.glob("old.sqlite.before-migration-0098-*"))


def test_each_save_writes_the_markdown_with_current_names(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        _note(conn, "n2", "Old title", "x")
        link = '<span class="cdx-wikilink" data-target-uid="n2" data-target-title="Old title">Old title</span>'
        _note(conn, "n1", "Essay", "See " + link)
        assert _markdown(conn, "n1") == "See [[Old title]]\n"
        _note(conn, "n2", "New title", "x")
        db.set_notebook_document_content(conn, "n1", {"blocks": [{"type": "paragraph", "data": {"text": "See " + link}}]})
        assert _markdown(conn, "n1") == "See [[New title]]\n"


def test_the_migration_is_numbered_after_the_citation_handles():
    numbers = [m.number for m in migrations.MIGRATIONS]
    assert numbers.index(98) == numbers.index(97) + 1
