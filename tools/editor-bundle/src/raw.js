// The Notebook's raw editor: the note's Markdown as text, in CodeMirror, with the dialect's pieces marked
// ([@handle], [[links]], @[mentions], ::: blocks), completion after [@, [[, @[ and $[, and the editor's own shortcuts.
// Built on its own (codemirror.bundle.js) and loaded the first time the raw view is opened.
import { EditorState, EditorSelection } from "@codemirror/state";
import { EditorView, keymap, ViewPlugin, Decoration, MatchDecorator, hoverTooltip, lineNumbers,
  highlightActiveLineGutter, tooltips } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentLess, indentMore, insertNewlineAndIndent } from "@codemirror/commands";
import { Language, defineLanguageFacet, syntaxHighlighting, HighlightStyle, foldGutter, foldKeymap, foldService, bracketMatching } from "@codemirror/language";
import { search, searchKeymap, highlightSelectionMatches } from "@codemirror/search";
import { autocompletion, completionKeymap, closeBrackets, startCompletion } from "@codemirror/autocomplete";
import { parser as mdParser, GFM, Subscript, Superscript } from "@lezer/markdown";
import { tags } from "@lezer/highlight";
import { spansFor } from "./codelang.js";
import { createCode } from "./code.js";

const markdown = new Language(defineLanguageFacet({ commentTokens: { block: { open: "%%", close: "%%" } } }), mdParser.configure([GFM, Subscript, Superscript, { remove: ["SetextHeading"] }]), [], "curodav-markdown");

const highlight = HighlightStyle.define([
  { tag: tags.heading1, class: "cm-md-h cm-md-h1" },
  { tag: tags.heading2, class: "cm-md-h cm-md-h2" },
  { tag: tags.heading3, class: "cm-md-h cm-md-h3" },
  { tag: [tags.heading4, tags.heading5, tags.heading6], class: "cm-md-h" },
  { tag: tags.strong, class: "cm-md-strong" },
  { tag: tags.emphasis, class: "cm-md-em" },
  { tag: tags.strikethrough, class: "cm-md-strike" },
  { tag: tags.monospace, class: "cm-md-code" },
  { tag: [tags.link, tags.url], class: "cm-md-link" },
  { tag: tags.quote, class: "cm-md-quote" },
  { tag: tags.processingInstruction, class: "cm-md-mark" },
  { tag: tags.contentSeparator, class: "cm-md-mark" },
  { tag: tags.labelName, class: "cm-md-mark" },
]);

// The dialect's own pieces, which the CommonMark parser does not know.
const DIALECT = [
  [/\[(?:(?:full|cf\.|idem|passim|apud)\s+)?@[\w:.-]+(?:@[\w-]+)?(?:\s+in\s+@[\w:.-]+)?(?:,[^\]\n]*)?\]/g, "cm-md-cite"],
  [/!?\[\[[^\]\n]+\]\]/g, "cm-md-wikilink"],
  [/[@$]\[[^\]\n]+\]/g, "cm-md-mention"],
  [/\[\^[^\]\s]+\]/g, "cm-md-noteref"],
  [/==[^=\n]+==/g, "cm-md-highlight"],
  [/\]\{\.[\w-]+\}/g, "cm-md-mark"],
  [/^:::.*$/gm, "cm-md-div"],
  [/%%[\s\S]*?%%/g, "cm-md-comment"],
  [/(?<!\\):[a-z0-9]+(?:-[a-z0-9]+)*:/g, "cm-md-icon"],
];

function dialectPlugin() {
  const decorators = DIALECT.map(([regexp, cls]) => new MatchDecorator({ regexp, decoration: Decoration.mark({ class: cls }) }));
  return ViewPlugin.fromClass(
    class {
      constructor(view) {
        this.sets = decorators.map((d) => d.createDeco(view));
        this.decorations = Decoration.set(this.sets.flatMap((set) => collect(set)), true);
      }
      update(update) {
        this.sets = decorators.map((d, i) => d.updateDeco(update, this.sets[i]));
        this.decorations = Decoration.set(this.sets.flatMap((set) => collect(set)), true);
      }
    },
    { decorations: (v) => v.decorations },
  );
}

// Fenced code: one block (the fence lines dimmed, the lines between on one background) painted with Prism's colours,
// by the fence's word or, with none, a guess from the code.
const FENCE_OPEN = /^( {0,3})(`{3,}|~{3,})[ \t]*([^\s`]*)/;
function codePlugin() {
  const build = (view) => {
    const Prism = window.Prism;
    const doc = view.state.doc;
    const out = [];
    for (let n = 1; n <= doc.lines; n++) {
      const open = FENCE_OPEN.exec(doc.line(n).text);
      if (!open) continue;
      const close = new RegExp("^ {0,3}" + (open[2][0] === "`" ? "`" : "~") + "{" + open[2].length + ",}[ \\t]*$");
      let end = n + 1;
      while (end <= doc.lines && !close.test(doc.line(end).text)) end++;
      const last = Math.min(end, doc.lines);
      const bodyEnd = end <= doc.lines ? end - 1 : doc.lines;
      const body = bodyEnd > n ? doc.sliceString(doc.line(n + 1).from, doc.line(bodyEnd).to) : "";
      for (let k = n; k <= last; k++) {
        const edge = k === n ? " cm-md-code-first cm-md-fence" : k === end ? " cm-md-code-last cm-md-fence" : "";
        out.push(Decoration.line({ class: "cm-md-codeline" + edge }).range(doc.line(k).from));
      }
      if (Prism && body) {
        const base = doc.line(n + 1).from;
        for (const span of spansFor(Prism, open[3], body)) {
          if (span.to > span.from) out.push(Decoration.mark({ class: span.classes }).range(base + span.from, base + span.to));
        }
      }
      n = last;
    }
    return Decoration.set(out, true);
  };
  return ViewPlugin.fromClass(
    class {
      constructor(view) {
        this.decorations = build(view);
      }
      update(update) {
        if (update.docChanged) this.decorations = build(update.view);
      }
    },
    { decorations: (v) => v.decorations },
  );
}

function collect(set) {
  const out = [];
  const iter = set.iter();
  while (iter.value) {
    out.push(iter.value.range(iter.from, iter.to));
    iter.next();
  }
  return out;
}

// Headings fold down to the next heading of the same or a higher level; ::: blocks and fenced code fold to their closing line.
const folding = foldService.of((state, lineStart) => {
  const line = state.doc.lineAt(lineStart);
  const heading = /^(#{1,6})\s/.exec(line.text);
  let fence = /^(:::\s*\w|```|~~~)/.exec(line.text);
  if (fence && fence[1][0] !== ":") {
    let above = 0;
    for (let k = 1; k < line.number; k++) if (state.doc.line(k).text.startsWith(fence[1])) above += 1;
    if (above % 2) fence = null;
  }
  if (!heading && !fence) return null;
  let n = line.number + 1;
  let end = null;
  while (n <= state.doc.lines) {
    const text = state.doc.line(n).text;
    if (heading) {
      const h = /^(#{1,6})\s/.exec(text);
      if (h && h[1].length <= heading[1].length) break;
      end = state.doc.line(n).to;
    } else if (/^(:::|`{3,}|~{3,})\s*$/.test(text) && text[0] === fence[1][0]) {
      end = state.doc.line(n).to;
      break;
    }
    n += 1;
  }
  if (heading) while (end !== null && end > line.to && !state.doc.sliceString(end - 1, end).trim()) end -= 1;
  return end !== null && end > line.to ? { from: line.to, to: end } : null;
});

// Enter continues the list, task list or quote the caret is in; on an empty item it ends the list instead.
const LIST_LINE = /^(\s*)((?:[-*+]|(\d+)([.)]))\s(?:\[[ xX]\]\s)?|(?:>\s?)+)(.*)$/;
function continueMarkup(view) {
  const { state } = view;
  const range = state.selection.main;
  if (!range.empty || state.selection.ranges.length > 1) return false;
  const line = state.doc.lineAt(range.head);
  const m = LIST_LINE.exec(line.text);
  if (!m || range.head < line.from + m[1].length + m[2].length) return false;
  if (!m[5].trim() && range.head === line.to) {
    view.dispatch({ changes: { from: line.from, to: line.to, insert: "" }, selection: { anchor: line.from }, userEvent: "input" });
    return true;
  }
  let marker = m[2];
  if (m[3]) marker = String(Number(m[3]) + 1) + m[4] + marker.slice(m[3].length + 1);
  marker = marker.replace(/\[[xX]\]/, "[ ]");
  const insert = "\n" + m[1] + marker;
  view.dispatch({ changes: { from: range.head, to: range.head, insert }, selection: { anchor: range.head + insert.length }, scrollIntoView: true, userEvent: "input" });
  return true;
}

// Wraps the selection in a marker (or takes it off when it is already there); with no selection the caret goes between.
function wrap(open, close = open) {
  return (view) => {
    const changes = view.state.changeByRange((range) => {
      const doc = view.state.doc;
      const before = doc.sliceString(range.from - open.length, range.from);
      const after = doc.sliceString(range.to, range.to + close.length);
      if (before === open && after === close) {
        return {
          changes: [{ from: range.from - open.length, to: range.from }, { from: range.to, to: range.to + close.length }],
          range: EditorSelection.range(range.from - open.length, range.to - open.length),
        };
      }
      return {
        changes: [{ from: range.from, insert: open }, { from: range.to, insert: close }],
        range: EditorSelection.range(range.from + open.length, range.to + open.length),
      };
    });
    view.dispatch(view.state.update(changes, { scrollIntoView: true, userEvent: "input" }));
    return true;
  };
}

// The block markers at the start of a line: headings, lists, checklists and quotes.
const LINE_MARKER = /^(?:#{1,6}[ \t]+|[-*+][ \t]+\[[ xX]\][ \t]+|[-*+][ \t]+|\d+[.)][ \t]+|>[ \t]?)/;

// Puts a block marker on every line the selection touches (the same marker again takes it off); `make(i)` gives the marker of line i.
function lineMark(make, same) {
  return (view) => {
    const { state } = view;
    const lines = [];
    for (const range of state.selection.ranges) {
      for (let n = state.doc.lineAt(range.from).number; n <= state.doc.lineAt(range.to).number; n++) if (!lines.includes(n)) lines.push(n);
    }
    const texts = lines.map((n) => state.doc.line(n));
    const off = texts.every((line) => same.test(line.text));
    const changes = texts.map((line, i) => {
      const old = LINE_MARKER.exec(line.text);
      return { from: line.from, to: line.from + (old ? old[0].length : 0), insert: off ? "" : make(i) };
    });
    view.dispatch({ changes, scrollIntoView: true, userEvent: "input" });
    return true;
  };
}

// The selected lines go inside a code fence (or the fence around the caret's line comes off).
function codeFence(view) {
  const { state } = view;
  const range = state.selection.main;
  const first = state.doc.lineAt(range.from);
  const last = state.doc.lineAt(range.to);
  if (first.text.startsWith("```") && last.text.startsWith("```") && first.number !== last.number) {
    view.dispatch({ changes: [{ from: first.from, to: first.to + 1 }, { from: last.from - 1, to: last.to }], userEvent: "input" });
    return true;
  }
  const empty = range.empty && !first.text.trim();
  view.dispatch({
    changes: [{ from: first.from, insert: "```\n" }, { from: last.to, insert: "\n```" }],
    selection: empty ? { anchor: first.from + 4 } : undefined,
    scrollIntoView: true,
    userEvent: "input",
  });
  return true;
}

// A link: the selection becomes the text and the caret waits inside the brackets for the address.
function linkMark(view) {
  const range = view.state.selection.main;
  const text = view.state.sliceDoc(range.from, range.to);
  view.dispatch({ changes: { from: range.from, to: range.to, insert: `[${text}]()` }, selection: { anchor: range.from + text.length + 3 }, scrollIntoView: true, userEvent: "input" });
  return true;
}

const TRIGGERS = [
  // The slash menu opens on an empty line, also after a list, checklist or quote marker, which the block chosen keeps.
  { re: /^((?:\s*>)*\s*(?:(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?)?)\/([\w-]*)$/, kind: "slash", close: "", whole: true },
  { re: /\[\[([^\]\n[]*)$/, kind: "link", close: "]]" },
  { re: /(?:^|[^\w])\[(?:(?:full|cf\.|idem|passim|apud)\s+)?@([\w:.-]*)$/, kind: "cite", close: "]" },
  { re: /@\[([^\]\n[]*)$/, kind: "contact", close: "]" },
  { re: /\$\[([^\]\n[]*)$/, kind: "item", close: "]" },
];

function completionSource(complete) {
  return async (context) => {
    const line = context.state.doc.lineAt(context.pos);
    const before = line.text.slice(0, context.pos - line.from);
    for (const trigger of TRIGGERS) {
      const m = trigger.re.exec(before);
      if (!m) continue;
      const query = trigger.whole ? m[2] : m[1];
      const from = trigger.whole ? line.from + m[1].length : context.pos - query.length;
      const options = await complete(trigger.kind, query);
      if (context.aborted || !options) return null;
      const after = line.text.slice(context.pos - line.from);
      const closed = after.startsWith(trigger.close);
      return {
        from,
        filter: false,
        options: options.map((o) => ({
          label: o.label,
          detail: o.detail || "",
          apply: typeof o.apply === "function" ? o.apply : o.apply + (closed || trigger.kind === "cite" ? "" : trigger.close),
          ...(o.section ? { section: o.section } : {}),
        })),
      };
    }
    return null;
  };
}

function citeHover(describe) {
  return hoverTooltip(async (view, pos) => {
    const line = view.state.doc.lineAt(pos);
    const re = /@([\w:.-]+(?:@[\w-]+)?)/g;
    let m;
    while ((m = re.exec(line.text))) {
      const from = line.from + m.index;
      const to = from + m[0].length;
      if (pos < from || pos > to || !/\[[^\]]*$/.test(line.text.slice(0, m.index))) continue;
      const text = await describe(m[1]);
      if (!text) return null;
      return {
        pos: from,
        end: to,
        above: true,
        create() {
          const dom = document.createElement("div");
          dom.className = "cm-md-hover";
          dom.textContent = text;
          return { dom };
        },
      };
    }
    return null;
  });
}

// ---- The slash menu: "/" on an empty line lists the blocks; each puts in its Markdown with the caret where to write. ----
// `hooks.figure(view, lineFrom)`, `hooks.picker(prefix)` let the page add pictures and open its pickers.
function put(text, select) {
  return (view, completion, from, to) => {
    const start = from;
    const at = select ? start + text.indexOf(select) : start + text.length;
    view.dispatch({ changes: { from: start, to, insert: text }, selection: select ? { anchor: at, head: at + select.length } : { anchor: at }, scrollIntoView: true, userEvent: "input" });
  };
}

// An endnote marker goes at the end of the line above, and its definition at the end of the note, where the caret waits.
function addEndnote(view, completion, from, to) {
  const doc = view.state.doc;
  const text = doc.toString();
  const used = (text.match(/\[\^(\d+)\]/g) || []).map((m) => Number(m.slice(2, -1)));
  const n = used.length ? Math.max(...used) + 1 : 1;
  const line = doc.lineAt(from);
  const end = text.replace(/\s+$/, "").length;
  const changes = [{ from, to, insert: "" }];
  if (from > line.from) changes.push({ from, insert: `[^${n}]` });
  else if (line.number > 1) changes.push({ from: line.from - 1, insert: `[^${n}]` });
  changes.push({ from: Math.max(end, to), to: doc.length, insert: `\n\n[^${n}]: ` });
  view.dispatch({ changes, userEvent: "input" });
  view.dispatch({ selection: { anchor: view.state.doc.length }, scrollIntoView: true });
}

export function slashItems(hooks = {}) {
  const clearLine = (view, from, to) => {
    view.dispatch({ changes: { from, to, insert: "" } });
    return from;
  };
  const picker = (prefix) => (view, completion, from, to) => {
    view.dispatch({ changes: { from, to, insert: prefix }, selection: { anchor: from + prefix.length } });
    setTimeout(() => startCompletion(view), 0);
  };
  const items = [
    { label: "Heading 1", hint: "#", words: "title h1", apply: put("# ") },
    { label: "Heading 2", hint: "##", words: "h2", apply: put("## ") },
    { label: "Heading 3", hint: "###", words: "h3", apply: put("### ") },
    { label: "Heading 4", hint: "####", words: "h4", apply: put("#### ") },
    { label: "Heading 5", hint: "#####", words: "h5", apply: put("##### ") },
    { label: "Bulleted list", hint: "-", words: "bullets unordered", apply: put("- ") },
    { label: "Numbered list", hint: "1.", words: "ordered", apply: put("1. ") },
    { label: "Checklist", hint: "[ ]", words: "tasks todo", apply: put("- [ ] ") },
    { label: "Quote", hint: ">", words: "blockquote", apply: put("> ") },
    { label: "Callout", hint: "> [!note]", words: "note tip warning danger important", apply: put("> [!note] Title\n> ", "Title") },
    { label: "Timeline", hint: ":::", words: "events dates", apply: put("::: timeline dates\n- Date: Title\n  Description\n:::", "Date") },
    { label: "Table", hint: "|", words: "grid rows columns", apply: put("| Column | Column | Column |\n|---|---|---|\n|  |  |  |\n|  |  |  |", "Column") },
    { label: "Code block", hint: "```", words: "source", apply: put("```\n\n```", "\n\n") },
    { label: "Divider", hint: "***", words: "line rule separator", apply: put("***\n\n") },
    { label: "Endnote", hint: "[^1]", words: "footnote note reference", apply: addEndnote },
    { label: "Link to a note", hint: "[[", words: "wikilink entry mention", apply: picker("[[") },
    { label: "Cite a source", hint: "[@", words: "citation reference library endnote", apply: picker("[@") },
  ];
  if (hooks.figure) items.splice(14, 0, { label: "Figure", hint: "![]", words: "image picture photo", apply: (view, c, from, to) => hooks.figure(view, clearLine(view, from, to)) });
  return items;
}

export function matchSlash(items, query) {
  const q = (query || "").toLowerCase();
  return items.filter((item) => !q || q.split(/\s+/).every((w) => `${item.label} ${item.words}`.toLowerCase().split(/\s+/).some((t) => t.startsWith(w)))).map((item) => ({ label: item.label, detail: item.hint || "", apply: item.apply }));
}

// options: { mobile (a touch screen: native selection handles and the keyboard's own corrections), minimal (no gutters), lineNumbers, text, nonce (the page's CSP nonce, for the editor's own styles), onChange(text), complete(kind, query) -> Promise<[{label, detail, apply}]>, describe(handle) -> Promise<string>,
//            keys: { "Mod-e": fn } }
export function createRaw(parent, options) {
  const extraKeys = Object.entries(options.keys || {}).map(([key, run]) => ({ key, run: () => (run(), true) }));
  const extensions = [
      EditorView.cspNonce.of(options.nonce || ""),
      history(),
      // A phone has no room for the gutters; line numbers show only when they are switched on.
      // A text field or a file in a window (`minimal`) keeps only the text: no fold arrows beside it.
      ...(options.mobile || options.minimal ? [] : [...(options.lineNumbers ? [lineNumbers(), highlightActiveLineGutter()] : []), foldGutter({ openText: "\u25be", closedText: "\u25b8" })]),
      folding,
      EditorState.allowMultipleSelections.of(true),
      EditorView.clickAddsSelectionRange.of((e) => e.altKey),
      bracketMatching(),
      search({ top: true }),
      highlightSelectionMatches(),
      EditorView.lineWrapping,
      markdown,
      syntaxHighlighting(highlight),
      dialectPlugin(),
      codePlugin(),
      closeBrackets(),
      autocompletion({ override: [completionSource(options.complete || (async () => []))], activateOnTyping: true, icons: false }),
      // Menus hang from the page, so a window's frame or a scrolling box never cuts them off.
      tooltips({ parent: document.body }),
      citeHover(options.describe || (async () => "")),
      ...(options.extensions || []),
      keymap.of([
        ...extraKeys,
        { key: "Mod-b", run: wrap("**") },
        { key: "Mod-i", run: wrap("*") },
        { key: "Mod-u", run: wrap("[", "]{.underline}") },
        { key: "Mod-Shift-h", run: wrap("==") },
        { key: "Mod-Shift-s", run: wrap("~~") },
        { key: "Mod-Shift-x", run: wrap("~~") },
        { key: "Mod-`", run: wrap("`") },
        { key: "Mod-,", run: wrap("~") },
        { key: "Mod-.", run: wrap("^") },
        { key: "Mod-k", run: linkMark },
        { key: "Mod-Alt-1", run: lineMark(() => "# ", /^# /) },
        { key: "Mod-Alt-2", run: lineMark(() => "## ", /^## /) },
        { key: "Mod-Alt-3", run: lineMark(() => "### ", /^### /) },
        { key: "Mod-Alt-4", run: lineMark(() => "#### ", /^#### /) },
        { key: "Mod-Alt-5", run: lineMark(() => "##### ", /^##### /) },
        { key: "Mod-Alt-0", run: lineMark(() => "", /^(?!)/) },
        { key: "Mod-Shift-7", run: lineMark((i) => `${i + 1}. `, /^\d+[.)] /) },
        { key: "Mod-Shift-8", run: lineMark(() => "- ", /^[-*+] (?!\[)/) },
        { key: "Mod-Shift-9", run: lineMark(() => "- [ ] ", /^[-*+] \[[ xX]\] /) },
        { key: "Mod-Alt-q", run: lineMark(() => "> ", /^>/) },
        { key: "Mod-Alt-c", run: codeFence },
        { key: "Enter", run: (view) => continueMarkup(view) || insertNewlineAndIndent(view) },
        { key: "Tab", run: indentMore, shift: indentLess },
        ...searchKeymap,
        ...foldKeymap,
        ...completionKeymap,
        ...historyKeymap,
        ...defaultKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged && options.onChange) options.onChange(update.state.doc.toString());
        if ((update.selectionSet || update.docChanged || update.focusChanged || update.geometryChanged) && options.onCaret) options.onCaret();
      }),
      EditorView.contentAttributes.of({ spellcheck: "true", "aria-label": "Note text in Markdown",
        ...(options.mobile ? { autocorrect: "on", autocapitalize: "sentences", writingsuggestions: "true" } : {}) }),
  ];
  const view = new EditorView({ state: EditorState.create({ doc: options.text || "", extensions }), parent });
  return {
    view,
    getText: () => view.state.doc.toString(),
    // A fresh text starts a fresh undo history: undo never reaches back into what the other editor changed.
    setText(text, cursor = 0) {
      view.setState(EditorState.create({ doc: text, extensions, selection: { anchor: Math.min(cursor, text.length) } }));
    },
    getCursor: () => view.state.selection.main.head,
    setCursor(pos) {
      const at = Math.max(0, Math.min(pos, view.state.doc.length));
      view.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: "center" }) });
    },
    focus: () => view.focus(),
    // Opens the slash menu at the caret: on an empty line "/" is typed there, otherwise a new line is started for it.
    openSlash() {
      const { head } = view.state.selection.main;
      const line = view.state.doc.lineAt(head);
      const insert = line.text.trim() ? "\n\n/" : "/";
      const from = line.text.trim() ? line.to : line.from;
      view.dispatch({ changes: { from, to: line.text.trim() ? line.to : line.to, insert }, selection: { anchor: from + insert.length }, scrollIntoView: true });
      view.focus();
      startCompletion(view);
    },
    hasFocus: () => view.hasFocus,
    startCompletion: () => startCompletion(view),
    replace(from, to, text, caret) {
      view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: caret === undefined ? from + text.length : caret }, scrollIntoView: true, userEvent: "input" });
    },
    // The screen box of the text between two offsets (for the floating block bar).
    rangeRect(from, to) {
      const a = view.coordsAtPos(Math.min(from, view.state.doc.length));
      const b = view.coordsAtPos(Math.min(to, view.state.doc.length));
      if (!a || !b) return null;
      const box = view.contentDOM.getBoundingClientRect();
      return { top: a.top, bottom: b.bottom, left: box.left, right: box.right, width: box.width, height: b.bottom - a.top };
    },
    destroy: () => view.destroy(),
  };
}

window.CurodavRawEditor = { create: createRaw, createCode, slashItems, matchSlash };
