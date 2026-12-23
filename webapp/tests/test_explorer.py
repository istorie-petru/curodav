"""The Explorer: one tree and list over notes and entries, the information pane and its quick edit (features/explorer.md)."""

import pytest
from fastapi.testclient import TestClient

from src import db, modules


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path)


def _seed(client):
    with _conn(client) as conn:
        conn.execute("INSERT OR IGNORE INTO label_groups (name, color, icon) VALUES ('Study', 'blue', 'book-open')")
        conn.execute("INSERT OR IGNORE INTO label_config (name, label_group, color) VALUES ('Greek', 'Study', 'teal')")
        conn.commit()
        for uid, title in (("n1", "Plato notes"), ("n2", "Loose thought")):
            db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [], "document_type": "simple", "note_type": "", "is_template": 0,
                                               "created_at": "2026-11-01T10:00:00", "updated_at": "2026-11-02T10:00:00"})
        from src import tags

        tags.set_object_tags(conn, "notebook", "n1", ["Greek"])
        conn.execute("INSERT INTO citations (uid, type, title, space, created_at, updated_at) VALUES ('c1', 'film', 'Ikiru', 'Study', '2026-11-01', '2026-11-03')")
        conn.commit()


def test_the_page_lists_notes_and_entries_in_one_tree(client):
    _seed(client)
    page = client.get("/explorer?sub=1").text
    assert "Plato notes" in page and "Loose thought" in page and "Ikiru" in page
    assert "Study" in page and "Greek" in page


def test_a_tag_folder_holds_its_notes_and_a_kind_folder_its_entries(client):
    _seed(client)
    tagged = client.get("/explorer", params={"space": "Study", "tag": "Greek"}).text
    assert "Plato notes" in tagged and "Loose thought" not in tagged and "Ikiru" not in tagged
    films = client.get("/explorer", params={"space": "Study", "kind": "film"}).text
    assert "Ikiru" in films and "Plato notes" not in films


def test_unfiled_and_the_sub_folder_switch(client):
    _seed(client)
    assert "Loose thought" in client.get("/explorer", params={"space": "~"}).text
    direct = client.get("/explorer", params={"space": "Study", "sub": "0"}).text
    assert "Plato notes" not in direct and "Ikiru" not in direct


def test_the_information_pane_and_its_inline_edits(client):
    _seed(client)
    pane = client.get("/explorer/info", params={"type": "note", "uid": "n1"}).text
    assert "Plato notes" in pane and 'value="Greek"' in pane and "vi-row" in pane
    assert client.post("/explorer/note/n1/update-field", json={"field": "title", "value": "Plato, revised"}).json() == {"ok": True}
    assert client.post("/explorer/note/n1/update-field", json={"field": "tags", "value": []}).status_code == 200
    with _conn(client) as conn:
        assert db.get_notebook_document(conn, "n1")["title"] == "Plato, revised"
        from src import tags

        assert tags.tags_for_object(conn, "notebook", "n1") == []
    assert client.post("/explorer/entry/c1/update-field", json={"field": "status", "value": "finished"}).status_code == 200
    assert client.post("/explorer/entry/c1/update-field", json={"field": "year", "value": "1952"}).status_code == 200
    with _conn(client) as conn:
        c = db.get_citation(conn, "c1")
        assert c["status"] == "finished" and c["year"] == "1952"
    assert client.post("/explorer/note/n1/update-field", json={"field": "title", "value": " "}).status_code == 400
    assert client.post("/explorer/note/n1/update-field", json={"field": "content", "value": "x"}).status_code == 400
    assert client.post("/explorer/note/nope/update-field", json={"field": "title", "value": "x"}).status_code == 404


def test_the_address_bar_and_up_button(client):
    _seed(client)
    page = client.get("/explorer", params={"space": "Study", "kind": "film"}).text
    assert "Plack" in page and 'aria-current="page">Film<' in page
    assert 'href="/explorer?space=Study" title="Up one folder"' in page


def test_a_tag_from_another_space_is_refused(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("INSERT OR IGNORE INTO label_groups (name) VALUES ('Home')")
        conn.execute("INSERT OR IGNORE INTO label_config (name, label_group) VALUES ('Garden', 'Home')")
        conn.commit()
    refused = client.post("/explorer/note/n1/update-field", json={"field": "tags", "value": ["Greek", "Garden"]})
    assert refused.status_code == 400


def test_notebook_folders_and_library_search_terms(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("UPDATE notebook_documents SET pinned = 1 WHERE uid = 'n2'")
        conn.execute("UPDATE citations SET status = 'finished', year = '1952' WHERE uid = 'c1'")
        conn.execute("INSERT INTO citations (uid, type, title, space, year, created_at, updated_at) VALUES ('c2', 'book', 'Phaedo', 'Study', '1990', '2026-11-01', '2026-11-01')")
        conn.commit()
    pinned = client.get("/explorer", params={"folder": "pinned"}).text
    assert "Loose thought" in pinned and "Plato notes" not in pinned
    assert "Plato notes" in client.get("/explorer", params={"folder": "recent"}).text
    assert client.get("/explorer", params={"folder": "templates"}).status_code == 200
    films = client.get("/explorer", params={"q": "type:film"}).text
    assert "Ikiru" in films and "Phaedo" not in films and "Plato notes" not in films
    old = client.get("/explorer", params={"q": "year:<1960"}).text
    assert "Ikiru" in old and "Phaedo" not in old
    assert "Ikiru" in client.get("/explorer", params={"q": "status:finished"}).text


def test_moving_onto_folders_and_deleting(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("INSERT OR IGNORE INTO label_config (name, label_group, color) VALUES ('Latin', 'Study', 'amber')")
        conn.execute("INSERT OR IGNORE INTO label_groups (name) VALUES ('Home')")
        conn.commit()
    from src import tags

    moved = client.post("/explorer/move", json={"items": [{"type": "note", "uid": "n1"}], "space": "Study", "tag": "Latin"})
    assert moved.json() == {"ok": True, "moved": 1}
    with _conn(client) as conn:
        assert tags.tags_for_object(conn, "notebook", "n1") == ["Latin"]
    client.post("/explorer/move", json={"items": [{"type": "note", "uid": "n1"}], "space": "Study", "tag": "Greek", "keep": True})
    with _conn(client) as conn:
        assert sorted(tags.tags_for_object(conn, "notebook", "n1")) == ["Greek", "Latin"]
    client.post("/explorer/move", json={"items": [{"type": "note", "uid": "n1"}, {"type": "entry", "uid": "c1"}], "space": "Home"})
    with _conn(client) as conn:
        assert tags.tags_for_object(conn, "notebook", "n1") == [] and tags.item_space(conn, "notebook", "n1") == "Home"
        assert db.get_citation(conn, "c1")["space"] == "Home"
    assert client.post("/explorer/move", json={"items": [{"type": "note", "uid": "n1"}], "space": "Study", "tag": "Nope"}).status_code == 400
    done = client.post("/explorer/delete", json={"items": [{"type": "note", "uid": "n2"}, {"type": "entry", "uid": "c1"}, {"type": "note", "uid": "missing"}]})
    assert done.json()["deleted"] == 2
    with _conn(client) as conn:
        assert db.get_notebook_document(conn, "n2") is None and db.get_citation(conn, "c1") is None


def test_type_and_status_filters(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("UPDATE citations SET status = 'finished' WHERE uid = 'c1'")
        conn.execute("INSERT INTO citations (uid, type, title, space, created_at, updated_at) VALUES ('c2', 'book', 'Phaedo', 'Study', '2026-11-01', '2026-11-01')")
        conn.commit()
    notes = client.get("/explorer", params={"type": "note"}).text
    assert "Plato notes" in notes and "Ikiru" not in notes and "Phaedo" not in notes
    books = client.get("/explorer", params={"type": "book"}).text
    assert "Phaedo" in books and "Ikiru" not in books and "Plato notes" not in books
    both = client.get("/explorer", params=[("type", "note"), ("type", "film")]).text
    assert "Plato notes" in both and "Ikiru" in both and "Phaedo" not in both
    done = client.get("/explorer", params={"status": "finished"}).text
    assert "Ikiru" in done and "Phaedo" not in done and "Plato notes" not in done


def test_library_has_type_folders_only_and_each_is_the_editable_table(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("UPDATE citations SET status = 'current' WHERE uid = 'c1'")
        conn.commit()
    tree = client.get("/explorer?sub=1").text
    assert "folder=lib%3A" not in tree and "lib:" not in tree
    page = client.get("/explorer", params={"folder": "library:type:film"}).text
    assert "Ikiru" in page and "Phaedo" not in page and 'data-explorer-cmd="book-tidy"' in page and "explorer-books" in page
    study = client.get("/explorer", params={"space": "Study"}).text
    assert 'id="explorer-folder-summary"' in study and "Items" in study


def test_author_source_filters_sorts_and_glossary_groups(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("INSERT INTO citations (uid, type, title, space, year, url, created_at, updated_at) VALUES ('c2', 'book', 'Phaedo', 'Study', '1990', 'https://x.org', '2026-11-01', '2026-11-01')")
        conn.execute("UPDATE citations SET year = '1952' WHERE uid = 'c1'")
        conn.execute("INSERT INTO glossary_terms (uid, term, kind, subject) VALUES ('g1', 'Logos', 'Concept', 'Philosophy'), ('g2', 'Athens', 'Place', '')")
        conn.commit()
    linked = client.get("/explorer", params={"source": "url"}).text
    assert "Phaedo" in linked and "Ikiru" not in linked
    by_year = client.get("/explorer", params={"sort": "year", "type": ["book", "film"]}).text
    assert by_year.index("Phaedo") < by_year.index("Ikiru")
    concepts = client.get("/explorer", params={"folder": "terms:kind:Concept"}).text
    assert "Logos" in concepts and "Athens" not in concepts
    assert "Logos" in client.get("/explorer", params={"folder": "terms:subject:Philosophy"}).text
    page = client.get("/explorer", params={"folder": "terms"}).text  # the Notebook's own page, Entries view
    assert "Logos" in page and "Athens" in page and 'aria-current="page"' in page


def test_old_notebook_pages_open_the_notebook_and_the_library_has_its_page(client):
    html = {"accept": "text/html"}
    def where(url, **params):
        r = client.get(url, params=params, headers=html, follow_redirects=False)
        return r.status_code, r.headers.get("location", "")
    assert where("/notebook")[0] == 200  # the Notebook's own page again
    assert where("/notebook/folder", kind="space", name="Study", tag="Greek") == (307, "/notebook?space=Study&tag=Greek")
    assert where("/notebook/folder", kind="journal", name="2026") == (307, "/notebook?view=journal")
    assert where("/notebook/glossary", kind="Concept") == (307, "/notebook?view=terms")
    assert where("/library", layout="grid", type="film") == (303, "/plack")  # the Library's page became Plack's (5.9.0)
    assert where("/library", open="b1") == (303, "/plack?open=b1")


def test_folders_come_first_in_the_list(client):
    _seed(client)
    root = client.get("/explorer?sub=1").text
    assert 'data-title="Notebook"' in root and 'data-title="Study"' not in root  # spaces are not folders
    study = client.get("/explorer", params={"space": "Study"}).text
    assert 'data-title="Greek"' in study and 'data-drop-tag="Greek"' in study
    assert study.index('data-title="Greek"') < study.index("Plato notes")
    assert 'data-type="folder"' not in client.get("/explorer", params={"space": "Study", "tag": "Greek"}).text


def test_the_notebook_page_lists_notes_by_view_and_space(client):
    _seed(client)
    notebook = client.get("/notebook").text
    assert "Plato notes" in notebook and "Loose thought" in notebook and "/window" in notebook  # notes open in the note window
    study = client.get("/notebook", params={"space": "Study"}).text
    assert "Plato notes" in study and "Loose thought" not in study
    greek = client.get("/notebook", params={"space": "Study", "tag": "Greek"}).text
    assert "Plato notes" in greek
    films = client.get("/explorer", params={"folder": "library:type:film"}).text
    assert "Ikiru" in films and "Plato notes" not in films


def test_notebook_entries_are_sorted_by_type_then_name_with_their_space(client):
    from src import notebook_page

    _seed(client)
    with _conn(client) as conn:
        db.ensure_entry_kind(conn, "Person")
        db.save_entry_subject(conn, "", "Ancient Greece", "blue")
        made = {name: db.upsert_glossary_term(conn, {"term": name, "definition": "", "kind": kind, "subject": subject})
                for name, kind, subject in (("Zeno", "Person", "Ancient Greece"), ("Agora", "Term", ""), ("Aristotle", "Person", ""))}
        db.set_notebook_glossary_terms(conn, "n1", [made["Zeno"]])
        conn.commit()
        rows = notebook_page.context(conn, view="terms")["rows"]
    assert [(r["kind"], r["title"]) for r in rows] == [("Person", "Aristotle"), ("Person", "Zeno"), ("Term", "Agora")]
    zeno = rows[1]
    assert zeno["space"] == "Study" and zeno["subject"] == "Ancient Greece" and zeno["subject_color"] == "blue"  # the space of the note it is in
    assert rows[0]["space"] == "" and rows[0]["space_look"] is None


def test_library_rows_show_only_what_their_type_has(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("INSERT INTO citations (uid, type, title, space, year, created_at, updated_at) VALUES ('c2', 'book', 'Phaedo', 'Study', '1990', '2026-11-01', '2026-11-01')")
        conn.commit()
    both = client.get("/explorer", params={"folder": "library:type:*"}).text
    assert ">Kind<" in both and ">By<" in both and "Ikiru" in both and "Phaedo" in both  # the standard table, its extra author column named for both kinds
    film_row = both[both.index('data-uid="c1"'):both.index('data-uid="c2"')] if both.index('data-uid="c1"') < both.index('data-uid="c2"') else both[both.index('data-uid="c1"'):]
    book_row = both[both.index('data-uid="c2"'):both.index('data-uid="c1"')] if both.index('data-uid="c2"') < both.index('data-uid="c1"') else both[both.index('data-uid="c2"'):]
    assert 'data-cell="publisher"' not in film_row and 'data-cell="publisher"' in book_row  # a film has no publisher
    films = client.get("/explorer", params={"folder": "library:type:*", "type": "film"}).text
    assert "Ikiru" in films and "Phaedo" not in films and ">Director<" in films and ">By<" not in films


def test_a_folders_count_is_the_number_of_items_it_lists(client):
    from src import explorer

    _seed(client)
    with _conn(client) as conn:
        tree = explorer.tree(conn)
        apps = {a["key"]: a for a in tree["apps"]}
        assert apps["notebook"]["children"] == [] and apps["library"]["count"] == 1  # the apps hold their files, not subfolders
        assert apps["notebook"]["count"] == len(explorer.special_items(conn, "notebook"))
        assert all(n["count"] for n in apps["library"]["children"])  # empty generated folders (Music, Pictures) are left out


def test_the_root_lists_the_volumes_and_the_bin(client):
    from src import explorer_files, files_tree, volumes

    with _conn(client) as conn:
        files_tree.sync(conn)
        names = [f["name"] for f in explorer_files.subfolders(conn, "files")]
        assert names == ["α", "Bin"]  # α, the user's own volume, shows only its letter; Home went into it
        volumes.set_style(conn, "c")
        assert [f["name"] for f in explorer_files.subfolders(conn, "files")] == ["C:", "Bin"]
        volumes.set_style(conn, "a")
        assert explorer_files.path_crumbs("files:Collections/Notes/Work", conn)[1:] == [{"name": "A:", "href": "/explorer?folder=files%3ACollections%2FNotes"},
                                                                                         {"name": "Work", "href": ""}]


def test_no_application_has_subfolders(client):
    from src import explorer, explorer_apps

    _seed(client)
    with _conn(client) as conn:
        apps = explorer.tree(conn)["apps"] + explorer_apps.tree(conn, None)
    assert {a["key"] for a in apps} >= {"notebook", "library", "contacts"}
    assert all(a["children"] == [] for a in apps if a["key"] != "feeds")  # every application is one flat list of its files
    assert [c["key"] for a in apps if a["key"] == "feeds" for c in a["children"]] == ["feeds:sources", "feeds:links"]  # except Feeds: sources and links apart (2026-12-06)


def test_the_library_is_the_standard_table_and_an_entry_without_a_file_opens_its_page(client):
    _seed(client)
    with _conn(client) as conn:
        conn.execute("INSERT INTO citations (uid, type, title, keywords_json, created_at, updated_at) VALUES ('c2', 'book', 'Phaedo', '[\"Greek\"]', '2026-11-01', '2026-11-01')")
        conn.commit()
    page = client.get("/explorer", params={"folder": "library:type:*", "view": "list"}).text
    assert ">Kind<" in page and ">Tags<" in page and ">Modified<" in page and "explorer-col-author" in page  # extra columns wait in the view menu
    assert 'data-explorer-col="year"' in page and 'id="explorer-selection" role="toolbar"' in page and 'id="book-bar"' not in page
    assert 'id="explorer-selection" role="toolbar" aria-label="Selected items" data-vault-trash="0" hidden' in page  # the bar shows only with a selection
    assert '<span class="cell-tag cal-gray">Greek</span>' in page  # an entry's keywords are its tags
    assert client.get("/explorer/book/c2", follow_redirects=False).headers["location"] == "/library/c2"  # nothing to read: its own page
    pane = client.get("/explorer/info", params={"type": "entry", "uid": "c2"}).text
    assert "Original year" in pane and "Subtitle" not in pane and "Modified" not in pane  # the rows of the entry's own page
