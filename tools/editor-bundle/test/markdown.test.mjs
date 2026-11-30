import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body><div id='m'></div></body>", { pretendToBeVisual: true });
for (const key of ["window", "document", "navigator", "Node", "HTMLElement", "Element", "DOMParser", "MutationObserver", "getComputedStyle", "Range", "Selection"]) {
  Object.defineProperty(globalThis, key, { value: dom.window[key], configurable: true, writable: true });
}
const { create, docToMarkdown, markdownToDoc, Names } = await import("../src/index.js");

// The same cases run in webapp/tests/test_notebook_markdown.py, so the editor and the server write the same text.
const fixture = JSON.parse(readFileSync(new URL("./markdown-cases.json", import.meta.url), "utf8"));
const names = new Names(fixture.names);

function editorFor(blocks) {
  return create(document.getElementById("m"), blocks, () => {});
}

function reread(handle, text) {
  handle.editor.chain().setMeta("preventAutolink", true).setContent(markdownToDoc(text, names)).run();
  return docToMarkdown(handle.editor.state.doc, names);
}

for (const c of fixture.cases) {
  if (c.blocks) {
    test(`${c.name}: written in the agreed Markdown`, () => {
      const handle = editorFor(c.blocks);
      assert.equal(docToMarkdown(handle.editor.state.doc, names), c.markdown);
      handle.editor.destroy();
    });
  }
  test(`${c.name}: read and written again unchanged`, () => {
    const handle = editorFor([]);
    assert.equal(reread(handle, c.markdown), c.canonical || c.markdown);
    handle.editor.destroy();
  });
}

test("an empty note is empty Markdown and reads back as one empty paragraph", () => {
  const handle = editorFor([]);
  assert.equal(docToMarkdown(handle.editor.state.doc, names), "");
  assert.deepEqual(markdownToDoc("", names), { type: "doc", content: [{ type: "paragraph" }] });
  handle.editor.destroy();
});
