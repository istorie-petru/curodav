// The place database (templates/settings_pdf_engine_places.html) on Atlas's engine, through /atlas/maker/app/api/db.
// Filters come first (from and until the year, the region, the names' language); the map shows the records found: Region drags
// the box to look in, Pick opens a dot (Shift and drag picks several), Add a town draws a new place. Rivers and lakes come from the
// sources and are only changed. Every change opens a window and needs a citation; the engine keeps it in your edits (overlay.json),
// with Undo and Redo, and the map maker sees it at once.
(function () {
  "use strict";
  const root = document.querySelector("[data-places]");
  if (!root) return;
  const MOUNT = root.dataset.mount;
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  const $ = (sel, box) => (box || root).querySelector(sel);
  const $$ = (sel, box) => Array.from((box || root).querySelectorAll(sel));
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined && text !== null) n.textContent = text; return n; };
  const icon = (name) => window.CCUI.icon(name);
  const toast = (m) => window.CCUI.toast(m);
  const SVG = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs) => { const n = document.createElementNS(SVG, tag); for (const k in attrs || {}) n.setAttribute(k, attrs[k]); return n; };
  const store = {
    get(k, d) { try { const v = JSON.parse(localStorage.getItem("pl-" + k)); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("pl-" + k, JSON.stringify(v)); } catch (e) { /* private window */ } },
  };

  async function api(path, body) {
    const r = await fetch(MOUNT + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => ({ error: "HTTP " + r.status }));
    if (!r.ok) throw Object.assign(new Error(j.error || "HTTP " + r.status), { status: r.status });
    return j;
  }
  const yr = (y) => {
    if (y === null || y === undefined || y === "") return "…";
    y = parseInt(y, 10);
    return y < 0 ? t("%(a)s BC", { a: -y }) : String(y);
  };
  const span = (a, b) => (a == null && b == null ? "" : `${yr(a)}–${b == null ? t("today") : yr(b)}`);
  const SRC = { pleiades: "Pleiades", ne: "Natural Earth", wd: "Wikidata", clio: "Cliopatria", imp: t("your import"), lib: t("your library") };
  const KIND = { place: t("place"), polity: t("state"), water: t("river or lake"), mountain: t("mountain"), desert: t("desert") };
  const LANGS = [["ro", t("Romanian")], ["en", t("English")], ["la", t("Latin")], ["grc", t("Ancient Greek")], ["de", t("German")], ["fr", t("French")],
    ["hu", t("Hungarian")], ["tr", t("Turkish")], ["ar", t("Arabic")], ["fa", t("Persian")], ["zh", t("Chinese")]];
  const langName = (c) => (LANGS.find((l) => l[0] === c) || [c, c || t("no language")])[1];
  const KINDS = [["places", t("Places")], ["states", t("States")], ["water", t("Rivers and lakes")], ["relief", t("Mountains and deserts")]];
  const VIEWS = [["records", t("Records")], ["review", t("To review")], ["gaps", t("Gaps")], ["sources", t("Sources")]];
  const WORLD = [-180, -85, 180, 85];

  const S = {
    view: store.get("view", "records"), kind: store.get("kind", "places"), only: null, q: "",
    from: store.get("from", null), to: store.get("to", null), region: store.get("region", ""), bbox: store.get("bbox", null),
    lang: store.get("lang", "ro"), items: [], total: 0, sel: null, rec: null, picked: [], tool: "select", moving: null,
    regions: {}, areas: {}, can: null, review: [], rsel: null, ritem: null, rfilter: "all", gaps: null,
    cam: { cx: 15, cy: 30, s: 3 }, land: {}, detail: null, closed: store.get("closed-sections", ["history"]),
  };
  const yearOf = () => (S.from != null && S.from === S.to ? S.from : null);  // one year: what a map of that year shows

  // ------------------------------------------------------------------ the panels fold, as in the map maker

  function fold(side, on) {
    root.classList.toggle(side === "left" ? "is-left-folded" : "is-right-folded", on);
    $(`[data-unfold="${side}"]`).hidden = !on;
    store.set("fold-" + side, on);
    requestAnimationFrame(drawMap);
  }
  $$("[data-fold]").forEach((b) => b.addEventListener("click", () => fold(b.dataset.fold, true)));
  $$("[data-unfold]").forEach((b) => b.addEventListener("click", () => fold(b.dataset.unfold, false)));
  if (store.get("fold-left", false)) fold("left", true);
  if (store.get("fold-right", false)) fold("right", true);
  const placeRoot = () => root.style.setProperty("--mk-top", Math.max(0, root.getBoundingClientRect().top + window.scrollY) + "px");
  placeRoot();
  window.addEventListener("resize", () => { placeRoot(); drawMap(); });

  // ------------------------------------------------------------------ pickers in the left panel

  function choose(anchor, entries, onPick, find) {
    window.CCUI.menu.open({ anchor, matchWidth: true, find: find ? t("Find") : undefined,
      entries: entries.map((e) => (e ? { label: e.label, checked: !!e.on, onSelect: () => onPick(e.value) } : null)) });
  }
  const pickText = (name, text) => { $(`[data-pick="${name}"] [data-pick-text]`).textContent = text; };
  function regionLabel() {
    if (S.region === "own" && S.bbox) return t("Drawn on the map");
    if (S.region && S.regions[S.region]) return S.regions[S.region];
    return t("The whole world");
  }
  function drawFilters() {
    pickText("view", (VIEWS.find((v) => v[0] === S.view) || VIEWS[0])[1]);
    pickText("region", regionLabel());
    pickText("lang", langName(S.lang));
    pickText("kind", (KINDS.find((k) => k[0] === S.kind) || KINDS[0])[1]);
    $('[data-pick="region"]').title = regionLabel();
    $('[data-f="from"]').value = S.from ?? "";
    $('[data-f="to"]').value = S.to ?? "";
    $$("[data-only]").forEach((b) => { b.classList.toggle("is-on", b.dataset.only === S.only); b.setAttribute("aria-pressed", b.dataset.only === S.only ? "true" : "false"); });
    $("[data-untr-label]").textContent = t("No name in %(a)s", { a: langName(S.lang) });
    // each view shows only the filters it uses: Records all of them, Gaps the years, region and language (no list), Sources none
    $$("[data-for]").forEach((d) => { d.hidden = d.dataset.for === "review" ? S.view !== "review" : !["records", "gaps"].includes(S.view); });
    $$("[data-records-only]").forEach((n) => { n.hidden = S.view !== "records"; });
  }
  $('[data-pick="view"]').addEventListener("click", (e) => choose(e.currentTarget, VIEWS.map(([v, l]) => ({ value: v, label: l, on: v === S.view })), showView));
  $('[data-pick="region"]').addEventListener("click", (e) => choose(e.currentTarget, [
    { value: "", label: t("The whole world"), on: !S.region },
    { value: "draw", label: t("Draw a box on the map…"), on: false },
    ...(S.region === "own" ? [{ value: "own", label: t("Drawn on the map"), on: true }] : []), null,
    ...Object.entries(S.regions).map(([k, l]) => ({ value: k, label: l, on: k === S.region }))], (v) => {
    if (v === "draw") return setTool("area");
    if (v === "own") return;
    S.region = v; S.bbox = v ? (S.areas[v] || null) : null;
    saveFilters(); fit(S.bbox || WORLD); loadList();
  }, true));
  $('[data-pick="lang"]').addEventListener("click", (e) => choose(e.currentTarget, LANGS.map(([v, l]) => ({ value: v, label: l, on: v === S.lang })), (v) => {
    S.lang = v; saveFilters(); S.gaps = null; loadList(true); if (S.sel) openRecord(S.sel);
  }));
  const yearIn = (name) => { const v = $(`[data-f="${name}"]`).value.trim(); return v === "" || isNaN(parseInt(v, 10)) ? null : parseInt(v, 10); };
  ["from", "to"].forEach((name) => $(`[data-f="${name}"]`).addEventListener("change", () => {
    S.from = yearIn("from"); S.to = yearIn("to");
    if (S.from != null && S.to != null && S.from > S.to) { toast(t("The years are the wrong way round: Until comes after From.")); return; }
    saveFilters(); S.gaps = null; loadList(true); if (S.sel) openRecord(S.sel);
  }));
  // the header bar's Filters button brings the filters forward: the left panel unfolds and the first year takes the focus
  document.querySelectorAll("[data-pl-filters]").forEach((b) => b.addEventListener("click", () => {
    if (root.classList.contains("is-left-folded")) fold("left", false);
    if (S.view !== "records") showView("records");
    const f = $('[data-f="from"]'); f.scrollIntoView({ block: "nearest" }); f.focus();
  }));
  // the search is the header bar's field (István 2026-12-12): it finds a name or an id in what the filters keep
  const qField = document.querySelector("[data-header-search]");
  let qTimer;
  if (qField) qField.addEventListener("input", () => {
    if (!qField.closest("form").querySelector("[data-header-scope]")) return;  // the chip's cross: the field searches everything again
    clearTimeout(qTimer);
    qTimer = setTimeout(() => { S.q = qField.value.trim(); if (S.view !== "records") showView("records"); loadList(); }, 220);
  });
  $('[data-pick="kind"]').addEventListener("click", (e) => choose(e.currentTarget, KINDS.map(([v, l]) => ({ value: v, label: l, on: v === S.kind })), (v) => {
    S.kind = v; saveFilters(); loadList();
  }));
  $$("[data-only]").forEach((b) => b.addEventListener("click", () => { S.only = S.only === b.dataset.only ? null : b.dataset.only; drawFilters(); loadList(); }));
  function saveFilters() {
    for (const k of ["kind", "from", "to", "region", "bbox", "lang"]) store.set(k, S[k]);
    drawFilters();
  }

  // ------------------------------------------------------------------ the records

  function query(extra) {
    const p = new URLSearchParams({ kind: S.kind, lang: S.lang });
    if (S.bbox) p.set("bbox", S.bbox.map((v) => (+v).toFixed(3)).join(","));
    if (yearOf() != null) p.set("year", yearOf());
    else { if (S.from != null) p.set("from", S.from); if (S.to != null) p.set("to", S.to); }
    if (S.q) p.set("q", S.q);
    if (S.only) p.set("only", S.only);
    for (const k in extra || {}) p.set(k, extra[k]);
    return p;
  }
  // the quiet line under the left panel's title: how many records (or how many to decide) the view holds
  const counts = {};
  function setCount(view, text) { counts[view] = text; if (S.view === view || (view === "records" && S.view === "gaps")) $("[data-count]").textContent = text; }
  let listAsk = 0;
  async function loadList(keep) {
    if (S.broken) return;
    const ask = ++listAsk;
    setCount("records", t("Looking…"));
    let r;
    try { r = await api("/api/db/search?" + query({ limit: 1500 })); } catch (e) {
      if (ask !== listAsk) return;
      $("[data-list]").replaceChildren(el("li", "pl-empty", e.message)); setCount("records", ""); return;
    }
    if (ask !== listAsk) return;
    S.items = r.items; S.total = r.counts.total;
    const shown = Math.min(S.items.length, 300);
    setCount("records", S.total === 1 ? t("1 record") :
      (S.total > shown ? t("%(a)s records, the first %(b)s listed", { a: S.total.toLocaleString(), b: shown })
        : t("%(a)s records, the best known first", { a: S.total.toLocaleString() })));
    drawList(); drawMap();
    if (!keep || (S.sel && !S.items.some((x) => x.cbid === S.sel) && !S.rec)) { if (!S.sel && S.items[0] && !S.picked.length) openRecord(S.items[0].cbid); }
  }
  function itemName(x) { return x.on_map || x.name || x.title; }
  function drawList() {
    const ul = $("[data-list]");
    ul.replaceChildren();
    for (const x of S.items.slice(0, 300)) {
      const li = el("li"), b = el("button", "pl-item" + (x.cbid === S.sel ? " is-sel" : "") + (S.picked.includes(x.cbid) ? " is-picked" : ""));
      b.type = "button"; b.dataset.id = x.cbid; b.setAttribute("role", "option"); b.setAttribute("aria-selected", x.cbid === S.sel ? "true" : "false");
      const words = el("span", "pl-item-words");
      const nm = el("span", "pl-item-name" + (x.off_map ? " is-off" : ""), itemName(x));
      words.append(nm);
      const sub = [];
      if (itemName(x) !== x.title) sub.push(x.title);
      sub.push(x.start != null || x.end != null ? span(x.start, x.end) : t("no date"));
      if (x.off_map) sub.unshift(t("not on the map of %(a)s", { a: yr(yearOf()) }));
      words.append(el("span", "pl-item-sub", sub.join(" · ")));
      b.append(words);
      const tags = el("span", "pl-item-tags");
      if (x.capital) tags.append(el("span", "cell-tag cal-green", t("capital")));
      if (x.untranslated && S.kind === "places") { const tg = el("span", "cell-tag cal-orange", t("no name")); tg.title = t("No name in %(a)s", { a: langName(S.lang) }); tags.append(tg); }
      if (x.edited) tags.append(el("span", "cell-tag cal-blue", t("changed by you")));
      b.append(tags);
      b.addEventListener("click", (e) => { if (e.shiftKey) togglePick(x.cbid); else openRecord(x.cbid); });
      li.append(b); ul.append(li);
    }
    if (!S.items.length) ul.append(el("li", "pl-empty", t("Nothing found. Widen the years or the region.")));
  }

  // ------------------------------------------------------------------ the map: a world map you move and zoom

  const stage = $("[data-stage]"), svg = $("[data-map]");
  const size = () => [stage.clientWidth || 800, stage.clientHeight || 500];
  const kOf = () => Math.max(0.25, Math.cos(S.cam.cy * Math.PI / 180));
  const X = (lon) => size()[0] / 2 + (lon - S.cam.cx) * S.cam.s * kOf();
  const Y = (lat) => size()[1] / 2 - (lat - S.cam.cy) * S.cam.s;
  const lonAt = (x) => S.cam.cx + (x - size()[0] / 2) / (S.cam.s * kOf());
  const latAt = (y) => S.cam.cy - (y - size()[1] / 2) / S.cam.s;
  const clampLat = (v) => Math.max(-85, Math.min(85, v));
  function seen() { const [w, h] = size(); return [lonAt(0), clampLat(latAt(h)), lonAt(w), clampLat(latAt(0))]; }
  function fit(b) {
    const [W, H] = size();
    const pad = Math.max((b[2] - b[0]), (b[3] - b[1])) * 0.08;
    const bb = [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad];
    S.cam.cy = (bb[1] + bb[3]) / 2; S.cam.cx = (bb[0] + bb[2]) / 2;
    S.cam.s = Math.min(W / Math.max((bb[2] - bb[0]) * kOf(), 1e-3), H / Math.max(bb[3] - bb[1], 1e-3));
    drawMap();
  }
  function zoomAt(f, x, y) {
    const [W, H] = size();
    x = x ?? W / 2; y = y ?? H / 2;
    const lon = lonAt(x), lat = latAt(y);
    S.cam.s = Math.max(1.2, Math.min(4000, S.cam.s * f));
    S.cam.cy = clampLat(lat + (y - H / 2) / S.cam.s);
    S.cam.cx = lon - (x - W / 2) / (S.cam.s * kOf());
    drawMap();
  }
  $$("[data-zoom]").forEach((b) => b.addEventListener("click", () => {
    const z = +b.dataset.zoom;
    if (z === 0) return fit(S.view === "review" && S.ritem ? reviewBox() : (S.bbox || WORLD));
    zoomAt(z > 0 ? 1.6 : 1 / 1.6);
  }));
  stage.addEventListener("wheel", (e) => {
    if (S.view === "gaps" || S.view === "sources") return;
    e.preventDefault();
    const r = stage.getBoundingClientRect();
    zoomAt(e.deltaY < 0 ? 1.25 : 0.8, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });

  // Land: the whole world once; a closer look asks the engine for the coast of what is seen (cached on both sides).
  async function land(key) {
    if (key in S.land) return S.land[key];
    S.land[key] = null;
    try { S.land[key] = (await api("/api/db/basemap?bbox=" + key)).land; } catch (e) { S.land[key] = []; }
    drawMap();
    return S.land[key];
  }
  let detailTimer;
  function wantDetail() {
    clearTimeout(detailTimer);
    const b = seen();
    if (b[2] - b[0] > 70) { S.detail = null; return; }
    detailTimer = setTimeout(() => {
      const step = Math.max(0.5, (b[2] - b[0]) / 4);
      const sn = (v, up) => (up ? Math.ceil(v / step) : Math.floor(v / step)) * step;
      const key = [sn(b[0]), sn(b[1]), sn(b[2], 1), sn(b[3], 1)].map((v) => Math.max(-180, Math.min(180, v)).toFixed(2)).join(",");
      S.detail = key; land(key);
    }, 350);
  }
  const ringPath = (rings) => rings.map((r) => "M" + r.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("L") + "Z").join("");
  function dotsToShow() {
    if (S.view === "review") return [];
    return S.items.filter((x) => x.lon != null && !x.off_map);
  }
  function drawMap() {
    if (S.view === "gaps" || S.view === "sources") return;
    const [W, H] = size();
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", W); svg.setAttribute("height", H);
    svg.replaceChildren();
    const sx0 = Math.max(0, X(-180)), sx1 = Math.min(W, X(180)), sy0 = Math.max(0, Y(85)), sy1 = Math.min(H, Y(-85));
    svg.append(sv("rect", { class: "pl-sea", x: sx0, y: sy0, width: Math.max(0, sx1 - sx0), height: Math.max(0, sy1 - sy0) }));
    const world = S.land[WORLD.join(",")];
    if (world === undefined) land(WORLD.join(","));
    const near = S.detail ? S.land[S.detail] : null;
    const rings = near && near.length ? near : world;
    if (rings && rings.length) svg.append(sv("path", { class: "pl-land", d: ringPath(rings) }));
    // the graticule
    const b = seen(), step = b[2] - b[0] > 120 ? 30 : (b[2] - b[0] > 30 ? 10 : (b[2] - b[0] > 8 ? 5 : 1));
    let g = "";
    for (let v = Math.ceil(b[0] / step) * step; v <= b[2]; v += step) g += `M${X(v).toFixed(1)},0V${H}`;
    for (let v = Math.ceil(b[1] / step) * step; v <= b[3]; v += step) g += `M0,${Y(v).toFixed(1)}H${W}`;
    svg.append(sv("path", { class: "pl-grid", d: g }));
    // the region looked in: the rest of the world is dimmed
    if (S.bbox && S.view === "records") {
      const r = S.bbox, x0 = X(r[0]), x1 = X(r[2]), y0 = Y(r[3]), y1 = Y(r[1]);
      svg.append(sv("path", { class: "pl-outside", "fill-rule": "evenodd", d: `M-10,-10H${W + 10}V${H + 10}H-10Z M${x0},${y0}H${x1}V${y1}H${x0}Z` }));
      svg.append(sv("rect", { class: "pl-region", x: x0, y: y0, width: Math.max(0, x1 - x0), height: Math.max(0, y1 - y0) }));
    }
    if (S.view === "review") drawReviewMap();
    else {
      const pts = dotsToShow();
      // names where there is room: the open record and the picked ones first, then the best known; none overlaps another
      const boxes = [], labelled = new Set();
      const room = (p) => {
        const w = Math.min(160, 6.2 * itemName(p).length + 8), x = X(p.lon) + 6, y = Y(p.lat) - 8, b = [x - 10, y, x + w, y + 16];
        if (boxes.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1])) return false;
        boxes.push(b); return true;
      };
      for (const p of pts.filter((x) => x.cbid === S.sel && !S.picked.length)) { room(p); labelled.add(p.cbid); }
      for (const p of pts.filter((x) => S.picked.includes(x.cbid))) if (room(p)) labelled.add(p.cbid);
      for (const p of pts) {
        if (labelled.size >= 60) break;
        if (labelled.has(p.cbid) || X(p.lon) < 0 || X(p.lon) > W || Y(p.lat) < 0 || Y(p.lat) > H) continue;
        if (room(p)) labelled.add(p.cbid);
      }
      const dots = sv("g", { class: "pl-dots" }), names = sv("g", { class: "pl-names" });
      for (const p of pts) {
        const x = X(p.lon), y = Y(p.lat);
        if (x < -20 || x > W + 20 || y < -20 || y > H + 20) continue;
        const on = p.cbid === S.sel, pk = S.picked.includes(p.cbid);
        const c = sv("circle", { class: `pl-dot is-${p.type}${p.untranslated && p.type === "place" ? " is-untr" : ""}${on ? " is-sel" : ""}${pk ? " is-picked" : ""}`,
          cx: x.toFixed(1), cy: y.toFixed(1), r: on ? 6 : (pk ? 5 : 3.5), "data-id": p.cbid });
        const tt = sv("title"); tt.textContent = itemName(p); c.append(tt);
        dots.append(c);
        if (on) dots.append(sv("circle", { class: "pl-ring", cx: x.toFixed(1), cy: y.toFixed(1), r: 13 }));
        if (labelled.has(p.cbid)) {
          const tx = sv("text", { class: "pl-label" + (on ? " is-sel" : ""), x: (x + (on ? 17 : 7)).toFixed(1), y: (y + 4).toFixed(1) });
          tx.textContent = itemName(p) + (p.untranslated && p.type === "place" ? "?" : "");
          names.append(tx);
        }
      }
      svg.append(dots, names);
    }
    if (S.drag && S.drag.box) {
      const d = S.drag;
      svg.append(sv("rect", { class: "pl-drag" + (d.kind === "area" ? " is-area" : ""), x: Math.min(d.x0, d.x1), y: Math.min(d.y0, d.y1),
        width: Math.abs(d.x1 - d.x0), height: Math.abs(d.y1 - d.y0) }));
    }
    $("[data-where]").textContent = S.view === "review" ? "" : lonLatText(S.cam.cx, S.cam.cy);
    wantDetail();
  }
  const lonLatText = (lon, lat) => `${Math.abs(lat).toFixed(2)}° ${lat >= 0 ? t("N") : t("S")}, ${Math.abs(lon).toFixed(2)}° ${lon >= 0 ? t("E") : t("W")}`;

  // tools: Pick (open, Shift and drag for several, drag to move), Region (drag a box), Add a town (click)
  const HINTS = {
    select: "",
    area: t("Drag a box over the region to look in."),
    add: t("Click where the town is. Rivers and lakes come from the sources: pick one to change it."),
    move: t("Click where %(a)s really is."),
  };
  function setTool(tool) {
    S.tool = tool; if (tool !== "move") S.moving = null;
    stage.dataset.tool = tool;
    $$("[data-tool]").forEach((b) => { const on = b.dataset.tool === tool; b.classList.toggle("active", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    const hint = $("[data-tool-hint]");
    hint.textContent = tool === "move" && S.rec ? t("Click where %(a)s really is.", { a: S.rec.title }) : HINTS[tool] || "";
    hint.hidden = !hint.textContent;
  }
  $$("[data-tool]").forEach((b) => b.addEventListener("click", () => setTool(b.dataset.tool)));
  stage.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button, .mk-tools, .pl-zoom")) return;
    if (S.view !== "records" && S.view !== "review") return;
    const r = stage.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    const dot = e.target.closest && e.target.closest("[data-id]");
    if (S.tool === "select" && dot && !e.shiftKey) { openRecord(dot.dataset.id); return; }
    if (S.tool === "select" && dot && e.shiftKey) { togglePick(dot.dataset.id); return; }
    if (S.tool === "add" || S.tool === "move") {
      const lon = lonAt(x), lat = latAt(y);
      if (S.tool === "add") newTown([lon, lat]);
      else if (S.rec) moveWindow([lon, lat]);
      setTool("select");
      return;
    }
    const kind = S.tool === "area" ? "area" : (e.shiftKey ? "pick" : "pan");
    S.drag = { kind, id: e.pointerId, x0: x, y0: y, x1: x, y1: y, cx: S.cam.cx, cy: S.cam.cy, box: kind !== "pan" };
    stage.setPointerCapture(e.pointerId);
    stage.classList.toggle("is-dragging", kind === "pan");
  });
  stage.addEventListener("pointermove", (e) => {
    const d = S.drag;
    if (!d || d.id !== e.pointerId) return;
    const r = stage.getBoundingClientRect();
    d.x1 = e.clientX - r.left; d.y1 = e.clientY - r.top;
    if (d.kind === "pan") {
      S.cam.cx = d.cx - (d.x1 - d.x0) / (S.cam.s * kOf());
      S.cam.cy = clampLat(d.cy + (d.y1 - d.y0) / S.cam.s);
    }
    drawMap();
  });
  const endDrag = (e) => {
    const d = S.drag;
    if (!d || d.id !== e.pointerId) return;
    S.drag = null;
    stage.classList.remove("is-dragging");
    const small = Math.abs(d.x1 - d.x0) < 6 && Math.abs(d.y1 - d.y0) < 6;
    if (d.kind === "pan" || small) { drawMap(); return; }
    const w = lonAt(Math.min(d.x0, d.x1)), e2 = lonAt(Math.max(d.x0, d.x1)), n = clampLat(latAt(Math.min(d.y0, d.y1))), s = clampLat(latAt(Math.max(d.y0, d.y1)));
    if (d.kind === "area") {
      S.region = "own"; S.bbox = [w, s, e2, n].map((v) => Math.round(v * 1000) / 1000);
      saveFilters(); setTool("select"); fit(S.bbox); S.gaps = null; loadList(true);
      toast(t("The region is the box you drew."));
      return;
    }
    S.sel = null;
    S.picked = dotsToShow().filter((p) => p.lon >= w && p.lon <= e2 && p.lat >= s && p.lat <= n).map((p) => p.cbid).slice(0, 200);
    drawList(); drawMap(); drawPicked();
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);

  function togglePick(cbid) {
    if (!S.picked.length && S.sel) S.picked = [S.sel];
    S.picked = S.picked.includes(cbid) ? S.picked.filter((c) => c !== cbid) : [...S.picked, cbid];
    if (S.picked.length === 1) return openRecord(S.picked[0]);
    drawList(); drawMap(); drawPicked();
  }

  // ------------------------------------------------------------------ the right panel

  const insp = $("[data-insp]");
  function head(title, sub, tools) {
    $("[data-insp-title]").textContent = title;
    $("[data-insp-sub]").textContent = sub || "";
    $("[data-insp-tools]").replaceChildren(...(tools || []));
  }
  function iconBtn(name, label, fn) {
    const b = el("button", "icon-btn");
    b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.append(icon(name));
    b.addEventListener("click", fn);
    return b;
  }
  // a row's ⋯ menu: what can be done to it, in words (István 2026-12-12: a bare icon did not say what it does)
  function rowMenu(li, label, entries) {
    const b = el("button", "icon-btn mk-row-more");
    b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.setAttribute("aria-haspopup", "menu"); b.append(icon("ellipsis"));
    b.addEventListener("click", () => window.CCUI.menu.open({ anchor: b, align: "end", entries }));
    li.append(b);
  }
  const langTag = (code) => { const tg = el("span", "pl-lang", code || "—"); tg.title = langName(code); return tg; };
  function btn(label, fn, cls, ico) {
    const b = el("button", "btn btn-sm" + (cls ? " " + cls : ""));
    b.type = "button";
    if (ico) b.append(icon(ico), " ");
    b.append(label);
    b.addEventListener("click", fn);
    return b;
  }
  // a row in a change window or on a page (the app's modal rows: label left, control right)
  function row(label, value, hint) {
    const r = el("div", "mk-row"), l = el("span", "mk-label", label);
    if (hint) l.append(el("span", "mk-hint", hint));
    const v = el("span", "mk-value");
    if (value instanceof Node) v.append(value); else v.textContent = value ?? "";
    r.append(l, v);
    return r;
  }
  // a field of a side panel, the same part as the filters on the left: the label, the value right after it, a note under the value
  function field(label, value, note) {
    const f = el("div", "pp-field"), v = el("div", "pp-field-value");
    if (value instanceof Node) v.append(value); else v.append(el("span", "pp-field-text", value ?? "—"));
    if (note) v.append(el("span", "pp-field-note", note));
    f.append(el("span", "pp-field-label", label), v);
    return f;
  }
  // a list row of a side panel, the same as a record in the left list: name, a quiet line, tags on the right, a ⋯ menu at the end
  function item(name, sub, opts) {
    const o = opts || {}, li = el("li", "pp-item" + (o.cls ? " " + o.cls : ""));
    const words = el("span", "pl-item-words");
    let nm;
    if (o.href) { nm = el("a", "pl-item-name pl-link", name); nm.href = o.href; nm.target = "_blank"; nm.rel = "noopener"; }
    else if (o.open) { nm = el("button", "pl-item-name pl-link", name); nm.type = "button"; nm.addEventListener("click", o.open); }
    else nm = el("span", "pl-item-name", name);
    words.append(nm);
    if (sub) words.append(el("span", "pl-item-sub", sub));
    li.append(words);
    if (o.tags && o.tags.length) { const tg = el("span", "pl-item-tags"); tg.append(...o.tags); li.append(tg); }
    if (o.menu) rowMenu(li, o.menu[0], o.menu[1]);
    return li;
  }
  // folding sections: the same head on both sides; which are folded is kept (left: Look in, Show only; right: the record's)
  function foldable(sec, key) {
    const h = sec.querySelector(".pp-sec-head"), body = sec.querySelector(".pp-sec-body");
    const set = (on) => { body.hidden = !on; sec.classList.toggle("is-open", on); h.setAttribute("aria-expanded", on ? "true" : "false"); };
    set(!S.closed.includes(key));
    h.addEventListener("click", () => {
      const on = body.hidden;
      set(on);
      S.closed = on ? S.closed.filter((k) => k !== key) : [...new Set([...S.closed, key])];
      store.set("closed-sections", S.closed);
    });
  }
  $$("[data-pp-sec]").forEach((sec) => foldable(sec, sec.dataset.ppSec));
  // a dot in the head marks what is missing (no name in the language, no date)
  function section(key, title, missing, fill) {
    const sec = el("div", "pp-sec"), h = el("button", "pp-sec-head");
    h.type = "button";
    h.append(el("span", null, title), el("span", "spacer"));
    if (missing) { const m = el("span", "pp-sec-missing"); m.append(el("span", "mk-dot-on"), el("span", null, missing)); h.append(m); }
    const chev = icon("chevron-right"); chev.classList.add("icon-sm", "pp-sec-chev"); h.append(chev);
    const body = el("div", "pp-sec-body");
    sec.append(h, body);
    fill(body);
    foldable(sec, key);
    return sec;
  }
  function emptyPanel() {
    head(t("No record open"), "");
    insp.replaceChildren(el("p", "pp-hint", t("Pick a dot on the map or a record in the list. Shift and drag on the map picks several.")));
  }
  function drawPicked() {
    if (S.picked.length < 2) { if (S.rec) drawRecord(); else emptyPanel(); return; }
    head(t("%(a)s picked", { a: S.picked.length }), t("Open one to change it."), [iconBtn("x", t("Clear the picks"), () => { S.picked = []; drawList(); drawMap(); drawPicked(); })]);
    const ul = el("ul", "pp-list pl-picked");
    for (const c of S.picked) {
      const x = S.items.find((i) => i.cbid === c);
      if (!x) continue;
      const li = el("li"), b = el("button", "pl-item");
      b.type = "button";
      const words = el("span", "pl-item-words");
      words.append(el("span", "pl-item-name", itemName(x)), el("span", "pl-item-sub", `${KIND[x.type] || x.type} · ${x.start != null || x.end != null ? span(x.start, x.end) : t("no date")}`));
      b.append(words);
      b.addEventListener("click", () => { S.picked = []; openRecord(c); });
      li.append(b); ul.append(li);
    }
    insp.replaceChildren(ul);
  }

  async function openRecord(cbid) {
    S.sel = cbid; S.picked = [];
    drawList(); drawMap();
    const p = new URLSearchParams({ id: cbid, lang: S.lang });
    if (yearOf() != null) p.set("year", yearOf());
    try { S.rec = await api("/api/db/record?" + p); } catch (e) { toast(e.message); return; }
    if (S.rec.cbid !== cbid) { S.sel = S.rec.cbid; drawList(); drawMap(); }
    drawRecord();
    // bring the row into view inside the list only (on a phone the page itself must not jump)
    const ul = $("[data-list]"), li = $(`[data-list] [data-id="${CSS.escape(S.sel)}"]`);
    if (li && ul.scrollHeight > ul.clientHeight) {
      const top = li.offsetParent === ul ? li.offsetTop : li.offsetTop - ul.offsetTop, bottom = top + li.offsetHeight;
      if (top < ul.scrollTop) ul.scrollTop = top;
      else if (bottom > ul.scrollTop + ul.clientHeight) ul.scrollTop = bottom - ul.clientHeight;
    }
  }

  function drawRecord() {
    const r = S.rec;
    if (!r) return emptyPanel();
    const own = r.names.find((n) => n.lang === S.lang);
    head(own ? own.toponym : r.title, `${own && own.toponym !== r.title ? r.title + " · " : ""}${KIND[r.type] || r.type} · ${r.cbid}`, [
      ...(r.point ? [iconBtn("locate", t("Show it on the map"), () => { S.cam.cx = r.point[0]; S.cam.cy = r.point[1]; if (S.cam.s < 20) S.cam.s = 40; drawMap(); })] : []),
    ]);
    const box = [];
    const acts = (...b) => { const a = el("div", "pp-actions"); a.append(...b); return a; };
    if (r.review.length) {
      const n = el("div", "pp-notice");
      n.append(el("span", null, t("This record waits in To review: decide whether it is the same place as another.")), btn(t("Review it"), () => showView("review")));
      box.push(n);
    }
    if (r.on_map) {
      const om = r.on_map;
      box.push(section("map", t("On the map"), "", (body) => {
        body.append(field(t("Year"), yearOf() == null ? t("today") : yr(yearOf())));
        body.append(field(t("Shows"), om.shown ? om.name + (om.translated ? "" : "?") : t("Not shown"), om.why));
        if (om.shown && om.capital) body.append(field(t("Drawn as"), t("A capital")));
      }));
    }
    const noName = r.type === "place" && !own;
    box.push(section("names", t("Names"), noName ? t("No name in %(a)s", { a: langName(S.lang) }) : "", (body) => {
      const hidden = new Set(r.hidden_names.map((h) => h[1]));
      const ul = el("ul", "pp-list");
      for (const n of r.names) {
        const mine = String(n.source).startsWith("your edit");
        ul.append(item(n.toponym, [span(n.start, n.end) || t("any time"), mine ? t("yours") + ": " + n.source.replace("your edit: ", "") : n.source].join(" · "), {
          cls: mine ? "is-mine" : "", tags: [langTag(n.lang)],
          menu: !mine && !hidden.has(n.toponym) ? [t("What to do with %(a)s", { a: n.toponym }), [{ label: t("Do not use it on maps…"), icon: "eye-off", onSelect: () => hideName(n) }]] : null,
        }));
      }
      for (const h of r.hidden_names) ul.append(item(h[1], t("hidden by you"), { cls: "is-hidden", tags: [langTag(h[0])] }));
      body.append(ul);
      if (noName) body.append(el("p", "pp-hint", t("No source has a name in %(a)s. Add one with its citation: names are never translated by machine.", { a: langName(S.lang) })));
      body.append(acts(btn(t("Add a name"), () => nameWindow(), "", "plus")));
    }));
    const noDate = r.start == null && r.end == null;
    box.push(section("when", t("When it exists"), noDate ? t("No date") : "", (body) => {
      body.append(field(t("From"), r.start == null ? "—" : yr(r.start), r.start_source || (r.start == null ? "" : t("no source"))));
      body.append(field(t("Until"), r.end == null ? (r.start == null ? "—" : t("today")) : yr(r.end), r.end_source || ""));
      if (noDate) body.append(el("p", "pp-hint", t("No sourced date: the place shows only on maps of today.")));
      if (r.type === "place") r.population.slice(-5).reverse().forEach((p, i) => body.append(field(i ? "" : t("Population"),
        Number(p.value).toLocaleString() + (p.when != null ? " " + t("in %(a)s", { a: yr(p.when) }) : ""), p.source)));
      r.capital_of.forEach((c, i) => body.append(field(i ? "" : t("Capital of"), [c.of, span(c.start, c.end)].filter(Boolean).join(", "), c.source)));
      body.append(acts(btn(t("Change the years"), () => datesWindow(), "", "calendar")));
    }));
    if (r.type === "polity") box.push(section("capitals", t("Capitals"), r.capitals.length ? "" : t("None"), (body) => {
      const ul = el("ul", "pp-list");
      for (const c of r.capitals) {
        let menu = null;
        if (c.kind === "config" && c.capital) menu = [t("What to do with %(a)s", { a: c.title }), [{ label: t("Check it with a citation…"), icon: "check", onSelect: () => capitalWindow(c) }]];
        if (c.kind === "source") menu = [t("What to do with %(a)s", { a: c.title }), [{ label: t("Do not use this capital…"), icon: "eye-off", onSelect: () => hideCapital(c) }]];
        ul.append(item(c.title, [span(c.start, c.end), c.kind === "config" ? t("from your tables, not checked") : c.source].filter(Boolean).join(" · "), {
          cls: c.kind === "edit" ? "is-mine" : "", open: c.cbid ? () => openRecord(c.cbid) : null, menu,
        }));
      }
      body.append(ul);
      if (!r.capitals.length) body.append(el("p", "pp-hint", t("No capital from a source. Wikidata's capitals count only when they carry a reference.")));
      body.append(acts(btn(t("Add a capital"), () => capitalWindow(null), "", "plus")));
    }));
    box.push(section("sources", t("Sources and links"), "", (body) => {
      const ul = el("ul", "pp-list");
      for (const s of r.sources) {
        ul.append(item(`${s.source} · ${s.id.split(":").slice(1).join(":")}`, [s.title, span(...s.years), s.retrieved ? t("asked %(a)s", { a: s.retrieved }) : ""].filter(Boolean).join(" · "), {
          href: s.url || null,
          menu: s.refreshable ? [t("What to do with %(a)s", { a: s.source }), [{ label: t("Ask %(a)s for its current version", { a: s.source }), icon: "refresh-cw", onSelect: () => refreshRecord(s.id) }]] : null,
        }));
      }
      body.append(ul);
      // Where: the coordinates, then two small buttons on the same line (István 2026-12-12: the big buttons crowded the section)
      const where = el("div", "pp-inline");
      where.append(el("span", "pp-field-text", r.point ? lonLatText(r.point[0], r.point[1]) : "—"), el("span", "spacer"),
        iconBtn("move", t("Move the point"), () => {
          if (S.view !== "records") showView("records");
          if (r.point) { S.cam.cx = r.point[0]; S.cam.cy = r.point[1]; S.cam.s = Math.max(S.cam.s, 120); drawMap(); }
          setTool("move");
        }),
        iconBtn("merge", t("The same place as…"), () => sameWindow()));
      body.append(field(t("Where"), where));
      if (r.links.length) {
        const pills = el("div", "pl-pills");
        r.links.forEach((l) => pills.append(el("span", "cell-tag cal-gray", l)));
        body.append(field(t("Links"), pills));
      }
    }));
    const changes = r.history.filter((h) => h.id).length;
    box.push(section("history", t("History"), "", (body) => {
      const ul = el("ul", "pp-list");
      for (const h of r.history.slice().reverse()) {
        const off = !(h.in_force && !h.undone);
        ul.append(item(h.what, [(h.at || "").replace("T", " "), h.id ? t("you") : t("source"), h.cite, h.undone ? t("undone") : (!h.in_force ? t("set aside") : "")].filter(Boolean).join(" · "), {
          cls: off ? "is-hidden" : "",
          menu: h.id && h.op !== "revert" && !off ? [t("What to do with this change"), [{ label: t("Back to this version (later changes are set aside)"), icon: "rotate-ccw", onSelect: () => revertTo(r.cbid, h.id) }]] : null,
        }));
      }
      body.append(ul);
      if (changes) body.append(acts(btn(t("Back to the sources' version"), () => revertTo(r.cbid, null), "", "rotate-ccw")));
    }));
    insp.replaceChildren(...box);
  }

  async function refreshRecord(id) {
    toast(t("Asking %(a)s for %(b)s…", { a: SRC[id.split(":")[0]] || id, b: id }));
    try {
      const r = await api("/api/db/refresh", { source: id });
      const ch = r.changed && r.changed[id];
      toast(ch && ch.length ? `${id}: ${ch.join("; ")}` : t("%(a)s: nothing changed at the source", { a: id }));
      afterChange();
    } catch (e) { toast(e.message); }
  }
  async function revertTo(cbid, to) {
    if (to == null && !(await window.CCUI.confirm(t("Set aside every change you made to this record? Undo brings them back."), { confirmLabel: t("Set aside") }))) return;
    try { const r = await api("/api/db/revert", { id: cbid, to }); setCan(r.can); toast(r.what); afterChange(); } catch (e) { toast(e.message); }
  }

  // ------------------------------------------------------------------ the change windows: every change needs a citation

  const cites = () => store.get("cites", []);
  function remember(c) { store.set("cites", [c, ...cites().filter((x) => x !== c)].slice(0, 8)); }
  function input(type, value, label, attrs) {
    const i = el("input");
    i.type = type; i.autocomplete = "off"; i.setAttribute("aria-label", label);
    if (value != null) i.value = value;
    for (const k in attrs || {}) i.setAttribute(k, attrs[k]);
    return i;
  }
  function selectOf(options, value, label) {
    const s = el("select");
    s.setAttribute("aria-label", label);
    for (const [v, l] of options) { const o = el("option", null, l); o.value = v; if (v === value) o.selected = true; s.append(o); }
    return s;
  }
  const numOf = (i) => (i.value.trim() === "" || isNaN(parseInt(i.value, 10)) ? null : parseInt(i.value, 10));
  // A window: rows of fields, then the citation (with the last ones used), Cancel and Save in the footer.
  function changeWindow(title, build, save, opts) {
    const m = window.CCUI.modal.open({ title, className: "mk-window pl-window" });
    const rowIn = (label, node, hint) => { const r = row(label, node, hint); m.body.append(r); return node; };
    const note = el("p", "mk-note");
    const ctx = { rowIn, body: m.body, check: () => check() };
    build(ctx);
    const cite = el("textarea");
    cite.rows = 2; cite.setAttribute("aria-label", t("Citation"));
    const cr = el("div", "mk-row mk-row-tall");
    const cl = el("span", "mk-label", t("Citation"));
    cl.append(el("span", "mk-hint", t("Where it comes from: a book and page, an article, a link.")));
    cr.append(cl, cite);
    m.body.append(cr);
    if (cites().length) {
      const s = selectOf([["", t("Choose one…")], ...cites().map((c, n) => [String(n), c.length > 60 ? c.slice(0, 58) + "…" : c])], "", t("A citation used before"));
      s.addEventListener("change", () => { if (s.value !== "") { cite.value = cites()[+s.value]; check(); } s.value = ""; });
      m.body.append(row(t("Used before"), s));
    }
    m.body.append(note);
    const cancel = el("button", "btn ghost", t("Cancel")), ok = el("button", "btn primary", (opts && opts.saveLabel) || t("Save"));
    cancel.type = "button"; ok.type = "button";
    cancel.addEventListener("click", m.close);
    m.footer.append(cancel, el("span", "spacer"), ok);
    function check() {
      const ready = ctx.valid ? ctx.valid() : true;
      ok.disabled = !(ready && cite.value.trim());
      note.textContent = ctx.preview ? ctx.preview() : "";
      note.hidden = !note.textContent;
    }
    m.body.addEventListener("input", check);
    m.body.addEventListener("change", check);
    async function go() {
      if (ok.disabled) { (cite.value.trim() ? m.body.querySelector("input, select") : cite).focus(); return; }
      ok.disabled = true;
      try { await save(ctx, cite.value.trim()); remember(cite.value.trim()); m.close(); }
      catch (e) { toast(e.message); ok.disabled = false; }
    }
    ok.addEventListener("click", go);
    m.dialog.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); go(); } });
    check();
    const first = m.body.querySelector("input, select, textarea");
    if (first) setTimeout(() => first.focus(), 30);
    return m;
  }
  async function send(ops, cite) {
    let last;
    for (const x of ops) last = await api("/api/db/edit", { id: x.id || S.rec.cbid, op: x.op, data: x.data, cite });
    if (last) { setCan(last.can); toast(t("Saved: %(a)s", { a: last.what })); }
    afterChange();
  }
  const yearsHint = t("Negative years are BC; empty: not known");
  function nameWindow() {
    const r = S.rec;
    changeWindow(t("A name for %(a)s", { a: r.title }), (c) => {
      c.lang = c.rowIn(t("Language"), selectOf([...LANGS, ["", t("no language")]], S.lang, t("Language")));
      c.name = c.rowIn(t("Name"), input("text", "", t("Name")));
      c.start = c.rowIn(t("Used from"), input("number", "", t("Used from"), { step: 1 }), yearsHint);
      c.end = c.rowIn(t("Used until"), input("number", "", t("Used until"), { step: 1 }));
      c.valid = () => !!c.name.value.trim();
      c.preview = () => {
        const y = yearOf(); if (y == null || !c.name.value.trim()) return "";
        const a = numOf(c.start), b = numOf(c.end), inside = (a == null || a <= y) && (b == null || y <= b);
        return inside && c.lang.value === S.lang ? t("On the map of %(a)s it shows as %(b)s: your name wins over the sources'.", { a: yr(y), b: c.name.value.trim() })
          : t("The map of %(a)s does not change: the name is for other years or another language.", { a: yr(y) });
      };
    }, (c, cite) => send([{ op: "name.add", data: { lang: c.lang.value, toponym: c.name.value.trim(), start: numOf(c.start), end: numOf(c.end) } }], cite));
  }
  function hideName(n) {
    changeWindow(t("Do not use %(a)s on maps", { a: n.toponym }), (c) => {
      c.body.append(el("p", "mk-note", t("The source keeps the name; your maps no longer use it. Give the reason as the citation.")));
    }, (c, cite) => send([{ op: "name.hide", data: { lang: n.lang, toponym: n.toponym } }], cite), { saveLabel: t("Hide the name") });
  }
  function datesWindow() {
    const r = S.rec;
    changeWindow(t("When %(a)s exists", { a: r.title }), (c) => {
      c.start = c.rowIn(t("From"), input("number", r.start ?? "", t("From"), { step: 1 }), yearsHint);
      c.end = c.rowIn(t("Until"), input("number", r.end ?? "", t("Until"), { step: 1 }), t("Empty: until today"));
      c.valid = () => (numOf(c.start) !== r.start || numOf(c.end) !== r.end) && !(numOf(c.start) != null && numOf(c.end) != null && numOf(c.start) > numOf(c.end));
    }, (c, cite) => {
      const ops = [];
      if (numOf(c.start) !== r.start) ops.push({ op: "field.set", data: { field: "start", value: numOf(c.start) } });
      if (numOf(c.end) !== r.end) ops.push({ op: "field.set", data: { field: "end", value: numOf(c.end) } });
      return send(ops, cite);
    });
  }
  function moveWindow(point) {
    const r = S.rec;
    changeWindow(t("Where %(a)s is", { a: r.title }), (c) => {
      c.lon = c.rowIn(t("Longitude"), input("number", point[0].toFixed(4), t("Longitude"), { step: "0.0001" }), t("East is positive"));
      c.lat = c.rowIn(t("Latitude"), input("number", point[1].toFixed(4), t("Latitude"), { step: "0.0001" }), t("North is positive"));
      c.valid = () => !isNaN(parseFloat(c.lon.value)) && !isNaN(parseFloat(c.lat.value));
      c.preview = () => (r.point ? t("Now at %(a)s.", { a: lonLatText(r.point[0], r.point[1]) }) : "");
    }, (c, cite) => send([{ op: "field.set", data: { field: "point", value: [parseFloat(c.lon.value), parseFloat(c.lat.value)] } }], cite));
  }
  // a town picked by its name (a capital, or the same place as…); the nearest come first
  function townSearch(c, label, start) {
    const q = c.rowIn(label, input("search", start ? start.title : "", label));
    const ul = el("ul", "pl-list pl-found");
    c.body.append(ul);
    c.pick = start ? { key: start.capital, title: start.title } : null;
    let timer;
    const run = async () => {
      const v = q.value.trim();
      if (!v) { ul.replaceChildren(); return; }
      const near = S.rec && S.rec.point ? "&near=" + S.rec.point.join(",") : "";
      let r; try { r = await api(`/api/db/places?q=${encodeURIComponent(v)}${near}`); } catch (e) { return; }
      ul.replaceChildren();
      for (const x of r.items.filter((i) => i.cbid !== S.rec.cbid)) {
        const li = el("li"), b = el("button", "pl-item" + (c.pick && c.pick.key === x.key ? " is-sel" : ""));
        b.type = "button";
        const words = el("span", "pl-item-words");
        words.append(el("span", "pl-item-name", x.title), el("span", "pl-item-sub", x.key + (x.lon != null ? " · " + lonLatText(x.lon, x.lat) : "")));
        b.append(words);
        b.addEventListener("click", () => { c.pick = { key: x.key, title: x.title }; q.value = x.title; ul.replaceChildren(); c.check(); });
        li.append(b); ul.append(li);
      }
      if (!ul.children.length) ul.append(el("li", "pl-empty", t("Nothing by that name.")));
    };
    q.addEventListener("input", () => { c.pick = null; clearTimeout(timer); timer = setTimeout(run, 200); });
  }
  function capitalWindow(given) {
    const r = S.rec;
    changeWindow(given ? t("Check a capital of %(a)s", { a: r.title }) : t("A capital of %(a)s", { a: r.title }), (c) => {
      townSearch(c, t("Capital"), given);
      c.start = c.rowIn(t("Capital from"), input("number", given ? given.start ?? "" : r.start ?? "", t("Capital from"), { step: 1 }), yearsHint);
      c.end = c.rowIn(t("Capital until"), input("number", given ? given.end ?? "" : r.end ?? "", t("Capital until"), { step: 1 }));
      c.valid = () => !!c.pick;
      c.preview = () => (c.pick ? t("%(a)s is marked as a capital on maps of %(b)s.", { a: c.pick.title, b: span(numOf(c.start), numOf(c.end)) || t("every year") }) : "");
    }, (c, cite) => send([{ op: "capital.add", data: { capital: c.pick.key, start: numOf(c.start), end: numOf(c.end) } }], cite));
  }
  function hideCapital(cap) {
    changeWindow(t("Do not use %(a)s as a capital", { a: cap.title }), (c) => {
      c.body.append(el("p", "mk-note", t("The source keeps it; your maps no longer mark it. Give the reason as the citation.")));
    }, (c, cite) => send([{ op: "capital.hide", data: { capital: cap.capital, start: cap.start, end: cap.end } }], cite), { saveLabel: t("Hide the capital") });
  }
  function sameWindow() {
    const r = S.rec;
    changeWindow(t("%(a)s: the same place as…", { a: r.title }), (c) => {
      townSearch(c, t("The other record"), null);
      c.valid = () => !!c.pick;
    }, (c, cite) => send([{ op: "match.same", data: { other: c.pick.key } }], cite));
  }
  function newTown(point) {
    changeWindow(t("A new town"), (c) => {
      c.name = c.rowIn(t("Name"), input("text", "", t("Name")));
      c.lang = c.rowIn(t("Language of the name"), selectOf([...LANGS, ["", t("no language")]], S.lang, t("Language of the name")));
      c.start = c.rowIn(t("From"), input("number", S.from ?? "", t("From"), { step: 1 }), yearsHint);
      c.end = c.rowIn(t("Until"), input("number", "", t("Until"), { step: 1 }), t("Empty: until today"));
      c.lon = c.rowIn(t("Longitude"), input("number", point[0].toFixed(4), t("Longitude"), { step: "0.0001" }), t("East is positive"));
      c.lat = c.rowIn(t("Latitude"), input("number", point[1].toFixed(4), t("Latitude"), { step: "0.0001" }), t("North is positive"));
      c.valid = () => !!c.name.value.trim() && !isNaN(parseFloat(c.lon.value)) && !isNaN(parseFloat(c.lat.value));
      c.preview = () => t("It joins your edits; Undo takes it back. Rivers and lakes are not drawn here: they come from the sources.");
    }, async (c, cite) => {
      const r = await api("/api/db/create", { name: c.name.value.trim(), lang: c.lang.value, point: [parseFloat(c.lon.value), parseFloat(c.lat.value)],
        start: numOf(c.start), end: numOf(c.end), cite });
      setCan(r.can);
      toast(t("Added: %(a)s", { a: c.name.value.trim() }));
      if (S.kind !== "places") { S.kind = "places"; saveFilters(); }
      await loadList(true);
      if (r.cbid) openRecord(r.cbid);
    }, { saveLabel: t("Add the town") });
  }

  // ------------------------------------------------------------------ undo, redo, the edit count

  function setCan(c) {
    if (!c) return;
    S.can = c;
    document.querySelectorAll('[data-pl="undo"]').forEach((b) => { b.disabled = !c.undo; });
    document.querySelectorAll('[data-pl="redo"]').forEach((b) => { b.disabled = !c.redo; });
    $("[data-saved]").textContent = c.edits === 1 ? t("1 change of yours, kept apart from the sources") : t("%(a)s changes of yours, kept apart from the sources", { a: c.edits });
  }
  async function step(dir) {
    try {
      const r = await api(dir < 0 ? "/api/db/undo" : "/api/db/redo", {});
      setCan(r.can);
      toast(r.edit ? (dir < 0 ? t("Undone: %(a)s", { a: r.what }) : t("Redone: %(a)s", { a: r.what })) : (dir < 0 ? t("Nothing to undo") : t("Nothing to redo")));
      afterChange();
    } catch (e) { toast(e.message); }
  }
  document.querySelectorAll('[data-pl="undo"]').forEach((b) => b.addEventListener("click", () => step(-1)));
  document.querySelectorAll('[data-pl="redo"]').forEach((b) => b.addEventListener("click", () => step(1)));
  function afterChange() {
    if (S.view === "records") { loadList(true); if (S.sel) openRecord(S.sel); }
    if (S.view === "review") loadReview(true);
    if (S.view === "gaps") { S.gaps = null; loadGaps(); }
    if (S.view === "sources") loadSources();
    loadCounts();
  }
  async function loadCounts() {
    try { setCan(await api("/api/db/can")); } catch (e) { /* not built yet */ }
  }

  // ------------------------------------------------------------------ To review: the queue left, the points on the map, the choice right

  async function loadReview(keep) {
    if (S.broken) return;
    let r;
    try { r = await api("/api/db/review"); } catch (e) { $("[data-queue]").replaceChildren(el("li", "pl-empty", e.message)); return; }
    S.review = r.items;
    const f = S.rfilter;
    const items = S.review.filter((q) => f === "all" || (f === "multi" && q.candidates.length > 1) || (f === "far" && q.km > 3) || (f === "import" && q.kind === "import"));
    setCount("review", r.total === 1 ? t("1 to decide") : t("%(a)s to decide", { a: (r.total || 0).toLocaleString() }));
    const ul = $("[data-queue]");
    ul.replaceChildren();
    for (const q of items.slice(0, 300)) {
      const li = el("li"), b = el("button", "pl-item" + (q.key === S.rsel ? " is-sel" : ""));
      b.type = "button"; b.dataset.k = q.key;
      const words = el("span", "pl-item-words");
      words.append(el("span", "pl-item-name", (q.titles || {})[q.record] || q.record),
        el("span", "pl-item-sub", q.kind === "import" ? t("your import") : "≈ " + q.candidates.map((c) => (q.titles || {})[c] || c).join(", ")));
      b.append(words);
      if (q.km != null) b.append(el("span", "pl-item-tags", `${q.km} km`));
      b.addEventListener("click", () => openReview(q.key));
      li.append(b); ul.append(li);
    }
    if (!items.length) { ul.append(el("li", "pl-empty", t("Nothing to review: every match is decided."))); S.ritem = null; drawReviewPanel(); drawMap(); return; }
    if (!keep || !items.some((q) => q.key === S.rsel)) openReview(items[0].key); else openReview(S.rsel);
  }
  $$("[data-r]").forEach((b) => b.addEventListener("click", () => {
    S.rfilter = b.dataset.r;
    $$("[data-r]").forEach((x) => x.classList.toggle("is-on", x === b));
    loadReview();
  }));
  async function openReview(key) {
    S.rsel = key;
    $$("[data-queue] [data-k]").forEach((b) => b.classList.toggle("is-sel", b.dataset.k === key));
    try { S.ritem = await api("/api/db/review/item?key=" + encodeURIComponent(key)); } catch (e) { loadReview(); return; }
    fit(reviewBox());
    drawReviewPanel();
  }
  function reviewBox() {
    const it = S.ritem;
    const pts = it ? [it.a, ...it.b].filter((c) => c.point).map((c) => c.point) : [];
    if (!pts.length) return WORLD;
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const pad = Math.max(0.05, (Math.max(...xs) - Math.min(...xs)) * 0.3, (Math.max(...ys) - Math.min(...ys)) * 0.3);
    return [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad];
  }
  function drawReviewMap() {
    const it = S.ritem;
    if (!it) return;
    const all = [it.a, ...it.b];
    const lines = sv("g", { class: "pl-dots" });
    for (const c of it.b) if (c.point && it.a.point) lines.append(sv("line", { class: "pl-link-line", x1: X(it.a.point[0]), y1: Y(it.a.point[1]), x2: X(c.point[0]), y2: Y(c.point[1]) }));
    all.forEach((c, i) => {
      if (!c.point) return;
      lines.append(sv("circle", { class: `pl-dot pl-cand-${Math.min(i, 3)}`, cx: X(c.point[0]), cy: Y(c.point[1]), r: 8 }));
      const tx = sv("text", { class: "pl-label is-sel", x: X(c.point[0]) + 11, y: Y(c.point[1]) + 4 });
      tx.textContent = (i ? i + " · " : "") + (c.title || c.id);
      lines.append(tx);
    });
    svg.append(lines);
  }
  function drawReviewPanel() {
    const it = S.ritem;
    if (!it) { head(t("To review"), ""); insp.replaceChildren(el("p", "pp-hint", t("Nothing to review: every match is decided."))); return; }
    const imp = it.kind === "import";
    head(imp ? t("Your import: %(a)s", { a: it.a.title }) : t("%(a)s: which place is it?", { a: it.a.title }), t("%(a)s of %(b)s · %(c)s", { a: it.position, b: it.total, c: it.reason }));
    const card = (c, i) => {
      const d = el("div", "pl-card" + (i ? " is-cand" : ""));
      const h = el("div", "pl-card-head");
      h.append(el("span", `pl-swatch pl-cand-${Math.min(i, 3)}`), el("strong", null, (i ? i + " · " : "") + (c.title || c.id)));
      d.append(h, el("span", "pl-item-sub", [c.source + " " + c.id.split(":").slice(1).join(":"), c.km != null ? `${c.km} km` : "", span(...c.years) || t("no years (today)")].filter(Boolean).join(" · ")));
      if (c.names.length) d.append(el("span", "pl-item-sub", t("Names: %(a)s", { a: c.names.join(", ") })));
      if (c.types.length) d.append(el("span", "pl-item-sub", c.types.join(", ")));
      if (c.with.length) d.append(el("span", "pl-item-sub", t("Already one place with %(a)s", { a: c.with.join(", ") })));
      if (c.cite) d.append(el("span", "pl-item-sub", t("Citation: %(a)s", { a: c.cite })));
      return d;
    };
    const box = [card(it.a, 0), ...it.b.map((c, i) => card(c, i + 1))];
    const acts = el("div", "pl-decide");
    it.b.forEach((c, i) => acts.append(btn(t("%(n)s · The same place as %(a)s", { n: i + 1, a: c.title || c.id }), () => decide("same", c.id), i ? "" : "primary")));
    if (imp) acts.append(btn(t("A · A new place"), () => decide("new")), btn(t("R · Refuse"), () => decide("reject")));
    else acts.append(btn(t("D · Different places"), () => decide("different")));
    acts.append(btn(t("S · Skip for now"), () => moveReview(1), "btn-ghost"));
    box.push(acts, el("p", "pp-hint", t("Kept in your changes: the next build keeps your decision, and Undo takes it back.")));
    insp.replaceChildren(...box);
  }
  async function decide(d, other) {
    const it = S.ritem;
    if (!it) return;
    try {
      const r = await api("/api/db/decide", { key: it.key, decision: d, other: other || null,
        cite: d === "same" ? `the same place: ${it.a.id} and ${other}, checked in the place database` : "" });
      setCan(r.can); toast(r.what || t("Decided"));
      const i = S.review.findIndex((q) => q.key === it.key);
      S.rsel = (S.review[i + 1] || {}).key; loadReview(true);
    } catch (e) { toast(e.message); }
  }
  function moveReview(stepBy) {
    const keys = $$("[data-queue] [data-k]").map((b) => b.dataset.k);
    const i = keys.indexOf(S.rsel), k = keys[Math.min(Math.max(i + stepBy, 0), keys.length - 1)];
    if (k) openReview(k);
  }

  // ------------------------------------------------------------------ Gaps and Sources: plain pages in the middle

  const page = $("[data-page]");
  function card(title, ...kids) { const c = el("section", "pl-page-card"); c.append(el("h2", null, title), ...kids); return c; }
  async function loadGaps() {
    if (S.broken) return;
    const y = S.from ?? S.to;
    if (y == null) { page.replaceChildren(el("p", "pl-empty", t("Choose a year (From the year) and a region: Gaps shows what a map of them would miss."))); return; }
    if (!S.gaps) {
      page.replaceChildren(el("p", "pl-empty", t("Looking at what the map of %(a)s would show…", { a: yr(y) })));
      const p = new URLSearchParams({ lang: S.lang, year: y });
      p.set("region", S.region && S.region !== "own" ? S.region : (S.bbox || WORLD).join(","));
      try { S.gaps = await api("/api/db/gaps?" + p); } catch (e) { page.replaceChildren(el("p", "pl-empty", e.message)); return; }
    }
    const g = S.gaps, c = g.counts, cc = c.config;
    const top = el("div", "pl-page-head");
    top.append(el("h1", null, t("What is missing for %(a)s, %(b)s", { a: g.region, b: yr(g.year) })),
      el("p", "mk-note", t("Only what the map would show. Each row is put right here, with a citation; nothing fills itself in.")));
    const counts = el("div", "pl-gapcounts");
    for (const [n, label] of [[c.capitals, t("states without a sourced capital")], [c.untranslated, t("towns with no name in %(a)s", { a: langName(g.lang) })],
      [c.undated, t("well-known towns with no sourced date")], [c.review, t("matches to review")], [cc.unverified + cc.conflict, t("rows of your tables not checked")]]) {
      const d = el("div", "pl-gapcount"); d.append(el("strong", null, String(n)), el("span", null, label)); counts.append(d);
    }
    const open = async (cbid, then) => { showView("records"); await openRecord(cbid); if (then) then(); };
    const list = (rows) => { const ul = el("ul", "pp-list pp-lines"); rows.forEach((r) => ul.append(r)); return ul; };
    const line = (name, sub, label, fn) => {
      const li = el("li", "pp-item"), words = el("span", "pl-item-words");
      words.append(el("span", "pl-item-name", name), el("span", "pl-item-sub", sub || ""));
      li.append(words);
      if (fn) li.append(btn(label, fn));
      return li;
    };
    page.replaceChildren(top, counts,
      card(t("States without a sourced capital"), g.capitals.length ? list(g.capitals.map((x) => line(x.state, x.why + (x.config ? " · " + t("your tables have one, not checked") : ""), x.config ? t("Check it") : t("Add the capital"),
        x.cbid ? () => open(x.cbid, () => capitalWindow(null)) : null))) : el("p", "mk-note", t("Every state has one."))),
      card(t("No name in %(a)s", { a: langName(g.lang) }), g.untranslated.length ? list(g.untranslated.slice(0, 80).map((x) => line(x.on_map || x.title, "", t("Add a name"), () => open(x.cbid, nameWindow))))
        : el("p", "mk-note", t("None."))),
      card(t("Well-known towns with no sourced date"), g.undated.length ? list(g.undated.slice(0, 80).map((x) => line(x.title, t("They show only on maps of today."), t("Add the years"), () => open(x.cbid, datesWindow))))
        : el("p", "mk-note", t("None."))));
  }
  async function loadSources() {
    if (S.broken) return;
    let s;
    try { s = await api("/api/db/sources"); } catch (e) { page.replaceChildren(el("p", "pl-empty", e.message)); return; }
    const ul = el("ul", "pp-list pp-lines");
    const line = (name, count, sub, refresh, label) => {
      const li = el("li", "pp-item"), words = el("span", "pl-item-words");
      words.append(el("span", "pl-item-name", name), el("span", "pl-item-sub", [count != null ? t("%(a)s records", { a: (count || 0).toLocaleString() }) : "", sub].filter(Boolean).join(" · ")));
      li.append(words);
      if (refresh) li.append(btn(label, async (e) => {
        const b = e.currentTarget; b.disabled = true;
        toast(t("Asking %(a)s again…", { a: name }));
        try { const r = await api("/api/db/refresh", { source: refresh }); const n = r.changed ? Object.keys(r.changed).length : null;
          toast(n === null ? t("Imported again; your changes stay") : t("%(a)s records changed; your changes stay", { a: n })); loadSources(); loadCounts(); }
        catch (err) { toast(err.message); } finally { b.disabled = false; }
      }, "", "refresh-cw"));
      ul.append(li);
    };
    const wd = Object.entries(s.datasets).filter(([f]) => f.startsWith("wikidata-"));
    line("Pleiades", s.counts.pleiades, "CC BY 3.0 · " + s.versions.pleiades, "pleiades", t("Import again"));
    line("Natural Earth", s.counts.ne, t("public domain") + " · " + s.versions.ne, "natural_earth", t("Import again"));
    line("Cliopatria (Seshat)", s.counts.clio, "CC BY 4.0 · " + s.versions.clio, "cliopatria", t("Import again"));
    line(t("Wikidata (referenced statements only)"), s.counts.wd, "CC0 · " + (wd.map(([, m]) => `${m.region} ${m.built}`).join(", ") || t("not asked yet")), "wikidata", t("Ask again"));
    for (const [f, m] of wd) line(`Wikidata · ${m.region}`, null, `${m.built}${m.dropped ? " · " + t("%(a)s unreferenced left out", { a: m.dropped }) : ""}`, f.replace(".lpf.json", ""), t("Ask again"));
    line(t("Your changes"), null, t("%(a)s, kept through every refresh", { a: s.edits }), null);
    if (s.counts.imp) line(t("Your imports and drawn towns"), s.counts.imp, "", null);

    // import: the rows wait in To review
    const imp = el("div");
    const file = input("file", null, t("File"), { accept: ".csv,.tsv,.txt,.geojson,.json" });
    const name = input("text", "", t("Name of the import"));
    const lang = selectOf([["", t("no language")], ...LANGS], S.lang, t("Language of the names"));
    const cite = input("text", "", t("Citation for every row"));
    imp.append(el("p", "mk-note", t("Every row needs a name, a place (lon and lat, or a GeoJSON point) and a citation (a column, or one for the whole file). The rows wait in To review: nothing enters before you accept it.")),
      row(t("File"), file), row(t("Name of the import"), name), row(t("Language of the names"), lang), row(t("Citation for every row"), cite, t("Unless the file has a citation column")));
    const go = btn(t("Import to review"), async () => {
      const f = file.files[0];
      if (!f) return toast(t("Choose a file."));
      go.disabled = true;
      try {
        const r = await api("/api/db/import", { text: await f.text(), format: /\.(geo)?json$/i.test(f.name) ? "geojson" : "csv",
          name: name.value || f.name.replace(/\.[^.]+$/, ""), cite: cite.value, lang: lang.value });
        toast(t("%(a)s rows wait in To review", { a: r.waiting }) + (r.problems.length ? " · " + t("%(a)s left out: %(b)s", { a: r.problems.length, b: r.problems.slice(0, 2).join("; ") }) : ""));
        loadCounts();
      } catch (e) { toast(e.message); } finally { go.disabled = false; }
    }, "primary", "upload");
    imp.append(go);
    if (s.pending.length) imp.append(el("p", "mk-note", t("Waiting: %(a)s", { a: s.pending.map((p) => `${p.name} (${p.count})`).join(", ") })));

    const exp = el("div");
    const fmt = selectOf([["lpf", "Linked Places (LPF)"], ["geojson", "GeoJSON"], ["csv", "CSV"]], "lpf", t("Format"));
    const what = selectOf([["places", t("Places")], ["states", t("States")], ["all", t("Everything")]], "places", t("What"));
    const area = selectOf([["region", regionLabel()], ["all", t("The whole world")]], S.bbox ? "region" : "all", t("Where"));
    const link = el("a", "btn btn-sm");
    link.append(icon("download"), " ", t("Export"));
    link.setAttribute("download", "");
    const setLink = () => {
      const p = new URLSearchParams({ format: fmt.value, kind: what.value });
      if (area.value === "region" && S.bbox) p.set("bbox", S.bbox.join(","));
      link.href = MOUNT + "/api/db/export?" + p;
    };
    [fmt, what, area].forEach((x) => x.addEventListener("change", setLink)); setLink();
    exp.append(el("p", "mk-note", t("The records with your changes applied, each with its sources' ids.")), row(t("Format"), fmt), row(t("What"), what), row(t("Where"), area), link);

    const top = el("div", "pl-page-head");
    top.append(el("h1", null, t("Sources")), el("p", "mk-note", t("Built %(a)s · kept in %(b)s", { a: s.built.built || "", b: s.where })));
    page.replaceChildren(top, card(t("Where the records come from"), ul,
      el("p", "mk-note", t("Pleiades, Natural Earth and Cliopatria are imported again from their pinned files."))),
    Object.assign(card(t("Import a CSV or GeoJSON file"), imp), { id: "pl-import" }), Object.assign(card(t("Export"), exp), { id: "pl-export" }));
  }

  // ------------------------------------------------------------------ views, the ⋯ menu, the keys

  function showView(v) {
    S.view = VIEWS.some((x) => x[0] === v) ? v : "records";
    store.set("view", S.view);
    const pageView = S.view === "gaps" || S.view === "sources";
    stage.hidden = pageView; page.hidden = !pageView;
    root.classList.toggle("is-page-view", pageView);
    drawFilters();
    $("[data-count]").textContent = counts[S.view === "review" ? "review" : "records"] || "";
    if (S.view === "records") { if (!S.items.length) loadList(); else { fit(S.bbox || WORLD); } if (S.rec) drawRecord(); else emptyPanel(); }
    if (S.view === "review") loadReview(true);
    if (S.view === "gaps") loadGaps();
    if (S.view === "sources") loadSources();
    if (!pageView) requestAnimationFrame(drawMap);
  }
  function keysWindow() {
    const m = window.CCUI.modal.open({ title: t("Keyboard keys"), className: "mk-window" });
    const rows = [["J / K", t("The next or the previous record")], ["/", t("Find a record")], ["N", t("Add a name to the open record")],
      ["1 2 3", t("To review: the same place as the first, second or third")], ["D", t("To review: different places")], ["A / R", t("To review: accept or refuse an import")],
      ["S", t("To review: skip for now")], ["Ctrl+Z", t("Undo")], ["Ctrl+Shift+Z", t("Redo")], ["Ctrl+S", t("Save, in a change window")]];
    for (const [k, l] of rows) { const kb = el("kbd", "pl-kbd", k); m.body.append(row(l, kb)); }
    const done = el("button", "btn ghost", t("Done"));
    done.type = "button"; done.addEventListener("click", m.close);
    m.footer.append(el("span", "spacer"), done);
  }
  $('[data-pl="more"]').addEventListener("click", (e) => window.CCUI.menu.open({ anchor: e.currentTarget, entries: [
    { label: t("Import a file"), icon: "upload", onSelect: async () => { showView("sources"); setTimeout(() => { const n = document.getElementById("pl-import"); if (n) n.scrollIntoView(); }, 300); } },
    { label: t("Export"), icon: "download", onSelect: () => { showView("sources"); setTimeout(() => { const n = document.getElementById("pl-export"); if (n) n.scrollIntoView(); }, 300); } },
    { label: t("Open the map maker"), icon: "pencil-ruler", onSelect: () => { location.href = "/atlas/maker"; } },
    null,
    { label: t("Keyboard keys"), icon: "keyboard", onSelect: keysWindow }] }));

  document.addEventListener("keydown", (e) => {
    if (window.CCUI.modal && window.CCUI.modal.isOpen()) return;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
    const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    if (mod && k === "z" && !typing) { e.preventDefault(); step(e.shiftKey ? 1 : -1); return; }
    if (mod && k === "y" && !typing) { e.preventDefault(); step(1); return; }
    if (typing || mod || e.altKey) return;
    if (e.key === "Escape" && S.tool !== "select") { setTool("select"); return; }
    if (S.view === "records") {
      if (k === "j" || k === "k") {
        const list = S.items.slice(0, 300), i = list.findIndex((x) => x.cbid === S.sel);
        const n = list[Math.min(Math.max(i + (k === "j" ? 1 : -1), 0), list.length - 1)];
        if (n) openRecord(n.cbid);
      } else if (k === "n" && S.rec) nameWindow();
    } else if (S.view === "review" && S.ritem) {
      const it = S.ritem;
      if ("123".includes(e.key) && it.b[+e.key - 1]) decide("same", it.b[+e.key - 1].id);
      else if (k === "d" && it.kind !== "import") decide("different");
      else if (k === "s") moveReview(1);
      else if (k === "a" && it.kind === "import") decide("new");
      else if (k === "r" && it.kind === "import") decide("reject");
      else if (k === "j" || k === "k") moveReview(k === "j" ? 1 : -1);
    }
  });

  (async function start() {
    let r;
    try { r = await api("/api/db/context"); } catch (e) {
      S.broken = true;
      const none = /not been built/.test(e.message);
      const say = none ? t("The place database is not built yet. On this computer run ./run.sh atlas-setup; on the server, sudo curodav-ctl atlas install.") : e.message;
      $("[data-list]").replaceChildren(el("li", "pl-empty", say));
      setCount("records", none ? t("Not built yet") : "");
      head(t("No place database"), "");
      insp.replaceChildren(el("p", "pp-hint", say));
      drawFilters(); return;
    }
    S.regions = r.regions || {}; S.areas = r.areas || {};
    if (S.region && S.region !== "own" && !S.regions[S.region]) { S.region = ""; S.bbox = null; }
    if (S.region && S.region !== "own") S.bbox = S.areas[S.region] || S.bbox;
    setCan(r.can);
    drawFilters(); setTool("select");
    fit(S.bbox || WORLD);
    emptyPanel();
    showView(S.view);
    if (S.view !== "records") loadList();
  })();
})();
