// Cartobench map maker: the region and the year are the only inputs; everything listed is what
// existed there then. Each kind of data is one row; the centre shows the real Cartobench render.
"use strict";
const MOUNT = document.documentElement.dataset.base || "";  // the map maker may sit under a path (Curodav: /atlas/maker/app)
// Inside Curodav the frame takes the page's accent colour, so its buttons match the app around it (same origin, so readable).
if (MOUNT) {
  try {
    const accent = getComputedStyle(window.parent.document.documentElement).getPropertyValue("--accent").trim();
    if (accent) document.documentElement.style.setProperty("--accent", accent);
  } catch (e) { /* not framed by Curodav: keep the own accent */ }
}
const here = () => location.pathname.slice(MOUNT.length) || "/";
// no inline handlers (a page under a strict content security policy): forms that only hold fields never submit
document.addEventListener("submit", (e) => { if (e.target.matches("form[data-no-submit]")) e.preventDefault(); }, true);

// rows from the data packs; the rows of your data library (battle, campaign …) come with the catalog
const BUILTIN = ["states", "cities", "rivers", "lakes", "mountains", "deserts", "points"];
let KINDS = BUILTIN.slice();
const DEFAULT = new Proxy({points: "none"}, {get: (o, k) => (k in o ? o[k] : "main")});
const SHOWN = 400;  // items drawn in one list at a time; the filter finds the rest
const $ = (id) => document.getElementById(id);

const state = {
  catalog: null,
  kinds: {},
  lib: {types: {}, datasets: []},
  mapType: "mixed",      // politică, naturală, blanc, mixtă: which rows are open
  folder: null,          // maps/<folder>: made from the title on the first change
  dirty: false,          // something changed since the last save
  base: null,            // the opened map.yaml, so what the form does not show is kept
  auto: {title: true, subtitle: true, description: true},
};
function ensureKind(k) {
  if (!state.kinds[k]) state.kinds[k] = {on: DEFAULT[k] !== "none", mode: DEFAULT[k], sel: new Set(), adds: [],
                                         filter: "", open: false};
  return state.kinds[k];
}
BUILTIN.forEach(ensureKind);
const isLib = (k) => !BUILTIN.includes(k);

async function api(path, body) {
  const r = await fetch(path.startsWith("/") ? MOUNT + path : path, body ? {method: "POST", headers: {"Content-Type": "application/json"},
                                      body: JSON.stringify(body)} : {});
  const j = await r.json().catch(() => ({error: `HTTP ${r.status}`}));
  if (!r.ok) throw Object.assign(new Error(j.error || `HTTP ${r.status}`), {status: r.status});
  return j;
}

function yearText(y, lang) {
  y = parseInt(y, 10);
  if (isNaN(y)) return "";
  if (lang === "ro") return y < 0 ? `${-y} î.Hr.` : (y < 1000 ? `${y} d.Hr.` : `${y}`);
  return y < 0 ? `${-y} BC` : (y < 1000 ? `AD ${y}` : `${y}`);
}

// ------------------------------------------------------------------ rows

function items(k) { return (state.catalog && state.catalog.kinds[k]) || []; }

function applyMode(k) {
  const s = state.kinds[k], list = items(k);
  if (s.mode === "all") s.sel = new Set(list.map(i => String(i.id)));
  else if (s.mode === "main") s.sel = new Set(list.filter(i => i.main).map(i => String(i.id)));
  else if (s.mode === "none") s.sel = new Set();
  else {  // custom: keep what still exists in the new region/year
    const ids = new Set(list.map(i => String(i.id)));
    s.sel = new Set([...s.sel].filter(id => ids.has(id)));
  }
}

function buildRows() {
  const box = $("rows");
  box.innerHTML = "";
  for (const k of KINDS) {
    const node = $("rowTpl").content.firstElementChild.cloneNode(true);
    node.dataset.kind = k;
    const s = state.kinds[k];
    node.querySelector(".on").checked = s.on;
    node.querySelector(".on").addEventListener("change", e => { s.on = e.target.checked; drawRow(k); changed(); });
    node.querySelector(".open").addEventListener("click", () => {
      s.open = !s.open; node.classList.toggle("expanded", s.open);
      node.querySelector(".body").hidden = !s.open; drawRow(k);
    });
    for (const b of node.querySelectorAll("[data-set]")) {
      b.addEventListener("click", () => { s.mode = b.dataset.set; s.on = true; applyMode(k); drawRow(k); changed(); });
    }
    node.querySelector(".filter").addEventListener("input", e => { s.filter = e.target.value; drawList(k); });
    node.querySelector(".items").addEventListener("change", e => {
      if (!e.target.matches("input[type=checkbox]")) return;
      const id = e.target.dataset.id;
      e.target.checked ? s.sel.add(id) : s.sel.delete(id);
      s.mode = "custom"; s.on = true; drawRow(k, false); changed();
    });
    addForm(k, node.querySelector(".addform"));
    rowLookForm(k, node.querySelector(".rowlook"));
    box.appendChild(node);
  }
}

function row(k) { return document.querySelector(`.krow[data-kind="${k}"]`); }

// what the chosen type of map shows (politică, naturală, blanc, mixtă)
function allowed(k) {
  const t = state.catalog && state.catalog.map_types && state.catalog.map_types[state.mapType || "mixed"];
  if (!t || t.allows === "all") return true;
  return t.allows.includes(k) || (isLib(k) && t.allows.includes("library"));
}

function drawRow(k, list = true) {
  const node = row(k), s = state.kinds[k], cat = state.catalog;
  node.querySelector(".label").textContent = cat ? cat.labels[k] : k;
  const ok = allowed(k);
  node.classList.toggle("disabled", !ok);
  node.querySelector(".on").disabled = !ok;
  node.querySelector(".on").checked = s.on && ok;
  if (!ok) {
    const t = cat.map_types[state.mapType];
    node.querySelector(".count").textContent = $("lang").value === "ro" ? `oprit într-o hartă ${t.name.toLowerCase()}`
      : `off in a ${t.name.toLowerCase()} map`;
    if (list) drawList(k);
    return;
  }
  const n = items(k).length, picked = s.on ? s.sel.size + s.adds.length : 0;
  node.querySelector(".count").textContent = n || s.adds.length ? `${picked} of ${n + s.adds.length}` : (cat ? "none here" : "");
  if (list) drawList(k);
  drawAdded(k);
  drawUntranslated();
}

function drawList(k) {
  const node = row(k), s = state.kinds[k];
  if (!s.open) return;
  const f = s.filter.trim().toLowerCase();
  const all = items(k).filter(i => !f || i.name.toLowerCase().includes(f) || String(i.id).toLowerCase().includes(f));
  const ul = node.querySelector(".items");
  ul.innerHTML = "";
  const frag = document.createDocumentFragment();
  const e = edits(k), ro = $("lang").value === "ro";
  for (const i of all.slice(0, SHOWN)) {
    const li = document.createElement("li");
    if (i.main) li.className = "main";
    const id = String(i.id);
    const changedHere = ["rename", "alt", "rank", "position", "colors", "symbol"].some(f => e[f][id] !== undefined) || e.nolabel.includes(id);
    li.innerHTML = `<label><input type="checkbox" data-id="${escapeAttr(id)}"${s.on && s.sel.has(id) ? " checked" : ""}>
      <span class="name"></span>
      ${i.capital ? `<span class="tag cap">${ro ? "capitală" : "capital"}</span>` : ""}
      ${i.untranslated && !e.rename[id] ? `<span class="tag untr" title="${ro ? "fără nume în română: redenumește-l" : "no name in this language: rename it"}">${ro ? "netradus" : "untranslated"}</span>` : ""}
      ${changedHere ? `<span class="tag edited">${ro ? "schimbat" : "changed"}</span>` : ""}
      <span class="acts"><button type="button" data-a="here" title="${ro ? "Schimbă pe această hartă: nume, al doilea rând, rang, poziția numelui" : "Change on this map: name, second line, rank, where the name goes"}"><i class="ico">&#xe1f9;</i></button>
      ${isLib(k) ? `<button type="button" data-a="lib" title="${ro ? "Editează în bibliotecă (pentru toate hărțile)" : "Edit in the library (for every map)"}"><i class="ico">&#xe0ad;</i></button>` : ""}</span></label>`;
    li.querySelector(".name").textContent = e.rename[id] || i.name;
    li.querySelector("[data-a=here]").addEventListener("click", (ev) => { ev.preventDefault(); editHere(k, i, li); });
    if (isLib(k)) li.querySelector("[data-a=lib]").addEventListener("click", (ev) => { ev.preventDefault(); editItem(k, i, li); });
    frag.appendChild(li);
  }
  ul.appendChild(frag);
  ul.hidden = all.length === 0;
  node.querySelector(".more").textContent = all.length > SHOWN ? `${all.length - SHOWN} more: type in the filter to find them.`
    : (items(k).length === 0 ? (isLib(k) ? "None in your library for this region and year: add one below." :
       "Nothing of this kind here in this year.") : "");
}

function escapeAttr(s) { return s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;"); }

// custom items: points with coordinates, or a route through places
function addForm(k, box) {
  if (["states", "rivers", "lakes", "mountains", "deserts"].includes(k)) { box.closest(".add").hidden = true; return; }
  if (isLib(k)) return libraryAddForm(k, box);
  const route = false;
  box.innerHTML = route
    ? `<input class="wide" data-f="label" placeholder="name, e.g. March of the army">
       <input class="wide" data-f="through" placeholder="through places, comma-separated: Pella, Sardis, Gordion">
       <button type="button">add</button>`
    : `<input class="wide" data-f="label" placeholder="name">
       <input data-f="lon" type="number" step="0.01" placeholder="lon (°E)">
       <input data-f="lat" type="number" step="0.01" placeholder="lat (°N)">
       ${k === "points" ? `<select data-f="symbol"><option>battle</option><option>siege</option><option>temple</option>
         <option>fortress</option><option>ruins</option><option>port</option><option>mine</option></select>` : ""}
       <button type="button" class="primary small">add</button>`;
  box.querySelector("button").addEventListener("click", () => {
    const v = (f) => (box.querySelector(`[data-f=${f}]`) || {}).value;
    const label = (v("label") || "").trim();
    if (!label) return;
    let item;
    if (route) {
      const through = (v("through") || "").split(",").map(x => x.trim()).filter(Boolean);
      if (through.length < 2) return alert("A route needs at least two places.");
      item = {label, through};
    } else {
      const lon = parseFloat(v("lon")), lat = parseFloat(v("lat"));
      if (isNaN(lon) || isNaN(lat)) return alert("Give the coordinates (longitude, latitude).");
      item = {label, at: [lon, lat]};
      if (k === "points") item.symbol = v("symbol");
    }
    const s = state.kinds[k];
    s.adds.push(item); s.on = true;
    box.querySelectorAll("input").forEach(i => i.value = "");
    drawRow(k); changed();
  });
}

function drawAdded(k) {
  const ul = row(k).querySelector(".added"), s = state.kinds[k];
  if (!ul) return;
  ul.innerHTML = "";
  s.adds.forEach((a, n) => {
    const li = document.createElement("li");
    const label = a.label || Object.values(a.names || {})[0] || a.name || "?";
    li.textContent = a.through ? `${label}: ${a.through.map(stopText).join(" → ")}` :
      a.at ? `${label} (${a.at[0]}, ${a.at[1]})` : `${label} (only on this map)`;
    const b = document.createElement("button");
    b.type = "button"; b.className = "ghost small"; b.textContent = "×"; b.title = "remove";
    b.addEventListener("click", () => { s.adds.splice(n, 1); drawRow(k); changed(); });
    li.appendChild(b);
    ul.appendChild(li);
  });
}

// ------------------------------------------------------------------ map.yaml from the form, and back

// what you changed on this map for one kind: rename, second line, rank, hidden names, positions, colours
function edits(k) {
  const s = ensureKind(k);
  s.edits = s.edits || {};
  for (const f of ["rename", "alt", "rank", "position", "colors", "symbol"]) s.edits[f] = s.edits[f] || {};
  s.edits.nolabel = s.edits.nolabel || [];
  s.look = s.look || {name: "", style: {}};
  return s.edits;
}

function extras(k) {
  const e = edits(k), s = state.kinds[k], x = {};
  for (const f of ["rename", "alt", "rank", "position", "colors", "symbol"]) if (Object.keys(e[f]).length) x[f] = e[f];
  if (e.nolabel.length) x.nolabel = e.nolabel;
  if (s.look.name) x.name = s.look.name;
  if (Object.keys(s.look.style || {}).length) x.style = s.look.style;
  return x;
}

function showValue(k) {
  const v = showValue0(k), w = state.kinds[k].window, ex = extras(k);
  if (v === "none") return v;
  if (!w && !Object.keys(ex).length) return v;
  const o = typeof v === "string" ? {from: v === "all" ? "all" : "main"} : {...v};
  Object.assign(o, ex);
  if (w) o.window = w;
  return o;
}

function showValue0(k) {
  const s = state.kinds[k], list = items(k);
  const add = s.adds.length ? {add: s.adds} : null;
  if (!s.on) return "none";
  if (list.length === 0 && !add) return s.mode === "all" ? "all" : (s.mode === "none" ? "none" : "main");  // nothing here now
  if (s.sel.size === 0 && !add) return "none";
  const idOf = new Map(list.map(i => [String(i.id), i.id]));
  if ((s.mode === "main" || s.mode === "all") && !add) return s.mode;
  if (s.mode === "main" || s.mode === "all") return {from: s.mode, ...add};
  if (s.sel.size === 0) return add ? {only: [], ...add} : "none";
  const main = new Set(list.filter(i => i.main).map(i => String(i.id)));
  const also = [...s.sel].filter(id => !main.has(id)), except = [...main].filter(id => !s.sel.has(id));
  if (also.length === 0 && except.length === 0) return add ? {...add} : "main";
  if (also.length + except.length <= s.sel.size) {
    const v = {};
    if (except.length) v.except = except.map(id => idOf.get(id));
    if (also.length) v.also = also.map(id => idOf.get(id));
    return {...v, ...add};
  }
  return {only: [...s.sel].map(id => idOf.get(id)), ...add};
}

const WORDS = ["title", "subtitle", "description"];

// the map as map.yaml holds it; what an opened map.yaml says beyond the form (notes, page, layers …) is kept
function config() {
  const lang = $("lang").value, year = parseInt($("year").value, 10);
  const reg = $("region").value, base = state.base || {};
  const map = {...(base.map || {})};
  map.type = state.mapType || "mixed";
  for (const w of WORDS) {
    const v = $(w).value.trim();
    if (v) map[w] = v; else delete map[w];
    map[`${w}_auto`] = state.auto[w];
  }
  const cfg = {...base, map, region: reg.includes(",") ? reg.split(",").map(Number) : reg, year, language: lang,
               style: state.style || "auto", show: {}};
  const look = {};
  if ($("accentOn").checked) look.accent = $("accent").value;
  if ($("legendPos").value) look.legend = $("legendPos").value;
  if (Object.keys(look).length) cfg.look = look; else delete cfg.look;
  delete cfg.area;
  map.page = $("page").value;
  // relief: as the type of map has it, or switched by hand (and how strong)
  if (state.relief) {
    cfg.background = {...(base.background || {}), relief: state.relief.on ? {strength: state.relief.strength} : false};
  } else if (cfg.background) { cfg.background = {...cfg.background}; delete cfg.background.relief;
    if (!Object.keys(cfg.background).length) delete cfg.background; }
  // a detail map (inset) of a smaller area, in the band under the map
  const ins = $("insetRegion").value;
  if (ins) {
    const r = state.regions[ins];
    cfg.insets = [{bbox: r ? r.bbox : ins.split(",").map(Number), title: $("insetTitle").value.trim() || (r ? r.label : ""),
                   region: ins}];
    map.layout = "band"; map.band = ["legend", "inset", "title"];
  } else if (cfg.insets && (cfg.insets[0] || {}).region !== undefined) {
    delete cfg.insets; delete map.band; if (map.layout === "band" && !$("legendPos").value) delete map.layout;
  }
  if ($("mapOnly").checked) cfg.export = {...(base.export || {}), map_only: true, coordinates: $("coords").value};
  else if (cfg.export) { cfg.export = {...cfg.export}; delete cfg.export.map_only; if (!Object.keys(cfg.export).length) delete cfg.export; }
  const labels = {...(base.labels || {})};
  if ($("uniform").checked) labels.places = "uniform"; else delete labels.places;
  if (Object.keys(labels).length) cfg.labels = labels; else delete cfg.labels;
  const notes = $("notesText").value.split("\n").map(x => x.trim()).filter(Boolean);
  if (notes.length) cfg.notes = notes; else delete cfg.notes;
  const legend = {...(base.legend || {})};
  document.querySelectorAll("[data-legend]").forEach(i => { if (i.value.trim()) legend[i.dataset.legend] = i.value.trim(); else delete legend[i.dataset.legend]; });
  if (Object.keys(legend).length) cfg.legend = legend; else delete cfg.legend;
  for (const k of KINDS) {
    const v = showValue(k);
    if (JSON.stringify(v) !== JSON.stringify(DEFAULT[k])) cfg.show[k] = v;
  }
  return cfg;
}

function fromConfig(cfg) {  // an opened map.yaml -> the rows
  if (Array.isArray(cfg.region)) {  // an area of its own (bbox)
    const v = cfg.region.join(",");
    if (![...$("region").options].some(o => o.value === v)) $("region").appendChild(new Option(`own area (${v})`, v));
    $("region").value = v;
  } else $("region").value = cfg.region || "";
  $("year").value = cfg.year;
  $("lang").value = cfg.language || (cfg.map || {}).language || "en";
  state.base = cfg;
  state.style = cfg.style || "auto";
  state.mapType = (cfg.map || {}).type || "mixed";
  const look = cfg.look || {};
  $("accentOn").checked = !!look.accent; if (look.accent) $("accent").value = look.accent;
  $("legendPos").value = look.legend || "";
  drawStyles();
  const mp = cfg.map || {};
  for (const w of WORDS) {  // a word written in map.yaml without a flag is the user's own
    $(w).value = mp[w] || "";
    state.auto[w] = mp[`${w}_auto`] !== undefined ? !!mp[`${w}_auto`] : !mp[w];
  }
  drawAutoMarks();
  $("page").value = mp.page || "A4_landscape";
  const rel = (cfg.background || {}).relief;
  state.relief = rel === undefined ? null : {on: rel !== false, strength: (rel && rel.strength) || 0.28};
  $("reliefOn").checked = state.relief ? state.relief.on : true;
  $("reliefStrength").value = state.relief ? state.relief.strength : 0.28;
  const inset = (cfg.insets || [])[0];
  $("insetRegion").value = inset && inset.region ? inset.region : "";
  $("insetTitle").value = inset ? inset.title || "" : "";
  $("mapOnly").checked = !!(cfg.export || {}).map_only;
  $("coords").value = (cfg.export || {}).coordinates || "none";
  $("uniform").checked = (cfg.labels || {}).places === "uniform";
  $("notesText").value = (cfg.notes || []).filter(n => n !== mp.description).join("\n");
  document.querySelectorAll("[data-legend]").forEach(i => i.value = (cfg.legend || {})[i.dataset.legend] || "");
  const show = cfg.show || {};
  for (const k of new Set([...KINDS, ...Object.keys(show)])) {
    const v = k in show ? show[k] : DEFAULT[k], s = ensureKind(k);
    s.window = (v && typeof v === "object" && v.window) || null;  // kept as written: not shown in the UI
    s.adds = (v && typeof v === "object" && !Array.isArray(v) && v.add) ? [...v.add] : [];
    s.on = v !== "none" || s.adds.length > 0;
    s.mode = typeof v === "string" ? v : "custom";
    s.pending = typeof v === "object" ? v : null;  // resolved once the catalog is loaded
    const e = edits(k), o = (v && typeof v === "object") ? v : {};
    for (const f of ["rename", "alt", "rank", "position", "colors", "symbol"])
      e[f] = Object.fromEntries(Object.entries(o[f] || {}).map(([a, b]) => [String(a), b]));
    e.nolabel = (o.nolabel || []).map(String);
    s.look = {name: o.name || "", style: {...(o.style || {})}};
  }
}

function resolvePending() {
  for (const k of KINDS) {
    const s = state.kinds[k], v = s.pending;
    if (!v) continue;
    const list = items(k), str = (a) => (a || []).map(String);
    if (v.only) s.sel = new Set(str(v.only));
    else {
      const base = v.from === "all" ? list : list.filter(i => i.main);
      const ex = new Set(str(v.except));
      s.sel = new Set([...base.map(i => String(i.id)).filter(id => !ex.has(id)), ...str(v.also)]);
    }
    s.pending = null;
  }
}

// ------------------------------------------------------------------ catalog and render

let catalogSeq = 0;
async function loadCatalog() {
  const region = $("region").value, year = $("year").value, lang = $("lang").value;
  $("yearText").textContent = yearText(year, lang);
  if (!region || year === "") return;
  const mine = ++catalogSeq;
  // a hand-made choice is kept as a change to the main set, so it carries over to another year or region
  for (const k of KINDS) {
    const s = state.kinds[k];
    if (state.catalog && s.mode === "custom" && !s.pending && s.on) {
      const v = showValue(k);
      if (v && typeof v === "object") { const {add, ...diff} = v; s.pending = diff; }
    }
  }
  setStatus("Reading what existed there in " + yearText(year, lang) + " …", "busy");
  try {
    const cat = await api(`/api/catalog?region=${encodeURIComponent(region)}&year=${encodeURIComponent(year)}&lang=${lang}&geometry=0`);
    if (mine !== catalogSeq) return;
    state.catalog = cat;
    if (JSON.stringify(cat.order) !== JSON.stringify(KINDS)) {
      KINDS = cat.order; KINDS.forEach(ensureKind); buildRows();
    }
    for (const k of KINDS) if (!state.kinds[k].pending) applyMode(k);
    // the year boxes of the add forms follow the map's year until you change them
    document.querySelectorAll(".addform [data-f=date], .addform [data-f=from]").forEach(i => {
      if (!i.dataset.touched) i.value = cat.year;
    });
    resolvePending();
    KINDS.forEach(k => drawRow(k));
    drawMapTypes();
    schedule(0);
  } catch (e) {
    if (mine === catalogSeq) setStatus(e.message, "error");
  }
}

let timer = null, renderSeq = 0;
// every change: name the map, save it (once you have changed something), then draw it
function changed() { state.dirty = true; schedule(); }
function schedule(ms = 900) { clearTimeout(timer); timer = setTimeout(sync, ms); }

function counts() {
  const out = {};
  for (const k of KINDS) {
    const s = state.kinds[k];
    if (s.on && allowed(k) && s.sel.size + s.adds.length) out[k] = s.sel.size + s.adds.length;
  }
  return out;
}

function applyWords(map) {  // the automatic words the server made; your own stay as you wrote them
  for (const w of WORDS) if (state.auto[w]) $(w).value = map[w] || "";
}

async function sync() {
  if (!state.catalog) return;
  remember();
  try {
    if (state.dirty) {
      state.dirty = false;  // a change made while this is on its way schedules another save
      let r;
      try { r = await api("/api/maker/update", {config: config(), counts: counts(), folder: state.folder}); }
      catch (e) { state.dirty = e.status !== 409; throw e; }
      state.folder = r.name;
      $("saved").className = "status-chip ok";
      state.base = {...(state.base || {}), map: r.config.map};
      applyWords(r.config.map);
      if (![...$("open").options].some(o => o.value === r.name)) $("open").appendChild(new Option(r.name, r.name));
      $("open").value = r.name;
      if (r.renamed_from) [...$("open").options].filter(o => o.value === r.renamed_from).forEach(o => o.remove());
      $("saved").textContent = `Saved · ${r.file}`;
      $("saved").title = r.renamed_from ? `moved from maps/${r.renamed_from}` : "";
    } else {
      const r = await api("/api/maker/names", {config: config(), counts: counts()});
      applyWords(r.map);
    }
  } catch (e) {
    $("saved").textContent = "Not saved";
    setStatus(e.message, "error");
    if (e.status === 409) return;
  }
  render();
}

function drawAutoMarks() {
  for (const w of WORDS) {
    const b = document.querySelector(`[data-auto="${w}"]`);
    if (b) b.hidden = state.auto[w];
  }
}

function newMap() {
  state.folder = null; state.dirty = false; state.base = null; state.style = "auto"; state.mapType = "mixed";
  $("accentOn").checked = false; $("legendPos").value = ""; drawStyles();
  state.relief = null; $("reliefOn").checked = true; $("reliefStrength").value = 0.28;
  $("insetRegion").value = ""; $("insetTitle").value = "";
  $("page").value = "A4_landscape"; $("mapOnly").checked = false; $("coords").value = "none"; $("uniform").checked = false;
  $("notesText").value = ""; document.querySelectorAll("[data-legend]").forEach(i => i.value = "");
  history.stack = []; history.pos = -1; drawUndo();
  for (const w of WORDS) { state.auto[w] = true; $(w).value = ""; }
  drawAutoMarks();
  for (const k of Object.keys(state.kinds)) delete state.kinds[k];
  KINDS.forEach(ensureKind);
  $("open").value = ""; $("saved").textContent = "New map: it is saved once you change something.";
  buildRows(); loadCatalog();
}

async function render() {
  if (!state.catalog) return;
  const mine = ++renderSeq, t0 = performance.now();
  const cfg = config();
  $("png").classList.add("old");
  setStatus("Drawing the map …", "busy");
  try {
    const r = await api("/api/maker/render", {config: cfg, dpi: 90});
    if (r.stale || mine !== renderSeq) return;
    $("png").src = r.image || r.png;
    $("png").classList.remove("old");
    $("yaml").textContent = r.yaml;
    $("notes").innerHTML = "";
    for (const n of r.notes || []) {
      const li = document.createElement("li"); li.textContent = n; $("notes").appendChild(li);
    }
    $("notesSum").textContent = `Notes (${(r.notes || []).length})`;
    state.picked = r.style; drawStyles();
    const c = r.cache || {}, cached = (c.hit || 0) + (c.disk || 0);
    setStatus(`Drawn in ${r.seconds} s (${((performance.now() - t0) / 1000).toFixed(1)} s with the wait)` +
              (cached ? ` · ${cached} stage(s) from the cache, ${c.miss || 0} redone` : "") + ".");
  } catch (e) {
    if (mine === renderSeq) setStatus(e.message, "error");
  }
}

function setStatus(text, cls = "") { const s = $("status"); s.textContent = text; s.className = "status " + cls; }

// ------------------------------------------------------------------ start

async function start() {
  const opt = await api("/api/options");
  state.regions = opt.regions;
  const groups = {};
  for (const [key, r] of Object.entries(opt.regions)) (groups[r.group] = groups[r.group] || []).push([key, r]);
  for (const [g, list] of Object.entries(groups)) {
    const og = document.createElement("optgroup"); og.label = g;
    for (const [key, r] of list) og.appendChild(new Option(r.label, key));
    $("region").appendChild(og);
  }
  for (const m of opt.maps) $("open").appendChild(new Option(m, m));
  $("region").appendChild(new Option("Own area (west, south, east, north) …", "__own"));
  for (const [key, r] of Object.entries(opt.regions)) $("insetRegion").appendChild(new Option(r.label, key));
  const d = opt.defaults || {};
  $("region").value = d.area && opt.regions[d.area] ? d.area : "achaemenid-empire";
  if (d.year !== undefined) $("year").value = d.year;
  buildRows();
  loadLibrary().catch(() => {});
  for (const id of ["region", "year", "lang"]) $(id).addEventListener("change", () => { state.dirty = true; loadCatalog(); });
  $("year").addEventListener("input", () => $("yearText").textContent = yearText($("year").value, $("lang").value));
  for (const w of WORDS) {
    $(w).addEventListener("input", () => { state.auto[w] = false; drawAutoMarks(); changed(); });
    document.querySelector(`[data-auto="${w}"]`).addEventListener("click", () => {
      state.auto[w] = true; drawAutoMarks(); changed();
    });
  }
  $("newMap").addEventListener("click", newMap);
  for (const id of ["accentOn", "accent", "legendPos"]) $(id).addEventListener("change", changed);
  api("/api/styles").then(r => { state.styles = r.styles; drawStyles(); }).catch(() => {});
  $("duplicate").addEventListener("click", async () => {
    if (!state.folder) return setStatus("Nothing to duplicate yet: the map is saved once you change something.");
    try {
      const r = await api("/api/maker/duplicate", {folder: state.folder});
      state.folder = r.name; state.base = r.config;
      $("open").appendChild(new Option(r.name, r.name)); $("open").value = r.name;
      $("saved").textContent = `Duplicated · maps/${r.name}/map.yaml`;
    } catch (e) { setStatus(e.message, "error"); }
  });
  $("open").addEventListener("change", async () => {
    const name = $("open").value;
    if (!name) return;
    try {
      const r = await api(`/api/maker/open?name=${encodeURIComponent(name)}`);
      fromConfig(r.config); state.folder = r.name; state.dirty = false;
      $("saved").textContent = `Opened · maps/${r.name}/map.yaml`;
      loadCatalog();
    } catch (e) {
      setStatus(e.status === 422 ? e.message : "Could not open: " + e.message, "error");
    }
  });
  wireHeader();
  drawUndo();
  if (here() !== "/") route(here());
  const q = new URLSearchParams(location.search);  // /?open=<map> opens a map; #build then builds it
  if (q.get("open")) {
    await openMap(q.get("open"));
    if (location.hash === "#build") buildNow();
    return;
  }
  loadCatalog();
}

start().catch(e => setStatus(e.message, "error"));


// ------------------------------------------------------------------ your data library

function stopText(st) {
  if (typeof st === "string") return st;
  if (st.pleiades) return `Pleiades ${st.pleiades}`;
  if (st.at) return `${st.at[0]} ${st.at[1]}`;
  return "?";
}

// "Pella, 27.3 40.2, pleiades:658490" -> stops
function parseStops(text) {
  return text.split(",").map(x => x.trim()).filter(Boolean).map(x => {
    const m = x.match(/^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/);
    if (m) return {at: [parseFloat(m[1]), parseFloat(m[2])]};
    const p = x.match(/^pleiades[:\s]*(\d+)$/i);
    if (p) return {pleiades: parseInt(p[1], 10)};
    return x;
  });
}

function typeInfo(k) { return (state.catalog && state.catalog.types[k]) || state.lib.types[k] || {}; }

function libraryAddForm(k, box) {
  const t = typeInfo(k), lang = $("lang").value;
  const geo = t.geometry || "point", year = $("year").value;
  const fields = Object.entries(t.fields || {}).map(([f, kind]) =>
    kind && kind.choice ? `<label>${f} <select data-x="${f}"><option value=""></option>${kind.choice.map(c => `<option>${c}</option>`).join("")}</select></label>`
      : `<input data-x="${f}" placeholder="${f}${kind === "list" ? " (a, b, …)" : ""}">`).join("");
  const sets = state.lib.datasets.filter(d => d.type === k).map(d => d.id);
  const def = `my-${k}`;  // your own dataset of this type; the others are offered in the list
  box.innerHTML = `
    <input class="wide" data-f="name" placeholder="name (${lang === "ro" ? "in Romanian" : "in English"})">
    ${geo === "any" ? `<select data-f="shape"><option value="point">a point</option><option value="line">a line</option><option value="area">an area</option></select>` : ""}
    <span data-shape="point"><input data-f="lon" type="number" step="0.01" placeholder="lon (°E)">
      <input data-f="lat" type="number" step="0.01" placeholder="lat (°N)"> <input data-f="pleiades" placeholder="or Pleiades id"></span>
    <input class="wide" data-shape="line" data-f="through" placeholder="through: Pella, Sardis, 32.5 39.6, pleiades:658490">
    <input class="wide" data-shape="area" data-f="outline" placeholder="outline: 30 40, 31 41, 32 40 … or around: Athens, Sparta">
    ${t.time === "event" ? `<label>year <input data-f="date" type="number" value="${year}"></label>`
      : `<label>from <input data-f="from" type="number" value="${year}"></label> <label>to <input data-f="to" type="number" placeholder="still there"></label>`}
    ${fields}
    <input class="wide" data-f="cite" placeholder="source (cite)">
    <label>dataset <input data-f="dataset" list="sets-${k}" value="${def}"><datalist id="sets-${k}">${sets.map(x => `<option value="${x}">`).join("")}</datalist></label>
    <label class="check"><input type="checkbox" data-f="mapOnly"> only this map</label>
    <button type="button" class="primary small">add</button>`;
  const shapeNow = () => geo === "any" ? box.querySelector("[data-f=shape]").value : geo;
  const showShape = () => box.querySelectorAll("[data-shape]").forEach(e => e.hidden = e.dataset.shape !== shapeNow());
  showShape();
  box.querySelectorAll("[data-f=date], [data-f=from]").forEach(i => i.addEventListener("input", () => i.dataset.touched = "1"));
  if (geo === "any") box.querySelector("[data-f=shape]").addEventListener("change", showShape);
  box.querySelector("button").addEventListener("click", async () => {
    const v = (f) => ((box.querySelector(`[data-f=${f}]`) || {}).value || "").trim();
    const name = v("name");
    if (!name) return alert("Give it a name.");
    const item = {names: {[$("lang").value]: name}};
    const shape = shapeNow();
    if (shape === "point") {
      if (v("pleiades")) item.pleiades = parseInt(v("pleiades"), 10);
      else if (v("lon") && v("lat")) item.at = [parseFloat(v("lon")), parseFloat(v("lat"))];
      else return alert("Give the coordinates (longitude, latitude) or a Pleiades id.");
    } else if (shape === "line") {
      item.through = parseStops(v("through"));
      if (item.through.length < 2) return alert("A line needs at least two stops.");
    } else {
      const txt = v("outline").replace(/^around:\s*/i, "");
      const pts = txt.split(",").map(x => x.trim().match(/^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/));
      if (pts.length >= 3 && pts.every(Boolean)) item.outline = pts.map(m => [parseFloat(m[1]), parseFloat(m[2])]);
      else item.around = txt.split(",").map(x => x.trim()).filter(Boolean);
      if (!item.outline && (item.around || []).length === 0) return alert("Give an outline (lon lat, …) or places around it.");
    }
    for (const f of ["date", "from", "to"]) if (v(f)) item[f] = parseInt(v(f), 10);
    if (v("cite")) item.cite = v("cite");
    const fields = {};
    box.querySelectorAll("[data-x]").forEach(e => {
      const kind = (t.fields || {})[e.dataset.x];
      if (e.value.trim()) fields[e.dataset.x] = kind === "list" ? e.value.split(",").map(x => x.trim()) : e.value.trim();
    });
    if (Object.keys(fields).length) item.fields = fields;
    const s = state.kinds[k];
    if (box.querySelector("[data-f=mapOnly]").checked) {
      s.adds.push(item); s.on = true; drawRow(k); changed();
    } else {
      try {
        const r = await api("/api/library/add", {type: k, dataset: v("dataset") || def, item});
        s.on = true; s.sel.add(String(r.item.id));
        if (s.mode !== "main" && s.mode !== "all") s.mode = "custom";
        await loadLibrary();
        setStatus(`Saved "${name}" in your library (${k}/${v("dataset") || def}).`);
        loadCatalog();
      } catch (e) { return alert(e.message); }
    }
    box.querySelectorAll("input:not([type=checkbox]):not([data-f=dataset]):not([data-f=date]):not([data-f=from])").forEach(i => i.value = "");
  });
}

// edit one item of the library from its row: name, place and years
async function editItem(k, row, li) {
  const open = li.querySelector(".itemedit");
  if (open) return open.remove();
  let found;
  try { found = await api(`/api/library/dataset?type=${k}&id=${encodeURIComponent(row.dataset)}`); }
  catch (e) { return alert(e.message); }
  const it = found.items.find(i => String(i.id) === String(row.id));
  if (!it) return;
  const lang = $("lang").value, t = typeInfo(k);
  const names = typeof it.names === "object" && it.names ? it.names : {en: it.name || ""};
  const div = document.createElement("div");
  div.className = "itemedit";
  div.innerHTML = `<input data-e="name" value="${escapeAttr(names[lang] || names.en || "")}" title="name (${lang})">
    ${it.at ? `<input data-e="lon" value="${it.at[0]}" title="lon"><input data-e="lat" value="${it.at[1]}" title="lat">` : ""}
    ${t.time === "event" ? `<input data-e="date" type="number" value="${it.date ?? ""}" title="year">`
      : `<input data-e="from" type="number" value="${it.from ?? ""}" title="from"><input data-e="to" type="number" value="${it.to ?? ""}" title="to">`}
    <button type="button" class="primary small" data-a="save">save</button><button type="button" class="ghost small" data-a="remove">remove from library</button>
    <span class="muted">${escapeAttr(row.dataset)}</span>`;
  li.appendChild(div);
  const v = (f) => ((div.querySelector(`[data-e=${f}]`) || {}).value || "").trim();
  div.querySelector("[data-a=save]").addEventListener("click", async () => {
    const upd = {names: {...names, [lang]: v("name")}};
    if (it.at) upd.at = [parseFloat(v("lon")), parseFloat(v("lat"))];
    for (const f of ["date", "from", "to"]) if (div.querySelector(`[data-e=${f}]`)) upd[f] = v(f) === "" ? null : parseInt(v(f), 10);
    try {
      await api("/api/library/update", {type: k, dataset: row.dataset, id: row.id, item: upd});
      setStatus(`Saved in your library (${k}/${row.dataset}).`); loadCatalog();
    } catch (e) { alert(e.message); }
  });
  div.querySelector("[data-a=remove]").addEventListener("click", async () => {
    if (!confirm(`Remove "${v("name")}" from ${k}/${row.dataset}? It goes from every map that shows it.`)) return;
    try {
      await api("/api/library/remove", {type: k, dataset: row.dataset, id: row.id});
      state.kinds[k].sel.delete(String(row.id)); await loadLibrary(); loadCatalog();
    } catch (e) { alert(e.message); }
  });
}

async function loadLibrary() {
  state.lib = await api("/api/library");
  drawLibrary();
}

function toggleLibrary(show) {  // the data library: its own page, /db
  route(show ? "/library" : "/");
  return;
  $("library").hidden = !show;
  $("previewPane").hidden = show;
  if (show) loadLibrary();
}

function drawLibrary() {
  const lib = state.lib, lang = $("lang").value;
  $("libWhere").textContent = lib.where || "";
  const nm = (t, many = true) => ((t.names || {})[lang] || t.names.en)[many ? "many" : "one"];
  $("libTypes").innerHTML = "";
  for (const [id, t] of Object.entries(lib.types)) {
    const li = document.createElement("li");
    li.textContent = `${nm(t)} (${id}: ${t.geometry}, ${t.time === "event" ? "event" : "from / to"})${t.builtin ? "" : " · yours"}`;
    $("libTypes").appendChild(li);
  }
  $("libSets").innerHTML = "";
  for (const d of lib.datasets) {
    const li = document.createElement("li");
    li.innerHTML = `<button type="button" class="ghost small">open</button> <b></b> <span class="muted"></span>`;
    li.querySelector("b").textContent = `${d.type}/${d.id}`;
    li.querySelector(".muted").textContent = ` ${d.title} · ${d.count} item${d.count === 1 ? "" : "s"}`;
    for (const p of d.problems) {
      const e = document.createElement("div"); e.className = "problem"; e.textContent = p; li.appendChild(e);
    }
    li.querySelector("button").addEventListener("click", () => openDataset(d));
    $("libSets").appendChild(li);
  }
  const sel = document.querySelector("#importForm [name=type]");
  const cur = sel.value;
  sel.innerHTML = Object.entries(lib.types).map(([id, t]) => `<option value="${id}">${nm(t)} (${id})</option>`).join("");
  if (cur) sel.value = cur;
}

async function openDataset(d) {
  const r = await api(`/api/library/dataset?type=${d.type}&id=${encodeURIComponent(d.id)}`);
  $("setTitle").textContent = `${d.type}/${d.id}: ${r.header.title || ""}`;
  $("setHint").textContent = [r.header.cite, r.header.licence, r.header.author].filter(Boolean).join(" · ") +
    `  —  file: ${d.file}`;
  const lang = $("lang").value, t = state.lib.types[d.type] || {};
  const tb = $("setItems");
  const dates = t.time === "event" ? ["date"] : ["from", "to"];
  tb.innerHTML = `<tr><th>id</th><th>name (en)</th><th>name (ro)</th>${dates.map(x => `<th>${x}</th>`).join("")}<th></th></tr>`;
  for (const it of r.items) {
    const n = typeof it.names === "object" && it.names ? it.names : {en: it.name || ""};
    const tr = document.createElement("tr");
    tr.innerHTML = `<td></td><td><input data-e="en"></td><td><input data-e="ro"></td>
      ${dates.map(x => `<td><input data-e="${x}" type="number"></td>`).join("")}<td><button type="button" class="ghost small">save</button></td>`;
    tr.cells[0].textContent = it.id;
    tr.querySelector("[data-e=en]").value = n.en || "";
    tr.querySelector("[data-e=ro]").value = n.ro || "";
    for (const x of dates) tr.querySelector(`[data-e=${x}]`).value = it[x] ?? "";
    tr.querySelector("button").addEventListener("click", async () => {
      const g = (f) => tr.querySelector(`[data-e=${f}]`).value.trim();
      const upd = {names: {...n, en: g("en"), ro: g("ro") || undefined}};
      for (const x of dates) upd[x] = g(x) === "" ? null : parseInt(g(x), 10);
      try { await api("/api/library/update", {type: d.type, dataset: d.id, id: it.id, item: upd}); setStatus(`Saved ${it.id}.`); }
      catch (e) { alert(e.message); }
    });
    tb.appendChild(tr);
  }
}

const IMPORT_KEYS = [["name", "name"], ["name_ro", "name (ro)"], ["lon", "longitude"], ["lat", "latitude"],
                     ["pleiades", "Pleiades id"], ["date", "year (events)"], ["from", "from"], ["to", "to"],
                     ["through", "stops (a; b; c)"], ["cite", "source"], ["id", "id"]];
let importText = "";

async function readImportFile() {
  const f = document.querySelector("#importForm [name=file]").files[0];
  const box = $("importMap"), btn = document.querySelector("#importForm button");
  box.innerHTML = ""; btn.disabled = true;
  if (!f) return;
  importText = await f.text();
  try {
    const r = await api("/api/library/columns", {text: importText});
    const t = state.lib.types[document.querySelector("#importForm [name=type]").value] || {};
    const keys = [...IMPORT_KEYS, ...Object.keys(t.fields || {}).map(x => [`field:${x}`, x])];
    const guess = (key) => r.columns.find(c => c.toLowerCase() === key.replace("field:", "").toLowerCase()) ||
      r.columns.find(c => c.toLowerCase().startsWith(key.replace("field:", "").slice(0, 3).toLowerCase())) || "";
    box.innerHTML = `<span class="muted">${r.count} rows${r.geometry ? ", with shapes" : ""}. Which column is what:</span>` +
      keys.map(([key, label]) => `<label>${label} <select data-key="${key}"><option value=""></option>${
        r.columns.map(c => `<option${guess(key) === c ? " selected" : ""}>${escapeAttr(c)}</option>`).join("")}</select></label>`).join("");
    btn.disabled = false;
  } catch (e) { box.textContent = e.message; }
}

async function doImport() {
  const fm = $("importForm"), get = (n) => fm.querySelector(`[name=${n}]`).value.trim();
  const mapping = {};
  fm.querySelectorAll("[data-key]").forEach(s => { if (s.value) mapping[s.dataset.key] = s.value; });
  if (mapping.name_ro) { mapping.name_en = mapping.name; }
  try {
    const r = await api("/api/library/import", {type: get("type"), dataset: get("dataset"), text: importText, mapping,
      header: {title: get("title") || get("dataset"), cite: get("cite") || undefined}});
    setStatus(`Imported ${r.imported} items into ${get("type")}/${get("dataset")}.`);
    await loadLibrary(); loadCatalog();
  } catch (e) { alert(e.message); }
}

async function createType() {
  const fm = $("typeForm"), g = (n) => fm.querySelector(`[name=${n}]`).value.trim();
  const fields = {};
  for (const part of g("fields").split(/[;,]/).map(x => x.trim()).filter(Boolean)) {
    const [name, kind] = part.split(":").map(x => x.trim());
    fields[name] = ["text", "number", "list", "year"].includes(kind) ? kind : "text";
  }
  const spec = {id: g("id"), names: {en: {one: g("one"), many: g("many")}}, geometry: g("geometry"), time: g("time"),
                fields, style: {color: g("color"), ...(g("symbol") ? {symbol: g("symbol")} : {})}};
  if (g("ro_one") && g("ro_many")) spec.names.ro = {one: g("ro_one"), many: g("ro_many")};
  if (spec.time === "event") spec.window = {before: parseInt(g("before") || "10", 10), after: parseInt(g("after") || "0", 10)};
  try {
    const r = await api("/api/library/type", {type: spec});
    setStatus(`New type saved: ${r.file}`); fm.reset(); await loadLibrary(); loadCatalog();
  } catch (e) { alert(e.message); }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelector("#importForm [name=file]").addEventListener("change", readImportFile);
  document.querySelector("#importForm [name=type]").addEventListener("change", readImportFile);
  $("importForm").addEventListener("submit", doImport);
  $("typeForm").addEventListener("submit", createType);
  api("/api/symbols").then(r => {
    const sel = document.querySelector("#typeForm [name=symbol]");
    for (const sy of r.symbols) sel.appendChild(new Option(sy.en, sy.id));
  }).catch(() => {});
});


// ------------------------------------------------------------------ styles: the Look card

function styleName(st) { const lang = $("lang").value; return (st.name || {})[lang] || (st.name || {}).en || st.id; }

// a small swatch drawn from the style's own colours: sea, land, three states, a river, a route, the title face
function swatch(st) {
  const p = st.palette.length ? st.palette : [st.land, st.land, st.land];
  const land = st.hypsometric ? `<linearGradient id="h-${st.id}" x1="0" x2="1"><stop offset="0" stop-color="#B9D79E"/>
      <stop offset=".55" stop-color="#EFE7A9"/><stop offset="1" stop-color="#C79A72"/></linearGradient>` : "";
  return `<svg viewBox="0 0 120 72" class="swatch-svg" aria-hidden="true">
    <defs>${land}</defs>
    <rect width="120" height="72" fill="${st.page}"/>
    <rect x="6" y="6" width="108" height="48" fill="${st.sea}" stroke="${st.frame}" stroke-width=".8"/>
    ${st.neatline === "double" ? `<rect x="4" y="4" width="112" height="52" fill="none" stroke="${st.frame}" stroke-width=".4"/>` : ""}
    <path d="M6 22 C24 14 44 18 58 12 C78 4 96 12 114 10 L114 54 L6 54 Z" fill="${st.hypsometric ? `url(#h-${st.id})` : st.land}" stroke="${st.coast}" stroke-width=".7"/>
    <path d="M20 54 C26 36 40 30 52 24 L64 54 Z" fill="${p[0]}" opacity=".75" stroke="${st.border}" stroke-width=".6" stroke-dasharray="2 1"/>
    <path d="M52 24 C66 18 80 22 92 18 L98 54 L64 54 Z" fill="${p[1] || p[0]}" opacity=".75" stroke="${st.border}" stroke-width=".6" stroke-dasharray="2 1"/>
    <path d="M92 18 C100 14 108 16 114 14 L114 54 L98 54 Z" fill="${p[2] || p[0]}" opacity=".75"/>
    <path d="M30 54 C36 44 44 40 48 30" fill="none" stroke="${st.river}" stroke-width="1"/>
    <path d="M16 46 C40 34 70 42 104 26" fill="none" stroke="${st.route}" stroke-width="1.6" stroke-dasharray="${st.id === "routes" ? "" : "3 1.5"}"/>
    <text x="7" y="66" font-family="'${st.title_font}'" font-size="8" font-weight="600" fill="${st.ink}">Aa</text>
    <text x="22" y="66" font-family="'${st.label_font}'" font-size="6" fill="${st.ink}" opacity=".7">${st.title_font}</text>
  </svg>`;
}

function drawMapTypes() {
  const box = $("mapTypes"), cat = state.catalog;
  if (!box || !cat || !cat.map_types) return;
  box.innerHTML = "";
  for (const [id, t] of Object.entries(cat.map_types)) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "maptype" + ((state.mapType || "mixed") === id ? " on" : "");
    b.innerHTML = `<b></b><span></span>`;
    b.querySelector("b").textContent = t.name;
    b.querySelector("span").textContent = t.about;
    b.addEventListener("click", () => {
      state.mapType = id;
      if (id === "blank") KINDS.filter(isLib).forEach(k => { if (!state.kinds[k].adds.length) state.kinds[k].on = false; });
      drawMapTypes(); KINDS.forEach(k => drawRow(k)); changed();
    });
    box.appendChild(b);
  }
}

function drawStyles() {
  drawMapTypes();
  const box = $("styles");
  if (!box || !state.styles) return;
  const cur = state.style || "auto";
  const picked = state.picked && state.picked.reason ? state.styles.find(s => s.id === state.picked.name) : null;
  box.innerHTML = "";
  const auto = document.createElement("button");
  auto.type = "button";
  auto.className = "stylecard" + (cur === "auto" ? " on" : "");
  auto.innerHTML = `${picked ? swatch(picked) : `<div class="swatch-auto">auto</div>`}<b>Automatic</b>
    <span>${picked ? `${escapeAttr(styleName(picked))}: ${escapeAttr(state.picked.reason)}` : "picked from what the map shows"}</span>`;
  auto.addEventListener("click", () => { state.style = "auto"; drawStyles(); changed(); });
  box.appendChild(auto);
  for (const st of state.styles) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "stylecard" + (cur === st.id ? " on" : "");
    b.title = st.description;
    b.innerHTML = `${swatch(st)}<b>${escapeAttr(styleName(st))}</b><span>${escapeAttr(st.description)}</span>`;
    b.addEventListener("click", () => { state.style = st.id; drawStyles(); changed(); });
    box.appendChild(b);
  }
}


// ------------------------------------------------------------------ change one item on this map

const POSITIONS = ["", "right", "left", "top", "bottom", "top-right", "top-left", "bottom-right", "bottom-left"];
const POINTISH = (k) => ["cities", "points"].includes(k) || (isLib(k) && (typeInfo(k).geometry === "point"));

function editHere(k, item, li) {
  const open = li.querySelector(".itemedit");
  if (open) return open.remove();
  const e = edits(k), id = String(item.id), ro = $("lang").value === "ro";
  const div = document.createElement("div");
  div.className = "itemedit";
  div.innerHTML = `
    <label>${ro ? "Nume pe hartă" : "Name on the map"}<input data-e="rename" placeholder="${escapeAttr(item.name)}"></label>
    <label>${ro ? "Al doilea rând" : "Second line"}<input data-e="alt" placeholder="${ro ? "ex. numele vechi" : "e.g. the old name"}"></label>
    ${POINTISH(k) ? `<label>${ro ? "Rang" : "Rank"}<select data-e="rank"><option value="">${ro ? "automat" : "automatic"}</option>
       <option value="1">${ro ? "capitală / principal" : "capital / major"}</option><option value="2">${ro ? "obișnuit" : "ordinary"}</option></select></label>` : ""}
    ${POINTISH(k) ? `<label>${ro ? "Simbol" : "Symbol"}<select data-e="symbol"><option value="">${ro ? "al rândului" : "the row's"}</option>${
      (state.symbols || []).map(sy => `<option value="${sy.id}">${escapeAttr(ro ? sy.ro : sy.en)}</option>`).join("")}</select></label>` : ""}
    <label>${ro ? "Unde stă numele" : "Where the name goes"}<select data-e="position">${POSITIONS.map(p =>
      `<option value="${p}">${p || (ro ? "automat" : "automatic")}</option>`).join("")}</select></label>
    ${k === "states" ? `<label>${ro ? "Culoare" : "Colour"}<input data-e="colors" type="color" value="#c9a3aa"></label>` : ""}
    <div class="full"><label class="check"><input type="checkbox" data-e="showname"> ${ro ? "numele se vede pe hartă" : "show the name on the map"}</label>
      <span class="spacer" style="flex:1"></span>
      <button type="button" class="ghost small" data-a="reset">${ro ? "ca în date" : "as in the data"}</button>
      <button type="button" class="primary small" data-a="ok">${ro ? "Gata" : "Done"}</button></div>`;
  li.appendChild(div);
  const g = (f) => div.querySelector(`[data-e=${f}]`);
  g("rename").value = e.rename[id] || "";
  g("alt").value = e.alt[id] || "";
  if (g("rank")) g("rank").value = e.rank[id] ? String(e.rank[id]) : "";
  g("position").value = e.position[id] || "";
  if (g("symbol")) g("symbol").value = e.symbol[id] || "";
  if (g("colors") && e.colors[id]) g("colors").value = e.colors[id];
  g("showname").checked = !e.nolabel.includes(id);
  div.querySelector("[data-a=reset]").addEventListener("click", () => {
    for (const f of ["rename", "alt", "rank", "position", "colors", "symbol"]) delete e[f][id];
    e.nolabel = e.nolabel.filter(x => x !== id);
    div.remove(); drawList(k); changed();
  });
  div.querySelector("[data-a=ok]").addEventListener("click", () => {
    const set = (f, v) => { if (v === "" || v === undefined || v === null) delete e[f][id]; else e[f][id] = v; };
    set("rename", g("rename").value.trim());
    set("alt", g("alt").value.trim());
    if (g("rank")) set("rank", g("rank").value ? parseInt(g("rank").value, 10) : "");
    set("position", g("position").value);
    if (g("symbol")) set("symbol", g("symbol").value);
    if (g("colors")) set("colors", g("colors").dataset.touched ? g("colors").value : e.colors[id]);
    e.nolabel = e.nolabel.filter(x => x !== id);
    if (!g("showname").checked) e.nolabel.push(id);
    const s = state.kinds[k];
    if (!s.sel.has(id)) { s.sel.add(id); s.on = true; if (s.mode !== "all") s.mode = "custom"; }
    div.remove(); drawRow(k); changed();
  });
  if (g("colors")) g("colors").addEventListener("input", () => g("colors").dataset.touched = "1");
}

// the look of a whole row: its name in the legend, colour, sizes
function rowLookForm(k, box) {
  const ro = $("lang").value === "ro";
  const fields = k === "states" ? [["fill_opacity", ro ? "opacitate" : "opacity", "number", 0.05]]
    : k === "rivers" ? [["color", ro ? "culoare" : "colour", "color"], ["width", ro ? "grosime (mm)" : "width (mm)", "number", 0.05]]
    : POINTISH(k) ? [["color", ro ? "culoare" : "colour", "color"], ["size", ro ? "punct (mm)" : "dot (mm)", "number", 0.1],
                     ["label_size", ro ? "nume (pt)" : "name (pt)", "number", 0.5]]
    : isLib(k) ? [["color", ro ? "culoare" : "colour", "color"], ["width", ro ? "grosime (mm)" : "width (mm)", "number", 0.05]]
    : [];
  if (["mountains", "deserts", "lakes"].includes(k)) { box.closest(".lookrow").hidden = true; return; }
  const s = ensureKind(k); edits(k);
  box.innerHTML = `<input class="wide" data-l="name" placeholder="${ro ? "numele rândului în legendă" : "the row's name in the legend"}">` +
    fields.map(([f, lab, type, step]) => `<label>${lab} <input data-l="${f}" type="${type}"${step ? ` step="${step}"` : ""}></label>`).join("") +
    `<button type="button" class="ghost small" data-a="reset">${ro ? "ca în stil" : "as the style"}</button>`;
  const fill = () => {
    box.querySelector("[data-l=name]").value = s.look.name || "";
    for (const [f, , type] of fields) {
      const i = box.querySelector(`[data-l=${f}]`), v = (s.look.style || {})[f];
      i.value = v !== undefined ? v : (type === "color" ? "#555555" : "");
      i.dataset.touched = v !== undefined ? "1" : "";
    }
  };
  fill();
  box.querySelectorAll("[data-l]").forEach(i => i.addEventListener("change", () => {
    if (i.dataset.l === "name") s.look.name = i.value.trim();
    else {
      i.dataset.touched = "1";
      const v = i.type === "number" ? parseFloat(i.value) : i.value;
      if (i.value === "" || (i.type === "number" && isNaN(v))) delete s.look.style[i.dataset.l]; else s.look.style[i.dataset.l] = v;
    }
    changed();
  }));
  box.querySelector("[data-a=reset]").addEventListener("click", () => { s.look = {name: "", style: {}}; fill(); changed(); });
}

function drawUntranslated() {
  const chip = $("untrChip");
  if (!chip || !state.catalog) return;
  let n = 0;
  for (const k of KINDS) {
    const s = state.kinds[k];
    if (!s.on || !allowed(k)) continue;
    const e = edits(k);
    n += items(k).filter(i => i.untranslated && s.sel.has(String(i.id)) && !e.rename[String(i.id)]).length;
  }
  const ro = $("lang").value === "ro";
  chip.hidden = n === 0 || $("lang").value === "en";
  chip.textContent = ro ? `${n} netraduse` : `${n} untranslated`;
}

// ------------------------------------------------------------------ undo and redo

const history = {stack: [], pos: -1, restoring: false};

function remember() {  // called before every save: one step per change you made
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
  $("undo").disabled = history.pos <= 0;
  $("redo").disabled = history.pos >= history.stack.length - 1;
}

function travel(step) {
  const to = history.pos + step;
  if (to < 0 || to >= history.stack.length) return;
  history.pos = to;
  history.restoring = true;
  fromConfig(JSON.parse(history.stack[to]));
  state.dirty = true;   // the restored state is saved again
  drawUndo();
  loadCatalog();
}

// ------------------------------------------------------------------ your maps

function route(path) {
  if (here() !== path) history_push(path);
  const maps = path === "/maps", db = path === "/library";
  $("mapsPanel").hidden = !maps;
  $("library").hidden = !db;
  $("previewPane").hidden = maps || db;
  document.querySelector("aside.data").hidden = maps || db;
  $("main").classList.toggle("wide", maps || db);
  $("mapsBtn").classList.toggle("active", maps);
  $("libBtn").classList.toggle("active", db);
  if (maps) drawMaps();
  if (db) loadLibrary();
}
function history_push(path) { try { window.history.pushState({}, "", MOUNT + path); } catch (e) { /* file:// */ } }

async function drawMaps() {
  const grid = $("mapsGrid"), ro = $("lang").value === "ro";
  let r;
  try { r = await api("/api/maps"); } catch (e) { grid.textContent = e.message; return; }
  state.maps = r.maps;
  const f = ($("mapsFilter").value || "").toLowerCase();
  grid.innerHTML = "";
  for (const m of r.maps) {
    const label = `${m.title} ${m.region || ""} ${m.year ?? ""} ${m.name}`.toLowerCase();
    if (f && !label.includes(f)) continue;
    const card = document.createElement("div");
    card.className = "mapcard" + (m.name === state.folder ? " current" : "");
    const when = new Date(m.modified * 1000).toLocaleString(ro ? "ro-RO" : "en-GB", {dateStyle: "medium", timeStyle: "short"});
    card.innerHTML = `<div class="thumb">${m.thumb ? "" : `<i class="ico">&#xe110;</i>`}</div>
      <div class="meta"><b></b><span class="where"></span><span>${ro ? "modificată" : "changed"} ${when} · maps/${escapeAttr(m.name)}</span></div>
      <div class="acts">
        <button type="button" class="tonal small" data-a="open"><i class="ico">&#xe247;</i> ${ro ? "Deschide" : "Open"}</button>
        <button type="button" class="ghost small" data-a="dup" title="${ro ? "Duplică" : "Duplicate"}"><i class="ico">&#xe09e;</i></button>
        <button type="button" class="ghost small" data-a="ren" title="${ro ? "Redenumește dosarul" : "Rename the folder"}"><i class="ico">&#xe1f9;</i></button>
        <button type="button" class="ghost small" data-a="del" title="${ro ? "Mută la coș" : "Move to the trash"}"><i class="ico">&#xe18e;</i></button>
      </div>`;
    if (m.thumb) card.querySelector(".thumb").style.backgroundImage = `url("${m.thumb}")`;
    card.querySelector("b").textContent = m.title;
    card.querySelector(".where").textContent = [m.region, m.year !== null && m.year !== undefined ? yearText(m.year, ro ? "ro" : "en") : "",
      m.maker ? "" : (ro ? "formularul clasic" : "classic form")].filter(Boolean).join(" · ");
    const act = (a, fn) => card.querySelector(`[data-a=${a}]`).addEventListener("click", fn);
    act("open", () => m.maker ? openMap(m.name) : (location.href = MOUNT + "/classic"));
    act("dup", async () => {
      try { const d = await api("/api/maker/duplicate", {folder: m.name}); setStatus(`maps/${d.name}`); drawMaps(); }
      catch (e) { alert(e.message); }
    });
    act("ren", () => {
      const meta = card.querySelector(".meta");
      if (meta.querySelector("form")) return;
      const fm = document.createElement("form");
      fm.className = "stack";
      fm.innerHTML = `<input value="${escapeAttr(m.name)}"><button class="primary small">${ro ? "Redenumește" : "Rename"}</button>`;
      fm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try {
          const d = await api("/api/maker/rename", {folder: m.name, name: fm.querySelector("input").value.trim(), from_library: true});
          if (state.folder === m.name) state.folder = d.name;
          drawMaps();
        } catch (e) { alert(e.message); }
      });
      meta.appendChild(fm);
    });
    act("del", () => {
      if (card.querySelector(".confirm")) return;
      const c = document.createElement("div");
      c.className = "confirm";
      c.innerHTML = `${ro ? "Muți harta la coș (maps/.trash)?" : "Move this map to the trash (maps/.trash)?"}
        <button class="danger small">${ro ? "Da, mut-o" : "Yes, move it"}</button><button class="ghost small">${ro ? "Nu" : "No"}</button>`;
      c.querySelector(".danger").addEventListener("click", async () => {
        try {
          await api("/api/maker/trash", {folder: m.name});
          if (state.folder === m.name) newMap();
          drawMaps();
        } catch (e) { alert(e.message); }
      });
      c.querySelector(".ghost").addEventListener("click", () => c.remove());
      card.appendChild(c);
    });
    grid.appendChild(card);
  }
}

async function openMap(name) {
  try {
    const r = await api(`/api/maker/open?name=${encodeURIComponent(name)}`);
    fromConfig(r.config); state.folder = r.name; state.dirty = false;
    history.stack = []; history.pos = -1; drawUndo();
    $("saved").textContent = `maps/${r.name}`; $("saved").className = "status-chip";
    route("/");
    loadCatalog();
  } catch (e) { alert(e.message); }
}

// ------------------------------------------------------------------ build the finished map

function dialog(id, show) {
  $(id).hidden = !show;
}

async function buildNow() {
  const ro = $("lang").value === "ro", body = $("buildBody");
  dialog("buildDialog", true);
  if (!state.folder) {
    body.innerHTML = `<p>${ro ? "Harta nu e salvată încă: schimbă ceva și se salvează singură." : "The map is not saved yet: change something and it saves itself."}</p>`;
    return;
  }
  if (state.dirty) await sync();
  body.innerHTML = `<p class="is-loading"><i class="ico">&#xe109;</i> ${ro ? "Construiesc" : "Building"} maps/${escapeAttr(state.folder)} (SVG, PDF, PNG, ${ro ? "surse" : "sources"}) …</p>`;
  $("buildBtn").classList.add("is-loading");
  try {
    const r = await api("/api/maker/build", {folder: state.folder});
    const png = r.files.find(f => f.name === "map.png");
    body.innerHTML = `
      <p><i class="ico">&#xe226;</i> ${ro ? "Gata în" : "Done in"} ${r.seconds} s · <code>${escapeAttr(r.folder)}</code></p>
      ${r.style ? `<p class="hint">${ro ? "Stil" : "Style"}: <b>${escapeAttr(r.style.name)}</b>${r.style.reason ? ` (${escapeAttr(r.style.reason)})` : ""}</p>` : ""}
      <div class="filelinks">${r.files.map(f => `<a href="${f.url}" target="_blank"><i class="ico">&#xe318;</i> ${escapeAttr(f.name)}</a>`).join("")}</div>
      ${png ? `<a class="buildprev" href="${png.url}" target="_blank"><img src="${png.url}&t=${Date.now()}" alt=""></a>` : ""}
      ${r.warnings.length ? `<h3 class="sub">${ro ? "Note" : "Notes"} (${r.warnings.length})</h3><ul class="warnlist">${r.warnings.map(w => `<li>${escapeAttr(w)}</li>`).join("")}</ul>` : ""}`;
  } catch (e) {
    body.innerHTML = `<p class="problem">${escapeAttr(e.message)}</p>`;
  } finally { $("buildBtn").classList.remove("is-loading"); }
}

// ------------------------------------------------------------------ header, routes, shortcuts

function wireHeader() {
  $("mapsBtn").addEventListener("click", () => route(here() === "/maps" ? "/" : "/maps"));
  $("mapsClose").addEventListener("click", () => route("/"));
  $("mapsNew").addEventListener("click", () => { newMap(); route("/"); });
  $("mapsFilter").addEventListener("input", drawMaps);
  $("libBtn").addEventListener("click", () => route(here() === "/library" ? "/" : "/library"));
  $("dbBtn").addEventListener("click", () => { location.href = MOUNT + "/db" + (state.folder ? `?map=${encodeURIComponent(state.folder)}` : ""); });
  $("libClose").addEventListener("click", () => route("/"));
  $("undo").addEventListener("click", () => travel(-1));
  $("redo").addEventListener("click", () => travel(1));
  $("buildBtn").addEventListener("click", buildNow);
  $("helpBtn").addEventListener("click", () => dialog("helpDialog", true));
  $("wordsBtn").addEventListener("click", () => { dialog("wordsDialog", true); $("title").focus(); });
  $("lookBtn").addEventListener("click", () => dialog("lookDialog", true));
  $("untrChip").addEventListener("click", () => {
    for (const k of KINDS) if (items(k).some(i => i.untranslated)) { const s = state.kinds[k]; if (!s.open) row(k).querySelector(".open").click(); }
  });
  for (const id of ["page", "coords", "mapOnly", "uniform", "notesText", "insetRegion", "insetTitle"]) $(id).addEventListener("change", changed);
  for (const id of ["reliefOn", "reliefStrength"]) $(id).addEventListener("change", () => {
    state.relief = {on: $("reliefOn").checked, strength: parseFloat($("reliefStrength").value)}; changed();
  });
  api("/api/symbols").then(r => { state.symbols = r.symbols; }).catch(() => {});
  // an area of its own: west, south, east, north (no drawing on the map: the numbers)
  $("ownArea").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = ["w", "s", "e", "n"].map(k => parseFloat($("own_" + k).value));
    if (v.some(isNaN) || v[0] >= v[2] || v[1] >= v[3]) return alert("West < east and south < north, in degrees.");
    const key = v.join(",");
    if (![...$("region").options].some(o => o.value === key)) $("region").appendChild(new Option(`own area (${key})`, key));
    $("region").value = key; $("ownArea").hidden = true; state.dirty = true; loadCatalog();
  });
  $("region").addEventListener("change", () => {
    if ($("region").value !== "__own") return;
    const b = (state.catalog && state.catalog.area.bbox) || [20, 30, 40, 45];
    ["w", "s", "e", "n"].forEach((k, n) => $("own_" + k).value = b[n]);
    $("ownArea").hidden = false;
    $("region").value = state.catalog ? (state.catalog.area.region || state.catalog.area.bbox.join(",")) : "";
  }, true);
  document.querySelectorAll("[data-legend]").forEach(i => i.addEventListener("change", changed));
  document.querySelectorAll(".modal-overlay").forEach(o => {
    o.addEventListener("click", (e) => { if (e.target === o || e.target.closest("[data-close]")) o.hidden = true; });
  });
  window.addEventListener("popstate", () => route(here()));
  document.addEventListener("keydown", (e) => {
    const typing = e.target.matches("input, textarea, select") && !e.ctrlKey && !e.metaKey;
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === "Escape") {
      document.querySelectorAll(".modal-overlay").forEach(o => o.hidden = true);
      if (here() !== "/") route("/");
    } else if (mod && e.key.toLowerCase() === "z" && !typing) { e.preventDefault(); travel(e.shiftKey ? 1 : -1); }
    else if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); travel(1); }
    else if (mod && e.key.toLowerCase() === "b") { e.preventDefault(); buildNow(); }
    else if (mod && e.key.toLowerCase() === "o") { e.preventDefault(); route("/maps"); }
    else if (e.altKey && e.key.toLowerCase() === "n") { e.preventDefault(); newMap(); route("/"); }
    else if (e.altKey && e.key.toLowerCase() === "d") { e.preventDefault(); $("duplicate").click(); }
    else if (e.altKey && e.key.toLowerCase() === "b") { e.preventDefault(); route("/library"); }
    else if (e.altKey && e.key.toLowerCase() === "e") { e.preventDefault(); $("dbBtn").click(); }
    else if (e.key === "F1") { e.preventDefault(); dialog("helpDialog", true); }
  });
}
