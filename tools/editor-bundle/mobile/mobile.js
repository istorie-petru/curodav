// The editor page of the Curodav Notes Android app. Writing happens in the web's Markdown editor (CodeMirror, phone
// settings); the web's Tiptap document underneath turns the text into the stored blocks and is shown, read only, as the
// Read view. The app draws the bars and sheets. The page has no network access of its own: pictures and lists come from the app.
import { create, forceConvert, Names, toMarkdown, markdownToDoc, loadDoc } from "../src/index.js";
import { createRaw, slashItems, matchSlash } from "../src/raw.js";
import { taskBoxes } from "./tasks.js";
import { undoDepth, redoDepth, undo, redo, indentMore, indentLess } from "@codemirror/commands";

const app = window.NotesBridge || { ready() {}, changed() {}, state() {}, tapped() {}, pick() {} };
const mount = document.getElementById("editor");
const footer = document.getElementById("endnotes");
let handle = null;
let labels = {};
let timer = null;
let loading = false;

const send = (what, data) => app.tapped(what, JSON.stringify(data || {}));
const editor = () => handle && handle.editor;

function flush() {
  applyNow();
  if (timer) clearTimeout(timer);
  timer = null;
  if (handle && !handle.readOnly && !loading) app.changed(JSON.stringify(handle.blocks()));
}

function changed() {
  if (loading) return;
  if (timer) clearTimeout(timer);
  timer = setTimeout(flush, 350);
}

// ---- Endnotes: numbered by the order of their markers, listed under the text; a tap opens the app's sheet ----

function endnotes() {
  const found = [];
  editor().state.doc.descendants((node, pos) => {
    if (node.type.name === "endnote") found.push({ pos, node, bag: node.attrs.bag });
  });
  return found;
}

const plain = (html) => {
  const box = document.createElement("div");
  box.innerHTML = html || "";
  return box.textContent;
};

function pendingText(bag) {
  try {
    const cite = JSON.parse(bag["data-cite"]);
    const page = cite.page ? `, ${cite.page}` : "";
    return `Waiting to be written: ${labels[cite.uid] || "a source"}${page}`;
  } catch (err) {
    return "Waiting to be written";
  }
}

function paintNotes() {
  // While writing, the endnotes are in the text itself.
  if (writing()) { footer.hidden = true; return; }
  const all = endnotes();
  footer.replaceChildren();
  footer.hidden = !all.length;
  if (!all.length) return;
  const heading = document.createElement("div");
  heading.className = "m-notes-heading";
  heading.textContent = "Endnotes";
  const list = document.createElement("ol");
  all.forEach((n) => {
    const li = document.createElement("li");
    li.id = "fn-" + n.bag["data-note-id"];
    if (n.bag["data-cite"]) {
      li.textContent = pendingText(n.bag);
      li.className = "is-pending";
    } else li.textContent = plain(n.bag["data-note"]) || "Empty note";
    li.addEventListener("click", () => openNote(n.bag["data-note-id"]));
    list.appendChild(li);
  });
  footer.append(heading, list);
}

function openNote(id) {
  const found = endnotes().find((n) => n.bag["data-note-id"] === id);
  if (!found) return;
  editor().commands.blur();
  send("endnote", { id, note: found.bag["data-note"] || "", kind: found.bag["data-footnote-kind"] || "", data: found.bag["data-footnote-data"] || "", cite: found.bag["data-cite"] || "" });
}

function setNote(id, attrs) {
  const found = endnotes().find((n) => n.bag["data-note-id"] === id);
  if (!found) return;
  const bag = Object.assign({}, found.bag);
  Object.keys(attrs).forEach((name) => {
    if (attrs[name] === null) delete bag[name];
    else bag[name] = attrs[name];
  });
  editor().view.dispatch(editor().state.tr.setNodeMarkup(found.pos, null, Object.assign({}, found.node.attrs, { bag })));
}

function removeNote(id) {
  const found = endnotes().find((n) => n.bag["data-note-id"] === id);
  if (found) editor().view.dispatch(editor().state.tr.delete(found.pos, found.pos + found.node.nodeSize));
}

const newId = () => "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function insertEndnote(cite) {
  const id = newId();
  const bag = { class: "cdx-footnote-ref", "data-note-id": id, "data-note": "", contenteditable: "false" };
  if (cite) bag["data-cite"] = JSON.stringify(cite);
  editor().chain().focus().insertContent({ type: "endnote", attrs: { bag, inner: "" } }).run();
  if (!cite) openNote(id);
}

// ---- Links to notes and entries, as the web writes them ----

function insertLink(item) {
  let html;
  if (item.kind === "entry") {
    html = `<data class="cdx-mention" data-kind="entry" value="entry:${escape(item.uid)}" contenteditable="false">${escape(item.title)}</data>`;
  } else {
    html = `<span class="cdx-wikilink" contenteditable="false" data-target-uid="${escape(item.uid)}" data-target-title="${escape(item.title)}" data-target-note-type="${escape(item.note_type || "")}" data-target-color="${escape(item.color || "gray")}" data-target-icon="${escape(item.icon || "file-text")}">${escape(item.title)}</span>`;
  }
  editor().chain().focus().insertContent(html + "&nbsp;").run();
}

// ---- Blocks: the handle beside the block in use ----

const handleButton = document.getElementById("handle");

function currentBlock() {
  const { $from } = editor().state.selection;
  const index = $from.depth ? $from.index(0) : Math.min($from.index(0), editor().state.doc.childCount - 1);
  let pos = 0;
  for (let i = 0; i < index; i++) pos += editor().state.doc.child(i).nodeSize;
  const node = editor().state.doc.maybeChild(index);
  return node ? { index, pos, node } : null;
}

function placeHandle() {
  if (!handle || handle.readOnly || !editor().isFocused) {
    handleButton.hidden = true;
    return;
  }
  const block = currentBlock();
  const dom = block && editor().view.nodeDOM(block.pos);
  if (!dom || !dom.getBoundingClientRect) {
    handleButton.hidden = true;
    return;
  }
  handleButton.hidden = false;
  handleButton.style.top = `${dom.getBoundingClientRect().top + window.scrollY}px`;
}

function moveBlock(from, to) {
  const { state, view } = editor();
  const doc = state.doc;
  if (from === to || from < 0 || to < 0 || from >= doc.childCount || to >= doc.childCount) return;
  const nodes = [];
  doc.forEach((node) => nodes.push(node));
  const [moved] = nodes.splice(from, 1);
  nodes.splice(to, 0, moved);
  let pos = 0;
  for (let i = 0; i < to; i++) pos += nodes[i].nodeSize;
  const tr = state.tr.replaceWith(0, doc.content.size, nodes);
  tr.setSelection(state.selection.constructor.near(tr.doc.resolve(Math.min(pos + 1, tr.doc.content.size))));
  view.dispatch(tr.scrollIntoView());
}

// Dragging the handle moves the block; a tap without moving opens the block's menu in the app.
let drag = null;
const line = document.getElementById("dropline");

handleButton.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  const block = currentBlock();
  if (!block) return;
  handleButton.setPointerCapture(e.pointerId);
  drag = { from: block.index, to: block.index, y: e.clientY, moved: false };
});
handleButton.addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.moved && Math.abs(e.clientY - drag.y) < 12) return;
  drag.moved = true;
  const doc = editor().state.doc;
  let pos = 0;
  let to = doc.childCount - 1;
  let edge = 0;
  for (let i = 0; i < doc.childCount; i++) {
    const dom = editor().view.nodeDOM(pos);
    const box = dom.getBoundingClientRect();
    edge = box.bottom;
    if (e.clientY < box.top + box.height / 2) {
      to = i > drag.from ? i - 1 : i;
      edge = box.top;
      break;
    }
    pos += doc.child(i).nodeSize;
  }
  drag.to = to;
  line.hidden = false;
  line.style.top = `${edge + window.scrollY}px`;
  if (e.clientY < 80) window.scrollBy(0, -14);
  else if (e.clientY > window.innerHeight - 60) window.scrollBy(0, 14);
});
function endDrag(cancelled) {
  if (!drag) return;
  line.hidden = true;
  const done = drag;
  drag = null;
  if (cancelled) return;
  if (done.moved) moveBlock(done.from, done.to);
  else send("block", { index: done.from, count: editor().state.doc.childCount, type: currentBlock().node.type.name });
}
handleButton.addEventListener("pointerup", () => endDrag(false));
handleButton.addEventListener("pointercancel", () => endDrag(true));

const TURN = {
  paragraph: (c) => c.clearNodes(),
  h1: (c) => c.clearNodes().setHeading({ level: 1 }),
  h2: (c) => c.clearNodes().setHeading({ level: 2 }),
  h3: (c) => c.clearNodes().setHeading({ level: 3 }),
  bullet: (c) => c.clearNodes().toggleBulletList(),
  ordered: (c) => c.clearNodes().toggleOrderedList(),
  check: (c) => c.clearNodes().toggleTaskList(),
  quote: (c) => c.clearNodes().toggleBlockquote(),
  code: (c) => c.clearNodes().toggleCodeBlock(),
};

const INSERT = {
  callout: { type: "callout", attrs: { type: "note" }, content: [{ type: "calloutTitle" }, { type: "calloutMessage" }] },
  timeline: { type: "timeline", content: [{ type: "timelineItem", content: [{ type: "timelineDate" }, { type: "timelineTitle" }, { type: "timelineDescription" }] }] },
};

function addBlock(kind) {
  const block = currentBlock();
  const e = editor();
  // A new empty line goes after the block in use, and becomes what was asked for.
  if (block && !(block.node.type.name === "paragraph" && !block.node.content.size)) {
    const after = block.pos + block.node.nodeSize;
    e.chain().insertContentAt(after, { type: "paragraph" }).setTextSelection(after + 1).run();
  }
  const chain = e.chain().focus();
  if (TURN[kind]) TURN[kind](chain).run();
  else if (INSERT[kind]) chain.insertContent(INSERT[kind]).run();
  else if (kind === "table") chain.insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run();
  else if (kind === "divider") chain.setHorizontalRule().run();
  else chain.run();
}

const commands = {
  undo: (c) => c.undo(),
  redo: (c) => c.redo(),
  bold: (c) => c.toggleBold(),
  italic: (c) => c.toggleItalic(),
  underline: (c) => c.toggleUnderline(),
  strike: (c) => c.toggleStrike(),
  code: (c) => c.toggleCode(),
  indent: (c) => (editor().isActive("taskList") ? c.sinkListItem("taskItem") : c.sinkListItem("listItem")),
  outdent: (c) => (editor().isActive("taskList") ? c.liftListItem("taskItem") : c.liftListItem("listItem")),
  rowAfter: (c) => c.addRowAfter(),
  rowDelete: (c) => c.deleteRow(),
  columnAfter: (c) => c.addColumnAfter(),
  columnDelete: (c) => c.deleteColumn(),
  tableDelete: (c) => c.deleteTable(),
};

function command(name, arg) {
  const e = editor();
  if (!e || handle.readOnly) return;
  if (writing()) { textCommand(name, arg); report(); return; }
  const block = currentBlock();
  if (commands[name]) commands[name](e.chain().focus()).run();
  else if (name === "turn" && TURN[arg]) TURN[arg](e.chain().focus()).run();
  else if (name === "add") addBlock(arg);
  else if (name === "color") {
    const chain = e.chain().focus().unsetMark("textColor");
    if (arg) chain.setMark("textColor", { class: `nb-tc-${arg}` });
    chain.run();
  } else if (name === "link") {
    const chain = e.chain().focus().extendMarkRange("link");
    if (arg) chain.setLink({ href: arg }).run();
    else chain.unsetLink().run();
  } else if (block && name === "moveUp") moveBlock(block.index, block.index - 1);
  else if (block && name === "moveDown") moveBlock(block.index, block.index + 1);
  else if (block && name === "duplicate") {
    // A copied endnote gets its own id, so each marker keeps its own note.
    const copy = block.node.toJSON();
    (function renew(n) {
      // (toJSON hands out the node's own attrs, so they are copied, never changed.)
      if (n.type === "endnote") n.attrs = Object.assign({}, n.attrs, { bag: Object.assign({}, n.attrs.bag, { "data-note-id": newId() }) });
      (n.content || []).forEach(renew);
    })(copy);
    e.chain().focus().insertContentAt(block.pos + block.node.nodeSize, copy).run();
  } else if (block && name === "delete") {
    e.chain().focus().deleteRange({ from: block.pos, to: block.pos + block.node.nodeSize }).run();
  }
  report();
}

function report() {
  const e = editor();
  if (!e) return;
  if (writing()) { reportText(); return; }
  app.state(JSON.stringify({
    bold: e.isActive("bold"), italic: e.isActive("italic"), underline: e.isActive("underline"), link: e.getAttributes("link").href || "",
    list: e.isActive("bulletList") || e.isActive("orderedList") || e.isActive("taskList"), table: e.isActive("table"),
    undo: e.can().undo(), redo: e.can().redo(), focused: e.isFocused,
    selection: e.state.doc.textBetween(e.state.selection.from, e.state.selection.to, " ").slice(0, 200),
  }));
}

function outline() {
  const found = [];
  let pos = 0;
  editor().state.doc.forEach((node) => {
    if (node.type.name === "heading") found.push({ pos, level: node.attrs.level, text: node.textContent });
    pos += node.nodeSize;
  });
  return found;
}

window.CurodavMobile = {
  load(blocks, options) {
    loading = true;
    if (handle) handle.editor.destroy();
    mount.replaceChildren();
    labels = (options && options.labels) || {};
    names = new Names((options && options.names) || {});
    lists = { sources: (options && options.sources) || [] };
    handle = create(mount, blocks, changed);
    const e = handle.editor;
    if (options && options.reading) e.setEditable(!handle.readOnly);
    e.on("update", () => {
      paintNotes();
      placeHandle();
      const { $from } = e.state.selection;
      // "[[" opens the app's link picker in place of the two brackets.
      if (e.isFocused && $from.parent.isTextblock && $from.parent.textBetween(Math.max(0, $from.parentOffset - 2), $from.parentOffset) === "[[") {
        e.chain().deleteRange({ from: $from.pos - 2, to: $from.pos }).run();
        send("pick", { what: "link" });
      }
      report();
    });
    e.on("selectionUpdate", () => { placeHandle(); report(); });
    e.on("focus", () => { placeHandle(); report(); });
    e.on("blur", () => { setTimeout(placeHandle, 150); report(); flush(); });
    e.view.dom.addEventListener("nb-add-figure", () => send("pick", { what: "picture" }));
    e.view.dom.addEventListener("nb-add-endnote", () => insertEndnote(null));
    e.view.dom.addEventListener("nb-open-link", () => send("pick", { what: "url", href: e.getAttributes("link").href || "" }));
    paintNotes();
    openText(!(options && options.reading) && !handle.readOnly);
    loading = false;
    send("loaded", { readOnly: handle.readOnly, reasons: handle.reasons });
    report();
  },
  /** Read shows the note as it will look; leaving it returns to the text at the same place. */
  read(on) { openText(!on && !handle.readOnly); report(); },
  names(next) { names = new Names(next || {}); },
  markdown: () => (raw && writing() ? raw.getText() : handle ? toMarkdown(editor(), names).text : ""),
  sources(next) { lists.sources = next || []; },
  command,
  flush,
  labels(next) { labels = next || {}; if (handle) paintNotes(); },
  blocks: () => (handle ? JSON.stringify(handle.blocks()) : "[]"),
  convert: (blocks) => JSON.stringify(forceConvert(blocks)),
  insertEndnote: (cite) => insertEndnote(cite),
  setNote: (id, html) => setNote(id, { "data-note": html }),
  // A generated citation turned back into plain text, or marked to be written again.
  editNote: (id, attrs) => setNote(id, attrs),
  removeNote,
  insertLink(item) { if (writing()) typeAtCaret(item.kind === "entry" ? `[[${item.title}]]` : `[[${item.title}]]`); else insertLink(item); },
  insertPicture(src, alt) {
    if (writing()) { typeLine(`![${(alt || "").replace(/[\[\]\\]/g, "")}](${src})`); return; }
    editor().chain().focus().insertContent({ type: "figure", attrs: { data: { images: [{ src, alt: alt || "" }], columns: 1, width: 100, caption: "", credit: "", numbered: false } } }).run();
  },
  outline: () => JSON.stringify(outline()),
  goTo(pos) {
    const dom = editor().view.nodeDOM(pos);
    if (dom && dom.scrollIntoView) dom.scrollIntoView({ block: "start", behavior: "smooth" });
  },
  focus() { if (writing()) raw.focus(); else if (editor() && !handle.readOnly) editor().commands.focus("end"); },
  theme(vars) { Object.keys(vars).forEach((k) => document.documentElement.style.setProperty(k, vars[k])); document.documentElement.setAttribute("data-theme", vars.dark ? "dark" : "light"); },
};

// A tap on a marker or a link opens it in the app; while writing, the same tap only places the caret in plain text.
document.addEventListener("click", (event) => {
  const target = event.target.closest && event.target.closest("sup.cdx-footnote-ref, .cdx-wikilink, data.cdx-mention, .ProseMirror a[href]");
  if (!target) return;
  event.preventDefault();
  if (target.matches("sup.cdx-footnote-ref")) openNote(target.getAttribute("data-note-id"));
  else if (target.matches(".cdx-wikilink")) send("open", { type: "note", uid: target.getAttribute("data-target-uid"), title: target.getAttribute("data-target-title") });
  else if (target.matches("data.cdx-mention")) {
    const [type, uid] = (target.getAttribute("value") || "").split(":");
    send("open", { type, uid, title: target.textContent });
  } else send("open", { type: "url", href: target.getAttribute("href") });
}, true);

// ---- Writing: the note as Markdown text ----

const textBox = document.getElementById("text");
let raw = null;
let names = new Names();
let lists = { sources: [] };
let applyTimer = null;

const writing = () => !!raw && !textBox.hidden;
const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}+/gu, "").toLowerCase();
const escapeName = (text) => text.replace(/[\[\]\\]/g, (c) => "\\" + c);

// The text goes into the document underneath after a pause, and from there to the app as blocks.
function applyText() {
  clearTimeout(applyTimer);
  applyTimer = null;
  if (!raw || !handle) return;
  loadDoc(editor(), markdownToDoc(raw.getText(), names));
  changed();
}

function applyNow() {
  if (applyTimer) applyText();
}

function matches(rows, query, limit = 12) {
  const q = fold(query);
  return rows.filter((r) => fold(r.label).includes(q)).slice(0, limit);
}

// The lists come from the app's offline copy, so completion works without a connection.
async function complete(kind, query) {
  if (kind === "slash") return matchSlash(slashItems({ figure: () => send("pick", { what: "picture" }) }), query);
  if (kind === "link") {
    const notes = Object.values(names.notes).map((n) => ({ label: n.title, detail: n.note_type || "", apply: escapeName(n.title) }));
    const entries = Object.values(names.entries).map((t) => ({ label: t, detail: "Entry", apply: escapeName(t) }));
    return matches(notes.concat(entries), query);
  }
  if (kind === "contact") return matches(Object.values(names.contacts).map((c) => ({ label: c, apply: escapeName(c) })), query);
  if (kind === "item") {
    const tasks = Object.values(names.tasks).map((t) => ({ label: t, detail: "Task", apply: escapeName(t) }));
    const events = Object.values(names.events).map(([t, d]) => ({ label: t, detail: d || "Event", apply: escapeName(t) + (d ? ", " + d : "") }));
    return matches(tasks.concat(events), query);
  }
  if (kind === "cite") {
    // A source not cited before has no handle yet: its id goes in, and the server gives it a handle when the note is saved.
    const rows = lists.sources.map((s) => {
      const handleName = names.handles[s.uid] || "";
      return { label: handleName ? "@" + handleName : s.title, detail: handleName ? s.title : s.detail || "", apply: handleName || s.uid, words: s.title + " " + (s.detail || "") + " " + handleName };
    });
    const q = fold(query);
    return rows.filter((r) => fold(r.words).includes(q)).slice(0, 12).map(({ words, ...r }) => r);
  }
  return [];
}

function openText(on) {
  if (on) {
    const md = toMarkdown(editor(), names);
    if (!raw) {
      raw = createRaw(textBox, {
        mobile: true,
        extensions: [taskBoxes],
        text: md.text,
        onChange() {
          clearTimeout(applyTimer);
          applyTimer = setTimeout(applyText, 400);
          reportText();
        },
        onCaret: reportText,
        complete,
      });
    } else raw.setText(md.text, md.cursor);
    textBox.hidden = false;
    document.body.classList.add("nb-raw");
    mount.hidden = true;
    footer.hidden = true;
    handleButton.hidden = true;
  } else {
    applyNow();
    textBox.hidden = true;
    document.body.classList.remove("nb-raw");
    mount.hidden = false;
    editor().setEditable(false);
    paintNotes();
  }
}

function reportText() {
  if (!raw) return;
  const view = raw.view;
  const line = view.state.doc.lineAt(view.state.selection.main.head).text;
  app.state(JSON.stringify({
    bold: false, italic: false, underline: false, link: "", list: /^\s*(?:[-*+]|\d+[.)])\s/.test(line), table: /^\s*\|/.test(line),
    undo: undoDepth(view.state) > 0, redo: redoDepth(view.state) > 0, focused: view.hasFocus,
    selection: view.state.sliceDoc(view.state.selection.main.from, view.state.selection.main.to).slice(0, 200),
  }));
}

function wrapSelection(open, close = open) {
  const view = raw.view;
  const { from, to } = view.state.selection.main;
  const inner = view.state.sliceDoc(from, to);
  const before = view.state.sliceDoc(from - open.length, from);
  const after = view.state.sliceDoc(to, to + close.length);
  if (before === open && after === close) {
    view.dispatch({ changes: [{ from: from - open.length, to: from }, { from: to, to: to + close.length }], selection: { anchor: from - open.length, head: to - open.length } });
  } else {
    view.dispatch({ changes: { from, to, insert: open + inner + close }, selection: inner ? { anchor: from + open.length, head: to + open.length } : { anchor: from + open.length } });
  }
  view.focus();
}

// The marker at the start of the caret's line is turned to the next one in the cycle (heading, then list).
function cycleLine(cycle) {
  const view = raw.view;
  const line = view.state.doc.lineAt(view.state.selection.main.head);
  const m = /^(\s*)(#{1,6} |[-*+] \[[ xX]\] |[-*+] |\d+[.)] )?/.exec(line.text);
  const now = (m[2] || "").replace(/^\d+\)/, "1.").replace(/^\d+\./, "1.").replace(/^[*+]/, "-").replace(/\[[xX]\]/, "[ ]");
  const next = cycle[(cycle.indexOf(now) + 1) % cycle.length];
  const from = line.from + m[1].length;
  view.dispatch({ changes: { from, to: from + (m[2] || "").length, insert: next } });
  view.focus();
}

function typeAtCaret(text) {
  const view = raw.view;
  const { from, to } = view.state.selection.main;
  view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: from + text.length }, scrollIntoView: true, userEvent: "input" });
  view.focus();
}

// A block of its own: on an empty line it goes there, otherwise on a new paragraph after the caret's line.
function typeLine(text) {
  const view = raw.view;
  const line = view.state.doc.lineAt(view.state.selection.main.head);
  const insert = line.text.trim() ? "\n\n" + text + "\n" : text + "\n";
  const from = line.text.trim() ? line.to : line.from;
  view.dispatch({ changes: { from, to: line.text.trim() ? line.to : line.to, insert }, selection: { anchor: from + insert.length }, scrollIntoView: true, userEvent: "input" });
  view.focus();
}

const TEXT = {
  undo: () => undo(raw.view),
  redo: () => redo(raw.view),
  bold: () => wrapSelection("**"),
  italic: () => wrapSelection("*"),
  underline: () => wrapSelection("[", "]{.underline}"),
  strike: () => wrapSelection("~~"),
  highlight: () => wrapSelection("=="),
  code: () => wrapSelection("`"),
  heading: () => cycleLine(["# ", "## ", "### ", ""]),
  list: () => cycleLine(["- ", "1. ", "- [ ] ", ""]),
  indent: () => indentMore(raw.view),
  outdent: () => indentLess(raw.view),
  slash: () => raw.openSlash(),
  cite: () => { typeAtCaret("[@"); raw.startCompletion(); },
  wikilink: () => { typeAtCaret("[["); raw.startCompletion(); },
  endnote: () => { raw.openSlash(); typeAtCaret("endnote"); raw.startCompletion(); },
};

function textCommand(name, arg) {
  if (TEXT[name]) TEXT[name]();
  else if (name === "color" && arg) wrapSelection("[", `]{.${arg}}`);
  else if (name === "link") {
    const view = raw.view;
    const { from, to } = view.state.selection.main;
    const label = view.state.sliceDoc(from, to) || "link";
    const insert = `[${label}](${arg || ""})`;
    view.dispatch({ changes: { from, to, insert }, selection: { anchor: arg ? from + insert.length : from + insert.length - 1 } });
    view.focus();
  } else if ((name === "add" || name === "turn") && ADD[arg]) typeLine(ADD[arg]);
}

// The app's Add and Turn into sheets, written as their Markdown (the same templates as the slash menu).
const ADD = {
  paragraph: "", h1: "# ", h2: "## ", h3: "### ", bullet: "- ", ordered: "1. ", check: "- [ ] ", quote: "> ", code: "```\n\n```",
  callout: "> [!note] Title\n> ", timeline: "::: timeline dates\n- Date: Title\n  Description\n:::",
  table: "| Column | Column | Column |\n|---|---|---|\n|  |  |  |\n|  |  |  |", divider: "***",
};

// Leaving the app must not lose the last words.
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
app.ready();
