// Shows the stress check bites (voting-23): each deliberate break of the sign-in
// code below must make `node stress.mjs --check` fail. hooks.mjs makes the break
// (SIM_MUTANT), in the simulated pages only; the files are not changed.
//   cd tests/sim && node mutants.mjs
// (Not remembering paused accounts, PAUSED_MS = 0, is caught by the browser tests,
// tests/test_signin_guard.py: the simulated room never meets it.)
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
const MUTANTS = [
  ["slot0", "normal,change,rush"],   // every new phone starts on ed@: about one account paused per meeting
  ["memonly", "mis"],                // a refused password forgotten on reload: most accounts paused
];
function check(mutant, scenarios) {
  return new Promise((ok) => {
    const p = spawn(process.execPath, ["stress.mjs", "--check", "--seeds", "10", "--scenarios", scenarios],
      { cwd: here, env: { ...process.env, SIM_MUTANT: mutant } });
    let errs = "";
    p.stdout.on("data", () => {});
    p.stderr.on("data", (d) => { errs += d; });
    p.on("close", (code) => ok({ code, errs }));
  });
}
let bad = 0;
for (const [mutant, scenarios] of MUTANTS) {
  const { code, errs } = await check(mutant, scenarios);
  const caught = code !== 0 && errs.includes("FAIL");
  console.log(`${caught ? "caught" : "NOT CAUGHT"}: ${mutant} (${scenarios})${caught ? ": " + errs.split("\n").slice(0, 2).join(" ").trim() : ""}`);
  if (!caught) { bad++; if (errs) console.error(errs); }
}
if (bad) { console.error(`FAIL: the stress check missed ${bad} deliberate break(s)`); process.exit(1); }
console.log("OK: the stress check fails on every deliberate break");
