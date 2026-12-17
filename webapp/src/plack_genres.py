"""Plack's genres: one broad list (Romance, not "romcom"), up to three per entry, kept apart from the keywords.

István 2026-12-17: books, comics and shows get general genres like Sound's songs do. What the lookup sources say (subjects,
AniList and TVmaze genres) and the keywords an entry already had are mapped onto the list by from_tags(); the keywords
themselves are left as they are. The user's own list (Plack settings) is kept in app_meta under GENRES_KEY.
"""

from __future__ import annotations

import json
import re
import sqlite3

MOST = 3
GENRES = (
    "Action", "Adventure", "Biography", "Children's", "Classics", "Comedy", "Crime", "Drama", "Essays", "Fantasy", "History",
    "Horror", "Literary fiction", "Mystery", "Non-fiction", "Philosophy", "Poetry", "Politics", "Religion", "Romance", "Science",
    "Sci-Fi", "Slice of Life", "Sports", "Thriller", "War", "Young adult",
)
GENRES_KEY = "plack_genres"

# Words in a source's subject or a keyword, and the genres they mean. Checked as whole words, lower case, accents kept.
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"rom-?com|romantic comed", ("Romance", "Comedy")),
    (r"romance|romantic|love stor|dragoste", ("Romance",)),
    (r"science fiction|sci-?fi|space opera|cyberpunk|dystopi|mecha|sf\b|science-fiction|științifico", ("Sci-Fi",)),
    (r"fantasy|fantastic|magic|dragons|sword and sorcery|mahou|fantezie", ("Fantasy",)),
    (r"detective|mystery|mysteries|whodunit|mister|poliți", ("Mystery",)),
    (r"crime|criminal|noir|gangster|mafia", ("Crime",)),
    (r"thriller|suspense|psychological|espionage|spy", ("Thriller",)),
    (r"horror|ghost|vampire|zombie|supernatural|groază", ("Horror",)),
    (r"humou?r|comedy|comic novel|satire|funny|parody|umor", ("Comedy",)),
    (r"adventure|aventur", ("Adventure",)),
    (r"\baction\b", ("Action",)),
    (r"drama|plays|theatre|theater|tragedy|dramă", ("Drama",)),
    (r"biograph|memoir|autobiograph|diaries|letters|memorii", ("Biography",)),
    (r"histor|istori|ancient|medieval|world war|holocaust|communism", ("History",)),
    (r"\bwar\b|military|warfare|război", ("War",)),
    (r"poetry|poems|poezi|verse", ("Poetry",)),
    (r"philosoph|filozof|ethics|metaphysic", ("Philosophy",)),
    (r"politic|government|democracy", ("Politics",)),
    (r"religio|theolog|christian|bible|church|spiritual", ("Religion",)),
    (r"\bscience\b(?![ -]fiction)|physics|biology|chemistry|mathemat|astronomy|nature|știin(?!țifico)", ("Science",)),
    (r"essay|eseu", ("Essays",)),
    (r"children|juvenile|picture book|copii|family", ("Children's",)),
    (r"young adult|\bya\b|teen", ("Young adult",)),
    (r"classic|clasic", ("Classics",)),
    (r"literary|literature|fiction in|novel\b|roman\b", ("Literary fiction",)),
    (r"slice of life", ("Slice of Life",)),
    (r"sport|football|soccer|baseball|basketball", ("Sports",)),
    (r"non-?fiction|documentary|essays and|reference|self-help", ("Non-fiction",)),
)
_COMPILED = tuple((re.compile(pattern), names) for pattern, names in RULES)


def genre_list(conn: sqlite3.Connection) -> list[str]:
    """The list entries pick from: the user's own, else GENRES, in its order."""
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (GENRES_KEY,)).fetchone()
    if row and row[0]:
        try:
            names = [str(n).strip() for n in json.loads(row[0]) if str(n).strip()]
            if names:
                return list(dict.fromkeys(names))
        except ValueError:
            pass
    return list(GENRES)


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


def clean(conn: sqlite3.Connection, names: list[str]) -> list[str]:
    """Genres as picked, each from the list, no doubles, at most MOST; anything else is refused."""
    known = {g.lower(): g for g in genre_list(conn)}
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
