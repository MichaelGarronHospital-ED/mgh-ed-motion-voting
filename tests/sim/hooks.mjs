// Module hooks for the sign-in stress test (see stress.mjs).
// - Firebase's gstatic imports go to the fakes here (fake-*.mjs): no network.
// - Each simulated page has its own copy of the page modules: an import of
//   ../../js/x.js?...&dev=TAG passes the same dev=TAG to every page module it
//   imports, so module state (signin-guard's memory, db.js's session id) is per
//   page, as in a browser.
// - Each page's modules see their device's own localStorage (__simStorage), put
//   in front of the module on its first line so line numbers stay the same.
const FAKES = {
  "firebase-app.js": "./fake-app.mjs",
  "firebase-firestore.js": "./fake-firestore.mjs",
  "firebase-auth.js": "./fake-auth.mjs",
};
const PAGE = /\/js\/[a-z0-9-]+\.js(\?|$)/;
export async function resolve(spec, ctx, next) {
  const m = /^https:\/\/www\.gstatic\.com\/firebasejs\/[^/]+\/(firebase-[a-z]+\.js)$/.exec(spec);
  if (m && FAKES[m[1]]) return { url: new URL(FAKES[m[1]], import.meta.url).href, shortCircuit: true };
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
    const head = `const localStorage = globalThis.__simStorage(${JSON.stringify(dev)});`;
    return { format: "module", source: head + String(r.source), shortCircuit: true };
  }
  return next(url, ctx);
}
