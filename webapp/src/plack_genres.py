"""Plack's genres: one broad list (Romance, not "romcom"), up to three per entry, kept apart from the keywords.

István 2026-12-17: books, comics and shows get general genres like Sound's songs do. What the lookup sources say (subjects,
AniList and TVmaze genres) and the keywords an entry already had are mapped onto the list by from_tags(); the keywords
themselves are left as they are. The user's own list (Plack settings) is kept in app_meta under GENRES_KEY.
"""

from __future__ import annotations

import json
import re
import sqlite3

from . import db

MOST = 3
GENRES = (
    "Action", "Adventure", "Biography", "Children's", "Classics", "Comedy", "Crime", "Drama", "Essays", "Fantasy", "History",
    "Horror", "Literary fiction", "Mystery", "Non-fiction", "Philosophy", "Poetry", "Politics", "Religion", "Romance", "Science",
    "Sci-Fi", "Slice of Life", "Sports", "Thriller", "War", "Young adult",
)
GENRES_KEY = "plack_genres"

# Words in a source's subject or a keyword, and the genres they mean, lower case, accents kept. Each alternative must start a
# word (so "teen" is not found in "nineteenth", nor "verse" in "universe"); one that must also end a word says so with \b,
# the rest are stems ("histor" finds "history" and "historical"). Never put "|" inside a group: alternatives are split on it.
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"rom-?com|romantic comed", ("Romance", "Comedy")),
    (r"romance|romantic|love stor|dragoste", ("Romance",)),
    (r"science fiction|sci-?fi|space opera|cyberpunk|dystopi|mecha\b|sf\b|science-fiction|științifico", ("Sci-Fi",)),
    (r"fantasy|fantastic|magic|dragons|sword and sorcery|mahou|fantezie", ("Fantasy",)),
    (r"detective|mystery|mysteries|whodunit|mister\b|poliți", ("Mystery",)),
    (r"crime|criminal|noir\b|gangster|mafia", ("Crime",)),
    (r"thriller|suspense|psychological\b|espionage|spy\b|spies\b", ("Thriller",)),
    (r"horror|ghost|vampire|zombie|supernatural|groază", ("Horror",)),
    (r"humou?r\b|humorous|comedy|comic novel|satire|satiric|funny|parody|umor\b|umoristic", ("Comedy",)),
    (r"adventure|aventur", ("Adventure",)),
    (r"action\b", ("Action",)),
    (r"drama\b|dramas\b|dramatic\b|plays\b|theatre|theater|tragedy|tragedies|dramă", ("Drama",)),
    (r"biograph|memoir|autobiograph|diaries|letters\b|memorii", ("Biography",)),
    (r"histor|istori|ancient|medieval|world war|holocaust|communism", ("History",)),
    (r"war\b|wars\b|military|warfare|război", ("War",)),
    (r"poetry|poems|poem\b|poezi|verse\b", ("Poetry",)),
    (r"philosoph|filozof|ethics|metaphysic", ("Philosophy",)),
    (r"politic|government|democracy", ("Politics",)),
    (r"religio|theolog|christian|bible|church|spiritual", ("Religion",)),
    (r"science\b(?![ -]fiction)|sciences\b|physics|biology|chemistry|mathemat|astronomy|știin(?!țifico)", ("Science",)),
    (r"essay|eseu", ("Essays",)),
    (r"children|juvenile|picture book|copii\b", ("Children's",)),
    (r"young adult|ya\b|teen\b|teens\b|teenage", ("Young adult",)),
    (r"classic|clasic", ("Classics",)),
    (r"literary|literatur|fiction in|(?<!graphic )novel\b|romane?\b(?! empire)(?! history)(?! law)(?! republic)", ("Literary fiction",)),
    (r"slice of life", ("Slice of Life",)),
    (r"sports?\b|football|soccer|baseball|basketball", ("Sports",)),
    (r"non-?fiction|documentary|essays and|reference\b|self-help", ("Non-fiction",)),
)
_COMPILED = tuple((re.compile("|".join(rf"(?<!\w){alt}" for alt in pattern.split("|"))), names) for pattern, names in RULES)


def genre_list(conn: sqlite3.Connection) -> list[str]:
    """The list entries pick from: the user's own, else GENRES, in its order."""
    stored = db.get_app_meta(conn, GENRES_KEY)
    if stored:
        try:
            names = [str(n).strip() for n in json.loads(stored) if str(n).strip()]
            if names:
                return list(dict.fromkeys(names))
        except ValueError:
            pass
    return list(GENRES)


def set_genre_list(conn: sqlite3.Connection, names: list[str] | None) -> list[str]:
    """Keeps the user's list (Plack settings); None, an empty list or the built-in list itself goes back to GENRES. Entries keep the
    genres they have when one leaves the list (clean() keeps them editable), as Sound's songs do."""
    if names is not None and (not isinstance(names, list) or not all(isinstance(n, str) for n in names)):
        raise ValueError("genres is a list of names")
    kept = list(dict.fromkeys(n.strip()[:60] for n in names or [] if n.strip()))
    if len(kept) > 200:
        raise ValueError("At most 200 genres")
    if kept and kept != list(GENRES):
        db.set_app_meta(conn, GENRES_KEY, json.dumps(kept, ensure_ascii=False))
    else:
        conn.execute("DELETE FROM app_meta WHERE key = ?", (GENRES_KEY,))
        conn.commit()
    return genre_list(conn)


def from_tags(tags: list[str], known: list[str] | None = None) -> list[str]:
    """The genres a set of subjects or keywords means, most mentioned first, at most MOST. A tag that is a genre's own name
    counts first; the rules come after."""
    known = known or list(GENRES)
    by_name = {g.lower(): g for g in known}
    count: dict[str, int] = {}
    first: dict[str, int] = {}
    for i, tag in enumerate(str(t).strip().lower() for t in tags or []):
        if not tag:
            continue
        hits = [by_name[tag]] if tag in by_name else [g for rx, names in _COMPILED if rx.search(tag) for g in names if g in known]
        for g in dict.fromkeys(hits):
            count[g] = count.get(g, 0) + 1
            first.setdefault(g, i)
    return sorted(count, key=lambda g: (-count[g], first[g]))[:MOST]


def clean(conn: sqlite3.Connection, names: list[str], keep: list[str] | None = None) -> list[str]:
    """Genres as picked, each from the list, no doubles, at most MOST; anything else is refused. `keep` are the entry's own
    genres: one taken off the list later still stays (and can be removed) rather than making the entry un-editable."""
    known = {g.lower(): g for g in list(keep or []) + genre_list(conn)}
    out = []
    for n in names or []:
        g = known.get(str(n).strip().lower())
        if g is None:
            raise ValueError(f"{n} is not one of Plack's genres")
        if g not in out:
            out.append(g)
    if len(out) > MOST:
        raise ValueError(f"An entry has at most {MOST} genres")
    return out
