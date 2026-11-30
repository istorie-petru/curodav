// The editor page of the Curodav Notes Android app: the web's Tiptap editor and block conversion, with a narrow bridge to
// the native app. The app draws the bars and sheets; this page holds the text, the block handle and the endnote list.
// It has no network access of its own: pictures are answered by the app.
import { create, forceConvert } from "../src/index.js";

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
    loading = false;
    send("loaded", { readOnly: handle.readOnly, reasons: handle.reasons });
    report();
  },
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
  insertLink,
  insertPicture(src, alt) {
    editor().chain().focus().insertContent({ type: "figure", attrs: { data: { images: [{ src, alt: alt || "" }], columns: 1, width: 100, caption: "", credit: "", numbered: false } } }).run();
  },
  outline: () => JSON.stringify(outline()),
  goTo(pos) {
    const dom = editor().view.nodeDOM(pos);
    if (dom && dom.scrollIntoView) dom.scrollIntoView({ block: "start", behavior: "smooth" });
  },
  focus() { if (editor() && !handle.readOnly) editor().commands.focus("end"); },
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

// Leaving the app must not lose the last words.
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
app.ready();
