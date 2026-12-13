/* Add a song (István, 2026-12-12): one song at a time, as the Library's Add window. Several songs picked or dropped
   at once go one after another in the same window: Next on each, Done on the last. Left the file and its details, read
   from the file itself; right a search of MusicBrainz whose pick fills the details. Add writes them into the file and
   puts it in the music by Library care's folder and file name patterns (music_add.py). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, toast, empty, many } = S;
  const failed = (e) => toast(e.message, { variant: "error" });
  async function ask(url, body) {
    const resp = await fetch("/sound/care" + url, body === undefined ? { headers: { Accept: "application/json" } }
      : body instanceof FormData ? { method: "POST", body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const found = resp.status === 204 ? {} : await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(found.detail || "The server answered " + resp.status);
    return found;
  }
  const base64 = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(new Error("The file could not be read"));
    reader.readAsDataURL(file);
  });
  const textRow = (label, name, numeric) => {
    const input = h("input", { type: "text", name, autocomplete: "off", spellcheck: "false", inputmode: numeric ? "numeric" : false });
    return { input, el: h("label", { class: "field" }, h("span", {}, label), input) };
  };
  const template = (id) => document.getElementById(id).content.cloneNode(true);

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

  S.addSong = () => {
    S.closeMenu();
    let read = null, sending = false, playlist = "", pages = [], at = 0, added = [], album = null;
    const waiting = new Set();  // tokens of files read but not added yet; dropped when the window closes
    const dropToken = (token) => { if (waiting.delete(token)) ask("/incoming/" + token + "/drop", {}).catch(() => {}); };
    // Left: the file, then its details once it is read.
    const fileBox = template("song-file"), fileInput = fileBox.querySelector('input[type="file"]'), fileName = fileBox.querySelector("[data-upload-value]");
    const state = h("p", { class: "snd-sub snd-add-state", role: "status" });
    const same = h("p", { class: "snd-add-same", hidden: true });
    const rows = { title: textRow("Title", "title"), album: textRow("Album", "album"), albumartist: textRow("Album artist", "albumartist"),
      tracknumber: textRow("Track", "tracknumber", true), discnumber: textRow("Disc", "discnumber", true), date: textRow("Year", "date", true) };
    const people = S.artistPicker([], "Artists", "None");
    let genre = S.genreField("", [], null, "No genre", 3);
    const genreRow = h("label", { class: "field" }, h("span", {}, "Genres"), genre.el);
    const country = S.codeField("country", ""), language = S.codeField("language", "");
    const media = template("song-media"), cover = media.querySelector('[name="cover"]');
    media.querySelector("label.field").remove();  // the lyrics: later, from the song's own window
    const playlists = S.library().playlists.filter((p) => !p.rules);
    const playlistPick = () => {
      const pickText = h("span", {}, playlists.find((p) => p.uid === playlist)?.name || window.t("None"));
      const pick = h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", "aria-label": "Add to playlist", onclick: () => S.openMenu(pick,
        [["None", () => { playlist = ""; pickText.textContent = window.t("None"); }, { checked: !playlist, icon: "x" }],
          ...playlists.map((p) => [p.name, () => { playlist = p.uid; pickText.textContent = p.name; }, { checked: playlist === p.uid, icon: "list-music" }])]) }, pickText, icon("chevron-down"));
      return playlists.length ? h("label", { class: "field" }, h("span", {}, "Add to playlist"), pick) : null;
    };
    const details = h("div", { class: "snd-add-details", hidden: true }, rows.title.el, people.el, rows.album.el, rows.albumartist.el, rows.tracknumber.el,
      rows.discnumber.el, rows.date.el, genreRow, h("label", { class: "field" }, h("span", {}, "Country"), country.el),
      h("label", { class: "field" }, h("span", {}, "Language"), language.el), media, playlistPick());
    // Right: MusicBrainz, searched by title and the artist on the left.
    const query = h("input", { type: "search", id: "snd-add-q", autocomplete: "off", spellcheck: "false" });
    const results = h("div", { class: "snd-add-results", role: "list", "aria-live": "polite" });
    const fill = (r) => {
      for (const key of ["title", "album", "albumartist", "tracknumber", "discnumber"]) if (r[key]) rows[key].input.value = r[key];
      if (r.date) rows.date.input.value = r.date.slice(0, 4);
      if (r.country && !country.value()) country.set(r.country);
      if (r.artists && r.artists.length) people.set(r.artists);
      results.querySelectorAll(".snd-add-hit").forEach((b) => b.classList.toggle("is-picked", b.ccHit === r));
    };
    async function search() {
      const title = query.value.trim();
      if (!title) return;
      results.replaceChildren(empty("Asking MusicBrainz…"));
      let got;
      try { got = await ask("/match-songs?" + new URLSearchParams({ title, artist: people.value()[0] || "", album: rows.album.input.value.trim() })); }
      catch (e) { results.replaceChildren(empty(e.message)); return; }
      if (!got.songs.length) { results.replaceChildren(empty("MusicBrainz knows no such song")); return; }
      results.replaceChildren(...got.songs.map((r) => Object.assign(h("button", { type: "button", class: "snd-add-hit", role: "listitem", onclick: () => fill(r) },
        h("span", { class: "snd-add-hit-title" }, r.title), h("span", { class: "snd-sub" }, [r.artist, r.album, (r.date || "").slice(0, 4)].filter(Boolean).join(" · "))), { ccHit: r })));
    }
    query.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); e.stopPropagation(); search(); } });
    const find = h("div", { class: "snd-add-find" }, h("label", { class: "field" }, h("span", {}, "Search MusicBrainz"), h("span", { class: "search-field" }, icon("search"), query)), results);
    const songPage = h("div", { class: "snd-add" }, h("div", { class: "snd-add-inputs" }, fileBox, state, same, details), find);
    const albumPage = h("div", { class: "snd-add snd-add-album", hidden: true });

    const changes = () => Object.fromEntries(Object.entries(rows).map(([key, row]) => [key, row.input.value.trim()])
      .concat([["genre", genre.value()], ["releasecountry", country.value()], ["language", language.value()]]));
    // Songs already added stay added when the window is closed half way through.
    async function finish() {
      if (!added.length) return;
      await S.load();
      S.render();
      if (added.length > 1) { toast(window.t("Added %(n)s songs", { n: added.length })); return; }
      const t = S.library().tracks.find((x) => x.path === added[0]);
      toast(window.t("Added to your music"), t ? { actionLabel: "Open album", onAction: () => { location.hash = S.link("album", S.albumArtist(t), t.album || "No album"); } } : {});
    }
    const pageTokens = (page) => (page.kind === "album" ? page.reads.map((r) => r.token) : [page.read.token]);
    const skip = h("button", { type: "button", class: "btn ghost", hidden: true, onclick: () => { pageTokens(pages[at]).forEach(dropToken); read = null; album = null; step(1); } }, "Skip");
    const send = async (token, body) => {
      sending = true;
      try { const got = await ask("/incoming/" + token, body); waiting.delete(token); added.push(got.path); return got; } finally { sending = false; }
    };
    const w = S.win({ title: "Add a song", wide: true, dirty: () => waiting.size > 0,
      onClose: () => { people.shut(); if (album) album.shut(); if (!sending) [...waiting].forEach(dropToken); finish().catch(failed); },
      body: [songPage, albumPage],
      secondary: [skip],
      primary: { label: "Done", icon: "check", work: async () => {
        if (album) {
          await album.add();
          album = null;
        } else {
          if (!read) { toast("Choose a song first"); return false; }
          const tags = changes();
          if (!tags.title) { toast("A song needs a title"); return false; }
          const body = { tags, artists: people.value(), playlist };
          if (cover.files[0]) body.cover = await base64(cover.files[0]);
          await send(read.token, body);
          read = null;
        }
        // The next page in the same window; the last one closes it.
        if (at < pages.length - 1) { step(1); return false; }
      } } });
    const modal = w.body.closest(".modal"), heading = modal.querySelector(".modal-header h1");
    modal.classList.add("snd-add-window");
    w.go.disabled = true;
    function label() {
      const last = at >= pages.length - 1, page = pages[at];
      const songs = page && page.kind === "album" ? page.reads.length : 0;
      w.go.replaceChildren(icon(last ? "check" : "arrow-right"), " " + (songs ? window.t(last ? "Add %(n)s songs" : "Add %(n)s songs, next", { n: songs }) : window.t(last ? "Done" : "Next")));
      heading.textContent = songs ? window.t("Add an album · %(n)s songs", { n: songs })
        : pages.length > 1 ? (pages.every((p) => p.kind === "song") ? window.t("Song %(n)s of %(total)s", { n: at + 1, total: pages.length }) : window.t("%(n)s of %(total)s", { n: at + 1, total: pages.length }))
          : window.t("Add a song");
      skip.hidden = pages.length < 2 || last;
    }
    function step(by) {
      at += by;
      if (at >= pages.length) { w.close(true); return; }
      label();
      show(pages[at]);
    }
    function show(page) {
      songPage.hidden = page.kind === "album";
      albumPage.hidden = page.kind !== "album";
      fileBox.hidden = pages.length > 1 || page.kind === "album";
      if (page.kind === "album") { album = albumView(page.reads); albumPage.replaceChildren(album.el); w.go.disabled = false; album.focus(); }
      else take(page.read);
    }
    async function choose(list) {
      const files = [...list].filter((f) => f.size || f.name);
      [...waiting].forEach(dropToken);
      read = null; album = null; pages = []; at = 0;
      details.hidden = true; same.hidden = true; w.go.disabled = true;
      if (!files.length) { label(); return; }
      // Every file is read first, so songs of one album can share one page.
      const reads = [];
      for (let i = 0; i < files.length; i++) {
        state.textContent = files.length > 1 ? window.t("Reading %(n)s of %(total)s…", { n: i + 1, total: files.length }) : window.t("Reading %(name)s…", { name: files[i].name });
        const form = new FormData();
        form.append("file", files[i]);
        try { const got = await ask("/incoming", form); got.file = files[i].name; waiting.add(got.token); reads.push(got); }
        catch (e) { failed(new Error(files[i].name + ": " + e.message)); }
      }
      state.textContent = "";
      if (!reads.length) { label(); return; }
      pages = plan(reads);
      label();
      show(pages[0]);
    }
    label();

    function take(got) {
      read = got;
      // The box names the song on screen, not every song picked (after upload_zone.js has written them all).
      setTimeout(() => { if (fileName) fileName.textContent = got.file || got.name; });
      for (const [key, row] of Object.entries(rows)) row.input.value = key === "date" ? (got.tags.date || "").slice(0, 4) : got.tags[key] || "";
      people.set(got.artists);
      country.set(got.tags.releasecountry);
      language.set(got.tags.language);
      const fresh = S.genreField(got.tags.genre, got.genres, null, "No genre", 3);
      genre.el.replaceWith(fresh.el);
      genre = fresh;
      cover.value = "";
      // Calm: a song rarely has these, so they show only when the file has them.
      rows.albumartist.el.hidden = !got.tags.albumartist;
      rows.discnumber.el.hidden = !got.tags.discnumber;
      if (got.same) { same.replaceChildren(h("span", { class: "cell-tag tag-yellow" }, window.t("Already in your music")), " ", got.same.title + (got.same.artist ? " · " + got.same.artist : "")); same.hidden = false; }
      else same.hidden = true;
      details.hidden = false;
      query.value = got.tags.title || "";
      results.replaceChildren();
      w.go.disabled = false;
      rows.title.input.focus();
    }

    // ---------------------------------------------------------------- one album on one page
    // Left the album's details once and its songs, a title box on each row (rule M13: one input a row); right MusicBrainz's
    // releases, whose pick fills the album, its cover and the titles by track number. Add writes every song.
    function albumView(reads) {
      const first = reads[0].tags, pickers = [];
      const fields = { album: textRow("Album", "album"), albumartist: textRow("Album artist", "albumartist"), date: textRow("Year", "date", true) };
      const common = (key) => { const v = reads.map((r) => r.tags[key] || ""); return v.every((x) => x === v[0]) ? v[0] : ""; };
      fields.album.input.value = first.album || "";
      fields.albumartist.input.value = first.albumartist || reads[0].artists[0] || first.artist || "";
      fields.date.input.value = (common("date") || first.date || "").slice(0, 4);
      const g = S.genreField(common("genre"), reads[0].genres, null, "No genre", 3);
      const c = S.codeField("country", common("releasecountry")), l = S.codeField("language", common("language"));
      // The cover is its own button: a press chooses a picture (no separate upload row).
      const coverInput = h("input", { type: "file", accept: "image/*", hidden: true });
      const art = h("button", { type: "button", class: "snd-art snd-add-cover", title: window.t("Choose a cover"), "aria-label": "Choose a cover", onclick: () => coverInput.click() }, icon("image-plus"));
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
        const cropped = window.CCAvatarCropper ? await window.CCAvatarCropper.crop(file, "square") : file;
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
            pickerRow.append(picker.el);
            picker.el.addEventListener("change", () => {});
          }
          pickerRow.hidden = !pickerRow.hidden;
        };
        line.readArtists = () => { if (picker) line.artists = picker.value(); paintWho(); return line.artists; };
        const time = r.duration ? Math.floor(r.duration / 60) + ":" + String(Math.floor(r.duration % 60)).padStart(2, "0") : "";
        const row = h("div", { class: "snd-add-line" }, h("span", { class: "snd-add-n" }, line.track),
          h("div", { class: "snd-add-line-main" }, title, who), h("span", { class: "snd-sub snd-add-len" }, time),
          S.iconButton("More", "more", (e) => S.openMenu(e.currentTarget, [["Change the artists", openPicker, { icon: "users" }],
            [line.out ? "Add it after all" : "Leave it out", () => { line.out = !line.out; row.classList.toggle("is-out", line.out); title.disabled = line.out; paintCount(); }, { icon: line.out ? "plus" : "x" }]])));
        who.addEventListener("click", openPicker);
        title.classList.add("snd-add-title");
        line.paintWho = paintWho;
        line.el = h("div", {}, row, pickerRow);
        return line;
      });
      fields.albumartist.input.addEventListener("input", () => lines.forEach((x) => x.paintWho()));
      const count = h("span", { class: "snd-sub" });
      const paintCount = () => {
        const n = lines.filter((x) => !x.out).length;
        count.textContent = many(n, "song");
        w.go.replaceChildren(icon(at >= pages.length - 1 ? "check" : "arrow-right"), " " + window.t(at >= pages.length - 1 ? "Add %(n)s songs" : "Add %(n)s songs, next", { n }));
      };
      // Right: MusicBrainz's releases.
      const q = h("input", { type: "search", autocomplete: "off", spellcheck: "false" });
      q.value = [first.album, fields.albumartist.input.value].filter(Boolean).join(" ");
      const found = h("div", { class: "snd-add-results", role: "list", "aria-live": "polite" });
      async function releases() {
        found.replaceChildren(empty("Asking MusicBrainz…"));
        let got;
        try { got = await ask("/match?" + new URLSearchParams({ album: fields.album.input.value.trim() || q.value.trim(), artist: fields.albumartist.input.value.trim(), tracks: String(reads.length) })); }
        catch (e) { found.replaceChildren(empty(e.message)); return; }
        if (!got.releases.length) { found.replaceChildren(empty("MusicBrainz knows no such album")); return; }
        found.replaceChildren(...got.releases.map((r) => Object.assign(h("button", { type: "button", class: "snd-add-hit", role: "listitem", onclick: (e) => use(r, e.currentTarget) },
          h("span", { class: "snd-add-hit-title" }, r.title),
          h("span", { class: "snd-sub" }, [r.artist, (r.date || "").slice(0, 4), r.country ? S.codeName("country", r.country) : "", many(r.tracks, "song")].filter(Boolean).join(" · "))), { ccHit: r })));
      }
      async function use(r, button) {
        found.querySelectorAll(".snd-add-hit").forEach((b) => b.classList.toggle("is-picked", b === button));
        let rel;
        try { rel = await ask("/release/" + encodeURIComponent(r.id)); } catch (e) { failed(e); return; }
        fields.album.input.value = rel.title || fields.album.input.value;
        if (rel.artist) fields.albumartist.input.value = rel.artist;
        if (rel.date) fields.date.input.value = rel.date.slice(0, 4);
        if (rel.country) c.set(rel.country);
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
        try {
          const resp = await fetch("/sound/care/release/" + encodeURIComponent(r.id) + "/cover");
          releaseCover = resp.ok ? await resp.blob() : null;
        } catch (e) { releaseCover = null; }
        if (!coverInput.files[0]) showCover(releaseCover);
      }
      q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); e.stopPropagation(); releases(); } });
      async function add() {
        const keep = lines.filter((x) => !x.out);
        if (!keep.length) { toast("Every song is left out"); throw new Error("Every song is left out"); }
        if (keep.some((x) => !x.title.value.trim())) { toast("Each song needs a title"); throw new Error("Each song needs a title"); }
        const picked = coverInput.files[0] || releaseCover;
        const art64 = picked ? await base64(picked) : null;
        const shared = { album: fields.album.input.value.trim(), albumartist: fields.albumartist.input.value.trim(), date: fields.date.input.value.trim(),
          genre: g.value(), releasecountry: c.value(), language: l.value() };
        await S.each("Adding the album", keep, async (x) => {
          const artists = x.readArtists();
          const body = { tags: { ...shared, title: x.title.value.trim(), tracknumber: x.track, discnumber: x.disc }, artists: artists.length ? artists : [shared.albumartist].filter(Boolean), playlist };
          if (art64) body.cover = art64;
          await send(x.read.token, body);
        });
        lines.filter((x) => x.out).forEach((x) => dropToken(x.read.token));
      }
      // Calm: genre, country, language and a playlist show only when the files have them or one is added.
      const extra = [["Genres", h("label", { class: "field" }, h("span", {}, "Genres"), g.el), !!g.value()],
        ["Country", h("label", { class: "field" }, h("span", {}, "Country"), c.el), !!c.value()],
        ["Language", h("label", { class: "field" }, h("span", {}, "Language"), l.el), !!l.value()],
        ["Add to playlist", playlistPick(), false]].filter((x) => x[1]);
      extra.forEach(([, el, on]) => { el.hidden = !on; });
      const more = h("button", { type: "button", class: "btn ghost btn-sm snd-add-more", "aria-haspopup": "true" }, icon("plus"), " " + window.t("Add a detail"));
      const paintMore = () => { more.hidden = extra.every(([, el]) => !el.hidden); };
      more.addEventListener("click", () => S.openMenu(more, extra.filter(([, el]) => el.hidden).map(([name, el]) => [name, () => {
        el.hidden = false; paintMore(); el.querySelector("button, input")?.focus();
      }])));
      paintMore();
      const el = h("div", { class: "snd-add-album-grid" },
        h("div", { class: "snd-add-inputs" },
          h("div", { class: "snd-add-album-head" }, art, coverInput, h("div", { class: "snd-add-album-fields" }, fields.album.el, fields.albumartist.el, fields.date.el)),
          ...extra.map(([, el]) => el), more,
          // The songs as an album's page lists them: #, title, time.
          h("div", { class: "snd-add-lines", role: "table", "aria-label": "Songs" },
            h("div", { class: "snd-add-line snd-add-line-head", role: "row" }, h("span", { class: "snd-add-n" }, "#"), h("span", {}, "Title"), h("span", { class: "snd-add-len" }, "Time"), h("span", {})),
            lines.map((x) => x.el))),
        h("div", { class: "snd-add-find" }, h("label", { class: "field" }, h("span", {}, "Search MusicBrainz"), h("span", { class: "search-field" }, icon("search"), q)), found));
      paintCount();
      if (q.value) releases();
      return { el, add, focus: () => fields.album.input.focus(), shut: () => pickers.forEach((p) => p.shut()) };
    }

    fileInput.addEventListener("change", () => choose(fileInput.files));
    // Songs dropped anywhere on the window are taken too.
    modal.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); });
    modal.addEventListener("drop", (e) => {
      if (!e.dataTransfer.files.length || e.target.closest("[data-upload-zone]")) return;
      e.preventDefault();
      choose(e.dataTransfer.files);
    });
    fileInput.focus();
  };
  document.addEventListener("click", (e) => { if (e.target.closest("[data-add-song]")) S.addSong(); });
  // Songs dropped on Sound's page open the window with them, one after another.
  document.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("Files") && !document.querySelector(".snd-add-window")) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    if (!e.dataTransfer.files.length || document.querySelector(".snd-care-window")) return;
    e.preventDefault();
    S.addSong();
    const input = document.querySelector('.snd-add-window input[type="file"]');
    input.files = e.dataTransfer.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
})();
