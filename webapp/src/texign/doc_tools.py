"""Documents for assistants (István 2026-12-13): the AI reads, writes and prints designed documents (worksheets, articles, books)
through MCP, with every part, question type and look the designer has.

A document is a `.document.json` file in α > Documents (designer.py). These functions take and return the same JSON the designer
keeps, so whatever the AI writes the editor opens as it is. Rules kept here:
- every write names the revision it read and applies whole or not at all; the file as it was is kept first (the last ten), so a
  step can be taken back with a "restore" step;
- nothing deletes a document; removing a part inside one is allowed, like deleting text inside a note;
- a document the AI wrote or changed carries `ai` (István's pick, 2026-12-13; it kept its questions out of the question bank,
  retired since 2026-12-17).

Canon: section 16 (Documents) and 20 (API and MCP).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone

from .. import modules as app_modules
from ..api_write import EditError
from . import designer, jobs, questions, settings

KEEP_VERSIONS = 10
VERSIONS = ".versions"
_ID = re.compile(r"[^A-Za-z0-9_-]")


# --------------------------------------------------------------------------- finding a document

def _guard(run, *args):
    if not app_modules.is_enabled(jobs.MODULE):
        raise EditError("not_found", "Documents is off; turn it on in Settings, Modules")
    try:
        return run(*args)
    except designer.DocumentError as exc:
        raise EditError("invalid", str(exc)) from exc
    except PermissionError as exc:
        raise EditError("forbidden", str(exc) or "That file cannot be changed") from exc


def _path(conn: sqlite3.Connection, ref: str) -> str:
    """A document by its uid, its path in Files or its exact title."""
    ref = str(ref or "").strip()
    if ref.endswith(designer.SUFFIX):
        return ref.strip("/")
    found = designer.find(conn, ref)
    if found:
        return found
    titled = [d["path"] for d in designer.listing(conn) if d["title"].casefold() == ref.casefold()]
    if len(titled) == 1:
        return titled[0]
    if len(titled) > 1:
        raise EditError("invalid", f"Several documents are called {ref!r}; name one by its uid")
    raise EditError("not_found", f"No document {ref!r}")


def revision(doc: dict) -> str:
    """What a write must name: changes whenever the document does, whoever changed it."""
    body = json.dumps({k: v for k, v in doc.items() if k != "printed"}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


# --------------------------------------------------------------------------- reading

def _summary(m: dict, look: dict) -> str:
    kind = m["type"]
    if kind == "question":
        it = m["item"]
        pts = f" ({it['points']:g}p)" if it.get("points") else ""
        return f"[{it['type']}] {' '.join(it['q'].split())[:90]}{pts}"
    if kind == "section":
        return f"{m['title'] or '(no title)'} · numbering {m['numbering']}, frame {m['frame']}, {len(m['children'])} parts"
    if kind == "columns":
        return f"{m['mode']} {m['widths']} · " + " | ".join(str(len(c)) for c in m["cols"]) + " parts"
    if kind == "text":
        return (m["heading"] + " · " if m["heading"] else "") + " ".join(m["body"].split())[:80]
    if kind == "quote":
        return " ".join(m["body"].split())[:70] + (f" — {m['author']}" if m["author"] else "")
    if kind in ("notes", "chapters"):
        return ", ".join(m.get("sources") or []) or "(no sources)"
    if kind in ("appendix", "callout"):
        return (m.get("heading") or m.get("label") or "") + " · " + " ".join(str(m.get("body") or "").split())[:70]
    if kind in ("terms", "dated", "fields"):
        return f"{m.get('title') or ''} · {len(m.get('rows') or [])} rows"
    if kind == "bigtext":
        return " ".join(m["text"].split())[:80]
    if kind in ("signature", "addresses", "logo"):
        return ", ".join(f"{k} {v}" for k, v in m.items() if k not in ("id", "type") and v not in ("", False, None))[:90] or "(from My details)"
    if kind in ("picture", "map"):
        return f"{m['src'] or '(none)'} · {m['caption']}"
    if kind == "table":
        return f"{len(m['rows'])} rows · {m['caption']}"
    if kind == "bank":
        return f"{m['count']} × {m['qtype']} · keywords {', '.join(m['keywords']) or 'any'}"
    if kind == "wordbank":
        return m["words"][:80]
    return m.get("title") or ""


def outline(doc: dict) -> list[dict]:
    """Every part with its id, type, depth, where it sits and one line on what it holds."""
    out = []

    def run(items, depth, parent, column):
        for m in items:
            row = {"id": m["id"], "type": m["type"], "depth": depth, "about": _summary(m, doc["look"])}
            if parent:
                row["in"] = parent
            if column is not None:
                row["column"] = column
            out.append(row)
            if m["type"] == "section":
                run(m["children"], depth + 1, m["id"], None)
            elif m["type"] == "columns":
                for k, col in enumerate(m["cols"]):
                    run(col, depth + 1, m["id"], k)

    run(doc["modules"], 0, "", None)
    return out


def problems(conn: sqlite3.Connection, doc: dict) -> list[str]:
    """What a careful teacher or editor would fix before printing, in plain words with the part's id."""
    kind = designer.kind_of_doc(doc)
    allowed = designer.KIND_PARTS[kind]
    parts = designer.walk(doc["modules"])
    out = []
    for m in parts:
        t, mid = m["type"], m["id"]
        if t in designer.REMOVED_PARTS:
            out.append(f"{mid}: a map part prints as one line since Atlas moved to Cphy; use a picture part with the map's file")
        elif t not in allowed:
            out.append(f"{mid}: a {t} part does not print in a {kind}")
        if t == "bank":
            out.append(f"{mid}: questions from the bank are retired; write the questions in Exercises parts")
        if t == "text" and not m["heading"] and not m["body"].strip():
            out.append(f"{mid}: empty text")
        if t == "quote" and not m["body"].strip():
            out.append(f"{mid}: empty quote")
        if t == "picture" and not m["src"]:
            out.append(f"{mid}: no {t} chosen")
        if t in ("notes", "chapters") and not m.get("sources"):
            out.append(f"{mid}: no sources")
        if t == "section" and not m["children"]:
            out.append(f"{mid}: empty section")
        if t == "columns" and not any(m["cols"]):
            out.append(f"{mid}: empty columns")
        if t == "question":
            out += [f"{mid}: {p}" for p in question_problems(m["item"])]
        if (t == "section" and _shouting(m["title"])) or (t == "text" and _shouting(m["heading"])):
            out.append(f"{mid}: capitals only for a single word; let the look set the case")
    asked = [m for m in parts if m["type"] in ("question", "bank")]
    if kind == "worksheet" and asked:
        if not any(m["type"] in ("answers", "grid") for m in parts):
            out.append("no Answer key or Answer grid: the answer sheet will have no barem")
        first_q = next(i for i, m in enumerate(parts) if m["type"] in ("question", "bank"))
        if any(m["type"] == "answers" for m in parts[:first_q]):
            out.append("the Answer key comes before the questions it answers")
    if not any(m["type"] in ("title", "cover") for m in parts):
        out.append("no Title part")
    return out


def _shouting(text: str) -> bool:
    words = [w for w in re.findall(r"[^\W\d_]{2,}", text or "")]
    return len(words) > 1 and all(w.isupper() for w in words)


def question_problems(it: dict) -> list[str]:
    t = it["type"]
    out = []
    if not it["q"].strip():
        out.append("no question text")
    if t == "choice":
        filled = [c for c in it.get("choices") or [] if c["t"].strip()]
        if len(filled) < 2:
            out.append("a choice question needs two choices or more")
        if not any(c["ok"] for c in filled):
            out.append("no right choice marked (ok: true)")
        if len(filled) > 6:
            out.append("more than six choices")
    elif t == "truefalse" and not it["a"]:
        out.append("no answer (a: \"true\" or \"false\")")
    elif t == "matching" and len([p for p in it.get("pairs") or [] if p[0].strip() and p[1].strip()]) < 2:
        out.append("matching needs two full pairs or more")
    elif t == "ordering" and len([x for x in it.get("order") or [] if x.strip()]) < 2:
        out.append("ordering needs two items or more, in the right order")
    elif t == "cloze" and not questions._BLANK.search(it["q"]):
        out.append("fill in the blanks needs [words] in brackets")
    elif t in ("short", "long") and not it["a"].strip() and not it.get("criteria"):
        out.append("no model answer and no marking criteria")
    return out


def _brief(conn: sqlite3.Connection, path: str, doc: dict) -> dict:
    printed = designer.printed_parts(doc)
    total = designer.total_points(printed)
    return {"uid": doc["uid"], "path": path, "revision": revision(doc), "title": doc["title"], "kind": designer.kind_of_doc(doc),
            "theme": designer.style_of(doc).removesuffix("-print"), "style": designer.density_of(doc), "print_friendly": bool(doc["look"].get("print")),
            "lang": doc["design"].get("lang", ""), "total_points": total, "outline": outline(doc), "problems": problems(conn, doc),
            "made_by_ai": bool(doc.get("ai")), "versions": versions(conn, doc["uid"])}


def listing(conn: sqlite3.Connection, q: str = "", kind: str = "") -> dict:
    def run():
        needle = q.casefold().strip()
        rows = []
        for d in designer.listing(conn):
            if needle and needle not in d["title"].casefold() and needle not in d["subtitle"].casefold():
                continue
            if kind and d["kind"]["key"] != kind:
                continue
            rows.append({"uid": d["uid"], "path": d["path"], "title": d["title"], "subtitle": d["subtitle"], "kind": d["kind"]["key"],
                         "parts": d["modules"], "changed": datetime.fromtimestamp(d["changed"], timezone.utc).isoformat(timespec="seconds")})
        return {"items": rows}

    return _guard(run)


def get(conn: sqlite3.Connection, ref: str, show: str = "full") -> dict:
    def run():
        path = _path(conn, ref)
        doc = designer.load(conn, path)
        out = _brief(conn, path, doc)
        if show == "markdown":
            out["markdown"] = designer.markdown(conn, doc)
        elif show != "outline":
            out["document"] = doc
        return out

    return _guard(run)


# --------------------------------------------------------------------------- versions kept before each AI write

def _versions_dir(conn: sqlite3.Connection, uid: str):
    return designer._root(conn) / VERSIONS / re.sub(r"[^a-f0-9]", "", uid)


def versions(conn: sqlite3.Connection, uid: str) -> list[str]:
    try:
        folder = _versions_dir(conn, uid)
    except designer.DocumentError:
        return []
    return sorted((p.stem for p in folder.glob("*.json")), reverse=True) if folder.is_dir() else []


def _keep(conn: sqlite3.Connection, doc: dict) -> str:
    folder = _versions_dir(conn, doc["uid"])
    folder.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")[:18] + "-" + revision(doc)
    (folder / f"{name}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    for old in sorted(folder.glob("*.json"))[:-KEEP_VERSIONS]:
        old.unlink()
    return name


def keep_version(conn: sqlite3.Connection, doc: dict) -> str:
    """Keeps the document as it is now among its versions (the last ten), before something changes it for the user."""
    return _keep(conn, doc)


def _version(conn: sqlite3.Connection, uid: str, name: str) -> dict:
    name = re.sub(r"[^A-Za-z0-9-]", "", name)
    found = _versions_dir(conn, uid) / f"{name}.json"
    if not name or not found.is_file():
        raise EditError("not_found", f"No version {name!r} of this document; get_document lists them")
    return json.loads(found.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- writing

def _setup(conn: sqlite3.Connection, doc: dict, args: dict, new: bool) -> dict:
    """Title, kind, theme, style, look, language and the rest of a `set` step (or of create_document's own fields)."""
    doc = copy.deepcopy(doc)
    for key in ("title", "subtitle", "author", "date"):
        if key in args:
            doc[key] = str(args[key] or "")
    if "keywords" in args:
        doc["keywords"] = questions.words(args["keywords"])
    if isinstance(args.get("details"), dict):
        doc["details"] = {**doc.get("details", {}), **args["details"]}
    if isinstance(args.get("exam"), dict):
        doc["exam"] = {**doc.get("exam", {}), **args["exam"]}
    design = {**doc["design"], **(args.get("design") if isinstance(args.get("design"), dict) else {})}
    if args.get("lang"):
        design["lang"] = str(args["lang"])
    if args.get("colors"):
        design["theme"] = str(args["colors"])
    allowed = settings.allowed(conn)
    for key, value in design.items():
        if key in designer.DESIGN and key != "doc_class" and str(value) not in allowed[key]:
            raise EditError("invalid", f"{key} cannot be {value!r}; allowed: {', '.join(allowed[key])}")
    doc["design"] = design
    kind = str(args.get("kind") or "") or designer.kind_of_doc(doc)
    if kind not in designer.KINDS or (args.get("kind") and kind not in designer.NEW_KINDS and kind != designer.kind_of_doc(doc)):
        raise EditError("invalid", f"kind is one of {', '.join(designer.NEW_KINDS)}")
    theme, density = args.get("theme"), args.get("style")
    if theme and (str(theme) not in designer.STYLES or str(theme).endswith("-print")):
        raise EditError("invalid", "theme is one of texign, academic, classroom")
    if density and density not in designer.DENSITY:
        raise EditError("invalid", f"style is one of {', '.join(designer.DENSITY)}")
    look = dict(doc["look"])
    changed_kind = new or kind != designer.kind_of_doc(doc)
    if changed_kind or theme or density:
        start = designer.default_look(conn, kind)
        if not changed_kind:
            start = {"style": designer.style_of(doc).removesuffix("-print"), "density": designer.density_of(doc)}
        theme = theme or start.get("style") or designer.KIND_SETUP[kind]["theme"]
        density = density or start.get("density") or designer.KIND_SETUP[kind]["density"]
        base = designer.look_defaults(conn, kind, theme, density)
        if new:
            look = dict(base)
        elif changed_kind:  # as the designer's kind switch: the kind's own choices, the rest kept
            look.update({k: base[k] for k in designer.KIND_SETUP[kind]["look"]})
        look.update({k: base[k] for k in (*designer.THEME_KEYS, *designer.DENSITY[density]["look"], "style", "density")})
    doc["kind"] = kind
    if isinstance(args.get("look"), dict):
        bad = [k for k in args["look"] if k not in designer.LOOK_DEFAULT]
        if bad:
            raise EditError("invalid", f"unknown look choices: {', '.join(bad)}; document_guide topic 'values' lists them")
        for k, v in args["look"].items():
            if k in designer.LOOK_CHOICES and str(v) not in designer.LOOK_CHOICES[k]:
                raise EditError("invalid", f"look {k} cannot be {v!r}; allowed: {', '.join(x for x in designer.LOOK_CHOICES[k] if x)}")
        look.update(args["look"])
    if "print_friendly" in args:
        look["print"] = bool(args["print_friendly"])
    doc["look"] = look
    return doc


def _new_ids(parts: list, taken: set, counter: list) -> list:
    """Parts as the AI sends them get ids where they have none, unique in the document."""
    out = []
    for p in parts if isinstance(parts, list) else []:
        if not isinstance(p, dict):
            raise EditError("invalid", "a part is an object with a type")
        if p.get("type") not in designer.MODULES or p.get("type") == "exercises":
            raise EditError("invalid", f"unknown part type {p.get('type')!r}; document_guide topic 'parts' lists them")
        if p.get("type") in designer.REMOVED_PARTS:
            raise EditError("invalid", "map parts left with Atlas (moved to Cphy); use a picture part with the map's file")
        p = copy.deepcopy(p)
        pid = _ID.sub("", str(p.get("id") or ""))[:20]
        if not pid or pid in taken:
            counter[0] += 1
            while f"p{counter[0]}" in taken:
                counter[0] += 1
            pid = f"p{counter[0]}"
        taken.add(pid)
        p["id"] = pid
        if p["type"] == "question":
            item = p.get("item")
            if not isinstance(item, dict) or item.get("type") not in questions.QTYPES or item.get("type") == "text":
                raise EditError("invalid", f"{pid}: a question part holds an item with a type: {', '.join(t for t in questions.QTYPES if t != 'text')}")
            item = {**questions.new_item(item["type"]), **item}
            item["id"] = _ID.sub("", str(item.get("id") or ""))[:24] or f"q{pid}"
            if "points" in item and item["points"]:
                item.setdefault("fixed", True)
            p["item"] = item
        elif p["type"] not in ("question",):
            p = {**{k: v for k, v in designer._new_module(p["type"], 0).items() if k != "id"}, **p}
        if p["type"] == "section":
            p["children"] = _new_ids(p.get("children") or [], taken, counter)
        elif p["type"] == "columns":
            n = len(designer.WIDTHS.get(p.get("widths") or "1:1", (1, 1)))
            cols = p.get("cols") if isinstance(p.get("cols"), list) else []
            p["cols"] = [_new_ids(c, taken, counter) for c in (cols + [[] for _ in range(n)])[:n]]
        out.append(p)
    return out


def _all_ids(doc: dict) -> set:
    return {m["id"] for m in designer.walk(doc["modules"])}


def _locate(items: list, pid: str):
    """(the list holding the part, its index) anywhere in the document."""
    for k, m in enumerate(items):
        if m["id"] == pid:
            return items, k
        inner = [m["children"]] if m["type"] == "section" else m["cols"] if m["type"] == "columns" else []
        for lst in inner:
            found = _locate(lst, pid)
            if found:
                return found
    return None


def _target(doc: dict, step: dict) -> tuple[list, int]:
    """Where a step puts parts: into a section or a column, after or before a part, else at the end."""
    if step.get("after") or step.get("before"):
        ref = str(step.get("after") or step.get("before"))
        found = _locate(doc["modules"], ref)
        if not found:
            raise EditError("not_found", f"no part {ref!r}")
        lst, k = found
        return lst, k + 1 if step.get("after") else k
    if step.get("into"):
        found = _locate(doc["modules"], str(step["into"]))
        if not found:
            raise EditError("not_found", f"no part {step['into']!r}")
        box = found[0][found[1]]
        if box["type"] == "section":
            return box["children"], len(box["children"])
        if box["type"] == "columns":
            col = step.get("column", 0)
            if not isinstance(col, int) or not 0 <= col < len(box["cols"]):
                raise EditError("invalid", f"{box['id']} has columns 0 to {len(box['cols']) - 1}")
            return box["cols"][col], len(box["cols"][col])
        raise EditError("invalid", f"{box['id']} is a {box['type']}; only sections and columns hold parts")
    return doc["modules"], len(doc["modules"])


def _change(m: dict, fields: dict) -> dict:
    if not isinstance(fields, dict) or not fields:
        raise EditError("invalid", "change needs fields")
    if "type" in fields and fields["type"] != m["type"]:
        raise EditError("invalid", "a part keeps its type; remove it and add another")
    out = {**m, **{k: v for k, v in fields.items() if k not in ("id", "item", "children", "cols")}}
    if m["type"] == "question" and isinstance(fields.get("item"), dict):
        new = fields["item"]
        item = {**m["item"], **new, "id": m["item"]["id"]}
        if new.get("type") and new["type"] != m["item"]["type"]:
            item = {**questions.new_item(new["type"]), **{k: v for k, v in new.items()}, "id": m["item"]["id"], "keywords": m["item"].get("keywords", [])}
        if "points" in new:
            item["fixed"] = bool(new["points"])
        out["item"] = item
    return out


def apply(conn: sqlite3.Connection, doc: dict, steps: list) -> dict:
    doc = copy.deepcopy(doc)
    taken, counter = _all_ids(doc), [len(_all_ids(doc))]
    for n, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get("do") not in ("set", "add", "change", "move", "remove", "restore"):
            raise EditError("invalid", f"step {n}: do is one of set, add, change, move, remove, restore")
        try:
            do = step["do"]
            if do == "set":
                doc = _setup(conn, doc, step, False)
            elif do == "restore":
                kept = _version(conn, doc["uid"], str(step.get("version") or ""))
                doc = {**kept, "uid": doc["uid"]}
                taken, counter = _all_ids(doc), [len(_all_ids(doc))]
            elif do == "add":
                parts = step.get("parts") if "parts" in step else [step.get("part")]
                new = _new_ids(parts, taken, counter)
                lst, k = _target(doc, step)
                lst[k:k] = new
            else:
                pid = str(step.get("id") or "")
                found = _locate(doc["modules"], pid)
                if not found:
                    raise EditError("not_found", f"no part {pid!r}")
                lst, k = found
                if do == "remove":
                    lst.pop(k)
                elif do == "change":
                    lst[k] = _change(lst[k], step.get("fields"))
                else:
                    part = lst.pop(k)
                    if step.get("into") == pid or (part["type"] in designer.CONTAINERS and step.get("into") and _locate([part], str(step["into"]))):
                        raise EditError("invalid", "a part cannot move inside itself")
                    there, at = _target(doc, step)
                    there.insert(at, part)
        except EditError as exc:
            raise EditError(exc.code, f"step {n} ({step.get('do')}): {exc}") from exc
    return doc


def _check_depth(doc: dict) -> None:
    """normalize drops what is too deep or of the wrong kind silently; the AI is told instead."""
    def run(items, depth):
        for m in items:
            if depth and m["type"] not in designer.INSIDE:
                raise EditError("invalid", f"{m['id']}: a {m['type']} part cannot sit inside a section or columns")
            if m["type"] in designer.CONTAINERS:
                if depth + 1 > designer.MAX_DEPTH:
                    raise EditError("invalid", f"{m['id']}: sections and columns go three levels deep at most")
                for lst in [m.get("children") or []] if m["type"] == "section" else m.get("cols") or []:
                    run(lst, depth + 1)

    run(doc["modules"], 0)
    if len(designer.walk(doc["modules"])) > designer.MAX_MODULES:
        raise EditError("invalid", f"a document holds {designer.MAX_MODULES} parts at most")


def _store(conn: sqlite3.Connection, path: str, doc: dict) -> dict:
    _check_depth(doc)
    saved = designer.save(conn, path, {**doc, "ai": True})
    return _brief(conn, path, saved)


def create(conn: sqlite3.Connection, args: dict) -> dict:
    def run():
        title = str(args.get("title") or "").strip()
        if not title:
            raise EditError("invalid", "a document needs a title")
        kind = str(args.get("kind") or "article")
        if kind not in designer.NEW_KINDS:
            raise EditError("invalid", f"kind is one of {', '.join(designer.NEW_KINDS)}")
        designer._root(conn)  # α > Documents exists before the first file goes in
        doc = designer.blank(conn, title, "blank", kind)
        doc["modules"] = []
        doc = _setup(conn, doc, {**args, "kind": kind}, True)
        parts = args.get("parts") or []
        doc["modules"] = _new_ids(parts, set(), [0])
        if not any(m["type"] in ("title", "cover") for m in doc["modules"]) and args.get("title_part", True):
            doc["modules"].insert(0, {**designer._new_module("title", 0), "id": "title"})
        _check_depth(doc)
        path = designer._write_new(conn, designer.FOLDER, designer.normalize(conn, {**doc, "ai": True}))
        return _brief(conn, path, designer.save(conn, path, {**designer.load(conn, path), "ai": True}))

    return _guard(run)


def edit(conn: sqlite3.Connection, ref: str, rev: str, steps: list) -> dict:
    def run():
        if not isinstance(steps, list) or not steps:
            raise EditError("invalid", "steps is a list of one step or more")
        path = _path(conn, ref)
        doc = designer.load(conn, path)
        if rev != revision(doc):
            raise EditError("conflict", f"the document changed since revision {rev}; read it again (now {revision(doc)})")
        changed = apply(conn, doc, steps)
        kept = _keep(conn, doc)
        out = _store(conn, path, changed)
        out["kept_version"] = kept
        return out

    return _guard(run)


def duplicate(conn: sqlite3.Connection, ref: str, title: str = "") -> dict:
    def run():
        path = designer.duplicate(conn, _path(conn, ref))
        doc = designer.load(conn, path)
        if title:
            doc["title"] = title
        return _brief(conn, path, designer.save(conn, path, {**doc, "ai": True}))

    return _guard(run)


def print_document(conn: sqlite3.Connection, ref: str, what: str = "sheet") -> dict:
    def run():
        if what not in ("sheet", "answers", "exam"):
            raise EditError("invalid", "what is sheet, answers or exam")
        path = _path(conn, ref)
        doc = designer.mark_printed(conn, path)
        if what == "exam" and not questions.bank_parts(doc["modules"]):
            raise EditError("invalid", "only a document with Questions from the bank prints as an exam")
        spec = {"document": path, "title": doc["title"], "doc_class": doc["design"]["doc_class"]}
        if what == "answers":
            spec["variant"] = "answers"
        elif what == "exam":
            spec["exam"] = "1"
        job = jobs.add(conn, spec, "mcp")
        return {"build": job["id"], "state": job["state"], "printed": doc["printed"].get("count", 0),
                "next": "call get_build with this id until it is done; the PDF lands in Files under α/Documents/Exports"}

    return _guard(run)
