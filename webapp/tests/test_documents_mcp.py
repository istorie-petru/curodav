"""The AI builds and changes designed documents (worksheets, articles, books) through MCP, with a guide to the house rules
(István 2026-12-13). Its worksheets' questions stay out of the bank until István saves the document in the editor."""

from __future__ import annotations

import json
from urllib.parse import quote

from src import db, mcp_server
from tests.test_documents_designer import docs  # noqa: F401
from tests.test_notebook_export import client  # noqa: F401

SCOPES = "read:notes read:files write:files"


def _call(c, name, args, scopes=SCOPES):
    with db.connect(c.app.state.settings.db_path) as conn:
        got = mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                                {"uid": "t1", "scopes": scopes})
    if "error" in got:
        return {"error": got["error"]["message"]}
    res = got["result"]
    return {"error": res["content"][0]["text"]} if res.get("isError") else res["structuredContent"]


WORKSHEET = {
    "title": "Unirea din 1859", "kind": "worksheet", "lang": "ro", "keywords": ["unirea"],
    "parts": [
        {"type": "title", "school": "Liceul", "instructions": "Citiți cu atenție."},
        {"id": "s1", "type": "section", "title": "Citiți sursa și răspundeți", "children": [
            {"type": "quote", "body": "Text al sursei.", "author": "Kogălniceanu", "ref": "1857"},
            {"id": "q1", "type": "question", "item": {"type": "choice", "q": "Cine a fost ales domn?",
                                                       "choices": [{"t": "Cuza", "ok": True}, {"t": "Carol", "ok": False}, {"t": "Ferdinand"}]}},
            {"id": "q2", "type": "question", "item": {"type": "cloze", "q": "Unirea a avut loc în [1859]."}},
            {"id": "q3", "type": "question", "item": {"type": "long", "q": "Prezentați două cauze.",
                                                       "criteria": [{"t": "o cauză", "points": 2}, {"t": "a doua cauză", "points": 2}]}},
        ]},
        {"type": "columns", "widths": "1:1", "cols": [[{"type": "text", "body": "Stânga"}], [{"type": "wordbank", "words": "a, b"}]]},
        {"type": "pagebreak"},
        {"type": "answers", "title": "Barem"},
    ],
}


def test_the_tools_and_the_guide_are_offered_with_the_files_scopes(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        names = {t["name"] for t in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"uid": "t", "scopes": SCOPES})["result"]["tools"]}
        reads = {t["name"] for t in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"uid": "t", "scopes": "read:files"})["result"]["tools"]}
    assert {"document_guide", "list_documents", "get_document", "create_document", "edit_document", "copy_document", "print_document"} <= names
    assert {"create_document", "edit_document"}.isdisjoint(reads) and "get_document" in reads
    assert not any("delete" in n for n in names)
    assert "document_guide" in mcp_server.INSTRUCTIONS
    start = _call(docs, "document_guide", {})
    assert "capitals only for a single word" in start["guide"] and "worksheet" in start["topics"]
    for topic in ("worksheet", "exam", "article", "book", "parts", "questions", "look"):
        assert len(_call(docs, "document_guide", {"topic": topic})["guide"]) > 200
    values = _call(docs, "document_guide", {"topic": "values"})["values"]
    assert "cloze" in values["question_types"] and "classroom" in values["themes"] and "pts_rule" in values["look"]


def test_a_worksheet_is_built_in_one_call_and_opens_in_the_editor(docs):
    made = _call(docs, "create_document", WORKSHEET)
    assert "error" not in made, made
    assert made["kind"] == "worksheet" and made["theme"] == "classroom" and made["style"] == "compact" and made["lang"] == "ro"
    assert made["path"] == "Collections/Notes/Documents/Unirea din 1859.document.json" and made["made_by_ai"]
    rows = {r["id"]: r for r in made["outline"]}
    assert rows["q1"]["in"] == "s1" and rows["q1"]["depth"] == 1 and rows["q3"]["about"].startswith("[long]")
    assert made["total_points"] == 1 + 1 + 4  # choice 1, a blank 1, criteria 2 + 2
    assert made["problems"] == []
    doc = docs.get("/documents/doc?path=" + quote(made["path"])).json()["doc"]
    sec = next(m for m in doc["modules"] if m["type"] == "section")
    assert [m["type"] for m in sec["children"]] == ["quote", "question", "question", "question"] and sec["numbering"] == "auto"
    assert docs.post("/documents/doc/preview", json={"doc": doc}).status_code == 200
    listed = _call(docs, "list_documents", {"kind": "worksheet"})["items"]
    assert listed[0]["uid"] == made["uid"]
    assert "Cuza" in _call(docs, "get_document", {"document": made["uid"], "show": "markdown"})["markdown"]


def test_problems_name_what_to_fix(docs):
    made = _call(docs, "create_document", {"title": "Rough", "kind": "worksheet", "parts": [
        {"id": "c", "type": "question", "item": {"type": "choice", "q": "Which?", "choices": [{"t": "A"}, {"t": "B"}]}},
        {"id": "t", "type": "question", "item": {"type": "truefalse", "q": "True?"}},
        {"id": "h", "type": "text", "heading": "BIG LOUD TITLE", "body": "x"},
        {"id": "b", "type": "bibliography"}]})
    probs = " | ".join(made["problems"])
    assert "c: no right choice" in probs and "t: no answer" in probs and "h: capitals" in probs
    assert "b: a bibliography part does not print in a worksheet" in probs and "no Answer key" in probs
    assert made["outline"][0]["type"] == "title"  # a title part is added when none is given


def test_edits_go_in_steps_all_or_none_and_need_the_revision(docs):
    made = _call(docs, "create_document", WORKSHEET)
    rev = made["revision"]
    stale = _call(docs, "edit_document", {"document": made["uid"], "revision": "000000000000", "steps": [{"do": "remove", "id": "q2"}]})
    assert "conflict" in stale["error"]
    bad = _call(docs, "edit_document", {"document": made["uid"], "revision": rev, "steps": [
        {"do": "remove", "id": "q2"}, {"do": "change", "id": "nowhere", "fields": {"title": "x"}}]})
    assert "step 2" in bad["error"]
    assert "q2" in {r["id"] for r in _call(docs, "get_document", {"document": made["uid"], "show": "outline"})["outline"]}
    done = _call(docs, "edit_document", {"document": made["uid"], "revision": rev, "steps": [
        {"do": "set", "title": "Unirea", "theme": "classroom", "style": "loose", "look": {"pts_rule": "each", "pts_each": 2}},
        {"do": "change", "id": "q1", "fields": {"item": {"q": "Cine a devenit domn în 1859?"}}},
        {"do": "add", "part": {"id": "q4", "type": "question", "item": {"type": "truefalse", "q": "Cuza a fost domn.", "a": "true"}}, "after": "q2"},
        {"do": "move", "id": "q3", "into": "s1"},
        {"do": "add", "parts": [{"type": "text", "heading": "Notă", "body": "Lucrați singuri."}], "into": next(r["id"] for r in made["outline"] if r["type"] == "columns"), "column": 1},
        {"do": "remove", "id": "q2"}]})
    assert "error" not in done, done
    ids = [r["id"] for r in done["outline"] if r.get("in") == "s1"]
    assert ids[1:] == ["q1", "q4", "q3"] and done["style"] == "loose" and done["title"] == "Unirea"
    assert done["total_points"] == 2 + 2 + 4  # each question 2 now, the criteria still count
    assert done["kept_version"] in done["versions"]
    deep = _call(docs, "edit_document", {"document": made["uid"], "revision": done["revision"], "steps": [
        {"do": "add", "part": {"type": "cover"}, "into": "s1"}]})
    assert "cannot sit inside" in deep["error"]
    back = _call(docs, "edit_document", {"document": made["uid"], "revision": done["revision"], "steps": [{"do": "restore", "version": done["kept_version"]}]})
    assert "q2" in {r["id"] for r in back["outline"]} and back["title"] == "Unirea din 1859"


def test_a_book_and_an_article_start_from_their_kind(docs):
    art = _call(docs, "create_document", {"title": "Essay", "kind": "article", "theme": "academic", "parts": [
        {"type": "text", "heading": "Intro", "body": "Some **text**."}, {"type": "bibliography"}]})
    assert art["theme"] == "academic" and art["style"] == "normal" and not art["problems"]
    book = _call(docs, "create_document", {"title": "Recap", "kind": "book", "parts": [{"type": "cover"}, {"type": "contents"}]})
    assert book["kind"] == "book" and [r["type"] for r in book["outline"]] == ["cover", "contents"]
    assert "kind is one of" in _call(docs, "create_document", {"title": "X", "kind": "poster"})["error"]
    assert "unknown look" in _call(docs, "create_document", {"title": "X", "look": {"sparkles": 1}})["error"]
    copied = _call(docs, "copy_document", {"document": "Essay", "title": "Essay 2"})
    assert copied["title"] == "Essay 2" and copied["uid"] != art["uid"]


def test_ai_questions_stay_out_of_the_bank_until_istvan_saves_the_document(docs):
    from src import teaching as t

    made = _call(docs, "create_document", WORKSHEET)

    def bank():
        with db.connect(docs.app.state.settings.db_path) as conn:
            return sorted(q["text"] for q in t._records(conn, "question") if str(q.get("origin") or "").startswith(made["uid"] + ":"))

    assert bank() == []
    doc = docs.get("/documents/doc?path=" + quote(made["path"])).json()["doc"]
    assert doc["ai"] is True
    saved = docs.post("/documents/doc", json={"path": made["path"], "doc": doc}).json()["doc"]
    assert "ai" not in saved and len(bank()) == 3
    rev = _call(docs, "get_document", {"document": made["uid"], "show": "outline"})["revision"]
    _call(docs, "edit_document", {"document": made["uid"], "revision": rev, "steps": [
        {"do": "change", "id": "q1", "fields": {"item": {"q": "Changed by the AI?"}}},
        {"do": "add", "part": {"type": "question", "item": {"type": "short", "q": "New AI question?", "a": "x"}}, "into": "s1"}]})
    assert "Cine a fost ales domn?" in bank() and "Changed by the AI?" not in bank() and "New AI question?" not in bank()


def test_printing_queues_a_build_and_nothing_deletes_a_document(docs):
    made = _call(docs, "create_document", WORKSHEET)
    queued = _call(docs, "print_document", {"document": made["uid"], "what": "answers"})
    assert queued["build"] and queued["printed"] == 1
    assert "only a document with Questions from the bank" in _call(docs, "print_document", {"document": made["uid"], "what": "exam"})["error"]
    with db.connect(docs.app.state.settings.db_path) as conn:
        from src.texign import jobs

        assert json.loads(json.dumps(jobs.get(conn, queued["build"])["spec"]))["variant"] == "answers"
    assert _call(docs, "get_document", {"document": made["uid"], "show": "outline"})["uid"] == made["uid"]
