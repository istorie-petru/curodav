"""Worksheets written as blocks: the questions in them are the bank, old questions move into Loose questions, and the sheet prints."""

import pytest

from src import db, module_kit as kit, teaching as t, teaching_sheet as ts


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "t.sqlite") as c:
        yield c


def test_a_worksheet_is_written_block_by_block_and_its_questions_are_the_bank(conn):
    sheet = ts.new_sheet(conn, "Dacia", ["History"])
    ts.set_sheet(conn, sheet["uid"], "keywords", "dacia, rome")
    q = ts.view(conn, sheet["uid"])["blocks"][0]["id"]
    assert t.question_bank(conn) == []  # an empty question is kept but not drawn into automatic worksheets
    ts.change(conn, sheet["uid"], q, "text", "Who conquered Dacia?")
    ts.change(conn, sheet["uid"], q, "type", "choice")
    ts.change(conn, sheet["uid"], q, "options", [{"text": "Trajan", "correct": True}, {"text": "Nero"}, {"text": ""}])
    ts.change(conn, sheet["uid"], q, "own", "emperors")
    head = ts.add_block(conn, sheet["uid"], "heading")
    ts.move(conn, sheet["uid"], head, -1)
    ts.change(conn, sheet["uid"], head, "level", "1")
    ts.add_block(conn, sheet["uid"], "item", qtype="long")
    view = ts.view(conn, sheet["uid"])
    assert [(b["kind"], b.get("number")) for b in view["blocks"]] == [("heading", None), ("item", 1), ("item", 2)]
    bank = t.question_bank(conn)
    assert len(bank) == 1 and bank[0]["options"] == [{"text": "Trajan", "correct": True}, {"text": "Nero", "correct": False}]
    assert bank[0]["terms"] == {"keywords": ["dacia", "emperors", "rome"], "tags": ["History"]}
    ts.set_sheet(conn, sheet["uid"], "keywords", "dacia")
    assert kit.get(conn, bank[0]["uid"])["terms"]["keywords"] == ["dacia", "emperors"]
    assert ts.where_is(conn, bank[0]["uid"]) == (sheet["uid"], q)


def test_layout_blocks_check_their_values_and_questions_change_type_with_their_answer_space(conn):
    sheet = ts.new_sheet(conn)
    callout = ts.add_block(conn, sheet["uid"], "callout")
    with pytest.raises(t.TeachingError):
        ts.change(conn, sheet["uid"], callout, "color", "chartreuse")
    ts.change(conn, sheet["uid"], callout, "icon", "lightbulb")
    q = ts.view(conn, sheet["uid"])["blocks"][0]
    assert q["q"]["lines"] == 2
    ts.change(conn, sheet["uid"], q["id"], "type", "long")
    ts.change(conn, sheet["uid"], q["id"], "lines", 99)
    assert kit.get(conn, q["ref"])["lines"] == 40
    ts.change(conn, sheet["uid"], q["id"], "type", "truefalse")
    ts.change(conn, sheet["uid"], q["id"], "answer", "true")
    ts.change(conn, sheet["uid"], q["id"], "text", "Dacia fell in 106.")
    assert t.complete(kit.get(conn, q["ref"]))


def test_duplicate_and_remove_copy_and_drop_the_bank_question_and_deleting_the_sheet_takes_its_questions(conn):
    sheet = ts.new_sheet(conn)
    first = ts.view(conn, sheet["uid"])["blocks"][0]["id"]
    copy = ts.duplicate(conn, sheet["uid"], first)
    refs = [b["ref"] for b in ts.view(conn, sheet["uid"])["blocks"]]
    assert len(set(refs)) == 2
    ts.remove(conn, sheet["uid"], copy)
    assert len(t._records(conn, "question")) == 1
    t.delete_record(conn, refs[0])  # a question deleted on its own leaves its worksheet
    assert ts.view(conn, sheet["uid"])["blocks"] == []
    ts.add_block(conn, sheet["uid"], "item", qtype="text")
    t.delete_record(conn, sheet["uid"])
    assert t._records(conn, "question") == []


def test_questions_made_before_worksheets_move_once_into_loose_questions(conn):
    old = t.save_question(conn, {"type": "short", "text": "Old?"}, terms={"keywords": ["rome"]})
    assert ts.ensure_loose(conn) == 1 and ts.ensure_loose(conn) == 0
    loose = next(s for s in ts.sheets(conn) if s["title"] == ts.LOOSE)
    moved = kit.get(conn, old["uid"])
    assert moved["sheet"] == loose["uid"] and moved["own"] == ["rome"] and loose["questions"] == 1


def test_a_worksheet_prints_as_written_with_its_answer_sheet(conn):
    sheet = ts.new_sheet(conn, "Dacia")
    q = ts.view(conn, sheet["uid"])["blocks"][0]["id"]
    ts.change(conn, sheet["uid"], q, "text", "Who?")
    for kind in ("heading", "instruction", "callout", "pagebreak"):
        ts.add_block(conn, sheet["uid"], kind)
    ts.add_block(conn, sheet["uid"], "item", qtype="text")
    data, name = ts.pdf(conn, sheet["uid"])
    answers, aname = ts.pdf(conn, sheet["uid"], answers=True)
    assert data.startswith(b"%PDF") and answers.startswith(b"%PDF") and name == "Dacia - worksheet.pdf" and aname == "Dacia - answer sheet.pdf"
