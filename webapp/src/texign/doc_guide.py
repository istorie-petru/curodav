"""How to build a good document, for assistants (István 2026-12-13): the conventions of canon section 16 and the decisions behind
the designer, in words an assistant follows, plus every allowed value read from the code so the guide never drifts from it.
"""

from __future__ import annotations

import sqlite3

from .. import i18n
from . import designer, questions, settings

START = """\
Documents prints designed documents through Texign (LaTeX). A document is a stack of parts saved as a file in α > Documents;
the editor opens whatever you write exactly as it is.

How to work:
1. Read the topic for the kind you build (worksheet, exam, article, book; 'maker' for a plan or slides), then 'parts' and
   'questions' as needed. Letters, forms, posters, diplomas and CVs are not made here: say so and suggest a free tool.
2. Build it in one create_document call with every part. Leave the look alone unless asked: the kind, theme and style
   already give the settled look, and the user's own defaults live in Settings.
3. Read the 'problems' create_document returns and fix them with edit_document.
4. To change a document, call get_document, then edit_document with its revision and small steps. Never rebuild a document the
   user already worked on; change only the parts asked for.
5. print_document only when asked; then get_build until it is done.

House rules (canon):
- Write in the document's language (lang: ro or en, or another allowed one). Romanian uses ș and ț with commas, Romanian quotes
  „like this” and the Romanian terms of school papers (Barem, Subiectul I, Exercițiul 1, punctaj).
- Premium minimalism: as few parts as the task needs, no filler text, no decorative dividers, no emojis.
- Never a dark filled background; capitals only for a single word (the look sets the case of headings, never type them in caps).
- Bold and italics in Markdown only where they help; tables are plain lines, no colour.
- One idea per part: a question part holds ONE question; a text part holds one heading and its paragraphs.
- Points sit flush right on the question's last line; the answer key prints only on the answer sheet.
- Nothing is deleted through tools: you may remove parts inside a document, never a document.
"""

WORKSHEET = """\
Worksheet (kind "worksheet"; also handouts and exams). Theme classroom, style compact by default.

Shape of a good worksheet:
- A Name line part first (nameline: fields [name, cls, group, date], grade), then the Title part: title, then details if useful
  (school, subject, cls, teacher, time), instructions in one or two short lines of Markdown. layout "table" gives the header table
  of school papers; layout "exam" a centred large title without the author.
- Then one numbered Section part per subject or task group (numbering "auto" follows look.secnum: I, II, III). A section's title
  says what the pupil does ("Read the source and answer"), not a topic label. head "label" makes a small label instead of a heading.
  frame "line" draws a box (classroom worksheets); exam papers in the Bacalaureat manner use frame "none".
  keep true keeps a section on one page (an essay prompt with its answer lines, a source with its questions).
- Inside a section: the material first (Quote for a source with author and ref, Text, Picture with a caption, Table),
  then one Question part per question.
- End with an Answer key part (title "Barem" in Romanian), after a Page break if the answers should not share the sheet; or an
  Answer grid part for multiple-choice papers (the filled grid is then the barem).

Points (look):
- pts_rule "type" (default for new worksheets): choice, truefalse, ordering 1 point, matching 1 per pair, cloze 1 per blank,
  short 2, long 5 (pt_<type> changes one). "each" gives pts_each to every question; "total" splits pts_total; pts_start adds the
  starting points (a Romanian paper starts with 10 from office). "manual" uses each item's points.
- A question with points typed by hand keeps them (they are "fixed"). A long or short question with criteria is worth their sum.
- pts_show "beside" (default), "section" (the rule on each section heading, like "(10 × 1p)"), or "none".
- qnumbers "section" restarts questions at 1 in each numbered section (the key reads II.3); "run" numbers through the sheet.

Good questions: one task per question, a clear verb, no trick wording, answers that a key can check. Multiple-choice papers are a
sensitive area: keep them exam-like, 3 to 5 options, one right answer unless the question says otherwise, no joke options.
"""

EXAM = """\
The question bank is retired (2026-12-17) until it comes back as an app of its own: there are no exams from the bank and no
"bank" parts. Write the questions of an exam in a worksheet; its old exams were written out as plain worksheets.
"""

ARTICLE = """\
Article (kind "article"): papers, course notes, debate articles, handouts for adults. Theme texign (or academic for university
papers), style normal.
- Title part, then Text parts with a heading each (the heading prints as a numbered section unless look h1 is "plain"), Quote
  parts for sources, Picture/Table parts with captions, then a Bibliography part when anything is cited.
- To use the user's own notes, add a notes part with sources like "note:<uid or exact title>", "tag:<name>",
  "file:Documents/…/x.md": it is copied in at once as Text parts (notes are never linked; the document keeps its own text).
- Text bodies are Curodav Markdown: **bold**, *italic*, lists, [[Note title]] links, citations [@handle, page] (cf. and apud
  forms) from the user's library; a single newline is a line break. Never invent citation handles: look them up with
  list_citations first.
- No questions in an article (they do not print); course notes with a self-check belong in a book or a worksheet.
"""

BOOK = """\
Book (kind "book"; also a thesis or a recap book). Theme texign or academic, style normal.
- Cover or Title, Contents, then the body: Text parts (a heading each is a chapter), Callout parts for "in this chapter" or
  tips, a Terms part for key terms, then Bibliography, Appendix, Colophon. A notes part copies the user's notes in as Text.
- A thesis: Title part with layout "academic" and its details (institution, faculty, programme, kind, supervisor, place), theme
  academic, an Introduction and a Conclusions text part around the notes.
- Questions may appear as a self-check only (no answer sheet, grid or bank).
- Cover and colophon print the cover details (details: author, organization, department, role, contact, version, status,
  location, copyright, docid).
"""

PARTS = """\
Parts. Every part is an object with "type"; give it an "id" if you want to refer to it in the same call, else one is made.
Sections and columns hold parts, three levels deep at most; only these sit inside them: {inside}.
Which kind prints which parts: {kind_parts}.

- title: layout ("" as the style, texign classic, centred, exam centred without the author, plain title only, split title left and
  author right, band, table school header, academic a title page in a book), school, subject, cls, teacher, time, total (bool),
  instructions (Markdown); thesis details institution, faculty, programme, kind, supervisor, place.
- nameline: the lines a pupil fills in, a part of its own placed where it prints: fields [name, cls, group, date], grade (bool).
- text: heading, body (Markdown).
- quote: body, author, ref (where it comes from; prints last, right). Single line breaks are kept (verse, letters).
- notes: sources [...] (see article); copied in as Text parts at once. appendix: heading, body (Markdown).
- callout: label, body (Markdown), look bar|box. terms: title, rows [{{t, d}}].
- signature: one person. who me|other, name, role, picture (bool: the signature picture of My details, only for me), stamp
  (bool). For "me", an empty name and role come from My details (Settings > PDF engine > Documents). Two signers are two
  signature parts side by side in columns (cell_align center, align bottom).
- placedate: place, date_mode today|blank|typed, date. An empty place is the town of My details.
- addresses: sender, recipient (lines), number (bool: a registration number line), recipient_align left|right. An empty
  sender prints My details.
- fields: cols 1|2, rows [{{label, kind line|lines|box|ticks|date|digits, options ("a, b, c" for ticks), n (lines or boxes)}}].
- logo: src ("" = the logo of My details), size small|medium|large. bigtext: text (lines), size large|huge|giant, bold.
- dated: title, rows [{{when, what, where, more}}] (a CV's work and studies).
- picture: src (a path in Files, png or jpg), caption, labels [{{x, y, a}}] in percent with answer a (labelled diagrams).
  A map is a picture of its file in C: > Maps (Collections/Maps); map parts of older documents print one line (Atlas moved to Cphy).
- table: caption, headings (bool: first row is the header), long (bool: runs over pages, the header row repeated),
  rows [[cell, …], …] (12 columns, 100 rows at most).
- question: item (see topic 'questions').
- wordbank: title, words ("a, b, c"), shuffle. divider: style line|dots|stars|space, size small|normal|large. pagebreak.
- section: title, numbering none|roman|arabic|letter|auto, points (a fixed total, 0 = the sum), frame none|line|filled,
  color {colors}, keep (keep on one page), newpage, head heading|label, children [...].
- columns: mode side (parts side by side) | flow (text flows over columns), widths {widths}, gap narrow|normal|wide, rule (bool),
  align top|middle|bottom (how the columns line up), cell_align [left|center|right per column], cols [[...], [...]] (one
  list per column). Columns are the way to put anything side by side: three logos (cell_align left, center, right), place and
  date beside a signature, a picture beside its text.
- answers: title, flow lines|inline, by_section (bool). grid: title. contents, bibliography: title, layout. glossary: title.
- cover, colophon: nothing to fill (the cover details print).
Every part but the frame ones may also have width full|three|half|third, align left|center|right, space normal|tight|loose,
show both|sheet|answers (answers = only on the answer sheet).
"""

QUESTIONS = """\
A question part: {{"type": "question", "item": {{...}}}}. The item:
- type: {qtypes}.
- q: the question (Markdown; may hold paragraphs and "- " lists; for an essay the prompt IS the question).
- a: the model answer (shown only on the answer sheet). truefalse: "true" or "false".
- choice: choices [{{"t": "text", "ok": true|false}}, …]; 3 to 5 is best; print inline.
- matching: pairs [["left", "right"], …] in the right pairing (the print shuffles the right column).
- ordering: order ["first", "second", …] in the right order.
- cloze: write the blanks in brackets inside q: "The Union of [1859] joined [Moldavia] and Wallachia."
- short / long: lines (answer lines; short 2, long 8 by default), space lines|grid|box|none,
  criteria [{{"t": "states the cause", "points": 2}}, …] for a barem (the question is worth their sum).
- points: only to set them by hand (otherwise the worksheet's rule gives them). keywords: [...] (kept with the question).
To change one field of a question: {{"do": "change", "id": "<part id>", "fields": {{"item": {{"a": "…"}}}}}}; choices, pairs,
order and criteria are replaced whole.
"""

LOOK = """\
The look of a document (set step "look": {{...}}, or create_document "look"). Change it only when asked; the kind, theme and
style give the settled look. The main switches have their own fields: kind, theme (texign, academic, classroom, ceremony, bold), style
(compact, normal, loose), print_friendly (ink and greys only, paper face only), colors (the colour palette: {palettes}).
Themes: texign, academic, classroom, ceremony (a double frame, serif, gold), bold (big type, slides).
face print|screen (For: Paper or Screen); every theme has both, the screen face on its own coloured page (slides start on
screen; a worksheet for the projector). fit (bool): Fit on one page, each page's parts grow or shrink to fill it (every slide).
Choices (key: allowed values): {choices}
Numbers: pts_each, pts_total, pts_start, pt_choice, pt_truefalse, pt_matching, pt_ordering, pt_cloze, pt_short, pt_long.
Others: accent ("#RRGGBB" or ""), watermark (40 letters), first (bool),
header and footer: three texts each [left, centre, right] with tokens {tokens} in braces, e.g. "{{page}} / {{pages}}".
Design (set step "design" or the lang field): {design}
"""

MAKER = """\
Documents made from zero (István 2026-12-17): a document is not a second way to take notes. Each kind starts with its parts.
New documents are worksheets, articles, books, plans or slides (István 2026-12-20); letters, forms, posters, diplomas and CVs
made before still open and can be changed, but no new ones are made.
- plan: a landscape table with long true (e.g. planificare calendaristică: unitate, competențe, conținuturi, nr. ore,
  săptămâna, observații). Keep it to one Table part per plan.
- slides: 16:9 pages, plain like a LaTeX presentation; every top-level Section after the first starts a new slide. A slide = a
  Section with a title and one to three parts (Text with a short list, a Picture, a Big text). No more than six lines a slide.
My details (name, role, organisation, address, town, phone, e-mail, logo, signature) are set once in Settings and fill
what a part leaves empty; never type them in unless the user asks for other ones in this document.
"""

TOPICS = ("start", "worksheet", "exam", "article", "book", "maker", "parts", "questions", "look", "values")


def guide(conn: sqlite3.Connection, topic: str = "start") -> dict:
    topic = topic if topic in TOPICS else "start"
    if topic == "values":
        return {"topic": topic, "values": values(conn)}
    text = {"start": START, "worksheet": WORKSHEET, "exam": EXAM, "article": ARTICLE, "book": BOOK, "maker": MAKER}.get(topic)
    if topic == "parts":
        text = PARTS.format(inside=", ".join(designer.INSIDE), colors=", ".join(designer.BOX_COLORS), widths=", ".join(designer.WIDTHS),
                            kind_parts="; ".join(f"{k}: {', '.join(v)}" for k, v in designer.KIND_PARTS.items()))
    elif topic == "questions":
        text = QUESTIONS.format(qtypes=", ".join(t for t in questions.QTYPES if t != "text"))
    elif topic == "look":
        allowed = settings.allowed(conn)
        text = LOOK.format(palettes=", ".join(allowed["theme"]), tokens=", ".join(designer.TOKENS),
                           choices="; ".join(f"{k}: {', '.join(x for x in v if x)}" for k, v in designer.LOOK_CHOICES.items() if k not in ("style", "density")),
                           design="; ".join(f"{k}: {', '.join(allowed[k])}" for k in designer.DESIGN if k != "doc_class"))
    return {"topic": topic, "guide": text, "topics": list(TOPICS)}


def values(conn: sqlite3.Connection) -> dict:
    allowed = settings.allowed(conn)
    return {"kinds": list(designer.NEW_KINDS), "themes": [k for k, v in designer.STYLES.items() if not v.get("print")], "styles": list(designer.DENSITY),
            "colors": allowed["theme"], "design": {k: allowed[k] for k in designer.DESIGN if k != "doc_class"},
            "parts": {k: i18n.translate(v[2], "en") for k, v in designer.MODULES.items() if k != "exercises" and k not in designer.REMOVED_PARTS},
            "kind_parts": {k: list(v) for k, v in designer.KIND_PARTS.items()}, "inside": [k for k in designer.INSIDE if k not in designer.REMOVED_PARTS],
            "question_types": [t for t in questions.QTYPES if t != "text"], "answer_space": list(questions.SPACES),
            "look": {k: [x for x in v if x] for k, v in designer.LOOK_CHOICES.items() if k not in ("style", "density")},
            "layout": {k: list(v) for k, v in designer.LAYOUT.items()}, "part_layouts": {k: list(v) for k, v in designer.PART_LAYOUTS.items()},
            "header_tokens": list(designer.TOKENS), "bank": {"types": list(questions.OFFERED_BANK_TYPES), "scoring": list(questions.SCORING),
                                                             "overlap": list(questions.OVERLAPS)}}
