"""People in Captures: the faces the AI worker found, gathered into people one account at a time, and what the account does with them.

Gathering works like Immich's: a face joins the person of its closest face within NEAR (cosine) when there is one; a face with at
least MIN_FACES - 1 others within NEAR and none of them anyone's yet starts a new person; any other face waits and is tried again
after the next pictures come. A face the account took away from a person (`apart`) is never put back by itself.

People are per account: every query has `owner = ?`, and a face of one account is never compared with another account's, also when
the two share an album. Naming, merging, hiding and taking a face away are the account's own; nothing here deletes a picture.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from PIL import Image

from .... import clock, stable_ids
from .. import index as captures_index, store as captures_store, timeline as captures_timeline
from ..store import Owner
from . import vectors

NEAR = 0.5  # Immich's maximum distance 0.5 as a cosine similarity
MIN_FACES = 3
Ref = int | str  # a person or a face: its uid, or its number until 6.0
COVER = "(SELECT c.face_uid FROM captures_faces c WHERE c.id = p.cover) AS cover_uid"
SHOWN = " AND ".join(f"i.{p.strip()}" for p in captures_timeline.SHOWN.split(" AND "))


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


def gather(conn: sqlite3.Connection, who: Owner) -> int:
    """Puts the account's waiting faces with people; answers how many found one."""
    rows = conn.execute("SELECT id, vector, person, apart FROM captures_faces WHERE owner = ?", (who.id,)).fetchall()
    if not rows:
        return 0
    person = {r["id"]: r["person"] for r in rows}
    bank = vectors.Bank([(r["id"], r["vector"]) for r in rows])
    apart = {r["id"]: r["apart"] for r in rows}
    waiting = [r for r in rows if r["person"] is None and not r["apart"]]
    placed = 0
    for face in waiting:
        if person[face["id"]] is not None:
            continue
        near = [(fid, score) for fid, score in bank.top(vectors.unpack(face["vector"]), NEAR, 200) if fid != face["id"]]
        known = [(fid, score) for fid, score in near if person.get(fid) is not None]
        if known:
            chosen = known[0][0]
            person[face["id"]] = person[chosen]
        elif len(near) + 1 >= MIN_FACES:
            stamp = _now()
            new = conn.execute("INSERT INTO captures_people (owner, created_at, updated_at) VALUES (?, ?, ?)", (who.id, stamp, stamp)).lastrowid
            person[face["id"]] = new
            for fid, _ in near:  # the faces that made the person belong to it too, unless the account took them away
                if person.get(fid) is None and not apart[fid]:
                    person[fid] = new
                    conn.execute("UPDATE captures_faces SET person = ? WHERE id = ? AND owner = ?", (new, fid, who.id))
                    placed += 1
        else:
            continue
        conn.execute("UPDATE captures_faces SET person = ? WHERE id = ? AND owner = ?", (person[face["id"]], face["id"], who.id))
        placed += 1
    conn.execute("UPDATE captures_people SET cover = (SELECT f.id FROM captures_faces f WHERE f.person = captures_people.id AND f.owner = ? "
                 "ORDER BY f.score DESC LIMIT 1) WHERE owner = ? AND (cover IS NULL OR cover NOT IN (SELECT id FROM captures_faces WHERE person = captures_people.id))",
                 (who.id, who.id))
    conn.execute("DELETE FROM captures_people WHERE owner = ? AND id NOT IN (SELECT person FROM captures_faces WHERE owner = ? AND person IS NOT NULL) "
                 "AND id NOT IN (SELECT person FROM captures_face_hints WHERE owner = ?)", (who.id, who.id, who.id))  # an imported name waits for its faces
    conn.commit()
    return placed


def listing(conn: sqlite3.Connection, who: Owner, hidden: bool = False) -> list[dict[str, Any]]:
    """The account's people, named ones first and then by how many pictures they are in."""
    rows = conn.execute(f"SELECT p.id, p.uid, p.name, p.hidden, p.cover, {COVER}, COUNT(DISTINCT f.uid) AS n FROM captures_people p "  # noqa: S608
                        f"JOIN captures_faces f ON f.person = p.id AND f.owner = p.owner JOIN captures_items i ON i.uid = f.uid AND i.owner = f.owner "
                        f"WHERE p.owner = ? AND p.hidden = ? AND {SHOWN} GROUP BY p.id ORDER BY p.name = '', n DESC, p.name, p.id", (who.id, int(hidden))).fetchall()
    return [{**_shape(r), "count": r["n"]} for r in rows]


def _shape(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "uid": row["uid"], "name": row["name"], "hidden": bool(row["hidden"]), "face": row["cover"], "face_uid": row["cover_uid"]}


def get(conn: sqlite3.Connection, who: Owner, person: Ref) -> dict[str, Any]:
    row = conn.execute(f"SELECT p.id, p.uid, p.name, p.hidden, p.cover, {COVER} FROM captures_people p WHERE p.id = ? AND p.owner = ?",  # noqa: S608
                       (stable_ids.number(conn, "captures_people", person), who.id)).fetchone()
    if row is None:
        raise KeyError(person)
    return _shape(row)


def named(conn: sqlite3.Connection, who: Owner, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """Named, shown people whose name has `text`, for the search box."""
    text = text.strip().lower()
    return [p for p in listing(conn, who) if p["name"] and text in p["name"].lower()][:limit]


def scope(conn: sqlite3.Connection, who: Owner, person: Ref) -> tuple[str, list[Any]]:
    person = get(conn, who, person)["id"]
    return "uid IN (SELECT uid FROM captures_faces WHERE owner = ? AND person = ?)", [who.id, person]


def change(conn: sqlite3.Connection, who: Owner, person: Ref, name: str | None = None, hidden: bool | None = None) -> dict[str, Any]:
    person = get(conn, who, person)["id"]
    if name is not None:
        name = " ".join(str(name).split())[:80]
        conn.execute("UPDATE captures_people SET name = ?, updated_at = ? WHERE id = ? AND owner = ?", (name, _now(), person, who.id))
    if hidden is not None:
        conn.execute("UPDATE captures_people SET hidden = ?, updated_at = ? WHERE id = ? AND owner = ?", (int(bool(hidden)), _now(), person, who.id))
    conn.commit()
    return get(conn, who, person)


def merge(conn: sqlite3.Connection, who: Owner, into: Ref, others: object) -> dict[str, Any]:
    """The faces of `others` become `into`'s; the others are gone. A name stays when `into` has none."""
    target = get(conn, who, into)
    into = target["id"]
    if not isinstance(others, list) or not others or len(others) > 100:
        raise ValueError("Choose the people to merge")
    names = []
    found = {p["id"]: p["name"] for p in (get(conn, who, o) for o in others) if p["id"] != into}
    for other, name in found.items():
        names.append(name)
        conn.execute("UPDATE captures_faces SET person = ? WHERE person = ? AND owner = ?", (into, other, who.id))
        conn.execute("DELETE FROM captures_people WHERE id = ? AND owner = ?", (other, who.id))
    if not target["name"] and any(names):
        conn.execute("UPDATE captures_people SET name = ? WHERE id = ? AND owner = ?", (next(n for n in names if n), into, who.id))
    conn.commit()
    return get(conn, who, into)


def faces_of(conn: sqlite3.Connection, who: Owner, person: Ref, limit: int = 200) -> list[dict[str, Any]]:
    """The faces of a person, for taking a wrong one away."""
    person = get(conn, who, person)["id"]
    rows = conn.execute(f"SELECT f.id, f.face_uid, f.uid FROM captures_faces f JOIN captures_items i ON i.uid = f.uid AND i.owner = f.owner "  # noqa: S608
                        f"WHERE f.owner = ? AND f.person = ? AND {SHOWN} ORDER BY i.taken_at DESC LIMIT ?", (who.id, person, limit)).fetchall()
    return [{"id": r["id"], "face_uid": r["face_uid"], "uid": r["uid"]} for r in rows]


def in_item(conn: sqlite3.Connection, who: Owner, uid: str) -> list[dict[str, Any]]:
    """The named or gathered people in one picture."""
    rows = conn.execute("SELECT DISTINCT p.id, p.uid, p.name FROM captures_faces f JOIN captures_people p ON p.id = f.person AND p.owner = f.owner "
                        "WHERE f.owner = ? AND f.uid = ? AND p.hidden = 0 ORDER BY p.name = '', p.name", (who.id, uid)).fetchall()
    return [{"id": r["id"], "uid": r["uid"], "name": r["name"]} for r in rows]


def take_away(conn: sqlite3.Connection, who: Owner, face: Ref) -> None:
    """A face that is not this person: it leaves them and is not put with anyone by itself again."""
    face = stable_ids.number(conn, "captures_faces", face, "face_uid")
    row = conn.execute("SELECT person FROM captures_faces WHERE id = ? AND owner = ?", (face, who.id)).fetchone()
    if row is None:
        raise KeyError(face)
    conn.execute("UPDATE captures_faces SET person = NULL, apart = 1 WHERE id = ? AND owner = ?", (face, who.id))
    conn.execute("UPDATE captures_people SET cover = NULL WHERE cover = ? AND owner = ?", (face, who.id))
    conn.commit()
    gather(conn, who)


def face_box(conn: sqlite3.Connection, who: Owner, face: int) -> tuple[str, tuple[float, float, float, float]]:
    row = conn.execute("SELECT uid, x1, y1, x2, y2 FROM captures_faces WHERE id = ? AND owner = ?", (face, who.id)).fetchone()
    if row is None:
        raise KeyError(face)
    return row["uid"], (row["x1"], row["y1"], row["x2"], row["y2"])


def face_image(conn: sqlite3.Connection, who: Owner, face: Ref) -> Path:
    """A square WebP of one face (with some room around it), made once from the picture's 720 px copy."""
    face = stable_ids.number(conn, "captures_faces", face, "face_uid")
    uid, (x1, y1, x2, y2) = face_box(conn, who, face)
    target = captures_store.thumbs(who.data, "faces") / f"{face}.webp"
    if target.exists():
        return target
    with Image.open(captures_index.rendition(conn, who, uid, 720)) as img:
        width, height = img.size
        cx, cy = (x1 + x2) / 2 * width, (y1 + y2) / 2 * height
        side = max((x2 - x1) * width, (y2 - y1) * height) * 1.6
        box = (round(cx - side / 2), round(cy - side / 2), round(cx + side / 2), round(cy + side / 2))
        face_img = img.convert("RGB").crop(box).resize((240, 240), Image.Resampling.LANCZOS)
        face_img.save(target, "WEBP", quality=82)
    return target
