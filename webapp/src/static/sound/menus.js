/* The right-click menus, and "Add to playlist" as a grid of covers. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, art, picture, tracksOf, openMenu, closeMenu, toast, send, many, attempt, albums, takesPart, link } = S;

  // ---------------------------------------------------------------- add to playlist
  let picker = null;
  const close = () => { if (picker) { picker.remove(); picker = null; } };
  S.pickPlaylist = (list) => {
    close();
    closeMenu();
    if (!list.length) return;
    const made = S.library().playlists.filter((p) => !p.rules);
    const added = (name) => "Added " + (list.length === 1 ? "" : many(list.length, "song") + " ") + "to " + name;
    const cell = (cover, name, sub, work) => h("button", { type: "button", class: "snd-tile snd-made", onclick: work }, cover, h("span", {}, name), h("span", { class: "snd-sub" }, sub));
    const naming = () => {
      close();
      S.playlistWindow(null, { songs: list, added: (name) => toast(added(name)) });
    };
    const grid = h("div", { class: "snd-picker-grid" },
      cell(h("span", { class: "snd-art" }, icon("plus")), "New playlist", list.length === 1 ? S.title(list[0]) : many(list.length, "song"), naming),
      made.map((p) => cell(picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song"), () => {
        close();
        S.savePlaylist(p, [...p.tracks, ...list.map((t) => t.path)], added(p.name));
      })));
    picker = h("div", { class: "snd-picker", onclick: (e) => { if (e.target === picker) close(); } },
      h("div", { class: "snd-picker-box", role: "dialog", "aria-modal": "true", "aria-label": "Add to playlist" },
        h("div", { class: "snd-side-head" }, h("strong", {}, "Add to playlist"), h("button", { type: "button", class: "icon-btn", title: window.t("Close"), "aria-label": "Close", onclick: close }, icon("x"))),
        grid));
    // Over the full player it must be inside it, or the browser's full screen would hide it.
    const full = document.getElementById("full");
    (full.hidden ? document.body : full).append(picker);
    picker.querySelector(".snd-tile").focus();
  };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && picker) { e.stopImmediatePropagation(); close(); } }, true);
  window.addEventListener("hashchange", close);

  // ---------------------------------------------------------------- right click
  // The songs behind a link such as an album tile or a shelf entry.
  function behind(href) {
    const [name, ...rest] = href.replace(/^#\/?/, "").split("/").map((x) => { try { return decodeURIComponent(x); } catch (e) { return x; } });
    const lib = S.library(), all = lib.tracks;
    if (name === "album") { const a = albums(all).find((x) => x.artist === rest[0] && x.name === rest[1]); return a && { tracks: a.tracks, artist: a.artist }; }
    if (name === "artist") return { tracks: albums(all.filter((t) => takesPart(t, rest[0]))).flatMap((a) => a.tracks) };
    if (name === "genre") return { tracks: all.filter((t) => (t.genre || "No genre") === rest[0]) };
    if (name === "mix") return { tracks: S.daily() };
    if (name === "liked") return { tracks: all.filter((t) => t.favourite) };
    if (name === "collection") { const c = lib.collections.find((x) => x.key === rest[0]); return c && { tracks: tracksOf(c.tracks) }; }
    if (name === "playlist") { const p = lib.playlists.find((x) => x.uid === rest[0]); return p && { tracks: tracksOf(p.tracks), playlist: p }; }
    return null;
  }
  const deletePlaylist = (p) => window.CCUI.confirm("Delete the playlist " + p.name + "?").then((yes) => yes && attempt(async () => {
    const at = "/sound/data/playlists/" + encodeURIComponent(p.uid);
    await send(at + "/delete");
    await S.load();
    if (location.hash === link("playlist", p.uid)) location.hash = "#/"; else S.render();
    toast("Playlist deleted", { actionLabel: "Undo", onAction: () => attempt(async () => { await send(at + "/restore"); await S.load(); S.render(); }, "It could not be restored") });
  }, "The playlist could not be deleted"));
  const listEntries = (list) => (list.length ? [
    ["Play", () => S.play(list, 0, false)],
    ["Shuffle", () => S.play(list, Math.floor(Math.random() * list.length), true)],
    null,
    ["Play next", () => S.enqueue(list, true)],
    ["Add to queue", () => S.enqueue(list, false)],
    ["Add to playlist…", () => S.pickPlaylist(list)],
  ] : []);

  document.addEventListener("contextmenu", (e) => {
    const target = e.target;
    // Text fields, selected text, the video and Shift keep the browser's own menu.
    if (e.defaultPrevented || e.shiftKey || target.closest("input, textarea, #cinema, a[href^='http'], a[href='/']") || String(window.getSelection())) return;
    // Only the page's body and its side panels have Sound's own menus (István, 2026-12-13): the header, the player's
    // buttons and the lyrics keep the browser's.
    const zone = target.closest(".snd-main, .snd-side, .snd-queue, .snd-left, .snd-full-song");
    if (!zone) return;
    const at = { x: e.clientX, y: e.clientY }, anchor = { contains: () => false, closest: (q) => target.closest(q), setAttribute() {}, focus() {}, isConnected: false };
    const show = (entries) => {
      if (!entries.length) return;
      e.preventDefault();
      closeMenu();
      openMenu(anchor, entries, target.closest("#full") || undefined, at);
    };
    const table = S.table(), line = target.closest(".snd-line[data-i]");
    if (line && table) {
      const i = Number(line.dataset.i);
      if (S.chosen.has(i) && S.chosen.size > 1) {
        const list = S.selected();
        show([...listEntries(list), null, ["Like", () => S.favouriteAll(list, true)], ["Unlike", () => S.favouriteAll(list, false)], ["Edit details…", () => S.editSongs(list), { icon: "pencil" }], null, ["Clear the selection", S.clearSelection]]);
      } else {
        e.preventDefault();
        closeMenu();
        S.songMenu(line, table.list[i], table.playlist, at);
      }
      return;
    }
    const queued = target.closest(".snd-queued"), playing = target.closest(".snd-left, .snd-full-song");
    if (queued || playing) {
      const t = queued ? S.queued(+queued.dataset.q) : S.current();
      if (!t) return;
      e.preventDefault();
      closeMenu();
      S.songMenu(anchor, S.byPath().get(t.path) || t, null, at);
      return;
    }
    const made = target.closest(".snd-made");
    if (made && made.ccTracks) { show(listEntries(made.ccTracks)); return; }
    const a = target.closest("a[href^='#/']"), found = a && behind(a.getAttribute("href"));
    if (found) {
      const p = found.playlist;
      show([["Open", () => { location.hash = a.getAttribute("href"); }], null, ...listEntries(found.tracks),
        ...(found.artist ? [null, ["Go to artist", () => { location.hash = link("artist", found.artist); }]] : []),
        ...(p ? [null, ["Edit", () => S.editPlaylist(p)], ["Export as M3U", () => S.exportPlaylist(p)], ["Delete", () => deletePlaylist(p)]] : [])]);
      return;
    }
    if (target.closest("a, button, video, .snd-menu, .snd-picker, .snd-left, .snd-full-song")) return;
    // An empty place in a side panel: what that panel holds.
    if (zone.matches(".snd-side")) { show([["New playlist", () => S.playlistWindow()], ["Import a playlist (M3U)", () => S.importPlaylist()]]); return; }
    if (zone.matches(".snd-queue")) {
      const queue = S.player.queue;
      if (queue.length) show([["Save as playlist", () => document.querySelector('[data-do="queue-save"]').click(), { icon: "list-plus" }], ["Clear the queue", () => document.querySelector('[data-do="queue-clear"]').click(), { icon: "trash" }]]);
      return;
    }
    // An empty place in the body: the page's songs and Sound's own places.
    if (target.closest(".snd-care, .snd-settings, .snd-selection")) return;
    const songs = table && table.list.length ? table.list : null;
    show([["Refresh the music list", () => attempt(async () => { await S.load(); S.render(); toast(window.t("%(what)s in your music", { what: many(S.library().tracks.length, "song") })); }, "The music could not be read")], null,
      ["New playlist", () => S.playlistWindow()], ["Import a playlist (M3U)", () => S.importPlaylist()], ...(songs ? [["Select all", () => S.selectAll(), { key: "Ctrl+A" }]] : []), null,
      ["Library care", () => { location.hash = "#/care"; }], ["Statistics", () => { location.hash = "#/stats"; }], ["Settings", () => { location.hash = "#/settings"; }]]);
  });
})();
