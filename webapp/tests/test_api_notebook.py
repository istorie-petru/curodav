"""The Notes app's API: saving offline-made notes safely, history, journal weeks, sources and entries made on the phone."""

from __future__ import annotations

from src import db, note_versions
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401

PARA = {"type": "paragraph", "data": {"text": "phone words"}}


def _h(client, scopes="write:notes write:library"):
    return _bearer(_personal_token(client, scopes)[1])


def _conn(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def _url(tail):
    return "/api/v1/notebook/" + tail


def test_a_note_made_offline_is_made_once_and_listed(app_client):
    h = _h(app_client)
    assert app_client.put(_url("notes/n1"), json={"title": "Mine", "blocks": [PARA], "pinned": True}, headers=_h(app_client, "read:notes")).status_code == 403
    for _ in range(2):
        got = app_client.put(_url("notes/n1"), json={"title": "Mine", "blocks": [PARA], "pinned": True, "properties": {"k": "v"}}, headers=h)
        assert got.status_code == 200 and got.json()["blocks"][0]["data"]["text"] == "phone words"
    index = app_client.get(_url("index"), headers=h).json()
    assert [(n["uid"], n["title"], n["pinned"]) for n in index["notes"]] == [("n1", "Mine", True)]
    body = app_client.post(_url("bodies"), json={"uids": ["n1", "gone"]}, headers=h).json()["notes"]
    assert len(body) == 1 and body[0]["properties"] == {"k": "v"}
    assert app_client.put(_url("notes/bad uid"), json={}, headers=h).status_code == 422
    assert app_client.put(_url("notes/n1"), json={"blocks": "x"}, headers=h).status_code == 422


def test_a_note_whose_markdown_is_empty_is_still_downloaded(app_client):
    h = _h(app_client)
    app_client.put(_url("notes/n1"), json={"title": "Mine", "blocks": [PARA]}, headers=h)
    with _conn(app_client) as conn:
        conn.execute("UPDATE notebook_documents SET content_md = '' WHERE uid = 'n1'")
        conn.commit()
    got = app_client.post(_url("bodies"), json={"uids": ["n1"]}, headers=h)
    assert got.status_code == 200 and got.json()["notes"][0]["markdown"].strip() == "phone words"


def test_text_written_elsewhere_is_kept_before_the_phone_replaces_it(app_client):
    h = _h(app_client)
    first = app_client.put(_url("notes/n1"), json={"title": "T", "blocks": [PARA]}, headers=h).json()
    second = app_client.put(_url("notes/n1"), json={"blocks": [{"type": "paragraph", "data": {"text": "two"}}], "base": first["revision"]}, headers=h).json()
    third = app_client.put(_url("notes/n1"), json={"blocks": [{"type": "paragraph", "data": {"text": "three"}}], "base": second["revision"]}, headers=h).json()
    with _conn(app_client) as conn:
        assert len(note_versions.list_versions(conn, "n1")) == 1  # its own quick saves keep one version
        db.set_notebook_document_content(conn, "n1", {"blocks": [{"type": "paragraph", "data": {"text": "from the web"}}]})
    app_client.put(_url("notes/n1"), json={"blocks": [PARA], "base": third["revision"]}, headers=h)
    with _conn(app_client) as conn:
        versions = note_versions.list_versions(conn, "n1")
        assert "from the web" in note_versions.get_version(conn, versions[0]["uid"])["content_json"]
        db.delete_notebook_document(conn, "n1")
        conn.commit()
    again = app_client.put(_url("notes/n1"), json={"title": "T", "blocks": [PARA], "base": third["revision"]}, headers=h)
    assert again.status_code == 200  # deleted on the web, brought back with the unsent text


def test_a_journal_week_started_twice_keeps_both(app_client):
    h = _h(app_client)
    with _conn(app_client) as conn:
        server = db.create_journal_entry(conn, "2026-48")
        db.set_notebook_document_content(conn, server, {"blocks": [{"type": "paragraph", "data": {"text": "web"}}]})
    body = {"title": "2026-48", "journal_week": "2026-48", "blocks": [PARA]}
    for _ in range(2):
        got = app_client.put(_url("notes/phone-week"), json=body, headers=h).json()
        assert got["merged_into"] == server and [b["data"]["text"] for b in got["blocks"]] == ["web", "phone words"]


def test_sources_and_entries_are_made_on_the_phone_and_duplicates_named(app_client):
    h = _h(app_client)
    fields = {"type": "book", "title": "On Rivers", "authors": [{"family": "Pop", "given": "Ana"}], "year": "2020", "publisher": "P"}
    assert app_client.put(_url("sources/s1"), json={"fields": fields}, headers=_h(app_client, "write:notes")).status_code == 403
    assert app_client.put(_url("sources/s1"), json={"fields": fields}, headers=h).json()["new"]
    assert not app_client.put(_url("sources/s1"), json={"fields": {"publisher": "Q"}}, headers=h).json()["new"]
    twin = app_client.put(_url("sources/s2"), json={"fields": fields}, headers=h)
    assert twin.status_code == 409 and twin.json()["detail"]["message"] == "s1"
    assert app_client.put(_url("sources/s2"), json={"fields": fields, "allow_duplicate": True}, headers=h).status_code == 200
    for _ in range(2):
        assert app_client.put(_url("entries/e1"), json={"name": "Delta", "definition": "A river mouth", "aliases": ["Δ"], "sections": [{"title": "Use", "text": "x"}]}, headers=h).status_code == 200
    assert app_client.put(_url("entries/e1"), json={"definition": "Changed"}, headers=h).status_code == 200
    library = app_client.get(_url("library"), headers=h).json()
    s1 = next(s for s in library["sources"] if s["uid"] == "s1")
    assert s1["publisher"] == "Q" and s1["title"] == "On Rivers" and s1["authors"][0]["family"] == "Pop"
    entry = next(e for e in library["entries"] if e["uid"] == "e1")
    assert entry["definition"] == "Changed" and entry["sections"] == [{"title": "Use", "text": "x"}] and entry["aliases"] == ["Δ"]
    assert "{page}" in app_client.get(_url("sources/s1/citation"), headers=h).json()["page_template"]
    app_client.put(_url("notes/n1"), json={"title": "T", "blocks": [PARA]}, headers=h)
    assert app_client.put(_url("notes/n1/sources"), json={"sources": ["s1"]}, headers=h).json()["sources"] == ["s1"]


def test_a_pending_citation_is_written_by_the_server(app_client):
    h = _h(app_client)
    app_client.put(_url("sources/s1"), json={"fields": {"type": "book", "title": "On Rivers", "year": "2020"}}, headers=h)
    marker = '<sup class="cdx-footnote-ref" data-note-id="a1" data-note="" data-cite="{&quot;mode&quot;: &quot;auto&quot;, &quot;uid&quot;: &quot;s1&quot;, &quot;secondary&quot;: &quot;&quot;, &quot;page&quot;: &quot;4&quot;}"></sup>'
    got = app_client.put(_url("notes/n1"), json={"title": "T", "blocks": [{"type": "paragraph", "data": {"text": "Said" + marker}}]}, headers=h).json()
    text = got["blocks"][0]["data"]["text"]
    assert "data-cite" not in text and "On Rivers" in text and got["sources"] == ["s1"]


def test_the_library_shows_and_changes_what_an_edition_holds(app_client):
    h = _h(app_client)
    with _conn(app_client) as conn:
        uid = db.upsert_citation(conn, {"title": "A book", "type": "book", "publisher": "Old"})
        db.save_edition(conn, uid, {"publisher": "Editor", "isbn": "9780000000001"})
    first = lambda: next(s for s in app_client.get(_url("library"), headers=h).json()["sources"] if s["uid"] == uid)
    assert (first()["publisher"], first()["isbn"]) == ("Editor", "9780000000001")
    assert app_client.put(_url(f"sources/{uid}"), json={"fields": {"publisher": "New"}}, headers=h).status_code == 200
    assert (first()["publisher"], first()["isbn"]) == ("New", "9780000000001")


def test_the_phone_saves_and_reads_a_note_as_markdown(app_client):
    h = _h(app_client)
    app_client.put(_url("notes/other"), json={"title": "The 1848 Revolution", "blocks": [PARA]}, headers=h)
    app_client.put(_url("sources/s1"), json={"fields": {"type": "book", "title": "On Rivers", "year": "2020", "authors": [{"family": "Pop", "given": "Ana"}]}}, headers=h)
    handle = app_client.get(_url("names"), headers=h).json()["handles"]
    text = "# Union\n\nSee [[The 1848 Revolution]] and **this**.\n"
    got = app_client.put(_url("notes/n1"), json={"title": "Union", "markdown": text}, headers=h).json()
    kinds = [b["type"] for b in got["blocks"]]
    assert kinds[0] == "header" and "<strong>this</strong>" in got["blocks"][1]["data"]["text"] and "data-target-uid" in got["blocks"][1]["data"]["text"]
    assert "[[The 1848 Revolution]]" in got["markdown"] and "**this**" in got["markdown"]
    body = app_client.post(_url("bodies"), json={"uids": ["n1"]}, headers=h).json()["notes"][0]
    assert body["markdown"] == got["markdown"]
    assert app_client.put(_url("notes/n1"), json={"markdown": text, "blocks": [PARA]}, headers=h).status_code == 422
    assert app_client.get(_url("names"), headers=_h(app_client, "read:files")).status_code == 403
    assert isinstance(handle, dict)
