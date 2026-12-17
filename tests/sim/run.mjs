// ONE simulated meeting of the sign-in stress test (stress.mjs runs many).
//   node --import ./register.mjs run.mjs '{"scenario":"change","google":"measured","code":"now","seed":1}'
// Prints one line of JSON with what happened.
//
// "now" runs the REAL page code (js/signin-guard.js and js/db.js voterSignIn),
// one fresh copy per page load, each phone with its own localStorage. "before"
// is the page before voting-17: one ED account, no guard, people retry freely.
// Google is simulated (globalThis.__simGoogle): per account, too many wrong
// passwords in a window pause that account, and then even the right password is
// refused. Time is simulated too (Date.now), so a 20-minute meeting runs in a second.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";

// The page's SHA-256 (crypto.subtle, signin-guard.js tagOf) answers at once here:
// the real one finishes on its own clock, and simulated time would run on meanwhile.
Object.defineProperty(globalThis.crypto.subtle, "digest", { value: async (alg, data) => {
  const b = createHash("sha256").update(data).digest();
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.length);
} });

const V = readFileSync(new URL("../../version.txt", import.meta.url), "utf8").trim();
const args = JSON.parse(process.argv[2] || "{}");
const seed = Number(args.seed) || 1;

// ---- seeded randomness: the page's own picks, the network, and people -------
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
const NET = rng(seed * 15485863 + 2);
const R = rng(seed * 104729 + 3);
const between = (lo, hi) => lo + R() * (hi - lo);

// ---- simulated time -----------------------------------------------------------
let clock = 1_800_000_000_000;
Date.now = () => clock;
const queue = [];
let seq = 0;
function sleep(ms) {
  return new Promise((r) => {
    const e = { t: clock + Math.max(0, ms), s: seq++, r };
    let i = queue.length;
    while (i > 0 && (queue[i - 1].t > e.t || (queue[i - 1].t === e.t && queue[i - 1].s > e.s))) i--;
    queue.splice(i, 0, e);
  });
}
const pending = new Set();
function track(p) { pending.add(p); return p.finally(() => pending.delete(p)); }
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

// ---- simulated Google ----------------------------------------------------------
// measured: our test on 2026-12-12 (11 wrong in 5 s paused an account; it lifted
// within about 4 minutes) and Dec 11 (one account paused by a room). Harsh: a
// guess at worse rules, to see where the pool gives way.
const GOOGLE = {
  measured: { T: 10, W: 10 * 60e3, D: 4 * 60e3 },
  harsh: { T: 5, W: 60 * 60e3, D: 10 * 60e3 },
}[args.google || "measured"];
const { ED_ACCOUNTS } = await import(`../../js/config.js?v=${V}`);
const RIGHT = "Right-Pass-26", OLD = "Old-Pass-25";
const accounts = new Map(ED_ACCOUNTS.map((a, i) => [a.email, { i, uid: a.uid, recent: [], wrong: 0, until: 0, pauses: 0 }]));
const G = { calls: 0, ok: 0, wrong: 0, refusedPaused: 0 };
const err = (code) => Object.assign(new Error(code), { code });
globalThis.__simGoogle = {
  async signIn(email, pw) {
    await sleep(300 + NET() * 1200);          // the network
    G.calls++;
    const a = accounts.get(email);
    if (!a) { G.wrong++; throw err("auth/invalid-credential"); }
    if (clock < a.until) { G.refusedPaused++; a.until = clock + GOOGLE.D; throw err("auth/too-many-requests"); }   // every try makes it longer
    if (pw === RIGHT) { G.ok++; return { user: { uid: a.uid } }; }
    G.wrong++; a.wrong++;
    a.recent = a.recent.filter((t) => clock - t < GOOGLE.W);
    a.recent.push(clock);                      // a right password does not clear the count (worse case)
    if (a.recent.length >= GOOGLE.T) { a.until = clock + GOOGLE.D; a.pauses++; a.recent = []; }
    throw err("auth/invalid-credential");
  },
};

// ---- phones and page loads --------------------------------------------------------
const stores = new Map();
function makeStore(refused) {
  if (refused) {
    const no = () => { throw Object.assign(new Error("The operation is insecure."), { name: "SecurityError" }); };
    return { getItem: no, setItem: no, removeItem: no };
  }
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); }, removeItem: (k) => { m.delete(k); } };
}
globalThis.__simStorage = (tag) => stores.get(tag.split(".")[0]);
let pages = 0;
async function openPage(dev) {
  const q = `?v=${V}&dev=${dev}.r${pages++}`;
  const [g, d] = await track(Promise.all([import(`../../js/signin-guard.js${q}`), import(`../../js/db.js${q}`)]));
  return { guard: g.signInGuard("ed", "vote"), signIn: d.voterSignIn, words: g.ED_WORDS };
}

// ---- people ---------------------------------------------------------------------
// right:  knows the password; sometimes mistypes it.
// stale:  the phone fills in the OLD saved password (filled: the page can tell);
//         taps Continue again sometimes, may reload (the phone fills it in
//         again), then types it by hand.
// unsure: types one to three wrong guesses (shared ones: the old password, last
//         year's), then asks the chair (1 to 3 minutes) and types it.
// hammer: worst case: a browser that refuses storage, reloads before every try
//         (so no wait holds), a new wrong guess every 4 to 8 s for 20 minutes.
// mis:    the chair announced the password with one letter wrong and corrects it
//         after SIM_CORRECT (5 minutes): until then everyone types the wrong one,
//         and after a "just refused" reloads with chance SIM_RELOAD (0.15). Some
//         phones (SIM_SAVED, 0.3) saved the wrong one and fill it in once after
//         the correction; then everyone types the right one.
// early+2: two hammers from the start, the room 8 to 11 minutes later (a QR code
//         shown long before the meeting).
const SCENARIOS = {
  normal: { n: 70, arrive: 180e3, mix: { right: 0.85, stale: 0.10, unsure: 0.05 }, typo: 0.10, hammers: 0 },
  change: { n: 70, arrive: 120e3, mix: { right: 0.35, stale: 0.50, unsure: 0.15 }, typo: 0.15, hammers: 0 },
  rush: { n: 70, arrive: 20e3, mix: { right: 0.35, stale: 0.50, unsure: 0.15 }, typo: 0.25, hammers: 0 },
  "change+2": { n: 70, arrive: 120e3, mix: { right: 0.35, stale: 0.50, unsure: 0.15 }, typo: 0.15, hammers: 2 },
  "change+5": { n: 70, arrive: 120e3, mix: { right: 0.35, stale: 0.50, unsure: 0.15 }, typo: 0.15, hammers: 5 },
  "early+2": { n: 70, arrive: 180e3, arriveFrom: 480e3, mix: { right: 0.85, stale: 0.10, unsure: 0.05 }, typo: 0.10, hammers: 2 },
  mis: { n: 70, arrive: 60e3, mix: { right: 1, stale: 0, unsure: 0 }, typo: 0.10, hammers: 0, mis: true },
};
const SC = SCENARIOS[args.scenario || "normal"];
const GIVE_UP = 20 * 60e3;
const GUESSES = [OLD, "Old-Pass-26", "Right-Pass-25", "MGH-ED-2026"];
const MIS = "Right-pass-26";   // the announced password, one letter wrong
const CORRECT = clock + Number(process.env.SIM_CORRECT || 300e3);
const RELOAD = Number(process.env.SIM_RELOAD ?? 0.15), SAVED = Number(process.env.SIM_SAVED ?? 0.3);
const people = [];
for (let i = 0; i < SC.n; i++) {
  const x = R();
  const kind = SC.mis ? "mis" : x < SC.mix.right ? "right" : x < SC.mix.right + SC.mix.stale ? "stale" : "unsure";
  const guesses = GUESSES.slice(0, 1 + Math.floor(R() * 3)).sort(() => R() - 0.5);
  people.push({ dev: `p${i}`, kind, arrive: (SC.arriveFrom || 0) + R() * SC.arrive, typo: SC.typo, guesses, refused: R() < 0.05, saves: R() < SAVED, s: {} });
}
for (let i = 0; i < SC.hammers; i++) people.push({ dev: `h${i}`, kind: "hammer", arrive: R() * 60e3, refused: true, s: {} });
for (const p of people) stores.set(p.dev, makeStore(p.refused));

const typo = () => RIGHT.slice(0, 5) + "-" + Math.floor(R() * 1e9).toString(36);
const byHand = (p) => (R() < p.typo ? typo() : RIGHT);
function decide(p, last) {
  const s = p.s;
  switch (p.kind) {
    case "right": return { value: byHand(p) };
    case "stale":
      if (!s.started) { s.started = true; return { value: OLD, filled: true }; }
      if (s.hand) return { value: byHand(p) };
      if (last === "wrong" && (s.taps || 0) < 2 && R() < 0.5) { s.taps = (s.taps || 0) + 1; return { value: OLD, filled: true }; }
      if ((last === "local" || last === "filled") && (s.reloads || 0) < 2 && R() < 0.3) { s.reloads = (s.reloads || 0) + 1; return { value: OLD, filled: true, reload: true }; }
      s.hand = true;
      return { value: byHand(p) };
    case "unsure":
      s.g = s.g || 0;
      if (!s.asked) {
        if (s.g < p.guesses.length && last !== "local") return { value: p.guesses[s.g++] };
        s.asked = true;
        return { value: byHand(p), first: between(60e3, 180e3) };
      }
      return { value: byHand(p) };
    case "hammer": return { value: "guess-" + Math.floor(R() * 1e9).toString(36), reload: true };
    case "mis":
      if (clock < CORRECT) return { value: MIS, reload: last === "local" && R() < RELOAD };
      if (p.saves && !s.filledOnce) { s.filledOnce = true; return { value: MIS, filled: true }; }
      return { value: byHand(p) };
  }
}
const think = (p) => (p.kind === "hammer" ? between(4e3, 8e3) : between(3e3, 10e3));
function kindOf(msg, words) {
  if (msg.startsWith("That's the password that was just refused") || msg.startsWith("Two ED accounts refused this password")) return "local";
  if (msg.startsWith("Your phone filled in a saved password")) return "filled";
  if (msg.includes("Sign-in is paused")) return "paused";
  if (msg.startsWith(words.wrong)) return "wrong";
  return "other";
}

let active = people.length;
async function personNow(p) {
  await sleep(p.arrive);
  const t0 = clock, r = { kind: p.kind, presses: 0, sawPaused: false, local: 0, held: 0, in: null };
  let page = await openPage(p.dev), last = null;
  while (clock - t0 < GIVE_UP) {
    const w = page.guard.waitLeft();
    if (w > 0) { r.held += w; await sleep(w + between(1e3, 5e3)); continue; }   // the button says "Wait"
    const act = decide(p, last);
    if (act.first) await sleep(act.first);
    if (act.reload) page = await openPage(p.dev);
    r.presses++;
    const msg = await page.guard.attempt(act.value, page.signIn, page.words, { filled: !!act.filled });
    if (msg === null) { r.in = clock - t0; break; }
    last = kindOf(msg, page.words);
    if (last === "paused") r.sawPaused = true;
    if (last === "local" || last === "filled") r.local++;
    await sleep(think(p));
  }
  return r;
}
async function personBefore(p) {
  await sleep(p.arrive);
  const t0 = clock, r = { kind: p.kind, presses: 0, sawPaused: false, local: 0, held: 0, in: null };
  let last = null;
  while (clock - t0 < GIVE_UP) {
    const act = decide(p, last);
    if (act.first) await sleep(act.first);
    r.presses++;
    try { await globalThis.__simGoogle.signIn(ED_ACCOUNTS[0].email, act.value); r.in = clock - t0; break; }
    catch (e) {
      last = String(e.code).includes("too-many") ? "paused" : "wrong";
      if (last === "paused") r.sawPaused = true;
      await sleep(last === "paused" && p.kind !== "hammer" ? between(30e3, 90e3) : think(p));
    }
  }
  return r;
}
const person = args.code === "before" ? personBefore : personNow;

// paused accounts, sampled every 10 s
let maxPaused = 0, pausedMin = 0;
async function sampler() {
  while (active > 0) {
    const n = [...accounts.values()].filter((a) => clock < a.until).length;
    maxPaused = Math.max(maxPaused, n);
    pausedMin += n * 10 / 60;
    await sleep(10e3);
  }
}
const results = await runAll([
  ...people.map((p) => person(p).finally(() => { active--; })),
  sampler(),
]);
const rs = results.slice(0, people.length).filter((r) => r.kind !== "hammer");
const times = rs.filter((r) => r.in !== null).map((r) => r.in).sort((a, b) => a - b);
const pct = (q) => (times.length ? times[Math.min(times.length - 1, Math.floor(q * times.length))] : null);
const accts = [...accounts.values()];
console.log(JSON.stringify({
  scenario: args.scenario, google: args.google, code: args.code, seed,
  people: rs.length, in: times.length,
  p50: pct(0.5), p95: pct(0.95), max: times.length ? times[times.length - 1] : null,
  sawPaused: rs.filter((r) => r.sawPaused).length,
  heldOver1min: rs.filter((r) => r.held > 60e3).length,
  presses: rs.reduce((a, r) => a + r.presses, 0),
  localBlocks: rs.reduce((a, r) => a + r.local, 0),
  googleCalls: G.calls, googleWrong: G.wrong, googleRefusedPaused: G.refusedPaused,
  accountsPaused: accts.filter((a) => a.pauses > 0).length, maxPausedAtOnce: maxPaused,
  pausedAccountMinutes: Math.round(pausedMin), mostWrongOnOneAccount: Math.max(...accts.map((a) => a.wrong)),
  pageLoads: pages, reports: globalThis.__simReports || 0, badReports: globalThis.__simBadReports || 0,
}));
