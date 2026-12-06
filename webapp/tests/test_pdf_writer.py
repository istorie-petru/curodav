"""The PDF writer measures and embeds text, including Romanian letters, and produces a file readers open."""

import io

from src import pdf_writer as pw


def test_romanian_letters_have_glyphs_and_widths():
    f = pw.Font.get("regular")
    assert all(f.has(c) for c in "ăâîșțĂÂÎȘȚ")
    assert f.width("Istorie", 10) > 0 and f.width("ii", 10) < f.width("mm", 10)


def test_long_text_wraps_inside_the_width():
    lines = pw.wrap("Unirea Principatelor Române " * 8, "regular", 10, 60)
    assert len(lines) > 2 and all(pw.Font.get("regular").width(l, 10) <= 60 for l in lines)


def test_a_document_saves_as_a_readable_pdf(tmp_path):
    doc = pw.Document("Test ăș")
    page = doc.new_page()
    page.text(20, 30, "Școala României", "bold", 14)
    page.rect(20, 40, 50, 10)
    page.circle(30, 60, 2)
    page.line(20, 70, 90, 70, dash=(1, 1))
    doc.new_page().text(10, 10, "Pagina 2")
    data = doc.save()
    assert data.startswith(b"%PDF") and data.rstrip().endswith(b"%%EOF")
