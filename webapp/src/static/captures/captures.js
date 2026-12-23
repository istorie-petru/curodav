/* Curodav Captures in the browser: the timeline by day in justified rows with a scrubber that shows while scrolling, the sidebar (a
   drawer on a phone), places, real folders, videos and albums, a viewer with zoom, swipe and information, a select mode with a bar,
   and adding by drop or choosing, in chunks that carry on after a cut connection. Albums live in albums.js, the search box and the
   filter chips in search.js.
   Data comes through the API (captures/api.js); pictures and files from /api/v1/captures/…, opened by the media cookie. */
(function () {
  "use strict";
  const view = document.getElementById("view"), scrub = document.getElementById("scrub");
  const sideAlbums = document.querySelector("[data-side-albums]"), scrim = document.querySelector("[data-scrim]"), drawerButton = document.querySelector("[data-drawer]");
  const HEIGHTS = [96, 130, 180, 240, 320], SIZE_KEY = "cc-captures-size", CHUNK = 4 * 1024 * 1024, HASH_LIMIT = 500 * 1024 * 1024;
  let items = [], next = "", summary = { months: [], places: [] }, loading = false, viewer = null, turn = 0, album = null;
  let selecting = false, picking = null;
  const selected = new Set();
  let size = Math.max(0, Math.min(HEIGHTS.length - 1, Number(localStorage.getItem(SIZE_KEY) ?? 2)));

  const h = cd.h;
  const empty = (text) => cd("empty", { title: text, size: "compact" });
  // #/name/arg?filters: a folder's arg is a whole path; the timeline's filters are the part after "?".
  const route = () => {
    const [path, search = ""] = location.hash.replace(/^#\/?/, "").split("?");
    const parts = path.split("/").filter(Boolean).map((p) => { try { return decodeURIComponent(p); } catch (e) { return p; } });
    return { name: parts[0] || "all", arg: parts.slice(1).join("/"), params: Object.fromEntries(new URLSearchParams(search)) };
  };
  const TIMELINE = new Set(["all", "videos", "favourites", "place", "person"]);
  // The timeline's filters; Videos, Favourites and a place link are filters too, so the chips show them.
  function filters(r = route()) {
    if (!TIMELINE.has(r.name)) return {};
    const f = { ...r.params };
    if (r.name === "videos") f.kind = "video";
    if (r.name === "favourites") f.favourites = "1";
    if (r.name === "place") f.place = r.arg;
    if (r.name === "person") f.person = r.arg;
    return f;
  }
  function setFilters(f) {
    const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== "" && v != null)), keys = Array.from(p.keys());
    if (p.has("person")) {  // a person has a page of their own, with the other filters after it
      const id = p.get("person");
      p.delete("person");
      location.hash = "#/person/" + encodeURIComponent(id) + (Array.from(p.keys()).length ? "?" + p : "");
      return;
    }
    location.hash = keys.length === 1 && p.get("kind") === "video" ? "#/videos" : keys.length === 1 && p.get("favourites") ? "#/favourites" : "#/" + (keys.length ? "?" + p : "");
  }
  const folderHash = (path) => "#/folders" + (path ? "/" + path.split("/").map(encodeURIComponent).join("/") : "");
  const dayName = (day) => window.cd.dates.fmtLong(day, { weekday: true }); // the hub's dates, in the window's language
  const clock = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
  const bytes = (n) => (n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
  const many = (n, word) => window.tn("%(num)s " + word, "%(num)s " + word + "s", n);  // keys: "%(num)s song" and so on (i18n/ro/scripts.json)
  const failed = () => cd.toast("That did not work. Please try again.", { variant: "error" });
  const { api, read, change } = window.ccCapturesApi;
  // One item or a selection: `{favourite, archived, bin, restore}`. An item that is not there any more did not work.
  async function markItems(uids, fields) {
    const { changed } = await read(api.capturesChangeMany({ uids, ...fields }));
    if (!changed) throw new Error("nothing changed");
  }

  const Albums = window.ccCapturesAlbums, Dates = window.ccCapturesDates, People = window.ccCapturesPeople;
  const helpers = { h, failed, many, pickCover: (a) => pickCover(a), filters: () => filters(), setFilters,
    refresh: (uid, made) => { search.dropChoices(); if (made) location.hash = "#/album/" + encodeURIComponent(uid); else render(); } };
  const search = window.ccCapturesSearch.setup(helpers);

  function askPage(cursor, until) {
    const r = route(), p = { limit: 120, ...filters(r) };
    if (cursor) p.cursor = cursor;
    if (until) p.until = until;
    if (r.name === "archive" || r.name === "bin") p.state = r.name;
    if (r.name === "album") p.album = r.arg;
    if (r.name === "folders") p.inside = r.arg;
    return read(api.capturesTimeline(p));
  }

  // ---------------------------------------------------------------- justified rows
  const aspect = (item) => Math.max(0.5, Math.min(3, item.width && item.height ? item.width / item.height : 1.5));
  function tile(item) {
    const button = h("button", { type: "button", class: "cap-tile", "data-uid": item.uid, "aria-label": (item.kind === "video" ? "Video" : "Picture") + " from " + dayName(item.taken_day) },
      h("img", { src: "/api/v1/captures/" + item.uid + "/rendition?w=480", loading: "lazy", alt: "" }),
      item.kind === "video" ? h("span", { class: "cap-time" }, cd.icon("play"), clock(item.duration)) : null,
      item.favourite ? h("span", { class: "cap-fav" }, cd.icon("heart")) : null,
      item.theirs ? h("span", { class: "cap-theirs", title: window.t("From %(name)s", { name: item.by }) }, cd.icon("users")) : null);
    button.addEventListener("click", (e) => {
      if (picking) { picking(item.uid); return; }
      if (selecting) { pick(item.uid, e.shiftKey); return; }
      open(items.findIndex((i) => i.uid === item.uid));
    });
    if (selected.has(item.uid)) button.classList.add("is-selected");
    return button;
  }
  // Rows fill the width exactly: pictures are added until the row reaches the page's width at the chosen height, and the row is then
  // scaled to it. Widths are whole pixels and the last picture takes what is left, so a full row ends on the right edge. A day's last
  // row keeps the chosen height and sits on the left, unless it is nearly full (STRETCH), when it fills the width too.
  const GAP = 4, STRETCH = 0.7;
  function justify(box, list) {
    const width = Math.floor(box.getBoundingClientRect().width || view.clientWidth), target = window.innerWidth <= 640 ? HEIGHTS[size] * 0.7 : HEIGHTS[size];
    if (!width) return;
    const tiles = Array.from(box.children);
    let row = [], sum = 0;
    const place = (fill) => {
      const room = width - GAP * (row.length - 1), height = fill ? room / sum : target;
      let used = 0;
      row.forEach(([el, a], i) => {
        const w = fill && i === row.length - 1 ? room - used : Math.floor(a * height);
        used += w;
        el.style.width = w + "px";
        el.style.height = Math.round(height) + "px";
      });
      row = []; sum = 0;
    };
    tiles.forEach((el, i) => {
      const a = aspect(list[i]);
      row.push([el, a]); sum += a;
      if (sum * target + GAP * (row.length - 1) >= width) place(true);
    });
    if (row.length) place(sum * target + GAP * (row.length - 1) >= width * STRETCH);
  }
  const dayItems = (section) => Array.from(section.querySelectorAll(".cap-tile")).map((el) => items.find((i) => i.uid === el.dataset.uid));
  const layout = () => view.querySelectorAll(".cap-day").forEach((s) => justify(s.querySelector(".cap-grid"), dayItems(s)));

  function draw(list) {
    items.push(...list);
    const touched = new Set();
    for (const item of list) {
      let day = view.querySelector('[data-day="' + item.taken_day + '"]');
      if (!day) {
        day = h("section", { class: "cap-day", "data-day": item.taken_day }, h("h2", {}, dayName(item.taken_day), h("small", {})), h("div", { class: "cap-grid" }));
        view.append(day);
      }
      day.querySelector(".cap-grid").append(tile(item));
      touched.add(day);
    }
    placeScrubber();
    touched.forEach((day) => {
      day.querySelector("h2 small").textContent = many(day.querySelectorAll(".cap-tile").length, "item");
      justify(day.querySelector(".cap-grid"), dayItems(day));
    });
  }

  async function more(mine) {
    if (loading || !next) return;
    loading = true;
    try {
      const got = await askPage(next);
      if (mine !== turn) return;
      next = got.next;
      draw(got.items);
    } finally { loading = false; }
  }

  const EMPTY = { all: "No pictures yet", archive: "The archive is empty", bin: "The bin is empty", album: "Nothing in this album yet" };
  const TITLES = { archive: "Archive", bin: "Bin" };

  async function render() {
    const mine = ++turn, r = route();
    if (r.name === "place") { setFilters(filters(r)); return; }
    document.querySelectorAll("[data-tab]").forEach((a) => {
      if (a.dataset.tab === r.name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    drawer(false);
    items = []; next = ""; loading = false; album = null;
    endSelect();
    summary = await read(api.capturesSummary());
    if (mine !== turn) return;
    drawSide(r);
    const peopleTab = document.querySelector('[data-tab="people"]');  // People only where faces are on for this account
    if (peopleTab) peopleTab.hidden = !(summary.ai && summary.ai.faces);
    if (summary.immich === "full" && !sessionStorage.getItem("cap-immich-full")) {  // once a visit: the import stopped for want of room
      sessionStorage.setItem("cap-immich-full", "1");
      cd.toast("The import from Immich stopped: this account has no room left", { variant: "error" });
    }
    drawScrubber([]);
    selectButton.hidden = r.name === "places" || r.name === "albums" || r.name === "similar" || r.name === "people";
    if (r.name === "people") {
      await search.chips(null);
      const box = h("div", {});
      await People.grid(box, helpers, r.arg === "hidden");
      if (mine === turn) view.replaceChildren(...box.childNodes);
      return;
    }
    if (r.name === "similar") { await search.chips(null); view.replaceChildren(); return drawSimilar(mine); }
    if (r.name === "places") { await search.chips(null); view.replaceChildren(); return drawPlaces(); }
    if (r.name === "albums") {
      await search.chips(null);
      const box = h("div", {});
      await Albums.grid(box, helpers);
      if (mine === turn) view.replaceChildren(...box.childNodes);
      return;
    }
    const f = filters(r), filtered = Object.keys(f).length > 0;
    const [got, about, folder, who] = await Promise.all([
      r.name === "folders" ? null : askPage(""),
      r.name === "album" ? read(api.capturesAlbum({ uid: r.arg })) : null,
      r.name === "folders" ? read(api.capturesFolders({ path: r.arg })).catch(() => null) : null,
      r.name === "person" ? read(api.capturesPerson({ person: r.arg })).catch(() => null) : null]);
    if (mine !== turn) return;
    const { person: _person, ...chipFilters } = f;  // a person's page shows them in its header, not as a chip
    await search.chips(TIMELINE.has(r.name) ? (r.name === "person" ? chipFilters : f) : null, got && got.count, summary.total);
    if (mine !== turn) return;
    view.replaceChildren();
    if (r.name === "folders") return drawFolder(folder, mine);
    album = about;
    if (album) view.append(Albums.header(album, helpers));
    else if (who) view.append(People.header(who, helpers));
    else if (TITLES[r.name]) view.append(h("h1", { class: "cap-title" }, TITLES[r.name]));
    if (!got.items.length) {
      view.append(empty(album && album.kind === "auto" ? "Nothing matches these rules yet" : filtered ? "Nothing matches these filters" : EMPTY[r.name] || "Nothing here"));
      return;
    }
    next = got.next;
    if (TIMELINE.has(r.name)) drawScrubber(filtered ? got.months || [] : summary.months);
    draw(got.items);
  }

  // ---------------------------------------------------------------- similar pictures: look-alikes, for review (by their look with the AI, else same-day)
  // A picture clicked is chosen; a group's "Move chosen to bin" bins only those (the files stay), "Keep all" keeps the group as it is.
  async function drawSimilar(mine) {
    const intro = h("p", { class: "cap-folder-line" }, "Photos from the same day that look alike. Choose the ones you do not need and move them to the bin; the files stay in your Photos folder.");
    view.append(h("h1", { class: "cap-title" }, "Similar pictures"), intro);
    const status = h("p", { class: "cap-folder-line" }, "Comparing your photos…");
    view.append(status);
    let got;
    try { got = await read(api.capturesSimilar()); } catch (e) { status.textContent = window.t("The comparison could not run"); return; }
    if (mine !== turn) return;
    if (got.by_look) intro.textContent = window.t("Photos that look the same, from any day. Choose the ones you do not need and move them to the bin; the files stay in your Photos folder.");
    status.replaceChildren();
    if (got.waiting && got.by_look) status.append(window.t("%(what)s still to be looked at; that happens quietly on the server.", { what: many(got.waiting, "photo") }));
    else if (got.waiting) status.append(many(got.waiting, "photo") + " still to compare. ", h("button", { type: "button", class: "btn btn-sm outlined", onclick: render }, "Compare more"));
    else status.remove();
    if (!got.groups.length) { view.append(empty(got.waiting ? "No look-alikes among the photos compared so far" : "No look-alikes found")); return; }
    for (const group of got.groups) {
      const chosen = new Set(), section = h("section", { class: "cap-similar" });
      const binButton = h("button", { type: "button", class: "btn btn-sm", disabled: true }, cd.icon("trash", "icon-sm"), " Move chosen to bin");
      const keepButton = h("button", { type: "button", class: "btn btn-sm outlined" }, cd.icon("check", "icon-sm"), " Keep all");
      const row = h("div", { class: "cap-similar-row" }, group.items.map((item) => {
        const tile = h("button", { type: "button", class: "cap-tile", "aria-pressed": "false", title: item.name + " · " + item.taken_at.slice(11, 16) + " · " + bytes(item.filesize),
          "aria-label": "Choose " + item.name },
          h("img", { src: "/api/v1/captures/" + item.uid + "/rendition?w=480", alt: "", loading: "lazy" }), h("span", { class: "cap-time" }, item.taken_at.slice(11, 16) + " · " + bytes(item.filesize)));
        tile.addEventListener("click", () => {
          if (chosen.has(item.uid)) chosen.delete(item.uid); else chosen.add(item.uid);
          tile.classList.toggle("is-selected", chosen.has(item.uid));
          tile.setAttribute("aria-pressed", String(chosen.has(item.uid)));
          binButton.disabled = !chosen.size;
        });
        return tile;
      }));
      binButton.addEventListener("click", async () => {
        const uids = Array.from(chosen);
        try {
          await markItems(uids, { bin: true });
          cd.toast(window.t("%(what)s moved to the bin", { what: many(uids.length, "item") }), { actionLabel: "Undo", onAction: () => markItems(uids, { restore: true }).then(render).catch(failed) });
          render();
        } catch (e) { failed(); }
      });
      keepButton.addEventListener("click", async () => {
        try {
          await read(api.capturesKeepSimilar({ uids: group.items.map((i) => i.uid) }));
          section.remove();
          cd.toast("Kept as they are");
          if (!view.querySelector(".cap-similar")) view.append(empty("No look-alikes left to review"));
        } catch (e) { failed(); }
      });
      section.append(h("h2", {}, dayName(group.day), h("small", {}, many(group.items.length, "alike photo"))), row,
        h("div", { class: "cap-similar-actions" }, keepButton, binButton));
      view.append(section);
    }
  }

  // ---------------------------------------------------------------- the sidebar: pinned albums, then the newest few
  function drawSide(r) {
    sideAlbums.replaceChildren(...summary.albums.map((a) => {
      const link = h("a", { href: "#/album/" + encodeURIComponent(a.uid), title: a.name + " · " + many(a.count, "item") },
        a.cover ? h("img", { src: "/api/v1/captures/" + a.cover + "/rendition?w=160", alt: "", loading: "lazy" }) : h("span", { class: "cap-side-cover" }, cd.icon("images")),
        h("span", {}, a.name),
        a.kind === "auto" ? h("span", { class: "cap-auto", title: window.t("Auto album"), "aria-label": "Auto album" }, cd.icon("wand-sparkles"))
          : a.pinned ? h("span", { class: "cap-pin", title: window.t("Pinned"), "aria-label": "Pinned" }, cd.icon("pin")) : null);
      if (r.name === "album" && r.arg === a.uid) link.setAttribute("aria-current", "page");
      return link;
    }));
  }
  function drawer(open) {
    document.body.classList.toggle("cap-drawer-open", open);
    scrim.hidden = !open;
    drawerButton.setAttribute("aria-expanded", String(open));
  }
  drawerButton.addEventListener("click", () => {
    if (window.matchMedia("(min-width:901px)").matches) { document.body.classList.toggle("cap-side-hidden"); return; }
    drawer(!document.body.classList.contains("cap-drawer-open"));
  });
  scrim.addEventListener("click", () => drawer(false));

  // ---------------------------------------------------------------- folders: the real folders of the Photos folder
  async function drawFolder(folder, mine) {
    if (!folder) { view.append(empty("This folder is not there any more")); return; }
    const crumbs = h("nav", { class: "cap-crumbs", "aria-label": "Folder" });
    folder.crumbs.forEach((c, i) => {
      if (i) crumbs.append(cd.icon("chevron-right"));
      crumbs.append(i === folder.crumbs.length - 1 ? h("span", { "aria-current": "page" }, c.name) : h("a", { href: folderHash(c.path) }, c.name));
    });
    view.append(crumbs);
    if (folder.folders.length) {
      view.append(h("div", { class: "card-grid cap-albums cap-folders" }, folder.folders.map((f) => h("a", { class: "cap-album", href: folderHash(f.path) },
        h("span", { class: "cap-album-cover" }, f.cover ? h("img", { src: "/api/v1/captures/" + f.cover + "/rendition?w=480", loading: "lazy", alt: "" }) : cd.icon("folder")),
        h("span", { class: "cap-album-name" }, cd.icon("folder"), h("span", { class: "cap-album-label" }, f.name)),
        h("span", { class: "cap-album-meta" }, many(f.count, "item"))))));
    }
    if (!folder.count) {
      if (!folder.folders.length) view.append(empty("This folder is empty"));
      return;
    }
    if (folder.folders.length) view.append(h("p", { class: "cap-folder-line" }, many(folder.count, "item") + " in " + folder.name));
    const got = await askPage("");
    if (mine !== turn) return;
    next = got.next;
    draw(got.items);
  }

  // ---------------------------------------------------------------- the scrubber
  // A thin line on the right that stands for the whole timeline, by how many items each month holds. It shows while the page scrolls
  // (and when the pointer comes near it), with the month under the handle in a bubble; dragging the handle jumps to a month.
  const thumb = scrub.querySelector(".cap-scrub-thumb"), bubble = scrub.querySelector(".cap-scrub-bubble"), track = scrub.querySelector(".cap-scrub-track");
  let scrubMonths = [], scrubTotal = 0, hideScrub = 0, dragging = false;
  const monthYear = (month) => window.cd.dates.fmtMonth(month, { short: true });
  function drawScrubber(months) {
    scrubMonths = months;
    scrubTotal = months.reduce((n, m) => n + m.count, 0);
    scrub.hidden = months.length < 2;
    scrub.classList.remove("is-on");
    scrub.querySelectorAll(".cap-scrub-year").forEach((el) => el.remove());
    if (scrub.hidden) return;
    const height = track.getBoundingClientRect().height || window.innerHeight - 100;
    let before = 0, year = "", last = -Infinity;
    for (const m of months) {
      if (m.month.slice(0, 4) !== year) {
        year = m.month.slice(0, 4);
        const at = before / scrubTotal;
        if ((at - last) * height >= 22) {
          const label = h("span", { class: "cap-scrub-year" }, year);
          label.style.top = at * 100 + "%";
          scrub.append(label);
          last = at;
        }
      }
      before += m.count;
    }
  }
  const startOf = (month) => { let before = 0; for (const m of scrubMonths) { if (m.month === month) return before; before += m.count; } return before; };
  function monthAt(at) {
    let seen = 0;
    for (const m of scrubMonths) { seen += m.count; if (seen / scrubTotal >= at) return m.month; }
    return scrubMonths.length ? scrubMonths[scrubMonths.length - 1].month : "";
  }
  function put(at, month) {
    thumb.style.top = bubble.style.top = Math.max(0, Math.min(1, at)) * 100 + "%";
    bubble.textContent = month ? monthYear(month) : "";
  }
  // Where the page is: the first day under the header, and how far into its month the items above it go.
  function placeScrubber() {
    if (dragging || scrub.hidden || !scrubTotal) return;
    const line = document.querySelector(".cap-top").getBoundingClientRect().bottom;
    const day = Array.from(view.querySelectorAll(".cap-day")).find((d) => d.getBoundingClientRect().bottom > line);
    if (!day) return;
    const month = day.dataset.day.slice(0, 7);
    let above = 0;
    for (const d of view.querySelectorAll('.cap-day[data-day^="' + month + '"]')) { if (d === day) break; above += d.querySelectorAll(".cap-tile").length; }
    put((startOf(month) + above) / scrubTotal, month);
  }
  function showScrub() {
    if (scrub.hidden) return;
    scrub.classList.add("is-on");
    clearTimeout(hideScrub);
    hideScrub = setTimeout(() => { if (!dragging && !scrub.matches(":hover")) scrub.classList.remove("is-on"); }, 1400);
  }
  const atPointer = (e) => { const box = track.getBoundingClientRect(); return (e.clientY - box.top) / (box.height || 1); };
  scrub.addEventListener("pointerdown", (e) => {
    dragging = true;
    scrub.classList.add("is-dragging", "is-on");
    scrub.setPointerCapture(e.pointerId);
    const at = atPointer(e);
    put(at, monthAt(at));
    e.preventDefault();
  });
  scrub.addEventListener("pointermove", (e) => { if (dragging) { const at = atPointer(e); put(at, monthAt(at)); } });
  const letGo = (e) => {
    if (!dragging) return;
    dragging = false;
    scrub.classList.remove("is-dragging");
    jump(monthAt(atPointer(e))).then(showScrub);
  };
  scrub.addEventListener("pointerup", letGo);
  scrub.addEventListener("pointercancel", letGo);
  scrub.addEventListener("pointerleave", () => { if (!dragging) showScrub(); });
  document.addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse" && e.clientX > window.innerWidth - 48 && !viewer) { placeScrubber(); showScrub(); }
  }, { passive: true });

  function drawPlaces() {
    if (!summary.places.length) { view.append(empty("No places yet. Pictures with a position are listed here.")); return; }
    const list = h("div", { class: "cap-places" });
    const search = cd("search-field", { label: "Search places" }).make();
    const rows = summary.places.map((p) => h("button", { type: "button", class: "cap-place", onclick: () => setFilters({ place: p.place }) },
      cd.icon("map-pin"), h("span", {}, p.place), h("span", {}, many(p.count, "item"))));
    search.addEventListener("input", () => {
      const words = search.value.toLocaleLowerCase();
      rows.forEach((row) => { row.hidden = !row.textContent.toLocaleLowerCase().includes(words); });
    });
    list.append(search, ...rows);
    view.append(list);
  }

  // A month far down is fetched in one go (`until` reaches back to it), then the page carries on as usual.
  async function jump(month) {
    const mine = turn, has = () => view.querySelector('[data-day^="' + month + '"]');
    if (!month) return;
    if (!has() && next) {
      while (loading) await new Promise((resolve) => setTimeout(resolve, 50));
      loading = true;
      try {
        const got = await askPage(next, month + "-01");
        if (mine !== turn) return;
        next = got.next;
        draw(got.items);
      } catch (e) { failed(); } finally { loading = false; }
    }
    while (!has() && next && mine === turn) await more(mine);
    if (has()) has().scrollIntoView({ block: "start" });
  }

  window.addEventListener("scroll", () => {
    if (window.innerHeight + window.scrollY > document.body.offsetHeight - 800) more(turn);
    placeScrubber();
    showScrub();
  }, { passive: true });
  // The page's width changes when the window does and when a scroll bar comes or goes; the rows follow both.
  let resizing = 0, laidFor = 0;
  new ResizeObserver(() => {
    if (view.clientWidth === laidFor) return;
    laidFor = view.clientWidth;
    clearTimeout(resizing);
    resizing = setTimeout(layout, 60);
  }).observe(view);

  // ---------------------------------------------------------------- density: the buttons, and a pinch on a touch screen
  function resize(step) {
    const to = Math.max(0, Math.min(HEIGHTS.length - 1, size + step));
    if (to === size) return;
    size = to;
    try { localStorage.setItem(SIZE_KEY, String(size)); } catch (e) { /* storage blocked */ }
    layout();
  }
  document.querySelectorAll("[data-size]").forEach((b) => b.addEventListener("click", () => resize(Number(b.dataset.size))));
  const spread = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  let pinch = 0;
  view.addEventListener("touchstart", (e) => { pinch = e.touches.length === 2 ? spread(e.touches) : 0; }, { passive: true });
  view.addEventListener("touchmove", (e) => {
    if (!pinch || e.touches.length !== 2) return;
    const now = spread(e.touches);
    if (now > pinch * 1.35) { resize(1); pinch = now; } else if (now < pinch * 0.74) { resize(-1); pinch = now; }
  }, { passive: true });

  // ---------------------------------------------------------------- the viewer
  function open(index) {
    close();
    if (index < 0) return;
    const stage = h("div", { class: "cap-stage" }), when = h("div", { class: "cap-meta" }), panel = h("aside", { class: "cap-info cd-side", hidden: true });
    const button = (label, icon, onclick) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, onclick }, cd.icon(icon));
    const back = button("Close", "arrow-left", close);
    const fav = button("Favourite", "heart", () => toggleFavourite());
    const info = button("Information", "info", () => { panel.hidden = !panel.hidden; info.setAttribute("aria-pressed", String(!panel.hidden)); });
    const archive = button("Archive", "archive", () => put("archived"));
    const bin = button("Delete", "trash", () => remove());
    const toAlbum = button("Add to album", "image-plus", () => Albums.addTo([items[viewer.index].uid], toAlbum, helpers, (a, added) => { if (album && a.uid === album.uid && !added) leave(); }));
    toAlbum.hidden = route().name === "bin";
    const moreEntries = () => {
      const item = items[viewer.index];
      return [
        { label: window.t("Play the original"), icon: "film", hidden: item.kind !== "video" || !summary.videos_playable,
          onSelect: () => { const v = stage.querySelector("video"); if (v) { const at = v.currentTime; v.src = "/api/v1/captures/" + item.uid + "/file"; v.currentTime = at; v.play().catch(() => {}); } } },
        { label: window.t("Download"), icon: "download", onSelect: () => h("a", { href: "/api/v1/captures/" + item.uid + "/file?download=true", download: true }).click() },
        { label: window.t("Change date"), icon: "calendar-clock", hidden: route().name === "bin" || item.theirs, onSelect: () => Dates.open([item], { h, many }, () => { close(); render(); }) },
        { label: "Use as album cover", icon: "image", hidden: !album || album.role !== "owner", onSelect: () => change(api.capturesChangeAlbum({ uid: album.uid }, { cover: item.uid })).then(() => cd.toast("Cover set")).catch(() => {}) },
        { label: album && album.kind === "auto" ? "Take out of this album" : "Remove from album", icon: "image-minus", onSelect: outOfAlbum,
          hidden: !album || !(album.role === "owner" || (album.role === "contributor" && !item.theirs)) },
      ].filter((e) => !e.hidden);
    };
    const moreButton = button("More", "ellipsis", () => cd.menu(moreButton, moreEntries(), { label: window.t("More") }));
    cd.contextMenu(stage, moreEntries);
    const box = h("div", { class: "cap-view", role: "dialog", "aria-modal": "true", "aria-label": "Viewer" },
      h("header", {}, back, when, fav, toAlbum, info, archive, bin, moreButton), h("div", { class: "cap-body" }, stage, panel));
    let scale = 1, x = 0, y = 0, drag = null, pointers = new Map(), startSpread = 0, startScale = 1;
    const media = () => stage.querySelector("img");
    const apply = () => { const m = media(); if (m) m.style.transform = "translate(" + x + "px," + y + "px) scale(" + scale + ")"; stage.classList.toggle("zoomed", scale > 1); };
    const zoom = (to) => { scale = Math.max(1, Math.min(5, to)); if (scale === 1) { x = 0; y = 0; } apply(); };

    // Curodav's view rows (cd-inspector): the day and the time are edited in place with Curodav's own day picker and
    // saved at once (Saving, then Saved); the rest is what the file tells.
    function infoRows(item) {
      const rows = cd("inspector").make();
      if (item.theirs) {  // another account's: what the file tells, and whose it is; nothing to change
        for (const [key, iconName, label, value] of [["by", "user", "Shared by", item.by], ["day", "calendar", "Date", dayName(item.taken_day)], ["time", "clock", "Time", item.taken_at.slice(11, 16)],
          ["place", "map-pin", "Place", item.place], ["camera", "camera", "Camera", item.camera], ["name", "file", "File", item.name], ["size", "hard-drive", "Size", bytes(item.filesize)],
          ["dims", "ruler", "Dimensions", item.width ? item.width + " × " + item.height : ""], ["length", "timer", "Length", item.duration ? clock(item.duration) : ""]]) if (value) rows.add({ key, icon: iconName, label, value });
        return rows;
      }
      const moveTo = async (day, time) => {
        await read(api.capturesChangeDates({ uids: [item.uid], day, time }));
        item.taken_day = day;
        item.taken_at = day + "T" + time + item.taken_at.slice(16);
        viewer.moved = true; // the grid is drawn again when the viewer closes: the item may sit on another day now
        when.firstChild.textContent = dayName(day);
        const small = when.querySelector("small");
        if (small) small.textContent = [time, item.place].filter(Boolean).join(" · ");
      };
      rows.add({ key: "day", icon: "calendar", label: "Date", value: item.taken_day, show: (v) => dayName(v), edit: "date",
        save: async (day) => { if (!day) throw new Error(window.t("Choose a date")); await moveTo(day, item.taken_at.slice(11, 16)); return day; } });
      rows.add({ key: "time", icon: "clock", label: "Time", value: item.taken_at.slice(11, 16), edit: "text",
        save: async (time) => {
          if (!/^([01]?\d|2[0-3]):[0-5]\d$/.test(time)) throw new Error(window.t("Write the time as hours and minutes, like 14:30"));
          const hhmm = time.padStart(5, "0");
          await moveTo(item.taken_day, hhmm);
          return hhmm;
        } });
      for (const [key, iconName, label, value] of [["description", "align-left", "Description", item.description], ["place", "map-pin", "Place", item.place], ["camera", "camera", "Camera", item.camera], ["name", "file", "File", item.name],
        ["size", "hard-drive", "Size", bytes(item.filesize)], ["dims", "ruler", "Dimensions", item.width ? item.width + " × " + item.height : ""],
        ["length", "timer", "Length", item.duration ? clock(item.duration) : ""]]) if (value) rows.add({ key, icon: iconName, label, value });
      return rows;
    }

    function show(i) {
      if (i < 0 || i >= items.length) return;
      viewer.index = i;
      const item = items[i];
      scale = 1; x = 0; y = 0;
      const picture = item.kind === "video"
        ? h("video", { src: "/api/v1/captures/" + item.uid + "/play", controls: true, autoplay: true, playsinline: true, poster: "/api/v1/captures/" + item.uid + "/rendition?w=960" })
        : h("img", { src: "/api/v1/captures/" + item.uid + "/rendition?w=1600", alt: "", draggable: "false" });
      stage.replaceChildren(...[picture,
        i > 0 ? h("button", { type: "button", class: "cap-nav prev", "aria-label": "Newer", onclick: () => show(i - 1) }, cd.icon("chevron-left")) : null,
        i < items.length - 1 ? h("button", { type: "button", class: "cap-nav next", "aria-label": "Older", onclick: () => show(i + 1) }, cd.icon("chevron-right")) : null].filter(Boolean));
      // A phone's header has no room for the long date.
      const heading = window.innerWidth <= 640 ? window.cd.dates.fmtShort(item.taken_day, true) : dayName(item.taken_day);
      when.replaceChildren(heading, h("small", {}, [item.taken_at.slice(11, 16), item.place].filter(Boolean).join(" · ")));
      fav.setAttribute("aria-pressed", String(item.favourite));
      for (const own of [fav, archive, bin, toAlbum]) own.hidden = !!item.theirs || (own === toAlbum && route().name === "bin");
      archive.title = item.archived ? window.t("Take out of the archive") : "Archive";
      archive.setAttribute("aria-label", archive.title);
      bin.title = route().name === "bin" ? window.t("Restore") : "Delete";
      bin.setAttribute("aria-label", bin.title);
      bin.replaceChildren(cd.icon(route().name === "bin" ? "rotate-ccw" : "trash"));
      panel.replaceChildren(h("h2", {}, "Information"), infoRows(item));
      for (const j of [i + 1, i - 1]) if (items[j] && items[j].kind === "photo") new Image().src = "/api/v1/captures/" + items[j].uid + "/rendition?w=1600";
      if (i > items.length - 8) more(turn);
    }
    async function toggleFavourite() {
      const item = items[viewer.index];
      try {
        await markItems([item.uid], { favourite: !item.favourite });
        item.favourite = !item.favourite;
        fav.setAttribute("aria-pressed", String(item.favourite));
        markFavourite(item);
      } catch (e) { failed(); }
    }
    // The item leaves this list: the viewer moves to the next one and the grid loses its tile.
    function leave() {
      drop([items[viewer.index].uid]);
      if (!items.length) { close(); render(); return; }
      refreshHeader();
      show(Math.min(viewer.index, items.length - 1));
    }
    async function outOfAlbum() {
      const item = items[viewer.index], here = album;
      try {
        await change(api.capturesAlbumItems({ uid: here.uid }, { remove: [item.uid] }));
        cd.toast(here.kind === "auto" ? "Taken out of this album" : "Removed from the album", { actionLabel: "Undo", onAction: () => change(api.capturesAlbumItems({ uid: here.uid }, { add: [item.uid] })).then(render).catch(() => {}) });
        leave();
      } catch (e) { /* the toast said why */ }
    }
    async function put() {
      const item = items[viewer.index], to = !item.archived;
      try {
        await markItems([item.uid], { archived: to });
        cd.toast(to ? "Moved to the archive" : "Taken out of the archive", { actionLabel: "Undo", onAction: () => markItems([item.uid], { archived: !to }).then(render).catch(failed) });
        leave();
      } catch (e) { failed(); }
    }
    async function remove() {
      const item = items[viewer.index], restoring = route().name === "bin";
      try {
        if (restoring) await markItems([item.uid], { restore: true });
        else {
          if (!(await cd.confirm("Move this to the bin? The file stays in your Photos folder.", { confirmLabel: window.t("Move to bin") }))) return;
          await markItems([item.uid], { bin: true });
        }
        cd.toast(restoring ? "Restored" : "Moved to the bin", restoring ? {} : { actionLabel: "Undo", onAction: () => markItems([item.uid], { restore: true }).then(render).catch(failed) });
        leave();
      } catch (e) { failed(); }
    }
    stage.addEventListener("wheel", (e) => { if (!media()) return; e.preventDefault(); zoom(scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2)); }, { passive: false });
    stage.addEventListener("dblclick", () => { if (media()) zoom(scale > 1 ? 1 : 2.5); });
    stage.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button, video")) return;
      pointers.set(e.pointerId, e);
      drag = { sx: e.clientX, sy: e.clientY, x, y };
      if (pointers.size === 2) { const p = Array.from(pointers.values()); startSpread = spread(p); startScale = scale; }
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.set(e.pointerId, e);
      if (pointers.size === 2) { zoom(startScale * spread(Array.from(pointers.values())) / (startSpread || 1)); return; }
      if (drag && scale > 1) { x = drag.x + e.clientX - drag.sx; y = drag.y + e.clientY - drag.sy; apply(); }
    });
    const up = (e) => {
      if (!pointers.delete(e.pointerId) || !drag) return;
      const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
      drag = null;
      if (scale === 1 && !pointers.size && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy)) show(viewer.index + (dx < 0 ? 1 : -1));
    };
    stage.addEventListener("pointerup", up);
    stage.addEventListener("pointercancel", up);

    viewer = { box, show, index, favourite: toggleFavourite, info: () => info.click() };
    document.body.append(box);
    document.body.classList.add("cap-viewing");
    show(index);
    back.focus();
  }
  // Items leave the page (archived, binned, taken out of the album): their tiles go and their days are laid out again.
  function drop(uids) {
    const touched = new Set();
    for (const uid of uids) {
      const at = items.findIndex((i) => i.uid === uid);
      if (at >= 0) items.splice(at, 1);
      const el = view.querySelector('[data-uid="' + uid + '"]');
      if (!el) continue;
      touched.add(el.closest(".cap-day"));
      el.remove();
    }
    touched.forEach((section) => {
      if (!section.querySelector(".cap-tile")) section.remove();
      else { section.querySelector("h2 small").textContent = many(section.querySelectorAll(".cap-tile").length, "item"); justify(section.querySelector(".cap-grid"), dayItems(section)); }
    });
  }
  // An album's count and dates follow what left it.
  async function refreshHeader() {
    if (!album) return;
    try {
      album = await read(api.capturesAlbum({ uid: album.uid }));
      const old = view.querySelector(".cap-album-head");
      if (old) old.replaceWith(Albums.header(album, helpers));
    } catch (e) { /* the page is redrawn on the next visit */ }
  }
  function markFavourite(item) {
    const el = view.querySelector('[data-uid="' + item.uid + '"]');
    if (!el) return;
    const mark = el.querySelector(".cap-fav");
    if (item.favourite && !mark) el.append(h("span", { class: "cap-fav" }, cd.icon("heart")));
    else if (!item.favourite && mark) mark.remove();
  }

  function close() {
    if (!viewer) return;
    const moved = viewer.moved;
    viewer.box.remove(); viewer = null; document.body.classList.remove("cap-viewing");
    if (moved) render();
  }
  document.addEventListener("keydown", (e) => {
    if (cd.menu.isOpen() || cd.confirm.isOpen() || cd.window.isOpen()) return;
    // Typing in a detail row, or the day picker, keeps its keys.
    if (e.target.closest && e.target.closest("input, textarea, .dtf-panel, .dtf-popover")) return;
    if (!viewer) {
      if (e.key === "Escape" && document.body.classList.contains("cap-drawer-open")) drawer(false);
      else if (e.key === "Escape" && (selecting || picking)) endSelect();
      return;
    }
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") viewer.show(viewer.index - 1);
    else if (e.key === "ArrowRight") viewer.show(viewer.index + 1);
    else if (e.key === "i") viewer.info();
    else if (e.key === "f") viewer.favourite();
  });
  window.addEventListener("hashchange", () => { close(); render(); });

  // ---------------------------------------------------------------- select mode and its bar
  const selectButton = document.querySelector("[data-select]");
  const bar = h("div", { class: "cap-selection", role: "toolbar", "aria-label": "Selection", hidden: true });
  document.body.append(bar);
  let lastPicked = "";
  selectButton.addEventListener("click", () => (selecting || picking ? endSelect() : startSelect()));
  function startSelect() {
    selecting = true;
    document.body.classList.add("cap-selecting");
    selectButton.setAttribute("aria-pressed", "true");
    drawBar();
  }
  function endSelect() {
    selecting = false; picking = null; lastPicked = "";
    selected.clear();
    view.querySelectorAll(".cap-tile.is-selected").forEach((el) => el.classList.remove("is-selected"));
    document.body.classList.remove("cap-selecting");
    selectButton.setAttribute("aria-pressed", "false");
    bar.hidden = true;
  }
  // A click picks one; a click with Shift picks everything between it and the last one picked.
  function pick(uid, range) {
    const theirs = (u) => { const i = items.find((x) => x.uid === u); return i && i.theirs && !(album && album.role === "owner"); };
    if (theirs(uid)) { cd.toast("This is someone else's; only they can change it"); return; }
    const from = items.findIndex((i) => i.uid === lastPicked), to = items.findIndex((i) => i.uid === uid);
    if (range && from >= 0) items.slice(Math.min(from, to), Math.max(from, to) + 1).forEach((i) => { if (!theirs(i.uid)) selected.add(i.uid); });
    else if (selected.has(uid)) selected.delete(uid);
    else selected.add(uid);
    lastPicked = uid;
    view.querySelectorAll(".cap-tile").forEach((el) => el.classList.toggle("is-selected", selected.has(el.dataset.uid)));
    drawBar();
  }
  function drawBar() {
    const name = route().name, chosen = () => Array.from(selected), none = !selected.size;
    const b = (label, icon, onclick, always) => h("button", { type: "button", class: "icon-btn", title: label, "aria-label": label, disabled: none && !always, onclick }, cd.icon(icon));
    const kids = [h("strong", { class: "cap-count" }, selected.size + " selected")];
    if (name === "bin") kids.push(b("Restore", "rotate-ccw", () => bulk({ restore: true }, "restored")));
    else {
      const add = b("Add to album", "image-plus", () => Albums.addTo(chosen(), add, helpers, (a) => { endSelect(); if (album && a.uid === album.uid) render(); }));
      const allFavourite = () => chosen().every((uid) => (items.find((i) => i.uid === uid) || {}).favourite);
      kids.push(add, b("Favourite", "heart", () => bulk({ favourite: !allFavourite() }, "")),
        name === "archive" ? b("Take out of the archive", "archive-restore", () => bulk({ archived: false }, "taken out of the archive", { archived: true }))
          : b("Archive", "archive", () => bulk({ archived: true }, "moved to the archive", { archived: false })));
      kids.push(b("Change date", "calendar-clock", () => Dates.open(items.filter((i) => selected.has(i.uid)), { h, many }, () => { endSelect(); render(); })));
      if (album) kids.push(b(album.kind === "auto" ? "Take out of this album" : "Remove from album", "image-minus", () => outOfAlbumMany()));
      kids.push(b("Delete", "trash", () => toBin(chosen())));
    }
    kids.push(h("span", { class: "spacer" }), b("Done", "x", endSelect, true));
    bar.replaceChildren(...kids);
    bar.hidden = false;
  }
  async function toBin(uids) {
    if (!(await cd.confirm("Move " + many(uids.length, "item") + " to the bin? The files stay in your Photos folder.", { confirmLabel: window.t("Move to bin") }))) return;
    bulk({ bin: true }, "moved to the bin", { restore: true }, uids);
  }
  // A right click or a long press on a picture: what the viewer and the select bar offer, for it or for the whole selection.
  function itemEntries(uids, tile) {
    const some = uids.map((uid) => items.find((i) => i.uid === uid)).filter(Boolean), one = some.length === 1 ? some[0] : null, name = route().name;
    if (!some.length) return null;
    const mine = !some.some((i) => i.theirs), loved = some.every((i) => i.favourite), away = name === "archive";
    return [
      !!one && { label: window.t("Open"), icon: "maximize-2", onSelect: () => open(items.indexOf(one)) },
      !selecting && { label: window.t("Select"), icon: "square-check", onSelect: () => { startSelect(); uids.forEach((uid) => pick(uid, false)); } },
      null,
      ...(name === "bin" ? [{ label: window.t("Restore"), icon: "rotate-ccw", onSelect: () => bulk({ restore: true }, "restored", undefined, uids) }] : [
        mine && { label: loved ? window.t("Take out of favourites") : window.t("Favourite"), icon: loved ? "heart-off" : "heart", onSelect: () => bulk({ favourite: !loved }, "", undefined, uids) },
        mine && { label: window.t("Add to album"), icon: "image-plus", onSelect: () => Albums.addTo(uids, tile, helpers, (a) => { if (selecting) endSelect(); if (album && a.uid === album.uid) render(); }) },
        mine && { label: window.t("Change date"), icon: "calendar-clock", onSelect: () => Dates.open(some, { h, many }, () => { if (selecting) endSelect(); render(); }) },
        !!one && !!album && album.role === "owner" && { label: window.t("Use as album cover"), icon: "image", onSelect: () => change(api.capturesChangeAlbum({ uid: album.uid }, { cover: one.uid })).then(() => cd.toast("Cover set")).catch(() => {}) },
        !!album && (album.role === "owner" || (album.role === "contributor" && mine)) && { label: album.kind === "auto" ? window.t("Take out of this album") : window.t("Remove from album"), icon: "image-minus", onSelect: () => outOfAlbumMany(uids) },
        mine && { label: away ? window.t("Take out of the archive") : window.t("Archive"), icon: away ? "archive-restore" : "archive",
          onSelect: () => (away ? bulk({ archived: false }, "taken out of the archive", { archived: true }, uids) : bulk({ archived: true }, "moved to the archive", { archived: false }, uids)) },
      ]),
      !!one && { label: window.t("Download"), icon: "download", onSelect: () => h("a", { href: "/api/v1/captures/" + one.uid + "/file?download=true", download: true }).click() },
      ...(name !== "bin" && mine ? [null, { label: window.t("Delete"), icon: "trash", danger: true, onSelect: () => toBin(uids) }] : []),
    ].filter((e) => e !== false);
  }
  cd.contextMenu(document, (target) => {
    const tile = target.closest(".cap-main .cap-grid .cap-tile[data-uid]");
    if (tile) return picking ? null : itemEntries(selected.has(tile.dataset.uid) ? Array.from(selected) : [tile.dataset.uid], tile);
    const link = target.closest('a[href^="#/album/"]');
    if (link) return Albums.menuFor(decodeURIComponent(link.getAttribute("href").slice(8)), helpers);
    return null; // an empty place: the browser's own menu (right click is for the thing under the pointer, István 2026-12-22)
  });
  // Favourite stays on the page; archive, bin and restore take the items off it, with Undo.
  async function bulk(fields, message, undo, uids = Array.from(selected)) {
    try {
      await markItems(uids, fields);
      if ("favourite" in fields) {
        uids.forEach((uid) => { const item = items.find((i) => i.uid === uid); if (item) { item.favourite = fields.favourite; markFavourite(item); } });
        cd.toast(many(uids.length, "item") + (fields.favourite ? " added to favourites" : " taken out of favourites"));
        return;
      }
      cd.toast(many(uids.length, "item") + " " + message, undo ? { actionLabel: "Undo", onAction: () => markItems(uids, undo).then(render).catch(failed) } : {});
      endSelect();
      drop(uids);
      if (!items.length) render(); else refreshHeader();
    } catch (e) { failed(); }
  }
  async function outOfAlbumMany(uids = Array.from(selected)) {
    const here = album;
    try {
      await change(api.capturesAlbumItems({ uid: here.uid }, { remove: uids }));
      cd.toast(many(uids.length, "item") + (here.kind === "auto" ? " taken out of this album" : " removed from the album"),
        { actionLabel: window.t("Undo"), onAction: () => change(api.capturesAlbumItems({ uid: here.uid }, { add: uids })).then(render).catch(() => {}) });
      endSelect();
      drop(uids);
      if (!items.length) render(); else refreshHeader();
    } catch (e) { /* the toast said why */ }
  }
  // Set cover: the next picture clicked becomes the album's cover.
  function pickCover(about) {
    endSelect();
    picking = async (uid) => {
      try {
        await change(api.capturesChangeAlbum({ uid: about.uid }, { cover: uid }));
        cd.toast("Cover set");
        endSelect();
      } catch (e) { /* the toast said why */ }
    };
    document.body.classList.add("cap-selecting");
    bar.replaceChildren(h("strong", { class: "cap-count" }, "Choose the cover"), h("span", { class: "spacer" }),
      h("button", { type: "button", class: "icon-btn", title: window.t("Cancel"), "aria-label": "Cancel", onclick: endSelect }, cd.icon("x")));
    bar.hidden = false;
  }

  // ---------------------------------------------------------------- adding
  const accepted = (file) => /^(image|video)\//.test(file.type) || /\.(heic|heif|mkv|3gp|mov|m4v|dng|cr2|cr3|nef|arw|orf|rw2|raf)$/i.test(file.name);
  const hex = (buffer) => Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");

  // In chunks that carry on after a cut connection. The browser can only fingerprint a file on a secure address (https or this computer),
  // and only up to a size it can hold in memory; otherwise the file is sent in one piece.
  async function sendOne(file, { signal, onprogress }) {
    if (window.crypto && crypto.subtle && file.size <= HASH_LIMIT) {
      onprogress(0);
      const sha256 = hex(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()));
      const started = await read(api.capturesStartUpload({ name: file.name, size: file.size, sha256 }));
      if (started.duplicate) return false;
      let at = started.received, misses = 0;
      while (at < file.size) {
        signal.throwIfAborted();
        try {
          at = (await read(api.capturesUploadChunk({ upload_id: started.id, offset: at }, file.slice(at, at + CHUNK), { signal }))).received;
          onprogress(at / file.size);
          misses = 0;
        } catch (e) {
          if (signal.aborted || ++misses > 3) throw e;
          if (e.status === 409) { at = (await read(api.capturesUploadStatus({ upload_id: started.id }))).received; continue; }  // the server stopped elsewhere: on from there
          await new Promise((resolve) => setTimeout(resolve, 1500 * misses));
        }
      }
      return (await read(api.capturesFinishUpload({ upload_id: started.id }, {}))).new;
    }
    return (await read(api.capturesAddFile({ file }, cd.send.by({ signal, onprogress })))).new;
  }

  // The Upload window; a folder is opened, only pictures and videos are taken. A file Captures already keeps is not stored twice.
  function addWindow(files, skipped) {
    if (files && !files.length) { cd.toast(window.t("No pictures or videos found there"), { variant: "error" }); return; }
    cd.window.upload({ title: window.t("Upload to Captures"), folders: true, wanted: accepted, accept: "image/*,video/*", files, skipped,
      label: window.t("Drop pictures, videos or folders here, or click to choose"), formats: window.t("JPEG, PNG, HEIC, RAW, MP4, MOV and more"),
      send: async (file, how) => ((await sendOne(file, how)) ? "" : window.t("Already here")),
      onDone: (arrived) => { if (arrived.length) render(); } });
  }
  document.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => addWindow()));
  document.body.append(cd("page-drop", { title: window.t("Drop to add to Captures"), note: window.t("Pictures, videos or folders"), folders: true, wanted: accepted,
    when: () => !cd.window.isOpen(), onFiles: addWindow }));

  render().catch(() => view.replaceChildren(empty("Your pictures could not be loaded")));
})();
