/* What Sound picks to play: the day's mix and the "similar" order, as the phone app does it (music/Picks.kt). */
(function () {
  "use strict";
  // The same numbers all day for the same seed.
  const seeded = (seed) => () => { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; };
  const shuffled = (list, random) => {
    const out = list.slice();
    for (let i = out.length - 1; i > 0; i--) { const j = Math.floor(random() * (i + 1)); [out[i], out[j]] = [out[j], out[i]]; }
    return out;
  };
  const owner = (t) => (t.albumartist || t.artist || "").toLowerCase();
  const genres = (t) => String(t.genre || "").split(";").map((g) => g.trim().toLowerCase()).filter(Boolean);  // up to three, "Rock; Pop"
  const same = (a, b) => !!a && a.toLowerCase() === (b || "").toLowerCase();
  function alike(a, b) {
    const one = parseInt(a.date, 10), other = parseInt(b.date, 10);
    return (owner(a) === owner(b) ? 3 : 0) + (same(a.album, b.album) ? 2 : 0) + (genres(a).some((g) => genres(b).includes(g)) ? 2 : 0) + (one && other && Math.abs(one - other) <= 3 ? 1 : 0);
  }
  // Each song follows one like it; the same artist is held back after two in a row and an album does not play through.
  function similar(tracks, random = Math.random, first = null) {
    if (tracks.length < 3) return tracks.slice();
    const left = tracks.slice(), made = left.splice(first ? Math.max(0, left.indexOf(first)) : Math.floor(random() * left.length), 1);
    while (left.length) {
      const last = made[made.length - 1], before = made[made.length - 2], twice = before && owner(before) === owner(last);
      let best = 0, most = -Infinity;
      for (let i = 0; i < left.length; i++) {
        const t = left[i];
        let score = alike(last, t) + random() * 3.5;
        if (twice && owner(t) === owner(last)) score -= 8;
        if (t.album && t.album === last.album) score -= 1.5;
        if (score > most) { most = score; best = i; }
      }
      made.push(left.splice(best, 1)[0]);
    }
    return made;
  }
  // Forty songs for today: favourites and much played ones, with songs like them.
  function daily(tracks, day, size = 40) {
    if (!tracks.length) return [];
    const random = seeded(day);
    const much = tracks.filter((t) => t.plays > 0).sort((a, b) => b.plays - a.plays).slice(0, 60);
    const liked = shuffled([...new Set([...tracks.filter((t) => t.favourite), ...much])], random).slice(0, size / 2);
    const taken = new Set(liked);
    const near = tracks.filter((t) => !taken.has(t))
      .map((t) => [t, liked.reduce((best, l) => Math.max(best, alike(l, t)), 0) + random() * 4])
      .sort((a, b) => b[1] - a[1]).slice(0, size - liked.length).map((x) => x[0]);
    return similar([...liked, ...near], random);
  }
  // Two random songs, two much played and two that rested longest (never played fill what is missing), no song twice.
  function grid(tracks, seed) {
    const random = seeded(seed), taken = new Set();
    const two = (from, rested) => from.filter((t) => !taken.has(t)).slice(0, 2).map((t) => { taken.add(t); return { track: t, rested }; });
    const top = two(shuffled(tracks.filter((t) => t.plays > 0).sort((a, b) => b.plays - a.plays).slice(0, 30), random), false);
    const heard = tracks.filter((t) => t.last_played).sort((a, b) => a.last_played.localeCompare(b.last_played));
    const resting = shuffled(heard.slice(0, Math.max(Math.ceil(heard.length / 4), Math.min(8, heard.length))), random);
    const old = two([...resting, ...shuffled(tracks.filter((t) => !t.last_played), random)], true);
    return [...two(shuffled(tracks, random), false), ...top, ...old];
  }
  window.ccPicks = { similar, daily, grid, shuffle: (list, seed) => shuffled(list, seeded(seed)) };
})();
