// ============================================================================
//  Frozen, re-opened and re-voted motions: one refusal at a time.
//    - a saved motion changes only its few editable details (archive, trash,
//      move, order, mover, seconder, notes, number, amends)
//    - a re-open changes only what it must: open again, the result moved to
//      priorResults (older entries untouched), the frozen categories dropped,
//      the server's time, a "reopen" log entry
//    - a re-vote link changes only supersededBy (a motion id) and lastLog
//    - once voting has started, what people are voting on does not change;
//      a question has 2 to 20 options and whole-number seats
//    - a saved result has a known outcome word and every required part
//    - a voter writes only a ballot of the right shape, while the motion is
//      open, and the +1 to voteCount
//  THE ONE RULE OF THIS FILE: every refused write has a twin, the same write
//  without its one bad part, which must succeed. So each refusal tests exactly
//  one check in firestore.rules, and removing that check makes a test fail.
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, collection, setDoc, updateDoc, writeBatch, serverTimestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, seed, readRaw, past, ballotFor, app, as,
  closeAndSave, resultObj, reopenWrites } from "./helpers.mjs";

before(setUp);
after(tearDown);

const OPENED = past(120000);
const RULE = { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" };
const OTHER_RULE = { ...RULE, threshold: "twoThirds" };
const opts = (n) => Array.from({ length: n }, (_, i) => ({ id: "o" + (i + 1), label: "Option " + (i + 1) }));
const question = (n, extra = {}) => ({ text: "Pick one", order: 9, status: "draft", voteCount: 0, archived: false, deleted: false,
  kind: "choice", style: "question", options: opts(n), optionIds: opts(n).map((o) => o.id), seats: 1, ...extra });
const draft = (extra = {}) => ({ text: "New draft", order: 8, status: "draft", voteCount: 0, archived: false, deleted: false,
  threshold: "majority", ...extra });

beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("config/roster", { groups: {} });
  // open, with two votes and a rule snapshot (made-up names)
  await seed("polls/m1", { text: "Motion one", order: 0, status: "open", voteCount: 2, archived: false, deleted: false,
    openedAt: OPENED, threshold: "majority", rule: RULE });
  await seed("polls/m1/votes/pat-example", ballotFor("pat-example", "favour"));
  await seed("polls/m1/votes/sam-sample", ballotFor("sam-sample", "against", { group: "2", weight: 0.5 }));
  // closed, one ballot, no result yet
  await seed("polls/closed", { text: "Closed motion", order: 1, status: "closed", voteCount: 1, archived: false, deleted: false });
  await seed("polls/closed/votes/lee-sample", ballotFor("lee-sample", "against"));
  // drafts: a motion and a question with three options
  await seed("polls/d1", draft({ text: "Draft", order: 2 }));
  await seed("polls/q", question(3, { order: 3 }));
});

const saveM1 = () => closeAndSave("m1", OPENED);

// A re-vote (or run-off) link of a saved motion, as revoteMotion writes it:
// a "revote" log entry and supersededBy + lastLog in one batch. `edit` may
// change the motion update before the commit.
function linkWrites(L, edit, id = "m1") {
  const b = writeBatch(L);
  const logRef = doc(collection(L, "log"));
  b.set(logRef, { at: serverTimestamp(), action: "revote", pollId: id });
  const upd = { supersededBy: "m9", lastLog: logRef.id };
  if (edit) edit(upd);
  b.update(doc(L, `polls/${id}`), upd);
  return b.commit();
}

describe("a saved motion stays frozen", () => {
  it("each locked field, alone, is refused; archiving the same motion still works", async () => {
    assert.equal(await saveM1(), "saved");
    const L = leader();
    const cur = await readRaw("polls/m1");
    const m1 = doc(L, "polls/m1");
    await assertFails(updateDoc(m1, { status: "open" }));
    await assertFails(updateDoc(m1, { priorResults: [cur.result] }));
    await assertFails(updateDoc(m1, { rule: OTHER_RULE }));
    await assertFails(updateDoc(m1, { closedAt: serverTimestamp() }));
    await assertFails(updateDoc(m1, { closeOfOpenedAt: past(999999) }));
    await assertFails(updateDoc(m1, { openedAt: serverTimestamp() }));
    await assertSucceeds(updateDoc(m1, { archived: true }));
  });
  it("a re-vote link that also changes the result, the categories or the wording is refused; the link alone passes", async () => {
    await saveM1();
    const L = leader();
    await assertFails(linkWrites(L, (u) => { u.result = resultObj({ outcome: "fail" }); }));
    await assertFails(linkWrites(L, (u) => { u.lockedGroups = { "pat-example": "2" }; }));
    await assertFails(linkWrites(L, (u) => { u.text = "Changed wording"; }));
    await assertFails(linkWrites(L, (u) => { u.supersededBy = 123; }));      // not a motion id
    await assertSucceeds(linkWrites(L));
    assert.equal((await readRaw("polls/m1")).supersededBy, "m9");
  });
  it("a new motion starts as a plain draft: no result, no earlier results, not already open", async () => {
    const L = leader();
    const plain = { ...resultObj(), savedAt: past() };
    await assertFails(setDoc(doc(L, "polls/n1"), draft({ result: resultObj() })));
    await assertFails(setDoc(doc(L, "polls/n1"), draft({ priorResults: [plain] })));
    await assertFails(setDoc(doc(L, "polls/n1"), draft({ status: "open" })));
    await assertSucceeds(setDoc(doc(L, "polls/n1"), draft()));
  });
});

describe("re-open changes only what it must", () => {
  const LOG = { action: "reopen", pollId: "m1", reason: "Closed early by mistake." };
  it("one wrong part at a time is refused; the plain re-open passes", async () => {
    await saveM1();
    const L = leader();
    await assertFails(reopenWrites(L, LOG, null, (u) => { delete u.result; }));          // keeps its result
    await assertFails(reopenWrites(L, LOG, null, (u) => { delete u.lockedGroups; }));    // keeps the frozen categories
    await assertFails(reopenWrites(L, LOG, null, (u) => { u.text = "Changed wording"; }));
    await assertFails(reopenWrites(L, LOG, null, (u) => { u.rule = OTHER_RULE; }));
    await assertFails(reopenWrites(L, LOG, null, (u) => { u.status = "closed"; }));      // result moved, motion left closed
    await assertFails(reopenWrites(L, LOG, null, (u) => { u.openedAt = past(5000); }));  // back-dated
    const before = await readRaw("polls/m1");
    assert.equal(before.status, "closed");
    assert.ok(before.result, "nothing above was written");
    await assertSucceeds(reopenWrites(L, LOG));
    const p = await readRaw("polls/m1");
    assert.equal(p.status, "open");
    assert.equal(p.result, undefined);
  });
  it("a second re-open cannot rewrite the earlier saved result", async () => {
    await saveM1();
    const a = await app();
    as(leader());
    assert.equal(await a.reopenMotion("m1", "Closed early by mistake."), "reopened");
    const opened = await readRaw("polls/m1");
    await a.closeMotion("m1", { openedAt: opened.openedAt, votes: await a.getVotesFromServer("m1") });
    assert.equal(await a.saveResult("m1"), "saved");
    const cur = await readRaw("polls/m1");
    assert.equal(cur.priorResults.length, 1);
    const L = leader();
    const older = { ...cur.priorResults[0], outcome: cur.priorResults[0].outcome === "pass" ? "fail" : "pass" };
    await assertFails(reopenWrites(L, LOG, [older, cur.result]));
    await assertSucceeds(reopenWrites(L, LOG));
    assert.equal((await readRaw("polls/m1")).priorResults.length, 2);
  });
});

describe("once voting has started", () => {
  it("the wording, rule, pass threshold and options of a motion with votes are locked; the same edits on a draft pass", async () => {
    const L = leader();
    const edits = [{ text: "Changed wording" }, { rule: OTHER_RULE }, { threshold: "twoThirds" }, { optionIds: ["o1", "o2"] }];
    for (const e of edits) await assertFails(updateDoc(doc(L, "polls/m1"), e));
    for (const e of edits) await assertSucceeds(updateDoc(doc(L, "polls/d1"), e));
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { notes: "Seconded from the floor." }));
  });
  it("a question has at most 20 options and whole-number seats below the option count", async () => {
    const L = leader();
    await assertFails(setDoc(doc(L, "polls/n21"), question(21)));
    await assertSucceeds(setDoc(doc(L, "polls/n20"), question(20)));
    await assertFails(setDoc(doc(L, "polls/s15"), question(3, { seats: 1.5 })));
    await assertSucceeds(setDoc(doc(L, "polls/s1"), question(3, { seats: 1 })));
    await assertFails(updateDoc(doc(L, "polls/q"), { seats: 3 }));
    await assertSucceeds(updateDoc(doc(L, "polls/q"), { seats: 2 }));
  });
});

describe("a saved result has the right shape", () => {
  it("an unknown outcome word, a missing part or a plain string is refused; a full result passes", async () => {
    const L = leader();
    const c = doc(L, "polls/closed");
    const without = (k) => { const r = resultObj(); delete r[k]; return r; };
    await assertFails(updateDoc(c, { result: resultObj({ outcome: "passed" }) }));
    await assertFails(updateDoc(c, { result: without("quorumNeeded") }));
    await assertFails(updateDoc(c, { result: without("rule") }));
    await assertFails(updateDoc(c, { result: "pass" }));
    await assertSucceeds(updateDoc(c, { result: resultObj() }));
  });
});

describe("voters change only a ballot and the +1", () => {
  it("the +1 with any other change is refused; the +1 alone passes", async () => {
    const E = ed();
    await assertFails(updateDoc(doc(E, "polls/m1"), { voteCount: 3, status: "closed" }));
    await assertFails(updateDoc(doc(E, "polls/m1"), { voteCount: 3, text: "x" }));
    await assertSucceeds(updateDoc(doc(E, "polls/m1"), { voteCount: 3 }));
  });
  it("a well-formed change to a closed motion's ballot is refused; the same change on an open motion passes", async () => {
    const E = ed();
    const change = () => ({ choice: "favour", submissionCount: 2, lastAt: serverTimestamp() });
    await assertFails(updateDoc(doc(E, "polls/closed/votes/lee-sample"), change()));     // no read first
    await assertSucceeds(updateDoc(doc(E, "polls/m1/votes/sam-sample"), change()));
  });
  it("an unknown choice, or picks on a motion ballot, is refused", async () => {
    const E = ed();
    const b = doc(E, "polls/m1/votes/pat-example");
    await assertFails(updateDoc(b, { choice: "banana", submissionCount: 2, lastAt: serverTimestamp() }));
    await assertFails(updateDoc(b, { picks: ["o1"], submissionCount: 2, lastAt: serverTimestamp() }));
    await assertSucceeds(updateDoc(b, { choice: "against", submissionCount: 2, lastAt: serverTimestamp() }));
  });
});
