// Builds Pineart's screens into webapp/src/static/pineart. Uses the esbuild already installed for the editor bundle.
import { createRequire } from "node:module";

const esbuild = createRequire(new URL("../editor-bundle/package.json", import.meta.url))("esbuild");
const out = new URL("../../webapp/src/static/pineart/", import.meta.url).pathname;
const here = new URL("./src/", import.meta.url).pathname;

await esbuild.build({ entryPoints: [here + "main.ts"], bundle: true, format: "iife", target: "es2022", outfile: out + "pineart.js", legalComments: "none",
  banner: { js: "/* Built from tools/pineart-web (Pineart's screens, MIT: LICENSE.pineart). Do not edit. */" } });
await esbuild.build({ entryPoints: [here + "styles.css"], bundle: true, outfile: out + "pineart.css" });
