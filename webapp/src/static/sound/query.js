// Sound's search language (taken from Forgesmith's search_query.py, grown for Sound). Plain words look in title, artist,
// album artist, album and genre, every word needed. Besides:
//   artist:queen  title:  album:  albumartist:  genre:"synth pop"  folder:  country:romania  language:ron  (a part of that field)
//   year:1991  year:>1990  year:1980-1989  plays:>10  plays:0  length:>6 (minutes)  added:2026 (a part of the date added)
//   is:liked  is:played  is:unplayed  has:cover
//   -live or not live (leave out)   "two words" (together)   a or b (either side)
// A query that does not parse still searches: a stray colon or quote is read as a plain word.
(function () {
  "use strict";

  // The country and language as the page names them (care.js), so country:romania and language:romanian work too.
  const named = (kind, code) => (code && window.ccSound && window.ccSound.codeName ? window.ccSound.codeName(kind, code) : "");
  const fold = (s) => String(s == null ? "" : s).normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  // A song shown in Latin letters keeps its original names (t.original): both are searched.
  const O = (t) => t.original || {};
  const TEXT = {
    title: (t) => [t.title, O(t).title], artist: (t) => [t.artist, ...(t.artists || []), O(t).artist, ...(O(t).artists || [])],
    albumartist: (t) => [t.albumartist, ...(t.album_artists || []), O(t).albumartist, ...(O(t).album_artists || [])],
    album: (t) => [t.album, O(t).album], genre: (t) => [t.genre], folder: (t) => [t.path], path: (t) => [t.path], added: (t) => [t.added_at],
    country: (t) => [t.country, named("country", t.country)], language: (t) => [t.language, named("language", t.language)],
  };
  const NUMBER = { year: (t) => parseInt((t.date || "").slice(0, 4), 10), plays: (t) => t.plays || 0, length: (t) => (t.duration || 0) / 60 };
  const FLAGS = {
    "is:liked": (t) => !!t.favourite, "is:favourite": (t) => !!t.favourite, "is:played": (t) => (t.plays || 0) > 0,
    "is:unplayed": (t) => !(t.plays || 0), "has:cover": (t) => !!t.has_cover,
  };
  const PLAIN = (t) => [t.title, t.artist, t.albumartist, t.album, t.genre, ...(t.artists || []), O(t).title, O(t).artist, O(t).albumartist, O(t).album, ...(O(t).artists || [])];

  function tokens(text) {
    const out = [];
    const re = /(-?)(?:([a-z]+):)?(?:"([^"]*)"?|(\S+))/gi;
    let m;
    while ((m = re.exec(text))) out.push({ neg: !!m[1], field: (m[2] || "").toLowerCase(), value: m[3] != null ? m[3] : m[4] || "", quoted: m[3] != null });
    return out;
  }

  function numberTest(get, value) {
    const range = /^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$/.exec(value), cmp = /^(<=|>=|<|>|=)?(\d+(?:\.\d+)?)$/.exec(value);
    if (range) { const a = +range[1], b = +range[2]; return (t) => { const v = get(t); return v >= a && v <= b; }; }
    if (!cmp) return null;
    const n = +cmp[2], op = cmp[1] || "=";
    return (t) => {
      const v = get(t);
      if (Number.isNaN(v)) return false;
      return op === ">" ? v > n : op === "<" ? v < n : op === ">=" ? v >= n : op === "<=" ? v <= n : Math.floor(v) === n;
    };
  }

  function test(tok) {
    const half = /^([a-z]+):$/i.exec(tok.field ? "" : tok.value);  // "artist:" still being typed
    if (half && (TEXT[half[1].toLowerCase()] || NUMBER[half[1].toLowerCase()] || ["is", "has"].includes(half[1].toLowerCase()))) return null;
    const flag = FLAGS[tok.field + ":" + fold(tok.value)];
    if (flag) return flag;
    if (NUMBER[tok.field]) { const t = numberTest(NUMBER[tok.field], tok.value.replace(/\s+/g, "")); if (t) return t; }
    const needle = fold(tok.value).trim();
    if (TEXT[tok.field]) return needle ? (t) => TEXT[tok.field](t).some((v) => fold(v).includes(needle)) : null;
    const word = fold(tok.field ? tok.field + ":" + tok.value : tok.value).trim();  // an unknown field is a plain word
    return word ? (t) => PLAIN(t).some((v) => fold(v).includes(word)) : null;
  }

  // The query as { test(track), plain: true when it has only plain words, words: those words }.
  function compile(text) {
    const groups = [[]];
    let negateNext = false;
    for (const tok of tokens(text || "")) {
      const bare = !tok.field && !tok.quoted && !tok.neg ? fold(tok.value) : "";
      if (bare === "or" || bare === "|") { groups.push([]); continue; }
      if (bare === "not") { negateNext = true; continue; }
      const t = test(tok);
      if (!t) continue;
      const neg = tok.neg !== negateNext;
      negateNext = false;
      groups[groups.length - 1].push({ t: neg ? (x) => !t(x) : t, plain: !tok.field && !neg, value: tok.value });
    }
    const live = groups.filter((g) => g.length);
    const all = live.flat();
    return {
      empty: !all.length,
      plain: live.length <= 1 && all.every((p) => p.plain),
      words: all.filter((p) => p.plain).map((p) => fold(p.value)),
      test: live.length ? (track) => live.some((g) => g.every((p) => p.t(track))) : () => true,
    };
  }

  window.ccSoundQuery = { compile, fold };
})();
