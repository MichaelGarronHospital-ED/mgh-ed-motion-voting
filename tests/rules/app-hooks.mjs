// Module hooks for the rules tests: the page code in ../../js imports Firebase
// from gstatic.com; here those imports go to the shims (real SDK, emulator
// only). The page's own files are loaded as ES modules.
import { readFileSync } from "node:fs";
const SHIMS = {
  "firebase-app.js": "./shims/firebase-app.mjs",
  "firebase-firestore.js": "./shims/firebase-firestore.mjs",
  "firebase-auth.js": "./shims/firebase-auth.mjs",
};
// The one Firebase version the pages may ask for: js/db.js names it (three
// times; test_versions.py checks they agree). Any other version is refused.
const SDK = [...new Set(readFileSync(new URL("../../js/db.js", import.meta.url), "utf8")
  .match(/gstatic\.com\/firebasejs\/[^/]+\//g) || [])].map((u) => u.split("/")[2]);
export async function resolve(spec, ctx, next) {
  const m = /^https:\/\/www\.gstatic\.com\/firebasejs\/([^/]+)\/(firebase-[a-z]+\.js)$/.exec(spec);
  if (m && (SDK.length !== 1 || m[1] !== SDK[0])) throw new Error(`rules test: Firebase ${m[1]} is not the one version js/db.js names (${SDK.join(", ")}): ${spec}`);
  if (m && SHIMS[m[2]]) return { url: new URL(SHIMS[m[2]], import.meta.url).href, shortCircuit: true };
  if (spec.startsWith("https:")) throw new Error("rules test: no network imports: " + spec);
  return next(spec, ctx);
}
export async function load(url, ctx, next) {
  // "?laptop=b" (any query) loads a second copy of a page module: a second
  // console laptop with its own memory, for the two-laptop tests.
  if (/\/js\/[a-z0-9-]+\.js(\?[^/]*)?$/.test(url) && !url.includes("node_modules")) return next(url, { ...ctx, format: "module" });
  return next(url, ctx);
}
