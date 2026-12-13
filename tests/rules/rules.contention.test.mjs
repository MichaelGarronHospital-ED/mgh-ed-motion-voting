// ============================================================================
//  Many writes at once (voting-21, G93). The REAL page code (js/db.js) on the
//  emulator.
//    - two changes of one name's vote at the same moment (the same name on
//      two devices, or two sends that overlap): the rules check a change
//      against the ballot as stored, so the slower one was refused. castVote
//      now reads the ballot again and tries again (up to two more times), so
//      every send lands and the stored ballot is what the rules expect (every
//      device, flagged, one count per real change).
//    - a closed motion still refuses, after the tries.
//    - Admin's Remove while first votes keep arriving: clearVote reads only
//      the ballot and takes the count down by one, so the room's votes on the
//      motion record never make it fail.
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { setUp, tearDown, testEnv, ed, leader, seed, readRaw, past, ballotFor, app, as } from "./helpers.mjs";

before(setUp);
after(tearDown);

const OPENED = past(120000);
const RULE = { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" };
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("config/roster", { groups: {} });
  await seed("polls/m1", { text: "Motion one", order: 0, status: "open", voteCount: 0, archived: false, deleted: false,
    openedAt: OPENED, rule: RULE });
});

const ballot = (slug, choice, dev) => ({ pollId: "m1", name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice, sessionId: dev });

describe("two changes of one vote at the same moment (the real castVote)", () => {
  for (const latest of [false, true]) {
    it(`both land, 20 times out of 20${latest ? " (with the phone's last-tap check)" : ""}`, async () => {
      const a = await app();
      as(ed());
      const opts = latest ? { isLatest: () => true } : {};   // two devices: each send is its own phone's newest
      let refused = 0;
      for (let i = 0; i < 20; i++) {
        const slug = `same-name-${latest ? "l" : "p"}-${i}`;
        await seed(`polls/m1/votes/${slug}`, ballotFor(slug, "abstain", { sessionIds: ["dev-a"] }));
        const rs = await Promise.allSettled([
          a.castVote(ballot(slug, "favour", "dev-a"), opts),
          a.castVote(ballot(slug, "against", "dev-b"), opts),
        ]);
        refused += rs.filter((r) => r.status === "rejected").length;
        const b = await readRaw(`polls/m1/votes/${slug}`);
        assert.deepEqual([...b.sessionIds].sort(), ["dev-a", "dev-b"]);
        assert.equal(b.flagged, true);
        assert.equal(b.submissionCount, 3);   // abstain -> one choice -> the other: two real changes
        assert.ok(["favour", "against"].includes(b.choice));
      }
      assert.equal(refused, 0, `${refused} of 40 sends were refused`);
    });
  }
  it("three devices on one name: every send lands", async () => {
    const a = await app();
    as(ed());
    let refused = 0;
    for (let i = 0; i < 10; i++) {
      const slug = `three-${i}`;
      await seed(`polls/m1/votes/${slug}`, ballotFor(slug, "abstain", { sessionIds: ["dev-a"] }));
      const rs = await Promise.allSettled(["favour", "against", "favour"].map((c, k) => a.castVote(ballot(slug, c, "dev-" + "abc"[k]))));
      refused += rs.filter((r) => r.status === "rejected").length;
      const b = await readRaw(`polls/m1/votes/${slug}`);
      assert.deepEqual([...b.sessionIds].sort(), ["dev-a", "dev-b", "dev-c"]);
    }
    assert.equal(refused, 0, `${refused} of 30 sends were refused`);
  });
  it("a closed motion still refuses a change (after the tries), and the ballot stays", async () => {
    const a = await app();
    await seed("polls/m1/votes/late", ballotFor("late", "abstain", { sessionIds: ["dev-a"] }));
    await seed("polls/m1", { text: "Motion one", order: 0, status: "closed", voteCount: 1, archived: false, deleted: false,
      openedAt: OPENED, rule: RULE });
    as(ed());
    await assert.rejects(a.castVote(ballot("late", "favour", "dev-a")), (e) => a.classify(e) === "refused");
    as(leader());
    assert.equal((await readRaw("polls/m1/votes/late")).choice, "abstain");
  });
  it("a first vote on a closed motion is refused", async () => {
    const a = await app();
    await seed("polls/m1", { text: "Motion one", order: 0, status: "closed", voteCount: 0, archived: false, deleted: false,
      openedAt: OPENED, rule: RULE });
    as(ed());
    await assert.rejects(a.castVote(ballot("newcomer", "favour", "dev-n")), (e) => a.classify(e) === "refused");
    assert.equal(await readRaw("polls/m1/votes/newcomer"), null);
  });
});

describe("Remove while first votes keep arriving (the real clearVote)", () => {
  it("the removal lands and the count equals the ballots left", async () => {
    const a = await app();
    as(ed());
    await a.castVote(ballot("wrong-name", "favour", "dev-w"));   // the wrong-name vote
    as(leader());
    a.setKnownPolls([{ id: "m1", text: "Motion one", status: "open", openedAt: OPENED, voteCount: 1 }]);
    // Other phones' first votes keep arriving (each a ballot and +1 on the
    // motion), written beside the page code so the console's sign-in stays put.
    const { writeBatch, doc, increment, serverTimestamp } = await import("firebase/firestore");
    let stop = false;
    const stream = (async () => {
      for (let i = 0; !stop && i < 60; i++) {
        await testEnv.withSecurityRulesDisabled(async (c) => {
          const f = c.firestore(), b = writeBatch(f);
          b.set(doc(f, `polls/m1/votes/arrival-${i}`), { ...ballotFor(`arrival-${i}`, "favour"), lastAt: serverTimestamp() });
          b.update(doc(f, "polls/m1"), { voteCount: increment(1) });
          await b.commit();
        });
      }
    })();
    await new Promise((r) => setTimeout(r, 50));
    await a.clearVote("m1", "wrong-name", "wrong-name");
    stop = true;
    await stream;
    assert.equal(await readRaw("polls/m1/votes/wrong-name"), null);
    let left;
    await testEnv.withSecurityRulesDisabled(async (c) => {
      const { getDocs, collection } = await import("firebase/firestore");
      left = (await getDocs(collection(c.firestore(), "polls/m1/votes"))).size;
    });
    assert.equal((await readRaw("polls/m1")).voteCount, left);
  });
  it("the count never goes below zero (an out-of-step count of 0)", async () => {
    const a = await app();
    await seed("polls/m1/votes/stray", ballotFor("stray", "favour", { sessionIds: ["dev-s"] }));
    as(leader());
    a.setKnownPolls([{ id: "m1", text: "Motion one", status: "open", openedAt: OPENED, voteCount: 0 }]);
    await a.clearVote("m1", "stray", "stray");
    assert.equal(await readRaw("polls/m1/votes/stray"), null);
    assert.equal((await readRaw("polls/m1")).voteCount, 0);
  });
  it("a motion this console does not know yet: the old way (read, then write the count)", async () => {
    const a = await app();
    await seed("polls/m1/votes/stray", ballotFor("stray", "favour", { sessionIds: ["dev-s"] }));
    await seed("polls/m1", { text: "Motion one", order: 0, status: "open", voteCount: 1, archived: false, deleted: false,
      openedAt: OPENED, rule: RULE });
    as(leader());
    a.setKnownPolls([]);
    await a.clearVote("m1", "stray", "stray");
    assert.equal((await readRaw("polls/m1")).voteCount, 0);
  });
});
