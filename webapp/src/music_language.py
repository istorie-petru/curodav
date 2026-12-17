"""A song's language told from its lyrics, on the server, with no service asked (István, 2026-12-17).

First the script: kana is Japanese, Hangul is Korean, Han alone is Chinese, Cyrillic is Russian, Ukrainian or Bulgarian by
their own letters. Lyrics in Latin letters are matched against short lists of each language's most common words (Romanian,
English and French first, then German, Spanish, Italian and Portuguese, so those are not mistaken for one of the first
three). A guess needs enough words and a clear lead; otherwise the answer is "" and the song waits in Library care.
Codes are ISO 639-3, as the language tag has them.
"""

from __future__ import annotations

import re
import unicodedata

MIN_WORDS = 20
MIN_SHARE = 0.12  # of the words, at least this many are the winner's common words
LEAD = 1.4  # and the winner has this many times the runner-up's

_TAGS = re.compile(r"<[^>]*>|\[[^\]]*\]")
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")

WORDS = {
    "ron": "si și nu ca că in în sa să cu pe mai ce eu tu el ea noi voi ei este e sunt am ai un o din care cum cand când unde tot "
           "vreau iubire inima inimă te ma mă imi îmi iti îți ne mi ti ți doar fara fără pentru dar sau aici acum azi iar decat "
           "decât bine asa așa toata toată mereu niciodata niciodată lume viata viața noapte dragoste ochii mea meu tau tău",
    "eng": "the and you i to of it is me my that on your be all we for love know don't i'm it's what with so this but just like "
           "can when oh now never want baby no up down way time go got they she he her his are was will can't there from at do "
           "been have one yeah feel make let",
    "fra": "je tu il elle nous vous ils le la les de des du un une et est pas ne que qui mon ma mes ton ta tes son sa ses dans "
           "sur pour avec moi toi c'est j'ai plus comme mais ou où suis tout rien jamais toujours amour coeur cœur encore on au "
           "aux ce cette quand si bien fait veux sais",
    "deu": "ich du er sie es wir ihr und der die das nicht ist ein eine mit mich dich mir dir auf für wie was wenn so noch nur "
           "auch bin bist sind mein dein kein liebe herz immer nie zu den dem im aus aber alles",
    "spa": "yo tú el ella que de la los las en y no me te se mi tu un una con por para es como pero más quiero amor corazón "
           "cuando todo nada siempre nunca porque estoy eres soy está lo del al sin muy",
    "ita": "io tu lui lei noi voi che di il lo la gli le e è non mi ti si un una per con ma come sono sei mio mia tuo tua amore "
           "cuore quando tutto niente sempre mai perché della nel alla più anche ancora",
    "por": "eu você voce ele ela nós que de o a os as em e não nao me te se meu minha um uma com por para é como mas mais quero "
           "amor coração quando tudo nada sempre nunca porque estou sou está do da no na seu sua sem",
}
SETS = {code: frozenset(words.split()) for code, words in WORDS.items()}
ROMANIAN_MARKS = set("ăâîșțşţ")


def _count(text: str) -> dict[str, int]:
    out = {"kana": 0, "hangul": 0, "han": 0, "cyrillic": 0, "latin": 0}
    for ch in text:
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF or 0xFF66 <= o <= 0xFF9F:
            out["kana"] += 1
        elif 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
            out["hangul"] += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            out["han"] += 1
        elif 0x0400 <= o <= 0x04FF:
            out["cyrillic"] += 1
        elif ch.isalpha():
            out["latin"] += 1
    return out


def _cyrillic(text: str) -> str:
    low = text.lower()
    if any(ch in low for ch in "іїєґ"):
        return "ukr"
    if "ы" not in low and "э" not in low and low.count("ъ") >= 3:
        return "bul"
    return "rus"


def _by_script(text: str, enough: int) -> str:
    """Japanese, Korean, Chinese or a Cyrillic language when that script carries the text; "" otherwise."""
    c = _count(text)
    # A syllable block or a kanji is a word's worth of letters: weighed against Latin letters, it counts three times.
    blocks = 3 * (c["kana"] + c["hangul"] + c["han"]) + c["cyrillic"]
    total = blocks + c["latin"]
    if total < enough:
        return ""
    if c["kana"] and 3 * (c["kana"] + c["han"]) >= 0.25 * total:
        return "jpn"
    if 3 * c["hangul"] >= 0.25 * total:
        return "kor"
    if not c["kana"] and 3 * c["han"] >= 0.4 * total:
        return "zho"
    if c["cyrillic"] >= 0.5 * total:
        return _cyrillic(text)
    return ""


def _by_words(text: str) -> str:
    words = [w.casefold().replace("’", "'") for w in _WORD.findall(text)]
    if len(words) < MIN_WORDS:
        return ""
    scores = {code: sum(1 for w in words if w in common) for code, common in SETS.items()}
    marks = sum(1 for ch in text.casefold() if ch in ROMANIAN_MARKS)
    scores["ron"] += marks // 2
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), (_, second) = ranked[0], ranked[1]
    if top < MIN_SHARE * len(words) or top < LEAD * second:
        return ""
    return best


def from_lyrics(text: str) -> str:
    plain = unicodedata.normalize("NFC", _TAGS.sub(" ", text or ""))
    return _by_script(plain, 30) or _by_words(plain)


def from_title(title: str) -> str:
    """Only a script says anything from a title: a few words are no proof of a Latin-letter language. Han alone is left
    out, since a Japanese title can have no kana."""
    found = _by_script(title or "", 1)
    return "" if found == "zho" else found
