"""What the AI worker does, one batch at a time: each account's photos without a look vector get one (smart search, duplicates),
each without faces read gets them, then the account's waiting faces are gathered into people.

All of one model's work is done before the other's, so only one is in memory. A picture the model cannot read is marked done
with no result, so it is not tried on every round. The settings (on, when) are the admin's, kept in `app_meta`.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Any, Protocol

from PIL import Image

from .... import clock
from ....log import get_logger
from ...kit import accounts, store as kit_store
from .. import index as captures_index, timeline as captures_timeline
from ..store import Owner, owner_of
from . import models, people, vectors

logger = get_logger(__name__)
CLIP_MODEL = "siglip2-b16"
FACE_MODEL = "buffalo_l"
SIZE = 720  # the small copy the models read
BATCH = 16
WHEN = ("quiet", "night", "always")
# How hard the AI worker works, the admin's choice: threads, how nice the process is, when it may look and how many at a time.
INTENSITY = {
    "light": {"threads": 1, "nice": 19, "when": "night", "batch": 4},
    "normal": {"threads": 2, "nice": 15, "when": "quiet", "batch": BATCH},
    "strong": {"threads": max(1, (os.cpu_count() or 2) - 1), "nice": 10, "when": "always", "batch": 32},
}
ALIKE = ("ai", "day")
NIGHT = (1, 7)  # from 01:00 to 07:00, the server's time
QUIET_LOAD = 0.5  # load per CPU under which the server counts as quiet


class Engine(Protocol):
    def image_vector(self, image: Image.Image) -> list[float]: ...
    def text_vector(self, text: str) -> list[float]: ...
    def faces(self, image: Image.Image) -> list[dict[str, Any]]: ...


def settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """The admin's choices for the whole server: on, the intensity (and with it `when`), and each feature on or off."""
    intensity = kit_store.get_meta(conn, "ai_intensity", "normal")
    intensity = intensity if intensity in INTENSITY else "normal"
    on = kit_store.get_meta(conn, "ai_on", "1") == "1"
    return {"on": on, "intensity": intensity, "when": INTENSITY[intensity]["when"],
            "search": kit_store.get_meta(conn, "ai_search", "1") == "1", "faces": kit_store.get_meta(conn, "ai_faces", "1") == "1"}


def save_settings(conn: sqlite3.Connection, on: bool, intensity: str = "normal", search: bool = True, faces: bool = True) -> dict[str, Any]:
    if intensity not in INTENSITY:
        raise ValueError("Choose how hard the pictures are looked at")
    for key, value in (("ai_on", on), ("ai_search", search), ("ai_faces", faces)):
        kit_store.set_meta(conn, key, "1" if value else "0")
    kit_store.set_meta(conn, "ai_intensity", intensity)
    conn.commit()
    return settings(conn)


def prefs(conn: sqlite3.Connection, who: Owner) -> dict[str, Any]:
    """An account's own choices for its photos (all on until it changes them)."""
    row = conn.execute("SELECT search, faces, alike FROM captures_ai_prefs WHERE owner = ?", (who.id,)).fetchone()
    if row is None:
        return {"search": True, "faces": True, "alike": "ai"}
    return {"search": bool(row["search"]), "faces": bool(row["faces"]), "alike": row["alike"] if row["alike"] in ALIKE else "ai"}


def save_prefs(conn: sqlite3.Connection, who: Owner, search: bool, faces: bool, alike: str) -> dict[str, Any]:
    """Saves an account's choices. Turning a feature off deletes what was found for it in the account's photos (look vectors, or
    faces and people with their names), so it is looked at afresh if it is turned on again."""
    if alike not in ALIKE:
        raise ValueError("Choose how look-alikes are found")
    before = prefs(conn, who)
    if before["search"] and not search:
        conn.execute("DELETE FROM captures_vectors WHERE owner = ?", (who.id,))
        conn.execute("DELETE FROM captures_ai_done WHERE owner = ? AND task = 'clip'", (who.id,))
    if before["faces"] and not faces:
        conn.execute("DELETE FROM captures_faces WHERE owner = ?", (who.id,))
        conn.execute("DELETE FROM captures_face_hints WHERE owner = ?", (who.id,))
        conn.execute("DELETE FROM captures_people WHERE owner = ?", (who.id,))
        conn.execute("DELETE FROM captures_ai_done WHERE owner = ? AND task = 'faces'", (who.id,))
    conn.execute("INSERT INTO captures_ai_prefs (owner, search, faces, alike) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(owner) DO UPDATE SET search = excluded.search, faces = excluded.faces, alike = excluded.alike",
                 (who.id, int(search), int(faces), alike))
    conn.commit()
    return prefs(conn, who)


def offered(conn: sqlite3.Connection, who: Owner) -> dict[str, bool]:
    """What the account gets now: a feature needs its model and packages, the admin's switches and the account's own."""
    chosen, mine = settings(conn), prefs(conn, who)
    search = chosen["on"] and chosen["search"] and mine["search"] and models.ready(who.data, "clip")
    faces = chosen["on"] and chosen["faces"] and mine["faces"] and models.ready(who.data, "faces")
    return {"search": search, "faces": faces, "alike": search and mine["alike"] == "ai"}


def allowed(when: str, now: datetime | None = None, load: float | None = None) -> bool:
    """Whether the schedule lets the worker look at pictures now."""
    if when == "always":
        return True
    hour = (now or clock.now()).hour
    if NIGHT[0] <= hour < NIGHT[1]:
        return True
    if when == "night":
        return False
    if load is None:
        try:
            load = os.getloadavg()[0] / (os.cpu_count() or 1)
        except OSError:
            return False
    return load < QUIET_LOAD


TASKS = ("clip", "faces")


def _waiting_sql(task: str) -> str:
    if task not in TASKS:
        raise ValueError(task)
    return (f"SELECT uid FROM captures_items WHERE owner = ? AND {captures_timeline.SHOWN} AND kind = 'photo' "  # noqa: S608
            f"AND uid NOT IN (SELECT uid FROM captures_ai_done WHERE owner = ? AND task = '{task}')")


def waiting(conn: sqlite3.Connection, who: Owner, task: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM ({_waiting_sql(task)})", (who.id, who.id)).fetchone()[0]  # noqa: S608


def progress(conn: sqlite3.Connection, data) -> dict[str, Any]:
    """For Settings: what is installed and how far each account's pictures are."""
    out = {"models": models.status(data), "settings": settings(conn), "clip_waiting": 0, "faces_waiting": 0, "vectors": 0, "faces": 0, "people": 0}
    for account in accounts.listing(conn):
        who = owner_of(data, account)
        out["clip_waiting"] += waiting(conn, who, "clip")
        out["faces_waiting"] += waiting(conn, who, "faces")
    out["vectors"] = conn.execute("SELECT COUNT(*) FROM captures_vectors").fetchone()[0]
    out["faces"] = conn.execute("SELECT COUNT(*) FROM captures_faces").fetchone()[0]
    out["people"] = conn.execute("SELECT COUNT(*) FROM captures_people").fetchone()[0]
    out["failed"] = conn.execute("SELECT COUNT(*) FROM captures_ai_failed WHERE tries >= ?", (TRIES,)).fetchone()[0]
    return out


def _picture(conn: sqlite3.Connection, who: Owner, uid: str) -> Image.Image:
    with Image.open(captures_index.rendition(conn, who, uid, SIZE)) as img:
        img.load()
        return img.convert("RGB")


TRIES = 3  # a picture that cannot be read is tried again on the next rounds, then given up on (Settings counts it)


def _failed(conn: sqlite3.Connection, who: Owner, uid: str, task: str, note: str) -> bool:
    """Notes a failed try; True once it has failed TRIES times (it is then done, with nothing found)."""
    conn.execute("INSERT INTO captures_ai_failed (owner, uid, task, tries, note) VALUES (?, ?, ?, 1, ?) "
                 "ON CONFLICT(uid, task) DO UPDATE SET tries = tries + 1, note = excluded.note", (who.id, uid, task, note[:300]))
    tries = conn.execute("SELECT tries FROM captures_ai_failed WHERE uid = ? AND task = ?", (uid, task)).fetchone()[0]
    if tries >= TRIES:
        _done(conn, who, uid, task, "failed")
    return tries >= TRIES


def _done(conn: sqlite3.Connection, who: Owner, uid: str, task: str, model: str) -> None:
    conn.execute("INSERT OR REPLACE INTO captures_ai_done (owner, uid, task, model, done_at) VALUES (?, ?, ?, ?, ?)",
                 (who.id, uid, task, model, clock.now().isoformat(timespec="seconds")))


def clip_batch(conn: sqlite3.Connection, who: Owner, engine: Engine, limit: int = BATCH) -> int:
    """Look vectors for up to `limit` photos; answers how many were looked at."""
    rows = conn.execute(_waiting_sql("clip") + " ORDER BY taken_at DESC LIMIT ?", (who.id, who.id, limit)).fetchall()
    for row in rows:
        try:
            vector = engine.image_vector(_picture(conn, who, row["uid"]))
            conn.execute("INSERT OR REPLACE INTO captures_vectors (owner, uid, model, vector, made_at) VALUES (?, ?, ?, ?, ?)",
                         (who.id, row["uid"], CLIP_MODEL, vectors.pack(vector), clock.now().isoformat(timespec="seconds")))
        except (KeyError, OSError, ValueError) as exc:
            logger.info("No look vector for %s: its picture could not be read", row["uid"])
            _failed(conn, who, row["uid"], "clip", str(exc))
            conn.commit()
            continue
        _done(conn, who, row["uid"], "clip", CLIP_MODEL)
        conn.commit()
    return len(rows)


def faces_batch(conn: sqlite3.Connection, who: Owner, engine: Engine, limit: int = BATCH) -> int:
    rows = conn.execute(_waiting_sql("faces") + " ORDER BY taken_at DESC LIMIT ?", (who.id, who.id, limit)).fetchall()
    for row in rows:
        try:
            found = engine.faces(_picture(conn, who, row["uid"]))
        except (KeyError, OSError, ValueError) as exc:
            logger.info("No faces read for %s: its picture could not be read", row["uid"])
            _failed(conn, who, row["uid"], "faces", str(exc))
            conn.commit()
            continue
        conn.execute("DELETE FROM captures_faces WHERE owner = ? AND uid = ?", (who.id, row["uid"]))
        stamp = clock.now().isoformat(timespec="seconds")
        made = []
        for face in found:
            x1, y1, x2, y2 = face["box"]
            made.append((conn.execute("INSERT INTO captures_faces (owner, uid, x1, y1, x2, y2, score, vector, made_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                      (who.id, row["uid"], x1, y1, x2, y2, face["score"], vectors.pack(face["vector"]), stamp)).lastrowid, face["box"]))
        _take_hints(conn, who, row["uid"], made)
        _done(conn, who, row["uid"], "faces", FACE_MODEL)
        conn.commit()
    return len(rows)


def _overlap(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """How much two boxes (x1, y1, x2, y2, as fractions of the picture) cover each other: intersection over union."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = w * h
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


HINT_OVERLAP = 0.3


def _take_hints(conn: sqlite3.Connection, who: Owner, uid: str, made: list[tuple[int, tuple[float, ...]]]) -> None:
    """A face found where an imported box (immich.py) named someone becomes that person's; the hint is then used up."""
    for hint in conn.execute("SELECT id, x1, y1, x2, y2, person FROM captures_face_hints WHERE owner = ? AND uid = ?", (who.id, uid)).fetchall():
        box = (hint["x1"], hint["y1"], hint["x2"], hint["y2"])
        best = max(made, key=lambda m: _overlap(m[1], box), default=None)
        if best and _overlap(best[1], box) >= HINT_OVERLAP:
            conn.execute("UPDATE captures_faces SET person = ? WHERE id = ? AND owner = ?", (hint["person"], best[0], who.id))
            conn.execute("DELETE FROM captures_face_hints WHERE id = ?", (hint["id"],))
            made = [m for m in made if m[0] != best[0]]


def round_(conn: sqlite3.Connection, data, engine: Engine, can_clip: bool, can_faces: bool, limit: int = BATCH) -> int:
    """One batch for every account that has work, clip first; answers how many pictures were looked at. A feature the admin
    turned off is never loaded; an account that turned one off is skipped for it."""
    done = 0
    chosen = settings(conn)
    owners = [owner_of(data, a) for a in accounts.listing(conn) if not a["disabled"]]
    if can_clip and chosen["search"]:
        for who in owners:
            if prefs(conn, who)["search"]:
                done += clip_batch(conn, who, engine, limit)
    if can_faces and chosen["faces"]:
        for who in owners:
            if not prefs(conn, who)["faces"]:
                continue
            found = faces_batch(conn, who, engine, limit)
            if found:
                people.gather(conn, who)
            done += found
    return done


def forget(conn: sqlite3.Connection, who: Owner, uid: str) -> None:
    """A picture's file changed: its vector and faces are worked out again."""
    conn.execute("DELETE FROM captures_vectors WHERE owner = ? AND uid = ?", (who.id, uid))
    conn.execute("DELETE FROM captures_faces WHERE owner = ? AND uid = ?", (who.id, uid))
    conn.execute("DELETE FROM captures_ai_done WHERE owner = ? AND uid = ?", (who.id, uid))
