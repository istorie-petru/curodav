"""The promise: assistants delete nothing; the apps delete only what you ask them to. MCP has no tool that deletes, and /api/v1 has
no call that deletes a note or an entry. The calls the apps make to take away something else are written down here with what they
take, so a new one fails until someone allows it on purpose."""

from __future__ import annotations

import re

from src import access_tokens, api_auth, db, mcp_server
from tests.route_walk import every_route

WORDS = re.compile(r"delete|remove|trash|purge|destroy|erase|empty|wipe|\bbin\b|clear|drop|discard", re.I)

# Each is asked for by the person holding the phone or the page, with a token that may write in that area.
ALLOWED = {
    ("DELETE", "/api/v1/token"): "the token itself: signing out",
    ("DELETE", "/api/v1/tasks/{uid}"): "a task, in Mini",
    ("DELETE", "/api/v1/events/{uid}"): "an event, in Mini",
    ("DELETE", "/api/v1/time-allocations/{uid}"): "a Work, Leisure, Sleep or Transport time on the calendar; its tasks stay",
    ("DELETE", "/api/v1/contacts/{uid}"): "a contact, in Mini",
    ("DELETE", "/api/v1/finance/transactions/{uid}"): "a transaction, in Purse",
    ("DELETE", "/api/v1/finance/limits/{tag:path}"): "a monthly limit, in Purse",
    ("DELETE", "/api/v1/feeds/{uid}"): "a feed, in Mini",
    ("DELETE", "/api/v1/links/{uid}"): "a saved link, in Mini",
    ("GET", "/api/v1/sync/bin"): "lists what a sync deleted on the server, kept 90 days; only for a computer paired in person",
    ("POST", "/api/v1/sync/bin/restore"): "puts what a sync deleted back from the Bin; only for a computer paired in person",
    ("DELETE", "/api/v1/app-links/{app}/{kind}/{item}"): "the hub's link to an app's item, by that app's own worker; the item stays in the app (so does the batch's `gone`)",
    ("DELETE", "/api/v1/files"): "a file, into the Bin",
    ("GET", "/api/v1/files/trash"): "lists the Bin",
    ("POST", "/api/v1/files/trash/restore"): "puts a file back from the Bin",
    ("DELETE", "/api/v1/files/trash"): "one item of the Bin, for good",
    ("DELETE", "/api/v1/documents/recipes/{name}"): "a recipe of the Documents designer",
    ("DELETE", "/api/v1/documents/themes/{name}"): "a theme of the Documents designer",
    ("DELETE", "/api/v1/media/items/{uid}"): "an item of the library, in Plack; its files go to the Bin",
    ("DELETE", "/api/v1/media/items/{uid}/bookmarks/{bookmark}"): "a bookmark in a book",
    ("DELETE", "/api/v1/media/items/{uid}/highlights/{highlight}"): "a highlight in a book",
    ("DELETE", "/api/v1/media/items/{uid}/cover"): "a cover chosen by hand",
    ("DELETE", "/api/v1/media/items/{uid}/position"): "the place where a book or film was left",
    ("DELETE", "/api/v1/media/incoming/{waiting}"): "a file waiting to be added to Plack",
    ("DELETE", "/api/v1/media/collections/{uid}"): "a collection; its items stay",
    ("POST", "/api/v1/media/collections/{uid}/remove"): "an item from a collection; the item stays",
    ("DELETE", "/api/v1/media/music/playlists/{uid}"): "a playlist; its songs stay",
    ("POST", "/api/v1/media/music/care/trash"): "songs, into Sound's Bin",
    ("POST", "/api/v1/media/music/care/bin/empty"): "Sound's Bin, for good",
    ("POST", "/api/v1/media/music/care/incoming/{waiting}/drop"): "a file waiting to be added to Sound",
    ("DELETE", "/api/v1/media/art/items/{uid}"): "a picture, in Pineart",
    ("DELETE", "/api/v1/media/art/items/{uid}/versions/{version}"): "one version of a picture",
    ("DELETE", "/api/v1/media/art/boards/{uid}"): "a board; its pictures stay",
    ("DELETE", "/api/v1/media/art/categories/{name:path}"): "a category",
    ("DELETE", "/api/v1/media/art/keywords/{name:path}"): "a keyword",
    ("DELETE", "/api/v1/media/art/links/{uid}"): "a saved link, in Pineart",
    ("DELETE", "/api/v1/media/art/rules/{uid}"): "a sorting rule",
    ("POST", "/api/v1/notifications/clear"): "the bell's list",
    ("POST", "/api/v1/notifications/processes/clear"): "the bell's finished processes",
}


def _api(app) -> list[tuple[str, str]]:
    found = [(m, p) for m, p in every_route(app.app) if p.startswith("/api/v1/")]
    assert len(found) > 200, "the walk reaches the API"
    return found


def _token(data) -> dict[str, str]:
    """A token that may do everything a token can."""
    with data.conn() as conn:
        secret = access_tokens.create_personal_token(conn, "Everything", " ".join(access_tokens.SCOPES))[1]
        assert access_tokens.check_token(conn, secret), "the token works"
    api_auth.reset_rate_limits()
    return {"Authorization": f"Bearer {secret}"}


def test_no_tool_of_the_assistants_deletes_anything():
    names = [t.name for t in mcp_server.TOOLS]
    assert len(names) > 50
    assert [n for n in names if WORDS.search(n.replace("_", " "))] == []


def test_no_api_call_deletes_a_note_or_an_entry(app):
    held = [(m, p) for m, p in _api(app) if re.search(r"/(notes|notebook|entries|citations|glossary)\b", p) and (m == "DELETE" or WORDS.search(p))]
    assert held == []


def test_every_api_call_that_takes_something_away_is_written_down(app):
    taking = {(m, p) for m, p in _api(app) if m == "DELETE" or WORDS.search(p)}
    assert taking - set(ALLOWED) == set(), "a new call deletes something; allow it on purpose or take it out"
    assert set(ALLOWED) - taking == set(), "gone; take it off the list"


def test_asking_the_api_to_delete_a_note_or_an_entry_changes_nothing(app, data):
    token = _token(data)
    with data.conn() as conn:
        entry = db.upsert_glossary_term(conn, {"term": "Dasein", "definition": "Being there"})
        conn.commit()
        note = conn.execute("SELECT uid FROM notebook_documents WHERE is_template = 0").fetchone()[0]
    files = data.note_files()
    for path in (f"/api/v1/notes/{note}", f"/api/v1/entries/{entry}"):
        assert app.get(path, headers=token).status_code == 200, "the token reads it"
        assert app.delete(path, headers=token).status_code in (404, 405)
    with data.conn() as conn:
        assert db.get_notebook_document(conn, note) and db.get_glossary_term(conn, entry)
    assert data.note_files() == files


def test_a_notes_file_deleted_by_a_phone_can_be_put_back(app, data):
    token = _token(data)
    name, text = next(iter(data.note_files().items()))
    gone = app.delete("/api/v1/files", params={"path": f"Collections/Notes/{name}"}, headers=token)
    assert gone.status_code == 200 and name not in data.note_files(), gone.text
    back = app.post("/api/v1/files/trash/restore", json={"id": gone.json()["trash_id"]}, headers=token)
    assert back.status_code == 200
    assert data.note_files()[name] == text
