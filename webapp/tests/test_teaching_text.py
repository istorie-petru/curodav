"""A text with questions is written in a small part of Markdown; these keep what each mark means and that no HTML comes out."""
from src import teaching_text as tt


def test_headings_paragraphs_quotes_and_lists_become_blocks():
    found = tt.blocks("# Title\nOne line\nsame paragraph.\n\n> A quote\n\n- a\n- b\n1. x\n2. y\n\nLast")
    assert [b["kind"] for b in found] == ["heading", "paragraph", "quote", "list", "list", "paragraph"]
    assert found[1]["plain"] == "One line same paragraph." and found[3]["ordered"] is False and found[4]["ordered"] is True
    assert [i["plain"] for i in found[4]["items"]] == ["x", "y"]


def test_bold_italic_and_underline_are_runs_and_lone_stars_stay_text():
    faces = [(r["text"], r["bold"], r["italic"], r["underline"]) for r in tt.runs("**b** and *i* and _u_ and ++w++")]
    assert faces == [("b", True, False, False), (" and ", False, False, False), ("i", False, True, False), (" and ", False, False, False),
                     ("u", False, True, False), (" and ", False, False, False), ("w", False, False, True)]
    assert tt.plain("2*3*4 and snake_case_name") == "2*3*4 and snake_case_name"


def test_markup_stays_text():
    assert tt.plain("<script>x</script>") == "<script>x</script>"
    assert tt.first_line("\n\n## Heading **here**\nbody") == "Heading here"
