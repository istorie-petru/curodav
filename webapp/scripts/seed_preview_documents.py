#!/usr/bin/env python3
"""Fill a preview database with things to try Documents on (István 2026-12-17): My details with a logo and a signature
picture, history notes to copy in, one document of every kind New offers (the examples), a book, and one template of your own;
and (2026-12-18) the showcase in preview_showcase.py: slides, a worksheet for the projector and a long article that runs over
several pages (the diploma, poster, invitation and letter left with their kinds on 2026-12-20).

Usage, from webapp/ (./run.sh preview runs it on every start; it adds its things once, marked in app_meta):

    PYTHONPATH=src uv run python scripts/seed_preview_documents.py DB_PATH [--force]

It writes only next to DB_PATH (the files/ folder beside it) and refuses a database that is not a preview's (/tmp/...)
unless --force is given.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_args = [a for a in sys.argv[1:] if a != "--force"]
FORCE = "--force" in sys.argv[1:]
if not _args:
    sys.exit("Give the preview database's path.")
DB = Path(_args[0]).resolve()
if not str(DB).startswith("/tmp/") and not FORCE:
    sys.exit(f"{DB} is not a preview database under /tmp; refusing (pass --force to seed it anyway).")
for key in ("CC_FILES_DIR", "CURODAV_FILES_DIR", "CURODAV_DB_PATH"):
    os.environ.pop(key, None)  # the files go beside the preview database, never into a real data folder
os.environ["CC_DB_PATH"] = str(DB)
os.environ["CC_SKIP_AUTH"] = "1"

import logging

from fastapi.testclient import TestClient

logging.getLogger("httpx").setLevel(logging.WARNING)

from src import api_write, db
from src.files_tree import root_for
from src.main import create_app
from src.texign import designer, starts

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preview_showcase

MARK = "preview_documents_seeded"
SHOWCASE_MARK = "preview_documents_showcase"  # its own mark: a preview seeded before 2026-12-18 still gets the examples
FETCH = {"X-Requested-With": "fetch"}

NOTES = [
    ("Revoluția de la 1848 în Țările Române", """\
## Cauze

- criza economică din 1846–1847
- ideile liberale și naționale venite din Occident
- exemplul revoluțiilor de la Paris și Viena

## Desfășurare

În **Moldova**, mișcarea din martie 1848 se încheie repede. În **Țara Românească**, Proclamația de la Islaz (9 iunie 1848)
devine program de guvernare. În **Transilvania**, Adunarea de pe Câmpia Libertății de la Blaj cere drepturi pentru români.

## Urmări

Revoluția este înfrântă, dar programul ei pregătește *Unirea din 1859*.
"""),
    ("Unirea Principatelor (1859)", """\
## Context

După Războiul Crimeii, Congresul de la Paris (1856) lasă Principatele sub garanția marilor puteri.

## Dubla alegere

Alexandru Ioan Cuza este ales domn în Moldova (5 ianuarie 1859) și în Țara Românească (24 ianuarie 1859).

## Reforme

- secularizarea averilor mănăstirești (1863)
- reforma agrară (1864)
- legea instrucțiunii publice: școala primară gratuită și obligatorie
"""),
    ("Polis-ul grec: Atena și Sparta", """\
## Atena

Democrația ateniană: Adunarea poporului (Ecclesia), Sfatul celor 500, magistrați aleși prin tragere la sorți.

## Sparta

Oligarhie militară: doi regi, Gerousia, eforii. Educația (agoge) formează soldați.

| | Atena | Sparta |
| --- | --- | --- |
| Regim | democrație | oligarhie |
| Economie | comerț, meșteșuguri | agricultură |
"""),
    ("Republica romană", """\
## Instituții

- consulii: doi, aleși pe un an
- Senatul: foști magistrați, pe viață
- adunările poporului

## Criza Republicii

Războaiele civile ale secolului I î.Hr. duc la Principat (27 î.Hr., Augustus).
"""),
    ("Societatea feudală", """\
## Relațiile feudo-vasalice

Seniorul acordă un **feud**; vasalul îi datorează credință, ajutor militar și sfat.

## Ordinele sociale

Cei care se roagă (clerul), cei care luptă (nobilii), cei care muncesc (țăranii).
"""),
]

def _png(path: Path, kind: str) -> None:
    from PIL import Image, ImageDraw

    if kind == "logo":
        img = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((16, 16, 464, 464), fill=(21, 159, 81, 255))
        d.ellipse((56, 56, 424, 424), outline=(255, 255, 255, 255), width=12)
        d.polygon([(140, 164), (236, 184), (236, 336), (140, 316)], fill="white")
        d.polygon([(340, 164), (244, 184), (244, 336), (340, 316)], fill="white")
    else:
        img = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pts = [(30, 140), (70, 60), (100, 150), (130, 70), (170, 130), (210, 80), (240, 140), (290, 90), (330, 120), (380, 70),
               (420, 130), (470, 100), (560, 110)]
        d.line(pts, fill=(25, 40, 110, 255), width=7, joint="curve")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def showcase(c: TestClient, conn, pictures: Path) -> int:
    """The v2 examples (preview_showcase.py): pictures drawn into Home/Pictures, then one document each, saved as the editor saves."""
    for name in preview_showcase.PICTURES:
        if not (pictures / name).exists():
            preview_showcase.draw(pictures / name, name)
    pics = {p["name"]: p["uid"] for p in c.get("/documents/doc/choices").json().get("pictures", [])}
    made = 0
    for spec in preview_showcase.documents(pics):
        r = c.post("/documents/new", data={"title": spec["title"], "template": "blank", "kind": spec["kind"]}, headers=FETCH)
        if r.status_code != 200:
            print(f"Could not start {spec['title']}: {r.text[:200]}")
            continue
        path = r.json()["path"]
        doc = c.get("/documents/doc", params={"path": path}).json()["doc"]
        doc.update(title=spec["title"], subtitle=spec.get("subtitle", ""), look={**doc.get("look", {}), **spec["look"]},
                   modules=designer.build_parts(spec["recipe"], "ro"), design={**doc.get("design", {}), "lang": "ro"})
        r = c.post("/documents/doc", json={"path": path, "doc": doc})
        if r.status_code == 200:
            made += 1
        else:
            print(f"Could not save {spec['title']}: {r.text[:200]}")
    return made


def main() -> None:
    with db.connect(DB) as conn:
        db.init_schema(conn)
        if db.get_app_meta(conn, MARK) and db.get_app_meta(conn, SHOWCASE_MARK) and not FORCE:
            print("Documents preview data already there.")
            return
        only_showcase = bool(db.get_app_meta(conn, MARK)) and not FORCE
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        with db.connect(c.app.state.settings.db_path) as conn:
            if only_showcase:
                n = showcase(c, conn, root_for(conn) / "Home" / "Pictures")
                db.set_app_meta(conn, SHOWCASE_MARK, "1")
                conn.commit()
                print(f"Documents preview examples: {n} documents.")
                return
            root = root_for(conn)
            pictures = root / "Home" / "Pictures"
            _png(pictures / "Sigla școlii.png", "logo")
            _png(pictures / "Semnătura mea.png", "signature")
            choices = c.get("/documents/doc/choices").json()
            by_name = {p["name"]: p["uid"] for p in choices.get("pictures", [])}
            c.post("/documents/me", headers=FETCH, data={
                "author": "Petru Velcea", "role": "Profesor de istorie", "organization": "Colegiul Național „Mihai Eminescu”",
                "address": "Str. Exemplului 1\n700000 Iași", "location": "Iași", "phone": "0700 000 000", "email": "profesor@example.ro",
                "logo": by_name.get("Sigla școlii.png", ""), "signature": by_name.get("Semnătura mea.png", "")})
            from src import tags

            if tags.get_tag(conn, "Istorie") is None:
                tags.add_tag(conn, "Istorie", space="Personal", color="red", icon="landmark")
            for title, md in NOTES:
                api_write.create_note(conn, title=title, tag="Istorie", markdown=md, source="preview")
            conn.commit()
            made = []
            for ex in starts.examples():
                r = c.post("/documents/new/example", data={"key": ex["key"]}, headers=FETCH)
                if r.status_code == 200:
                    made.append(r.json()["path"])
            r = c.post("/documents/new", data={"title": "Curs de istorie modernă", "template": "book"}, headers=FETCH)
            if r.status_code == 200:
                made.append(r.json()["path"])
            letter = next((p for p in made if "Cerere" in p or "cerere" in p), made[0] if made else "")
            if letter:
                doc = c.get("/documents/doc", params={"path": letter}).json()["doc"]
                doc["title"] = "Cerere (șablonul meu)"
                c.post("/documents/doc/template", json={"doc": doc})
            shown = showcase(c, conn, pictures)
            db.set_app_meta(conn, MARK, "1")
            db.set_app_meta(conn, SHOWCASE_MARK, "1")
            conn.commit()
    print(f"Documents preview data: My details, a logo and a signature, {len(NOTES)} notes tagged Istorie, {len(made)} documents, 1 template, "
          f"{shown} examples of what Documents can make.")


if __name__ == "__main__":
    main()
