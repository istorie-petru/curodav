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

  // ---------------------------------------------------------------- the library
  async function load() {
    const resp = await fetch("/sound/data/library", { headers: { Accept: "application/json" } });
    if (resp.redirected || resp.status === 401) { window.location.reload(); return; }
    if (!resp.ok) throw new Error(resp.status);
    lib = await resp.json();
    byPath = new Map(lib.tracks.map((t) => [t.path, t]));
  }

  const albumArtist = (t) => t.albumartist || t.artist || "Unknown artist";
  const albumKey = (t) => albumArtist(t) + "\u001f" + (t.album || "");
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
    more();
    if (shown < items.length) watch.observe(end);
    return container;
  }

  const added = (t) => new Date(t.added_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  function songLine(t, i, list, extra) {
    const line = h("div", { class: "snd-line", "data-path": t.path, ondblclick: () => play(list, i) },
      h("button", { type: "button", class: "snd-num", title: "Play " + title(t), "aria-label": "Play " + title(t), onclick: () => play(list, i) }, h("span", {}, String(i + 1)), icon("play")),
      h("div", { class: "snd-song" }, art(t, 96),
        h("button", { type: "button", class: "snd-title", onclick: () => play(list, i) }, h("span", {}, title(t)), h("span", { class: "snd-sub" }, t.artist || albumArtist(t)))),
      h("a", { class: "snd-album", href: link("album", albumArtist(t), t.album || "No album") }, t.album),
      h("span", { class: "snd-sub snd-added" }, added(t)),
      h("button", { type: "button", class: "icon-btn snd-like", title: "Like", "aria-label": "Like", "aria-pressed": String(!!t.favourite), "data-like": t.path, onclick: () => favourite(t) }, icon("heart")),
      h("span", { class: "snd-sub snd-len" }, clock(t.duration)),
      iconButton("More", "ellipsis", (e) => songMenu(e.currentTarget, t, extra)));
    if (queue[index] && queue[index].path === t.path) line.classList.add("playing");
    return line;
  }
  const songs = (list, extra) => paged(h("div", { class: "snd-table" },
    h("div", { class: "snd-line snd-line-head" }, h("span", { class: "snd-num" }, "#"), h("span", {}, "Title"), h("span", { class: "snd-album" }, "Album"),
      h("span", { class: "snd-added" }, "Date added"), h("span", {}), h("span", { class: "snd-len" }, "Time"), h("span", {}))), list, (t, i) => songLine(t, i, list, extra));
  const playActions = (list, ...more) => h("div", { class: "snd-actions" },
    h("button", { type: "button", class: "snd-big-play", title: "Play", "aria-label": "Play", onclick: () => play(list, 0, false) }, icon("play")),
    iconButton("Shuffle play", "shuffle", () => play(list, Math.floor(Math.random() * list.length), true)), ...more);
  const hero = (pictureEl, kind, name, ...facts) => h("div", { class: "snd-head" }, pictureEl,
    h("div", {}, h("div", { class: "snd-kind" }, kind), name, h("div", { class: "snd-sub" }, ...facts)));
  const heartArt = () => h("span", { class: "snd-art snd-heart-art" }, icon("heart"));

  // ---------------------------------------------------------------- menus
  function closeMenu() { if (menu) { menu.remove(); menu = null; } }
  function openMenu(anchor, entries, host) {
    const again = menu && menu.anchor === anchor;
    closeMenu();
    if (again) return;
    menu = h("div", { class: "snd-menu", role: "menu" }, entries.map(([label, work]) =>
      h("button", { type: "button", role: "menuitem", onclick: (e) => { e.stopPropagation(); closeMenu(); work(); } }, label)));
    menu.anchor = anchor;
    (host || document.body).append(menu); // a menu over the film must be inside it to show in full screen
    const at = anchor.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(at.right - menu.offsetWidth, window.innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(at.bottom + 4, window.innerHeight - menu.offsetHeight - 8)) + "px";
  }
  document.addEventListener("pointerdown", (e) => { if (menu && !menu.contains(e.target) && !menu.anchor.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
  view.addEventListener("scroll", closeMenu);

  function songMenu(anchor, t, playlist) {
    const entries = [
      ["Play next", () => { if (!queue.length) play([t], 0); else { queue.splice(index + 1, 0, t); changed(); } }],
      ["Add to queue", () => { if (!queue.length) play([t], 0); else { queue.push(t); changed(); } }],
      [t.favourite ? "Remove from favourites" : "Add to favourites", () => favourite(t)],
      ["Add to playlist…", () => setTimeout(() => openMenu(anchor, playlistChoices(t)), 0)],
      ["Go to artist", () => { location.hash = link("artist", albumArtist(t)); }],
    ];
    if (playlist) entries.push(["Remove from this playlist", () => {
      const kept = playlist.tracks.slice();
      kept.splice(kept.indexOf(t.path), 1);
      savePlaylist(playlist, kept);
    }]);
    openMenu(anchor, entries);
  }
  function playlistChoices(t) {
    const made = lib.playlists.filter((p) => !p.rules);
    if (!made.length) return [["New playlist…", () => { location.hash = "#/new"; }]];
    return made.map((p) => [p.name, () => savePlaylist(p, [...p.tracks, t.path], "Added to " + p.name)]);
  }
  function savePlaylist(p, tracks, done) {
    return attempt(async () => {
      await send("/sound/data/playlists/" + encodeURIComponent(p.uid), { tracks });
      await load();
      if (done) toast(done);
      render();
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

  // ---------------------------------------------------------------- views
  const liked = () => lib.tracks.filter((t) => t.favourite);
  const byTitle = () => [...lib.tracks].sort((a, b) => title(a).localeCompare(title(b)));
  const artists = () => {
    const names = new Map();
    for (const a of albums(lib.tracks)) { if (!names.has(a.artist)) names.set(a.artist, []); names.get(a.artist).push(a); }
    return [...names];
  };
  const quick = (href, pictureEl, name) => h("a", { class: "snd-quick", href }, pictureEl, h("span", {}, name));
  const views = {
    home() {
      const tiles = [quick("#/liked", heartArt(), "Liked Songs"),
        ...lib.collections.filter((c) => c.key !== "favourites").map((c) => quick(link("collection", c.key), art(tracksOf(c.tracks)[0], 96), c.name)),
        ...lib.playlists.map((p) => quick(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name))].slice(0, 8);
      const list = byTitle();
      return [h("div", { class: "snd-quicks" }, tiles), h("h2", {}, "Songs"), playActions(list), songs(list)];
    },
    liked() {
      const list = liked();
      return [hero(heartArt(), "Playlist", h("h1", {}, "Liked Songs"), many(list.length, "song")),
        list.length ? playActions(list) : null, list.length ? songs(list) : empty("Songs you like show up here")];
    },
    library: () => [h("div", { class: "snd-chips" }, ["playlists", "albums", "artists"].map((tab) =>
      h("button", { type: "button", class: "snd-chip" + (tab === shelfTab ? " active" : ""), onclick: () => { shelfTab = tab; render(); } }, tab[0].toUpperCase() + tab.slice(1)))),
      h("div", { class: "snd-shelf-list" }, shelfEntries()), h("a", { class: "btn", href: "#/new" }, "New playlist")],
    new: () => [h("h2", {}, "New playlist"), document.getElementById("new-playlist").content.cloneNode(true)],
    album(artist, name) {
      const a = albums(lib.tracks).find((x) => x.artist === artist && x.name === name);
      if (!a) return [empty("That album is not in your music")];
      const year = (a.tracks[0].date || "").slice(0, 4);
      return [hero(art(a.tracks[0], 600), "Album", h("h1", {}, a.name), h("a", { href: link("artist", a.artist) }, a.artist),
        " · " + [year, many(a.tracks.length, "song"), clock(a.tracks.reduce((s, t) => s + t.duration, 0))].filter(Boolean).join(" · ")),
        playActions(a.tracks), songs(a.tracks)];
    },
    artist(name) {
      const list = albums(lib.tracks.filter((t) => albumArtist(t) === name));
      if (!list.length) return [empty("That artist is not in your music")];
      const every = list.flatMap((a) => a.tracks);
      return [hero(art(every[0], 600), "Artist", h("h1", {}, name), many(list.length, "album") + " · " + many(every.length, "song")),
        playActions(every), songs(every), h("h2", {}, "Albums"), h("div", { class: "snd-grid" }, list.map(albumTile))];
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
      const rename = () => {
        const form = document.getElementById("rename-playlist").content.firstElementChild.cloneNode(true);
        form.elements.name.value = p.name;
        form.addEventListener("submit", (e) => {
          e.preventDefault();
          attempt(async () => { await send("/sound/data/playlists/" + encodeURIComponent(uid), { name: form.elements.name.value }); await load(); render(); }, "The name could not be saved");
        });
        form.querySelector("[data-rename-cancel]").addEventListener("click", render);
        heading.replaceWith(form);
        form.elements.name.focus();
      };
      const remove = (anchor) => window.ccConfirmSheet({ anchor, message: "Delete the playlist " + p.name + "?", onConfirm: () => attempt(async () => {
        await send("/sound/data/playlists/" + encodeURIComponent(uid) + "/delete");
        await load();
        location.hash = "#/";
        toast("Playlist deleted", { actionLabel: "Undo", onAction: () => attempt(async () => { await send("/sound/data/playlists/" + encodeURIComponent(uid) + "/restore"); await load(); render(); }, "It could not be restored") });
      }, "The playlist could not be deleted") });
      const missing = p.tracks.length - list.length;
      const more = iconButton("Playlist options", "ellipsis", (e) => { const anchor = e.currentTarget; openMenu(anchor, [["Rename", rename], ["Delete", () => remove(anchor)]]); });
      return [hero(picture(p, list), "Playlist", heading, [many(list.length, "song"), p.rules ? "fills itself" : "", missing ? many(missing, "song") + " missing" : ""].filter(Boolean).join(" · ")),
        playActions(list, more), list.length ? songs(list, p.rules ? null : p) : empty("No songs yet. Add them from a song's menu.")];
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
  const entry = (href, pictureEl, name, sub) => h("a", { class: "snd-entry" + (location.hash === href ? " active" : ""), href }, pictureEl,
    h("span", { class: "snd-entry-text" }, h("span", {}, name), h("span", { class: "snd-sub" }, sub)));
  function shelfEntries() {
    if (shelfTab === "albums") return albums(lib.tracks).map((a) => entry(link("album", a.artist, a.name), art(a.tracks[0], 96), a.name, "Album · " + a.artist));
    if (shelfTab === "artists") return artists().map(([name, list]) => {
      const pictureEl = art(list[0].tracks[0], 96);
      pictureEl.classList.add("snd-circle");
      return entry(link("artist", name), pictureEl, name, "Artist");
    });
    return [entry("#/liked", heartArt(), "Liked Songs", many(liked().length, "song")),
      ...lib.playlists.map((p) => entry(link("playlist", p.uid), picture(p, tracksOf(p.tracks)), p.name, "Playlist · " + many(p.tracks.length, "song")))];
  }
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
    const top = view.dataset.route === location.hash ? view.scrollTop : 0;
    view.dataset.route = location.hash;
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === name));
    if (name !== "search") search.value = "";
    view.replaceChildren();
    paintShelf();
    if (!lib.tracks.length && !["films", "series", "show"].includes(name)) { view.append(empty("No music yet. Put files in the music folder, then scan in Settings, Library.")); return; }
    view.append(...views[name](...args).filter(Boolean));
    // Series and playlists put the picture, the name and the buttons side by side.
    const inline = ["series", "show", "playlist", "liked", "collection"].includes(name);
    view.classList.toggle("inline", inline);
    const head = inline && view.querySelector(".snd-head");
    if (head && head.nextElementSibling && head.nextElementSibling.classList.contains("snd-actions")) head.append(head.nextElementSibling);
    view.scrollTop = top;
    paintPressed();
    if (name === "lyrics") paintLyrics();
  }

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
    if (at) audio.addEventListener("loadedmetadata", () => { audio.currentTime = at; }, { once: true });
    if (autoplay) audio.play().catch(() => paint());
    if (window.MediaSession && navigator.mediaSession) {
      const t = queue[i];
      navigator.mediaSession.metadata = new MediaMetadata({ title: title(t), artist: t.artist, album: t.album, artwork: t.has_cover ? [{ src: cover(t, 512) }] : [] });
    }
    changed();
  }
  const next = (ended) => {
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
    const artist = t.artist || albumArtist(t);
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
    sub.textContent = artist;
    sub.href = link("artist", albumArtist(t));
    full.querySelector("[data-full-title]").textContent = title(t);
    full.querySelector("[data-full-sub]").textContent = artist;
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
    else if (what === "lyrics") { if (route().name === "lyrics") history.back(); else location.hash = "#/lyrics"; }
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
    if (!queue.length) { sideBody.append(empty("Nothing is playing")); return; }
    queue.forEach((t, i) => sideBody.append(h("div", { class: "snd-queued" + (i === index ? " playing" : "") }, art(t, 96),
      h("button", { type: "button", class: "snd-title", onclick: () => jump(i, 0, true) }, h("span", {}, title(t)), h("span", { class: "snd-sub" }, t.artist)),
      i === index ? h("span", {}) : iconButton("Remove from queue", "x", () => { queue.splice(i, 1); if (i < index) index--; changed(); }))));
  }

  const lyricBoxes = () => [...all("[data-page-lyrics]"), ...(full.hidden || !fullLyrics ? [] : [full.querySelector("[data-full-lyrics]")])];
  async function paintLyrics() {
    const t = queue[index];
    if (!t) { lyricBoxes().forEach((box) => box.replaceChildren(empty("Nothing is playing"))); return; }
    if (!lyrics || lyrics.path !== t.path) {
      lyrics = { path: t.path, lines: [], plain: "", loading: true };
      const mine = lyrics;
      lyricBoxes().forEach((box) => box.replaceChildren(empty("Looking for lyrics…")));
      try {
        const found = await (await fetch("/sound/data/lyrics/" + t.id)).json();
        mine.plain = found.plain || "";
        mine.lines = (found.synced || "").split("\n").flatMap((row) => {
          const text = row.replace(/\[[^\]]*\]/g, "").trim();
          return [...row.matchAll(/\[(\d+):(\d+(?:\.\d+)?)\]/g)].map((m) => ({ at: +m[1] * 60 + +m[2], text }));
        }).sort((a, b) => a.at - b.at);
      } catch (e) { /* shown as none */ }
      mine.loading = false;
      if (lyrics !== mine) return;
    }
    if (lyrics.loading) return;
    for (const box of lyricBoxes()) {
      box.scrollTop = 0;
      box.classList.toggle("synced", !!lyrics.lines.length);
      if (lyrics.lines.length) box.replaceChildren(...lyrics.lines.map((l) => h("button", { type: "button", onclick: () => { audio.currentTime = l.at; audio.play().catch(() => {}); } }, l.text || "♪")));
      else box.replaceChildren(lyrics.plain ? h("p", {}, lyrics.plain) : empty("No lyrics for this song"));
    }
    followLyrics(true);
  }
  // The sung line is marked and kept in the middle of its box.
  function followLyrics(again) {
    if (!lyrics || !lyrics.lines.length) return;
    let now = -1;
    while (now + 1 < lyrics.lines.length && lyrics.lines[now + 1].at <= audio.currentTime + 0.2) now++;
    for (const box of lyricBoxes()) {
      const rows = box.querySelectorAll("button");
      if (!rows.length || (again !== true && String(now) === box.dataset.now)) continue;
      box.dataset.now = String(now);
      rows.forEach((r, i) => { r.classList.toggle("now", i === now); r.classList.toggle("sung", i < now); });
      const row = rows[Math.max(now, 0)], scroller = box.matches("[data-page-lyrics]") ? view : box;
      const offset = row.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
      scroller.scrollTo({ top: scroller.scrollTop + offset - scroller.clientHeight / 2 + row.offsetHeight / 2, behavior: "smooth" });
    }
  }

  // Films and series (video.js) add their views to these.
  window.ccSound = { h, icon, iconButton, empty, toast, send, clock, many, slider, openMenu, closeMenu, views, render: () => render(), pauseMusic: () => audio.pause() };

  // ---------------------------------------------------------------- start
  view.addEventListener("submit", (e) => {
    const form = e.target.closest("[data-new-playlist]");
    if (!form) return;
    e.preventDefault();
    attempt(async () => {
      const made = await send("/sound/data/playlists", { name: form.elements.name.value });
      await load();
      location.hash = link("playlist", made.uid);
    }, "The playlist could not be made");
  });
  search.addEventListener("input", () => {
    const words = search.value.trim();
    if (!words) { history.replaceState(null, "", "#/search"); render(); return; }
    history.replaceState(null, "", link("search", words));
    render();
  });
  window.addEventListener("hashchange", () => { closeFull(); render(); if (route().name === "search") { search.value = route().args[0] || ""; search.focus(); } });
  search.addEventListener("focus", () => { if (route().name !== "search" && lib.tracks.length) { history.pushState(null, "", "#/search"); render(); } });

  view.append(empty("Loading your music…"));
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
