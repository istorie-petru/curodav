// Cartobench map maker: a form that becomes a map.yaml. All work happens on the local server.
"use strict";
const MOUNT = document.documentElement.dataset.base || "";  // the map maker may sit under a path (Curodav: /atlas/maker/app)
const here = () => location.pathname.slice(MOUNT.length) || "/";

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "checked" || k === "value" || k === "selected") n[k] = v;
    else n.setAttribute(k, v);
  }
  for (const c of kids) n.append(c instanceof Node ? c : document.createTextNode(c ?? ""));
  return n;
};

async function api(path, body) {
  const r = await fetch(path.startsWith("/") ? MOUNT + path : path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({ error: `server answered ${r.status}` }));
  if (!r.ok) throw new Error(j.error || `server answered ${r.status}`);
  return j;
}

function status(msg, kind = "") { const s = $("status"); s.textContent = msg; s.className = "status " + kind; }

// ------------------------------------------------------------------ state
const blank = () => ({
  name: "", title: "", subtitle: "", kind: "political", style: "", page: "A4_landscape", layout: "auto",
  area: { region: "middle-east", bbox: null }, year: -300,
  background: { relief: false, water: "auto" },
  polities: { enabled: true, source: "cliopatria", file: null, focus: [], labels: {} },
  point_layers: [], addTo: "",
  places_source: "pleiades", places: [],
  rivers: { show: {}, label: [] }, lakes: { show: [], historic: [] },
  routes: [], regions: [], water_labels: [], legend: {}, notes: [],
  hillshade: false, uniform_labels: false, alt_names: false,
  layer_style: {}, layer_visible: {}, imports: [],
  export: { map_only: false, coordinates: "none" },
});
let S = blank();
let OPT = null;
let nameTouched = false;

const save = () => { try { localStorage.setItem("cartobench-form", JSON.stringify(S)); } catch (e) {} };
const load = () => { try { return JSON.parse(localStorage.getItem("cartobench-form")); } catch (e) { return null; } };

// ------------------------------------------------------------------ area map
let map = null, rect = null, corners = [], seaMode = false, seaMarkers = [];

function bbox() {
  if (S.area.bbox) return S.area.bbox;
  const r = OPT.regions[S.area.region];
  return r ? r.bbox : [24, 20, 63, 44];
}

function drawBox() {
  const [w, s, e, n] = bbox();
  ["w", "s", "e", "n"].forEach((k, i) => { $(k).value = [w, s, e, n][i]; });
  if (!map) return;
  const b = [[s, w], [n, e]];
  if (!rect) {
    rect = L.rectangle(b, { color: "#b4471f", weight: 2, fillOpacity: 0.06 }).addTo(map);
    corners = [0, 1].map(() => L.marker([0, 0], { draggable: true, icon: L.divIcon({ className: "", html:
      '<div style="width:12px;height:12px;border-radius:50%;background:#b4471f;border:2px solid #fff"></div>',
      iconSize: [12, 12], iconAnchor: [6, 6] }) }).addTo(map));
    corners.forEach((c) => c.on("drag", () => {
      const a = corners[0].getLatLng(), z = corners[1].getLatLng();
      S.area = { region: "", bbox: [Math.min(a.lng, z.lng), Math.min(a.lat, z.lat), Math.max(a.lng, z.lng), Math.max(a.lat, z.lat)]
        .map((v) => Math.round(v * 10) / 10) };
      $("region").value = "";
      rect.setBounds([[S.area.bbox[1], S.area.bbox[0]], [S.area.bbox[3], S.area.bbox[2]]]);
      ["w", "s", "e", "n"].forEach((k, i) => { $(k).value = S.area.bbox[i]; });
      changed();
    }));
  }
  rect.setBounds(b);
  corners[0].setLatLng([s, w]);
  corners[1].setLatLng([n, e]);
}

function initMap() {
  if (typeof L === "undefined") return;
  $("leaflet").innerHTML = "";
  map = L.map("leaflet", { worldCopyJump: true }).setView([35, 45], 3);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "© OpenStreetMap contributors", maxZoom: 10, opacity: 0.6 }).addTo(map);
  map.on("click", (ev) => {
    if (!seaMode) return;
    seaMode = false;
    map.getContainer().style.cursor = "";
    const label = prompt("Name of the sea, lake or gulf (use \\n for a line break):");
    if (label) { S.water_labels.push({ label, at: [round2(ev.latlng.lng), round2(ev.latlng.lat)] }); renderSeas(); changed(); }
  });
  drawBox();
  const [w, s, e, n] = bbox();
  map.fitBounds([[s, w], [n, e]], { padding: [20, 20] });
}
const round2 = (v) => Math.round(v * 100) / 100;

// ------------------------------------------------------------------ rendering of each section
function renderKinds() {
  const box = $("kinds");
  box.innerHTML = "";
  for (const [k, desc] of Object.entries(OPT.kinds)) {
    box.append(el("div", { class: "kind" + (S.kind === k ? " on" : ""), onclick: () => {
      S.kind = k; S.style = ""; renderKinds(); renderStyle(); renderLayers(); loadStyle(); changed(); } },
      el("strong", {}, k.replace("-", " ")), el("span", {}, desc)));
  }
  $("s-states").style.display = (S.kind === "political" || S.kind === "routes") ? "" : "none";
  $("s-regions").style.display = S.kind === "city-states" ? "" : "none";
}

function renderStyle() {
  const def = { political: "political", "city-states": "city_states", routes: "routes", blank: "modern_minimal" }[S.kind];
  $("style").innerHTML = "";
  for (const s of OPT.styles) $("style").append(el("option", { value: s, selected: (S.style || def) === s }, s.replace("_", " ")));
}

async function renderSnapshot() {
  try {
    const r = await api(`/api/snapshot?year=${S.year}`);
    S.polities.file = r.file;
    $("periodHint").textContent = `(${yr(S.year - 50)} to ${yr(S.year + 50)})`;
    $("snapHint").textContent = (S.polities.source === "cliopatria" ? `Borders: Cliopatria, as they were in ${yr(S.year)}. `
      : `Borders: the ${r.text} snapshot (nearest to your year). `) +
      `Places come from ${OPT.gazetteers[S.places_source].label}.`;
  } catch (e) { $("snapHint").textContent = e.message; }
}

async function loadStates() {
  $("loadStates").disabled = true;
  status("Reading borders…");
  try {
    const r = await api(S.polities.source === "cliopatria" ? `/api/polities?source=cliopatria&year=${S.year}&bbox=${bbox().join(",")}`
      : `/api/polities?file=${S.polities.file}&bbox=${bbox().join(",")}`);
    STATES = r.polities;
    const box = $("states");
    box.innerHTML = "";
    if (!S.polities.focus.length) S.polities.focus = r.polities.slice(0, 6).map((p) => p.name);
    for (const p of r.polities) {
      box.append(el("div", { class: "item" },
        el("input", { type: "checkbox", checked: S.polities.focus.includes(p.name), onchange: (ev) => {
          S.polities.focus = ev.target.checked ? [...S.polities.focus, p.name] : S.polities.focus.filter((x) => x !== p.name);
          sketch(); changed(); } }),
        el("span", { class: "area", title: p.where }, `${p.area}°²`),
        el("input", { type: "text", value: S.polities.labels[p.name] || p.name, title: "Name on the map",
          oninput: (ev) => { S.polities.labels[p.name] = ev.target.value; changed(); } })));
    }
    status(`${r.polities.length} states in this area.`, "ok");
    sketch();
  } catch (e) { status(e.message, "bad"); }
  $("loadStates").disabled = false;
}

async function search() {
  const q = $("q").value.trim();
  if (!q) return;
  $("go").disabled = true;
  $("results").innerHTML = '<p class="hint">Searching…</p>';
  try {
    const r = await api("/api/search", { name: q, source: $("gaz").value, bbox: bbox(), year: S.year,
      span: 50, only_then: $("onlyThen").checked });
    const box = $("results");
    box.innerHTML = r.results.length ? "" : '<p class="hint">Nothing found' +
      ($("onlyThen").checked ? " that existed at your date. Untick the box to see places from other periods," : ".") +
      ' or try another spelling or source.</p>';
    const [w, s, e, n] = bbox();
    for (const c of r.results) {
      const inside = c.lon >= w - 1 && c.lon <= e + 1 && c.lat >= s - 1 && c.lat <= n + 1;
      const add = (rank) => {
        S.places.push({ name: q, label: q.replace(/\b\w/, (m) => m.toUpperCase()), rank, source: c.source,
          id: c.id, record: c, alt: "", layer: S.addTo || "" });
        if (map) map.panTo([c.lat, c.lon]);
        box.innerHTML = ""; $("q").value = ""; renderPlaces(); changed(); $("q").focus();
      };
      box.append(el("div", { class: "result" },
        el("div", {}, el("div", { class: "t" }, c.title),
          el("div", { class: "d" }, el("span", { class: "badge " + c.when.status }, c.when.status === "existed" ? "existed then" :
              c.when.status === "earlier" ? "gone by then" : c.when.status === "later" ? "not yet" : c.when.status),
            c.when.text),
          el("div", { class: "d" }, `${fmtCoord(c)} · ${c.description || c.source} `,
            el("span", { class: inside ? "in" : "out" }, inside ? "in your area" : "outside your area"))),
        el("div", { class: "btns" },
          el("button", { class: "ghost small", onclick: () => add(1) }, "Add as capital"),
          el("button", { class: "small", onclick: () => add(2) }, "Add"))));
    }
  } catch (e) { $("results").innerHTML = ""; status(e.message, "bad"); }
  $("go").disabled = false;
}

function renderPlaces() {
  const tb = $("places").querySelector("tbody");
  tb.innerHTML = "";
  $("noPlaces").style.display = S.places.length ? "none" : "";
  S.places.forEach((p, i) => {
    tb.append(el("tr", {},
      el("td", {}, el("input", { value: p.label || p.name, oninput: (ev) => { p.label = ev.target.value; changed(true); } })),
      el("td", {}, layerSelect(p.layer || "", (v) => { p.layer = v; renderPlaces(); changed(); })),
      el("td", {}, (() => {
        const s = el("select", { onchange: (ev) => { p.rank = +ev.target.value; changed(); } },
          el("option", { value: 1, selected: p.rank === 1 }, S.kind === "city-states" ? "major city" : "capital"),
          el("option", { value: 2, selected: p.rank !== 1 }, "other"));
        return s; })()),
      el("td", {}, (() => {
        const img = el("img", { src: p.symbol ? `${MOUNT}/api/icon?symbol=${p.symbol}` : "", alt: "" });
        if (!p.symbol) img.style.visibility = "hidden";
        const sel = el("select", { title: "Symbol on the map", onchange: (ev) => {
          p.symbol = ev.target.value || null; renderPlaces(); changed(); } }, el("option", { value: "" }, "dot"));
        for (const sy of SYMBOLS) sel.append(el("option", { value: sy.id, selected: p.symbol === sy.id }, S.language === "ro" ? sy.ro : sy.en));
        return el("div", { class: "symsel" }, img, sel);
      })()),
      (() => {
        const rec = p.record || (p.at ? { lat: p.at[1], lon: p.at[0] } : null);
        const tip = rec ? `${p.label || p.name}\n${fmtCoord(rec)}\n${rec.title || ""}\n${(rec.when && rec.when.text) || periodText(rec)}\n` +
          `source: ${p.source || "given"}${rec.uri ? "\n" + rec.uri : ""}` : "Not looked up yet: the build will look it up";
        return el("td", { class: "ww", title: tip },
          rec ? el("div", { class: "coord" }, fmtCoord(rec)) : el("div", {}, "—"),
          el("div", {}, rec && rec.when ? el("span", { class: "badge " + rec.when.status }, rec.when.status === "existed" ? "existed then" : rec.when.status) : "",
            rec ? periodText(rec) : ""),
          el("div", {}, (p.source || "given").replace("_", " ")));
      })(),
      el("td", {}, el("input", { value: p.alt || "", placeholder: "optional", oninput: (ev) => { p.alt = ev.target.value; changed(); } })),
      el("td", {}, el("button", { class: "ghost small", title: "Remove", onclick: () => {
        S.places.splice(i, 1); renderPlaces(); renderRoutes(); renderRegions(); changed(); } }, "×"))));
  });
  renderRoutes(); renderRegions(); renderPointLayers(); sketch();
}

// ------------------------------------------------------------------ layers of places and lines
const SHAPES = ["dot", "ring", "square", "diamond", "triangle"];
const LAYER_COLORS = ["#5B3A1E", "#3B4F8C", "#9E2B1E", "#2F6B45", "#6B4C8A", "#8A6A1E"];
const plOf = (id) => S.point_layers.find((l) => l.id === id);

function layerSelect(value, onpick) {
  const s = el("select", { title: "Layer", onchange: (ev) => onpick(ev.target.value) }, el("option", { value: "" }, "Places"));
  for (const l of S.point_layers) s.append(el("option", { value: l.id, selected: value === l.id }, l.name || "Layer"));
  s.value = plOf(value) ? value : "";
  return s;
}

// one row of look controls; `keys` picks which: color, shape, size, width, pattern, arrows, symbol
function lookRow(st, keys, onchange) {
  const row = el("div", { class: "looks" });
  const set = (k, v) => { if (v === "" || v === null) delete st[k]; else st[k] = v; onchange(); };
  const pick = (k, label, opts, def) => {
    const s = el("select", { onchange: (ev) => set(k, ev.target.value === def ? null : ev.target.value) });
    for (const [v, t] of opts) s.append(el("option", { value: v, selected: (st[k] ?? def) === v }, t));
    row.append(el("label", {}, label, s));
  };
  for (const k of keys) {
    if (k === "color") row.append(el("label", {}, "colour", el("input", { type: "color", value: st.color || "#555555",
      onchange: (ev) => set("color", ev.target.value.toUpperCase()) })));
    if (k === "shape") pick("shape", "mark", SHAPES.map((x) => [x, x]), "dot");
    if (k === "symbol") {
      const s = el("select", { onchange: (ev) => set("symbol", ev.target.value || null) }, el("option", { value: "" }, "—"));
      for (const sy of SYMBOLS) s.append(el("option", { value: sy.id, selected: st.symbol === sy.id }, S.language === "ro" ? sy.ro : sy.en));
      row.append(el("label", { title: "A symbol instead of the mark" }, "symbol", s));
    }
    if (k === "size") row.append(el("label", {}, "size (mm)", el("input", { type: "number", min: 0.6, max: 5, step: 0.1,
      value: st.size ?? "", placeholder: "auto", onchange: (ev) => set("size", ev.target.value === "" ? null : +ev.target.value) })));
    if (k === "width") row.append(el("label", {}, "width (mm)", el("input", { type: "number", min: 0.2, max: 3, step: 0.1,
      value: st.width ?? "", placeholder: "auto", onchange: (ev) => set("width", ev.target.value === "" ? null : +ev.target.value) })));
    if (k === "pattern") pick("pattern", "line", [["", "from how sure"], ["solid", "solid"], ["dashed", "dashed"], ["dotted", "dotted"]], "");
    if (k === "arrows") pick("arrows", "arrows", [["", "none"], ["true", "at the end"], ["along", "along the line"]], "");
  }
  return row;
}

function renderPointLayers() {
  const box = $("pointLayers"); box.innerHTML = "";
  S.point_layers.forEach((l, i) => {
    const n = S.places.filter((p) => p.layer === l.id).length;
    l.style ||= {};
    const row = lookRow(l.style, ["color", "shape", "size", "symbol"], () => { renderPlaces(); changed(); });
    row.prepend(el("input", { class: "lname", value: l.name, placeholder: "Name in the legend", oninput: (ev) => {
      l.name = ev.target.value; renderAddTo(); renderLayers(); changed(true); } }));
    row.append(el("span", { class: "hint", style: "margin:0" }, `${n} place${n === 1 ? "" : "s"}`),
      el("button", { class: "ghost small", title: "Remove the layer; its places go back to Places", onclick: () => {
        S.places.forEach((p) => { if (p.layer === l.id) p.layer = ""; });
        S.point_layers.splice(i, 1); renderPlaces(); renderLayers(); changed(); } }, "×"));
    box.append(el("div", { class: "player" }, row));
  });
  renderAddTo();
}

function renderAddTo() {
  const s = $("addTo"); s.innerHTML = "";
  s.append(el("option", { value: "" }, "Places"));
  for (const l of S.point_layers) s.append(el("option", { value: l.id, selected: S.addTo === l.id }, l.name || "Layer"));
  if (!plOf(S.addTo)) S.addTo = "";
  s.value = S.addTo;
}

function addPointLayer() {
  let k = S.point_layers.length + 1;
  while (plOf(`layer-${k}`)) k++;
  const l = { id: `layer-${k}`, name: S.language === "ro" ? "Orașe" : "Cities", source: S.places_source,
    style: { color: LAYER_COLORS[(k - 1) % LAYER_COLORS.length] } };
  S.point_layers.push(l); S.addTo = l.id;
  renderPointLayers(); renderLayers(); changed();
  $("pointLayers").querySelector(".player:last-child .lname").select();
}

function fmtCoord(r) {
  const lat = +r.lat, lon = +r.lon;
  return `${Math.abs(lat).toFixed(2)}°${lat >= 0 ? "N" : "S"}  ${Math.abs(lon).toFixed(2)}°${lon >= 0 ? "E" : "W"}`;
}
const yr = (y) => (y < 0 ? `${-y} BC` : `AD ${y}`);
function periodText(r) {
  if (r.from != null && r.to != null) return `${yr(r.from)} – ${yr(r.to)}`;
  if (r.source === "natural_earth" || r.source === "geonames") return "modern location";
  return "";
}

let WATER = null;
async function loadRivers() {
  $("loadRivers").disabled = true;
  status("Reading rivers, lakes and seas…");
  try {
    WATER = await api(`/api/water?bbox=${bbox().join(",")}`);
    renderWater();
    status(`${WATER.rivers.length} rivers, ${WATER.lakes.length} lakes and ${WATER.seas.length} seas in this area.`, "ok");
  } catch (e) { status(e.message, "bad"); }
  $("loadRivers").disabled = false;
}

const nameOf = (lab) => (lab || "").replace("\\n", " ");
function waterLabel(name) { return S.water_labels.find((w) => nameOf(w.label) === name || w.from === name); }

function renderWater() {
  const box = $("water"); box.innerHTML = "";
  if (!WATER) return;
  const head = () => el("div", { class: "wrow whead" }, el("span", {}, "show"), el("span", {}, "name"), el("span", {}, ""), el("span", {}, "where"));
  const hover = (item) => ({ onmouseenter: () => highlight(item), onmouseleave: () => highlight(null) });
  // rivers
  const rg = el("div", { class: "wgroup" }, el("h3", {}, "Rivers"), head());
  for (const r of WATER.rivers) {
    const shown = !!S.rivers.show[r.name];
    rg.append(el("div", { class: "wrow", ...hover(r) },
      el("input", { type: "checkbox", checked: shown, onchange: (ev) => {
        if (ev.target.checked) S.rivers.show[r.name] = r.names; else { delete S.rivers.show[r.name]; S.rivers.label = S.rivers.label.filter((x) => x !== r.name); }
        renderWater(); changed(); } }),
      el("input", { type: "checkbox", checked: S.rivers.label.includes(r.name), onchange: (ev) => {
        S.rivers.label = ev.target.checked ? [...S.rivers.label, r.name] : S.rivers.label.filter((x) => x !== r.name);
        if (ev.target.checked) S.rivers.show[r.name] = r.names;
        renderWater(); changed(); } }),
      el("span", { title: r.names.join(", ") }, r.name + (r.names.length > 1 || r.names[0] !== r.name ? ` (${r.names.join(", ")})` : "")),
      el("span", { class: "w" }, r.where)));
  }
  // lakes
  const lg = el("div", { class: "wgroup" }, el("h3", {}, "Lakes"), head());
  for (const l of WATER.lakes) {
    const key = l.historic ? "historic" : "show";
    const on = (S.lakes[key] || []).includes(l.name);
    const wl = waterLabel(l.name);
    lg.append(el("div", { class: "wrow", ...hover(l) },
      el("input", { type: "checkbox", checked: on, onchange: (ev) => {
        S.lakes[key] = ev.target.checked ? [...(S.lakes[key] || []), l.name] : (S.lakes[key] || []).filter((x) => x !== l.name);
        renderWater(); changed(); } }),
      el("input", { type: "checkbox", checked: !!wl, onchange: (ev) => {
        if (ev.target.checked) { S.water_labels.push({ label: l.name, at: l.at, from: l.name });
          if (!on) { S.lakes[key] = [...(S.lakes[key] || []), l.name]; } }
        else S.water_labels = S.water_labels.filter((w) => w !== wl);
        renderWater(); renderSeas(); changed(); } }),
      wl ? el("input", { type: "text", value: wl.label, oninput: (ev) => { wl.label = ev.target.value; renderSeas(); changed(true); } })
         : el("span", {}, l.name + (l.historic ? " (historic extent)" : "")),
      el("span", { class: "w" }, l.where)));
  }
  // seas
  const sg = el("div", { class: "wgroup" }, el("h3", {}, "Seas, gulfs and straits"),
    el("div", { class: "wrow whead" }, el("span", {}, ""), el("span", {}, "name"), el("span", {}, "(always drawn as sea)"), el("span", {}, "where")));
  for (const sea of WATER.seas) {
    const wl = waterLabel(sea.name);
    sg.append(el("div", { class: "wrow", ...hover(sea) },
      el("span", { class: "w" }, sea.type || ""),
      el("input", { type: "checkbox", checked: !!wl, onchange: (ev) => {
        if (ev.target.checked) S.water_labels.push({ label: sea.name, at: sea.at, from: sea.name });
        else S.water_labels = S.water_labels.filter((w) => w !== wl);
        renderWater(); renderSeas(); changed(); } }),
      wl ? el("input", { type: "text", value: wl.label, title: "Use \\n for a line break, e.g. Persian\\nGulf",
        oninput: (ev) => { wl.label = ev.target.value; renderSeas(); changed(true); } }) : el("span", {}, sea.name),
      el("span", { class: "w" }, sea.where)));
  }
  box.append(rg, lg, sg);
  sketch();
}

let hiLayer = null;
function highlight(item) {
  if (!map) return;
  if (hiLayer) { hiLayer.remove(); hiLayer = null; }
  if (!item) return;
  hiLayer = L.geoJSON(item.geojson, { style: { color: "#b4471f", weight: 3, fillOpacity: 0.15 } }).addTo(map);
}

function renderSeas() {
  const box = $("seas"); box.innerHTML = "";
  seaMarkers.forEach((m) => m.remove()); seaMarkers = [];
  S.water_labels.forEach((w, i) => {
    box.append(el("span", { class: "chip" }, w.label.replace("\\n", " "),
      el("button", { onclick: () => { S.water_labels.splice(i, 1); renderSeas(); changed(); } }, "×")));
    if (map) seaMarkers.push(L.circleMarker([w.at[1], w.at[0]], { radius: 4, color: "#4e7c92" }).addTo(map)
      .bindTooltip(w.label.replace("\\n", " "), { permanent: true, direction: "right" }));
  });
}

const labels = () => S.places.map((p) => p.label || p.name);
const stopText = (s) => typeof s === "string" ? s : s.pleiades ? (((S.places.find((p) => +p.id === +s.pleiades) || {}).label) || `Pleiades ${s.pleiades}`) :
  s.at ? `${s.at[1]}°, ${s.at[0]}°` : (s.name || "stop");

function stopPicker(onpick) {
  const s = el("select", { onchange: (ev) => { if (ev.target.value) onpick(ev.target.value); } },
    el("option", { value: "" }, "+ add stop"));
  labels().forEach((l) => s.append(el("option", { value: l }, l)));
  return s;
}

function renderRoutes() {
  const box = $("routes"); box.innerHTML = "";
  setTimeout(sketch, 0);
  S.routes.forEach((r, ri) => {
    const paths = el("div", {});
    r.paths.forEach((p, pi) => {
      const row = el("div", { class: "path" }, el("span", { class: "hint", style: "margin:0" }, `Path ${pi + 1}:`));
      p.forEach((stop, si) => row.append(el("span", { class: "chip" }, stopText(stop),
        el("button", { onclick: () => { p.splice(si, 1); renderRoutes(); changed(); } }, "×"))));
      row.append(stopPicker((v) => { p.push(v); renderRoutes(); changed(); }));
      row.append(el("button", { class: "ghost small", onclick: () => { r.paths.splice(pi, 1); renderRoutes(); changed(); } }, "remove path"));
      paths.append(row);
    });
    box.append(el("div", { class: "route" },
      el("div", { class: "grid2" },
        el("label", {}, "Route name", el("input", { value: r.label, oninput: (ev) => { r.label = ev.target.value; changed(true); } })),
        el("label", {}, "How sure", (() => {
          const s = el("select", { onchange: (ev) => { r.certainty = ev.target.value; changed(); } });
          for (const c of ["attested", "approximate", "reconstructed", "uncertain"])
            s.append(el("option", { value: c, selected: r.certainty === c }, c));
          return s; })())),
      el("label", {}, "Source of the route (citation)", el("input", { value: r.cite, placeholder: "Author, Title (Year), p. …",
        oninput: (ev) => { r.cite = ev.target.value; changed(true); } })),
      lookRow((r.style ||= {}), ["color", "width", "pattern", "arrows"], () => {
        if (r.style.arrows === "true") r.style.arrows = true;
        sketch(); changed(); }),
      paths,
      el("div", { class: "row" },
        el("button", { class: "ghost small", onclick: () => { r.paths.push([]); renderRoutes(); } }, "add a branch"),
        el("button", { class: "ghost small", onclick: () => { S.routes.splice(ri, 1); renderRoutes(); changed(); } }, "remove route"))));
  });
}

function renderRegions() {
  const box = $("regions"); box.innerHTML = "";
  S.regions.forEach((g, gi) => {
    const chips = el("div", { class: "path" });
    g.places.forEach((p, pi) => chips.append(el("span", { class: "chip" }, p,
      el("button", { onclick: () => { g.places.splice(pi, 1); renderRegions(); changed(); } }, "×"))));
    chips.append(stopPicker((v) => { g.places.push(v); renderRegions(); changed(); }));
    box.append(el("div", { class: "region" },
      el("label", {}, "Region name", el("input", { value: g.label, oninput: (ev) => { g.label = ev.target.value; changed(true); } })),
      chips, el("button", { class: "ghost small", onclick: () => { S.regions.splice(gi, 1); renderRegions(); changed(); } }, "remove")));
  });
}

function renderAll() {
  $("title").value = S.title; $("subtitle").value = S.subtitle; $("name").value = S.name;
  $("page").innerHTML = ""; OPT.pages.forEach((p) => $("page").append(el("option", { value: p, selected: S.page === p }, p.replace("_", " "))));
  $("layout").value = S.layout || "auto";
  $("language").value = S.language || "en";
  $("region").value = S.area.region || "";
  $("year").value = S.year;
  S.background ||= { relief: !!S.hillshade, water: "auto" }; S.point_layers ||= [];
  $("relief").checked = !!S.background.relief; $("waterMode").value = S.background.water || "auto";
  $("polSource").value = S.polities.source || "historical_basemaps";
  $("polName").value = S.polities.layer_name || "";
  $("uniform_labels").checked = !!S.uniform_labels; $("alt_names").checked = !!S.alt_names;
  $("leg1").value = S.legend.rank1 || ""; $("leg2").value = S.legend.rank2 || "";
  $("notes").value = (S.notes || []).join("\n");
  S.export ||= { map_only: false, coordinates: "none" };
  $("mapOnly").checked = !!S.export.map_only; $("mapOnlyCoords").value = S.export.coordinates || "none";
  renderKinds(); renderStyle(); renderPlaces(); renderSeas(); renderLayers(); loadStyle();
  $("states").innerHTML = ""; $("water").innerHTML = ""; STATES = null; WATER = null;
  drawBox(); renderSnapshot();
  fitMap();
}

function fitMap() {
  if (!map) return;
  map.invalidateSize();
  const [w, s, e, n] = bbox();
  map.fitBounds([[s, w], [n, e]], { padding: [20, 20] });
}
window.addEventListener("resize", () => { if (map) map.invalidateSize(); });

// ------------------------------------------------------------------ layers and their attributes
let STYLEDEF = null;
let SYMBOLS = [];
const LAYERS = [
  ["sea", "Sea and coast", "s-water"], ["relief", "Relief", "s-extras"], ["states", "States", "s-states"],
  ["lakes", "Lakes", "s-water"], ["rivers", "Rivers", "s-water"], ["routes", "Routes", "s-routes"],
  ["places", "Places", "s-places"], ["regions", "Region names", "s-regions"], ["water_names", "Water names", "s-water"]];

function layerApplies(t) {
  if (t === "states") return S.kind === "political" || S.kind === "routes";
  if (t === "regions") return S.kind === "city-states";
  if (t === "relief") return !!(S.background && S.background.relief);
  if (t === "routes") return false;  // each route is a layer of its own, listed below
  return true;
}
const isOn = (t) => S.layer_visible[t] !== false;

function renderLayers() {
  const box = $("layerList"); box.innerHTML = "";
  for (const [t, label, sec] of LAYERS) {
    if (!layerApplies(t)) continue;
    box.append(el("div", { class: "layerrow" + (isOn(t) ? "" : " off") },
      el("input", { type: "checkbox", checked: isOn(t), title: "Show this layer", onchange: (ev) => {
        if (ev.target.checked) delete S.layer_visible[t]; else S.layer_visible[t] = false;
        renderLayers(); renderAttrs(); sketch(); changed(); } }),
      el("span", {}, label),
      el("a", { href: "#" + sec, onclick: (ev) => { ev.preventDefault(); openLook(t, sec); } }, "edit")));
  }
  for (const l of S.point_layers || []) {
    box.append(el("div", { class: "layerrow" + (l.visible === false ? " off" : "") },
      el("input", { type: "checkbox", checked: l.visible !== false, onchange: (ev) => {
        l.visible = ev.target.checked; renderLayers(); sketch(); changed(); } }),
      el("span", {}, el("i", { class: "swatch", style: `background:${(l.style || {}).color || "#555"}` }), l.name || "Layer"),
      el("a", { href: "#s-places", onclick: (ev) => { ev.preventDefault(); openLook("places", "s-places"); } }, "edit")));
  }
  for (const r of S.routes || []) {
    box.append(el("div", { class: "layerrow" + (r.visible === false ? " off" : "") },
      el("input", { type: "checkbox", checked: r.visible !== false, onchange: (ev) => {
        r.visible = ev.target.checked; renderLayers(); sketch(); changed(); } }),
      el("span", {}, el("i", { class: "swatch", style: `background:${(r.style || {}).color || "#b4471f"};border-radius:1px;height:3px` }),
        r.layer_name || r.label || "Route"),
      el("a", { href: "#s-routes", onclick: (ev) => { ev.preventDefault(); openLook("routes", "s-routes"); } }, "edit")));
  }
  for (const imp of S.imports || []) {
    box.append(el("div", { class: "layerrow" + (imp.visible === false ? " off" : "") },
      el("input", { type: "checkbox", checked: imp.visible !== false, onchange: (ev) => {
        imp.visible = ev.target.checked; renderLayers(); changed(); } }),
      el("span", { title: imp.cite || "" }, imp.label || imp.file), el("span", { class: "k" }, `your ${imp.kind}`)));
  }
}

function openLook(t, sec) {
  const d = document.querySelector(`details.look[data-layer="${t}"]`);
  if (d) d.open = true;
  const e = $(sec);
  window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 70);
}

async function loadStyle() {
  const def = { political: "political", "city-states": "city_states", routes: "routes", blank: "modern_minimal" }[S.kind];
  try { STYLEDEF = await api(`/api/style?name=${S.style || def}`); renderAttrs(); } catch (e) { status(e.message, "bad"); }
}

function renderAttrs() {
  if (!STYLEDEF) return;
  for (const d of document.querySelectorAll("details.look")) {
    const t = d.dataset.layer, box = d.querySelector(".attrs");
    box.innerHTML = "";
    const mine = (S.layer_style[t] ||= {});
    for (const a of STYLEDEF.schema[t] || []) {
      const def = STYLEDEF.defaults[t] ? STYLEDEF.defaults[t][a.key] : null;
      const val = mine[a.key] ?? def;
      const set = (v) => { mine[a.key] = v; renderAttrs(); changed(true); };
      const [kind, min, max, step] = a.kind.split(":");
      let input;
      if (kind === "color") input = el("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(val || "") ? val : "#888888",
        onchange: (ev) => set(ev.target.value.toUpperCase()) });
      else if (kind === "bool") input = el("input", { type: "checkbox", checked: !!val, onchange: (ev) => set(ev.target.checked) });
      else input = el("input", { type: kind === "range" ? "range" : "number", min, max, step, value: val ?? "",
        onchange: (ev) => set(+ev.target.value) });
      const changedMark = a.key in mine;
      box.append(el("label", { class: changedMark ? "changed" : "" }, a.label + (kind === "range" ? ` (${val})` : ""),
        changedMark ? el("span", { class: "reset", title: "Back to the style's value", onclick: (ev) => {
          ev.preventDefault(); delete mine[a.key]; renderAttrs(); changed(); } }, "reset") : "",
        kind === "bool" ? el("div", {}, input) : input));
    }
    d.closest("section").classList.toggle("hiddenlayer", !isOn(t) && document.querySelectorAll(`details.look`).length > 0 &&
      [...d.closest("section").querySelectorAll("details.look")].every((x) => !isOn(x.dataset.layer)));
  }
}

async function stateSearch() {
  const q = $("stateQ").value.trim();
  if (!q) return;
  $("stateGo").disabled = true;
  $("stateResults").innerHTML = '<p class="hint">Searching every border snapshot (the first search downloads them once)…</p>';
  try {
    const r = await api(`/api/state_search?q=${encodeURIComponent(q)}&year=${S.year}`);
    const box = $("stateResults"); box.innerHTML = r.results.length ? "" : '<p class="hint">No state with that name in any snapshot.</p>';
    for (const st of r.results) {
      const btns = el("div", { class: "btns" });
      for (const snap of st.snapshots) {
        btns.append(el("button", { class: snap.file === S.polities.file ? "small" : "ghost small",
          title: snap.file === S.polities.file ? "In your current snapshot: colour it" : "Switch the map to this year and area",
          onclick: () => useState(st.name, snap) }, yr(snap.year)));
      }
      box.append(el("div", { class: "result" },
        el("div", {}, el("div", { class: "t" }, st.name), el("div", { class: "d" }, `${st.where} · in the snapshots of ${st.years_text}`)),
        btns));
    }
  } catch (e) { $("stateResults").innerHTML = ""; status(e.message, "bad"); }
  $("stateGo").disabled = false;
}

async function useState(name, snap) {
  if (snap.file !== S.polities.file) {
    S.year = snap.year; $("year").value = snap.year;
    const [w, s, e, n] = snap.bbox, mx = (e - w) * 0.15 + 1, my = (n - s) * 0.15 + 1;
    S.area = { region: "", bbox: [w - mx, s - my, e + mx, n + my].map((v) => Math.round(v * 10) / 10) };
    $("region").value = ""; drawBox(); fitMap();
    S.polities.focus = []; WATER = null; $("water").innerHTML = "";
    await renderSnapshot();
  }
  if (!S.polities.focus.includes(name)) S.polities.focus.push(name);
  $("stateResults").innerHTML = "";
  await loadStates();
  status(`${name}: ${yr(snap.year)} snapshot. Tick its neighbours to colour them too.`, "ok");
  changed();
}

// ------------------------------------------------------------------ live sketch on the area map
let STATES = null, sk = null;
const PALETTE = ["#D8B98E", "#A8C29B", "#C9A3AA", "#C2B48F", "#D9CC94", "#B9A9CC", "#9FC6BC", "#D7A98D", "#B5BE8E", "#CBAFC0"];
function sketch() {
  if (!map) return;
  if (sk) sk.clearLayers(); else sk = L.layerGroup().addTo(map);
  if ($("skStates").checked && isOn("states") && STATES && (S.kind === "political" || S.kind === "routes")) {
    let i = 0;
    for (const p of STATES) {
      const focus = S.polities.focus.includes(p.name);
      L.geoJSON(p.geojson, { style: { color: "#6e6558", weight: 1, dashArray: "4 3",
        fillColor: focus ? PALETTE[i++ % PALETTE.length] : "#ddd8cc", fillOpacity: focus ? 0.55 : 0.25 } })
        .bindTooltip(`${S.polities.labels[p.name] || p.name}${focus ? "" : " (neutral)"}<br><small>${p.where}</small>`, { sticky: true })
        .addTo(sk);
    }
  }
  if ($("skWater").checked && WATER) {
    for (const r of WATER.rivers) if (isOn("rivers") && S.rivers.show[r.name])
      L.geoJSON(r.geojson, { style: { color: "#5f93ae", weight: S.rivers.label.includes(r.name) ? 3 : 2 } })
        .bindTooltip(`${r.name}<br><small>${r.where}</small>`, { sticky: true }).addTo(sk);
    for (const l of WATER.lakes) if (isOn("lakes") && (S.lakes[l.historic ? "historic" : "show"] || []).includes(l.name))
      L.geoJSON(l.geojson, { style: { color: "#5f93ae", weight: 1, fillColor: "#9ec3d6", fillOpacity: 0.7 } }).addTo(sk);
  }
  if ($("skWater").checked)
    for (const w of S.water_labels) if (w.at && isOn("water_names"))
      L.marker([w.at[1], w.at[0]], { icon: L.divIcon({ className: "", html:
        `<div style="font:italic 12px 'Noto Sans',sans-serif;color:#3f6f86;white-space:nowrap;transform:translate(-50%,-50%)">${nameOf(w.label)}</div>` }) }).addTo(sk);
  const coords = {};
  for (const p of S.places) {
    const r = p.record || (p.at ? { lat: p.at[1], lon: p.at[0] } : null);
    if (!r) continue;
    const lab = p.label || p.name;
    coords[lab] = [r.lat, r.lon]; coords[p.name] = coords[p.name] || [r.lat, r.lon];
  }
  if ($("skRoutes").checked)
    for (const rt of S.routes) for (const path of rt.visible === false ? [] : rt.paths) {
      const pts = path.map((n) => typeof n === "string" ? coords[n] : n.at ? [n.at[1], n.at[0]] : null).filter(Boolean);
      const st = rt.style || {}, pat = st.pattern || (rt.certainty === "attested" ? "solid" : "dashed");
      if (pts.length > 1) L.polyline(pts, { color: st.color || "#b4471f", weight: 3,
        dashArray: pat === "solid" ? null : pat === "dotted" ? "2 5" : "8 5" })
        .bindTooltip(rt.label, { sticky: true }).addTo(sk);
    }
  if ($("skPlaces").checked)
    for (const p of S.places) {
      const r = p.record || (p.at ? { lat: p.at[1], lon: p.at[0] } : null);
      const pl = plOf(p.layer);
      if (!r || (pl ? pl.visible === false : !isOn("places"))) continue;
      const fill = pl ? ((pl.style || {}).color || "#555") : p.rank === 1 ? "#1e3a4c" : "#55606a";
      L.circleMarker([r.lat, r.lon], { radius: p.rank === 1 ? 6 : 4, color: "#fff", weight: 1.5,
        fillColor: fill, fillOpacity: 1 })
        .bindTooltip(`<b>${p.label || p.name}</b><br>${fmtCoord(r)}<br>${(r.when && r.when.text) || periodText(r)}`, { direction: "top" })
        .addTo(sk);
    }
}

// ------------------------------------------------------------------ YAML preview
let yamlTimer = null;
function changed(slow) {
  save();
  clearTimeout(yamlTimer);
  yamlTimer = setTimeout(refreshYaml, slow ? 500 : 150);
}
async function refreshYaml() {
  try {
    const r = await api("/api/yaml", S);
    $("yaml").textContent = r.yaml;
    if (!nameTouched && !S.name) $("name").placeholder = r.name;
  } catch (e) { $("yaml").textContent = "# " + e.message; }
}

async function saveMap(thenPreview) {
  if (!S.title) { status("Give the map a title first.", "bad"); $("title").focus(); return; }
  const body = { ...S, name: S.name || $("name").placeholder, overwrite: $("overwrite").checked };
  $("save").disabled = $("preview").disabled = true;
  try {
    const r = await api("/api/save", body);
    S.name = r.name; $("name").value = r.name; save();
    status(`Saved ${r.saved}.` + (thenPreview ? " Building a preview…" : ""), "ok");
    $("overwrite").checked = true;  // it is yours now: later saves update it
    if (thenPreview) {
      const p = await api("/api/preview", { name: r.name, map_only: !!(S.export && S.export.map_only) });
      $("previewImg").src = p.png;
      if (p.png_map_only) { $("previewMapOnly").src = p.png_map_only; $("previewMapOnly").classList.remove("hidden"); }
      else $("previewMapOnly").classList.add("hidden");
      $("previewBox").classList.remove("hidden");
      $("notesOut").innerHTML = "";
      p.notes.forEach((n) => $("notesOut").append(el("li", {}, n)));
      status(`Preview built in ${p.seconds}s. Final map: carto build maps/${r.name}`, "ok");
    }
    refreshOpenList(r.name);
  } catch (e) { status(e.message, "bad"); }
  $("save").disabled = $("preview").disabled = false;
}

async function refreshOpenList(current) {
  const o = await api("/api/options");
  const sel = $("openMap");
  sel.innerHTML = ""; sel.append(el("option", { value: "" }, "— new map —"));
  o.maps.forEach((m) => sel.append(el("option", { value: m, selected: m === current }, m)));
}

// ------------------------------------------------------------------ wiring
function wire() {
  const bind = (id, fn) => $(id).addEventListener("input", (ev) => { fn(ev.target); changed(true); });
  bind("title", (t) => { S.title = t.value; });
  bind("subtitle", (t) => { S.subtitle = t.value; });
  bind("name", (t) => { S.name = t.value.toLowerCase().replace(/[^a-z0-9-]+/g, "-"); nameTouched = true; });
  $("page").addEventListener("change", (ev) => { S.page = ev.target.value; changed(); });
  $("style").addEventListener("change", (ev) => { S.style = ev.target.value; loadStyle(); changed(); });
  $("stateGo").addEventListener("click", stateSearch);
  $("stateQ").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); stateSearch(); } });
  $("layout").addEventListener("change", (ev) => { S.layout = ev.target.value; changed(); });
  $("language").addEventListener("change", (ev) => { S.language = ev.target.value; changed(); });
  $("region").addEventListener("change", (ev) => {
    S.area = ev.target.value ? { region: ev.target.value, bbox: null } : { region: "", bbox: bbox() };
    drawBox(); fitMap();
    $("states").innerHTML = ""; $("water").innerHTML = ""; STATES = null; WATER = null; sketch(); changed();
  });
  ["w", "s", "e", "n"].forEach((k, i) => $(k).addEventListener("change", (ev) => {
    const b = [...bbox()]; b[i] = +ev.target.value; S.area = { region: "", bbox: b }; $("region").value = ""; drawBox(); changed();
  }));
  $("year").addEventListener("change", (ev) => {
    S.year = +ev.target.value;
    const auto = S.year < 600 ? "pleiades" : "natural_earth";
    if (!S.places.length) { S.places_source = auto; $("gaz").value = auto; }
    S.polities.focus = []; $("states").innerHTML = ""; STATES = null;
    renderSnapshot(); sketch(); changed();
  });
  $("loadStates").addEventListener("click", loadStates);
  $("go").addEventListener("click", search);
  $("q").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); search(); } });
  $("gaz").addEventListener("change", (ev) => { if (!S.places.length) { S.places_source = ev.target.value; renderSnapshot(); changed(); } });
  $("loadRivers").addEventListener("click", loadRivers);
  for (const id of ["skStates", "skPlaces", "skRoutes", "skWater"]) $(id).addEventListener("change", sketch);
  $("addSea").addEventListener("click", () => {
    if (!map) { status("The area map is offline; add sea names in map.yaml instead.", "bad"); return; }
    seaMode = true; map.getContainer().style.cursor = "crosshair"; status("Click the sea on the map.");
  });
  $("addRoute").addEventListener("click", () => {
    if (S.places.length < 2) { status("Add at least two places first: a route runs through them.", "bad"); return; }
    S.routes.push({ label: "Route", certainty: "reconstructed", cite: "", paths: [[]], style: {} }); renderRoutes(); renderLayers(); changed();
  });
  $("addRegion").addEventListener("click", () => { S.regions.push({ label: "", places: [] }); renderRegions(); });
  $("relief").addEventListener("change", (ev) => { S.background.relief = ev.target.checked; renderLayers(); renderAttrs(); changed(); });
  $("waterMode").addEventListener("change", (ev) => { S.background.water = ev.target.value; changed(); });
  $("polSource").addEventListener("change", (ev) => {
    S.polities.source = ev.target.value; S.polities.focus = []; $("states").innerHTML = ""; STATES = null;
    renderSnapshot(); sketch(); changed(); });
  $("addPointLayer").addEventListener("click", addPointLayer);
  $("polName").addEventListener("input", (ev) => { S.polities.layer_name = ev.target.value; changed(true); });
  $("addTo").addEventListener("change", (ev) => { S.addTo = ev.target.value; save(); });
  for (const id of ["uniform_labels", "alt_names"])
    $(id).addEventListener("change", (ev) => { S[id] = ev.target.checked; renderLayers(); changed(); });
  $("leg1").addEventListener("input", (ev) => { S.legend.rank1 = ev.target.value; changed(true); });
  $("leg2").addEventListener("input", (ev) => { S.legend.rank2 = ev.target.value; changed(true); });
  $("notes").addEventListener("input", (ev) => { S.notes = ev.target.value.split("\n"); changed(true); });
  $("mapOnly").addEventListener("change", (ev) => { S.export.map_only = ev.target.checked; changed(); });
  $("mapOnlyCoords").addEventListener("change", (ev) => { S.export.coordinates = ev.target.value; changed(); });
  $("save").addEventListener("click", () => saveMap(false));
  $("preview").addEventListener("click", () => saveMap(true));
  $("copy").addEventListener("click", () => navigator.clipboard.writeText($("yaml").textContent).then(() => status("Copied.", "ok")));
  $("download").addEventListener("click", () => {
    const a = el("a", { href: URL.createObjectURL(new Blob([$("yaml").textContent], { type: "text/yaml" })), download: "map.yaml" });
    a.click();
  });
  $("openMap").addEventListener("change", async (ev) => {
    if (!ev.target.value) return;
    try {
      const r = await api(`/api/open?name=${ev.target.value}`);
      S = Object.assign(blank(), r.form);
      nameTouched = true; $("overwrite").checked = true;
      renderAll(); refreshYaml(); save();
      status(`Opened maps/${r.form.name}. Saving updates its map.yaml: settings the form does not show are kept, `
        + "comments you wrote by hand are not.", "ok");
    } catch (e) { status(e.message, "bad"); }
  });
  $("newMap").addEventListener("click", () => {
    if (!confirm("Clear the form and start a new map?")) return;
    S = blank(); applyDefaults(); nameTouched = false; $("overwrite").checked = false;
    $("openMap").value = ""; $("previewBox").classList.add("hidden"); renderAll(); changed();
  });
}

function applyDefaults() {
  const d = OPT.defaults || {};
  if (d.recipe && OPT.kinds[d.recipe]) S.kind = d.recipe;
  if (d.year !== undefined) S.year = d.year;
  if (d.page) S.page = d.page;
  if (d.area && OPT.regions[d.area]) S.area = { region: d.area, bbox: null };
  S.places_source = S.year < 600 ? "pleiades" : "natural_earth";
}

async function start() {
  OPT = await api("/api/options");
  try { SYMBOLS = (await api("/api/symbols")).symbols; } catch (e) { SYMBOLS = []; }
  const groups = {};
  for (const [k, r] of Object.entries(OPT.regions)) (groups[r.group || "Other"] ||= []).push([k, r]);
  for (const [g, items] of Object.entries(groups)) {
    const og = el("optgroup", { label: g });
    items.sort((a, b) => a[1].label.localeCompare(b[1].label)).forEach(([k, r]) => og.append(el("option", { value: k }, r.label)));
    $("region").append(og);
  }
  for (const [k, g] of Object.entries(OPT.gazetteers))
    $("gaz").append(el("option", { value: k, disabled: !g.ready }, g.label + (g.ready ? "" : " — needs a token")));
  OPT.maps.forEach((m) => $("openMap").append(el("option", { value: m }, m)));
  const saved = load();
  if (saved && saved.title !== undefined) { S = Object.assign(blank(), saved); nameTouched = !!S.name; }
  else applyDefaults();
  $("gaz").value = S.places_source;
  wire();
  initMap();
  renderAll();
  refreshYaml();
}
start().catch((e) => status("Could not reach the Cartobench server: " + e.message, "bad"));
