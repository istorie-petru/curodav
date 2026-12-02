// Syntax colors for code blocks: Prism (already on the page) tokenizes, ProseMirror decorations paint the tokens.
// The language comes from the fence (```java) or, with none, is guessed from the code (codelang.js).
import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { spansFor } from "./codelang.js";

function decorate(doc) {
  const Prism = window.Prism;
  if (!Prism) return DecorationSet.empty;
  const decorations = [];
  doc.descendants((node, pos) => {
    if (node.type.name !== "codeBlock") return true;
    for (const span of spansFor(Prism, node.attrs.language, node.textContent)) {
      decorations.push(Decoration.inline(pos + 1 + span.from, pos + 1 + span.to, { class: span.classes }));
    }
    return false;
  });
  return DecorationSet.create(doc, decorations);
}

export const CodeHighlight = Extension.create({
  name: "codeHighlight",
  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey("codeHighlight"),
        state: {
          init: (_, { doc }) => decorate(doc),
          apply: (tr, old) => (tr.docChanged ? decorate(tr.doc) : old),
        },
        props: { decorations(state) { return this.getState(state); } },
      }),
    ];
  },
});
