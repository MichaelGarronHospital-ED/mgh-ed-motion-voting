// SIGN-IN STRESS TEST: 70 people at a meeting, many of them with the wrong
// password, against a simulated Google that pauses an account after too many
// wrong passwords (run.mjs has the people and the rules). Runs each kind of
// meeting many times with different random draws, in parallel, and prints a table.
// Dev-only; touches nothing live.
//
//   cd tests/sim && node stress.mjs            (30 meetings per row)
//   node stress.mjs --seeds 100 --json out.json
//   node stress.mjs --pool 40                  (what if the ED password opened 40 accounts)
//   node stress.mjs --check                    (fails if anyone with the right
//                                               password stays locked out with the
//                                               page as it is now)
import { spawn } from "node:child_process";
import { availableParallelism } from "node:os";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const argv = process.argv.slice(2);
const opt = (name, d) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : d; };
const SEEDS = Number(opt("--seeds", 30));
const CHECK = argv.includes("--check");
const SCENARIOS = (opt("--scenarios", "normal,change,rush,change+2,change+5")).split(",");
const GOOGLES = (opt("--google", CHECK ? "measured" : "measured,harsh")).split(",");
if (opt("--pool", null)) process.env.SIM_POOL = opt("--pool");   // what-if: N ED accounts
const CODES = CHECK ? ["now"] : (opt("--code", "before,now")).split(",");
const here = fileURLToPath(new URL(".", import.meta.url));

function runOne(a) {
  return new Promise((ok, bad) => {
    const p = spawn(process.execPath, ["--import", "./register.mjs", "run.mjs", JSON.stringify(a)], { cwd: here });
    let out = "", errs = "";
    p.stdout.on("data", (d) => { out += d; });
    p.stderr.on("data", (d) => { errs += d; });
    p.on("close", (code) => {
      const line = out.trim().split("\n").pop();
      if (code !== 0 || !line.startsWith("{")) return bad(new Error(`run ${JSON.stringify(a)} failed:\n${errs || out}`));
      ok(JSON.parse(line));
    });
  });
}
const jobs = [];
for (const scenario of SCENARIOS) for (const google of GOOGLES) for (const code of CODES)
  for (let seed = 1; seed <= SEEDS; seed++) jobs.push({ scenario, google, code, seed });
const results = [];
let next = 0;
await Promise.all(Array.from({ length: Math.max(1, availableParallelism() - 1) }, async () => {
  while (next < jobs.length) { const j = jobs[next++]; results.push(await runOne(j)); }
}));

const min = (ms) => (ms === null || ms === undefined ? "-" : (ms / 60e3).toFixed(1));
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / (xs.length || 1);
const median = (xs) => { const s = [...xs].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
const rows = [];
for (const scenario of SCENARIOS) for (const google of GOOGLES) for (const code of CODES) {
  const rs = results.filter((r) => r.scenario === scenario && r.google === google && r.code === code);
  const out = rs.map((r) => r.people - r.in);
  rows.push({
    scenario, google, code, runs: rs.length,
    "locked out (avg / worst)": `${mean(out).toFixed(1)} / ${Math.max(...out)}`,
    "runs with anyone locked out": rs.filter((r) => r.in < r.people).length,
    "95% in by (min)": min(median(rs.map((r) => r.p95))),
    "last in (worst, min)": min(Math.max(...rs.map((r) => r.max ?? 0))),
    "saw paused (avg / worst)": `${mean(rs.map((r) => r.sawPaused)).toFixed(1)} / ${Math.max(...rs.map((r) => r.sawPaused))}`,
    "wrong to Google (avg)": Math.round(mean(rs.map((r) => r.googleWrong))),
    "accounts paused (avg / worst)": `${mean(rs.map((r) => r.accountsPaused)).toFixed(1)} / ${Math.max(...rs.map((r) => r.accountsPaused))}`,
    "most paused at once": Math.max(...rs.map((r) => r.maxPausedAtOnce)),
  });
}
console.table(rows);
const json = opt("--json", null);
if (json) writeFileSync(json, JSON.stringify({ rows, results }, null, 1));
if (CHECK) {
  // The page as it is now, with Google as we measured it: everyone with the right
  // password gets in, in every meeting, even with people hammering wrong guesses.
  const bad = results.filter((r) => r.google === "measured" && r.in < r.people);
  if (bad.length) { console.error(`FAIL: someone stayed locked out in ${bad.length} meetings`, bad.slice(0, 3)); process.exit(1); }
  console.log("OK: everyone got in, in every meeting");
}
