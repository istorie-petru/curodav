/* Add a song (István, 2026-12-12): one song at a time, as the Library's Add window. Several songs picked or dropped
   at once go one after another in the same window: Next on each, Done on the last. Left the file and its details, read
   from the file itself; right a search of MusicBrainz whose pick fills the details. Add writes them into the file and
   puts it in the music by Library care's folder and file name patterns (music_add.py). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, toast, empty } = S;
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

  S.addSong = () => {
    S.closeMenu();
    let read = null, sending = false, playlist = "", files = [], at = 0, added = [];
    // Left: the file, then its details once it is read.
    const fileBox = template("song-file"), fileInput = fileBox.querySelector('input[type="file"]'), fileName = fileBox.querySelector("[data-upload-value]");
    const state = h("p", { class: "snd-sub snd-add-state", role: "status" });
    const same = h("p", { class: "snd-add-same", hidden: true });
    const rows = { title: textRow("Title", "title"), album: textRow("Album", "album"), albumartist: textRow("Album artist", "albumartist"),
      tracknumber: textRow("Track", "tracknumber", true), discnumber: textRow("Disc", "discnumber", true), date: textRow("Year", "date", true) };
    const people = S.artistPicker([], "Artists", "None");
    let genre = S.genreField("", [], null);
    const genreRow = h("label", { class: "field" }, h("span", {}, "Genre"), genre.el);
    const media = template("song-media"), cover = media.querySelector('[name="cover"]');
    media.querySelector("label.field").remove();  // the lyrics: later, from the song's own window
    const playlists = S.library().playlists.filter((p) => !p.rules);
    const pickText = h("span", {}, "None");
    const pick = h("button", { type: "button", class: "btn snd-select", "aria-haspopup": "true", "aria-label": "Add to playlist", onclick: () => S.openMenu(pick,
      [["None", () => { playlist = ""; pickText.textContent = window.t("None"); }, { checked: !playlist, icon: "x" }],
        ...playlists.map((p) => [p.name, () => { playlist = p.uid; pickText.textContent = p.name; }, { checked: playlist === p.uid, icon: "list-music" }])]) }, pickText, icon("chevron-down"));
    const details = h("div", { class: "snd-add-details", hidden: true }, rows.title.el, people.el, rows.album.el, rows.albumartist.el, rows.tracknumber.el,
      rows.discnumber.el, rows.date.el, genreRow, media, playlists.length ? h("label", { class: "field" }, h("span", {}, "Add to playlist"), pick) : null);
    // Right: MusicBrainz, searched by title and the artist on the left.
    const query = h("input", { type: "search", id: "snd-add-q", autocomplete: "off", spellcheck: "false" });
    const results = h("div", { class: "snd-add-results", role: "list", "aria-live": "polite" });
    const fill = (r) => {
      for (const key of ["title", "album", "albumartist", "tracknumber", "discnumber"]) if (r[key]) rows[key].input.value = r[key];
      if (r.date) rows.date.input.value = r.date.slice(0, 4);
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

    const changes = () => Object.fromEntries(Object.entries(rows).map(([key, row]) => [key, row.input.value.trim()]).concat([["genre", genre.value()]]));
    // Songs already added stay added when the window is closed half way through.
    async function finish() {
      if (!added.length) return;
      await S.load();
      S.render();
      if (added.length > 1) { toast(window.t("Added %(n)s songs", { n: added.length })); return; }
      const t = S.library().tracks.find((x) => x.path === added[0]);
      toast(window.t("Added to your music"), t ? { actionLabel: "Open album", onAction: () => { location.hash = S.link("album", S.albumArtist(t), t.album || "No album"); } } : {});
    }
    const skip = h("button", { type: "button", class: "btn ghost", hidden: true, onclick: () => { if (read) ask("/incoming/" + read.token + "/drop", {}).catch(() => {}); read = null; step(1); } }, "Skip");
    const w = S.win({ title: "Add a song", wide: true, dirty: () => !!read,
      onClose: () => { people.shut(); if (read && !sending) ask("/incoming/" + read.token + "/drop", {}).catch(() => {}); finish().catch(failed); },
      body: [h("div", { class: "snd-add" }, h("div", { class: "snd-add-inputs" }, fileBox, state, same, details), find)],
      secondary: [skip],
      primary: { label: "Done", icon: "check", work: async () => {
        if (!read) { toast("Choose a song first"); return false; }
        const tags = changes();
        if (!tags.title) { toast("A song needs a title"); return false; }
        const body = { tags, artists: people.value(), playlist };
        if (cover.files[0]) body.cover = await base64(cover.files[0]);
        sending = true;
        let got;
        try { got = await ask("/incoming/" + read.token, body); } catch (e) { sending = false; throw e; }
        sending = false;
        read = null;
        added.push(got.path);
        // The next song in the same window; the last one closes it.
        if (at < files.length - 1) { await step(1); return false; }
      } } });
    const modal = w.body.closest(".modal"), heading = modal.querySelector(".modal-header h1");
    modal.classList.add("snd-add-window");
    w.go.disabled = true;
    function label() {
      const last = at >= files.length - 1;
      w.go.replaceChildren(icon(last ? "check" : "arrow-right"), " " + window.t(last ? "Done" : "Next"));
      heading.textContent = files.length > 1 ? window.t("Song %(n)s of %(total)s", { n: at + 1, total: files.length }) : window.t("Add a song");
      skip.hidden = files.length < 2 || last;
    }
    function step(by) {
      at += by;
      if (at >= files.length) { w.close(true); return null; }
      label();
      return take(files[at]);
    }
    function choose(list) {
      files = [...list].filter((f) => f.size || f.name);
      at = 0;
      if (!files.length) { if (read) ask("/incoming/" + read.token + "/drop", {}).catch(() => {}); read = null; details.hidden = true; same.hidden = true; w.go.disabled = true; label(); return; }
      label();
      take(files[0]);
    }
    label();

    async function take(file) {
      if (!file) return;
      // The box names the song on screen, not every song picked (after upload_zone.js has written them all).
      setTimeout(() => { if (fileName) fileName.textContent = file.name; });
      if (read) { ask("/incoming/" + read.token + "/drop", {}).catch(() => {}); read = null; }
      w.go.disabled = true;
      details.hidden = true;
      same.hidden = true;
      state.textContent = window.t("Reading %(name)s…", { name: file.name });
      const form = new FormData();
      form.append("file", file);
      try { read = await ask("/incoming", form); } catch (e) { state.textContent = ""; failed(e); return; }
      state.textContent = "";
      for (const [key, row] of Object.entries(rows)) row.input.value = key === "date" ? (read.tags.date || "").slice(0, 4) : read.tags[key] || "";
      people.set(read.artists);
      const fresh = S.genreField(read.tags.genre, read.genres);
      genre.el.replaceWith(fresh.el);
      genre = fresh;
      // Calm: a song rarely has these, so they show only when the file has them.
      rows.albumartist.el.hidden = !read.tags.albumartist;
      rows.discnumber.el.hidden = !read.tags.discnumber;
      if (read.same) { same.replaceChildren(h("span", { class: "cell-tag tag-yellow" }, window.t("Already in your music")), " ", read.same.title + (read.same.artist ? " · " + read.same.artist : "")); same.hidden = false; }
      details.hidden = false;
      query.value = read.tags.title || "";
      results.replaceChildren();
      w.go.disabled = false;
      rows.title.input.focus();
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
