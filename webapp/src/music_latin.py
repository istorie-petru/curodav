"""Sound shows Japanese, Korean, Chinese and Cyrillic titles, names and lyrics in Latin letters (István, 2026-12-17).

Nothing is written into the music files and nothing is asked of the user: a reading is made on the server, kept in
music_latin (made by music.py's migration 008), and shown instead of the original while the setting is on (it is on by default). The originals stay the
song's real details: they are what is edited, searched as well, and sent with every song.

Japanese: cutlet (Hepburn, with the MeCab dictionary unidic-lite; the full `unidic` dictionary is used instead when it is
installed). Korean: koroman (Revised Romanization with its sound changes). Chinese: pypinyin. Cyrillic: a plain table.
A text with Han characters and no kana is read as Japanese unless its song is Chinese (language zho, or a Chinese-speaking
country), since Japanese is the more common of the two here. Each engine has a version in KINDS: changing one (a better
dictionary later) makes its kept readings be made again.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading

from . import db
from .log import get_logger

log = get_logger("media")

SETTING = "music_latin"  # "off" when the user turned it off; on by default
KINDS = {"ja": "ja1", "zh": "zh1", "ko": "ko1", "cy": "cy1"}
CHINESE_COUNTRIES = {"CN", "TW", "HK", "MO", "SG"}

HANGUL = "\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f"
KANA = "\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f"
HAN = "\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff\u3005"
CYRILLIC = "\u0400-\u04ff"
_HAS = re.compile(f"[{HANGUL}{KANA}{HAN}{CYRILLIC}]")
_KANA = re.compile(f"[{KANA}]")
_HAN = re.compile(f"[{HAN}]")
_HANGUL_RUN = re.compile(f"[{HANGUL}]+")
_HAN_RUN = re.compile(f"[{HAN}]+")
_CYRILLIC_RUN = re.compile(f"[{CYRILLIC}]+")
_TAG = re.compile(r"(<[^>]*>|\[[^\]]*\])")  # LRC stamps, word stamps and TTML tags stay as they are

CYRILLIC_LETTERS = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
    "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "і": "i", "ї": "yi", "є": "ye", "ґ": "g", "ў": "w",  # Ukrainian, Belarusian
    "ђ": "dj", "ј": "j", "љ": "lj", "њ": "nj", "ћ": "c", "џ": "dz", "ѓ": "gj", "ќ": "kj", "ѕ": "dz",  # Serbian, Macedonian
}


def shown(conn: sqlite3.Connection) -> bool:
    """Whether Sound shows other scripts in Latin letters (the web and the phone)."""
    return db.get_app_meta(conn, SETTING) != "off"


def set_shown(conn: sqlite3.Connection, on: bool) -> None:
    db.set_app_meta(conn, SETTING, "" if on else "off")


def needs(text: str) -> bool:
    return bool(text) and bool(_HAS.search(text))


def chinese_hint(language: str = "", country: str = "") -> bool:
    return language in ("zho", "chi", "cmn", "yue") or country.upper() in CHINESE_COUNTRIES


# ---------------------------------------------------------------- engines

_engine_lock = threading.Lock()
_engines: dict[str, object] = {}
_missing: set[str] = set()


def _engine(name: str):
    """The engine, made once; None when its package is not installed (said once in the log)."""
    if name in _engines:
        return _engines[name]
    if name in _missing:
        return None
    try:
        if name == "ja":
            import cutlet

            made = cutlet.Cutlet()
        elif name == "ko":
            import koroman

            made = koroman
        else:
            import pypinyin

            made = pypinyin
    except Exception:  # not installed on this server, or its dictionary is missing
        log.warning("Latin letters for %s are not available: its package is not installed", name)
        _missing.add(name)
        return None
    _engines[name] = made
    return made


def _japanese(text: str) -> str:
    engine = _engine("ja")
    return engine.romaji(text) if engine else text


def _korean(text: str) -> str:
    engine = _engine("ko")
    return _HANGUL_RUN.sub(lambda m: engine.romanize(m.group(0)), text) if engine else text


def _chinese(text: str) -> str:
    engine = _engine("zh")
    if not engine:
        return text
    return _HAN_RUN.sub(lambda m: " " + " ".join(engine.lazy_pinyin(m.group(0))) + " ", text)


def _cyrillic_run(run: str) -> str:
    out = []
    for i, ch in enumerate(run):
        low = ch.lower()
        latin = CYRILLIC_LETTERS.get(low, ch)
        if ch != low and latin:
            following = run[i + 1] if i + 1 < len(run) else ""
            latin = latin.upper() if following and following != following.lower() else latin[:1].upper() + latin[1:]
        out.append(latin)
    return "".join(out)


def _cyrillic(text: str) -> str:
    return _CYRILLIC_RUN.sub(lambda m: _cyrillic_run(m.group(0)), text)


def _kind(text: str, chinese: bool) -> str:
    if _KANA.search(text) or (_HAN.search(text) and not chinese):
        return "ja"
    if _HAN.search(text):
        return "zh"
    if _HANGUL_RUN.search(text):
        return "ko"
    return "cy"


def _make(text: str, kind: str) -> str:
    with _engine_lock:  # MeCab's tagger is not safe to share between threads
        out = {"ja": _japanese, "zh": _chinese, "ko": lambda s: s, "cy": lambda s: s}[kind](text)
        out = _cyrillic(_korean(out))  # what is left of another script in the same text
    out = " ".join(out.split())
    return out[:1].upper() + out[1:] if out else ""


def latin(conn: sqlite3.Connection | None, text: str, chinese: bool = False, make: bool = True) -> str:
    """The text in Latin letters; "" when it has none of the four scripts (or, with make=False, when no reading is kept yet)."""
    if not needs(text):
        return ""
    kind = KINDS[_kind(text, chinese)]
    if conn is not None:
        row = conn.execute("SELECT latin FROM music_latin WHERE text = ? AND kind = ?", (text, kind)).fetchone()
        if row:
            return row[0]
    if not make:
        return ""
    try:
        out = _make(text, kind[:2])
    except Exception:
        log.exception("A text could not be put in Latin letters")
        return ""
    if out == text:  # the engine is missing: nothing kept, so it is made once the package is there
        return ""
    if conn is not None:
        conn.execute("INSERT OR REPLACE INTO music_latin (text, kind, latin) VALUES (?, ?, ?)", (text, kind, out))
    return out


def kept(conn: sqlite3.Connection, texts: list[tuple[str, bool]]) -> dict[tuple[str, bool], str]:
    """The kept readings of many texts at once (no engine runs): what a page of thousands of songs needs."""
    wanted = {(t, c): KINDS[_kind(t, c)] for t, c in texts if needs(t)}
    if not wanted:
        return {}
    found: dict[tuple[str, str], str] = {}
    names = json.dumps(sorted({t for t, _ in wanted}), ensure_ascii=False)
    for r in conn.execute("SELECT text, kind, latin FROM music_latin WHERE text IN (SELECT value FROM json_each(?))", (names,)):
        found[(r[0], r[1])] = r[2]
    return {key: found[(key[0], kind)] for key, kind in wanted.items() if (key[0], kind) in found}


def original(conn: sqlite3.Connection, text: str) -> str:
    """The original a reading was made from (an artist's page asks for its picture by the name it shows), else the text."""
    row = conn.execute("SELECT text FROM music_latin WHERE latin = ? LIMIT 1", (text,)).fetchone() if text else None
    return row[0] if row else text


def lyrics(conn: sqlite3.Connection | None, text: str, chinese: bool = False) -> str:
    """Lyrics in Latin letters, line by line, with every LRC stamp, word stamp and TTML tag where it was. "" when the
    lyrics have none of the four scripts."""
    if not needs(text):
        return ""
    out = []
    for line in text.split("\n"):
        if not needs(line):
            out.append(line)
            continue
        parts = _TAG.split(line)
        words = [p for p in parts if p and not _TAG.fullmatch(p) and needs(p)]
        timed = len(words) > 1  # words timed one by one: each is read alone, with a space after it
        made = []
        for p in parts:
            if not p or _TAG.fullmatch(p) or not needs(p):
                made.append(p)
                continue
            lead, trail = p[:len(p) - len(p.lstrip())], p[len(p.rstrip()):]
            # Each space-separated phrase is read alone: the dictionary would join them, and the line's own spaces stay.
            first = not any(m.strip() and not _TAG.fullmatch(m) for m in made)
            read = ""
            for c in re.split(r"(\s+)", p.strip()):
                made_here = latin(conn, c, chinese) if needs(c) else ""
                if made_here and not (first and not read):
                    made_here = made_here[:1].lower() + made_here[1:]
                read += made_here or c
            if timed:
                trail = trail or " "
            made.append(lead + read + trail)
        out.append("".join(made).rstrip() if not line.endswith(" ") else "".join(made))
    if conn is not None:
        conn.commit()
    return "\n".join(out)
