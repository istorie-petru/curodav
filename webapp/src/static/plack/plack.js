/* Curodav Plack in the browser: Home (what to go on with, then shelves), Search (your library and the lookup sources in one
   place, AniList-like), Tracking (the list by status) and Library (every cover), with an entry opening in the right panel
   (István 2026-12-13). Books open in the reader, films and episodes play here, full screen.
   Tracking is never finer than what the server holds: a book shows how far it was read, a film or series the episodes played
   from the server, everything else its status. Status and rating are the only things changed here.
   Data comes from /plack/data/…, covers from /plack/cover/…, videos from /plack/video/…. */
(function () {
  "use strict";
  const view = document.getElementById("view"), panel = document.getElementById("panel");
  const scrim = document.querySelector("[data-scrim]"), drawerButton = document.querySelector("[data-drawer]");
  const sideCollections = document.querySelector("[data-side-collections]");
  const field = document.querySelector("[data-search]"), filtersButton = document.querySelector("[data-plk-filters]");
  const form = filtersButton && filtersButton.closest(".header-bar").querySelector("[data-header-form]");
  const filtersPanel = filtersButton && filtersButton.closest(".header-bar").querySelector("[data-header-filters-panel]");
  const t = (s, v) => (window.t ? window.t(s, v) : s.replace(/%\((\w+)\)s/g, (_, k) => (v || {})[k]));
  const tn = (one, many, n) => (window.tn ? window.tn(one, many, n) : (n === 1 ? one : many).replace("%(num)s", n));
  const STATUSES = ["current", "planned", "finished", "paused", "dropped"];
  const NEUTRAL = { current: "In progress", planned: "Planned", finished: "Finished", paused: "On hold", dropped: "Dropped" };
  const HEADINGS = { current: "Watching and reading", planned: "To watch or read", finished: "Finished", paused: "On hold", dropped: "Dropped" };
  // The kinds the tabs offer, in this order, when the library holds any; Search asks the sources for these five.
  const KINDS = [["book", "Books"], ["manga", "Manga"], ["comic", "Comics"], ["tv", "Series"], ["anime", "Anime"], ["film", "Films"], ["game", "Games"]];
  const FIND_KINDS = [["book", "Books"], ["manga", "Manga"], ["anime", "Anime"], ["tv", "Series"], ["film", "Films"]];
  const ORDERS = [["recent", "Last opened"], ["added", "Newest added"], ["title", "Title"], ["author", "Author"], ["year", "Year"], ["rating", "Rating"], ["started", "Started"], ["finished", "Finished"]];
  // Tracking and Library show as a list, a table or a grid, picked in the header's View, sort and filter panel (István 2026-12-17).
  const LAYOUTS = [["list", "List"], ["table", "Table"], ["grid", "Grid"]];
  const SCREEN = new Set(["film", "tv", "anime"]);
  // The header's three views (István 2026-12-13): Books, Comics and Shows; none picked shows everything, games included.
  const VIEWS = { books: (type) => !["manga", "comic", "film", "tv", "anime", "game"].includes(type), comics: (type) => type === "manga" || type === "comic", shows: (type) => SCREEN.has(type) };
  const VIEW_FIND = { books: ["book"], comics: ["manga"], shows: ["anime", "tv", "film"] };
  const FKEY = "cc-plack-filters";

  let lib = { items: [], words: {}, scale: { top: 5, step: 1 } }, byUid = new Map(), loaded = false;
  let open = null; // {uid} or {found} in the panel
  let query = "", searchTimer = 0, turn = 0;
  const browseKept = new Map();
  let f = {};
  try { f = JSON.parse(sessionStorage.getItem(FKEY) || "{}") || {}; } catch (e) { f = {}; }

  // ---- small helpers ----
  const h = (tag, props, ...kids) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...kids.flat().filter((k) => k != null && k !== false));
    return el;
  };
  const icon = (name, cls) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon " + (cls || "icon-sm"));
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  };
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  const failed = () => CCUI.toast(t("That did not work. Please try again."), { variant: "error" });
  async function call(url, options) {
    const resp = await fetch(url, { headers: { Accept: "application/json", ...(options && options.body ? { "Content-Type": "application/json" } : {}) }, ...options });
    if (resp.redirected || resp.status === 401) { window.location.reload(); throw new Error("signed out"); }
    if (!resp.ok) throw new Error(String(resp.status));
    return resp.json();
  }
  const get = (url) => call(url);
  const send = (url, method, body) => call(url, { method, body: JSON.stringify(body || {}) });
  const route = () => {
    const [path, search = ""] = location.hash.replace(/^#\/?/, "").split("?");
    const parts = path.split("/").filter(Boolean).map((p) => { try { return decodeURIComponent(p); } catch (e) { return p; } });
    return { name: parts[0] || "home", arg: parts.slice(1).join("/"), params: Object.fromEntries(new URLSearchParams(search)) };
  };
  const clockTime = (s) => { s = Math.max(0, Math.floor(s || 0)); const hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60); return (hh ? hh + ":" + String(mm).padStart(2, "0") : mm) + ":" + String(s % 60).padStart(2, "0"); };
  const minutes = (s) => { const m = Math.round((s || 0) / 60); return m >= 60 ? t("%(h)s h %(m)s min", { h: Math.floor(m / 60), m: m % 60 }) : t("%(m)s min", { m }); };
  const day = (iso) => { const d = new Date(String(iso).slice(0, 10) + "T12:00:00"); return isNaN(d) ? iso : d.toLocaleDateString(window.ccLang ? window.ccLang() : undefined, { day: "numeric", month: "short", year: "numeric" }); };
  const word = (item, status) => ((lib.words[item.verb] || lib.words.read || {})[status]) || t(NEUTRAL[status] || "No status");
  const kindName = (key) => t((KINDS.find(([k]) => k === key) || [key, key])[1]);
  const number = (v) => (Math.round(v * 10) / 10).toString();
  const stars = (v) => {
    if (v == null || v === "") return "";
    const { top } = lib.scale;
    return top === 5 ? "★".repeat(Math.floor(v)) + (v % 1 ? "½" : "") : number(v) + " / " + top;
  };
  const rated = (item) => (item.score == null ? null : (item.score * lib.scale.top) / 100);

  // ---- loading ----
  async function load() {
    try {
      lib = await get("/plack/data/library");
    } catch (e) {
      if (!loaded) view.replaceChildren(CCUI.emptyState(t("The library could not be read. Please reload the page.")));
      return;
    }
    byUid = new Map(lib.items.map((i) => [i.uid, i]));
    loaded = true;
    paintCollections();
    render();
    if (open && open.uid) { if (byUid.has(open.uid)) drawItem(open.uid, false); else closePanel(); }
  }

  // ---- covers and cards ----
  function cover(item, size) {
    const box = h("span", { class: "plk-cover plk-tint-" + ((item.title || "").length % 4) });
    if (item.cover) {
      const img = h("img", { src: `/plack/cover/${encodeURIComponent(item.uid)}?size=${size || 360}&v=${encodeURIComponent(item.cover || item.updated_at || "")}`, alt: "", loading: "lazy", decoding: "async" });
      img.addEventListener("error", () => { img.remove(); box.append(h("span", { class: "plk-cover-title" }, item.title)); });
      box.append(img);
    } else box.append(h("span", { class: "plk-cover-title" }, item.title));
    return box;
  }
  function foundCover(found) {
    const box = h("span", { class: "plk-cover plk-tint-" + ((found.title || "").length % 4) });
    if (found.cover_url) {
      const img = h("img", { src: "/plack/data/found-cover?u=" + encodeURIComponent(found.cover_url), alt: "", loading: "lazy", decoding: "async" });
      img.addEventListener("error", () => { img.remove(); box.append(h("span", { class: "plk-cover-title" }, found.title)); });
      box.append(img);
    } else box.append(h("span", { class: "plk-cover-title" }, found.title));
    return box;
  }
  // How far, as the server knows it: a book's reading, a series' episodes played from the server.
  function progress(item) {
    if (item.read_fraction > 0 && item.readable) return { value: item.read_fraction, text: t("%(n)s% read", { n: Math.round(item.read_fraction * 100) }) };
    const s = item.screen;
    if (s && s.count > 1) return { value: s.watched / s.count, text: t("%(a)s of %(b)s watched", { a: s.watched, b: s.count }) };
    if (s && s.count === 1 && s.next && s.next.position > 0) return { value: s.next.duration ? s.next.position / s.next.duration : 0, text: t("Stopped at %(m)s", { m: clockTime(s.next.position) }) };
    return null;
  }
  function bar(value) {
    const fill = h("i");
    fill.style.width = Math.max(2, Math.min(100, value * 100)) + "%";
    return h("span", { class: "plk-bar", "aria-hidden": "true" }, fill);
  }
  function sub(item) {
    const p = progress(item);
    if (p) return p.text;
    return [kindName(item.type), item.year].filter(Boolean).join(" · ");
  }
  function card(item, opts) {
    const o = opts || {};
    const p = progress(item);
    const art = h("span", { class: "plk-card-art" }, cover(item), o.pill && item.status ? h("span", { class: "plk-pill" }, word(item, item.status)) : null, p ? bar(p.value) : null);
    return h("button", { type: "button", class: "plk-card", "data-uid": item.uid, draggable: "true", onclick: () => openItem(item.uid),
      ondragstart: (e) => { e.dataTransfer.setData("application/x-plack-entry", item.uid); e.dataTransfer.effectAllowed = "copy"; } },
      art, h("span", { class: "plk-card-title" }, item.title), h("span", { class: "plk-card-sub" }, o.sub ? o.sub(item) : sub(item)));
  }
  function foundCard(found, kind) {
    const owned = found.in_library && byUid.get(found.in_library);
    const add = owned ? null : h("span", { class: "plk-quick", role: "button", tabindex: "0", title: t("Add as planned"), "aria-label": t("Add %(t)s as planned", { t: found.title }),
      onclick: (e) => { e.stopPropagation(); addFound(found, kind, "planned"); },
      onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); addFound(found, kind, "planned"); } } }, icon("plus"));
    const art = h("span", { class: "plk-card-art" }, foundCover(found), owned && owned.status ? h("span", { class: "plk-pill" }, word(owned, owned.status)) : owned ? h("span", { class: "plk-pill" }, t("In your library")) : null, add);
    return h("button", { type: "button", class: "plk-card", onclick: () => (owned ? openItem(owned.uid) : openFound(found, kind)) },
      art, h("span", { class: "plk-card-title" }, found.title), h("span", { class: "plk-card-sub" }, [found.year, found.total ? (kind === "manga" ? t("%(n)s ch.", { n: found.total }) : kind === "book" ? "" : t("%(n)s ep.", { n: found.total })) : ""].filter(Boolean).join(" · ")));
  }
  const grid = (items, make) => h("div", { class: "plk-grid" }, items.map(make));
  const shelf = (title, items, more) => (items.length ? h("section", { class: "plk-shelf" },
    h("div", { class: "plk-sec" }, h("h2", {}, title), more ? h("a", { href: more }, t("See all")) : null),
    h("div", { class: "plk-row" }, items.map((i) => card(i)))) : null);
  const heading = (title, extra) => h("div", { class: "plk-head" }, h("h1", {}, title), extra || null);

  // ---- what an entry does ----
  function action(item) {
    if (item.readable) return { label: item.read_fraction > 0 ? t("Continue reading") : t("Read"), icon: "book-open", run: () => { location.href = `/plack/read/${encodeURIComponent(item.uid)}`; } };
    const s = item.screen;
    if (s && s.next) {
      const going = s.next.position > 0;
      const label = item.type === "film" || s.count === 1 ? (going ? t("Continue watching") : t("Play"))
        : (going ? t("Continue episode %(n)s", { n: s.next.episode || "" }) : t("Play episode %(n)s", { n: s.next.episode || "" }));
      return { label, icon: "play", run: () => play(s.next.id, item) };
    }
    if (s && s.count) return { label: t("Watch again"), icon: "play", run: () => openItem(item.uid) };
    return null;
  }

  // ---- the views and the order ----
  const ofKind = (items) => (VIEWS[f.view] ? items.filter((i) => VIEWS[f.view](i.type)) : items);
  const matches = (item, q) => !q || fold([item.title, item.authors.join(" "), item.series, item.year, item.tags.join(" ")].join(" ")).includes(fold(q));
  function order(items, how) {
    const by = {
      title: (a, b) => a.title.localeCompare(b.title),
      year: (a, b) => String(b.year).localeCompare(String(a.year)) || a.title.localeCompare(b.title),
      rating: (a, b) => (b.score ?? -1) - (a.score ?? -1),
      recent: (a, b) => String(b.read_at || (b.screen && b.screen.played_at) || "").localeCompare(String(a.read_at || (a.screen && a.screen.played_at) || "")),
      added: (a, b) => String(b.added_at).localeCompare(String(a.added_at)),
      author: (a, b) => String(a.authors[0] || "\uffff").localeCompare(String(b.authors[0] || "\uffff")) || a.title.localeCompare(b.title),
      started: (a, b) => String(b.started_on || "").localeCompare(String(a.started_on || "")),
      finished: (a, b) => String(b.finished_on || "").localeCompare(String(a.finished_on || "")),
    }[how] || ((a, b) => String(b.added_at).localeCompare(String(a.added_at)));
    return items.slice().sort(by);
  }

  // ---- Home ----
  function continuing(items) {
    const reading = items.filter((i) => i.readable && i.read_fraction > 0 && i.read_fraction < 0.995 && i.status !== "finished" && i.status !== "dropped").map((i) => [i.read_at || "", i]);
    const watching = items.filter((i) => i.screen && i.screen.next && i.screen.played_at && i.status !== "dropped").map((i) => [i.screen.played_at, i]);
    return reading.concat(watching).sort((a, b) => String(b[0]).localeCompare(String(a[0]))).map(([, i]) => i);
  }
  function continueCard(item) {
    const a = action(item), p = progress(item);
    const playBtn = a ? h("button", { type: "button", class: "plk-play", title: a.label, "aria-label": a.label + ": " + item.title, onclick: (e) => { e.stopPropagation(); a.run(); } }, icon(a.icon)) : null;
    let line = p ? p.text : sub(item);
    if (item.screen && item.screen.next && item.type !== "film" && item.screen.count > 1) line = t("S%(s)s · E%(e)s next", { s: item.screen.next.season || 1, e: item.screen.next.episode || "" });
    return h("div", { class: "plk-cont", role: "button", tabindex: "0", onclick: () => openItem(item.uid), onkeydown: (e) => { if (e.key === "Enter") openItem(item.uid); } },
      cover(item, 200), h("span", { class: "plk-cont-text" }, h("strong", {}, item.title), h("span", { class: "plk-card-sub" }, line), p ? bar(p.value) : null), playBtn);
  }
  function home() {
    const items = ofKind(lib.items);
    const parts = [];
    if (!lib.items.length) {
      parts.push(h("div", { class: "plk-empty" }, h("p", {}, t("Your library is empty.")), h("a", { class: "btn primary", href: "#/search" }, icon("search"), t("Find something to add"))));
      return parts;
    }
    const going = continuing(items).slice(0, 3);
    if (going.length) parts.push(h("div", { class: "plk-conts" }, going.map(continueCard)));
    const shown = new Set(going.map((i) => i.uid));
    const current = order(items.filter((i) => i.status === "current" && !shown.has(i.uid)), "recent");
    parts.push(shelf(t("In progress"), current.slice(0, 24), current.length > 8 ? "#/tracking?status=current" : null));
    const planned = order(items.filter((i) => i.status === "planned"), "added");
    parts.push(shelf(t("Plan to read or watch"), planned.slice(0, 24), planned.length > 8 ? "#/tracking?status=planned" : null));
    parts.push(shelf(t("Recently added"), order(items, "added").slice(0, 16), "#/library"));
    const counts = new Map();
    items.forEach((i) => i.tags.forEach((tg) => counts.set(tg, (counts.get(tg) || 0) + 1)));
    const words = [...counts].sort((a, b) => b[1] - a[1]).slice(0, 4);
    if (words.length) parts.push(h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("h2", {}, t("Browse by keyword"))),
      h("div", { class: "plk-words" }, words.map(([w, n], i) => h("a", { class: "plk-word plk-tint-" + i, href: "#/library?tag=" + encodeURIComponent(w) }, h("span", {}, w), h("small", {}, String(n)))))));
    const year = h("p", { class: "plk-year" });
    get("/plack/data/year").then((y) => {
      const bits = [];
      if (y.finished) bits.push(t("%(n)s finished", { n: y.finished }));
      if (y.seconds >= 60) bits.push(t("%(t)s read", { t: minutes(y.seconds) }));
      if (bits.length) year.textContent = t("This year: %(what)s", { what: bits.join(" · ") });
    }).catch(() => {});
    parts.push(year);
    return parts;
  }

  // ---- Search: your library and the sources ----
  // With no kind picked every kind in view is asked at once, a shelf each (István 2026-12-17). Before anything is typed the
  // server's kept starter shelves show at once, so Search is never empty; one kind picked browses that kind's lists.
  let starterKept = null;
  const starterShelves = () => (starterKept = starterKept || get("/plack/data/starter").catch(() => { starterKept = null; return { sections: [] }; }));
  const kindLabel = (k) => t((FIND_KINDS.find(([x]) => x === k) || [k, k])[1]);
  function foundShelf(title, sub, items, kind, more) {
    return h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("span", { class: "plk-sec-title" }, h("h2", {}, title), sub ? h("span", { class: "plk-card-sub" }, sub) : null),
      more ? h("a", { href: "#/search", onclick: (e) => { e.preventDefault(); more(); } }, t("See all")) : null),
    h("div", { class: "plk-row" }, items.map((x) => foundCard(x, x.type || kind))));
  }
  function search(r) {
    const kinds = findKinds(), kind = kinds.length === 1 ? kinds[0] : "";
    const q = query.trim();
    const box = h("div", { class: "plk-found" });
    const parts = [box];
    const mine = q ? ofKind(lib.items).filter((i) => matches(i, q)) : [];
    if (mine.length) box.append(h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("h2", {}, t("In your library")), h("span", { class: "plk-card-sub" }, String(mine.length))),
      grid(order(mine, "title").slice(0, 21), (i) => card(i, { pill: true }))));
    const out = h("div", { class: "plk-found-out" }, h("p", { class: "plk-note" }, t("Searching…")));
    box.append(out);
    const mark = ++turn;
    const unreachable = () => { if (mark === turn) out.replaceChildren(h("p", { class: "plk-note" }, t("The sources could not be reached. Try again in a moment."))); };
    if (q && kind) {
      get(`/plack/data/search?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}`).then((found) => {
        if (mark !== turn) return;
        out.replaceChildren(h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("h2", {}, t("Everywhere")), h("span", { class: "plk-card-sub" }, found.note || "")),
          found.items.length ? grid(found.items, (x) => foundCard(x, kind)) : h("p", { class: "plk-note" }, t("Nothing found."))));
      }).catch(unreachable);
    } else if (q) {
      get(`/plack/data/search?kind=${encodeURIComponent(kinds.join(","))}&q=${encodeURIComponent(q)}`).then((found) => {
        if (mark !== turn) return;
        const shelves = found.sections.map((s) => foundShelf(kindLabel(s.key), String(s.items.length), s.items, s.key, () => change({ find: s.key, genre: "", year: "" })));
        if (found.failed.length) shelves.push(h("p", { class: "plk-note" }, t("Not reached: %(what)s. Try again in a moment.", { what: found.failed.map(kindLabel).join(", ") })));
        out.replaceChildren(...(shelves.length ? shelves : [h("p", { class: "plk-note" }, t("Nothing found."))]));
      }).catch(unreachable);
    } else if (!kind) {
      starterShelves().then((found) => {
        if (mark !== turn) return;
        const shelves = found.sections.filter((s) => kinds.includes(s.key))
          .map((s) => foundShelf(kindLabel(s.key), t(s.list || ""), s.items, s.key, () => change({ find: s.key, genre: "", year: "" })));
        out.replaceChildren(...(shelves.length ? shelves : [h("p", { class: "plk-note" }, t(found.note || "Nothing to show."))]));
      });
    } else {
      const key = kind + "|" + (f.genre || "") + "|" + (f.year || "");
      const draw = (lists) => {
        if (mark !== turn) return;
        const sections = lists.sections.map((s) => foundShelf(t(s.title), "", s.items, kind));
        out.replaceChildren(...(sections.length ? sections : [h("p", { class: "plk-note" }, lists.note || t("Nothing to show."))]));
      };
      if (browseKept.has(key)) draw(browseKept.get(key));
      else {
        // The kept starter shelf of this kind shows while its lists come.
        if (!f.genre && !f.year) starterShelves().then((found) => {
          const s = found.sections.find((x) => x.key === kind);
          if (s && mark === turn && !browseKept.has(key)) out.replaceChildren(foundShelf(t(s.list || ""), "", s.items, kind), h("p", { class: "plk-note" }, t("Loading more…")));
        });
        const p = new URLSearchParams({ kind });
        if (f.genre && (kind === "anime" || kind === "manga")) p.set("genre", f.genre);
        if (f.year && (kind === "anime" || kind === "manga")) p.set("year", f.year);
        get("/plack/data/browse?" + p).then((lists) => { browseKept.set(key, lists); draw(lists); }).catch(unreachable);
      }
    }
    return parts;
  }
  // The kinds the sources are asked for: the one picked in Filters, else every kind of the view (none picked: all five).
  const inView = () => VIEW_FIND[f.view] || FIND_KINDS.map(([k]) => k);
  function findKinds() {
    const offered = inView();
    return offered.includes(f.find) ? [f.find] : offered;
  }
  async function addFound(found, kind, status) {
    try {
      const made = await send("/plack/data/add", "POST", { ...found, type: found.type || kind, status });
      CCUI.toast(t("Added %(t)s", { t: found.title }));
      browseKept.clear();
      starterKept = null;
      await load();
      openItem(made.uid);
    } catch (e) { failed(); }
  }

  // ---- Add (István 2026-12-17), as Sound's Add and built on dropping things in: the window opens on one big drop zone, and
  // dragging files over any Plack page shows where to drop them. Files are read first and go one page after another (Next,
  // Skip, Done; 1 entry = 1 file); the episodes of one show share a page and an entry. Left the file and the details, right
  // a search of the sources whose pick fills them. Books and comics keep their file; films and episodes go into Videos.
  // "Add without a file" tracks a work that has none. ----
  const ADD_KINDS = [["book", "Book"], ["manga", "Comic"], ["film", "Film"], ["tv", "Series"], ["anime", "Anime"]];
  const BOOK_KINDS = new Set(["book", "manga"]);
  const personName = (a) => (typeof a === "string" ? a : [a.given, a.family].filter(Boolean).join(" "));
  const SOURCE_KEEP = ["provider", "id", "cover_url", "summary", "publisher", "isbn", "total", "url", "subtitle"];
  let adding = null; // the open Add window: {choose(files)}
  function addWindow(startFiles) {
    let kind = ({ books: "book", comics: "manga", shows: "film" })[f.view] || "book", status = "planned", genres = [], hit = null, genresFromHit = false;
    let pages = [], at = 0, added = [], timer = 0, asked = 0, sending = false;
    const m = CCUI.modal.open({ title: t("Add to Plack"), className: "plk-add-window", onClose: () => { adding = null; if (!sending) [...waiting].forEach((x) => dropToken(x)); finish(); } });
    const heading = m.dialog.querySelector(".modal-header h1");
    // Left: the file, then the details.
    const fileBox = document.getElementById("plk-add-file").content.cloneNode(true).firstElementChild;
    const fileInput = fileBox.querySelector('input[type="file"]'), fileName = fileBox.querySelector("[data-upload-value]");
    const state = h("p", { class: "plk-card-sub plk-add-state", role: "status" });
    const field = (label, control) => h("label", { class: "field" }, h("span", {}, label), control);
    const text = (name, numeric) => h("input", { type: "text", name, autocomplete: "off", spellcheck: "false", inputmode: numeric ? "numeric" : null });
    const title = text("title"), authors = text("authors"), year = text("year", true);
    const pick = (label, paintText, entries) => {
      const value = h("span", {});
      const b = h("button", { type: "button", class: "btn plk-select", "aria-haspopup": "true", "aria-label": label, onclick: () => CCUI.menu.open({ anchor: b, ariaLabel: label, entries: entries() }) }, value, icon("chevron-down"));
      b.paint = () => { value.textContent = paintText(); };
      b.paint();
      return b;
    };
    const kindBtn = pick(t("Kind"), () => t(ADD_KINDS.find(([k]) => k === kind)[1]), () => ADD_KINDS.map(([k, n]) => ({ label: t(n), checked: k === kind, onSelect: () => setKind(k) })));
    const statusBtn = pick(t("Status"), () => t(NEUTRAL[status]), () => STATUSES.map((s) => ({ label: t(NEUTRAL[s]), checked: s === status, onSelect: () => { status = s; statusBtn.paint(); } })));
    const genreBtn = pick(t("Genres"), () => (genres.length ? genres.map((g) => t(g)).join(", ") : t("None")), () => (lib.genres || []).map((g) => ({ label: t(g), checked: genres.includes(g), onSelect: () => {
      genresFromHit = false;
      if (genres.includes(g)) genres = genres.filter((x) => x !== g);
      else if (genres.length >= 3) { CCUI.toast(t("An entry has at most three genres")); return; }
      else genres = [...genres, g];
      genreBtn.paint();
    } })));
    const fileField = h("div", { class: "plk-add-filebox" }, fileBox, state);
    const genreRow = field(t("Genres"), genreBtn);
    const more = h("button", { type: "button", class: "btn ghost btn-sm plk-add-more" }, icon("plus"), " " + t("Add a detail"));
    more.addEventListener("click", () => { genreRow.hidden = false; more.hidden = true; genreBtn.focus(); });
    const authorsRow = field(t("Authors"), authors);
    const details = h("div", { class: "plk-add-details" }, field(t("Kind"), kindBtn), field(t("Title"), title), authorsRow, field(t("Year"), year),
      field(t("Status"), statusBtn), genreRow, more);
    // Right: the sources, for the kind on the left.
    const query = h("input", { type: "search", autocomplete: "off", spellcheck: "false" });
    const results = h("div", { class: "plk-add-results", role: "list", "aria-live": "polite" });
    const find = h("div", { class: "plk-add-find" }, field(t("Search the sources"), h("span", { class: "search-field" }, icon("search"), query)), results);
    const skip = h("button", { type: "button", class: "btn ghost", hidden: true, onclick: () => { (pages[at] ? pages[at].tokens : []).forEach((x) => dropToken(x)); step(1); } }, t("Skip"));
    const go = h("button", { type: "button", class: "btn primary", disabled: true });
    // The window starts as one big drop zone (István 2026-12-17: Add is about dropping new things in); the details come
    // once files are in: books and comics, films and episodes (into Videos). "Add without a file" tracks a work without one.
    const drop = document.getElementById("plk-add-drop").content.cloneNode(true).firstElementChild;
    const dropInput = drop.querySelector('input[type="file"]');
    const dropPage = h("div", { class: "plk-add-drop" }, drop);
    const formPage = h("div", { class: "plk-add", hidden: true }, h("div", { class: "plk-add-inputs" }, fileField, details), find);
    const bare = h("button", { type: "button", class: "btn ghost", onclick: () => { fileField.hidden = true; toForm(); label(); title.focus(); } }, icon("plus"), " " + t("Add without a file"));
    m.body.append(dropPage, formPage);
    m.footer.append(bare, skip, h("span", { class: "spacer" }), go);
    const toForm = () => { dropPage.hidden = true; formPage.hidden = false; bare.hidden = true; go.hidden = false; };
    go.hidden = true;

    // Pages: one per file, except the episodes of one show, which share a page and an entry.
    const page = () => pages[at] || null;
    const ready = () => { go.disabled = sending || !title.value.trim(); };
    const paintGenres = () => { genreRow.hidden = !genres.length; more.hidden = !!genres.length; genreBtn.paint(); };
    function setKind(k) {
      kind = k;
      kindBtn.paint();
      authorsRow.hidden = !BOOK_KINDS.has(kind);  // films, series and anime have no authors here
      if (query.value.trim()) look();
    }
    function label() {
      const last = at >= pages.length - 1, p = page(), n = p ? p.files.length : 0;
      if (p && p.folder) {
        go.replaceChildren(icon(last ? "check" : "arrow-right"), " " + (last ? t("Done") : t("Next")));
        heading.textContent = p.into ? t("Chapters for %(title)s · %(n)s", { title: p.into.title, n }) : t("Add a manga · %(n)s chapters", { n });
        skip.hidden = pages.length < 2 || last;
        ready();
        return;
      }
      go.replaceChildren(icon(last ? "check" : "arrow-right"), " " + (n > 1 ? t(last ? "Add %(n)s episodes" : "Add %(n)s episodes, next", { n }) : last ? t("Done") : t("Next")));
      heading.textContent = n > 1 ? t("Add a series · %(n)s episodes", { n })
        : pages.length > 1 ? t("%(n)s of %(total)s", { n: at + 1, total: pages.length }) : t("Add to Plack");
      skip.hidden = pages.length < 2 || last;
      ready();
    }
    function clear() {
      hit = null; genres = []; genresFromHit = false; title.value = ""; authors.value = ""; year.value = "";
      paintGenres();
      results.replaceChildren();
    }
    function fill(found) {
      hit = found;
      title.value = found.title || title.value;
      const names = (found.authors || []).map(personName).filter(Boolean);
      if (names.length) authors.value = names.join(", ");
      if (found.year) year.value = String(found.year).slice(0, 4);
      // Genres from an earlier pick follow the new one; genres picked by hand stay.
      if (!genres.length || genresFromHit) { genres = (found.genres || []).filter((g) => (lib.genres || []).includes(g)).slice(0, 3); genresFromHit = true; paintGenres(); }
      results.querySelectorAll(".plk-add-hit").forEach((b) => b.classList.toggle("is-picked", b.ccHit === found));
      ready();
    }
    async function look() {
      const q = query.value.trim(), mark = ++asked;
      if (!q) { results.replaceChildren(); return; }
      results.replaceChildren(h("p", { class: "plk-note" }, t("Loading…")));
      try {
        const got = await get("/plack/data/search?" + new URLSearchParams({ kind, q }));
        if (mark !== asked) return;
        const items = (got.items || []).slice(0, 12);
        if (!items.length) { results.replaceChildren(h("p", { class: "plk-note" }, got.note ? t(got.note) : t("The sources know no such title"))); return; }
        results.replaceChildren(...items.map((r) => {
          const owned = r.in_library && byUid.get(r.in_library);
          const who = (r.authors || []).map(personName).filter(Boolean).slice(0, 2).join(", ");
          return Object.assign(h("button", { type: "button", class: "plk-add-hit", role: "listitem", onclick: () => fill(r) },
            foundCover(r), h("span", { class: "plk-add-hit-text" }, h("span", { class: "plk-add-hit-title" }, r.title),
              h("span", { class: "plk-card-sub" }, [who, r.year, owned ? t("In your library") : ""].filter(Boolean).join(" · ")))), { ccHit: r });
        }));
      } catch (e) { if (mark === asked) results.replaceChildren(h("p", { class: "plk-note" }, t("That did not work. Please try again."))); }
    }
    query.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); clearTimeout(timer); look(); } });
    query.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 500); });
    title.addEventListener("input", ready);
    // A page shows what its file says about itself; then the sources are asked by that title.
    function show() {
      clear();
      label();
      const p = page();
      if (!p) { title.focus(); return; }
      const got = p.read;
      if (fileName) setTimeout(() => { fileName.textContent = p.folder ? t("%(n)s chapters", { n: p.files.length }) : p.files.length > 1 ? t("%(n)s episodes", { n: p.files.length }) : p.files[0].name; });
      // Episodes of a show already in the library join its entry, anime or series: the window takes its kind and says so.
      const twin = got.kind === "tv" ? (lib.items || []).find((i) => (i.type === "tv" || i.type === "anime") && fold(i.title) === fold(got.title || "")) : null;
      setKind(twin ? twin.type : got.kind);
      if (twin) heading.textContent = t("Episodes for %(title)s · %(n)s", { title: twin.title, n: p.files.length });
      title.value = got.title || "";
      authors.value = (got.authors || []).join(", ");
      if (got.genres) { genres = got.genres.filter((g) => (lib.genres || []).includes(g)).slice(0, 3); genresFromHit = true; paintGenres(); }
      year.value = got.year || "";
      query.value = [got.title, (got.authors || [])[0]].filter(Boolean).join(" ");
      look();
      ready();
      title.focus();
    }
    function step(by) {
      at += by;
      if (at >= pages.length) { m.close(); return; }
      show();
    }
    // Every file is read first, so the episodes of one show can share a page (as Sound's songs of one album).
    async function choose(list) {
      const all = [...list].filter((x) => x.size || x.name);
      if (!all.length) return;
      const { mangas, rest: files } = mangaFolders(all);
      toForm();
      fileField.hidden = false;
      details.hidden = true;
      find.hidden = true;
      fileBox.hidden = false;
      const reads = [], mangaPages = [];
      for (const folder of mangas) {
        const p = await sendManga(folder);
        if (p) mangaPages.push(p);
      }
      for (let i = 0; i < files.length; i++) {
        state.textContent = files.length > 1 ? t("Reading %(n)s of %(total)s…", { n: i + 1, total: files.length }) : t("Reading %(name)s…", { name: files[i].name });
        const form = new FormData();
        form.append("file", files[i]);
        try {
          const resp = await fetch("/plack/data/incoming", { method: "POST", body: form, headers: { Accept: "application/json" } });
          if (resp.redirected || resp.status === 401) { window.location.reload(); return; }
          const got = await resp.json().catch(() => ({}));
          if (!resp.ok) throw new Error(got.detail ? t(String(got.detail)) : t("That did not work. Please try again."));
          waiting.add(got.token);
          reads.push({ file: files[i], read: got });
        } catch (e) { CCUI.toast(files[i].name + ": " + e.message, { variant: "error" }); }
      }
      state.textContent = "";
      if (!reads.length && !mangaPages.length) { m.close(); return; }
      const shows = new Map();
      pages = [...mangaPages];
      for (const r of reads) {
        if (r.read.kind === "tv") {
          const key = r.read.title.toLowerCase();
          if (shows.has(key)) { shows.get(key).files.push(r.file); shows.get(key).tokens.push(r.read.token); continue; }
          const p = { files: [r.file], tokens: [r.read.token], read: r.read };
          shows.set(key, p);
          pages.push(p);
        } else pages.push({ files: [r.file], tokens: [r.read.token], read: r.read });
      }
      at = 0;
      fileBox.hidden = reads.length + mangaPages.length > 1;
      details.hidden = false;
      find.hidden = false;
      show();
    }
    // One manga from a folder (István 2026-12-17): its chapter files, details.json and cover share one page and become one
    // entry; the server joins the chapters into one .cbz (1 entry = 1 file). A folder is a manga when it holds a
    // details.json, or two or more .cbz files; chapters in volume folders ("Volume 2/") belong to the folder above.
    // Loose chapter files, chosen or dropped without a folder, are one manga when two or more share a name apart from their
    // chapter number ("Frieren Chapter 1", "Frieren Chapter 2"); files named only by volume stay entries of their own.
    function mangaFolders(all) {
      const parts = (file) => String(file.ccPath || file.webkitRelativePath || "").replace(/^\/+/, "").split("/").slice(0, -1);
      const lower = (file) => file.name.toLowerCase();
      const isVolume = (name) => /^(?:volume|vol|tome|v)[\s._-]*\d{1,3}\b/i.test(name.replace(/\[[^\]]*\]/g, "").trim());
      const roots = new Map(); // folder path -> {chapters, details, cover}
      const at = (key) => { if (!roots.has(key)) roots.set(key, { key, chapters: [], details: null, cover: null }); return roots.get(key); };
      all.filter((file) => lower(file) === "details.json").forEach((file) => { at(parts(file).join("/")).details = file; });
      const homeOf = (file) => {
        const p = parts(file);
        for (let n = p.length; n >= 0; n--) if (roots.has(p.slice(0, n).join("/")) && roots.get(p.slice(0, n).join("/")).details) return p.slice(0, n);
        return p.length && isVolume(p[p.length - 1]) ? p.slice(0, -1) : p;
      };
      const comics = all.filter((file) => /\.cbz$/i.test(file.name));
      const count = new Map();
      comics.forEach((file) => { const k = homeOf(file).join("/"); count.set(k, (count.get(k) || 0) + 1); });
      const taken = new Set();
      comics.forEach((file) => {
        const home = homeOf(file), k = home.join("/");
        const known = roots.has(k) && roots.get(k).details;
        if (!known && (!k || count.get(k) < 2)) return; // a loose comic stays a comic of its own
        at(k).chapters.push({ file, folders: parts(file).slice(home.length) });
        taken.add(file);
      });
      all.filter((file) => /^cover\.(png|jpe?g|webp)$/i.test(file.name)).forEach((file) => {
        const k = parts(file).join("/");
        if (roots.has(k)) { roots.get(k).cover = file; taken.add(file); }
      });
      const CHAPTER = /(?:^|[^a-z])(?:chapter|chap|ch|c)[\s.#:_-]*\d{1,4}(?:\.\d{1,2})?(?!\d)/i;
      const series = new Map();
      comics.filter((file) => !taken.has(file) && CHAPTER.test(file.name.replace(/_/g, " "))).forEach((file) => {
        const plain = file.name.replace(/\.cbz$/i, "").replace(/_/g, " ").replace(/\[[^\]]*\]|\{[^}]*\}/g, " ");
        const stem = plain.split(CHAPTER)[0].replace(/(?:^|[^a-z])(?:volume|vol|tome|v)[\s.#:-]*\d{1,3}(?!\d)/gi, " ").replace(/[\s\-–_.,:]+$/, "").replace(/^[\s\-–_.,:]+/, "").trim();
        const k = fold(stem);
        if (!series.has(k)) series.set(k, { title: stem, files: [] });
        series.get(k).files.push(file);
      });
      for (const [k, group] of series) {
        if (group.files.length < 2) continue;
        const r = at("name:" + k);
        r.title = group.title;
        group.files.forEach((file) => { r.chapters.push({ file, folders: [] }); taken.add(file); });
      }
      const mangas = [...roots.values()].filter((r) => r.chapters.length);
      mangas.forEach((r) => { if (r.details) taken.add(r.details); });
      // details.json and cover images that belong to no manga are left out; everything else goes as before.
      const rest = all.filter((file) => !taken.has(file) && lower(file) !== "details.json" && !/^cover\.(png|jpe?g|webp)$/i.test(file.name));
      return { mangas, rest };
    }
    async function sendPart(file) {
      const form = new FormData();
      form.append("file", file);
      const resp = await fetch("/plack/data/incoming?part=1", { method: "POST", body: form, headers: { Accept: "application/json" } });
      if (resp.redirected || resp.status === 401) { window.location.reload(); throw new Error("signed out"); }
      const got = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(got.detail ? t(String(got.detail)) : t("That did not work. Please try again."));
      waiting.add(got.token);
      return got.token;
    }
    async function sendManga(r) {
      const name = r.title !== undefined ? r.title : r.key.split("/").filter(Boolean).pop() || "";
      let about = {};
      if (r.details) { try { about = JSON.parse(await r.details.text()) || {}; } catch (e) { about = {}; } }
      const read = { kind: "manga", year: "", title: String(about.title || name).trim(),
        authors: [...new Set([about.author, about.artist].flatMap((x) => String(x || "").split(/\s*[,;&]\s*/)).filter((x) => x && !/^(unknown|n\/a)$/i.test(x)))],
        genres: Array.isArray(about.genre) ? about.genre.map(String) : typeof about.genre === "string" ? about.genre.split(/\s*,\s*/) : [] };
      const tokens = [], chapters = [];
      try {
        for (let i = 0; i < r.chapters.length; i++) {
          state.textContent = t("Sending %(title)s: chapter %(n)s of %(total)s…", { title: read.title || name, n: i + 1, total: r.chapters.length });
          const token = await sendPart(r.chapters[i].file);
          tokens.push(token);
          chapters.push({ token, folders: r.chapters[i].folders });
        }
        const folder = { chapters };
        if (r.details) tokens.push(folder.details = await sendPart(r.details));
        if (r.cover) tokens.push(folder.cover = await sendPart(r.cover));
        // A manga of that title already joined from chapters takes the new ones into its file.
        const into = (lib.items || []).find((i) => i.type === "manga" && fold(i.title) === fold(read.title)) || null;
        if (into) folder.into = into.uid;
        return { files: r.chapters.map((c) => c.file), tokens, read, folder, into };
      } catch (e) {
        tokens.forEach((x) => dropToken(x));
        CCUI.toast((read.title || name) + ": " + e.message, { variant: "error" });
        return null;
      }
    }
    // Files waiting on the server (sent once when dropped); dropped there when skipped or the window closes.
    const waiting = new Set();
    const dropToken = (token) => { if (waiting.delete(token)) fetch("/plack/data/incoming/" + token + "/drop", { method: "POST" }).catch(() => {}); };
    async function upload(chosen, token, folder) {
      const resp = await fetch("/plack/data/new", { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ chosen, kind, status, token: token || "", folder: folder || null }) });
      if (resp.redirected || resp.status === 401) { window.location.reload(); throw new Error("signed out"); }
      const got = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(got.detail ? t(String(got.detail)) : t("That did not work. Please try again."));
      return got;
    }
    go.addEventListener("click", async () => {
      const name = title.value.trim();
      if (!name) { CCUI.toast(t("The entry needs a title")); return; }
      const chosen = { title: name, authors: BOOK_KINDS.has(kind) ? authors.value.split(",").map((x) => x.trim()).filter(Boolean) : [], year: year.value.trim(), genres: genres.length ? genres : (hit && hit.genres) || [] };
      if (hit) for (const k of SOURCE_KEEP) if (hit[k]) chosen[k] = hit[k];
      const p = page();
      sending = true; ready();
      try {
        if (p && p.folder) {
          state.textContent = t("Joining %(n)s chapters into one file…", { n: p.files.length });
          const got = await upload(chosen, "", p.folder);
          p.tokens.forEach((x) => waiting.delete(x));
          if (!added.includes(got.uid)) added.push(got.uid);
          if (p.into) CCUI.toast(t("%(n)s new chapters in %(title)s", { n: got.added, title: p.into.title }));
          if (got.placed) CCUI.toast(t("MangaDex placed %(n)s chapters in their volumes", { n: got.placed }), { level: "quiet" });
          state.textContent = "";
          if (at < pages.length - 1) step(1);
          else m.close();
          return;
        }
        const tokens = p ? p.tokens.filter((x) => waiting.has(x)) : [""];
        for (let i = 0; i < tokens.length; i++) {
          if (tokens.length > 1) state.textContent = t("Adding %(n)s of %(total)s…", { n: i + 1, total: tokens.length });
          const got = await upload(chosen, tokens[i]);
          waiting.delete(tokens[i]);
          if (!added.includes(got.uid)) added.push(got.uid);
        }
        state.textContent = "";
        if (at < pages.length - 1) step(1);
        else m.close();
      } catch (e) { state.textContent = ""; CCUI.toast(e.message, { variant: "error" }); }
      finally { sending = false; ready(); }
    });
    // Entries already added stay added when the window is closed half way through.
    async function finish() {
      if (!added.length) return;
      browseKept.clear();
      starterKept = null;
      await load();
      if (added.length > 1) CCUI.toast(t("Added %(n)s entries", { n: added.length }));
      else { CCUI.toast(t("Added to Plack")); openItem(added[0]); }
    }
    fileInput.addEventListener("change", () => choose(picked(fileInput)));
    // A dropped folder comes with where each file sat (ui/drop.js), which the input's own list forgets.
    const picked = (input) => { const kept = input.ccFiles; input.ccFiles = null; return kept && kept.length === input.files.length ? kept : input.files; };
    dropInput.addEventListener("change", () => choose(picked(dropInput)));
    adding = { choose };
    setKind(kind);
    paintGenres();
    if (startFiles && startFiles.length) choose(startFiles);
    else label();
  }
  const newCollection = document.querySelector("[data-plk-new-collection]");
  if (newCollection) newCollection.addEventListener("click", () => collectionWindow(null));
  const addButton = document.querySelector("[data-plk-add]");
  if (addButton) {
    addButton.addEventListener("click", () => addWindow());
    // Right of the views, as Sound's + sits right of its tabs.
    const views = document.querySelector(".plk-top .header-views");
    if (views && window.matchMedia("(min-width: 721px)").matches) views.after(addButton);
  }
  // Files dragged over any Plack page show Curodav's drop overlay (ui/fields.js); dropped, they open the Add window with
  // them, or join the one that is open. Another window open (a collection's) leaves the drop alone.
  CCUI.pageDrop({ title: t("Drop to add to Plack"), note: t("Books, comics, films and episodes"), folders: true,
    when: () => !!adding || !document.querySelector(".modal-overlay"),
    onFiles: (files) => { if (!files.length) return; if (adding) adding.choose(files); else addWindow(files); } });

  // ---- Tracking ----
  const ofGenre = (i) => !f.shelf_genre || (i.genres || []).includes(f.shelf_genre);
  const layoutOf = (page) => (LAYOUTS.some(([k]) => k === f["layout_" + page]) ? f["layout_" + page] : page === "library" || page === "collection" ? "grid" : "list");
  function tracking() {
    const only = STATUSES.includes(f.status) ? f.status : "";
    const items = ofKind(lib.items).filter((i) => i.status && (!only || i.status === only) && ofGenre(i) && matches(i, query));
    if (!items.length) return [CCUI.emptyState(query || only ? t("Nothing matches.") : t("Nothing tracked yet. Give an entry a status and it shows here."))];
    const how = f.order || "recent", layout = layoutOf("tracking");
    if (layout === "table") return [table(order(items, how))];
    if (layout === "grid") return [grid(order(items, how), (i) => card(i, { pill: true })), h("p", { class: "plk-count is-foot" }, tn("%(num)s entry", "%(num)s entries", items.length))];
    const list = h("div", { class: "plk-list", role: "list" });
    for (const s of STATUSES) {
      let some = order(items.filter((i) => i.status === s), how);
      if (!some.length) continue;
      const cut = !only && !query && s === "finished" && some.length > 10;
      if (!only) list.append(h("div", { class: "plk-list-head" }, h("span", {}, t(HEADINGS[s])), h("small", {}, String(some.length))));
      if (cut) some = some.slice(0, 10);
      some.forEach((i) => list.append(trackRow(i)));
      if (cut) list.append(h("button", { type: "button", class: "btn btn-ghost btn-sm plk-list-more", onclick: () => change({ status: "finished" }) }, t("See all finished")));
    }
    return [list];
  }
  const statusPill = (item) => h("button", { type: "button", class: "plk-status", "aria-haspopup": "menu", title: t("Change the status"),
    onclick: (e) => { e.stopPropagation(); statusMenu(e.currentTarget, item); } }, item.status ? word(item, item.status) : t("No status"), icon("chevron-down"));
  function trackRow(item) {
    const p = progress(item);
    return h("div", { class: "plk-line", role: "listitem", tabindex: "0", onclick: () => openItem(item.uid), onkeydown: (e) => { if (e.key === "Enter") openItem(item.uid); } },
      cover(item, 120),
      h("span", { class: "plk-line-text" }, h("strong", {}, item.title), h("span", { class: "plk-card-sub" }, [kindName(item.type), item.year, item.authors.slice(0, 2).join(", ")].filter(Boolean).join(" · "))),
      h("span", { class: "plk-line-rating" }, stars(rated(item))),
      h("span", { class: "plk-line-progress" }, p ? p.text : ""),
      statusPill(item));
  }
  // The compact view: one row per entry, a column per detail, the status changed in place.
  function table(items) {
    const cell = (...kids) => h("td", {}, ...kids);
    const body = h("tbody", {}, items.map((item) => {
      const p = progress(item);
      return h("tr", { tabindex: "0", onclick: () => openItem(item.uid), onkeydown: (e) => { if (e.key === "Enter") openItem(item.uid); } },
        h("td", { class: "plk-td-cover" }, cover(item, 80)), h("td", { class: "plk-td-title" }, item.title), cell(item.authors.slice(0, 2).join(", ")),
        cell(kindName(item.type)), cell(item.year || ""), h("td", { class: "plk-td-progress" }, p ? [bar(p.value), h("small", {}, p.text)] : ""),
        h("td", { class: "plk-line-rating" }, stars(rated(item))), cell(item.started_on ? day(item.started_on) : ""), cell(item.finished_on ? day(item.finished_on) : ""), cell(statusPill(item)));
    }));
    const head = h("thead", {}, h("tr", {}, ["", t("Title"), t("Author"), t("Kind"), t("Year"), t("Progress"), t("Rating"), t("Started"), t("Finished"), t("Status")].map((n) => h("th", {}, n))));
    return h("div", { class: "plk-table-box" }, h("table", { class: "plk-table" }, head, body), h("p", { class: "plk-count is-foot" }, tn("%(num)s entry", "%(num)s entries", items.length)));
  }

  // ---- Library and series ----
  function library(r) {
    let items = ofKind(lib.items).filter((i) => matches(i, query));
    if (r.params.tag) items = items.filter((i) => i.tags.includes(r.params.tag));
    if (f.status) items = items.filter((i) => (f.status === "none" ? !i.status : i.status === f.status));
    items = items.filter(ofGenre);
    items = order(items, f.order || "added");
    const head = r.params.tag ? heading(r.params.tag, h("a", { class: "btn btn-ghost btn-sm", href: "#/library" }, icon("x"), t("All entries"))) : null;
    if (!items.length) return [head, CCUI.emptyState(query || f.status || r.params.tag ? t("Nothing matches.") : t("Nothing here yet."))];
    const layout = layoutOf("library");
    if (layout === "table") return [head, table(items)];
    if (layout === "list") return [head, h("div", { class: "plk-list", role: "list" }, items.map(trackRow)), h("p", { class: "plk-count is-foot" }, tn("%(num)s entry", "%(num)s entries", items.length))];
    return [head, grid(items, (i) => card(i)),
      h("p", { class: "plk-count is-foot" }, tn("%(num)s entry", "%(num)s entries", items.length))];
  }
  // ---- Collections (István 2026-12-17): hand-picked in the order they were put there, or filled by rules each time ----
  const collections = () => lib.collections || [];
  const collectionIcon = (c) => c.icon || (c.rules ? "sparkles" : "layers");
  // A small icon picker for the collection window: well-fitting icons first, any Lucide icon by searching its name.
  const COLLECTION_ICONS = ["layers", "sparkles", "star", "heart", "bookmark", "book", "book-open", "library", "notebook-pen", "scroll", "feather",
    "film", "tv", "clapperboard", "popcorn", "drama", "ghost", "skull", "sword", "swords", "shield", "crown", "castle", "landmark", "flame",
    "moon", "sun", "snowflake", "leaf", "flower", "trees", "mountain", "globe", "compass", "map", "rocket", "orbit", "atom", "brain",
    "graduation-cap", "hourglass", "coffee", "cat", "dog", "music", "palette", "gem", "trophy", "zap", "baby", "plane", "train-front"];
  let allIcons = null;
  const iconNames = () => (allIcons || (allIcons = fetch("/static/icons/lucide-categories.json").then((r) => r.json())
    .then((d) => [...new Set(d.categories.flatMap((c) => c.icons))]).catch(() => [])));
  function iconPicker(current, chosen) {
    let value = current || "";
    const shown = h("span", { class: "plk-icon-value" });
    const paint = () => shown.replaceChildren(icon(value || "layers"), h("span", {}, value ? value.replace(/-/g, " ") : t("Default")));
    paint();
    const button = h("button", { type: "button", class: "btn plk-select", "aria-haspopup": "true", "aria-label": t("Icon") }, shown, icon("chevron-down"));
    let menu = null;
    const close = () => { if (menu) { menu.close(); menu = null; } };
    // Curodav's own floating menu (ui/menu.js): on the page's top, placed where it fits, closed by Esc or a click outside.
    button.addEventListener("click", () => {
      menu = CCUI.menu.open({ anchor: button, ariaLabel: t("Icon"), className: "plk-icon-menu", align: "left", render: (panel) => {
        const search = h("input", { type: "search", autocomplete: "off", spellcheck: "false", "aria-label": t("Search icons") });
        const grid = h("div", { class: "plk-icon-grid", role: "listbox", "aria-label": t("Icon") });
        const fill = (names) => grid.replaceChildren(...[["", "layers"], ...names.map((n) => [n, n])].slice(0, 120).map(([v, n]) =>
          h("button", { type: "button", class: "plk-icon-pick" + (v === value ? " is-on" : ""), role: "option", "aria-selected": v === value ? "true" : "false",
            title: v ? v.replace(/-/g, " ") : t("Default"), onclick: (e) => { e.stopPropagation(); value = v; paint(); chosen(v); close(); button.focus(); } }, icon(n))));
        fill(COLLECTION_ICONS);
        search.addEventListener("input", async () => {
          const q = search.value.trim().toLowerCase();
          if (!q) { fill(COLLECTION_ICONS); return; }
          const names = await iconNames();
          if (search.value.trim().toLowerCase() === q) fill(names.filter((n) => n.includes(q)));
        });
        panel.append(h("span", { class: "search-field" }, icon("search"), search), grid);
        setTimeout(() => search.focus({ preventScroll: true }));
      } });
    });
    return { el: button, value: () => value, close };
  }
  const ENTRY_DRAG = "application/x-plack-entry";
  function paintCollections() {
    sideCollections.replaceChildren(...collections().map((c) => {
      const a = h("a", { href: "#/collection/" + encodeURIComponent(c.uid), "data-nav": "collection:" + c.uid }, icon(collectionIcon(c)), h("span", {}, c.name));
      if (!c.rules) {  // an entry dragged onto a hand-picked one joins it
        a.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes(ENTRY_DRAG)) { e.preventDefault(); a.classList.add("is-drop"); } });
        a.addEventListener("dragleave", () => a.classList.remove("is-drop"));
        a.addEventListener("drop", (e) => {
          a.classList.remove("is-drop");
          const uid = e.dataTransfer.getData(ENTRY_DRAG);
          if (!uid) return;
          e.preventDefault();
          addToCollection(c, [uid]);
        });
      }
      return a;
    }));
  }
  async function addToCollection(c, uids) {
    try {
      const done = await send("/plack/data/collections/" + encodeURIComponent(c.uid) + "/add", "POST", { entries: uids });
      const one = byUid.get(uids[0]);
      CCUI.toast(done.added ? (uids.length === 1 && one ? t("%(t)s added to %(c)s", { t: one.title, c: c.name }) : t("Added to %(c)s", { c: c.name })) : t("Already in %(c)s", { c: c.name }), { level: "quiet" });
      await load();
    } catch (e) { failed(); }
  }
  async function removeFromCollection(c, item) {
    try {
      await send("/plack/data/collections/" + encodeURIComponent(c.uid) + "/remove", "POST", { entries: [item.uid] });
      CCUI.toast(t("%(t)s removed from %(c)s", { t: item.title, c: c.name }), { level: "quiet" });
      await load();
    } catch (e) { failed(); }
  }
  // The ⋯ menu's "Add to collection": the hand-picked ones, then a new one holding the entry.
  function collectionMenu(anchor, item) {
    const made = collections().filter((c) => !c.rules);
    const entries = made.map((c) => ({ label: c.name, icon: "layers", checked: c.entries.includes(item.uid), onSelect: () => (c.entries.includes(item.uid) ? removeFromCollection(c, item) : addToCollection(c, [item.uid])) }));
    if (entries.length) entries.push(null);
    entries.push({ label: t("New collection"), icon: "plus", onSelect: () => collectionWindow(null, [item.uid]) });
    CCUI.menu.open({ anchor, entries, ariaLabel: t("Add to collection") });
  }
  const COLLECTION_ORDERS = [["added", "Recently added"], ["recent", "Recently read or watched"], ["title", "Title"], ["year", "Year"], ["rating", "Rating"]];
  const COLLECTION_VIEWS = [["", "Everything"], ["books", "Books"], ["comics", "Comics"], ["shows", "Shows"]];
  // One window makes and changes every collection, as Sound's playlist window. With `entries`, the new one holds them.
  function collectionWindow(c, entries) {
    const rules = Object.assign({}, (c && c.rules) || {});
    let byRules = !!(c && c.rules), picture = null, dropPicture = false, sending = false, madeUid = "";
    const m = CCUI.modal.open({ title: c ? t("Edit collection") : t("New collection"), className: "plk-collection-window" });
    const field = (label, control) => h("label", { class: "field" }, h("span", {}, label), control);
    const text = (value, numeric) => { const x = h("input", { type: "text", autocomplete: "off", spellcheck: "false", inputmode: numeric ? "numeric" : null }); x.value = value == null ? "" : String(value); return x; };
    const pick = (label, paintText, list) => {
      const value = h("span", {});
      const b = h("button", { type: "button", class: "btn plk-select", "aria-haspopup": "true", "aria-label": label, onclick: () => CCUI.menu.open({ anchor: b, ariaLabel: label, entries: list() }) }, value, icon("chevron-down"));
      b.paint = () => { value.textContent = paintText(); };
      b.paint();
      return b;
    };
    const name = text(c ? c.name : ""), about = h("textarea", { rows: 2, maxlength: 2000 });
    about.value = (c && c.description) || "";
    let iconValue = (c && c.icon) || "";
    const iconPick = iconPicker(iconValue, (v) => { iconValue = v; });
    const pictureName = h("span", { class: "plk-card-sub" }, c && c.picture ? t("Current cover") : t("None"));
    const chooser = h("input", { type: "file", accept: "image/*", hidden: true });
    chooser.addEventListener("change", async () => {
      let file = chooser.files[0];
      chooser.value = "";
      if (!file) return;
      if (window.CCAvatarCropper) file = await window.CCAvatarCropper.crop(file, "square");
      if (!file) return;
      picture = file; dropPicture = false;
      pictureName.textContent = t("New cover");
      clearPicture.hidden = false;
    });
    const clearPicture = h("button", { type: "button", class: "btn ghost btn-sm", hidden: !(c && c.picture), onclick: () => { picture = null; dropPicture = true; pictureName.textContent = t("None"); clearPicture.hidden = true; } }, icon("x"));
    clearPicture.setAttribute("aria-label", t("Remove the cover"));
    clearPicture.title = t("Remove the cover");
    const pictureRow = h("div", { class: "field" }, h("span", {}, t("Cover")), h("div", { class: "plk-picture-row" },
      h("button", { type: "button", class: "btn plk-select", onclick: (e) => (window.CCPineartPick ? window.CCPineartPick.choose(chooser, e.currentTarget, { after: pictureRow.closest(".plk-two") || pictureRow }) : chooser.click()) },
        icon("image"), pictureName), clearPicture, chooser));
    const filling = h("input", { type: "checkbox", role: "switch" });
    filling.checked = byRules;
    const fillRow = h("label", { class: "plk-switch-row", hidden: !!(c || (entries && entries.length)) }, h("span", {}, t("Fill by rules")), h("span", { class: "switch" }, filling, h("span", { class: "slider" })));
    const viewBtn = pick(t("Kind"), () => t((COLLECTION_VIEWS.find(([k]) => k === (rules.view || "")) || COLLECTION_VIEWS[0])[1]),
      () => COLLECTION_VIEWS.map(([k, n]) => ({ label: t(n), checked: (rules.view || "") === k, onSelect: () => { rules.view = k; viewBtn.paint(); } })));
    const genreBtn = pick(t("Genre"), () => (rules.genre ? t(rules.genre) : t("Any")),
      () => [{ label: t("Any"), checked: !rules.genre, onSelect: () => { rules.genre = ""; genreBtn.paint(); } }, null, ...(lib.genres || []).map((g) => ({ label: t(g), checked: rules.genre === g, onSelect: () => { rules.genre = g; genreBtn.paint(); } }))]);
    const statusBtn = pick(t("Status"), () => (rules.status ? (rules.status === "none" ? t("No status") : t(NEUTRAL[rules.status])) : t("Any")),
      () => [{ label: t("Any"), checked: !rules.status, onSelect: () => { rules.status = ""; statusBtn.paint(); } }, null,
        ...STATUSES.map((s) => ({ label: t(NEUTRAL[s]), checked: rules.status === s, onSelect: () => { rules.status = s; statusBtn.paint(); } })),
        { label: t("No status"), checked: rules.status === "none", onSelect: () => { rules.status = "none"; statusBtn.paint(); } }]);
    const orderBtn = pick(t("Order"), () => t((COLLECTION_ORDERS.find(([k]) => k === (rules.order || "added")) || COLLECTION_ORDERS[0])[1]),
      () => COLLECTION_ORDERS.map(([k, n]) => ({ label: t(n), checked: (rules.order || "added") === k, onSelect: () => { rules.order = k; orderBtn.paint(); } })));
    const author = text(rules.author || ""), from = text(rules.year_from || "", true), to = text(rules.year_to || "", true), limit = text(rules.limit || "", true);
    const two = (a, b) => h("div", { class: "plk-two" }, a, b);
    const ruleBox = h("div", { class: "plk-collection-rules" }, two(field(t("Kind"), viewBtn), field(t("Genre"), genreBtn)),
      two(field(t("Status"), statusBtn), field(t("Author"), author)), two(field(t("From year"), from), field(t("To year"), to)),
      two(field(t("Order"), orderBtn), field(t("At most"), limit)));
    const show = () => { byRules = filling.checked; ruleBox.hidden = !byRules; };
    filling.addEventListener("change", show);
    show();
    const go = h("button", { type: "button", class: "btn primary" }, icon("check"), " " + (c ? t("Save") : t("Create")));
    about.rows = 2;
    m.body.append(h("div", { class: "plk-collection-fields" }, field(t("Name"), name), two(field(t("Icon"), iconPick.el), pictureRow), field(t("About"), about), fillRow, ruleBox));
    m.footer.append(h("span", { class: "spacer" }), go);
    const ruled = () => {
      const out = { order: rules.order || "added" };  // never empty: an empty rule set would make it hand-picked
      for (const k of ["view", "genre", "status"]) if (rules[k]) out[k] = rules[k];
      if (author.value.trim()) out.author = author.value.trim();
      for (const [k, x] of [["year_from", from], ["year_to", to], ["limit", limit]]) {
        const v = x.value.trim();
        if (v && !/^\d+$/.test(v)) throw new Error(t("Years and At most are whole numbers"));
        if (v) out[k] = Number(v);
      }
      return out;
    };
    go.addEventListener("click", async () => {
      if (sending) return;
      const body = { name: name.value.trim(), description: about.value, icon: iconValue };
      if (!body.name) { CCUI.toast(t("A collection needs a name"), { variant: "error" }); name.focus(); return; }
      try { if (byRules) body.rules = ruled(); else if (c && c.rules) body.rules = null; } catch (e) { CCUI.toast(e.message, { variant: "error" }); return; }
      if (!c && entries && entries.length) body.entries = entries;
      sending = true; go.disabled = true;
      try {
        // Made once: a retry after a failed cover upload changes the one already made instead of making another.
        if (!c && !madeUid) madeUid = (await send("/plack/data/collections", "POST", body)).uid;
        else await send("/plack/data/collections/" + encodeURIComponent(c ? c.uid : madeUid), "PUT", { name: body.name, description: body.description, icon: body.icon, ...("rules" in body ? { rules: body.rules } : {}) });
        const uid = c ? c.uid : madeUid;
        if (picture || dropPicture) {
          const form = new FormData();
          if (picture) form.append("file", picture, "picture.png");
          const resp = await fetch("/plack/data/collections/" + encodeURIComponent(uid) + "/picture", { method: "POST", body: form });
          if (!resp.ok) throw new Error(String(resp.status));
        }
        m.close();
        await load();
        if (entries && entries.length) CCUI.toast(t("Added to %(c)s", { c: body.name }), { level: "quiet" });
        else if (location.hash !== "#/collection/" + encodeURIComponent(uid)) location.hash = "#/collection/" + encodeURIComponent(uid);
      } catch (e) { failed(); sending = false; go.disabled = false; }
    });
    m.body.querySelectorAll('input[type="text"]').forEach((x) => x.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go.click(); } }));
    name.focus();
  }
  async function deleteCollection(c) {
    const ok = await CCUI.confirm(t("Delete the collection %(c)s? Its entries stay in your library.", { c: c.name }), { confirmLabel: t("Delete"), danger: true });
    if (!ok) return;
    try {
      await send("/plack/data/collections/" + encodeURIComponent(c.uid) + "/delete", "POST");
      CCUI.toast(t("%(c)s deleted", { c: c.name }), { level: "quiet" });
      location.hash = "#/library";
      await load();
    } catch (e) { failed(); }
  }
  // Its cover, else its icon on a soft tint (István 2026-12-17: an icon and a cover of its own).
  function collectionArt(c) {
    if (c.picture) return h("span", { class: "plk-coll-art has-cover" }, h("img", { src: c.picture, alt: "" }));
    return h("span", { class: "plk-coll-art" }, icon(collectionIcon(c)));
  }
  function collection(r) {
    const c = collections().find((x) => x.uid === r.arg);
    if (!c) return [CCUI.emptyState(t("This collection is not here any more."))];
    const all = c.entries.map((u) => byUid.get(u)).filter(Boolean);
    let items = all.filter((i) => matches(i, query));
    if (f.status) items = items.filter((i) => (f.status === "none" ? !i.status : i.status === f.status));
    if (f.collection_order) items = order(items, f.collection_order);
    const more = h("button", { type: "button", class: "icon-btn", title: t("More"), "aria-label": t("More"), onclick: (e) => CCUI.menu.open({ anchor: e.currentTarget, ariaLabel: t("More"), entries: [
      { label: t("Edit collection"), icon: "pencil", onSelect: () => collectionWindow(c) },
      null, { label: t("Delete collection"), icon: "trash-2", danger: true, onSelect: () => deleteCollection(c) }] }) }, icon("ellipsis"));
    const head = h("div", { class: "plk-coll-head" }, collectionArt(c),
      h("div", { class: "plk-coll-text" }, h("span", { class: "plk-coll-kind" }, c.rules ? t("Smart collection") : t("Collection")),
        h("div", { class: "plk-coll-title" }, h("h1", {}, c.name), more),
        h("span", { class: "plk-card-sub" }, [tn("%(num)s entry", "%(num)s entries", all.length), c.rules ? t("fills itself") : ""].filter(Boolean).join(" · ")),
        c.description ? h("p", { class: "plk-coll-about" }, c.description) : null));
    if (!items.length) return [head, CCUI.emptyState(query || f.status ? t("Nothing matches.") : c.rules ? t("No entry fits the rules yet.") : (window.matchMedia("(max-width: 720px)").matches ? t("Nothing here yet. Add entries from their ⋯ menu.") : t("Nothing here yet. Add entries from their ⋯ menu, or drag them onto the collection in the sidebar.")))];
    const layout = layoutOf("collection");
    if (layout === "table") return [head, table(items)];
    if (layout === "list") return [head, h("div", { class: "plk-list", role: "list" }, items.map(trackRow))];
    return [head, grid(items, (i) => card(i, { pill: true }))];
  }
  function series(r) {
    const items = lib.items.filter((i) => i.series === r.arg && matches(i, query))
      .sort((a, b) => (parseFloat(a.volume) || 0) - (parseFloat(b.volume) || 0) || a.title.localeCompare(b.title));
    return [heading(r.arg, h("span", { class: "plk-card-sub" }, tn("%(num)s volume", "%(num)s volumes", items.length))),
      grid(items, (i) => card(i, { sub: (x) => (progress(x) ? progress(x).text : x.volume ? t("Volume %(n)s", { n: x.volume }) : x.year) }))];
  }

  // ---- Authors and Genres: pages of their own, as Sound's Artists and Genres (István 2026-12-17) ----
  const initial = (name) => (name.trim()[0] || "?").toUpperCase();
  const tintOf = (name) => "plk-tint-" + ([...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 4);
  function counted(key) {
    const count = new Map();
    ofKind(lib.items).forEach((i) => (i[key] || []).forEach((n) => count.set(n, (count.get(n) || 0) + 1)));
    return [...count].filter(([n]) => !query || fold(n).includes(fold(query.trim()))).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }
  function authors() {
    const all = counted("authors");
    if (!all.length) return [CCUI.emptyState(query ? t("Nothing matches.") : t("No authors yet. They come with the entries you add."))];
    return [h("div", { class: "plk-people" }, all.map(([n, c]) => h("a", { class: "plk-person", href: "#/author/" + encodeURIComponent(n) },
      h("span", { class: "plk-avatar " + tintOf(n), "aria-hidden": "true" }, initial(n)), h("span", { class: "plk-person-name" }, n), h("small", {}, tn("%(num)s entry", "%(num)s entries", c)))))];
  }
  function author(r) {
    const name = r.arg;
    const mine = order(lib.items.filter((i) => i.authors.includes(name) && matches(i, query)), "year");
    const done = mine.filter((i) => i.status === "finished").length;
    const genres = counted("genres").length ? [...new Set(mine.flatMap((i) => i.genres || []))].slice(0, 4) : [];
    const head = h("div", { class: "plk-person-head" }, h("span", { class: "plk-avatar is-big " + tintOf(name), "aria-hidden": "true" }, initial(name)),
      h("div", {}, h("h1", {}, name), h("span", { class: "plk-card-sub" }, [tn("%(num)s in your library", "%(num)s in your library", mine.length), done ? t("%(n)s finished", { n: done }) : "", genres.join(", ")].filter(Boolean).join(" · "))));
    const parts = [head, h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("h2", {}, t("In your library"))), grid(mine, (i) => card(i, { pill: true })))];
    if (mine.some((i) => VIEWS.books(i.type))) {
      const out = h("section", { class: "plk-shelf" }, h("div", { class: "plk-sec" }, h("h2", {}, t("More by %(a)s", { a: name }))), h("p", { class: "plk-note" }, t("Searching…")));
      parts.push(out);
      const mark = ++turn;
      get("/plack/data/author?name=" + encodeURIComponent(name)).then((found) => {
        if (mark !== turn) return;
        const more = found.items.filter((x) => !x.in_library);
        out.replaceChildren(out.firstChild, more.length ? h("div", { class: "plk-row" }, more.map((x) => foundCard(x, "book"))) : h("p", { class: "plk-note" }, found.note ? t(found.note) : t("Nothing more found.")));
      }).catch(() => { if (mark === turn) out.replaceChildren(out.firstChild, h("p", { class: "plk-note" }, t("The sources could not be reached. Try again in a moment."))); });
    }
    return parts;
  }
  function genres() {
    const all = counted("genres");
    if (!all.length) return [CCUI.emptyState(query ? t("Nothing matches.") : t("No genres yet. Give an entry up to three in its details."))];
    return [h("div", { class: "plk-words" }, all.map(([g, c], n) => h("a", { class: "plk-word plk-tint-" + (n % 4), href: "#/genre/" + encodeURIComponent(g) }, h("span", {}, t(g)), h("small", {}, String(c)))))];
  }
  function genre(r) {
    const items = order(ofKind(lib.items).filter((i) => (i.genres || []).includes(r.arg) && matches(i, query)), f.order || "added");
    return [heading(t(r.arg), h("span", { class: "plk-card-sub" }, tn("%(num)s entry", "%(num)s entries", items.length))), grid(items, (i) => card(i, { pill: true }))];
  }

  // ---- Library care, as Sound's: lists to look through; what the sources find waits in Review; one Undo per run ----
  const CARE = [["review", "Review"], ["missing", "Missing details"], ["authors", "Authors"], ["duplicates", "Duplicates"], ["files", "Files"], ["history", "History"]];
  const careKept = new Map();
  async function careList(section, fresh) {
    if (fresh || !careKept.has(section)) careKept.set(section, (await get("/plack/care/" + section)).items);
    return careKept.get(section);
  }
  function care(r) {
    const section = CARE.some(([k]) => k === r.arg) ? r.arg : "review";
    const tabs = h("nav", { class: "segmented plk-care-tabs", "aria-label": t("Library care") });
    const body = h("div", { class: "plk-care-body" }, h("p", { class: "plk-note" }, t("Loading…")));
    const mark = ++turn;
    Promise.all(CARE.map(([k]) => careList(k, k === section).catch(() => []))).then((lists) => {
      if (mark !== turn) return;
      tabs.replaceChildren(...CARE.map(([k, n], i) => h("a", { class: "seg-btn" + (k === section ? " active" : ""), href: "#/care/" + k, "aria-current": k === section ? "page" : null },
        t(n), k !== "history" && lists[i].length ? h("small", {}, String(lists[i].length)) : null)));
      body.replaceChildren(...careSection(section, lists[CARE.findIndex(([k]) => k === section)]));
    }).catch(() => { if (mark === turn) body.replaceChildren(h("p", { class: "plk-note" }, t("That did not work. Please try again."))); });
    return [tabs, body];
  }
  const again = () => { careKept.clear(); load().then(render); };
  async function careDo(url, body, done) {
    try { const got = await send(url, "POST", body); if (done) done(got); again(); } catch (e) { failed(); }
  }
  let tickGroups = 0;
  function ticks(rows) {
    const picked = new Set();
    const group = String(++tickGroups), key = (x) => x.key || x.uid;  // a page can hold more than one ticked table (Files)
    const all = h("input", { type: "checkbox", "aria-label": t("Pick all"), onclick: (e) => { e.stopPropagation(); rows.forEach((x) => (e.target.checked ? picked.add(key(x)) : picked.delete(key(x)))); document.querySelectorAll(`[data-tick="${group}"]`).forEach((b) => { b.checked = e.target.checked; }); paint(); } });
    const bar = h("div", { class: "plk-care-bar", hidden: true });
    const paint = () => { bar.hidden = !picked.size; bar.firstChild && (bar.firstChild.textContent = t("%(n)s picked", { n: picked.size })); };
    const box = (uid) => h("input", { type: "checkbox", "data-tick": group, "aria-label": t("Pick"), onclick: (e) => { e.stopPropagation(); if (e.target.checked) picked.add(uid); else picked.delete(uid); paint(); } });
    return { picked, all, bar, box, paint };
  }
  // Files (plan step 9): books in Collections/Books with no entry, entries whose book is gone, folders not named after their details.
  function careFiles(items, none) {
    if (!items.length) return none(t("Every book has an entry, every entry's file is there, and every folder is named after its book."));
    const of = (k) => items.filter((x) => x.kind === k);
    const out = [];
    const table = (rows, heads, cells, tk) => h("div", { class: "plk-table-box" }, h("table", { class: "plk-table" },
      h("thead", {}, h("tr", {}, tk ? h("th", {}, tk.all) : null, ...heads.map((n) => h("th", {}, t(n))))),
      h("tbody", {}, rows.map((x) => h("tr", { tabindex: x.uid ? "0" : null, onclick: x.uid ? () => openItem(x.uid) : null }, tk ? h("td", {}, tk.box(x.key)) : null, ...cells(x).map((c, i) => h("td", { class: i ? null : "plk-td-title" }, c)))))));
    const fresh = of("new");
    if (fresh.length) out.push(h("h3", { class: "plk-sub-head" }, t("Books without an entry")),
      h("p", { class: "plk-note" }, t("Files in Collections/Books that Plack does not list yet.")),
      table(fresh, ["Title", "Author", "Folder"], (x) => [x.title, x.authors.join(", "), x.path]),
      h("div", { class: "plk-care-bar" }, h("span", {}, tn("%(num)s book", "%(num)s books", fresh.length)),
        h("button", { type: "button", class: "btn btn-sm primary", onclick: () => careDo("/plack/care/files/add", {}, () => CCUI.toast(t("Adding the books in the background, it can take a few minutes"))) }, icon("plus"), t("Add them"))));
    const moved = of("moved").map((x) => ({ ...x, key: x.book }));
    if (moved.length) {
      const tk = ticks(moved);
      tk.bar.append(h("span", {}), h("button", { type: "button", class: "btn btn-sm primary", onclick: () => careDo("/plack/care/files/tidy", { books: [...tk.picked] },
        (g) => CCUI.toast(tn("%(num)s folder renamed", "%(num)s folders renamed", g.moved), { actionLabel: g.change ? t("Undo") : undefined, onAction: g.change ? () => careDo("/plack/care/undo/" + g.change, {}) : undefined })) }, icon("folder-input"), t("Name after the details")));
      out.push(h("h3", { class: "plk-sub-head" }, t("Folders not named after their book")),
        h("p", { class: "plk-note" }, t("A folder you moved stays where you put it. Tick the ones to move to Author/Title; Undo is in History.")),
        table(moved, ["Title", "Folder now", "Details give"], (x) => [x.title, x.path, x.want], tk), tk.bar);
    }
    const gone = of("gone").map((x) => ({ ...x, key: x.edition }));
    if (gone.length) {
      const tk = ticks(gone);
      tk.bar.append(h("span", {}), h("button", { type: "button", class: "btn btn-sm", onclick: async () => {
        const ok = await CCUI.confirm(t("Keep these entries without a file? Their details, tracking and highlights stay; nothing on disk changes."), { confirmLabel: t("Keep without a file") });
        if (ok) careDo("/plack/care/files/forget", { editions: [...tk.picked] }, (g) => CCUI.toast(tn("%(num)s entry kept without a file", "%(num)s entries kept without a file", g.forgotten)));
      } }, icon("file-x"), t("Keep without a file")));
      out.push(h("h3", { class: "plk-sub-head" }, t("Entries whose file is gone")),
        h("p", { class: "plk-note" }, t("Put the file back in its folder, or keep the entry without one. Open an entry to delete it instead.")),
        table(gone, ["Title", "Author", "Folder"], (x) => [x.title, x.authors.join(", "), x.path || "—"], tk), tk.bar);
    }
    return out;
  }
  function careSection(section, items) {
    const none = (text) => [CCUI.emptyState(text)];
    if (section === "missing") {
      if (!items.length) return none(t("Every entry has an author, a year, a cover and genres."));
      const tk = ticks(items);
      tk.bar.append(h("span", {}), h("button", { type: "button", class: "btn btn-sm primary", onclick: () => careDo("/plack/care/find", { uids: [...tk.picked] }, (g) => {
        CCUI.toast(t("Looked up %(a)s, found details for %(b)s. They wait in Review.", { a: g.looked, b: g.found })); location.hash = "#/care/review"; }) }, icon("search"), t("Find details online")),
      h("button", { type: "button", class: "btn btn-sm", onclick: () => careDo("/plack/care/suggest-genres", { uids: [...tk.picked] }, (g) => {
        CCUI.toast(t("Genres suggested for %(n)s. They wait in Review.", { n: g.found })); location.hash = "#/care/review"; }) }, icon("tags"), t("Suggest genres")));
      const rows = items.map((x) => h("tr", { tabindex: "0", onclick: () => openItem(x.uid) }, h("td", {}, tk.box(x.uid)), h("td", { class: "plk-td-title" }, x.title),
        h("td", {}, x.authors.join(", ")), h("td", {}, kindName(x.type)), h("td", {}, x.year), h("td", {}, x.genres.map((g) => t(g)).join(", ")),
        h("td", {}, h("span", { class: "plk-lack" }, x.lacks.map((l) => t(l)).join(", ")))));
      return [h("p", { class: "plk-note" }, t("Tick entries and find their details online (25 at a time), or suggest genres from their keywords. Nothing is written until you approve it in Review.")),
        h("div", { class: "plk-table-box" }, h("table", { class: "plk-table" }, h("thead", {}, h("tr", {}, h("th", {}, tk.all), ...[t("Title"), t("Author"), t("Kind"), t("Year"), t("Genres"), t("Missing")].map((n) => h("th", {}, n)))), h("tbody", {}, rows))), tk.bar];
    }
    if (section === "review") {
      if (!items.length) return none(t("Nothing waits for review. Find details from Missing details."));
      const chosen = new Map(items.map((p) => [p.uid, new Set(Object.keys(p.fields))]));
      const show = (k, v) => (k === "cover_url" ? h("img", { class: "plk-review-cover", src: "/plack/data/found-cover?u=" + encodeURIComponent(v), alt: "" }) : Array.isArray(v) ? v.map((x) => (k === "genres" ? t(x) : x)).join(", ") : String(v).slice(0, 220));
      const label = { authors: "Authors", year: "Year", publisher: "Publisher", isbn: "ISBN", summary: "Description", genres: "Genres", cover_url: "Cover" };
      const cards = items.map((p) => h("div", { class: "plk-review" }, h("div", { class: "plk-review-head" }, h("button", { type: "button", class: "plk-review-title", onclick: () => openItem(p.uid) }, p.title),
        h("span", { class: "plk-card-sub" }, [p.source, p.match && p.match !== p.title ? "“" + p.match + "”" : ""].filter(Boolean).join(" · "))),
        Object.entries(p.fields).map(([k, v]) => h("label", { class: "plk-review-field" }, h("input", { type: "checkbox", checked: true, onchange: (e) => { if (e.target.checked) chosen.get(p.uid).add(k); else chosen.get(p.uid).delete(k); } }),
          h("span", { class: "plk-row-label" }, t(label[k] || k)), h("span", { class: "plk-review-value" }, show(k, v))))));
      const bar = h("div", { class: "plk-care-bar" }, h("span", {}, tn("%(num)s entry", "%(num)s entries", items.length)),
        h("button", { type: "button", class: "btn btn-sm primary", onclick: () => careDo("/plack/care/apply", { picks: items.map((p) => ({ uid: p.uid, fields: [...chosen.get(p.uid)] })) },
          (g) => CCUI.toast(tn("Details written to %(num)s entry", "Details written to %(num)s entries", g.applied), { actionLabel: g.change ? t("Undo") : undefined, onAction: g.change ? () => careDo("/plack/care/undo/" + g.change, {}) : undefined })) }, icon("check"), t("Apply the ticked")),
        h("button", { type: "button", class: "btn btn-sm", onclick: () => careDo("/plack/care/dismiss", { uids: items.map((p) => p.uid) }) }, t("Dismiss all")));
      return [h("div", { class: "plk-reviews" }, cards), bar];
    }
    if (section === "authors") {
      if (!items.length) return none(t("Every author is spelled one way."));
      return [h("p", { class: "plk-note" }, t("These names look like one author spelled more than one way. Pick the spelling to keep and merge; Undo is in History.")),
        h("div", { class: "plk-list" }, items.map((g) => {
          let keep = g.names[0].name;
          const name = "keep-" + Math.random().toString(36).slice(2);
          return h("div", { class: "plk-merge" }, g.names.map((n, i) => h("label", { class: "plk-merge-name" }, h("input", { type: "radio", name, checked: i === 0, onchange: () => { keep = n.name; } }), n.name, h("small", {}, tn("%(num)s entry", "%(num)s entries", n.entries)))),
            h("button", { type: "button", class: "btn btn-sm", onclick: () => careDo("/plack/care/merge-authors", { names: g.names.map((n) => n.name), into: keep },
              (got) => CCUI.toast(t("Merged into %(a)s", { a: keep }), { actionLabel: t("Undo"), onAction: () => careDo("/plack/care/undo/" + got.change, {}) })) }, t("Merge")));
        }))];
    }
    if (section === "duplicates") {
      if (!items.length) return none(t("No entries look doubled."));
      return [h("p", { class: "plk-note" }, t("Entries of one kind with the same title. Open one to keep its details, and delete the other from its ⋯ menu.")),
        h("div", { class: "plk-list" }, items.map((g) => h("div", { class: "plk-merge" }, g.entries.map((e) => h("button", { type: "button", class: "plk-dup", onclick: () => openItem(e.uid) },
          h("strong", {}, e.title), h("span", { class: "plk-card-sub" }, [kindName(e.type), e.year, e.authors.join(", "), e.status ? t(NEUTRAL[e.status] || e.status) : "", e.files ? tn("%(num)s file", "%(num)s files", e.files) : ""].filter(Boolean).join(" · ")))))))];
    }
    if (section === "files") return careFiles(items, none);
    if (!items.length) return none(t("Nothing changed here in the last week."));
    return [h("div", { class: "plk-list" }, items.map((c) => h("div", { class: "plk-hist" }, h("span", {}, h("strong", {}, c.summary), h("span", { class: "plk-card-sub" }, day(c.at) + (c.undone_at ? " · " + t("Undone") : ""))),
      !c.undone_at && !c.undoes ? h("button", { type: "button", class: "btn btn-sm", onclick: () => careDo("/plack/care/undo/" + c.uid, {}, () => CCUI.toast(t("Undone"))) }, icon("rotate-ccw"), t("Undo")) : null)))];
  }

  // ---- Plack's own settings (plan step 8), rows as in Curodav's Settings: the genre list, the rating scale, the lookup sources ----
  const badge = (name) => h("span", { class: "settings-row-badge", "aria-hidden": "true" }, icon(name));
  const setRow = (name, text, hint, ...controls) => h("div", { class: "settings-field-row" }, badge(name),
    h("span", { class: "settings-field-label" }, text, hint ? h("span", { class: "settings-field-hint" }, hint) : null), h("span", { class: "spacer" }), ...controls);
  const setLink = (name, text, hint, href, onclick) => h(href ? "a" : "button", { class: "settings-field-row settings-link-row", href, type: href ? null : "button", onclick },
    badge(name), h("span", { class: "settings-field-label" }, text, hint ? h("span", { class: "settings-field-hint" }, hint) : null), h("span", { class: "spacer" }), icon("chevron-right"));
  const setGroup = (title, ...rows) => [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, title)), h("div", { class: "card" }, ...rows)];
  async function saveSettings(body) {
    try { const got = await send("/plack/data/settings", "PUT", body); await load(); return got; } catch (e) { failed(); return null; }
  }
  function genreWindow(kept) {
    const m = CCUI.modal.open({ title: t("Genres"), className: "plk-genre-window" });
    const text = h("textarea", { rows: 14, spellcheck: "false", "aria-label": t("Genres, one per line") });
    text.value = kept.genres.join("\n");
    const names = () => text.value.split("\n").map((n) => n.trim()).filter(Boolean);
    const count = h("p", { class: "plk-note", role: "status" });
    const recount = () => { count.textContent = tn("%(num)s genre", "%(num)s genres", new Set(names()).size); };
    text.addEventListener("input", recount);
    recount();
    m.body.append(h("label", { class: "field" }, h("span", {}, t("Genres, one per line. An entry keeps a genre that leaves the list.")), text), count);
    const reset = h("button", { type: "button", class: "btn ghost", onclick: () => { text.value = kept.built_in.join("\n"); recount(); } }, t("Use the built-in list"));
    const done = h("button", { type: "button", class: "btn primary", onclick: async () => {
      if (!names().length) { CCUI.toast(t("Keep at least one genre")); return; }
      const got = await saveSettings({ genres: names() });
      if (!got) return;
      m.close();
      CCUI.toast(tn("%(num)s genre in the list", "%(num)s genres in the list", got.genres.length), { level: "quiet" });
      render();
    } }, icon("check"), " " + t("Done"));
    m.footer.append(reset, h("span", { class: "spacer" }), done);
    text.focus();
  }
  function settingsPage() {
    const body = h("div", { class: "plk-settings settings-stack" }, h("p", { class: "plk-note" }, t("Loading…")));
    const mark = ++turn;
    get("/plack/data/settings").then((kept) => {
      if (mark !== turn) return;
      const scaleName = (k) => t((kept.scales.find((x) => x.key === k) || kept.scales[0]).label);
      const scaleBtn = h("button", { type: "button", class: "btn plk-select", "aria-haspopup": "true", onclick: (e) => CCUI.menu.open({ anchor: e.currentTarget, ariaLabel: t("Rating scale"),
        entries: kept.scales.map((x) => ({ label: t(x.label), checked: x.key === kept.scale, onSelect: async () => { const got = await saveSettings({ scale: x.key }); if (got) { kept.scale = got.scale; scaleBtn.firstChild.textContent = scaleName(got.scale); } } })) }) },
        h("span", {}, scaleName(kept.scale)), icon("chevron-down"));
      const sourceRow = (x) => {
        const input = h("input", { type: "checkbox", role: "switch", "aria-label": x.name });
        input.checked = x.on;
        input.addEventListener("change", async () => { if (!(await saveSettings({ source: { key: x.key, on: input.checked } }))) input.checked = !input.checked; });
        return setRow("search", x.name, t(x.used_for) + (x.needs_key ? " · " + t("Needs a key, set in Curodav") : ""), h("span", { class: "switch" }, input, h("span", { class: "slider" })));
      };
      body.replaceChildren(
        ...setGroup(t("Library"),
          setLink("tags", t("Genres"), tn("%(num)s genre in the list entries pick from", "%(num)s genres in the list entries pick from", kept.genres.length), null, () => genreWindow(kept)),
          setRow("star", t("Rating scale"), t("How ratings are given and shown, in Plack and the Library"), scaleBtn),
          setLink("wand-sparkles", t("Library care"), t("Missing details, authors, duplicates, files"), "#/care")),
        ...setGroup(t("Find details"), ...kept.sources.map(sourceRow)),
        ...setGroup(t("More"),
          setLink("settings", t("Plack in Curodav's settings"), t("Address, keys for the sources, the reader, word look-ups, rating criteria"), "/settings/web-apps/plack"),
          setLink("palette", t("Theme and mode"), t("Set once in Curodav, the same in every app"), "/settings/appearance")));
    }).catch(() => { if (mark === turn) body.replaceChildren(h("p", { class: "plk-note" }, t("That did not work. Please try again."))); });
    return [heading(t("Settings")), body];
  }

  // ---- render ----
  function render() {
    if (!loaded) return;
    let r = route();
    // Home's "See all" links name a status: it becomes the Status filter, a pill like any other.
    if (r.name === "tracking" && STATUSES.includes(r.params.status)) {
      f.status = r.params.status;
      try { sessionStorage.setItem(FKEY, JSON.stringify(f)); } catch (e) { /* storage blocked */ }
      history.replaceState(null, "", "#/tracking");
      r = route();
    }
    document.querySelectorAll(".plk-nav a[data-nav], .plk-tabbar a[data-nav]").forEach((a) => {
      const on = a.dataset.nav === ({ author: "authors", genre: "genres" }[r.name] || r.name) || a.dataset.nav === r.name + ":" + r.arg;
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    const pages = { home, search, tracking, library, series, collection, authors, author, genres, genre, care, settings: settingsPage };
    const draw = pages[r.name] || home;
    document.querySelectorAll(".header-view[data-view]").forEach((a) => {
      const on = a.dataset.view === f.view;
      a.classList.toggle("active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    view.replaceChildren(...draw(r).filter(Boolean));
    paintFilters();
  }

  // ---- the right panel ----
  function openItem(uid) {
    open = { uid };
    drawItem(uid, true);
  }
  function showPanel() {
    panel.hidden = false;
    document.body.classList.add("plk-panel-open");
    drawer(false);
  }
  function closePanel() {
    open = null;
    panel.hidden = true;
    panel.replaceChildren();
    document.body.classList.remove("plk-panel-open");
  }
  function panelFrame(head, body, foot) {
    const close = h("button", { type: "button", class: "icon-btn plk-panel-close", title: t("Close"), "aria-label": t("Close"), onclick: closePanel }, icon("x"));
    panel.replaceChildren(h("div", { class: "plk-panel-head" }, head, close), h("div", { class: "plk-panel-body" }, body), h("div", { class: "plk-panel-foot" }, foot));
  }
  // ---- the item: Curodav's view rows (ui/inspector.js, István 2026-12-17) ----
  // A click edits a detail in place with Curodav's own parts (day picker, menus), the row says Saving and then shows a
  // tick, and only the page beside the panel is drawn again from memory: no reload, no jump, the panel stays as it is.
  const FIELDS = { title: "Title", authors: "Authors", year: "Year", series: "Series", volume: "Volume", publisher: "Publisher", isbn: "ISBN",
    genres: "Genres", keywords: "Keywords", summary: "Description", started_on: "Started", finished_on: "Finished" };
  const PATCH = ["title", "authors", "year", "genres", "series", "volume", "publisher", "isbn", "keywords", "started_on", "finished_on"];
  const filled = (v) => (Array.isArray(v) ? v.length > 0 : !!String(v || "").trim());
  // The item in memory takes what was saved, and the page beside the panel is drawn again where it was.
  function refresh(uid, after) {
    const item = byUid.get(uid);
    if (item && after) PATCH.forEach((k) => { if (k in after) item[k] = after[k]; });
    const scroller = document.scrollingElement, y = scroller.scrollTop;
    render();
    scroller.scrollTop = y;
  }
  async function saveDetail(uid, fields) {
    const after = await send("/plack/data/item/" + encodeURIComponent(uid) + "/details", "PUT", fields).catch(() => { throw new Error(t("That did not work. Please try again.")); });
    refresh(uid, after);
    return after;
  }
  async function track(item, body) {
    const got = await send("/plack/data/item/" + encodeURIComponent(item.uid) + "/track", "PUT", body).catch(() => { throw new Error(t("That did not work. Please try again.")); });
    if ("status" in body) item.status = body.status;
    if (got && got.rating) item.score = got.rating.overall == null ? null : (got.rating.overall * 100) / lib.scale.top;
    refresh(item.uid);
    return got;
  }
  function ratingChoices(scale) {
    const { top, step } = scale;
    const by = top > 10 ? top / 20 : step;
    const values = [];
    for (let v = top; v >= by - 1e-9; v -= by) values.push(Math.round(v * 100) / 100);
    const label = (v) => (top === 5 ? "★".repeat(Math.floor(v)) + (v % 1 ? "½" : "") + "  " + number(v) : number(v) + " / " + top);
    return values.map((v) => [v, label(v)]).concat([[0, t("Not rated")]]);
  }
  const chips = (list, cls, link) => h("span", { class: "plk-row-chips" }, list.map((w) => link
    ? h("a", { class: "plk-chip " + cls, href: link(w), onclick: (e) => e.stopPropagation() }, t(w)) : h("span", { class: "plk-chip" }, w)));
  function detailRow(uid, detail, k) {
    const base = { key: k, label: t(FIELDS[k]), value: detail[k], save: async (v) => { const after = await saveDetail(uid, { [k]: v ?? "" }); Object.assign(detail, after); return after[k]; } };
    if (k === "started_on" || k === "finished_on") return { ...base, edit: "date", empty: t("Add a date"), show: (v) => day(v) };
    if (k === "authors") return { ...base, edit: "text", split: ";", join: "; ", show: (v) => h("span", { class: "plk-row-links" }, v.map((n) => h("a", { href: "#/author/" + encodeURIComponent(n), onclick: (e) => e.stopPropagation() }, n))) };
    if (k === "keywords") return { ...base, edit: "text", split: ",", show: (v) => chips(v) };
    if (k === "genres") return { ...base, edit: "choices", max: 3, choices: () => (lib.genres || []).map((g) => [g, t(g)]), show: (v) => chips(v, "is-genre", (g) => "#/genre/" + encodeURIComponent(g)) };
    if (k === "series") return { ...base, edit: "text", show: (v) => h("a", { href: "#/series/" + encodeURIComponent(v), onclick: (e) => e.stopPropagation() }, v) };
    if (k === "summary") return { ...base, edit: "long", show: (v) => h("span", { class: "plk-summary" }, v) };
    if (k === "title") return { ...base, save: async (v) => { const saved = await base.save(v); panelHeading.textContent = saved; return saved; }, edit: "text" };
    return { ...base, edit: "text" };
  }
  let panelHeading = null;
  async function drawItem(uid, fresh) {
    const item = byUid.get(uid);
    if (!item) return;
    showPanel();
    const a = action(item);
    const byline = [item.type ? kindName(item.type) : "", item.year, item.authors.slice(0, 3).join(", ")].filter(Boolean).join(" · ");
    panelHeading = h("h2", {}, item.title);
    // The cover changes in place (plan step 7): a picture from this computer or Pineart, cropped 2:3; Remove brings the fetched one back.
    const coverBtn = h("button", { type: "button", class: "plk-cover-btn", title: t("Change the cover"), "aria-label": t("Change the cover"), onclick: (e) => coverMenu(e.currentTarget, item) }, cover(item, 200));
    const head = h("div", { class: "plk-panel-title" }, coverBtn, h("div", {}, panelHeading, h("span", { class: "plk-card-sub" }, byline)));
    const tracking = CCUI.inspector(), about = CCUI.inspector();
    const more = h("div", { class: "plk-more" });
    const menuBtn = h("button", { type: "button", class: "icon-btn", title: t("More"), "aria-label": t("More"), "aria-haspopup": "menu", onclick: (e) => moreMenu(e.currentTarget, item) }, icon("more"));
    const primary = a ? h("button", { type: "button", class: "btn primary", onclick: a.run }, icon(a.icon), a.label) : h("button", { type: "button", class: "btn primary", onclick: closePanel }, t("Done"));
    const aboutHead = h("div", { class: "plk-group-head", hidden: true }, t("About"));
    panelFrame(head, [h("div", { class: "plk-group-head" }, t("Tracking")), tracking.el, aboutHead, about.el, more], [menuBtn, h("span", { class: "spacer" }), primary]);
    if (fresh) panel.scrollTop = 0;
    let detail = null;
    tracking.add({ key: "status", label: t("Status"), value: item.status || "", empty: t("No status"), show: (s) => word(item, s), edit: "choice",
      choices: () => STATUSES.map((s) => [s, word(item, s)]).concat([["", t("No status")]]),
      save: async (s) => {
        await track(item, { status: s });
        // A status can fill in the dates (Started, Finished); the rows show what the server keeps.
        const now = await get("/plack/data/item/" + encodeURIComponent(uid)).catch(() => null);
        if (now && detail) ["started_on", "finished_on"].forEach((k) => { detail[k] = now[k]; item[k] = now[k]; tracking.set(k, now[k]); });
        return s;
      } });
    const p = progress(item);
    if (p) tracking.add({ key: "progress", label: item.readable ? t("Read") : t("Watched"), value: p.text, show: () => h("span", { class: "plk-row-progress" }, p.text, bar(p.value)) });
    try { detail = await get("/plack/data/item/" + encodeURIComponent(uid)); } catch (e) { return; }
    if (!open || open.uid !== uid) return;
    const rating = detail.rating;
    const rateRow = (name) => ({ key: "rating:" + name, label: name || t("Rating"), empty: name ? "—" : t("Not rated"), show: (v) => stars(v),
      value: name ? (rating.criteria.find((c) => c.name === name) || {}).value : rating.overall, edit: "choice", choices: () => ratingChoices(rating.scale),
      save: async (v) => { const got = await track(item, name ? { criteria: { [name]: v } } : { rating: v }); Object.assign(rating, got.rating || {}); return v ? v : null; } });
    tracking.add(rateRow(""));
    rating.criteria.forEach((c) => tracking.add(rateRow(c.name)));
    tracking.add(detailRow(uid, detail, "started_on"));
    tracking.add(detailRow(uid, detail, "finished_on"));
    const aboutKeys = ["title", "authors", "genres", "year", "series", "volume", "publisher", "isbn", "keywords", "summary"];
    aboutKeys.filter((k) => filled(detail[k]) || k === "title").forEach((k) => about.add(detailRow(uid, detail, k)));
    aboutHead.hidden = false;
    about.addDetail(aboutKeys.map((k) => ({ key: k, label: t(FIELDS[k]), add: () => detailRow(uid, detail, k) })));
    item.reference = detail.reference;
    item.own_cover = detail.own_cover;
    if (detail.videos.length > 1) {
      more.append(h("h3", { class: "plk-sub-head" }, t("Episodes")));
      detail.videos.forEach((v) => {
        const name = [v.season || v.episode ? `S${v.season || 1} · E${v.episode || "?"}` : "", v.title].filter(Boolean).join("  ");
        const state = v.watched ? t("Watched") : v.position > 0 ? t("Stopped at %(m)s", { m: clockTime(v.position) }) : v.duration ? minutes(v.duration) : "";
        more.append(h("button", { type: "button", class: "plk-ep" + (v.watched ? " is-watched" : ""), onclick: () => play(v.id, item) },
          icon(v.watched ? "check" : "play"), h("span", { class: "plk-ep-name" }, name), h("span", { class: "plk-card-sub" }, state)));
      });
    }
  }
  function openFound(found, kind) {
    open = { found };
    showPanel();
    let status = "planned";
    const verb = SCREEN.has(kind) ? "watch" : "read";
    const words = lib.words[verb] || {};
    const head = h("div", { class: "plk-panel-title" }, foundCover(found), h("div", {}, h("h2", {}, found.title),
      h("span", { class: "plk-card-sub" }, [t((FIND_KINDS.find(([k]) => k === kind) || ["", kind])[1]), found.year, (found.authors || []).slice(0, 2).join(", ") || found.publisher].filter(Boolean).join(" · "))));
    const rows = CCUI.inspector();
    rows.add({ key: "status", label: t("Status"), value: status, show: (s) => words[s] || t(NEUTRAL[s]), edit: "choice",
      choices: () => STATUSES.map((s) => [s, words[s] || t(NEUTRAL[s])]), quiet: true, save: async (s) => { status = s; return s; } });
    if (found.genres && found.genres.length) rows.add({ key: "genres", label: t("Genres"), value: found.genres.join(", ") });
    if (found.url) rows.add({ key: "source", label: t("Source"), value: (found.provider || "").replace(/^\w/, (c) => c.toUpperCase()) || t("Open"),
      show: (v) => h("a", { href: found.url, target: "_blank", rel: "noopener noreferrer" }, v, icon("external-link")) });
    const body = [rows.el,
      found.summary ? h("div", { class: "plk-more" }, h("p", { class: "plk-summary" }, found.summary)) : null,
      h("p", { class: "plk-note" }, t("It is added as a cited work, without a file. Upload a file in the Library to read it here."))];
    panelFrame(head, body, [h("span", { class: "spacer" }), h("button", { type: "button", class: "btn primary", onclick: () => addFound(found, kind, status) }, icon("plus"), t("Add"))]);
  }
  // The status pill on a table row: Curodav's menu; the panel, when it shows this item, follows.
  function statusMenu(anchor, item) {
    const set = (s) => track(item, { status: s }).then(() => { if (open && open.uid === item.uid) drawItem(item.uid, false); }, failed);
    CCUI.menu.open({ anchor, ariaLabel: t("Status"), entries: STATUSES.map((s) => ({ label: word(item, s), checked: item.status === s, onSelect: () => set(s) }))
      .concat([null, { label: t("No status"), checked: !item.status, onSelect: () => set("") }]) });
  }
  function moreMenu(anchor, item) {
    const entries = [{ label: t("Copy the reference"), icon: "copy", onSelect: async () => {
      try { await navigator.clipboard.writeText(item.reference || item.title); CCUI.toast(t("Reference copied")); } catch (e) { failed(); }
    } }];
    const going = (item.read_fraction > 0) || (item.screen && item.screen.next && item.screen.next.position > 0);
    entries.push({ label: t("Add to collection"), icon: "layers", onSelect: () => setTimeout(() => collectionMenu(anchor, item)) });
    entries.push({ label: t("Find details online"), icon: "search", onSelect: () => findOne(item) });
    const r = route(), here = r.name === "collection" && collections().find((c) => c.uid === r.arg && !c.rules && c.entries.includes(item.uid));
    if (here) entries.push({ label: t("Remove from %(c)s", { c: here.name }), icon: "x", onSelect: () => removeFromCollection(here, item) });
    if (going) entries.push(null, { label: t("Remove reading progress"), icon: "rotate-ccw", onSelect: () => forgetPlace(item) });
    entries.push(null, { label: t("Delete"), icon: "trash-2", danger: true, onSelect: () => deleteItem(item) });
    CCUI.menu.open({ anchor, entries, ariaLabel: t("More") });
  }
  let coverInput = null;
  function coverMenu(anchor, item) {
    if (!coverInput) {
      coverInput = h("input", { type: "file", accept: "image/*", hidden: true });
      document.body.append(coverInput);
      coverInput.addEventListener("change", async () => {
        let file = coverInput.files[0];
        const uid = coverInput.dataset.uid;
        coverInput.value = "";
        if (!file || !uid) return;
        if (window.CCAvatarCropper) file = await window.CCAvatarCropper.crop(file, "cover");
        if (!file) return;
        const form = new FormData();
        form.append("file", file);
        try {
          const resp = await fetch("/plack/data/item/" + encodeURIComponent(uid) + "/cover", { method: "POST", body: form, headers: { Accept: "application/json" } });
          if (!resp.ok) throw new Error(String(resp.status));
          CCUI.toast(t("Cover changed"), { level: "quiet" });
          await load();
        } catch (e) { failed(); }
      });
    }
    coverInput.dataset.uid = item.uid;
    const pick = (at) => (window.CCPineartPick ? window.CCPineartPick.choose(coverInput, at, { ownWindow: (el) => {
      const m = CCUI.modal.open({ title: t("From Pineart"), className: "plk-pineart-window" });
      m.body.append(el);
      return () => m.close();
    } }) : coverInput.click());
    if (!item.own_cover) { pick(anchor); return; }
    CCUI.menu.open({ anchor, ariaLabel: t("Cover"), entries: [
      { label: t("Change the cover"), icon: "image", onSelect: () => setTimeout(() => pick(anchor)) },
      { label: t("Remove your cover"), icon: "x", onSelect: async () => {
        try { await send("/plack/data/item/" + encodeURIComponent(item.uid) + "/cover/remove", "POST"); CCUI.toast(t("Your cover removed"), { level: "quiet" }); await load(); } catch (e) { failed(); }
      } }] });
  }
  async function findOne(item) {
    try {
      const got = await send("/plack/care/find", "POST", { uids: [item.uid] });
      careKept.clear();
      if (got.found) { CCUI.toast(t("Details found. Look them over in Review before they are written.")); location.hash = "#/care/review"; }
      else CCUI.toast(t("The sources found nothing sure for %(t)s.", { t: item.title }), { level: "quiet" });
    } catch (e) { failed(); }
  }
  async function forgetPlace(item) {
    try {
      await send("/plack/data/item/" + encodeURIComponent(item.uid) + "/forget-place", "POST");
      CCUI.toast(t("Progress removed from %(t)s", { t: item.title }), { level: "quiet" });
      await load();
    } catch (e) { failed(); }
  }
  async function deleteItem(item) {
    const withFile = item.files && item.files.length;
    const ok = await CCUI.confirm(withFile ? t("Delete %(t)s? Its files go to the bin, where you can put them back.", { t: item.title }) : t("Delete %(t)s?", { t: item.title }),
      { confirmLabel: t("Delete"), danger: true });
    if (!ok) return;
    try {
      await send("/plack/data/item/" + encodeURIComponent(item.uid) + "/delete", "POST");
      closePanel();
      CCUI.toast(t("%(t)s deleted", { t: item.title }));
      await load();
    } catch (e) { failed(); }
  }

  // ---- the player: films and episodes from the server, full screen ----
  let player = null;
  async function play(videoId, item) {
    let info;
    try { info = await get("/plack/video/" + videoId); } catch (e) { failed(); return; }
    const title = item.type === "film" || !info.episode ? item.title : `${item.title} · S${info.season || 1} E${info.episode}`;
    const stage = h("div", { class: "plk-player", role: "dialog", "aria-modal": "true", "aria-label": title });
    const video = h("video", { playsinline: true, preload: "metadata", crossorigin: "use-credentials" });
    const wait = h("div", { class: "plk-player-wait" }, t("Preparing this video for the browser. It is done once."));
    const btn = (what, name, label) => h("button", { type: "button", class: "icon-btn", "data-video": what, title: label, "aria-label": label }, ...(Array.isArray(name) ? name : [icon(name)]));
    const shows = (a, b) => [h("span", { "data-video-show": a }, icon(a === "paused" ? "play" : "volume-2")), h("span", { "data-video-show": b, hidden: true }, icon(b === "playing" ? "pause" : "volume-x"))];
    const subs = info.subtitles && info.subtitles.length ? h("button", { type: "button", class: "icon-btn", title: t("Subtitles"), "aria-label": t("Subtitles"), onclick: (e) => subMenu(e.currentTarget, video) }, icon("captions")) : null;
    const controls = h("div", { class: "plk-player-bar" },
      btn("toggle", shows("paused", "playing"), t("Play")), btn("back", "rotate-ccw", t("Back 10 seconds")), btn("forward", "rotate-cw", t("Forward 10 seconds")),
      h("span", { class: "plk-player-time", "data-video-time": true }, "0:00"),
      h("div", { class: "plk-player-seek", role: "slider", tabindex: "0", "aria-label": t("Position"), "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0", "data-video-seek": true }, h("span", { class: "plk-player-fill", "data-video-fill": true })),
      h("span", { class: "plk-player-time", "data-video-length": true }, "0:00"),
      btn("mute", shows("sound", "muted"), t("Mute")), subs, h("button", { type: "button", class: "btn btn-ghost btn-sm", "data-video": "speed", title: t("Speed"), "aria-label": t("Speed") }, "1×"),
      btn("full", "maximize-2", t("Full screen")));
    const top = h("div", { class: "plk-player-top" }, h("button", { type: "button", class: "icon-btn", title: t("Close"), "aria-label": t("Close"), onclick: () => stop() }, icon("x")), h("strong", {}, title));
    stage.append(video, wait, top, controls);
    document.body.append(stage);
    document.body.classList.add("plk-playing");
    let saved = 0, closed = false;
    const save = (force) => {
      if (!video.duration || (!force && Math.abs(video.currentTime - saved) < 10)) return;
      saved = video.currentTime;
      send(`/plack/video/${videoId}/place`, "PUT", { position: video.currentTime, duration: video.duration }).catch(() => {});
    };
    const tick = setInterval(() => { if (!video.paused) save(false); }, 15000);
    video.addEventListener("pause", () => save(true));
    video.addEventListener("ended", () => { save(true); setTimeout(() => stop(), 600); });
    const keys = (e) => { if (e.key === "Escape" && !document.fullscreenElement) stop(); };
    document.addEventListener("keydown", keys);
    async function stop() {
      if (closed) return;
      closed = true;
      clearInterval(tick);
      document.removeEventListener("keydown", keys);
      save(true);
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      video.pause();
      video.removeAttribute("src");
      video.load();
      stage.remove();
      document.body.classList.remove("plk-playing");
      player = null;
      setTimeout(load, 400);
    }
    player = { stop };
    let state = info.state;
    if (state !== "ready") {
      try { state = (await send(`/plack/video/${videoId}/prepare`, "POST")).state; } catch (e) { state = "failed"; }
      while (!closed && state === "running") {
        await new Promise((ok) => setTimeout(ok, 3000));
        try { state = (await get(`/plack/video/${videoId}`)).state; } catch (e) { state = "failed"; }
      }
      if (closed) return;
      if (state !== "ready") { wait.textContent = t("This video cannot be played in the browser: %(why)s", { why: state }); return; }
    }
    wait.remove();
    (info.subtitles || []).forEach((s) => video.append(h("track", { kind: "subtitles", label: s.label, src: `/plack/video/${videoId}/subtitles/${encodeURIComponent(s.id)}` })));
    video.src = `/plack/video/${videoId}/file`;
    CCUI.video(video, { controls, stage, keys: document, active: () => !closed, fullClass: "is-full" });
    video.addEventListener("loadedmetadata", () => {
      if (info.position > 10 && !info.watched && info.position < (video.duration || Infinity) - 30) video.currentTime = info.position;
      video.play().catch(() => {});
    }, { once: true });
  }
  function subMenu(anchor, video) {
    const tracks = [...video.textTracks];
    const on = tracks.find((tr) => tr.mode === "showing");
    CCUI.menu.open({ anchor, ariaLabel: t("Subtitles"), entries: [{ label: t("Off"), checked: !on, onSelect: () => tracks.forEach((tr) => { tr.mode = "disabled"; }) }, null]
      .concat(tracks.map((tr) => ({ label: tr.label, checked: tr === on, onSelect: () => tracks.forEach((x) => { x.mode = x === tr ? "showing" : "disabled"; }) }))) });
  }

  // ---- filters (the header's Filters button) and the search field ----
  function change(fields) {
    for (const [k, v] of Object.entries(fields)) { if (v === "" || v == null) delete f[k]; else f[k] = v; }
    try { sessionStorage.setItem(FKEY, JSON.stringify(f)); } catch (e) { /* storage blocked */ }
    render();
    if (filtersPanel && !filtersPanel.hidden) drawFilters();
  }
  const opt = (label, on, onClick) => h("button", { type: "button", class: "header-filter-opt", "aria-pressed": on ? "true" : "false", onclick: (e) => { e.stopPropagation(); onClick(); } }, label);
  const group = (label, ...options) => h("div", { class: "header-filters-group" }, h("div", { class: "header-filters-label" }, label), h("div", { class: "header-filters-options" }, ...options));
  function drawFilters() {
    const page = route().name, groups = [];
    if (page === "library" || page === "tracking") {
      groups.push(group(t("View"), ...LAYOUTS.map(([k, n]) => opt(t(n), layoutOf(page) === k, () => change({ ["layout_" + page]: k })))));
      groups.push(group(t("Sort"), ...ORDERS.map(([k, n]) => opt(t(n), (f.order || (page === "tracking" ? "recent" : "added")) === k, () => change({ order: k })))));
    }
    if (page === "collection") {
      const c = collections().find((x) => x.uid === route().arg);
      groups.push(group(t("View"), ...LAYOUTS.map(([k, n]) => opt(t(n), layoutOf(page) === k, () => change({ layout_collection: k })))));
      groups.push(group(t("Sort"), opt(c && c.rules ? t("By its rules") : t("Your order"), !f.collection_order, () => change({ collection_order: "" })),
        ...ORDERS.map(([k, n]) => opt(t(n), f.collection_order === k, () => change({ collection_order: k })))));
    }
    if (page === "library" || page === "series" || page === "tracking" || page === "collection") {
      groups.push(group(t("Status"), opt(t("Any"), !f.status, () => change({ status: "" })), ...STATUSES.map((s) => opt(t(NEUTRAL[s]), f.status === s, () => change({ status: s }))),
        page === "tracking" ? null : opt(t("No status"), f.status === "none", () => change({ status: "none" }))));
    }
    if (page === "library" || page === "tracking") {
      const have = counted("genres").map(([g]) => g);
      if (have.length) groups.push(group(t("Genre"), opt(t("Any"), !f.shelf_genre, () => change({ shelf_genre: "" })), ...have.map((g) => opt(t(g), f.shelf_genre === g, () => change({ shelf_genre: g })))));
    }
    if (page === "search") {
      const kinds = findKinds(), kind = kinds.length === 1 ? kinds[0] : "", offered = FIND_KINDS.filter(([k]) => inView().includes(k));
      if (offered.length > 1) groups.push(group(t("Look for"), opt(t("All"), !inView().includes(f.find), () => change({ find: "", genre: "", year: "" })),
        ...offered.map(([k, n]) => opt(t(n), f.find === k, () => change({ find: k, genre: "", year: "" })))));
      if (kind === "anime" || kind === "manga") {
        const genres = (browseKept.get(kind + "||") || {}).genres || ["Action", "Adventure", "Comedy", "Drama", "Fantasy", "Horror", "Mystery", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Thriller"];
        groups.push(group(t("Genre"), opt(t("Any"), !f.genre, () => change({ genre: "" })), ...genres.map((g) => opt(t(g), f.genre === g, () => change({ genre: g })))));
        const y = new Date().getFullYear();
        groups.push(group(t("Year"), opt(t("Any"), !f.year, () => change({ year: "" })), ...[y, y - 1, y - 2, y - 3, y - 4].map((v) => opt(String(v), String(f.year) === String(v), () => change({ year: String(v) })))));
      }
    }
    if (!groups.length) groups.push(h("p", { class: "header-filters-none" }, t("This page has no filters of its own.")));
    const foot = h("div", { class: "header-filters-foot" });
    if (activeChips().length) foot.append(h("button", { type: "button", class: "btn btn-ghost btn-sm btn-keep-label", onclick: (e) => { e.stopPropagation(); change({ view: "", find: "", status: "", order: "", genre: "", year: "", shelf_genre: "" }); } }, t("Clear all")));
    foot.append(h("span", { class: "spacer" }), h("button", { type: "button", class: "btn btn-sm primary btn-keep-label", "data-filters-done": "", onclick: (e) => { e.stopPropagation(); closeFilters(); } }, t("Done")));
    filtersPanel.replaceChildren(...groups, foot);
  }
  // Every filter on is a pill in the search field, the header's view (Books, Comics, Shows) first; none on: everything.
  const VIEW_NAMES = { books: "Books", comics: "Comics", shows: "Shows" };
  function activeChips() {
    const page = route().name, chips = [];
    if (VIEW_NAMES[f.view]) chips.push([t(VIEW_NAMES[f.view]), "view"]);
    if ((page === "library" || page === "series" || page === "collection" || (page === "tracking" && f.status !== "none")) && f.status) chips.push([f.status === "none" ? t("No status") : t(NEUTRAL[f.status]), "status"]);
    if ((page === "library" || page === "tracking") && f.shelf_genre) chips.push([t(f.shelf_genre), "shelf_genre"]);
    const kinds = findKinds(), kind = kinds.length === 1 ? kinds[0] : "";
    if (page === "search" && inView().length > 1 && inView().includes(f.find)) chips.push([kindLabel(f.find), "find"]);
    if (page === "search" && f.genre && ["anime", "manga"].includes(kind)) chips.push([t(f.genre), "genre"]);
    if (page === "search" && f.year && ["anime", "manga"].includes(kind)) chips.push([String(f.year), "year"]);
    return chips;
  }
  function paintFilters() {
    if (!form) return;
    form.querySelectorAll(".plk-field-chip").forEach((el) => el.remove());
    const at = field.closest(".search-field, .cc-search-field") || field;
    const chips = activeChips();
    chips.forEach(([label, key]) => at.before(h("button", { type: "button", class: "header-filter-chip plk-field-chip", title: t("Remove this filter"), onclick: (e) => { e.stopPropagation(); change(key === "view" || key === "find" ? { [key]: "", find: "", genre: "", year: "" } : { [key]: "" }); } }, label, icon("x"))));
    filtersButton.classList.toggle("is-on", chips.length > 0);
    let badge = filtersButton.querySelector("span");
    if (chips.length) { if (!badge) { badge = h("span", { class: "explorer-view-badge" }); filtersButton.append(badge); } badge.textContent = String(chips.length); } else if (badge) badge.remove();
    const page = route().name;
    field.setAttribute("aria-label", page === "search" ? t("Search your library and the sources") : page === "tracking" ? t("Search what you track") : t("Search your library"));
  }
  let filtersRelease = null;
  function closeFilters() {
    if (!filtersPanel || filtersPanel.hidden) return;
    if (filtersRelease) { filtersRelease(); filtersRelease = null; }
    filtersPanel.hidden = true;
    filtersButton.setAttribute("aria-expanded", "false");
  }
  function openFilters() {
    drawFilters();
    filtersPanel.style.width = Math.min(460, window.innerWidth - 16) + "px";
    filtersPanel.hidden = false;
    // Below its own button, or above it when there is more room (rule F15).
    CCUI.place(filtersPanel, { anchor: filtersButton, gap: 6 });
    filtersRelease = CCUI.floating.open(closeFilters, { panel: filtersPanel, anchor: filtersButton });
    filtersButton.setAttribute("aria-expanded", "true");
  }
  if (filtersButton) {
    filtersButton.setAttribute("aria-haspopup", "dialog");
    filtersButton.setAttribute("aria-label", t("View, sort and filter"));
    filtersButton.setAttribute("title", t("View, sort and filter"));
    filtersButton.setAttribute("aria-expanded", "false");
    filtersButton.addEventListener("click", (e) => { e.stopPropagation(); if (filtersPanel.hidden) openFilters(); else closeFilters(); });
    document.addEventListener("click", (e) => { if (!filtersPanel.hidden && !filtersPanel.contains(e.target) && !e.target.closest(".action-menu-panel, [role=menu]")) closeFilters(); });
    window.addEventListener("resize", closeFilters);
  }
  // A view applies on every page; picking the one that is on shows everything again.
  document.querySelectorAll(".header-view[data-view]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    change({ view: f.view === a.dataset.view ? "" : a.dataset.view, find: "", genre: "", year: "" });
  }));
  // Typing searches the list in view; on Home it goes to Search, which also asks the sources.
  if (field) {
    field.addEventListener("input", () => {
      query = field.value;
      const r = route();
      if (r.name === "home" && query.trim()) { location.hash = "#/search"; return; }
      clearTimeout(searchTimer);
      searchTimer = setTimeout(render, r.name === "search" ? 350 : 80);
    });
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); clearTimeout(searchTimer); render(); } });
  }

  // ---- the drawer on a phone ----
  function drawer(on) {
    document.body.classList.toggle("plk-drawer-open", on);
    scrim.hidden = !on;
    if (drawerButton) drawerButton.setAttribute("aria-expanded", String(on));
  }
  if (drawerButton) drawerButton.addEventListener("click", () => {
    if (window.matchMedia("(min-width:901px)").matches) {
      const flip = () => document.body.classList.toggle("plk-side-hidden");
      if (window.ccMotion) window.ccMotion.glide([view], flip); else flip();
      return;
    }
    drawer(!document.body.classList.contains("plk-drawer-open"));
  });
  scrim.addEventListener("click", () => drawer(false));
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || player || CCUI.menu.isOpen() || CCUI.modal.isOpen()) return;
    if (filtersPanel && !filtersPanel.hidden) { closeFilters(); filtersButton.focus(); return; }  // floating panels close on Esc (rules)
    if (document.body.classList.contains("plk-drawer-open")) drawer(false);
    else if (!panel.hidden) closePanel();
  });
  let shownPage = route().name;
  // Another page closes the inspector; a filter or an entry on the same page keeps it.
  window.addEventListener("hashchange", () => { closeFilters(); drawer(false); if (route().name !== shownPage && !panel.hidden) closePanel(); shownPage = route().name; if (!["search", "library", "tracking", "series", "collection", "authors", "genres", "care"].includes(route().name)) { query = ""; if (field) field.value = ""; } render(); view.scrollTop = 0; window.scrollTo(0, 0); });
  // Back from the reader: the place read may have moved on.
  window.addEventListener("pageshow", (e) => { if (e.persisted) load(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && loaded && !player) load(); });

  window.ccPlack = { h, icon, route, render, openItem, play };
  view.replaceChildren(h("p", { class: "plk-note" }, t("Loading your library…")));
  load();
})();
