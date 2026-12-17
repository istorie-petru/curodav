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

  async function fetched(url, body) {
    const resp = await fetch("/sound/care" + url, body === undefined ? { headers: { Accept: "application/json" } }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const found = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(found.detail || "The server answered " + resp.status);
    if (body !== undefined) forget();  // a change: what was kept may be wrong now
    return found;
  }
  // The lists behind the views are kept (in memory and the browser's Cache API), so a view opens at once with what it
  // showed last and is drawn again only when the server's answer differs (István, 2026-12-13). Any change forgets them.
  const KEPT = /^\/(duplicates|genres|artists|lyrics|albums|loose|names|changes|wrong-matches|origins)(\?|$)/, BOX = "cc-sound-care";
  const kept = new Map();  // url -> { data, fresh }
  let generation = 0, redrawSoon = 0;
  const box = () => (window.caches ? caches.open(BOX) : Promise.reject(new Error("no cache")));
  function forget() {
    generation++;
    kept.clear();
    if (window.caches) caches.delete(BOX).catch(() => {});
  }
  const stale = () => kept.forEach((k) => { k.fresh = false; });
  async function ask(url, body) {
    if (body !== undefined || !KEPT.test(url)) return fetched(url, body);
    const mine = generation;
    let have = kept.get(url);
    if (have && have.fresh) return have.data;
    if (!have) {
      try {
        const copy = await (await box()).match(url);
        if (copy && mine === generation) { have = { data: await copy.json(), fresh: false }; kept.set(url, have); }
      } catch (e) { /* nothing kept */ }
    }
    const network = fetched(url).then((data) => {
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
  const confirm = (message, label, work) => window.CCUI.confirm(message, { confirmLabel: label }).then((yes) => yes && work().catch(failed));
  // One request that may change many files: its count is read from the server while it runs.
  async function changing(heading, request) {
    const p = S.progress(heading);
    const poll = setInterval(() => ask("/job").then((j) => { if (j.edit.running) p.set(j.edit.done, j.edit.total); }).catch(() => {}), 700);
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
  const newest = () => ask("/changes").then((x) => x.changes[0]).catch(() => undefined);
  // Undo is offered for the newest change, unless that is still `before`: then this work wrote nothing of its own.
  async function applied(message, before) {
    await redraw();
    const last = await newest();
    toast(message, last && last.undo && last.batch !== before ? { actionLabel: "Undo", onAction: () => undo(last.batch) } : {});
  }
  async function undo(batch) {
    try {
      const got = await changing("Putting files back", () => ask("/changes/" + batch + "/undo", {}));
      await redraw();
      toast(window.t("%(what)s put back", { what: many(got.undone, "file") }) + (got.failed ? ", " + window.t("%(n)s could not be", { n: got.failed }) : ""));
    } catch (e) { failed(e); }
  }

  // ---------------------------------------------------------------- a window, as Curodav's
  function win({ title, body, primary, secondary = [], wide, onClose, dirty }) {
    let closed = false;
    const close = (sure) => {
      if (closed) return;
      // Typed changes are not thrown away without asking.
      if (sure !== true && dirty && dirty()) { window.CCUI.confirm("Discard your changes?", { confirmLabel: window.t("Discard") }).then((yes) => yes && close(true)); return; }
      closed = true;
      overlay.remove();
      document.removeEventListener("keydown", keys, true);
      if (onClose) onClose();
    };
    const keys = (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && go) { e.preventDefault(); go.click(); }
      else if (e.key === "Escape" && !document.querySelector(".snd-menu") && !window.CCUI.confirmOpen()) { e.stopPropagation(); close(); }
    };
    const go = primary ? h("button", { type: "button", class: "btn primary", onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      try { if ((await primary.work()) !== false) close(true); } catch (error) { failed(error); } finally { b.disabled = false; }
    } }, icon(primary.icon || "check"), " " + primary.label) : null;
    const split = go && primary.more ? h("div", { class: "btn-split" }, go, h("div", { class: "action-menu btn-split-more" },
      h("button", { type: "button", class: "action-menu-trigger btn primary btn-split-trigger", "aria-label": "More actions", "aria-haspopup": "true",
        onclick: (e) => { e.stopPropagation(); S.openMenu(e.currentTarget, primary.more); } }, icon("chevron-down")))) : go;
    if (split !== go) go.classList.add("btn-split-main");
    const box = h("div", { class: "modal-body" }, ...body.filter(Boolean));
    const overlay = h("div", { class: "modal-overlay is-open snd-care-window", onclick: (e) => { if (e.target === overlay) close(); } },
      h("div", { class: "modal" + (wide ? " is-wide" : ""), role: "dialog", "aria-modal": "true", "aria-label": title },
        h("div", { class: "modal-header" }, h("h1", {}, title)),
        h("button", { type: "button", class: "icon-btn snd-care-close", title: window.t("Close"), "aria-label": "Close", onclick: () => close() }, icon("x")),
        box,
        h("div", { class: "modal-footer" }, ...secondary, spacer(), h("button", { type: "button", class: "btn ghost", onclick: () => close() }, primary ? "Cancel" : "Close"), split)));
    document.addEventListener("keydown", keys, true);
    window.addEventListener("hashchange", () => close(true), { once: true });
    document.body.append(overlay);
    return { close, body: box, go };
  }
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
  // Curodav's searchable checkbox dropdown, one box both searching and adding. The names keep the order they were ticked in.
  const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();
  function artistPicker(names, label = "Artists", none = "None", changed = null) {
    // `typed`: a name in the search box not yet added with Enter or "Add". Save takes it (settle), so it is never lost.
    let chosen = [...names], panel = null, typed = "";
    const known = () => [...new Set(S.library().tracks.flatMap((t) => [...(t.artists || []), ...(t.album_artists || [])]))].sort((a, b) => a.localeCompare(b));
    const summary = h("span", { class: "ms-summary" });
    const paint = () => { summary.textContent = chosen.join(", ") || none; if (changed) changed([...chosen]); };
    const trigger = h("button", { type: "button", class: "btn snd-select multiselect-trigger", "aria-haspopup": "true", "aria-expanded": "false", "aria-label": label,
      onclick: () => (panel ? shut() : open()) }, summary, icon("chevron-down"));
    const outside = (e) => { if (!panel.contains(e.target) && !trigger.contains(e.target)) shut(); };
    const escape = (e) => { if (e.key === "Escape") { e.stopPropagation(); shut(); trigger.focus(); } };
    const moved = (e) => { if (!panel.contains(e.target)) shut(); };
    let release = null;
    function shut() {
      if (!panel) return;
      if (release) { release(); release = null; }
      panel.remove();
      panel = null;
      trigger.setAttribute("aria-expanded", "false");
      document.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("keydown", escape, true);
      document.removeEventListener("scroll", moved, true);
    }
    function open() {
      typed = "";
      const search = h("input", { type: "text", "aria-label": "Search or add artist", autocomplete: "off", spellcheck: "false" });
      const rows = h("div", {});
      const listed = [...chosen, ...known().filter((n) => !chosen.includes(n))];
      const tick = (name, on) => {
        chosen = on ? [...chosen.filter((n) => n !== name), name] : chosen.filter((n) => n !== name);
        if (!listed.includes(name)) listed.unshift(name);
        paint();
      };
      const take = (name) => { tick(name, true); search.value = ""; typed = ""; draw(); search.focus(); };
      const draw = () => {
        const typed = search.value.trim(), words = fold(typed);
        const shown = listed.filter((n) => fold(n).includes(words)).slice(0, 200);
        rows.replaceChildren(...shown.map((name) => {
          const box = h("input", { type: "checkbox" });
          box.checked = chosen.includes(name);
          box.addEventListener("change", () => tick(name, box.checked));
          return h("label", { class: "multiselect-option" }, box, h("span", {}, name));
        }));
        if (typed && !listed.some((n) => fold(n) === words)) {
          rows.append(h("button", { type: "button", class: "action-menu-item", onclick: () => take(typed) }, icon("plus"), h("span", {}, "Add " + typed)));
        }
      };
      search.addEventListener("input", () => { typed = search.value.trim(); draw(); });
      search.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || e.ctrlKey || e.metaKey) return;
        e.preventDefault();
        const typed = search.value.trim();
        if (typed) take(listed.find((n) => fold(n) === fold(typed)) || typed);
      });
      panel = h("div", { class: "multiselect-panel snd-menu snd-artist-panel is-open" }, h("span", { class: "search-field" }, icon("search"), search), rows);
      draw();
      document.body.append(panel);
      // Below the field, or above it when there is more room (rule F15).
      panel.style.width = trigger.getBoundingClientRect().width + "px";
      panel.style.maxHeight = "360px";
      window.CCUI.place(panel, { anchor: trigger });
      release = window.CCUI.floating.open(shut, { panel, anchor: trigger });
      trigger.setAttribute("aria-expanded", "true");
      document.addEventListener("pointerdown", outside, true);
      window.addEventListener("keydown", escape, true);
      document.addEventListener("scroll", moved, true);
      search.focus({ preventScroll: true });
    }
    paint();
    const settle = () => {
      if (!typed) return;
      const name = known().find((n) => fold(n) === fold(typed)) || typed;
      chosen = [...chosen.filter((n) => n !== name), name];
      typed = "";
      shut();
      paint();
    };
    return { value: () => [...chosen], set: (values) => { shut(); typed = ""; chosen = [...values]; paint(); }, shut, settle, typed: () => typed,
      el: h("label", { class: "field" }, h("span", {}, label), trigger) };
  }
  const DETAILS = [["title", "Title"], ["album", "Album"], ["albumartist", "Album artist"],
    ["tracknumber", "Track"], ["discnumber", "Disc"], ["date", "Date"]];
  S.editSong = async (song) => {
    // The window opens over the page, so the full-screen player is left first.
    const full = document.getElementById("full");
    if (!full.hidden) full.querySelector('[data-do="close-full"]').click();
    let have, words;
    try { [have, words] = await Promise.all([ask("/songs/" + song.id), ask("/lyrics/" + song.id)]); } catch (e) { failed(e); return; }
    const inputs = DETAILS.map(([key, name]) => {
      const input = h("input", { type: "text", name: key, autocomplete: "off", spellcheck: "false", inputmode: key.endsWith("number") ? "numeric" : false });
      input.value = have.tags[key];
      input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) w.go.click(); });
      return { key, input, el: h("label", { class: "field" }, h("span", {}, name), input) };
    });
    const genre = genreField(have.tags.genre, have.genres, null, "No genre", 3);
    const country = codeField("country", have.tags.releasecountry), language = codeField("language", have.tags.language);
    const people = artistPicker(have.artists);
    const before = JSON.stringify(people.value());
    const renamed = () => JSON.stringify(people.value()) !== before;
    const changes = () => {
      const out = {};
      for (const { key, input } of inputs) if (input.value.trim() !== have.tags[key]) out[key] = input.value.trim();
      if (genre.value() !== S.genreList({ genre: have.tags.genre }).join("; ")) out.genre = genre.value();
      if (country.value() !== have.tags.releasecountry) out.releasecountry = country.value();
      if (language.value() !== have.tags.language) out.language = language.value();
      return out;
    };
    const media = document.getElementById("song-media").content.cloneNode(true);
    const field = (name) => media.querySelector('[name="' + name + '"]');
    const cover = field("cover"), removeCover = field("remove_cover"), lyrics = field("lyrics"), upload = media.querySelector("[data-upload-input]");
    if (have.cover) {
      upload.setAttribute("data-upload-stored", "");
      upload.querySelector("[data-upload-value]").textContent = window.t("Current cover");
      upload.querySelector("[data-upload-clear]").hidden = false;
    }
    lyrics.value = words.synced || words.plain;
    const wordsBefore = lyrics.value;
    // The file's place sits beside the cover, above the lyrics.
    media.querySelector(".field").after(h("label", { class: "field" }, h("span", {}, "File"), h("span", { class: "snd-sub snd-song-file" }, have.path)));
    const dirty = () => Object.keys(changes()).length > 0 || renamed() || !!people.typed() || lyrics.value !== wordsBefore || cover.files.length > 0 || !!removeCover.value;
    const remove = () => confirm("Move " + (song.title || "this song") + " to the bin?", "Move to bin", async () => {
      await ask("/trash", { ids: [song.id] });
      w.close(true);
      await applied("Song moved to the bin");
    });
    // MusicBrainz's candidates, searched by the user's own words or recognised from the song's sound (AcoustID); one fills
    // the fields, and nothing is written until Save.
    let finder = null;
    const fill = (bySound) => {
      if (finder) { if (bySound) finder.listen().catch(failed); else finder.title.input.focus(); return; }
      const now = Object.fromEntries(inputs.map(({ key, input }) => [key, input.value.trim()]));
      const found = h("div", {});
      const use = (r) => {
        for (const { key, input } of inputs) if (r[key]) input.value = r[key];
        if (r.artists && r.artists.length) people.set(r.artists);
        toast(window.t("Filled from %(album)s. Check, then Save.", { album: r.album + (r.date ? " (" + r.date.slice(0, 4) + ")" : "") }));
      };
      const show = (got, none) => {
        const t = table({ rows: got.songs, none, cols: [["Title"], ["Artist"], ["Album"], ["Date", "96px"], ["Track", "56px"]],
          cells: (r) => [r.title, r.artist, r.album, r.date, r.tracknumber], open: use, menu: (r) => [["Use these details", () => use(r), { icon: "check" }]] });
        found.replaceChildren(...[instead(got, got.songs.length), t.el].filter(Boolean));
      };
      const search = async () => {
        const words = { title: finder.title.value(), artist: finder.artist.value(), album: finder.album.value() };
        if (!words.title) { toast("Type a title first"); return; }
        found.replaceChildren(empty("Asking MusicBrainz…"));
        let got;
        try { got = await ask("/match-songs?" + new URLSearchParams(words)); } catch (e) { found.replaceChildren(empty(e.message)); return; }
        show(got, "MusicBrainz knows no such song");
      };
      const listen = async () => {
        found.replaceChildren(empty("Listening to the song…"));
        let got;
        try { got = await ask("/identify/" + song.id); } catch (e) { found.replaceChildren(empty(e.message)); return; }
        show(got, "AcoustID does not know this sound");
      };
      finder = { title: textField("Title", now.title, () => search().catch(failed)), artist: textField("Artist", people.value()[0] || "", () => search().catch(failed)),
        album: textField("Album", now.album, () => search().catch(failed)), listen };
      const section = h("div", { class: "snd-care-finder" }, h("div", { class: "section-row" }, h("span", { class: "section-row-title" }, "MusicBrainz")),
        h("div", { class: "snd-care-search" }, finder.title.el, finder.artist.el, finder.album.el, btn("Search", "search", search),
          btn("By sound", "audio-lines", () => listen().catch(failed), "btn ghost")), found);
      w.body.append(section);
      section.scrollIntoView({ block: "start", behavior: "smooth" });
      (bySound ? listen() : search()).catch(failed);
    };
    const w = win({ title: window.t("Edit song"), dirty, onClose: people.shut,
      body: [h("div", { class: "snd-song-fields" }, inputs[0].el, inputs[1].el, people.el, ...inputs.slice(2).map((x) => x.el),
        h("label", { class: "field" }, h("span", {}, "Genres"), genre.el), h("label", { class: "field" }, h("span", {}, "Country"), country.el),
        h("label", { class: "field" }, h("span", {}, "Language"), language.el), media)],
      secondary: [btn("Delete track", "trash", remove, "btn ghost danger")],
      primary: { label: window.t("Save"), more: [["Fill from MusicBrainz", () => fill(false), { icon: "search" }], ["Recognise by its sound", () => fill(true), { icon: "audio-lines" }]], work: async () => {
        people.settle();
        if (!dirty()) return true;
        const out = changes();
        if (renamed()) out.artists = people.value();
        // Albums and artist pages follow the album artist: when it was one of the names taken away, the whole album may follow.
        const oldBoss = have.tags.albumartist, album = have.tags.album;
        let others = [];
        if (renamed() && !("albumartist" in out) && oldBoss && JSON.parse(before).includes(oldBoss) && !people.value().includes(oldBoss)) {
          const to = people.value()[0];
          const mates = S.library().tracks.filter((t) => t.id !== song.id && (t.albumartist || t.artist) === oldBoss && (t.album || "") === album);
          const what = album ? window.t("the album %(album)s", { album: q(album) }) + (mates.length ? " (" + many(mates.length + 1, "song") + ")" : "") : window.t("this song");
          if (to && await window.CCUI.confirm(window.t("Change the album artist of %(what)s from %(old)s to %(new)s too? Albums and artist pages follow the album artist.",
            { what, old: q(oldBoss), new: q(to) }), { confirmLabel: window.t("Change it too") })) {
            out.albumartist = to;
            others = mates.map((t) => t.id);
          }
        }
        if (lyrics.value !== wordsBefore) out.lyrics = lyrics.value;
        if (cover.files[0]) out.cover = await base64(cover.files[0]);
        else if (removeCover.value) out.cover = "";
        await ask("/songs/" + song.id, out);
        if (others.length) await changing("Writing the songs", () => ask("/bulk", { ids: others, changes: { albumartist: out.albumartist } }));
        await applied("Song saved into the file");
      } } });
    inputs[0].input.focus();
  };

  // ---------------------------------------------------------------- the same details for several songs
  const SHARED = [["albumartist", "Album artist", "albumartist"], ["album", "Album", "album"], ["date", "Date", "date"], ["discnumber", "Disc", "disc"]];
  S.editSongs = async (songs) => {
    if (songs.length < 2) { if (songs.length) S.editSong(songs[0]); return; }
    let genres;
    try { genres = (await ask("/genres")).allowed; } catch (e) { failed(e); return; }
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
    const coverBtn = h("button", { type: "button", class: "snd-add-cover", title: window.t("Change the cover"), "aria-label": window.t("Change the cover"),
      onclick: () => coverInput.click() }, art);
    let cover = null;
    coverInput.addEventListener("change", async () => {
      const file = coverInput.files[0];
      coverInput.value = "";
      if (!file) return;
      const cropped = window.CCAvatarCropper ? await window.CCAvatarCropper.crop(file, "square") : file;
      if (!cropped) return;  // Cancel in the crop editor keeps what was there
      cover = cropped;
      const reader = new FileReader();  // as a data: address: the page's rules allow no blob: pictures
      reader.onload = () => { art.querySelector("img")?.remove(); art.append(h("img", { alt: "", src: String(reader.result) })); };
      reader.readAsDataURL(cropped);
    });
    const coverField = h("div", { class: "field" }, h("span", {}, named("Cover", sameArt || songs.every((s) => !s.has_cover) ? "" : null)), h("div", {}, coverBtn, coverInput));
    const dirty = () => Object.keys(changes()).length > 0 || renamed() || !!cover;
    const w = win({ title: "Edit " + many(songs.length, "song"), dirty, onClose: people.shut,
      body: [hint("Only what you change is written, into every chosen song. Empty fields stay as each song has them."),
        h("div", { class: "snd-song-fields" }, coverField, people.el, ...inputs.map((x) => x.el), h("label", { class: "field" }, h("span", {}, "Genres"), genre.el),
          ...codes2.map((c) => h("label", { class: "field" }, h("span", {}, c.name), c.field.el)))],
      primary: { label: window.t("Save"), work: async () => {
        if (!dirty()) return true;
        const picture = cover ? await base64(cover) : null;
        const got = await changing("Writing the songs", () => ask("/bulk", { ids: songs.map((s) => s.id), changes: changes(), artists: renamed() ? people.value() : null, cover: picture }));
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
  function table(o) {
    const chosen = new Set(), page = o.page || 300, selectable = !!(o.bulk && o.bulk.length);
    const can = (r) => !o.off || !o.off(r);
    const tracks = [selectable ? "22px" : null, ...o.cols.map((c) => c[1] || "minmax(0,1fr)"), o.menu ? "32px" : null].filter(Boolean).join(" ");
    // Set through the style object: the page allows no inline style attributes.
    const grid = (el) => { el.style.setProperty("--cols", tracks); return el; };
    const lines = new Map();
    let query = "", drawn = 0, current = null;
    const count = h("span", { class: "book-bar-count", role: "status" });
    const bar = selectable ? h("div", { class: "book-bar snd-care-bulk", role: "toolbar", "aria-label": "Selected", hidden: true }, count,
      ...o.bulk.map(([label, name, work]) => btn(label, name, () => work(rows().filter((r) => chosen.has(r))), "btn ghost btn-sm" + (name === "trash" ? " danger" : ""))),
      h("span", { class: "book-bar-sep" }),
      h("button", { type: "button", class: "icon-btn", title: window.t("Clear the selection"), "aria-label": "Clear the selection", onclick: () => { chosen.clear(); paint(); } }, icon("x"))) : null;
    const rows = () => o.rows;
    const shown = () => o.rows.filter((r) => !query || (o.text ? o.text(r) : "").toLowerCase().includes(query));
    const all = selectable ? h("button", { type: "button", class: "explorer-check", title: window.t("Select all"), "aria-label": "Select all", onclick: () => {
      const visible = shown().filter(can), every = visible.length && visible.every((r) => chosen.has(r));
      visible.forEach((r) => (every ? chosen.delete(r) : chosen.add(r)));
      paint();
    } }, icon("check")) : null;
    const list = h("div", { class: "explorer-table snd-care-list" + (selectable ? " is-selectable" : ""), role: "listbox", "aria-multiselectable": selectable ? "true" : false },
      grid(h("div", { class: "explorer-thead" }, all, o.cols.map((c) => h("span", {}, c[0])), o.menu ? h("span", {}) : null)));
    const more = h("button", { type: "button", class: "btn ghost btn-sm snd-care-more", onclick: () => draw() }, "Show more");
    list.append(more);

    function focus(el, r) {
      list.querySelectorAll(".is-current").forEach((x) => x.classList.remove("is-current"));
      el.classList.add("is-current");
      current = r;
    }
    function menuAt(el, r, anchor, point) {
      const entries = o.menu(r);
      if (!entries.length) return;
      focus(el, r);
      S.openMenu(anchor, entries, undefined, point);
    }
    function rename(el, r) {
      const cell = el.querySelector(".explorer-name");
      const old = cell.textContent, field = h("input", { type: "text", class: "snd-care-rename", "aria-label": "New name" });
      field.value = old;
      cell.replaceChildren(field);
      field.focus();
      field.select();
      let finished = false;
      const finish = (save) => {
        if (finished) return;
        finished = true;
        const value = field.value.trim();
        cell.replaceChildren(h("span", { class: "explorer-item-title" }, old));
        el.focus();
        if (save && value && value !== old) o.rename(r, value);
      };
      field.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
      field.addEventListener("blur", () => finish(true));
      field.addEventListener("dblclick", (e) => e.stopPropagation());
    }
    function line(r) {
      const cells = o.cells(r).map((c, i) => (i === 0 ? h("span", { class: "explorer-name" }, c instanceof Node ? c : h("span", { class: "explorer-item-title", title: String(c) }, String(c)))
        : h("span", { class: "explorer-cell", title: c instanceof Node ? false : String(c),
        // On a phone the headings are gone, so a bare figure or the new file name says what it is.
        "data-label": o.cols[i][0] === "Will be" || /^(\d+( ♥)?|Yes|No)$/.test(String(c)) ? o.cols[i][0] : false }, c instanceof Node ? c : String(c))));
      const hasMenu = o.menu && o.menu(r).length;
      const el = grid(h("div", { class: "explorer-item explorer-tr" + (can(r) ? "" : " is-off"), tabindex: 0, role: "option", "aria-selected": "false" },
        selectable ? (can(r) ? h("button", { type: "button", class: "explorer-check", "aria-label": "Select", onclick: (e) => { e.stopPropagation(); toggle(r); } }, icon("check")) : h("span", { class: "explorer-check-gap" })) : null,
        cells[0], h("span", { class: "snd-care-rest" }, ...cells.slice(1)),
        o.menu ? (hasMenu ? h("button", { type: "button", class: "icon-btn", title: window.t("Actions"), "aria-label": "Actions", "aria-haspopup": "true",
          onclick: (e) => { e.stopPropagation(); menuAt(el, r, e.currentTarget); } }, icon("more")) : h("span", {})) : null));
      el.addEventListener("click", (e) => {
        if (e.target.closest("button, input")) return;
        if ((e.ctrlKey || e.metaKey) && selectable && can(r)) toggle(r); else focus(el, r);
      });
      el.addEventListener("dblclick", (e) => {
        if (e.target.closest("button, input")) return;
        if (o.rename && e.target.closest(".explorer-name")) rename(el, r);
        else if (o.open && can(r)) o.open(r);
      });
      el.addEventListener("contextmenu", (e) => {
        if (!o.menu || e.shiftKey) return;
        e.preventDefault();
        e.stopPropagation();
        menuAt(el, r, el, { x: e.clientX, y: e.clientY });
      });
      el.addEventListener("keydown", (e) => {
        if (e.target !== el) return;
        if (e.key === "Enter" && o.open && can(r)) { e.preventDefault(); o.open(r); }
        else if (e.key === "F2" && o.rename) { e.preventDefault(); rename(el, r); }
        else if (e.key === " " && selectable && can(r)) { e.preventDefault(); toggle(r); }
        else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const next = e.key === "ArrowDown" ? el.nextElementSibling : el.previousElementSibling;
          if (next && next.classList.contains("explorer-tr")) { next.focus(); focus(next, [...lines].find(([, x]) => x === next)[0]); }
        }
      });
      lines.set(r, el);
      return el;
    }
    function draw(reset) {
      if (reset) { list.querySelectorAll(".explorer-tr, .snd-care-none").forEach((x) => x.remove()); drawn = 0; }
      const items = shown();
      items.slice(drawn, drawn + page).forEach((r) => list.insertBefore(lines.get(r) || line(r), more));
      drawn = Math.min(items.length, drawn + page);
      more.hidden = drawn >= items.length;
      if (!items.length) list.insertBefore(h("div", { class: "snd-care-none" }, query ? "Nothing matches" : o.none || "Nothing here"), more);
      paint();
    }
    function toggle(r) { if (chosen.has(r)) chosen.delete(r); else chosen.add(r); paint(); }
    function paint() {
      lines.forEach((el, r) => { const on = chosen.has(r); el.classList.toggle("selected", on); el.setAttribute("aria-selected", String(on)); });
      if (all) { const visible = shown().filter(can); all.classList.toggle("is-on", visible.length > 0 && visible.every((r) => chosen.has(r))); }
      if (bar) { bar.hidden = !chosen.size; count.textContent = chosen.size + " selected"; }
    }
    draw();
    return { el: h("div", { class: "snd-care-table" }, list, bar), filter: (text) => { query = text.trim().toLowerCase(); draw(true); },
      rename: (r) => { const el = lines.get(r); if (el) rename(el, r); }, current: () => current };
  }

  function switchRow(name, text, on, changed, note) {
    const node = document.getElementById("switch").content.firstElementChild.cloneNode(true), input = node.querySelector("input");
    input.checked = on;
    input.setAttribute("aria-label", text);
    input.addEventListener("change", () => changed(input.checked, input));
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
    const got = await changing("Changing the genre", () => ask("/genres", { from, to }));
    await applied(to ? many(got.changed, "song") + " now " + S.genreList({ genre: to }).map(q).join(", ") : "Genre removed from " + many(got.changed, "song"));
  };
  const setArtist = async (s, to) => {
    const got = await changing("Changing the artist", () => ask("/artists", { kind: s.kind, from: s.from, to }));
    await applied(many(got.changed, "song") + " changed");
  };
  const proposals = {
    genre: (s) => ({ key: "genre:" + s.from.join("|") + ">" + s.to, icon: "tags", title: "Merge " + s.from.map(q).join(", ") + " into " + q(s.to),
      hint: "The same genre, spelled differently · " + many(s.songs, "song") + " change", label: window.t("Merge"), work: () => setGenre(s.from, s.to) }),
    artist: (s) => ({ key: "artist:" + s.kind + ":" + s.from.join("|") + ">" + s.to, icon: s.kind === "guests" ? "users" : "user",
      title: s.kind === "guests" ? "Keep " + q(s.to) + " as the artist of " + q(s.from[0]) : "Write " + s.from.map(q).join(", ") + " as " + q(s.to),
      hint: (s.kind === "guests" ? "The guests move to the ARTISTS tag" : s.kind === "alike" ? "Probably one artist, written two ways" : "One artist, spelled differently") + " · " + many(s.ids.length, "song"),
      label: window.t("Apply"), work: () => setArtist(s, s.to) }),
    wrong: (list) => ({ key: "wrong:" + list.map((w) => w.change).join(","), icon: "rotate-ccw",
      title: "Put back " + many(list.length, "song") + " matched to another song or album",
      hint: "A MusicBrainz match changed " + (list.length === 1 ? q(list[0].was.title) + " into " + q(list[0].title) + " on " + q(list[0].album) : "their title or album to ones they are not") + " · they get their own details back",
      label: window.t("Review"), work: () => wrongWindow(list) }),
    duplicate: (g) => ({ key: "dup:" + g.map((s) => s.id).sort().join(","), icon: "copy", title: g[0].title + " · " + g[0].artist,
      hint: g.length + " copies: " + g.map((s) => s.format).join(", ") + " · keep one, the others go to the bin", label: window.t("Review"), work: () => duplicateWindow(g) }),
  };
  function proposalCard(items, title) {
    const open = items.filter((p) => !skipped().has(p.key));
    if (!open.length) return [];
    const { badge, label } = S.look;
    const card = h("div", { class: "card snd-care-proposals" }, open.map((p) => {
      const row = h("div", { class: "settings-field-row" }, badge(p.icon), label(p.title, p.hint), h("span", { class: "spacer" }),
        h("button", { type: "button", class: "btn ghost", onclick: () => { skip(p.key, true); row.remove(); if (!card.children.length) S.render(); } }, "Skip"),
        btn(p.label, p.label === "Review" ? "eye" : "check", p.work, "btn primary"));
      return row;
    }));
    return [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, title), h("span", { class: "section-row-count" }, String(open.length))), card];
  }

  // ---------------------------------------------------------------- work that goes on by itself on the server
  let following = false;
  async function follow() {
    if (following) return;
    let job = await ask("/job");
    if (!job.running) return;
    following = true;
    const p = S.progress(job.name), earlier = await newest();
    try {
      while (job.running) {
        p.set(job.done, job.total, job.note);
        await new Promise((resolve) => setTimeout(resolve, 1000));
        job = await ask("/job").catch(() => job);
      }
    } finally { p.end(); following = false; }
    await applied(job.message, earlier && earlier.batch);
  }

  // ---------------------------------------------------------------- to review
  async function review(body) {
    const [dup, gen, art, lyr, alb, loose, wrong, orig] = await Promise.all([ask("/duplicates"), ask("/genres"), ask("/artists"), ask("/lyrics"), ask("/albums"), ask("/loose"),
      ask("/wrong-matches").catch(() => ({ songs: [] })), ask("/origins").catch(() => ({ artists: [], albums: [] }))]);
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
    const found = await ask("/origins");
    const people = table({ rows: found.artists, text: (a) => a.name, none: "Every artist has a country", cols: [["Artist"], ["Songs", "100px"], ["Country", "150px"]],
      cells: (a) => [a.name, many(a.songs, "song"), pickButton("country", "Country of " + a.name, async (c, name) => {
        try { await ask("/origins/artist", { name: a.name, country: c }); await redraw(); toast(window.t("%(who)s is from %(where)s", { who: a.name, where: name })); } catch (e) { failed(e); }
      })] });
    const records = table({ rows: found.albums, text: (a) => a.album + " " + a.artist, none: "Every album has a language", cols: [["Album"], ["Songs", "100px"], ["Language", "150px"]],
      cells: (a) => [(a.album || window.t("No album")) + " · " + a.artist, many(a.ids.length, "song"), pickButton("language", "Language of " + (a.album || a.artist), async (c, name) => {
        try {
          const got = await changing("Writing the songs", () => ask("/origins/album", { ids: a.ids, language: c }));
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
    await S.each("Moving copies to the bin", groups, async (g) => { moved += (await ask("/trash", { ids: g.ids, keep: g.keep })).removed; });
    await applied(many(moved, "file") + " moved to the bin");
  };
  // Songs a match made into other songs (István, 2026-12-17): each ticked one gets the details it had back.
  function wrongWindow(list) {
    const back = new Set(list.map((w) => w.change));
    const said = (d) => d.title + " · " + d.artist + (d.album ? " · " + d.album : "");
    const t = table({ rows: list, cols: [["Had"], ["Has now"], ["Put back", "72px"]],
      cells: (w) => {
        const box = h("input", { type: "checkbox", "aria-label": "Put back " + w.was.title });
        box.checked = back.has(w.change);
        box.addEventListener("change", () => { if (box.checked) back.add(w.change); else back.delete(w.change); });
        return [said(w.was), said(w), box];
      } });
    win({ title: window.t("Songs matched to the wrong album"), wide: true,
      body: [hint("A MusicBrainz match wrote another song's or album's details into these files. Putting them back restores their own title, artist, album, numbers and cover, and can be undone."), t.el],
      primary: { label: window.t("Put back"), icon: "rotate-ccw", work: async () => {
        if (!back.size) { toast("Tick a song first"); return false; }
        const got = await changing("Putting songs back", () => ask("/wrong-matches/put-back", { changes: [...back] }));
        await applied(many(got.changed, "song") + " put back");
      } } });
  }
  function duplicateWindow(group) {
    let keep = group[0].id;
    const name = "keep-" + Math.random().toString(36).slice(2);
    const t = table({ rows: group, cols: [["File"], ["Format", "70px"], ["Size", "80px"], ["Length", "64px"], ["Plays", "60px"], ["Keep", "52px"]],
      cells: (s) => {
        const radio = h("input", { type: "radio", name, "aria-label": "Keep " + s.path });
        radio.checked = s.id === keep;
        radio.addEventListener("change", () => { keep = s.id; });
        return [s.path, s.format, (s.size / 1048576).toFixed(1) + " MB", clock(s.duration), String(s.plays) + (s.favourite ? " ♥" : ""), radio];
      } });
    win({ title: group[0].title + " · " + group[0].artist, wide: true,
      body: [hint("Choose the copy to keep. It takes over the playlists, plays and like of the others, which go to the bin and can be put back."), t.el],
      primary: { label: window.t("Keep it, bin the others"), icon: "check", work: () => binOthers([{ keep, ids: group.map((s) => s.id).filter((id) => id !== keep) }]) } });
  }
  async function duplicates(body) {
    const found = await ask("/duplicates?" + new URLSearchParams(match));
    const rows = found.groups.map((g) => ({ g, title: g[0].title, artist: g[0].artist }));
    const best = (rs) => rs.map(({ g }) => ({ keep: g[0].id, ids: g.slice(1).map((s) => s.id) }));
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
      win({ title: window.t("What counts as a copy"), body: [h("div", { class: "card" }, ...boxes)] });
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
    const found = await ask("/genres");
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
        const got = await changing("Merging artists", () => ask("/artists", { kind: "merge", from: names, to }));
        const gone = names.filter((n) => n !== to);
        await applied(window.t(gone.length === 1 ? "%(names)s is now %(to)s" : "%(names)s are now %(to)s", { names: gone.map(q).join(", "), to: q(to) }) + " · " + many(got.changed, "song"));
      } } });
    picked(start);
  }
  S.mergeArtists = (name) => mergeWindow(name ? [name] : []);
  const KINDS = { guests: ["Guests", "purple"], spelling: ["Spelling", "blue"], alike: ["Alike", "yellow"] };
  async function artists(body) {
    const found = await ask("/artists");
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
        await S.each("Changing artists", rs, (s) => ask("/artists", { kind: s.kind, from: s.from, to: s.to }));
        await applied(many(rs.length, "change") + " applied; History has each one");
      }]] });
    const { badge, label } = S.look;
    const merged = found.merges.length ? [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, "Merged names"),
      h("span", { class: "section-row-count" }, String(found.merges.length))),
    h("div", { class: "card" }, found.merges.map((m) => h("div", { class: "settings-field-row" }, badge("git-merge"),
      label(m.from.map(q).join(", ") + " → " + q(m.to), window.t("Merged %(when)s", { when: new Date(m.at).toLocaleDateString() })), spacer(),
      btn("Undo", "rotate-ccw", async () => {
        const got = await changing("Putting files back", () => ask("/artists/merges/" + encodeURIComponent(m.batch) + "/undo", {}));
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
      const found = await ask("/lyrics/" + song.id + "/search");
      const use = (r) => { text.value = r.synced || r.plain; text.scrollTop = 0; toast("Put in the editor; Save to keep it"); };
      const t = table({ rows: found.results, none: "LRCLIB has nothing for this song", cols: [["Title"], ["Artist"], ["Length", "64px"], ["Kind", "100px"]],
        cells: (r) => [r.title, r.artist, clock(r.duration), pill(r.synced ? "Timed" : "Words only", r.synced ? "green" : "blue")],
        open: use, menu: (r) => [["Use these lyrics", () => use(r), { icon: "check" }]] });
      results.replaceChildren(...[h("div", { class: "section-row" }, h("span", { class: "section-row-title" }, "Found online")), instead(found, found.results.length), t.el,
        hint("Double click a result to use it.")].filter(Boolean));
    };
    const w = win({ title: song.title + " · " + song.artist, wide: true,
      body: [hint("Lines starting with a time, such as [00:12.00], make timed lyrics that follow the song."), text, results],
      secondary: [btn("Search online", "search", find, "btn ghost"),
        song.state !== "none" ? btn("Delete lyrics", "trash", async () => { await ask("/lyrics/" + song.id, { text: "" }); w.close(); await applied("Lyrics deleted"); }, "btn ghost danger") : null].filter(Boolean),
      primary: { label: window.t("Save"), work: async () => { await ask("/lyrics/" + song.id, { text: text.value }); await applied("Lyrics saved into the file"); } } });
    ask("/lyrics/" + song.id).then((have) => { text.value = have.synced || have.plain; text.focus(); }).catch(failed);
    if (searchNow) find().catch(failed);
  }
  async function lyrics(body) {
    const found = await ask("/lyrics"), counts = found.counts;
    const rows = found.songs.filter((s) => state === "all" || s.state === state).sort((a, b) => a.artist.localeCompare(b.artist) || a.title.localeCompare(b.title));
    const lookUp = (ids) => {
      if (!ids.length) { toast("No such songs"); return; }
      if (!found.online) { toast("Turn on online lyrics first", { variant: "error" }); onlineWindow(found.online); return; }
      confirm("Look up " + many(ids.length, "song") + " on LRCLIB and write what it finds into the files? It receives artist, title, album and length.", "Look up", async () => {
        await ask("/fetch-lyrics", { ids });
        await follow();
      });
    };
    const removeAll = (rs) => confirm("Delete the lyrics of " + many(rs.length, "song") + "?", "Delete", async () => {
      await S.each("Deleting lyrics", rs, (s) => ask("/lyrics/" + s.id, { text: "" }));
      await applied("Lyrics deleted from " + many(rs.length, "song"));
    });
    const t = table({ rows, text: (s) => s.title + " " + s.artist + " " + s.album, none: "No songs here",
      cols: [["Title"], ["Artist"], ["Album"], ["Lyrics", "110px"]],
      cells: (s) => [s.title, s.artist, s.album, pill(...STATES[s.state])],
      open: (s) => lyricsWindow(s),
      menu: (s) => [["Edit lyrics", () => lyricsWindow(s), { key: "Enter" }], ["Find online…", () => lyricsWindow(s, true), { icon: "search" }],
        ["Edit details…", () => S.editSong(s), { icon: "pencil" }],
        ...(s.state !== "none" ? [null, ["Delete lyrics", () => removeAll([s])]] : [])],
      bulk: [["Look up online", "search", (rs) => lookUp(rs.map((s) => s.id))], ["Delete lyrics", "trash", removeAll]] });
    const tile = (key, label) => h("button", { type: "button", class: "snd-figure" + (state === key ? " is-on" : ""), "aria-pressed": String(state === key),
      onclick: () => { state = state === key ? "all" : key; S.render(); } }, h("span", { class: "snd-sub" }, label), h("strong", {}, String(counts[key])));
    body.replaceChildren(h("div", { class: "snd-figures" }, tile("synced", "Timed lyrics"), tile("plain", "Words only"), tile("none", "No lyrics")), t.el);
    body.ccFilter = t.filter;
    body.ccAction = { label: window.t("Look up online"), icon: "download", menu: () => [
      ["Songs without lyrics (" + counts.none + ")", () => lookUp(found.songs.filter((s) => s.state === "none").map((s) => s.id))],
      ["Timed lyrics for words-only songs (" + counts.plain + ")", () => lookUp(found.songs.filter((s) => s.state === "plain").map((s) => s.id))]] };
    body.ccRules = () => onlineWindow(found.online);
  }
  function onlineWindow(on) {
    win({ title: window.t("Lyrics"), body: [h("div", { class: "card" }, switchRow("cloud-off", "Look for lyrics online", on, async (value, input) => {
      const resp = await fetch("/sound/data/lyrics-online", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: value }) });
      if (!resp.ok) { input.checked = !value; failed(new Error("The setting could not be saved")); return; }
      S.render();
    }, "Sends a song's artist, title, album and length to LRCLIB."))] });
  }

  // ---------------------------------------------------------------- albums on MusicBrainz
  let unmatched = true, ownShown = false;
  const LOOKED = { choice: ["Needs a choice", "yellow"], none: ["Not found", "red"], own: ["Own details", "gray"] };
  // An album MusicBrainz lacks keeps its own details and is never matched by itself again (István, 2026-12-16).
  const keepOwn = async (list, own = true) => {
    await ask("/albums/own", { albums: list.map((a) => [a.artist, a.album]), own });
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
      try { got = await ask("/match?" + new URLSearchParams({ ...words, tracks: a.ids.length })); } catch (e) { results.replaceChildren(empty(e.message)); return; }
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
    const w = win({ title: a.album + " · " + a.artist, wide: true, body: [h("div", { class: "snd-care-search" }, fields.artist.el, fields.album.el,
      btn("Search", "search", search)), results],
      secondary: a.state === "own" ? [] : [btn("Keep my own details", "lock", async () => { await keepOwn([a]); w.close(true); }, "btn ghost")],
      primary: { label: window.t("Use this release"), work: async () => {
        const r = shown || (t && t.current());
        if (!r) { toast("Choose a release first"); return false; }
        if (!shown && r.tracks !== a.ids.length) { pairing(r, await ask("/match/pairs", { ids: a.ids, release: r.id })); return false; }
        const got = await changing("Writing the album", () => ask("/match", { ids: a.ids, release: r.id }));
        await applied(many(got.changed, "song") + " written");
      } } });
    search().catch(failed);
  }
  async function albums(body) {
    const found = await ask("/albums");
    const rows = found.albums.filter((a) => !unmatched || (!a.matched && (ownShown || a.state !== "own")));
    const left = found.albums.filter((a) => !a.matched && a.state !== "own");
    const matchMany = (list) => {
      if (!list.length) { toast("Every album is matched"); return; }
      confirm("Match " + many(list.length, "album") + " on MusicBrainz? A release is written only when it clearly fits; the others wait for your choice.", "Match", async () => {
        await ask("/match-albums", list === left ? {} : { albums: list.map((a) => [a.artist, a.album]) });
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
    body.ccRules = () => win({ title: window.t("Albums shown"), body: [h("div", { class: "card" },
      switchRow("disc-3", "Only albums not matched", unmatched, (on) => { unmatched = on; S.render(); }),
      switchRow("lock", "Albums with their own details", ownShown, (on) => { ownShown = on; S.render(); }, "Shown among the albums not matched"))] });
  }

  // ---------------------------------------------------------------- single songs on MusicBrainz
  // Songs with no release yet, often "Unknown artist" or "Unknown album" with only a title (István, 2026-12-16): recognised
  // by their sound first, then their title; the original studio album is offered first. Only the details change, never the place.
  let onlyBare = false, songsOwnShown = false;
  const keepOwnSongs = async (list, own = true) => {
    await ask("/loose-own", { ids: list.map((x) => x.id), own });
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
      try { show(await ask("/loose/" + s.id + "/find?" + new URLSearchParams(words)), "MusicBrainz knows no such song"); } catch (e) { results.replaceChildren(empty(e.message)); }
    };
    const listen = async () => {
      results.replaceChildren(empty("Listening to the song…"));
      try { show(await ask("/loose/" + s.id + "/find?sound=1"), "AcoustID does not know this sound"); } catch (e) { results.replaceChildren(empty(e.message)); }
    };
    const fields = { title: textField("Title", s.title, () => search().catch(failed)), artist: textField("Artist", known(s.artist), () => search().catch(failed)),
      album: textField("Album", known(s.album), () => search().catch(failed)) };
    const w = win({ title: (s.title || s.path) + (known(s.artist) ? " · " + s.artist : ""), wide: true,
      body: [h("div", { class: "snd-care-search" }, fields.title.el, fields.artist.el, fields.album.el, btn("Search", "search", search),
        btn("By sound", "audio-lines", () => listen().catch(failed), "btn ghost")), hint(window.t("File: %(path)s", { path: s.path })), results],
      secondary: s.state === "own" ? [] : [btn("Keep my own details", "lock", async () => { await keepOwnSongs([s]); w.close(true); }, "btn ghost")],
      primary: { label: window.t("Use this song"), work: async () => {
        const r = t && t.current();
        if (!r) { toast("Choose a row first"); return false; }
        await changing("Writing the song", () => ask("/loose/" + s.id, { row: r }));
        await applied(window.t("%(title)s written from %(album)s", { title: q(r.title), album: q(r.album) }));
      } } });
    (listens ? listen() : search()).catch(failed);
  }
  async function songs(body) {
    const found = await ask("/loose");
    const rows = found.songs.filter((x) => (!onlyBare || x.bare) && (songsOwnShown || x.state !== "own"));
    const left = found.songs.filter((x) => x.state !== "own");
    const matchMany = (list) => {
      if (!list.length) { toast("Every song is matched"); return; }
      const how = found.listens ? window.t("Each is recognised by its sound first, then by its title.")
        : window.t("Each is found by its title; an AcoustID key in Settings, Library lets Curodav recognise songs by their sound.");
      confirm(window.t("Match %(what)s on MusicBrainz? A song is written only when it clearly fits; the others wait for your choice.", { what: many(list.length, "song") }) + " " + how, "Match", async () => {
        await ask("/match-loose", list === left ? {} : { ids: list.map((x) => x.id) });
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
    body.ccRules = () => win({ title: window.t("Songs shown"), body: [h("div", { class: "card" },
      switchRow("circle-help", "Only songs missing details", onlyBare, (on) => { onlyBare = on; S.render(); }, "Unknown artist or album"),
      switchRow("lock", "Songs with their own details", songsOwnShown, (on) => { songsOwnShown = on; S.render(); }))] });
  }

  // ---------------------------------------------------------------- file names
  let patterns = { folder: "", file: "" };
  async function names(body) {
    const found = await ask("/names?" + new URLSearchParams(patterns));
    const ready = found.moves.filter((m) => !m.clash);
    const go = (ids) => confirm("Rename and move " + many(ids.length, "file") + "? Lyrics and covers go along, and a synced folder does the same on your computer.", "Rename", async () => {
      const got = await changing("Renaming files", () => ask("/names", { folder: found.folder, file: found.file, ids }));
      patterns = { folder: "", file: "" };
      await applied(many(got.moved, "file") + " renamed");
    });
    const patternWindow = () => {
      const folder = h("input", { type: "text", "aria-label": "Folders", autocomplete: "off", spellcheck: "false" }), file = h("input", { type: "text", "aria-label": "File name", autocomplete: "off", spellcheck: "false" });
      folder.value = found.folder;
      file.value = found.file;
      win({ title: window.t("File name pattern"), body: [h("label", { class: "field" }, h("span", {}, "Folders"), folder), h("label", { class: "field" }, h("span", {}, "File name"), file),
        hint("Use {albumartist} {artist} {album} {title} {tracknumber:02d} {discnumber} {year} {genre}. A / makes a folder.")],
        primary: { label: window.t("Preview"), icon: "eye", work: async () => {
          const next = { folder: folder.value, file: file.value };
          await ask("/names?" + new URLSearchParams(next));
          patterns = next;
          S.render();
        } } });
    };
    const t = table({ rows: found.moves, off: (m) => m.clash, text: (m) => m.from + " " + m.to, none: "Every file is already where the pattern puts it",
      cols: [["Now"], ["Will be"], ["", "100px"]],
      cells: (m) => [m.from, m.to, m.clash ? pill("Name taken", "red") : pill("Ready", "green")],
      menu: (m) => [["Edit details…", () => S.editSong(m), { icon: "pencil" }]],
      bulk: [["Rename", "check", (rs) => go(rs.map((m) => m.id))]] });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = ready.length ? { label: "Rename all " + ready.length, icon: "check", work: () => go(ready.map((m) => m.id)) } : null;
    body.ccRules = patternWindow;
  }

  // ---------------------------------------------------------------- history and bin
  async function changes(body) {
    const found = await ask("/changes");
    const t = table({ rows: found.changes, text: (c) => c.summary, none: "No changes yet",
      cols: [["Change"], ["When", "170px"], ["Files", "70px"], ["", "100px"]],
      cells: (c) => [c.summary, new Date(c.at).toLocaleString(), String(c.files), c.undo ? pill("Done", "green") : pill("Undone", "gray")],
      menu: (c) => (c.undo ? [["Undo", () => undo(c.batch)]] : []) });
    body.replaceChildren(t.el);
    body.ccFilter = t.filter;
    body.ccAction = found.bin ? { label: "Empty the bin (" + (found.bin / 1048576).toFixed(1) + " MB)", icon: "trash",
      work: () => confirm("Delete everything in the bin for good? This cannot be undone.", "Delete", async () => {
        await ask("/bin/empty", {});
        await redraw();
        toast("The bin is empty");
      }) } : null;
  }

  const DRAW = { "": review, duplicates, genres, artists, lyrics, albums, songs, origins, names, changes };
  // per section: the element on screen, the markup it was last drawn as, what was typed, and its bar's buttons
  const pages = new Map(), lastIn = {};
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
    const [tab, keys] = TABS.find(([, list]) => list.includes(key));
    lastIn[tab] = key;
    const { action, rules } = page;
    // Drawn again only when something in it changed, so an open menu and the keyboard's place stay.
    const mark = [key, action && action.label, !!rules].join("|");
    S.header(mark,
      h("nav", { class: "segmented snd-tabs", "aria-label": "Library care" }, TABS.map(([name, list]) => {
        const to = lastIn[name] !== undefined ? lastIn[name] : list[0];
        return h("a", { class: "seg-btn" + (name === tab ? " active" : ""), href: to ? "#/care/" + to : "#/care", "aria-current": name === tab ? "page" : false }, name);
      })),
      keys.length > 1 ? picker("snd-pick-sub", key, () => entries(keys, key)) : null,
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
