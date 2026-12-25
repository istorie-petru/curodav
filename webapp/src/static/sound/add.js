/* Add songs: the shared Add window (ui/kit/add.js). Files are listed and sent first; then the songs of one album share one page and
   the others have a page each: the details on the left, read from the file, and MusicBrainz on the right, whose pick fills them. Add
   writes them into the file and puts it in the music by Library care's folder and file name patterns (music_add.py). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, toast, many } = S;
  const failed = (e) => toast(e.message, { variant: "error" });
  const stem = (name) => String(name || "").replace(/\.[^.]+$/, "").trim();
  const api = S.api;
  const base64 = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(new Error("The file could not be read"));
    reader.readAsDataURL(file);
  });
  const FIELDS = { title: ["type", "Title"], album: ["disc-3", "Album"], albumartist: ["user", "Album artist"], tracknumber: ["hash", "Track"], discnumber: ["disc", "Disc"], date: ["calendar", "Year"] };
  // One text of the details: its input and its row.
  const textRow = (name, value) => {
    const [glyph, label] = FIELDS[name], input = cd.add.text(name, value, ["tracknumber", "discnumber", "date"].includes(name));
    return { input, el: cd.openRow(glyph, window.t(label), input) };
  };
  const waits = (glyph, name, control, on) => ({ el: cd.openRow(glyph, window.t(name), control), name: window.t(name), icon: glyph, on: !!on }); // under "Add a detail" until it has a value

  // Songs of one album, by their own details: the album artist (else the first artist) and the album's name.
  const albumOf = (read) => (read.tags.album ? (read.tags.albumartist || read.artists[0] || read.tags.artist || "") + "\u001f" + read.tags.album : "");
  // The window's pages: every album with two songs or more on one page (István, 2026-12-13), then the other songs one by one.
  function plan(reads) {
    const groups = new Map();
    for (const r of reads) { const key = albumOf(r); if (!groups.has(key)) groups.set(key, []); groups.get(key).push(r); }
    const albumPages = [], songPages = [];
    for (const [key, list] of groups) {
      if (key && list.length > 1) albumPages.push({ kind: "album", reads: list });
      else list.forEach((r) => songPages.push({ kind: "song", read: r }));
    }
    return [...albumPages, ...songPages];
  }
  const number = (v) => parseInt(v, 10) || 0;

  let adding = null; // the open Add window
  const AUDIO = /\.(mp3|flac|m4a|ogg|opus|wav)$/i;
  const isSong = (f) => AUDIO.test(f.name) || (f.type || "").startsWith("audio/");
  S.addSong = (files, skipped) => {
    S.closeMenu();
    const reads = new Map(); // file -> what the server read in it, with the token it waits under
    const dropToken = (token) => { api.musicCareDropSong({ waiting: token }).catch(() => {}); };
    const tokens = (page) => (page.kind === "album" ? page.reads : [page.read]).map((r) => r.token);
    adding = cd.window.add({ title: window.t("Add songs"), label: window.t("Drop songs, an album or a folder here, or choose them"), formats: "MP3, FLAC, M4A, OGG, OPUS, WAV", accept: ".mp3,.flac,.m4a,.ogg,.opus,.wav,audio/*",
      folders: true, wanted: isSong, files, skipped,
      receive: async (file, how) => {
        const form = new FormData();
        form.append("file", file);
        reads.set(file, Object.assign(await api.musicCareReceiveSong(form, cd.send.by(how)), { file: file.name }));
      },
      plan: (arrived) => plan(arrived.map((f) => reads.get(f))),
      page: (page) => (page.kind === "album" ? albumView(page) : songView(page.read)),
      drop: (page) => tokens(page).forEach(dropToken),
      forget: () => reads.forEach((r) => dropToken(r.token)),
      onGone: () => { adding = null; },
      // Songs already added stay added when the window is closed half way through.
      done: (added) => { finish(added).catch(failed); } });
  };
  async function finish(added) {
    await S.load();
    S.render();
    if (added.length > 1) { toast(window.t("Added %(n)s songs", { n: added.length })); return; }
    const t = S.library().tracks.find((x) => x.path === added[0]);
    toast(window.t("Added to your music"), t ? { actionLabel: "Open album", onAction: () => { location.hash = S.link("album", S.albumArtist(t), t.album || "No album"); } } : {});
  }
  const send = async (token, body) => (await api.musicCareAddSong({ waiting: token }, body)).path;
  // The playlist the songs go into as well; one there is offered, a rules one fills itself.
  function playlistPick() {
    const playlists = S.library().playlists.filter((p) => !p.rules);
    let playlist = "";
    const el = cd.add.pick(window.t("Add to playlist"), () => playlists.find((p) => p.uid === playlist)?.name || window.t("None"), () => [{ label: window.t("None"), icon: "x", checked: !playlist, onSelect: () => { playlist = ""; el.paint(); } },
      ...playlists.map((p) => ({ label: p.name, icon: "list-music", checked: playlist === p.uid, onSelect: () => { playlist = p.uid; el.paint(); } }))]);
    return { value: () => playlist, row: playlists.length ? waits("list-music", "Add to playlist", el) : null };
  }
  const hits = (list, none, draw) => ({ note: list.length ? "" : window.t(none), items: list.map(draw) });

  // ---------------------------------------------------------------- one song
  function songView(read) {
    const { tags } = read, rows = Object.fromEntries(Object.keys(FIELDS).map((key) => [key, textRow(key, key === "date" ? (tags.date || "").slice(0, 4) : tags[key])]));
    const people = S.artistPicker(read.artists, "Artists", "None"), genre = S.genreField(tags.genre, read.genres, null, "No genre", 3);
    const country = S.codeField("country", tags.releasecountry), language = S.codeField("language", tags.language), playlist = playlistPick();
    const cover = cd("upload", { accept: "image/*", crop: "square", pineart: true, label: window.t("Choose a cover") }).make();
    const find = cd.add.find({ label: window.t("Search MusicBrainz"),
      ask: async (title) => hits((await api.musicCareMatchSongs({ title, artist: people.value()[0] || "", album: rows.album.input.value.trim() })).songs, "MusicBrainz knows no such song",
        (r) => ({ title: r.title, sub: [r.artist, r.album, (r.date || "").slice(0, 4)].filter(Boolean).join(" · "), found: r })),
      pick: ({ found: r }) => {
        for (const key of ["title", "album", "albumartist", "tracknumber", "discnumber"]) if (r[key]) { rows[key].input.value = r[key]; rows[key].el.hidden = false; }
        if (r.date) rows.date.input.value = r.date.slice(0, 4);
        if (r.country && !country.value()) { country.set(r.country); countryRow.el.hidden = false; }
        if (r.artists && r.artists.length) people.set(r.artists);
      } });
    const countryRow = waits("globe", "Country", country.el, country.value());
    // Calm: what a song rarely has waits under "Add a detail" unless its file has it.
    const wait = (key) => ({ el: rows[key].el, name: window.t(FIELDS[key][1]), icon: FIELDS[key][0], on: !!tags[key] });
    return { title: "", shut: people.shut,
      el: h("div", {}, read.same ? h("p", { class: "add-note" }, h("span", { class: "cell-tag tag-yellow" }, window.t("Already in your music")), " ", read.same.title + (read.same.artist ? " · " + read.same.artist : "")) : null,
        cd.add.page({ find, rows: [cd.openRow("file", window.t("File"), h("span", { class: "vi-text" }, read.file)), rows.title.el, cd.openRow("users", window.t("Artists"), people.box), rows.album.el, wait("albumartist"), rows.tracknumber.el, wait("discnumber"), rows.date.el,
          waits("tag", "Genres", genre.el, genre.value()), countryRow, waits("languages", "Language", language.el, language.value()), waits("image", "Cover", cover), playlist.row] })),
      focus: () => { rows.title.input.focus(); if (tags.title) find.start(tags.title); },
      add: async () => {
        people.settle();
        const typed = Object.fromEntries(Object.entries(rows).map(([key, row]) => [key, row.input.value.trim()]));
        const body = { tags: { ...typed, title: typed.title || stem(read.name), genre: genre.value(), releasecountry: country.value(), language: language.value() }, artists: people.value(), playlist: playlist.value() }; // nothing is required
        if (cover.value) body.cover = await base64(cover.value);
        return send(read.token, body);
      } };
  }

  // ---------------------------------------------------------------- one album on one page
  // Left the album's details once and its songs, a title box on each row (rule M13: one input a row); right MusicBrainz's
  // releases, whose pick fills the album, its cover and the titles by track number. Add writes every song.
  function albumView(page) {
    const reads = page.reads;
    const first = reads[0].tags, pickers = [];
    const fields = { album: textRow("album"), albumartist: textRow("albumartist"), date: textRow("date") };
    const common = (key) => { const v = reads.map((r) => r.tags[key] || ""); return v.every((x) => x === v[0]) ? v[0] : ""; };
    fields.album.input.value = first.album || "";
    fields.albumartist.input.value = first.albumartist || reads[0].artists[0] || first.artist || "";
    fields.date.input.value = (common("date") || first.date || "").slice(0, 4);
    const g = S.genreField(common("genre"), reads[0].genres, null, "No genre", 3);
    const c = S.codeField("country", common("releasecountry")), l = S.codeField("language", common("language"));
    const countryRow = waits("globe", "Country", c.el, c.value());
    // The cover is its own button: a press chooses a picture (no separate upload row).
    const coverInput = h("input", { type: "file", accept: "image/*", hidden: true });
    const art = h("button", { type: "button", class: "snd-art snd-add-cover", title: window.t("Choose a cover"), "aria-label": "Choose a cover", onclick: (e) => S.choosePicture(coverInput, e.currentTarget) }, icon("image-plus"));
    let releaseCover = null;
    // As a data: address: the page's rules allow no blob: pictures.
    const showCover = (blob) => {
      art.querySelector("img")?.remove();
      if (!blob) return;
      const reader = new FileReader();
      reader.onload = () => { art.querySelector("img")?.remove(); art.append(h("img", { alt: "", src: String(reader.result) })); };
      reader.readAsDataURL(blob);
    };
    // A chosen picture goes through the crop editor first (square, as everywhere in Sound); Cancel keeps the old cover.
    let chosen = null;
    coverInput.addEventListener("change", async () => {
      const file = coverInput.files[0];
      if (!file) return;
      const cropped = await cd.crop(file, "square");
      const data = new DataTransfer();
      if (cropped || chosen) data.items.add(cropped || chosen);
      if (cropped) chosen = cropped;
      coverInput.files = data.files;
      showCover(coverInput.files[0] || releaseCover);
    });
    // The songs, by disc and track.
    const songs = reads.slice().sort((a, b) => number(a.tags.discnumber) - number(b.tags.discnumber) || number(a.tags.tracknumber) - number(b.tags.tracknumber) || (a.tags.title || "").localeCompare(b.tags.title || ""));
    const lines = songs.map((r, i) => {
      const title = h("input", { type: "text", name: "title", autocomplete: "off", spellcheck: "false", "aria-label": window.t("Title of song %(n)s", { n: i + 1 }) });
      title.value = r.tags.title || "";
      const line = { read: r, title, artists: r.artists.slice(), track: r.tags.tracknumber || String(i + 1), disc: r.tags.discnumber || "", out: false };
      const who = h("button", { type: "button", class: "snd-add-who", title: window.t("Change the artists") });
      // Shown only when the song's artists are not just the album artist (calm).
      const paintWho = () => {
        const names = line.artists.join(", "), albumArtist = fields.albumartist.input.value.trim();
        who.textContent = names;
        who.hidden = !names || names === albumArtist;
      };
      paintWho();
      const pickerRow = h("div", { class: "snd-add-line-more", hidden: true });
      let picker = null;
      const openPicker = () => {
        if (!picker) {
          picker = S.artistPicker(line.artists, "Artists", "Same as the album artist");
          pickers.push(picker);
          pickerRow.append(picker.box);
        }
        pickerRow.hidden = !pickerRow.hidden;
      };
      line.readArtists = () => { if (picker) line.artists = picker.value(); paintWho(); return line.artists; };
      const time = r.duration ? Math.floor(r.duration / 60) + ":" + String(Math.floor(r.duration % 60)).padStart(2, "0") : "";
      const row = h("div", { class: "snd-add-line" }, h("span", { class: "snd-add-n" }, line.track),
        h("div", { class: "snd-add-line-main" }, title, who), h("span", { class: "snd-sub snd-add-len" }, time),
        S.iconButton("More", "more", (e) => S.openMenu(e.currentTarget, [["Change the artists", openPicker, { icon: "users" }],
          [line.out ? "Add it after all" : "Leave it out", () => { line.out = !line.out; line.paint(); paintCount(); }, { icon: line.out ? "plus" : "x" }]])));
      who.addEventListener("click", openPicker);
      title.classList.add("snd-add-title");
      line.paint = () => { row.classList.toggle("is-out", line.out); title.disabled = line.out; };
      line.paintWho = paintWho;
      line.el = h("div", {}, row, pickerRow);
      return line;
    });
    fields.albumartist.input.addEventListener("input", () => lines.forEach((x) => x.paintWho()));
    const keep = () => lines.filter((x) => !x.out);
    const paintCount = () => el.dispatchEvent(new CustomEvent("cd-add-paint", { bubbles: true }));
    // Right: MusicBrainz's releases.
    const asked = () => [fields.album.input.value.trim(), fields.albumartist.input.value.trim()].filter(Boolean).join(" ");
    const find = cd.add.find({ label: window.t("Search MusicBrainz"),
      ask: async (q) => hits((await api.musicCareMatch({ ...(q === asked() ? { album: fields.album.input.value.trim(), artist: fields.albumartist.input.value.trim() } : { album: q, artist: "" }), tracks: reads.length })).releases, "MusicBrainz knows no such album",
        (r) => ({ title: r.title, sub: [r.artist, (r.date || "").slice(0, 4), r.country ? S.codeName("country", r.country) : "", many(r.tracks, "song")].filter(Boolean).join(" · "), found: r })),
      pick: ({ found }) => use(found) });
    async function use(r) {
      let rel;
      try { rel = await api.musicCareRelease({ release_id: r.id }); } catch (e) { failed(e); return; }
      fields.album.input.value = rel.title || fields.album.input.value;
      if (rel.artist) fields.albumartist.input.value = rel.artist;
      if (rel.date) fields.date.input.value = rel.date.slice(0, 4);
      if (rel.country) { c.set(rel.country); countryRow.el.hidden = false; }
      // Titles by disc and track number; songs without numbers take the release's order.
      const numbered = lines.every((x) => number(x.track));
      lines.forEach((x, i) => {
        const t = numbered ? rel.tracks.find((y) => y.number === number(x.track) && (y.disc === (number(x.disc) || 1))) : rel.tracks[i];
        if (!t) return;
        x.title.value = t.title;
        if (!numbered) x.track = String(t.number);
        if (t.artist && t.artist !== rel.artist) x.artists = [t.artist];
        x.paintWho();
      });
      toast(window.t("Filled from %(album)s. Check, then Add.", { album: rel.title + (rel.date ? " (" + rel.date.slice(0, 4) + ")" : "") }));
      releaseCover = await api.musicCareReleaseCover({ release_id: r.id }).catch(() => null);  // many releases have none
      if (!coverInput.files[0]) showCover(releaseCover);
    }
    const done = [];
    async function add() {
      const left = keep();
      if (!left.length && !done.length) throw new Error(window.t("Every song is left out"));
      const picked = coverInput.files[0] || releaseCover;
      const art64 = picked ? await base64(picked) : null;
      const shared = { album: fields.album.input.value.trim(), albumartist: fields.albumartist.input.value.trim(), date: fields.date.input.value.trim(),
        genre: g.value(), releasecountry: c.value(), language: l.value() };
      await S.each("Adding the album", left, async (x) => {
        const artists = x.readArtists();
        const body = { tags: { ...shared, title: x.title.value.trim() || stem(x.read.name), tracknumber: x.track, discnumber: x.disc }, artists: artists.length ? artists : [shared.albumartist].filter(Boolean), playlist: playlist.value() };
        if (art64) body.cover = art64;
        done.push(await send(x.read.token, body));
        x.out = true; // a try again goes on with the songs left
        x.sent = true;
        x.paint();
      });
      lines.filter((x) => !x.sent).forEach((x) => api.musicCareDropSong({ waiting: x.read.token }).catch(() => {}));
      return done;
    }
    const playlist = playlistPick();
    const list = h("div", { class: "snd-add-lines", role: "table", "aria-label": "Songs" }, // as an album's page lists them: #, title, time
      h("div", { class: "snd-add-line snd-add-line-head", role: "row" }, h("span", { class: "snd-add-n" }, "#"), h("span", {}, "Title"), h("span", { class: "snd-add-len" }, "Time"), h("span", {})), lines.map((x) => x.el));
    // Calm: genre, country, language and a playlist show only when the files have them or one is added.
    const el = cd.add.page({ title: window.t("Album"), find, rows: [cd.openRow("image", window.t("Cover"), art, coverInput), fields.album.el, fields.albumartist.el, fields.date.el, waits("tag", "Genres", g.el, g.value()),
      countryRow, waits("languages", "Language", l.el, l.value()), playlist.row] });
    el.classList.add("is-album");
    el.querySelector(".add-details").append(list);
    return { el, add, made: () => done, title: window.t("Add an album"), word: () => window.t("Add %(n)s songs", { n: keep().length }), shut: () => pickers.forEach((p) => p.shut()),
      focus: () => { fields.album.input.focus(); if (asked()) find.start(asked()); } };
  }

  // The header's one +: on Playlists it makes a playlist or brings one in, everywhere else it adds songs.
  const onPlaylists = () => S.route().name === "playlists";
  const labelAdd = () => {
    const text = window.t(onPlaylists() ? "New playlist" : "Add a song");
    document.querySelectorAll(".snd-top [data-add-song]").forEach((b) => { b.title = text; b.setAttribute("aria-label", text); b.setAttribute("aria-haspopup", String(onPlaylists())); });
  };
  window.addEventListener("hashchange", labelAdd);
  labelAdd();
  document.addEventListener("click", (e) => {
    const button = e.target.closest("[data-add-song]");
    if (!button) return;
    if (button.closest(".snd-top") && onPlaylists()) S.openMenu(button, [["New playlist", () => S.playlistWindow()], ["Import a playlist (M3U)", () => S.importPlaylist()]]);
    else S.addSong();
  });
  // Songs dropped anywhere on the page are listed in the Add window.
  document.body.append(cd("page-drop", { title: window.t("Drop to add to Sound"), note: window.t("Songs, an album or a folder"), folders: true, wanted: isSong,
    when: () => (adding ? adding.listing() : !cd.window.isOpen()),
    onFiles: (files, skipped) => {
      if (!files.length) { if (skipped) toast(window.t("%(n)s files are not songs and were left out", { n: skipped })); return; }
      if (adding) adding.take(files, skipped); else S.addSong(files, skipped);
    } }));
})();
