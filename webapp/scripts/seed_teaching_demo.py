#!/usr/bin/env python3
"""Put demo data for the Teaching module into a database: one class (History91A),
two students, a syllabus, an examination, a lesson plan, 61 questions and a
worksheet with three blocks. Run it once, from webapp/:

    ../.venv/bin/python scripts/seed_teaching_demo.py [DB_PATH]

DB_PATH defaults to the app's own database. It adds records only and never
changes or deletes anything that exists; it stops if a class named History91A
is already there. Start the app with CURODAV_MODULES=teaching (or switch the
module on in Settings > Modules) to see it."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, db, module_kit as kit, teaching as t  # noqa: E402


def main(path):
    with db.connect(path) as conn:
        if any(c["title"] == "History91A" for c in t.courses(conn)):
            print("History91A already exists; nothing added.")
            return
        c = t.new_course(conn, "History91A", "9th A, Maths and informatics", "Maths and informatics", "History")
        for day, st, en, w in (("Monday", "10:00", "11:00", "every week"), ("Wednesday", "12:00", "13:00", "odd weeks")):
            t.create(conn, "slot", {"weekday": day, "start": st, "end": en, "room": "12", "weeks": w}, parent=c["uid"])
        for u, k in [("Ancient civilisations", ["ancient greece", "rome"]), ("The Middle Ages", ["feudalism"])]:
            t.create(conn, "unit", {"title": u}, parent=c["uid"], terms={"keywords": k})
        soon = (date.today() + timedelta(days=7)).isoformat()
        t.create(conn, "evaluation", {"title": "Test after unit 1", "form": "Written test", "date": soon, "start": "10:00", "description": "20 minutes"}, parent=c["uid"])
        t.create(conn, "reading", {"title": "Manual de istorie, clasa a 9-a", "author": "Editura Didactică", "locator": "pp. 12-40"}, parent=c["uid"])
        p1 = t.new_plan(conn, "Cold War overview", tag_names=["History"], keywords=["communism", "cold war"])
        t.new_plan(conn, "Debate: the Iron Curtain", tag_names=["Debate"], keywords=["communism"])
        rows = [r for r in t.lessons(conn, c) if r["date"] >= date.today().isoformat()][:2]
        if rows:
            t.link_plan(conn, c["uid"], rows[0]["uid"], p1)
        if len(rows) > 1:
            t.set_row_field(conn, c["uid"], rows[1]["uid"], "note", "Map exercise")
        for n in ["Andrei Popa", "Maria Ionescu"]:
            s = t.add_student(conn, c["uid"], n)
            kit.update(conn, s["uid"], {"school": "Colegiul Național", "notes": "Strong in debate"})
        for i in range(60):
            kw = ["20th century", ["easy", "medium", "hard"][i % 3]]
            if i % 3 == 0:
                t.save_question(conn, {"type": "choice", "text": f"Which event happened in {1900 + i}?", "options": [{"text": "A", "correct": True}, {"text": "B"}, {"text": "C"}]}, terms={"keywords": kw})
            elif i % 3 == 1:
                t.save_question(conn, {"type": "truefalse", "text": f"Statement {i} is true.", "answer": "true"}, terms={"keywords": kw})
            else:
                t.save_question(conn, {"type": "short", "text": f"Explain event {i} in a sentence.", "answer": "Model answer"}, terms={"keywords": kw})
        t.save_question(conn, {"type": "text", "text": "# The Getae\nHerodotus calls them **the bravest** and *the most just* of the Thracians."}, terms={"keywords": ["dacia"]})
        t.save_question(conn, {"type": "short", "text": "Who wrote about the Getae?", "answer": "Herodotus"}, terms={"keywords": ["dacia"]})
        from src import teaching_sheet as ts

        sheet = ts.new_sheet(conn, "The Roman conquest of Dacia", ["History"])
        ts.set_sheet(conn, sheet["uid"], "keywords", "dacia, rome")
        first = ts.view(conn, sheet["uid"])["blocks"][0]["id"]
        ts.change(conn, sheet["uid"], first, "text", "Which emperor conquered Dacia?")
        ts.change(conn, sheet["uid"], first, "type", "choice")
        ts.change(conn, sheet["uid"], first, "options", [{"text": "Trajan", "correct": True}, {"text": "Hadrian"}, {"text": "Nero"}])
        # Read top to bottom: heading, callout, text, question. Each is added at the end, then moved up to the top.
        for kind, values in (("text", {"text": "### Cassius Dio, Roman History 68\n\nTrajan led **two** wars against Decebalus.\n\n> Dacia became a province in 106."}),
                             ("callout", {"text": "Read the text **twice** before you answer.", "color": "yellow", "icon": "lightbulb"}),
                             ("heading", {"text": "Part I. Sources", "level": 1})):
            block = ts.add_block(conn, sheet["uid"], "item" if kind == "text" else kind, qtype="text")
            for field, value in values.items():
                ts.change(conn, sheet["uid"], block, field, value)
            for _ in range(len(ts.view(conn, sheet["uid"])["blocks"])):
                ts.move(conn, sheet["uid"], block, -1)
        ex = t.create(conn, "exam", {"title": "Semester paper", "variants": 35, "instructions": "Answer all questions. No notes.", "minutes": 45})
        b = t.add_block(conn, ex["uid"], "choice")["blocks"][0]
        t.change_block(conn, ex["uid"], b["id"], {"count": 10, "keywords": ["20th century"], "split": [{"keyword": "easy", "percent": 25}, {"keyword": "medium", "percent": 50}, {"keyword": "hard", "percent": 25}], "title": "Part A: choose the right answer"})
        b2 = t.add_block(conn, ex["uid"], "truefalse")["blocks"][1]
        t.change_block(conn, ex["uid"], b2["id"], {"count": 5})
        b3 = t.add_block(conn, ex["uid"], "short")["blocks"][2]
        t.change_block(conn, ex["uid"], b3["id"], {"count": 3, "instruction": "Answer in one or two sentences."})
        print("Added History91A, 2 students, 62 questions, 2 lesson plans, the written worksheet 'The Roman conquest of Dacia' and the automatic worksheet 'Semester paper'.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else config.default_db_path())
