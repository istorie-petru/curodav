// The database editor (/db, 0.10): records, review, gaps, sources. Every change needs a citation and goes
// to your edits (overlay.json); the server updates the index at once, so the map maker sees it.
"use strict";
const MOUNT = document.documentElement.dataset.base || "";  // the map maker may sit under a path (Curodav: /atlas/maker/app)
const here = () => location.pathname.slice(MOUNT.length) || "/";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
async function api(path, body) {
  const r = await fetch(path.startsWith("/") ? MOUNT + path : path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const j = await r.json().catch(() => ({error: `HTTP ${r.status}`}));
  if (!r.ok) throw Object.assign(new Error(j.error || `HTTP ${r.status}`), {status: r.status});
  return j;
}
const yr = (y) => (y === null || y === undefined || y === "") ? "…" : (y < 0 ? `${-y} BC` : `${y}`);
const span = (a, b) => (a == null && b == null) ? "" : (a != null && b != null && a < 0 && b < 0 ? `${-a}–${-b} BC` : `${yr(a)}–${b == null ? "" : yr(b)}`);
const SRC = {pleiades: "Pleiades", ne: "Natural Earth", wd: "Wikidata", clio: "Cliopatria", imp: "import", lib: "library"};
const srcTag = (s) => `<span class="src ${esc(s)}" title="${esc(SRC[s] || s)}">${esc({pleiades: "P", ne: "NE", wd: "WD", clio: "CL", imp: "IMP"}[s] || s)}</span>`;
const store = {get(k, d) { try { return JSON.parse(localStorage.getItem("cbdb." + k)) ?? d; } catch (e) { return d; } },
               set(k, v) { try { localStorage.setItem("cbdb." + k, JSON.stringify(v)); } catch (e) { /* private window */ } }};

const S = {view: "records", kind: "places", only: null, q: "", items: [], sel: null, rec: null, stab: "names", full: false,
           ctx: {mode: "map", map: null, region: null, year: null, lang: "ro", bbox: null}, review: [], rsel: null, rfilter: "all",
           gaps: null, escAt: 0};

function toast(msg, undo) {
  const t = $("toast");
  t.innerHTML = `<span>${esc(msg)}</span>` + (undo ? ` <button type="button" id="toastUndo">Undo</button>` : "");
  t.hidden = false;
  if (undo) $("toastUndo").onclick = () => doUndo();
  clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 4200);
}
function err(e) { toast(e.message || String(e)); }

// ------------------------------------------------------------------ context: the open map, or a region and year

function ctxQuery() {
  const c = S.ctx, p = new URLSearchParams();
  if (c.bbox) p.set("bbox", c.bbox.join(","));
  if (c.year !== null && c.year !== "") p.set("year", c.year);
  p.set("lang", c.lang);
  return p;
}
function drawContext() {
  const c = S.ctx;
  $("ctxMap").classList.toggle("on", c.mode === "map"); $("ctxPick").classList.toggle("on", c.mode === "pick");
  $("ctxMap").disabled = !c.map;
  $("ctxFields").hidden = c.mode !== "pick";
  $("ctxMapLabel").textContent = c.mode === "map" && c.mapInfo ? `${c.mapInfo.title} · ${c.mapInfo.label}, ${yr(c.year)}` :
    (c.mode === "map" ? "no map open: choose a region and year" : "");
  $("lang").value = c.lang;
  document.querySelectorAll(".langname").forEach((b) => (b.textContent = c.lang));
  $("toMaker").href = c.map ? `/?open=${encodeURIComponent(c.map)}` : "/";
}
async function setContext(mode) {
  const c = S.ctx; c.mode = mode;
  if (mode === "map" && c.mapInfo) { c.bbox = c.mapInfo.bbox; c.year = c.mapInfo.year; c.region = c.mapInfo.region; }
  else { c.mode = "pick"; c.region = $("region").value || c.region; c.year = $("year").value === "" ? null : parseInt($("year").value, 10); c.bbox = null; }
  store.set("ctx", {mode, region: c.region, year: c.year, lang: c.lang});
  drawContext(); S.gaps = null; refresh();
}

// ------------------------------------------------------------------ records

async function loadList(keep) {
  const p = ctxQuery();
  if (!S.ctx.bbox && S.ctx.region) p.set("region", S.ctx.region);
  p.set("kind", S.kind); if (S.q) p.set("q", S.q); if (S.only) p.set("only", S.only);
  let r;
  try { r = await api("/api/db/search?" + p); } catch (e) { $("list").innerHTML = `<li class="empty">${esc(e.message)}</li>`; return; }
  S.items = r.items;
  $("cntRecords").textContent = r.counts.total.toLocaleString();
  $("listHint").textContent = `${r.counts.total.toLocaleString()} ${S.kind}` + (S.ctx.year !== null ? ` in ${yr(S.ctx.year)}` : "") +
    ", the best known first" + (r.counts.total > r.items.length ? ` (first ${r.items.length})` : "");
  drawList();
  drawDots();
  if (S.deep) {  // a link to one record
    const d = S.deep; S.deep = null;
    await openRecord(d.record, d.tab || undefined);
    if (d.action) sheetAction(d.action, {});
  } else if (!keep || !S.items.some((x) => x.cbid === S.sel)) { if (S.items[0]) openRecord(S.items[0].cbid); else $("sheet").innerHTML = `<p class="empty">Nothing here.</p>`; }
}
function drawList() {
  $("list").innerHTML = S.items.map((x) => `<li><button type="button" role="option" data-id="${esc(x.cbid)}" class="${x.cbid === S.sel ? "sel" : ""}">
    <span class="grow"><span class="nm${x.off_map ? " off" : ""}">${esc(x.on_map || (x.off_map ? x.title : x.name) || x.title)}${x.untranslated && x.on_map ? "?" : ""}${x.capital ? ` <span class="tag ok">capital</span>` : (x.main ? ` <span class="tag mine" title="among the main places of the map">main</span>` : "")} ${x.untranslated ? `<span class="tag warn">no ${esc(S.ctx.lang)}</span>` : ""}${x.edited ? ` <span class="tag mine">edited</span>` : ""}</span>
    <span class="sub">${x.off_map ? `<i>not on the map of ${esc(yr(S.ctx.year))}</i> · ` : ""}${esc((x.on_map || x.name) && (x.on_map || x.name) !== x.title ? x.title + " · " : "")}${x.start != null || x.end != null ? esc(span(x.start, x.end)) + (x.start_source ? " · " + esc(x.start_source) : "") : "no date"}</span></span>
    <span class="srcs">${x.sources.map(srcTag).join(" ")}</span></button></li>`).join("") || `<li class="empty">Nothing found.</li>`;
  $("list").querySelectorAll("button").forEach((b) => (b.onclick = () => openRecord(b.dataset.id)));
}
function bboxOf() {
  if (S.ctx.bbox) return S.ctx.bbox;
  const pts = S.items.filter((x) => x.lon != null);
  if (!pts.length) return null;
  return [Math.min(...pts.map((p) => p.lon)), Math.min(...pts.map((p) => p.lat)), Math.max(...pts.map((p) => p.lon)), Math.max(...pts.map((p) => p.lat))];
}
const BASE = {};
async function landOf(b) {
  const k = b.map((v) => v.toFixed(2)).join(",");
  if (!(k in BASE)) { BASE[k] = null; try { BASE[k] = (await api("/api/db/basemap?bbox=" + k)).land; drawDots(); } catch (e) { /* no packs */ } }
  return BASE[k];
}
function drawDots() {
  const box = $("dotmap"), b = bboxOf();
  $("mapTitle").textContent = S.ctx.year !== null ? `On the map in ${yr(S.ctx.year)}` : "Where they are";
  $("mapHint").textContent = S.kind === "places" ? "orange: no name in " + S.ctx.lang + " (shown in italics with “?” on maps)" : "";
  if (!b) { box.innerHTML = ""; return; }
  const W = box.clientWidth || 600, H = box.clientHeight || 500, pad = 24;
  const k = Math.cos(((b[1] + b[3]) / 2) * Math.PI / 180);
  const sx = (W - 2 * pad) / Math.max((b[2] - b[0]) * k, 1e-6), sy = (H - 2 * pad) / Math.max(b[3] - b[1], 1e-6), s = Math.min(sx, sy);
  const X = (lon) => pad + (lon - b[0]) * k * s + ((W - 2 * pad) - (b[2] - b[0]) * k * s) / 2;
  const Y = (lat) => pad + (b[3] - lat) * s + ((H - 2 * pad) - (b[3] - b[1]) * s) / 2;
  const pts = S.items.filter((x) => x.lon != null && !x.off_map).slice(0, 160);
  const land = b ? (BASE[b.map((v) => v.toFixed(2)).join(",")] ?? (landOf(b), null)) : null;
  let lines = land ? land.map((r) => `<path d="M${r.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("L")}Z" fill="#f4f1e8" stroke="#c9c2ad" stroke-width=".6"/>`).join("") : "";
  for (let g = Math.ceil(b[0] / 5) * 5; g <= b[2]; g += 5) lines += `<line x1="${X(g)}" y1="0" x2="${X(g)}" y2="${H}" stroke="#c7d3db" stroke-width=".5"/>`;
  for (let g = Math.ceil(b[1] / 5) * 5; g <= b[3]; g += 5) lines += `<line x1="0" y1="${Y(g)}" x2="${W}" y2="${Y(g)}" stroke="#c7d3db" stroke-width=".5"/>`;
  const labelled = new Set(pts.slice(0, 40).map((p) => p.cbid));
  if (S.sel) labelled.add(S.sel);
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="The records on a simple map">${lines}
    ${pts.map((p) => `<g data-id="${esc(p.cbid)}"><circle class="dot${p.untranslated ? " untr" : ""}${p.cbid === S.sel ? " sel" : ""}" cx="${X(p.lon)}" cy="${Y(p.lat)}" r="${p.cbid === S.sel ? 6 : 3.5}"/>
      ${p.cbid === S.sel ? `<circle class="ring" cx="${X(p.lon)}" cy="${Y(p.lat)}" r="14"/>` : ""}
      ${labelled.has(p.cbid) ? `<text class="lbl${p.untranslated ? " untr" : ""}" x="${X(p.lon) + 7}" y="${Y(p.lat) + 4}">${esc((p.on_map || p.name || p.title) + (p.untranslated ? "?" : ""))}</text>` : ""}</g>`).join("")}</svg>`;
  box.querySelectorAll("g[data-id]").forEach((g) => (g.onclick = () => openRecord(g.dataset.id)));
}

async function openRecord(cbid, stab) {
  S.sel = cbid; if (stab) S.stab = stab;
  drawList(); drawDots();
  const p = new URLSearchParams({id: cbid, lang: S.ctx.lang});
  if (S.ctx.year !== null) p.set("year", S.ctx.year);
  try { S.rec = await api("/api/db/record?" + p); } catch (e) { $("sheet").innerHTML = `<p class="empty">${esc(e.message)}</p>`; return; }
  if (S.rec.cbid !== cbid) S.sel = S.rec.cbid;
  if (S.rec.type !== "polity" && S.stab === "capitals") S.stab = "names";
  drawSheet();
  const li = $("list").querySelector(`button[data-id="${CSS.escape(S.sel)}"]`); if (li) li.scrollIntoView({block: "nearest"});
}

function drawSheet() {
  const r = S.rec, lang = S.ctx.lang, el = $("sheet");
  const ro = r.names.find((n) => n.lang === lang);
  const tabs = [["names", "Names"], ["when", "When"], ...(r.type === "polity" ? [["capitals", "Capitals"]] : []),
                ["sources", "Sources"], ["history", `History${r.history.filter((h) => h.id).length ? " · " + r.history.filter((h) => h.id).length : ""}`]];
  const om = r.on_map;
  el.innerHTML = `<div class="sheethead"><div class="grow"><h1>${esc(ro ? ro.toponym : r.title)}</h1>
      <div class="hint" style="margin:2px 0 0">${esc(r.title)} · ${esc({place: "place", polity: "state", water: "water", mountain: "mountain", desert: "desert"}[r.type] || r.type)} · <span class="mono">${esc(r.cbid)}</span></div></div>
      <button type="button" class="icon-btn" id="fullBtn" title="${S.full ? "Back to three columns" : "The record on the whole page"} (F)" aria-label="Expand"><i class="ico">${S.full ? "&#xe11b;" : "&#xe113;"}</i></button></div>
    <div class="srcchips">${r.sources.map((s) => `<span class="srcchip src ${esc(s.id.split(":")[0])}">${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.source)} ${esc(s.id.split(":")[1])}</a>` : esc(s.source + " " + s.id.split(":")[1])}
       ${s.refreshable ? `<button type="button" data-refresh="${esc(s.id)}" title="Ask ${esc(s.source)} for its current version (your edits stay)" aria-label="Refresh from ${esc(s.source)}"><i class="ico">&#xe145;</i></button>` : ""}</span>`).join("")}</div>
    ${om ? `<div class="onmap"><div class="hint" style="margin:0">On the map of ${esc(yr(S.ctx.year))}, in ${esc(lang)}</div>
       ${om.shown ? `<div class="big">${esc(om.name)}${om.translated ? "" : "?"}${om.capital ? ` <span class="tag ok">capital</span>` : ""}</div>` : `<div class="big">not shown</div>`}
       <div class="hint" style="margin:0">${esc(om.why)}</div></div>` : ""}
    ${r.review.length ? `<div class="note warn">This record is in the review queue: <a href="#" id="toReview">decide whether it is the same place</a>.</div>` : ""}
    <div class="stabs" role="tablist">${tabs.map(([k, l]) => `<button type="button" role="tab" class="stab${S.stab === k ? " on" : ""}" data-s="${k}">${esc(l)}</button>`).join("")}</div>
    <div id="stabBody">${({names: tabNames, when: tabWhen, capitals: tabCapitals, sources: tabSources, history: tabHistory}[S.stab] || tabNames)(r)}</div>`;
  el.querySelectorAll(".stab").forEach((b) => (b.onclick = () => { S.stab = b.dataset.s; drawSheet(); }));
  $("fullBtn").onclick = toggleFull;
  if ($("toReview")) $("toReview").onclick = (e) => { e.preventDefault(); showView("review"); };
  el.querySelectorAll("[data-refresh]").forEach((b) => (b.onclick = () => refreshRecord(b.dataset.refresh)));
  el.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => sheetAction(b.dataset.act, b.dataset)));
}
function tabNames(r) {
  const hidden = new Set(r.hidden_names.map((h) => h[1]));
  const rows = r.names.map((n) => {
    const mine = String(n.source).startsWith("your edit");
    return `<tr class="${mine ? "mine" : ""}"><td>${esc(n.lang || "—")}</td><td><b>${esc(n.toponym)}</b></td><td class="hint yrs">${esc(span(n.start, n.end) || "today")}</td>
      <td class="hint">${esc(mine ? n.source.replace("your edit: ", "you · ") : n.source)}</td>
      <td>${mine ? "" : `<button type="button" class="small ghost act" data-act="hide" data-lang="${esc(n.lang)}" data-name="${esc(n.toponym)}" title="Do not use this name on maps (with a reason)" aria-label="Hide ${esc(n.toponym)}"><i class="ico">&#xe0bb;</i></button>`}</td></tr>`;
  }).join("") + r.hidden_names.map((h) => `<tr class="hidden"><td>${esc(h[0] || "—")}</td><td>${esc(h[1])}</td><td colspan="3" class="hint">hidden by you</td></tr>`).join("");
  const gap = r.type === "place" && !r.names.some((n) => n.lang === S.ctx.lang) ?
    `<div class="note warn">No name in ${esc(S.ctx.lang)} in any source. Add one with its citation: it is never translated by machine.</div>` : "";
  return `<div class="rowactions" style="justify-content:space-between;margin:8px 0"><b>Names</b><button type="button" class="primary small" data-act="name"><i class="ico">&#xe13d;</i> Add a name <span class="kbd">N</span></button></div>
    <table class="tbl"><thead><tr><th>Lang</th><th>Name</th><th>Years</th><th>Source</th><th></th></tr></thead><tbody>${rows}</tbody></table>${gap}`;
}
function tabWhen(r) {
  const pops = r.population.slice(-6).reverse();
  return `<div class="rowactions" style="justify-content:space-between;margin:8px 0"><b>When it exists</b>
      <button type="button" class="small" data-act="dates"><i class="ico">&#xe1f9;</i> Change the years</button></div>
    <div class="kv"><div><div class="k">From</div><div class="v">${esc(r.start == null ? "—" : yr(r.start))}</div><div class="s">${esc(r.start_source || "no source")}</div></div>
      <div><div class="k">Until</div><div class="v">${esc(r.end == null ? (r.start == null ? "—" : "today") : yr(r.end))}</div><div class="s">${esc(r.end_source || "")}</div></div></div>
    ${r.start == null && r.end == null ? `<div class="note warn" style="margin-top:8px">No sourced date: the place shows only on maps of today.</div>` : ""}
    ${r.type === "place" ? `<h3 style="margin:14px 0 4px;font-size:14px">Population</h3>
      ${pops.length ? `<table class="tbl"><tbody>${pops.map((p) => `<tr><td><b>${Number(p.value).toLocaleString()}</b></td><td class="hint">${esc(p.when ?? "undated")}</td><td class="hint" style="word-break:break-all">${esc(p.source)}</td></tr>`).join("")}</tbody></table>` : `<p class="hint">No count with a source.</p>`}
      <p class="hint">Rank on maps also uses Wikipedia articles (${r.sitelinks}) and Pleiades connections (${r.connections}).</p>` : ""}
    ${r.capital_of.length ? `<h3 style="margin:14px 0 4px;font-size:14px">Capital of</h3><table class="tbl"><tbody>${r.capital_of.map((c) => `<tr><td>${esc(c.of)}</td><td class="hint">${esc(span(c.start, c.end))}</td><td class="hint">${esc(c.source)}</td></tr>`).join("")}</tbody></table>` : ""}`;
}
function tabCapitals(r) {
  return `<div class="rowactions" style="justify-content:space-between;margin:8px 0"><b>Capitals</b>
      <button type="button" class="primary small" data-act="capital"><i class="ico">&#xe13d;</i> Add a capital</button></div>
    ${r.capitals.length ? `<table class="tbl"><thead><tr><th>Capital</th><th>Years</th><th>Source</th><th></th></tr></thead><tbody>${r.capitals.map((c) => `<tr class="${c.kind === "edit" ? "mine" : ""}">
      <td>${c.cbid ? `<a href="#" data-open="${esc(c.cbid)}">${esc(c.title)}</a>` : esc(c.title)}</td><td class="hint yrs">${esc(span(c.start, c.end))}</td>
      <td class="hint">${c.kind === "config" ? `<span class="tag warn">config, unverified</span> ` : ""}${esc(c.source || "")}</td>
      <td>${c.kind === "config" && c.capital ? `<button type="button" class="small" data-act="capital" data-capital="${esc(c.capital)}" data-title="${esc(c.title)}" data-start="${c.start ?? ""}" data-end="${c.end ?? ""}">Verify with a citation</button>` : ""}
      ${c.kind === "source" ? `<button type="button" class="small ghost act" data-act="hidecap" data-capital="${esc(c.capital)}" data-start="${c.start ?? ""}" data-end="${c.end ?? ""}" aria-label="Hide"><i class="ico">&#xe0bb;</i></button>` : ""}</td></tr>`).join("")}</tbody></table>`
      : `<div class="note warn">No capital from a source. Wikidata's capitals are used only when they carry a reference.</div>`}
    <p class="hint">Years: ${esc(span(r.start, r.end))} (${esc(r.start_source || "")}).</p>`;
}
function tabSources(r) {
  return `<table class="tbl"><thead><tr><th>Source</th><th>Title there</th><th>Point</th><th>Years</th><th>Asked</th><th></th></tr></thead><tbody>
    ${r.sources.map((s) => `<tr><td>${srcTag(s.id.split(":")[0])} <span class="mono">${esc(s.id)}</span></td><td>${esc(s.title || "")}</td>
      <td class="mono">${s.point ? esc(s.point.map((v) => v.toFixed(3)).join(", ")) : "—"}</td><td class="hint">${esc(span(...s.years) || "—")}</td>
      <td class="hint">${esc(s.retrieved || "")}</td><td>${s.refreshable ? `<button type="button" class="small" data-refresh="${esc(s.id)}"><i class="ico">&#xe145;</i> Refresh</button>` : ""}</td></tr>`).join("")}</tbody></table>
    <h3 style="margin:14px 0 4px;font-size:14px">Links</h3><div class="pillrow">${r.links.map((l) => `<span class="tag ${l.startsWith("geonames") && r.links.filter((x) => x.startsWith("geonames")).length > 1 ? "bad" : ""} mono">${esc(l)}</span>`).join("")}</div>
    <div class="rowactions" style="margin-top:10px"><button type="button" class="small" data-act="point"><i class="ico">&#xe111;</i> Move the point</button>
      <button type="button" class="small" data-act="same"><i class="ico">&#xe0e4;</i> The same place as…</button></div>`;
}
function tabHistory(r) {
  return `<ul class="hist">${r.history.slice().reverse().map((h) => `<li class="${h.in_force && !h.undone ? "" : "off"}">
    <span class="when">${esc((h.at || "").replace("T", " "))}</span><span class="grow" style="flex:1">${esc(h.what)}<br><span class="hint">${h.id ? "you" : "source"}${h.cite ? " · " + esc(h.cite) : ""}${h.undone ? " · undone" : (!h.in_force ? " · set aside" : "")}</span></span>
    ${h.id && h.op !== "revert" && h.in_force && !h.undone ? `<button type="button" class="small" data-act="revert" data-to="${h.id}" title="Set aside every later change of this record">Back to this version</button>` : ""}</li>`).join("")}</ul>
    ${r.history.some((h) => h.id && h.in_force && h.op !== "revert") ? `<div class="rowactions" style="margin-top:8px"><button type="button" class="small" data-act="revert" data-to="">Back to the sources' version</button></div>` : ""}`;
}
function toggleFull() { S.full = !S.full; $("vRecords").classList.toggle("full", S.full); drawSheet(); }

async function refreshRecord(id) {
  toast(`Asking ${SRC[id.split(":")[0]]} for ${id}…`);
  try {
    const r = await api("/api/db/refresh", {source: id});
    const ch = r.changed && r.changed[id];
    toast(ch && ch.length ? `${id}: ${ch.join("; ")}` : `${id}: no change at the source`);
    openRecord(S.sel); loadCounts();
  } catch (e) { err(e); }
}

function sheetAction(act, d) {
  const r = S.rec;
  if (act === "name") return openEdit({title: `Add a name for ${r.title}`, op: "name.add", fields: "name", record: r.cbid});
  if (act === "hide") return openEdit({title: `Do not use “${d.name}” on maps`, op: "name.hide", record: r.cbid, data: {lang: d.lang, toponym: d.name},
                                       fields: "none", note: "The source keeps the name; your maps will not use it. Give the reason as the citation."});
  if (act === "dates") return openEdit({title: `The years of ${r.title}`, op: "dates", fields: "dates", record: r.cbid, data: {start: r.start, end: r.end}});
  if (act === "point") return openEdit({title: `Where ${r.title} is`, op: "field.set", fields: "point", record: r.cbid, data: {point: r.point}});
  if (act === "capital") return openEdit({title: `A capital of ${r.title}`, op: "capital.add", fields: "capital", record: r.cbid,
                                          data: {capital: d.capital || null, title: d.title || "", start: d.start === undefined || d.start === "" ? r.start : +d.start, end: d.end === undefined || d.end === "" ? r.end : +d.end}});
  if (act === "hidecap") return openEdit({title: "Do not use this capital", op: "capital.hide", fields: "none", record: r.cbid,
                                          data: {capital: d.capital, start: d.start === "" ? null : +d.start, end: d.end === "" ? null : +d.end}});
  if (act === "same") return openEdit({title: `${r.title}: the same place as…`, op: "match.same", fields: "same", record: r.cbid});
  if (act === "revert") return revertTo(r.cbid, d.to);
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-open]"); if (a) { e.preventDefault(); showView("records"); openRecord(a.dataset.open); }
});

async function revertTo(cbid, to) {
  try {
    const r = await api("/api/db/revert", {id: cbid, to: to === "" ? null : +to});
    toast(r.what, true); setCan(r.can); openRecord(S.sel); loadList(true);
  } catch (e) { err(e); }
}

// ------------------------------------------------------------------ the edit dialog (a citation is required)

let E = null;
function recentCites() { return store.get("cites", []); }
function rememberCite(c) { const l = [c, ...recentCites().filter((x) => x !== c)].slice(0, 6); store.set("cites", l); }
function yearInput(id, label, v) {
  return `<label>${label} <span class="opt">(negative = BC; empty: not known)</span><input id="${id}" type="number" step="1" value="${v ?? ""}"></label>`;
}
function openEdit(o) {
  E = o; const d = o.data || {};
  $("editTitle").textContent = o.title;
  const langs = ["ro", "en", "la", "grc", "de", "fr", "tr", "ar", "fa", "zh", ""];
  const f = {
    name: `<div class="grid3"><label>Language <select id="eLang">${langs.map((l) => `<option value="${l}" ${l === S.ctx.lang ? "selected" : ""}>${l || "— (none)"}</option>`).join("")}</select></label>
      <label class="span2">Name <input id="eName" autocomplete="off" value="${esc(d.toponym || "")}"></label></div>
      <div class="grid2">${yearInput("eStart", "Used from", d.start)}${yearInput("eEnd", "Used until", d.end)}</div>`,
    dates: `<div class="grid2">${yearInput("eStart", "From", d.start)}${yearInput("eEnd", "Until", d.end)}</div>`,
    point: `<div class="grid2"><label>Longitude <input id="eLon" type="number" step="0.0001" value="${d.point ? d.point[0] : ""}"></label>
      <label>Latitude <input id="eLat" type="number" step="0.0001" value="${d.point ? d.point[1] : ""}"></label></div>`,
    capital: `<label>Capital <input id="eCapQ" autocomplete="off" placeholder="a town's name" value="${esc(d.title || "")}"></label><ul class="picklist" id="eCapList"></ul>
      <div class="grid2">${yearInput("eStart", "Capital from", d.start)}${yearInput("eEnd", "Capital until", d.end)}</div>`,
    same: `<label>The other record <input id="eCapQ" autocomplete="off" placeholder="a name or an id (pleiades:…, Q…)"></label><ul class="picklist" id="eCapList"></ul>`,
    none: o.note ? `<p class="hint">${esc(o.note)}</p>` : "",
  }[o.fields] || "";
  $("editFields").innerHTML = f;
  $("cite").value = ""; $("editPreview").innerHTML = "";
  $("recentCites").innerHTML = recentCites().map((c, i) => `<button type="button" class="chip" data-i="${i}" title="${esc(c)}">${esc(c.length > 48 ? c.slice(0, 46) + "…" : c)}</button>`).join("");
  $("recentCites").querySelectorAll("button").forEach((b) => (b.onclick = () => { $("cite").value = recentCites()[+b.dataset.i]; check(); }));
  if (o.fields === "capital" || o.fields === "same") setupPick(o, d);
  $("editDialog").hidden = false;
  (document.querySelector("#editFields input") || $("cite")).focus();
  $("editForm").oninput = check; check();
}
function setupPick(o, d) {
  E.pick = d.capital ? {key: d.capital, title: d.title} : null;
  const q = $("eCapQ"), list = $("eCapList");
  const near = S.rec && S.rec.point ? S.rec.point.join(",") : "";
  const run = async () => {
    if (!q.value.trim()) { list.innerHTML = ""; return; }
    let r; try { r = await api(`/api/db/places?q=${encodeURIComponent(q.value.trim())}&near=${near}`); } catch (e) { return; }
    list.innerHTML = r.items.filter((x) => x.cbid !== (S.rec && S.rec.cbid)).map((x) => `<li><button type="button" data-key="${esc(x.key)}" data-title="${esc(x.title)}" class="${E.pick && E.pick.key === x.key ? "on" : ""}">${esc(x.title)} <span class="hint mono">${esc(x.key)}${x.lon != null ? ` · ${x.lat.toFixed(2)}, ${x.lon.toFixed(2)}` : ""}</span></button></li>`).join("") || `<li class="hint" style="padding:6px">Nothing by that name.</li>`;
    list.querySelectorAll("button").forEach((b) => (b.onclick = () => { E.pick = {key: b.dataset.key, title: b.dataset.title}; q.value = b.dataset.title; list.innerHTML = ""; check(); }));
  };
  let t; q.oninput = () => { E.pick = null; clearTimeout(t); t = setTimeout(run, 180); check(); };
}
const num = (id) => { const v = $(id) && $(id).value; return v === "" || v == null ? null : parseInt(v, 10); };
function payload() {
  const o = E;
  if (o.op === "name.add") return [{op: "name.add", data: {lang: $("eLang").value, toponym: $("eName").value.trim(), start: num("eStart"), end: num("eEnd")}}];
  if (o.op === "dates") {  // only what changed; from a gap's row, the row's value even when it is the same (verified)
    const base = o.data._orig ? {start: o.data._orig[0], end: o.data._orig[1]} : o.data, out = [];
    if (num("eStart") !== base.start || (o.data._orig && o.data.start !== o.data._orig[0])) out.push({op: "field.set", data: {field: "start", value: num("eStart")}});
    if (num("eEnd") !== base.end || (o.data._orig && o.data.end !== o.data._orig[1])) out.push({op: "field.set", data: {field: "end", value: num("eEnd")}});
    if (!out.length && o.data._orig) out.push({op: "field.set", data: {field: "start", value: num("eStart")}});
    return out;
  }
  if (o.op === "field.set") return [{op: "field.set", data: {field: "point", value: [parseFloat($("eLon").value), parseFloat($("eLat").value)]}}];
  if (o.op === "capital.add") return E.pick ? [{op: "capital.add", data: {capital: E.pick.key, start: num("eStart"), end: num("eEnd")}}] : [];
  if (o.op === "match.same") return E.pick ? [{op: "match.same", data: {other: E.pick.key}}] : [];
  return [{op: o.op, data: o.data}];
}
function check() {
  const p = payload(), cite = $("cite").value.trim();
  const ok = p.length && p.every((x) => x.op !== "name.add" || x.data.toponym) && (!E || E.op !== "field.set" || p[0].data.value.every((v) => !isNaN(v)));
  $("editSave").disabled = !(ok && cite);
  $("editSave").textContent = !ok ? "Save" : (cite ? "Save" : "Save (the citation is missing)");
  if (E && E.op === "name.add" && p[0].data.toponym && S.ctx.year !== null) {
    const y = S.ctx.year, d = p[0].data, inside = (d.start == null || d.start <= y) && (d.end == null || y <= d.end);
    $("editPreview").innerHTML = `On the map of ${esc(yr(y))} in ${esc(d.lang || "—")}: ${inside && d.lang === S.ctx.lang ? `<b>${esc(d.toponym)}</b> (your name wins over the sources' names)` : `no change (the name is for ${esc(span(d.start, d.end) || "any year")} in ${esc(d.lang || "no language")})`}`;
  } else if (E && E.op === "capital.add" && E.pick) {
    $("editPreview").innerHTML = `${esc(E.pick.title)} becomes a capital of ${esc(S.rec.title)} ${esc(span(num("eStart"), num("eEnd")))}: marked as a capital on maps of those years.`;
  } else $("editPreview").innerHTML = "";
}
async function saveEdit(e) {
  if (e) e.preventDefault();
  if ($("editSave").disabled) { $("cite").focus(); return; }
  const cite = $("cite").value.trim(), ops = payload();
  try {
    let last;
    for (const x of ops) last = await api("/api/db/edit", {id: E.record, op: x.op, data: x.data, cite});
    rememberCite(cite); closeDialogs();
    if (last) { toast(`Saved: ${last.what}`, true); setCan(last.can); }
    await openRecord(S.sel); loadList(true); loadCounts();
  } catch (e2) { err(e2); }
}
$("editForm").addEventListener("submit", saveEdit);
function closeDialogs() { document.querySelectorAll(".modal-overlay").forEach((m) => (m.hidden = true)); E = null; }
document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = closeDialogs));
document.querySelectorAll(".modal-overlay").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m) closeDialogs(); }));

// ------------------------------------------------------------------ undo / redo

function setCan(c) {
  if (!c) return;
  $("undo").disabled = !c.undo; $("redo").disabled = !c.redo;
  $("saved").textContent = `${c.edits} edit${c.edits === 1 ? "" : "s"} of yours · overlay.json`;
  $("saved").className = "status-chip" + (c.edits ? " ok" : "");
}
async function doUndo() { try { const r = await api("/api/db/undo", {}); setCan(r.can); toast(r.edit ? `Undone: ${r.what}` : "Nothing to undo"); afterChange(); } catch (e) { err(e); } }
async function doRedo() { try { const r = await api("/api/db/redo", {}); setCan(r.can); toast(r.edit ? `Redone: ${r.what}` : "Nothing to redo"); afterChange(); } catch (e) { err(e); } }
function afterChange() {
  if (S.view === "records" && S.sel) { openRecord(S.sel); loadList(true); }
  if (S.view === "review") loadReview(true);
  if (S.view === "gaps") { S.gaps = null; loadGaps(); }
  loadCounts();
}
$("undo").onclick = doUndo; $("redo").onclick = doRedo;

// ------------------------------------------------------------------ review

async function loadReview(keep) {
  let r; try { r = await api("/api/db/review"); } catch (e) { $("compare").innerHTML = `<p class="empty">${esc(e.message)}</p>`; return; }
  S.review = r.items; $("cntReview").textContent = r.total || "";
  const f = S.rfilter, items = S.review.filter((q) => f === "all" || (f === "multi" && q.candidates.length > 1) ||
    (f === "far" && q.km > 3) || (f === "import" && q.kind === "import"));
  $("queue").innerHTML = items.slice(0, 300).map((q) => `<li><button type="button" data-k="${esc(q.key)}" class="${q.key === S.rsel ? "sel" : ""}">
      <span class="grow"><span class="sub">${esc(q.kind === "import" ? "your import" : q.reason)}</span><span class="nm">${esc((q.titles || {})[q.record] || q.record)}</span>
      <span class="sub">~ ${esc(q.candidates.map((c) => (q.titles || {})[c] || c).join(", "))}</span></span>${q.km != null ? `<span class="hint">${q.km} km</span>` : ""}</button></li>`).join("") ||
    `<li class="empty">Nothing to review.</li>`;
  $("queue").querySelectorAll("button").forEach((b) => (b.onclick = () => openReview(b.dataset.k)));
  if (!keep || !items.some((q) => q.key === S.rsel)) { if (items[0]) openReview(items[0].key); else $("compare").innerHTML = `<p class="empty">Nothing to review: every match is decided.</p>`; }
  else openReview(S.rsel);
}
async function openReview(key) {
  S.rsel = key;
  $("queue").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.k === key));
  let it; try { it = await api("/api/db/review/item?key=" + encodeURIComponent(key)); } catch (e) { loadReview(); return; }
  S.ritem = it;
  const card = (c, i, best) => `<div class="cand${best ? " best" : ""}"><div class="rowactions">${srcTag(c.id.split(":")[0])} <span class="mono">${esc(c.id)}</span>${c.km != null ? `<span class="km">${c.km} km</span>` : ""}</div>
      <h3>${esc(c.title || c.id)}</h3><div class="hint" style="margin:0">${esc(span(...c.years) || "no years (today)")}${c.point ? ` · ${c.point[1].toFixed(3)} N ${c.point[0].toFixed(3)} E` : ""}</div>
      <div class="hint" style="margin:0">${esc(c.types.join(", "))}${c.names.length ? " · names: " + esc(c.names.join(", ")) : ""}</div>
      ${c.with.length ? `<div class="hint" style="margin:0">already one place with ${esc(c.with.join(", "))}</div>` : ""}
      ${c.cite ? `<div class="hint" style="margin:0">citation: ${esc(c.cite)}</div>` : ""}</div>`;
  const pts = [it.a, ...it.b].filter((c) => c.point);
  let svg = "";
  if (pts.length) {
    const xs = pts.map((p) => p.point[0]), ys = pts.map((p) => p.point[1]);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const k = Math.cos(cy * Math.PI / 180);
    const sc = Math.min(560 / Math.max((Math.max(...xs) - Math.min(...xs)) * k, 0.01), 170 / Math.max(Math.max(...ys) - Math.min(...ys), 0.01));
    const X = (x) => 400 + (x - cx) * k * sc, Y = (y) => 140 - (y - cy) * sc;
    const col = ["#23784a", "#0070eb", "#6e6e73", "#9a5a08"];
    const km = it.b.filter((c) => c.km != null).map((c) => c.km);
    svg = `<svg viewBox="0 0 800 260" preserveAspectRatio="xMidYMid meet" role="img" aria-label="The records' points"><rect width="800" height="260" fill="#eef2f4"/>
      <text x="12" y="248" font-size="12" fill="#6e6e73">${km.length ? "distances: " + km.map((v) => v + " km").join(", ") : ""}</text>
      ${it.b.filter((c) => c.point && it.a.point).map((c) => `<line x1="${X(it.a.point[0])}" y1="${Y(it.a.point[1])}" x2="${X(c.point[0])}" y2="${Y(c.point[1])}" stroke="#9aa3aa" stroke-dasharray="4 4"/>`).join("")}
      ${[it.a, ...it.b].map((c, i) => c.point ? `<circle cx="${X(c.point[0])}" cy="${Y(c.point[1])}" r="8" fill="${col[i % 4]}" stroke="#fff" stroke-width="3"/>
        <text x="${X(c.point[0])}" y="${Y(c.point[1]) - 14}" text-anchor="middle" font-size="13" fill="${col[i % 4]}" style="paint-order:stroke;stroke:#eef2f4;stroke-width:3px">${esc((i ? i + " · " : "") + (c.title || c.id))}</text>` : "").join("")}</svg>`;
  }
  const imp = it.kind === "import";
  $("compare").innerHTML = `<div class="panelhead"><h2 style="margin:0">${esc(imp ? `Your import: ${it.a.title}` : `${it.a.title}: which place is it?`)}</h2>
      <span class="spacer"></span><span class="hint">${it.position} of ${it.total} · ${esc(it.reason)}</span></div>
    <div class="cards">${card(it.a, 0, false)}${it.b.map((c, i) => card(c, i + 1, i === 0)).join("")}</div>
    <div class="cmpmap">${svg}</div>
    <div class="decide">${it.b.map((c, i) => `<button type="button" class="${i ? "" : "primary"}" data-d="same" data-o="${esc(c.id)}"><span class="keyb">${i + 1}</span> The same place as ${esc(c.title || c.id)}</button>`).join("")}
      ${imp ? `<button type="button" data-d="new"><span class="keyb">A</span> A new place</button><button type="button" data-d="reject"><span class="keyb">R</span> Refuse</button>`
            : `<button type="button" data-d="different"><span class="keyb">D</span> Different places</button>`}
      <button type="button" class="ghost" data-d="skip"><span class="keyb">S</span> Skip for now</button>
      <span class="hint" style="flex:1 1 200px">Kept in your edits: the next build keeps your decision, and you can undo it.</span></div>`;
  $("compare").querySelectorAll("[data-d]").forEach((b) => (b.onclick = () => decide(b.dataset.d, b.dataset.o)));
}
async function decide(d, other) {
  const it = S.ritem; if (!it) return;
  if (d === "skip") return moveReview(1);
  try {
    const r = await api("/api/db/decide", {key: it.key, decision: d, other: other || null,
                                           cite: d === "same" ? `the same place: ${it.a.id} and ${other}, checked in the database editor` : ""});
    toast(r.what || "Decided", true); setCan(r.can);
    const i = S.review.findIndex((q) => q.key === it.key);
    S.rsel = (S.review[i + 1] || {}).key; loadReview(true); loadCounts();
  } catch (e) { err(e); }
}
function moveReview(step) {
  const keys = [...$("queue").querySelectorAll("button")].map((b) => b.dataset.k);
  const i = keys.indexOf(S.rsel); const k = keys[Math.min(Math.max(i + step, 0), keys.length - 1)];
  if (k) openReview(k);
}

// ------------------------------------------------------------------ gaps

async function loadGaps() {
  const v = $("vGaps");
  if (!S.gaps) {
    v.innerHTML = `<p class="empty is-loading">Looking at what the map of ${esc(yr(S.ctx.year))} would show…</p>`;
    const p = new URLSearchParams({lang: S.ctx.lang});
    if (S.ctx.mode === "map" && S.ctx.map) p.set("map", S.ctx.map); else { if (S.ctx.region) p.set("region", S.ctx.region); }
    if (S.ctx.year !== null) p.set("year", S.ctx.year);
    if (!p.get("map") && !p.get("region")) { v.innerHTML = `<p class="empty">Open a map in the map maker, or choose a region and year above.</p>`; return; }
    try { S.gaps = await api("/api/db/gaps?" + p); } catch (e) { v.innerHTML = `<p class="empty">${esc(e.message)}</p>`; return; }
  }
  const g = S.gaps, c = g.counts, cc = c.config;
  $("cntGaps").textContent = (c.capitals || 0) + (c.untranslated || 0) || "";
  const cfg = g.config.filter((r) => r.status !== "confirmed");
  v.innerHTML = `<div><h1 style="margin:0;font-size:22px">What is missing for ${esc(g.map ? "your map: " : "")}${esc(g.region)}, ${esc(yr(g.year))}</h1>
      <p class="hint">Only what the map would show. Each row is fixed here, with a citation; nothing is filled in by itself.</p></div>
    <div class="gapcards">
      <a class="gapcard" href="#gCap"><div class="n">${c.capitals}</div><div class="hint">states without a sourced capital</div></a>
      <a class="gapcard" href="#gUntr"><div class="n">${c.untranslated}</div><div class="hint">towns with no name in ${esc(g.lang)} (of the ${150} best known)</div></a>
      <a class="gapcard" href="#gUndated"><div class="n">${c.undated}</div><div class="hint">well-known towns with no sourced date</div></a>
      <button type="button" class="gapcard" id="gToReview"><div class="n">${c.review}</div><div class="hint">matches to review here</div></button>
      <a class="gapcard warn" href="#gCfg"><div class="n">${cc.unverified + cc.conflict}</div><div class="hint">rows of your config tables not verified (${cc.confirmed} confirmed${cc.conflict ? `, ${cc.conflict} in conflict` : ""})</div></a></div>
    <div class="gapgrid">
      <section class="card" id="gCap"><h2>States without a sourced capital in ${esc(yr(g.year))}</h2>
        ${g.capitals.map((x) => `<div class="gaprow"><div class="grow"><b>${esc(x.state)}</b><div class="sub">${esc(x.why)}${x.config ? " · config/capitals.yaml has one (unverified)" : ""}</div></div>
          ${x.cbid ? `<button type="button" class="${x.config ? "" : "primary"} small" data-cap="${esc(x.cbid)}">${x.config ? "See and verify" : "Add the capital"}</button>` : ""}</div>`).join("") || `<p class="hint">Every state has one.</p>`}</section>
      <section class="card" id="gCfg"><h2>Your config tables</h2>
        ${cfg.slice(0, 80).map((r, i) => `<div class="gaprow"><span class="tag ${r.status === "conflict" ? "bad" : "warn"}">${esc(r.table)}</span><div class="grow"><b>${esc(r.row)}</b>
          <div class="sub">${esc(r.cites ? "cites " + r.cites : "no citation")}${r.evidence ? " · " + esc(Array.isArray(r.evidence) ? r.evidence.join("; ") : r.evidence) : ""}</div></div>
          ${r.cbid && r.fix && (r.fix.op !== "capital.add" || r.fix.data.capital) ? `<button type="button" class="primary small" data-fix="${i}">Add a citation</button>` : ""}</div>`).join("") || `<p class="hint">Nothing to verify.</p>`}
        <p class="hint">A citation added here puts the row in your edits (with its source) and marks it verified.</p></section>
      <section class="card" id="gUntr"><h2>No name in ${esc(g.lang)}</h2><div class="pillrow">${g.untranslated.slice(0, 80).map((x) => `<button type="button" class="chip" data-name="${esc(x.cbid)}">${esc(x.on_map || x.title)} <i class="ico">&#xe13d;</i></button>`).join("") || `<span class="hint">None.</span>`}</div></section>
      <section class="card" id="gUndated"><h2>Well-known towns with no sourced date <span class="hint">(they only show on maps of today)</span></h2>
        <div class="pillrow">${g.undated.slice(0, 80).map((x) => `<button type="button" class="chip" data-date="${esc(x.cbid)}">${esc(x.title)} <i class="ico">&#xe13d;</i></button>`).join("")}</div></section>
    </div>`;
  v.querySelectorAll("[data-cap]").forEach((b) => (b.onclick = async () => { showView("records"); await openRecord(b.dataset.cap, "capitals"); }));
  v.querySelectorAll("[data-fix]").forEach((b) => (b.onclick = async () => {
    const r = cfg[+b.dataset.fix]; showView("records"); await openRecord(r.cbid, r.fix.op === "capital.add" ? "capitals" : (r.fix.op === "name.add" ? "names" : "when"));
    const d = r.fix.data;
    if (r.fix.op === "name.add") openEdit({title: `Verify a name of ${S.rec.title} (${r.table})`, op: "name.add", fields: "name", record: S.rec.cbid, data: d});
    else if (r.fix.op === "field.set") openEdit({title: `Verify the years of ${S.rec.title} (${r.table})`, op: "dates", fields: "dates", record: S.rec.cbid,
                                                 data: {start: d.field === "start" ? d.value : S.rec.start, end: d.field === "end" ? d.value : S.rec.end, _orig: [S.rec.start, S.rec.end]}});
    else openEdit({title: `Verify a capital of ${S.rec.title} (${r.table})`, op: "capital.add", fields: "capital", record: S.rec.cbid, data: {capital: d.capital, title: r.row.split(": ")[1].split(" (")[0], start: d.start, end: d.end}});
    if (r.cites) $("cite").placeholder = `the row cites: ${r.cites}`;
    if (r.fix.op === "name.add") { $("eLang").value = d.lang; }
    check();
  }));
  v.querySelectorAll("[data-name]").forEach((b) => (b.onclick = async () => { showView("records"); await openRecord(b.dataset.name, "names"); sheetAction("name", {}); }));
  v.querySelectorAll("[data-date]").forEach((b) => (b.onclick = async () => { showView("records"); await openRecord(b.dataset.date, "when"); sheetAction("dates", {}); }));
  if ($("gToReview")) $("gToReview").onclick = () => showView("review");
}

// ------------------------------------------------------------------ sources, imports, exports

async function loadSources() {
  const v = $("vSources");
  let s; try { s = await api("/api/db/sources"); } catch (e) { v.innerHTML = `<p class="empty">${esc(e.message)}</p>`; return; }
  const row = (key, name, licence, version, refresh) => `<tr><td><b>${esc(name)}</b></td><td>${(s.counts[key] || 0).toLocaleString()}</td><td class="hint">${esc(version)}</td>
      <td class="hint">${esc(licence)}</td><td>${refresh ? `<button type="button" class="small" data-src="${esc(refresh)}"><i class="ico">&#xe145;</i> ${refresh.startsWith("wikidata") ? "Ask again" : "Import again"}</button>` : ""}</td></tr>`;
  const wd = Object.entries(s.datasets).filter(([f]) => f.startsWith("wikidata-"));
  v.innerHTML = `<section class="card"><div class="panelhead"><h2 style="margin:0">Sources</h2><span class="hint">built ${esc(s.built.built || "")} · ${esc(s.where)}</span></div>
    <table class="tbl"><thead><tr><th>Source</th><th>Records</th><th>Version</th><th>Licence</th><th></th></tr></thead><tbody>
      ${row("pleiades", "Pleiades", "CC BY 3.0", s.versions.pleiades, "pleiades")}
      ${row("ne", "Natural Earth", "public domain", s.versions.ne, "natural_earth")}
      ${row("clio", "Cliopatria (Seshat)", "CC BY 4.0", s.versions.clio, "cliopatria")}
      ${row("wd", "Wikidata (referenced statements only)", "CC0", wd.map(([f, m]) => `${m.region} ${m.built}` + (m.dropped ? `, ${m.dropped} unreferenced left out` : "")).join(" · ") || "not asked yet", "wikidata")}
      ${wd.map(([f, m]) => `<tr><td style="padding-left:24px">${esc(m.region)}</td><td></td><td class="hint">${esc(m.built)} · discovery: ${esc(m.discovery || "")}</td><td></td>
        <td><button type="button" class="small" data-src="${esc(f.replace(".lpf.json", ""))}"><i class="ico">&#xe145;</i> Ask again</button></td></tr>`).join("")}
      <tr><td><b>Your edits</b></td><td>${s.edits}</td><td class="hint">overlay.json · kept through every refresh</td><td></td><td></td></tr>
      ${s.counts.imp ? `<tr><td><b>Your imports (accepted)</b></td><td>${s.counts.imp}</td><td></td><td></td><td></td></tr>` : ""}
    </tbody></table><p class="hint">Pleiades, Natural Earth and Cliopatria are imported again from their pinned files: get newer files with <code>carto fetch</code> first.</p></section>
  <div class="gapgrid">
    <section class="card"><h2>Import a CSV or GeoJSON</h2>
      <p class="hint">Every row needs a name, a place (lon / lat, or a GeoJSON point) and a citation (a column, or one for the whole file). The rows wait in “To review”: nothing enters the database before you accept it.</p>
      <form id="impForm" class="stack">
        <label>File <input type="file" id="impFile" accept=".csv,.tsv,.txt,.geojson,.json"></label>
        <div class="grid2"><label>Name of the import <input id="impName" placeholder="e.g. medieval-towns"></label>
          <label>Language of the names <select id="impLang"><option value="">— none</option><option>ro</option><option>en</option><option>la</option><option>grc</option></select></label></div>
        <label>Citation for every row <span class="opt">unless the file has a citation column</span><input id="impCite" placeholder="author, title, page — or a link"></label>
        <div class="rowactions"><button type="submit" class="primary"><i class="ico">&#xe0c5;</i> Import to review</button><span id="impOut" class="hint"></span></div>
      </form>
      ${s.pending.length ? `<p class="hint">Waiting: ${s.pending.map((p) => `${esc(p.name)} (${p.count})`).join(", ")}</p>` : ""}</section>
    <section class="card"><h2>Export</h2>
      <p class="hint">The records with your edits applied, each with its sources' ids.</p>
      <div class="grid2"><label>Format <select id="expFmt"><option value="lpf">Linked Places (LPF)</option><option value="geojson">GeoJSON</option><option value="csv">CSV</option></select></label>
        <label>What <select id="expKind"><option value="places">Places</option><option value="states">States</option><option value="all">Everything</option></select></label></div>
      <label class="check"><input type="checkbox" id="expArea" checked> only ${esc(S.ctx.mapInfo && S.ctx.mode === "map" ? S.ctx.mapInfo.label : (S.ctx.region || "the area"))}</label>
      <div class="rowactions" style="margin-top:8px"><a class="btnlink tonal" id="expGo" href="#" download><i class="ico">&#xe0c8;</i> Export</a></div></section>
  </div>`;
  v.querySelectorAll("[data-src]").forEach((b) => (b.onclick = async () => {
    b.classList.add("is-loading"); toast(`Asking ${b.dataset.src} again… (Wikidata allows about one question a minute just now)`);
    try { const r = await api("/api/db/refresh", {source: b.dataset.src}); const n = r.changed ? Object.keys(r.changed).length : null;
          toast(n === null ? "Imported again; your edits stay" : `${n} records changed; your edits stay`); loadSources(); loadCounts(); }
    catch (e) { err(e); } finally { b.classList.remove("is-loading"); }
  }));
  const exp = () => { const p = new URLSearchParams({format: $("expFmt").value, kind: $("expKind").value});
    if ($("expArea").checked) { if (S.ctx.bbox) p.set("bbox", S.ctx.bbox.join(",")); else if (S.ctx.region) p.set("region", S.ctx.region); }
    $("expGo").href = MOUNT + "/api/db/export?" + p; };
  ["expFmt", "expKind", "expArea"].forEach((id) => ($(id).onchange = exp)); exp();
  $("impForm").onsubmit = async (e) => {
    e.preventDefault();
    const f = $("impFile").files[0]; if (!f) { $("impOut").textContent = "Choose a file."; return; }
    const text = await f.text();
    try {
      const r = await api("/api/db/import", {text, format: /\.(geo)?json$/i.test(f.name) ? "geojson" : "csv",
        name: $("impName").value || f.name.replace(/\.[^.]+$/, ""), cite: $("impCite").value, lang: $("impLang").value});
      $("impOut").textContent = `${r.waiting} rows wait in “To review”` + (r.problems.length ? `; ${r.problems.length} left out (${r.problems.slice(0, 3).join("; ")})` : "");
      loadCounts();
    } catch (e2) { $("impOut").textContent = e2.message; }
  };
}

// ------------------------------------------------------------------ views, keys, start

function showView(v) {
  S.view = v;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.dataset.view === v));
  for (const [k, id] of [["records", "vRecords"], ["review", "vReview"], ["gaps", "vGaps"], ["sources", "vSources"]]) $(id).hidden = k !== v;
  store.set("view", v);
  if (v === "review") loadReview(true);
  if (v === "gaps") loadGaps();
  if (v === "sources") loadSources();
  if (v === "records" && !S.items.length) loadList();
}
async function loadCounts() {
  try { const r = await api("/api/db/review"); $("cntReview").textContent = r.total || ""; } catch (e) { /* not built */ }
  try { setCan(await api("/api/db/can")); } catch (e) { /* */ }
}
function refresh() { S.items = []; if (S.view === "records") loadList(); else showView(S.view); }

document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => showView(t.dataset.view)));
$("kinds").querySelectorAll("button").forEach((b) => (b.onclick = () => { S.kind = b.dataset.kind; $("kinds").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); loadList(); }));
$("onlys").querySelectorAll("button").forEach((b) => (b.onclick = () => { S.only = S.only === b.dataset.only ? null : b.dataset.only; $("onlys").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x.dataset.only === S.only)); loadList(); }));
$("rkinds").querySelectorAll("button").forEach((b) => (b.onclick = () => { S.rfilter = b.dataset.r; $("rkinds").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); loadReview(); }));
let qT; $("q").oninput = () => { clearTimeout(qT); qT = setTimeout(() => { S.q = $("q").value.trim(); loadList(); }, 220); };
$("ctxMap").onclick = () => setContext("map");
$("ctxPick").onclick = () => setContext("pick");
$("region").onchange = () => setContext("pick");
$("year").onchange = () => setContext("pick");
$("lang").onchange = () => { S.ctx.lang = $("lang").value; store.set("lang", S.ctx.lang); drawContext(); S.gaps = null; refresh(); if (S.sel) openRecord(S.sel); };
$("helpBtn").onclick = () => ($("helpDialog").hidden = false);
window.addEventListener("resize", () => drawDots());

document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName), mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const dlg = !$("editDialog").hidden;
  if (e.key === "Escape") {
    if (dlg || !$("helpDialog").hidden) { closeDialogs(); return; }
    if (typing) { e.target.blur(); return; }
    if (Date.now() - S.escAt < 700) location.href = $("toMaker").href; S.escAt = Date.now(); return;
  }
  if (dlg) { if (mod && k === "s") { e.preventDefault(); saveEdit(); } return; }
  if (mod && k === "z") { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); return; }
  if (mod && k === "y") { e.preventDefault(); doRedo(); return; }
  if (e.altKey && "1234".includes(e.key)) { e.preventDefault(); showView(["records", "review", "gaps", "sources"][+e.key - 1]); return; }
  if (typing || mod || e.altKey) return;
  if (e.key === "?") { $("helpDialog").hidden = false; return; }
  if (S.view === "records") {
    if (e.key === "/") { e.preventDefault(); $("q").focus(); }
    else if (k === "j" || k === "k") {
      const i = S.items.findIndex((x) => x.cbid === S.sel), n = S.items[Math.min(Math.max(i + (k === "j" ? 1 : -1), 0), S.items.length - 1)];
      if (n) openRecord(n.cbid);
    } else if (k === "n" && S.rec) sheetAction("name", {});
    else if (k === "f" && S.rec) toggleFull();
  } else if (S.view === "review" && S.ritem) {
    const it = S.ritem;
    if ("123".includes(e.key) && it.b[+e.key - 1]) decide("same", it.b[+e.key - 1].id);
    else if (k === "d" && it.kind !== "import") decide("different");
    else if (k === "s") decide("skip");
    else if (k === "a" && it.kind === "import") decide("new");
    else if (k === "r" && it.kind === "import") decide("reject");
    else if (k === "j" || k === "k") moveReview(k === "j" ? 1 : -1);
  }
});

(async function start() {
  const params = new URLSearchParams(location.search), saved = store.get("ctx", {});
  S.ctx.lang = store.get("lang", saved.lang || "ro");
  let r; try { r = await api("/api/db/context" + (params.get("map") ? `?map=${encodeURIComponent(params.get("map"))}` : "")); }
  catch (e) { $("list").innerHTML = `<li class="empty">${esc(e.message)}</li>`; return; }
  S.ctx.regions = r.regions;
  $("region").innerHTML = Object.entries(r.regions).map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("");
  if (r.map) {
    S.ctx.map = r.map.map; S.ctx.mapInfo = r.map; S.ctx.lang = r.map.lang || S.ctx.lang;
    S.ctx.mode = "map"; S.ctx.bbox = r.map.bbox; S.ctx.year = r.map.year; S.ctx.region = r.map.region;
  } else {
    S.ctx.mode = "pick"; S.ctx.region = saved.region || "germania"; S.ctx.year = saved.year ?? 1500; S.ctx.bbox = null;
  }
  $("region").value = S.ctx.region || ""; $("year").value = S.ctx.year ?? "";
  setCan(r.can); drawContext();
  // a link to one record: /db?record=cb:wd-Q365[&tab=history][&action=name]
  if (params.get("record")) S.deep = {record: params.get("record"), tab: params.get("tab"), action: params.get("action")};
  if (params.get("full")) { S.full = true; $("vRecords").classList.add("full"); }
  const v = params.get("record") ? "records" : (params.get("view") || "records");
  showView(v); if (v !== "records") loadList();
  loadCounts();
})();
