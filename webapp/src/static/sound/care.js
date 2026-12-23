/* Library care, built from Curodav's own parts: tables with tick boxes and a bulk bar, right-click and ⋮ menus,
   rename in place, windows for longer work, and an Undo on every change. Its tabs, action and rules sit in Sound's
   top bar, whose search field filters the table shown. "Review" collects what is proposed. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, views, toast, empty, many, clock } = S;
  const SECTIONS = { "": ["Review", "eye"], genres: ["Genres", "tags"], artists: ["Artists", "user"], albums: ["Albums", "disc-3"], songs: ["Songs", "music"], lyrics: ["Lyrics", "mic"],
    origins: ["Country and language", "globe"],
    duplicates: ["Duplicates", "copy"], names: ["File names", "folder-tree"], changes: ["History", "rotate-ccw"] };
  const TABS = [["Review", [""]], ["Tags", ["genres", "artists", "albums", "songs", "lyrics", "origins"]], ["Files", ["duplicates", "names"]], ["History", ["changes"]]];
  const q = (s) => "“" + s + "”";

  // `ask` reads with a call of the API, `change` changes something with one; operations are named in static/api/curodav-api.js.
  async function change(operation, body, params) {
    const got = await S.api.call(operation, params, body);
    forget();  // what was kept may be wrong now
    return got;
  }
  // The lists behind the views are kept (in memory and the browser's Cache API), so a view opens at once with what it
  // showed last and is drawn again only when the server's answer differs (István, 2026-12-13). Any change forgets them.
  const KEPT = new Set(["Duplicates", "Genres", "Artists", "Lyrics", "Albums", "Loose", "Names", "Changes", "WrongMatches", "Origins"].map((x) => "musicCare" + x)), BOX = "cc-sound-care";
  const kept = new Map();  // address -> { data, fresh }
  let generation = 0, redrawSoon = 0;
  const box = () => (window.caches ? caches.open(BOX) : Promise.reject(new Error("no cache")));
  function forget() {
    generation++;
    kept.clear();
    if (window.caches) caches.delete(BOX).catch(() => {});
  }
  const stale = () => kept.forEach((k) => { k.fresh = false; });
  async function ask(operation, params) {
    if (!KEPT.has(operation)) return S.api.call(operation, params);
    const mine = generation, url = "/" + operation + (params ? "?" + new URLSearchParams(params) : "");
    let have = kept.get(url);
    if (have && have.fresh) return have.data;
    if (!have) {
      try {
        const copy = await (await box()).match(url);
        if (copy && mine === generation) { have = { data: await copy.json(), fresh: false }; kept.set(url, have); }
      } catch (e) { /* nothing kept */ }
    }
    const network = S.api.call(operation, params).then((data) => {
      if (mine !== generation) return data;
      const before = kept.get(url);
      kept.set(url, { data, fresh: true });
      box().then((b) => b.put(url, new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } }))).catch(() => {});
      if (before && JSON.stringify(before.data) !== JSON.stringify(data)) {
        clearTimeout(redrawSoon);
        redrawSoon = setTimeout(() => { const key = shownKey(); if (key !== null && pages.has(key)) draw(key, pages.get(key)).catch(() => {}); }, 50);
      }
      return data;
    });
    if (have) { network.catch(() => {}); return have.data; }
    return network;
  }
  const failed = (e) => toast(e.message, { variant: "error" });
  const confirm = (message, label, work) => cd.confirm(message, { confirmLabel: label }).then((yes) => yes && work().catch(failed));
  // One request that may change many files: its count is read from the server while it runs.
  async function changing(heading, request) {
    const p = S.progress(heading);
    const poll = setInterval(() => ask("musicCareJob").then((j) => { if (j.edit.running) p.set(j.edit.done, j.edit.total); }).catch(() => {}), 700);
    try { return await request(); } finally { clearInterval(poll); p.end(); }
  }
  const btn = (label, name, work, cls) => h("button", { type: "button", class: cls || "btn", onclick: async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    try { await work(b); } catch (error) { failed(error); } finally { b.disabled = false; }
  } }, name ? icon(name) : null, " " + label);
  const spacer = () => h("span", { class: "spacer" });
  const hint = (text) => h("p", { class: "snd-care-hint" }, text);
  const pill = (label, color) => h("span", { class: "cell-tag tag-" + color }, label);
  // A labelled one-line field; Enter runs `enter`.
  function textField(label, value, enter) {
    const input = h("input", { type: "text", "aria-label": label, autocomplete: "off", spellcheck: "false" });
    input.value = value || "";
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); e.stopPropagation(); enter(); } });
    return { input, value: () => input.value.trim(), el: h("label", { class: "field" }, h("span", {}, label), input) };
  }
  // Said when the words had to be stripped of marks to find anything.
  const instead = (got, any) => (got.instead && any ? hint("Nothing for " + q(got.asked) + "; showing results for " + q(got.instead) + ".") : null);
  // After the files changed: read the music again, draw what changed, and offer to put it back.
  async function redraw() {
    outdated();
    await S.load();
    S.render();
  }
  const newest = () => ask("musicCareChanges").then((x) => x.changes[0]).catch(() => undefined);
  // Undo is offered for the newest change, unless that is still `before`: then this work wrote nothing of its own.
  async function applied(message, before) {
    await redraw();
    const last = await newest();
    toast(message, last && last.undo && last.batch !== before ? { actionLabel: "Undo", onAction: () => undo(last.batch) } : {});
  }
  async function undo(batch) {
    try {
      const got = await changing("Putting files back", () => change("musicCareUndo", undefined, { batch }));
      await redraw();
      toast(window.t("%(what)s put back", { what: many(got.undone, "file") }) + (got.failed ? ", " + window.t("%(n)s could not be", { n: got.failed }) : ""));
    } catch (e) { failed(e); }
  }

  // ---------------------------------------------------------------- a window, as Curodav's
  // Sound's windows are Curodav's shared window (cd.window): same overlay, close button, phone sheet, Escape and Tab.
  function win({ title, body, primary, secondary = [], size, onClose, dirty, kind = "action", menu, done }) {
    const keys = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && go) { e.preventDefault(); go.click(); } };
    const left = () => close(true);
    let working = false; // while its button's work runs, which may lead to another page: nothing is thrown away then
    const m = cd.window({ title, kind, size, menu, overlayClass: "snd-care-window",
      // Typed changes are not thrown away without asking.
      canClose: dirty ? () => working || !dirty() || cd.confirm("Discard your changes?", { confirmLabel: window.t("Discard") }) : null,
      onClose: () => { m.dialog.removeEventListener("keydown", keys); window.removeEventListener("hashchange", left); if (onClose) onClose(); } });
    const close = (sure) => m.close(sure === true);
    const go = primary ? h("button", { type: "button", class: "btn primary", onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = working = true;
      try { if ((await primary.work()) !== false) close(true); } catch (error) { failed(error); } finally { b.disabled = working = false; }
    } }, done ? null : icon(primary.icon || "check"), (done ? "" : " ") + primary.label) : null;
    const split = go && primary.more ? h("div", { class: "btn-split" }, go, h("div", { class: "action-menu btn-split-more" },
      h("button", { type: "button", class: "action-menu-trigger btn primary btn-split-trigger", "aria-label": "More actions", "aria-haspopup": "true",
        onclick: (e) => { e.stopPropagation(); S.openMenu(e.currentTarget, primary.more); } }, icon("chevron-down")))) : go;
    if (split !== go) go.classList.add("btn-split-main");
    m.body.append(...body.filter(Boolean));
    // `done`: the window edits something that exists, so Done saves and X leaves (asking first when something was typed).
    m.footer.append(primary && !done ? h("button", { type: "button", class: "btn ghost", onclick: () => close() }, "Cancel") : "", ...secondary, spacer(), primary ? "" : h("button", { type: "button", class: "btn primary modal-done", onclick: () => close() }, "Done"));
    if (split) m.footer.append(split);
    m.dialog.addEventListener("keydown", keys);
    window.addEventListener("hashchange", left);
    return { close, body: m.body, go };
  }
  // A Find window's two sides: what to search for, and what it found.
  const searching = (fields, ...rest) => h("div", { class: "find-cols" }, h("div", { class: "find-side" }, ...fields, h("div", { class: "find-side-go" }, ...rest.slice(0, -1).filter(Boolean))), rest[rest.length - 1]);
  function prompt(title, label, value, ok) {
    return new Promise((resolve) => {
      const field = h("input", { type: "text", "aria-label": label, autocomplete: "off" });
      field.value = value || "";
      let answer = null;
      const w = win({ title, body: [h("label", { class: "field" }, h("span", {}, label), field)],
        primary: { label: ok, work: () => { answer = field.value.trim(); if (!answer) { toast("Type a name"); return false; } } },
        onClose: () => resolve(answer) });
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") w.go.click(); });
      field.focus();
      field.select();
    });
  }

  // ---------------------------------------------------------------- genres come from the list only
  // A song takes up to three genres (`max` 3): each pick in the menu adds or takes away one, shown as "Rock, Pop"; the value is
  // "Rock; Pop", as the server keeps it. With `max` 1 (playlist rules, merging) a pick replaces the one there.
  function genreField(current, genres, onPick, none = "No genre", max = 1) {
    if (max > 1) return genresField(current, genres, onPick, none, max);
    let value = current;
    const text = h("span", {}, value || none);
    const button = h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", "aria-label": "Genre", onclick: () => {
      const names = ["", ...genres, ...(value && !genres.includes(value) ? [value] : [])];
      S.openMenu(button, names.map((g) => [g || none, () => { value = g; text.textContent = g || none; button.focus(); if (onPick) onPick(g); }, { checked: g === value, icon: "tag" }]),
        undefined, undefined, "Search genres");
    } }, text, icon("chevron-down"));
    return { el: button, value: () => value };
  }

  function genresField(current, genres, onPick, none, max) {
    let picked = S.genreList({ genre: current });
    const text = h("span", {}, picked.join(", ") || none);
    const show = () => { text.textContent = picked.join(", ") || window.t(none); };
    const pick = (g) => {
      if (!g) picked = [];
      else if (picked.includes(g)) picked = picked.filter((x) => x !== g);
      else if (picked.length >= max) { toast("A song has at most three genres"); return; }
      else picked = [...picked, g];
      show();
      button.focus();
      if (onPick) onPick(picked.join("; "));
    };
    const button = h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", "aria-label": "Genres", onclick: () => {
      const names = [...picked, ...genres.filter((g) => !picked.includes(g))];  // the song's own first, to take one away
      S.openMenu(button, [[none, () => pick(""), { checked: !picked.length, icon: "x" }], null,
        ...names.map((g) => [g, () => pick(g), { checked: picked.includes(g), icon: "tag" }])], undefined, undefined, "Search genres");
    } }, text, icon("chevron-down"));
    return { el: button, value: () => picked.join("; ") };
  }

  // A song's country (ISO 3166 code, the releasecountry tag) and language (ISO 639-3, the language tag), picked by name
  // from a searchable menu; the names come from the browser in the page's language (István, 2026-12-13).
  const LANGUAGES = ("eng ron hun fra deu spa ita por rus ukr pol ces slk bul srp hrv slv bos mkd sqi ell tur ara heb fas hin ben urd pan tam tel " +
    "jpn kor zho vie tha ind msa fil nld swe nor dan fin isl est lav lit gle cym eus cat glg kat hye aze kaz uzb mon swa yor zul afr lat rom yid").split(" ");
  const SPECIAL = { zxx: "No words", mul: "Several languages" }, REGIONS = { XE: "Europe", XW: "Worldwide" };
  const namer = (type) => { try { return new Intl.DisplayNames([document.documentElement.lang || "en", "en"], { type, fallback: "none" }); } catch (e) { return null; } };
  const NAMES = { language: namer("language"), country: namer("region") };
  function codeName(kind, code) {
    if (!code) return "";
    if (kind === "language" && SPECIAL[code]) return window.t(SPECIAL[code]);
    if (kind === "country" && REGIONS[code]) return window.t(REGIONS[code]);
    let name = "";
    try { name = NAMES[kind] && NAMES[kind].of(kind === "country" ? code.toUpperCase() : code); } catch (e) { name = ""; }
    return name || code;
  }
  let countries = null;
  function codes(kind) {
    if (kind === "language") return [...LANGUAGES, "mul", "zxx"];
    if (!countries) {
      countries = [];
      const A = 65;
      for (let i = 0; i < 26; i++) for (let k = 0; k < 26; k++) {
        const code = String.fromCharCode(A + i, A + k);
        if (["EU", "EZ", "UN", "ZZ", "QO", "XA", "XB"].includes(code)) continue;
        let name = "";
        try { name = NAMES.country && NAMES.country.of(code); } catch (e) { name = ""; }
        if (name && name !== code) countries.push(code);
      }
    }
    return countries;
  }
  function codeField(kind, current, none = "None") {
    let value = current || "";
    const text = h("span", {}, codeName(kind, value) || none);
    const button = h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", "aria-label": kind === "country" ? "Country" : "Language", onclick: () => {
      const list = codes(kind).map((c) => [c, codeName(kind, c)]).sort((a, b) => a[1].localeCompare(b[1]));
      if (value && !list.some(([c]) => c === value)) list.unshift([value, codeName(kind, value)]);
      S.openMenu(button, [["", none], ...list].map(([c, name]) => [name, () => { value = c; text.textContent = name; button.focus(); }, { checked: c === value, icon: kind === "country" ? "globe" : "languages" }]),
        undefined, undefined, kind === "country" ? "Search countries" : "Search languages");
    } }, text, icon("chevron-down"));
    return { el: button, value: () => value, set: (c) => { value = c || ""; text.textContent = codeName(kind, value) || window.t(none); } };
  }
  S.codeField = codeField;
  S.codeName = codeName;

  const base64 = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(new Error("The file could not be read"));
    reader.readAsDataURL(file);
  });

  // ---------------------------------------------------------------- one song's details, from any of its menus
  // Artists: a dropdown to tick several, one box both searching and adding. The names keep the order they were ticked in.
  function artistPicker(names, label = "Artists", none = "None", changed = null) {
    let chosen = [...names];
    const known = () => [...new Set(S.library().tracks.flatMap((t) => [...(t.artists || []), ...(t.album_artists || [])]))].sort((a, b) => a.localeCompare(b));
    const box = cd("choice", { mode: "names", label, empty: none, "allow-new": true, search: "always" });
    const fill = () => { box.options = [...new Set([...chosen, ...known()])].map((name) => ({ value: name, label: name, checked: chosen.includes(name) })); paint(); };
    const paint = () => { box.summary = chosen.join(", ") || none; if (changed) changed([...chosen]); };
    box.addEventListener("change", () => { const on = box.value; chosen = [...chosen.filter((n) => on.includes(n)), ...on.filter((n) => !chosen.includes(n))]; paint(); });
    box.addEventListener("cd-open", fill); // the ticked ones first, and songs added since
    const shut = () => box.close();
    // A name left in the box without Enter: Save takes it, so it is never lost.
    const settle = () => { const typed = box.panel && box.panel.querySelector(".multiselect-new-input"); if (typed && typed.value.trim()) box.add(typed); };
    box.make();
    fill();
    return { value: () => [...chosen], set: (values) => { shut(); chosen = [...values]; fill(); }, shut, settle, box, el: h("div", { class: "field" }, h("span", {}, label), box) };
  }
  // MusicBrainz's candidates for one song, searched by words or recognised from its sound (AcoustID). Picking one calls
  // use(result) and closes the window; nothing is written by the window itself.
  function findSong(song, now, bySound, use) {
    const found = h("div", {});
    let list = null;
    const show = (got, none) => {
      const pick = (r) => { w.close(true); use(r); };
      const t = table({ rows: got.songs, none, cols: [["Title"], ["Artist"], ["Album"], ["Date", "96px"], ["Track", "56px"]],
        cells: (r) => [r.title, r.artist, r.album, r.date, r.tracknumber], open: pick, menu: (r) => [["Use these details", () => pick(r), { icon: "check" }]] });
      list = t;
      found.replaceChildren(...[instead(got, got.songs.length), t.el].filter(Boolean));
    };
    const search = async () => {
      const words = { title: finder.title.value(), artist: finder.artist.value(), album: finder.album.value() };
      if (!words.title) { toast("Type a title first"); return; }
      found.replaceChildren(empty("Asking MusicBrainz…"));
      let got;
      try { got = await ask("musicCareMatchSongs", words); } catch (e) { found.replaceChildren(empty(e.message)); return; }
      show(got, "MusicBrainz knows no such song");
    };
    const listen = async () => {
      found.replaceChildren(empty("Listening to the song…"));
      let got;
      try { got = await ask("musicCareIdentify", { track_id: song.uid }); } catch (e) { found.replaceChildren(empty(e.message)); return; }
      show(got, "AcoustID does not know this sound");
    };
    const finder = { title: textField("Title", now.title, () => search().catch(failed)), artist: textField("Artist", now.artist, () => search().catch(failed)),
      album: textField("Album", now.album, () => search().catch(failed)) };
    const w = win({ title: window.t(bySound ? "Recognise by its sound" : "Fill from MusicBrainz"), kind: "find", size: "large",
      body: [searching([finder.title.el, finder.artist.el, finder.album.el], btn("Search", "search", search), btn("By sound", "audio-lines", () => listen().catch(failed), "btn ghost"), found)],
      primary: { label: window.t("Use this song"), work: () => {
        const r = list && list.current();
        if (!r) { toast("Choose a row first"); return false; }
        use(r);
      } } });
    (bySound ? listen() : search()).catch(failed);
  }
  // One song's details live in Sound's right panel (sound/details.js); these are the parts it borrows from care.
  S.care = { ask, change, redraw, applied, confirm, failed, win, base64, codes, codeName, findSong, many, q, changing };
  S.editSong = (song) => S.showSong(song);

  // ---------------------------------------------------------------- the same details for several songs
  const SHARED = [["albumartist", "Album artist", "albumartist"], ["album", "Album", "album"], ["date", "Date", "date"], ["discnumber", "Disc", "disc"]];
  S.editSongs = async (songs) => {
    if (songs.length < 2) { if (songs.length) S.editSong(songs[0]); return; }
    let genres;
    try { genres = (await ask("musicCareGenres")).allowed; } catch (e) { failed(e); return; }
    // What every song already has is shown; only what is typed or changed is written.
    const shared = (get) => { const first = get(songs[0]); return songs.every((s) => get(s) === first) ? String(first || "") : null; };
    const named = (name, value) => (value === null ? name + " · several values" : name);
    const inputs = SHARED.map(([key, name, from]) => {
      const value = shared((s) => s[from] || "");
      const input = h("input", { type: "text", name: key, autocomplete: "off", spellcheck: "false", inputmode: key === "discnumber" ? "numeric" : false });
      input.value = value || "";
      const was = input.value;
      input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) w.go.click(); });
      return { key, input, was, el: h("label", { class: "field" }, h("span", {}, named(name, value)), input) };
    });
    const same = shared((s) => (s.artists || []).join("\u001f"));
    const people = artistPicker(same ? same.split("\u001f") : [], named("Artists", same), "Keep as is");
    const before = JSON.stringify(people.value());
    const renamed = () => people.value().length > 0 && JSON.stringify(people.value()) !== before;
    const genre = genreField("", genres, null, "Keep as is", 3);
    const codes2 = [["releasecountry", "country", "Country"], ["language", "language", "Language"]].map(([key, kind, name]) => {
      const value = shared((s) => s[kind] || "");
      return { key, field: codeField(kind, value || "", "Keep as is"), was: value || "", name: named(name, value) };
    });
    const changes = () => {
      const out = Object.fromEntries(inputs.filter(({ input, was }) => input.value.trim() && input.value.trim() !== was)
        .map(({ key, input }) => [key, input.value.trim()]));
      if (genre.value()) out.genre = genre.value();
      for (const c of codes2) if (c.field.value() && c.field.value() !== c.was) out[c.key] = c.field.value();
      return out;
    };
    // One cover for all of them (István, 2026-12-17): the same picture choice and square crop as one song's cover. The
    // cover shows when every song has the same one (one album); nothing chosen leaves each song's own.
    const sameArt = songs.every((s) => s.has_cover) && shared((s) => s.album + "\u001f" + s.albumartist) !== null;
    const art = S.art(sameArt ? songs[0] : {}, 160);
    const coverInput = h("input", { type: "file", accept: "image/*", hidden: true, "aria-label": window.t("Cover") });
    const coverBtn = h("button", { type: "button", class: "snd-details-cover", title: window.t("Change the cover"), "aria-label": window.t("Change the cover"),
      onclick: () => S.choosePicture(coverInput, coverBtn) }, art);
    let cover = null;
    coverInput.addEventListener("change", async () => {
      const file = coverInput.files[0];
      coverInput.value = "";
      if (!file) return;
      const cropped = await cd.crop(file, "square");
      if (!cropped) return;  // Cancel in the crop editor keeps what was there
      cover = cropped;
      const reader = new FileReader();  // as a data: address: the page's rules allow no blob: pictures
      reader.onload = () => { art.querySelector("img")?.remove(); art.append(h("img", { alt: "", src: String(reader.result) })); };
      reader.readAsDataURL(cropped);
    });
    const coverField = h("div", { class: "field" }, h("span", {}, named("Cover", sameArt || songs.every((s) => !s.has_cover) ? "" : null)), h("div", {}, coverBtn, coverInput));
    const dirty = () => Object.keys(changes()).length > 0 || renamed() || !!cover;
    const w = win({ title: "Edit " + many(songs.length, "song"), size: "medium", dirty, onClose: people.shut,
      body: [hint("Only what you change is written, into every chosen song. Empty fields stay as each song has them."),
        h("div", { class: "snd-song-fields" }, coverField, people.el, ...inputs.map((x) => x.el), h("label", { class: "field" }, h("span", {}, "Genres"), genre.el),
          ...codes2.map((c) => h("label", { class: "field" }, h("span", {}, c.name), c.field.el)))],
      primary: { label: window.t("Save"), work: async () => {
        if (!dirty()) return true;
        const picture = cover ? await base64(cover) : null;
        const got = await changing("Writing the songs", () => change("musicCareChangeSongs", { ids: songs.map((s) => s.uid), changes: changes(), artists: renamed() ? people.value() : null, cover: picture }));
        w.close(true);
        S.clearSelection();
        await applied(got.changed === songs.length ? many(got.changed, "song") + " changed" : got.changed + " of " + many(songs.length, "song") + " changed");
        return false;
      } } });
  };

  S.win = win;
  S.genreField = genreField;
  S.artistPicker = artistPicker;

  // ---------------------------------------------------------------- a table, as the explorer's
  // Curodav's care table, shared with Plack (static/care/table.js).
  const table = (o) => window.cdCareTable(o, { openMenu: S.openMenu, menuItems: S.menuItems, failed });

  function switchRow(name, text, on, changed, note) {
    const node = cd("switch", { checked: on, label: text, onchange: () => changed(node.checked, node) });
    return S.look.row(name, text, note, node);
  }

  // ---------------------------------------------------------------- what is proposed, and skipping it
  const SKIP = "cc-sound-care-skipped";
  const skipped = () => { try { return new Set(JSON.parse(localStorage.getItem(SKIP) || "[]")); } catch (e) { return new Set(); } };
  const skip = (key, on) => {
    const kept = skipped();
    if (on) kept.add(key); else kept.delete(key);
    try { localStorage.setItem(SKIP, JSON.stringify([...kept])); } catch (e) { /* storage blocked */ }
  };
  const setGenre = async (from, to) => {
    const got = await changing("Changing the genre", () => change("musicCareChangeGenres", { from, to }));
    await applied(to ? many(got.changed, "song") + " now " + S.genreList({ genre: to }).map(q).join(", ") : "Genre removed from " + many(got.changed, "song"));
  };
  const setArtist = async (s, to) => {
    const got = await changing("Changing the artist", () => change("musicCareChangeArtists", { kind: s.kind, from: s.from, to }));
    await applied(many(got.changed, "song") + " changed");
  };
  const proposals = {
    genre: (s) => ({ key: "genre:" + s.from.join("|") + ">" + s.to, icon: "tags", title: "Merge " + s.from.map(q).join(", ") + " into " + q(s.to),
      hint: "The same genre, spelled differently · " + many(s.songs, "song") + " change", label: window.t("Merge"), work: () => setGenre(s.from, s.to),
      deck: { rows: [{ label: window.t("Genre"), now: s.from.join(", "), found: s.to, edit: "to" }], apply: (_, typed) => setGenre(s.from, (typed && typed.to) || s.to) } }),
    artist: (s) => ({ key: "artist:" + s.kind + ":" + s.from.join("|") + ">" + s.to, icon: s.kind === "guests" ? "users" : "user",
      title: s.kind === "guests" ? "Keep " + q(s.to) + " as the artist of " + q(s.from[0]) : "Write " + s.from.map(q).join(", ") + " as " + q(s.to),
      hint: (s.kind === "guests" ? "The guests move to the ARTISTS tag" : s.kind === "alike" ? "Probably one artist, written two ways" : "One artist, spelled differently") + " · " + many(s.ids.length, "song"),
      label: window.t("Apply"), work: () => setArtist(s, s.to),
      deck: { why: s.kind === "alike" ? window.t("Probably one artist, written two ways") : "", rows: [{ label: window.t("Artist"), now: s.from.join(", "), found: s.to, edit: "to" }],
        apply: (_, typed) => setArtist(s, (typed && typed.to) || s.to) } }),
    wrong: (list) => ({ key: "wrong:" + list.map((w) => w.change).join(","), icon: "rotate-ccw",
      title: "Put back " + many(list.length, "song") + " matched to another song or album",
      hint: "A MusicBrainz match changed " + (list.length === 1 ? q(list[0].was.title) + " into " + q(list[0].title) + " on " + q(list[0].album) : "their title or album to ones they are not") + " · they get their own details back",
      label: window.t("Review"), work: () => wrongWindow(list),
      deck: { applyLabel: window.t("Put them all back"), apply: async () => { const got = await changing("Putting songs back", () => change("musicCarePutBack", { changes: list.map((w) => w.change) })); await applied(many(got.changed, "song") + " put back"); },
        rows: list.map((w) => ({ label: window.t("Song"), now: w.title + " · " + w.artist + (w.album ? " · " + w.album : ""), found: w.was.title + " · " + w.was.artist + (w.was.album ? " · " + w.was.album : "") })) } }),
    duplicate: (g) => {
      let keep = g[0].uid;
      const name = "keep-" + Math.random().toString(36).slice(2);
      return { key: "dup:" + g.map((s) => s.id).sort().join(","), icon: "copy", title: g[0].title + " · " + g[0].artist,
        hint: g.length + " copies: " + g.map((s) => s.format).join(", ") + " · keep one, the others go to the bin", label: window.t("Review"), work: () => duplicateWindow(g),
        deck: { applyLabel: window.t("Keep it, bin the others"), why: window.t("The copy kept takes over the playlists, plays and like of the others, which go to the bin and can be put back."),
          body: () => h("div", { class: "cr-choices" }, g.map((s, i) => h("label", { class: "cr-choice" }, h("input", { type: "radio", name, checked: i === 0, onchange: () => { keep = s.uid; } }),
            h("span", {}, h("strong", {}, s.format.toUpperCase() + " · " + (s.size / 1048576).toFixed(1) + " MB · " + clock(s.duration)), h("small", {}, s.path + " · " + many(s.plays, "play") + (s.favourite ? " · ♥" : "")))))),
          apply: () => binOthers([{ keep, ids: g.map((s) => s.uid).filter((id) => id !== keep) }]) } };
    },
  };
  // One proposal at a time in the shared Review window (static/care/review.js, also Plack's; István 2026-12-21).
  function oneByOne(items, start) {
    cdCareReview.open({ title: window.t("To review"), start, onDone: (n) => { if (n) S.render(); },
      items: items.map((p) => ({ key: p.key, title: p.title, sub: p.hint, why: p.deck.why || "", rows: p.deck.rows, body: p.deck.body,
        applyLabel: p.deck.applyLabel || p.label, apply: p.deck.apply || (() => p.work()), skip: async () => skip(p.key, true) })) });
  }
  function proposalCard(items, title) {
    const open = items.filter((p) => !skipped().has(p.key));
    if (!open.length) return [];
    const { badge, label } = S.look;
    const card = h("div", { class: "card snd-care-proposals" }, open.map((p, i) => {
      const text = h("button", { type: "button", class: "snd-proposal-text", title: window.t("Review one by one"), onclick: () => oneByOne(open, i) }, label(p.title, p.hint));
      const row = h("div", { class: "settings-field-row" }, badge(p.icon), text, h("span", { class: "spacer" }),
        h("button", { type: "button", class: "btn ghost", onclick: () => { skip(p.key, true); row.remove(); if (!card.children.length) S.render(); } }, "Skip"),
        btn(p.label, p.label === "Review" ? "eye" : "check", p.work, "btn primary"));
      return row;
    }));
    return [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, title), h("span", { class: "section-row-count" }, String(open.length)),
      h("span", { class: "spacer" }), h("button", { type: "button", class: "btn btn-sm", onclick: () => oneByOne(open, 0) }, icon("layers"), " " + window.t("One by one"))), card];
  }

  // ---------------------------------------------------------------- work that goes on by itself on the server
  let following = false;
  async function follow() {
    if (following) return;
    let job = await ask("musicCareJob");
    if (!job.running) return;
    following = true;
    const p = S.progress(job.name), earlier = await newest();
    try {
      while (job.running) {
        p.set(job.done, job.total, job.note);
        await new Promise((resolve) => setTimeout(resolve, 1000));
        job = await ask("musicCareJob").catch(() => job);
      }
    } finally { p.end(); following = false; }
    await applied(job.message, earlier && earlier.batch);
  }

  // ---------------------------------------------------------------- to review
  async function review(body) {
    const [dup, gen, art, lyr, alb, loose, wrong, orig] = await Promise.all([ask("musicCareDuplicates"), ask("musicCareGenres"), ask("musicCareArtists"), ask("musicCareLyrics"), ask("musicCareAlbums"), ask("musicCareLoose"),
      ask("musicCareWrongMatches").catch(() => ({ songs: [] })), ask("musicCareOrigins").catch(() => ({ artists: [], albums: [] }))]);
    const bare = loose.songs.filter((x) => x.bare && x.state !== "own").length;
    const items = [...(wrong.songs.length ? [proposals.wrong(wrong.songs)] : []), ...dup.groups.map(proposals.duplicate), ...gen.suggestions.map(proposals.genre), ...art.suggestions.map(proposals.artist)];
    const hidden = items.filter((p) => skipped().has(p.key)).length;
    const total = lyr.songs.length || 1, share = (n) => Math.round((n / total) * 100) + "%", matched = alb.albums.filter((a) => a.matched || a.state === "own").length;
    const tile = (label, figure, sub, href) => h("a", { class: "snd-figure", href: "#/care/" + href }, h("span", { class: "snd-sub" }, label), h("strong", {}, String(figure)), h("span", { class: "snd-sub" }, sub));
    const { linkRow, group } = S.look;
    const later = [lyr.counts.none ? linkRow("mic", many(lyr.counts.none, "song") + " without lyrics", "Find them online or write them by hand", "#/care/lyrics") : null,
      alb.albums.length - matched ? linkRow("disc-3", many(alb.albums.length - matched, "album") + " not matched", "Match them on MusicBrainz for full tags and covers", "#/care/albums") : null,
      bare ? linkRow("music", many(bare, "song") + " missing an artist or album", "Find them on MusicBrainz by their sound or title", "#/care/songs") : null,
      orig.artists.length ? linkRow("globe", many(orig.artists.length, "artist") + " without a country", "Sound could not find where they come from", "#/care/origins") : null,
      orig.albums.length ? linkRow("languages", many(orig.albums.length, "album") + " without a language", "No lyrics or title told it", "#/care/origins") : null].filter(Boolean);
    const cards = proposalCard(items, "To review");
    body.replaceChildren(...[
      h("div", { class: "snd-figures" }, tile("Duplicates", dup.groups.length, dup.groups.length === 1 ? "song with copies" : "songs with copies", "duplicates"),
        tile("Genres", gen.genres.length, gen.without ? many(gen.without, "song") + " without" : "every song has one", "genres"),
        tile("With lyrics", share(lyr.counts.synced + lyr.counts.plain), share(lyr.counts.synced) + " timed", "lyrics"),
        tile("Albums matched", matched + " of " + alb.albums.length, "on MusicBrainz", "albums")),
      ...(cards.length ? cards : [h("div", { class: "snd-care-done", role: "status" }, h("span", { class: "snd-care-done-mark" }, icon("check")), h("strong", {}, "All caught up"), h("span", {}, "Nothing to review right now. New proposals for duplicates, genres and artists show up here."))]),
      hidden ? h("button", { type: "button", class: "btn ghost btn-sm", onclick: () => { items.forEach((p) => skip(p.key, false)); S.render(); } }, icon("rotate-ccw"), " Show " + many(hidden, "skipped proposal")) : null,
      ...(later.length ? group("Also worth a look", ...later) : [])].filter(Boolean));
    const card = body.querySelector(".snd-care-proposals");
    body.ccFilter = (words) => card && [...card.children].forEach((row) => { row.hidden = !row.textContent.toLowerCase().includes(words.trim().toLowerCase()); });
  }

  // ---------------------------------------------------------------- country and language
  // Sound fills in each artist's country and each song's language by itself (music_fill.py, István 2026-12-17). What it
  // found nothing for waits here: one pick per artist or per album, kept at once.
  function pickButton(kind, label, done) {
    return h("button", { type: "button", class: "btn ghost btn-sm snd-select", "aria-haspopup": "true", "aria-label": label, onclick: (e) => {
      const list = codes(kind).map((c) => [c, codeName(kind, c)]).sort((a, b) => a[1].localeCompare(b[1]));
      S.openMenu(e.currentTarget, list.map(([c, name]) => [name, () => done(c, name), { icon: kind === "country" ? "globe" : "languages" }]),
        undefined, undefined, kind === "country" ? "Search countries" : "Search languages");
    } }, h("span", {}, "Choose"), icon("chevron-down"));
  }
  async function origins(body) {
    const found = await ask("musicCareOrigins");
    const people = table({ rows: found.artists, text: (a) => a.name, none: "Every artist has a country", cols: [["Artist"], ["Songs", "100px"], ["Country", "150px"]],
      cells: (a) => [a.name, many(a.songs, "song"), pickButton("country", "Country of " + a.name, async (c, name) => {
        try { await change("musicCareOriginArtist", { name: a.name, country: c }); await redraw(); toast(window.t("%(who)s is from %(where)s", { who: a.name, where: name })); } catch (e) { failed(e); }
      })] });
    const records = table({ rows: found.albums, text: (a) => a.album + " " + a.artist, none: "Every album has a language", cols: [["Album"], ["Songs", "100px"], ["Language", "150px"]],
      cells: (a) => [(a.album || window.t("No album")) + " · " + a.artist, many(a.ids.length, "song"), pickButton("language", "Language of " + (a.album || a.artist), async (c, name) => {
        try {
          const got = await changing("Writing the songs", () => change("musicCareOriginAlbum", { ids: a.uids, language: c }));
          await applied(window.t("%(what)s in %(language)s", { what: many(got.changed, "song"), language: name }));
        } catch (e) { failed(e); }
      })] });
    body.replaceChildren(h("h2", {}, "Artists without a country"), people.el, h("h2", {}, "Albums without a language"), records.el);
    body.ccFilter = (words) => { people.filter(words); records.filter(words); };
  }

  // ---------------------------------------------------------------- duplicates
  let match = { artist: true, title: true, duration: true };
  const binOthers = async (groups) => {
    let moved = 0;
    await S.each("Moving copies to the bin", groups, async (g) => { moved += (await change("musicCareTrash", { ids: g.ids, keep: g.keep })).removed; });
    await applied(many(moved, "file") + " moved to the bin");
  };
  // Songs a match made into other songs (István, 2026-12-17): each ticked one gets the details it had back.
  function wrongWindow(list) {
    const back = new Set(list.map((w) => w.change));
    const said = (d) => d.title + " · " + d.artist + (d.album ? " · " + d.album : "");
    const t = table({ rows: list, cols: [["Had"], ["Has now"], ["Put back", "72px"]],
      cells: (w) => {
        const box = h("input", { type: "checkbox", class: "row-select", "aria-label": "Put back " + w.was.title });
        box.checked = back.has(w.change);
        box.addEventListener("change", () => { if (box.checked) back.add(w.change); else back.delete(w.change); });
        return [said(w.was), said(w), box];
      } });
    win({ title: window.t("Songs matched to the wrong album"), kind: "find", size: "large",
      body: [hint("A MusicBrainz match wrote another song's or album's details into these files. Putting them back restores their own title, artist, album, numbers and cover, and can be undone."), t.el],
      primary: { label: window.t("Put back"), icon: "rotate-ccw", work: async () => {
        if (!back.size) { toast("Tick a song first"); return false; }
        const got = await changing("Putting songs back", () => change("musicCarePutBack", { changes: [...back] }));
        await applied(many(got.changed, "song") + " put back");
      } } });
  }
  function duplicateWindow(group) {
    let keep = group[0].uid;
    const name = "keep-" + Math.random().toString(36).slice(2);
    const t = table({ rows: group, cols: [["File"], ["Format", "70px"], ["Size", "80px"], ["Length", "64px"], ["Plays", "60px"], ["Keep", "52px"]],
      cells: (s) => {
        const radio = h("input", { type: "radio", name, "aria-label": "Keep " + s.path });
        radio.checked = s.uid === keep;
        radio.addEventListener("change", () => { keep = s.uid; });
        return [s.path, s.format, (s.size / 1048576).toFixed(1) + " MB", clock(s.duration), String(s.plays) + (s.favourite ? " ♥" : ""), radio];
      } });
    win({ title: group[0].title + " · " + group[0].artist, kind: "find", size: "large",
      body: [hint("Choose the copy to keep. It takes over the playlists, plays and like of the others, which go to the bin and can be put back."), t.el],
      primary: { label: window.t("Keep it, bin the others"), icon: "check", work: () => binOthers([{ keep, ids: group.map((s) => s.uid).filter((id) => id !== keep) }]) } });
  }
  async function duplicates(body) {
    const found = await ask("musicCareDuplicates", match);
    const rows = found.groups.map((g) => ({ g, title: g[0].title, artist: g[0].artist }));
    const best = (rs) => rs.map(({ g }) => ({ keep: g[0].uid, ids: g.slice(1).map((s) => s.uid) }));
    const t = table({ rows, text: (r) => r.title + " " + r.artist, none: "No duplicates found",
      cols: [["Song"], ["Artist"], ["Copies", "70px"], ["Formats", "140px"]],
      cells: (r) => [r.title, r.artist, String(r.g.length), r.g.map((s) => s.format).join(", ")],
      open: (r) => duplicateWindow(r.g),
      menu: (r) => [["Review…", () => duplicateWindow(r.g), { icon: "eye" }], null, ["Keep the best copy", () => binOthers(best([r])).catch(failed), { icon: "check" }]],
      bulk: [["Keep the best copy", "check", (rs) => confirm("Keep the best copy of " + many(rs.length, "song") + " and move the others to the bin?", "Keep", () => binOthers(best(rs)))]] });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = rows.length ? { label: window.t("Keep the best of each"), icon: "check-square",
      work: () => confirm("Keep the best copy of all " + many(rows.length, "song") + " and move the others to the bin?", "Keep", () => binOthers(best(rows))) } : null;
    body.ccRules = () => {
      const boxes = [["Same artist", "artist", "user"], ["Same title", "title", "music"], ["Same length", "duration", "timer"]].map(([label, key, name]) =>
        switchRow(name, label, match[key], (on, input) => {
          match = { ...match, [key]: on };
          if (!match.artist && !match.title) { match.title = true; boxes[1].querySelector("input").checked = true; }
          S.render();
        }));
      win({ title: window.t("What counts as a copy"), kind: "view", body: [h("div", { class: "card" }, ...boxes)] });
    };
  }

  // ---------------------------------------------------------------- genres
  function pickGenre(title, current, allowed, label) {
    return new Promise((resolve) => {
      // Up to three: one genre off the list can become two on it (István, 2026-12-17).
      const field = genreField(allowed.includes(current) ? current : "", allowed, null, "No genre", 3);
      let answer = null;
      win({ title, body: [h("label", { class: "field" }, h("span", {}, "Genre"), field.el)],
        primary: { label, work: () => { answer = field.value(); if (!answer) { toast("Choose a genre"); return false; } } }, onClose: () => resolve(answer) });
      field.el.focus();
    });
  }
  async function genres(body) {
    const found = await ask("musicCareGenres");
    const mergeInto = async (from) => {
      const to = await pickGenre(from.length === 1 ? "Change " + q(from[0]) : "Merge " + many(from.length, "genre"), from[0], found.allowed, from.length === 1 ? "Change" : "Merge");
      if (to) await setGenre(from, to).catch(failed);
    };
    const t = table({ rows: found.genres, text: (g) => g.name, none: "No song has a genre", cols: [["Genre"], ["Songs", "100px"]],
      cells: (g) => [found.allowed.includes(g.name) ? g.name : h("span", { class: "snd-off-list" }, h("span", { class: "explorer-item-title", title: g.name }, g.name), pill("Not on the list", "orange")), many(g.songs, "song")],
      open: (g) => { location.hash = S.link("genre", g.name); },
      menu: (g) => [["Open songs", () => { location.hash = S.link("genre", g.name); }], null, ["Change to…", () => mergeInto([g.name]), { icon: "pencil" }], null, ["Delete genre", () => setGenre([g.name], "").catch(failed)]],
      bulk: [["Merge into…", "git-merge", (rs) => mergeInto(rs.map((g) => g.name))], ["Delete", "trash", (rs) => setGenre(rs.map((g) => g.name), "")]] });
    body.replaceChildren(...proposalCard(found.suggestions.map(proposals.genre), "Proposed"), t.el);
    body.ccFilter = t.filter;
  }

  // ---------------------------------------------------------------- artists
  // Several names of one artist become one (István, 2026-12-16: "3 Sud Est" and "3rei Sud Est"): the files are written, one
  // Undo puts them back, and the other names are remembered, so a later MusicBrainz match writes the kept one.
  const songsOf = (names) => S.library().tracks.filter((t) => names.some((n) => (t.artists || []).includes(n) || (t.album_artists || []).includes(n)));
  function mergeWindow(start = []) {
    let auto = "";
    const keep = textField("Keep as", "", () => w.go.click());
    const note = hint("");
    const picked = (names) => {
      const most = names.slice().sort((a, b) => songsOf([b]).length - songsOf([a]).length)[0] || "";
      if (!keep.value() || keep.value() === auto) { keep.input.value = most; auto = most; }
      note.textContent = names.length ? window.t("%(what)s change. Later MusicBrainz matches write the kept name too.", { what: many(songsOf(names).length, "song") }) : "";
    };
    const people = artistPicker(start, "Artists to merge", "Choose two or more", picked);
    const w = win({ title: window.t("Merge artists"), dirty: () => people.value().length > start.length, onClose: people.shut,
      body: [people.el, keep.el, note],
      primary: { label: window.t("Merge"), icon: "git-merge", work: async () => {
        people.settle();
        const names = people.value(), to = keep.value();
        if (!to) { toast("Type the name to keep"); return false; }
        if (names.length < 2 && !(names.length === 1 && names[0] !== to)) { toast("Choose two or more artists"); return false; }
        const got = await changing("Merging artists", () => change("musicCareChangeArtists", { kind: "merge", from: names, to }));
        const gone = names.filter((n) => n !== to);
        await applied(window.t(gone.length === 1 ? "%(names)s is now %(to)s" : "%(names)s are now %(to)s", { names: gone.map(q).join(", "), to: q(to) }) + " · " + many(got.changed, "song"));
      } } });
    picked(start);
  }
  S.mergeArtists = (name) => mergeWindow(name ? [name] : []);
  const KINDS = { guests: ["Guests", "purple"], spelling: ["Spelling", "blue"], alike: ["Alike", "yellow"] };
  async function artists(body) {
    const found = await ask("musicCareArtists");
    const t = table({ rows: found.suggestions, text: (s) => s.from.join(" ") + " " + s.to, none: "Artist names look consistent",
      cols: [["Change"], ["Kind", "120px"], ["Songs", "90px"]],
      cells: (s) => [s.from.join(", ") + " → " + s.to, pill(...(KINDS[s.kind] || KINDS.spelling)), many(s.ids.length, "song")],
      open: (s) => setArtist(s, s.to).catch(failed),
      menu: (s) => [["Apply", () => setArtist(s, s.to).catch(failed), { icon: "check" }],
        ["Apply with another name…", async () => {
          const to = await prompt("Write the artist as", "Artist", s.to, "Apply");
          if (to) setArtist(s.kind === "guests" ? s : { ...s, from: [...s.from, s.to] }, to).catch(failed);
        }, { icon: "pencil" }]],
      bulk: [["Apply", "check", async (rs) => {
        await S.each("Changing artists", rs, (s) => change("musicCareChangeArtists", { kind: s.kind, from: s.from, to: s.to }));
        await applied(many(rs.length, "change") + " applied; History has each one");
      }]] });
    const { badge, label } = S.look;
    const merged = found.merges.length ? [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, "Merged names"),
      h("span", { class: "section-row-count" }, String(found.merges.length))),
    h("div", { class: "card" }, found.merges.map((m) => h("div", { class: "settings-field-row" }, badge("git-merge"),
      label(m.from.map(q).join(", ") + " → " + q(m.to), window.t("Merged %(when)s", { when: window.cd.dates.fmtShort(m.at, true) })), spacer(),
      btn("Undo", "rotate-ccw", async () => {
        const got = await changing("Putting files back", () => change("musicCareUndoMerge", undefined, { batch: m.batch }));
        await redraw();
        toast(window.t("Merge undone") + (got.undone ? " · " + window.t("%(what)s put back", { what: many(got.undone, "file") }) : ""));
      }, "btn ghost"))))] : [];
    body.replaceChildren(t.el, ...merged);
    body.ccFilter = t.filter;
    body.ccAction = { label: "Merge artists…", icon: "git-merge", work: () => mergeWindow() };
  }

  // ---------------------------------------------------------------- lyrics
  let state = "none";
  const STATES = { synced: ["Timed", "green"], plain: ["Words only", "blue"], none: ["None", "gray"] };
  function lyricsWindow(song, searchNow) {
    const text = h("textarea", { class: "snd-care-text", rows: 16, "aria-label": "Lyrics" });
    const results = h("div", {});
    const find = async () => {
      results.replaceChildren(empty("Asking LRCLIB…"));
      const found = await ask("musicCareLyricsSearch", { track_id: song.uid });
      const use = (r) => { text.value = r.synced || r.plain; text.scrollTop = 0; toast("Put in the editor; Done keeps it"); };
      const t = table({ rows: found.results, none: "LRCLIB has nothing for this song", cols: [["Title"], ["Artist"], ["Length", "64px"], ["Kind", "100px"]],
        cells: (r) => [r.title, r.artist, clock(r.duration), pill(r.synced ? "Timed" : "Words only", r.synced ? "green" : "blue")],
        open: use, menu: (r) => [["Use these lyrics", () => use(r), { icon: "check" }]] });
      results.replaceChildren(...[h("div", { class: "section-row" }, h("span", { class: "section-row-title" }, "Found online")), instead(found, found.results.length), t.el,
        hint("Double click a result to use it.")].filter(Boolean));
    };
    let was = "";
    const w = win({ title: song.title + " · " + song.artist, kind: "reader", done: true, dirty: () => text.value !== was,
      body: [hint("Lines starting with a time, such as [00:12.00], make timed lyrics that follow the song."), text, results],
      menu: [{ label: window.t("Search online"), icon: "search", onSelect: () => find().catch(failed) },
        song.state !== "none" ? { label: window.t("Delete lyrics"), icon: "trash", danger: true, onSelect: async () => {
          try { await change("musicCareSetLyrics", { text: "" }, { track_id: song.uid }); w.close(true); await applied("Lyrics deleted"); } catch (e) { failed(e); }
        } } : null].filter(Boolean),
      primary: { label: window.t("Done"), work: async () => { if (text.value === was) return; await change("musicCareSetLyrics", { text: text.value }, { track_id: song.uid }); await applied("Lyrics saved into the file"); } } });
    ask("musicCareLyricsOf", { track_id: song.uid }).then((have) => { text.value = have.synced || have.plain; was = text.value; text.focus(); }).catch(failed);
    if (searchNow) find().catch(failed);
  }
  async function lyrics(body) {
    const found = await ask("musicCareLyrics"), counts = found.counts;
    const rows = found.songs.filter((s) => state === "all" || s.state === state).sort((a, b) => a.artist.localeCompare(b.artist) || a.title.localeCompare(b.title));
    const lookUp = (ids) => {
      if (!ids.length) { toast("No such songs"); return; }
      if (!found.online) { toast("Turn on online lyrics first", { variant: "error" }); onlineWindow(found.online); return; }
      confirm("Look up " + many(ids.length, "song") + " on LRCLIB and write what it finds into the files? It receives artist, title, album and length.", "Look up", async () => {
        await change("musicCareFetchLyrics", { ids });
        await follow();
      });
    };
    const removeAll = (rs) => confirm("Delete the lyrics of " + many(rs.length, "song") + "?", "Delete", async () => {
      await S.each("Deleting lyrics", rs, (s) => change("musicCareSetLyrics", { text: "" }, { track_id: s.uid }));
      await applied("Lyrics deleted from " + many(rs.length, "song"));
    });
    const t = table({ rows, text: (s) => s.title + " " + s.artist + " " + s.album, none: "No songs here",
      cols: [["Title"], ["Artist"], ["Album"], ["Lyrics", "110px"]],
      cells: (s) => [s.title, s.artist, s.album, pill(...STATES[s.state])],
      open: (s) => lyricsWindow(s),
      menu: (s) => [["Edit lyrics", () => lyricsWindow(s), { key: "Enter" }], ["Find online…", () => lyricsWindow(s, true), { icon: "search" }],
        ["Edit details…", () => S.editSong(s), { icon: "pencil" }],
        ...(s.state !== "none" ? [null, ["Delete lyrics", () => removeAll([s])]] : [])],
      bulk: [["Look up online", "search", (rs) => lookUp(rs.map((s) => s.uid))], ["Delete lyrics", "trash", removeAll]] });
    const tile = (key, label) => h("button", { type: "button", class: "snd-figure" + (state === key ? " is-on" : ""), "aria-pressed": String(state === key),
      onclick: () => { state = state === key ? "all" : key; S.render(); } }, h("span", { class: "snd-sub" }, label), h("strong", {}, String(counts[key])));
    body.replaceChildren(h("div", { class: "snd-figures" }, tile("synced", "Timed lyrics"), tile("plain", "Words only"), tile("none", "No lyrics")), t.el);
    body.ccFilter = t.filter;
    body.ccAction = { label: window.t("Look up online"), icon: "download", menu: () => [
      ["Songs without lyrics (" + counts.none + ")", () => lookUp(found.songs.filter((s) => s.state === "none").map((s) => s.uid))],
      ["Timed lyrics for words-only songs (" + counts.plain + ")", () => lookUp(found.songs.filter((s) => s.state === "plain").map((s) => s.uid))]] };
    body.ccRules = () => onlineWindow(found.online);
  }
  function onlineWindow(on) {
    win({ title: window.t("Lyrics"), kind: "view", body: [h("div", { class: "card" }, switchRow("cloud-off", "Look for lyrics online", on, async (value, input) => {
      try { await change("musicLyricsOnline", { on: value }); } catch (e) { input.checked = !value; failed(new Error("The setting could not be saved")); return; }
      S.render();
    }, "Sends a song's artist, title, album and length to LRCLIB."))] });
  }

  // ---------------------------------------------------------------- albums on MusicBrainz
  let unmatched = true, ownShown = false;
  const LOOKED = { choice: ["Needs a choice", "yellow"], none: ["Not found", "red"], own: ["Own details", "gray"] };
  // An album MusicBrainz lacks keeps its own details and is never matched by itself again (István, 2026-12-16).
  const keepOwn = async (list, own = true) => {
    await change("musicCareKeepOwn", { albums: list.map((a) => [a.artist, a.album]), own });
    await redraw();
    toast(own ? window.t("%(what)s kept with their own details", { what: many(list.length, "album") }) : window.t("%(what)s can be matched again", { what: many(list.length, "album") }));
  };
  async function releaseWindow(a) {
    const results = h("div", {});
    let t = null, shown = null; // shown: the release whose pairing is on screen, waiting for Apply
    const label = (text) => { w.go.lastChild.textContent = " " + text; };
    const search = async () => {
      shown = null;
      label("Use this release");
      const words = { artist: fields.artist.value(), album: fields.album.value() };
      if (!words.artist && !words.album) { toast("Type an artist or an album first"); return; }
      results.replaceChildren(empty("Asking MusicBrainz…"));
      let got;
      try { got = await ask("musicCareMatch", { ...words, tracks: a.ids.length }); } catch (e) { results.replaceChildren(empty(e.message)); return; }
      t = table({ rows: got.releases, none: "MusicBrainz knows no such album",
        cols: [["Release"], ["Date", "100px"], ["Country", "70px"], ["Tracks", "70px"]],
        cells: (r) => [r.title + " · " + r.artist, r.date, r.country, r.tracks === a.ids.length ? String(r.tracks) : pill(String(r.tracks), "yellow")],
        open: () => w.go.click() });
      results.replaceChildren(...[instead(got, got.releases.length), t.el].filter(Boolean));
    };
    const fields = { artist: textField("Artist", a.artist === "Unknown artist" ? "" : a.artist, () => search().catch(failed)),
      album: textField("Album", a.album, () => search().catch(failed)) };
    const pairing = (r, p) => {
      const kept = p.kept ? ", " + p.kept + (p.kept === 1 ? " stays as it is" : " stay as they are") : "";
      const list = table({ rows: p.pairs, cols: [["Song here"], ["Becomes"]], cells: (x) => [x.file || "Untitled", x.track || "Stays as it is"] });
      results.replaceChildren(hint("This release has " + many(p.tracks, "track") + ", the album here has " + p.files + ". " +
        many(p.by_title, "song") + " pair by title" + kept + "."), list.el);
      shown = r;
      label("Apply");
    };
    const w = win({ title: a.album + " · " + a.artist, kind: "find", size: "large", body: [searching([fields.artist.el, fields.album.el], btn("Search", "search", search), null, results)],
      menu: a.state === "own" ? null : [{ label: window.t("Keep my own details"), icon: "lock", onSelect: () => keepOwn([a]).then(() => w.close(true)).catch(failed) }],
      primary: { label: window.t("Use this release"), work: async () => {
        const r = shown || (t && t.current());
        if (!r) { toast("Choose a release first"); return false; }
        if (!shown && r.tracks !== a.ids.length) { pairing(r, await change("musicCareMatchPairs", { ids: a.uids, release: r.id })); return false; }
        const got = await changing("Writing the album", () => change("musicCareApplyMatch", { ids: a.uids, release: r.id }));
        await applied(many(got.changed, "song") + " written");
      } } });
    search().catch(failed);
  }
  async function albums(body) {
    const found = await ask("musicCareAlbums");
    const rows = found.albums.filter((a) => !unmatched || (!a.matched && (ownShown || a.state !== "own")));
    const left = found.albums.filter((a) => !a.matched && a.state !== "own");
    const matchMany = (list) => {
      if (!list.length) { toast("Every album is matched"); return; }
      confirm("Match " + many(list.length, "album") + " on MusicBrainz? A release is written only when it clearly fits; the others wait for your choice.", "Match", async () => {
        await change("musicCareMatchAlbums", list === left ? {} : { albums: list.map((a) => [a.artist, a.album]) });
        await follow();
      });
    };
    const state = (a) => (a.matched ? pill("Matched", "green") : LOOKED[a.state] ? pill(...LOOKED[a.state]) : pill("Not matched", "gray"));
    const t = table({ rows, text: (a) => a.album + " " + a.artist, none: unmatched ? "Every album is matched" : "No albums",
      cols: [["Album"], ["Artist"], ["Songs", "70px"], ["Cover", "70px"], ["MusicBrainz", "130px"]],
      cells: (a) => [a.album, a.artist, String(a.ids.length), a.cover ? "Yes" : "No", state(a)],
      open: releaseWindow,
      menu: (a) => [["Find on MusicBrainz…", () => releaseWindow(a), { icon: "search" }], ["Open album", () => { location.hash = S.link("album", a.artist, a.album); }],
        a.matched ? null : a.state === "own" ? ["Match on MusicBrainz again", () => keepOwn([a], false).catch(failed), { icon: "rotate-ccw" }]
          : ["Keep my own details", () => keepOwn([a]).catch(failed), { icon: "lock" }]].filter(Boolean),
      bulk: [["Match on MusicBrainz", "search", matchMany], ["Keep own details", "lock", (list) => keepOwn(list).catch(failed)]] });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = left.length ? { label: "Match all not matched (" + left.length + ")", icon: "sparkles", work: () => matchMany(left) } : null;
    body.ccRules = () => win({ title: window.t("Albums shown"), kind: "view", body: [h("div", { class: "card" },
      switchRow("disc-3", "Only albums not matched", unmatched, (on) => { unmatched = on; S.render(); }),
      switchRow("lock", "Albums with their own details", ownShown, (on) => { ownShown = on; S.render(); }, "Shown among the albums not matched"))] });
  }

  // ---------------------------------------------------------------- single songs on MusicBrainz
  // Songs with no release yet, often "Unknown artist" or "Unknown album" with only a title (István, 2026-12-16): recognised
  // by their sound first, then their title; the original studio album is offered first. Only the details change, never the place.
  let onlyBare = false, songsOwnShown = false;
  const keepOwnSongs = async (list, own = true) => {
    await change("musicCareKeepOwnSongs", { ids: list.map((x) => x.uid), own });
    await redraw();
    toast(own ? window.t("%(what)s kept with their own details", { what: many(list.length, "song") }) : window.t("%(what)s can be matched again", { what: many(list.length, "song") }));
  };
  function songWindow(s, listens) {
    const results = h("div", {});
    let t = null;
    const show = (got, none) => {
      t = table({ rows: got.songs, none, cols: [["Title"], ["Artist"], ["Album"], ["Date", "96px"], ["Track", "56px"]],
        cells: (r) => [r.title, r.artist, r.album, r.date, r.tracknumber], open: () => w.go.click() });
      results.replaceChildren(...[instead(got, got.songs.length), t.el].filter(Boolean));
    };
    const known = (x) => (/^(unknown( artist| album)?|\[unknown\])$/i.test(x || "") ? "" : x || "");
    const search = async () => {
      const words = { title: fields.title.value(), artist: fields.artist.value(), album: fields.album.value() };
      if (!words.title) { toast("Type a title first"); return; }
      results.replaceChildren(empty("Asking MusicBrainz…"));
      try { show(await ask("musicCareFindLoose", { track_id: s.uid, ...words }), "MusicBrainz knows no such song"); } catch (e) { results.replaceChildren(empty(e.message)); }
    };
    const listen = async () => {
      results.replaceChildren(empty("Listening to the song…"));
      try { show(await ask("musicCareFindLoose", { track_id: s.uid, sound: true }), "AcoustID does not know this sound"); } catch (e) { results.replaceChildren(empty(e.message)); }
    };
    const fields = { title: textField("Title", s.title, () => search().catch(failed)), artist: textField("Artist", known(s.artist), () => search().catch(failed)),
      album: textField("Album", known(s.album), () => search().catch(failed)) };
    const w = win({ title: (s.title || s.path) + (known(s.artist) ? " · " + s.artist : ""), kind: "find", size: "large",
      body: [searching([fields.title.el, fields.artist.el, fields.album.el, hint(window.t("File: %(path)s", { path: s.path }))], btn("Search", "search", search), btn("By sound", "audio-lines", () => listen().catch(failed), "btn ghost"), results)],
      menu: s.state === "own" ? null : [{ label: window.t("Keep my own details"), icon: "lock", onSelect: () => keepOwnSongs([s]).then(() => w.close(true)).catch(failed) }],
      primary: { label: window.t("Use this song"), work: async () => {
        const r = t && t.current();
        if (!r) { toast("Choose a row first"); return false; }
        await changing("Writing the song", () => change("musicCareApplyLoose", { row: r }, { track_id: s.uid }));
        await applied(window.t("%(title)s written from %(album)s", { title: q(r.title), album: q(r.album) }));
      } } });
    (listens ? listen() : search()).catch(failed);
  }
  async function songs(body) {
    const found = await ask("musicCareLoose");
    const rows = found.songs.filter((x) => (!onlyBare || x.bare) && (songsOwnShown || x.state !== "own"));
    const left = found.songs.filter((x) => x.state !== "own");
    const matchMany = (list) => {
      if (!list.length) { toast("Every song is matched"); return; }
      const how = found.listens ? window.t("Each is recognised by its sound first, then by its title.")
        : window.t("Each is found by its title; an AcoustID key in Settings, Library lets Curodav recognise songs by their sound.");
      confirm(window.t("Match %(what)s on MusicBrainz? A song is written only when it clearly fits; the others wait for your choice.", { what: many(list.length, "song") }) + " " + how, "Match", async () => {
        await change("musicCareMatchLoose", list === left ? {} : { ids: list.map((x) => x.uid) });
        await follow();
      });
    };
    const state = (x) => (LOOKED[x.state] ? pill(...LOOKED[x.state]) : pill("Not matched", "gray"));
    const t = table({ rows, text: (x) => x.title + " " + x.artist + " " + x.album + " " + x.path, none: onlyBare ? "No song is missing its details" : "Every song is matched",
      cols: [["Title"], ["Artist"], ["Album"], ["MusicBrainz", "130px"]],
      cells: (x) => [x.title || x.path, x.artist || "Unknown artist", x.album || "Unknown album", state(x)],
      open: (x) => songWindow(x, found.listens),
      menu: (x) => [["Find on MusicBrainz…", () => songWindow(x, false), { icon: "search" }],
        found.listens ? ["Recognise by its sound", () => songWindow(x, true), { icon: "audio-lines" }] : null,
        ["Edit details…", () => { const song = S.library().tracks.find((tr) => tr.id === x.id); if (song) S.editSong(song); }, { icon: "pencil" }],
        x.state === "own" ? ["Match on MusicBrainz again", () => keepOwnSongs([x], false).catch(failed), { icon: "rotate-ccw" }]
          : ["Keep my own details", () => keepOwnSongs([x]).catch(failed), { icon: "lock" }]].filter(Boolean),
      bulk: [["Match on MusicBrainz", "search", matchMany], ["Keep own details", "lock", (list) => keepOwnSongs(list).catch(failed)]] });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = left.length ? { label: "Match all not matched (" + left.length + ")", icon: "sparkles", work: () => matchMany(left) } : null;
    body.ccRules = () => win({ title: window.t("Songs shown"), kind: "view", body: [h("div", { class: "card" },
      switchRow("info", "Only songs missing details", onlyBare, (on) => { onlyBare = on; S.render(); }, "Unknown artist or album"),
      switchRow("lock", "Songs with their own details", songsOwnShown, (on) => { songsOwnShown = on; S.render(); }))] });
  }

  // ---------------------------------------------------------------- file names
  let patterns = { folder: "", file: "" };
  async function names(body) {
    const found = await ask("musicCareNames", patterns);
    const ready = found.moves.filter((m) => !m.clash);
    const go = (ids) => confirm("Rename and move " + many(ids.length, "file") + "? Lyrics and covers go along, and a synced folder does the same on your computer.", "Rename", async () => {
      const got = await changing("Renaming files", () => change("musicCareApplyNames", { folder: found.folder, file: found.file, ids }));
      patterns = { folder: "", file: "" };
      await applied(many(got.moved, "file") + " renamed");
    });
    const patternWindow = () => {
      const folder = h("input", { type: "text", "aria-label": "Folders", autocomplete: "off", spellcheck: "false" }), file = h("input", { type: "text", "aria-label": "File name", autocomplete: "off", spellcheck: "false" });
      folder.value = found.folder;
      file.value = found.file;
      win({ title: window.t("File name pattern"), size: "medium", body: [h("label", { class: "field" }, h("span", {}, "Folders"), folder), h("label", { class: "field" }, h("span", {}, "File name"), file),
        hint("Use {albumartist} {artist} {album} {title} {tracknumber:02d} {discnumber} {year} {genre}. A / makes a folder.")],
        primary: { label: window.t("Preview"), icon: "eye", work: async () => {
          const next = { folder: folder.value, file: file.value };
          await ask("musicCareNames", next);
          patterns = next;
          S.render();
        } } });
    };
    const t = table({ rows: found.moves, off: (m) => m.clash, text: (m) => m.from + " " + m.to, none: "Every file is already where the pattern puts it",
      cols: [["Now"], ["Will be"], ["", "100px"]],
      cells: (m) => [m.from, m.to, m.clash ? pill("Name taken", "red") : pill("Ready", "green")],
      menu: (m) => [["Edit details…", () => S.editSong(m), { icon: "pencil" }]],
      bulk: [["Rename", "check", (rs) => go(rs.map((m) => m.uid))]] });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = ready.length ? { label: "Rename all " + ready.length, icon: "check", work: () => go(ready.map((m) => m.uid)) } : null;
    body.ccRules = patternWindow;
  }

  // ---------------------------------------------------------------- history and bin
  async function changes(body) {
    const found = await ask("musicCareChanges");
    const t = table({ rows: found.changes, text: (c) => c.summary, none: "No changes yet",
      cols: [["Change"], ["When", "170px"], ["Files", "70px"], ["", "100px"]],
      cells: (c) => [c.summary, window.cd.dates.fmtShort(c.at, true) + " " + window.cd.dates.fmtTime(String(new Date(c.at).toTimeString()).slice(0, 5)), String(c.files), c.undo ? pill("Done", "green") : pill("Undone", "gray")],
      menu: (c) => (c.undo ? [["Undo", () => undo(c.batch)]] : []) });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = found.bin ? { label: "Empty the bin (" + (found.bin / 1048576).toFixed(1) + " MB)", icon: "trash",
      work: () => confirm("Delete everything in the bin for good? This cannot be undone.", "Delete", async () => {
        await change("musicCareEmptyBin");
        await redraw();
        toast("The bin is empty");
      }) } : null;
  }

  const DRAW = { "": review, duplicates, genres, artists, lyrics, albums, songs, origins, names, changes };
  // per section: the element on screen, the markup it was last drawn as, what was typed, and its bar's buttons
  const pages = new Map();
  const outdated = () => forget() || pages.forEach((page, key) => { page.mark = null; if (!location.hash.endsWith("/care" + (key ? "/" + key : ""))) pages.delete(key); });
  const shownKey = () => { const { name, args } = S.route(); return name === "care" ? (DRAW[args[0]] ? args[0] : "") : null; };
  async function draw(key, page) {
    const turn = ++page.turn, next = h("div", {});
    await DRAW[key](next);
    if (turn !== page.turn) return;
    page.action = next.ccAction;
    page.rules = next.ccRules;
    if (next.innerHTML !== page.mark) {
      page.mark = next.innerHTML;
      page.filter = next.ccFilter;
      page.body.replaceChildren(...next.childNodes);
      if (page.words && page.filter) page.filter(page.words);
    }
    if (shownKey() === key) bar(key, page);
  }

  // The top bar: four tabs, the view within one, the view's action and its rules.
  const go = (key) => { location.hash = key ? "#/care/" + key : "#/care"; };
  const entries = (keys, current) => keys.map((k) => [SECTIONS[k][0], () => go(k), { icon: SECTIONS[k][1], checked: k === current }]);
  const picker = (cls, current, list) => h("button", { type: "button", class: "btn ghost btn-sm " + cls, "aria-haspopup": "true", "aria-label": "View: " + SECTIONS[current][0],
    onclick: (e) => S.openMenu(e.currentTarget, list()) }, h("span", {}, SECTIONS[current][0]), icon("chevron-down"));
  const round = (label, name, work) => h("button", { type: "button", class: "icon-btn snd-round", title: label, "aria-label": label, onclick: (e) => work(e.currentTarget) }, icon(name));
  function bar(key, page) {
    const { action, rules } = page;
    // Drawn again only when something in it changed, so an open menu and the keyboard's place stay.
    const mark = [key, action && action.label, !!rules].join("|");
    // One picker for every view, no tabs (István 2026-12-22): the tabs only group its list.
    S.header(mark,
      picker("snd-pick-all", key, () => TABS.flatMap(([, list], i) => [...(i ? [null] : []), ...entries(list, key)])),
      action ? round(action.label, action.icon, (anchor) => { const now = pages.get(key).action; if (now) { if (now.menu) S.openMenu(anchor, now.menu()); else now.work(); } }) : null,
      rules ? round("Rules for this view", "sliders-horizontal", () => pages.get(key).rules()) : null);
  }
  S.careSearch = (words) => {
    const page = pages.get(shownKey());
    if (!page) return;
    page.words = words;
    if (page.filter) page.filter(words);
  };
  views.care = (section = "") => {
    const key = DRAW[section] ? section : "";
    if (!pages.has(key)) pages.set(key, { body: h("div", { class: "snd-care" }, empty("Reading your music…")), mark: null, turn: 0, words: "" });
    const page = pages.get(key), field = document.querySelector("[data-search]");
    field.value = page.words;
    field.setAttribute("aria-label", "Search " + (key ? SECTIONS[key][0].toLowerCase() : "proposals"));
    bar(key, page);
    stale();
    draw(key, page).catch((e) => { page.mark = null; page.body.replaceChildren(empty(e.message)); });
    return [page.body];
  };
  follow().catch(() => {});
  if (/^#\/care/.test(location.hash) && S.library().tracks.length) S.render();
})();
