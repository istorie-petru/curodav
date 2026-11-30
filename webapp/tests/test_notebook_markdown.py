"""Notes as Curodav Markdown: every block and inline piece is written and read back without loss, the editor bundle writes the
same text (both run the cases in tools/editor-bundle/test/markdown-cases.json), and exported files carry the note's metadata."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from src import notebook_markdown as md
from src import notebook_markdown_inline as inl
from src.notebook_markdown_check import comparable
from src.notebook_markdown_names import Names

FIXTURE = json.loads((Path(__file__).resolve().parents[2] / "tools/editor-bundle/test/markdown-cases.json").read_text(encoding="utf-8"))
CASES = FIXTURE["cases"]
NAMES = {**FIXTURE["names"], "events": {k: tuple(v) for k, v in FIXTURE["names"]["events"].items()}}
BLOCK_CASES = [c for c in CASES if "blocks" in c]
TEXT_CASES = [c for c in CASES if "blocks" not in c]


@pytest.mark.parametrize("case", BLOCK_CASES, ids=[c["name"] for c in BLOCK_CASES])
def test_each_block_is_written_in_the_agreed_markdown(case):
    assert md.blocks_to_markdown(case["blocks"], Names(**NAMES)) == case["markdown"]


@pytest.mark.parametrize("case", BLOCK_CASES, ids=[c["name"] for c in BLOCK_CASES])
def test_reading_the_markdown_gives_back_the_same_note(case):
    again = md.markdown_to_blocks(case["markdown"], Names(**NAMES), cite_notes=True)
    assert comparable(again) == comparable(case["blocks"])
    assert md.blocks_to_markdown(again, Names(**NAMES)) == case["markdown"]


@pytest.mark.parametrize("case", TEXT_CASES, ids=[c["name"] for c in TEXT_CASES])
def test_markdown_read_and_written_again_is_canonical(case):
    assert md.blocks_to_markdown(md.markdown_to_blocks(case["markdown"], cite_notes=True)) == case.get("canonical", case["markdown"])


def test_references_are_written_by_name_and_read_back_to_their_ids():
    names = Names(notes={"u1": {"title": "The 1848 Revolution"}}, contacts={"p1": "Ana Pop"}, tasks={"t1": "Write the essay"},
                  events={"e1": ("Seminar 3", "2026-12-04")}, entries={"g1": "Boyar"}, handles={"c1": "giurescu1966"})
    blocks = [{"type": "paragraph", "data": {"text": (
        '<span class="cdx-wikilink" data-target-uid="u1" data-target-title="Old title">Old title</span> '
        '<data class="cdx-mention" data-kind="contact" value="contact:p1">A. Pop</data> '
        '<data class="cdx-mention" data-kind="task" value="task:t1">x</data> '
        '<data class="cdx-mention" data-kind="event" value="event:e1">x</data> '
        '<data class="cdx-mention" data-kind="entry" value="entry:g1">Boyar</data>'
        '<sup class="cdx-footnote-ref" data-note-id="a" data-note="" data-footnote-kind="page_citation" '
        'data-footnote-data="{&quot;citation&quot;: {&quot;uid&quot;: &quot;c1&quot;}, &quot;page&quot;: &quot;45&quot;}"></sup>')}}]
    text = md.blocks_to_markdown(blocks, names)
    assert text == ("[[The 1848 Revolution]] @[Ana Pop] $[Write the essay] $[Seminar 3, 2026-12-04] [[Boyar]][^1]\n\n"
                    "[^1]: [@giurescu1966, 45]\n")
    html = md.markdown_to_blocks(text, names, cite_notes=True)[0]["data"]["text"]
    for found in ('data-target-uid="u1"', 'value="contact:p1"', 'value="task:t1"', 'value="event:e1"', 'value="entry:g1"', "&quot;uid&quot;: &quot;c1&quot;"):
        assert found in html


def test_an_unknown_name_still_reads_as_a_reference():
    html = md.markdown_to_blocks("Ask @[Nobody Known] about [[Missing note]]\n")[0]["data"]["text"]
    assert 'value="contact:"' in html and 'data-target-title="Missing note"' in html


def test_a_stale_ibidem_is_written_as_an_automatic_citation():
    def cite(kind, page):
        data = json.dumps({"citation": {"uid": "c1"}, "page": page}).replace('"', "&quot;")
        return f'<sup class="cdx-footnote-ref" data-note-id="{page}" data-note="x" data-footnote-kind="{kind}" data-footnote-data="{data}"></sup>'
    text = md.blocks_to_markdown([{"type": "paragraph", "data": {"text": "a" + cite("ibidem", "4")}}])
    assert text.endswith("[^1]: [@c1, 4]\n")


def test_text_after_a_citation_is_kept_as_its_comment():
    text = "Claim[^1]\n\n[^1]: [@giurescu1966, 47]. He calls it a \"legal trick\".\n"
    assert md.blocks_to_markdown(md.markdown_to_blocks(text, cite_notes=True)) == text


def test_random_formatting_survives_a_round_trip():
    """Random text with every mark, atom and special character: protects the escaping and emphasis rules."""
    rng = random.Random(7)
    chars = list("ab c*_~^=`[]()\\<>|:#-+!@$%{}.1") + ["x ", "é", "", "http://x.org"]
    marks = [("bold",), ("italic",), ("strike",), ("underline",), ("code",), ("sub",), ("sup",), ("color", "red"), ("color", "yellow"), ("link", "https://e.org/p")]
    failures = 0
    for _ in range(300):
        runs = []
        for _ in range(rng.randint(1, 6)):
            if rng.random() < 0.1:
                runs.append(inl.atom("br"))
            else:
                runs.append(inl.text_run("".join(rng.choice(chars) for _ in range(rng.randint(1, 5))), frozenset(rng.sample(marks, rng.randint(0, 2)))))
        blocks = [{"type": "paragraph", "data": {"text": inl.runs_to_html(runs, lambda r: "")}}]
        text = md.blocks_to_markdown(blocks)
        again = md.markdown_to_blocks(text)
        failures += comparable(again) != comparable(blocks) or md.blocks_to_markdown(again) != text
    assert failures == 0


def test_an_exported_note_carries_its_metadata_and_no_id():
    doc = {"uid": "u1", "title": "Ada: notes", "note_type": "Lecture", "is_template": 1, "tags": ["History", "Seminar 3"],
           "journal_week": "2026-W48", "pinned": 1, "created_at": "2026-11-02T10:00:00+00:00", "properties": [{"key": "course", "value": "Modern history"}]}
    text = md.note_to_markdown(doc, [{"type": "paragraph", "data": {"text": "Hi"}}])
    assert text == ('---\ntitle: "Ada: notes"\ntype: Lecture\ntags: [History, Seminar 3]\ntemplate: true\njournal: 2026-W48\npinned: true\n'
                    'created: 2026-11-02\ncourse: Modern history\n---\n\nHi\n')
    note = md.parse_note(text, "x.md")
    assert (note["title"], note["note_type"], note["tags"], note["is_template"], note["journal_week"], note["pinned"]) == (
        "Ada: notes", "Lecture", ["History", "Seminar 3"], 1, "2026-W48", 1)
    assert note["properties"] == [{"key": "course", "value": "Modern history"}]


def test_older_exports_are_still_read():
    note = md.parse_note('---\nuid: "u1"\ntitle: "Old"\nlabels: ["a"]\nweek: "2026-W01"\n---\n\nbody\n', "x.md")
    assert (note["uid"], note["tags"], note["journal_week"]) == ("u1", ["a"], "2026-W01")


def test_a_plain_markdown_file_gets_its_title_from_the_first_heading_or_the_filename():
    assert md.parse_note("# Big idea\n\nbody\n", "a.md")["title"] == "Big idea"
    assert md.parse_note("body only\n", "folder/Meeting notes.md")["title"] == "Meeting notes"


def test_foreign_frontmatter_styles_are_understood():
    note = md.parse_note("---\ntitle: Obsidian note\ntags:\n  - a\n  - b\nstatus: draft\n---\ntext\n", "n.md")
    assert note["title"] == "Obsidian note" and note["tags"] == ["a", "b"] and note["properties"] == [{"key": "status", "value": "draft"}]
    assert md.parse_note("---\ntags: [x, y]\n---\nt\n", "n.md")["tags"] == ["x", "y"]


def test_a_reference_without_a_definition_stays_plain_text():
    assert md.markdown_to_blocks("Odd[^x] text\n")[0]["data"]["text"] == "Odd[^x] text"
