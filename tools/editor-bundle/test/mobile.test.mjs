import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body><div id='text' hidden></div><div id='editor'></div><div id='endnotes'></div><button id='handle'></button><div id='dropline'></div></body>", { pretendToBeVisual: true });
for (const key of ["window", "Window", "document", "navigator", "Node", "HTMLElement", "Element", "DOMParser", "MutationObserver", "getComputedStyle", "Range", "Selection", "CustomEvent", "requestAnimationFrame", "cancelAnimationFrame"]) {
  Object.defineProperty(globalThis, key, { value: dom.window[key], configurable: true, writable: true });
}
// jsdom draws nothing; CodeMirror's measuring gets empty boxes.
dom.window.Range.prototype.getClientRects = () => [];
dom.window.Range.prototype.getBoundingClientRect = () => ({ top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0 });
const sent = [];
dom.window.NotesBridge = { ready() {}, changed: (b) => sent.push(["changed", JSON.parse(b)]), state() {}, tapped: (w, d) => sent.push([w, JSON.parse(d)]) };
await import("../mobile/mobile.js");
const m = dom.window.CurodavMobile;

const blocks = [
  { type: "paragraph", data: { text: "one<sup class=\"cdx-footnote-ref\" data-note-id=\"n1\" data-note=\"A note\" contenteditable=\"false\"></sup>" } },
  { type: "paragraph", data: { text: "two" } },
];
const now = () => JSON.parse(m.blocks());

test("loading changes nothing and lists the endnotes", () => {
  m.load(blocks, { reading: true });
  assert.equal(JSON.stringify(now()), JSON.stringify(blocks));
  assert.equal(document.querySelectorAll("#endnotes li").length, 1);
});

test("blocks move, are copied with new endnote ids, and are removed", () => {
  m.load(blocks, { reading: true });
  m.command("moveDown");
  assert.deepEqual(now().map((b) => b.data.text.slice(0, 3)), ["two", "one"]);
  m.command("duplicate");
  const ids = JSON.stringify(now()).match(/data-note-id=\\"[^\\]+/g);
  assert.equal(ids.length, 2);
  assert.notEqual(ids[0], ids[1]);
  m.command("delete");
  assert.equal(now().length, 2);
});

test("citations wait for the server, and links are written as the web writes them", () => {
  m.load([{ type: "paragraph", data: { text: "x" } }], { labels: { s1: "On Rivers" }, reading: true });
  m.focus();
  m.insertEndnote({ mode: "auto", uid: "s1", secondary: "", page: "4" });
  assert.match(document.querySelector("#endnotes li").textContent, /On Rivers, 4/);
  m.insertLink({ kind: "doc", uid: "u1", title: "A <b> note" });
  m.insertLink({ kind: "entry", uid: "e1", title: "Delta" });
  const text = now()[0].data.text;
  assert.match(text, /data-cite=/);
  assert.match(text, /class="cdx-wikilink"[^>]*data-target-uid="u1"/);
  assert.match(text, /value="entry:e1"/);
  assert.match(text, />A &lt;b&gt; note<\/span>/);
});

test("writing is the note as Markdown, and what is typed comes back as blocks", () => {
  m.load([{ type: "header", data: { text: "Union", level: 1 } }, { type: "paragraph", data: { text: "See <b>this</b>" } }],
    { names: { notes: { u1: { title: "The 1848 Revolution", note_type: "" } } } });
  assert.equal(document.getElementById("text").hidden, false);
  assert.equal(m.markdown(), "# Union\n\nSee **this**\n");
  m.insertLink({ kind: "doc", uid: "u1", title: "The 1848 Revolution" });
  m.flush();
  const text = JSON.stringify(now());
  assert.match(text, /data-target-uid=\\"u1\\"/);
  m.command("bold");
  m.read(true);
  assert.equal(document.getElementById("text").hidden, true);
  assert.equal(document.getElementById("editor").hidden, false);
});
