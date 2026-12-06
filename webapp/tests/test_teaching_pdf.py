"""Worksheets, answer sheets and scoresheets come out as PDFs with the right files, names and page parity."""

import subprocess
import shutil

import pytest

from src import teaching_pdf as tp, teaching_worksheet as tw


def bank():
    out = []
    for i in range(12):
        out.append({"uid": f"c{i:02d}", "type": "choice", "text": f"Care este capitala Daciei romane {i}?", "answer": "", "points": 1, "parent": "", "position": 0,
                    "options": [{"text": "Sarmizegetusa", "correct": True}, {"text": "Roma", "correct": False}, {"text": "Ulpia Traiana", "correct": i % 2 == 0}],
                    "terms": {"keywords": ["rome"], "tags": []}})
        out.append({"uid": f"t{i:02d}", "type": "truefalse", "text": f"Afirmația {i} este adevărată.", "answer": "true", "points": 1, "parent": "", "position": 0,
                    "options": [], "terms": {"keywords": ["rome"], "tags": []}})
    out.append({"uid": "x", "type": "long", "text": "Explică „decolonizarea”. " * 30, "answer": "Model", "points": 5, "parent": "", "position": 0, "options": [], "terms": {"keywords": ["rome"]}})
    return out


DESIGN = [{"id": "a", "type": "choice", "count": 5, "multi": False, "keywords": ["rome"]}, {"id": "b", "type": "choice", "count": 3, "multi": True, "keywords": ["rome"], "mode": "french"},
          {"id": "c", "type": "truefalse", "count": 4, "keywords": ["rome"]}, {"id": "d", "type": "long", "count": 1, "keywords": ["rome"]}]


def pages(data: bytes) -> int:
    return data.count(b"/Type /Page ")


def test_an_export_has_a_worksheet_answer_sheet_and_scoresheet_per_exam():
    r = tw.generate(DESIGN, bank(), 3, "questions")
    files = tp.build_files(r, "Test, secolul XX")
    assert sorted(files) == sorted(f"Test, secolul XX - {n} - {k}.pdf" for n in ("Alpaca 1", "Brazil 2", "Cobalt 3") for k in ("worksheet", "answer sheet", "scoresheet"))
    assert all(f.startswith(b"%PDF") for f in files.values())


def test_identical_exams_share_one_universal_answer_sheet():
    files = tp.build_files(tw.generate(DESIGN, bank(), 3, "identical"), "T", identical=True)
    assert [n for n in files if "answer" in n] == ["T - all exams - answer sheet.pdf"]


def test_single_file_puts_all_exams_after_each_other_with_even_page_counts():
    r = tw.generate(DESIGN, bank(), 4, "questions")
    files = tp.build_files(r, "T", single=True, duplex=True)
    sheet = files["T - worksheets.pdf"]
    each = pages(tp.build_files(r, "T", single=False, duplex=True)["T - Alpaca 1 - worksheet.pdf"])
    assert each % 2 == 0 and pages(sheet) == each * 4


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="poppler not installed")
def test_the_worksheet_text_reads_back_with_romanian_letters(tmp_path):
    r = tw.generate(DESIGN, bank(), 1, "questions")
    path = tmp_path / "w.pdf"
    path.write_bytes(tp.build_files(r, "Școala României", answers=False, scores=False)["Școala României - Alpaca 1 - worksheet.pdf"])
    text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True).stdout
    assert "Școala României" in text and "Alpaca 1" in text and "capitala Daciei" in text


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="poppler not installed")
def test_a_text_block_prints_its_markdown_without_marks_and_the_questions_after_it(tmp_path):
    text = {"uid": "tx", "type": "text", "parent": "", "position": 0, "options": [], "answer": "",
            "text": "# Cine erau\nCei mai **viteji** și mai *drepți* dintre traci.\n\n> Se cred nemuritori.\n\n- Zalmoxis\n- Sarmizegetusa", "terms": {"keywords": ["geti"]}}
    kid = {"uid": "k", "type": "short", "text": "Cine i-a descris pe geți?", "answer": "Herodot", "parent": "", "position": 1, "options": [], "terms": {"keywords": ["geti"]}}
    r = tw.generate([{"id": "t", "type": "text", "count": 1, "keywords": ["geti"]}, {"id": "q", "type": "short", "count": 1, "keywords": ["geti"]}], [text, kid], 1, "questions")
    path = tmp_path / "w.pdf"
    path.write_bytes(tp.build_files(r, "T", answers=False, scores=False)["T - Alpaca 1 - worksheet.pdf"])
    out = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True).stdout
    for part in ("Cine erau", "Zalmoxis", "viteji și mai drepți", "Se cred nemuritori.", "A. Short answer", "descris pe geți"):
        assert part in out, part
    assert "**" not in out and "# " not in out and out.index("Zalmoxis") < out.index("descris pe geți")
