/* Curodav Sound: one page whose views change by the address after "#", so the music never stops while browsing.
   Data comes from /sound/data/…, files from /music/track/…. */
(function () {
  "use strict";
  const view = document.getElementById("view"), side = document.getElementById("side"), sideBody = document.getElementById("side-body");
  const full = document.getElementById("full"), shelf = document.querySelector("[data-shelf-list]");
  const bar = document.getElementById("player"), search = document.querySelector("[data-search]");
  const audio = new Audio();
  audio.preload = "metadata";
  const KEY = "cc-sound";
  let lib = { tracks: [], playlists: [], collections: [] }, byPath = new Map();
  let queue = [], index = 0, shuffle = false, repeat = "off", menu = null, shelfTab = "playlists", fullLyrics = true;
  let listened = 0, lastTick = 0, counted = false, lyrics = null;
  let table = null, order = "title", onlyLiked = false, drawn = "", keptRows = 0;
  const seed = Date.now() % 1000000;
  const chosen = new Set(); // places in the song table on the page

  // ---------------------------------------------------------------- small helpers
  const h = (tag, props, ...kids) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...kids.flat().filter((k) => k != null && k !== false));
    return el;
  };
  const icon = (name) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    svg.setAttribute("class", "icon icon-sm");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  };
  const button = (label, name, onclick, cls) => h("button", { type: "button", class: cls || "btn", onclick }, icon(name), " " + label);
  const iconButton = (label, name, onclick) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick }, icon(name));
  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  const toast = (message, extra) => window.ccToast({ message, ...extra });
  const empty = (text) => window.ccEmptyState(text);
  const many = (n, word) => n + " " + word + (n === 1 ? "" : "s");

  async function send(url, body) {
    const resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    if (!resp.ok) throw new Error(resp.status);
    return resp.status === 204 ? null : resp.json();
  }
  const attempt = (work, failed) => work().catch(() => toast(failed, { variant: "error" }));
  // Work that takes a while: one toast with a bar, which stays across Sound's pages. Quick work shows none.
  function progress(heading) {
    let shown = null, closed = false, now = { message: "Working…", progress: null };
    const options = () => ({ title: heading, icon: "refresh-cw", ...now });
    const show = () => { if (!closed && !shown) shown = window.ccToast({ ...options(), persistent: true, className: "toast-job" }); };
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
  async function load() {
    const resp = await fetch("/sound/data/library", { headers: { Accept: "application/json" } });
    if (resp.redirected || resp.status === 401) { window.location.reload(); return; }
    if (!resp.ok) throw new Error(resp.status);
    lib = await resp.json();
    byPath = new Map(lib.tracks.map((t) => [t.path, t]));
    // The queue takes the songs' new details.
    queue = queue.map((t) => byPath.get(t.path) || t);
    if (queue.length) { paint(); paintSide(); }
  }

  const albumArtist = (t) => t.albumartist || t.artist || "Unknown artist";
  const albumKey = (t) => albumArtist(t) + "\u001f" + (t.album || "");
  const songArtists = (t) => (t.artists && t.artists.length ? t.artists : [albumArtist(t)]);
  const albumArtists = (t) => (t.album_artists && t.album_artists.length ? t.album_artists : [albumArtist(t)]);
  const takesPart = (t, name) => songArtists(t).includes(name) || albumArtists(t).includes(name);
  const title = (t) => t.title || t.path.split("/").pop();
  const cover = (t, size) => "/music/track/" + t.id + "/cover?size=" + size + "&v=" + t.version;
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
    if (t && t.has_cover !== undefined) {
      const img = h("img", { alt: "", loading: "lazy", src: cover(t, size) });
      img.addEventListener("error", () => img.remove());
      box.append(img);
    }
    return box;
  }
  function picture(p, tracks) {
    if (!p.picture) return art(tracks[0], 300);
    return h("span", { class: "snd-art" }, h("img", { alt: "", src: "/music/playlist/" + p.uid + "/picture?v=" + p.picture }));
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
  const added = (t) => new Date(t.added_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  function songLine(t, i, list, extra) {
    const line = h("div", { class: "snd-line" + (chosen.has(i) ? " chosen" : ""), "data-path": t.path, "data-i": i, ondblclick: () => { if (!chosen.size) play(list, i); } },
      h("span", { class: "snd-lead" },
        h("button", { type: "button", class: "snd-pick", role: "checkbox", "aria-checked": String(chosen.has(i)), "aria-label": "Select " + title(t), "data-pick": i }, icon("check")),
        h("button", { type: "button", class: "snd-num", title: "Play " + title(t), "aria-label": "Play " + title(t), onclick: () => play(list, i) }, h("span", {}, String(i + 1)), icon("play"))),
      h("div", { class: "snd-song" }, art(t, 96),
        h("div", { class: "snd-title", onclick: (e) => { if (!e.target.closest("a")) play(list, i); } },
          h("span", {}, h("button", { type: "button", class: "snd-name" }, title(t))), h("span", { class: "snd-sub" }, artistLinks(songArtists(t))))),
      h("a", { class: "snd-album", href: link("album", albumArtist(t), t.album || "No album") }, t.album),
      h("span", { class: "snd-sub snd-added" }, added(t)),
      h("button", { type: "button", class: "icon-btn snd-like", title: "Like", "aria-label": "Like", "aria-pressed": String(!!t.favourite), "data-like": t.path, onclick: () => favourite(t) }, icon("heart")),
      h("span", { class: "snd-sub snd-len" }, clock(t.duration)),
      iconButton("More", "more", (e) => songMenu(e.currentTarget, t, extra)));
    if (queue[index] && queue[index].path === t.path) line.classList.add("playing");
    // A hand-made playlist, shown whole, is put in order by dragging.
    if (extra && list.length === extra.tracks.length) draggable(line, i, (from, to) => {
      const kept = extra.tracks.slice();
      kept.splice(to, 0, ...kept.splice(from, 1));
      savePlaylist(extra, kept);
    });
    return line;
  }
  function draggable(el, i, move) {
    el.draggable = true;
    el.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/x-snd-row", String(i)); e.dataTransfer.effectAllowed = "move"; });
    el.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("text/x-snd-row")) { e.preventDefault(); el.classList.add("drop"); } });
    el.addEventListener("dragleave", () => el.classList.remove("drop"));
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      el.classList.remove("drop");
      const from = +e.dataTransfer.getData("text/x-snd-row");
      if (from !== i) move(from, i);
    });
  }
  const songs = (list, extra) => {
    table = { list, playlist: extra || null };
    return paged(h("div", { class: "snd-table" },
      h("div", { class: "snd-line snd-line-head" }, h("span", { class: "snd-num" }, "#"), h("span", {}, "Title"), h("span", { class: "snd-album" }, "Album"),
        h("span", { class: "snd-added" }, "Date added"), h("span", {}), h("span", { class: "snd-len" }, "Time"), h("span", {}))), list, (t, i) => songLine(t, i, list, extra));
  };
  const playActions = (list, ...more) => h("div", { class: "snd-actions" },
    h("button", { type: "button", class: "snd-big-play", title: "Play", "aria-label": "Play", onclick: () => play(list, 0, false) }, icon("play")),
    iconButton("Shuffle play", "shuffle", () => play(list, Math.floor(Math.random() * list.length), true)), ...more);
  const hero = (pictureEl, kind, name, ...facts) => h("div", { class: "snd-head" }, pictureEl,
    h("div", {}, h("div", { class: "snd-kind" }, kind), name, h("div", { class: "snd-sub" }, ...facts)));
  const heartArt = () => h("span", { class: "snd-art snd-heart-art" }, icon("heart"));

  // ---------------------------------------------------------------- menus
  function closeMenu() { if (menu) { menu.remove(); menu = null; } }
  // Menus look and read like the explorer's: an icon per row, groups with lines between, key hints on the right.
  const MENU_ICONS = [[/^Play next/, "list-start"], [/^Play$/, "play"], [/^Shuffle/, "shuffle"], [/^Add to queue/, "list-end"], [/^Add to playlist/, "list-plus"],
    [/^(Remove from favourites|Unlike)/, "heart-off"], [/^(Add to favourites|Like)/, "heart"], [/^Select/, "check-square"], [/^Clear/, "x"], [/^Go to album/, "disc-3"],
    [/^Go to artist/, "user"], [/^Open/, "external-link"], [/^(Edit|Change|Rename)/, "pencil"], [/^Delete/, "trash"], [/^Remove/, "x"], [/^New playlist/, "plus"],
    [/^Back/, "arrow-left"], [/^Refresh/, "rotate-cw"], [/^Statistics/, "bar-chart"], [/^Settings/, "settings"], [/^Library care/, "sparkles"], [/^Turn off/, "x"],
    [/(minutes|hour|this song)/, "timer"], [/^Mark/, "check"], [/^Find/, "search"], [/^Undo/, "rotate-ccw"]];
  const iconFor = (label) => (MENU_ICONS.find(([pattern]) => pattern.test(label)) || [])[1];
  function menuItem([label, work, opts = {}]) {
    const name = opts.icon || iconFor(label);
    let lead = name ? icon(name) : h("span", { class: "icon icon-sm" });
    if (opts.dot !== undefined) { lead = h("span", { class: "snd-swatch" }); if (opts.dot) lead.style.background = opts.dot; }
    return h("button", { type: "button", class: "action-menu-item" + (label.startsWith("Delete") ? " danger" : ""), role: opts.checked === undefined ? "menuitem" : "menuitemradio",
      "aria-checked": opts.checked === undefined ? false : String(opts.checked), onclick: (e) => { e.stopPropagation(); closeMenu(); work(); } },
      lead, h("span", {}, label), opts.key ? h("kbd", { class: "ctx-key" }, opts.key) : null);
  }
  // `find` names a search box for a long list: typing narrows the rows, Enter takes the first left.
  function openMenu(anchor, entries, host, point, find) {
    const again = menu && menu.anchor === anchor;
    closeMenu();
    if (again) return;
    const groups = [[]];
    for (const entry of entries) { if (entry) groups[groups.length - 1].push(entry); else groups.push([]); }
    menu = h("div", { class: "action-menu-panel explorer-context snd-menu is-open", role: "menu" },
      groups.filter((g) => g.length).map((g) => h("div", { class: "action-menu-section" }, g.map(menuItem))));
    menu.anchor = anchor;
    document.dispatchEvent(new CustomEvent("snd:menu"));
    if (find) {
      const field = h("input", { type: "text", "aria-label": find, autocomplete: "off", spellcheck: "false" });
      const rows = () => [...menu.querySelectorAll(".action-menu-item")];
      field.addEventListener("input", () => { const words = fold(field.value); rows().forEach((b) => { b.hidden = !fold(b.textContent).includes(words); }); });
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); const first = rows().find((b) => !b.hidden); if (first) first.click(); } });
      menu.classList.add("snd-menu-find");
      menu.prepend(h("span", { class: "search-field" }, icon("search"), field));
    }
    menu.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const all = [...menu.querySelectorAll("button:not([hidden])")];
      all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
    });
    (host || anchor.closest && anchor.closest("#full") || document.body).append(menu); // a menu over the film must be inside it to show in full screen
    const at = point ? null : anchor.getBoundingClientRect(); // a right-click opens it where the pointer is
    menu.style.left = Math.max(8, Math.min(point ? point.x : at.right - menu.offsetWidth, window.innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(point ? point.y : at.bottom + 4, window.innerHeight - menu.offsetHeight - 8)) + "px";
    if (point) menu.style.transformOrigin = "top left";
    // With no room below, it opens above its button; a list that shrinks while searched then stays against it.
    if (at && at.bottom + 4 + menu.offsetHeight > window.innerHeight - 8 && at.top > menu.offsetHeight) {
      menu.style.top = "auto";
      menu.style.bottom = window.innerHeight - at.top + 4 + "px";
    }
    menu.querySelector(find ? "input" : "button").focus({ preventScroll: true });
  }
  document.addEventListener("pointerdown", (e) => { if (menu && !menu.contains(e.target) && !menu.anchor.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
  view.addEventListener("scroll", closeMenu);

  function songMenu(anchor, t, playlist, point) {
    const row = anchor.closest("[data-i]");
    const entries = [
      ["Play next", () => { if (!queue.length) play([t], 0); else { queue.splice(index + 1, 0, t); changed(); } }],
      ["Add to queue", () => { if (!queue.length) play([t], 0); else { queue.push(t); changed(); } }],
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
    openMenu(anchor, entries, null, point);
  }
  const select = (i) => { chosen.add(i); document.dispatchEvent(new CustomEvent("snd:chosen")); };
  function savePlaylist(p, tracks, done) {
    return attempt(async () => {
      await send("/sound/data/playlists/" + encodeURIComponent(p.uid), { tracks });
      p.tracks = tracks;
      if (done) toast(done);
      // Only a page that shows playlists is drawn again.
      const { name, args } = route();
      if (name === "home" || name === "playlists" || (name === "playlist" && args[0] === p.uid)) render(); else paintShelf();
    }, "The playlist could not be saved");
  }

  function favourite(t) {
    return attempt(async () => {
      await send("/sound/data/favourite", { path: t.path, on: !t.favourite });
      t.favourite = !t.favourite;
      const kept = byPath.get(t.path);
      if (kept) kept.favourite = t.favourite;
      for (const q of queue) if (q.path === t.path) q.favourite = t.favourite;
      document.querySelectorAll("[data-like]").forEach((b) => { if (b.dataset.like === t.path) b.setAttribute("aria-pressed", String(t.favourite)); });
      paint();
      paintShelf();
      if (route().name === "liked") render();
    }, "The favourite could not be saved");
  }

  async function favouriteAll(list, on) {
    await each(on ? "Liking songs" : "Unliking songs", list.filter((x) => !!x.favourite !== on), favourite);
  }

  // ---------------------------------------------------------------- views
  const liked = () => lib.tracks.filter((t) => t.favourite);
  const ORDERS = {
    title: ["Title", (a, b) => title(a).localeCompare(title(b))],
    artist: ["Artist", (a, b) => albumArtist(a).localeCompare(albumArtist(b)) || title(a).localeCompare(title(b))],
    added: ["Newest added", (a, b) => (b.added_at || "").localeCompare(a.added_at || "")],
    plays: ["Most played", (a, b) => (b.plays || 0) - (a.plays || 0)],
  };
  const ordered = (list) => list.filter((t) => !onlyLiked || t.favourite).sort(ORDERS[order][1]);
  const chip = (label, active, onclick) => h("button", { type: "button", class: "snd-chip" + (active ? " active" : ""), "aria-pressed": String(active), onclick }, label);
  const orderBar = () => h("div", { class: "snd-chips snd-orders" }, Object.entries(ORDERS).map(([key, [name]]) => chip(name, order === key, () => { order = key; chosen.clear(); render(); })),
    chip("Favourites only", onlyLiked, () => { onlyLiked = !onlyLiked; chosen.clear(); render(); }));
  const artists = () => {
    const names = new Map();
    for (const t of lib.tracks) {
      for (const name of new Set([...songArtists(t), ...albumArtists(t)])) { if (!names.has(name)) names.set(name, []); names.get(name).push(t); }
    }
    return [...names].sort((a, b) => a[0].localeCompare(b[0])).map(([name, list]) => [name, albums(list)]);
  };
  const quick = (href, pictureEl, name) => h("a", { class: "snd-quick", href }, pictureEl, h("span", {}, name));
  const plays = (list) => list.reduce((sum, a) => sum + a.tracks.reduce((n, t) => n + (t.plays || 0), 0), 0);
  // A song to play now, followed by songs like it.
  const songCard = ({ track, rested }) => {
    const start = () => play(window.ccPicks.similar([track, ...window.ccPicks.shuffle(lib.tracks.filter((t) => t !== track), Date.now()).slice(0, 60)], Math.random, track), 0, false);
    return h("div", { class: "snd-quick snd-song-card", "data-path": track.path,
      oncontextmenu: (e) => { e.preventDefault(); songMenu(e.currentTarget, track, null, { x: e.clientX, y: e.clientY }); } },
      h("button", { type: "button", class: "snd-song-play", title: "Play " + title(track), onclick: start }, art(track, 96),
        h("span", { class: "snd-entry-text" }, h("span", {}, title(track)),
          h("span", { class: "snd-sub" }, rested ? h("span", { title: "Not heard for a while" }, icon("clock")) : null, track.artist || "Unknown artist"))),
      iconButton("More", "more", (e) => songMenu(e.currentTarget, track)));
  };
  const heading = (name, href) => h("div", { class: "snd-section" }, h("h2", {}, name), href ? h("a", { href, "aria-label": "All: " + name }, "All") : null);
  const shelfRow = (tiles) => h("div", { class: "snd-row" }, tiles);
  const artistTile = ([name, list]) => {
    const pictureEl = art(list[0].tracks[0], 300);
    pictureEl.classList.add("snd-circle");
    return tile(link("artist", name), pictureEl, name, many(list.length, "album"));
  };
  const playlistTile = (p) => tile(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, many(p.tracks.length, "song"));
  const newest = (list) => list.reduce((found, t) => (t.last_played > found ? t.last_played : found), "");
  const byAdded = () => albums(lib.tracks).sort((a, b) => b.added.localeCompare(a.added));
  const views = {
    // As the phone's Home: shortcuts, mixes, a few songs, then playlists, albums and artists.
    home() {
      const day = Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 86400000);
      const every = albums(lib.tracks), fresh = byAdded().slice(0, 12);
      const heard = every.filter((a) => newest(a.tracks)).sort((a, b) => newest(b.tracks).localeCompare(newest(a.tracks))).slice(0, 12);
      const mine = lib.playlists.filter((p) => p.tracks.length).sort((a, b) => newest(tracksOf(b.tracks)).localeCompare(newest(tracksOf(a.tracks))));
      const album = (a) => quick(link("album", a.artist, a.name), art(a.tracks[0], 96), a.name);
      const tiles = [liked().length ? quick("#/liked", heartArt(), "Liked Songs") : null,
        ...mine.map((p) => quick(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name)),
        ...[...new Set([...heard, ...fresh].map((a) => a.key))].map((key) => album(every.find((a) => a.key === key)))].filter(Boolean).slice(0, 8);
      const picks = window.ccPicks.grid(lib.tracks, seed);
      const forYou = window.ccPicks.shuffle(every, day).slice(0, 12);
      const favourites = artists().sort((a, b) => plays(b[1]) - plays(a[1])).slice(0, 12);
      return [h("div", { class: "snd-quicks" }, tiles), ...(views.made ? views.made() : []),
        heading("Songs", "#/songs"), h("div", { class: "snd-picks" }, picks.map(songCard)),
        lib.playlists.length ? heading("Your playlists", "#/playlists") : null, lib.playlists.length ? shelfRow(lib.playlists.map(playlistTile)) : null,
        heading("Albums for you", "#/search"), shelfRow(forYou.map(albumTile)),
        heading("Artists for you", "#/artists"), shelfRow(favourites.map(artistTile)),
        heading("New in your library", "#/recent"), shelfRow(fresh.map(albumTile))];
    },
    songs() {
      const list = ordered(lib.tracks);
      return [h("h1", {}, "Songs"), orderBar(), playActions(list), list.length ? songs(list) : empty("Songs you like show up here")];
    },
    artists: () => [h("h1", {}, "Artists"), paged(h("div", { class: "snd-grid" }), artists(), artistTile)],
    recent: () => [h("h1", {}, "New in your library"), paged(h("div", { class: "snd-grid" }), byAdded(), albumTile)],
    liked() {
      const list = liked();
      return [hero(heartArt(), "Playlist", h("h1", {}, "Liked Songs"), many(list.length, "song")),
        list.length ? playActions(list) : null, list.length ? songs(list) : empty("Songs you like show up here")];
    },
    library: () => [h("div", { class: "snd-chips" }, ["playlists", "albums", "artists", "genres", "folders"].map((tab) =>
      h("button", { type: "button", class: "snd-chip" + (tab === shelfTab ? " active" : ""), onclick: () => { shelfTab = tab; render(); } }, tab[0].toUpperCase() + tab.slice(1)))),
      h("div", { class: "snd-shelf-list" }, shelfEntries()), h("button", { type: "button", class: "btn", "data-new-playlist": true }, "New playlist")],
    album(artist, name) {
      const a = albums(lib.tracks).find((x) => x.artist === artist && x.name === name);
      if (!a) return [empty("That album is not in your music")];
      const year = (a.tracks[0].date || "").slice(0, 4);
      return [hero(art(a.tracks[0], 600), "Album", h("h1", {}, a.name), artistLinks(albumArtists(a.tracks[0])),
        " · " + [year, many(a.tracks.length, "song"), clock(a.tracks.reduce((s, t) => s + t.duration, 0))].filter(Boolean).join(" · ")),
        playActions(a.tracks), songs(a.tracks)];
    },
    artist(name) {
      const theirs = lib.tracks.filter((t) => takesPart(t, name));
      if (!theirs.length) return [empty("That artist is not in your music")];
      const list = albums(theirs.filter((t) => albumArtists(t).includes(name))), guest = albums(theirs.filter((t) => !albumArtists(t).includes(name)));
      const every = [...list, ...guest].flatMap((a) => a.tracks);
      return [hero(art(every[0], 600), "Artist", h("h1", {}, name), many(list.length + guest.length, "album") + " · " + many(every.length, "song")),
        playActions(every), songs(every),
        ...(list.length ? [h("h2", {}, "Albums"), h("div", { class: "snd-grid" }, list.map(albumTile))] : []),
        ...(guest.length ? [h("h2", {}, "Appears on"), h("div", { class: "snd-grid" }, guest.map((a) => albumTile(albums(lib.tracks).find((x) => x.key === a.key))))] : [])];
    },
    collection(key) {
      const c = lib.collections.find((x) => x.key === key);
      if (!c) return [empty("Nothing here yet")];
      const list = tracksOf(c.tracks);
      return [hero(art(list[0], 600), "From your listening", h("h1", {}, c.name), many(list.length, "song")), playActions(list), songs(list)];
    },
    playlist(uid) {
      const p = lib.playlists.find((x) => x.uid === uid);
      if (!p) return [empty("That playlist is gone")];
      const list = tracksOf(p.tracks), heading = h("h1", {}, p.name);
      const remove = (anchor) => window.ccConfirmSheet({ anchor, message: "Delete the playlist " + p.name + "?", onConfirm: () => attempt(async () => {
        await send("/sound/data/playlists/" + encodeURIComponent(uid) + "/delete");
        await load();
        location.hash = "#/";
        toast("Playlist deleted", { actionLabel: "Undo", onAction: () => attempt(async () => { await send("/sound/data/playlists/" + encodeURIComponent(uid) + "/restore"); await load(); render(); }, "It could not be restored") });
      }, "The playlist could not be deleted") });
      const missing = p.tracks.length - list.length;
      const more = iconButton("Playlist options", "more", (e) => {
        const anchor = e.currentTarget;
        openMenu(anchor, [["Edit", () => window.ccSound.editPlaylist(p)], null, ["Delete", () => remove(anchor)]]);
      });
      const similar = iconButton("Play similar songs together", "sparkles", () => play(window.ccPicks.similar(list), 0, false));
      return [hero(picture(p, list), "Playlist", heading, [many(list.length, "song"), p.rules ? "fills itself" : "", missing ? many(missing, "song") + " missing" : ""].filter(Boolean).join(" · "),
          p.description ? h("p", { class: "snd-about" }, p.description) : null),
        playActions(list, similar, more), list.length ? songs(list, p.rules ? null : p) : empty(p.rules ? "No song fits the rules" : "No songs yet. Add them from a song's menu.")];
    },
    search(words) {
      const wanted = fold(words || "").split(" ").filter(Boolean);
      if (!wanted.length) return [h("h2", {}, "Albums"), paged(h("div", { class: "snd-grid" }), albums(lib.tracks), albumTile)];
      const has = (text) => wanted.every((w) => fold(text).includes(w));
      const found = lib.tracks.filter((t) => has([title(t), t.artist, t.albumartist, t.album].join(" ")));
      const inAlbums = albums(found).filter((a) => has(a.name + " " + a.artist)).slice(0, 14);
      if (!found.length) return [empty("Nothing matches")];
      return [h("h2", {}, "Songs"), songs(found), inAlbums.length ? h("h2", {}, "Albums") : null, inAlbums.length ? h("div", { class: "snd-grid" }, inAlbums.map(albumTile)) : null];
    },
    lyrics: () => [h("div", { class: "snd-lyrics snd-lyrics-page", "data-page-lyrics": true })],
  };

  // ---------------------------------------------------------------- the library shelf
  const entry = (href, pictureEl, name, sub) => h("a", { class: "snd-entry" + (location.hash === href ? " active" : ""), href, title: name }, pictureEl,
    h("span", { class: "snd-entry-text" }, h("span", {}, name), h("span", { class: "snd-sub" }, sub)));
  function shelfEntries() {
    if (shelfTab === "genres") return genres().map(([name, list]) => entry(link("genre", name), art(list[0], 96), name, many(list.length, "song")));
    if (shelfTab === "folders") return folders("").map(([path, list]) => entry(link("folder", path), art(list[0], 96), path.split("/").pop(), many(list.length, "song")));
    if (shelfTab === "albums") return albums(lib.tracks).map((a) => entry(link("album", a.artist, a.name), art(a.tracks[0], 96), a.name, "Album · " + a.artist));
    if (shelfTab === "artists") return artists().map(([name, list]) => {
      const pictureEl = art(list[0].tracks[0], 96);
      pictureEl.classList.add("snd-circle");
      return entry(link("artist", name), pictureEl, name, "Artist");
    });
    return [entry("#/liked", heartArt(), "Liked Songs", many(liked().length, "song")),
      ...lib.playlists.map((p) => entry(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, "Playlist · " + many(p.tracks.length, "song")))];
  }
  const genres = () => {
    const found = new Map();
    for (const t of lib.tracks) { const g = t.genre || "No genre"; if (!found.has(g)) found.set(g, []); found.get(g).push(t); }
    return [...found].sort((a, b) => a[0].localeCompare(b[0]));
  };
  // The folders one level under `path`, each with every song below it.
  const folders = (path) => {
    const found = new Map(), head = path ? path + "/" : "";
    for (const t of lib.tracks) {
      if (!t.path.startsWith(head)) continue;
      const rest = t.path.slice(head.length), cut = rest.indexOf("/");
      if (cut < 0) continue;
      const key = head + rest.slice(0, cut);
      if (!found.has(key)) found.set(key, []);
      found.get(key).push(t);
    }
    return [...found].sort((a, b) => a[0].localeCompare(b[0]));
  };
  function paintShelf() {
    document.querySelectorAll("[data-chips] [data-shelf]").forEach((c) => c.classList.toggle("active", c.dataset.shelf === shelfTab));
    const top = shelf.scrollTop;
    shelf.replaceChildren(...shelfEntries());
    shelf.scrollTop = top;
  }
  document.querySelector("[data-chips]").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-shelf]");
    if (chip) { shelfTab = chip.dataset.shelf; paintShelf(); }
  });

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
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === name));
    if (name !== "search") search.value = "";
    search.setAttribute("aria-label", "Search music");
    if (!["care", "stats", "playlists"].includes(name) || (name === "playlists" && !lib.tracks.length)) header("");
    view.replaceChildren();
    paintShelf();
    if (!lib.tracks.length && !["films", "series", "show", "settings", "stats", "care"].includes(name)) { view.append(empty("No music yet. Put files in the music folder, then scan in Settings, Library.")); return; }
    view.append(...views[name](...args).filter(Boolean));
    // Series and playlists put the picture, the name and the buttons side by side.
    const inline = ["series", "show", "playlist", "liked", "collection", "genre", "folder"].includes(name);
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

  // ---------------------------------------------------------------- the library column and chip rows
  const FOLDED = KEY + "-folded", foldButton = document.querySelector("[data-fold]");
  function foldLibrary(on) {
    document.body.classList.toggle("folded", on);
    const text = on ? "Open your library" : "Collapse your library";
    foldButton.title = text;
    foldButton.setAttribute("aria-label", text);
    foldButton.setAttribute("aria-expanded", String(!on));
    try { localStorage.setItem(FOLDED, on ? "1" : ""); } catch (e) { /* storage blocked */ }
    paintShelf();
  }
  foldButton.addEventListener("click", () => foldLibrary(!document.body.classList.contains("folded")));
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
  sizes.observe(document.querySelector("[data-chips]"));

  // ---------------------------------------------------------------- the top bar
  // What the page puts after the search field. The same `mark` again leaves it as it is.
  const context = document.querySelector("[data-context]");
  function header(mark, ...nodes) {
    if (mark && context.dataset.mark === mark) return;
    context.dataset.mark = mark;
    context.replaceChildren(...nodes.filter(Boolean));
  }
  const profile = document.querySelector(".header-profile"), profileButton = profile.querySelector(".header-profile-trigger"), profilePanel = profile.querySelector(".profile-menu");
  function showProfile(on) {
    profilePanel.classList.toggle("is-open", on);
    profileButton.setAttribute("aria-expanded", String(on));
    if (on) closeMenu();
  }
  profileButton.addEventListener("click", () => showProfile(!profilePanel.classList.contains("is-open")));
  document.addEventListener("pointerdown", (e) => { if (!profile.contains(e.target)) showProfile(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") showProfile(false); });
  profilePanel.addEventListener("click", (e) => { if (e.target.closest("a")) showProfile(false); });
  window.addEventListener("hashchange", () => showProfile(false));
  document.addEventListener("snd:menu", () => showProfile(false));

  // ---------------------------------------------------------------- playing
  function play(list, start, shuffled) {
    if (!list.length) return;
    queue = list.slice();
    if (shuffled !== undefined) shuffle = shuffled;
    if (shuffle) {
      const first = queue.splice(start, 1)[0];
      mix(queue, 0);
      queue.unshift(first);
      start = 0;
    }
    jump(start, 0, true);
  }
  function mix(list, from) {
    for (let i = list.length - 1; i > from; i--) { const j = from + Math.floor(Math.random() * (i - from + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  }
  function jump(i, at, autoplay) {
    if (i < 0 || i >= queue.length) return;
    index = i;
    listened = 0; counted = false; lastTick = 0; lyrics = null;
    audio.src = "/music/track/" + queue[i].id + "/stream";
    document.dispatchEvent(new CustomEvent("snd:track", { detail: queue[i] }));
    if (at) audio.addEventListener("loadedmetadata", () => { audio.currentTime = at; }, { once: true });
    if (autoplay) audio.play().catch(() => paint());
    if (window.MediaSession && navigator.mediaSession) {
      const t = queue[i];
      navigator.mediaSession.metadata = new MediaMetadata({ title: title(t), artist: t.artist, album: t.album, artwork: t.has_cover ? [{ src: cover(t, 512) }] : [] });
    }
    changed();
  }
  const next = (ended) => {
    if (ended && window.ccSound.stopAfter && window.ccSound.stopAfter()) return paint();
    if (ended && repeat === "one") { jump(index, 0, true); return; }
    if (index + 1 < queue.length) jump(index + 1, 0, true);
    else if (repeat === "all" && queue.length) jump(0, 0, true);
    else paint();
  };
  const previous = () => { if (audio.currentTime > 3 || index === 0) audio.currentTime = 0; else jump(index - 1, 0, true); };
  const toggle = () => { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); };

  function save() {
    try { localStorage.setItem(KEY, JSON.stringify({ queue: queue.map((t) => t.path), index, time: audio.currentTime || 0, shuffle, repeat })); } catch (e) { /* storage blocked */ }
  }
  function changed() { paint(); paintSide(); save(); }

  const all = (selector) => document.querySelectorAll(selector);
  const pressed = (what, on) => all('[data-do="' + what + '"]').forEach((b) => { if (b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", String(on)); });
  function paintPressed() {
    pressed("lyrics", route().name === "lyrics");
    pressed("queue", !side.hidden);
  }
  const label = (what, text) => all('[data-do="' + what + '"]').forEach((b) => { b.title = text; b.setAttribute("aria-label", text); });

  let shownPath = null;
  function paint() {
    const t = queue[index];
    bar.hidden = !t;
    all("[data-path]").forEach((el) => el.classList.toggle("playing", !!t && el.dataset.path === t.path));
    paintPressed();
    if (!t) { closeFull(); return; }
    if (shownPath !== t.path) {
      shownPath = t.path;
      bar.querySelector("[data-now-art]").replaceChildren(...art(t, 96).childNodes);
      full.querySelector("[data-full-art]").replaceChildren(...art(t, 800).childNodes);
      full.style.setProperty("--cover", t.has_cover ? 'url("' + cover(t, 64) + '")' : "none");
      if (!full.hidden || route().name === "lyrics") paintLyrics();
    }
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
    pressed("shuffle", shuffle);
    pressed("repeat", repeat !== "off");
    label("repeat", repeat === "one" ? "Repeating this song" : repeat === "all" ? "Repeating the queue" : "Repeat");
    all('[data-do="repeat"] use').forEach((u) => u.setAttribute("href", repeat === "one" ? "#icon-repeat-1" : "#icon-repeat"));
    document.title = audio.paused ? "Curodav Sound" : title(t) + " · Sound";
  }

  // A play counts once half the song, or four minutes, has really been heard.
  function count() {
    const t = queue[index], now = audio.currentTime;
    if (lastTick && now > lastTick && now - lastTick < 2) listened += now - lastTick;
    lastTick = now;
    if (!t || counted || listened < Math.min(240, (audio.duration || t.duration || 60) / 2)) return;
    counted = true;
    const when = new Date();
    const day = [when.getFullYear(), String(when.getMonth() + 1).padStart(2, "0"), String(when.getDate()).padStart(2, "0")].join("-");
    const uid = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    send("/sound/data/plays", { plays: [{ uid, path: t.path, at: when.toISOString(), day, seconds: Math.round(listened) }] }).catch(() => { counted = false; });
  }

  let savedAt = 0;
  audio.addEventListener("timeupdate", () => {
    const length = audio.duration || 0, pct = length ? (audio.currentTime / length) * 100 : 0;
    all("[data-time]").forEach((el) => { el.textContent = clock(audio.currentTime); });
    all("[data-length]").forEach((el) => { el.textContent = clock(length); });
    all("[data-fill]").forEach((el) => { el.style.width = pct + "%"; });
    all("[data-seek]").forEach((el) => el.setAttribute("aria-valuenow", String(Math.round(pct))));
    count();
    followLyrics();
    if (Date.now() - savedAt > 5000) { savedAt = Date.now(); save(); }
  });
  audio.addEventListener("play", () => { paint(); save(); });
  audio.addEventListener("pause", () => { paint(); save(); });
  audio.addEventListener("ended", () => next(true));
  audio.addEventListener("error", () => { if (audio.getAttribute("src")) toast("This song could not be played", { variant: "error" }); });
  window.addEventListener("pagehide", save);
  if (navigator.mediaSession) {
    const handlers = { play: toggle, pause: toggle, previoustrack: previous, nexttrack: () => next(false), seekto: (d) => { audio.currentTime = d.seekTime; } };
    for (const [name, work] of Object.entries(handlers)) navigator.mediaSession.setActionHandler(name, work);
  }

  // ---------------------------------------------------------------- controls
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    const what = b.dataset.do;
    if (what === "toggle") toggle();
    else if (what === "next") next(false);
    else if (what === "prev") previous();
    else if (what === "favourite" && queue[index]) favourite(byPath.get(queue[index].path) || queue[index]);
    else if (what === "shuffle") { shuffle = !shuffle; if (shuffle) mix(queue, index + 1); changed(); }
    else if (what === "repeat") { repeat = { off: "all", all: "one", one: "off" }[repeat]; changed(); }
    else if (what === "queue") { side.hidden = !side.hidden; paintSide(); paintPressed(); }
    else if (what === "queue-clear") { audio.pause(); audio.removeAttribute("src"); queue = []; index = 0; shownPath = null; changed(); }
    else if (what === "queue-save") window.ccSound.playlistWindow(null, { songs: queue.slice(), name: "Queue of " + new Date().toLocaleDateString(undefined, { day: "numeric", month: "long" }) });
    else if (what === "lyrics") { if (route().name === "lyrics") history.back(); else location.hash = "#/lyrics"; }
    else if (what === "song-menu" && queue[index]) songMenu(b, byPath.get(queue[index].path) || queue[index]);
    else if (what === "mute") { audio.muted = !audio.muted; paintVolume(); }
    else if (what === "open") openFull(false);
    else if (what === "full") openFull(true);
    else if (what === "close-full") closeFull();
    else if (what === "screen") { if (document.fullscreenElement) document.exitFullscreen(); else fillScreen(); }
    else if (what === "full-lyrics") { fullLyrics = !fullLyrics; showFullLyrics(); }
  });

  // A bar that is dragged or moved with the arrow keys; `read` and `write` work from 0 to 1.
  function slider(el, read, write, step) {
    const to = (x) => { const box = el.getBoundingClientRect(); write(Math.min(1, Math.max(0, (x - box.left) / box.width))); };
    el.addEventListener("pointerdown", (e) => {
      to(e.clientX);
      el.setPointerCapture(e.pointerId);
      const move = (ev) => to(ev.clientX);
      el.addEventListener("pointermove", move);
      el.addEventListener("lostpointercapture", () => el.removeEventListener("pointermove", move), { once: true });
    });
    el.addEventListener("keydown", (e) => {
      const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
      if (way) { e.preventDefault(); write(Math.min(1, Math.max(0, read() + way * step()))); }
    });
  }
  all("[data-seek]").forEach((el) => slider(el, () => audio.currentTime / (audio.duration || 1),
    (v) => { if (audio.duration) audio.currentTime = v * audio.duration; }, () => 5 / (audio.duration || 100)));
  const volume = bar.querySelector("[data-volume]");
  function paintVolume() {
    const level = audio.muted ? 0 : audio.volume;
    volume.querySelector("[data-volume-fill]").style.width = level * 100 + "%";
    volume.setAttribute("aria-valuenow", String(Math.round(level * 100)));
    pressed("mute", audio.muted);
    all('[data-do="mute"] use').forEach((u) => u.setAttribute("href", level ? "#icon-volume-2" : "#icon-volume-x"));
    try { localStorage.setItem(KEY + "-volume", String(audio.volume)); } catch (e) { /* storage blocked */ }
  }
  slider(volume, () => (audio.muted ? 0 : audio.volume), (v) => { audio.muted = false; audio.volume = v; paintVolume(); }, () => 0.05);
  const stored = parseFloat(localStorage.getItem(KEY + "-volume"));
  if (stored >= 0 && stored <= 1) audio.volume = stored;
  paintVolume();

  document.addEventListener("keydown", (e) => {
    if (!document.getElementById("cinema").hidden) return;
    if (e.code === "Space" && queue.length && !e.target.closest("input, textarea, button, a, [role=slider]")) { e.preventDefault(); toggle(); }
    else if (e.key === "Escape" && !full.hidden && !menu) closeFull();
  });
  all("[data-history]").forEach((b) => b.addEventListener("click", () => history[b.dataset.history]()));

  // ---------------------------------------------------------------- full screen
  function fillScreen() { if (full.requestFullscreen) full.requestFullscreen().catch(() => {}); }
  function openFull(screen) {
    if (!queue.length) return;
    full.hidden = false;
    showFullLyrics();
    if (screen) fillScreen();
    full.querySelector('[data-do="close-full"]').focus();
  }
  function closeFull() {
    if (full.hidden) return;
    full.hidden = true;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  // Leaving the browser's full screen (Esc) also leaves the player's.
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && !full.hidden) full.hidden = true; });
  function showFullLyrics() {
    full.classList.toggle("no-lyrics", !fullLyrics);
    pressed("full-lyrics", fullLyrics);
    if (fullLyrics) paintLyrics();
  }

  // ---------------------------------------------------------------- queue and lyrics
  function paintSide() {
    if (side.hidden) return;
    sideBody.replaceChildren();
    document.getElementById("side-tools").hidden = !queue.length;
    if (!queue.length) { sideBody.append(empty("Nothing is playing")); return; }
    queue.forEach((t, i) => {
      const row = h("div", { class: "snd-queued" + (i === index ? " playing" : "") }, art(t, 96),
        h("button", { type: "button", class: "snd-title", onclick: () => jump(i, 0, true) }, h("span", {}, title(t)), h("span", { class: "snd-sub" }, t.artist)),
        h("span", { class: "snd-queued-do" }, iconButton("More", "more", (e) => songMenu(e.currentTarget, byPath.get(t.path) || t)),
          i === index ? null : iconButton("Remove from queue", "x", () => { queue.splice(i, 1); if (i < index) index--; changed(); })));
      draggable(row, i, (from, to) => {
        const playing = queue[index];
        queue.splice(to, 0, ...queue.splice(from, 1));
        index = queue.indexOf(playing);
        changed();
      });
      sideBody.append(row);
    });
  }
  const enqueue = (list, next) => {
    if (!list.length) return;
    if (!queue.length) { play(list, 0); return; }
    queue.splice(next ? index + 1 : queue.length, 0, ...list);
    changed();
  };

  // ---------------------------------------------------------------- synced lyrics
  // Files may be plain LRC, LRC with word times (<mm:ss.xx>) and [offset:], or Apple's TTML with words, duets and
  // background vocals. The sung line follows the song frame by frame; long pauses show as breathing dots.
  const lyricBoxes = () => [...all("[data-page-lyrics]"), ...(full.hidden || !fullLyrics ? [] : [full.querySelector("[data-full-lyrics]")])];
  const LY_SIZE = KEY + "-lyrics-size", LY_ADJUST = KEY + "-lyrics-adjust", GAP = 6;
  const store = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (e) { return fallback; } };
  const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage blocked */ } };
  let following = true, resumeFollow = 0, lyricFrame = 0;
  const adjust = () => (lyrics ? store(LY_ADJUST, {})[lyrics.path] || 0 : 0);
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
    return h("button", { type: "button", class: "snd-ly-line" + (l.other ? " is-other" : "") + (l.words.length ? " has-words" : ""), "data-i": i, title: "Play from here", onclick: () => seekLyric(l) },
      ...(l.words.length ? l.words.map((w) => h("span", { class: "w" }, w.text)) : [l.text]), l.bg ? h("span", { class: "bg" }, l.bg) : null);
  }
  const SOURCES = { file: "From a lyrics file", tags: "From the song file", LRCLIB: "From LRCLIB" };
  function lyricTools() {
    const size = store(LY_SIZE, "m"), shift = adjust();
    const tool = (label, name, work, extra) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick: work, ...extra }, icon(name));
    const nudge = (by) => () => { const all2 = store(LY_ADJUST, {}); all2[lyrics.path] = Math.round(((all2[lyrics.path] || 0) + by) * 100) / 100; if (!all2[lyrics.path]) delete all2[lyrics.path]; keep(LY_ADJUST, all2); paintTools(); followLyrics(true); };
    const synced = lyrics.lines.length > 0;
    return h("div", { class: "snd-ly-tools", role: "toolbar", "aria-label": "Lyrics" },
      synced && !following ? h("button", { type: "button", class: "btn primary btn-sm", onclick: () => { following = true; paintTools(); followLyrics(true); } }, icon("locate"), " Back to now") : null,
      h("span", { class: "snd-sub" }, SOURCES[lyrics.source] || ""),
      synced ? h("span", { class: "snd-ly-group" }, tool("Lyrics later", "minus", nudge(-0.25)),
        h("button", { type: "button", class: "snd-ly-shift", title: "Timing: reset", onclick: () => { const a2 = store(LY_ADJUST, {}); delete a2[lyrics.path]; keep(LY_ADJUST, a2); paintTools(); followLyrics(true); } },
          (shift > 0 ? "+" : "") + shift.toFixed(2) + " s"),
        tool("Lyrics earlier", "plus", nudge(0.25))) : null,
      h("span", { class: "snd-ly-group" }, ...[["s", "Small text"], ["m", "Medium text"], ["l", "Large text"]].map(([k, label]) =>
        h("button", { type: "button", class: "snd-ly-size" + (size === k ? " active" : ""), "data-size": k, title: label, "aria-label": label, "aria-pressed": String(size === k),
          onclick: () => { keep(LY_SIZE, k); lyricBoxes().forEach((b) => { b.dataset.size = k; }); paintTools(); followLyrics(true); } }, "A"))));
  }
  function paintTools() {
    if (!lyrics || lyrics.loading) return;
    for (const box of lyricBoxes()) {
      box.classList.toggle("browsing", !following);
      const old = box.querySelector(":scope > .snd-ly-tools");
      if (old) old.replaceWith(lyricTools()); else box.append(lyricTools());
    }
  }
  async function paintLyrics() {
    const t = queue[index];
    if (!t) { lyricBoxes().forEach((box) => box.replaceChildren(empty("Nothing is playing"))); return; }
    if (!lyrics || lyrics.path !== t.path) {
      lyrics = { path: t.path, lines: [], plain: "", source: "", loading: true };
      const mine = lyrics;
      following = true;
      lyricBoxes().forEach((box) => box.replaceChildren(empty("Looking for lyrics…")));
      try {
        const found = await (await fetch("/sound/data/lyrics/" + t.id)).json();
        mine.plain = found.plain || "";
        mine.source = found.source || "";
        mine.lines = parseLyrics(found.synced, audio.duration || t.duration);
        if (!mine.lines.length && found.synced && !mine.plain) mine.plain = found.synced.replace(/<[^>]*>/g, " ").replace(/\[[^\]]*\]/g, "").trim();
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
  function runLyrics() {
    cancelAnimationFrame(lyricFrame);
    if (!lyrics || !lyrics.lines.length || audio.paused || !lyricBoxes().length) return;
    const step = () => { followLyrics(); if (!audio.paused) lyricFrame = requestAnimationFrame(step); };
    lyricFrame = requestAnimationFrame(step);
  }
  audio.addEventListener("play", runLyrics);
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
      if (e.target.closest && e.target.closest(".snd-lyrics.synced") && !e.target.closest(".snd-ly-tools")) browsed();
    }, { passive: true });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key.toLowerCase() !== "l" || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
    const button = full.hidden ? bar.querySelector('[data-do="lyrics"]') : full.querySelector('[data-do="full-lyrics"]');
    if (button && queue.length) { e.preventDefault(); button.click(); }
  });

  views.genre = (name) => {
    const list = ordered(lib.tracks.filter((t) => (t.genre || "No genre") === name));
    return [hero(art(list[0], 600), "Genre", h("h1", {}, name), many(list.length, "song")), playActions(list), songs(list)];
  };
  views.folder = (path = "") => {
    const under = lib.tracks.filter((t) => !path || t.path.startsWith(path + "/")).sort((a, b) => a.path.localeCompare(b.path));
    const below = folders(path);
    return [hero(art(under[0], 600), "Folder", h("h1", {}, path.split("/").pop() || "Music"), many(under.length, "song")), playActions(under),
      below.length ? h("div", { class: "snd-grid" }, below.map(([key, list]) => tile(link("folder", key), art(list[0], 300), key.split("/").pop(), many(list.length, "song")))) : null,
      songs(under)];
  };

  // The other scripts (films, extras, selection) add their views and actions to these.
  window.ccSound = { h, icon, iconButton, empty, toast, send, progress, each, header, route: () => route(), clock, many, slider, openMenu, closeMenu, views, render: () => render(), pauseMusic: () => audio.pause(),
    audio, chip, art, picture, tile, link, tracksOf, albums, load, attempt, title, albumArtist, takesPart, play, enqueue, songMenu, savePlaylist, byPath: () => byPath, queued: (i) => queue[i], favouriteAll, paintLyrics: () => { lyrics = null; paintLyrics(); },
    library: () => lib, table: () => table, chosen, current: () => queue[index] };

  // ---------------------------------------------------------------- start
  search.addEventListener("input", () => {
    if (route().name === "care") { window.ccSound.careSearch(search.value); return; }
    const words = search.value.trim();
    if (!words) { history.replaceState(null, "", "#/search"); render(); return; }
    history.replaceState(null, "", link("search", words));
    render();
  });
  window.addEventListener("hashchange", () => { closeFull(); render(); if (route().name === "search") { search.value = route().args[0] || ""; search.focus(); } });
  search.addEventListener("focus", () => { if (!["search", "care"].includes(route().name) && lib.tracks.length) { history.pushState(null, "", "#/search"); render(); } });

  view.append(empty("Loading your music…"));
  try { if (localStorage.getItem(FOLDED)) foldLibrary(true); } catch (e) { /* storage blocked */ }
  load().then(() => {
    render();
    try {
      const kept = JSON.parse(localStorage.getItem(KEY) || "null");
      if (!kept) return;
      shuffle = !!kept.shuffle;
      repeat = kept.repeat || "off";
      const current = kept.queue[kept.index];
      queue = tracksOf(kept.queue);
      if (queue.length) jump(Math.max(0, queue.findIndex((t) => t.path === current)), kept.time || 0, false);
    } catch (e) { /* nothing kept */ }
  }).catch(() => { view.replaceChildren(empty("Your music could not be loaded")); });
})();
