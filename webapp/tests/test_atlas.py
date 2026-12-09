"""Atlas, Cartobench inside Curodav: maps are folders in C: > Maps, finished maps are uploaded as they are, builds run as jobs with the
engine's own environment, a note's figure can show a map and Texign prints it with its sources."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src import db, files_tree, notebook_latex, volumes
from src.atlas import engine, jobs, maps, page
from src.texign import checks
from tests.test_notebook_export import client  # noqa: F401

CTL = Path(__file__).resolve().parents[2] / "scripts" / "curodav-ctl"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
BIB = "@misc{pleiades,\n  title = {Pleiades},\n  year = {2026}\n}\n\n@misc{own1,\n  note = {After Arrian}\n}\n"


def _conn(client):
    return db.connect(client.app.state.settings.db_path)


def _maker_map(conn, name="egipt", title="Egiptul antic", built=True):
    folder = engine.maps_dir(conn) / name
    (folder / "build" / "svg").mkdir(parents=True)
    (folder / "map.yaml").write_text(f"# a map\nmap:\n  title: \"{title}\"\n  style: auto\nregion: egypt\nyear: -1350\nshow: {{}}\n", encoding="utf-8")
    if built:
        (folder / "build" / "svg" / "map.svg").write_text(SVG, encoding="utf-8")
        (folder / "build" / "svg" / "map.pdf").write_bytes(b"%PDF-1.4 map")
        (folder / "build" / "svg" / "sources.bib").write_text(BIB, encoding="utf-8")
    return folder


def test_maps_are_folders_in_the_first_volume(client):
    with _conn(client) as conn:
        assert engine.maps_dir(conn) == files_tree.root_for(conn) / "Collections" / "Maps"
        _maker_map(conn)
        got = maps.listing(conn)
    assert [(m["name"], m["title"], m["made"], m["year"], m["files"], m["bib"]) for m in got] == [
        ("egipt", "Egiptul antic", "maker", "1350 BC", ["pdf", "svg"], True)]
    assert volumes.refusal("Collections/Maps/egipt", "map.yaml") == "" and volumes.refusal("Collections/Maps", "song.mp3")


def test_a_map_is_found_by_the_src_a_note_keeps(client):
    assert maps.name_from_src("/atlas/maps/orient-1/egipt") == "orient-1/egipt"
    assert maps.name_from_src("/atlas/maps/../etc") == "" and maps.name_from_src("/notebook/images/abc") == ""
    with _conn(client) as conn:
        _maker_map(conn)
        assert maps.file_for(conn, "egipt", "view").name == "map.svg"
        assert maps.file_for(conn, "egipt", "print").name == "map.pdf"
        assert maps.file_for(conn, "egipt", "bib").name == "sources.bib"
        assert maps.file_for(conn, "../egipt", "view") is None and maps.file_for(conn, "nowhere", "view") is None


def test_a_finished_map_is_uploaded_as_it_is(client):
    with _conn(client) as conn:
        name = maps.upload(conn, "Dacia în 106", [("dacia.svg", SVG.encode()), ("dacia.bib", BIB.encode())])
        again = maps.upload(conn, "Dacia în 106", [("dacia.png", b"\x89PNG")])
        assert (name, again) == ("dacia-in-106", "dacia-in-106-2")
        info = maps.get(conn, name)
        assert (info["title"], info["made"], info["files"], info["bib"]) == ("Dacia în 106", "upload", ["svg"], True)
        with pytest.raises(maps.MapError):
            maps.upload(conn, "Only sources", [("x.bib", BIB.encode())])
        with pytest.raises(maps.MapError):
            maps.upload(conn, "Song", [("x.mp3", b"ID3")])
        with pytest.raises(maps.MapError):
            jobs.add(conn, name)  # an uploaded map is not built
        maps.rename(conn, name, "Dacia romană")
        assert maps.get(conn, name)["title"] == "Dacia romană"


def test_a_build_runs_the_engine_with_its_own_environment(client, monkeypatch):
    script = ("import sys, os, pathlib; p = pathlib.Path(sys.argv[2]) / 'build' / 'svg'; p.mkdir(parents=True, exist_ok=True);"
              "(p / 'map.svg').write_text(os.environ['CARTOBENCH_MAPS'])")
    monkeypatch.setattr(engine, "ready", lambda: True)
    monkeypatch.setattr(engine, "command", lambda *args: [sys.executable, "-c", script, *args])
    monkeypatch.setattr("src.module_workers.start", lambda key: False)
    with _conn(client) as conn:
        folder = _maker_map(conn, built=False)
        job = jobs.add(conn, "egipt")
        assert jobs.add(conn, "egipt")["id"] == job["id"]  # one waiting build of a map at a time
        assert jobs.run_next(conn) and not jobs.run_next(conn)
        assert jobs.get(conn, job["id"])["state"] == "done"
        assert (folder / "build" / "svg" / "map.svg").read_text() == str(engine.maps_dir(conn))
        monkeypatch.setattr(engine, "command", lambda *args: [sys.executable, "-c", "print('reading'); print('✗ URLError: no network'); raise SystemExit(1)"])
        failed = jobs.add(conn, "egipt", "quiz")
        jobs.run_next(conn)
        assert jobs.get(conn, failed["id"])["error"] == "URLError: no network"


def test_without_the_engine_a_build_says_how_to_install_it(client, monkeypatch):
    monkeypatch.setenv("CC_ATLAS_PYTHON", "")
    with _conn(client) as conn:
        _maker_map(conn)
        with pytest.raises(maps.MapError, match="curodav-ctl atlas install"):
            jobs.add(conn, "egipt")


def test_the_atlas_page_lists_serves_and_uploads_maps(client):
    with _conn(client) as conn:
        _maker_map(conn)
    listing = client.get("/atlas").text
    assert "Egiptul antic" in listing and "/atlas/maker?open=egipt" in listing and "Upload a finished map" in listing
    svg = client.get("/atlas/maps/egipt")
    assert svg.headers["content-type"].startswith("image/svg+xml") and "sandbox" in svg.headers["content-security-policy"]
    assert client.get("/atlas/maps/egipt?file=pdf").headers["content-disposition"].startswith("attachment")
    assert client.get("/atlas/maps/egipt?file=nope").status_code == 404 and client.get("/atlas/maps/nowhere").status_code == 404
    assert client.get("/atlas/maps.json").json()["maps"][0]["src"] == "/atlas/maps/egipt"
    sent = client.post("/atlas/upload", data={"title": "Roma"}, files=[("files", ("roma.svg", SVG.encode(), "image/svg+xml"))], follow_redirects=False)
    assert sent.status_code == 303 and "Roma" in client.get("/atlas").text
    refused = client.post("/atlas/upload", data={"title": "x"}, files=[("files", ("x.exe", b"MZ", "application/octet-stream"))],
                          headers={"X-Requested-With": "fetch"})
    assert refused.status_code == 422
    assert "not installed" in client.get("/atlas/maker").text and client.get("/atlas/builds").status_code == 200


def test_the_map_maker_answers_through_curodav_once_it_runs(client, monkeypatch):
    monkeypatch.setattr(engine, "port", lambda: 9)  # nothing listens there
    down = client.get("/atlas/maker/app/")
    assert down.status_code == 503 and "curodav-ctl atlas install" in down.text
    assert "frame-ancestors 'self'" in down.headers["content-security-policy"] and down.headers["x-frame-options"] == "SAMEORIGIN"


def test_texign_prints_a_map_with_its_sources():
    note = {"title": "Akhenaton", "date": "", "blocks": [{"type": "image", "data": {
        "images": [{"src": "/atlas/maps/egipt", "alt": "Egipt"}], "caption": "Egiptul în 1350 î.Hr.", "credit": "", "numbered": True}}]}
    tex, collected = notebook_latex.document([note], notebook_latex.Options(), maps=lambda name: (b"%PDF map", "pdf", BIB) if name == "egipt" else None)
    assert r"\image[body]{n1-map1.pdf}{Egiptul în 1350 î.Hr.}" in tex and collected.images["n1-map1.pdf"] == b"%PDF map"
    bib = collected.images["sources.bib"].decode()
    assert "@misc{atlas-pleiades," in bib and "@misc{atlas-own1," in bib and r"\nocite{atlas-pleiades,atlas-own1}" in tex
    tex, collected = notebook_latex.document([note], notebook_latex.Options(), maps=lambda name: None)
    assert r"\image" not in tex and "sources.bib" not in collected.images


def test_the_checks_name_a_map_that_is_missing(client):
    note = {"title": "Akhenaton", "blocks": [{"type": "image", "data": {"images": [{"src": "/atlas/maps/gone"}], "caption": "Map"}}]}
    with _conn(client) as conn:
        assert [p["kind"] for p in checks._map_problems(conn, [note])] == ["map"]
        _maker_map(conn, "gone")
        assert checks._map_problems(conn, [note]) == []


def test_the_engine_runs_from_curodavs_folder_with_its_data_apart(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_ATLAS_DATA", str(tmp_path / "atlas"))
    got = engine.env(tmp_path / "Maps")
    assert got["PYTHONPATH"] == str(engine.CODE) and (engine.CODE / "cartobench" / "quiz.py").is_file()
    assert got["XDG_DATA_HOME"] == str(tmp_path / "atlas" / "data") and got["CARTOBENCH_LOCK"] == str(tmp_path / "atlas" / "sources.lock")
    assert got["CARTOBENCH_MAPS"] == str(tmp_path / "Maps") and got["CARTOBENCH_BASE"] == page.engine.MOUNT == "/atlas/maker/app"
    assert json.loads((engine.CODE / "sources.lock").read_text())  # the pinned data the install starts from


def _ctl(*args):
    return subprocess.run(["bash", str(CTL), "atlas", "install", *args], capture_output=True, text=True, timeout=60)


def test_atlas_install_dry_run_changes_nothing():
    done = _ctl("--dry-run")
    assert done.returncode == 0, done.stderr
    assert "nothing is changed" in done.stdout and "requirements.txt" in done.stdout
    assert _ctl("--nope").returncode == 2 and _ctl("--dry-run", "--data=relative").returncode == 2
