// ============================================================================
//  Saved results (R1): what the rules promise once a result is saved.
//    - a result is written once, only to a motion already closed, in its own
//      write, with the server's time; it never changes afterwards
//    - re-opening needs a "reopen" change-log entry made in the same write, a
//      saved result, priorResults extended by exactly that result, and the
//      frozen categories dropped; never on a motion replaced by a re-vote
//    - a close names the opening it closes (closeOfOpenedAt)
//    - ballots of a closed motion are locked, for leadership too
//    - a motion is deleted only from the Trash, its ballots only after it
//    - the change log is leadership's only, and never edited
//  Many cases run the REAL page code (js/db.js) against the emulator.
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import {
  doc, collection, getDoc, getDocs, setDoc, updateDoc, deleteDoc, writeBatch, serverTimestamp,
  deleteField, Timestamp, query, limit,
} from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, seed, readRaw, past, ballotFor, app, as,
  closeAndSave as saveAfterClose, resultObj, reopenWrites, rosterPerson } from "./helpers.mjs";

before(setUp);
after(tearDown);

// Two people from the shipped roster (js/roster.js), so the real page code
// counts them as a full vote and a half vote; their names are never typed here.
const FULL = rosterPerson("GROUP1", 0), FULL2 = rosterPerson("GROUP1", 1), HALF = rosterPerson("GROUP2", 0);
const OPENED = past(120000);
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("config/roster", { groups: {} });
  // open motion opened by the new page (has openedAt and a rule)
  await seed("polls/m1", { text: "Motion one", order: 0, status: "open", voteCount: 2, archived: false, deleted: false,
    openedAt: OPENED, rule: { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" } });
  await seed(`polls/m1/votes/${FULL.slug}`, ballotFor(FULL.slug, "favour"));
  await seed(`polls/m1/votes/${HALF.slug}`, ballotFor(HALF.slug, "against", { group: "2", weight: 0.5 }));
  // an old closed motion: no result, no closedAt, no lockedGroups
  await seed("polls/old", { text: "Old motion", order: 1, status: "closed", voteCount: 1, archived: false, deleted: false });
  await seed(`polls/old/votes/${FULL.slug}`, ballotFor(FULL.slug, "favour"));
  // a draft
  await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false });
});

const closeAndSave = (id = "m1") => saveAfterClose(id, OPENED);

describe("closing and saving (the real closeMotion and saveResult)", () => {
  it("closes, saves once, and the saved result is what the ballots say", async () => {
    assert.equal(await closeAndSave(), "saved");
    const p = await readRaw("polls/m1");
    assert.equal(p.status, "closed");
    assert.ok(p.closedAt instanceof Timestamp);
    assert.ok(p.result.savedAt instanceof Timestamp);
    assert.equal(p.result.outcome, "noq");             // 2 voters of 48 eligible
    assert.deepEqual(p.result.weight, { favour: 1, against: 0.5, abstain: 0 });
    assert.equal(p.lockedGroups[FULL.slug], "1");
    const a = await app();
    assert.equal(await a.saveResult("m1"), "skipped");   // never twice
  });
  it("an abstention is saved as its own points, never for or against", async () => {
    // A made-up full-vote physician abstains: the page learns the category from
    // config/roster, as the console does, and the listener is put back after.
    const a = await app();
    as(leader());
    const SLUG = "pat-example";
    const listen = (want) => new Promise((res) => {
      const off = a.onRosterOverrides((g) => { if ((g[SLUG] || null) === want) { off(); res(); } });
    });
    await seed("config/roster", { groups: { [SLUG]: "1" } });
    await listen("1");
    await seed(`polls/m1/votes/${SLUG}`, ballotFor(SLUG, "abstain"));
    await seed("polls/m1", { ...(await readRaw("polls/m1")), voteCount: 3 });
    try {
      assert.equal(await closeAndSave(), "saved");
      const r = (await readRaw("polls/m1")).result;
      assert.deepEqual(r.weight, { favour: 1, against: 0.5, abstain: 1 });
      assert.deepEqual(r.count, { favour: 1, against: 1, abstain: 1 });
      assert.equal(r.totalVotes, 3);
    } finally {
      await seed("config/roster", { groups: {} });
      await listen(null);
    }
  });
  it("a write-in ballot missing from the close list, given a category before a delayed save, is saved at 0 points (voting-23, F318)", async () => {
    // A made-up write-in votes in the last second: the ballot is on the server
    // before the close, but the console's list of ballots had not caught up,
    // so the close freezes the list without them. Admin then gives them Full
    // vote before the save lands. The saved result must count them at the 0
    // points they had when voting stopped.
    const a = await app();
    as(leader());
    const ZED = "zed-newdoc";
    const listen = (want) => new Promise((res) => {
      const off = a.onRosterOverrides((g) => { if ((g[ZED] || null) === want) { off(); res(); } });
    });
    a.setKnownPolls([{ id: "m1", text: "Motion one", status: "open", openedAt: OPENED }]);
    const seenVotes = await a.getVotesFromServer("m1");               // the console's list: Zed not in it
    await seed(`polls/m1/votes/${ZED}`, ballotFor(ZED, "favour", { name: "Zed Newdoc", group: "writein", weight: 0, isWriteIn: true }));
    await seed("polls/m1", { ...(await readRaw("polls/m1")), voteCount: 3 });
    await a.closeMotion("m1", { openedAt: OPENED, votes: seenVotes });
    const closed = await readRaw("polls/m1");
    assert.equal(closed.lockedGroups[ZED], undefined);
    const eligibleAtClose = Object.values(closed.lockedGroups).filter((g) => g === "1" || g === "2").length;
    try {
      a.setKnownPolls([{ id: "m1", text: "Motion one", status: "closed", openedAt: OPENED, lockedGroups: closed.lockedGroups }]);
      const heard = listen("1");
      await assertSucceeds(a.setPersonGroup(ZED, "1"));
      await heard;
      assert.equal(await a.saveResult("m1"), "saved");
      const p = await readRaw("polls/m1");
      assert.equal(p.lockedGroups[ZED], "writein");
      assert.deepEqual(p.result.weight, { favour: 1, against: 0.5, abstain: 0 });
      assert.equal(p.result.eligible, eligibleAtClose);
      assert.equal(p.result.totalVotes, 3);
    } finally {
      a.setKnownPolls([]);
      const gone = listen(null);
      await seed("config/roster", { groups: {} });
      await gone;
    }
  });
  it("a saved result cannot change or be removed", async () => {
    await closeAndSave();
    const L = leader();
    await assertFails(updateDoc(doc(L, "polls/m1"), { result: resultObj({ outcome: "fail" }) }));
    await assertFails(updateDoc(doc(L, "polls/m1"), { result: deleteField() }));
    await assertFails(updateDoc(doc(L, "polls/m1"), { lockedGroups: { x: "1" } }));
    await assertFails(updateDoc(doc(L, "polls/m1"), { text: "Changed wording" }));
    await assertFails(updateDoc(doc(L, "polls/m1"), { voteCount: 9 }));
  });
  it("archive, trash, move, reorder, mover, seconder and notes still work on a saved motion", async () => {
    await closeAndSave();
    const L = leader();
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { archived: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { deleted: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { deleted: false, archived: false, order: 5, meetingId: "mtg",
      mover: "Pat Example", seconder: "Sam Sample", notes: "Friendly amendment.", number: "2a" }));
  });
  it("a result in the same write as the close is refused", async () => {
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "closed", closedAt: serverTimestamp(),
      closeOfOpenedAt: OPENED, result: resultObj() }));
  });
  it("a result on an open motion or a draft is refused", async () => {
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { result: resultObj() }));
    await assertFails(updateDoc(doc(leader(), "polls/d1"), { result: resultObj() }));
  });
  it("a result with the laptop's own time instead of the server's is refused", async () => {
    await assertFails(updateDoc(doc(leader(), "polls/old"), { result: resultObj({ savedAt: Timestamp.now() }) }));
    await assertSucceeds(updateDoc(doc(leader(), "polls/old"), { result: resultObj() }));
  });
  it("a close whose closeOfOpenedAt is not this opening is refused (a close queued before a re-open)", async () => {
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "closed", closedAt: serverTimestamp(),
      closeOfOpenedAt: past(999999) }));
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "closed", closedAt: serverTimestamp() }));
  });
  it("a motion is closed once: a second close from a laptop that missed the first is refused", async () => {
    const a = await app();
    as(leader());
    a.setKnownPolls([{ id: "m1", text: "Motion one", status: "open", openedAt: OPENED }]);   // out of date
    await assertSucceeds(a.closeMotion("m1", { openedAt: OPENED, votes: [] }));
    const first = await readRaw("polls/m1");
    await assert.rejects(a.closeMotion("m1", { openedAt: OPENED, votes: [] }));    // the page stops (step 2: the board shows it closed)
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "closed", closedAt: serverTimestamp(), closeOfOpenedAt: OPENED }));   // and the rules refuse
    assert.ok((await readRaw("polls/m1")).closedAt.isEqual(first.closedAt));
    // the previous page's close (no closing time) of a closed motion still passes, as before
    await assertSucceeds(updateDoc(doc(leader(), "polls/m1"), { status: "closed", lockedGroups: { x: "1" } }));
    a.setKnownPolls([]);
  });
  it("back-dated closing or opening times are refused", async () => {
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "closed", closedAt: past(5000), closeOfOpenedAt: OPENED }));
    await assertFails(updateDoc(doc(leader(), "polls/d1"), { status: "open", openedAt: past(5000) }));
    await assertSucceeds(updateDoc(doc(leader(), "polls/d1"), { status: "open", openedAt: serverTimestamp() }));
  });
  it("the real openPoll passes and takes a rule snapshot", async () => {
    await closeAndSave();          // m1 is open in the seed: closed first, as the console does
    const a = await app();
    as(leader());
    a.setKnownPolls([{ id: "d1", text: "Draft", status: "draft" }]);
    await assertSucceeds(a.openPoll("d1"));
    const p = await readRaw("polls/d1");
    assert.equal(p.status, "open");
    assert.ok(p.openedAt instanceof Timestamp);
    assert.equal(p.rule.quorumPercent, 50);
    a.setKnownPolls([]);
  });
});

describe("re-opening", () => {
  it("the real reopenMotion passes: result to priorResults, categories to the log", async () => {
    await closeAndSave();
    const a = await app();
    as(leader());
    assert.equal(await a.reopenMotion("m1", "Closed early by mistake."), "reopened");
    const p = await readRaw("polls/m1");
    assert.equal(p.status, "open");
    assert.equal(p.result, undefined);
    assert.equal(p.lockedGroups, undefined);
    assert.equal(p.priorResults.length, 1);
    assert.equal(p.reopenCount, 1);
    const log = await readRaw(`log/${p.lastLog}`);
    assert.equal(log.action, "reopen");
    assert.equal(log.reason, "Closed early by mistake.");
    assert.equal(log.before.lockedGroups[FULL.slug], "1");
    // and it can be closed and saved again, with its new opening time
    const votes = await a.getVotesFromServer("m1");
    await a.closeMotion("m1", { openedAt: p.openedAt, votes });
    assert.equal(await a.saveResult("m1"), "saved");
    assert.equal((await readRaw("polls/m1")).priorResults.length, 1);
  });
  it("the real reopenMotion: not once its meeting has ended, still while it is open (voting-23, F438)", async () => {
    await closeAndSave();
    const a = await app();
    as(leader());
    const m1 = await readRaw("polls/m1");
    await seed("meetings/mz", { title: "Meeting", date: "2026-11-20", status: "closed", deleted: false });
    await seed("polls/m1", { ...m1, meetingId: "mz" });
    await assert.rejects(a.reopenMotion("m1", "Finish the vote."), (e) => e.why === "meeting-ended");
    const p = await readRaw("polls/m1");
    assert.equal(p.status, "closed");
    assert.equal(p.priorResults, undefined);
    await seed("meetings/mz", { title: "Meeting", date: "2026-11-20", status: "open", deleted: false });
    assert.equal(await a.reopenMotion("m1", "Finish the vote."), "reopened");
  });
  it("re-opening of an unsaved motion saves first (the real code)", async () => {
    await closeAndSave();          // m1 is open in the seed: closed first, as the console does
    const a = await app();
    as(leader());
    assert.equal(await a.reopenMotion("old", "Wrong motion closed."), "reopened");
    const p = await readRaw("polls/old");
    assert.equal(p.priorResults[0].savedBy, "close");
  });
  it("with no log, a log for another motion, or a wrong priorResults: refused", async () => {
    await closeAndSave();
    const L = leader();
    await assertFails(reopenWrites(L, null));
    await assertFails(reopenWrites(L, { action: "reopen", pollId: "other" }));
    await assertFails(reopenWrites(L, { action: "close", pollId: "m1" }));
    await assertFails(reopenWrites(L, { action: "reopen", pollId: "m1" }, []));
    await assertSucceeds(reopenWrites(L, { action: "reopen", pollId: "m1" }));
  });
  it("reusing an existing log entry is refused", async () => {
    await closeAndSave();
    await seed("log/used", { at: past(), action: "reopen", pollId: "m1" });
    const cur = await readRaw("polls/m1");
    await assertFails(updateDoc(doc(leader(), "polls/m1"), { status: "open", openedAt: serverTimestamp(), result: deleteField(),
      lockedGroups: deleteField(), priorResults: [cur.result], lastLog: "used" }));
  });
  it("closed to open with no saved result is refused even with a log (save first)", async () => {
    const L = leader();
    const b = writeBatch(L);
    const logRef = doc(collection(L, "log"));
    b.set(logRef, { at: serverTimestamp(), action: "reopen", pollId: "old" });
    b.update(doc(L, "polls/old"), { status: "open", openedAt: serverTimestamp(), lastLog: logRef.id, priorResults: [] });
    await assertFails(b.commit());
    await assertFails(updateDoc(doc(L, "polls/old"), { status: "open" }));   // the old page's "Re-open voting"
  });
  it("a motion replaced by a re-vote cannot be re-opened", async () => {
    await closeAndSave();
    await testEnv.withSecurityRulesDisabled(async (c) => updateDoc(doc(c.firestore(), "polls/m1"), { supersededBy: "m2" }));
    await assertFails(reopenWrites(leader(), { action: "reopen", pollId: "m1" }));
  });
});

describe("ballots and deleting", () => {
  it("ballots of a closed motion cannot be created, changed or deleted, by anyone", async () => {
    await closeAndSave();
    const a = await app();
    as(ed());
    await assertFails(a.castVote({ pollId: "m1", name: "Zed", slug: "zed", group: "1", weight: 1, isWriteIn: false, choice: "favour", sessionId: "dev-z" }));
    for (const who of [leader(), ed()]) {
      await assertFails(setDoc(doc(who, "polls/m1/votes/zed"), ballotFor("zed", "favour")));
      await assertFails(updateDoc(doc(who, `polls/m1/votes/${FULL.slug}`), { choice: "against" }));
      await assertFails(deleteDoc(doc(who, `polls/m1/votes/${FULL.slug}`)));
    }
  });
  it("Admin removes an open motion's ballot with a 'remove-vote' log entry (the real clearVote, voting-21)", async () => {
    const a = await app();
    as(leader());
    await assertSucceeds(a.clearVote("m1", FULL.slug, FULL.slug));
    assert.equal(await readRaw(`polls/m1/votes/${FULL.slug}`), null);
    assert.equal((await readRaw("polls/m1")).voteCount, 1);
    const logs = await getDocs(query(collection(leader(), "log")));
    const e = logs.docs.map((d) => d.data()).find((x) => x.action === "remove-vote");
    assert.equal(e.pollId, "m1");
    assert.deepEqual(e.before, { name: FULL.slug, choice: "favour" });
    assert.ok(e.text.includes(FULL.slug));
  });
  it("a closed motion's ballot cannot be removed, log entry or not (the real clearVote)", async () => {
    await closeAndSave();
    const a = await app();
    as(leader());
    await assertFails(a.clearVote("m1", FULL.slug, FULL.slug));
    assert.notEqual(await readRaw(`polls/m1/votes/${FULL.slug}`), null);
  });
  it("a motion can be deleted only from the Trash, and its ballots only after it (the real purgePoll)", async () => {
    await closeAndSave();
    const L = leader();
    await assertFails(deleteDoc(doc(L, "polls/m1")));
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { deleted: true }));
    await assertFails(deleteDoc(doc(L, `polls/m1/votes/${FULL.slug}`)));   // the old page deleted ballots first
    const a = await app();
    as(L);
    a.setKnownPolls([await readRaw("polls/m1")].map((p) => ({ id: "m1", ...p })));
    await assertSucceeds(a.purgePoll("m1"));
    assert.equal(await readRaw("polls/m1"), null);
    assert.equal(await readRaw(`polls/m1/votes/${FULL.slug}`), null);
    const logs = await getDocs(query(collection(L, "log")));
    const purge = logs.docs.map((d) => d.data()).find((e) => e.action === "purge");
    assert.equal(purge.before.outcome, "noq");
    a.setKnownPolls([]);
  });
});

describe("odd names (voting-23, G88)", () => {
  it("a write-in called constructor is gathered for review and frozen as writein", async () => {
    // A key that is also a built-in name of every JavaScript object: the
    // page's lookups must see only what the list and the roster hold.
    const wi = (slug) => ballotFor(slug, "favour", { name: slug, group: "writein", weight: 0, isWriteIn: true });
    await seed("polls/m1/votes/constructor", wi("constructor"));
    await seed("polls/m1/votes/jane-newdoc", wi("jane-newdoc"));
    await seed("polls/m1", { ...(await readRaw("polls/m1")), voteCount: 4 });
    assert.equal(await closeAndSave(), "saved");
    const r = await readRaw("config/roster");
    assert.deepEqual(Object.keys(r.writeins || {}).sort(), ["constructor", "jane-newdoc"]);
    assert.equal(r.writeins.constructor.status, "new");
    const p = await readRaw("polls/m1");
    assert.equal(p.lockedGroups.constructor, "writein");
    assert.equal(p.lockedGroups["jane-newdoc"], "writein");
    const a = await app();
    assert.equal(a.groupForVote({ slug: "constructor" }, p), "writein");
    assert.equal(a.groupForVote({ slug: "constructor" }, { status: "open" }), "writein");
    assert.equal(a.effectiveGroup("toString"), "writein");
    assert.equal(p.result.totalVotes, 4);
    assert.deepEqual(p.result.weight, { favour: 1, against: 0.5, abstain: 0 });
  });
});

describe("catch-up of old motions (the real saveMissingResults)", () => {
  it("saves an old closed motion once, with a catch-up log entry", async () => {
    const a = await app();
    as(leader());
    const polls = [{ id: "old", ...(await readRaw("polls/old")) }];
    const r = await a.saveMissingResults(polls);
    assert.equal(r.saved, 1);
    const p = await readRaw("polls/old");
    assert.equal(p.result.savedBy, "catch-up");
    assert.equal(p.result.closedAt, null);
    assert.ok(p.lockedGroups[FULL.slug]);
    const r2 = await a.saveMissingResults([{ id: "old", ...p }]);
    assert.equal(r2.saved, 0);
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data());
    assert.equal(logs.filter((e) => e.action === "catch-up").length, 1);
  });
});

describe("the previous page's exact writes still pass", () => {
  it("addPoll, openPoll, closePoll, castVote and roster changes", async () => {
    const L = leader();
    await assertSucceeds(setDoc(doc(L, "polls/new"), { text: "New", order: 3, status: "draft", voteCount: 0, archived: false, deleted: false, createdAt: serverTimestamp() }));
    await assertSucceeds(updateDoc(doc(L, "polls/new"), { status: "open", archived: false }));
    const a = await app();
    as(ed());
    await assertSucceeds(a.castVote({ pollId: "new", name: "Zed", slug: "zed", group: "1", weight: 1, isWriteIn: false, choice: "favour", sessionId: "dev-z" }));
    await assertSucceeds(a.castVote({ pollId: "new", name: "Zed", slug: "zed", group: "1", weight: 1, isWriteIn: false, choice: "against", sessionId: "dev-z" }));
    await assertSucceeds(updateDoc(doc(L, "polls/new"), { status: "closed", lockedGroups: { zed: "1" } }));
    await assertSucceeds(setDoc(doc(L, "config/roster"), { groups: { zed: "2" } }, { merge: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { text: "Reworded draft" }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { deleted: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { deleted: false }));
  });
});

describe("voters and the change log", () => {
  it("a voter writes nothing but a ballot and the +1", async () => {
    const E = ed();
    await assertFails(updateDoc(doc(E, "polls/old"), { result: resultObj() }));
    await assertFails(updateDoc(doc(E, "polls/m1"), { status: "closed", closedAt: serverTimestamp(), closeOfOpenedAt: OPENED }));
    await assertFails(setDoc(doc(E, "log/x"), { at: serverTimestamp(), action: "close", pollId: "m1" }));
    await assertFails(getDocs(query(collection(E, "log"), limit(1))));
  });
  it("nobody edits or deletes a log entry; bad shapes are refused", async () => {
    await seed("log/e1", { at: past(), action: "close", pollId: "m1" });
    const L = leader();
    await assertSucceeds(getDoc(doc(L, "log/e1")));
    await assertFails(updateDoc(doc(L, "log/e1"), { reason: "edited" }));
    await assertFails(deleteDoc(doc(L, "log/e1")));
    await assertFails(setDoc(doc(L, "log/n1"), { at: past(), action: "close" }));                       // client time
    await assertFails(setDoc(doc(L, "log/n2"), { at: serverTimestamp(), action: "rewrite" }));           // unknown action
    await assertFails(setDoc(doc(L, "log/n3"), { at: serverTimestamp(), action: "close", extra: 1 }));   // unknown field
    await assertFails(setDoc(doc(L, "log/n4"), { at: serverTimestamp(), action: "reopen", reason: "x".repeat(1001) }));
    await assertSucceeds(setDoc(doc(L, "log/n5"), { at: serverTimestamp(), action: "reopen", pollId: "m1", reason: "Fine.", by: "Kyle" }));
  });
});

// ---- R2: re-vote and run-off, and the board written by the real page code ----
describe("re-vote (R2) and the voters' board", () => {
  async function withBoard() {
    const a = await app();
    as(leader());
    const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    a.setKnownPolls(await polls());
    a.forgetBoard();
    await a.ensureBoard();
    return { a, polls };
  }
  it("the real revoteMotion passes and links both motions", async () => {
    await closeAndSave();
    const { a, polls } = await withBoard();
    a.setKnownPolls(await polls());
    const newId = await a.revoteMotion("m1", "Two ballots were cast under the wrong name.");
    const orig = await readRaw("polls/m1");
    const copy = await readRaw(`polls/${newId}`);
    assert.equal(orig.supersededBy, newId);
    assert.equal(copy.revoteOf, "m1");
    assert.equal(copy.status, "draft");
    assert.equal(copy.round, 2);
    const live = await readRaw("config/live");
    assert.equal(live.results.m1.supersededBy, newId);
    a.setKnownPolls([]);
  });
  it("supersededBy without a new revote or runoff log is refused; a runoff log is accepted", async () => {
    await closeAndSave();
    const L = leader();
    await assertFails(updateDoc(doc(L, "polls/m1"), { supersededBy: "x" }));
    const b1 = writeBatch(L);
    const l1 = doc(collection(L, "log"));
    b1.set(l1, { at: serverTimestamp(), action: "close", pollId: "m1" });
    b1.update(doc(L, "polls/m1"), { supersededBy: "x", lastLog: l1.id });
    await assertFails(b1.commit());
    const b2 = writeBatch(L);
    const l2 = doc(collection(L, "log"));
    b2.set(l2, { at: serverTimestamp(), action: "runoff", pollId: "m1" });
    b2.update(doc(L, "polls/m1"), { supersededBy: "x", lastLog: l2.id });
    await assertSucceeds(b2.commit());
  });
  it("a re-vote link before the result is saved is refused", async () => {
    const L = leader();
    const b = writeBatch(L);
    const l = doc(collection(L, "log"));
    b.set(l, { at: serverTimestamp(), action: "revote", pollId: "old" });
    b.update(doc(L, "polls/old"), { supersededBy: "x", lastLog: l.id });
    await assertFails(b.commit());
  });
  it("open, close, save, re-open, close, save, archive, history: all with the board, no time inside an array", async () => {
    const { a, polls } = await withBoard();
    a.setKnownPolls(await polls());
    // m1 is open in the seed: close it first, as the console does (since
    // voting-22 an Open while another motion is open is refused)
    await assertSucceeds(a.closeMotion("m1", { openedAt: OPENED, votes: [] }));
    await a.saveResult("m1");
    a.setKnownPolls(await polls());
    await assertSucceeds(a.openPoll("d1"));
    as(ed());
    await assertSucceeds(a.castVote({ pollId: "d1", name: "Zed", slug: "zed", group: "1", weight: 1, isWriteIn: false, choice: "favour", sessionId: "dev-z" }));
    as(leader());
    let ps = await polls(); a.setKnownPolls(ps);
    let d1 = ps.find((p) => p.id === "d1");
    await assertSucceeds(a.closeMotion("d1", { openedAt: d1.openedAt, votes: [] }));
    assert.equal(await a.saveResult("d1"), "saved");
    let live = await readRaw("config/live");
    let poll = await readRaw("polls/d1");
    assert.ok(live.results.d1.closedAt instanceof Timestamp, "board closedAt is a real time");
    assert.ok(live.results.d1.result.savedAt.isEqual(poll.result.savedAt));
    assert.equal(live.open, null);
    ps = await polls(); a.setKnownPolls(ps);
    await assertSucceeds(a.reopenMotion("d1", "Closed early by mistake."));
    live = await readRaw("config/live");
    assert.equal(live.results.d1, undefined);
    assert.equal(live.open.id, "d1");
    ps = await polls(); a.setKnownPolls(ps);
    d1 = ps.find((p) => p.id === "d1");
    await assertSucceeds(a.closeMotion("d1", { openedAt: d1.openedAt, votes: [] }));
    assert.equal(await a.saveResult("d1"), "saved");
    ps = await polls(); a.setKnownPolls(ps);
    // the console keeps its copy of the board current with a listener
    const un = a.onLive(() => {});
    await new Promise((r) => setTimeout(r, 300));
    await assertSucceeds(a.setArchived("m1", true));
    un();
    ps = await polls(); a.setKnownPolls(ps);
    await assertSucceeds(a.writeHistory());
    const h = await readRaw("config/history");
    assert.ok(Array.isArray(h.entries));
    live = await readRaw("config/live");
    assert.equal(live.results.m1, undefined, "archived motions leave the board");
    a.setKnownPolls([]);
  });
  it("two laptops: a close or re-open from a laptop a step behind never writes its older copy of another motion", async () => {
    const { a, polls } = await withBoard();
    // laptop B closes and saves m1; laptop A still has the list from before (m1 open, no result)
    const stale = await polls();
    a.setKnownPolls(stale);
    await a.closeMotion("m1", { openedAt: OPENED, votes: [] });
    a.setKnownPolls(await polls());
    assert.equal(await a.saveResult("m1"), "saved");
    const saved = (await readRaw("config/live")).results.m1;
    assert.ok(saved.result, "the board shows m1's saved result");
    await seed("polls/x2", { text: "Another", order: 5, status: "open", voteCount: 0, archived: false, deleted: false, openedAt: OPENED });
    // laptop A (out of date) closes x2, then re-opens it
    a.setKnownPolls([...stale, { id: "x2", text: "Another", order: 5, status: "open", openedAt: OPENED }]);
    await assertSucceeds(a.closeMotion("x2", { openedAt: OPENED, votes: [] }));
    let live = await readRaw("config/live");
    assert.deepEqual(live.results.m1.result.outcome, saved.result.outcome, "m1's saved result is still on the board");
    assert.ok(live.results.m1.result, "not overwritten with null");
    await seed("polls/x2", { ...(await readRaw("polls/x2")), result: { ...saved.result }, lockedGroups: {} });
    a.setKnownPolls([...stale, { id: "x2", ...(await readRaw("polls/x2")) }]);
    await assertSucceeds(a.reopenMotion("x2", "Closed early by mistake."));
    live = await readRaw("config/live");
    assert.ok(live.results.m1 && live.results.m1.result, "re-open leaves m1 alone too");
    assert.equal(live.open.id, "x2");
    a.setKnownPolls([]);
  });
  it("a close stops if the board already shows the motion closed by another laptop", async () => {
    const { a, polls } = await withBoard();
    const stale = await polls();
    a.setKnownPolls(stale);
    await a.closeMotion("m1", { openedAt: OPENED, votes: [] });
    a.setKnownPolls(stale);                       // still thinks m1 is open
    await assert.rejects(a.closeMotion("m1", { openedAt: OPENED, votes: [] }), (e) => e.why === "closed");
    a.setKnownPolls([]);
  });
  it("a late close never clears another motion's open (laptop B opened Y meanwhile)", async () => {
    const { a, polls } = await withBoard();
    a.setKnownPolls(await polls());
    // board shows d1 open (laptop B), m1 is closed by laptop A from an older view
    await testEnv.withSecurityRulesDisabled(async (c) => updateDoc(doc(c.firestore(), "config/live"), "open", { id: "d1", text: "Draft" }));
    await assertSucceeds(a.closeMotion("m1", { openedAt: OPENED, votes: [] }));
    const live = await readRaw("config/live");
    assert.equal(live.open.id, "d1");
    a.setKnownPolls([]);
  });
  it("a voter can read the board, history and screen documents, and write none of them", async () => {
    await seed("config/live", { v: 2, open: null, results: {} });
    await seed("config/history", { v: 1, entries: [] });
    await seed("config/screen", { showQr: true });
    const E = ed();
    for (const d of ["config/live", "config/history", "config/screen"]) {
      await assertSucceeds(getDoc(doc(E, d)));
      await assertFails(setDoc(doc(E, d), { v: 9 }));
    }
  });
});

describe("settings and roster changes (the real page code, R3)", () => {
  it("saveSettings writes valid settings and a settings log entry", async () => {
    const a = await app();
    as(leader());
    await assertSucceeds(a.saveSettings({ weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 60, threshold: "twoThirds", tieRule: "fails", retentionYears: 8 }));
    const st = await readRaw("config/settings");
    assert.equal(st.quorumPercent, 60);
    assert.equal(st.checkIn, true);
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data());
    assert.ok(logs.some((e) => e.action === "settings"));
  });
  it("the settings log entry names what changed, check-in included (voting-23, F206)", async () => {
    const a = await app();
    as(leader());
    await seed("config/settings", { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority",
      tieRule: "tie", checkIn: true, retentionYears: 7, updatedAt: new Date(Date.now() - 60000) });
    await assertSucceeds(a.saveSettings({ weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 60, threshold: "majority",
      tieRule: "tie", retentionYears: 7, checkIn: false }));
    const log = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).find((e) => e.action === "settings");
    assert.equal(log.before.checkIn, true);
    assert.equal(log.after.checkIn, false);
    assert.equal(log.text, "Voting rules changed: Quorum 50% to 60%; New meetings ask phones to check in: yes to no");
  });
  it("applyRosterChanges and a category change write the roster and their log entries", async () => {
    const a = await app();
    as(leader());
    a.setKnownPolls([]);
    await assertSucceeds(a.applyRosterChanges({ added: [{ name: "Zed Newdoc", slug: "zed-newdoc", group: "1" }],
      changed: [{ name: FULL2.name, slug: FULL2.slug, from: "1", to: "2" }], missing: [{ name: FULL.name, slug: FULL.slug }] }, false));
    await assertSucceeds(a.setPersonGroup("zed-newdoc", "2"));
    await assertSucceeds(a.dismissWritein("someone-else"));
    const r = await readRaw("config/roster");
    assert.equal(r.groups["zed-newdoc"], "2");
    assert.equal(r.groups[FULL2.slug], "2");
    assert.equal(r.removed[FULL.slug], undefined);      // not removed unless ticked
    assert.equal(r.writeins["someone-else"].status, "dismissed");
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data().action).sort();
    assert.deepEqual(logs, ["roster", "roster-bulk", "writein"]);
  });
});

// ---- a laptop a step behind (voting-22, G13) ----------------------------------
// A second console laptop that has not yet heard of another laptop's change, or
// whose change waited offline, must never undo it: two motions open, an open
// vote archived or moved to the Trash, the voters' board rewritten from an
// older list, or the voting rules saved back over newer ones.
describe("a laptop a step behind (G13)", () => {
  const CLOSED_M1 = { text: "Motion one", order: 0, status: "closed", voteCount: 2, archived: false, deleted: false,
    openedAt: OPENED, closeOfOpenedAt: OPENED, closedAt: past(60000) };
  const serverPolls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  // A console that has loaded: its list of motions, and the board as the server has it.
  async function laptop(mod) {
    const a = mod || await app();
    as(leader());
    a.setKnownPolls(await serverPolls());
    a.forgetBoard();
    await a.ensureBoard();
    await a.healBoard({ force: true });     // the board as these motions say (not held by the 30 s limit)
    return a;
  }
  const asDraft = (list, id) => list.map((p) => (p.id === id ? { ...p, status: "draft", openedAt: undefined } : p));
  const logActions = async () => (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data().action);
  // Each test starts with laptops that know nothing yet (a failed test leaves no memory behind).
  beforeEach(async () => {
    for (const m of [await app(), await import("../../js/db.js?laptop=b")]) { m.setKnownPolls([]); m.setKnownMeetings([]); m.forgetBoard(); }
  });

  it("rules: an open motion is never archived, nor moved to Trash once it has a vote", async () => {
    await seed("polls/o0", { text: "Open, no vote yet", order: 3, status: "open", voteCount: 0, archived: false, deleted: false, openedAt: OPENED });
    await seed("polls/oa", { text: "Open and archived (old data)", order: 4, status: "open", voteCount: 0, archived: true, deleted: false, openedAt: OPENED });
    const L = leader();
    await assertFails(updateDoc(doc(L, "polls/m1"), { archived: true }));       // open, 2 votes
    await assertFails(updateDoc(doc(L, "polls/o0"), { archived: true }));       // open, no vote yet
    await assertFails(updateDoc(doc(L, "polls/m1"), { deleted: true }));        // open, 2 votes
    await assertFails(updateDoc(doc(L, "polls/o0"), { deleted: true }));        // left open in the Trash (G20)
    // still allowed: Trash of an open motion before its first vote (as a draft), a draft,
    // a closed motion, unarchiving old data, and restore
    await assertSucceeds(updateDoc(doc(L, "polls/o0"), { deleted: true, status: "draft" }));
    await assertSucceeds(updateDoc(doc(L, "polls/o0"), { deleted: false }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { archived: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { archived: false, deleted: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { deleted: false }));
    await assertSucceeds(updateDoc(doc(L, "polls/old"), { archived: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/old"), { archived: false, deleted: true }));
    await assertSucceeds(updateDoc(doc(L, "polls/oa"), { archived: false }));
    await assertSucceeds(updateDoc(doc(L, "polls/m1"), { order: 7, notes: "Still fine while open." }));
  });

  it("rules: a motion is never made open in the Trash; one an older page left so still closes, saves and restores (G20)", async () => {
    const L = leader();
    await seed("polls/m1", CLOSED_M1);
    // a draft in the Trash is not opened, nor a saved motion in the Trash re-opened
    await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: true });
    await assertFails(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { deleted: false }));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
    await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false });
    await seed("polls/m1", { ...CLOSED_M1, result: resultObj({ savedAt: past(50000), closedAt: CLOSED_M1.closedAt }), deleted: true });
    await assertFails(reopenWrites(L, { action: "reopen", pollId: "m1", reason: "Closed early by mistake." }));
    // the real page code: a re-open of a motion another laptop moved to the Trash meanwhile
    const a = await laptop();
    a.setKnownPolls((await serverPolls()).map((p) => (p.id === "m1" ? { ...p, deleted: false } : p)));
    await assert.rejects(a.reopenMotion("m1", "Closed early by mistake."), (e) => e.why === "changed");
    assert.equal((await readRaw("polls/m1")).status, "closed");
    // one an older page left open in the Trash, with votes: it closes and saves
    // with the real closeMotion and saveResult, then restores; the result holds
    await seed("polls/lt", { text: "Left open in the Trash", order: 5, status: "open", voteCount: 1, archived: false, deleted: true,
      openedAt: OPENED, rule: { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" } });
    await seed(`polls/lt/votes/${FULL.slug}`, ballotFor(FULL.slug, "favour"));
    await assertSucceeds(updateDoc(doc(L, "polls/lt"), { notes: "Still editable." }));
    await laptop(a);
    assert.equal(await saveAfterClose("lt", OPENED), "saved");
    const lt = await readRaw("polls/lt");
    assert.deepEqual([lt.status, lt.deleted, lt.result.outcome], ["closed", true, "noq"]);
    assert.equal((await readRaw("config/live")).lastClosedId, null, "the projector waits: it is in the Trash");
    await laptop(a);
    await assertSucceeds(a.restorePoll("lt"));
    const back = await readRaw("polls/lt");
    assert.deepEqual([back.deleted, back.result], [false, lt.result]);
    assert.equal((await readRaw("config/live")).lastClosedId, "lt");
    a.setKnownPolls([]);
  });

  it("rules: opening while the board shows another motion still open is refused; a stale board is not", async () => {
    const L = leader();
    await seed("config/live", { v: 2, meeting: null, open: { id: "m1", text: "Motion one" }, results: {}, lastClosedId: null });
    await assertFails(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
    // the board names the motion itself (written by a heal): fine
    await seed("config/live", { v: 2, meeting: null, open: { id: "d1", text: "Draft" }, results: {}, lastClosedId: null });
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
    // the board names a motion that is no longer open (the board is a step behind): fine
    await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false });
    await seed("config/live", { v: 2, meeting: null, open: { id: "m1", text: "Motion one" }, results: {}, lastClosedId: null });
    await seed("polls/m1", CLOSED_M1);
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
    // no board at all (before the console first built one): as before
    await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false });
    await testEnv.withSecurityRulesDisabled(async (c) => deleteDoc(doc(c.firestore(), "config/live")));
    await assertSucceeds(updateDoc(doc(L, "polls/d1"), { status: "open", archived: false, openedAt: serverTimestamp() }));
  });

  it("rules: a re-open while the board shows another motion still open is refused", async () => {
    await closeAndSave();
    await seed("polls/o0", { text: "Opened on another laptop", order: 3, status: "open", voteCount: 1, archived: false, deleted: false, openedAt: OPENED });
    await seed("config/live", { v: 2, meeting: null, open: { id: "o0", text: "Opened on another laptop" }, results: {}, lastClosedId: null });
    const L = leader();
    await assertFails(reopenWrites(L, { action: "reopen", pollId: "m1", reason: "Closed early by mistake." }));
    await seed("polls/o0", { text: "Opened on another laptop", order: 3, status: "closed", voteCount: 1, archived: false, deleted: false,
      openedAt: OPENED, closeOfOpenedAt: OPENED, closedAt: past(1000) });
    await assertSucceeds(reopenWrites(L, { action: "reopen", pollId: "m1", reason: "Closed early by mistake." }));
  });

  it("Open from a laptop that missed another laptop's Open is refused and writes nothing", async () => {
    const a = await laptop();                       // the board shows m1 open (it is)
    a.setKnownPolls(asDraft(await serverPolls(), "m1"));   // this laptop still thinks m1 is a draft
    await assert.rejects(a.openPoll("d1"), (e) => e.why === "other-open");
    assert.equal((await readRaw("polls/d1")).status, "draft");
    assert.equal((await readRaw("config/live")).open.id, "m1");
    assert.ok(!(await logActions()).includes("open"));
    a.setKnownPolls([]);
  });

  it("Open with a board a step behind (it names a motion already closed) still opens", async () => {
    const a = await laptop();                       // the board shows m1 open
    await seed("polls/m1", CLOSED_M1);              // closed meanwhile; the board has not caught up
    a.setKnownPolls(await serverPolls());
    await assertSucceeds(a.openPoll("d1"));
    assert.equal((await readRaw("polls/d1")).status, "open");
    assert.equal((await readRaw("config/live")).open.id, "d1");
    a.setKnownPolls([]);
  });

  it("Open in a meeting nobody has started, with a board a step behind, opens and starts the meeting", async () => {
    // the heaviest Open: the board, the motion, the motion the board names and the meeting
    await seed("meetings/mt", { title: "Meeting", date: "2026-11-20", status: "planned", deleted: false });
    await seed("polls/d2", { text: "In the meeting", order: 3, status: "draft", voteCount: 0, meetingId: "mt", archived: false, deleted: false });
    const a = await laptop();                       // the board shows m1 open
    await seed("polls/m1", CLOSED_M1);              // closed meanwhile; the board has not caught up
    a.setKnownPolls(await serverPolls());
    a.setKnownMeetings([{ id: "mt", ...(await readRaw("meetings/mt")) }]);
    await assertSucceeds(a.openPoll("d2"));
    assert.equal((await readRaw("polls/d2")).status, "open");
    assert.equal((await readRaw("meetings/mt")).status, "open");
    assert.equal((await readRaw("config/live")).open.id, "d2");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });

  it("two laptops pressing Open at the same moment: exactly one motion opens", async () => {
    await seed("polls/m1", CLOSED_M1);
    await seed("polls/d2", { text: "Second draft", order: 3, status: "draft", voteCount: 0, archived: false, deleted: false });
    const a = await laptop();
    const b = await laptop(await import("../../js/db.js?laptop=b"));
    const r = await Promise.allSettled([a.openPoll("d1"), b.openPoll("d2")]);
    assert.equal(r.filter((x) => x.status === "fulfilled").length, 1, JSON.stringify(r.map((x) => x.status)));
    // The second either runs again and sees the first (why "other-open"), or
    // its commit reaches the rules after the first landed (the emulator checks
    // the rules first, so the rules' open check refuses it).
    const lost = r.find((x) => x.status === "rejected");
    assert.ok(lost.reason.why === "other-open" || /permission-denied/.test(String(lost.reason.code)), String(lost.reason));
    const open = (await serverPolls()).filter((p) => p.status === "open").map((p) => p.id);
    assert.equal(open.length, 1, open.join());
    assert.equal((await readRaw("config/live")).open.id, open[0]);
    a.setKnownPolls([]); b.setKnownPolls([]);
  });

  it("Re-open from a laptop that missed another laptop's Open is refused", async () => {
    await closeAndSave();                           // m1 closed and saved
    await seed("polls/o0", { text: "Opened on another laptop", order: 3, status: "open", voteCount: 1, archived: false, deleted: false, openedAt: OPENED });
    const a = await laptop();                       // the board shows o0 open
    a.setKnownPolls(asDraft(await serverPolls(), "o0"));
    await assert.rejects(a.reopenMotion("m1", "Closed early by mistake."), (e) => e.why === "other-open");
    assert.equal((await readRaw("polls/m1")).status, "closed");
    assert.equal((await readRaw("config/live")).open.id, "o0");
    a.setKnownPolls([]);
  });

  it("a late Archive or Trash of a draft that was opened meanwhile is refused and writes nothing", async () => {
    await seed("polls/m1", CLOSED_M1);
    await seed("polls/am", { text: "Its amendment", order: 0, status: "draft", voteCount: 0, amends: "d1", archived: false, deleted: false });
    const a = await laptop();                       // d1 is a draft here
    const stale = await serverPolls();
    await seed("polls/d1", { text: "Draft", order: 2, status: "open", voteCount: 3, archived: false, deleted: false, openedAt: OPENED });
    a.setKnownPolls(stale);
    await assert.rejects(a.setArchived("d1", true), (e) => e.why === "changed");
    await assert.rejects(a.setArchived("d1", true, ["am"]), (e) => e.why === "changed");    // with its amendment
    await assert.rejects(a.trashPoll("d1"), (e) => e.why === "changed");
    const d1 = await readRaw("polls/d1");
    assert.equal(d1.archived, false);
    assert.equal(d1.deleted, false);
    assert.equal((await readRaw("polls/am")).archived, false);
    assert.deepEqual((await logActions()).filter((x) => x === "archive" || x === "trash"), []);
    // an up-to-date laptop archives and trashes a draft as before
    await seed("polls/d1", { text: "Draft", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false });
    a.setKnownPolls(await serverPolls());
    await assertSucceeds(a.setArchived("d1", true));
    a.setKnownPolls(await serverPolls());
    await assertSucceeds(a.trashPoll("d1"));
    a.setKnownPolls([]);
  });

  it("a heal (console load or Fix it) from a list a step behind never takes the open motion off phones", async () => {
    await seed("polls/m1", CLOSED_M1);
    const b = await laptop(await import("../../js/db.js?laptop=b"));
    await b.openPoll("d1");                         // laptop B opens d1
    const a = await app();
    as(leader());
    a.setKnownPolls(asDraft(await serverPolls(), "d1"));   // laptop A has not heard yet
    a.forgetBoard();
    await a.ensureBoard();                          // A loads the console
    assert.equal((await readRaw("config/live")).open.id, "d1");
    await a.healBoard({ force: true });             // and presses Fix it
    assert.equal((await readRaw("config/live")).open.id, "d1");
    a.setKnownPolls([]); b.setKnownPolls([]);
  });

  it("Save in Settings from a form filled before another laptop's save is refused", async () => {
    const a = await app();
    as(leader());
    const T1 = Timestamp.fromMillis(Date.now() - 60000), T0 = Timestamp.fromMillis(Date.now() - 120000);
    const stored = { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 60, threshold: "twoThirds",
      tieRule: "fails", checkIn: false, retentionYears: 8, updatedAt: T1 };
    await seed("config/settings", stored);
    const form = { weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie", retentionYears: 7 };
    await assert.rejects(a.saveSettings(form, T0), (e) => e.why === "settings-moved");
    await assert.rejects(a.saveSettings(form, null), (e) => e.why === "settings-moved");   // filled from the defaults
    assert.equal((await readRaw("config/settings")).quorumPercent, 60);
    assert.deepEqual(await logActions(), []);
    await assertSucceeds(a.saveSettings(form, T1));
    const st = await readRaw("config/settings");
    assert.equal(st.quorumPercent, 50);
    assert.equal(st.checkIn, false, "a form without the check-in box keeps the stored value");
    const log = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).find((e) => e.action === "settings");
    assert.equal(log.before.quorumPercent, 60, "the log's 'before' is what the server held");
    assert.equal(log.before.threshold, "twoThirds");
    // the previous page's Settings screen (no base) saves as before
    await assertSucceeds(a.saveSettings({ ...form, quorumPercent: 55 }));
    assert.equal((await readRaw("config/settings")).quorumPercent, 55);
  });
});

// ---- G59: look at the server before reporting a refusal ----------------------
describe("saves at once, and refusals checked against the server (G59)", () => {
  const serverPolls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  async function laptop() {
    const a = await app();
    as(leader());
    a.setKnownPolls(await serverPolls());
    a.forgetBoard();
    await a.ensureBoard();
    return a;
  }
  it("overlapping saves of one result never report a refusal", async () => {
    const a = await laptop();
    await a.closeMotion("m1", { openedAt: OPENED, votes: await a.getVotesFromServer("m1") });
    const r = await Promise.allSettled([a.saveResult("m1"), a.saveResult("m1"), a.saveResult("m1")]);
    assert.deepEqual(r.map((x) => x.status), ["fulfilled", "fulfilled", "fulfilled"], JSON.stringify(r.map((x) => x.reason && x.reason.code)));
    assert.equal(r.filter((x) => x.value === "saved").length, 1);
    assert.ok((await readRaw("polls/m1")).result);
    a.setKnownPolls([]);
  });
  it("a re-open while the same result is being saved re-opens once", async () => {
    const a = await laptop();
    await a.closeMotion("m1", { openedAt: OPENED, votes: await a.getVotesFromServer("m1") });
    const [ro, sv] = await Promise.allSettled([a.reopenMotion("m1", "Closed early by mistake."), a.saveResult("m1")]);
    assert.equal(ro.status, "fulfilled", String(ro.reason && ro.reason.code));
    assert.equal(ro.value, "reopened");
    assert.equal(sv.status, "fulfilled", String(sv.reason && sv.reason.code));
    const p = await readRaw("polls/m1");
    assert.equal(p.status, "open");
    assert.equal(p.priorResults.length, 1);
    a.setKnownPolls([]);
  });
  it("a re-vote from a list a step behind, after another laptop re-opened it, says so", async () => {
    await closeAndSave();
    const a = await laptop();                      // this laptop: closed, result saved
    assert.equal(await a.reopenMotion("m1", "Closed early by mistake."), "reopened");   // "another laptop"
    a.setKnownPolls((await serverPolls()).map((p) => (p.id === "m1"
      ? { ...p, status: "closed", result: p.priorResults[0] } : p)));               // not heard yet
    await assert.rejects(a.revoteMotion("m1", "Two ballots were cast under the wrong name."), (e) => e.why === "reopened");
    assert.equal((await readRaw("polls/m1")).supersededBy, undefined);
    a.setKnownPolls([]);
  });
  it("a close refused before the opening reached this laptop does not say re-opened", async () => {
    const a = await laptop();
    const why = await a.whyCloseRefused("m1", null);
    assert.ok(!/re-opened/.test(why), why);
    assert.match(why, /had not reached the server/);
    assert.match(await a.whyCloseRefused("m1", past(5000)), /re-opened since/);
    a.setKnownPolls([]);
  });
});
