/* Curodav Sound: one page whose views change by the address after "#", so the music never stops while browsing.
   Data comes from /api/v1 through the generated client (static/api), covers and songs from there too, opened by the media cookie. */
(function () {
  "use strict";
  const view = document.getElementById("view"), side = document.getElementById("side"), sideBody = document.getElementById("side-body");
  const full = document.getElementById("full"), sidePlaylists = document.querySelector("[data-side-playlists]");
  const bar = document.getElementById("player"), search = document.querySelector("[data-search]");
  const KEY = "cc-sound";
  // The playing itself (queue, shuffle, repeat, media keys, the saved place) is the shared player cd.player.
  const FILES = "/api/v1/media/music";
  const P = cd.player({
    stream: (t) => FILES + "/tracks/" + t.uid + "/stream",
    key: KEY,
    keep: (p) => ({ queue: p.queue.map((t) => t.path), index: p.index, time: p.audio.currentTime || 0, shuffle: p.shuffle, repeat: p.repeat }),
    stopAfter: () => !!(window.ccSound.stopAfter && window.ccSound.stopAfter()),
    metadata: (t) => ({ title: title(t), artist: t.artist || "", album: t.album || "", artwork: t.has_cover ? [256, 512].map((n) => ({ src: cover(t, n), sizes: n + "x" + n, type: "image/jpeg" })) : [] }),
  });
  const audio = P.audio;
  let lib = { tracks: [], playlists: [], collections: [] }, byPath = new Map();
  let fullLyrics = true;
  let listened = 0, lastTick = 0, counted = false, lyrics = null, toolsPanel = null;
  let table = null, drawn = "", keptRows = 0;
  const seed = Date.now() % 1000000;
  const chosen = new Set(); // places in the song table on the page

  // ---------------------------------------------------------------- small helpers
  const h = cd.h;
  const icon = (name) => cd.icon(name);
  const button = (label, name, onclick, cls) => h("button", { type: "button", class: cls || "btn", onclick }, icon(name), " " + label);
  const iconButton = (label, name, onclick) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick }, icon(name));
  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  const toast = (message, extra) => cd.toast(message, extra);
  const empty = (text) => cd("empty", { title: text, size: "compact" });
  const many = (n, word) => window.tn("%(num)s " + word, "%(num)s " + word + "s", n);  // keys: "%(num)s song" and so on (i18n/ro/scripts.json)

  const api = window.CurodavApi.open("sound", { media: true });
  const attempt = (work, failed) => work().catch(() => toast(failed, { variant: "error" }));
  // Work that takes a while: one toast with a bar, which stays across Sound's pages. Quick work shows none.
  function progress(heading) {
    let shown = null, closed = false, now = { message: "Working…", progress: null };
    const options = () => ({ title: heading, icon: "refresh-cw", ...now });
    const show = () => { if (!closed && !shown) shown = cd.toast("", { ...options(), persistent: true, className: "toast-job" }); };
    const wait = setTimeout(show, 500);
    return {
      set(done, total, note) {
        now = { message: total ? done + " of " + total + (note ? " · " + note : "") : "Working…", progress: total ? done / total : null };
        if (shown) shown.set(options());
      },
      end() { closed = true; clearTimeout(wait); if (shown) shown.dismiss(); },
    };
  }
  // Runs `step` on each item in turn under one progress toast; leaving Curodav meanwhile asks first.
  let busy = 0;
  window.addEventListener("beforeunload", (e) => { if (busy) e.preventDefault(); });
  async function each(heading, items, step) {
    const p = progress(heading);
    busy++;
    try {
      for (let i = 0; i < items.length; i++) { p.set(i, items.length); await step(items[i], i); }
    } finally { busy--; p.end(); }
  }

  // ---------------------------------------------------------------- the library
  // The library is kept in the browser (Cache API) and shown at once on the next open, then asked for again with its
  // ETag: an unchanged library is a short 304 and nothing is drawn twice (István, 2026-12-13).
  const LIB_URL = "/sound/library";  // the name its copy is kept under
  let libTag = "", readingTimer = 0;
  const libBox = () => (window.caches ? caches.open(KEY) : Promise.reject(new Error("no cache")));
  // Japanese, Korean, Chinese and Cyrillic titles and names show in Latin letters (István, 2026-12-17): the server sends
  // each song's readings under "latin" while that setting is on; the originals stay in t.original, so search finds both.
  function inLatin(found) {
    const pics = found.artist_pictures || (found.artist_pictures = {});
    for (const t of found.tracks || []) {
      if (!t.latin) continue;
      t.original = {};
      for (const [key, value] of Object.entries(t.latin)) { t.original[key] = t[key]; t[key] = value; }
      const was = (k) => (Array.isArray(t.original[k]) ? t.original[k] : k in t.original ? [t.original[k]] : []);
      const now = (k) => (Array.isArray(t[k]) ? t[k] : [t[k]]);
      for (const key of ["artists", "album_artists", "albumartist", "artist"]) was(key).forEach((n, i) => { const shown = now(key)[i]; if (pics[n] && shown && !pics[shown]) pics[shown] = pics[n]; });
      delete t.latin;
    }
    return found;
  }
  function take(found) {
    lib = inLatin(found);
    byPath = new Map(lib.tracks.map((t) => [t.path, t]));
    // The queue takes the songs' new details.
    P.queue = P.queue.map((t) => byPath.get(t.path) || t);
    // Lyrics written or deleted in Library care show at once: a changed file drops the lyrics kept for it.
    if (lyrics && P.queue[P.index] && lyrics.path === P.queue[P.index].path && lyrics.version !== P.queue[P.index].version) lyrics = null;
    if (P.queue.length) { paint(); paintSide(); }
  }
  async function keptLibrary() {
    try {
      const kept = await (await libBox()).match(LIB_URL);
      if (!kept) return null;
      const found = await kept.json();
      libTag = kept.headers.get("ETag") || "";
      return found && Array.isArray(found.tracks) && found.tracks.length ? found : null;
    } catch (e) { return null; }
  }
  // Reads the library; true when it differs from what is shown.
  async function load() {
    let resp;
    try { resp = await api.response("musicLibrary", undefined, undefined, { cache: "no-cache" }); }
    catch (e) { if (e.signedOut) { window.location.reload(); return false; } throw e; }
    const tag = resp.headers.get("ETag") || "", copy = resp.clone();
    const found = await resp.json();
    libBox().then((box) => box.put(LIB_URL, copy)).catch(() => {});
    const changed = !tag || tag !== libTag || found.tracks.length !== lib.tracks.length;
    libTag = tag;
    if (changed) take(found);
    // Songs being read again in the background: asked for again until that is done.
    clearTimeout(readingTimer);
    if (found.reading) readingTimer = setTimeout(() => load().then((again) => { if (again) render(); }).catch(() => {}), 4000);
    return changed;
  }

  const albumArtist = (t) => t.albumartist || t.artist || "Unknown artist";
  const albumKey = (t) => albumArtist(t) + "\u001f" + (t.album || "");
  const songArtists = (t) => (t.artists && t.artists.length ? t.artists : [albumArtist(t)]);
  const albumArtists = (t) => (t.album_artists && t.album_artists.length ? t.album_artists : [albumArtist(t)]);
  const takesPart = (t, name) => songArtists(t).includes(name) || albumArtists(t).includes(name);
  const title = (t) => t.title || t.path.split("/").pop();
  const cover = (t, size) => FILES + "/tracks/" + t.uid + "/cover?size=" + size + "&v=" + t.version;
  const link = (...parts) => "#/" + parts.map(encodeURIComponent).join("/");
  const tracksOf = (paths) => paths.map((p) => byPath.get(p)).filter(Boolean);

  function albums(list) {
    const found = new Map();
    for (const t of list) {
      const key = albumKey(t);
      if (!found.has(key)) found.set(key, { key, name: t.album || "No album", artist: albumArtist(t), tracks: [], added: "" });
      const a = found.get(key);
      a.tracks.push(t);
      if (t.added_at > a.added) a.added = t.added_at;
    }
    for (const a of found.values()) a.tracks.sort((x, y) => x.disc - y.disc || x.track - y.track || title(x).localeCompare(title(y)));
    return [...found.values()].sort((a, b) => a.artist.localeCompare(b.artist) || a.name.localeCompare(b.name));
  }

  function art(t, size) {
    const box = h("span", { class: "snd-art" }, icon("music"));
    if (t && t.has_cover) box.append(coverImg(t, size));
    return box;
  }
  // A cover that did not come (the server busy, the connection dropped) is asked for once more before the icon stays.
  function coverImg(t, size) {
    const img = h("img", { alt: "", loading: "lazy", decoding: "async", src: cover(t, size) });
    let tries = 0;
    img.addEventListener("error", () => {
      if (tries++) { img.remove(); return; }
      setTimeout(() => { if (img.isConnected) img.src = cover(t, size) + "&again=1"; }, 1500);
    });
    return img;
  }
  // A mix's cover (István, 2026-12-12): four of its albums' covers in a grid; the Top mixes always, and a mix with fewer
  // than four albums that have a cover, get an abstract picture made from the mix's name: three palette colours blended
  // as soft shapes, one of four layouts, and the mix's icon. Classes only (no inline styles: CSP).
  const MIX_COLOURS = ["violet", "teal", "coral", "indigo", "amber", "magenta", "sky", "green", "rose"];
  const MIX_ICONS = { "on-repeat": "repeat", "recently-played": "clock", "most-played": "trending-up", favourites: "heart" };
  function mixArt(list, size, name, key = "") {
    const top = key.startsWith("top-");
    const seen = new Set(), four = [];
    for (const t of top ? [] : list) {
      const album = albumArtist(t) + "\u0000" + (t.album || "");
      if (!t.has_cover || seen.has(album)) continue;
      seen.add(album);
      four.push(t);
      if (four.length === 4) break;
    }
    if (four.length === 4) return h("span", { class: "snd-art snd-mix-grid" }, ...four.map((t) => coverImg(t, Math.ceil(size / 2))));
    let n = 7;
    for (const ch of key + (name || "")) n = (Math.imul(n, 31) + ch.codePointAt(0)) >>> 0;
    n = Math.imul(n ^ (n >>> 16), 0x45d9f3b) >>> 0;  // spread it, so close names look apart
    n = (n ^ (n >>> 16)) >>> 0;
    const len = MIX_COLOURS.length, one = n % len, two = (one + 1 + (n >>> 5) % (len - 1)) % len;
    let three = (two + 1 + (n >>> 9) % (len - 1)) % len;
    while (three === one || three === two) three = (three + 1) % len;
    const [a, b, c] = [one, two, three].map((k) => MIX_COLOURS[k]);
    return h("span", { class: `snd-art snd-mix-made snd-mix-shape-${(n >>> 11) % 4} snd-mix-a-${a} snd-mix-b-${b} snd-mix-c-${c}` },
      icon(top ? "trophy" : MIX_ICONS[key] || "sparkles"));
  }
  function picture(p, tracks) {
    if (!p.picture) return art(tracks[0], 300);
    return h("span", { class: "snd-art" }, h("img", { alt: "", src: FILES + "/playlists/" + p.uid + "/picture?v=" + p.picture }));
  }
  const tile = (href, pictureEl, name, sub) => h("a", { class: "snd-tile", href }, pictureEl, h("span", {}, name), h("span", { class: "snd-sub" }, sub));
  const albumTile = (a) => tile(link("album", a.artist, a.name), art(a.tracks[0], 300), a.name, a.artist);

  // Long lists are drawn a part at a time, the rest as the end comes into view.
  function paged(container, items, draw, step = 120) {
    let shown = 0;
    const end = h("div", {});
    const more = () => {
      items.slice(shown, shown + step).forEach((item, i) => container.insertBefore(draw(item, shown + i), end));
      shown += step;
      if (shown >= items.length) { watch.disconnect(); end.remove(); }
    };
    const watch = new IntersectionObserver((entries) => { if (entries[0].isIntersecting) more(); }, { root: view, rootMargin: "600px" });
    container.append(end);
    // Drawn again in place, a list keeps as many rows as it showed, so the page does not jump.
    do more(); while (shown < Math.min(items.length, keptRows));
    if (shown < items.length) watch.observe(end);
    return container;
  }

  const artistLinks = (names) => names.flatMap((name, i) => [i ? ", " : null, h("a", { href: link("artist", name) }, name)]).filter(Boolean);
  const added = (t) => window.cd.dates.fmtShort(t.added_at, true); // the hub's dates
  function songLine(t, i, list, extra) {
    const at = () => Number(line.dataset.i);  // the row's place now: dragging a playlist row moves it without drawing the page again
    const line = h("div", { class: "snd-line cd-table-row" + (chosen.has(i) ? " chosen" : ""), "data-path": t.path, "data-i": i, ondblclick: () => { if (!chosen.size) play(list, at()); } },
      h("span", { class: "snd-lead" },
        h("button", { type: "button", class: "snd-pick", role: "checkbox", "aria-checked": String(chosen.has(i)), "aria-label": "Select " + title(t), "data-pick": i }, icon("check")),
        h("button", { type: "button", class: "snd-num", title: "Play " + title(t), "aria-label": "Play " + title(t), onclick: () => play(list, at()) }, h("span", {}, String(i + 1)), icon("play"))),
      h("div", { class: "snd-song" }, art(t, 96),
        h("div", { class: "snd-title", onclick: (e) => { if (!e.target.closest("a")) play(list, at()); } },
          h("span", {}, h("button", { type: "button", class: "snd-name" }, title(t))), h("span", { class: "snd-sub" }, artistLinks(songArtists(t))))),
      h("a", { class: "snd-album", href: link("album", albumArtist(t), t.album || "No album") }, t.album),
      h("span", { class: "snd-sub snd-added" }, added(t)),
      h("button", { type: "button", class: "icon-btn snd-like", title: window.t("Like"), "aria-label": "Like", "aria-pressed": String(!!t.favourite), "data-like": t.path, onclick: () => favourite(t) }, icon("heart")),
      h("span", { class: "snd-sub snd-len" }, clock(t.duration)),
      iconButton("More", "more", (e) => songMenu(e.currentTarget, t, extra)));
    if (P.queue[P.index] && P.queue[P.index].path === t.path) line.classList.add("playing");
    // A hand-made playlist, shown whole, is put in order by dragging: the row moves where it is dropped and the page is not drawn again.
    if (extra && list.length === extra.tracks.length) draggable(line, i, (from, to) => {
      const kept = extra.tracks.slice();
      kept.splice(to, 0, ...kept.splice(from, 1));
      list.splice(to, 0, ...list.splice(from, 1));
      moveRow(line.parentElement, from, to);
      savePlaylist(extra, kept, null, true);
    });
    return line;
  }
  // Moves a drawn row and numbers the rows again; the rows' buttons read their place from data-i, so they keep working.
  function moveRow(box, from, to) {
    const rows = [...box.querySelectorAll(".snd-line[data-i]")];
    if (!rows[from] || !rows[to]) return render();
    if (from < to) rows[to].after(rows[from]); else rows[to].before(rows[from]);
    if (chosen.size) { chosen.clear(); document.dispatchEvent(new CustomEvent("snd:chosen")); }
    box.querySelectorAll(".snd-line[data-i]").forEach((row, k) => {
      row.dataset.i = k;
      row.querySelector("[data-pick]").dataset.pick = k;
      row.querySelector(".snd-num span").textContent = String(k + 1);
    });
  }
  function draggable(el, i, move) {
    el.draggable = true;
    const place = () => (el.dataset.i !== undefined ? Number(el.dataset.i) : i);
    el.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/x-snd-row", String(place())); e.dataTransfer.effectAllowed = "move"; });
    el.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("text/x-snd-row")) { e.preventDefault(); el.classList.add("drop"); } });
    el.addEventListener("dragleave", () => el.classList.remove("drop"));
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      el.classList.remove("drop");
      const from = +e.dataTransfer.getData("text/x-snd-row");
      if (from !== place()) move(from, place());
    });
  }
  const songs = (list, extra) => {
    table = { list, playlist: extra || null };
    return paged(h("div", { class: "cd-table snd-table" },
      h("div", { class: "snd-line snd-line-head cd-table-head" }, h("span", { class: "snd-lead" },
        h("button", { type: "button", class: "snd-pick", role: "checkbox", "aria-checked": "false", "aria-label": "Select all", title: window.t("Select all"), "data-pick-all": true }, icon("check")),
        h("span", { class: "snd-num" }, "#")), h("span", {}, "Title"), h("span", { class: "snd-album" }, "Album"),
        h("span", { class: "snd-added" }, "Date added"), h("span", {}), h("span", { class: "snd-len" }, "Time"), h("span", {}))), list, (t, i) => songLine(t, i, list, extra));
  };
  const albumSongs = (list) => { const box = songs(list); box.classList.add("snd-table-album"); return box; };
  const playActions = (list, ...more) => h("div", { class: "snd-actions" },
    h("button", { type: "button", class: "snd-big-play", title: window.t("Play"), "aria-label": "Play", onclick: () => play(list, 0, false) }, icon("play")),
    iconButton("Shuffle play", "shuffle", () => play(list, Math.floor(Math.random() * list.length), true)), ...more);
  const hero = (pictureEl, kind, name, ...facts) => h("div", { class: "snd-head" }, pictureEl,
    h("div", {}, h("div", { class: "snd-kind" }, kind), name, h("div", { class: "snd-sub" }, ...facts)));
  // Liked songs wears a made cover like the mixes, always the same one (István 2026-12-24): rings round a filled heart in rose and coral.
  const heartArt = () => h("span", { class: "snd-art snd-mix-made snd-mix-shape-0 snd-mix-a-rose snd-mix-b-coral snd-mix-c-magenta snd-liked-art" }, icon("heart"));

  // ---------------------------------------------------------------- menus
  const closeMenu = () => cd.menu.close();
  // Menus look and read like the explorer's: an icon per row, groups with lines between, key hints on the right.
  const MENU_ICONS = [[/^Play next/, "list-start"], [/^Play$/, "play"], [/^Shuffle/, "shuffle"], [/^Add to queue/, "list-end"], [/^Add to playlist/, "list-plus"],
    [/^(Remove from favourites|Unlike)/, "heart-off"], [/^(Add to favourites|Like)/, "heart"], [/^Select/, "check-square"], [/^Clear/, "x"], [/^Go to album/, "disc-3"],
    [/^Go to artist/, "user"], [/^Open/, "external-link"], [/^(Edit|Change|Rename)/, "pencil"], [/^Delete/, "trash"], [/^Remove/, "x"], [/^New playlist/, "plus"],
    [/^Back/, "arrow-left"], [/^Refresh/, "rotate-cw"], [/^Statistics/, "bar-chart"], [/^Settings/, "settings"], [/^Library care/, "sparkles"], [/^Turn off/, "x"],
    [/(minutes|hour|this song)/, "timer"], [/^Mark/, "check"], [/^Find/, "search"], [/^Undo/, "rotate-ccw"], [/^Export/, "download"], [/^Import/, "upload"]];
  const iconFor = (label) => (MENU_ICONS.find(([pattern]) => pattern.test(label)) || [])[1];
  // Sound's [label, work, opts] rows become the shared menu's entries; the menu itself is the kit's.
  const menuEntry = (row) => {
    if (!row) return null;
    const [label, work, opts = {}] = row;
    return { label, onSelect: work, icon: opts.icon || iconFor(label), checked: opts.checked, dot: opts.dot, key: opts.key, danger: label.startsWith("Delete") };
  };
  // The same rows for a right click (cd.contextMenu).
  const menuItems = (rows, find) => ({ entries: rows.map(menuEntry), find, className: "explorer-context snd-menu", maxHeight: find ? "min(320px, 50vh)" : "70vh" });
  // `find` names a search box for a long list: typing narrows the rows, Enter takes the first left.
  function openMenu(anchor, rows, host, point, find) {
    const { entries, ...options } = menuItems(rows, find);
    cd.menu(anchor, entries, { ...options, host, point });
  }

  const songMenu = (anchor, t, playlist) => openMenu(anchor, songRows(t, playlist, anchor.closest("[data-i]")));
  const songItems = (t, playlist, row) => menuItems(songRows(t, playlist, row));
  function songRows(t, playlist, row) {
    const entries = [
      ["Play next", () => enqueue([t], true)],
      ["Add to queue", () => enqueue([t], false)],
      null,
      [t.favourite ? "Remove from favourites" : "Add to favourites", () => favourite(t)],
      ["Add to playlist…", () => window.ccSound.pickPlaylist([t])],
      ["Edit details…", () => window.ccSound.editSong(t), { icon: "pencil" }],
      ...(row ? [["Select", () => select(Number(row.dataset.i))]] : []),
      null,
      ["Go to album", () => { location.hash = link("album", albumArtist(t), t.album || "No album"); }],
      ...songArtists(t).map((name, _, all) => [all.length > 1 ? "Go to " + name : "Go to artist", () => { location.hash = link("artist", name); }]),
    ];
    if (playlist) entries.push(null, ["Remove from this playlist", () => {
      const kept = playlist.tracks.slice();
      kept.splice(kept.indexOf(t.path), 1);
      savePlaylist(playlist, kept);
    }]);
    return entries;
  }
  const select = (i) => { chosen.add(i); document.dispatchEvent(new CustomEvent("snd:chosen")); };
  // `quiet`: the page already shows the change (a dragged row), so it is drawn again only when saving fails.
  function savePlaylist(p, tracks, done, quiet) {
    return attempt(async () => {
      try { await api.musicChangePlaylist({ uid: p.uid }, { tracks }); } catch (e) { if (quiet) render(); throw e; }
      p.tracks = tracks;
      if (done) toast(done);
      if (quiet) return;
      // Only a page that shows playlists is drawn again.
      const { name, args } = route();
      if (name === "home" || name === "playlists" || (name === "playlist" && args[0] === p.uid)) render(); else paintSidebar();
    }, "The playlist could not be saved");
  }

  function favourite(t) {
    return attempt(async () => {
      await api.musicFavourite({ path: t.path, on: !t.favourite });
      t.favourite = !t.favourite;
      const kept = byPath.get(t.path);
      if (kept) kept.favourite = t.favourite;
      for (const q of P.queue) if (q.path === t.path) q.favourite = t.favourite;
      document.querySelectorAll("[data-like]").forEach((b) => { if (b.dataset.like === t.path) b.setAttribute("aria-pressed", String(t.favourite)); });
      paint();
      paintSidebar();
      if (route().name === "liked") render();
    }, "The favourite could not be saved");
  }

  async function favouriteAll(list, on) {
    await each(on ? "Liking songs" : "Unliking songs", list.filter((x) => !!x.favourite !== on), favourite);
  }

  // ---------------------------------------------------------------- views
  // What a page shows (István, 2026-12-13: every page has filters and search): the songs the Filters panel keeps
  // (filters.js), and on a page with a list, those its search words match. Home and Search look in all the music.
  const LOCAL = new Set(["songs", "albums", "artists", "genres", "recent", "liked", "playlists", "album", "artist", "genre", "playlist", "mix", "collection"]);
  let pageWords = "", pageQuery = null;
  const keeps = (t) => (!window.ccSound.keep || window.ccSound.keep(t)) && (!pageQuery || pageQuery.test({ ...t, title: title(t) }));
  const pick = (list) => list.filter(keeps);
  const mine = () => pick(lib.tracks);
  const narrowed = () => !!pageQuery || !!(window.ccSound.filtersOn && window.ccSound.filtersOn());
  const none = (what) => empty(narrowed() ? "Nothing matches the search and filters" : what);
  const liked = () => mine().filter((t) => t.favourite);
  // The orders the Filters panel offers, per kind of list; one choice each, kept while Sound is open.
  const sorts = { songs: "title", albums: "artist", artists: "name", genres: "name", disco: "all" };
  const ORDERS = {
    songs: { title: ["Title", (a, b) => title(a).localeCompare(title(b))],
      artist: ["Artist", (a, b) => albumArtist(a).localeCompare(albumArtist(b)) || title(a).localeCompare(title(b))],
      added: ["Newest added", (a, b) => (b.added_at || "").localeCompare(a.added_at || "")],
      plays: ["Most played", (a, b) => (b.plays || 0) - (a.plays || 0)] },
    albums: { artist: ["Artist", (a, b) => a.artist.localeCompare(b.artist) || a.name.localeCompare(b.name)],
      name: ["Name", (a, b) => a.name.localeCompare(b.name)],
      year: ["Year", (a, b) => (b.tracks[0].date || "").localeCompare(a.tracks[0].date || "") || a.name.localeCompare(b.name)],
      added: ["Newest added", (a, b) => b.added.localeCompare(a.added)] },
    artists: { name: ["Name", (a, b) => a[0].localeCompare(b[0])], plays: ["Most played", (a, b) => plays(b[1]) - plays(a[1]) || a[0].localeCompare(b[0])] },
    genres: { name: ["Name", (a, b) => a[0].localeCompare(b[0])], songs: ["Most songs", (a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0])] },
  };
  const sortBy = (kind) => (list) => list.slice().sort(ORDERS[kind][sorts[kind]][1]);
  const ordered = sortBy("songs"), sortAlbums = sortBy("albums"), sortArtists = sortBy("artists"), sortGenres = sortBy("genres");
  const chip = (label, active, onclick) => h("button", { type: "button", class: "snd-chip" + (active ? " active" : ""), "aria-pressed": String(active), onclick }, label);
  const artists = () => {
    const names = new Map();
    for (const t of mine()) {
      for (const name of new Set([...songArtists(t), ...albumArtists(t)])) { if (!names.has(name)) names.set(name, []); names.get(name).push(t); }
    }
    return [...names].sort((a, b) => a[0].localeCompare(b[0])).map(([name, list]) => [name, albums(list)]);
  };
  const quick = (href, pictureEl, name) => h("a", { class: "snd-quick", href }, pictureEl, h("span", {}, name));
  const plays = (list) => list.reduce((sum, a) => sum + a.tracks.reduce((n, t) => n + (t.plays || 0), 0), 0);
  // A song to play now, followed by songs like it.
  const songCard = ({ track, rested }) => {
    const start = () => play(window.ccPicks.similar([track, ...window.ccPicks.shuffle(lib.tracks.filter((t) => t !== track), Date.now()).slice(0, 60)], Math.random, track), 0, false);
    const card = h("div", { class: "snd-quick snd-song-card", "data-path": track.path },
      h("button", { type: "button", class: "snd-song-play", title: "Play " + title(track), onclick: start }, art(track, 96),
        h("span", { class: "snd-entry-text" }, h("span", {}, title(track)),
          h("span", { class: "snd-sub" }, rested ? h("span", { title: window.t("Not heard for a while") }, icon("clock")) : null, track.artist || "Unknown artist"))),
      iconButton("More", "more", (e) => songMenu(e.currentTarget, track)));
    cd.contextMenu(card, () => songItems(track));
    return card;
  };
  const heading = (name, href) => h("div", { class: "snd-section" }, h("h2", {}, name), href ? h("a", { href, "aria-label": "All: " + name }, "All") : null);
  const shelfRow = (tiles) => h("div", { class: "snd-row" }, tiles);
  // An artist's round picture: their own (artist.jpg in their folder, István 2026-12-13), else a cover of theirs.
  function artistArt(name, track, size) {
    const at = (lib.artist_pictures || {})[name];
    const pictureEl = at ? h("span", { class: "snd-art" }, icon("user"), h("img", { alt: "", loading: "lazy", src: FILES + "/artists/picture?" + new URLSearchParams({ name, v: at }) })) : art(track, size);
    pictureEl.classList.add("snd-circle");
    return pictureEl;
  }
  const artistTile = ([name, list]) => tile(link("artist", name), artistArt(name, list[0].tracks[0], 300), name, many(list.length, "album"));
  function artistPicture(name, anchor) {
    const input = h("input", { type: "file", accept: "image/*", hidden: true });
    input.addEventListener("change", async () => {
      let file = input.files[0];
      input.remove();
      if (!file) return;
      file = await cd.crop(file, "square");
      if (!file) return;
      const form = new FormData();
      form.append("name", name);
      form.append("file", file);
      attempt(async () => {
        await api.musicSetArtistPicture(form);
        await load();
        render();
        toast("Picture saved");
      }, "The picture could not be saved");
    });
    document.body.append(input);
    if (anchor && window.ccSound.choosePicture) window.ccSound.choosePicture(input, anchor);
    else input.click();
  }
  const removeArtistPicture = (name) => attempt(async () => {
    await api.musicSetArtistPicture({ name });
    await load();
    render();
    toast("Picture removed");
  }, "The picture could not be removed");
  const playlistTile = (p) => tile(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song"));
  const newest = (list) => list.reduce((found, t) => (t.last_played > found ? t.last_played : found), "");
  const byAdded = () => albums(mine()).sort((a, b) => b.added.localeCompare(a.added));
  const views = {
    // As the phone's Home: shortcuts, mixes, a few songs, then playlists, albums and artists.
    home() {
      const day = Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 86400000);
      const every = albums(mine()), fresh = byAdded().slice(0, 12);
      const heard = every.filter((a) => newest(a.tracks)).sort((a, b) => newest(b.tracks).localeCompare(newest(a.tracks))).slice(0, 12);
      const ownLists = lib.playlists.filter((p) => p.tracks.length).sort((a, b) => newest(tracksOf(b.tracks)).localeCompare(newest(tracksOf(a.tracks))));
      const album = (a) => quick(link("album", a.artist, a.name), art(a.tracks[0], 96), a.name);
      const tiles = [liked().length ? quick("#/liked", heartArt(), "Liked songs") : null,
        ...ownLists.map((p) => quick(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name)),
        ...[...new Set([...heard, ...fresh].map((a) => a.key))].map((key) => album(every.find((a) => a.key === key)))].filter(Boolean).slice(0, 7);
      // Guess the song left the sidebar for this card (István 2026-12-24).
      tiles.push(quick("#/game", h("span", { class: "snd-art snd-guess-art" }, icon("gamepad-2")), "Guess the song"));
      const picks = window.ccPicks.grid(mine(), seed);
      const forYou = window.ccPicks.shuffle(every, day).slice(0, 12);
      const favourites = artists().sort((a, b) => plays(b[1]) - plays(a[1])).slice(0, 12);
      return [h("div", { class: "snd-quicks" }, tiles), ...(views.made ? views.made() : []),
        heading("Songs", "#/songs"), h("div", { class: "snd-picks" }, picks.map(songCard)),
        lib.playlists.length ? heading("Your playlists", "#/playlists") : null, lib.playlists.length ? shelfRow(lib.playlists.map(playlistTile)) : null,
        heading("Albums for you", "#/albums"), shelfRow(forYou.map(albumTile)),
        heading("Artists for you", "#/artists"), shelfRow(favourites.map(artistTile)),
        heading("New in your library", "#/recent"), shelfRow(fresh.map(albumTile))];
    },
    songs() {
      const list = ordered(mine());
      return [playActions(list), list.length ? songs(list) : none("No songs yet")];
    },
    artists: () => { const list = sortArtists(artists()); return [list.length ? paged(h("div", { class: "snd-grid" }), list, artistTile) : none("No artists yet")]; },
    recent: () => { const list = byAdded(); return [h("h1", {}, "New in your library"), list.length ? paged(h("div", { class: "snd-grid" }), list, albumTile) : none("Nothing new")]; },
    liked() {
      const list = liked();
      return [hero(heartArt(), "Playlist", h("h1", {}, "Liked songs"), many(list.length, "song")),
        list.length ? playActions(list) : null, list.length ? songs(ordered(list)) : none("No liked songs yet")];
    },
    albums: () => { const list = sortAlbums(albums(mine())); return [list.length ? paged(h("div", { class: "snd-grid" }), list, albumTile) : none("No albums yet")]; },
    genres: () => [genres().length ? null : none("No genres yet"), h("div", { class: "snd-grid" }, sortGenres(genres()).map(([name, list]) => tile(link("genre", name), art(list[0], 300), name, many(list.length, "song"))))],
    album(artist, name) {
      const whole = albums(lib.tracks).find((x) => x.artist === artist && x.name === name);
      if (!whole) return [empty("That album is not in your music")];
      const a = { ...whole, tracks: pick(whole.tracks) };
      if (!a.tracks.length) return [none("")];
      const year = (a.tracks[0].date || "").slice(0, 4);
      return [hero(art(a.tracks[0], 600), "Album", h("h1", {}, a.name), artistLinks(albumArtists(a.tracks[0])),
        " · " + [year, many(a.tracks.length, "song"), clock(a.tracks.reduce((s, t) => s + t.duration, 0))].filter(Boolean).join(" · ")),
        playActions(a.tracks), albumSongs(a.tracks)];
    },
    // An artist's page, as music services have it (István, 2026-12-13): their round picture, Play and Shuffle,
    // their most played songs, the discography by kind, the albums they appear on and artists like them.
    artist(name) {
      if (!lib.tracks.some((t) => takesPart(t, name))) return [empty("That artist is not in your music")];
      const theirs = mine().filter((t) => takesPart(t, name));
      if (!theirs.length) return [none("")];
      const own = albums(theirs.filter((t) => albumArtists(t).includes(name))), guest = albums(theirs.filter((t) => !albumArtists(t).includes(name)));
      const every = [...own, ...guest].flatMap((a) => a.tracks);
      const year = (a) => parseInt((a.tracks[0].date || "").slice(0, 4), 10) || 0;
      const byYear = (list) => list.slice().sort((x, y) => year(y) - year(x) || x.name.localeCompare(y.name));
      const heard = every.reduce((n, t) => n + (t.plays || 0), 0);
      const face = every.filter((t) => t.has_cover).sort((x, y) => (y.plays || 0) - (x.plays || 0))[0] || every[0];
      // The picture is its own button: a press chooses the artist's own picture.
      const pictureEl = h("button", { type: "button", class: "snd-artist-pic", title: window.t("Change picture"), "aria-label": "Change picture", onclick: (e) => artistPicture(name, e.currentTarget) },
        artistArt(name, face, 600), h("span", { class: "snd-artist-pic-hint", "aria-hidden": "true" }, icon("camera")));
      // Their most played songs; with nothing played yet, the newest.
      const popular = theirs.slice().sort((x, y) => (y.plays || 0) - (x.plays || 0) || (y.added_at || "").localeCompare(x.added_at || "")).slice(0, 10);
      let showAll = false;
      const popularBox = h("div", {});
      const paintPopular = () => {
        const table = songs(showAll ? popular : popular.slice(0, 5));
        table.classList.add("snd-compact");  // calm: no album, date or column heads, as music services show it
        popularBox.replaceChildren(table);
        if (popular.length > 5) popularBox.append(h("button", { type: "button", class: "btn ghost btn-sm snd-more", onclick: () => { showAll = !showAll; paintPopular(); } }, showAll ? "Show less" : "Show more"));
      };
      paintPopular();
      // The discography: albums, then singles and EPs (three songs or fewer), each newest first.
      const single = (a) => a.tracks.length <= 3;
      // Albums or singles alone is a choice of the header's Filters panel (István, 2026-12-13: no chips in the page).
      const kind = sorts.disco;
      const shownDisco = byYear(own.filter((a) => kind === "all" || (kind === "singles") === single(a)));
      const disco = h("div", { class: "snd-grid" }, shownDisco.map((a) => tile(link("album", a.artist, a.name), art(a.tracks[0], 300), a.name, [year(a) || "", single(a) ? "Single" : "Album"].filter(Boolean).join(" · "))));
      // Artists like them: those sharing most of their genres, then most played.
      const genresOf = new Map();
      for (const t of theirs) for (const g of genreList(t)) genresOf.set(g, (genresOf.get(g) || 0) + 1);
      const like = artists().filter(([other]) => other !== name).map(([other, list]) => {
        const tracks = list.flatMap((a) => a.tracks);
        return [other, list, tracks.reduce((n, t) => n + (genreList(t).some((g) => genresOf.get(g)) ? 1 : 0), 0) / tracks.length, tracks.reduce((n, t) => n + (t.plays || 0), 0)];
      }).filter((x) => x[2] > 0).sort((x, y) => y[2] - x[2] || y[3] - x[3]).slice(0, 12);
      const facts = [many(own.length + guest.length, "album"), many(every.length, "song"), heard ? many(heard, "play") : ""].filter(Boolean).join(" · ");
      const more = iconButton("More", "more", (e) => openMenu(e.currentTarget, [["Play next", () => enqueue(every, true)], ["Add to queue", () => enqueue(every, false)],
        ["Add to playlist…", () => window.ccSound.pickPlaylist(every)], null, ["Change picture…", () => artistPicture(name, document.querySelector(".snd-artist-pic")), { icon: "image" }],
        ...(window.ccSound.mergeArtists ? [["Merge with another artist…", () => window.ccSound.mergeArtists(name), { icon: "git-merge" }]] : []),
        ...((lib.artist_pictures || {})[name] ? [["Remove picture", () => removeArtistPicture(name), { icon: "image-off" }]] : [])]));
      return [h("div", { class: "snd-artist" }, hero(pictureEl, "Artist", h("h1", {}, name), facts)),
        playActions(every, more),
        heading("Popular"), popularBox,
        shownDisco.length ? heading("Discography") : null, shownDisco.length ? disco : null,
        ...(guest.length ? [heading("Appears on"), shelfRow(byYear(guest).map((a) => albumTile(albums(lib.tracks).find((x) => x.key === a.key))))] : []),
        ...(like.length ? [heading("Artists like them"), shelfRow(like.map(([other, list]) => artistTile([other, list])))] : [])];
    },
    collection(key) {
      const c = lib.collections.find((x) => x.key === key);
      if (!c) return [empty("Nothing here yet")];
      const all = tracksOf(c.tracks), list = pick(all);
      return [hero(mixArt(all, 600, c.name, c.key), "From your listening", h("h1", {}, c.name), many(list.length, "song")), playActions(list), list.length ? songs(list) : none("")];
    },
    playlist(uid) {
      const p = lib.playlists.find((x) => x.uid === uid);
      if (!p) return [empty("That playlist is gone")];
      const all = tracksOf(p.tracks), list = pick(all), heading = h("h1", {}, p.name);
      const remove = () => cd.confirm("Delete the playlist " + p.name + "?").then((yes) => yes && attempt(async () => {
        await api.musicDeletePlaylist({ uid });
        await load();
        location.hash = "#/";
        toast("Playlist deleted", { actionLabel: "Undo", onAction: () => attempt(async () => { await api.musicRestorePlaylist({ uid }); await load(); render(); }, "It could not be restored") });
      }, "The playlist could not be deleted"));
      const missing = p.tracks.length - list.length;
      const more = iconButton("Playlist options", "more", (e) => {
        const anchor = e.currentTarget;
        openMenu(anchor, [["Edit", () => window.ccSound.editPlaylist(p)], ["Export as M3U", () => window.ccSound.exportPlaylist(p)], null, ["Delete", () => remove()]]);
      });
      const similar = iconButton("Play similar songs together", "sparkles", () => play(window.ccPicks.similar(list), 0, false));
      return [hero(picture(p, list), "Playlist", heading, [many(list.length, "song"), p.rules ? "fills itself" : "", missing ? many(missing, "song") + " missing" : ""].filter(Boolean).join(" · "),
          p.description ? h("p", { class: "snd-about" }, p.description) : null),
        playActions(list, similar, more), list.length ? songs(list, p.rules ? null : p) : empty(p.rules ? "No song fits the rules" : "No songs yet")];
    },
    search(words) {
      // The search language is sound/query.js: artist:queen year:>1990 is:liked -live, and so on.
      const query = window.ccSoundQuery.compile(words || "");
      if (query.empty) return [h("h2", {}, "Albums"), paged(h("div", { class: "snd-grid" }), albums(mine()), albumTile)];
      const has = (text) => query.words.every((w) => fold(text).includes(w));
      const found = mine().filter((t) => query.test({ ...t, title: title(t) }));
      const inAlbums = (query.plain ? albums(found).filter((a) => has(a.name + " " + a.artist)) : albums(found)).slice(0, 14);
      if (!found.length) return [empty("Nothing matches"), h("p", { class: "snd-sub snd-search-tips" },
        "Search by field too: artist:queen, genre:\"synth pop\", year:>1990, year:1980-1989, plays:0, is:liked, has:cover, -live, a or b")];
      return [h("h2", {}, "Songs"), songs(found), inAlbums.length ? h("h2", {}, "Albums") : null, inAlbums.length ? h("div", { class: "snd-grid" }, inAlbums.map(albumTile)) : null];
    },
    lyrics: () => [h("div", { class: "snd-lyrics snd-lyrics-page", "data-page-lyrics": true })],
  };

  // ---------------------------------------------------------------- the sidebar's playlists
  // The places of the sidebar and the phone's tabs light up for the page shown, and for the pages under them.
  const UNDER = { album: "albums", artist: "artists", genre: "songs", genres: "songs", game: "home", collection: "home", mix: "home" };
  function paintSidebar() {
    const { name, args } = route();
    const here = UNDER[name] || name;
    document.querySelectorAll("[data-nav]").forEach((a) => { if (a.dataset.nav === here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    const top = sidePlaylists.scrollTop;
    // Liked songs first, then the five newest playlists (István 2026-12-24); All playlists below has the rest.
    const liked = h("a", { href: "#/liked", "data-nav": "liked", title: window.t("Liked songs") }, heartArt(), h("span", {}, window.t("Liked songs")));
    if (name === "liked") liked.setAttribute("aria-current", "page");
    const newestLists = lib.playlists.slice().sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || ""))).slice(0, 5);
    sidePlaylists.replaceChildren(liked, ...newestLists.map((p) => {
      const a = h("a", { href: link("playlist", p.uid), title: p.name }, picture(p, tracksOf(p.tracks)), h("span", {}, p.name));
      if (name === "playlist" && args[0] === p.uid) a.setAttribute("aria-current", "page");
      return a;
    }));
    sidePlaylists.scrollTop = top;
  }
  // A song has up to three genres, kept as "Rock; Pop" (István, 2026-12-13); it shows under each of them.
  const genreList = (t) => [...new Set(String(t.genre || "").split(";").map((g) => g.trim()).filter(Boolean))];
  const hasGenre = (t, name) => (name === "No genre" ? !genreList(t).length : genreList(t).includes(name));
  const genres = () => {
    const found = new Map();
    for (const t of mine()) for (const g of (genreList(t).length ? genreList(t) : ["No genre"])) { if (!found.has(g)) found.set(g, []); found.get(g).push(t); }
    return [...found].sort((a, b) => a[0].localeCompare(b[0]));
  };
  function route() {
    const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/").map((s) => { try { return decodeURIComponent(s); } catch (e) { return s; } });
    return { name: views[name] ? name : "home", args: rest };
  }
  function render() {
    const { name, args } = route();
    closeMenu();
    const same = view.dataset.route === location.hash;
    const top = same ? view.scrollTop : 0;
    keptRows = same ? view.querySelectorAll(".snd-line[data-i]").length : 0;
    view.dataset.route = location.hash;
    if (!same) chosen.clear();
    table = null;
    // A new page starts with an empty search; on a page with a list the field searches that list.
    if (!same && name !== "search") { search.value = ""; pageWords = ""; pageQuery = null; }
    search.setAttribute("aria-label", window.t(LOCAL.has(name) ? "Search this page" : "Search music"));
    if (!["care", "stats", "playlists"].includes(name) || (name === "playlists" && !lib.tracks.length)) header("");
    view.replaceChildren();
    paintSidebar();
    drawer(false);
    if (!lib.tracks.length && !["settings", "stats", "care"].includes(name)) { const none = cd("empty", { title: "No music yet", icon: "music" }); none.append(button("Add a song", "upload", () => window.ccSound.addSong(), "btn primary")); view.append(none); return; }
    view.append(...views[name](...args).filter(Boolean));
    // Series and playlists put the picture, the name and the buttons side by side.
    const inline = ["playlist", "liked", "collection", "mix", "genre"].includes(name);
    view.classList.toggle("inline", inline);
    const head = inline && view.querySelector(".snd-head");
    if (head && head.nextElementSibling && head.nextElementSibling.classList.contains("snd-actions")) head.append(head.nextElementSibling);
    view.scrollTop = top;
    fades();
    // A new page fades in; drawing the same one again does not move.
    if (drawn !== location.hash) { drawn = location.hash; view.classList.remove("enter"); void view.offsetWidth; view.classList.add("enter"); }
    document.dispatchEvent(new CustomEvent("snd:chosen"));
    paintPressed();
    if (name === "lyrics") paintLyrics();
  }

  // ---------------------------------------------------------------- the sidebar: folded to the icon rail by the header's sidebar button, a drawer on a phone
  const FOLDED = KEY + "-side-folded", HIDDEN = KEY + "-side-hidden", drawerButton = document.querySelector("[data-drawer]"), scrim = document.querySelector("[data-scrim]");
  function drawer(open) {
    document.body.classList.toggle("snd-drawer-open", open);
    scrim.hidden = !open;
    drawerButton.setAttribute("aria-expanded", String(open));
  }
  drawerButton.addEventListener("click", () => {
    if (window.matchMedia("(min-width:721px)").matches) {
      const fold = !document.body.classList.contains("app-rail");
      document.body.classList.toggle("app-rail", fold);
      try { localStorage.setItem(FOLDED, fold ? "1" : ""); localStorage.removeItem(HIDDEN); } catch (e) { /* storage blocked */ }
      return;
    }
    drawer(!document.body.classList.contains("snd-drawer-open"));
  });
  scrim.addEventListener("click", () => drawer(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.body.classList.contains("snd-drawer-open")) drawer(false); });
  // A row of chips wider than its place scrolls; the mouse wheel moves it sideways, and a faded edge says there is more.
  const fade = (row) => {
    row.classList.toggle("more-left", row.scrollLeft > 1);
    row.classList.toggle("more-right", row.scrollLeft + row.clientWidth < row.scrollWidth - 1);
  };
  const fades = () => document.querySelectorAll(".snd-chips").forEach(fade);
  document.addEventListener("scroll", (e) => { if (e.target.classList && e.target.classList.contains("snd-chips")) fade(e.target); }, true);
  document.addEventListener("wheel", (e) => {
    const row = e.target.closest && e.target.closest(".snd-chips");
    if (!row || row.scrollWidth <= row.clientWidth || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    e.preventDefault();
    row.scrollLeft += e.deltaY;
  }, { passive: false });
  const sizes = new ResizeObserver(fades);
  sizes.observe(view);

  // ---------------------------------------------------------------- the top bar
  // What the page puts after the search field. The same `mark` again leaves it as it is.
  const context = document.querySelector("[data-context]");
  function header(mark, ...nodes) {
    if (mark && context.dataset.mark === mark) return;
    context.dataset.mark = mark;
    context.replaceChildren(...nodes.filter(Boolean));
  }
  // ---------------------------------------------------------------- playing
  const play = P.play, jump = P.jump, next = P.next, previous = P.previous, toggle = P.toggle;
  P.on("track", (t) => {
    listened = 0; counted = false; lastTick = 0;
    // The same song again (repeat, or twice in a row in the queue) keeps its lyrics: the page is not repainted, so nothing would load them again.
    if (!lyrics || lyrics.path !== t.path) lyrics = null;
    else { following = true; followLyrics(true); }
    document.dispatchEvent(new CustomEvent("snd:track", { detail: t }));
  });
  P.on("change", () => { paint(); paintSide(); });
  P.on("state", paint);
  P.on("broken", () => toast("This song could not be played", { variant: "error" }));
  const changed = () => P.changed();

  const all = (selector) => document.querySelectorAll(selector);
  const pressed = (what, on) => all('[data-do="' + what + '"]').forEach((b) => { if (b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", String(on)); });
  function paintPressed() {
    pressed("lyrics", route().name === "lyrics");
    pressed("queue", !side.hidden);
    paintToolsButton();
  }
  const label = (what, text) => all('[data-do="' + what + '"]').forEach((b) => { b.title = text; b.setAttribute("aria-label", text); });

  let shownPath = null;
  function paint() {
    const t = P.queue[P.index];
    bar.hidden = !t;
    all("[data-path]").forEach((el) => el.classList.toggle("playing", !!t && el.dataset.path === t.path));
    paintPressed();
    if (!t) { closeFull(); return; }
    if (shownPath !== t.path) {
      shownPath = t.path;
      bar.querySelector("[data-now-art]").replaceChildren(...art(t, 96).childNodes);
      full.querySelector("[data-full-art]").replaceChildren(...art(t, 800).childNodes);
      full.style.setProperty("--cover", t.has_cover ? 'url("' + cover(t, 64) + '")' : "none");
    }
    if (!lyrics && (!full.hidden || route().name === "lyrics")) paintLyrics();
    const now = bar.querySelector("[data-now-title]"), sub = bar.querySelector("[data-now-sub]");
    now.textContent = title(t);
    now.href = link("album", albumArtist(t), t.album || "No album");
    sub.replaceChildren(...artistLinks(songArtists(t)));
    full.querySelector("[data-full-title]").textContent = title(t);
    full.querySelector("[data-full-sub]").replaceChildren(...artistLinks(songArtists(t)));
    all('[data-when="paused"]').forEach((el) => { el.hidden = !audio.paused; });
    all('[data-when="playing"]').forEach((el) => { el.hidden = audio.paused; });
    label("toggle", audio.paused ? "Play" : "Pause");
    pressed("favourite", !!t.favourite);
    pressed("shuffle", P.shuffle);
    pressed("repeat", P.repeat !== "off");
    label("repeat", P.repeat === "one" ? "Repeating this song" : P.repeat === "all" ? "Repeating the queue" : "Repeat");
    all('[data-do="repeat"] use').forEach((u) => u.setAttribute("href", P.repeat === "one" ? "#icon-repeat-1" : "#icon-repeat"));
    document.title = audio.paused ? window.t("Curodav Sound") : title(t) + " · Sound";
  }

  // A play counts once half the song, or four minutes, has really been heard.
  function count() {
    const t = P.queue[P.index], now = audio.currentTime;
    if (lastTick && now > lastTick && now - lastTick < 2) listened += now - lastTick;
    lastTick = now;
    if (!t || counted || listened < Math.min(240, (audio.duration || t.duration || 60) / 2)) return;
    counted = true;
    const when = new Date();
    const day = [when.getFullYear(), String(when.getMonth() + 1).padStart(2, "0"), String(when.getDate()).padStart(2, "0")].join("-");
    const uid = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    api.musicPlays({ plays: [{ uid, path: t.path, at: when.toISOString(), day, seconds: Math.round(listened) }] }).catch(() => { counted = false; });
  }

  audio.addEventListener("timeupdate", () => {
    const length = audio.duration || 0, pct = length ? (audio.currentTime / length) * 100 : 0;
    all("[data-time]").forEach((el) => { el.textContent = clock(audio.currentTime); });
    all("[data-length]").forEach((el) => { el.textContent = clock(length); });
    all("[data-seek]").forEach((bar) => { bar.step = 5 / (length || 100); if (!bar.moving) bar.value = pct / 100; });
    count();
    if (!lyricLoop && !audio.paused) runLyrics();
    followLyrics();
  });

  // ---------------------------------------------------------------- controls
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    const what = b.dataset.do;
    if (what === "toggle") toggle();
    else if (what === "next") next(false);
    else if (what === "prev") previous();
    else if (what === "favourite" && P.queue[P.index]) favourite(byPath.get(P.queue[P.index].path) || P.queue[P.index]);
    else if (what === "shuffle") P.setShuffle(!P.shuffle);
    else if (what === "repeat") P.cycleRepeat();
    else if (what === "queue") { if (side.hidden && window.ccSound.closeSong) window.ccSound.closeSong(); side.hidden = !side.hidden; paintSide(); paintPressed(); const now = sideBody.querySelector(".playing"); if (now) now.scrollIntoView({ block: "center" }); }
    else if (what === "queue-clear") { shownPath = null; lyrics = null; cancelAnimationFrame(lyricFrame); lyricBoxes().forEach((box) => box.replaceChildren(empty("Nothing is playing"))); P.clear(); }
    else if (what === "queue-save") window.ccSound.playlistWindow(null, { songs: P.queue.slice(), name: "Queue of " + window.cd.dates.fmtLong(new Date(), { year: false }) });
    else if (what === "lyrics") { if (route().name === "lyrics") history.back(); else location.hash = "#/lyrics"; }
    else if (what === "song-menu" && P.queue[P.index]) songMenu(b, byPath.get(P.queue[P.index].path) || P.queue[P.index]);
    else if (what === "mute") { audio.muted = !audio.muted; paintVolume(); }
    else if (what === "open") openFull(false);
    else if (what === "full") openFull(true);
    else if (what === "close-full") closeFull();
    else if (what === "screen") { if (document.fullscreenElement) document.exitFullscreen(); else fillScreen(); }
    else if (what === "full-lyrics") { fullLyrics = !fullLyrics; showFullLyrics(); }
    else if (what === "lyric-tools") openTools(b);
  });

  all("[data-seek]").forEach((bar) => bar.addEventListener("input", () => P.seek(bar.value)));
  const volume = bar.querySelector("[data-volume]");
  function paintVolume() {
    const level = audio.muted ? 0 : audio.volume;
    if (!volume.moving) volume.value = level;
    pressed("mute", audio.muted);
    all('[data-do="mute"] use').forEach((u) => u.setAttribute("href", level ? "#icon-volume-2" : "#icon-volume-x"));
    try { localStorage.setItem(KEY + "-volume", String(audio.volume)); } catch (e) { /* storage blocked */ }
  }
  // The slider at 0 pauses, and moving it up again plays on, like the phone; the mute button stays a plain mute.
  let pausedByZero = false;
  volume.addEventListener("input", () => {
    audio.muted = false; audio.volume = volume.value; paintVolume();
    if (Number(volume.value) === 0 && !audio.paused) { pausedByZero = true; toggle(); }
    else if (Number(volume.value) > 0 && pausedByZero) { pausedByZero = false; if (audio.paused) toggle(); }
  });
  audio.addEventListener("play", () => { if (audio.volume > 0) pausedByZero = false; });
  const stored = parseFloat(localStorage.getItem(KEY + "-volume"));
  if (stored >= 0 && stored <= 1) audio.volume = stored;
  paintVolume();

  document.addEventListener("keydown", (e) => {
    // Space plays and pauses from almost anywhere: not while typing, not in a window or menu, and not on a button or link reached with the keyboard (there it presses it).
    const typing = e.target.closest("input, textarea, select, [contenteditable]"), pressable = e.target.closest("button, a, [role=slider], [role=menuitem]");
    const covered = cd.menu.isOpen() || document.querySelector('[role="dialog"]:not([hidden]):not(#full)');
    if (e.code === "Space" && !e.repeat && P.queue.length && !typing && !covered && !(pressable && pressable.matches(":focus-visible"))) { e.preventDefault(); toggle(); }
    else if (e.key === "Escape" && !full.hidden && !cd.menu.isOpen()) closeFull();
  });
  // A button focused by the mouse would also be pressed when Space is let go; the key only plays and pauses.
  document.addEventListener("keyup", (e) => {
    const b = e.target.closest && e.target.closest("button, a");
    if (e.code === "Space" && b && P.queue.length && !b.matches(":focus-visible") && !cd.menu.isOpen()) e.preventDefault();
  });
  // Keys the way other players have them: arrows move 5 seconds, Shift with them skips a song, M mutes.
  document.addEventListener("keydown", (e) => {
    if (!P.queue.length || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || cd.menu.isOpen()) return;
    if (e.target.closest("input, textarea, select, [contenteditable], [role=slider], [role=menu]") || document.querySelector('[role="dialog"]:not([hidden]):not(#full)')) return;
    if (e.key.toLowerCase() === "m" && !e.shiftKey) { e.preventDefault(); audio.muted = !audio.muted; paintVolume(); return; }
    const way = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!way) return;
    e.preventDefault();
    if (e.shiftKey) { if (way > 0) next(false); else previous(); } else if (audio.duration) audio.currentTime = Math.min(audio.duration, Math.max(0, audio.currentTime + way * 5));
  });
  all("[data-history]").forEach((b) => b.addEventListener("click", () => history[b.dataset.history]()));

  // ---------------------------------------------------------------- full screen
  function fillScreen() { if (full.requestFullscreen) full.requestFullscreen().catch(() => {}); }
  function openFull(screen) {
    if (!P.queue.length) return;
    full.hidden = false;
    showFullLyrics();
    if (screen) fillScreen();
    full.querySelector('[data-do="close-full"]').focus();
  }
  function closeFull() {
    if (full.hidden) return;
    full.hidden = true;
    paintToolsButton();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  // Leaving the browser's full screen (Esc) also leaves the player's.
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && !full.hidden) { full.hidden = true; paintToolsButton(); } });
  function showFullLyrics() {
    full.classList.toggle("no-lyrics", !fullLyrics);
    pressed("full-lyrics", fullLyrics);
    paintToolsButton();
    if (fullLyrics) paintLyrics();
  }

  // ---------------------------------------------------------------- queue and lyrics
  function paintSide() {
    if (side.hidden) return;
    sideBody.replaceChildren();
    document.getElementById("side-tools").hidden = !P.queue.length;
    if (!P.queue.length) { sideBody.append(empty("Nothing is playing")); return; }
    // As in the mockup: "Now playing", then "Next"; songs already played stay above, dimmed.
    P.queue.forEach((t, i) => {
      if (i === P.index) sideBody.append(h("p", { class: "snd-queue-label" }, "Now playing"));
      else if (i === P.index + 1) sideBody.append(h("p", { class: "snd-queue-label" }, "Next"));
      const row = h("div", { class: "snd-queued" + (i === P.index ? " playing" : i < P.index ? " is-past" : ""), "data-q": i }, art(t, 96),
        h("button", { type: "button", class: "snd-title", onclick: () => jump(i, 0, true) }, h("span", {}, title(t)), h("span", { class: "snd-sub" }, t.artist)),
        h("span", { class: "snd-queued-do" }, iconButton("More", "more", (e) => songMenu(e.currentTarget, byPath.get(t.path) || t)),
          i === P.index ? null : iconButton("Remove from queue", "x", () => P.remove(i))));
      draggable(row, i, (from, to) => P.move(from, to));
      sideBody.append(row);
    });
  }
  const enqueue = P.enqueue;

  // ---------------------------------------------------------------- synced lyrics
  // Files may be plain LRC, LRC with word times (<mm:ss.xx>) and [offset:], or Apple's TTML with words, duets and
  // background vocals. The sung line follows the song frame by frame; long pauses show as breathing dots.
  const lyricBoxes = () => [...all("[data-page-lyrics]"), ...(full.hidden || !fullLyrics ? [] : [full.querySelector("[data-full-lyrics]")])];
  const LY_SIZE = KEY + "-lyrics-size", LY_ADJUST = KEY + "-lyrics-adjust", LY_LATIN = KEY + "-lyrics-latin", GAP = 6;
  const store = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (e) { return fallback; } };
  const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage blocked */ } };
  let following = true, resumeFollow = 0, lyricFrame = 0;
  const adjust = () => (lyrics ? store(LY_ADJUST, {})[lyrics.path] || 0 : 0);
  // Lyrics in Latin letters: the switch in the lyrics settings, else Sound's setting (Settings > Latin letters).
  const lyricsLatin = () => { const own = store(LY_LATIN, null); return own === null ? lib.letters !== false : !!own; };
  const lyricsLatinReset = () => { try { localStorage.removeItem(LY_LATIN); } catch (e) { /* storage blocked */ } lyrics = null; paintLyrics(); };
  const clamp = (x) => Math.max(0, Math.min(1, x));
  const stamp = (m, s) => +m * 60 + parseFloat(String(s).replace(":", "."));
  function ttmlTime(value) {
    if (!value) return NaN;
    if (/s$/.test(value)) return parseFloat(value);
    return value.split(":").map(Number).reduce((a, b) => a * 60 + b, 0);
  }
  function parseLrc(text) {
    let offset = 0;
    const out = [];
    for (const raw of text.split(/\r?\n/)) {
      const shift = raw.match(/^\s*\[offset:\s*([+-]?\d+)\s*\]/i);
      if (shift) { offset = +shift[1] / 1000; continue; }
      const stamps = [...raw.matchAll(/\[(\d+):(\d+(?:[.:]\d+)?)\]/g)];
      if (!stamps.length) continue;
      const body = raw.replace(/\[[^\]]*\]/g, "");
      const words = [...body.matchAll(/<(\d+):(\d+(?:[.:]\d+)?)>([^<]*)/g)].filter((m) => m[3].length).map((m) => ({ at: stamp(m[1], m[2]), text: m[3] }));
      const text = body.replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim();
      for (const st of stamps) out.push({ at: stamp(st[1], st[2]), text, words: words.length && stamps.length === 1 ? words : [] });
    }
    // A positive offset shows the words sooner.
    out.forEach((l) => { l.at -= offset; l.words.forEach((w) => { w.at -= offset; }); });
    return out;
  }
  function parseTtml(xml) {
    const doc = new DOMParser().parseFromString(xml, "application/xml"), agents = [];
    return [...doc.getElementsByTagName("p")].map((p) => {
      const agent = p.getAttribute("ttm:agent") || "";
      if (agent && !agents.includes(agent)) agents.push(agent);
      const words = [], bg = [];
      for (const node of p.childNodes) {
        if (node.nodeType === 3) { if (words.length && /\s/.test(node.textContent)) words[words.length - 1].text += " "; continue; }
        if (node.nodeType !== 1) continue;
        if (node.getAttribute("ttm:role") === "x-bg") { bg.push(node.textContent.replace(/\s+/g, " ").trim()); continue; }
        const at = ttmlTime(node.getAttribute("begin"));
        if (!isNaN(at)) words.push({ at, end: ttmlTime(node.getAttribute("end")), text: node.textContent });
      }
      return { at: ttmlTime(p.getAttribute("begin")), end: ttmlTime(p.getAttribute("end")), text: p.textContent.replace(/\s+/g, " ").trim(),
        words, bg: bg.join(" "), other: agents.indexOf(agent) === 1 };
    }).filter((l) => !isNaN(l.at));
  }
  function parseLyrics(text, length) {
    const raw = (text || "").trim().startsWith("<") ? parseTtml(text) : parseLrc(text || "");
    const lines = raw.sort((a, b) => a.at - b.at);
    lines.forEach((l, i) => {
      const next = lines[i + 1];
      if (!(l.end > l.at)) l.end = next ? next.at : Math.max(l.at + 5, length || 0);
      l.words.forEach((w, k) => { if (!(w.end > w.at)) w.end = l.words[k + 1] ? l.words[k + 1].at : l.end; });
    });
    // Empty lines, the intro and long silences become breathing dots.
    const out = [];
    if (lines.length && lines[0].at >= GAP / 2) out.push({ gap: true, at: 0, end: lines[0].at });
    lines.forEach((l, i) => {
      const next = lines[i + 1];
      if (!l.text) { if ((l.end - l.at) >= 2) out.push({ gap: true, at: l.at, end: l.end }); return; }
      out.push(l);
      if (next && next.at - l.end >= GAP) out.push({ gap: true, at: l.end, end: next.at });
    });
    return out;
  }
  function seekLyric(l) { audio.currentTime = Math.max(0, l.at - adjust()); if (audio.paused) audio.play().catch(() => {}); following = true; followLyrics(true); }
  function lyricRow(l, i) {
    if (l.gap) return h("div", { class: "snd-ly-gap", "data-i": i, "aria-hidden": "true" }, h("i"), h("i"), h("i"));
    return h("button", { type: "button", class: "snd-ly-line" + (l.other ? " is-other" : "") + (l.words.length ? " has-words" : ""), "data-i": i, title: window.t("Play from here"), onclick: () => seekLyric(l) },
      ...(l.words.length ? l.words.map((w) => h("span", { class: "w" }, w.text)) : [l.text]), l.bg ? h("span", { class: "bg" }, l.bg) : null);
  }
  const SOURCES = { file: "From a lyrics file", tags: "From the song file", LRCLIB: "From LRCLIB" };
  // The lyrics settings (timing, text size, where the words come from) open from a button beside Lyrics in the player,
  // so they never cover the words. The panel stays open while the lyrics scroll under it; a press outside or Esc closes it.
  function lyricTools() {
    const size = store(LY_SIZE, "m"), shift = adjust(), synced = !!(lyrics && lyrics.lines.length);
    const tool = (label, name, work) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick: work }, icon(name));
    const nudge = (by) => () => { const all2 = store(LY_ADJUST, {}); all2[lyrics.path] = Math.round(((all2[lyrics.path] || 0) + by) * 100) / 100; if (!all2[lyrics.path]) delete all2[lyrics.path]; keep(LY_ADJUST, all2); paintTools(); followLyrics(true); };
    const source = !lyrics || lyrics.loading ? "Looking for lyrics…" : SOURCES[lyrics.source] || (lyrics.lines.length || lyrics.plain ? "" : "No lyrics for this song");
    return [
      h("div", { class: "snd-ly-row snd-ly-head" }, h("strong", {}, "Lyrics"), source ? h("span", { class: "snd-sub" }, source) : null),
      synced ? h("div", { class: "snd-ly-row" }, h("span", { class: "snd-ly-label" }, "Timing"),
        h("span", { class: "snd-ly-group", role: "group", "aria-label": "Timing" }, tool("Lyrics later", "minus", nudge(-0.25)),
          h("button", { type: "button", class: "snd-ly-shift", title: window.t("Timing: reset"), "aria-label": "Timing " + shift.toFixed(2) + " seconds, reset",
            onclick: () => { const a2 = store(LY_ADJUST, {}); delete a2[lyrics.path]; keep(LY_ADJUST, a2); paintTools(); followLyrics(true); } },
            (shift > 0 ? "+" : "") + shift.toFixed(2) + " s"),
          tool("Lyrics earlier", "plus", nudge(0.25)))) : null,
      lyrics && lyrics.hasLatin ? h("div", { class: "snd-ly-row" }, h("span", { class: "snd-ly-label" }, "Latin letters"), latinSwitch()) : null,
      h("div", { class: "snd-ly-row" }, h("span", { class: "snd-ly-label" }, "Text size"),
        h("span", { class: "snd-ly-group", role: "group", "aria-label": "Text size" }, ...[["s", "Small text"], ["m", "Medium text"], ["l", "Large text"]].map(([k, label]) =>
          h("button", { type: "button", class: "snd-ly-size" + (size === k ? " active" : ""), "data-size": k, title: label, "aria-label": label, "aria-pressed": String(size === k),
            onclick: () => { keep(LY_SIZE, k); lyricBoxes().forEach((b) => { b.dataset.size = k; }); paintTools(); followLyrics(true); } }, "A")))),
    ];
  }
  function latinSwitch() {
    const node = cd("switch", { checked: lyricsLatin(), label: "Latin letters", onchange: () => { keep(LY_LATIN, node.checked); lyrics = null; paintLyrics(); } });
    return node;
  }
  const closeTools = () => { if (toolsPanel) toolsPanel.close(); };
  function openTools(anchor) {
    const again = toolsPanel && toolsPanel.anchor === anchor;
    closeTools();
    if (again) return; // a second press on the button closes it
    const panel = h("div", { class: "action-menu-panel snd-menu snd-ly-panel", role: "dialog", "aria-label": "Lyrics settings" }, ...lyricTools());
    toolsPanel = cd.popover({ panel, anchor, align: "end", host: anchor.closest("#full"), scroll: "stay", onClose: () => { toolsPanel = null; } });
    const first = panel.querySelector("button");
    if (first) first.focus({ preventScroll: true });
  }
  // The button shows only where lyrics are on screen: the lyrics page for the player, the lyrics column in full screen.
  function paintToolsButton() {
    const onPage = route().name === "lyrics";
    bar.querySelector('[data-do="lyric-tools"]').hidden = !onPage;
    full.querySelector('[data-do="lyric-tools"]').hidden = !fullLyrics;
    if (toolsPanel && (toolsPanel.anchor.hidden || (toolsPanel.anchor.closest("#full") ? full.hidden : !full.hidden))) closeTools();
  }
  // "Back to now" stays with the words: it shows at the foot of the lyrics only while they are scrolled by hand.
  function paintTools() {
    if (toolsPanel) toolsPanel.panel.replaceChildren(...lyricTools());
    if (!lyrics || lyrics.loading) return;
    for (const box of lyricBoxes()) {
      box.classList.toggle("browsing", !following);
      const old = box.querySelector(":scope > .snd-ly-back");
      const back = lyrics.lines.length && !following
        ? h("button", { type: "button", class: "btn primary btn-sm snd-ly-back", onclick: () => { following = true; paintTools(); followLyrics(true); } }, icon("locate"), " Back to now") : null;
      if (old && back) old.replaceWith(back); else if (old) old.remove(); else if (back) box.append(back);
    }
  }
  async function paintLyrics() {
    const t = P.queue[P.index];
    if (!t) { lyricBoxes().forEach((box) => box.replaceChildren(empty("Nothing is playing"))); return; }
    if (!lyrics || lyrics.path !== t.path) {
      lyrics = { path: t.path, version: t.version, lines: [], plain: "", source: "", loading: true };
      const mine = lyrics;
      following = true;
      lyricBoxes().forEach((box) => box.replaceChildren(empty("Looking for lyrics…")));
      paintTools();
      try {
        const found = await api.musicLyrics({ track_id: t.uid, beside: true });
        const latin = found.latin || {};
        mine.hasLatin = !!(latin.synced || latin.plain);
        const read = mine.hasLatin && lyricsLatin() ? { synced: latin.synced || found.synced, plain: latin.plain || found.plain } : found;
        mine.plain = read.plain || "";
        mine.source = found.source || "";
        mine.lines = parseLyrics(read.synced, audio.duration || t.duration);
        if (!mine.lines.length && read.synced && !mine.plain) mine.plain = read.synced.replace(/<[^>]*>/g, " ").replace(/\[[^\]]*\]/g, "").trim();
      } catch (e) { /* shown as none */ }
      mine.loading = false;
      if (lyrics !== mine) return;
    }
    if (lyrics.loading) return;
    for (const box of lyricBoxes()) {
      box.scrollTop = 0;
      box.dataset.size = store(LY_SIZE, "m");
      box.classList.toggle("synced", !!lyrics.lines.length);
      if (lyrics.lines.length) box.replaceChildren(...lyrics.lines.map(lyricRow));
      else box.replaceChildren(lyrics.plain ? h("p", {}, lyrics.plain) : empty("No lyrics for this song"));
    }
    paintTools();
    followLyrics(true);
    runLyrics();
  }
  function centre(box, row) {
    const scroller = box.matches("[data-page-lyrics]") ? view : box;
    const offset = row.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    scroller.scrollTo({ top: scroller.scrollTop + offset - scroller.clientHeight * 0.4 + row.offsetHeight / 2, behavior: "smooth" });
  }
  // The sung line is marked and kept a little above the middle; words and pauses fill as they are sung.
  function followLyrics(again) {
    if (!lyrics || !lyrics.lines.length) return;
    const t = audio.currentTime + adjust(), L = lyrics.lines;
    let now = -1;
    while (now + 1 < L.length && L[now + 1].at <= t + 0.05) now++;
    const cur = L[now];
    for (const box of lyricBoxes()) {
      const rows = box.querySelectorAll("[data-i]");
      if (!rows.length) continue;
      if (again === true || String(now) !== box.dataset.now) {
        box.dataset.now = String(now);
        rows.forEach((r) => { const i = +r.dataset.i; r.classList.toggle("now", i === now); r.classList.toggle("sung", i < now); r.dataset.d = String(Math.min(Math.abs(i - Math.max(now, 0)), 4)); });
        if (following) centre(box, rows[Math.max(now, 0)]);
      }
      const row = cur && box.querySelector('[data-i="' + now + '"]');
      if (!row) continue;
      if (cur.gap) row.style.setProperty("--p", clamp((t - cur.at) / (cur.end - cur.at)));
      else if (cur.words.length) row.querySelectorAll(".w").forEach((span, k) => { const w = cur.words[k]; span.style.setProperty("--p", clamp((t - w.at) / Math.max(0.05, w.end - w.at))); });
    }
  }
  // Frame by frame while playing, so word timing is exact; timeupdate alone comes four times a second.
  let lyricLoop = false;
  function runLyrics() {
    cancelAnimationFrame(lyricFrame);
    lyricLoop = false;
    if (!lyrics || !lyrics.lines.length || audio.paused || !lyricBoxes().length) return;
    lyricLoop = true;
    const step = () => { followLyrics(); if (!audio.paused) lyricFrame = requestAnimationFrame(step); else lyricLoop = false; };
    lyricFrame = requestAnimationFrame(step);
  }
  // The loop starts again whenever the song is really playing, not only on "play": a song that repeats restarts without a new one.
  audio.addEventListener("play", runLyrics);
  audio.addEventListener("playing", () => { if (!lyricLoop) runLyrics(); });
  audio.addEventListener("seeked", () => followLyrics(true));
  // Scrolling by hand stops the following until "Back to now", or a few seconds of quiet.
  function browsed() {
    if (!lyrics || !lyrics.lines.length) return;
    clearTimeout(resumeFollow);
    if (following) { following = false; paintTools(); }
    resumeFollow = setTimeout(() => { following = true; paintTools(); followLyrics(true); }, 8000);
  }
  for (const scroller of [view, full.querySelector("[data-full-lyrics]")]) {
    for (const type of ["wheel", "touchmove"]) scroller.addEventListener(type, (e) => {
      if (e.target.closest && e.target.closest(".snd-lyrics.synced") && !e.target.closest(".snd-ly-back")) browsed();
    }, { passive: true });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key.toLowerCase() !== "l" || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
    const button = full.hidden ? bar.querySelector('[data-do="lyrics"]') : full.querySelector('[data-do="full-lyrics"]');
    if (button && P.queue.length) { e.preventDefault(); button.click(); }
  });

  views.genre = (name) => {
    const list = ordered(mine().filter((t) => hasGenre(t, name)));
    if (!list.length) return [none("No songs in this genre")];
    return [hero(art(list[0], 600), "Genre", h("h1", {}, name), many(list.length, "song")), playActions(list), songs(list)];
  };

  // The other scripts (films, extras, selection) add their views and actions to these.
  window.ccSound = { genreList, hasGenre, hero, mixArt, playActions, songs, h, icon, iconButton, empty, toast, api, progress, each, header, route: () => route(), clock, many, openMenu, menuItems, songItems, closeMenu, views, render: () => render(), pauseMusic: () => audio.pause(),
    audio, chip, art, heartArt, picture, tile, link, tracksOf, albums, load, attempt, title, albumArtist, takesPart, play, enqueue, songMenu, savePlaylist, byPath: () => byPath, queued: (i) => P.queue[i], favouriteAll, paintLyrics: () => { lyrics = null; paintLyrics(); }, lyricsLatinReset,
    library: () => lib, table: () => table, pick, sorts, words: () => pageWords, chosen, current: () => P.current(), player: P };

  // ---------------------------------------------------------------- start
  search.addEventListener("input", () => {
    if (route().name === "care") { window.ccSound.careSearch(search.value); return; }
    const words = search.value.trim();
    if (LOCAL.has(route().name)) {
      pageWords = words;
      const q = words ? window.ccSoundQuery.compile(words) : null;
      pageQuery = q && !q.empty ? q : null;
      render();
      return;
    }
    songsSearch(words);
  });
  // Searching from a page without a list of its own shows Songs, narrowed by the words (István 2026-12-24).
  function songsSearch(words) {
    history.replaceState(null, "", "#/songs");
    view.dataset.route = "#/songs";  // drawn as the same page, so the words stay
    pageWords = words;
    const q = words ? window.ccSoundQuery.compile(words) : null;
    pageQuery = q && !q.empty ? q : null;
    render();
  }
  // The pages are drawn with parts from the scripts after this one (picks.js, extras.js, care.js...), so nothing is drawn before they all ran.
  const scriptsRan = new Promise((ran) => (document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", ran, { once: true }) : ran()));
  scriptsRan.then(() => window.addEventListener("hashchange", () => { closeFull(); render(); if (route().name === "search") { search.value = route().args[0] || ""; search.focus(); } }));
  search.addEventListener("focus", () => { if (!["search", "care"].includes(route().name) && !LOCAL.has(route().name) && lib.tracks.length) { history.pushState(null, "", "#/songs"); render(); } });

  view.append(empty("Loading your music…"));
  try { if (localStorage.getItem(FOLDED) || localStorage.getItem(HIDDEN)) document.body.classList.add("app-rail"); } catch (e) { /* storage blocked */ }
  let started = false;
  function start() {
    if (started) return;
    started = true;
    render();
    try {
      const kept = P.kept();
      if (!kept || !Array.isArray(kept.queue)) return;
      P.shuffle = !!kept.shuffle;
      P.repeat = kept.repeat || "off";
      const current = kept.queue[kept.index];
      const songs = tracksOf(kept.queue);
      P.resume(songs, songs.findIndex((t) => t.path === current), kept.time || 0, false);
    } catch (e) { /* nothing kept */ }
  }
  // The copy kept from the last visit shows at once; the server's answer follows and is drawn only when it differs.
  // A failed first read is tried again, so the page never stays on "Loading".
  // Only a failed read is tried again; a fault while drawing is reported, not taken for one.
  const fresh = (tries) => load().then((changed) => {
    try { if (!started) start(); else if (changed) render(); } catch (e) { console.error(e); }
  }, () => {
    if (tries < 3) setTimeout(() => fresh(tries + 1), 1500 * (tries + 1));
    else if (!started) view.replaceChildren(empty("Your music could not be loaded"));
  });
  Promise.all([keptLibrary(), scriptsRan]).then(([kept]) => { if (kept && !started) { take(kept); start(); } }).finally(() => fresh(0));
})();
