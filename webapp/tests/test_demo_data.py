"""Demo data loads once, is tagged, and leaves with nothing else touched; the first-run guide shows once."""

from __future__ import annotations

import json

from src import db, demo_data
from src.routers import welcome


def test_demo_loads_once_and_removes_only_its_own(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        db.upsert_notebook_document(c, {"uid": "mine", "title": "Mine", "content_json": json.dumps({"blocks": []}), "document_type": "full",
                                        "note_type": "", "created_at": "2026-10-01T10:00:00+00:00", "updated_at": "2026-10-01T10:00:00+00:00"})
        assert demo_data.load(c) is True
        assert demo_data.load(c) is False
        assert demo_data.loaded(c)
        titles = {d["title"] for d in db.list_notebook_documents(c)}
        assert {"Mine", "Welcome to the demo", "A study note with a source", "Week plan"} <= titles
        assert demo_data.remove(c) is True
        assert {d["title"] for d in db.list_notebook_documents(c)} == {"Mine"}
        assert not demo_data.loaded(c)
        assert demo_data.remove(c) is False


def test_the_guide_shows_on_the_first_visit_to_an_empty_install_only(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        assert welcome.first_visit(c) is True
        assert welcome.first_visit(c) is False
    with db.connect(tmp_path / "d.sqlite") as c:
        demo_data.load(c)
        assert welcome.first_visit(c) is False
