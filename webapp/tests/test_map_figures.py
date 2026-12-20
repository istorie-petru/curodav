"""Atlas moved to Cphy (AT-22, 2026-12-20): what it left in Curodav. An old map figure, map part or blank map shows and prints one quiet
line, linked to the built file in C: > Maps while it is there; nothing is rewritten, and C: > Maps shows inside α as ordinary files."""

from urllib.parse import quote

from src import db, explorer_files, files_tree, map_figures, notebook_html, notebook_latex, teaching_pdf, teaching_worksheet as tw
from src.texign import designer
from tests.test_documents_designer import _new, docs  # noqa: F401
from tests.test_notebook_export import client  # noqa: F401

LINE = "Map (Atlas moved to Cphy)"


def _maps(c):
    with db.connect(c.app.state.settings.db_path) as conn:
        root = files_tree.root_for(conn)
    built = root / "Collections" / "Maps" / "dacia" / "build" / "svg"
    (built / "steps").mkdir(parents=True)
    (built / "map.pdf").write_bytes(b"%PDF-1.4")
    (built / "map.png").write_bytes(b"png")
    (built / "steps" / "step-2.pdf").write_bytes(b"%PDF-1.4")
    return root


def test_an_old_figure_links_to_its_built_file_or_to_nothing(client):
    _maps(client)
    with db.connect(client.app.state.settings.db_path) as conn:
        assert map_figures.built_file(conn, "/atlas/maps/dacia") == "Collections/Maps/dacia/build/svg/map.pdf"
        assert map_figures.built_file(conn, "/atlas/maps/dacia?step=2") == "Collections/Maps/dacia/build/svg/steps/step-2.pdf"
        assert map_figures.link(conn, "/atlas/maps/dacia") == "/explorer/open/" + quote("Collections/Maps/dacia/build/svg/map.pdf")
        assert map_figures.link(conn, "/atlas/maps/gone") == "" and map_figures.link(conn, "/atlas/maps/../x") == ""
        assert map_figures.link(conn, "/files/picture.png") == ""
    assert client.get("/explorer/old-map?src=/atlas/maps/dacia").json()["href"].endswith("map.pdf")
    assert client.get("/explorer/old-map?src=/atlas/maps/gone").json() == {"href": ""}


def test_a_note_prints_and_reads_the_quiet_line_in_place_of_the_map():
    figure = {"images": [{"src": "/atlas/maps/dacia"}, {"src": "data:image/png;base64,iVBORw0KGgo="}], "caption": "Dacia"}
    tex = notebook_latex._figure(figure, notebook_latex.Collected(), "n")
    assert LINE in tex and tex.count(r"\image[body]") == 1
    html = notebook_html._figure(figure, [])
    assert LINE in html and html.count("<img") == 1 and "/atlas/maps" not in html


def test_an_old_blank_map_draws_nothing_and_the_sheet_prints_without_it():
    blocks = [{"id": "m1", "type": tw.MAP, "map": "persia", "count": 4}]
    res = tw.generate(blocks, [], 2, "questions", seed="s")
    assert all(v["blocks"][0]["items"] == [] for v in res.variants) and res.shortages == []
    assert teaching_pdf.worksheet(res.variants[0], "Persia").doc is not None


def test_documents_offer_no_map_and_an_old_map_part_shows_and_prints_one_line(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        choices = designer.choices(conn)
    assert "maps" not in choices and "map" not in [m["type"] for m in choices["modules"]]
    assert all("map" not in g["types"] for g in choices["groups"]) and "map" not in [b["uid"] for b in choices["bank_types"]]
    _maps(docs)
    path = _new(docs)
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc["modules"].insert(2, {"id": "old", "type": "map", "src": "/atlas/maps/dacia", "caption": "Dacia"})
    docs.post("/documents/doc", json={"path": path, "doc": doc})
    kept = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    assert any(m["type"] == "map" and m["src"] == "/atlas/maps/dacia" for m in kept["modules"])  # never rewritten
    page = docs.post("/documents/doc/preview", json={"doc": kept}).text
    assert "Cphy" in page and "/explorer/open/Collections/Maps/dacia" in page  # the line in the document's language (Romanian here)
    with db.connect(docs.app.state.settings.db_path) as conn:
        tex, _ = designer.latex(conn, designer.normalize(conn, kept))
    assert "Cphy" in tex and "/atlas/" not in tex


def test_c_maps_shows_inside_alpha_while_it_holds_maps(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        assert explorer_files.MAPS not in [r["path"] for r in explorer_files.subfolders(conn, "files:" + explorer_files.volumes.ROOT)]
    _maps(client)
    with db.connect(client.app.state.settings.db_path) as conn:
        rows = explorer_files.subfolders(conn, "files:" + explorer_files.volumes.ROOT)
        assert "Collections/Maps" in [r["path"] for r in rows]
        assert explorer_files.parent("files:Collections/Maps") == explorer_files.parent("files:Templates")
        names = [c["name"] for c in explorer_files.path_crumbs("files:Collections/Maps/dacia", conn)]
        assert names[2:] == ["Maps", "dacia"]
