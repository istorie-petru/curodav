import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body><div id='editor'></div><div id='endnotes'></div><button id='handle'></button><div id='dropline'></div></body>", { pretendToBeVisual: true });
for (const key of ["window", "document", "navigator", "Node", "HTMLElement", "Element", "DOMParser", "MutationObserver", "getComputedStyle", "Range", "Selection", "CustomEvent", "requestAnimationFrame", "cancelAnimationFrame"]) {
  Object.defineProperty(globalThis, key, { value: dom.window[key], configurable: true, writable: true });
}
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
  m.load(blocks, {});
  assert.equal(JSON.stringify(now()), JSON.stringify(blocks));
  assert.equal(document.querySelectorAll("#endnotes li").length, 1);
});

test("blocks move, are copied with new endnote ids, and are removed", () => {
  m.load(blocks, {});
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
  m.load([{ type: "paragraph", data: { text: "x" } }], { labels: { s1: "On Rivers" } });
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
