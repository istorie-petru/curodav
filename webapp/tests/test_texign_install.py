"""Texign on a server: the PDF format shows only when it can be built, and `curodav-ctl texign install --dry-run` changes nothing."""

import subprocess
from pathlib import Path

from src import db, notebook_export
from src.routers.notebook_export import export_options

CTL = Path(__file__).resolve().parents[2] / "scripts" / "curodav-ctl"


def _formats(conn):
    return [i["uid"] for i in next(r for r in export_options(conn)["rows"] if r["key"] == "format")["items"]]


def _texign(tmp_path, monkeypatch, tools):
    (tmp_path / "texign" / "tools").mkdir(parents=True)
    (tmp_path / "texign" / "tools" / "texign-build").write_text("")
    monkeypatch.setenv("CC_TEXIGN_DIR", str(tmp_path / "texign"))
    monkeypatch.setattr(notebook_export.shutil, "which", lambda name: f"/usr/bin/{name}" if name in tools else None)
    path = tmp_path / "t.sqlite"
    return path


def test_the_pdf_format_is_hidden_when_tex_is_missing(tmp_path, monkeypatch):
    with db.connect(_texign(tmp_path, monkeypatch, tools=())) as conn:
        assert "texign" not in _formats(conn)


def test_the_pdf_format_is_offered_when_texign_and_tex_are_there(tmp_path, monkeypatch):
    with db.connect(_texign(tmp_path, monkeypatch, tools=("lualatex", "biber"))) as conn:
        assert "texign" in _formats(conn)


def _ctl(*args):
    return subprocess.run(["bash", str(CTL), "texign", "install", *args], capture_output=True, text=True, timeout=60)


def test_a_dry_run_says_what_it_would_do_without_root():
    done = _ctl("--dry-run")
    assert done.returncode == 0, done.stderr
    assert "nothing is changed" in done.stdout and "Curodav's own Texign" in done.stdout


def test_texign_is_no_longer_fetched_from_elsewhere():
    done = _ctl("--dry-run", "--source=https://example.invalid/texign.git")
    assert done.returncode == 2 and "Usage:" in done.stderr


def test_an_unknown_option_is_refused():
    done = _ctl("--dry-run", "--nope")
    assert done.returncode == 2 and "Usage:" in done.stderr
