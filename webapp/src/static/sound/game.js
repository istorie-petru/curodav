/* Guess the song (István, 2026-12-16): a short clip from a random place inside a chosen range, and the title, the
   artist or the album to name. The game plays through its own hidden player, so the player bar, the queue and the
   phone's lock screen never give the answer away; the music that was playing is paused. Added to sound.js's views. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, views, art, empty, clock } = S;
  const t = (s, vars) => window.t(s, vars);
  const KEY = "cc-sound-game", ROUNDS = 10, LONGEST = 300, STEP = 5;
  const CLIPS = [10, 20, 30], LIMITS = [15, 30, 60, 0], ASKS = [["title", "Title"], ["artist", "Artist"], ["album", "Album"]];
  const DEFAULTS = { from: 40, to: 80, clip: 20, limit: 30, ask: "title", genres: [], languages: [], countries: [], unmatched: false, source: "filters", playlist: "" };
  let o = { ...DEFAULTS };
  try { o = { ...DEFAULTS, ...(JSON.parse(localStorage.getItem(KEY)) || {}) }; } catch (e) { /* nothing kept */ }
  const store = () => { try { localStorage.setItem(KEY, JSON.stringify(o)); } catch (e) { /* storage blocked */ } };

  // ---------------------------------------------------------------- the songs a game draws from
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  const artistsOf = (x) => (x.artists && x.artists.length ? x.artists : [S.albumArtist(x)]).filter((a) => a && a !== "Unknown artist");
  // What counts as the answer: a song's title, any of its artists, or its album.
  const answers = (x) => (o.ask === "artist" ? artistsOf(x) : o.ask === "album" ? (x.album ? [x.album] : []) : [S.title(x)]);
  const fits = (x) => (!o.genres.length || S.genreList(x).some((g) => o.genres.includes(g)))
    && (!o.languages.length || o.languages.includes(x.language)) && (!o.countries.length || o.countries.includes(x.country))
    && (o.unmatched || x.matched !== false) && answers(x).length > 0;
  // István, 2026-12-17: the songs can come from one playlist (or Liked songs) instead of the filters.
  const playlists = () => [["liked", t("Liked songs")], ...S.library().playlists.map((p) => [p.uid, p.name])];
  const playlistSongs = () => {
    if (o.playlist === "liked") return S.library().tracks.filter((x) => x.favourite);
    const p = S.library().playlists.find((x) => x.uid === o.playlist);
    return p ? S.tracksOf(p.tracks) : [];
  };
  const pool = () => (o.source === "playlist" ? playlistSongs().filter((x) => answers(x).length > 0) : S.library().tracks.filter(fits));

  // Ten songs, a different answer each, so one artist or album never comes twice.
  function draw() {
    const left = pool().slice();
    for (let i = left.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [left[i], left[j]] = [left[j], left[i]]; }
    const seen = new Set(), out = [];
    for (const x of left) {
      const key = fold(answers(x)[0]);
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(x);
      if (out.length === ROUNDS) break;
    }
    return out;
  }
  // The clip starts at a random second of the range and ends inside it; a song shorter than the range ends earlier.
  function clipStart(x) {
    const length = x.duration || LONGEST, last = Math.max(0, Math.min(o.to, length) - o.clip);
    const first = Math.min(o.from, last);
    return Math.round(first + Math.random() * (last - first));
  }

  // ---------------------------------------------------------------- telling a right answer
  // Close enough counts: case, accents, "the", punctuation, "(feat. …)", "- Remastered 2011" and a typo or two do not matter.
  const plain = (s) => fold(s).replace(/\s*[([].*?[)\]]/g, "").replace(/\s+-\s+.*$/, "").replace(/&/g, " and ")
    .replace(/[^\p{L}\p{N}]+/gu, " ").replace(/^the /, "").trim();
  function distance(a, b) {
    let row = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const next = [i];
      for (let j = 1; j <= b.length; j++) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      row = next;
    }
    return row[b.length];
  }
  const near = (said, right) => {
    const a = plain(said) || fold(said).trim(), b = plain(right) || fold(right).trim();
    if (!a || !b) return false;
    // Short names must be exact; longer ones forgive one wrong letter in five.
    return a === b || (b.length > 3 && distance(a, b) <= Math.max(1, Math.floor(b.length / 5)));
  };
  const isRight = (said, x) => answers(x).some((a) => near(said, a));

  // ---------------------------------------------------------------- the hidden player
  const audio = new Audio();
  audio.preload = "auto";
  let end = 0, frame = 0, kept = null;
  const stream = (x) => "/music/track/" + x.id + "/stream";
  function stop() { audio.pause(); cancelAnimationFrame(frame); }
  function hush() {
    // The lock screen and media keys show what the page last named; while guessing they name the game.
    if ("mediaSession" in navigator && kept === null) { kept = navigator.mediaSession.metadata; try { navigator.mediaSession.metadata = new MediaMetadata({ title: t("Guess the song") }); } catch (e) { /* not supported */ } }
  }
  function unhush() {
    if ("mediaSession" in navigator && kept !== null) { navigator.mediaSession.metadata = kept; kept = null; }
  }
  function playClip(x, from) {
    S.pauseMusic();
    hush();
    const src = stream(x);
    if (!audio.src.endsWith(src)) audio.src = src;
    end = from + o.clip;
    audio.volume = S.audio.volume;
    const go = () => { audio.currentTime = from; audio.play().catch(() => {}); tick(); };
    if (audio.readyState >= 1) go(); else audio.addEventListener("loadedmetadata", go, { once: true });
  }
  function tick() {
    cancelAnimationFrame(frame);
    const r = game && game.rounds[game.at];
    if (r && audio.currentTime >= end) audio.pause();
    paintBar();
    if (!audio.paused) frame = requestAnimationFrame(tick);
  }
  audio.addEventListener("pause", () => { cancelAnimationFrame(frame); paintBar(); });
  audio.addEventListener("error", () => { if (game && !game.done) S.toast(t("This song could not be played"), { variant: "error" }); });
  function paintBar() {
    const r = game && game.rounds[game.at], fill = document.querySelector("[data-game-fill]"), time = document.querySelector("[data-game-time]");
    if (!r || !fill) return;
    if (r.said !== null) { fill.style.width = "100%"; if (time) time.textContent = clock(audio.currentTime); return; }
    const gone = Math.min(o.clip, Math.max(0, audio.currentTime - r.start));
    fill.style.width = (gone / o.clip) * 100 + "%";
    if (time) time.textContent = clock(gone) + " / " + clock(o.clip);
  }
  // Leaving the game's page stops its clip and gives the lock screen back.
  window.addEventListener("hashchange", () => { if (S.route().name !== "game") { stop(); unhush(); } });

  // ---------------------------------------------------------------- the time to guess
  // Counted from the start of the round; replays do not give more. When it runs out the round counts as wrong.
  let deadline = 0, timer = 0;
  const left = () => Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
  function startTimer() {
    clearInterval(timer);
    if (!o.limit) { deadline = 0; return; }
    deadline = Date.now() + o.limit * 1000;
    timer = setInterval(() => {
      const el = document.querySelector("[data-game-left]");
      if (el) { el.textContent = t("%(time)s left", { time: clock(left()) }); el.classList.toggle("is-low", left() <= 5); }
      if (left() <= 0) { clearInterval(timer); if (game && !game.done && game.rounds[game.at].said === null) answer("", true); }
    }, 250);
  }
  const stopTimer = () => { clearInterval(timer); deadline = 0; };
  window.addEventListener("hashchange", () => { if (S.route().name !== "game") stopTimer(); });

  // ---------------------------------------------------------------- the game
  let game = null; // {rounds: [{song, start, said, right, late}], at, done}
  function begin() {
    const songs = draw();
    if (!songs.length) { S.toast(t("No songs fit these settings"), { variant: "error" }); return; }
    game = { rounds: songs.map((x) => ({ song: x, start: clipStart(x), said: null, right: false })), at: 0, done: false };
    S.render();
    playClip(game.rounds[0].song, game.rounds[0].start);
    startTimer();
  }
  function answer(said, late) {
    const r = game.rounds[game.at];
    if (r.said !== null) return;
    stopTimer();
    r.said = said;
    r.late = !!late;
    r.right = said !== "" && isRight(said, r.song);
    repaint();
    // Once answered, the song plays on past the clip.
    end = Infinity;
    if (audio.paused) audio.play().catch(() => {});
    tick();
  }
  function next() {
    if (game.at + 1 >= game.rounds.length) { game.done = true; stop(); stopTimer(); unhush(); S.render(); return; }
    game.at += 1;
    S.render();
    playClip(game.rounds[game.at].song, game.rounds[game.at].start);
    startTimer();
  }

  // ---------------------------------------------------------------- the setup
  const { group, row } = S.look;
  const segmented = (label, list, current, pick) => h("div", { class: "segmented", role: "group", "aria-label": t(label) },
    list.map(([v, text]) => h("button", { type: "button", class: "seg-btn" + (v === current ? " active" : ""), "aria-pressed": String(v === current), "data-key": label + v, onclick: () => pick(v) }, text)));
  const save = (fields) => { Object.assign(o, fields); store(); repaint(); };
  // A change on the page draws it again in place: without the fade a new page gets, and with the focus where it was.
  function repaint() {
    const view = document.getElementById("view"), at = document.activeElement && document.activeElement.dataset.key, top = view.scrollTop;
    view.classList.remove("enter");
    view.replaceChildren(...views.game().filter(Boolean));
    view.scrollTop = top;
    const again = at && view.querySelector('[data-key="' + at + '"]');
    if (again) again.focus();
  }

  // Two handles on one bar, 0:00 to 5:00 in steps of five seconds; the range is never shorter than the clip.
  function rangeBar() {
    const bar = h("div", { class: "snd-game-range" }), band = h("span", { class: "snd-game-band" });
    const handle = (which) => h("span", { class: "snd-game-knob", role: "slider", tabindex: "0", "aria-label": t(which === "from" ? "Start of the range" : "End of the range"),
      "aria-valuemin": "0", "aria-valuemax": String(LONGEST), "data-which": which });
    const a = handle("from"), b = handle("to");
    bar.append(band, a, b);
    const from = h("span", { class: "snd-game-at" }), to = h("span", { class: "snd-game-at" });
    const paint = () => {
      a.style.left = (o.from / LONGEST) * 100 + "%";
      b.style.left = (o.to / LONGEST) * 100 + "%";
      band.style.left = a.style.left;
      band.style.width = ((o.to - o.from) / LONGEST) * 100 + "%";
      a.setAttribute("aria-valuenow", String(o.from)); a.setAttribute("aria-valuetext", clock(o.from));
      b.setAttribute("aria-valuenow", String(o.to)); b.setAttribute("aria-valuetext", clock(o.to));
      from.textContent = clock(o.from);
      to.textContent = clock(o.to);
    };
    const set = (which, seconds) => {
      seconds = Math.round(Math.min(LONGEST, Math.max(0, seconds)) / STEP) * STEP;
      if (which === "from") o.from = Math.min(seconds, o.to - o.clip);
      else o.to = Math.max(seconds, o.from + o.clip);
      paint();
    };
    const at = (x) => { const box = bar.getBoundingClientRect(); return ((x - box.left) / (box.width || 1)) * LONGEST; };
    bar.addEventListener("pointerdown", (e) => {
      const s = at(e.clientX), which = e.target.dataset.which || (Math.abs(s - o.from) <= Math.abs(s - o.to) ? "from" : "to");
      set(which, s);
      bar.setPointerCapture(e.pointerId);
      const move = (ev) => set(which, at(ev.clientX));
      bar.addEventListener("pointermove", move);
      bar.addEventListener("lostpointercapture", () => { bar.removeEventListener("pointermove", move); store(); }, { once: true });
    });
    for (const k of [a, b]) k.addEventListener("keydown", (e) => {
      const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
      if (!way) return;
      e.preventDefault();
      set(k.dataset.which, o[k.dataset.which] + way * STEP);
      store();
    });
    paint();
    return h("div", { class: "snd-game-span" }, from, bar, to);
  }

  // Genre, language and country take several values each; a song fits when it has any of them.
  function several(label, key, list) {
    const chosen = o[key], name = (v) => (list.find(([x]) => x === v) || [, v])[1];
    const open = (anchor) => S.openMenu(anchor, [[t("Any"), () => save({ [key]: [] }), { checked: !chosen.length }], null,
      ...list.map(([v, text]) => [text, () => { save({ [key]: chosen.includes(v) ? chosen.filter((x) => x !== v) : [...chosen, v] }); reopen(key); }, { checked: chosen.includes(v) }])],
      undefined, undefined, list.length > 7 ? t("Search") : undefined);
    const text = chosen.length ? chosen.map(name).join(", ") : t("Any");
    return h("button", { type: "button", class: "btn snd-select snd-game-pick", "data-game-pick": key, "aria-haspopup": "true", title: text, onclick: (e) => open(e.currentTarget) },
      h("span", {}, text), icon("chevron-down"));
  }
  // A pick keeps its menu open, so several can be ticked in a row.
  const reopen = (key) => requestAnimationFrame(() => { const b = document.querySelector('[data-game-pick="' + key + '"]'); if (b) b.click(); });
  const distinct = (get, name) => [...new Set(S.library().tracks.flatMap(get).filter(Boolean))].map((v) => [v, name ? name(v) : v]).sort((a, b) => a[1].localeCompare(b[1]));
  const toggleSwitch = (label, on, changed) => {
    const node = document.getElementById("switch").content.firstElementChild.cloneNode(true), input = node.querySelector("input");
    input.checked = on;
    input.setAttribute("aria-label", label);
    input.dataset.key = label;
    input.addEventListener("change", () => changed(input.checked));
    return node;
  };

  function playlistPick() {
    const list = playlists(), name = (list.find(([v]) => v === o.playlist) || [, ""])[1] || t("Choose a playlist");
    return h("button", { type: "button", class: "btn snd-select snd-game-pick", "data-key": "playlist", "aria-haspopup": "true", title: name,
      onclick: (e) => S.openMenu(e.currentTarget, list.map(([v, text]) => [text, () => save({ playlist: v }), { checked: v === o.playlist }]), undefined, undefined, list.length > 7 ? t("Search") : undefined) },
      h("span", {}, name), icon("chevron-down"));
  }
  function setup() {
    const n = pool().length;
    const codeName = (kind) => (c) => (S.codeName ? S.codeName(kind, c) : c);
    return [h("h1", {}, t("Guess the song")),
      h("p", { class: "snd-sub snd-game-count" }, n ? t("%(songs)s fit · %(rounds)s rounds", { songs: S.many(n, "song"), rounds: Math.min(ROUNDS, n) }) : t(o.source === "playlist" && !playlistSongs().length ? (o.playlist ? "This playlist is empty" : "Choose a playlist") : "No songs fit these settings")),
      h("div", { class: "snd-settings settings-stack snd-game-setup" },
        ...group(t("Clip"),
          row("audio-lines", t("Play from"), null, rangeBar()),
          row("timer", t("Clip length"), null, segmented("Clip length", CLIPS.map((c) => [c, c + " s"]), o.clip, (c) => save({ clip: c, to: Math.max(o.to, o.from + c) }))),
          row("hourglass", t("Time to guess"), null, segmented("Time to guess", LIMITS.map((s) => [s, s ? s + " s" : t("No limit")]), o.limit, (s) => save({ limit: s }))),
          row("circle-question-mark", t("Guess the"), null, segmented("Guess the", ASKS.map(([v, text]) => [v, t(text)]), o.ask, (v) => save({ ask: v })))),
        ...group(t("Songs"),
          row("list-music", t("Songs from"), null, segmented("Songs from", [["filters", t("Filters")], ["playlist", t("A playlist")]], o.source, (v) => save({ source: v }))),
          ...(o.source === "playlist" ? [row("list", t("Playlist"), null, playlistPick())] : [
          row("tag", t("Genre"), null, several("Genre", "genres", distinct(S.genreList))),
          row("languages", t("Language"), null, several("Language", "languages", distinct((x) => [x.language], codeName("language")))),
          row("flag", t("Country"), null, several("Country", "countries", distinct((x) => [x.country], codeName("country")))),
          row("disc-3", t("Albums not matched on MusicBrainz"), null, toggleSwitch(t("Albums not matched on MusicBrainz"), o.unmatched, (on) => save({ unmatched: on })))])),
        h("div", { class: "snd-game-foot" }, h("span", { class: "spacer" }),
          h("button", { type: "button", class: "btn primary", disabled: !n, onclick: begin }, icon("play"), " " + t("Start game"))))];
  }

  // ---------------------------------------------------------------- a round
  const ASKED = { title: "Title", artist: "Artist", album: "Album" };
  // Suggestions come from the whole library, so they never narrow the answer down to the songs in the game.
  const choices = () => distinct((x) => (o.ask === "artist" ? artistsOf(x) : o.ask === "album" ? [x.album] : [S.title(x)]));
  function answerField() {
    const all = choices().map(([v]) => v);
    const input = h("input", { type: "text", class: "input snd-game-input", autocomplete: "off", spellcheck: "false", "aria-label": t(ASKED[o.ask]), "aria-autocomplete": "list" });
    const list = h("div", { class: "snd-game-suggest", role: "listbox", hidden: true });
    let shown = [], lit = -1;
    const paint = () => {
      list.replaceChildren(...shown.map((v, i) => h("div", { role: "option", class: "snd-game-option", "aria-selected": String(i === lit),
        onpointerdown: (e) => { e.preventDefault(); input.value = v; list.hidden = true; answer(v); } }, v)));
      list.hidden = !shown.length;
    };
    input.addEventListener("input", () => {
      const words = fold(input.value).trim();
      shown = words.length < 2 ? [] : all.filter((v) => fold(v).includes(words)).sort((a, b) => fold(a).indexOf(words) - fold(b).indexOf(words) || a.length - b.length).slice(0, 6);
      lit = -1;
      paint();
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!shown.length) return;
        e.preventDefault();
        // Past either end the highlight goes back to the typed text.
        lit = e.key === "ArrowDown" ? (lit + 1 >= shown.length ? -1 : lit + 1) : (lit <= -1 ? shown.length - 1 : lit - 1);
        paint();
      } else if (e.key === "Enter") {
        e.preventDefault();
        const said = lit >= 0 ? shown[lit] : input.value.trim();
        if (said) answer(said);
      } else if (e.key === "Escape" && !list.hidden) { e.stopPropagation(); shown = []; paint(); }
    });
    input.addEventListener("blur", () => { list.hidden = true; });
    input.addEventListener("focus", () => { list.hidden = !shown.length; });
    requestAnimationFrame(() => input.focus());
    return [h("div", { class: "snd-game-field" }, input, list), input];
  }

  function round() {
    const r = game.rounds[game.at], answered = r.said !== null, x = r.song;
    const score = game.rounds.filter((q) => q.right).length;
    const head = h("p", { class: "snd-sub snd-game-head" }, t("Round %(at)s of %(all)s · %(score)s correct", { at: game.at + 1, all: game.rounds.length, score }),
      !answered && deadline ? h("span", { class: "snd-game-left", "data-game-left": true }, t("%(time)s left", { time: clock(left()) })) : null);
    const picture = answered ? h("div", { class: "snd-game-art" }, art(x, 400)) : h("div", { class: "snd-game-art snd-game-hidden" }, icon("music"));
    const bar = h("div", { class: "snd-game-bar" }, h("span", { "data-game-fill": true }));
    const replay = h("button", { type: "button", class: "btn", onclick: () => playClip(x, r.start) }, icon("rotate-ccw"), " " + t("Replay"));
    const out = [h("div", { class: "snd-game-round" }, head, picture, bar, h("p", { class: "snd-sub", "data-game-time": true }, clock(0) + " / " + clock(o.clip)))];
    const box = out[0];
    if (!answered) {
      const [field, input] = answerField();
      box.append(h("div", { class: "snd-game-actions" }, replay), h("label", { class: "snd-game-label" }, t(ASKED[o.ask])), field,
        h("div", { class: "snd-game-actions snd-game-wide" },
          h("button", { type: "button", class: "btn", onclick: () => answer("") }, t("Give up")), h("span", { class: "spacer" }),
          h("button", { type: "button", class: "btn primary", onclick: () => { if (input.value.trim()) answer(input.value.trim()); else input.focus(); } }, t("Guess"))));
    } else {
      const last = game.at + 1 >= game.rounds.length;
      const go = h("button", { type: "button", class: "btn primary", onclick: next }, t(last ? "See the score" : "Next"));
      box.append(h("div", { class: "snd-game-reveal" },
        h("span", { class: "cell-tag tag-" + (r.right ? "green" : r.said ? "red" : "gray") }, t(r.right ? "Correct" : r.said ? "Wrong" : r.late ? "Time's up" : "Given up")),
        h("strong", {}, S.title(x)), h("span", { class: "snd-sub" }, [artistsOf(x).join(", "), x.album].filter(Boolean).join(" · ")),
        r.said && !r.right ? h("span", { class: "snd-sub" }, t("You said: %(said)s", { said: r.said })) : null),
        h("div", { class: "snd-game-actions" }, replay, go));
      requestAnimationFrame(() => go.focus());
    }
    return out;
  }

  // ---------------------------------------------------------------- the score
  function result() {
    const right = game.rounds.filter((r) => r.right).length, songs = game.rounds.map((r) => r.song);
    const named = (kind, list) => list.map((c) => (S.codeName ? S.codeName(kind, c) : c)).join(", ");
    const from = o.source === "playlist" ? [(playlists().find(([v]) => v === o.playlist) || [, ""])[1]] : [o.genres.join(", "), named("language", o.languages), named("country", o.countries)];
    const settings = [...from, t("%(clip)s s from %(from)s to %(to)s", { clip: o.clip, from: clock(o.from), to: clock(o.to) }), o.limit ? t("%(time)s s to guess", { time: o.limit }) : ""].filter(Boolean).join(" · ");
    const rows = game.rounds.map((r, i) => h("div", { class: "snd-game-row", "data-path": r.song.path },
      h("button", { type: "button", class: "snd-game-play", title: t("Play %(song)s", { song: S.title(r.song) }), "aria-label": t("Play %(song)s", { song: S.title(r.song) }), onclick: () => S.play(songs, i) },
        h("span", { class: "snd-game-thumb" }, art(r.song, 96)), icon("play")),
      h("span", { class: "snd-game-names" }, h("span", {}, S.title(r.song)), h("span", { class: "snd-sub" }, [artistsOf(r.song).join(", "), r.song.album].filter(Boolean).join(" · "))),
      h("span", { class: "snd-sub snd-game-said" }, r.said ? "“" + r.said + "”" : t(r.late ? "Time's up" : "Given up")),
      h("span", { class: "cell-tag tag-" + (r.right ? "green" : "red") }, t(r.right ? "Correct" : "Wrong"))));
    return [h("p", { class: "snd-sub" }, t("Guess the song · %(what)s", { what: t(ASKED[o.ask]) })),
      h("div", { class: "snd-game-score" }, right + " / " + game.rounds.length), h("p", { class: "snd-sub" }, settings),
      h("div", { class: "snd-game-list" }, rows),
      h("div", { class: "snd-game-actions" }, h("button", { type: "button", class: "btn", onclick: () => { game = null; S.render(); } }, t("Change settings")),
        h("button", { type: "button", class: "btn primary", onclick: begin }, t("Play again")))];
  }

  views.game = () => {
    S.header("game");
    if (!S.library().tracks.length) return [empty("No music yet")];
    if (!game) return setup();
    return game.done ? result() : round();
  };
  if (/^#\/game/.test(location.hash) && S.library().tracks.length) S.render();
})();
