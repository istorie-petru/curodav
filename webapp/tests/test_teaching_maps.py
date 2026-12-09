"""Blank maps on Teaching worksheets: places drawn per exam from an Atlas map, numbered, answered, and the map printed as a picture."""

import io

from PIL import Image

from src import pdf_writer as pw, teaching_pdf as tp, teaching_worksheet as tw

PLACES = [{"name": n, "x": 0.1 * i, "y": 0.05 * i} for i, n in enumerate(["Sardis", "Susa", "Babylon", "Memphis", "Persepolis", "Tyre", "Gaza", "susa"], 1)]
MAPS = {"persia": {"title": "Persia", "width_mm": 200, "height_mm": 100, "places": PLACES}}


def block(count=4):
    return [{"id": "m1", "type": tw.MAP, "map": "persia", "count": count}]


def test_each_exam_numbers_its_own_places_and_answers_them():
    res = tw.generate(block(), [], 3, "questions", seed="s", maps=MAPS)
    items = [v["blocks"][0]["items"][0] for v in res.variants]
    assert all(len(i["places"]) == 4 and [p["mark"] for p in i["places"]] == [1, 2, 3, 4] for i in items)
    assert len({tuple(p["name"] for p in i["places"]) for i in items}) > 1
    first = items[0]
    assert first["answer"] == "; ".join(f"{p['mark']} = {p['name']}" for p in first["places"])
    assert first["aspect"] == 0.5 and res.variants[0]["points"] == 100 and not res.shortages


def test_identical_exams_share_the_places_and_names_are_counted_once():
    res = tw.generate(block(), [], 2, "identical", seed="s", maps=MAPS)
    a, b = (v["blocks"][0]["items"][0]["places"] for v in res.variants)
    assert a == b
    assert len(tw.map_places(block()[0], MAPS)) == 7


def test_a_map_with_too_few_places_or_not_made_is_short():
    short = tw.shortages(block(9), [], 1, "questions", MAPS)
    assert [(s.keyword, s.needed, s.available) for s in short] == [("places on the map", 9, 7)]
    assert tw.shortages(block(), [], 1, "questions", {})[0].available == 0
    assert tw.generate(block(), [], 1, maps={}).variants[0]["blocks"][0]["items"] == []


def test_the_pdf_writer_stores_a_picture_once_and_places_it():
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "JPEG")
    doc = pw.Document("t")
    key = doc.add_image(buf.getvalue(), 40, 20)
    assert doc.add_image(buf.getvalue(), 40, 20) == key
    for _ in range(2):
        doc.new_page().image(20, 20, 80, 40, key)
    pdf = doc.save()
    assert pdf.count(b"/DCTDecode") == 1 and b"/XObject" in pdf and pdf.count(f"/Im{key} ".encode()) == 2


def test_the_worksheet_prints_the_map_and_the_answer_sheet_lists_the_places():
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(buf, "JPEG")
    res = tw.generate(block(), [], 1, seed="s", maps=MAPS)
    files = tp.build_files(res, "Persia", options={"maps": {"persia": (buf.getvalue(), 400, 200)}})
    sheet = next(v for k, v in files.items() if k.endswith("worksheet.pdf"))
    assert b"/DCTDecode" in sheet
    assert any(k.endswith("answer sheet.pdf") for k in files)
