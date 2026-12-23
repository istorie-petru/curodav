"""Note edits for the API and MCP, anchored on the note's Markdown: text, headings, endnotes, pictures, versions and restore."""

from __future__ import annotations

import json

import pytest

from src import api_write, db, log, note_versions
from src import notebook_markdown_check as check

BLOCKS = [
    {"id": "h1", "type": "header", "data": {"text": "Duty", "level": 2}},
    {"id": "p1", "type": "paragraph", "data": {"text": "First paragraph"}},
    {"id": "c1", "type": "callout", "data": {"type": "warning", "title": "", "message": "Read the Groundwork first"}},
    {"id": "f1", "type": "image", "data": {"images": [{"src": "/notebook/images/" + "a" * 64, "alt": ""}], "caption": "Kant"}},
    {"id": "p2", "type": "paragraph", "data": {"text": "Last paragraph"}},
]


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        db.upsert_notebook_document(c, {"uid": "n1", "title": "Kant", "blocks": BLOCKS,
                                        "document_type": "full", "note_type": "", "created_at": "2026-10-01T10:00:00+00:00",
                                        "updated_at": "2026-10-01T10:00:00+00:00"})
        yield c


REV = "2026-10-01T10:00:00+00:00"


def _blocks(conn):
    """The note's blocks without the old editor's block ids, which Markdown does not keep."""
    return [{k: v for k, v in b.items() if k != "id"} for b in db.get_notebook_document_content(conn, "n1")["blocks"]]


def _md(conn):
    return api_write.note_markdown(conn, db.get_notebook_document_content(conn, "n1"))


def test_a_note_without_block_ids_can_be_edited_by_its_text(conn):
    """Notes read from their Markdown file have no block ids: edits find their place by text and headings."""
    plain = [{k: v for k, v in b.items() if k != "id"} for b in BLOCKS]
    db.set_notebook_document_content(conn, "n1", {"blocks": plain})
    rev = db.get_notebook_document(conn, "n1")["updated_at"]
    api_write.edit_note(conn, "n1", rev, [{"op": "replace", "find": "First paragraph", "with": "First **idea**"},
                                          {"op": "insert_after", "heading": "Duty", "markdown": "- one\n- two"}], source="mcp")
    blocks = _blocks(conn)
    assert [b["type"] for b in blocks[:3]] == ["header", "list", "paragraph"]
    assert blocks[2]["data"]["text"] == "First <strong>idea</strong>"


def test_a_new_note_shows_its_links_at_once(conn):
    hegel = api_write.create_note(conn, title="Hegel", source="api")["uid"]
    made = api_write.create_note(conn, title="Essay", markdown="See [[Hegel]].", source="api")
    assert [d["uid"] for d in db.list_notebook_backlinks(conn, hegel)] == [made["uid"]]


def test_an_edit_changes_only_what_it_names_and_every_other_block_survives(conn):
    from src import notebook_markdown_check as check

    before = check.comparable(BLOCKS)
    api_write.edit_note(conn, "n1", REV, [{"op": "replace", "find": "Last paragraph", "with": "Changed"}], source="api")
    after = check.comparable(_blocks(conn))
    assert [n for n, (x, y) in enumerate(zip(before, after)) if x != y] == [4] and len(after) == len(before)


def test_text_and_whole_sections_can_be_deleted(conn):
    api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "## Later\n\nGone soon\n\n### Inside\n\nAlso gone"},
                                          {"op": "append", "markdown": "## Kept\n\nStays"},
                                          {"op": "delete_section", "heading": "Later"},
                                          {"op": "delete", "find": "First paragraph"}], source="mcp")
    md = _md(conn)
    assert "Gone soon" not in md and "Also gone" not in md and "First paragraph" not in md
    assert "## Kept\n\nStays" in md and "Read the Groundwork first" in md


def test_append_and_replace_section_work_on_one_section(conn):
    rev = api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "## Notes\n\nOld"}], source="mcp")["revision"]
    api_write.edit_note(conn, "n1", rev, [{"op": "append", "heading": "Duty", "markdown": "Under duty"},
                                          {"op": "replace_section", "heading": "## Notes", "markdown": "## Notes\n\nNew"}], source="mcp")
    md = _md(conn)
    assert md.index("Under duty") < md.index("## Notes") and "Old" not in md and md.rstrip().endswith("New")


def test_a_passage_must_be_found_once_unless_all_is_asked(conn):
    rev = api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "Last paragraph again"}], source="mcp")["revision"]
    with pytest.raises(api_write.EditError) as err:
        api_write.edit_note(conn, "n1", rev, [{"op": "replace", "find": "Last paragraph", "with": "x"}], source="mcp")
    assert err.value.code == "invalid" and "2 times" in str(err.value)
    with pytest.raises(api_write.EditError) as err:
        api_write.edit_note(conn, "n1", rev, [{"op": "delete", "find": "Not in the note"}], source="mcp")
    assert err.value.code == "not_found"
    api_write.edit_note(conn, "n1", rev, [{"op": "replace", "find": "Last paragraph", "with": "End", "all": True}], source="mcp")
    assert "Last paragraph" not in _md(conn) and _md(conn).count("End") == 2


def test_headings_in_code_are_not_headings(conn):
    rev = api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "```\n## Duty\n```"}], source="mcp")["revision"]
    api_write.edit_note(conn, "n1", rev, [{"op": "append", "heading": "Duty", "markdown": "Fine"}], source="mcp")
    assert "Fine" in _md(conn)


def test_a_block_markdown_cannot_hold_is_not_kept_and_the_rest_is(conn):
    odd = BLOCKS + [{"id": "x1", "type": "embed", "data": {"source": "https://example.org/video"}}]
    db.set_notebook_document_content(conn, "n1", {"blocks": odd})
    assert check.comparable(_blocks(conn)) == check.comparable(BLOCKS)


def test_pictures_are_not_removed_here(conn):
    with pytest.raises(api_write.EditError) as err:
        api_write.edit_note(conn, "n1", REV, [{"op": "delete_section", "heading": "Duty"}], source="mcp")
    assert err.value.code == "invalid" and "picture" in str(err.value)
    assert check.comparable(_blocks(conn)) == check.comparable(BLOCKS)


def test_a_stale_revision_is_refused(conn):
    first = api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "One"}], source="mcp")
    with pytest.raises(api_write.EditError) as err:
        api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "Two"}], source="mcp")
    assert err.value.code == "conflict"
    api_write.edit_note(conn, "n1", first["revision"], [{"op": "append", "markdown": "Two"}], source="mcp")


def test_a_bad_operation_changes_nothing(conn):
    with pytest.raises(api_write.EditError) as err:
        api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "Kept?"}, {"op": "delete", "find": "missing"}],
                            source="mcp")
    assert "operation 2" in str(err.value)
    assert check.comparable(_blocks(conn)) == check.comparable(BLOCKS)
    assert note_versions.list_versions(conn, "n1") == []


def test_html_in_markdown_is_escaped(conn):
    api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "<img src=x onerror=alert(1)>"}], source="mcp")
    assert "<img" not in json.dumps(_blocks(conn)[-1])


def test_endnotes_from_two_edits_stay_apart_and_old_ones_can_be_pointed_at(conn):
    rev = api_write.edit_note(conn, "n1", REV, [{"op": "append", "markdown": "A[^1]\n\n[^1]: first"}], source="mcp")["revision"]
    rev = api_write.edit_note(conn, "n1", rev, [{"op": "append", "markdown": "B[^1]\n\n[^1]: second"}], source="mcp")["revision"]
    api_write.edit_note(conn, "n1", rev, [{"op": "insert_after", "find": "Last paragraph", "markdown": " again[^2]"}], source="mcp")
    md = _md(conn)
    assert "again[^1]" in md and "A[^2]" in md and "B[^3]" in md  # numbered in reading order on every save
    assert md.endswith("[^1]: second\n[^2]: first\n[^3]: second\n")


def test_an_edit_keeps_a_version_that_restores_the_note(conn):
    result = api_write.edit_note(conn, "n1", REV, [{"op": "delete", "find": "Last paragraph"}], source="mcp", summary="Drop the end")
    versions = note_versions.list_versions(conn, "n1")
    assert versions[0]["source"] == "mcp" and versions[0]["summary"] == "Drop the end"
    assert "Last paragraph" in api_write.get_version(conn, result["version"])["markdown"]
    api_write.restore_version(conn, result["version"], source="web")
    assert check.comparable(_blocks(conn)) == check.comparable(BLOCKS)
    assert len(note_versions.list_versions(conn, "n1")) == 2


def test_restoring_a_version_brings_its_title_back(conn):
    renamed = api_write.rename_note(conn, "n1", REV, "Kant on duty", source="mcp")
    api_write.restore_version(conn, renamed["version"], source="mcp")
    assert db.get_notebook_document(conn, "n1")["title"] == "Kant"


def test_only_the_last_versions_are_kept(conn, monkeypatch):
    monkeypatch.setattr(note_versions, "KEEP", 3)
    rev = REV
    for i in range(5):
        rev = api_write.edit_note(conn, "n1", rev, [{"op": "append", "markdown": f"Line {i}"}], source="mcp")["revision"]
    assert len(note_versions.list_versions(conn, "n1")) == 3


def _web_client(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from src import main

    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "web.sqlite"))
    monkeypatch.delenv("CC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("CC_AUTH_PASSWORD", raising=False)
    client = TestClient(main.create_app(), base_url="http://testserver")
    client.__enter__()
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as c:
        db.upsert_notebook_document(c, {"uid": "n1", "title": "Kant", "blocks": BLOCKS,
                                        "document_type": "full", "note_type": "", "created_at": REV, "updated_at": REV})
    return client


def test_the_editor_save_always_goes_through_and_keeps_what_it_replaces(tmp_path, monkeypatch):
    client = _web_client(tmp_path, monkeypatch)
    saved = client.put("/notebook/n1/content", json={"blocks": BLOCKS[:2]})
    assert saved.status_code == 200
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as c:
        api_write.edit_note(c, "n1", saved.json()["revision"], [{"op": "append", "markdown": "From Claude"}], source="mcp")
    later = client.put("/notebook/n1/content", headers={"If-Match": '"stale"'}, json={"blocks": BLOCKS[:1]})
    assert later.status_code == 200
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as c:
        assert len(db.get_notebook_document_content(c, "n1")["blocks"]) == 1
        kept = [note_versions.get_version(c, v["uid"]) for v in note_versions.list_versions(c, "n1")]
        assert any("From Claude" in (v["content_md"] or "") for v in kept)
    client.__exit__(None, None, None)


def test_the_editor_save_leaves_a_log_line_and_so_does_a_refused_one(tmp_path, monkeypatch):
    client = _web_client(tmp_path, monkeypatch)
    before = log.entries("all")[-1]["id"] if log.entries("all") else 0
    client.put("/notebook/n1/content", json={"blocks": BLOCKS[:2]})
    assert client.put("/notebook/missing/content", json={"blocks": []}).status_code == 404
    client.post("/notebook/n1/content/report", json={"what": "save failed: network"})
    lines = [(e["level"], e["message"]) for e in log.entries("all", after=before)]
    assert any(level == "info" and "n1 saved (2 blocks)" in m for level, m in lines)
    assert any(level == "warning" and "not found" in m for level, m in lines)
    assert any(level == "warning" and "save failed: network" in m for level, m in lines)
    client.__exit__(None, None, None)


def test_editor_saves_keep_a_version_now_and_then_and_after_an_ai_edit(tmp_path, monkeypatch):
    client = _web_client(tmp_path, monkeypatch)
    for blocks in (BLOCKS[:4], BLOCKS[:3]):
        client.put("/notebook/n1/content", json={"blocks": blocks})
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as c:
        assert [v["source"] for v in note_versions.list_versions(c, "n1")] == ["web"]
        rev = db.get_notebook_document(c, "n1")["updated_at"]
        api_write.edit_note(c, "n1", rev, [{"op": "append", "markdown": "From Claude"}], source="mcp")
    client.put("/notebook/n1/content", json={"blocks": BLOCKS[:2]})
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as c:
        versions = note_versions.list_versions(c, "n1")
        assert [v["source"] for v in versions] == ["web", "mcp", "web"]
        assert "From Claude" in note_versions.get_version(c, versions[0]["uid"])["content_md"]
    client.__exit__(None, None, None)


def test_entries_can_be_made_and_changed_but_not_deleted(conn):
    from src import api_history, mcp_server

    made = api_write.save_entry(conn, name="Kant", kind="person", aliases=["I. Kant"], definition="Philosopher", source="mcp")
    api_write.save_entry(conn, uid=made["uid"], sections=[{"title": "Works", "text": "Groundwork"}], source="mcp")
    entry = db.get_glossary_term(conn, made["uid"])
    assert (entry["term"], entry["kind"], entry["definition"], entry["aliases"]) == ("Kant", "person", "Philosopher", ["I. Kant"])
    assert [s["title"] for s in db.list_glossary_sections(conn, made["uid"])] == ["Works"]
    with pytest.raises(api_write.EditError):
        api_write.save_entry(conn, source="mcp")
    assert not any("delete" in name for name in mcp_server.TOOLS_BY_NAME)
    token = {"scopes": "write:notes"}
    result = mcp_server.call_tool(conn, "save_entry", {"name": "Hegel"}, token)
    uid = result["structuredContent"]["uid"]
    change = conn.execute("SELECT uid FROM api_changes WHERE tool = 'save_entry' ORDER BY at DESC LIMIT 1").fetchone()
    api_history.undo(conn, change["uid"])
    assert db.get_glossary_term(conn, uid) is None
