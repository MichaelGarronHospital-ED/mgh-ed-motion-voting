// ADMIN SIGN-IN STRESS TEST (voting-23): the one Admin account behind the
// console's password screen. The Admin password opens ONE account, so there is no
// other account to hand over to, and the guard's waits matter most here.
// One person who forgot the Admin password makes 10 different guesses, following
// the button's waits; then two people with the right password arrive (at 7.5 and
// 10 minutes) and also do what the screen says. Runs the REAL js/signin-guard.js
// and js/db.js leaderSignIn, one fresh copy per page, each laptop with its own
// localStorage, against the stress test's simulated Google (run.mjs). Dev-only;
// touches nothing live.
//
//   cd tests/sim && node admin.mjs              (seeds 1 to 5, both Google models)
//   node admin.mjs --check                      (in CI: under the measured model,
//                                                both right-password laptops get in
//                                                within 20 minutes and the guesser
//                                                sends at most 6 wrong tries in any
//                                                10 minutes)
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";

const argv = process.argv.slice(2);
const here = fileURLToPath(new URL(".", import.meta.url));
const IN_BY = 20 * 60e3, WINDOW = 10 * 60e3, MOST_IN_WINDOW = 6;

if (argv[0] === "--one") await one(JSON.parse(argv[1]));
else await many();

async function many() {
  const CHECK = argv.includes("--check");
  const googles = CHECK ? ["measured"] : ["measured", "harsh"];
  const jobs = [];
  for (const google of googles) for (let seed = 1; seed <= 5; seed++) jobs.push({ google, seed });
  const results = await Promise.all(jobs.map((a) => new Promise((ok, bad) => {
    const p = spawn(process.execPath, ["--import", "./register.mjs", "admin.mjs", "--one", JSON.stringify(a)], { cwd: here });
    let out = "", errs = "";
    p.stdout.on("data", (d) => { out += d; });
    p.stderr.on("data", (d) => { errs += d; });
    p.on("close", (code) => {
      const line = out.trim().split("\n").pop();
      if (code !== 0 || !line.startsWith("{")) return bad(new Error(`run ${JSON.stringify(a)} failed:\n${errs || out}`));
      ok(JSON.parse(line));
    });
  })));
  const min = (ms) => (ms === null ? "never" : (ms / 60e3).toFixed(1));
  console.table(results.map((r) => ({
    google: r.google, seed: r.seed,
    "laptop 1 in after (min)": min(r.knowers[0]), "laptop 2 in after (min)": min(r.knowers[1]),
    "wrong tries sent": r.guessesSent, "most in 10 min": r.mostInWindow,
    "account paused (min)": (r.pausedMs / 60e3).toFixed(1),
  })));
  if (!CHECK) return;
  const fails = [];
  for (const r of results) {
    r.knowers.forEach((t, i) => { if (t === null || t > IN_BY) fails.push(`seed ${r.seed}: right-password laptop ${i + 1} not in within 20 minutes (${min(t)})`); });
    if (r.mostInWindow > MOST_IN_WINDOW) fails.push(`seed ${r.seed}: ${r.mostInWindow} wrong tries in 10 minutes (at most ${MOST_IN_WINDOW})`);
  }
  if (fails.length) { console.error("FAIL:\n  " + fails.join("\n  ")); process.exit(1); }
  console.log("OK: both right-password laptops got in, and the guesser was held back");
}

// ---- one simulated evening (same clock, randomness and Google as run.mjs) ----------
async function one(args) {
  // The page's SHA-256 answers at once here (see run.mjs).
  Object.defineProperty(globalThis.crypto.subtle, "digest", { value: async (alg, data) => {
    const b = createHash("sha256").update(data).digest();
    return b.buffer.slice(b.byteOffset, b.byteOffset + b.length);
  } });
  const V = readFileSync(new URL("../../version.txt", import.meta.url), "utf8").trim();
  const seed = Number(args.seed) || 1;
  function rng(s) {
    let a = s >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  Math.random = rng(seed * 7919 + 1);
  const NET = rng(seed * 15485863 + 2), R = rng(seed * 104729 + 3);
  const between = (lo, hi) => lo + R() * (hi - lo);
  let clock = 1_800_000_000_000;
  Date.now = () => clock;
  const queue = [];
  let seq = 0;
  const sleep = (ms) => new Promise((r) => {
    const e = { t: clock + Math.max(0, ms), s: seq++, r };
    let i = queue.length;
    while (i > 0 && (queue[i - 1].t > e.t || (queue[i - 1].t === e.t && queue[i - 1].s > e.s))) i--;
    queue.splice(i, 0, e);
  });
  const pending = new Set();
  const track = (p) => { pending.add(p); return p.finally(() => pending.delete(p)); };
  async function settle() {
    for (let i = 0; i < 3; i++) {
      while (pending.size) await Promise.allSettled([...pending]);
      await new Promise((r) => setImmediate(r));
    }
  }
  async function runAll(tasks) {
    let done = false;
    const all = Promise.all(tasks).then((v) => { done = true; return v; });
    await settle();
    while (!done && queue.length) { const e = queue.shift(); clock = e.t; e.r(); await settle(); }
    return all;
  }

  const GOOGLE = { measured: { T: 10, W: 10 * 60e3, D: 4 * 60e3 }, harsh: { T: 5, W: 60 * 60e3, D: 10 * 60e3 } }[args.google || "measured"];
  const { LEADER_UID, LEADER_EMAIL_NEW } = await import(`../../js/config.js?v=${V}`);
  const RIGHT = "Right-Admin-26", t0 = clock;
  const acct = { recent: [], until: 0, pausedMs: 0 };
  const wrongAt = [];
  const err = (code) => Object.assign(new Error(code), { code });
  globalThis.__simGoogle = {
    async signIn(email, pw) {
      await sleep(300 + NET() * 1200);
      if (email !== LEADER_EMAIL_NEW) throw err("auth/invalid-credential");
      if (clock < acct.until) { acct.pausedMs += clock + GOOGLE.D - acct.until; acct.until = clock + GOOGLE.D; throw err("auth/too-many-requests"); }
      if (pw === RIGHT) return { user: { uid: LEADER_UID } };
      wrongAt.push(clock);
      acct.recent = acct.recent.filter((t) => clock - t < GOOGLE.W);
      acct.recent.push(clock);
      if (acct.recent.length >= GOOGLE.T) { acct.until = clock + GOOGLE.D; acct.pausedMs += GOOGLE.D; acct.recent = []; }
      throw err("auth/invalid-credential");
    },
  };
  const stores = new Map();
  globalThis.__simStorage = (tag) => stores.get(tag.split(".")[0]);
  let pages = 0;
  async function openPage(dev) {
    if (!stores.has(dev)) {
      const m = new Map();
      stores.set(dev, { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); }, removeItem: (k) => { m.delete(k); } });
    }
    const q = `?v=${V}&dev=${dev}.r${pages++}`;
    const [g, d] = await track(Promise.all([import(`../../js/signin-guard.js${q}`), import(`../../js/db.js${q}`)]));
    return { guard: g.signInGuard("leader", "admin"), signIn: d.leaderSignIn, words: g.ADMIN_WORDS };
  }
  // forgot the (new) Admin password: a different guess each time, after each wait
  async function guesser(n) {
    const page = await openPage("g");
    for (let k = 0; k < n; k++) {
      const w = page.guard.waitLeft();
      if (w > 0) await sleep(w + between(1e3, 4e3));
      await page.guard.attempt(`guess-${k}`, page.signIn, page.words);
      await sleep(between(3e3, 10e3));
    }
  }
  // knows the right password; does what the screen says (waits, then tries again)
  async function knower(at, dev) {
    await sleep(at);
    const page = await openPage(dev), s = clock;
    for (let k = 0; k < 60 && clock - s < 2 * IN_BY; k++) {
      const w = page.guard.waitLeft();
      if (w > 0) await sleep(w + between(1e3, 4e3));
      if ((await page.guard.attempt(RIGHT, page.signIn, page.words)) === null) return clock - s;
      await sleep(between(3e3, 10e3));
    }
    return null;
  }
  const res = await runAll([guesser(10), knower(450e3, "k1"), knower(600e3, "k2")]);
  let most = 0;
  for (const t of wrongAt) most = Math.max(most, wrongAt.filter((u) => u >= t && u - t < WINDOW).length);
  console.log(JSON.stringify({ google: args.google || "measured", seed, knowers: res.slice(1),
    guessesSent: wrongAt.length, mostInWindow: most, pausedMs: acct.pausedMs, firstWrong: wrongAt.length ? wrongAt[0] - t0 : null }));
}
