#!/usr/bin/env python3
"""Demo documents for the Documents designer, in Romanian history: a Bacalaureat worksheet and a full model paper, a
multiple-choice test with its answer grid, a scientific article, a debate article, course notes, a thesis, a recap book
made from tags, a question bank on the Romanian Middle Ages and an exam drawn from the bank in 30 variants.

Only for a throwaway preview database, never your own data. From webapp/, with a preview running on port 8101:

    PYTHONPATH=src uv run python scripts/seed_documents_demo.py /tmp/curodav-preview-8101/curodav.sqlite

then reload Documents in the preview. It refuses any database under ~/.curodav, adds files to Home > Documents and a few
notes tagged "Evul Mediu românesc" and "Comunismul în România", and skips every document whose title is already there."""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE / "demo_documents"


def _guard(path: Path) -> None:
    real = path.resolve()
    if not real.is_file():
        sys.exit(f"No database at {real}. Start a preview first: ./run.sh preview")
    if Path.home().joinpath(".curodav").resolve() in real.parents:
        sys.exit("That is your own data folder (~/.curodav). The demo goes only into a preview database.")


NOTES = {
    "Evul Mediu românesc": [
        ("Întemeierea Țării Românești", "Basarab I unește formațiunile de la sud de Carpați și își afirmă independența față de Ungaria "
         "prin victoria de la **Posada** (1330).\n\n- Curtea de Argeș, prima reședință domnească\n- Mitropolia Ungrovlahiei, 1359"),
        ("Întemeierea Moldovei", "Descălecatul lui **Dragoș** din Maramureș, ca marcă de apărare a Ungariei, apoi al lui **Bogdan I** (1359), "
         "care rupe legătura de vasalitate.\n\n- Baia, Siret, apoi Suceava ca reședințe"),
        ("Mircea cel Bătrân", "Domn al Țării Românești între 1386 și 1418. Bătălia de la **Rovine** (1395), participarea la cruciada de la "
         "Nicopole (1396), stăpânirea Dobrogei.\n\n> [!note] Titulatura\n> „Mare voievod și domn, din mila lui Dumnezeu”."),
        ("Ștefan cel Mare", "Domn al Moldovei între 1457 și 1504. Victoria de la **Vaslui** (1475), înfrângerea de la Războieni (1476), "
         "ctitoriile de la Putna, Voroneț și Neamț."),
    ],
    "Comunismul în România": [
        ("Instaurarea regimului comunist", "Guvernul Petru Groza (6 martie 1945), alegerile falsificate din noiembrie 1946, "
         "abdicarea forțată a regelui Mihai I la **30 decembrie 1947**.\n\n- Constituția din 1948\n- Naționalizarea din 11 iunie 1948"),
        ("Colectivizarea agriculturii", "Începută în martie 1949, încheiată în 1962. Rezistența țăranilor a fost reprimată, "
         "chiaburii au fost deportați sau închiși."),
        ("Național-comunismul", "Declarația din aprilie 1964, condamnarea invadării Cehoslovaciei (august 1968), apoi **Tezele din iulie** "
         "1971 și cultul personalității lui Nicolae Ceaușescu."),
        ("Revoluția din decembrie 1989", "De la Timișoara (16 decembrie) la București (21-22 decembrie). Fuga și executarea lui "
         "Nicolae Ceaușescu, Frontul Salvării Naționale preia puterea."),
    ],
}

MIDDLE_AGES_QUIZ = [  # (question, options, index of the right one)
    ("Bătălia de la Posada a avut loc în anul:", ["1330", "1359", "1395", "1475"], 0),
    ("Victoria lui Mircea cel Bătrân împotriva lui Baiazid I s-a petrecut la:", ["Vaslui", "Rovine", "Posada", "Călugăreni"], 1),
    ("Primul domn al Moldovei independente a fost:", ["Dragoș", "Bogdan I", "Alexandru cel Bun", "Petru I"], 1),
    ("Ștefan cel Mare i-a învins pe otomani la Vaslui în:", ["1456", "1462", "1475", "1504"], 2),
    ("Vlad Țepeș a organizat atacul de noapte de la Târgoviște în:", ["1462", "1476", "1444", "1395"], 0),
    ("Iancu de Hunedoara a apărat Belgradul în:", ["1453", "1456", "1442", "1448"], 1),
    ("Mitropolia Ungrovlahiei a fost recunoscută de Patriarhia de la Constantinopol în:", ["1359", "1401", "1330", "1517"], 0),
    ("Mănăstirea Putna a fost ctitorită de:", ["Alexandru cel Bun", "Petru Rareș", "Ștefan cel Mare", "Mircea cel Bătrân"], 2),
    ("Cruciada de la Nicopole a avut loc în:", ["1396", "1444", "1456", "1365"], 0),
    ("Cruciada de la Varna a fost condusă de regele:", ["Sigismund de Luxemburg", "Vladislav al III-lea", "Matia Corvin", "Ludovic I"], 1),
    ("Reședința lui Ștefan cel Mare a fost la:", ["Baia", "Siret", "Suceava", "Iași"], 2),
    ("Mihai Viteazul i-a învins pe otomani la Călugăreni în:", ["1595", "1600", "1601", "1593"], 0),
]
MIDDLE_AGES_TF = [
    ("Basarab I a fost primul domn al Țării Românești independente.", "true"),
    ("Bătălia de la Războieni a fost o victorie a lui Ștefan cel Mare.", "false"),
    ("Mircea cel Bătrân a stăpânit Dobrogea.", "true"),
    ("Moldova a fost întemeiată înaintea Țării Românești.", "false"),
    ("Mihai Viteazul a realizat unirea din 1600.", "true"),
    ("Iancu de Hunedoara a fost domn al Moldovei.", "false"),
]


def _look(**over) -> dict:
    return {"style": "classroom", "nameline": True, "header": ["", "", ""], "footer": ["", "", "{page}"], **over}


def built_documents(note_uids: dict) -> list[dict]:
    """The documents made here (the rest come from demo_documents/): a question bank, an exam, a thesis and a recap book."""
    ma, co = "Evul Mediu românesc", "Comunismul în România"
    quiz = [{"id": f"c{i}", "type": "choice", "q": q, "points": 1, "keywords": ["evul mediu", ["ușor", "mediu", "greu"][i % 3]],
             "choices": [{"t": o, "ok": k == right} for k, o in enumerate(opts)]} for i, (q, opts, right) in enumerate(MIDDLE_AGES_QUIZ, 1)]
    tf = [{"id": f"t{i}", "type": "truefalse", "q": q, "a": a, "points": 1, "keywords": ["evul mediu"]} for i, (q, a) in enumerate(MIDDLE_AGES_TF, 1)]
    bank = {
        "title": "Bancă de întrebări — Evul Mediu românesc", "subtitle": "Întrebările din care se trag testele", "keywords": ["evul mediu", "Evul Mediu românesc"],
        "design": {"doc_class": "article", "lang": "ro"}, "look": _look(nameline=False),
        "modules": [{"id": "m1", "type": "title"},
                    {"id": "m2", "type": "exercises", "title": "Alegeți răspunsul corect", "items": quiz},
                    {"id": "m3", "type": "exercises", "title": "Adevărat sau fals", "items": tf},
                    {"id": "m4", "type": "exercises", "title": "Ordonați cronologic", "items": [
                        {"id": "o1", "type": "ordering", "q": "Așezați evenimentele în ordine cronologică.", "points": 2, "keywords": ["evul mediu"],
                         "order": ["Bătălia de la Posada", "Bătălia de la Rovine", "Bătălia de la Vaslui", "Bătălia de la Călugăreni"]}]},
                    {"id": "m5", "type": "pagebreak"}, {"id": "m6", "type": "answers", "title": "Răspunsuri"}],
    }
    exam = {
        "title": "Test — Evul Mediu românesc", "subtitle": "Clasa a IX-a · 45 de minute", "keywords": [],
        "design": {"doc_class": "article", "lang": "ro"}, "look": _look(header=["", "", "{variant}"], points="short", exercise="section", sections="roman"),
        "exam": {"variants": 30, "overlap": "questions", "shuffle": True, "total": 10, "duplex": True},
        "modules": [{"id": "m1", "type": "title"},
                    {"id": "m2", "type": "text", "heading": "", "body": "Toate subiectele sunt obligatorii. Se acordă 1 punct din oficiu. Timp de lucru: 45 de minute."},
                    {"id": "m3", "type": "bank", "title": "Alegeți răspunsul corect", "qtype": "choice", "count": 6, "keywords": ["evul mediu"],
                     "split": [{"keyword": "ușor", "percent": 34}, {"keyword": "mediu", "percent": 33}, {"keyword": "greu", "percent": 33}], "scoring": "all"},
                    {"id": "m4", "type": "bank", "title": "Adevărat sau fals", "qtype": "truefalse", "count": 3, "keywords": ["evul mediu"]},
                    {"id": "m5", "type": "grid", "title": "Foaie de răspunsuri"}],
    }
    thesis = {
        "title": "Propaganda regimului comunist în manualele de istorie (1948–1989)", "subtitle": "", "keywords": [],
        "design": {"doc_class": "book", "lang": "ro", "notes": "foot", "citations": "chicago", "sides": "two", "cover": "none"},
        "look": {"style": "academic", "chapter": "centred", "h1": "number", "h2": "number", "h3": "plain", "size": "large", "spacing": "onehalf",
                 "footer": ["", "{page}", ""]},
        "modules": [
            {"id": "m1", "type": "title", "institution": "Universitatea din București", "faculty": "Facultatea de Istorie",
             "programme": "Istorie", "kind": "Lucrare de licență", "supervisor": "Conf. univ. dr. Ana Popescu", "place": "București"},
            {"id": "m2", "type": "contents", "title": "Cuprins"},
            {"id": "m3", "type": "text", "heading": "Introducere", "body":
             "Manualul de istorie a fost, între 1948 și 1989, unul dintre cele mai eficiente instrumente ale propagandei. Lucrarea urmărește "
             "felul în care s-a schimbat imaginea trecutului: de la internaționalismul proletar al anilor '50 la **național-comunismul** "
             "anilor '70 și '80.\n\n## Întrebările cercetării\n\n- Ce teme apar și ce teme dispar din manuale?\n- Cum este prezentat "
             "conducătorul în fiecare etapă?\n- Ce rol au ilustrațiile și hărțile?\n\n## Metoda\n\nAnaliză de conținut pe un corpus de 24 de "
             "manuale de clasa a VIII-a și a XII-a, completată de documente de arhivă ale Ministerului Învățământului."},
            {"id": "m4", "type": "notes", "sources": [f"tag:{co}"]},
            {"id": "m5", "type": "quote", "body": "Istoria patriei trebuie să devină pentru tineret o școală a educației patriotice.",
             "author": "Nicolae Ceaușescu", "ref": "Expunere la Plenara CC al PCR, 1971"},
            {"id": "m6", "type": "text", "heading": "Concluzii", "body":
             "Manualele nu au descris trecutul, ci au construit o genealogie a regimului. Ruptura din 1964 este vizibilă în text cu "
             "aproximativ cinci ani mai târziu, după reforma programelor din 1968–1969."},
            {"id": "m7", "type": "bibliography", "title": "Bibliografie"},
            {"id": "m8", "type": "appendix", "heading": "Corpusul de manuale", "body":
             "| Anul | Clasa | Autori |\n|---|---|---|\n| 1948 | a VIII-a | M. Roller (coord.) |\n| 1956 | a VIII-a | colectiv |\n| 1976 | a XII-a | colectiv |\n| 1987 | a XII-a | colectiv |",
             "sources": []},
        ],
    }
    recap = {
        "title": "Recapitulare pentru bacalaureat", "subtitle": "Evul Mediu și comunismul, pe scurt", "keywords": [],
        "design": {"doc_class": "book", "lang": "ro", "sides": "one", "cover": "none"},
        "look": {"style": "classroom", "chapter": "big", "footer": ["", "", "{page}"]},
        "modules": [{"id": "m1", "type": "title"}, {"id": "m2", "type": "contents", "title": "Cuprins"},
                    {"id": "m3", "type": "chapters", "sources": [f"tag:{ma}", f"tag:{co}"], "intro": True, "terms": True, "check": True},
                    {"id": "m4", "type": "glossary", "title": "Termeni"}, {"id": "m5", "type": "bibliography", "title": "Bibliografie"}],
    }
    return [bank, exam, thesis, recap]


KINDS = {"Cum construim un argument": "article", "Simbolistica și identitatea romană ca sursă a legitimării puterii": "article",
         "Domnia în Țara Românească": "article", "Propaganda regimului comunist în manualele de istorie (1948–1989)": "book",
         "Recapitulare pentru bacalaureat": "book"}  # every other demo document is a worksheet


def as_kind(data: dict) -> dict:
    """The document with its kind; an article has no exercises, so its self-check questions become a numbered list in a Text part."""
    kind = KINDS.get(data["title"], "worksheet")
    data = {**data, "kind": kind}
    if kind == "article":
        def plain(items):
            out = []
            for m in items:
                if m.get("type") == "exercises":
                    lines = [f"{n}. {it.get('q', '').strip()}" for n, it in enumerate([x for x in m.get("items") or [] if x.get("type") != "text"], 1)]
                    m = {"id": m["id"], "type": "text", "heading": m.get("title") or "Întrebări de verificare", "body": "\n".join(lines)}
                for key in ("children",):
                    if key in m:
                        m = {**m, key: plain(m[key])}
                if "cols" in m:
                    m = {**m, "cols": [plain(c) for c in m["cols"]]}
                out.append(m)
            return out
        data["modules"] = plain(data["modules"])
    return data


def main(path: Path) -> None:
    _guard(path)
    os.environ["CC_DB_PATH"] = str(path.resolve())
    os.environ.setdefault("CC_MODULES", "notebook,library,pineart,finance,academic,teaching,captures,accounts,texign")
    sys.path.insert(0, str(HERE.parent))
    from src import api_write, db, tags, teaching_docs  # noqa: F401  (teaching_docs keeps the question bank in step with every save)
    from src.texign import designer

    with db.connect(path) as conn:
        have = {d["title"] for d in designer.listing(conn)}
        notes, added = {}, []
        rows = conn.execute("SELECT title FROM notebook_documents").fetchall()
        titles = {r[0] for r in rows}
        for tag, items in NOTES.items():
            if tags.get_tag(conn, tag) is None:
                tags.add_tag(conn, tag, color="purple" if tag.startswith("Evul") else "red", icon="landmark")
            for title, body in items:
                if title not in titles:
                    notes[title] = api_write.create_note(conn, title=title, tag=tag, markdown=body, source="demo")["uid"]
        files = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(DOCS.glob("*.document.json"))]
        for data in files + built_documents(notes):
            if data["title"] in have:
                continue
            data = as_kind(data)
            path_ = designer.create(conn, data["title"], "blank", data["kind"])
            fresh = designer.load(conn, path_)
            merged = {**fresh, **{k: v for k, v in data.items() if k not in ("uid", "design", "look")}}
            merged["design"] = {**fresh["design"], **data.get("design", {})}
            merged["look"] = {**fresh["look"], **data.get("look", {})}
            designer.save(conn, path_, merged)
            added.append(data["title"])
        conn.commit()
    print(f"Added {len(notes)} notes and {len(added)} documents:")
    for t in added:
        print("  ·", t)
    if not added:
        print("  (every demo document was already there)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
