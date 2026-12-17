// Module hooks for the sign-in stress test (see stress.mjs).
// - Firebase's gstatic imports go to the fakes here (fake-*.mjs): no network.
// - Each simulated page has its own copy of the page modules: an import of
//   ../../js/x.js?...&dev=TAG passes the same dev=TAG to every page module it
//   imports, so module state (signin-guard's memory, db.js's session id) is per
//   page, as in a browser.
// - Each page's modules see their device's own localStorage (__simStorage), put
//   in front of the module on its first line so line numbers stay the same.
import { readFileSync } from "node:fs";
const FAKES = {
  "firebase-app.js": "./fake-app.mjs",
  "firebase-firestore.js": "./fake-firestore.mjs",
  "firebase-auth.js": "./fake-auth.mjs",
};
const PAGE = /\/js\/[a-z0-9-]+\.js(\?|$)/;
// SIM_MUTANT=name: a deliberate break in the page code (one line each), to show the
// stress check catches it (mutants.mjs). Never set in a normal run.
const MUTANTS = {
  slot0: ["db.js", "k = Math.floor(Math.random() * ED_ACCOUNTS.length);", "k = 0;"],   // every phone starts on ed@
  memonly: ["signin-guard.js", "const h = await tagOf(typed);", "const h = null;"],      // refusals forgotten on reload
};
// The one Firebase version the pages may ask for: js/db.js names it (three
// times; test_versions.py checks they agree). Any other version is refused.
const SDK = [...new Set(readFileSync(new URL("../../js/db.js", import.meta.url), "utf8")
  .match(/gstatic\.com\/firebasejs\/[^/]+\//g) || [])].map((u) => u.split("/")[2]);
export async function resolve(spec, ctx, next) {
  const m = /^https:\/\/www\.gstatic\.com\/firebasejs\/([^/]+)\/(firebase-[a-z]+\.js)$/.exec(spec);
  if (m && (SDK.length !== 1 || m[1] !== SDK[0])) throw new Error(`stress test: Firebase ${m[1]} is not the one version js/db.js names (${SDK.join(", ")}): ${spec}`);
  if (m && FAKES[m[2]]) return { url: new URL(FAKES[m[2]], import.meta.url).href, shortCircuit: true };
  if (spec.startsWith("https:")) throw new Error("stress test: no network imports: " + spec);
  const r = await next(spec, ctx);
  const dev = ctx.parentURL && ctx.parentURL.startsWith("file:") ? new URL(ctx.parentURL).searchParams.get("dev") : null;
  if (dev && PAGE.test(r.url)) {
    const u = new URL(r.url);
    u.searchParams.set("dev", dev);
    return { ...r, url: u.href };
  }
  return r;
}
export async function load(url, ctx, next) {
  if (PAGE.test(url) && !url.includes("node_modules")) {
    const r = await next(url, { ...ctx, format: "module" });
    const dev = new URL(url).searchParams.get("dev");
    // SIM_POOL=N: pretend the ED password opens N accounts (what-if; config.js unchanged)
    const pool = Number(process.env.SIM_POOL) || 0;
    if (pool && /\/js\/config\.js/.test(url)) {
      const more = `\nfor (let i = ED_ACCOUNTS.length; i < ${pool}; i++) { ED_ACCOUNTS.push({ uid: "ed-pool-" + i, email: "ed-" + i + "@mgh-ed-voting.invalid" }); ED_UIDS.push("ed-pool-" + i); }`;
      return { format: "module", source: String(r.source) + more, shortCircuit: true };
    }
    if (!dev) return r;
    let source = String(r.source);
    const mutant = process.env.SIM_MUTANT && MUTANTS[process.env.SIM_MUTANT];
    if (process.env.SIM_MUTANT && !mutant) throw new Error("stress test: no such mutant: " + process.env.SIM_MUTANT);
    if (mutant && new URL(url).pathname.endsWith("/js/" + mutant[0])) {
      if (!source.includes(mutant[1])) throw new Error(`stress test: mutant ${process.env.SIM_MUTANT} no longer matches js/${mutant[0]}`);
      source = source.replace(mutant[1], mutant[2]);
    }
    const head = `const localStorage = globalThis.__simStorage(${JSON.stringify(dev)});`;
    return { format: "module", source: head + source, shortCircuit: true };
  }
  return next(url, ctx);
}
