"""The shared module base: records with terms, stages, activity and export, so a module is mostly configuration."""

import io
import json
import zipfile

import pytest

from src import db, module_kit as kit

NOTE = kit.declare(kit.Kind("demo", "note", "Note", (kit.Field("title", "Title", required=True), kit.Field("due", "Due", "date"),
                                                      kit.Field("level", "Level", "choice", ("easy", "hard")), kit.Field("lines", "Lines", "list")),
                            stages=(kit.Stage("idea", "Idea"), kit.Stage("done", "Done", "green")), term_groups=("tags", "keywords"), ordered=True))


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "k.sqlite") as c:
        yield c


def test_a_record_is_stored_validated_and_read_back_with_its_terms(conn):
    r = kit.create(conn, "demo", "note", {"title": " First ", "due": "2026-12-06", "lines": "a, b,a"}, terms={"tags": ["History", "history", "Debate"]})
    assert (r["title"], r["stage"], r["lines"], r["terms"]["tags"]) == ("First", "idea", ["a", "b"], ["Debate", "History"])
    with pytest.raises(kit.KitError) as bad:
        kit.create(conn, "demo", "note", {"title": "x", "due": "tomorrow"})
    assert bad.value.field == "due"
    with pytest.raises(kit.KitError):
        kit.create(conn, "demo", "note", {"title": ""})


def test_records_are_found_by_all_or_any_term_and_text(conn):
    kit.create(conn, "demo", "note", {"title": "Greece"}, terms={"keywords": ["ancient", "greece"]})
    kit.create(conn, "demo", "note", {"title": "Rome"}, terms={"keywords": ["ancient", "rome"]})
    titles = lambda **k: [r["title"] for r in kit.list_records(conn, "demo", "note", **k)]
    assert titles(terms={"keywords": ["Ancient"]}) == ["Greece", "Rome"]
    assert titles(terms={"keywords": ["ancient", "rome"]}) == ["Rome"]
    assert titles(terms={"keywords": ["greece", "rome"]}, any_terms=True) == ["Greece", "Rome"]
    assert titles(q="gre") == ["Greece"]
    assert kit.term_counts(conn, "demo", "note", "keywords")[0] == ("ancient", 2)


def test_stage_changes_and_edits_show_in_the_activity(conn):
    r = kit.create(conn, "demo", "note", {"title": "A"})
    kit.update(conn, r["uid"], {"title": "B", "level": "hard"})
    kit.set_stage(conn, r["uid"], "done")
    kit.set_stage(conn, r["uid"], "done")
    what = [a["what"] for a in kit.activity(conn, r["uid"])]
    assert what == ["Stage: Idea to Done", "Changed level", "Changed title", "Created"]
    assert kit.stage_counts(conn, "demo", "note") == {"idea": 0, "done": 1}
    with pytest.raises(kit.KitError):
        kit.set_stage(conn, r["uid"], "nope")


def test_ordered_records_can_be_moved(conn):
    a, b, c = (kit.create(conn, "demo", "note", {"title": t}, parent="p") for t in "abc")
    kit.move(conn, c["uid"], 0)
    assert [r["title"] for r in kit.list_records(conn, "demo", "note", parent="p")] == ["c", "a", "b"]


def test_deleting_takes_the_children_and_keeps_a_deleted_line(conn):
    parent = kit.create(conn, "demo", "note", {"title": "P"})
    child = kit.create(conn, "demo", "note", {"title": "C"}, parent=parent["uid"], terms={"tags": ["x"]})
    assert kit.delete(conn, parent["uid"]) and not kit.delete(conn, parent["uid"])
    assert kit.get(conn, child["uid"]) is None
    assert conn.execute("SELECT COUNT(*) FROM module_record_terms").fetchone()[0] == 0
    assert kit.activity(conn, parent["uid"])[0]["what"] == "Deleted"


def test_a_module_exports_as_one_zip_with_json_csv_and_activity(conn):
    kit.create(conn, "demo", "note", {"title": "A, with comma", "lines": ["x", "y"]}, terms={"tags": ["t"]})
    kit.export_extra("demo", lambda c, put: put("extra.txt", b"hello"))
    z = zipfile.ZipFile(io.BytesIO(kit.export_zip(conn, "demo")))
    assert {"note.json", "note.csv", "activity.json", "extra.txt"} <= set(z.namelist())
    assert json.loads(z.read("note.json"))[0]["terms"]["tags"] == ["t"]
    assert '"A, with comma"' in z.read("note.csv").decode() and "x; y" in z.read("note.csv").decode()
