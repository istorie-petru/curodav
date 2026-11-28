"""The note print view behind Export as PDF: blocks become clean HTML, unknown markup is dropped, endnotes are numbered at the end."""

from src import notebook_html


def test_blocks_render_with_endnotes_and_without_foreign_markup():
    blocks = [
        {"type": "header", "data": {"text": "Intro", "level": 1}},
        {"type": "paragraph", "data": {"text": 'Plato<sup class="cdx-footnote-ref" data-note="Rep. 514a">*</sup> <script>x()</script><b>bold</b> <a href="javascript:x">bad</a>'}},
        {"type": "callout", "data": {"type": "warning", "title": "", "message": "Careful"}},
        {"type": "table", "data": {"withHeadings": True, "content": [["A", "B"], ["1", "2"]], "align": {"1": "right"}}},
        {"type": "list", "data": {"style": "checklist", "items": [{"content": "done", "meta": {"checked": True}, "items": []}]}},
        {"type": "timeline", "data": {"items": [{"date": "399 BC", "title": "Trial", "description": ""}]}},
    ]
    out = notebook_html.blocks_to_html(blocks)
    assert "<h2>Intro</h2>" in out and "<b>bold</b>" in out
    assert "<script>" not in out and "javascript:" not in out and "x()" in out
    assert 'href="#nb-note-1"' in out and 'id="nb-note-1">Rep. 514a' in out
    assert "nb-callout-warning" in out and "Warning" in out
    assert "<th>A</th>" in out and 'class="nb-align-right">2<' in out
    assert "nb-box is-done" in out and "399 BC" in out


def test_the_print_page(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    from fastapi.testclient import TestClient

    from src import db, modules
    from src.main import create_app

    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        with db.connect(client.app.state.settings.db_path) as conn:
            db.upsert_notebook_document(conn, {"uid": "n1", "title": "Cave", "content_json": '{"blocks": [{"type": "paragraph", "data": {"text": "Shadows"}}]}',
                                               "document_type": "simple", "note_type": "", "is_template": 0, "created_at": "2026-11-01", "updated_at": "2026-11-02"})
        page = client.get("/notebook/n1/print")
        assert page.status_code == 200 and "<h1>Cave</h1>" in page.text and "Shadows" in page.text and "window.print" in page.text
        assert client.get("/notebook/missing/print").status_code == 404
