// The Documents workshop (templates/documents_designer.html, texign/designer.py). The document is one JSON object: its parts
// (modules) on the left; its pages drawn by the server (/documents/doc/preview) in the middle; on the right the settings of the part
// picked in the list or on the pages, or the whole document's design and details while none is. Notes from the Notebook are dragged
// onto the pages. Every change is saved to its file (/documents/doc) and drawn again. Undo and Redo are the header bar's.
(function () {
  "use strict";
  const root = document.querySelector("[data-designer]");
  if (!root) return;
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  const $ = (sel, box) => (box || root).querySelector(sel);
  const $$ = (sel, box) => Array.from((box || root).querySelectorAll(sel));
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const icon = (name) => window.CCUI.icon(name);
  const toast = (m) => window.CCUI.toast(m);
  const path = root.dataset.path;

  let doc = JSON.parse($("[data-dd-doc]").textContent);
  let choices = { sources: [], maps: [], pictures: [], themes: [], modules: [], design: {}, details: [], front: {} };
  let open = null; // the id of the part being edited
  const picked = new Set(); // the parts picked together (two or more), with Ctrl/Cmd or Shift; empty while one or none is
  let anchor = null; // where a Shift-click range starts: the part clicked last
  let zoom = 1;
  let answers = false; // the pages show the answer sheet
  let variant = 0; // which variant of an exam the pages show
  let bankInfo = { parts: {}, shortages: [] }; // how many questions of the bank fit each bank part (Teaching)
  const history = { stack: [JSON.stringify(doc)], pos: 0 };

  async function api(url, body) {
    const r = await fetch(url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw new Error(j.error || j.detail || "HTTP " + r.status);
    }
    return r;
  }

  // ------------------------------------------------------------------ saving, drawing, undo

  let saveTimer = null, drawTimer = null, drawSeq = 0;
  function changed(redraw) {
    const snap = JSON.stringify(doc);
    if (history.stack[history.pos] !== snap) {
      history.stack = history.stack.slice(0, history.pos + 1);
      history.stack.push(snap);
      if (history.stack.length > 200) history.stack.shift();
      history.pos = history.stack.length - 1;
      drawUndo();
    }
    $("[data-dd-saved]").textContent = t("Saving…");
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 600);
    clearTimeout(drawTimer);
    drawTimer = setTimeout(drawPages, 350);
    if (redraw) drawModules();
    fetchBankSoon();
  }
  async function save() {
    try {
      const r = await api("/documents/doc", { path, doc });
      const j = await r.json();
      if (j.doc) { document.title = j.doc.title + " · " + t("Documents"); const tt = $("[data-dd-title]"); if (tt) tt.textContent = j.doc.title; }
      $("[data-dd-saved]").textContent = t("Saved in %(a)s", { a: path.split("/").slice(-1)[0] });
    } catch (e) { $("[data-dd-saved]").textContent = t("Not saved: %(a)s", { a: e.message }); }
  }
  // capitals only for a single word (István 2026-12-12): a heading, a strong word or a label of one word is marked for them
  function markSingleWords(root) {
    root.querySelectorAll(".dp-em-case :is(.dp-h1, .dp-body h3, .dp-body strong, .dp-body b), .dp-band-line > span, .dp-thesis-kind, .dp-chapter-word, .dp-cover-org").forEach((n) => {
      const words = (n.textContent || "").trim().split(/\s+/).filter((w) => /\p{L}/u.test(w));
      n.classList.toggle("is-word", words.length === 1);
    });
  }
  async function drawPages() {
    const mine = ++drawSeq;
    try {
      const r = await api("/documents/doc/preview", { doc, answers, variant });
      const html = await r.text();
      if (mine !== drawSeq) return;
      const box = $("[data-dd-pages]");
      const top = box.scrollTop;
      box.innerHTML = html;
      box.scrollTop = top;
      furnish(box);
      markSingleWords(box);
      drawStrip(box);
      if (pendingQuestion) { const q = $(`[data-question="${pendingQuestion}"]`, box); if (q) q.scrollIntoView({ block: "center" }); }
      $$("[data-part]", box).forEach((p) => {
        p.draggable = !!locate(p.dataset.part);
        p.classList.toggle("is-on", p.dataset.part === open || picked.has(p.dataset.part));
        p.addEventListener("click", (e) => { e.stopPropagation(); pick(p.dataset.part, e); });
      });
      applyZoom();
    } catch (e) { toast(e.message); }
  }
  // Header and footer on every sheet but the cover (and the first, unless asked), each with its page number.
  function furnish(box) {
    const tpl = box.querySelector("template[data-dp-furniture]");
    const mark = ($(".dp", box) || {}).dataset ? $(".dp", box).dataset.watermark : "";
    const sheets = $$(".dp-sheet", box).filter((x) => !x.classList.contains("dp-cover"));
    sheets.forEach((sheet, k) => {
      sheet.dataset.page = String(k + 1);
      if (mark) sheet.dataset.watermark = mark;
      if (!tpl) return;
      const [head, foot] = tpl.content.cloneNode(true).children;
      [head, foot].forEach((bar) => {
        if (k === 0 && bar.classList.contains("skip-first")) return;
        $$(".dp-pg", bar).forEach((x) => { x.textContent = String(k + 1); });
        $$(".dp-pgs", bar).forEach((x) => { x.textContent = String(sheets.length); });
        if (bar === head) sheet.prepend(bar); else sheet.append(bar);
      });
    });
  }
  function drawUndo() {
    const u = document.querySelector('[data-dd-history="undo"]'), r = document.querySelector('[data-dd-history="redo"]');
    if (u) u.disabled = history.pos <= 0;
    if (r) r.disabled = history.pos >= history.stack.length - 1;
  }
  function travel(step) {
    const to = history.pos + step;
    if (to < 0 || to >= history.stack.length) return;
    history.pos = to;
    doc = JSON.parse(history.stack[to]);
    drawAll();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 300);
    drawUndo();
  }
  document.querySelectorAll("[data-dd-history]").forEach((b) => b.addEventListener("click", () => travel(b.dataset.ddHistory === "undo" ? -1 : 1)));
  document.addEventListener("keydown", (e) => {
    const typing = e.target.closest && e.target.closest("input, textarea, [contenteditable]");
    if ((e.ctrlKey || e.metaKey) && !typing && e.key.toLowerCase() === "z") { e.preventDefault(); travel(e.shiftKey ? 1 : -1); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p") { e.preventDefault(); print(""); }
    if (e.key === "Escape" && (open || picked.size) && !typing && !document.querySelector(".modal-overlay.open, #modal-overlay.open")) showDocument();
    if ((e.key === "Delete" || e.key === "Backspace") && picked.size && !typing && !document.querySelector(".modal-overlay.open, #modal-overlay.open")) { e.preventDefault(); removePicked(); }
  });

  function applyZoom() {
    const dp = $(".dp");
    if (dp) dp.style.setProperty("--dp-zoom", zoom);
  }
  $$("[data-dd-zoom]").forEach((b) => b.addEventListener("click", () => {
    zoom = Math.min(1.6, Math.max(0.5, zoom + (b.dataset.ddZoom === "1" ? 0.1 : -0.1)));
    applyZoom();
  }));

  // ------------------------------------------------------------------ small controls

  // A field of a part (István 2026-12-12: as the Document panel): its name at the left and its control at the right; text written
  // over several lines, and lists, stack under their name.
  function field(label, input) {
    const inline = input.matches("input, .dd-pick, .switch, .dd-points");
    const row = el("div", inline ? "settings-field-row dd-row-field" : "field field-wide dd-stack-field");
    const head = el("label", inline ? "settings-field-label" : "", label);
    if (input.id || input.matches("input, textarea")) { input.id = input.id || "dd-f-" + (++fieldSeq); head.htmlFor = input.id; }
    row.append(head, input);
    return row;
  }
  // Rarer options of a part folded under a heading (Layout, More), open or shut as last left.
  const openFolds = new Set();
  function fold(key, title, nodes) {
    const box = el("div", "dd-sec dd-pfold" + (openFolds.has(key) ? " is-open" : ""));
    const head = el("button", "dd-sec-head"); head.type = "button"; head.setAttribute("aria-expanded", openFolds.has(key) ? "true" : "false");
    const chev = icon(openFolds.has(key) ? "chevron-down" : "chevron-right");
    head.append(el("span", "dd-sec-title", title), el("span", "spacer"), chev);
    const body = el("div", "dd-sec-body"); body.hidden = !openFolds.has(key);
    body.append(...nodes.filter(Boolean));
    head.addEventListener("click", () => {
      const on = !openFolds.has(key);
      if (on) openFolds.add(key); else openFolds.delete(key);
      body.hidden = !on; box.classList.toggle("is-open", on); head.setAttribute("aria-expanded", on ? "true" : "false");
      head.replaceChild(icon(on ? "chevron-down" : "chevron-right"), head.lastChild);
    });
    box.append(head, body);
    return box;
  }
  let fieldSeq = 0;
  // A row of the Document settings window: its name (and a hint) at the left, its control at the right.
  function settingRow(label, control, hint) {
    const row = el("div", "settings-field-row");
    const name = el("span", "settings-field-label", label);
    if (hint) name.append(el("span", "settings-field-hint", hint));
    row.append(name, el("span", "spacer"), control);
    return row;
  }
  function switchInput(checked, label, onChange) {
    const sw = el("span", "switch"), cb = el("input");
    cb.type = "checkbox"; cb.setAttribute("role", "switch"); cb.checked = !!checked; cb.setAttribute("aria-label", label);
    cb.addEventListener("change", () => onChange(cb.checked));
    sw.append(cb, el("span", "slider"));
    return sw;
  }
  function text(value, label, onInput, multi) {
    const i = el(multi ? "textarea" : "input");
    if (!multi) i.type = "text"; else i.rows = multi;
    i.value = value || ""; i.autocomplete = "off"; i.setAttribute("aria-label", label);
    i.addEventListener("input", () => { onInput(i.value); changed(false); });
    return i;
  }
  function picker(label, list, current, onPick) {
    const b = el("button", "dd-pick");
    const txt = el("span", "", (list.find((x) => x.uid === current) || {}).name || t("Choose"));
    b.type = "button"; b.setAttribute("aria-label", label); b.append(txt, icon("chevron-down"));
    b.addEventListener("click", () => window.CCUI.menu.open({ anchor: b, matchWidth: true, find: list.length > 8 ? t("Find") : undefined,
      entries: list.map((x) => ({ label: x.name, checked: x.uid === current, onSelect: () => { current = x.uid; txt.textContent = x.name; onPick(x.uid); } })) }));
    return b;
  }

  // ------------------------------------------------------------------ the parts (left)

  const info = (type) => choices.modules.find((m) => m.type === type) || { label: type, icon: "file", about: "" };
  // a part's summary is plain text: no Markdown signs (criterion 12)
  const plain = (md) => String(md || "").replace(/^\s*(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "").replace(/\[!\w+\]\s*/g, "").replace(/[*_`]/g, "").replace(/\s+/g, " ").trim();
  function summary(m) {
    const name = (uid, list) => (list.find((x) => x.uid === uid) || {}).name || uid.replace(/^[a-z]+:/, "");
    switch (m.type) {
      case "notes": return m.sources.length ? m.sources.map((s) => name(s, choices.sources)).join(", ") : t("No notes chosen yet");
      case "appendix": return plain(m.heading) || (m.sources.length ? m.sources.map((s) => name(s, choices.sources)).join(", ") : t("Empty"));
      case "text": return m.heading || plain(m.body).slice(0, 60) || t("Empty");
      case "map": return m.src ? name(m.src, choices.maps) : t("No map chosen yet");
      case "picture": return m.src ? m.src.split("/").pop() : t("No picture chosen yet");
      case "table": return t("%(a)s rows", { a: m.rows.length });
      case "question": return plain(m.item.q).slice(0, 60) || typeName(m.item.type);
      case "exercises": {
        const qs = m.items.filter((x) => x.type !== "text");
        if (qs.length === 1 && !m.title) return qs[0].q || t("1 question");  // an exercise of one question reads as that question
        return (m.title ? m.title + " · " : "") + (qs.length === 1 ? t("1 question") : t("%(a)s questions", { a: qs.length }));
      }
      case "bank": return (m.title ? m.title + " · " : "") + m.count + " × " + ((choices.bank_types || []).find((x) => x.uid === m.qtype) || { name: m.qtype }).name;
      case "quote": return m.ref || m.author || plain(m.body).slice(0, 60) || t("Empty");
      case "wordbank": return m.title || m.words || t("Empty");
      case "divider": return { line: t("A line"), dots: t("Dots"), stars: t("Three stars"), space: t("Some space") }[m.style] || "";
      case "section": return [m.title, m.points ? t("%(a)s points", { a: m.points }) : "", t("%(a)s parts", { a: m.children.length })].filter(Boolean).join(" · ");
      case "columns": return (m.mode === "flow" ? t("Flowing") : t("Side by side")) + " · " + m.widths.replace(/:/g, " : ");
      case "chapters": return m.sources.length ? m.sources.map((s) => s.replace(/^[a-z]+:/, "")).join(", ") : t("No tags chosen yet");
      default: return m.title || info(m.type).about;
    }
  }

  // ------------------------------------------------------------------ the tree: sections and columns hold parts (2026-12-12)

  const INSIDE = ["text", "notes", "map", "picture", "table", "question", "bank", "quote", "wordbank", "divider", "section", "columns", "pagebreak"];
  const NO_LAYOUT = ["cover", "contents", "colophon", "pagebreak", "grid", "title", "section", "columns", "bibliography", "glossary", "chapters"];
  const MAX_DEPTH = 3;
  const collapsed = new Set();
  // Where a part lives: its list (the document's, a section's or a column's), its place, its container and how deep that list is.
  function locate(id, list, parent, depth) {
    list = list || doc.modules; depth = depth || 0;
    for (let i = 0; i < list.length; i++) {
      const m = list[i];
      if (m.id === id) return { list, i, m, parent: parent || null, depth };
      for (const sub of kids(m)) { const r = locate(id, sub, m, depth + 1); if (r) return r; }
    }
    return null;
  }
  // a part offered in the Add menu is only {type}: no children or columns yet
  function kids(m) { return m.type === "section" ? [m.children || []] : m.type === "columns" ? (m.cols || []) : []; }
  function walk(list) { const out = []; (list || doc.modules).forEach((m) => { out.push(m); kids(m).forEach((k) => out.push(...walk(k))); }); return out; }
  function height(m) { return kids(m).length ? 1 + Math.max(0, ...kids(m).map((k) => Math.max(0, ...k.map(height)))) : 0; }
  function within(m, list) { return kids(m).some((k) => k === list || k.some((x) => within(x, list))); }
  function depthOfList(list) {
    if (list === doc.modules) return 0;
    for (const m of walk()) { if (kids(m).includes(list)) { const at = locate(m.id); return at.depth + 1; } }
    return 0;
  }
  function fits(m, list) {
    const depth = depthOfList(list);
    if (depth && !INSIDE.includes(m.type)) return false;
    if (m.type === "pagebreak" && list !== doc.modules && walk().some((c) => c.type === "columns" && c.cols.includes(list))) return false;
    if (within(m, list)) return false;
    return depth + height(m) <= MAX_DEPTH;
  }
  // Moves a part to `list` at `index`; refuses where it cannot go (a cover in a section, a fourth level, a section into itself).
  // `id` may name several parts, comma separated (the picked ones dragged together): they land together, in their order.
  function put(id, list, index) {
    const ids = String(id).split(",").filter(Boolean);
    const all = ids.map((x) => locate(x));
    if (!all.length || all.some((at) => !at || !fits(at.m, list))) { toast(ids.length > 1 ? t("Those parts cannot go there.") : t("That part cannot go there.")); return false; }
    const moving = [];
    for (const x of ids) {
      const at = locate(x);
      at.list.splice(at.i, 1);
      if (at.list === list && at.i < index) index--;
      moving.push(at.m);
    }
    list.splice(Math.max(0, Math.min(index, list.length)), 0, ...moving);
    changed(true);
    return true;
  }

  function moduleRow(m) {
    const off = !((info(m.type).kinds || []).includes(kindOf()));  // kept in the file, not printed in this kind (switching kind deletes nothing)
    const li = el("li", "dd-module" + (open === m.id || picked.has(m.id) ? " is-open" : "") + (picked.has(m.id) ? " is-picked" : "") + (kids(m).length ? " is-box" : "") + (off ? " is-off" : ""));
    li.dataset.id = m.id;
    li.draggable = true;
    const head = el("div", "dd-module-head");
    const grip = el("span", "dd-grip"); grip.append(icon("grip-vertical")); grip.setAttribute("aria-hidden", "true");
    head.append(grip);
    if (kids(m).length) {
      const fold = el("button", "icon-btn dd-fold"); fold.type = "button";
      const shut = collapsed.has(m.id);
      fold.setAttribute("aria-expanded", shut ? "false" : "true"); fold.setAttribute("aria-label", shut ? t("Show what it holds") : t("Hide what it holds"));
      fold.append(icon(shut ? "chevron-right" : "chevron-down"));
      fold.addEventListener("click", () => { if (shut) collapsed.delete(m.id); else collapsed.add(m.id); drawModules(); });
      head.append(fold);
    }
    const btn = el("button", "dd-module-btn");
    btn.type = "button";
    const ic = el("span", "dd-module-icon"); ic.append(icon(m.type === "question" && m.item ? (QICONS[m.item.type] || info(m.type).icon) : info(m.type).icon));
    const words = el("span", "dd-module-words");
    words.append(el("span", "dd-module-name", m.type === "question" && m.item ? typeName(m.item.type) : info(m.type).label), el("span", "dd-module-sum",
      off ? t(NOT_PRINTED[kindOf()]) : summary(m)));
    btn.append(ic, words);
    btn.addEventListener("click", (e) => pick(m.id, e));
    if (picked.has(m.id)) btn.setAttribute("aria-pressed", "true");
    const more = el("button", "icon-btn dd-module-more");
    more.type = "button"; more.setAttribute("aria-label", t("Actions for %(a)s", { a: info(m.type).label })); more.setAttribute("aria-haspopup", "true");
    more.append(icon("more"));
    more.addEventListener("click", () => window.CCUI.menu.open({ anchor: more, align: "right", ariaLabel: more.getAttribute("aria-label"), entries: partMenu(m) }));
    head.append(btn, more);
    li.append(head);
    li.addEventListener("dragstart", (e) => { e.stopPropagation(); e.dataTransfer.setData("application/x-dd-part", dragIds(m.id)); e.dataTransfer.effectAllowed = "move"; li.classList.add("is-dragging"); });
    li.addEventListener("dragend", () => li.classList.remove("is-dragging"));
    // Over the top half of a row the part goes before it, over the bottom half after it; over the middle of a section, inside it.
    const zone = (e) => {
      const r = head.getBoundingClientRect(), y = (e.clientY - r.top) / r.height;
      return m.type === "section" && y > 0.3 && y < 0.7 ? "in" : y < 0.5 ? "before" : "after";
    };
    head.addEventListener("dragover", (e) => {
      if (!e.dataTransfer.types.includes("application/x-dd-part")) return;
      e.preventDefault(); e.stopPropagation();
      clearDrops(); li.classList.add("is-drop-" + zone(e));
    });
    head.addEventListener("dragleave", () => li.classList.remove("is-drop-before", "is-drop-after", "is-drop-in"));
    head.addEventListener("drop", (e) => {
      const id = e.dataTransfer.getData("application/x-dd-part");
      if (!id) return;
      e.preventDefault(); e.stopPropagation(); clearDrops();
      if (id.split(",").includes(m.id)) return;
      const z = zone(e), here = locate(m.id);
      if (z === "in") put(id, m.children, m.children.length);
      else put(id, here.list, here.i + (z === "after" ? 1 : 0));
    });
    if (kids(m).length && !collapsed.has(m.id)) {
      if (m.type === "section") li.append(listOf(m.children, t("Drag parts here")));
      else m.cols.forEach((col, k) => {
        const box = el("div", "dd-col");
        box.append(el("div", "dd-col-head", t("Column %(a)s", { a: k + 1 })));
        box.append(listOf(col, t("Drag parts here")));
        li.append(box);
      });
    }
    return li;
  }
  function clearDrops() { $$(".is-drop-before, .is-drop-after, .is-drop-in").forEach((x) => x.classList.remove("is-drop-before", "is-drop-after", "is-drop-in")); }
  function listOf(list, emptyText) {
    const ol = el("ol", "dd-modules dd-children");
    list.forEach((m) => ol.append(moduleRow(m)));
    ol.append(endOf(list, list.length ? "" : emptyText));
    return ol;
  }
  // The end of every list takes a drop too, so an empty section or column can be filled.
  function endOf(list, text) {
    const end = el("li", "dd-drop-end", text);
    end.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("application/x-dd-part")) { e.preventDefault(); e.stopPropagation(); clearDrops(); end.classList.add("is-drop-in"); } });
    end.addEventListener("dragleave", () => end.classList.remove("is-drop-in"));
    end.addEventListener("drop", (e) => { const id = e.dataTransfer.getData("application/x-dd-part"); if (!id) return; e.preventDefault(); e.stopPropagation(); clearDrops(); put(id, list, list.length); });
    return end;
  }
  function drawModules() {
    const list = $("[data-dd-modules]");
    list.replaceChildren();
    doc.modules.forEach((m) => list.append(moduleRow(m)));
    if (!doc.modules.length) list.append(el("li", "dd-empty", t("No parts yet: add one.")));
    else list.append(endOf(doc.modules, ""));
  }
  function move(id, way) {
    const at = locate(id);
    if (!at) return;
    const to = at.i + way;
    if (to < 0 || to >= at.list.length) return;
    [at.list[at.i], at.list[to]] = [at.list[to], at.list[at.i]];
    changed(true);
  }
  function mark(id) {
    open = id;
    if (id) picked.clear();
    const on = (x) => x === id || picked.has(x);
    $$(".dd-module").forEach((li) => { li.classList.toggle("is-open", on(li.dataset.id)); li.classList.toggle("is-picked", picked.has(li.dataset.id)); });
    $$(".dd-module-btn").forEach((b) => { if (picked.has(b.closest(".dd-module").dataset.id)) b.setAttribute("aria-pressed", "true"); else b.removeAttribute("aria-pressed"); });
    $$("[data-dd-pages] [data-part]").forEach((p) => p.classList.toggle("is-on", on(p.dataset.part)));
    drawSelBar();
  }
  function removePart(id) {
    const at = locate(id);
    if (!at) return;
    at.list.splice(at.i, 1);
    changed(true);
    if (open === id) showDocument();
  }
  function unwrap(id) {
    const at = locate(id);
    if (!at) return;
    const inner = kids(at.m).flat().filter((x) => at.list === doc.modules || INSIDE.includes(x.type));
    at.list.splice(at.i, 1, ...inner);
    changed(true);
    if (open === id) showDocument();
  }
  // The inspector (right): the picked part's own fields, saved as they change; its ⋯ menu moves, copies or removes it.
  const insp = { title: $("[data-dd-insp-title]"), sub: $("[data-dd-insp-sub]"), tools: $("[data-dd-insp-tools]"), body: $("[data-dd-insp-body]") };
  function inspect(title, sub, nodes, menu) {
    insp.title.textContent = title;
    insp.sub.textContent = sub || "";
    insp.sub.hidden = !sub;
    insp.tools.replaceChildren();
    if (menu) {
      const more = el("button", "icon-btn"); more.type = "button"; more.setAttribute("aria-label", t("Actions for %(a)s", { a: title })); more.setAttribute("aria-haspopup", "true");
      more.append(icon("more"));
      more.addEventListener("click", () => window.CCUI.menu.open({ anchor: more, align: "right", ariaLabel: more.getAttribute("aria-label"), entries: menu }));
      insp.tools.append(more);
    }
    insp.body.replaceChildren(...nodes);
    insp.body.parentElement.scrollTop = 0;
  }
  function partMenu(m) {
    const at = locate(m.id);
    if (!at) return [];
    const out = at.parent ? locate(at.parent.id) : null;
    return [
      { label: t("Move up"), icon: "arrow-up", hidden: at.i === 0, onSelect: () => { move(m.id, -1); openPart(m.id); } },
      { label: t("Move down"), icon: "arrow-down", hidden: at.i === at.list.length - 1, onSelect: () => { move(m.id, 1); openPart(m.id); } },
      { label: t("Move out of %(a)s", { a: at.parent ? info(at.parent.type).label : "" }), icon: "arrow-left", hidden: !out,
        onSelect: () => { if (put(m.id, out.list, out.i + 1)) openPart(m.id); } },
      { label: t("Duplicate"), icon: "copy", onSelect: () => { const c = renumber(JSON.parse(JSON.stringify(m))); at.list.splice(at.i + 1, 0, c); changed(true); openPart(c.id); } },
      { label: t("Unwrap (keep what it holds)"), icon: "layout", hidden: !kids(m).length, onSelect: () => unwrap(m.id) },
      null,
      { label: t("Remove"), icon: "trash", danger: true, onSelect: () => removePart(m.id) },
    ];
  }
  // a copy's parts get fresh ids, none of them used twice (the copy is not in the document yet, so newId cannot see them)
  function renumber(m, taken) { taken = taken || new Set(); m.id = newId(taken); taken.add(m.id); kids(m).forEach((k) => k.forEach((x, i) => { k[i] = renumber(x, taken); })); return m; }
  function openPart(id) {
    const m = (locate(id) || {}).m;
    if (!m) return showDocument();
    anchor = id;
    mark(id);
    const li = $(`.dd-module[data-id="${id}"]`);
    if (li) li.scrollIntoView({ block: "nearest" });
    const page = $(`[data-dd-pages] [data-part="${id}"]`);
    if (page) page.scrollIntoView({ block: "nearest", behavior: "smooth" });
    const at = locate(id);
    inspect(info(m.type).label, at.parent ? t("Inside %(a)s", { a: info(at.parent.type).label + (at.parent.title ? " · " + at.parent.title : "") }) : info(m.type).about, [editor(m)], partMenu(m));
  }
  // ------------------------------------------------------------------ several parts picked together (István 2026-12-13)

  // As in a file manager: a click picks one part (and opens it), Ctrl or Cmd and a click adds or drops one, Shift and a click picks
  // every part from the one clicked last to this one, in the document's order. Picked parts move, drag, copy and go together, and the
  // right panel shows only the settings they share. The floating bar over the pages carries the rest; nothing new in the header.
  function pick(id, e) {
    const add = e && (e.ctrlKey || e.metaKey), range = e && e.shiftKey;
    if (!add && !range) return openPart(id);
    if (open && !picked.size) picked.add(open);
    if (range && anchor && locate(anchor)) {
      const order = walk().map((x) => x.id), a = order.indexOf(anchor), b = order.indexOf(id);
      if (!add) picked.clear();
      order.slice(Math.min(a, b), Math.max(a, b) + 1).forEach((x) => picked.add(x));
    } else {
      if (picked.has(id)) picked.delete(id); else picked.add(id);
      anchor = id;
    }
    if (window.getSelection) window.getSelection().removeAllRanges();  // Shift-click would select the page's words too
    if (picked.size === 1) { const only = [...picked][0]; picked.clear(); return openPart(only); }
    if (!picked.size) return showDocument();
    showPicked();
  }
  // The picked parts that are not inside another picked one, in the document's order: what moves, copies or goes.
  function topPicks() {
    const out = [];
    const visit = (list) => list.forEach((m) => { if (picked.has(m.id)) out.push(m); else kids(m).forEach(visit); });
    visit(doc.modules);
    return out;
  }
  // What a drag carries: the picked parts when the dragged one is among them, else that one alone.
  function dragIds(id) { return picked.has(id) ? topPicks().map((m) => m.id).join(",") : id; }
  function drawSelBar() {
    const bar = $("[data-dd-selbar]");
    if (!bar) return;
    bar.hidden = picked.size < 2;
    $("[data-dd-sel-count]").textContent = picked.size >= 2 ? t("%(a)s parts", { a: picked.size }) : "";
  }
  function showPicked() {
    mark(null);
    const parts = [...picked].map((x) => locate(x).m);
    const types = new Set(parts.map((m) => (m.type === "question" && m.item ? "question:" + m.item.type : m.type)));
    const one = types.size === 1 ? parts[0] : null;
    const sub = one ? (one.type === "question" && one.item ? typeName(one.item.type) : info(one.type).label) : t("Parts of several kinds");
    inspect(t("%(a)s parts", { a: parts.length }), sub, sharedNodes(parts));
  }
  // A shared setting shows its value when the picked parts agree on it, and "Mixed" when they do not; a pick sets it on all of them.
  const MIXED = "~mixed";
  function sharedNodes(parts) {
    const box = el("div", "field-grid dd-editor");
    const same = (get) => { const v = parts.map(get); return v.every((x) => x === v[0]) ? v[0] : null; };
    const shared = (label, list, get, set, after) => {
      const now = same(get);
      const opts = now === null ? [{ uid: MIXED, name: t("Mixed") }, ...list] : list;
      return field(label, picker(label, opts, now === null ? MIXED : now, (v) => {
        if (v === MIXED) return;
        parts.forEach((m) => set(m, v)); changed(false); parts.forEach(refreshSummary);
        if (after) after();
      }));
    };
    const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
    const kinds = new Set(parts.map((m) => m.type));
    const one = kinds.size === 1 ? parts[0].type : "";
    // the part's layout among the style's, where they are all the same kind of part
    if (one && ((choices.layouts || {})[one] || []).length > 1) {
      const list = choices.layouts[one].map((x) => (x.uid ? x : { uid: "", name: t("As the style") }));
      box.append(shared(t("Layout"), list, (m) => m.layout || "", (m, v) => { m.layout = v; }, showPicked));
    }
    // the questions' points and room to answer, where every picked part is a question written here
    const qs = parts.every((m) => m.type === "question" && m.item && !m.item.bank && m.item.type !== "text") ? parts.map((m) => m.item) : [];
    if (qs.length) {
      const now = same((m) => (autoPoints(m.item) === null ? String(parseFloat(m.item.points) || 0) : "auto"));
      const n = numberInput(now === null || now === "auto" ? "" : now, t("Points"), (v) => { qs.forEach((it) => { it.points = v; if (autoRuleOn()) it.fixed = true; }); });
      box.append(field(t("Points"), withNote(n, now === null ? t("Mixed") : now === "auto" ? t("automatic") : "")));
      if (qs.every((it) => it.type === "short" || it.type === "long")) {
        box.append(shared(t("Room to answer"), choices.spaces || [], (m) => m.item.space, (m, v) => { m.item.space = v; }, showPicked));
        const sp = same((m) => m.item.space);
        if (sp && sp !== "none") {
          const ln = same((m) => String(m.item.lines || ""));
          const li = numberInput(ln === null ? "" : ln, t("Lines"), (v) => { qs.forEach((it) => { it.lines = Math.round(v); }); }, 40);
          box.append(field(sp === "lines" ? t("Lines") : t("Height in lines"), withNote(li, ln === null ? t("Mixed") : "")));
        }
      }
    }
    // where every picked part has the layout fields: width, alignment, the space around it, which print shows it
    if (parts.every((m) => !NO_LAYOUT.includes(m.type))) {
      box.append(shared(t("Width"), opts([["full", t("Full width")], ["three", t("Three quarters")], ["half", t("Half")], ["third", t("A third")]]), (m) => m.width || "full", (m, v) => { m.width = v; }));
      box.append(shared(t("Align"), opts([["left", t("Left")], ["center", t("Centre")], ["right", t("Right")]]), (m) => m.align || "left", (m, v) => { m.align = v; }));
      box.append(shared(t("Space around it"), opts([["normal", t("Normal")], ["tight", t("Less")], ["loose", t("More")]]), (m) => m.space || "normal", (m, v) => { m.space = v; }));
      box.append(shared(t("Show on"), opts([["both", t("The sheet and the answer sheet")], ["sheet", t("The sheet only")], ["answers", t("The answer sheet only")]]), (m) => m.show || "both", (m, v) => { m.show = v; }));
    }
    if (!box.children.length) box.append(el("p", "dd-hint", t("These parts share no settings. Pick parts of one kind to change them together.")));
    return [box];
  }
  // a number the picked parts do not agree on stays empty, with a quiet word beside it, as a question's "automatic" points
  function withNote(input, note) {
    const wrap = el("span", "dd-points");
    wrap.append(input);
    if (note) { wrap.append(el("span", "dd-points-auto", note)); input.addEventListener("input", () => wrap.lastChild.remove(), { once: true }); }
    return wrap;
  }
  // Up or down by one place inside their own lists; a part already at the edge, or held back by a picked neighbour, stays.
  function movePicked(way) {
    const list = topPicks();
    if (way > 0) list.reverse();
    let moved = false;
    list.forEach((m) => {
      const at = locate(m.id), to = at.i + way;
      if (to < 0 || to >= at.list.length || picked.has(at.list[to].id)) return;
      [at.list[at.i], at.list[to]] = [at.list[to], at.list[at.i]];
      moved = true;
    });
    if (moved) { changed(true); drawSelBar(); }
  }
  // Picked parts side by side are copied as one run, after its last part (1 2 3 -> 1 2 3 1' 2' 3'); the copies become the pick.
  function duplicatePicked() {
    const runs = [];
    topPicks().forEach((m) => {
      const at = locate(m.id), last = runs[runs.length - 1];
      if (last && last.list === at.list && locate(last.parts[last.parts.length - 1].id).i === at.i - 1) last.parts.push(m);
      else runs.push({ list: at.list, parts: [m] });
    });
    const copies = [];
    runs.forEach((run) => {
      const end = locate(run.parts[run.parts.length - 1].id).i;
      const taken = new Set(), made = run.parts.map((m) => renumber(JSON.parse(JSON.stringify(m)), taken));
      run.list.splice(end + 1, 0, ...made);
      made.forEach((c) => copies.push(c.id));
    });
    picked.clear(); copies.forEach((x) => picked.add(x));
    changed(true);
    if (picked.size === 1) openPart(copies[0]); else showPicked();
  }
  // Removed at once, with Undo in the toast (the header's Undo and Ctrl+Z bring them back too).
  function removePicked() {
    const list = topPicks();
    if (!list.length) return;
    list.forEach((m) => { const at = locate(m.id); if (at) at.list.splice(at.i, 1); });
    picked.clear();
    changed(true);
    showDocument();
    const after = history.pos;
    const msg = list.length === 1 ? t("1 part removed.") : t("%(a)s parts removed.", { a: list.length });
    if (window.ccToast) window.ccToast({ message: msg, actionLabel: t("Undo"), onAction: () => { if (history.pos === after) travel(-1); } });
    else toast(msg);
  }
  $$("[data-dd-sel]").forEach((b) => b.addEventListener("click", () => {
    const what = b.dataset.ddSel;
    if (what === "clear") showDocument();
    else if (what === "up") movePicked(-1);
    else if (what === "down") movePicked(1);
    else if (what === "copy") duplicatePicked();
    else if (what === "remove") removePicked();
  }));

  // With no part picked the inspector holds the whole document: its design, title page, cover and colophon.
  function showDocument() {
    picked.clear();
    mark(null);
    const saveDefaults = async (body, done) => {
      try { const r = await api("/documents/doc/look-default", body); const j = await r.json(); choices.defaults = j.defaults || choices.defaults; choices.starts = j.starts || choices.starts; toast(done); redrawPanel(); } catch (e) { toast(e.message); }
    };
    inspect(t("Document"), path.split("/").pop(), settingsNodes(), [
      { label: t(USE_AS[kindOf()]), icon: "check",
        onSelect: () => saveDefaults({ look: doc.look || {}, kind: kindOf() }, t("New documents of this kind start like this one.")) },
      { label: t(OWN[kindOf()]), icon: "rotate-ccw",
        onSelect: () => saveDefaults({ reset: true, kind: kindOf() }, t("Back to Texign's own defaults.")) },
      { label: t("Defaults in Settings"), icon: "settings", onSelect: () => { location.href = "/settings/pdf-engine/documents"; } },
    ]);
  }
  $("[data-dd-pages]").addEventListener("click", (e) => { if (!e.target.closest("[data-part]")) showDocument(); });
  function refreshSummary(m) {
    if (!m.id) return;
    const s = $(`.dd-module[data-id="${m.id}"] .dd-module-sum`);
    if (s) s.textContent = summary(m);
  }

  function newId(taken) {
    const all = walk();
    let n = all.length + 1;
    while (all.some((m) => m.id === "m" + n) || (taken && taken.has("m" + n))) n++;
    return "m" + n;
  }
  const BLANK = {
    notes: () => ({ sources: [] }), appendix: () => ({ sources: [], heading: "", body: "" }), text: () => ({ heading: "", body: "" }),
    map: () => ({ src: "", caption: "" }), picture: () => ({ src: "", caption: "" }),
    table: () => ({ caption: "", headings: true, rows: [["", ""], ["", ""]] }), exercises: () => ({ title: "", items: [newQuestion("short")] }),
    bank: () => ({ title: "", qtype: "choice", count: 5, multi: false, scoring: "partial", weight: null, keywords: [], split: [], lines: 2, room: "lines", map: "" }),
    quote: () => ({ body: "", author: "", ref: "" }), wordbank: () => ({ title: "", words: "", shuffle: false }), divider: () => ({ style: "line", size: "normal" }),
    section: () => ({ title: "", numbering: kindOf() === "worksheet" ? "auto" : "none", points: 0, frame: "line", color: "accent", keep: false, newpage: false, head: "heading", children: [] }),
    columns: () => ({ mode: "side", widths: "1:1", gap: "normal", rule: false, align: "top", cols: [[], []] }),
    chapters: () => ({ sources: [], intro: true, terms: true, check: true }),
    title: () => ({ layout: "" }), contents: () => ({ title: "", layout: "" }), bibliography: () => ({ title: "", layout: "" }),
  };
  // Add: inside the picked section or columns (its first column), else after the picked part, else at the end.
  function addTarget() {
    const at = open ? locate(open) : null;
    if (at && at.m.type === "section") return { list: at.m.children, index: at.m.children.length };
    if (at && at.m.type === "columns") return { list: at.m.cols[0], index: at.m.cols[0].length };
    if (at) return { list: at.list, index: at.i + 1 };
    return { list: doc.modules, index: doc.modules.length };
  }
  // Add a part (István 2026-12-12): a panel grouped like All apps, offering only the parts this kind prints and that fit where they go.
  let addPanel = null;
  function closeAdd() { if (!addPanel) return; addPanel.remove(); addPanel = null; $("[data-dd-add]").setAttribute("aria-expanded", "false"); }
  $("[data-dd-add]").addEventListener("click", (e) => {
    if (addPanel) { closeAdd(); return; }
    const btn = e.currentTarget, where = addTarget(), kind = kindOf();
    const usable = choices.modules.filter((m) => (m.kinds || []).includes(kind) && fits({ type: m.type }, where.list));
    addPanel = el("div", "all-apps-panel dd-add-panel"); addPanel.setAttribute("role", "dialog"); addPanel.setAttribute("aria-label", t("Add a part"));
    (choices.groups || []).forEach((g) => {
      const items = g.types.map((ty) => usable.find((m) => m.type === ty)).filter(Boolean).flatMap((m) => m.type !== "question" ? [m]
        : (choices.qtypes || []).filter((q) => q.uid !== "text").map((q) => ({ ...m, label: q.name, icon: QICONS[q.uid] || m.icon, about: m.about, qtype: q.uid })));
      if (!items.length) return;
      const grp = el("div", "all-apps-group"), grid = el("div", "all-apps-grid");
      grp.append(el("div", "all-apps-title", g.name), grid);
      items.forEach((m) => {
        const tile = el("div", "all-apps-tile"), b = el("button", "all-apps-link"); b.type = "button"; b.title = m.about;
        const ic = el("span", "all-apps-icon"); ic.append(icon(m.icon));
        b.append(ic, el("span", "all-apps-name", m.label));
        b.addEventListener("click", () => {
          closeAdd();
          const part = { id: newId(), type: m.type, ...((BLANK[m.type] || (() => ({})))()) };
          if (m.qtype) part.item = newQuestion(m.qtype);
          where.list.splice(where.index, 0, part);
          changed(true);
          openPart(part.id);
        });
        tile.append(b); grid.append(tile);
      });
      addPanel.append(grp);
    });
    document.body.append(addPanel);
    const r = btn.getBoundingClientRect();
    addPanel.style.setProperty("--dd-add-left", Math.round(r.left) + "px");
    addPanel.style.setProperty("--dd-add-bottom", Math.round(window.innerHeight - r.top + 6) + "px");
    btn.setAttribute("aria-expanded", "true");
    const first = addPanel.querySelector("button"); if (first) first.focus();
  });
  document.addEventListener("pointerdown", (e) => { if (addPanel && !addPanel.contains(e.target) && !e.target.closest("[data-dd-add]")) closeAdd(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && addPanel) { closeAdd(); $("[data-dd-add]").focus(); } });

  // Every part's layout, under its own fields: width, alignment, the space around it, on which print it shows.
  function layoutFields(m, outer) {
    const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
    const box = { nodes: [], append(...x) { this.nodes.push(...x); } };
    const set = (k) => (v) => { m[k] = v; changed(false); };
    box.append(field(t("Width"), picker(t("Width"), opts([["full", t("Full width")], ["three", t("Three quarters")], ["half", t("Half")], ["third", t("A third")]]), m.width || "full", set("width"))));
    box.append(field(t("Align"), picker(t("Align"), opts([["left", t("Left")], ["center", t("Centre")], ["right", t("Right")]]), m.align || "left", set("align"))));
    box.append(field(t("Space around it"), picker(t("Space around it"), opts([["normal", t("Normal")], ["tight", t("Less")], ["loose", t("More")]]), m.space || "normal", set("space"))));
    box.append(field(t("Show on"), picker(t("Show on"), opts([["both", t("The sheet and the answer sheet")], ["sheet", t("The sheet only")], ["answers", t("The answer sheet only")]]), m.show || "both", set("show"))));
    outer.append(fold("layout", t("Layout"), box.nodes));
  }
  // A picture's numbered marks: a click on the picture adds one, each has the answer the answer sheet prints.
  function labelsField(m) {
    const wrap = el("div", "field field-wide dd-labels");
    wrap.append(el("label", "", t("Marks on the picture")));
    const stage = el("div", "dd-label-stage");
    const img = el("img"); img.alt = ""; img.src = "/explorer/files/open?path=" + encodeURIComponent(m.src);
    stage.append(img);
    const list = el("ol", "dd-label-list");
    const draw = () => {
      $$(".dd-label-dot", stage).forEach((x) => x.remove());
      list.replaceChildren();
      m.labels.forEach((lb, k) => {
        const dot = el("span", "dd-label-dot", String(k + 1)); dot.style.setProperty("left", lb.x + "%"); dot.style.setProperty("top", lb.y + "%");
        stage.append(dot);
        const li = el("li", "dd-label-row");
        const a = text(lb.a, t("Answer for mark %(a)s", { a: k + 1 }), (v) => { lb.a = v; });
        const rm = el("button", "icon-btn"); rm.type = "button"; rm.setAttribute("aria-label", t("Remove mark %(a)s", { a: k + 1 })); rm.append(icon("x"));
        rm.addEventListener("click", () => { m.labels.splice(k, 1); draw(); changed(false); });
        li.append(el("span", "dd-label-n", String(k + 1)), a, rm);
        list.append(li);
      });
    };
    stage.addEventListener("click", (e) => {
      const r = img.getBoundingClientRect();
      if (!r.width) return;
      m.labels = m.labels || [];
      m.labels.push({ x: Math.round(((e.clientX - r.left) / r.width) * 1000) / 10, y: Math.round(((e.clientY - r.top) / r.height) * 1000) / 10, a: "" });
      draw(); changed(false);
    });
    draw();
    wrap.append(el("p", "dd-hint", t("Click the picture to put a numbered mark on it.")), stage, list);
    const sw = el("div", "field field-wide dd-switch-field");
    sw.append(el("label", "", t("A numbered line under it for each mark")), switchInput(m.label_lines !== false, t("A numbered line under it for each mark"), (v) => { m.label_lines = v; changed(false); }));
    return [wrap, sw];
  }

  // One part's own fields, under its row.
  // Styles (2026-12-12): a style belongs to a scope (papers and books, or the classroom); a document is offered the styles of its own.
  // the Theme (look "style", without its print-friendly twin): the one picked, else the kind's own
  function styleOf() {
    const v = String((doc.look || {}).style || "").replace(/-print$/, "");
    if ((choices.themes_look || []).some((x) => x.uid === v)) return v;
    return kindOf() === "worksheet" ? "classroom" : "texign";
  }
  function partLayout(m) { return m.layout || (((choices.styles || []).find((x) => x.uid === styleOf()) || {}).parts || {})[m.type] || ""; }
  function layoutPicker(m, after) {
    const list = ((choices.layouts || {})[m.type] || []).map((x) => (x.uid ? x : { uid: "", name: t("As the style") }));
    return field(t("Layout"), picker(t("Layout"), list, m.layout || "", (v) => { m.layout = v; changed(false); if (after) after(); }));
  }
  function editor(m) {
    const box = el("div", "field-grid dd-editor");
    const sourcesList = (label, only) => {
      const wrap = el("div", "dd-sources");
      wrap.setAttribute("aria-label", t("Notes"));
      const draw = () => {
        wrap.replaceChildren();
        m.sources.forEach((s, k) => {
          const chip = el("span", "dd-chip");
          chip.append(el("span", "", (choices.sources.find((x) => x.uid === s) || {}).name || s));
          const x = el("button", "dd-chip-x"); x.type = "button"; x.setAttribute("aria-label", t("Remove")); x.append(icon("x"));
          x.addEventListener("click", () => { m.sources.splice(k, 1); draw(); refreshSummary(m); changed(false); });
          chip.append(x);
          wrap.append(chip);
        });
        const add = el("button", "btn btn-sm"); add.type = "button"; add.append(icon("plus"), el("span", "", label));
        add.addEventListener("click", () => window.CCUI.menu.open({ anchor: add, find: t("Find"), ariaLabel: label,
          entries: choices.sources.filter((x) => !m.sources.includes(x.uid) && (!only || only.test(x.uid))).map((x) => ({ label: x.name, onSelect: () => { m.sources.push(x.uid); draw(); refreshSummary(m); changed(false); } })) }));
        wrap.append(add);
      };
      draw();
      return wrap;
    };
    switch (m.type) {
      case "notes":
        box.append(field(t("Notes"), sourcesList(t("Add notes"))));
        break;
      case "appendix":
        box.append(field(t("Heading"), text(m.heading, t("Heading"), (v) => { m.heading = v; refreshSummary(m); })));
        box.append(field(t("Text"), text(m.body, t("Text"), (v) => { m.body = v; }, 4)));
        box.append(field(t("Notes"), sourcesList(t("Add notes"))));
        break;
      case "text":
        box.append(field(t("Heading"), text(m.heading, t("Heading"), (v) => { m.heading = v; refreshSummary(m); })));
        box.append(field(t("Text"), text(m.body, t("Text"), (v) => { m.body = v; refreshSummary(m); }, 10)));
        break;
      case "map":
        box.append(field(t("Map"), picker(t("Map"), choices.maps, m.src, (v) => { m.src = v; refreshSummary(m); changed(false); })));
        if (!choices.maps.length) box.append(el("p", "modal-sentence", t("No built maps yet: make one in Atlas.")));
        box.append(field(t("Caption"), text(m.caption, t("Caption"), (v) => { m.caption = v; })));
        break;
      case "picture":
        box.append(field(t("Picture"), picker(t("Picture"), choices.pictures, m.src, (v) => { m.src = v; refreshSummary(m); changed(false); openPart(m.id); })));
        box.append(field(t("Caption"), text(m.caption, t("Caption"), (v) => { m.caption = v; })));
        if (m.src) { m.labels = m.labels || []; box.append(...labelsField(m)); }
        break;
      case "quote":
        box.append(field(t("Text"), text(m.body, t("Text"), (v) => { m.body = v; refreshSummary(m); }, 6)));
        box.append(field(t("Author"), text(m.author, t("Author"), (v) => { m.author = v; refreshSummary(m); })));
        box.append(field(t("Source"), text(m.ref, t("Source"), (v) => { m.ref = v; refreshSummary(m); })));
        box.append(el("p", "dd-hint", t("With a source it prints as a primary source; without, as a quotation.")));
        break;
      case "wordbank": {
        box.append(field(t("Title"), text(m.title, t("Title"), (v) => { m.title = v; refreshSummary(m); })));
        box.append(field(t("Words"), text(m.words, t("Words"), (v) => { m.words = v; refreshSummary(m); }, 3)));
        box.append(el("p", "dd-hint", t("Commas between the words.")));
        const sw = el("div", "field field-wide dd-switch-field");
        sw.append(el("label", "", t("Mix the order")), switchInput(m.shuffle, t("Mix the order"), (v) => { m.shuffle = v; changed(false); }));
        box.append(sw);
        break;
      }
      case "divider": {
        const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
        box.append(field(t("Kind"), picker(t("Kind"), opts([["line", t("A line")], ["dots", t("Dots")], ["stars", t("Three stars")], ["space", t("Some space")]]), m.style, (v) => { m.style = v; refreshSummary(m); changed(false); })));
        box.append(field(t("Size"), picker(t("Size"), opts([["small", t("Small")], ["normal", t("Normal")], ["large", t("Large")]]), m.size, (v) => { m.size = v; changed(false); })));
        break;
      }
      case "table": {
        box.append(field(t("Caption"), text(m.caption, t("Caption"), (v) => { m.caption = v; })));
        const sw = el("div", "field field-wide dd-switch-field");
        sw.append(el("label", "", t("The first row is the headings")), switchInput(m.headings, t("The first row is the headings"), (v) => { m.headings = v; changed(false); }));
        box.append(sw);
        const grid = el("div", "dd-grid");
        const draw = () => {
          grid.replaceChildren();
          const width = Math.max(...m.rows.map((r) => r.length), 1);
          grid.style.setProperty("--cols", width);
          m.rows.forEach((r, ri) => {
            for (let ci = 0; ci < width; ci++) {
              const i = el("input"); i.type = "text"; i.value = r[ci] || ""; i.setAttribute("aria-label", t("Row %(a)s, column %(b)s", { a: ri + 1, b: ci + 1 }));
              i.addEventListener("input", () => { while (r.length <= ci) r.push(""); r[ci] = i.value; changed(false); });
              grid.append(i);
            }
          });
        };
        draw();
        const tools = el("div", "dd-row-tools");
        const b = (label, fn) => { const x = el("button", "btn btn-sm ghost", label); x.type = "button"; x.addEventListener("click", () => { fn(); draw(); refreshSummary(m); changed(false); }); tools.append(x); };
        b(t("Add a row"), () => m.rows.push(new Array(Math.max(...m.rows.map((r) => r.length), 1)).fill("")));
        b(t("Add a column"), () => m.rows.forEach((r) => r.push("")));
        b(t("Remove the last row"), () => { if (m.rows.length > 1) m.rows.pop(); });
        b(t("Remove the last column"), () => m.rows.forEach((r) => { if (r.length > 1) r.pop(); }));
        const cells = el("div", "field field-wide");
        cells.append(el("label", "", t("Rows")), grid, tools, el("p", "dd-hint", t("Start a cell with = to make it an answer: blank on the sheet, filled on the answer sheet.")));
        box.append(cells);
        break;
      }
      case "question":
        questionEditor(m, box);
        break;
      case "bank":
        bankEditor(m, box);
        break;
      case "section": {
        const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
        box.append(field(t("Title"), text(m.title, t("Title"), (v) => { m.title = v; refreshSummary(m); })));
        const numbers = [["none", t("None")], ["roman", "I, II, III"], ["arabic", "1, 2, 3"], ["letter", "A, B, C"]];
        if (kindOf() === "worksheet") numbers.unshift(["auto", t("As the worksheet")]);
        box.append(field(t("Numbering"), picker(t("Numbering"), opts(numbers), m.numbering === "auto" && kindOf() !== "worksheet" ? "none" : m.numbering, (v) => { m.numbering = v; changed(false); })));
        const pts = el("input"); pts.type = "text"; pts.inputMode = "numeric"; pts.value = m.points || ""; pts.setAttribute("aria-label", t("Points"));
        pts.addEventListener("input", () => { m.points = Math.max(0, Math.min(1000, parseInt(pts.value, 10) || 0)); refreshSummary(m); changed(false); });
        box.append(field(t("Points"), pts));
        box.append(field(t("Frame"), picker(t("Frame"), opts([["line", t("A line")], ["filled", t("A soft fill")], ["none", t("None")]]), m.frame, (v) => { m.frame = v; changed(false); })));
        box.append(field(t("Colour"), picker(t("Colour"), opts([["accent", t("As the theme")], ["gray", t("Gray")], ["green", t("Green")], ["blue", t("Blue")], ["teal", t("Teal")],
          ["purple", t("Purple")], ["red", t("Red")], ["orange", t("Orange")], ["yellow", t("Yellow")]]), m.color, (v) => { m.color = v; changed(false); })));
        const sw = (label, key) => { const r = el("div", "field field-wide dd-switch-field"); r.append(el("label", "", label), switchInput(m[key], label, (v) => { m[key] = v; changed(false); })); return r; };
        box.append(field(t("Title look"), picker(t("Title look"), opts([["heading", t("A heading")], ["label", t("A small label")]]), m.head || "heading", (v) => { m.head = v; changed(false); })));
        box.append(sw(t("Keep on one page"), "keep"), sw(t("Start on a new page"), "newpage"));
        break;
      }
      case "columns": {
        const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
        box.append(field(t("Kind"), picker(t("Kind"), opts([["side", t("Side by side: each column holds its own parts")], ["flow", t("Flowing: the text runs on into the next column")]]), m.mode,
          (v) => { m.mode = v; refreshSummary(m); changed(false); openPart(m.id); })));
        box.append(field(t("Widths"), picker(t("Widths"), opts(["1:1", "2:1", "1:2", "3:1", "1:3", "1:1:1", "2:1:1", "1:2:1", "1:1:1:1"].map((w) => [w, w.replace(/:/g, " : ")])), m.widths, (v) => {
          const n = v.split(":").length;
          while (m.cols.length < n) m.cols.push([]);
          if (m.cols.length > n) { const extra = m.cols.splice(n).flat(); m.cols[n - 1].push(...extra); }
          m.widths = v; changed(true); openPart(m.id);
        })));
        box.append(field(t("Gap"), picker(t("Gap"), opts([["narrow", t("Narrow")], ["normal", t("Normal")], ["wide", t("Wide")]]), m.gap, (v) => { m.gap = v; changed(false); })));
        const r = el("div", "field field-wide dd-switch-field"); r.append(el("label", "", t("A line between")), switchInput(m.rule, t("A line between"), (v) => { m.rule = v; changed(false); }));
        box.append(r);
        if (m.mode === "side") box.append(field(t("Align"), picker(t("Align"), opts([["top", t("Top")], ["middle", t("Middle")]]), m.align, (v) => { m.align = v; changed(false); })));
        break;
      }
      case "answers": case "grid": case "glossary": case "bibliography": case "contents":
        box.append(field(t("Heading"), text(m.title, t("Heading"), (v) => { m.title = v; refreshSummary(m); })));
        if (m.type === "contents" || m.type === "bibliography") box.append(layoutPicker(m));
        if (m.type === "answers") {  // one answer a line or run on in one paragraph, grouped under each section (István 2026-12-12)
          box.append(field(t("Answers"), picker(t("Answers"), [{ uid: "lines", name: t("One per line") }, { uid: "inline", name: t("On one line") }], m.flow || "lines", (v) => { m.flow = v; changed(false); })));
          const r = el("div", "field field-wide dd-switch-field"); r.append(el("label", "", t("Split by section")), switchInput(!!m.by_section, t("Split by section"), (v) => { m.by_section = v; changed(false); }));
          box.append(r);
        }
        break;
      case "title": {
        box.append(layoutPicker(m, () => openPart(m.id)));
        box.append(field(t("Title"), text(doc.title, t("Title"), (v) => { doc.title = v; })));
        box.append(field(t("Subtitle"), text(doc.subtitle, t("Subtitle"), (v) => { doc.subtitle = v; })));
        // the details line under the title, or the header table above it (István 2026-12-12: titles far more customisable)
        const detail = (k, label) => field(label, text(m[k] || "", label, (v) => { m[k] = v; }));
        const swRow = (label, value, onSet) => field(label, switchInput(value, label, (v) => { onSet(v); changed(false); }));
        box.append(fold("title-details", t("Details line"), [
          detail("school", t("School")), detail("subject", t("Subject")), detail("cls", t("Class")), detail("teacher", t("Teacher")), detail("time", t("Time allowed")),
          swRow(t("The total points"), m.total, (v) => { m.total = v; }),
        ]));
        if (kindOf() === "worksheet") {
          doc.look = doc.look || {};
          m.name_fields = m.name_fields || ["name", "cls", "date"];
          const nameRow = (key, label) => swRow(label, m.name_fields.includes(key), (v) => {
            const order = ["name", "cls", "group", "date"];
            m.name_fields = order.filter((k) => (k === key ? v : m.name_fields.includes(k)));
          });
          box.append(fold("title-name", t("Name line"), [
            swRow(t("Show the name line"), doc.look.nameline, (v) => { doc.look.nameline = v; openPart(m.id); }),
            ...(doc.look.nameline ? [nameRow("name", t("Name")), nameRow("cls", t("Class")), nameRow("group", t("Group")), nameRow("date", t("Date")),
              swRow(t("A box for the grade"), m.grade, (v) => { m.grade = v; }),
              field(t("Where"), picker(t("Where"), [{ uid: "above", name: t("Above the title") }, { uid: "below", name: t("Under the title") }], m.name_pos || "above", (v) => { m.name_pos = v; changed(false); }))] : []),
          ]));
        }
        box.append(field(t("Instructions"), text(m.instructions || "", t("Instructions"), (v) => { m.instructions = v; }, 3)));
        // a thesis title page (Academic in a book, 2026-12-12): the institution, the supervisor, the place; the year is the document's
        if (doc.design.doc_class === "book" && partLayout(m) === "academic") {
          [["institution", t("Institution")], ["faculty", t("Faculty")], ["programme", t("Programme")], ["kind", t("Kind of work")],
            ["supervisor", t("Supervisor")], ["place", t("Place")]].forEach(([k, label]) => box.append(field(label, text(m[k] || "", label, (v) => { m[k] = v; }))));
        }
        break;
      }
      case "chapters": {
        box.append(field(t("Chapters"), sourcesList(t("Add a tag"), /^(tag|space):/)));
        box.append(el("p", "dd-hint", t("Each tag is a chapter, in this order; its notes are the sections.")));
        const sw = (label, key) => { const r = el("div", "field field-wide dd-switch-field"); r.append(el("label", "", label), switchInput(m[key], label, (v) => { m[key] = v; changed(false); })); return r; };
        box.append(sw(t("In this chapter"), "intro"), sw(t("Key terms"), "terms"));
        if (choices.teaching) box.append(sw(t("Check yourself"), "check"));
        break;
      }
      default:
        break;
    }
    if (!NO_LAYOUT.includes(m.type)) layoutFields(m, box);
    return box;
  }

  // ------------------------------------------------------------------ questions (2026-12-12): seven types, the answer, the space, points

  const LINES = { short: 2, long: 8 };
  const QICONS = { short: "pen-line", long: "align-left", choice: "list-checks", truefalse: "toggle-left", cloze: "text-cursor-input", matching: "link-2", ordering: "list-ordered" };
  function newQuestion(type) {
    const q = { id: "q" + Math.random().toString(36).slice(2, 9), type, q: "", a: "", lines: LINES[type] || 0, space: "lines", points: 0, keywords: [] };
    if (type === "choice") q.choices = [{ t: "", ok: false }, { t: "", ok: false }];
    if (type === "matching") q.pairs = [["", ""], ["", ""]];
    if (type === "ordering") q.order = ["", ""];
    return q;
  }
  const typeName = (type) => ((choices.qtypes || []).find((x) => x.uid === type) || { name: type }).name;
  function numberInput(value, label, onSet, max) {
    const i = el("input"); i.type = "text"; i.inputMode = "decimal"; i.autocomplete = "off"; i.value = value ? String(value) : ""; i.setAttribute("aria-label", label);
    i.addEventListener("input", () => { const n = parseFloat(i.value.replace(",", ".")); onSet(isNaN(n) ? 0 : Math.max(0, Math.min(max || 1000, n))); changed(false); });
    return i;
  }
  // Keywords (István 2026-12-12): a dropdown of the keywords already used (in the bank and in this document), several ticked at
  // once; a word typed in its search that is not there yet can be added.
  function knownKeywords() {
    const seen = new Map();
    const add = (w) => { const k = String(w || "").trim(); if (k && !seen.has(k.toLowerCase())) seen.set(k.toLowerCase(), k); };
    (choices.keywords || []).forEach(add); (doc.keywords || []).forEach(add);
    walk().forEach((m) => { if (m.type === "question" && m.item) (m.item.keywords || []).forEach(add); if (m.type === "bank") (m.keywords || []).forEach(add); });
    return [...seen.values()].sort((a, b) => a.localeCompare(b));
  }
  function wordsInput(list, label, onSet) {
    let picked = [...(list || [])];
    const has = (w) => picked.some((x) => x.toLowerCase() === w.toLowerCase());
    const b = el("button", "dd-pick dd-words"); b.type = "button"; b.setAttribute("aria-label", label); b.setAttribute("aria-haspopup", "true");
    const txt = el("span", "");
    b.append(txt, icon("chevron-down"));
    const show = () => { txt.textContent = picked.length ? picked.join(", ") : t("None"); b.classList.toggle("is-empty", !picked.length); };
    show();
    const set = (next) => { picked = next; show(); onSet(picked.slice()); changed(false); };
    b.addEventListener("click", () => window.CCUI.menu.open({ anchor: b, matchWidth: true, ariaLabel: label, className: "dd-words-menu", render: (panel) => {
      const wrap = el("span", "search-field"), find = el("input");
      find.type = "text"; find.autocomplete = "off"; find.setAttribute("aria-label", t("Find or add a keyword"));
      wrap.append(icon("search"), find);
      const rows = el("div", "action-menu-section");
      const draw = () => {
        rows.replaceChildren();
        const q = find.value.trim(), words = knownKeywords();
        picked.forEach((w) => { if (!words.some((x) => x.toLowerCase() === w.toLowerCase())) words.push(w); });
        words.filter((w) => !q || w.toLowerCase().includes(q.toLowerCase())).forEach((w) => {
          const on = has(w), row = el("button", "action-menu-item"); row.type = "button";
          row.setAttribute("role", "menuitemcheckbox"); row.setAttribute("aria-checked", on ? "true" : "false");
          row.append(el("span", "", w));  // the shared menu ticks a checked row at its right
          row.addEventListener("click", () => { set(on ? picked.filter((x) => x.toLowerCase() !== w.toLowerCase()) : picked.concat([w])); draw(); });
          rows.append(row);
        });
        if (q && !words.some((w) => w.toLowerCase() === q.toLowerCase())) {
          const add = el("button", "action-menu-item"); add.type = "button";
          add.append(icon("plus"), el("span", "", t("Add “%(a)s”", { a: q })));
          add.addEventListener("click", () => { set(picked.concat([q])); find.value = ""; draw(); find.focus(); });
          rows.append(add);
        }
        if (!rows.children.length) rows.append(el("p", "dd-words-empty", t("Type a keyword to add it.")));
      };
      find.addEventListener("input", draw);
      find.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); const first = rows.querySelector("button"); if (first) first.click(); } });
      panel.append(wrap, rows);
      draw();
      setTimeout(() => find.focus({ preventScroll: true }), 0);
    } }));
    return b;
  }
  // A list of rows each with one text input (an option, a pair's half, a line to order), a remove button and an Add button.
  function rowList(rows, make, add, addLabel, redraw) {
    const wrap = el("div", "dd-rows");
    rows.forEach((r, k) => {
      const row = el("div", "dd-row");
      row.append(...make(r, k));
      const x = el("button", "icon-btn"); x.type = "button"; x.title = t("Remove"); x.setAttribute("aria-label", t("Remove row %(a)s", { a: k + 1 })); x.append(icon("x"));
      x.addEventListener("click", () => { rows.splice(k, 1); changed(false); redraw(); });
      row.append(x);
      wrap.append(row);
    });
    const b = el("button", "btn btn-sm ghost"); b.type = "button"; b.append(icon("plus"), el("span", "", addLabel));
    b.addEventListener("click", () => { rows.push(add()); changed(false); redraw(); });
    wrap.append(b);
    return wrap;
  }
  function questionCard(m, it, k, redraw) {
    const card = el("li", "dd-qcard");
    card.dataset.question = it.id;
    const head = el("div", "dd-qcard-head");
    const num = el("span", "dd-qcard-num", it.type === "text" ? "¶" : String(m.items.slice(0, k + 1).filter((x) => x.type !== "text").length));
    const kind = picker(t("Type"), choices.qtypes || [], it.type, (v) => {
      const fresh = newQuestion(v);
      Object.keys(fresh).forEach((key) => { if (!(key in it) || key === "type" || (key === "lines" && !it.lines)) it[key] = fresh[key]; });
      it.type = v; changed(false); redraw();
    });
    if (it.bank) kind.disabled = true;
    const menu = el("button", "icon-btn"); menu.type = "button"; menu.title = t("More"); menu.setAttribute("aria-label", t("Question %(a)s actions", { a: k + 1 })); menu.append(icon("more-horizontal"));
    menu.addEventListener("click", () => window.CCUI.menu.open({ anchor: menu, entries: [
      { label: t("Move up"), icon: "arrow-up", disabled: k === 0, onSelect: () => { m.items.splice(k - 1, 0, m.items.splice(k, 1)[0]); changed(false); redraw(); } },
      { label: t("Move down"), icon: "arrow-down", disabled: k === m.items.length - 1, onSelect: () => { m.items.splice(k + 1, 0, m.items.splice(k, 1)[0]); changed(false); redraw(); } },
      { label: t("Duplicate"), icon: "copy", onSelect: () => { const c = JSON.parse(JSON.stringify(it)); c.id = newQuestion("short").id; delete c.bank; m.items.splice(k + 1, 0, c); changed(false); redraw(); } },
      { label: t("Remove the question"), icon: "trash", danger: true, onSelect: () => { m.items.splice(k, 1); changed(false); redraw(); refreshSummary(m); } },
    ] }));
    head.append(num, kind, el("span", "spacer"), menu);
    card.append(head);
    const body = el("div", "dd-qcard-body");
    if (it.bank) {
      body.append(el("p", "dd-qcard-ref", it.q || t("A question of the bank")));
      body.append(el("p", "dd-hint", t("From the question bank: it prints as it is written in its own document, and is changed there.")));
      body.append(field(t("Points"), numberInput(it.points, t("Points"), (v) => { it.points = v; }, 1000)));
      card.append(body);
      return card;
    }
    body.append(...questionFields(m, it, redraw));
    card.append(body);
    return card;
  }
  // A question's own fields: its text, its options or pairs, its answer and criteria; in `more` its room to answer and keywords.
  function questionFields(m, it, redraw, more) {
    const body = { nodes: [], append(...x) { this.nodes.push(...x); } };
    const extra = more || body;
    let pointsInput = null;
    const words = it.type === "text" ? t("Text") : t("Question");
    body.append(field(words, text(it.q, words, (v) => { it.q = v; refreshSummary(m); }, it.type === "text" || it.type === "long" ? 5 : 2)));
    if (it.type === "cloze") body.append(el("p", "dd-hint", t("Put the words to leave blank in [square brackets].")));
    if (it.type === "choice") {
      const opts = el("div", "field field-wide"); opts.append(el("label", "", t("Options, the right ones ticked")));
      const holder = el("div"); opts.append(holder);
      const redrawOpts = () => { holder.replaceChildren(); holder.append(rowList(it.choices, (c, i) => {
        const ok = el("button", "icon-btn dd-tick" + (c.ok ? " is-on" : "")); ok.type = "button"; ok.setAttribute("aria-pressed", c.ok ? "true" : "false");
        ok.title = c.ok ? t("A right answer") : t("Mark as a right answer"); ok.setAttribute("aria-label", t("Option %(a)s is right", { a: i + 1 })); ok.append(icon("check"));
        ok.addEventListener("click", () => { c.ok = !c.ok; changed(false); redrawOpts(); });
        return [ok, text(c.t, t("Option %(a)s", { a: i + 1 }), (v) => { c.t = v; })];
      }, () => ({ t: "", ok: false }), t("Add an option"), redrawOpts)); };
      redrawOpts();
      body.append(opts);
    }
    if (it.type === "truefalse") {
      body.append(field(t("Answer"), picker(t("Answer"), [{ uid: "true", name: t("True") }, { uid: "false", name: t("False") }], it.a, (v) => { it.a = v; changed(false); })));
    }
    if (it.type === "matching") {
      const box = el("div", "field field-wide"); box.append(el("label", "", t("Pairs, as they match")));
      const holder = el("div"); box.append(holder);
      const redrawPairs = () => { holder.replaceChildren(); holder.append(rowList(it.pairs, (p, i) => {
        const pair = el("div", "dd-pair");
        pair.append(text(p[0], t("Pair %(a)s, left", { a: i + 1 }), (v) => { p[0] = v; }), text(p[1], t("Pair %(a)s, right", { a: i + 1 }), (v) => { p[1] = v; }));
        return [el("span", "dd-row-num", String(i + 1)), pair];
      }, () => ["", ""], t("Add a pair"), redrawPairs)); };
      redrawPairs();
      body.append(box, el("p", "dd-hint", t("The right column prints mixed, with letters.")));
    }
    if (it.type === "ordering") {
      const box = el("div", "field field-wide"); box.append(el("label", "", t("In the right order")));
      const holder = el("div"); box.append(holder);
      const redrawOrder = () => { holder.replaceChildren(); holder.append(rowList(it.order, (v, i) => [el("span", "dd-row-num", String(i + 1)),
        text(v, t("Line %(a)s", { a: i + 1 }), (x) => { it.order[i] = x; })], () => "", t("Add a line"), redrawOrder)); };
      redrawOrder();
      body.append(box, el("p", "dd-hint", t("They print mixed; the answer sheet numbers them.")));
    }
    if (it.type === "short" || it.type === "long") {
      body.append(field(t("Answer"), text(it.a, t("Answer"), (v) => { it.a = v; }, 2)));
      // marking criteria, one a line ending with its points ("Two facts presented 4"); the question is worth their sum
      const critText = (it.criteria || []).map((c) => `${c.t} ${c.points}`).join("\n");
      body.append(field(t("Marking criteria"), text(critText, t("Marking criteria"), (v) => {
        it.criteria = v.split("\n").map((line) => line.match(/^(.*?)[\s:—–-]+(\d+(?:[.,]\d+)?)\s*(?:p|pt|pts|points?|puncte?)?\.?\s*$/i))
          .filter((x) => x && x[1].trim()).map((x) => ({ t: x[1].trim(), points: parseFloat(x[2].replace(",", ".")) }));
        if (it.criteria.length) { it.points = it.criteria.reduce((a, c) => a + c.points, 0); if (pointsInput) pointsInput.value = String(it.points); }
      }, 3)));
      body.append(el("p", "dd-hint", t("One a line, ending with its points: Two facts presented 4. The question is worth their sum.")));
      extra.append(field(t("Room to answer"), picker(t("Room to answer"), choices.spaces || [], it.space, (v) => { it.space = v; changed(false); redraw(); })));
      if (it.space !== "none") extra.append(field(it.space === "lines" ? t("Lines") : t("Height in lines"), numberInput(it.lines, t("Lines"), (v) => { it.lines = Math.round(v); }, 40)));
    }
    if (it.type !== "text") {
      const pts = pointsField(it, redraw);
      pointsInput = pts.querySelector("input");
      body.append(field(t("Points"), pts));
    }
    if (choices.teaching && it.type !== "text") extra.append(field(t("Keywords"), wordsInput(it.keywords, t("Keywords"), (v) => { it.keywords = v; })));
    return body.nodes;
  }
  // A question's points: the worksheet's rule gives them ("2, automatic") until typed by hand, which a dot marks and a button undoes.
  function autoPoints(it) {
    const L = doc.look || {}, rule = L.pts_rule || "manual";
    const can = (q) => rule !== "manual" && !q.fixed && !(q.criteria || []).length && !q.bank && q.type !== "text";
    if (kindOf() !== "worksheet" || !can(it)) return null;
    const num = (k, d) => { const n = parseFloat(L[k]); return isNaN(n) ? d : n; };
    if (rule === "each") return num("pts_each", 1);
    if (rule === "type") {
      const per = num("pt_" + it.type, { short: 2, long: 5 }[it.type] || 1);
      if (it.type === "matching") return per * Math.max(1, (it.pairs || []).filter((p) => (p[0] || "").trim() || (p[1] || "").trim()).length);
      if (it.type === "cloze") return per * Math.max(1, ((it.q || "").match(/\[([^[\]\n]{1,80})\](?!\()/g) || []).length);
      return per;
    }
    const all = walk().filter((x) => x.type === "question").map((x) => x.item);
    const auto = all.filter(can), rest = all.filter((q) => !can(q) && q.type !== "text").reduce((a, q) => a + (parseFloat(q.points) || 0), 0);
    return auto.length ? Math.round(Math.max(0, num("pts_total", 100) - num("pts_start", 0) - rest) / auto.length * 100) / 100 : 0;
  }
  function pointsField(it, redraw) {
    const wrap = el("span", "dd-points");
    const auto = autoPoints(it);
    const input = numberInput(auto !== null ? auto : it.points, t("Points"), (v) => { it.points = v; if (autoRuleOn()) it.fixed = true; });
    wrap.append(input);
    if (auto !== null) wrap.append(el("span", "dd-points-auto", t("automatic")));
    else if (it.fixed && autoRuleOn()) {
      const back = el("button", "icon-btn dd-points-reset"); back.type = "button"; back.title = t("Back to automatic"); back.setAttribute("aria-label", t("Back to automatic"));
      back.append(icon("rotate-ccw"));
      back.addEventListener("click", () => { delete it.fixed; changed(false); redraw(); });
      wrap.classList.add("is-changed");
      wrap.append(back);
    }
    return wrap;
  }
  function autoRuleOn() { return kindOf() === "worksheet" && ((doc.look || {}).pts_rule || "manual") !== "manual"; }
  // The Question part: its type, its fields; room to answer and keywords folded under More.
  function questionEditor(m, box) {
    const it = m.item;
    const redraw = () => { refreshSummary(m); openPart(m.id); };
    if (it.bank) {
      box.append(el("p", "dd-qcard-ref", it.q || t("A question of the bank")));
      box.append(el("p", "dd-hint", t("From the question bank: it prints as it is written in its own document, and is changed there.")));
      box.append(field(t("Points"), numberInput(it.points, t("Points"), (v) => { it.points = v; }, 1000)));
      return;
    }
    box.append(field(t("Type"), picker(t("Type"), (choices.qtypes || []).filter((x) => x.uid !== "text"), it.type, (v) => {
      const fresh = newQuestion(v);
      Object.keys(fresh).forEach((key) => { if (!(key in it) || key === "type" || (key === "lines" && !it.lines)) it[key] = fresh[key]; });
      it.type = v; changed(false); redraw();
    })));
    const more = { nodes: [], append(...x) { this.nodes.push(...x); } };
    box.append(...questionFields(m, it, redraw, more));
    if (more.nodes.length) box.append(fold("more", t("Room to answer and keywords"), more.nodes));
  }
  function questionsField(m) {
    const wrap = el("div", "field field-wide");
    const list = el("ol", "dd-qcards");
    const redraw = () => { list.replaceChildren(...m.items.map((it, k) => questionCard(m, it, k, redraw))); refreshSummary(m); };
    redraw();
    const add = el("button", "btn btn-sm"); add.type = "button"; add.append(icon("plus"), el("span", "", t("Add a question")));
    add.addEventListener("click", () => window.CCUI.menu.open({ anchor: add, ariaLabel: t("Add a question"), entries: (choices.qtypes || []).map((x) => ({ label: x.name, onSelect: () => {
      m.items.push(newQuestion(x.uid)); changed(false); redraw();
      const last = list.lastElementChild; if (last) { last.scrollIntoView({ block: "nearest" }); const f = last.querySelector("textarea, input"); if (f) f.focus(); }
    } })) }));
    wrap.append(el("label", "", t("Questions")), list, add);
    return wrap;
  }
  let pendingQuestion = root.dataset.question || "";

  // A "Questions from the bank" part: what it draws for every variant, and how many questions of the bank fit it.
  function bankEditor(m, box) {
    const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
    box.append(field(t("Title"), text(m.title, t("Title"), (v) => { m.title = v; refreshSummary(m); })));
    box.append(field(t("Type"), picker(t("Type"), choices.bank_types || [], m.qtype, (v) => { m.qtype = v; m.lines = LINES[v] || m.lines; changed(false); refreshSummary(m); openPart(m.id); })));
    box.append(field(m.qtype === "map" ? t("Places to name") : t("How many"), numberInput(m.count, t("How many"), (v) => { m.count = Math.round(v); refreshSummary(m); fetchBank(); }, 100)));
    if (m.qtype === "map") {
      const maps = (choices.maps || []).map((x) => ({ uid: x.uid.replace(/^\/atlas\/maps\//, ""), name: x.name }));
      box.append(field(t("Map"), picker(t("Map"), maps, m.map, (v) => { m.map = v; changed(false); fetchBank(); })));
      box.append(el("p", "dd-hint", t("Each variant numbers other places of the map's blank map (made in Atlas).")));
    } else {
      box.append(field(t("Keywords"), wordsInput(m.keywords, t("Keywords"), (v) => { m.keywords = v; fetchBankSoon(); })));
      box.append(el("p", "dd-hint", t("Only questions with all these keywords are drawn.")));
      const shares = text((m.split || []).map((x) => `${x.keyword} ${x.percent}`).join("\n"), t("Shares"), (v) => {
        m.split = v.split("\n").map((line) => { const g = line.trim().match(/^(.*?)[\s:]+(\d+(?:[.,]\d+)?)\s*%?$/); return g ? { keyword: g[1].trim(), percent: parseFloat(g[2].replace(",", ".")) } : null; }).filter(Boolean);
        fetchBankSoon();
      }, 3);
      box.append(field(t("Shares by keyword"), shares), el("p", "dd-hint", t("One keyword per line with its share, like: easy 50")));
      if (m.qtype === "choice") {
        const r = el("div", "field field-wide dd-switch-field"); r.append(el("label", "", t("Several right answers")), switchInput(m.multi, t("Several right answers"), (v) => { m.multi = v; changed(false); fetchBank(); }));
        box.append(r);
        box.append(field(t("Scoring"), picker(t("Scoring"), choices.scoring || [], m.scoring, (v) => { m.scoring = v; changed(false); })));
      }
      if (m.qtype === "short" || m.qtype === "long") {
        box.append(field(t("Room to answer"), picker(t("Room to answer"), choices.spaces || [], m.room, (v) => { m.room = v; changed(false); })));
        box.append(field(t("Lines"), numberInput(m.lines, t("Lines"), (v) => { m.lines = Math.round(v); }, 40)));
      }
    }
    box.append(field(t("Weight"), numberInput(m.weight, t("Weight"), (v) => { m.weight = v || null; }, 1000)), el("p", "dd-hint", t("The exam's points are shared by weight; 1 when empty.")));
    const facts = el("div", "dd-bank-facts"); facts.dataset.bankFacts = m.id;
    box.append(facts);
    drawBankFacts(m);
    fetchBank();
  }
  function drawBankFacts(m) {
    const box = $(`[data-bank-facts="${m.id}"]`);
    if (!box) return;
    const info = bankInfo.parts[m.id];
    box.replaceChildren();
    if (!choices.teaching) { box.append(el("p", "dd-warn", t("Turn on the Teaching module to draw questions from the bank."))); return; }
    if (!info) return;
    (info.rows || []).forEach((r) => {
      const row = el("div", "dd-fact" + (r.short ? " is-short" : ""));
      row.append(el("span", "", (r.keyword || t("All")) + " · " + t("%(a)s needed", { a: r.need })), el("span", "spacer"), el("span", "", t("%(a)s in the bank", { a: r.available })));
      box.append(row);
    });
    bankInfo.shortages.filter((x) => x.part === m.id).forEach((x) => box.append(el("p", "dd-warn", t("%(a)s more questions needed for every variant to differ%(b)s", { a: x.missing, b: x.keyword ? " (" + x.keyword + ")" : "" }))));
  }
  let bankTimer = null;
  function fetchBankSoon() { clearTimeout(bankTimer); bankTimer = setTimeout(fetchBank, 500); }
  async function fetchBank() {
    if (!choices.teaching || !walk().some((x) => x.type === "bank")) return;
    try { bankInfo = await (await api("/documents/doc/bank/summary", { doc })).json(); } catch (e) { return; }
    walk().filter((x) => x.type === "bank").forEach(drawBankFacts);
    const ex = $("[data-dd-exam-short]"); if (ex) drawExamShort(ex);
  }
  function drawExamShort(box) {
    box.replaceChildren();
    const missing = bankInfo.shortages.reduce((n, x) => n + x.missing, 0);
    if (missing) box.append(el("p", "dd-warn", t("The bank is %(a)s questions short for these variants: they will repeat some questions.", { a: missing })));
  }

  // Under the pages: the answer sheet switch, and the variant shown of an exam (Alpaca 1, Brazil 2...).
  function drawStrip(box) {
    const bar = $("[data-dd-strip]");
    if (!bar) return;
    const dp = $(".dp", box);
    const kind = kindOf();
    const has = walk().filter((x) => (info(x.type).kinds || []).includes(kind)).some((x) => x.type === "exercises" || x.type === "bank" || x.type === "answers" || (x.show && x.show !== "both") || (x.labels && x.labels.length)
      || (x.type === "table" && (x.rows || []).some((r) => r.some((c) => String(c).startsWith("=")))));
    bar.replaceChildren();
    bar.hidden = !has;
    if (!has) return;
    const names = dp && dp.dataset.examNames ? dp.dataset.examNames.split("|") : [];
    if (names.length > 1) {
      const prev = el("button", "icon-btn"); prev.type = "button"; prev.title = t("Previous variant"); prev.setAttribute("aria-label", t("Previous variant")); prev.append(icon("chevron-left"));
      const next = el("button", "icon-btn"); next.type = "button"; next.title = t("Next variant"); next.setAttribute("aria-label", t("Next variant")); next.append(icon("chevron-right"));
      prev.disabled = variant <= 0; next.disabled = variant >= names.length - 1;
      prev.addEventListener("click", () => { variant = Math.max(0, variant - 1); drawPages(); });
      next.addEventListener("click", () => { variant = Math.min(names.length - 1, variant + 1); drawPages(); });
      const which = picker(t("Variant"), names.map((n, i) => ({ uid: String(i), name: n })), String(Math.min(variant, names.length - 1)), (v) => { variant = parseInt(v, 10); drawPages(); });
      which.classList.add("dd-variant");
      bar.append(prev, which, next);
    }
    const sw = el("label", "dd-strip-switch");
    sw.append(switchInput(answers, t("Answer sheet"), (v) => { answers = v; drawPages(); }), el("span", "", t("Answer sheet")));
    bar.append(sw);
  }

  // From the question bank (Teaching): questions written in other documents, dropped into an Exercises part as they are.
  // ------------------------------------------------------------------ Document settings: design and details in one window

  // The look of this document: page, type, colour, header and footer (2026-12-12). Each row saves as it changes.
  // ------------------------------------------------------------------ the Document panel (István 2026-12-12 rework)
  // On top the four choices that make a document: its Kind (what it is and which parts it has), its Style (how dense the pages are),
  // its Theme (how it looks) and its language. Everything else is closed in sections; a section and a row show a dot where they
  // differ from the defaults of this kind, theme and style (Settings > Documents), with Back to the defaults.
  const openSections = new Set();
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const clone = (v) => JSON.parse(JSON.stringify(v));
  function kindOf() { return (choices.kinds || []).some((k) => k.uid === doc.kind) ? doc.kind : "article"; }
  function densityOf() { const d = (doc.look || {}).density; return (choices.densities || []).some((x) => x.uid === d) ? d : (kindOf() === "worksheet" ? "compact" : "normal"); }
  function defaultsNow() { return (((choices.defaults || {})[kindOf()] || {})[styleOf()] || {})[densityOf()] || {}; }
  // after a switch of kind, theme or style every choice still at the old default takes the new one; changed choices stay
  function follow(before) {
    const after = defaultsNow(), L = doc.look;
    Object.keys(after).forEach((k) => { if (k !== "style" && k !== "density" && same(L[k], before[k])) L[k] = clone(after[k]); });
  }
  function segmented(label, list, current, onPick) {
    const box = el("div", "dd-seg"); box.setAttribute("role", "radiogroup"); box.setAttribute("aria-label", label);
    list.forEach((x) => {
      const b = el("button", "dd-seg-btn" + (x.uid === current ? " is-on" : ""), x.name); b.type = "button";
      b.setAttribute("role", "radio"); b.setAttribute("aria-checked", x.uid === current ? "true" : "false");
      b.addEventListener("click", () => { if (x.uid !== current) onPick(x.uid); });
      box.append(b);
    });
    return box;
  }
  const NOT_PRINTED = { worksheet: "Not printed in a worksheet", article: "Not printed in an article", book: "Not printed in a book" };
  const USE_AS = { worksheet: "Use as the defaults for every worksheet", article: "Use as the defaults for every article", book: "Use as the defaults for every book" };
  const OWN = { worksheet: "Texign's own defaults for worksheets", article: "Texign's own defaults for articles", book: "Texign's own defaults for books" };
  function redrawPanel() { const sc = insp.body.parentElement.scrollTop; showDocument(); insp.body.parentElement.scrollTop = sc; }
  // a closed section; `keys` are the look choices it holds, counted when they differ from the defaults
  function section(key, title, rows, keys) {
    rows = rows.filter(Boolean);
    if (!rows.length) return null;
    const d = defaultsNow(), L = doc.look || {};
    const dd = choices.design_defaults || {}, D = doc.design || {};
    const designKeys = (keys || []).filter((k) => k.startsWith("design."));
    const diff = (keys || []).filter((k) => !k.startsWith("design.") && k in d && !same(L[k], d[k]));
    const designDiff = designKeys.map((k) => k.slice(7)).filter((k) => k in dd && D[k] !== dd[k]);
    const count = diff.length + designDiff.length;
    const isOpen = openSections.has(key);
    const box = el("div", "dd-sec" + (isOpen ? " is-open" : ""));
    const head = el("button", "dd-sec-head"); head.type = "button"; head.setAttribute("aria-expanded", isOpen ? "true" : "false");
    head.append(el("span", "dd-sec-title", title), el("span", "spacer"));
    if (count) { const c = el("span", "dd-sec-changed", count === 1 ? t("1 changed") : t("%(a)s changed", { a: count })); c.prepend(el("span", "dd-dot")); head.append(c); }
    head.append(icon(isOpen ? "chevron-down" : "chevron-right"));
    const body = el("div", "dd-sec-body"); body.hidden = !isOpen;
    body.append(...rows);
    if (count) {
      const back = el("button", "btn btn-sm dd-sec-reset", t("Back to the defaults")); back.type = "button";
      back.addEventListener("click", () => { diff.forEach((k) => { L[k] = clone(d[k]); }); designDiff.forEach((k) => { D[k] = dd[k]; }); changed(false); redrawPanel(); });
      body.append(back);
    }
    head.addEventListener("click", () => { if (openSections.has(key)) openSections.delete(key); else openSections.add(key); redrawPanel(); });
    box.append(head, body);
    return box;
  }
  function lookRow(k, label, list) {
    const L = doc.look, d = defaultsNow();
    const row = settingRow(label, picker(label, list || (choices.look || {})[k] || [], L[k], (v) => { L[k] = v; changed(false); redrawPanel(); }));
    if (k in d && !same(L[k], d[k])) row.classList.add("is-changed");
    return row;
  }
  // a design choice (language, notes, colours...) against what Settings > Documents gives a new document
  function designRow(k, label, list) {
    const d = doc.design, dflt = (choices.design_defaults || {})[k];
    const row = settingRow(label, picker(label, list, d[k], (v) => { d[k] = v; changed(false); redrawPanel(); }));
    if (dflt !== undefined && d[k] !== dflt) row.classList.add("is-changed");
    return row;
  }
  function lookSwitch(k, label) {
    const L = doc.look, d = defaultsNow();
    const row = settingRow(label, switchInput(L[k], label, (v) => { L[k] = v; changed(false); redrawPanel(); }));
    if (k in d && !same(L[k], d[k])) row.classList.add("is-changed");
    return row;
  }
  // An exam from the bank: how many variants, how they may repeat questions, the points, printing on both sides (Teaching).
  function examRows() {
    const ex = doc.exam = doc.exam || { variants: 30, overlap: "questions", shuffle: true, total: 100, duplex: true };
    const short = el("div"); short.dataset.ddExamShort = "1";
    drawExamShort(short);
    const sw = (key, label) => switchInput(ex[key], label, (v) => { ex[key] = v; changed(false); });
    return [
      settingRow(t("Variants"), numberInput(ex.variants, t("Variants"), (v) => { ex.variants = Math.max(1, Math.round(v)); fetchBankSoon(); }, 200)),
      settingRow(t("Questions"), picker(t("Questions"), choices.overlaps || [], ex.overlap, (v) => { ex.overlap = v; changed(false); fetchBank(); })),
      settingRow(t("Mix the options"), sw("shuffle", t("Mix the options"))),
      settingRow(t("Total points"), numberInput(ex.total, t("Total points"), (v) => { ex.total = v; }, 10000)),
      settingRow(t("Print on both sides"), sw("duplex", t("Print on both sides"))),
      short,
    ];
  }
  // A worksheet's own settings (István 2026-12-12): the rule that gives the questions their points, where the points show on the sheet
  // (the answer sheet's barem always has them), and how sections and questions are numbered.
  const PT_TYPES = [["choice", "Multiple choice, each"], ["truefalse", "True or false, each"], ["matching", "Matching, each pair"], ["ordering", "Put in order, each"],
    ["cloze", "Fill in the blanks, each blank"], ["short", "Short answer, each"], ["long", "Long answer, each"]];
  function lookNumber(k, label, max) {
    const L = doc.look, d = defaultsNow();
    const row = settingRow(label, numberInput(L[k], label, (v) => { L[k] = v; }, max || 1000));
    if (k in d && !same(L[k], d[k])) row.classList.add("is-changed");
    return row;
  }
  function worksheetKeys(parts) {
    const rule = doc.look.pts_rule || "manual";
    return ["pts_rule", "pts_show", "points", "pts_start", "secnum", "qnumbers", "room", "truefalse"]
      .concat(rule === "each" ? ["pts_each"] : rule === "total" ? ["pts_total"] : rule === "type" ? PT_TYPES.map(([k]) => "pt_" + k) : [])
      .concat(parts.some((x) => x.type === "bank") ? ["exercise", "questions"] : []);
  }
  function worksheetRows(parts) {
    const rule = doc.look.pts_rule || "manual", bank = parts.some((x) => x.type === "bank");
    return [
      lookRow("pts_rule", t("Points")),
      rule === "each" && lookNumber("pts_each", t("Points for each question")),
      rule === "total" && lookNumber("pts_total", t("Total to split")),
      ...(rule === "type" ? PT_TYPES.map(([k, label]) => lookNumber("pt_" + k, t(label))) : []),
      lookNumber("pts_start", t("Points from the start")),
      lookRow("pts_show", t("Show points")),
      lookRow("points", t("Points written as")),
      lookRow("secnum", t("Section numbers")),
      lookRow("qnumbers", t("Question numbers")),
      lookRow("room", t("Room to answer")),
      lookRow("truefalse", t("True or false")),
      bank && lookRow("exercise", t("Bank parts labelled")),
      bank && lookRow("questions", t("Questions in a bank part")),
      choices.teaching && parts.some((x) => x.type === "question") && settingRow(t("Keywords for the bank"), (() => { const i = wordsInput(doc.keywords, t("Keywords"), (v) => { doc.keywords = v; }); i.classList.add("dd-setting-text"); return i; })()),
    ].filter(Boolean);
  }
  function themeList() { return choices.themes.map((th) => ({ uid: th.uid, name: th.name })); }
  function settingsNodes() {
    doc.look = doc.look || {};
    const d = doc.design, opt = choices.design, L = doc.look, kind = kindOf(), book = kind === "book";
    const set = (k) => (v) => { d[k] = v; changed(false); };
    const ruleName = (key, v) => v ? (((choices.rules || {})[key] || []).find((r) => r.uid === v) || { name: v }).name : "";
    const cover = (key, value, label, onSet, inherit, isDate) => window.CoverField({ value, label, inherit, date: isDate,
      rules: (choices.rules || {})[key], presets: (choices.presets || {})[key], onChange: (v) => { onSet(v); changed(false); } });
    const textBox = (value, label, onInput) => { const i = text(value, label, onInput); i.classList.add("dd-setting-text"); return i; };
    const parts = walk();
    const hasQuestions = parts.some((x) => x.type === "question" || x.type === "bank");
    const slot = (key, i, label) => { L[key] = L[key] || ["", "", ""]; return settingRow(label, textBox(L[key][i], label, (v) => { L[key][i] = v; })); };
    const accents = [{ uid: "", name: t("As the colours") }, { uid: "#963A45", name: t("Bordeaux") }, { uid: "#1D4ED8", name: t("Blue") }, { uid: "#15803D", name: t("Green") },
      { uid: "#0F766E", name: t("Teal") }, { uid: "#7E22CE", name: t("Purple") }, { uid: "#C2410C", name: t("Orange") }, { uid: "#374151", name: t("Graphite") }];
    if (L.accent && !accents.some((a) => a.uid === L.accent)) accents.push({ uid: L.accent, name: L.accent });
    const top = el("div", "dd-doc-top");
    const shelf = (label, control) => { const f = el("div", "dd-top-field"); f.append(el("span", "dd-top-label", label), control); return f; };
    top.append(...[
      shelf(t("Kind"), segmented(t("Kind"), choices.kinds || [], kind, (v) => {
        // the theme and style follow the new kind's when they were the old kind's own; picked ones stay
        const was = (choices.starts || {})[kind] || {}, will = (choices.starts || {})[v] || {};
        const moveTheme = styleOf() === was.style, moveDensity = densityOf() === was.density;
        const before = defaultsNow(); doc.kind = v; d.doc_class = v === "book" ? "book" : "article";
        if (moveTheme && will.style) L.style = will.style;
        L.density = moveDensity && will.density ? will.density : densityOf();
        follow(before); changed(true); redrawPanel();
      })),
      shelf(t("Style"), segmented(t("Style"), choices.densities || [], densityOf(), (v) => { const before = defaultsNow(); L.density = v; follow(before); changed(false); redrawPanel(); })),
      settingRow(t("Theme"), picker(t("Theme"), choices.themes_look || [], styleOf(), (v) => { const before = defaultsNow(); L.style = v; follow(before); changed(false); redrawPanel(); })),
      opt.lang && designRow("lang", t("Language"), opt.lang),
    ].filter(Boolean));
    const chapters = ((choices.layouts || {}).chapter || []).map((x) => (x.uid ? x : { uid: "", name: t("As the theme") }));
    return [
      top,
      section("title", t("Title"), [
        settingRow(t("Title"), textBox(doc.title, t("Title"), (v) => { doc.title = v; })),
        settingRow(t("Subtitle"), textBox(doc.subtitle, t("Subtitle"), (v) => { doc.subtitle = v; })),
        settingRow(t("Author"), cover("author", doc.author, t("Author"), (v) => { doc.author = v; }, choices.front.author || "")),
        settingRow(t("Date"), cover("date", doc.date, t("Date"), (v) => { doc.date = v; }, null, true)),
      ], []),
      kind === "worksheet" && section("worksheet", t("Worksheet"), worksheetRows(parts), worksheetKeys(parts)),
      book && hasQuestions && section("questions", t("Questions"), [
        lookRow("points", t("Points written as")), lookRow("room", t("Room to answer")), lookRow("truefalse", t("True or false")),
      ], ["points", "room", "truefalse"]),
      kind === "worksheet" && choices.teaching && parts.some((x) => x.type === "bank") && section("exam", t("Exam variants"), examRows(), []),
      section("page", t("Page"), [lookRow("paper", t("Paper")), lookRow("orientation", t("Orientation")), lookRow("margins", t("Margins")),
        book && opt.sides && designRow("sides", t("Sides"), opt.sides)], ["paper", "orientation", "margins"].concat(book ? ["design.sides"] : [])),
      section("type", t("Font and spacing"), [lookRow("font", t("Font")), lookRow("size", t("Size")), lookRow("spacing", t("Line spacing")), lookRow("emphasis", t("What stands out"))],
        ["font", "size", "spacing", "emphasis"]),
      section("headings", t("Headings"), [lookRow("h1", t("Headings")), lookRow("h2", t("Subheadings")), lookRow("h3", t("Small headings")),
        book && lookRow("chapter", t("Chapter openings"), chapters)], ["h1", "h2", "h3", "chapter"]),
      kind !== "worksheet" && section("notes", t("Notes and citations"), [
        opt.notes && designRow("notes", t("Notes as"), opt.notes),
        opt.citations && designRow("citations", t("Citations"), opt.citations),
      ], ["design.notes", "design.citations"]),
      section("furniture", t("Header and footer"), [
        slot("header", 0, t("Header, left")), slot("header", 1, t("Header, centre")), slot("header", 2, t("Header, right")),
        slot("footer", 0, t("Footer, left")), slot("footer", 1, t("Footer, centre")), slot("footer", 2, t("Footer, right")),
        lookSwitch("first", t("On the first page too")),
        el("p", "dd-hint", t("Write {page}, {pages}, {title}, {author}, {date}, {total} for the points, or {name} for a line to write on.")),
      ], ["header", "footer", "first"]),
      section("colour", t("Colour"), [
        designRow("theme", t("Colours"), themeList()),
        lookRow("accent", t("Accent"), accents),
        lookSwitch("print", t("Print friendly")),
        settingRow(t("Watermark"), textBox(L.watermark, t("Watermark"), (v) => { L.watermark = v; })),
      ], ["design.theme", "accent", "print", "watermark"]),
      book && section("cover", t("Cover and colophon"), [
        opt.cover && settingRow(t("Cover"), picker(t("Cover"), opt.cover.filter((x) => x.uid !== "none"), d.cover === "none" ? "modern" : d.cover, set("cover"))),
        ...choices.details.filter((f) => f.key !== "author").map((f) =>
          settingRow(t(f.label), cover(f.key, (doc.details || {})[f.key], t(f.label), (v) => { doc.details = doc.details || {}; if (v) doc.details[f.key] = v; else delete doc.details[f.key]; },
            ruleName(f.key, choices.front[f.key])))),
      ], []),
    ].filter(Boolean);
  }

  // ------------------------------------------------------------------ parts dragged on the pages (István 2026-12-12)

  // A part is dragged on the paper as in the parts list: over the top half of a part it goes before it, over the bottom half after
  // it, over the middle of a section into it. Where it cannot go (a fourth level, a cover in a section) the list refuses it.
  const pagesBox = $("[data-dd-pages]");
  const DRAG = "application/x-dd-part";
  function pageZone(target, e) {
    const at = locate(target.dataset.part);
    const r = target.getBoundingClientRect(), y = (e.clientY - r.top) / r.height;
    if (at && at.m.type === "section" && r.height > 60 && e.clientY - r.top > 24 && r.bottom - e.clientY > 24) return "in";
    return y < 0.5 ? "before" : "after";
  }
  function clearPageDrops() { $$(".is-pdrop-before, .is-pdrop-after, .is-pdrop-in", pagesBox).forEach((x) => x.classList.remove("is-pdrop-before", "is-pdrop-after", "is-pdrop-in")); }
  pagesBox.addEventListener("dragstart", (e) => {
    const p = e.target.closest && e.target.closest("[data-part]");
    if (!p || !locate(p.dataset.part)) return;
    e.dataTransfer.setData(DRAG, dragIds(p.dataset.part)); e.dataTransfer.effectAllowed = "move";
    p.classList.add("is-dragging");
  });
  pagesBox.addEventListener("dragend", () => { $$(".is-dragging", pagesBox).forEach((x) => x.classList.remove("is-dragging")); clearPageDrops(); });
  pagesBox.addEventListener("dragover", (e) => {
    if (!e.dataTransfer.types.includes(DRAG)) return;
    const p = e.target.closest && e.target.closest("[data-part]");
    e.preventDefault(); e.dataTransfer.dropEffect = "move";
    clearPageDrops();
    if (p) p.classList.add("is-pdrop-" + pageZone(p, e));
  });
  pagesBox.addEventListener("dragleave", (e) => { if (!pagesBox.contains(e.relatedTarget)) clearPageDrops(); });
  pagesBox.addEventListener("drop", (e) => {
    const id = e.dataTransfer.getData(DRAG);
    if (!id) return;
    e.preventDefault(); clearPageDrops();
    const p = e.target.closest && e.target.closest("[data-part]");
    if (!p) { put(id, doc.modules, doc.modules.length); return; }
    if (id.split(",").includes(p.dataset.part)) return;
    const z = pageZone(p, e), here = locate(p.dataset.part);
    if (!here) return;
    if (z === "in") put(id, here.m.children, here.m.children.length);
    else put(id, here.list, here.i + (z === "after" ? 1 : 0));
  });

  // ------------------------------------------------------------------ export

  document.querySelectorAll("[data-dd-export]").forEach((a) => a.addEventListener("click", async (e) => {
    e.preventDefault();
    clearTimeout(saveTimer);
    await save();
    location.href = `/documents/doc/export?format=${a.dataset.ddExport}&path=${encodeURIComponent(path)}`;
  }));
  async function print(what) {
    if (!root.dataset.ready) { if (window.ccToast) window.ccToast({ message: t("TeX Live is not installed on the server, so the document cannot be printed yet."), variant: "error" }); return; }
    clearTimeout(saveTimer);
    if (what !== "answers") what = choices.teaching && walk().some((x) => x.type === "bank") ? "exam" : "";
    let job;
    try {
      const out = await (await api("/documents/doc/build", { path, doc, what })).json();
      job = out.job; doc.printed = out.printed;
    } catch (e) { return toast(e.message); }
    // Printing tells its progress in toasts (István 2026-12-12), never in the page.
    const name = doc.title + (what === "answers" ? " · " + t("answer sheet") : what === "exam" ? " · " + t("every variant") : "");
    toast(t("Printing %(a)s: it takes a few seconds.", { a: name }));
    for (let i = 0; i < 200; i++) {
      await new Promise((r) => setTimeout(r, 1500 + i * 100));
      let j;
      try { j = await (await fetch(`/documents/jobs/${job}`)).json(); } catch (e) { continue; }
      if (j.state === "done") {
        const file = `/documents/jobs/${job}/file`;
        if (window.ccToast) window.ccToast({ message: t("%(a)s is printed.", { a: name }), duration: 12000,
          actionLabel: what === "exam" ? t("Download the ZIP") : t("Open the PDF"), onAction: () => window.open(file, "_blank", "noopener") });
        return;
      }
      if (j.state === "failed") {
        if (window.ccToast) window.ccToast({ message: t("%(a)s could not be printed: %(b)s", { a: name, b: j.error || t("see Builds") }), variant: "error", duration: 12000 });
        return;
      }
    }
  }
  document.querySelectorAll("[data-dd-print]").forEach((b) => b.addEventListener("click", () => print(b.dataset.ddPrint)));

  // ------------------------------------------------------------------ start

  function drawAll() {
    [...picked].forEach((x) => { if (!locate(x)) picked.delete(x); });
    if (picked.size === 1) { open = [...picked][0]; picked.clear(); }
    drawModules(); drawPages();
    if (picked.size) showPicked(); else if (open && locate(open)) openPart(open); else showDocument();
  }
  const placeRoot = () => root.style.setProperty("--dd-top", Math.max(0, root.getBoundingClientRect().top + window.scrollY) + "px");
  placeRoot();
  window.addEventListener("resize", placeRoot);
  // On a narrow screen the pages start at the width there is.
  const roomy = $("[data-dd-pages]").clientWidth;
  if (roomy && roomy < 620) zoom = Math.max(0.5, Math.round(((roomy - 32) / 560) * 100) / 100);
  // Both side panels fold with their chevrons; the choice is kept in this browser.
  $$("[data-dd-fold]").forEach((b) => {
    const side = b.dataset.ddFold, key = "dd-fold-" + side, label = b.getAttribute("aria-label");
    const unfold = side === "left" ? t("Show the parts") : t("Show the settings");
    const set = (shut) => {
      root.classList.toggle("is-" + side + "-folded", shut);
      b.setAttribute("aria-expanded", shut ? "false" : "true");
      b.title = shut ? unfold : label; b.setAttribute("aria-label", shut ? unfold : label);
      try { localStorage.setItem(key, shut ? "1" : ""); } catch (e) { /* private mode */ }
    };
    let saved = "";
    try { saved = localStorage.getItem(key) || ""; } catch (e) { /* private mode */ }
    set(saved === "1");
    b.addEventListener("click", () => set(!root.classList.contains("is-" + side + "-folded")));
  });
  (async function start() {
    try { choices = await (await api("/documents/doc/choices")).json(); } catch (e) { toast(e.message); }
    if (pendingQuestion) {
      const holder = walk().find((x) => x.type === "question" && x.item.id === pendingQuestion);
      if (holder) open = holder.id;
    }
    drawAll();
    fetchBank();
    drawUndo();
    if (pendingQuestion) setTimeout(() => { pendingQuestion = ""; }, 400);
    $("[data-dd-saved]").textContent = t("Saved in %(a)s", { a: path.split("/").slice(-1)[0] });
  })();
})();
