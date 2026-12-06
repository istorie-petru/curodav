"""The semester book: a course's notes are the notes that carry its tag."""

from __future__ import annotations

import json

from src import db, tags, university_discipline


def test_notes_with_the_course_tag_are_counted(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        tags.add_tag(c, "Ethics", "Personal")
        for uid, labels in (("n1", ["Ethics"]), ("n2", ["ethics"]), ("n3", [])):
            db.upsert_notebook_document(c, {"uid": uid, "title": uid, "content_json": json.dumps({"blocks": []}), "document_type": "full",
                                            "note_type": "", "created_at": "2026-10-01T10:00:00+00:00", "updated_at": "2026-10-01T10:00:00+00:00"})
            tags.record(c, "notebook", uid, labels)
        assert university_discipline.semester_book_notes(c, "Ethics") == 2
        assert university_discipline.semester_book_notes(c, "Logic") == 0
