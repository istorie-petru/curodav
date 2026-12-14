// Builds the notes editor page of the Curodav Mini Android app into the app's assets: the bundle, the web's note styles with
// their colour tokens, and the page. Run with `npm run build:mobile [-- path/to/curodav-android]`.
import { build } from "esbuild";
import { execSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync, copyFileSync } from "node:fs";
import { resolve } from "node:path";

const android = resolve(process.argv[2] || "../../../curodav-android");
const out = `${android}/apps/mini/src/main/assets/editor`;
const web = "../../webapp/src/static";
mkdirSync(out, { recursive: true });

await build({ entryPoints: ["mobile/mobile.js"], bundle: true, minify: true, format: "iife", target: "es2020", outfile: `${out}/editor.js`, legalComments: "none" });

// The colour tokens live in tokens.css (they moved out of style.css in 5.4.0).
const style = readFileSync(`${web}/tokens.css`, "utf8");
const block = (start) => {
  const from = style.indexOf(start);
  if (from < 0) throw new Error(`tokens.css has no ${start}`);
  return style.slice(from, style.indexOf("\n}", from) + 2);
};
const sheets = ["notebook_tiptap.css", "notebook_blocks.css", "notebook_inline.css", "notebook_design.css", "notebook_raw.css"].map((f) => readFileSync(`${web}/notebook/${f}`, "utf8"));
writeFileSync(`${out}/editor.css`, [block(":root{"), block('[data-theme="dark"]{'), ...sheets, readFileSync("mobile/mobile.css", "utf8")].join("\n"));
copyFileSync(`${web}/notebook/vendor/prism.js`, `${out}/prism.js`);
copyFileSync("mobile/index.html", `${out}/index.html`);
const commit = execSync("git rev-parse --short HEAD").toString().trim();
writeFileSync(`${out}/SOURCE.md`, `Built from curodav-webapp tools/editor-bundle (commit ${commit} or later) with \`npm run build:mobile\`.\nTiptap, ProseMirror and CodeMirror are MIT licensed; Prism is MIT licensed. Do not edit these files by hand.\n`);
