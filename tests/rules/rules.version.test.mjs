// ============================================================================
//  Which page the live rules are for (voting-21). rulesVersion/{n} is an empty
//  path that every signed-in account may get for n up to the rules' own number
//  (23 now, since voting-23); nothing is stored there and nobody writes it. The console's
//  rulesNeedUpdate() (js/db.js) asks for rulesVersion/<RULES_NEEDED>: rules
//  older than the page (not yet published, or rolled back) refuse it, so the
//  console says "needs a database update" on load. Before this, the console
//  only tried a read that has worked since step 1, so rules that shut out
//  half the ED accounts showed nothing on the Admin account.
//
//  Each later rules change raises both numbers, the rules first.
// ============================================================================
import { before, after, describe, it } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { initializeTestEnvironment, assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDoc, getDocs, collection, setDoc, deleteDoc } from "firebase/firestore";
import { setUp, tearDown, ed, leader, account, app, as, anonUser, stranger, signedOut } from "./helpers.mjs";

const CONFIG = readFileSync(new URL("../../js/config.js", import.meta.url), "utf8");
const NEEDED = Number(/export const RULES_NEEDED = (\d+);/.exec(CONFIG)?.[1]);
const pool = (n) => account(`ed-pool-${n}`, `ed-${n}@mgh-ed-voting.invalid`);

describe("rulesVersion (these rules)", () => {
  before(setUp);
  after(tearDown);
  it("the page's RULES_NEEDED is a whole number these rules answer", () => {
    assert.ok(Number.isInteger(NEEDED) && NEEDED >= 22, "js/config.js RULES_NEEDED");
  });
  it("Admin and every kind of ED account may get rulesVersion up to the rules' number", async () => {
    for (const db of [leader(), ed(), pool(1), pool(39)]) {
      await assertSucceeds(getDoc(doc(db, `rulesVersion/${NEEDED}`)));
      await assertSucceeds(getDoc(doc(db, "rulesVersion/1")));
    }
  });
  it("a higher number, a name that is not a number, or a list is refused", async () => {
    for (const db of [leader(), ed()]) {
      await assertFails(getDoc(doc(db, `rulesVersion/${NEEDED + 1}`)));
      await assertFails(getDoc(doc(db, "rulesVersion/999")));
      await assertFails(getDoc(doc(db, "rulesVersion/x21")));
      await assertFails(getDoc(doc(db, "rulesVersion/-1")));
      await assertFails(getDocs(collection(db, "rulesVersion")));
    }
  });
  it("nobody signed out, anonymous or unknown gets it, and nobody writes it", async () => {
    for (const db of [signedOut(), anonUser(), stranger(), account("ed-pool-40", "ed-40@mgh-ed-voting.invalid")])
      await assertFails(getDoc(doc(db, `rulesVersion/${NEEDED}`)));
    for (const db of [leader(), ed()]) {
      await assertFails(setDoc(doc(db, `rulesVersion/${NEEDED}`), { v: NEEDED }));
      await assertFails(deleteDoc(doc(db, `rulesVersion/${NEEDED}`)));
    }
  });
  it("the real rulesNeedUpdate() says no under these rules", async () => {
    const a = await app();
    as(leader());
    assert.equal(await a.rulesNeedUpdate(), false);
  });
});

// Older rules, from git: voting-19 (before the forty accounts), voting-20 (no
// rulesVersion), voting-21 (rulesVersion up to 21; live before voting-22), voting-22 (up to
// 22; live before voting-23), and R9 (the last of the October
// tags, which must never be published again). Each must make the console say
// "needs a database update". A shallow clone without these commits skips
// (CI fetches the whole history).
function rulesAt(ref) {
  try {
    return execFileSync("git", ["show", `${ref}:firestore.rules`],
      { cwd: new URL("../..", import.meta.url), encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
  } catch (e) { return null; }
}
for (const [label, ref] of [["voting-19", "4f68769"], ["voting-20", "2d06cdb"], ["voting-21", "85cfef6"], ["voting-22", "rules-voting-22-2026-12-16"], ["R9", "rules-voting-R9-2026-10-17"]]) {
  describe(`rules older than the page: ${label}`, () => {
    const text = rulesAt(ref);
    let env;
    before(async () => {
      if (!text) return;
      const host = process.env.FIRESTORE_EMULATOR_HOST || "127.0.0.1:8181";
      env = await initializeTestEnvironment({
        projectId: "ed-motion-voting-test",
        firestore: { rules: text, host: host.split(":")[0], port: Number(host.split(":")[1]) },
      });
    });
    after(async () => { if (env) await env.cleanup(); });
    it("the real rulesNeedUpdate() says yes on the Admin account", { skip: !text && `${ref} not in this clone` }, async () => {
      const a = await app();
      as(env.authenticatedContext("3eigCLaK0RQ5PmVhxfDgI0qoYzQ2",
        { email: "leadership@mgh-ed-voting.invalid", firebase: { sign_in_provider: "password", identities: {} } }).firestore());
      assert.equal(await a.rulesNeedUpdate(), true);
    });
  });
}
