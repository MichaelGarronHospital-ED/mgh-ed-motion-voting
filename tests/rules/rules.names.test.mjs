// ============================================================================
//  "Same person as" (voting-23, G5): Admin marks a write-in as a listed
//  physician typed another way. The REAL page code (js/db.js sameAsListed),
//  against the real rules: on the open motion the write-in's ballot moves to
//  the listed name (created there with castVote's fields, the write-in's
//  deleted, the vote count unchanged) with a "writein" change-log entry; a
//  closed motion's ballots never move (the rules refuse it, Admin included).
//  No rules change: Admin may write ballots until a motion closes.
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { collection, doc, getDocs, setDoc, deleteDoc, writeBatch, serverTimestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, leader, ed, seed, readRaw, past, ballotFor, rosterPerson, app, as } from "./helpers.mjs";

before(setUp);
after(tearDown);

const WI = "pat-exampel";   // a made-up write-in
const wiBallot = (choice, extra = {}) => ballotFor(WI, choice, { name: "Pat Exampel", group: "writein", weight: 0, isWriteIn: true,
  sessionIds: ["dev-wi"], submissionCount: 2, ...extra });

beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("config/roster", { groups: {}, writeins: { [WI]: { name: "Pat Exampel", firstPollId: "closed", status: "new" } } });
  await seed("polls/open", { text: "Open motion", status: "open", voteCount: 1, order: 1, archived: false, deleted: false });
  await seed("polls/closed", { text: "Closed motion", status: "closed", voteCount: 1, order: 0, archived: false, deleted: false,
    lockedGroups: { [WI]: "writein" } });
  await seed(`polls/open/votes/${WI}`, wiBallot("against"));
  await seed(`polls/closed/votes/${WI}`, wiBallot("favour", { submissionCount: 1 }));
});

async function console_() {
  const a = await app();
  as(leader());
  a.setKnownPolls([{ id: "open", status: "open", voteCount: 1 }, { id: "closed", status: "closed", voteCount: 1, lockedGroups: { [WI]: "writein" } }]);
  return a;
}

describe("Same person as (voting-23)", () => {
  it("moves the open motion's write-in ballot to the listed name, in one write with its log entry", async () => {
    const p = rosterPerson("GROUP1", 0);
    const a = await console_();
    const r = await a.sameAsListed(WI, p.slug);
    assert.deepEqual(r, { moved: ["open"], skipped: [] });
    const b = await readRaw(`polls/open/votes/${p.slug}`);
    assert.equal(b.name, p.name);
    assert.equal(b.slug, p.slug);
    assert.equal(b.isWriteIn, false);
    assert.equal(b.choice, "against");
    assert.equal(b.group, "1");
    assert.equal(b.weight, 1);
    assert.deepEqual(b.sessionIds, ["dev-wi"]);
    assert.equal(b.submissionCount, 2);
    assert.equal(await readRaw(`polls/open/votes/${WI}`), null);
    assert.equal((await readRaw("polls/open")).voteCount, 1);
    // closed: untouched
    assert.equal((await readRaw(`polls/closed/votes/${WI}`)).choice, "favour");
    assert.equal(await readRaw(`polls/closed/votes/${p.slug}`), null);
    const w = (await readRaw("config/roster")).writeins[WI];
    assert.deepEqual([w.status, w.as, w.moved], ["same", p.slug, ["open"]]);
    const log = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "writein");
    assert.equal(log.length, 1);
  });

  it("leaves both ballots when the listed person already voted", async () => {
    const p = rosterPerson("GROUP1", 1);
    await seed(`polls/open/votes/${p.slug}`, ballotFor(p.slug, "favour", { name: p.name }));
    await seed("polls/open", { text: "Open motion", status: "open", voteCount: 2, order: 1, archived: false, deleted: false });
    const a = await console_();
    const r = await a.sameAsListed(WI, p.slug);
    assert.deepEqual(r, { moved: [], skipped: ["open"] });
    assert.equal((await readRaw(`polls/open/votes/${p.slug}`)).choice, "favour");
    assert.equal((await readRaw(`polls/open/votes/${WI}`)).choice, "against");
    assert.equal((await readRaw("polls/open")).voteCount, 2);
  });

  it("guard: Admin may move an open ballot, and is refused on a closed motion", async () => {
    const L = leader();
    const p = rosterPerson("GROUP1", 2);
    const move = (pid) => {
      const b = writeBatch(L);
      b.set(doc(L, `polls/${pid}/votes/${p.slug}`), { ...ballotFor(p.slug, "against", { name: p.name }), firstAt: past(), lastAt: past() });
      b.delete(doc(L, `polls/${pid}/votes/${WI}`));
      b.set(doc(collection(L, "log")), { at: serverTimestamp(), action: "writein", text: "Pat Exampel is the same person" });
      return b.commit();
    };
    await assertSucceeds(move("open"));
    await assertFails(move("closed"));
    await assertFails(deleteDoc(doc(L, `polls/closed/votes/${WI}`)));
    await assertFails(setDoc(doc(L, `polls/closed/votes/${p.slug}`), ballotFor(p.slug, "against")));
    // a voter can do neither
    await seed(`polls/open/votes/${WI}`, wiBallot("against"));
    await assertFails(deleteDoc(doc(ed(), `polls/open/votes/${WI}`)));
  });
});
