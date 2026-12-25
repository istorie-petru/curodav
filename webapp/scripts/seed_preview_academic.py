#!/usr/bin/env python3
"""Fill a preview database with a full Academic example (István 2026-12-24): a university semester you study in and a school year you teach
in, both running today, so the Academic page shows the two worlds together.

The school year has three classes you teach, with school holidays, a timetable, a year plan of units with their hours, lesson plans (notes)
on most past and coming lessons, worksheets made in Documents, tests and a semester paper, and a bibliography. The semester has four courses
you study, with odd and even weeks, examinations, a project, homework (one overdue), readings, attendance and a few grades.

Usage, from webapp/ (./run.sh preview runs it on every start; it adds its things once, marked in app_meta):

    PYTHONPATH=src uv run python scripts/seed_preview_academic.py DB_PATH [--force]

The dates follow today: the school year is the one that holds today, so a preview made later still has a current example. It refuses a
database that is not a preview's (/tmp/...) unless --force is given.
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta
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
    os.environ.pop(key, None)  # files go beside the preview database, never into a real data folder
os.environ["CC_DB_PATH"] = str(DB)
os.environ["CC_SKIP_AUTH"] = "1"

import logging

from fastapi.testclient import TestClient

logging.getLogger("httpx").setLevel(logging.WARNING)

from src import academic_teach as at, api_write, clock, db, tags
from src import university_attendance as ua, university_evaluation as ue, university_plan as up
from src.main import create_app
from src.texign import designer

MARK = "preview_academic_seeded"
FETCH = {"X-Requested-With": "fetch"}

TODAY = clock.today()
Y = TODAY.year if TODAY.month >= 9 else TODAY.year - 1  # the school year that holds today starts in September of Y


def day(m: int, d: int) -> str:
    """A day of the school year Y–Y+1: September to December in Y, January to August in Y+1."""
    return date(Y if m >= 9 else Y + 1, m, d).isoformat()


HOLIDAYS = [("Vacanța de toamnă", day(10, 24), day(11, 1)), ("Sfântul Andrei și Ziua Națională", day(11, 30), day(12, 1)),
            ("Vacanța de iarnă", day(12, 20), day(1, 7)), ("Vacanța de schi", day(2, 13), day(2, 21)), ("Vacanța de primăvară", day(4, 3), day(4, 13))]
CALENDAR = f"Vacanțe școlare {Y}–{Y + 1}"

# ---------------------------------------------------------------- the school year: classes you teach
# (name, colour, summary, slots [(weekday, start, end, room)], units [(title, hours, its lesson topics in order)], readings [(title, author, locator)])
TEACH = [
    ("Istorie 9A", "red", "Clasa a IX-a A, profil uman, 2 ore pe săptămână. Manual: Istorie, clasa a IX-a.",
     [(0, "08:00", "08:50", "Sala 12"), (2, "10:00", "10:50", "Sala 12")],
     [("Antichitatea: Orientul Apropiat", 8, ["Mesopotamia: primele orașe", "Codul lui Hammurabi", "Egiptul faraonilor", "Piramidele și religia egipteană", "Evreii și monoteismul", "Fenicienii și alfabetul"]),
      ("Grecia antică", 10, ["Civilizația minoică și miceniană", "Polis-ul grec: Atena și Sparta", "Democrația ateniană", "Războaiele medice", "Războiul peloponesiac", "Alexandru cel Mare și elenismul", "Cultura greacă: teatrul"]),
      ("Roma antică", 10, ["Fondarea Romei: mit și istorie", "Republica romană", "Războaiele punice", "Criza Republicii", "Imperiul roman: Augustus", "Creștinismul în Imperiul roman", "Dacia romană"]),
      ("Evul Mediu timpuriu", 8, ["Migrațiile popoarelor", "Imperiul bizantin", "Carol cel Mare", "Societatea feudală", "Islamul și califatul"]),
      ("Lumea medievală românească", 10, ["Primele formațiuni politice", "Întemeierea Țării Românești", "Întemeierea Moldovei", "Mircea cel Bătrân", "Ștefan cel Mare"]),
      ("Renașterea și Reforma", 8, ["Umanismul", "Arta Renașterii", "Reforma lui Luther", "Contrareforma"])],
     [("Istorie, manual pentru clasa a IX-a", "Zoe Petre", "capitolele 1–3"), ("Atlas istoric școlar", "", ""), ("Istoria Greciei antice", "Claude Mossé", "")]),
    ("Istorie 11B", "amber", "Clasa a XI-a B, profil real, 1 oră pe săptămână, și o oră de laborator.",
     [(0, "12:00", "12:50", "Sala 4"), (3, "10:00", "10:50", "Laborator 2")],
     [("Popoare și spații istorice", 8, ["Romanitatea românilor", "Etnogeneza în istoriografie", "Spațiul românesc în Evul Mediu", "Minoritățile din România"]),
      ("Oamenii, societatea și lumea ideilor", 10, ["Revoluția de la 1848", "Ideea națională în secolul XIX", "Societatea interbelică", "Cultura română în secolul XX"]),
      ("Statul și politica", 12, ["Statul medieval românesc", "Unirea Principatelor (1859)", "Constituțiile României: 1866 și 1923", "Regimul comunist în România", "România după 1989"]),
      ("Relațiile internaționale", 10, ["Congresul de la Berlin și independența", "Marea Unire din 1918", "România în Al Doilea Război Mondial", "Războiul Rece"]),
      ("Religie și viață religioasă", 6, ["Creștinismul la români", "Biserica și statul"])],
     [("Istorie, manual pentru clasa a XI-a", "Sorin Oane, Maria Ochescu", ""), ("Istorie și mit în conștiința românească", "Lucian Boia", "capitolul 3")]),
    ("Educație socială 7C", "green", "Clasa a VII-a C, o oră pe săptămână. Educație interculturală.",
     [(4, "09:00", "09:50", "Sala 7")],
     [("Identitate și diversitate", 6, ["Cine sunt eu? Identități multiple", "Familia și comunitatea", "Diversitatea din clasa noastră"]),
      ("Cultura și comunicarea", 6, ["Ce este cultura?", "Tradiții de iarnă din alte culturi", "Comunicarea interculturală"]),
      ("Prejudecăți și stereotipuri", 6, ["Stereotipurile din jurul nostru", "Discriminarea"]),
      ("Proiect: harta culturilor din clasă", 4, ["Lucru la proiect"])],
     [("Educație socială, clasa a VII-a", "", "")]),
]

PLAN_MD = """## Obiective

- să explice {low}
- să localizeze pe hartă locurile importante
- să lucreze cu o sursă istorică

## Desfășurare

1. Verificarea temei (5 minute)
2. Lecția nouă: {title} (25 minute)
3. Fișa de lucru, pe grupe (15 minute)
4. Tema pentru acasă (5 minute)

## Tema

Exercițiile din manual, pagina {page}.
"""

LESSON_NOTES = ["Elevii au cerut încă o oră de recapitulare.", "Proiectorul nu a mers; am lucrat pe tablă.", "Trei elevi absenți: le trimit fișa.",
                "Foarte bună discuția despre surse.", ""]

# ---------------------------------------------------------------- the university semester: courses you study
# (name, colour, credits, sheet, slots [(weekday, start, end, room, kind, weeks)], ways, homework [(title, due offset in days, status)], readings)
STUDY = [
    ("Istoriografie", "teal", "6", {"type": "Compulsory", "year": "2", "absences_seminar": "2", "passing": "5", "summary": "Școlile istoriografice de la Herodot la Annales."},
     [(0, "10:00", "11:50", "Amf. N. Iorga", "lecture", "odd"), (0, "10:00", "11:50", "Sala 214", "seminar", "even")],
     [("Examen scris", "Exam", "60", [("Examen scris", day(1, 22), "09:00")]), ("Referat", "Project", "40", [])],
     [("Citit Tucidide, cartea I", -3, "active"), ("Fișă de lectură: Annales", 9, "active")],
     [("Istoria războiului peloponesiac", "Tucidide", "cartea I"), ("Apologie pentru istorie", "Marc Bloch", "")]),
    ("Arheologie", "slate", "5", {"type": "Compulsory", "year": "2", "absences_lab": "1", "summary": "Metode de cercetare, săpătura, datarea."},
     [(0, "12:00", "13:50", "Amf. 2", "lecture", "all"), (1, "14:00", "15:50", "Laborator arheologie", "lab", "odd")],
     [("Colocviu", "Colloquium", "50", [("Colocviu", day(1, 15), "10:00")]), ("Raport de practică", "Project", "50", [])],
     [("Desen: profilul unei gropi", 5, "active")],
     [("Arheologia: teorii, metode, practică", "Colin Renfrew, Paul Bahn", "capitolul 3")]),
    ("Paleografie latină", "purple", "4", {"type": "Optional", "year": "2", "summary": "Scrieri latine medievale, abrevieri, transcriere."},
     [(2, "16:00", "17:50", "Sala 108", "seminar", "all")],
     [("Verificare pe parcurs", "Continuous assessment", "100", [("Transcriere 1", day(11, 18), "16:00"), ("Transcriere 2", day(1, 13), "16:00")])],
     [("Transcriere: diplomă din 1420", 2, "active"), ("Abrevieri, lista 2", -10, "done")],
     [("Paleografia latină", "Bernhard Bischoff", "")]),
    ("Istoria Bizanțului", "blue", "5", {"type": "Compulsory", "year": "2", "summary": "De la Constantin cel Mare la căderea Constantinopolului."},
     [(3, "12:00", "13:50", "Amf. 3", "lecture", "all")],
     [("Examen oral", "Oral", "100", [("Examen oral", day(1, 27), "10:00")])],
     [],
     [("Istoria statului bizantin", "Georg Ostrogorsky", "capitolele 1–4")]),
]


def _events(conn, sem, name):
    return sorted(up.class_events(conn, sem["uid"], name), key=lambda e: e["start_at"])


def _teach(c: TestClient, conn) -> tuple[int, int]:
    """The school year; returns how many lessons have a plan and how many notes were made."""
    for label, start, end in HOLIDAYS:
        c.post("/settings/holidays", data={"calendar_name": CALENDAR, "calendar_name_new": CALENDAR, "label": label, "date_from": start, "date_to": end}, headers=FETCH)
    name = f"Anul școlar {Y}–{Y + 1}"
    assert c.post("/settings/academic/semester", data={"name": name, "start_date": day(9, 8), "end_date": day(6, 18), "class_end_date": day(6, 18),
                                                         "holiday_calendar": CALENDAR}, headers=FETCH).status_code in (200, 201)
    sem = up.current_semester(conn)
    if tags.get_tag(conn, "Lecții") is None:
        tags.add_tag(conn, "Lecții", space="Personal", color="red", icon="school")
    sheets = [designer.load(conn, designer.create(conn, t, kind="worksheet"))["uid"] for t in
              ("Fișă: harta Greciei antice", "Fișă: sursele Revoluției de la 1848", "Test: Orientul antic", "Fișă: tradiții de iarnă")]
    planned = notes = 0
    stamp = clock.local_now().strftime("%Y-%m-%dT%H:%M")
    soon = (clock.local_now() + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")
    for ci, (course, color, summary, slots, units, readings) in enumerate(TEACH):
        assert c.post("/settings/academic/discipline", data={"name": course, "color": color, "icon": "school", "role": "teach", "summary": summary},
                      headers=FETCH).status_code in (200, 201)
        for wd, start, end, room in slots:
            up.save_slot(conn, sem, course, {"weekday": wd, "start": start, "end": end, "room": room, "kind": "lecture", "weeks": "all"})
        unit_uids = [at.save_unit(conn, sem, course, title=t, number=str(i), hours=str(h)) for i, (t, h, _) in enumerate(units, 1)]
        events = _events(conn, sem, course)
        # each class is an hour of the year plan, in order; the latest lessons up to a week ahead have plans, apart from a few coming ones left to do
        hours, ui = 0, 0
        first = max(0, len([e for e in events if e["start_at"] < soon]) - 14)  # the latest fourteen lessons have plans, the older ones none
        for n, e in enumerate(events):
            while ui < len(units) and hours >= sum(u[1] for u in units[:ui + 1]):
                ui += 1
            if ui >= len(units):
                break
            at.set_lesson_unit(conn, sem, course, e["uid"], unit_uids[ui])
            k = hours - sum(u[1] for u in units[:ui])  # the hour of its unit
            hours += 1
            if e["start_at"] >= soon or n < first:
                continue
            topics = units[ui][2]
            title = topics[k] if k < len(topics) else f"Recapitulare: {units[ui][0]}" if k == units[ui][1] - 1 else f"Exerciții: {topics[k % len(topics)]}"
            if e["start_at"] >= stamp and n % 3 == 2:
                continue  # coming and not planned yet: the Soon card says so
            note = api_write.create_note(conn, title=f"{title} ({course})", tag="Lecții", source="preview",
                                         markdown=PLAN_MD.format(title=title, low=title[0].lower() + title[1:], page=12 + n * 2))
            notes += 1
            sheet = sheets[(ci + n) % len(sheets)] if n % 4 == 1 else ""
            at.save_lesson(conn, sem, course, e["uid"], plans=[note["uid"]], worksheet=sheet, note=LESSON_NOTES[n % len(LESSON_NOTES)] if n % 2 else "")
            planned += 1
        # tests after each unit taught by mid-year, and the semester paper
        ue.save_way(conn, sem["uid"], course, {"name": "Test de evaluare", "form": "Exam", "weight": "", "milestones": [
            {"title": f"Test: {units[0][0]}", "day": day(10, 21 + ci), "start": slots[0][1]},
            {"title": f"Test: {units[1][0]}", "day": day(12, 9 + ci), "start": slots[0][1]},
            {"title": f"Test: {units[2][0]}", "day": day(2, 25 + ci), "start": slots[0][1]}]})
        ue.save_way(conn, sem["uid"], course, {"name": "Teză semestrială", "form": "Exam", "weight": "", "milestones": [
            {"title": "Teză semestrială", "day": day(1, 20 + ci), "start": slots[0][1]}]})
        for title, author, locator in readings:
            up.save_reading(conn, sem, course, task_uid=None, title=title, author=author, locator=locator, category="obligatory" if locator else "recommended")
        conn.commit()
    return planned, notes


def _study(c: TestClient, conn) -> int:
    """The university semester, made after the school year so it is the period shown; returns the attendance marks made."""
    name = f"Semestrul 1, anul II ({Y}–{Y + 1})"
    assert c.post("/settings/academic/semester", data={"name": name, "start_date": day(10, 1), "end_date": day(2, 14), "class_end_date": day(1, 17)},
                  headers=FETCH).status_code in (200, 201)
    sem = up.current_semester(conn)
    marks = 0
    for course, color, credits, sheet, slots, ways, homework, readings in STUDY:
        assert c.post("/settings/academic/discipline", data={"name": course, "color": color, "icon": "book-open", "credits": credits},
                      headers=FETCH).status_code in (200, 201)
        up.save_sheet(conn, sem["uid"], course, {"credits": credits, **sheet})
        for wd, start, end, room, kind, weeks in slots:
            up.save_slot(conn, sem, course, {"weekday": wd, "start": start, "end": end, "room": room, "kind": kind, "weeks": weeks})
        for way, form, weight, milestones in ways:
            ue.save_way(conn, sem["uid"], course, {"name": way, "form": form, "weight": weight,
                                                    "milestones": [{"title": t, "day": d, "start": s} for t, d, s in milestones]})
        for title, offset, status in homework:
            up.save_homework(conn, sem, course, task_uid=None, title=title, due=(TODAY + timedelta(days=offset)).isoformat(), status=status)
        for title, author, locator in readings:
            up.save_reading(conn, sem, course, task_uid=None, title=title, author=author, locator=locator, category="obligatory")
        # attendance: past classes attended, one missed here and there, one excused
        past = [e for e in _events(conn, sem, course) if e["start_at"][:10] < TODAY.isoformat()]
        for i, e in enumerate(past):
            if i % 5 == 3:
                ua.set_status(conn, e["uid"], "missed")
                marks += 1
            elif i % 7 == 5:
                ua.set_status(conn, e["uid"], "excused", "Adeverință medicală")
                marks += 1
        # a grade for a milestone already behind
        done = [w for w in ue.get_evaluation(conn, sem["uid"], course, with_milestones=False) if w["form"] == "Continuous assessment"]
        if done:
            ue.set_grades(conn, sem["uid"], course, {done[0]["id"]: "9"})
        conn.commit()
    return marks


def main() -> None:
    with db.connect(DB) as conn:
        db.init_schema(conn)
        if db.get_app_meta(conn, MARK) and not FORCE:
            print("Academic preview data already there.")
            return
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        with db.connect(c.app.state.settings.db_path) as conn:
            planned, notes = _teach(c, conn)
            marks = _study(c, conn)
            db.set_app_meta(conn, MARK, "1")
            conn.commit()
    print(f"Academic preview data: a school year with {len(TEACH)} classes you teach ({planned} lessons planned, {notes} lesson notes, 4 worksheets, "
          f"{len(HOLIDAYS)} holidays) and a university semester with {len(STUDY)} courses you study ({marks} attendance marks).")


if __name__ == "__main__":
    main()
