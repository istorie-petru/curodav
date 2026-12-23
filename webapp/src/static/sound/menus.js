/* The right-click menus, and "Add to playlist" as a grid of covers. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, art, picture, tracksOf, closeMenu, toast, api, many, attempt, albums, takesPart, link } = S;

  // ---------------------------------------------------------------- add to playlist
  S.pickPlaylist = (list) => {
    closeMenu();
    if (!list.length) return;
    const made = S.library().playlists.filter((p) => !p.rules);
    const added = (name) => "Added " + (list.length === 1 ? "" : many(list.length, "song") + " ") + "to " + name;
    const cell = (cover, name, sub, work) => h("button", { type: "button", class: "snd-tile snd-made", onclick: work }, cover, h("span", {}, name), h("span", { class: "snd-sub" }, sub));
    const naming = () => {
      w.close();
      S.playlistWindow(null, { songs: list, added: (name) => toast(added(name)) });
    };
    const grid = h("div", { class: "snd-picker-grid" },
      cell(h("span", { class: "snd-art" }, icon("plus")), "New playlist", list.length === 1 ? S.title(list[0]) : many(list.length, "song"), naming),
      made.map((p) => cell(picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song"), () => {
        w.close();
        S.savePlaylist(p, [...p.tracks, ...list.map((t) => t.path)], added(p.name));
      })));
    const w = cd.window({ title: "Add to playlist", kind: "find", cancel: window.t("Cancel"), overlayClass: "snd-picker", body: [grid] });
  };

  // ---------------------------------------------------------------- right click
  // The songs behind a link such as an album tile or a shelf entry.
  function behind(href) {
    const [name, ...rest] = href.replace(/^#\/?/, "").split("/").map((x) => { try { return decodeURIComponent(x); } catch (e) { return x; } });
    const lib = S.library(), all = lib.tracks;
    if (name === "album") { const a = albums(all).find((x) => x.artist === rest[0] && x.name === rest[1]); return a && { tracks: a.tracks, artist: a.artist }; }
    if (name === "artist") return { tracks: albums(all.filter((t) => takesPart(t, rest[0]))).flatMap((a) => a.tracks) };
    if (name === "genre") return { tracks: all.filter((t) => S.hasGenre(t, rest[0])) };
    if (name === "mix") return { tracks: S.daily() };
    if (name === "liked") return { tracks: all.filter((t) => t.favourite) };
    if (name === "collection") { const c = lib.collections.find((x) => x.key === rest[0]); return c && { tracks: tracksOf(c.tracks) }; }
    if (name === "playlist") { const p = lib.playlists.find((x) => x.uid === rest[0]); return p && { tracks: tracksOf(p.tracks), playlist: p }; }
    return null;
  }
  const deletePlaylist = (p) => cd.confirm("Delete the playlist " + p.name + "?").then(async (yes) => { if (!yes) return false; await attempt(async () => {
    await api.musicDeletePlaylist({ uid: p.uid });
    await S.load();
    if (location.hash === link("playlist", p.uid)) location.hash = "#/"; else S.render();
    toast("Playlist deleted", { actionLabel: "Undo", onAction: () => attempt(async () => { await api.musicRestorePlaylist({ uid: p.uid }); await S.load(); S.render(); }, "It could not be restored") });
  }, "The playlist could not be deleted"); return true; });
  S.deletePlaylist = deletePlaylist;
  const listEntries = (list) => (list.length ? [
    ["Play", () => S.play(list, 0, false)],
    ["Shuffle", () => S.play(list, Math.floor(Math.random() * list.length), true)],
    null,
    ["Play next", () => S.enqueue(list, true)],
    ["Add to queue", () => S.enqueue(list, false)],
    ["Add to playlist…", () => S.pickPlaylist(list)],
  ] : []);

  cd.contextMenu(document, (target) => {
    if (target.closest("#cinema, a[href^='http'], a[href='/']")) return null; // the browser's own menu
    // Only the page's body and its side panels have Sound's own menus (István, 2026-12-13): the header, the player's
    // buttons and the lyrics keep the browser's.
    const zone = target.closest(".snd-main, .snd-side, .snd-queue, .snd-left, .snd-full-song");
    if (!zone) return null;
    const show = (rows) => (rows.length ? S.menuItems(rows) : null);
    const table = S.table(), line = target.closest(".snd-line[data-i]");
    if (line && table) {
      const i = Number(line.dataset.i);
      if (S.chosen.has(i) && S.chosen.size > 1) {
        const list = S.selected();
        return show([...listEntries(list), null, ["Like", () => S.favouriteAll(list, true)], ["Unlike", () => S.favouriteAll(list, false)], ["Edit details…", () => S.editSongs(list), { icon: "pencil" }], null, ["Clear the selection", S.clearSelection]]);
      }
      return S.songItems(table.list[i], table.playlist, line);
    }
    const queued = target.closest(".snd-queued"), playing = target.closest(".snd-left, .snd-full-song");
    if (queued || playing) {
      const t = queued ? S.queued(+queued.dataset.q) : S.current();
      return t ? S.songItems(S.byPath().get(t.path) || t) : null;
    }
    const made = target.closest(".snd-made");
    if (made && made.ccTracks) return show(listEntries(made.ccTracks));
    const a = target.closest("a[href^='#/']"), found = a && behind(a.getAttribute("href"));
    if (found) {
      const p = found.playlist;
      return show([["Open", () => { location.hash = a.getAttribute("href"); }], null, ...listEntries(found.tracks),
        ...(found.artist ? [null, ["Go to artist", () => { location.hash = link("artist", found.artist); }]] : []),
        ...(p ? [null, ["Edit", () => S.editPlaylist(p)], ["Export as M3U", () => S.exportPlaylist(p)], ["Delete", () => deletePlaylist(p)]] : [])]);
    }
    // An empty place (a side panel, the queue, the page): the browser's own menu. Right click is for the thing under the pointer
    // only (István 2026-12-22); what a panel can do is on its own buttons.
    return null;
  });
})();
