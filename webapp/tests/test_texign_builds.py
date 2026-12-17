"""Texign as a module: queued builds that end up in Files, recipes, themes, the text form, and the API and MCP doors with their scopes."""

import pytest

from src import access_tokens, db, mcp_server, module_workers, modules, notebook_export
from src.api_write import EditError
from src.texign import jobs, service, spec as specs, themes
from tests.test_notebook_export import client  # noqa: F401


@pytest.fixture
def conn(client, tmp_path, monkeypatch):
    from src import files_tree

    root = tmp_path / "files"
    (root / "Collections" / "Notes" / "Documents").mkdir(parents=True)
    monkeypatch.setattr(files_tree, "root_for", lambda c: root)
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    monkeypatch.setattr(module_workers, "start", lambda key: False)
    monkeypatch.setattr(notebook_export, "export", lambda c, uids, fmt, together, options, title="": (b"%PDF-1", (title or "Cave") + ".pdf", "application/pdf"))
    with db.connect(client.app.state.settings.db_path) as c:
        yield c


def test_the_short_text_form_fills_the_same_spec(conn):
    themes.save(conn, "mine", {"accent": "#123456"})
    got = specs.normalize(conn, {"text": "--article a.md, Cave --tag uni --cite academia --theme mine"})
    assert got["sources"] == ["file:a.md", "note:Cave", "tag:uni"]
    assert (got["doc_class"], got["citations"], got["theme"]) == ("article", "academia", "mine")
    assert specs.normalize(conn, {"sources": [{"tag": "uni"}]})["citations"] == "chicago"
    with pytest.raises(specs.SpecError):
        specs.normalize(conn, {"sources": ["n1"], "theme": "nope"})


def test_a_queued_build_is_kept_in_files_beside_its_spec(conn):
    queued = service.build(conn, {"sources": ["n1"], "title": "Essay"})
    assert queued["state"] == "queued"
    assert jobs.run_next(conn) and not jobs.run_next(conn)
    done = service.job(conn, queued["id"])
    assert (done["state"], done["file"]) == ("done", "Collections/Notes/Documents/Exports/Essay.pdf")
    assert [r["name"] for r in service.recipes(conn)["recipes"]] == ["Essay"]


def test_a_failed_build_says_why(conn, monkeypatch):
    def broken(*a, **k):
        raise notebook_export.ExportError("Texign is not installed")

    monkeypatch.setattr(notebook_export, "export", broken)
    job = service.build(conn, {"sources": ["n1"]})
    jobs.run_next(conn)
    assert service.job(conn, job["id"])["error"] == "Texign is not installed"


def test_a_recipe_is_built_again_by_name_with_changes(conn):
    service.save_recipe(conn, "Chapter 2", {"sources": ["n1"], "lang": "en"})
    job = service.build(conn, {"citations": "academia"}, recipe="Chapter 2")
    assert (job["spec"]["lang"], job["spec"]["citations"], job["spec"]["sources"]) == ("en", "academia", ["note:n1"])
    service.delete_recipe(conn, "Chapter 2")
    assert service.recipes(conn)["recipes"] == []


def test_the_apps_colour_theme_does_not_change_a_document(conn):
    db.set_app_meta(conn, "color_theme", "nord")
    db.set_app_meta(conn, "accent_color", "blue")
    assert themes.palette(conn, "texign") is None and list(themes.names(conn)) == ["texign"]


def test_a_theme_of_the_users_is_saved_only_when_readable(conn):
    saved = service.save_theme(conn, "mine", {"accent": "#123456"})
    assert saved["colors"]["accent"] == "#123456" and service.change_settings(conn, {"theme": "mine"})["defaults"]["theme"] == "mine"
    for name, colors in (("pale", {"accent": "#ffeeee"}), ("texign", {"accent": "#000000"}), ("bad", {"ink": "red}\\input{x"})):
        with pytest.raises(EditError):
            service.save_theme(conn, name, colors)


def test_the_mcp_tools_appear_with_the_module_and_need_both_scopes(conn, monkeypatch):
    both = {"uid": "t", "scopes": "read:notes write:files"}
    assert "build_document" in {t.name for t in mcp_server.visible_tools(both)}
    assert "build_document" not in {t.name for t in mcp_server.visible_tools({"scopes": "read:notes"})}
    refused = mcp_server.call_tool(conn, "build_document", {"text": "--note Cave"}, {"uid": "t", "scopes": "write:files"})
    assert refused["isError"] and "read:notes" in refused["content"][0]["text"]
    built = mcp_server.call_tool(conn, "build_document", {"text": "--note Cave"}, both)
    assert built["structuredContent"]["state"] == "queued"
    monkeypatch.setattr(modules, "is_enabled", lambda key: key != "texign")
    assert "build_document" not in {t.name for t in mcp_server.visible_tools(both)}


def test_the_api_queues_a_build_for_a_token_with_both_scopes(client, conn):
    def auth(scopes):
        _, secret = access_tokens.create_personal_token(conn, "t", scopes)
        return {"Authorization": f"Bearer {secret}"}

    body = {"sources": ["n1"], "class": "article"}
    assert client.post("/api/v1/documents", json=body, headers=auth("write:files")).status_code == 403
    assert client.post("/api/v1/documents", json=body, headers=auth("read:notes")).status_code == 403
    ok = client.post("/api/v1/documents", json=body, headers=auth("read:notes write:files"))
    assert ok.status_code == 202
    state = client.get(f"/api/v1/documents/jobs/{ok.json()['id']}", headers=auth("read:notes"))
    assert state.json()["state"] == "queued"
    assert client.get("/api/v1/documents/options", headers=auth("read:notes")).json()["defaults"]["citations"] == "chicago"


def test_with_the_module_on_the_window_queues_and_follows_the_build(client, conn):
    answer = client.post("/notebook/export", data={"uids": ["n1"], "format": "texign"})
    assert answer.status_code == 202
    job = answer.json()["job"]
    jobs.run_next(conn)
    assert client.get(f"/documents/jobs/{job}").json()["state"] == "done"
    assert client.get(f"/documents/jobs/{job}/file").content == b"%PDF-1"
