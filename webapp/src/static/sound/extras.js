/* What the phone app has beyond browsing: playlists as a grid, their editing and rules, statistics, the sleep timer,
   the equaliser and even loudness, and Sound's own settings. Added to sound.js's views. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, views, chip, tile, link, art, picture, tracksOf, toast, send, empty, many, audio, attempt } = S;
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (e) { return fallback; } };
  const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage blocked */ } };
  // Rows as in Curodav's Settings: a heading, then a card of rows with an icon badge, a label and its control.
  const badge = (name) => h("span", { class: "settings-row-badge", "aria-hidden": "true" }, icon(name));
  const label = (text, hint) => h("span", { class: "settings-field-label" }, text, hint ? h("span", { class: "settings-field-hint" }, hint) : null);
  const row = (name, text, hint, ...controls) => h("div", { class: "settings-field-row" }, badge(name), label(text, hint), h("span", { class: "spacer" }), ...controls);
  const linkRow = (name, text, hint, href, onclick) => h(href ? "a" : "button", { class: "settings-field-row settings-link-row", href, type: href ? false : "button", onclick },
    badge(name), label(text, hint), h("span", { class: "spacer" }), icon("chevron-right"));
  const group = (title, ...rows) => [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, title)), h("div", { class: "card" }, ...rows)];
  // A value picked from a menu, shown on a button as Curodav's pickers are.
  const select = (current, entries) => h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", onclick: (e) => S.openMenu(e.currentTarget, entries()) }, h("span", {}, current), icon("chevron-down"));
  S.look = { badge, label, row, linkRow, group, select };
  const toggleSwitch = (text, on, changed, hint, name) => {
    const node = document.getElementById("switch").content.firstElementChild.cloneNode(true), input = node.querySelector("input");
    input.checked = on;
    input.setAttribute("aria-label", text);
    input.addEventListener("change", () => changed(input.checked, input));
    return row(name || "sliders-horizontal", text, hint, node);
  };
  const form = (id) => document.getElementById(id).content.firstElementChild.cloneNode(true);
  const playlistUrl = (uid) => "/sound/data/playlists/" + encodeURIComponent(uid);
  const showForm = (el, ...title) => {
    const view = document.getElementById("view");
    view.replaceChildren(...title, el);
    view.scrollTop = 0;
    el.querySelector("[data-form-cancel]").addEventListener("click", S.render);
    el.elements.name.focus();
  };

  // ---------------------------------------------------------------- playlists
  views.playlists = () => {
    const lib = S.library();
    return [h("div", { class: "snd-page-head" }, h("h1", {}, "Playlists"),
        h("a", { class: "btn primary", href: "#/new" }, icon("plus"), " New playlist")),
      h("div", { class: "snd-grid snd-playlists" },
        tile("#/liked", h("span", { class: "snd-art snd-heart-art" }, icon("heart")), "Liked Songs", many(lib.tracks.filter((t) => t.favourite).length, "song")),
        lib.playlists.map((p) => tile(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song") + (p.rules ? " · fills itself" : "")))),
      lib.collections.some((c) => c.key !== "favourites") ? h("h2", {}, "From your listening") : null,
      h("div", { class: "snd-grid" }, lib.collections.filter((c) => c.key !== "favourites")
        .map((c) => tile(link("collection", c.key), art(tracksOf(c.tracks)[0], 300), c.name, many(c.tracks.length, "song"))))];
  };

  const ORDERS = [["recently_added", "Newest"], ["most_played", "Most played"], ["title", "Title"], ["year", "Year"], ["random", "Shuffled daily"]];
  function rulesForm(p) {
    const el = form("playlist-rules"), rules = (p && p.rules) || {}, box = el.querySelector("[data-order]");
    let order = rules.order || "recently_added";
    const paint = () => box.replaceChildren(...ORDERS.map(([key, name]) => chip(name, order === key, () => { order = key; paint(); })));
    paint();
    el.elements.name.value = p ? p.name : "";
    for (const field of ["artist", "genre", "year_from", "year_to", "min_plays", "added_days", "limit"]) el.elements[field].value = rules[field] ?? "";
    el.elements.favourite.checked = !!rules.favourite;
    el.addEventListener("submit", (e) => {
      e.preventDefault();
      const made = { order };
      for (const field of ["artist", "genre"]) if (el.elements[field].value.trim()) made[field] = el.elements[field].value.trim();
      for (const field of ["year_from", "year_to", "min_plays", "added_days", "limit"]) if (el.elements[field].value) made[field] = Number(el.elements[field].value);
      if (el.elements.favourite.checked) made.favourite = true;
      attempt(async () => {
        const name = el.elements.name.value;
        const uid = p ? p.uid : (await send("/sound/data/playlists", { name })).uid;
        await send(playlistUrl(uid), { name, rules: made });
        await S.load();
        if (location.hash === link("playlist", uid)) S.render(); else location.hash = link("playlist", uid);
      }, "The playlist could not be saved");
    });
    return el;
  }
  function editForm(p) {
    const el = form("edit-playlist"), remove = el.querySelector("[data-picture-remove]");
    el.elements.name.value = p.name;
    el.elements.description.value = p.description || "";
    remove.hidden = !p.picture;
    const sendPicture = async (file) => {
      const body = new FormData();
      if (file) body.append("file", file);
      const resp = await fetch(playlistUrl(p.uid) + "/picture", { method: "POST", body });
      if (!resp.ok) throw new Error(resp.status);
    };
    const done = async () => { await S.load(); S.render(); };
    remove.addEventListener("click", () => attempt(async () => { await sendPicture(null); await done(); }, "The picture could not be removed"));
    el.addEventListener("submit", (e) => {
      e.preventDefault();
      attempt(async () => {
        await send(playlistUrl(p.uid), { name: el.elements.name.value, description: el.elements.description.value });
        if (el.elements.picture.files[0]) await sendPicture(el.elements.picture.files[0]);
        await done();
      }, "The playlist could not be saved");
    });
    return el;
  }
  S.editPlaylist = (p, naming) => {
    if (p.rules && !naming) showForm(rulesForm(p), h("h2", {}, "Rules of " + p.name));
    else showForm(editForm(p), h("h2", {}, "Edit playlist"));
  };
  const plainNew = views.new;
  views.new = () => [...plainNew(), h("h2", {}, "Or fill it by rules"),
    h("button", { type: "button", class: "btn", onclick: () => showForm(rulesForm(null), h("h2", {}, "Smart playlist")) }, icon("sparkles"), " Choose the rules")];

  // ---------------------------------------------------------------- made for you, on Home
  views.made = () => {
    const lib = S.library(), day = Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 86400000);
    const made = [["Daily mix", window.ccPicks.daily(lib.tracks, day)], ...lib.collections.map((c) => [c.name, tracksOf(c.tracks)])].filter((m) => m[1].length);
    if (!made.length) return [];
    return [h("h2", {}, "Made for you"), h("div", { class: "snd-row" }, made.map(([name, list]) =>
      Object.assign(h("button", { type: "button", class: "snd-tile snd-made", title: "Play " + name, onclick: () => S.play(list, 0, false) }, art(list[0], 300), h("span", {}, name), h("span", { class: "snd-sub" }, many(list.length, "song"))),
        { ccTracks: list })))];
  };

  // ---------------------------------------------------------------- statistics
  let range = "month", figures = null;
  const spent = (s) => (!s ? "0 min" : s < 60 ? "under a minute" : s < 3600 ? Math.floor(s / 60) + " min" : Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min");
  const top = (name, rows) => rows.length ? h("section", { class: "snd-ranked" }, h("h2", {}, name), rows.map(([label, plays]) => {
    const line = h("div", { class: "snd-rank" }, h("span", {}, label), h("span", { class: "snd-sub" }, String(plays)));
    line.style.setProperty("--share", plays / rows[0][1]);
    return line;
  })) : null;
  views.stats = () => {
    const periods = h("div", { class: "snd-chips" }, [["week", "Week"], ["month", "Month"], ["year", "Year"], ["all", "All time"]]
      .map(([key, name]) => chip(name, range === key, () => { range = key; S.render(); })));
    const body = h("div", {}, empty("Counting…"));
    const draw = (f) => body.replaceChildren(...[
      h("div", { class: "snd-figures" }, [[spent(f.seconds), "listened"], [f.plays, "songs played"], [f.days, "days with music"]]
        .map(([value, name]) => h("div", { class: "snd-figure" }, h("strong", {}, String(value)), h("span", { class: "snd-sub" }, name)))),
      f.plays ? top("Top songs", f.songs.map((x) => [x.title || x.path, x.plays])) : empty("Nothing was played in this time"),
      top("Top artists", f.artists.map((x) => [x.artist, x.plays])), top("Top albums", f.albums.map((x) => [x.album, x.plays]))].filter(Boolean));
    if (figures && figures.range === range) draw(figures.found);
    const mine = range;
    fetch("/sound/data/stats?range=" + mine).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((found) => { figures = { range: mine, found }; if (mine === range) draw(found); })
      .catch(() => body.replaceChildren(empty("The figures could not be loaded")));
    return [h("h1", {}, "Statistics"), periods, body];
  };

  // ---------------------------------------------------------------- sleep timer
  let stopAt = 0, afterSong = false, finishSong = read("cc-sound-finish", true), clockId = 0;
  const sleeping = () => stopAt > Date.now() || afterSong;
  const paintSleep = () => document.querySelectorAll('[data-do="sleep"]').forEach((b) => {
    b.setAttribute("aria-pressed", String(sleeping()));
    b.title = afterSong ? "Stops after this song" : stopAt ? "Stops in " + Math.ceil((stopAt - Date.now()) / 60000) + " min" : "Sleep timer";
  });
  function sleep(minutes) {
    clearInterval(clockId);
    afterSong = minutes === -1;
    stopAt = minutes > 0 ? Date.now() + minutes * 60000 : 0;
    if (stopAt) clockId = setInterval(() => {
      if (Date.now() >= stopAt) {
        clearInterval(clockId);
        stopAt = 0;
        if (finishSong && !audio.paused) afterSong = true; else audio.pause();
      }
      paintSleep();
    }, 1000);
    paintSleep();
    toast(minutes === -1 ? "Stops after this song" : minutes ? "Stops in " + minutes + " minutes" : "Sleep timer off");
  }
  S.stopAfter = () => { if (!afterSong) return false; afterSong = false; paintSleep(); return true; };
  document.addEventListener("click", (e) => {
    const b = e.target.closest('[data-do="sleep"]');
    if (!b) return;
    S.openMenu(b, [...(sleeping() ? [["Turn off", () => sleep(0)]] : []), ["15 minutes", () => sleep(15)], ["30 minutes", () => sleep(30)], ["45 minutes", () => sleep(45)],
      ["1 hour", () => sleep(60)], ["2 hours", () => sleep(120)], ["End of this song", () => sleep(-1)],
      null, ["Finish the last song", () => { finishSong = !finishSong; keep("cc-sound-finish", finishSong); }, { checked: finishSong }]],
      b.closest("#full") || undefined);
  });

  // ---------------------------------------------------------------- equaliser and even loudness
  const BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000], FLAT = BANDS.map(() => 0);
  const PRESETS = { Flat: FLAT, Bass: [6, 5, 4, 2, 0, 0, 0, 0, 0, 0], Treble: [0, 0, 0, 0, 0, 1, 2, 4, 5, 6], Voice: [-3, -2, -1, 1, 3, 4, 3, 2, 0, -1],
    Rock: [4, 3, 2, 0, -1, 0, 2, 3, 4, 4], Classical: [3, 2, 1, 0, 0, 0, -1, 1, 2, 3], Soft: [0, 0, 0, 0, 0, -1, -2, -3, -4, -5] };
  const sound = Object.assign({ eq: false, bands: FLAT.slice(), loudness: false }, read("cc-sound-eq", {}));
  let graph = null, gain = null, known = {};
  // The sound is routed through filters only once something asks for it, so plain playing stays the browser's own.
  function build() {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (graph || !Context || !(sound.eq || sound.loudness)) return;
    const context = new Context(), level = context.createGain();
    const filters = BANDS.map((f) => Object.assign(context.createBiquadFilter(), { type: "peaking" }));
    filters.forEach((node, i) => { node.frequency.value = BANDS[i]; node.Q.value = 1.41; });
    [level, ...filters, context.destination].reduce((from, to) => { from.connect(to); return to; }, context.createMediaElementSource(audio));
    graph = { context, level, filters };
  }
  function tune() {
    build();
    if (!graph) return;
    const bands = sound.eq ? sound.bands : FLAT;
    graph.filters.forEach((node, i) => { node.gain.value = bands[i] || 0; });
    // Boosted bands are made room for, so loud passages do not clip.
    const room = -Math.max(0, ...bands) / 2, even = sound.loudness && gain != null ? Math.min(0, gain) : 0;
    graph.level.gain.value = Math.pow(10, (room + even) / 20);
    if (graph.context.state === "suspended" && !audio.paused) graph.context.resume();
  }
  async function loudnessOf(track) {
    gain = null;
    if (sound.loudness && track) {
      if (!(track.id in known)) known[track.id] = await fetch("/sound/data/gain/" + track.id).then((r) => r.json()).then((x) => x.gain).catch(() => null);
      if (S.current() && S.current().id !== track.id) return;
      gain = known[track.id];
    }
    tune();
  }
  document.addEventListener("snd:track", (e) => loudnessOf(e.detail));
  audio.addEventListener("play", tune);
  const store = () => { keep("cc-sound-eq", sound); tune(); };

  // ---------------------------------------------------------------- settings
  let online = null;
  function equaliser() {
    const sliders = h("div", { class: "snd-bands" }, BANDS.map((f, i) => {
      const value = h("span", { class: "snd-sub" }), name = f >= 1000 ? f / 1000 + "k" : String(f);
      const input = h("input", { type: "range", min: -12, max: 12, step: 1, "aria-label": name + " hertz" });
      input.value = sound.bands[i];
      const paint = () => { value.textContent = (sound.bands[i] > 0 ? "+" : "") + sound.bands[i]; };
      input.addEventListener("input", () => { sound.bands[i] = Number(input.value); sound.eq = true; paint(); store(); onRow.querySelector("input").checked = true; presetRow.querySelector(".snd-select span").textContent = "Your own"; });
      paint();
      return h("label", { class: "snd-band" }, value, input, h("span", { class: "snd-sub" }, name));
    }));
    const onRow = toggleSwitch("Equaliser", sound.eq, (on) => { sound.eq = on; store(); }, "Shapes the sound in this browser", "sliders-horizontal");
    const preset = Object.entries(PRESETS).find(([, bands]) => bands.every((v, i) => v === sound.bands[i]));
    const presetRow = row("list-music", "Preset", "", select(preset ? preset[0] : "Your own", () => Object.entries(PRESETS).map(([name, bands]) =>
      [name, () => { sound.bands = bands.slice(); sound.eq = name !== "Flat" || sound.eq; store(); S.render(); }, { checked: bands.every((v, i) => v === sound.bands[i]) }])));
    return group("Equaliser", onRow, presetRow, sliders);
  }
  views.settings = () => {
    const themes = window.ccSoundTheme, choose = (key, value) => () => { themes.set(key, value); S.render(); };
    const all = [{ key: "", name: "As Curodav is set", accent: "" }, ...themes.themes], modes = [["", "Automatic"], ["light", "Light"], ["dark", "Dark"]];
    const appearance = group("Appearance",
      row("palette", "Theme", "Kept in this browser", select((all.find((t) => t.key === themes.picked()) || all[0]).name,
        () => all.map((t) => [t.name, choose("cc-sound-theme", t.key), { checked: themes.picked() === t.key, dot: t.accent }]))),
      row("sun-moon", "Mode", "Follows your system by default", select((modes.find((m) => m[0] === themes.mode()) || modes[0])[1],
        () => modes.map(([key, name]) => [name, choose("cc-sound-mode", key), { checked: themes.mode() === key, icon: key === "light" ? "sun" : key === "dark" ? "moon" : "monitor" }]))));
    const lyricsRow = toggleSwitch("Look for lyrics online", !!online, (on, input) => attempt(async () => {
      online = (await send("/sound/data/lyrics-online", { on })).online;
      input.checked = online;
    }, "The setting could not be saved"), "The server asks LRCLIB, sending a song's artist, title, album and length.", "mic");
    if (online === null) fetch("/sound/data/lyrics-online").then((r) => r.json()).then((x) => { online = x.online; lyricsRow.querySelector("input").checked = online; }).catch(() => {});
    return [h("h1", {}, "Settings"), h("div", { class: "snd-settings settings-stack" }, ...appearance,
      ...group("Playing", toggleSwitch("Even loudness", sound.loudness, (on) => { sound.loudness = on; store(); loudnessOf(S.current()); }, "Turns loud tracks down, when the files carry ReplayGain", "volume-2"), lyricsRow),
      ...equaliser(),
      ...group("Library",
        linkRow("sparkles", "Library care", "Duplicates, genres, artists, lyrics, file names", "#/care"),
        linkRow("bar-chart", "Statistics", "What you listened to", "#/stats"),
        linkRow("rotate-cw", "Refresh the music list", many(S.library().tracks.length, "song") + " in your music", null,
          () => attempt(async () => { await S.load(); S.render(); toast(many(S.library().tracks.length, "song") + " in your music"); }, "The music could not be read"))))];
  };
  if (/^#\/(settings|stats|playlists)/.test(location.hash) && S.library().tracks.length) S.render();
})();
