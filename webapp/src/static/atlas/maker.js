// The map maker (templates/atlas_maker.html) on Atlas's engine, reached through /atlas/maker/app/api (atlas/page.py).
// The map is the engine's map.yaml: config() writes it from the panels and fromConfig() reads it back. Every change is
// saved to C: > Maps (/api/maker/update) and drawn again (/api/maker/render). The drawing tools turn clicks on the
// preview into longitude and latitude (/api/maker/lonlat) and add places, routes and areas to this map only.
(function () {
  "use strict";
  const root = document.querySelector("[data-maker]");
  if (!root) return;
  const MOUNT = root.dataset.mount;
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  // The fields of Titles and wording and of Export live in a window while it is open, outside root.
  const boxes = () => [root, ...document.querySelectorAll(".mk-window")];
  const $ = (sel, box) => (box ? box.querySelector(sel) : boxes().map((b) => b.querySelector(sel)).find(Boolean) || null);
  const $$ = (sel, box) => (box ? Array.from(box.querySelectorAll(sel)) : boxes().flatMap((b) => Array.from(b.querySelectorAll(sel))));
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const icon = (name) => window.CCUI.icon(name);
  const toast = (m) => window.CCUI.toast(m);

  const BUILTIN = ["states", "cities", "rivers", "lakes", "mountains", "deserts", "points"];
  const DEFAULT = (k) => (k === "points" ? "none" : "main");
  const WORDS = ["title", "subtitle", "description"];
  const EDITS = ["rename", "alt", "rank", "position", "colors", "symbol"];
  const SHOWN = 300;
  const POSITIONS = [["right", t("Right")], ["left", t("Left")], ["top", t("Above")], ["bottom", t("Below")], ["top-right", t("Above right")],
    ["top-left", t("Above left")], ["bottom-right", t("Below right")], ["bottom-left", t("Below left")]];
  const WAYS = { landscape: t("landscape"), portrait: t("portrait"), Square: t("Square"), Wide: t("Wide") };
  const PALETTE = ["#9E2B1E", "#C2552B", "#D9A441", "#6B8E3A", "#2F6B5E", "#2E5C8A", "#4B3F8C", "#7A3E6E", "#5A4632", "#333333",
                   "#E8D9B5", "#F3EEDF", "#CFE0E8", "#B9D79E", "#EFE7A9", "#C9A3AA", "#A7C4D9", "#D8C6A5", "#FFFFFF", "#000000"];

  const state = {
    kinds: {}, order: BUILTIN.slice(), catalog: null, regions: {}, pages: [], styles: [], symbols: [], fonts: [],
    region: "", year: -300, lang: "en", page: "A4_landscape", legend: "", inset: "", relief: null, style: "auto",
    mapType: "mixed", accent: "", grey: false, folder: null, dirty: false, base: null,
    auto: { title: true, subtitle: true, description: true }, picked: null, render: null,
    tool: "move", drawing: [], zoom: 1, pan: [0, 0],
    exp: { what: "map", format: "png", xpage: "", dpi: "300", background: "page", colours: "full", coords: "none" },
  };
  const history = { stack: [], pos: -1, restoring: false };

  async function api(path, body) {
    const r = await fetch(MOUNT + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => ({ error: "HTTP " + r.status }));
    if (!r.ok) throw Object.assign(new Error(j.error || "HTTP " + r.status), { status: r.status });
    return j;
  }
  const yearText = (y) => {
    y = parseInt(y, 10);
    if (isNaN(y)) return "";
    if (state.lang === "ro") return y < 0 ? `${-y} î.Hr.` : (y < 1000 ? `${y} d.Hr.` : `${y}`);
    return y < 0 ? `${-y} BC` : (y < 1000 ? `AD ${y}` : `${y}`);
  };
  // Notices are toasts (István 2026-12-12): only what went wrong is told; drawing and reading show on the map itself.
  const setStatus = (text, bad) => { if (bad) toast(text); };

  // ------------------------------------------------------------------ small controls: segmented choices, pickers, colours

  function seg(name, value) {
    $$(`[data-seg="${name}"] .seg-btn`).forEach((b) => {
      b.classList.toggle("active", b.dataset.val === String(value));
      b.setAttribute("aria-pressed", b.dataset.val === String(value) ? "true" : "false");
    });
  }
  function onSeg(name, fn) {
    $$(`[data-seg="${name}"] .seg-btn`).forEach((b) => b.addEventListener("click", () => { seg(name, b.dataset.val); fn(b.dataset.val); }));
  }
  // Every row of segmented choices shows as a dropdown: the buttons stay, hidden, and the menu presses them.
  function asDropdown(g) {
    if (g.dataset.dropdown || g.classList.contains("mk-tabs")) return;
    g.dataset.dropdown = "1";
    const b = el("button", "mk-pick");
    const txt = el("span");
    b.type = "button";
    b.setAttribute("aria-label", g.getAttribute("aria-label") || "");
    b.append(txt, icon("chevron-down"));
    const opts = () => $$(".seg-btn", g);
    const draw = () => { const on = opts().find((x) => x.classList.contains("active")); txt.textContent = on ? on.textContent.trim() : ""; };
    b.addEventListener("click", () => choose(b, opts().map((x, n) => ({ value: n, label: x.textContent.trim(), on: x.classList.contains("active") })),
      (n) => { opts()[n].click(); draw(); }));
    new MutationObserver(draw).observe(g, { attributes: true, subtree: true, attributeFilter: ["class"] });
    g.hidden = true;
    g.before(b);
    draw();
  }
  const dropdowns = (box) => box.querySelectorAll(".mk-seg").forEach(asDropdown);
  new MutationObserver((list) => list.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.matches(".mk-seg")) asDropdown(n); dropdowns(n); } })))
    .observe(document.body, { childList: true, subtree: true });
  dropdowns(document);

  function pickText(name, text) { const b = $(`[data-pick="${name}"] [data-pick-text]`); if (b) b.textContent = text; }

  // A list to choose from, with a find box when it is long.
  function choose(anchor, entries, onPick, find) {
    window.CCUI.menu.open({ anchor, matchWidth: true, find: find ? t("Find") : undefined,
      entries: entries.map((e) => (e ? { label: e.label, checked: !!e.on, onSelect: () => onPick(e.value) } : null)) });
  }

  // A colour: twenty swatches and the hex code, in one floating panel.
  function colourButton(box, get, set, allowNone) {
    const b = el("button", "mk-colour");
    b.type = "button";
    const dot = el("span", "mk-dot");
    const txt = el("span", "mk-colour-text");
    b.append(dot, txt);
    const draw = () => {
      const v = get();
      dot.style.background = v || "transparent";
      dot.classList.toggle("is-none", !v);
      txt.textContent = v || t("As the style");
    };
    b.addEventListener("click", () => {
      window.CCUI.menu.open({ anchor: b, ariaLabel: t("Colour"), className: "mk-colour-menu", render(panel) {
        const grid = el("div", "mk-swatches");
        for (const c of PALETTE) {
          const s = el("button", "mk-swatch");
          s.type = "button"; s.style.background = c; s.title = c; s.setAttribute("aria-label", c);
          s.addEventListener("click", () => { set(c); draw(); window.CCUI.menu.close(); });
          grid.append(s);
        }
        const hex = el("input", "mk-hex");
        hex.type = "text"; hex.value = get() || ""; hex.setAttribute("aria-label", t("Colour code, like #9E2B1E")); hex.maxLength = 7;
        hex.addEventListener("keydown", (e) => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          const v = hex.value.trim().replace(/^([0-9a-f]{6})$/i, "#$1");
          if (/^#[0-9a-f]{6}$/i.test(v)) { set(v.toUpperCase()); draw(); window.CCUI.menu.close(); }
        });
        const foot = el("div", "mk-colour-foot");
        foot.append(hex);
        if (allowNone) {
          const none = el("button", "btn btn-sm btn-ghost", t("As the style"));
          none.type = "button";
          none.addEventListener("click", () => { set(""); draw(); window.CCUI.menu.close(); });
          foot.append(none);
        }
        panel.append(grid, foot);
      } });
    });
    draw();
    box.replaceChildren(b);
    return draw;
  }

  // ------------------------------------------------------------------ what the map shows (the Places panel)

  function kind(k) {
    if (!state.kinds[k]) state.kinds[k] = { on: DEFAULT(k) !== "none", mode: DEFAULT(k), sel: new Set(), adds: [], filter: "", open: false,
      edits: { rename: {}, alt: {}, rank: {}, position: {}, colors: {}, symbol: {}, nolabel: [] }, look: { name: "", style: {} }, window: null, pending: null };
    return state.kinds[k];
  }
  BUILTIN.forEach(kind);
  const isLib = (k) => !BUILTIN.includes(k);
  const items = (k) => (state.catalog && state.catalog.kinds[k]) || [];
  const typeInfo = (k) => (state.catalog && state.catalog.types && state.catalog.types[k]) || {};
  const pointish = (k) => ["cities", "points"].includes(k) || (isLib(k) && typeInfo(k).geometry === "point");

  function allowed(k) {
    const mt = state.catalog && state.catalog.map_types && state.catalog.map_types[state.mapType];
    if (!mt || mt.allows === "all") return true;
    return mt.allows.includes(k) || (isLib(k) && mt.allows.includes("library"));
  }
  function applyMode(k) {
    const s = kind(k), list = items(k);
    if (s.mode === "all") s.sel = new Set(list.map((i) => String(i.id)));
    else if (s.mode === "main") s.sel = new Set(list.filter((i) => i.main).map((i) => String(i.id)));
    else if (s.mode === "none") s.sel = new Set();
    else { const ids = new Set(list.map((i) => String(i.id))); s.sel = new Set([...s.sel].filter((id) => ids.has(id))); }
  }
  function resolvePending(k) {
    const s = kind(k), v = s.pending;
    if (!v) return;
    const list = items(k), str = (a) => (a || []).map(String);
    if (v.only) s.sel = new Set(str(v.only));
    else {
      const base = v.from === "all" ? list : list.filter((i) => i.main), ex = new Set(str(v.except));
      s.sel = new Set([...base.map((i) => String(i.id)).filter((id) => !ex.has(id)), ...str(v.also)]);
    }
    s.pending = null;
  }

  function extras(k) {
    const s = kind(k), e = s.edits, x = {};
    for (const f of EDITS) if (Object.keys(e[f]).length) x[f] = e[f];
    if (e.nolabel.length) x.nolabel = e.nolabel;
    if (s.look.name) x.name = s.look.name;
    if (Object.keys(s.look.style).length) x.style = s.look.style;
    return x;
  }
  function showBase(k) {
    const s = kind(k), list = items(k), add = s.adds.length ? { add: s.adds } : null;
    if (!s.on) return "none";
    if (!list.length && !add) return s.mode === "all" ? "all" : (s.mode === "none" ? "none" : "main");
    if (!s.sel.size && !add) return "none";
    const idOf = new Map(list.map((i) => [String(i.id), i.id]));
    if ((s.mode === "main" || s.mode === "all") && !add) return s.mode;
    if (s.mode === "main" || s.mode === "all") return { from: s.mode, ...add };
    if (!s.sel.size) return { only: [], ...add };
    const main = new Set(list.filter((i) => i.main).map((i) => String(i.id)));
    const also = [...s.sel].filter((id) => !main.has(id)), except = [...main].filter((id) => !s.sel.has(id));
    if (!also.length && !except.length) return add ? { ...add } : "main";
    if (also.length + except.length <= s.sel.size) {
      const v = {};
      if (except.length) v.except = except.map((id) => idOf.get(id));
      if (also.length) v.also = also.map((id) => idOf.get(id));
      return { ...v, ...add };
    }
    return { only: [...s.sel].map((id) => idOf.get(id)), ...add };
  }
  function showValue(k) {
    const v = showBase(k), w = kind(k).window, ex = extras(k);
    if (v === "none" || (!w && !Object.keys(ex).length)) return v;
    const o = typeof v === "string" ? { from: v === "all" ? "all" : "main" } : { ...v };
    Object.assign(o, ex);
    if (w) o.window = w;
    return o;
  }

  function kindLabel(k) { return (state.catalog && state.catalog.labels[k]) || k; }

  // ------------------------------------------------------------------ the layers tree, Add a layer and the right panel
  // Laid out like the Documents editor (István 2026-12-12): the left lists the map and the layers on it, with the places, routes
  // and areas drawn by hand folding under their layer; the right shows the whole map's settings, or the picked layer's or place's.

  const KIND_ICONS = { states: "flag", cities: "landmark", rivers: "spline", lakes: "droplet", mountains: "mountain", deserts: "sun", points: "circle-dot",
    battle: "swords", people: "users", route: "route", region: "pentagon" };
  const kindIcon = (k) => KIND_ICONS[k] || ({ line: "route", polygon: "pentagon" }[typeInfo(k).geometry] || "map-pin");
  const view = { what: "map", k: "", n: -1 };
  const folded = new Set();
  // A layer is listed while it shows something: one of its places, or one drawn by hand.
  const listed = (k) => { const s = kind(k); return s.on && allowed(k) && (s.sel.size > 0 || s.adds.length > 0); };
  const MODES = () => [["main", t("The main ones")], ["all", t("All")], ["custom", t("Chosen by hand")]];
  const modeName = (m) => (MODES().find((x) => x[0] === m) || MODES()[0])[1];
  function untranslated(k) {
    if (!state.catalog || state.lang === "en") return [];
    const s = kind(k);
    return items(k).filter((i) => i.untranslated && s.sel.has(String(i.id)) && !s.edits.rename[String(i.id)]);
  }
  const addName = (a) => a.label || (a.names && (a.names[state.lang] || Object.values(a.names)[0])) || a.name || "?";
  function addWhere(a) {
    const deg = (v, pos, neg) => `${Math.abs(v).toFixed(1)}°${v < 0 ? neg : pos}`;
    if (a.at) return `${deg(a.at[0], "E", "W")} ${deg(a.at[1], "N", "S")}`;
    return a.through ? t("%(n)s stops", { n: a.through.length }) : a.outline ? t("%(n)s corners", { n: a.outline.length }) : "";
  }
  const addIcon = (a) => (a.at ? "map-pin" : a.through ? "route" : "pentagon");
  function layerSum(k) {
    const s = kind(k), list = items(k), bits = [];
    if (!state.catalog) return "";
    if (list.length && (s.sel.size || !s.adds.length)) bits.push(modeName(s.mode), t("%(a)s of %(b)s", { a: s.sel.size, b: list.length }));
    else if (!s.adds.length) bits.push(t("None here in this year"));
    if (s.adds.length) bits.push(t("%(n)s drawn by hand", { n: s.adds.length }));
    const u = untranslated(k).length;
    if (u) bits.push(t("%(n)s without Romanian", { n: u }));
    return bits.join(" · ");
  }
  function mapTypeName() { const mt = state.catalog && state.catalog.map_types && state.catalog.map_types[state.mapType]; return mt ? mt.name : ""; }

  function treeButton(ic, name, sum, on) {
    const b = el("button", "mk-layer" + (on ? " is-on" : ""));
    b.type = "button";
    if (on) b.setAttribute("aria-current", "true");
    const i = el("span", "mk-layer-icon"); i.append(icon(ic));
    const w = el("span", "mk-layer-words"); w.append(el("span", "mk-layer-name", name), el("span", "mk-layer-sum", sum));
    b.append(i, w);
    return b;
  }
  function moreButton(label, entries) {
    const b = el("button", "icon-btn mk-row-more");
    b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.append(icon("ellipsis"));
    b.addEventListener("click", (e) => { e.stopPropagation(); window.CCUI.menu.open({ anchor: b, align: "right", ariaLabel: label, entries: entries() }); });
    return b;
  }
  function removeLayer(k) {
    const s = kind(k);
    const go = () => { s.on = false; s.adds = []; if (view.k === k) show("map"); changed(); drawTree(); };
    if (!s.adds.length) return go();
    window.CCUI.confirm(t("Remove %(a)s from the map? The places you drew by hand in it go too.", { a: kindLabel(k) }), { confirmLabel: t("Remove") })
      .then((ok) => { if (ok) go(); });
  }
  const layerMenu = (k) => moreButton(t("Actions for %(a)s", { a: kindLabel(k) }), () => [{ label: t("Remove from the map"), icon: "trash", danger: true, onSelect: () => removeLayer(k) }]);
  function removeAdded(k, n) {
    const s = kind(k);
    s.adds.splice(n, 1);
    if (!s.adds.length && !items(k).length) s.on = false;
    show(listed(k) ? "layer" : "map", k);
    changed();
  }
  const addedMenu = (k, n) => moreButton(t("Actions for %(a)s", { a: addName(kind(k).adds[n]) }), () => [{ label: t("Remove from the map"), icon: "trash", danger: true, onSelect: () => removeAdded(k, n) }]);

  function drawTree() {
    const ul = $("[data-mk-tree]");
    if (!ul) return;
    const out = [];
    const top = el("li", "mk-tree-map");
    const mb = treeButton("map", ($('[data-word="title"]').value || "").trim() || t("New map"), [pageName(state.page), mapTypeName()].filter(Boolean).join(" · "), view.what === "map");
    mb.dataset.mkMapRow = "";
    mb.addEventListener("click", () => show("map"));
    top.append(mb);
    out.push(top);
    for (const k of state.order) {
      if (!listed(k)) continue;
      const s = kind(k), li = el("li"), line = el("div", "mk-tree-line"), shut = folded.has(k);
      if (s.adds.length) {
        const f = el("button", "icon-btn mk-twist");
        f.type = "button";
        f.setAttribute("aria-expanded", shut ? "false" : "true");
        f.setAttribute("aria-label", shut ? t("Show what it holds") : t("Hide what it holds"));
        f.append(icon(shut ? "chevron-right" : "chevron-down"));
        f.addEventListener("click", () => { if (shut) folded.delete(k); else folded.add(k); drawTree(); });
        line.append(f);
      } else line.append(el("span", "mk-twist"));
      const b = treeButton(kindIcon(k), kindLabel(k), layerSum(k), view.what === "layer" && view.k === k);
      b.addEventListener("click", () => show("layer", k));
      line.append(b, layerMenu(k));
      li.append(line);
      if (s.adds.length && !shut) {
        const sub = el("ul", "mk-tree-sub");
        s.adds.forEach((a, n) => {
          const sl = el("li"), ab = treeButton(addIcon(a), addName(a), addWhere(a), view.what === "added" && view.k === k && view.n === n);
          ab.addEventListener("click", () => show("added", k, n));
          sl.append(ab);
          sub.append(sl);
        });
        li.append(sub);
      }
      out.push(li);
    }
    ul.replaceChildren(...out);
  }

  // Add a layer: a panel grouped like All apps, offering only what is not on the map yet and what this type of map allows.
  let addPanel = null;
  const addBtn = $("[data-mk-add]");
  let addRelease = null;
  function closeAdd() {
    if (!addPanel) return;
    if (addRelease) { const r = addRelease; addRelease = null; r(); }
    addPanel.remove(); addPanel = null; addBtn.setAttribute("aria-expanded", "false");
  }
  function addLayer(k) {
    const s = kind(k), list = items(k);
    s.on = true;
    if (s.mode === "none" || (s.mode !== "custom" && !s.sel.size)) s.mode = list.some((i) => i.main) ? "main" : "all";
    if (s.mode !== "custom") applyMode(k);
    show("layer", k);
    changed();
  }
  addBtn.addEventListener("click", () => {
    if (addPanel) return closeAdd();
    addPanel = el("div", "all-apps-panel mk-add-panel");
    addPanel.setAttribute("role", "dialog"); addPanel.setAttribute("aria-label", t("Add a layer"));
    const group = (name, tiles) => {
      if (!tiles.length) return;
      const g = el("div", "all-apps-group"), grid = el("div", "all-apps-grid");
      g.append(el("div", "all-apps-title", name), grid);
      for (const [ic, label, about, fn] of tiles) {
        const tile = el("div", "all-apps-tile"), b = el("button", "all-apps-link");
        b.type = "button"; if (about) b.title = about;
        const i = el("span", "all-apps-icon"); i.append(icon(ic));
        b.append(i, el("span", "all-apps-name", label));
        b.addEventListener("click", () => { closeAdd(); fn(); });
        tile.append(b); grid.append(tile);
      }
      addPanel.append(g);
    };
    const kinds = (ks) => ks.filter((k) => state.order.includes(k) && !listed(k) && allowed(k))
      .map((k) => [kindIcon(k), kindLabel(k), items(k).length ? t("%(n)s here in this year", { n: items(k).length }) : t("None here in this year"), () => addLayer(k)]);
    const drawHint = { place: t("Click the map where the place is."), route: t("Click each stop of the route; double-click the last one."), area: t("Click the corners of the area; double-click the last one.") };
    group(t("Draw on the map"), [["map-pin-plus", t("Place"), drawHint.place, () => setTool("place")], ["route", t("Route"), drawHint.route, () => setTool("route")],
      ["pentagon", t("Area"), drawHint.area, () => setTool("area")]]);
    group(t("Political"), kinds(["states", "cities", "points"]));
    group(t("Physical"), kinds(["rivers", "lakes", "mountains", "deserts"]));
    group(t("From the place database"), kinds(state.order.filter(isLib)));
    if (!state.inset) group(t("On the sheet"), [["picture-in-picture-2", t("Detail map"), t("A smaller area beside the legend"), () => {
      show("map"); openSection("inset"); $('[data-pick="inset"]').click(); }]]);
    document.body.append(addPanel);
    // Below the button, or above it when there is more room (rule F15).
    window.CCUI.place(addPanel, { anchor: addBtn, gap: 6 });
    addRelease = window.CCUI.floating.open(closeAdd, { panel: addPanel, anchor: addBtn });
    addBtn.setAttribute("aria-expanded", "true");
    const first = addPanel.querySelector("button"); if (first) first.focus();
  });
  document.addEventListener("pointerdown", (e) => { if (addPanel && !addPanel.contains(e.target) && !e.target.closest("[data-mk-add]")) closeAdd(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && addPanel) { closeAdd(); addBtn.focus(); } });

  // ------------------------------------------------------------------ the right panel: sections that fold, changed dots, Back to the defaults

  const D = Object.assign({ mapType: "mixed", page: "A4_landscape", legend: "", uniform: false, relief: true, reliefStrength: 0.28, lang: "", style: "auto", accent: "", grey: false },
    JSON.parse(root.dataset.defaults || "{}"));
  const openSecs = new Set((() => { try { return JSON.parse(localStorage.getItem("mk-open-sections") || "[]"); } catch (e) { return []; } })());
  function wireSection(box, key) {
    const head = $(".mk-sec-head", box), body = $(".mk-sec-body", box);
    const apply = () => { const on = openSecs.has(key); body.hidden = !on; head.setAttribute("aria-expanded", on ? "true" : "false"); box.classList.toggle("is-open", on); };
    head.addEventListener("click", () => {
      if (openSecs.has(key)) openSecs.delete(key); else openSecs.add(key);
      try { localStorage.setItem("mk-open-sections", JSON.stringify([...openSecs])); } catch (e) { /* private window */ }
      apply();
    });
    box._apply = apply;
    apply();
  }
  function openSection(key) { const box = $(`[data-sec="${key}"]`, root); if (box && !openSecs.has(key)) $(".mk-sec-head", box).click(); }
  function markSection(box, count) {
    $("[data-sec-changed]", box).hidden = !count;
    $("[data-sec-count]", box).textContent = count === 1 ? t("1 changed") : t("%(a)s changed", { a: count });
    const r = $("[data-sec-reset]", box);
    if (r) r.hidden = !count;
  }
  // A section built here (a layer's): the same markup as the template's sec() macro.
  function section(key, title, count, fill, reset) {
    const box = el("div", "mk-sec"), head = el("button", "mk-sec-head"), body = el("div", "mk-sec-body");
    box.dataset.sec = key;
    head.type = "button";
    const ch = el("span", "mk-sec-changed"), cnt = el("span");
    ch.dataset.secChanged = ""; cnt.dataset.secCount = "";
    ch.append(el("span", "mk-dot-on"), cnt);
    const chev = icon("chevron-right"); chev.classList.add("mk-sec-chev");
    head.append(el("span", "mk-sec-title", title), el("span", "spacer"), ch, chev);
    fill(body);
    if (reset) {
      const r = el("button", "btn btn-sm mk-sec-reset", t("Back to the defaults"));
      r.type = "button"; r.dataset.secReset = "";
      r.addEventListener("click", reset);
      body.append(r);
    }
    box.append(head, body);
    wireSection(box, key);
    markSection(box, count);
    return box;
  }

  // The whole map: what differs from the map defaults, section by section (row keys match the template's data-row).
  function mapChanges() {
    const words = WORDS.filter((w) => !state.auto[w]);
    if ($('[data-field="notes"]').value.trim()) words.push("notes");
    $$("[data-legend]").forEach((i) => { if (i.value.trim()) words.push("legend-" + i.dataset.legend); });
    const rel = state.relief || { on: D.relief, strength: D.reliefStrength };
    return {
      words,
      sheet: [state.page !== D.page && "page", state.legend !== D.legend && "legend", $('[data-field="uniform"]').checked !== D.uniform && "uniform"].filter(Boolean),
      relief: [rel.on !== D.relief && "relief", rel.on && Math.abs(rel.strength - D.reliefStrength) > 0.001 && "reliefStrength"].filter(Boolean),
      inset: state.inset ? ["inset"] : [],
      colours: [(state.accent || "") !== D.accent && "accent", state.grey !== D.grey && "grey"].filter(Boolean),
    };
  }
  const RESETS = {
    words: () => { for (const w of WORDS) state.auto[w] = true; $('[data-field="notes"]').value = ""; $$("[data-legend]").forEach((i) => { i.value = ""; }); },
    sheet: () => { state.page = D.page; state.legend = D.legend; $('[data-field="uniform"]').checked = D.uniform; },
    relief: () => { state.relief = { on: D.relief, strength: D.reliefStrength }; },
    inset: () => { state.inset = ""; $('[data-field="insetTitle"]').value = ""; },
    colours: () => { state.accent = D.accent; state.grey = D.grey; },
  };
  function drawSections() {
    const ch = mapChanges();
    for (const box of $$('[data-insp="map"] [data-sec]', root)) {
      const list = ch[box.dataset.sec] || [];
      markSection(box, list.length);
      $$("[data-row]", box).forEach((r) => r.classList.toggle("is-changed", list.includes(r.dataset.row)));
    }
  }
  $$('[data-insp="map"] [data-sec]', root).forEach((box) => {
    wireSection(box, box.dataset.sec);
    const r = $("[data-sec-reset]", box), fn = RESETS[box.dataset.sec];
    if (r && fn) r.addEventListener("click", () => { fn(); drawPanels(); changed(); });
  });

  // A layer: which of its places show, its name in the legend, its look, and the names still without Romanian.
  function whichChanged(k) {
    const s = kind(k), e = s.edits, ids = new Set(e.nolabel);
    for (const f of EDITS) Object.keys(e[f]).forEach((id) => ids.add(id));
    let n = ids.size;
    if (s.mode === "custom") {
      const main = new Set(items(k).filter((i) => i.main).map((i) => String(i.id)));
      for (const id of s.sel) if (!main.has(id)) n++;
      for (const id of main) if (!s.sel.has(id)) n++;
    } else if (s.mode === "all") n++;
    return n;
  }
  function panelRow(label, node, key) {
    const r = el("div", "mk-row"), v = el("span", "mk-value");
    if (key) r.dataset.row = key;
    v.append(node);
    r.append(el("span", "mk-label", label), v);
    return r;
  }
  function pickButton(text, onClick) {
    const b = el("button", "mk-pick"), txt = el("span", "", text);
    b.type = "button"; b.append(txt, icon("chevron-down"));
    b.addEventListener("click", () => onClick(b));
    return b;
  }
  function drawLayer(k) {
    const box = $('[data-insp="layer"]', root), s = kind(k), list = items(k);
    box.replaceChildren();
    if (list.length) box.append(panelRow(t("Show"), pickButton(modeName(s.mode), (b) => choose(b, MODES().map(([v, l]) => ({ value: v, label: l, on: v === s.mode })),
      (v) => { s.mode = v; if (v !== "custom") applyMode(k); changed(); show("layer", k); })), "mode"));
    const nm = el("input");
    nm.type = "text"; nm.value = s.look.name; nm.autocomplete = "off"; nm.setAttribute("aria-label", t("Its name in the legend"));
    nm.addEventListener("change", () => { s.look.name = nm.value.trim(); changed(); });
    box.append(panelRow(t("In the legend"), nm));
    if (list.length) box.append(section("layer:which", t("Which ones"), whichChanged(k), (body) => {
      const ul = el("ul", "mk-items"), more = el("p", "mk-note");
      if (list.length > 8) {
        const f = el("input");
        f.type = "text"; f.value = s.filter; f.autocomplete = "off"; f.setAttribute("aria-label", t("Find in %(a)s", { a: kindLabel(k) }));
        f.addEventListener("input", () => { s.filter = f.value; drawItems(k, ul, more); });
        body.append(window.CCSearchField.wrap(f));
      }
      drawItems(k, ul, more);
      body.append(ul, more);
    }, () => { s.mode = list.some((i) => i.main) ? "main" : "all"; for (const f of EDITS) s.edits[f] = {}; s.edits.nolabel = []; applyMode(k); changed(); show("layer", k); }));
    if (!["mountains", "deserts", "lakes"].includes(k)) box.append(section("layer:look", t("Look"), Object.keys(s.look.style).length,
      (body) => body.append(lookForm(k)), () => { s.look.style = {}; changed(); show("layer", k); }));
    const missing = untranslated(k);
    if (missing.length) box.append(section("layer:names", t("Names without Romanian"), 0, (body) => {
      body.append(el("p", "mk-note", t("Write the Romanian name to use on this map.")));
      for (const i of missing) {
        const inp = el("input"), id = String(i.id);
        inp.type = "text"; inp.autocomplete = "off"; inp.setAttribute("aria-label", t("Romanian name of %(a)s", { a: i.name }));
        inp.addEventListener("change", () => { const v = inp.value.trim(); if (v) s.edits.rename[id] = v; else delete s.edits.rename[id]; changed(); drawTree(); });
        body.append(panelRow(i.name, inp));
      }
    }));
  }
  // A place, route or area drawn by hand on this map.
  function drawAdded(k, n) {
    const box = $('[data-insp="added"]', root), a = kind(k).adds[n];
    box.replaceChildren();
    const nm = el("input");
    nm.type = "text"; nm.value = addName(a); nm.autocomplete = "off"; nm.setAttribute("aria-label", t("Name"));
    nm.addEventListener("change", () => {
      const v = nm.value.trim();
      if (!v) { nm.value = addName(a); return; }
      if (a.at) a.label = v; else a.names = { ...(a.names || {}), [state.lang]: v };
      changed(); show("added", k, n);
    });
    box.append(panelRow(t("Name"), nm));
    if (a.at && state.symbols.length) {
      const label = (id) => { const sy = state.symbols.find((x) => x.id === id); return sy ? (state.lang === "ro" ? sy.ro : sy.en) : t("As the layer"); };
      box.append(panelRow(t("Symbol"), pickButton(label(a.symbol), (b) => choose(b, [{ value: "", label: t("As the layer"), on: !a.symbol }, null,
        ...state.symbols.map((sy) => ({ value: sy.id, label: state.lang === "ro" ? sy.ro : sy.en, on: sy.id === a.symbol }))], (v) => {
        if (v) a.symbol = v; else delete a.symbol;
        changed(); show("added", k, n);
      }, state.symbols.length > 12))));
    }
    box.append(panelRow(a.at ? t("Where") : a.through ? t("Stops") : t("Corners"), el("span", "mk-year", addWhere(a))));
  }

  function show(what, k, n) {
    if (what === "layer" && !listed(k)) what = "map";
    Object.assign(view, { what, k: k || "", n: n === undefined ? -1 : n });
    $$("[data-insp]", root).forEach((b) => { b.hidden = b.dataset.insp !== what; });
    const title = $("[data-mk-insp-title]"), sub = $("[data-mk-insp-sub]"), tools = $("[data-mk-insp-tools]");
    tools.replaceChildren();
    if (what === "map") {
      title.textContent = t("Map");
      sub.textContent = state.folder ? t("C: > Maps > %(a)s", { a: state.folder }) : t("Saved once you change something");
      drawSections();
    } else if (what === "layer") {
      title.textContent = kindLabel(k); sub.textContent = layerSum(k);
      tools.append(layerMenu(k));
      drawLayer(k);
    } else {
      const a = kind(k).adds[n];
      if (!a) return show("map");
      title.textContent = addName(a); sub.textContent = kindLabel(k);
      tools.append(addedMenu(k, n));
      drawAdded(k, n);
    }
    drawTree();
  }
  // After a change: the tree's summaries and the right panel's dots follow, without redrawing what is being typed in.
  function refreshSide() {
    drawTree();
    if (view.what === "map") { drawSections(); $("[data-mk-insp-sub]").textContent = state.folder ? t("C: > Maps > %(a)s", { a: state.folder }) : t("Saved once you change something"); }
    else if (view.what === "layer") {
      $("[data-mk-insp-sub]").textContent = layerSum(view.k);
      const mode = $('[data-insp="layer"] [data-row="mode"] .mk-pick > span', root);
      if (mode) mode.textContent = modeName(kind(view.k).mode);
      const w = $('[data-insp="layer"] [data-sec="layer:which"]', root);
      if (w) markSection(w, whichChanged(view.k));
      const l = $('[data-insp="layer"] [data-sec="layer:look"]', root);
      if (l) markSection(l, Object.keys(kind(view.k).look.style).length);
    }
  }

  function drawItems(k, ul, more) {
    const s = kind(k), f = s.filter.trim().toLowerCase(), e = s.edits;
    const all = items(k).filter((i) => !f || i.name.toLowerCase().includes(f));
    ul.replaceChildren();
    for (const i of all.slice(0, SHOWN)) {
      const id = String(i.id), li = el("li", i.main ? "is-main" : "");
      const lab = el("label", "mk-item");
      const cb = el("input");
      cb.type = "checkbox"; cb.checked = s.on && s.sel.has(id);
      cb.addEventListener("change", () => {
        cb.checked ? s.sel.add(id) : s.sel.delete(id);
        s.mode = "custom"; s.on = true; changed();
      });
      lab.append(cb, el("span", "mk-item-name", e.rename[id] || i.name));
      if (i.capital) lab.append(el("span", "cell-tag pill-blue", t("Capital")));
      if (i.untranslated && !e.rename[id]) lab.append(el("span", "cell-tag pill-orange", t("Untranslated")));
      if (EDITS.some((x) => e[x][id] !== undefined) || e.nolabel.includes(id)) lab.append(el("span", "cell-tag pill-gray", t("Changed")));
      const ed = el("button", "icon-btn mk-item-edit");
      ed.type = "button"; ed.title = t("Change on this map"); ed.setAttribute("aria-label", t("Change %(a)s on this map", { a: i.name })); ed.append(icon("pencil"));
      ed.addEventListener("click", (ev) => { ev.preventDefault(); editHere(k, i, li); });
      li.append(lab, ed);
      ul.append(li);
    }
    more.textContent = all.length > SHOWN ? t("%(n)s more: type in the find box to reach them.", { n: all.length - SHOWN })
      : (!items(k).length ? t("Nothing of this kind here in this year.") : "");
  }

  // One item on this map: its name, a second line, rank, symbol, where its name goes, its colour.
  function editHere(k, item, li) {
    const open = $(".mk-edit", li);
    if (open) return open.remove();
    const s = kind(k), e = s.edits, id = String(item.id);
    const box = el("div", "mk-edit");
    const field = (label, input) => { const r = el("label", "mk-edit-row"); r.append(el("span", "mk-label", label), input); box.append(r); return input; };
    const text = (v, label) => { const i = el("input"); i.type = "text"; i.value = v || ""; i.autocomplete = "off"; i.setAttribute("aria-label", label); return i; };
    const rename = field(t("Name on the map"), text(e.rename[id], t("Name on the map")));
    const alt = field(t("Second line"), text(e.alt[id], t("Second line")));
    const local = { rank: e.rank[id] || "", position: e.position[id] || "", symbol: e.symbol[id] || "", colour: e.colors[id] || "" };
    const segRow = (label, key, options) => {
      const g = el("span", "segmented mk-seg");
      for (const [v, l] of options) {
        const b = el("button", "seg-btn" + (String(local[key]) === String(v) ? " active" : ""), l);
        b.type = "button";
        b.addEventListener("click", () => { local[key] = v; $$(".seg-btn", g).forEach((x) => x.classList.toggle("active", x === b)); });
        g.append(b);
      }
      const r = el("div", "mk-edit-row"); r.append(el("span", "mk-label", label), g); box.append(r);
    };
    if (pointish(k)) segRow(t("Rank"), "rank", [["", t("Automatic")], [1, t("Major")], [2, t("Ordinary")]]);
    const pickRow = (label, key, options) => {
      const b = el("button", "mk-pick");
      const txt = el("span");
      const draw = () => { txt.textContent = (options.find((o) => o[0] === local[key]) || options[0])[1]; };
      b.type = "button"; b.append(txt, icon("chevron-down")); draw();
      b.addEventListener("click", () => choose(b, options.map(([v, l]) => ({ value: v, label: l, on: v === local[key] })), (v) => { local[key] = v; draw(); }));
      const r = el("div", "mk-edit-row"); r.append(el("span", "mk-label", label), b); box.append(r);
    };
    if (pointish(k)) pickRow(t("Symbol"), "symbol", [["", t("As the row")], ...state.symbols.map((sy) => [sy.id, state.lang === "ro" ? sy.ro : sy.en])]);
    pickRow(t("Where the name goes"), "position", [["", t("Automatic")], ...POSITIONS]);
    if (k === "states") { const c = el("span"); const r = el("div", "mk-edit-row"); r.append(el("span", "mk-label", t("Colour")), c); box.append(r);
      colourButton(c, () => local.colour, (v) => { local.colour = v; }, true); }
    const showName = el("input");
    showName.type = "checkbox"; showName.checked = !e.nolabel.includes(id);
    const sn = el("label", "mk-check"); sn.append(showName, el("span", "", t("Show its name on the map"))); box.append(sn);
    const foot = el("div", "mk-edit-foot");
    const reset = el("button", "btn btn-sm btn-ghost", t("As in the data"));
    const done = el("button", "btn btn-sm primary", t("Done"));
    reset.type = done.type = "button";
    reset.addEventListener("click", () => { for (const f of EDITS) delete e[f][id]; e.nolabel = e.nolabel.filter((x) => x !== id); changed(); show("layer", k); });
    done.addEventListener("click", () => {
      const set = (f, v) => { if (v === "" || v === undefined || v === null) delete e[f][id]; else e[f][id] = v; };
      set("rename", rename.value.trim()); set("alt", alt.value.trim());
      set("rank", local.rank ? parseInt(local.rank, 10) : ""); set("position", local.position); set("symbol", local.symbol); set("colors", local.colour);
      e.nolabel = e.nolabel.filter((x) => x !== id);
      if (!showName.checked) e.nolabel.push(id);
      if (!s.sel.has(id)) { s.sel.add(id); s.on = true; if (s.mode !== "all") s.mode = "custom"; }
      changed(); show("layer", k);
    });
    foot.append(reset, done);
    box.append(foot);
    li.append(box);
    rename.focus();
  }

  // The look of a whole row: its name in the legend, colour and sizes.
  function lookForm(k) {
    const s = kind(k), box = el("div", "mk-look");
    const row = (label, node) => box.append(panelRow(label, node));
    const num = (f, step, label) => {
      const i = el("input");
      i.type = "number"; i.step = step; i.value = s.look.style[f] ?? ""; i.setAttribute("aria-label", label);
      i.addEventListener("change", () => { const v = parseFloat(i.value); if (isNaN(v)) delete s.look.style[f]; else s.look.style[f] = v; changed(); });
      return i;
    };
    const colour = () => { const c = el("span"); colourButton(c, () => s.look.style.color || "", (v) => { if (v) s.look.style.color = v; else delete s.look.style.color; changed(); }, true); return c; };
    if (k === "states") row(t("Fill strength"), num("fill_opacity", 0.05, t("Fill strength")));
    else if (pointish(k)) { row(t("Colour"), colour()); row(t("Dot size (mm)"), num("size", 0.1, t("Dot size (mm)"))); row(t("Name size (pt)"), num("label_size", 0.5, t("Name size (pt)"))); }
    else { row(t("Colour"), colour()); row(t("Line width (mm)"), num("width", 0.05, t("Line width (mm)"))); }
    return box;
  }

  // ------------------------------------------------------------------ map.yaml from the panels, and back

  function config() {
    const base = state.base || {}, map = { ...(base.map || {}) };
    map.type = state.mapType;
    for (const w of WORDS) {
      const v = $(`[data-word="${w}"]`).value.trim();
      if (v) map[w] = v; else delete map[w];
      map[`${w}_auto`] = state.auto[w];
    }
    map.page = state.page;
    const cfg = { ...base, map, region: state.region.includes(",") ? state.region.split(",").map(Number) : state.region,
      year: state.year, language: state.lang, style: state.style || "auto", show: {} };
    delete cfg.area;
    const look = {};
    if (state.accent) look.accent = state.accent;
    if (state.legend) look.legend = state.legend;
    if (state.grey) look.greyscale = true;
    if (Object.keys(look).length) cfg.look = look; else delete cfg.look;
    if (state.relief) cfg.background = { ...(base.background || {}), relief: state.relief.on ? { strength: state.relief.strength } : false };
    else if (cfg.background) { cfg.background = { ...cfg.background }; delete cfg.background.relief; if (!Object.keys(cfg.background).length) delete cfg.background; }
    if (state.inset) {
      const r = state.regions[state.inset];
      cfg.insets = [{ bbox: r ? r.bbox : state.inset.split(",").map(Number), title: $('[data-field="insetTitle"]').value.trim() || (r ? r.label : ""), region: state.inset }];
      map.layout = "band"; map.band = ["legend", "inset", "title"];
    } else if (cfg.insets && (cfg.insets[0] || {}).region !== undefined) {
      delete cfg.insets; delete map.band; if (map.layout === "band" && !state.legend) delete map.layout;
    }
    const labels = { ...(base.labels || {}) };
    if ($('[data-field="uniform"]').checked) labels.places = "uniform"; else delete labels.places;
    if (Object.keys(labels).length) cfg.labels = labels; else delete cfg.labels;
    const notes = $('[data-field="notes"]').value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (notes.length) cfg.notes = notes; else delete cfg.notes;
    const legend = { ...(base.legend || {}) };
    $$("[data-legend]").forEach((i) => { if (i.value.trim()) legend[i.dataset.legend] = i.value.trim(); else delete legend[i.dataset.legend]; });
    if (Object.keys(legend).length) cfg.legend = legend; else delete cfg.legend;
    for (const k of state.order) {
      const v = showValue(k);
      if (JSON.stringify(v) !== JSON.stringify(DEFAULT(k))) cfg.show[k] = v;
    }
    return cfg;
  }

  function fromConfig(cfg) {
    state.base = cfg;
    state.region = Array.isArray(cfg.region) ? cfg.region.join(",") : (cfg.region || "");
    state.year = parseInt(cfg.year, 10) || 0;
    state.lang = cfg.language || (cfg.map || {}).language || "en";
    state.style = cfg.style || "auto";
    const mp = cfg.map || {}, look = cfg.look || {};
    state.mapType = mp.type || "mixed";
    state.page = mp.page || "A4_landscape";
    state.accent = look.accent || "";
    state.legend = look.legend || "";
    state.grey = !!look.greyscale;
    for (const w of WORDS) {
      $(`[data-word="${w}"]`).value = mp[w] || "";
      state.auto[w] = mp[`${w}_auto`] !== undefined ? !!mp[`${w}_auto`] : !mp[w];
    }
    const rel = (cfg.background || {}).relief;
    state.relief = rel === undefined ? null : { on: rel !== false, strength: (rel && rel.strength) || 0.28 };
    const inset = (cfg.insets || [])[0];
    state.inset = inset && inset.region ? inset.region : "";
    $('[data-field="insetTitle"]').value = inset ? inset.title || "" : "";
    $('[data-field="uniform"]').checked = (cfg.labels || {}).places === "uniform";
    $('[data-field="notes"]').value = (cfg.notes || []).filter((n) => n !== mp.description).join("\n");
    $$("[data-legend]").forEach((i) => { i.value = (cfg.legend || {})[i.dataset.legend] || ""; });
    const show = cfg.show || {};
    for (const k of new Set([...state.order, ...Object.keys(show)])) {
      const v = k in show ? show[k] : DEFAULT(k), s = kind(k), o = v && typeof v === "object" ? v : {};
      s.window = o.window || null;
      s.adds = Array.isArray(o.add) ? [...o.add] : [];
      s.on = v !== "none" || s.adds.length > 0;
      s.mode = typeof v === "string" ? v : "custom";
      s.pending = typeof v === "object" ? v : null;
      for (const f of EDITS) s.edits[f] = Object.fromEntries(Object.entries(o[f] || {}).map(([a, b]) => [String(a), b]));
      s.edits.nolabel = (o.nolabel || []).map(String);
      s.look = { name: o.name || "", style: { ...(o.style || {}) } };
    }
    drawPanels();
  }

  function drawPanels() {
    const r = state.regions[state.region];
    pickText("region", r ? r.label : (state.region ? t("Own area (%(a)s)", { a: state.region }) : t("Choose")));
    $('[data-field="year"]').value = state.year;
    $("[data-year-text]").textContent = yearText(state.year);
    seg("lang", state.lang);
    seg("legend", state.legend);
    pickText("page", pageName(state.page));
    const ir = state.regions[state.inset];
    pickText("inset", ir ? ir.label : t("None"));
    $("[data-inset-title-row]").hidden = !state.inset;
    $('[data-field="relief"]').checked = state.relief ? state.relief.on : true;
    $('[data-field="reliefStrength"]').value = state.relief ? state.relief.strength : 0.28;
    $('[data-field="grey"]').checked = state.grey;
    drawAccent();
    drawAutoMarks();
    drawMapTypes();
    drawStyles();
    refreshSide();
  }

  function pageName(p) {
    if (!p) return t("As the map");
    const [size, way] = p.split("_");
    return way ? `${size} ${WAYS[way] || way}` : (WAYS[size] || size);
  }

  // ------------------------------------------------------------------ the catalog, saving and drawing

  let catalogSeq = 0;
  async function loadCatalog() {
    $("[data-year-text]").textContent = yearText(state.year);
    if (!state.region) return;
    const mine = ++catalogSeq;
    for (const k of state.order) {  // a hand-made choice carries over to another year or region as a change to the main set
      const s = kind(k);
      if (state.catalog && s.mode === "custom" && !s.pending && s.on) {
        const v = showValue(k);
        if (v && typeof v === "object") { const { add, ...diff } = v; s.pending = diff; }
      }
    }
    setStatus(t("Reading what existed there in %(a)s…", { a: yearText(state.year) }));
    try {
      const cat = await api(`/api/catalog?region=${encodeURIComponent(state.region)}&year=${encodeURIComponent(state.year)}&lang=${state.lang}&geometry=0`);
      if (mine !== catalogSeq) return;
      state.catalog = cat;
      state.order = cat.order;
      for (const k of state.order) { kind(k); if (kind(k).pending) resolvePending(k); else applyMode(k); }
      drawMapTypes();
      show(view.what, view.k, view.n);
      schedule(0);
    } catch (e) {
      if (mine === catalogSeq) setStatus(e.message, true);
    }
  }

  let timer = null, renderSeq = 0;
  function changed() { state.dirty = true; schedule(); refreshSide(); }
  function schedule(ms) { clearTimeout(timer); timer = setTimeout(sync, ms === undefined ? 700 : ms); }
  function counts() {
    const out = {};
    for (const k of state.order) { const s = kind(k); if (s.on && allowed(k) && s.sel.size + s.adds.length) out[k] = s.sel.size + s.adds.length; }
    return out;
  }
  function applyWords(map) { for (const w of WORDS) if (state.auto[w]) $(`[data-word="${w}"]`).value = map[w] || ""; }

  async function sync() {
    if (!state.catalog) return;
    remember();
    try {
      if (state.dirty) {
        state.dirty = false;
        let r;
        try { r = await api("/api/maker/update", { config: config(), counts: counts(), folder: state.folder }); }
        catch (e) { state.dirty = e.status !== 409; throw e; }
        state.folder = r.name;
        state.base = { ...(state.base || {}), map: r.config.map };
        refreshSide();
        applyWords(r.config.map);
        $("[data-saved]").textContent = t("Saved in C: > Maps > %(a)s", { a: r.name });
        if (r.name) history_replace(r.name);
      } else {
        const r = await api("/api/maker/names", { config: config(), counts: counts() });
        applyWords(r.map);
      }
    } catch (e) {
      $("[data-saved]").textContent = t("Not saved");
      setStatus(e.message, true);
      if (e.status === 409) return;
    }
    render();
  }
  function history_replace(name) {
    document.dispatchEvent(new CustomEvent("atlas-map", { detail: { name } }));  // the workshop's switcher and Used in (atlas/workshop.js)
    const u = new URL(location.href);
    if (u.searchParams.get("open") !== name) { u.searchParams.set("open", name); window.history.replaceState(null, "", u); }
  }

  async function render() {
    const mine = ++renderSeq, t0 = performance.now();
    const img = $("[data-preview]");
    img.classList.add("is-old");
    setStatus(t("Drawing the map…"));
    try {
      const r = await api("/api/maker/render", { config: config(), dpi: 90 });
      if (r.stale || mine !== renderSeq) return;
      state.render = r;
      const src = r.image || r.png;
      img.src = src.startsWith(MOUNT) ? src : MOUNT + src;
      img.classList.remove("is-old");
      if (r.page) { $("[data-draw]").setAttribute("viewBox", `0 0 ${r.page[0]} ${r.page[1]}`); fitSheet(); }
      state.picked = r.style;
      drawStyles();
      const notes = r.notes || [];
      const nb = $("[data-notes-btn]");
      nb.hidden = !notes.length;
      nb.textContent = tn("%(num)s note", "%(num)s notes", notes.length);
      nb.onclick = () => window.CCUI.menu.open({ anchor: nb, align: "right", ariaLabel: t("Notes"), className: "mk-notes-menu",
        render(panel) { const ul = el("ul", "mk-notes"); notes.forEach((n) => ul.append(el("li", "", n))); panel.append(ul); } });
      setStatus(t("Drawn in %(a)s s.", { a: ((performance.now() - t0) / 1000).toFixed(1) }));
      drawShapes();
    } catch (e) {
      if (mine === renderSeq) setStatus(e.message, true);
    }
  }
  const tn = (a, b, n) => (window.tn ? window.tn(a, b, n) : (n === 1 ? a : b).replace("%(num)s", n));

  // ------------------------------------------------------------------ undo and redo (the header bar's buttons)

  function remember() {
    if (history.restoring) { history.restoring = false; return; }
    const snap = JSON.stringify(config());
    if (history.stack[history.pos] === snap) return;
    history.stack = history.stack.slice(0, history.pos + 1);
    history.stack.push(snap);
    if (history.stack.length > 200) history.stack.shift();
    history.pos = history.stack.length - 1;
    drawUndo();
  }
  function drawUndo() {
    const u = document.querySelector('[data-mk-history="undo"]'), r = document.querySelector('[data-mk-history="redo"]');
    if (u) u.disabled = history.pos <= 0;
    if (r) r.disabled = history.pos >= history.stack.length - 1;
  }
  function travel(step) {
    const to = history.pos + step;
    if (to < 0 || to >= history.stack.length) return;
    history.pos = to;
    history.restoring = true;
    fromConfig(JSON.parse(history.stack[to]));
    state.dirty = true;
    drawUndo();
    loadCatalog();
  }

  // ------------------------------------------------------------------ type of map and style

  function drawMapTypes() {
    const types = state.catalog && state.catalog.map_types;
    if (!types) return;
    const mt = types[state.mapType];
    pickText("maptype", mt ? mt.name : state.mapType);
  }
  $('[data-pick="maptype"]').addEventListener("click", (e) => {
    const types = (state.catalog && state.catalog.map_types) || {};
    choose(e.currentTarget, Object.entries(types).map(([id, mt]) => ({ value: id, label: mt.name, on: id === state.mapType })), (id) => {
      state.mapType = id;
      if (id === "blank") state.order.filter(isLib).forEach((k) => { if (!kind(k).adds.length) kind(k).on = false; });
      drawMapTypes(); changed(); show(view.what, view.k, view.n);
    });
  });

  const styleName = (st) => (st.name || {})[state.lang] || (st.name || {}).en || st.id;

  function drawStyles() {
    if (!state.styles.length) return;
    const st = state.styles.find((x) => x.id === state.style);
    const picked = state.picked && state.picked.reason ? state.styles.find((x) => x.id === state.picked.name) : null;
    pickText("style", st ? styleName(st) : t("Automatic") + (picked ? ": " + styleName(picked) : ""));
    const ed = $("[data-style-edit]");
    ed.hidden = !st;
    if (st) {
      ed.title = st.own ? t("Change this style") : t("Make a style of your own from this one");
      ed.setAttribute("aria-label", ed.title);
      ed.replaceChildren(icon(st.own ? "pencil" : "copy"));
    }
  }
  $('[data-pick="style"]').addEventListener("click", (e) => choose(e.currentTarget,
    [{ value: "auto", label: t("Automatic"), on: state.style === "auto" }, null,
      ...state.styles.map((st) => ({ value: st.id, label: styleName(st) + (st.own ? " · " + t("yours") : ""), on: st.id === state.style }))],
    (v) => { state.style = v; drawStyles(); changed(); }, state.styles.length > 8));
  $("[data-style-edit]").addEventListener("click", () => { const st = state.styles.find((x) => x.id === state.style); if (st) styleEditor(st.id, st.own); });

  // A style of your own: it starts from a built-in one and keeps what you change; saved in the engine's styles folder.
  async function styleEditor(id, own) {
    let data;
    try { data = await api(`/api/style/edit?name=${encodeURIComponent(id)}`); } catch (e) { return toast(e.message); }
    if (!state.fonts.length) { try { state.fonts = (await api("/api/fonts")).fonts; } catch (e) { state.fonts = []; } }
    const values = { ...data.values };
    const m = window.CCUI.modal.open({ title: own ? t("Change your style") : t("A style of your own"), className: "mk-style-modal" });
    const body = m.body || m.dialog.querySelector(".modal-body");
    const LABELS = {
      "page.background": t("Paper"), "page.frame": t("Frame"), "land.fill": t("Land"), "sea.fill": t("Sea"), "lakes.fill": t("Lakes"), "coast.line": t("Coast"),
      "rivers.stroke": t("Rivers"), "polities.border.stroke": t("Borders"), "routes.stroke": t("Routes"), "places.rank1.fill": t("Capitals"),
      "labels.rank1.color": t("Place names"), "labels.water.color": t("Sea and river names"), "labels.halo": t("Halo around names"),
      "panel.title.color": t("Title"), "panel.rule": t("Title rule"), "polities.palette": t("States"), "polities.fill_opacity": t("States fill strength"),
      "rivers.width_major": t("River width (mm)"), "labels.rank1.size": t("Big names (pt)"), "labels.rank2.size": t("Small names (pt)"),
      "panel.title.size": t("Title size (pt)"), "page.neatline": t("Frame line"), "greyscale": t("Black and white"),
      "typefaces.title": t("Title typeface"), "typefaces.labels": t("Place names typeface"), "typefaces.text": t("Legend and notes typeface"), "typefaces.water": t("Water names typeface"),
    };
    const row = (label, node) => { const r = el("div", "settings-field-row"); r.append(el("span", "settings-field-label", label), el("span", "spacer"), node); return r; };
    const nameIn = el("input");
    nameIn.type = "text"; nameIn.autocomplete = "off"; nameIn.setAttribute("aria-label", t("Name"));
    nameIn.value = own ? ((data.name || {})[state.lang] || (data.name || {}).en || "") : t("My %(a)s", { a: (data.name || {})[state.lang] || (data.name || {}).en || id });
    body.append(row(t("Name"), nameIn));
    const groups = [[t("Colours"), "colour"], [t("States"), "palette"], [t("Sizes"), "number"], [t("Typefaces"), "font"], [t("Frame"), "choice"]];
    for (const [g, kindName] of groups) {
      body.append(el("div", "mk-heading", g));
      for (const f of data.fields.filter((x) => x.kind === kindName || (kindName === "choice" && x.kind === "switch"))) {
        const label = LABELS[f.path] || f.path;
        if (f.kind === "colour") { const c = el("span"); colourButton(c, () => values[f.path], (v) => { values[f.path] = v; }); body.append(row(label, c)); }
        else if (f.kind === "palette") {
          const strip = el("span", "mk-palette");
          const draw = () => {
            strip.replaceChildren();
            (values[f.path] || []).forEach((c, n) => {
              const s = el("span");
              colourButton(s, () => values[f.path][n], (v) => { values[f.path][n] = v; });
              strip.append(s);
            });
          };
          draw();
          body.append(row(label, strip));
        } else if (f.kind === "number") {
          const i = el("input");
          i.type = "number"; i.step = f.path.includes("opacity") ? "0.05" : "0.1"; i.value = values[f.path] ?? ""; i.setAttribute("aria-label", label);
          i.addEventListener("change", () => { values[f.path] = i.value; });
          body.append(row(label, i));
        } else if (f.kind === "font") {
          const b = el("button", "mk-pick"), txt = el("span");
          const draw = () => { txt.textContent = values[f.path] || ""; txt.style.fontFamily = `'${values[f.path]}'`; };
          b.type = "button"; b.append(txt, icon("chevron-down")); draw();
          b.addEventListener("click", () => choose(b, state.fonts.map((x) => ({ value: x, label: x, on: x === values[f.path] })), (v) => { values[f.path] = v; draw(); }));
          body.append(row(label, b));
        } else if (f.kind === "choice") {
          const g2 = el("span", "segmented mk-seg");
          for (const [v, l] of [["single", t("Single")], ["double", t("Double")]]) {
            const b = el("button", "seg-btn" + (values[f.path] === v ? " active" : ""), l);
            b.type = "button";
            b.addEventListener("click", () => { values[f.path] = v; $$(".seg-btn", g2).forEach((x) => x.classList.toggle("active", x === b)); });
            g2.append(b);
          }
          body.append(row(label, g2));
        } else if (f.kind === "switch") {
          const sw = el("span", "switch"), i = el("input");
          i.type = "checkbox"; i.setAttribute("role", "switch"); i.checked = !!values[f.path]; i.setAttribute("aria-label", label);
          i.addEventListener("change", () => { values[f.path] = i.checked; });
          sw.append(i, el("span", "slider"));
          body.append(row(label, sw));
        }
      }
    }
    const foot = el("div", "modal-footer");
    if (own) {
      const del = el("button", "btn btn-ghost danger", t("Remove"));
      del.type = "button";
      del.addEventListener("click", async () => {
        if (!(await window.CCUI.confirm(t("Remove the style %(a)s? Maps that use it go back to the automatic style.", { a: nameIn.value }), { confirmLabel: t("Remove") }))) return;
        try { await api("/api/style/delete", { id }); } catch (e) { return toast(e.message); }
        if (state.style === id) state.style = "auto";
        m.close(); await loadStyles(); changed();
      });
      foot.append(del);
    }
    foot.append(el("span", "spacer"));
    const cancel = el("button", "btn", t("Cancel")), save = el("button", "btn primary", t("Save and use"));
    cancel.type = save.type = "button";
    cancel.addEventListener("click", () => m.close());
    save.addEventListener("click", async () => {
      try {
        const r = await api("/api/style/save", { id: own ? id : "", extends: own ? data.extends : id, name: nameIn.value, values });
        state.style = r.id;
        m.close(); await loadStyles(); changed();
      } catch (e) { toast(e.message); }
    });
    foot.append(cancel, save);
    (m.dialog || body.parentNode).append(foot);
    nameIn.focus();
  }
  async function loadStyles() {
    try { state.styles = (await api("/api/styles")).styles; } catch (e) { state.styles = []; }
    drawStyles();
  }
  function drawAccent() { colourButton($('[data-colour="accent"]'), () => state.accent, (v) => { state.accent = v; changed(); }, true); }

  // ------------------------------------------------------------------ the preview: zoom, pan and the drawing tools

  const stage = $("[data-stage]"), sheet = $("[data-sheet]");
  // The sheet fills the stage at 100%; zoom and pan move it from there.
  function fitSheet() {
    const page = (state.render && state.render.page) || [297, 210], pad = 32;
    const w = Math.max(50, stage.clientWidth - pad * 2), h = Math.max(50, stage.clientHeight - pad * 2);
    const width = Math.min(w, h * page[0] / page[1]);
    sheet.style.width = width + "px";
    sheet.style.height = width * page[1] / page[0] + "px";
  }
  new ResizeObserver(fitSheet).observe(stage);
  const placeRoot = () => root.style.setProperty("--mk-top", Math.max(0, root.getBoundingClientRect().top + window.scrollY) + "px");
  placeRoot();
  window.addEventListener("resize", placeRoot);
  function applyView() {
    sheet.style.transform = `translate(${state.pan[0]}px, ${state.pan[1]}px) scale(${state.zoom})`;
    $("[data-zoom-text]").textContent = Math.round(state.zoom * 100) + "%";
  }
  function zoomBy(f, cx, cy) {
    const z = Math.min(8, Math.max(0.25, state.zoom * f));
    const box = stage.getBoundingClientRect();
    const x = (cx ?? box.width / 2) - sheet.offsetLeft, y = (cy ?? box.height / 2) - sheet.offsetTop;
    state.pan = [x - (x - state.pan[0]) * (z / state.zoom), y - (y - state.pan[1]) * (z / state.zoom)];
    state.zoom = z;
    applyView();
  }
  function fit() { state.zoom = 1; state.pan = [0, 0]; applyView(); }
  $$("[data-zoom]").forEach((b) => b.addEventListener("click", () => {
    const d = b.dataset.zoom;
    if (d === "0") fit(); else zoomBy(d === "1" ? 1.25 : 0.8);
  }));
  stage.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && !e.metaKey && state.tool !== "move") return;
    e.preventDefault();
    const box = stage.getBoundingClientRect();
    zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - box.left, e.clientY - box.top);
  }, { passive: false });
  let drag = null;
  stage.addEventListener("pointerdown", (e) => {
    if (state.tool !== "move" || e.button !== 0 || e.target.closest("button, .mk-tools")) return;
    drag = { x: e.clientX, y: e.clientY, pan: state.pan.slice() };
    stage.setPointerCapture(e.pointerId);
    stage.classList.add("is-dragging");
  });
  stage.addEventListener("pointermove", (e) => {
    if (drag) { state.pan = [drag.pan[0] + e.clientX - drag.x, drag.pan[1] + e.clientY - drag.y]; applyView(); }
    else if (state.tool !== "move" && state.drawing.length) drawShapes(pageXY(e));
  });
  stage.addEventListener("pointerup", () => { drag = null; stage.classList.remove("is-dragging"); });

  function pageXY(e) {
    const box = sheet.getBoundingClientRect(), page = (state.render && state.render.page) || [297, 210];
    return [(e.clientX - box.left) / box.width * page[0], (e.clientY - box.top) / box.height * page[1]];
  }
  function inFrame(p) {
    const f = state.render && state.render.frame;
    return f && p[0] >= f[0] && p[0] <= f[0] + f[2] && p[1] >= f[1] && p[1] <= f[1] + f[3];
  }
  const HINTS = { place: t("Click the map where the place is."), route: t("Click each stop of the route; double-click the last one."), area: t("Click the corners of the area; double-click the last one.") };
  function setTool(tool) {
    state.tool = tool;
    state.drawing = [];
    $$("[data-tool]").forEach((b) => { b.classList.toggle("active", b.dataset.tool === tool); b.setAttribute("aria-pressed", b.dataset.tool === tool ? "true" : "false"); });
    stage.dataset.tool = tool;
    const h = $("[data-tool-hint]");
    h.hidden = tool === "move";
    h.textContent = HINTS[tool] || "";
    drawShapes();
  }
  $$("[data-tool]").forEach((b) => b.addEventListener("click", () => setTool(b.dataset.tool)));

  let clickTimer = null;
  sheet.addEventListener("click", (e) => {
    if (state.tool === "move") return;
    const p = pageXY(e);
    if (!inFrame(p)) return toast(t("Click inside the map frame."));
    if (state.tool === "place") return finishShape([p], e);
    clearTimeout(clickTimer);
    clickTimer = setTimeout(() => { state.drawing.push(p); drawShapes(); }, 0);
  });
  sheet.addEventListener("dblclick", (e) => {
    if (state.tool !== "route" && state.tool !== "area") return;
    e.preventDefault();
    clearTimeout(clickTimer);
    const pts = state.drawing.slice();
    const last = pageXY(e);
    const prev = pts[pts.length - 1];
    if (!prev || Math.hypot(prev[0] - last[0], prev[1] - last[1]) > 1) pts.push(last);
    if (pts.length < (state.tool === "area" ? 3 : 2)) return toast(state.tool === "area" ? t("An area needs at least three corners.") : t("A route needs at least two stops."));
    finishShape(pts, e);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.drawing.length) { state.drawing = []; drawShapes(); }
  });

  function drawShapes(cursor) {
    const svg = $("[data-draw]");
    const pts = cursor ? [...state.drawing, cursor] : state.drawing;
    if (!pts.length) return svg.replaceChildren();
    const ns = "http://www.w3.org/2000/svg";
    const shape = document.createElementNS(ns, state.tool === "area" && pts.length > 2 ? "polygon" : "polyline");
    shape.setAttribute("points", pts.map((p) => p.join(",")).join(" "));
    shape.setAttribute("class", "mk-draw-line");
    const dots = state.drawing.map((p) => { const c = document.createElementNS(ns, "circle"); c.setAttribute("cx", p[0]); c.setAttribute("cy", p[1]); c.setAttribute("r", 1.2); c.setAttribute("class", "mk-draw-dot"); return c; });
    svg.replaceChildren(shape, ...dots);
  }

  // Name what was drawn and add it to this map: a place (points), a route (route) or an area (region).
  async function finishShape(pts, e) {
    let lonlat;
    try { lonlat = (await api("/api/maker/lonlat", { points: pts })).points; } catch (err) { return toast(err.message); }
    const tool = state.tool, target = tool === "place" ? "points" : tool === "route" ? "route" : "region";
    if (tool !== "place" && !state.order.includes(target)) return toast(t("This engine has no %(a)s type in its library.", { a: target }));
    const anchor = el("span", "mk-anchor");
    anchor.style.left = e.clientX + "px"; anchor.style.top = e.clientY + "px";
    document.body.append(anchor);
    const local = { symbol: "battle" };
    window.CCUI.menu.open({ anchor, ariaLabel: t("Name it"), className: "mk-name-menu", onClose: () => { anchor.remove(); state.drawing = []; drawShapes(); }, render(panel) {
      panel.append(el("div", "mk-subheading", tool === "place" ? t("A new place") : tool === "route" ? t("A new route") : t("A new area")));
      const i = el("input");
      i.type = "text"; i.autocomplete = "off"; i.setAttribute("aria-label", t("Its name"));
      panel.append(i);
      if (tool === "place") {
        const g = el("div", "mk-symbols");
        for (const sy of state.symbols.slice(0, 12)) {
          const b = el("button", "chip-btn" + (sy.id === local.symbol ? " active" : ""), state.lang === "ro" ? sy.ro : sy.en);
          b.type = "button";
          b.addEventListener("click", () => { local.symbol = sy.id; $$(".chip-btn", g).forEach((x) => x.classList.toggle("active", x === b)); });
          g.append(b);
        }
        panel.append(g);
      }
      const add = el("button", "btn btn-sm primary", t("Add to the map"));
      add.type = "button";
      const go = () => {
        const name = i.value.trim();
        if (!name) return i.focus();
        const s = kind(target);
        if (tool === "place") s.adds.push({ label: name, at: lonlat[0], symbol: local.symbol });
        else if (tool === "route") s.adds.push({ names: { [state.lang]: name }, through: lonlat.map((p) => ({ at: p })) });
        else s.adds.push({ names: { [state.lang]: name }, outline: lonlat });
        s.on = true;
        window.CCUI.menu.close();
        folded.delete(target);
        changed();
        show("added", target, s.adds.length - 1);
        toast(t("%(a)s added. It is listed under its layer on the left.", { a: name }));
      };
      add.addEventListener("click", go);
      i.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
      panel.append(add);
      setTimeout(() => i.focus(), 0);
    } });
  }

  // ------------------------------------------------------------------ export

  const WHAT_HINTS = { map: t("The map frame alone, without title or legend."), sheet: t("The whole page: map, title, legend and notes."),
    blank: t("The map without place names, for a worksheet."), legend: t("The title, legend and notes alone.") };
  function drawExport() {
    for (const k of ["what", "format", "dpi", "background", "colours", "coords"]) seg(k, state.exp[k]);
    $("[data-what-hint]").textContent = WHAT_HINTS[state.exp.what];
    $("[data-dpi-row]").hidden = !["png", "jpg"].includes(state.exp.format);
    $("[data-coords-row]").hidden = !["map", "blank"].includes(state.exp.what);
    pickText("xpage", pageName(state.exp.xpage));
  }
  for (const k of ["what", "format", "dpi", "background", "colours", "coords"]) onSeg(k, (v) => { state.exp[k] = v; drawExport(); });
  $('[data-pick="xpage"]').addEventListener("click", (e) => choose(e.currentTarget,
    [{ value: "", label: t("As the map") }, ...state.pages.map((p) => ({ value: p, label: pageName(p), on: p === state.exp.xpage }))], (v) => { state.exp.xpage = v; drawExport(); }));
  $("[data-export]").addEventListener("click", async (e) => {
    const b = e.currentTarget;
    if (!state.catalog) return;
    b.disabled = true;
    setStatus(t("Exporting…"));
    try {
      const o = state.exp;
      const r = await api("/api/maker/export", { config: config(), options: { what: o.what, format: o.format, page: o.xpage, dpi: o.dpi, background: o.background, colours: o.colours, coords: o.coords } });
      const li = el("li", "mk-file");
      const a = el("a", "mk-file-link");
      a.href = r.url.startsWith(MOUNT) ? r.url : MOUNT + r.url; a.download = r.name;
      a.append(icon("file-down"), el("span", "", r.name));
      const size = r.pixels ? `${r.pixels[0]} × ${r.pixels[1]} px` : `${r.mm[0]} × ${r.mm[1]} mm`;
      li.append(a, el("span", "mk-file-sub", `${size} · ${Math.max(1, Math.round(r.bytes / 1024))} KB`));
      $("[data-files]").prepend(li);
      a.click();
      setStatus(t("Exported %(a)s.", { a: r.name }));
    } catch (err) { setStatus(err.message, true); toast(err.message); }
    b.disabled = false;
  });

  // ------------------------------------------------------------------ header: new, open, build, duplicate

  function newMap() {
    state.folder = null; state.dirty = false; state.base = null;
    useDefaults();
    for (const w of WORDS) { state.auto[w] = true; $(`[data-word="${w}"]`).value = ""; }
    $('[data-field="insetTitle"]').value = ""; $('[data-field="notes"]').value = "";
    $$("[data-legend]").forEach((i) => { i.value = ""; });
    for (const k of Object.keys(state.kinds)) delete state.kinds[k];
    state.order.forEach(kind);
    history.stack = []; history.pos = -1; drawUndo();
    $("[data-saved]").textContent = t("New map: it is saved once you change something.");
    const u = new URL(location.href); u.searchParams.delete("open"); window.history.replaceState(null, "", u);
    document.dispatchEvent(new CustomEvent("atlas-map", { detail: { name: "" } }));
    view.what = "map";
    drawPanels(); show("map"); loadCatalog();
  }
  // A new map starts from the map defaults (Settings > PDF engine > Maps).
  function useDefaults() {
    state.style = D.style; state.mapType = D.mapType; state.accent = D.accent; state.legend = D.legend; state.grey = D.grey; state.page = D.page; state.inset = "";
    state.relief = D.relief === true && Math.abs(D.reliefStrength - 0.28) < 0.001 ? null : { on: D.relief, strength: D.reliefStrength };
    $('[data-field="uniform"]').checked = D.uniform;
    if (D.lang) state.lang = D.lang;
  }
  async function openMap(name) {
    try {
      const r = await api(`/api/maker/open?name=${encodeURIComponent(name)}`);
      history.stack = []; history.pos = -1;
      fromConfig(r.config);
      state.folder = r.name; state.dirty = false;
      $("[data-saved]").textContent = t("Opened from C: > Maps > %(a)s", { a: r.name });
      history_replace(r.name);
      loadCatalog();
    } catch (e) { toast(e.message); }
  }
  const act = (name, fn) => document.querySelectorAll(`[data-mk="${name}"]`).forEach((b) => b.addEventListener("click", (e) => fn(e.currentTarget)));
  act("new", newMap);
  act("open", async (b) => {
    let maps = [];
    try { maps = (await api("/api/maps")).maps.filter((m) => m.maker); } catch (e) { return toast(e.message); }
    if (!maps.length) return toast(t("No maps made in the map maker yet."));
    const row = $("[data-mk-map-row]");
    const anchor = row && row.offsetParent ? row : document.querySelector(".page-header-narrow .action-menu-trigger") || b;
    choose(anchor, maps.map((m) => ({ value: m.name, label: m.title + (m.year !== undefined && m.year !== null ? " · " + yearText(m.year) : ""), on: m.name === state.folder })), openMap, true);
  });
  act("duplicate", async () => {
    if (!state.folder) return toast(t("Nothing to duplicate yet: the map is saved once you change something."));
    try {
      const r = await api("/api/maker/duplicate", { folder: state.folder });
      state.folder = r.name; state.base = r.config;
      $("[data-saved]").textContent = t("Duplicated as C: > Maps > %(a)s", { a: r.name });
      history_replace(r.name);
    } catch (e) { toast(e.message); }
  });
  async function queue(kindName) {
    if (!state.folder) return toast(t("Change something first: the map is saved, then built."));
    clearTimeout(timer);
    if (state.dirty) await sync();
    const f = new FormData();
    f.append("name", state.folder); f.append("kind", kindName);
    try {
      const r = await fetch("/atlas/build", { method: "POST", body: f, headers: { "X-Requested-With": "fetch" } });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || "HTTP " + r.status);
      toast(kindName === "quiz" ? t("The worksheet map is being made: it appears in Maps.") : t("Building: the finished map appears in Maps."));
    } catch (e) { toast(e.message); }
  }
  act("build", () => queue("build"));
  // Titles and wording, and Export: the hidden blocks move into a window and back when it closes.
  function openWindow(name) {
    const src = $(`[data-window="${name}"]`, root);
    if (!src) return;
    const kids = [...src.childNodes];
    const primary = $("[data-window-primary]", src);
    const m = window.CCUI.modal.open({ title: src.dataset.title, className: "mk-window", onClose: () => { src.append(...kids); } });
    m.body.append(...kids.filter((k) => k !== primary));
    const done = el("button", "btn ghost", t("Done"));
    done.type = "button";
    done.addEventListener("click", m.close);
    m.footer.append(done, el("span", "spacer"));
    if (primary) m.footer.append(primary);
    if (name === "export") drawExport();
  }
  document.querySelectorAll("[data-mk-window]").forEach((b) => b.addEventListener("click", () => openWindow(b.dataset.mkWindow)));
  act("quiz", () => queue("quiz"));
  document.querySelectorAll("[data-mk-history]").forEach((b) => b.addEventListener("click", () => travel(b.dataset.mkHistory === "undo" ? -1 : 1)));
  document.addEventListener("keydown", (e) => {
    const typing = e.target.closest && e.target.closest("input, textarea, [contenteditable]");
    const mod = e.ctrlKey || e.metaKey;
    if (mod && !typing && e.key.toLowerCase() === "z") { e.preventDefault(); travel(e.shiftKey ? 1 : -1); }
    else if (mod && e.key.toLowerCase() === "b") { e.preventDefault(); queue("build"); }
    else if (mod && e.key.toLowerCase() === "o") { e.preventDefault(); document.querySelector('[data-mk="open"]').click(); }
    else if (e.altKey && e.key.toLowerCase() === "n") { e.preventDefault(); newMap(); }
  });

  // ------------------------------------------------------------------ the Map panel's fields

  $('[data-pick="region"]').addEventListener("click", (e) => {
    const groups = {};
    for (const [key, r] of Object.entries(state.regions)) (groups[r.group] = groups[r.group] || []).push({ value: key, label: r.label, on: key === state.region });
    const entries = [];
    for (const list of Object.values(groups)) { if (entries.length) entries.push(null); entries.push(...list); }
    entries.push(null, { value: "__own", label: t("Own area: west, south, east, north…") });
    choose(e.currentTarget, entries, (v) => {
      if (v === "__own") { $("[data-own]").hidden = false; return; }
      $("[data-own]").hidden = true;
      state.region = v; state.dirty = true; drawPanels(); loadCatalog();
    }, true);
  });
  $("[data-own-use]").addEventListener("click", () => {
    const v = ["w", "s", "e", "n"].map((k) => parseFloat($(`[data-own-edge="${k}"]`).value));
    if (v.some(isNaN) || v[0] >= v[2] || v[1] >= v[3]) return toast(t("Give the four edges in degrees: west is less than east, south less than north."));
    state.region = v.join(","); state.dirty = true; $("[data-own]").hidden = true; drawPanels(); loadCatalog();
  });
  const year = $('[data-field="year"]');
  year.addEventListener("input", () => { $("[data-year-text]").textContent = yearText(year.value); });
  year.addEventListener("change", () => { const y = parseInt(year.value, 10); if (isNaN(y)) return; state.year = y; state.dirty = true; loadCatalog(); });
  onSeg("lang", (v) => { state.lang = v; state.dirty = true; drawPanels(); loadCatalog(); });
  onSeg("legend", (v) => { state.legend = v; changed(); });
  $('[data-pick="page"]').addEventListener("click", (e) => choose(e.currentTarget, state.pages.map((p) => ({ value: p, label: pageName(p), on: p === state.page })),
    (v) => { state.page = v; pickText("page", pageName(v)); changed(); }));
  $('[data-pick="inset"]').addEventListener("click", (e) => choose(e.currentTarget,
    [{ value: "", label: t("None"), on: !state.inset }, null, ...Object.entries(state.regions).map(([k, r]) => ({ value: k, label: r.label, on: k === state.inset }))],
    (v) => { state.inset = v; drawPanels(); changed(); }, true));
  for (const w of WORDS) {
    $(`[data-word="${w}"]`).addEventListener("input", () => { state.auto[w] = false; drawAutoMarks(); changed(); });
    $(`[data-auto="${w}"]`).addEventListener("click", () => { state.auto[w] = true; drawAutoMarks(); changed(); });
  }
  function drawAutoMarks() { for (const w of WORDS) $(`[data-auto="${w}"]`).hidden = state.auto[w]; }
  $('[data-field="relief"]').addEventListener("change", (e) => { state.relief = { on: e.target.checked, strength: parseFloat($('[data-field="reliefStrength"]').value) || 0.28 }; changed(); });
  $('[data-field="reliefStrength"]').addEventListener("change", (e) => { state.relief = { on: true, strength: Math.min(0.8, Math.max(0.05, parseFloat(e.target.value) || 0.28)) }; $('[data-field="relief"]').checked = true; changed(); });
  $('[data-field="grey"]').addEventListener("change", (e) => { state.grey = e.target.checked; changed(); });
  for (const sel of ['[data-field="uniform"]', '[data-field="insetTitle"]', '[data-field="notes"]']) $(sel).addEventListener("change", changed);
  $$("[data-legend]").forEach((i) => i.addEventListener("change", changed));

  // ------------------------------------------------------------------ start

  async function start() {
    const opt = await api("/api/options");
    state.regions = opt.regions;
    state.pages = opt.pages;
    const d = opt.defaults || {};
    state.region = d.area && opt.regions[d.area] ? d.area : Object.keys(opt.regions)[0];
    if (d.year !== undefined) state.year = parseInt(d.year, 10);
    if (document.documentElement.lang === "ro") state.lang = "ro";
    if (!root.dataset.open) useDefaults();
    api("/api/symbols").then((r) => { state.symbols = r.symbols; }).catch(() => {});
    await loadStyles();
    drawPanels();
    drawExport();
    drawUndo();
    setTool("move");
    if (root.dataset.open) return openMap(root.dataset.open);
    $("[data-saved]").textContent = t("New map: it is saved once you change something.");
    loadCatalog();
  }
  start().catch((e) => setStatus(e.message, true));
})();
