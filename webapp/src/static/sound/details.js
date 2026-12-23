/* One song's details in Sound's right panel (István, 2026-12-17): Curodav's own view rows (cd-inspector), the same
   the main app's right panel uses. A click on a value edits it in place and it is written into the file at once: the row
   says Saving, then Saved; the song's line on the page changes with it (no window, no Save button, no reload).
   The panel takes the queue's place; opening the queue closes it. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S || !S.care) return;
  const { h, icon, toast } = S;
  const C = S.care;
  const t = (text, vars) => window.t(text, vars);
  const side = document.getElementById("side");
  const panel = h("aside", { class: "snd-queue snd-details cd-side", id: "songPanel", hidden: true, "aria-label": t("Song details") });
  side.after(panel);

  let shown = null; // the song in the panel
  let turn = 0;
  const genresOf = (value) => S.genreList({ genre: value || "" });

  // The song on the page follows at once; the index is read again quietly after.
  let later = 0;
  function follow(song, changes) {
    const track = S.library().tracks.find((x) => x.id === song.id);
    const map = { title: "title", album: "album", albumartist: "albumartist", tracknumber: "track", discnumber: "disc", date: "date",
      genre: "genre", releasecountry: "country", language: "language" };
    if (track) {
      for (const [key, value] of Object.entries(changes)) if (map[key]) track[map[key]] = value;
      if (changes.artists) { track.artists = changes.artists; track.artist = changes.artists.join("; "); }
      if ("cover" in changes) { track.has_cover = !!changes.cover; track.version = Date.now(); }
      S.render();
    }
    clearTimeout(later);
    later = setTimeout(() => C.redraw().catch(() => {}), 1500);
  }
  async function write(song, changes) {
    await C.change("musicCareChangeSong", changes, { track_id: song.uid });
    follow(song, changes);
  }

  function close() {
    turn++;
    shown = null;
    panel.hidden = true;
    panel.replaceChildren();
  }
  S.closeSong = close;

  S.showSong = async (song) => {
    // The panel sits beside the page, so the full-screen player is left first.
    const full = document.getElementById("full");
    if (full && !full.hidden) full.querySelector('[data-do="close-full"]').click();
    const mine = ++turn;
    let have, words;
    try { [have, words] = await Promise.all([C.ask("musicCareSong", { track_id: song.uid }), C.ask("musicCareLyricsOf", { track_id: song.uid })]); } catch (e) { C.failed(e); return; }
    if (mine !== turn) return;
    shown = song;
    if (!side.hidden) side.querySelector('[data-do="queue"]').click();
    draw(song, have, words.synced || words.plain || "");
    panel.hidden = false;
  };

  function draw(song, have, lyrics) {
    const tags = have.tags;
    const heading = h("div", { class: "snd-details-title" }, h("strong", {}, tags.title || song.title || t("Untitled")),
      h("span", { class: "snd-sub" }, (have.artists || []).join(", ") || tags.albumartist || ""));
    const cover = h("button", { type: "button", class: "snd-details-cover", title: t("Change the cover"), "aria-label": t("Change the cover") }, S.art(song, 160));
    const picker = h("input", { type: "file", accept: "image/*", class: "square-upload-input", hidden: true, "aria-label": t("Cover") });
    picker.addEventListener("change", async () => {
      // The crop editor runs first; only its square picture (marked) is written.
      if (!picker.dataset.ccCropped) return;
      const file = picker.files[0];
      if (!file) return;
      const sign = cd.saving(cover.parentNode);
      try { await write(song, { cover: await C.base64(file) }); cover.replaceChildren(S.art(S.library().tracks.find((x) => x.id === song.id) || song, 160)); sign.done(); }
      catch (e) { sign.failed(); C.failed(e); }
      picker.value = "";
    });
    cover.addEventListener("click", () => S.choosePicture(picker, cover));
    const menu = h("button", { type: "button", class: "icon-btn", title: t("More"), "aria-label": t("More"), "aria-haspopup": "true" }, icon("more"));
    const shut = h("button", { type: "button", class: "icon-btn", title: t("Close"), "aria-label": t("Close") }, icon("x"));
    shut.addEventListener("click", close);

    const rows = cd("inspector").make();
    const text = (key, label, iconName, extra) => ({ key, label, icon: iconName, value: tags[key], edit: "text",
      save: async (value) => { await write(song, { [key]: value }); tags[key] = value; if (key === "title") heading.firstChild.textContent = value || t("Untitled"); return value; }, ...(extra || {}) });
    rows.add(text("title", "Title", "type"));
    let artistsBefore = [...(have.artists || [])];
    rows.add({ key: "artists", label: "Artists", icon: "users", value: artistsBefore, edit: "text", split: ";", join: "; ", show: (v) => v.join(", "),
      save: async (names) => {
        const changes = { artists: names };
        // Albums and artist pages follow the album artist: when it was one of the names taken away, the whole album may follow.
        const boss = tags.albumartist, album = tags.album;
        let others = [];
        if (boss && artistsBefore.includes(boss) && !names.includes(boss) && names[0]) {
          const mates = S.library().tracks.filter((x) => x.id !== song.id && (x.albumartist || x.artist) === boss && (x.album || "") === album);
          const what = album ? t("the album %(album)s", { album: C.q(album) }) + (mates.length ? " (" + C.many(mates.length + 1, "song") + ")" : "") : t("this song");
          if (await cd.confirm(t("Change the album artist of %(what)s from %(old)s to %(new)s too? Albums and artist pages follow the album artist.",
            { what, old: C.q(boss), new: C.q(names[0]) }), { confirmLabel: t("Change it too") })) {
            changes.albumartist = names[0];
            others = mates.map((x) => x.uid);
          }
        }
        await write(song, changes);
        if (others.length) await C.changing("Writing the songs", () => C.change("musicCareChangeSongs", { ids: others, changes: { albumartist: changes.albumartist } }));
        if (changes.albumartist) { tags.albumartist = changes.albumartist; rows.set("albumartist", changes.albumartist); }
        artistsBefore = names;
        heading.lastChild.textContent = names.join(", ");
        return names;
      } });
    const OPTIONAL = [
      ["album", "Album", "disc-3", () => text("album", "Album", "disc-3")],
      ["albumartist", "Album artist", "user", () => text("albumartist", "Album artist", "user")],
      ["tracknumber", "Track", "hash", () => text("tracknumber", "Track", "hash")],
      ["discnumber", "Disc", "disc", () => text("discnumber", "Disc", "disc")],
      ["date", "Year or date", "calendar", () => text("date", "Year or date", "calendar")],
      ["genre", "Genres", "tags", () => ({ key: "genre", label: "Genres", icon: "tags", value: genresOf(tags.genre), edit: "choices", max: 3,
        choices: () => [...new Set([...(have.genres || []), ...genresOf(tags.genre)])].map((g) => [g, g]), show: (v) => v.join(", "),
        save: async (list) => { const value = list.join("; "); await write(song, { genre: value }); tags.genre = value; return list; } })],
      ["releasecountry", "Country", "globe", () => code("releasecountry", "country", "Country", "globe")],
      ["language", "Language", "languages", () => code("language", "language", "Language", "languages")],
      ["lyrics", "Lyrics", "mic", () => ({ key: "lyrics", label: "Lyrics", icon: "mic", value: lyrics, edit: "long",
        show: (v) => h("span", { class: "vi-text snd-details-lyrics" }, v),
        save: async (value) => { await C.change("musicCareChangeSong", { lyrics: value }, { track_id: song.uid }); lyrics = value; S.paintLyrics(); return value; } })],
    ];
    function code(key, kind, label, iconName) {
      return { key, label, icon: iconName, value: tags[key], edit: "choice", show: (v) => C.codeName(kind, v),
        choices: () => [["", t("None")], ...C.codes(kind).map((c) => [c, C.codeName(kind, c)]).sort((a, b) => a[1].localeCompare(b[1]))],
        save: async (value) => { await write(song, { [key]: value }); tags[key] = value; return value; } };
    }
    // Calm rows: only the filled details show; the rest wait behind "Add a detail".
    const filled = (key) => (key === "lyrics" ? !!lyrics.trim() : key === "genre" ? genresOf(tags.genre).length > 0 : !!String(tags[key] || "").trim());
    OPTIONAL.filter(([key]) => filled(key)).forEach(([, , , make]) => rows.add(make()));
    rows.addDetail(OPTIONAL.map(([key, label, iconName, make]) => ({ key, label, icon: iconName, add: make })));
    const file = cd("inspector").make();
    file.add({ key: "path", label: "File", icon: "file-music", value: have.path });

    const fill = (bySound) => C.findSong(song, { title: tags.title, artist: artistsBefore[0] || "", album: tags.album }, bySound, async (r) => {
      const changes = {};
      for (const key of ["title", "album", "albumartist", "tracknumber", "discnumber", "date"]) if (r[key] && r[key] !== tags[key]) changes[key] = r[key];
      if (r.artists && r.artists.length) changes.artists = r.artists;
      if (!Object.keys(changes).length) { toast("The song already has these details"); return; }
      try {
        await C.change("musicCareChangeSong", changes, { track_id: song.uid });
        await C.applied(t("Filled from %(album)s", { album: r.album + (r.date ? " (" + r.date.slice(0, 4) + ")" : "") }));
        if (shown === song) S.showSong(song);
      } catch (e) { C.failed(e); }
    });
    menu.addEventListener("click", (e) => {
      e.stopPropagation();
      S.openMenu(menu, [
        ["Fill from MusicBrainz", () => fill(false), { icon: "search" }],
        ["Recognise by its sound", () => fill(true), { icon: "audio-lines" }],
        ["Change the cover", () => S.choosePicture(picker, cover), { icon: "image" }],
        ...(have.cover ? [["Remove the cover", async () => { try { await write(song, { cover: "" }); have.cover = false; cover.replaceChildren(S.art({}, 160)); toast("Cover removed"); } catch (err) { C.failed(err); } }, { icon: "image-off" }]] : []),
        null,
        ["Delete track", () => C.confirm(t("Move %(title)s to the bin?", { title: song.title || t("this song") }), t("Move to bin"), async () => {
          await C.change("musicCareTrash", { ids: [song.uid] });
          close();
          await C.applied("Song moved to the bin");
        }), { icon: "trash", danger: true }],
      ]);
    });
    // The side panel's head (kit "Side panel"): the cover, the song's title and artists, then ⋯ and X.
    heading.classList.add("cd-side-title");
    cover.classList.add("cd-side-pic");
    panel.replaceChildren(h("div", { class: "snd-side-head cd-side-head" }, cover, picker, heading, menu, shut), rows, file);
  }

  // Escape closes the panel when nothing else is open over it.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || panel.hidden || e.defaultPrevented) return;
    if (cd.window.isOpen() || cd.floating.isOpen()) return;
    if (e.target.closest && e.target.closest("input, textarea, [contenteditable]")) return;
    close();
  });
  // A new page keeps the panel; a song that went away (deleted, merged) closes it.
  window.addEventListener("hashchange", () => { if (shown && !S.library().tracks.some((x) => x.id === shown.id)) close(); });
})();
