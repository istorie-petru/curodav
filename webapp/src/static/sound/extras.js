/* What the phone app has beyond browsing: playlists as a grid, their editing and rules, statistics, the sleep timer,
   the equaliser and even loudness, and Sound's own settings. Added to sound.js's views. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, views, tile, link, art, picture, tracksOf, toast, send, empty, many, audio, attempt } = S;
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

  // ---------------------------------------------------------------- playlists
  views.playlists = () => {
    const lib = S.library();
    // The page's search looks in the names.
    const fold = (x) => (x || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
    const named = (x) => !S.words() || fold(x.name).includes(fold(S.words()));
    // One button: a new playlist, or one brought in from another player.
    S.header("playlists", h("button", { type: "button", class: "icon-btn snd-round", title: window.t("New playlist"), "aria-label": "New playlist", "aria-haspopup": "true",
      onclick: (e) => S.openMenu(e.currentTarget, [["New playlist", () => S.playlistWindow()], ["Import a playlist (M3U)", () => S.importPlaylist()]]) }, icon("plus")));
    return [h("h1", {}, "Playlists"),
      h("div", { class: "snd-grid snd-playlists" },
        S.words() ? null : tile("#/liked", h("span", { class: "snd-art snd-heart-art" }, icon("heart")), "Liked Songs", many(S.pick(lib.tracks).filter((t) => t.favourite).length, "song")),
        lib.playlists.filter(named).map((p) => tile(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song") + (p.rules ? " · fills itself" : "")))),
      lib.collections.some((c) => c.key !== "favourites") ? h("h2", {}, "From your listening") : null,
      h("div", { class: "snd-grid" }, lib.collections.filter((c) => c.key !== "favourites" && named(c))
        .map((c) => tile(link("collection", c.key), S.mixArt(tracksOf(c.tracks), 300, c.name, c.key), c.name, many(c.tracks.length, "song"))))];
  };

  const ORDERS = [["recently_added", "Newest"], ["most_played", "Most played"], ["title", "Title"], ["year", "Year"], ["random", "Shuffled daily"]];
  // Rules the phone app or an earlier version may have set; this window does not offer them.
  const OTHER = { artist: (v) => "artist has " + v, favourite: () => "favourites only", min_plays: (v) => "played " + v + " times or more",
    added_days: (v) => "added in the last " + v + " days", limit: (v) => "at most " + v + " songs" };
  const sendPicture = async (uid, file) => {
    const body = new FormData();
    if (file) body.append("file", file);
    const resp = await fetch(playlistUrl(uid) + "/picture", { method: "POST", body });
    if (!resp.ok) throw new Error("The picture could not be saved");
  };
  // One window makes and changes every playlist. With `songs`, the new one is made holding them.
  S.playlistWindow = async (p, { songs, name, added } = {}) => {
    S.closeMenu();
    const rules = (p && p.rules) || {}, box = form("playlist-fields"), field = (key) => box.querySelector('[name="' + key + '"]');
    const allowed = await fetch("/sound/care/genres").then((r) => r.json()).then((x) => x.allowed).catch(() => []);
    field("name").value = p ? p.name : name || "";
    field("description").value = (p && p.description) || "";
    for (const key of ["year_from", "year_to"]) field(key).value = rules[key] ?? "";
    field("by_rules").checked = !!(p && p.rules);
    const genre = S.genreField(rules.genre || "", allowed, null, "Any genre");
    box.querySelector("[data-genre]").append(genre.el);
    let order = rules.order || "recently_added";
    const named = () => (ORDERS.find(([key]) => key === order) || ORDERS[0])[1];
    const orderButton = select(named(), () => ORDERS.map(([key, text]) => [text, () => { order = key; orderButton.querySelector("span").textContent = text; }, { checked: order === key }]));
    orderButton.setAttribute("aria-label", window.t("Order"));
    box.querySelector("[data-order]").append(orderButton);
    const others = Object.entries(OTHER).filter(([key]) => rules[key]).map(([key, say]) => say(rules[key]));
    box.querySelector("[data-other]").hidden = !others.length;
    box.querySelector("[data-other-text]").textContent = others.join(" · ");
    // A playlist keeps its kind; one made to hold given songs cannot fill itself.
    box.querySelector("[data-fills]").hidden = !!(p || songs);
    const upload = box.querySelector("[data-upload-input]");
    if (p && p.picture) {
      upload.setAttribute("data-upload-stored", "");
      upload.querySelector("[data-upload-value]").textContent = window.t("Current picture");
      upload.querySelector("[data-upload-clear]").hidden = false;
    }
    if (songs) box.querySelectorAll("[data-more]").forEach((el) => { el.hidden = true; });
    const filling = () => field("by_rules").checked;
    const show = () => { box.querySelectorAll("[data-rule]").forEach((el) => { el.hidden = !filling(); }); if (!filling()) box.querySelector("[data-other]").hidden = true; };
    field("by_rules").addEventListener("change", show);
    show();
    const ruled = () => {
      const made = { order };
      if (genre.value()) made.genre = genre.value();
      for (const key of ["year_from", "year_to"]) if (field(key).value) made[key] = Number(field(key).value);
      return made;
    };
    const state = () => JSON.stringify([field("name").value, field("description").value, field("picture").value, field("remove_picture").value, filling(), ruled()]);
    const start = state(), startRules = JSON.stringify(ruled());
    const w = S.win({ title: p ? "Edit playlist" : "New playlist", body: [box], dirty: () => state() !== start,
      primary: { label: p ? "Save" : "Create", work: async () => {
        const body = { name: field("name").value.trim(), description: field("description").value };
        if (!body.name) { toast("A playlist needs a name"); return false; }
        const uid = p ? p.uid : (await send("/sound/data/playlists", { name: body.name })).uid;
        if (songs) body.tracks = songs.map((t) => t.path);
        // The rules are written only when they changed, so renaming does not drop the others.
        if (filling() && (!p || JSON.stringify(ruled()) !== startRules)) body.rules = ruled();
        await send(playlistUrl(uid), body);
        const file = field("picture").files[0];
        if (file || field("remove_picture").value) await sendPicture(uid, file);
        await S.load();
        if (added) { added(body.name); S.render(); } else if (p || location.hash === link("playlist", uid)) S.render(); else location.hash = link("playlist", uid);
      } } });
    box.querySelectorAll('input[type="text"], input[type="number"]').forEach((input) => input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); w.go.click(); }
    }));
    field("name").focus();
  };
  S.editPlaylist = (p) => S.playlistWindow(p);
  // Playlists in and out as M3U (music_m3u.py): an export works in any player from the music folder's top; an import
  // takes a playlist file of any player and keeps the songs it finds in this music.
  S.exportPlaylist = (p) => {
    const a = h("a", { href: playlistUrl(p.uid) + "/m3u", download: "" });
    document.body.append(a);
    a.click();
    a.remove();
    toast("Saved. Put the file in your music folder's top so players find its songs.");
  };
  S.importPlaylist = () => {
    S.closeMenu();
    const input = h("input", { type: "file", accept: ".m3u,.m3u8,audio/x-mpegurl", hidden: true });
    input.addEventListener("change", async () => {
      const file = input.files[0];
      input.remove();
      if (!file) return;
      const body = new FormData();
      body.append("file", file);
      try {
        const resp = await fetch("/sound/data/playlists/import", { method: "POST", body });
        const got = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(got.detail || "The playlist could not be read");
        await S.load();
        location.hash = link("playlist", got.uid);
        const more = got.missing_count ? ", " + got.missing_count + " not in your music: " + got.missing.slice(0, 3).join("; ") + (got.missing_count > 3 ? "…" : "") : "";
        toast(got.name + ": " + many(got.found, "song") + " found" + more, got.missing_count ? { variant: "warning" } : undefined);
      } catch (e) { toast(e.message, { variant: "error" }); }
    });
    document.body.append(input);
    input.click();
  };
  // An address or link to "new" opens the window over the playlists.
  views.new = () => {
    setTimeout(() => { history.replaceState(null, "", "#/playlists"); S.render(); S.playlistWindow(); }, 0);
    return [];
  };
  document.addEventListener("click", (e) => { if (e.target.closest("[data-new-playlist]")) S.playlistWindow(); });

  // ---------------------------------------------------------------- made for you, on Home
  // Two clicks at most (István, 2026-12-12): a mix opens its page first, and Play there starts it.
  const today = () => Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 86400000);
  const daily = () => window.ccPicks.daily(S.library().tracks, today());
  views.made = () => {
    const lib = S.library();
    const made = [["Daily mix", "#/mix/daily", daily(), "daily"], ...lib.collections.map((c) => [c.name, link("collection", c.key), tracksOf(c.tracks), c.key])].filter((m) => m[2].length);
    if (!made.length) return [];
    return [h("div", { class: "snd-section" }, h("h2", {}, "Made for you")), h("div", { class: "snd-row" }, made.map(([name, href, list, key]) => tile(href, S.mixArt(list, 300, name, key), name, many(list.length, "song"))))];
  };
  S.daily = daily;
  views.mix = () => {
    const list = daily();
    if (!list.length) return [empty("Nothing here yet")];
    const shown = S.pick(list);
    return [S.hero(S.mixArt(list, 600, "Daily mix", "daily"), "Made for you", h("h1", {}, "Daily mix"), many(shown.length, "song")), S.playActions(shown), shown.length ? S.songs(shown) : empty("Nothing matches the search and filters")];
  };

  // ---------------------------------------------------------------- statistics
  let range = "month", figures = null;
  const spent = (s) => (!s ? "0 min" : s < 60 ? "under a minute" : s < 3600 ? Math.floor(s / 60) + " min" : Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min");
  const top = (name, rows) => rows.length ? h("section", { class: "snd-ranked" }, h("h2", {}, name), rows.map(([label, plays, path]) => {
    // A song's row has the song's menu, by button and right click.
    const song = path && S.byPath().get(path);
    const line = h("div", { class: "snd-rank" }, h("span", {}, label), h("span", { class: "snd-rank-end" }, h("span", { class: "snd-sub" }, String(plays)),
      song ? S.iconButton("More", "more", (e) => S.songMenu(e.currentTarget, song)) : null));
    if (song) line.addEventListener("contextmenu", (e) => { e.preventDefault(); S.songMenu(line, song, null, { x: e.clientX, y: e.clientY }); });
    line.style.setProperty("--share", plays / rows[0][1]);
    return line;
  })) : null;
  views.stats = () => {
    S.header("stats:" + range, h("div", { class: "segmented snd-periods", role: "group", "aria-label": "Time" }, [["week", "Week"], ["month", "Month"], ["year", "Year"], ["all", "All time"]]
      .map(([key, name]) => h("button", { type: "button", class: "seg-btn" + (range === key ? " active" : ""), "aria-pressed": String(range === key), onclick: () => { range = key; S.render(); } }, name))));
    const body = h("div", {}, empty("Counting…"));
    const draw = (f) => body.replaceChildren(...[
      h("div", { class: "snd-figures" }, [[spent(f.seconds), "listened"], [f.plays, "songs played"], [f.days, "days with music"]]
        .map(([value, name]) => h("div", { class: "snd-figure" }, h("strong", {}, String(value)), h("span", { class: "snd-sub" }, name)))),
      f.plays ? top("Top songs", f.songs.map((x) => [x.title || x.path, x.plays, x.path])) : empty("Nothing was played in this time"),
      top("Top artists", f.artists.map((x) => [x.artist, x.plays])), top("Top albums", f.albums.map((x) => [x.album, x.plays]))].filter(Boolean));
    const known = figures && figures.range === range ? JSON.stringify(figures.found) : "";
    if (known) draw(figures.found);
    const mine = range;
    fetch("/sound/data/stats?range=" + mine).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((found) => { figures = { range: mine, found }; if (mine === range && JSON.stringify(found) !== known) draw(found); })
      .catch(() => body.replaceChildren(empty("The figures could not be loaded")));
    return [h("h1", {}, "Statistics"), body];
  };

  // ---------------------------------------------------------------- sleep timer
  let stopAt = 0, afterSong = false, finishSong = read("cc-sound-finish", true), clockId = 0;
  const sleeping = () => stopAt > Date.now() || afterSong;
  const paintSleep = () => document.querySelectorAll('[data-do="sleep"]').forEach((b) => {
    b.setAttribute("aria-pressed", String(sleeping()));
    b.title = afterSong ? window.t("Stops after this song") : stopAt ? "Stops in " + Math.ceil((stopAt - Date.now()) / 60000) + " min" : "Sleep timer";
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
    toast(minutes === -1 ? window.t("Stops after this song") : minutes ? window.tn("Stops in %(num)s minute", "Stops in %(num)s minutes", minutes) : window.t("Sleep timer off"));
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
  function equaliser() {
    const sliders = h("div", { class: "snd-bands" }, BANDS.map((f, i) => {
      const value = h("span", { class: "snd-sub" }), name = f >= 1000 ? f / 1000 + "k" : String(f);
      const input = h("input", { type: "range", min: -12, max: 12, step: 1, "aria-label": name + " hertz" });
      input.value = sound.bands[i];
      const paint = () => { value.textContent = (sound.bands[i] > 0 ? "+" : "") + sound.bands[i]; };
      input.addEventListener("input", () => { sound.bands[i] = Number(input.value); sound.eq = true; paint(); store(); onRow.querySelector("input").checked = true; presetRow.querySelector(".snd-select span").textContent = window.t("Your own"); });
      paint();
      return h("label", { class: "snd-band" }, value, input, h("span", { class: "snd-sub" }, name));
    }));
    const onRow = toggleSwitch("Equaliser", sound.eq, (on) => { sound.eq = on; store(); }, "Shapes the sound in this browser", "sliders-horizontal");
    const preset = Object.entries(PRESETS).find(([, bands]) => bands.every((v, i) => v === sound.bands[i]));
    const presetRow = row("list-music", "Preset", "", select(preset ? preset[0] : "Your own", () => Object.entries(PRESETS).map(([name, bands]) =>
      [name, () => { sound.bands = bands.slice(); sound.eq = name !== "Flat" || sound.eq; store(); S.render(); }, { checked: bands.every((v, i) => v === sound.bands[i]) }])));
    return group("Equaliser", onRow, presetRow, sliders);
  }
  // The genre list (István, 2026-12-13): one name per line; songs keep the genre they have when it leaves the list.
  async function genreWindow() {
    let found;
    try { found = await fetch("/sound/data/genres").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }); }
    catch (e) { toast("The genres could not be read", { variant: "error" }); return; }
    const text = h("textarea", { name: "genres", rows: 14, spellcheck: "false", "aria-label": "Genres, one per line" });
    text.value = found.genres.join("\n");
    const before = text.value;
    const names = () => text.value.split("\n").map((n) => n.trim()).filter(Boolean);
    const count = h("p", { class: "snd-sub", role: "status" });
    const recount = () => { count.textContent = many(new Set(names()).size, "genre"); };
    text.addEventListener("input", recount);
    recount();
    const reset = h("button", { type: "button", class: "btn ghost", onclick: () => { text.value = found.built_in.join("\n"); recount(); } }, "Use the built-in list");
    S.win({ title: "Genres", dirty: () => text.value !== before,
      body: [h("label", { class: "field is-wide" }, h("span", {}, "Genres, one per line"), text), count],
      secondary: [reset],
      primary: { label: "Done", icon: "check", work: async () => {
        if (!names().length) { toast("Keep at least one genre"); return false; }
        const got = await send("/sound/data/genres", { genres: names() });
        toast(window.t("%(what)s in the list", { what: many(got.genres.length, "genre") }));
      } } });
    text.focus();
  }
  // What the server keeps (address, music folder, lyrics online, songs recognised by sound) is set in Curodav, Settings > Web apps > Sound
  // (2026-12-13); this view keeps what belongs to this browser.
  views.settings = () => {
    const appearance = group("Appearance",
      row("palette", "Theme and mode", "Set once in Curodav, the same in every app", h("a", { class: "btn", href: "/settings/appearance" }, "Change in Curodav")),
      linkRow("settings", "Sound in Curodav's settings", "Address, music folder, lyrics online, songs recognised by sound", "/settings/web-apps/sound"),
      // Kept on the server, so the phone follows it too (István, 2026-12-17). Turning it over also resets the lyrics' own switch.
      toggleSwitch("Latin letters", S.library().letters !== false, (on) => attempt(async () => {
        await send("/sound/data/letters", { on });
        await S.load();
        S.lyricsLatinReset();
        S.render();
      }, "The setting could not be saved"), "Japanese, Korean, Chinese and Cyrillic titles, names and lyrics in Latin letters, here and on the phone", "languages"));
    return [h("h1", {}, "Settings"), h("div", { class: "snd-settings settings-stack" }, ...appearance,
      ...group("Playing", toggleSwitch("Even loudness", sound.loudness, (on) => { sound.loudness = on; store(); loudnessOf(S.current()); }, "Turns loud tracks down, when the files carry ReplayGain", "volume-2")),
      ...equaliser(),
      ...group("Library",
        linkRow("sparkles", "Library care", "Duplicates, genres, artists, lyrics, file names", "#/care"),
        linkRow("tags", "Genres", "The list songs pick their genre from", null, genreWindow),
        linkRow("bar-chart", "Statistics", "What you listened to", "#/stats"),
        linkRow("rotate-cw", "Refresh the music list", many(S.library().tracks.length, "song") + " in your music", null,
          () => attempt(async () => { await S.load(); S.render(); toast(window.t("%(what)s in your music", { what: many(S.library().tracks.length, "song") })); }, "The music could not be read"))))];
  };
  if (/^#\/(settings|stats|playlists)/.test(location.hash) && S.library().tracks.length) S.render();
})();
