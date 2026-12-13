// ============================================================================
//  Every source each page of THIS step reads must be readable under these
//  rules, as the account that page runs as (ED for the voter page, Leadership
//  for the console). A page waiting on data its live rules refuse would hang,
//  so each step of the voting upgrade adds its sources here.
//
//  Step 1 (saved results): console: polls, ballots, config/roster,
//  config/settings (may be missing), log. Voter page: polls, ballots,
//  config/roster.
//  Step 2 (voters' board): console adds config/live and config/history. The
//  voter page reads config/live, config/roster, config/history (on a tap), and
//  as fallbacks: the open motions (where status == open), the closed motions
//  once, one motion and its ballots (a late result counted once).
//  Step 3 (settings, roster paste): no new source (config/settings was already read).
//  Step 4 (meetings): the console adds meetings (in the load gate) and one
//  meeting's change log; the voter page gets meeting data through the board.
//  Step 5 (projector): the console adds config/screen; the projector (ED or
//  leadership sign-in) reads config/live, config/screen, config/roster, the
//  open motion's ballots, and one motion with its ballots (a late result).
//  Step 6 (questions and elections): no new source.
//  Step 7 (attendance and receipts): the console and the projector read a
//  meeting's attendance; the voter page reads its own ballot once ("Check my
//  recorded vote").
//  Cleanup after step 7: the voter page no longer falls back to reading the
//  motions when config/live or config/history is missing.
//  voting-14 (closed ballots Admin only): the voter page reads its own ballot
//  only while the motion is open (voting, "Check my recorded vote"), and
//  neither the voter page nor an ED projector counts a late result from the
//  ballots any more; only an Admin sign-in does (rules.privacy covers closed).
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import assert from "node:assert/strict";
import { doc, collection, getDoc, getDocs, query, orderBy, limit, where, onSnapshot } from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, seed, past, ballotFor } from "./helpers.mjs";

before(setUp);
after(tearDown);
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("polls/p1", { text: "A", order: 0, status: "open", voteCount: 1 });
  await seed("polls/p1/votes/ash", ballotFor("ash", "favour"));
  await seed("config/roster", { groups: {} });
  await seed("log/e1", { at: past(), action: "close", pollId: "p1" });
});

const SOURCES = {
  console: [
    ["polls (ordered)", (db) => getDocs(query(collection(db, "polls"), orderBy("order")))],
    ["a motion's ballots", (db) => getDocs(collection(db, "polls/p1/votes"))],
    ["config/roster", (db) => getDoc(doc(db, "config/roster"))],
    ["config/settings (missing is fine)", (db) => getDoc(doc(db, "config/settings"))],
    ["the change log, newest first", (db) => getDocs(query(collection(db, "log"), orderBy("at", "desc"), limit(50)))],
    ["one motion's change log", (db) => getDocs(query(collection(db, "log"), where("pollId", "==", "p1")))],
    ["config/live (may be missing)", (db) => getDoc(doc(db, "config/live"))],
    ["config/history (may be missing)", (db) => getDoc(doc(db, "config/history"))],
    ["meetings", (db) => getDocs(collection(db, "meetings"))],
    ["config/screen (may be missing)", (db) => getDoc(doc(db, "config/screen"))],
    ["a meeting's attendance", (db) => getDocs(collection(db, "meetings/m1/attendance"))],
    ["one meeting's change log", (db) => getDocs(query(collection(db, "log"), where("meetingId", "==", "m1")))],
  ],
  voter: [
    ["config/live", (db) => getDoc(doc(db, "config/live"))],
    ["config/roster", (db) => getDoc(doc(db, "config/roster"))],
    ["config/history (on a tap)", (db) => getDoc(doc(db, "config/history"))],
    ["one motion (a late result)", (db) => getDoc(doc(db, "polls/p1"))],
    ["its own ballot, open motion (voting, Check my recorded vote)", (db) => getDoc(doc(db, "polls/p1/votes/ash"))],
  ],
  projector: [
    ["config/live", (db) => getDoc(doc(db, "config/live"))],
    ["config/screen", (db) => getDoc(doc(db, "config/screen"))],
    ["config/roster", (db) => getDoc(doc(db, "config/roster"))],
    ["the open motion's ballots", (db) => getDocs(collection(db, "polls/p1/votes"))],
    ["one motion (a late result)", (db) => getDoc(doc(db, "polls/p1"))],
    ["the meeting's attendance", (db) => getDocs(collection(db, "meetings/m1/attendance"))],
  ],
};

describe("step 7 pages read only what the rules allow", () => {
  for (const [name, read] of SOURCES.console) {
    it(`console (Leadership) can read ${name}`, async () => { await assertSucceeds(read(leader())); });
  }
  for (const [name, read] of SOURCES.voter) {
    it(`voter page (ED) can read ${name}`, async () => { await assertSucceeds(read(ed())); });
  }
  for (const [name, read] of SOURCES.projector) {
    it(`projector (ED) can read ${name}`, async () => { await assertSucceeds(read(ed())); });
    it(`projector (Leadership) can read ${name}`, async () => { await assertSucceeds(read(leader())); });
  }
  // voting-21: the phone keeps a listener on its own ballot while the motion is
  // open and it holds a receipt for it (Admin removed it, another phone changed it).
  it("voter page (ED) can listen to its own ballot while the motion is open, and is refused once it closes", async () => {
    const listen = (db, path) => new Promise((resolve, reject) => {
      const stop = onSnapshot(doc(db, path), (s) => { stop(); resolve(s); }, reject);
    });
    const s = await listen(ed(), "polls/p1/votes/ash");
    assert.equal(s.data().choice, "favour");
    await seed("polls/c1", { text: "B", order: 1, status: "closed", voteCount: 1 });
    await seed("polls/c1/votes/ash", ballotFor("ash", "favour"));
    await assert.rejects(listen(ed(), "polls/c1/votes/ash"), (e) => e.code === "permission-denied");
  });
  it("the voter page never needs the change log, and cannot read it", async () => {
    await assertFails(getDocs(query(collection(ed(), "log"), limit(1))));
  });
});
