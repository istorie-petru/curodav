// Checks every note in a Curodav database against Markdown, without changing anything.
//   node check-library.mjs /path/to/copy-of-curodav.sqlite
// The database is copied and the copy brought up to the current schema first. For each note: the editor writes it as Markdown and reads it back, the server does the same, and the note must come back
// with the same content both ways, with both sides writing the same text. Notes that do not are listed with where they differ.
// Set CURODAV_PYTHON to the Python that runs the app (default: the workspace's .venv).
import { DatabaseSync } from "node:sqlite";
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const here = dirname(fileURLToPath(import.meta.url));
const webapp = resolve(here, "../../webapp");
const python = process.env.CURODAV_PYTHON || [resolve(here, "../../../.venv/bin/python"), resolve(here, "../../.venv/bin/python")].find(existsSync) || "python3";
const dbPath = resolve(process.argv[2] || "");
if (!process.argv[2] || !existsSync(dbPath)) {
  console.error("usage: node check-library.mjs /path/to/copy-of-curodav.sqlite");
  process.exit(2);
}

const dom = new JSDOM("<!doctype html><body><div id='m'></div></body>", { pretendToBeVisual: true });
for (const key of ["window", "document", "navigator", "Node", "HTMLElement", "Element", "DOMParser", "MutationObserver", "getComputedStyle", "Range", "Selection"]) {
  Object.defineProperty(globalThis, key, { value: dom.window[key], configurable: true, writable: true });
}
const { create, lossy, unsupportedBlocks, docToMarkdown, markdownToDoc, docToBlocks, Names } = await import("./src/index.js");

const runPython = (args) => execFileSync(python, ["-m", "src.notebook_markdown_check", ...args], { cwd: webapp, env: { ...process.env, PYTHONPATH: webapp }, maxBuffer: 1 << 30 }).toString();
const dir = mkdtempSync(join(tmpdir(), "curodav-check-"));
process.on("exit", () => rmSync(dir, { recursive: true, force: true }));
const copy = runPython(["prepare", dbPath, dir]).trim().split("\n").pop();
const names = new Names(JSON.parse(runPython(["names", copy])));

// Notes are Markdown only since migration 182: an older database is read as it was (its block column), a newer one through
// the server, which reads each note's Markdown into blocks.
const source = new DatabaseSync(dbPath, { readOnly: true });
const oldColumn = source.prepare("PRAGMA table_info(notebook_documents)").all().some((c) => c.name === "content_json");
const rows = oldColumn
  ? source.prepare("SELECT uid, title, content_json FROM notebook_documents ORDER BY title").all()
  : JSON.parse(runPython(["blocks", copy])).map((n) => ({ uid: n.uid, title: n.title, content_json: JSON.stringify({ blocks: n.blocks }) }));
source.close();
const notes = [];
const legacy = [];
for (const row of rows) {
  let blocks = [];
  try {
    blocks = JSON.parse(row.content_json || "{}").blocks || [];
  } catch (err) {
    legacy.push(`${row.title}: unreadable content`);
    continue;
  }
  const note = { uid: row.uid, title: row.title, blocks };
  if (lossy(blocks)) {
    legacy.push(`${row.title}: ${unsupportedBlocks(blocks).join(", ") || "formatting"} (the editor cannot open it; checked on the server only)`);
    notes.push(note);
    continue;
  }
  const handle = create(document.getElementById("m"), blocks, () => {});
  note.markdown = docToMarkdown(handle.editor.state.doc, names);
  handle.editor.chain().setMeta("preventAutolink", true).setContent(markdownToDoc(note.markdown, names)).run();
  note.blocks_js = docToBlocks(handle.editor.state.doc, handle.editor.schema);
  handle.editor.destroy();
  notes.push(note);
}

const file = join(dir, "notes.json");
writeFileSync(file, JSON.stringify(notes));
const report = JSON.parse(runPython(["check", copy, file]));

const failed = report.filter((r) => !r.ok);
console.log(`Notes: ${report.length}`);
console.log(`Come back identical from Markdown (editor and server): ${report.length - failed.length}`);
console.log(`Differ (check these): ${failed.length}`);
for (const r of failed) {
  console.log(`  - ${r.title || "(untitled)"} [${r.uid}]`);
  r.problems.forEach((p) => console.log(`      ${p}`));
}
const informed = report.filter((r) => r.notes && r.notes.length);
if (informed.length) {
  console.log(`Notes with something that changes on purpose: ${informed.length}`);
  informed.forEach((r) => console.log(`  - ${r.title || "(untitled)"}: ${r.notes.join("; ")}`));
}
if (legacy.length) {
  console.log(`Old-editor content: ${legacy.length}`);
  legacy.forEach((t) => console.log(`  - ${t}`));
}
process.exit(failed.length ? 1 : 0);
