// Notes as Curodav Markdown: the Tiptap document to and from Markdown text. Mirrors webapp/src/notebook_markdown.py block for
// block, so the editor and the server write the same text. References are written by name through a `Names` lookup.
// Dialect: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/.
import { DOMParser as PMDOMParser } from "@tiptap/pm/model";
import { COLORS, Context, Reader, atomRun, escapeAttr, escapeHtml, escapedAt, firstUnescaped, markKind, markValue, merge, runsToHtml, textRun, unescape, writeRuns } from "./mdinline.js";

const CALLOUT_TYPES = ["note", "tip", "warning", "danger", "important"];
const CALLOUT_ALIASES = { info: "note", abstract: "note", summary: "note", tldr: "note", todo: "note", example: "note", question: "note", help: "note", faq: "note", hint: "tip", success: "tip", check: "tip", done: "tip", caution: "warning", attention: "warning", failure: "danger", fail: "danger", missing: "danger", error: "danger", bug: "danger" };
const RULES = { stars: "***", line: "---", dots: "___" };
const CITE_KINDS = new Set(["page_citation", "ibidem", "opere_citato", "confer", "apud", "passim", "idem"]);
const SINGLE_KINDS = new Set(["page_citation", "confer", "idem", "passim", "ibidem", "opere_citato"]);
const MODE_OF_KIND = { confer: "cf.", idem: "idem", passim: "passim", apud: "apud" };
const REF = String.raw`[\w:.-]+?(?:@[\w-]+)?`;
const CITE = new RegExp(String.raw`^\[(?:(full|cf\.|idem|passim|apud)\s+)?@(${REF})(?:\s+in\s+@(${REF}))?(?:,\s*((?:[^\]\\]|\\.)*?))?\s*\]([\s\S]*)$`);

const BLANK = /^[ \t]*$/;
const HEADING = /^(#{1,6})(?:[ \t]+(.*?))?[ \t]*$/;
const FENCE = /^(`{3,}|~{3,})[ \t]*([\w+#.-]*)[ \t]*$/;
const RULE = /^[ \t]{0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$/;
const LIST_ITEM = /^([ \t]*)([-*+]|\d{1,9}[.)])(?:[ \t]+(.*?)|)[ \t]*$/;
const TASK = /^\[([ xX])\](?:[ \t]+(.*)|)$/;
const TABLE_SEP = /^[ \t]*\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/;
const DIV_OPEN = /^:::[ \t]*(\w+)(.*)$/;
const DIV_CLOSE = /^:::[ \t]*$/;
const DEFINITION = /^\[\^([^\]\s]+)\]:[ \t]?(.*)$/;
const WIDTHS = /^\{widths=([\d, ]+)\}[ \t]*$/;
const IMAGE = /^!\[((?:[^\]\\]|\\.)*)\]\((?:<([^<>\n]*)>|([^\s()]*))(?:[ \t]+"((?:[^"\\]|\\.)*)")?\)(?:\{(\d{1,3})%\})?/;
const OBSIDIAN_IMAGE = /^!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]/;

// Spaces and tabs only: a non-breaking space is part of the text, as on the server.
const trimWs = (s) => String(s).replace(/^[ \t]+|[ \t]+$/g, "");
const fold = (text) => String(text || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
const expandTabs = (s) => s.replace(/\t/g, "    ");

// Lookups both ways, as notebook_markdown_names.Names. Maps go from an id to its name (events: to [title, date]).
export class Names {
  constructor({ notes = {}, entries = {}, contacts = {}, tasks = {}, events = {}, handles = {} } = {}) {
    Object.assign(this, { notes, entries, contacts, tasks, events, handles });
    this.back = {};
  }

  reverse(kind) {
    if (!this.back[kind]) {
      const source = {
        notes: Object.fromEntries(Object.entries(this.notes).map(([u, n]) => [u, n.title])),
        entries: this.entries, contacts: this.contacts, tasks: this.tasks, handles: this.handles,
        events: Object.fromEntries(Object.entries(this.events).map(([u, [t, d]]) => [u, d ? `${t}, ${d}` : t])),
      }[kind];
      const back = {};
      for (const [uid, name] of Object.entries(source)) if (!(fold(name) in back)) back[fold(name)] = uid;
      this.back[kind] = back;
    }
    return this.back[kind];
  }

  noteTitle(uid, fallback) { return (this.notes[uid] || {}).title || fallback; }
  entryTerm(uid, fallback) { return this.entries[uid] || fallback; }

  linkTarget(title) {
    let uid = this.reverse("notes")[fold(title)];
    if (uid) return ["doc", uid, this.notes[uid]];
    uid = this.reverse("entries")[fold(title)];
    if (uid) return ["entry", uid, {}];
    return ["doc", "", {}];
  }

  label(kind, uid, fallback) {
    if (kind === "contact") return this.contacts[uid] || fallback;
    if (kind === "task") return this.tasks[uid] || fallback;
    if (kind === "event") {
      const [title, date] = this.events[uid] || [fallback, ""];
      return date ? `${title}, ${date}` : title;
    }
    if (kind === "entry") return this.entries[uid] || fallback;
    return fallback;
  }

  find(kind, label) {
    const table = { contact: "contacts", task: "tasks", event: "events", entry: "entries" }[kind];
    return table ? this.reverse(table)[fold(label)] || "" : "";
  }

  handle(ref) { return this.handles[ref] || ref; }
  ref(handle) { return this.reverse("handles")[fold(handle)] || handle; }
}

// ---- Tiptap content -> runs ----

const MARK_NAMES = { bold: "bold", italic: "italic", strike: "strike", code: "code", underline: "underline", subscript: "sub", superscript: "sup" };

function runMarks(marks) {
  const out = [];
  for (const mark of marks) {
    const name = mark.type.name;
    if (MARK_NAMES[name]) out.push(MARK_NAMES[name]);
    else if (name === "link" && mark.attrs.href) out.push("link:" + mark.attrs.href);
    else if (name === "textColor") {
      const m = /nb-(?:hl|tc)-(\w+)/.exec(mark.attrs.class || "");
      out.push("color:" + (m && COLORS.includes(m[1]) ? m[1] : "yellow"));
    }
  }
  return out;
}

function htmlText(inner) {
  const box = document.createElement("div");
  box.innerHTML = inner || "";
  return box.textContent.replace(/[ \t\r\n\f]+/g, " ");
}

export function nodeRuns(node) {
  const runs = [];
  node.forEach((child) => {
    const marks = runMarks(child.marks);
    const name = child.type.name;
    if (child.isText) runs.push(textRun(child.text, marks));
    else if (name === "hardBreak") runs.push(atomRun("br", marks));
    else if (name === "endnote") runs.push(atomRun("note", marks, { attrs: child.attrs.bag || {} }));
    else if (name === "wikilink") {
      const bag = child.attrs.bag || {};
      runs.push(atomRun("wikilink", marks, { uid: bag["data-target-uid"] || "", title: bag["data-target-title"] || "", heading: bag["data-target-heading"] || "", label: htmlText(child.attrs.inner) }));
    } else if (name === "mention") {
      const bag = child.attrs.bag || {};
      const value = bag.value || "";
      const colon = value.indexOf(":");
      runs.push(atomRun("mention", marks, { kind: bag["data-kind"] || value.slice(0, colon), uid: colon === -1 ? "" : value.slice(colon + 1), label: htmlText(child.attrs.inner), date: bag["data-date"] || "" }));
    }
  });
  return merge(runs);
}

function htmlRuns(schema, markup) {
  if (!markup) return [];
  const box = document.createElement("div");
  box.innerHTML = markup;
  const paragraph = PMDOMParser.fromSchema(schema).parse(box, { topNode: schema.nodes.paragraph.create() });
  return nodeRuns(paragraph);
}

const plainText = (runs) => runs.filter((r) => r.atom === undefined).map((r) => r.text).join("");

// ---- Document -> Markdown ----

const bracketEscape = (text) => text.replace(/([\\[\]])/g, "\\$1");

function wikilinkText(title, heading, text) {
  let target = title.replace(/([\\[\]|#])/g, "\\$1");
  if (heading) target += "#" + heading.replace(/([\\[\]|])/g, "\\$1");
  const alias = text.trim();
  return alias && alias !== title ? `[[${target}|${bracketEscape(alias)}]]` : `[[${target}]]`;
}

function cite(mode, refs, page, comment) {
  const p = String(page || "").trim().replace(/([\\\]])/g, "\\$1");
  return `[${mode}${refs}` + (p ? `, ${p}` : "") + "]" + (comment || "");
}

function imageText(image, caption) {
  const src = image.src || "";
  const dest = /[\s()<>]/.test(src) ? `<${src}>` : src;
  const title = caption ? ' "' + caption.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"' : "";
  return `![${bracketEscape(image.alt || "")}](${dest}${title})`;
}

class DocWriter {
  constructor(schema, names) {
    Object.assign(this, { schema, names, notes: [], last: null, used: new Set(), previous: null });
    this.atom = (run) => this.writeAtom(run);
  }

  runs(runs, ctx) { return writeRuns(runs, new Context(ctx), this.atom); }
  inline(node, ctx) { return this.runs(nodeRuns(node), ctx); }
  html(markup, ctx) { return this.runs(htmlRuns(this.schema, markup), ctx); }

  writeAtom(run) {
    if (run.atom === "note") {
      this.notes.push(this.definition(run.attrs));
      return `[^${this.notes.length}]`;
    }
    if (run.atom === "wikilink") return wikilinkText(this.names.noteTitle(run.uid, run.title || run.label), run.heading || "", run.label.trim() !== run.title ? run.label : "");
    if (run.atom === "mention") {
      const text = run.label.trim();
      if (run.kind === "icon") return run.uid ? `:${run.uid}:` : "";
      const fallback = run.kind === "event" && run.date ? `${text}, ${run.date}` : text;
      const label = bracketEscape(this.names.label(run.kind, run.uid, fallback));
      if (run.kind === "contact") return `@[${label}]`;
      if (run.kind === "task" || run.kind === "event") return `$[${label}]`;
      return wikilinkText(this.names.entryTerm(run.uid, text), "", "");
    }
    return "";
  }

  definition(attrs) {
    const kind = attrs["data-footnote-kind"] || "";
    const comment = attrs["data-note-comment"] || "";
    if (attrs["data-cite"]) {
      let spec = {};
      try { spec = JSON.parse(attrs["data-cite"]); } catch (err) { spec = {}; }
      const mode = !spec.mode || spec.mode === "auto" ? "" : spec.mode + " ";
      let refs = `@${this.names.handle(spec.uid || "")}`;
      if (spec.secondary) refs += ` in @${this.names.handle(spec.secondary)}`;
      return cite(mode, refs, spec.page || "", comment);
    }
    if (CITE_KINDS.has(kind)) {
      let data = {};
      try { data = JSON.parse(attrs["data-footnote-data"] || "{}"); } catch (err) { data = {}; }
      const page = String(data.page || "");
      if (kind === "apud") {
        const pair = data.citations || {};
        const original = (pair.original || {}).uid || "";
        const secondary = (pair.secondary || {}).uid || "";
        [original, secondary].filter(Boolean).forEach((u) => this.used.add(u));
        this.last = null;
        return cite("apud ", `@${this.names.handle(original)} in @${this.names.handle(secondary)}`, page, comment);
      }
      const uid = (data.citation || {}).uid || "";
      const auto = this.last === uid ? "ibidem" : this.used.has(uid) ? "opere_citato" : "page_citation";
      const mode = MODE_OF_KIND[kind] || (kind === "page_citation" && auto !== "page_citation" ? "full" : "");
      this.last = SINGLE_KINDS.has(kind) ? uid : null;
      this.used.add(uid);
      return cite(mode ? mode + " " : "", `@${this.names.handle(uid)}`, page, comment);
    }
    this.last = null;
    return this.html(attrs["data-note"] || "", { brk: "\\\n    ", lineStart: false });
  }

  block(node) {
    const text = this.blockText(node);
    if (!/List$/.test(node.type.name) && text.replace(/[ \t\n]/g, "")) this.previous = null;
    return text;
  }

  blockText(node) {
    const name = node.type.name;
    const attrs = node.attrs;
    switch (name) {
      case "paragraph":
        return this.inline(node, {});
      case "heading": {
        const text = this.inline(node, { brk: "<br>", lineStart: false });
        return "#".repeat(Math.max(1, Math.min(5, attrs.level || 2))) + (text ? " " + text : "");
      }
      case "bulletList":
      case "orderedList":
      case "taskList": {
        const alternate = this.previous === name;
        this.previous = alternate ? `${name}+` : name;
        return this.list(node, 0, alternate).join("\n");
      }
      case "blockquote":
        return this.quote(node);
      case "callout": {
        const type = CALLOUT_TYPES.includes(attrs.type) ? attrs.type : "note";
        const title = attrs.hideTitle ? "" : this.inline(node.child(0), { brk: "<br>", lineStart: false });
        const lines = [`> [!${type}]` + (title ? " " + title : "")];
        const message = this.inline(node.child(1), { brk: "\\\n> " });
        if (message) lines.push("> " + message);
        return lines.join("\n");
      }
      case "codeBlock": {
        const code = node.textContent;
        const longest = Math.max(0, ...[...code.matchAll(/^[ \t]*(`{3,})/gm)].map((m) => m[1].length));
        const fence = "`".repeat(Math.max(3, longest + 1));
        const language = attrs.language || "";
        return `${fence}${language === "plaintext" ? "" : language}\n${code}\n${fence}`;
      }
      case "horizontalRule":
        return RULES[attrs.style] || "***";
      case "table":
        return this.table(node);
      case "timeline":
        return this.timeline(node);
      case "figure":
        return this.figure(attrs.data || {});
      default:
        return node.isTextblock ? this.inline(node, {}) : "";
    }
  }

  // A list right after another of the same kind uses `+` or `1)`, so a reader does not join the two.
  list(node, indent, alternate = false) {
    const lines = [];
    const task = node.type.name === "taskList";
    const ordered = node.type.name === "orderedList";
    let number = ordered ? node.attrs.start || 1 : 1;
    node.forEach((item) => {
      const marker = ordered ? `${number}${alternate ? ")" : "."}` : alternate ? "+" : "-";
      number += 1;
      const box = task ? (item.attrs.checked ? "[x] " : "[ ] ") : "";
      const pad = " ".repeat(indent + marker.length + 1);
      const paragraphs = [];
      const nested = [];
      item.forEach((child) => (/List$/.test(child.type.name) ? nested : paragraphs).push(child));
      const runs = [];
      paragraphs.forEach((p, k) => {
        if (k) runs.push(atomRun("br"), atomRun("br"));
        runs.push(...nodeRuns(p));
      });
      const content = this.runs(runs, { brk: "\\\n" + pad, lineStart: !box });
      lines.push(`${" ".repeat(indent)}${marker} ${box}${content}`.replace(/[ \t]+$/, ""));
      nested.forEach((list) => lines.push(...this.list(list, indent + marker.length + 1)));
    });
    return lines;
  }

  quote(node) {
    const color = node.attrs.color || "blue";
    const lines = color === "blue" ? [] : [`> [!quote|${color}]`];
    const paragraphs = [];
    let caption = "";
    node.forEach((child) => {
      if (child.type.name === "quoteCaption") caption = this.inline(child, { brk: "<br>", lineStart: false });
      else {
        const text = this.inline(child, { brk: "\\\n> ", quote: true });
        if (text) paragraphs.push(text);
      }
    });
    paragraphs.forEach((text, k) => {
      if (k) lines.push(">");
      lines.push("> " + text);
    });
    if (caption) lines.push("> -- " + caption);
    return lines.join("\n") || ">";
  }

  table(node) {
    const rows = [];
    node.forEach((row) => {
      const cells = [];
      row.forEach((cell) => cells.push(cell));
      rows.push(cells);
    });
    if (!rows.length) return "";
    const width = Math.max(...rows.map((r) => r.length));
    const text = rows.map((r) => r.map((cell) => this.inline(cell.firstChild || cell, { brk: "<br>", lineStart: false, cell: true })).concat(Array(width - r.length).fill("")));
    const withHeadings = rows[0][0] && rows[0][0].type.name === "tableHeader" && text[0].some(Boolean);
    const head = withHeadings ? text[0] : Array(width).fill("");
    const body = withHeadings ? text.slice(1) : text;
    const first = rows[0];
    const sep = Array.from({ length: width }, (_, c) => ({ left: ":---", center: ":---:", right: "---:" })[(first[c] && first[c].attrs.align) || ""] || "---");
    const row = (r) => "|" + r.map((c) => (c ? ` ${c} ` : " ")).join("|") + "|";
    const lines = [row(head), "|" + sep.join("|") + "|", ...body.map(row)];
    const widths = Array.from({ length: width }, (_, c) => (first[c] && first[c].attrs.colwidth && first[c].attrs.colwidth[0]) || 0);
    if (widths.some(Boolean)) lines.push("{widths=" + widths.join(",") + "}");
    return lines.join("\n");
  }

  timeline(node) {
    const { color, showDates } = node.attrs;
    const lines = ["::: timeline" + (showDates ? " dates" : "") + (COLORS.includes(color) ? ` ${color}` : "")];
    node.forEach((item) => {
      let date = item.child(0).textContent.trim().replace(/: /g, "\\: ");
      if (date.endsWith(":")) date = date.slice(0, -1) + "\\:";
      const titleRuns = nodeRuns(item.child(1));
      const title = this.runs(titleRuns, { brk: "<br>", lineStart: false });
      let line;
      if (date) line = `- ${date}:` + (title ? ` ${title}` : "");
      else line = title.includes(":") ? `- : ${title}` : title ? `- ${title}` : "-";
      lines.push(line);
      const desc = item.childCount > 2 ? this.inline(item.child(2), { brk: "\\\n  " }) : "";
      if (desc) lines.push("  " + desc);
    });
    lines.push(":::");
    return lines.join("\n");
  }

  figure(data) {
    const images = Array.isArray(data.images) ? data.images : data.url ? [{ src: data.url, alt: "" }] : [];
    const width = Number(data.width) || 100;
    const captionRuns = htmlRuns(this.schema, data.caption || "");
    const plainCaption = captionRuns.every((r) => r.atom === undefined && !r.marks.size);
    const captionText = plainText(captionRuns).trim();
    if (images.length === 1 && !plainText(htmlRuns(this.schema, data.credit || "")).trim() && !data.numbered && plainCaption) {
      return imageText(images[0], captionText) + (width !== 100 ? `{${width}%}` : "");
    }
    const lines = ["::: figure" + (width !== 100 ? ` ${width}%` : "") + (data.numbered ? " numbered" : "")];
    const columns = Math.max(1, Math.min(Number(data.columns) || 1, images.length || 1));
    for (let start = 0; start < images.length; start += columns) lines.push(images.slice(start, start + columns).map((img) => imageText(img, "")).join(" "));
    const caption = this.runs(captionRuns, { quote: true });
    const credit = this.html(data.credit || "", { brk: "<br>", lineStart: false });
    if (caption || credit) {
      lines.push("");
      if (caption) lines.push(caption);
      if (credit) lines.push("-- " + credit);
    }
    lines.push(":::");
    return lines.join("\n");
  }
}

// With `out`, `out.offsets[i]` is where top-level node i starts in the text (-1 when it writes nothing, like an empty paragraph).
export function docToMarkdown(doc, names = new Names(), out = null) {
  const writer = new DocWriter(doc.type.schema, names);
  const parts = [];
  const offsets = [];
  let at = 0;
  doc.forEach((node) => {
    const text = writer.block(node);
    if (text.replace(/[ \t\n]/g, "")) {
      offsets.push(at);
      at += text.length + 2;
      parts.push(text);
    } else offsets.push(-1);
  });
  if (writer.notes.length) parts.push(writer.notes.map((text, n) => `[^${n + 1}]: ${text}`.replace(/ +$/, "")).join("\n"));
  if (out) out.offsets = offsets;
  return parts.length ? parts.join("\n\n") + "\n" : "";
}

// ---- Markdown -> document (ProseMirror JSON) ----

const RUN_MARKS = { bold: "bold", italic: "italic", strike: "strike", code: "code", underline: "underline", sub: "subscript", sup: "superscript" };
const ORDER = ["link", "bold", "italic", "strike", "code", "underline", "sub", "sup", "color"];

class DocReader {
  constructor(names, definitions) {
    Object.assign(this, { names, definitions, count: 0 });
    this.reader = new Reader(new Set(Object.keys(definitions)));
  }

  inline(text) {
    const out = [];
    for (const run of this.reader.read(text)) {
      const marks = [...run.marks].sort((a, b) => ORDER.indexOf(markKind(a)) - ORDER.indexOf(markKind(b))).map((m) => {
        const kind = markKind(m);
        if (kind === "link") return { type: "link", attrs: { href: markValue(m) } };
        if (kind === "color") return { type: "textColor", attrs: { class: "nb-hl-" + markValue(m) } };
        return { type: RUN_MARKS[kind] };
      });
      const node = run.atom === undefined ? { type: "text", text: run.text } : this.atomNode(run);
      if (!node) continue;
      if (marks.length) node.marks = marks;
      out.push(node);
    }
    return out;
  }

  html(text) {
    return runsToHtml(this.reader.read(text), (run) => (run.atom === "ref" ? "" : this.atomHtml(run)));
  }

  atomHtml(run) {
    const node = this.atomNode(run);
    if (!node || !node.attrs) return "";
    const tag = node.type === "endnote" ? "sup" : node.type === "wikilink" ? "span" : "data";
    return `<${tag} ${Object.entries(node.attrs.bag).map(([k, v]) => `${k}="${escapeAttr(v)}"`).join(" ")}>${node.attrs.inner}</${tag}>`;
  }

  atomNode(run) {
    if (run.atom === "br") return { type: "hardBreak" };
    if (run.atom === "ref") return this.marker(this.definitions[run.label]);
    if (run.atom === "wikilink") {
      const [target, uid, info] = this.names.linkTarget(run.title);
      const text = run.label || run.title;
      if (target === "entry") return this.chip("entry", uid, text);
      const bag = { class: "cdx-wikilink", contenteditable: "false", "data-target-uid": uid, "data-target-title": run.title, "data-target-note-type": info.note_type || "", "data-target-color": info.color || "", "data-target-icon": info.icon || "" };
      if (run.heading) bag["data-target-heading"] = run.heading;
      return { type: "wikilink", attrs: { bag, inner: escapeHtml(text) } };
    }
    if (run.atom === "mention") {
      const label = run.label + (run.date ? `, ${run.date}` : "");
      const uid = this.names.find(run.kind, label);
      if (!uid && run.kind === "event") {
        const task = this.names.find("task", label);
        if (task) return this.chip("task", task, label);
      }
      return this.chip(run.kind, uid, run.label, run.date || "");
    }
    return null;
  }

  chip(kind, uid, text, date = "") {
    const bag = { class: "cdx-mention", "data-kind": kind, value: `${kind}:${uid}` };
    if (date) bag["data-date"] = date;
    bag.contenteditable = "false";
    return { type: "mention", attrs: { bag, inner: escapeHtml(text) } };
  }

  marker(definition) {
    this.count += 1;
    const bag = { class: "cdx-footnote-ref", "data-note-id": `md-${this.count}` };
    const m = CITE.exec(definition.trim());
    if (m) {
      const spec = { mode: m[1] || "auto", uid: this.names.ref(m[2]), secondary: m[3] ? this.names.ref(m[3]) : "", page: unescape(m[4] || "").trim() };
      Object.assign(bag, { "data-note": "", "data-cite": JSON.stringify(spec) });
      if (m[5]) bag["data-note-comment"] = m[5];
    } else {
      bag["data-note"] = runsToHtml(this.reader.read(definition), (run) => (run.atom === "ref" ? "" : this.atomHtml(run)));
    }
    return { type: "endnote", attrs: { bag, inner: "" } };
  }

  paragraph(text) {
    const content = this.inline(text);
    return content.length ? { type: "paragraph", content } : { type: "paragraph" };
  }

  field(type, text) {
    const content = this.inline(text);
    return content.length ? { type, content } : { type };
  }

  blocks(lines, top = false) {
    const out = [];
    let i = 0;
    while (i < lines.length) {
      if (BLANK.test(lines[i])) {
        i += 1;
        continue;
      }
      for (const parse of [this.fence, this.div, this.heading, this.rule, this.quote, this.table, this.list, this.para]) {
        const result = parse.call(this, lines, i);
        if (result) {
          const [found, next] = result;
          const made = Array.isArray(found) ? found : found ? [found] : [];
          if (top) made.forEach(() => this.spans.push([i, Math.min(next, lines.length)]));
          out.push(...made);
          i = next;
          break;
        }
      }
    }
    return out;
  }

  fence(lines, i) {
    const m = FENCE.exec(lines[i]);
    if (!m) return null;
    const close = new RegExp("^[ \\t]{0,3}" + (m[1][0] === "`" ? "`" : "~") + `{${m[1].length},}[ \\t]*$`);
    const code = [];
    i += 1;
    while (i < lines.length && !close.test(lines[i])) code.push(lines[i++]);
    const text = code.join("\n");
    return [{ type: "codeBlock", attrs: { language: m[2] || "plaintext" }, ...(text ? { content: [{ type: "text", text }] } : {}) }, i + 1];
  }

  div(lines, i) {
    const m = DIV_OPEN.exec(lines[i]);
    if (!m) return null;
    const name = m[1].toLowerCase();
    const options = m[2].split(/\s+/).filter(Boolean);
    const inner = [];
    i += 1;
    while (i < lines.length && !DIV_CLOSE.test(lines[i])) inner.push(lines[i++]);
    i += 1;
    if (name === "timeline") return [this.timelineDiv(inner, options), i];
    if (name === "figure") return [this.figureDiv(inner, options), i];
    return [this.blocks(inner), i];
  }

  heading(lines, i) {
    const m = HEADING.exec(lines[i]);
    if (!m) return null;
    return [{ ...this.field("heading", m[2] || ""), attrs: { level: Math.min(5, m[1].length) } }, i + 1];
  }

  rule(lines, i) {
    if (!RULE.test(lines[i])) return null;
    return [{ type: "horizontalRule", attrs: { style: { "*": "stars", "-": "line", _: "dots" }[lines[i].trim()[0]] } }, i + 1];
  }

  quote(lines, i) {
    if (!lines[i].replace(/^ +/, "").startsWith(">")) return null;
    const body = [];
    while (i < lines.length && lines[i].replace(/^ +/, "").startsWith(">")) body.push(lines[i++].replace(/^[ \t]*>[ \t]?/, ""));
    const head = /^\[!(\w+)(?:\|(\w+))?\][-+]?[ \t]*(.*)$/.exec(body[0]);
    if (head) {
      let kind = head[1].toLowerCase();
      const rest = body.slice(1);
      if (kind === "quote" || kind === "cite") return [this.plainQuote((head[3] ? [head[3]] : []).concat(rest), COLORS.includes(head[2]) ? head[2] : "blue"), i];
      kind = CALLOUT_TYPES.includes(kind) ? kind : CALLOUT_ALIASES[kind] || "note";
      const title = trimWs(head[3]);
      return [{ type: "callout", attrs: { type: kind, hideTitle: !title }, content: [this.field("calloutTitle", title), this.field("calloutMessage", joined(rest))] }, i];
    }
    return [this.plainQuote(body, "blue"), i];
  }

  plainQuote(body, color) {
    let lines = body.slice();
    while (lines.length && BLANK.test(lines[lines.length - 1])) lines.pop();
    let caption = null;
    if (lines.length) {
      const m = /^(?:--|—|―)[ \t]+(.*)$/.exec(lines[lines.length - 1]);
      if (m) {
        caption = m[1];
        lines.pop();
      }
    }
    const paragraphs = [];
    let current = [];
    for (const line of lines) {
      if (BLANK.test(line)) {
        if (current.length) paragraphs.push(current);
        current = [];
      } else current.push(trimWs(line));
    }
    if (current.length) paragraphs.push(current);
    const content = paragraphs.map((p) => this.paragraph(p.join("\n")));
    if (!content.length) content.push({ type: "paragraph" });
    if (caption !== null) content.push(this.field("quoteCaption", caption));
    return { type: "blockquote", attrs: { color }, content };
  }

  table(lines, i) {
    if (!lines[i].includes("|") || i + 1 >= lines.length || !TABLE_SEP.test(lines[i + 1]) || !lines[i + 1].includes("|")) return null;
    const head = cells(lines[i]);
    const aligns = cells(lines[i + 1]);
    const width = head.length;
    const rows = [];
    i += 2;
    while (i < lines.length && lines[i].includes("|") && !BLANK.test(lines[i])) rows.push(cells(lines[i++]).concat(Array(width).fill("")).slice(0, width));
    const withHeadings = head.some((c) => c.trim());
    const content = (withHeadings ? [head] : []).concat(rows);
    const align = aligns.slice(0, width).map((spec) => {
      spec = spec.trim();
      if (spec.startsWith(":") && spec.endsWith(":")) return "center";
      if (spec.startsWith(":")) return "left";
      if (spec.endsWith(":")) return "right";
      return null;
    });
    let widths = null;
    if (i < lines.length) {
      const m = WIDTHS.exec(lines[i]);
      if (m) {
        widths = (m[1].match(/\d+/g) || []).map(Number).slice(0, width);
        i += 1;
      }
    }
    if (!content.length) content.push(Array(width).fill(""));
    const tableRows = content.map((row, r) => ({
      type: "tableRow",
      content: row.map((cell, c) => ({
        type: withHeadings && r === 0 ? "tableHeader" : "tableCell",
        attrs: { colspan: 1, rowspan: 1, colwidth: widths && widths[c] ? [widths[c]] : null, align: align[c] || null },
        content: [this.paragraph(cell)],
      })),
    }));
    return [{ type: "table", content: tableRows }, i];
  }

  list(lines, i) {
    if (!LIST_ITEM.test(lines[i])) return null;
    const [list, next] = this.items(lines, i, null);
    return [list, next];
  }

  items(lines, i, parentIndent) {
    const first = LIST_ITEM.exec(lines[i]);
    const indent = expandTabs(first[1]).length;
    const kind = style(first);
    const bullet = first[2][first[2].length - 1];
    const items = [];
    while (i < lines.length) {
      const m = LIST_ITEM.exec(lines[i]);
      if (BLANK.test(lines[i])) {
        let j = i;
        while (j < lines.length && BLANK.test(lines[j])) j += 1;
        const next = j < lines.length ? LIST_ITEM.exec(lines[j]) : null;
        if (next && expandTabs(next[1]).length >= indent && (expandTabs(next[1]).length > indent || (style(next) === kind && next[2].endsWith(bullet)))) {
          i = j;
          continue;
        }
        break;
      }
      if (!m) {
        const lead = lines[i].length - lines[i].replace(/^[ \t]+/, "").length;
        if (items.length && lead > indent) {
          items[items.length - 1].lines.push(trimWs(lines[i]));
          i += 1;
          continue;
        }
        break;
      }
      const d = expandTabs(m[1]).length;
      if (d < indent || (parentIndent !== null && d <= parentIndent)) break;
      if (d > indent && items.length) {
        const [child, next] = this.items(lines, i, indent);
        items[items.length - 1].children.push(child);
        i = next;
        continue;
      }
      if (style(m) !== kind || !m[2].endsWith(bullet)) break;
      let content = m[3] || "";
      let checked = false;
      if (kind === "checklist") {
        const box = TASK.exec(content);
        checked = box[1].toLowerCase() === "x";
        content = box[2] || "";
      }
      items.push({ lines: [content], checked, start: kind === "ordered" ? parseInt(m[2], 10) : 1, children: [] });
      i += 1;
    }
    const type = kind === "checklist" ? "taskList" : kind === "ordered" ? "orderedList" : "bulletList";
    const list = {
      type,
      content: items.map((item) => ({
        type: kind === "checklist" ? "taskItem" : "listItem",
        ...(kind === "checklist" ? { attrs: { checked: item.checked } } : {}),
        content: [this.paragraph(item.lines.join("\n")), ...item.children],
      })),
    };
    if (kind === "ordered") list.attrs = { start: items[0].start };
    return [list, i];
  }

  para(lines, i) {
    const para = [];
    while (i < lines.length && !BLANK.test(lines[i])) {
      const line = lines[i];
      if (para.length && (FENCE.test(line) || HEADING.test(line) || line.replace(/^ +/, "").startsWith(">") || DIV_OPEN.test(line) || RULE.test(line) || LIST_ITEM.test(line))) break;
      para.push(trimWs(line));
      i += 1;
    }
    const figure = this.figureLines(para);
    return [figure || this.paragraph(para.join("\n")), i];
  }

  imageRows(lines) {
    const rows = [];
    for (const line of lines) {
      const pieces = [];
      let rest = trimWs(line);
      while (rest) {
        const m = IMAGE.exec(rest) || OBSIDIAN_IMAGE.exec(rest);
        if (!m) return null;
        pieces.push(m);
        rest = rest.slice(m[0].length).replace(/^[ \t]+/, "");
      }
      rows.push(pieces);
    }
    return rows;
  }

  imageData(m) {
    if (m.length === 2) return { src: m[1].trim(), alt: "" };
    return { src: unescape(m[2] !== undefined ? m[2] : m[3]), alt: unescape(m[1]) };
  }

  figureLines(para) {
    const rows = para.length ? this.imageRows(para) : null;
    if (!rows || !rows[0].length) return null;
    const images = rows.flat().map((m) => this.imageData(m));
    let caption = "";
    let width = 100;
    if (images.length === 1 && rows[0][0].length > 2) {
      const m = rows[0][0];
      caption = escapeHtml(unescape(m[4] || ""));
      width = m[5] ? Number(m[5]) : 100;
    }
    return { type: "figure", attrs: { data: { images, columns: rows[0].length, width, caption, credit: "", numbered: false } } };
  }

  figureDiv(inner, options) {
    const widthOpt = options.find((o) => /^\d{1,3}%$/.test(o));
    const width = widthOpt ? Number(widthOpt.slice(0, -1)) : 100;
    const imageLines = [];
    let i = 0;
    while (i < inner.length && !BLANK.test(inner[i])) imageLines.push(inner[i++]);
    const rows = this.imageRows(imageLines) || [];
    const images = rows.flat().map((m) => this.imageData(m));
    const rest = inner.slice(i);
    while (rest.length && BLANK.test(rest[rest.length - 1])) rest.pop();
    let credit = "";
    if (rest.length) {
      const m = /^--[ \t]+(.*)$/.exec(trimWs(rest[rest.length - 1]));
      if (m) {
        credit = this.html(m[1]);
        rest.pop();
      }
    }
    const caption = this.html(joined(rest));
    return { type: "figure", attrs: { data: { images, columns: rows.length ? Math.max(1, rows[0].length) : 1, width, caption, credit, numbered: options.includes("numbered") } } };
  }

  timelineDiv(inner, options) {
    const items = [];
    for (const line of inner) {
      if (BLANK.test(line)) continue;
      const m = /^-(?:[ \t]+(.*)|)$/.exec(line);
      if (m && !/^[ \t]/.test(line)) {
        const [date, title] = splitDate(m[1] || "");
        items.push({ date: unescape(date), title, desc: [] });
      } else if (items.length) items[items.length - 1].desc.push(trimWs(line));
    }
    if (!items.length) items.push({ date: "", title: "", desc: [] });
    const color = options.find((o) => COLORS.includes(o)) || "";
    return {
      type: "timeline",
      attrs: { color, showDates: options.includes("dates") },
      content: items.map((item) => ({
        type: "timelineItem",
        content: [
          item.date ? { type: "timelineDate", content: [{ type: "text", text: item.date }] } : { type: "timelineDate" },
          this.field("timelineTitle", item.title),
          ...(item.desc.length ? [this.field("timelineDescription", item.desc.join("\n"))] : []),
        ],
      })),
    };
  }
}

function joined(lines) {
  const out = lines.map((l) => trimWs(l));
  while (out.length && !out[out.length - 1]) out.pop();
  while (out.length && !out[0]) out.shift();
  return out.join("\n");
}

function splitDate(text) {
  if (text.startsWith(": ") || text === ":") return ["", text.slice(2)];
  let i = 0;
  while (i < text.length) {
    if (text[i] === "\\") {
      i += 2;
      continue;
    }
    if (text[i] === ":" && (i + 1 === text.length || text[i + 1] === " ")) return [text.slice(0, i).trim(), text.slice(i + 2)];
    i += 1;
  }
  return ["", text];
}

function cells(line) {
  let inner = trimWs(line);
  if (inner.startsWith("|")) inner = inner.slice(1);
  if (inner.endsWith("|") && !escapedAt(inner, inner.length - 1)) inner = inner.slice(0, -1);
  const out = [];
  let current = "";
  for (let i = 0; i < inner.length; i++) {
    if (inner[i] === "\\" && i + 1 < inner.length) {
      current += inner[i + 1] === "|" ? "|" : inner.slice(i, i + 2);
      i += 1;
    } else if (inner[i] === "|") {
      out.push(trimWs(current));
      current = "";
    } else current += inner[i];
  }
  out.push(trimWs(current));
  return out;
}

function style(m) {
  if (TASK.test(m[3] || "")) return "checklist";
  return /\d/.test(m[2][0]) ? "ordered" : "unordered";
}

function definitions(lines) {
  const body = [];
  const kept = [];
  const notes = {};
  let i = 0;
  let fence = null;
  while (i < lines.length) {
    const line = lines[i];
    const f = FENCE.exec(line);
    if (f && fence === null) fence = f[1];
    else if (fence && new RegExp("^[ \\t]{0,3}" + (fence[0] === "`" ? "`" : "~") + `{${fence.length},}[ \\t]*$`).test(line)) fence = null;
    const d = fence === null ? DEFINITION.exec(line) : null;
    if (!d) {
      body.push(line);
      kept.push(i);
      i += 1;
      continue;
    }
    const text = [d[2]];
    i += 1;
    while (i < lines.length) {
      if (/^(?: {2,}|\t)\S/.test(lines[i])) text.push(trimWs(lines[i++]));
      else if (BLANK.test(lines[i]) && i + 1 < lines.length && /^(?: {2,}|\t)\S/.test(lines[i + 1])) {
        text.push("");
        i += 1;
      } else break;
    }
    if (!(d[1] in notes)) notes[d[1]] = text.join("\n").replace(/^\n+|\n+$/g, "");
  }
  return [body, notes, kept];
}

// With `out`, `out.ranges[i]` is the [start, end) of the text that made top-level node i.
export function markdownToDoc(markdown, names = new Names(), out = null) {
  const text = String(markdown || "").replace(/\r\n?/g, "\n");
  const lines = text.split("\n");
  const [body, notes, kept] = definitions(lines);
  const starts = [];
  let at = 0;
  for (const line of lines) {
    starts.push(at);
    at += line.length + 1;
  }
  const reader = new DocReader(names, notes);
  reader.spans = [];
  const content = reader.blocks(body, true);
  if (out) out.ranges = reader.spans.map(([a, b]) => [starts[kept[a]], starts[kept[b - 1]] + lines[kept[b - 1]].length]);
  return { type: "doc", content: content.length ? content : [{ type: "paragraph" }] };
}

// Where the caret goes when the view switches: the same block, after the same visible text.
function nodeStartOf(doc, index) {
  let pos = 0;
  for (let i = 0; i < index; i++) pos += doc.child(i).nodeSize;
  return pos;
}

export function markdownCursor(doc, markdown, offsets, pmPos) {
  const index = Math.min(doc.resolve(Math.min(pmPos, doc.content.size)).index(0), doc.childCount - 1);
  let k = index;
  while (k >= 0 && offsets[k] < 0) k -= 1;
  if (k < 0) return 0;
  const start = offsets[k];
  const nextStart = offsets.slice(k + 1).find((o) => o >= 0);
  const end = nextStart === undefined ? markdown.length : nextStart;
  if (k !== index) return Math.max(start, end - 2);
  const node = doc.child(k);
  const inside = Math.max(0, Math.min(pmPos - nodeStartOf(doc, k) - 1, node.content.size));
  const prefix = node.textBetween(0, inside, "\n", "\ufffc");
  let j = start;
  for (const ch of prefix) {
    const found = markdown.indexOf(ch, j);
    if (found !== -1 && found < end) j = found + ch.length;
  }
  return j;
}

// In a block with parts (list, table, timeline, quote, callout) the text up to the caret is read on its own, and the caret goes
// to the same part, at the same place, of the block in the document.
function structuredCursor(doc, node, start, prefix) {
  let part = doc.type.schema.nodeFromJSON(markdownToDoc(prefix));
  part = part.lastChild;
  if (!part || part.type !== node.type) return null;
  let target = node;
  let pos = start;
  while (!part.isTextblock) {
    if (!part.childCount || !target.childCount) return null;
    const index = Math.min(part.childCount - 1, target.childCount - 1);
    for (let i = 0; i < index; i++) pos += target.child(i).nodeSize;
    pos += 1;
    part = part.child(part.childCount - 1);
    target = target.child(index);
    if (part.type !== target.type) return null;
  }
  return pos + 1 + Math.min(part.content.size, target.content.size);
}

export function documentCursor(doc, markdown, ranges, offset) {
  let k = -1;
  ranges.forEach(([a], i) => {
    if (a <= offset) k = i;
  });
  if (k < 0 || k >= doc.childCount) return 1;
  const node = doc.child(k);
  const [a, b] = ranges[k];
  if (!node.isTextblock && !node.isAtom) {
    const found = structuredCursor(doc, node, nodeStartOf(doc, k), markdown.slice(a, Math.min(offset, b)));
    if (found !== null) return found;
  }
  const plain = node.textBetween(0, node.content.size, "\n", "\ufffc");
  let j = 0;
  for (const ch of markdown.slice(a, Math.min(offset, b))) {
    while (j < plain.length && plain[j] === "\ufffc") j += 1;
    if (j < plain.length && ch === plain[j]) j += 1;
  }
  // At the start of a line the caret belongs to what that line holds, not to the end of the line above.
  if (offset > a && markdown[offset - 1] === "\n") while (j < plain.length && (plain[j] === "\n" || plain[j] === "\ufffc")) j += 1;
  let lo = 0;
  let hi = node.content.size;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (node.textBetween(0, mid, "\n", "\ufffc").length < j) lo = mid + 1;
    else hi = mid;
  }
  return nodeStartOf(doc, k) + 1 + lo;
}
