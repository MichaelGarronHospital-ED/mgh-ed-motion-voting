// ============================================================================
//  Sign-in problem reports (voting-17): a signed-in device sends its own list
//  of failed sign-ins (signin-guard.js). Plain text of bounded size, the
//  server's time, ED or Admin; only Admin reads them; nobody edits or deletes.
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDoc, getDocs, collection, setDoc, deleteDoc, updateDoc, serverTimestamp, Timestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, account, seed, app, as, anonUser, stranger, signedOut } from "./helpers.mjs";

before(setUp);
after(tearDown);
beforeEach(async () => { await testEnv.clearFirestore(); });
const LINES = "2026-12-11T15:58:02.000Z vote auth/invalid-credential\n2026-12-11T16:01:40.000Z vote auth/too-many-requests";
const report = (extra = {}) => ({ at: serverTimestamp(), acct: "ed", lines: LINES, device: "Mozilla/5.0 (iPhone)", ...extra });

describe("sign-in problem reports", () => {
  it("the real sendSignInReport passes for ED and Admin, and Admin reads them back", async () => {
    const a = await app();
    as(ed());
    await assertSucceeds(a.sendSignInReport("ed", LINES, "Mozilla/5.0 (iPhone)"));
    as(leader());
    await assertSucceeds(a.sendSignInReport("leader", "2026-12-11T15:58:02.000Z admin auth/invalid-credential", "Mac"));
    const list = await a.getSignInReports(30);
    assert.equal(list.length, 2);
    assert.deepEqual(list.map((r) => r.acct).sort(), ["ed", "leader"]);
  });
  it("nobody but Admin reads them", async () => {
    await seed("signins/r1", { ...report(), at: Timestamp.now() });
    await assertFails(getDoc(doc(ed(), "signins/r1")));
    await assertFails(getDocs(collection(ed(), "signins")));
    await assertFails(getDoc(doc(signedOut(), "signins/r1")));
    await assertSucceeds(getDoc(doc(leader(), "signins/r1")));
  });
  it("only a signed-in ED or Admin device sends one", async () => {
    for (const db of [signedOut(), anonUser(), stranger()])
      await assertFails(setDoc(doc(db, "signins/x"), report()));
  });
  it("refused with the phone's own time, another account name, extra fields, or too much text", async () => {
    await assertFails(setDoc(doc(ed(), "signins/a"), report({ at: Timestamp.now() })));
    await assertFails(setDoc(doc(ed(), "signins/b"), report({ acct: "someone" })));
    await assertFails(setDoc(doc(ed(), "signins/c"), report({ name: "Pat Example" })));
    await assertFails(setDoc(doc(ed(), "signins/d"), report({ lines: "" })));
    await assertFails(setDoc(doc(ed(), "signins/e"), report({ lines: "x".repeat(3001) })));
    await assertFails(setDoc(doc(ed(), "signins/f"), report({ lines: ["a", "b"] })));
    await assertFails(setDoc(doc(ed(), "signins/g"), report({ device: "x".repeat(301) })));
    const { device, ...noDevice } = report();
    await assertFails(setDoc(doc(ed(), "signins/h"), noDevice));
    await assertSucceeds(setDoc(doc(ed(), "signins/i"), report({ lines: "x".repeat(3000), device: "" })));
  });
  // voting-23 (G80): a report labelled "Admin password" comes only from the Admin
  // account, and holds at most 30 failures (signin-guard.js LOG_MAX), so a report
  // can never claim more than a device keeps.
  it("an Admin password report only from Admin, and at most 30 lines", async () => {
    const line = (i) => `2026-12-11T15:${String(i % 60).padStart(2, "0")}:02.000Z vote auth/invalid-credential ed-7`;
    const many = (n) => Array.from({ length: n }, (_, i) => line(i)).join("\n");
    await assertFails(setDoc(doc(ed(), "signins/a"), report({ acct: "leader" })));
    await assertFails(setDoc(doc(account("ed-pool-7", "ed-7@mgh-ed-voting.invalid"), "signins/b"), report({ acct: "leader" })));
    await assertFails(setDoc(doc(ed(), "signins/c"), report({ lines: many(31) })));
    await assertFails(setDoc(doc(leader(), "signins/d"), report({ acct: "leader", lines: many(31) })));
    await assertSucceeds(setDoc(doc(ed(), "signins/e"), report({ lines: many(30) })));
    await assertSucceeds(setDoc(doc(leader(), "signins/f"), report({ acct: "leader", lines: many(30) })));
    // the projector and voting page send "ed" even under an Admin sign-in
    await assertSucceeds(setDoc(doc(leader(), "signins/g"), report({ acct: "ed" })));
  });
  it("the previous page's exact reports still pass (voting-22: three words a line)", async () => {
    const old = "2026-12-11T15:58:02.000Z vote auth/invalid-credential\n2026-12-11T15:58:40.000Z screen auth/network-request-failed";
    await assertSucceeds(setDoc(doc(ed(), "signins/o1"), { at: serverTimestamp(), acct: "ed", lines: old, device: "Mozilla/5.0 (iPhone)" }));
    await assertSucceeds(setDoc(doc(leader(), "signins/o2"),
      { at: serverTimestamp(), acct: "leader", lines: "2026-12-11T15:58:02.000Z admin auth/invalid-credential", device: "Mac" }));
    await assertSucceeds(setDoc(doc(leader(), "signins/o3"), { at: serverTimestamp(), acct: "ed", lines: old, device: "" }));
  });
  it("the real sendSignInReport passes with the account on each line, and getSignInPage pages", async () => {
    const a = await app();
    as(ed());
    for (let i = 0; i < 5; i++)
      await assertSucceeds(a.sendSignInReport("ed", `2026-12-11T15:5${i}:02.000Z vote auth/invalid-credential ed-${i}`, "iPhone"));
    as(leader());
    const p1 = await a.getSignInPage(3);
    assert.equal(p1.length, 3);
    const p2 = await a.getSignInPage(3, p1[2]);
    assert.equal(p2.length, 2);
    assert.equal(new Set([...p1, ...p2].map((r) => r.id)).size, 5);
  });
  it("never edited or deleted, not even by Admin", async () => {
    await seed("signins/r1", { ...report(), at: Timestamp.now() });
    await assertFails(updateDoc(doc(ed(), "signins/r1"), { lines: "changed" }));
    await assertFails(updateDoc(doc(leader(), "signins/r1"), { lines: "changed" }));
    await assertFails(deleteDoc(doc(ed(), "signins/r1")));
    await assertFails(deleteDoc(doc(leader(), "signins/r1")));
  });
});
