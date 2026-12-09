// The explorer's text and code files in CodeMirror: Prism's colours for the languages it knows, simple rules for the
// rest (coderules.js), and settings (line numbers, wrapping, tab width, colours) that change without rebuilding the editor.
import { EditorState, Compartment } from "@codemirror/state";
import { EditorView, keymap, ViewPlugin, Decoration, lineNumbers, highlightActiveLineGutter, highlightActiveLine } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentLess, indentMore } from "@codemirror/commands";
import { indentUnit, bracketMatching } from "@codemirror/language";
import { search, searchKeymap, highlightSelectionMatches } from "@codemirror/search";
import { spansFor } from "./codelang.js";
import { RULE_LANGS, ruleSpans, csvSeparator, csvSpans } from "./coderules.js";

const PRISM_MAX = 400000;

function colours(lang) {
  const build = (view) => {
    const doc = view.state.doc;
    const out = [];
    const Prism = window.Prism;
    if (Prism && Prism.languages[lang] && doc.length <= PRISM_MAX) {
      for (const span of spansFor(Prism, lang, doc.toString())) {
        if (span.to > span.from) out.push(Decoration.mark({ class: span.classes }).range(span.from, span.to));
      }
      return Decoration.set(out, true);
    }
    const sep = lang === "csv" ? csvSeparator(doc.line(1).text) : "";
    if (lang !== "csv" && !RULE_LANGS.includes(lang)) return Decoration.none;
    for (const { from, to } of view.visibleRanges) {
      for (let pos = from; pos <= to; ) {
        const line = doc.lineAt(pos);
        for (const s of lang === "csv" ? csvSpans(line.text, sep) : ruleSpans(lang, line.text)) {
          out.push(Decoration.mark({ class: s.cls }).range(line.from + s.from, line.from + s.to));
        }
        pos = line.to + 1;
      }
    }
    return Decoration.set(out, true);
  };
  const whole = !!(window.Prism && window.Prism.languages[lang]);
  return ViewPlugin.fromClass(
    class {
      constructor(view) {
        this.decorations = build(view);
      }
      update(update) {
        if (update.docChanged || (!whole && update.viewportChanged)) this.decorations = build(update.view);
      }
    },
    { decorations: (v) => v.decorations },
  );
}

const tabsFor = (n) => [EditorState.tabSize.of(n), indentUnit.of(" ".repeat(n))];

// options: { text, lang, readOnly, nonce, numbers, wrap, tabs, highlight, label, onChange(text), onCaret(), keys: { "Mod-s": fn } }
export function createCode(parent, options) {
  const parts = { numbers: new Compartment(), wrap: new Compartment(), tabs: new Compartment(), highlight: new Compartment() };
  const make = {
    numbers: (on) => (on ? [lineNumbers(), highlightActiveLineGutter()] : []),
    wrap: (on) => (on ? EditorView.lineWrapping : []),
    tabs: (n) => tabsFor(n || 4),
    highlight: (on) => (on ? colours(options.lang || "plain") : []),
  };
  const extraKeys = Object.entries(options.keys || {}).map(([key, run]) => ({ key, run: () => (run(), true), preventDefault: true }));
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: options.text || "",
      extensions: [
        EditorView.cspNonce.of(options.nonce || ""),
        history(),
        parts.numbers.of(make.numbers(options.numbers !== false)),
        parts.wrap.of(make.wrap(!!options.wrap)),
        parts.tabs.of(make.tabs(options.tabs)),
        parts.highlight.of(make.highlight(options.highlight !== false)),
        highlightActiveLine(),
        bracketMatching(),
        search({ top: true }),
        highlightSelectionMatches(),
        EditorState.readOnly.of(!!options.readOnly),
        keymap.of([...extraKeys, { key: "Tab", run: indentMore, shift: indentLess }, ...searchKeymap, ...historyKeymap, ...defaultKeymap]),
        EditorView.updateListener.of((update) => {
          if (update.docChanged && options.onChange) options.onChange(update.state.doc.toString());
          if ((update.selectionSet || update.docChanged) && options.onCaret) options.onCaret();
        }),
        EditorView.contentAttributes.of({ spellcheck: "false", autocapitalize: "off", "aria-label": options.label || "File text" }),
      ],
    }),
  });
  return {
    view,
    getText: () => view.state.doc.toString(),
    focus: () => view.focus(),
    set(name, value) {
      if (parts[name]) view.dispatch({ effects: parts[name].reconfigure(make[name](value)) });
    },
    caret() {
      const head = view.state.selection.main.head;
      const line = view.state.doc.lineAt(head);
      return { line: line.number, col: head - line.from + 1 };
    },
    destroy: () => view.destroy(),
  };
}
