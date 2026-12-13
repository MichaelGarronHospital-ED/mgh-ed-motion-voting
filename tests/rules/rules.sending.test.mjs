// ============================================================================
//  Sending a vote, and the console's transactions (voting-21). The REAL page
//  code (js/db.js) on the emulator.
//    - last tap wins: a quick correction (two taps while the first is still
//      on its way) is stored as the second tap, every time. castVote's
//      isLatest makes an older send give up ("superseded") instead of
//      landing after a newer one. The ballot shape is unchanged, so the
//      rules are unchanged.
//    - the sign-in token is checked before every transaction: if it cannot be
//      refreshed (a phone or laptop waking with no connection yet), the vote
//      or the Close fails at once as "no connection", instead of starting a
//      transaction that may never finish (Firebase SDK 12.19.0).
// ============================================================================
import { before, after, beforeEach, afterEach, describe, it } from "node:test";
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
afterEach(() => { delete globalThis.__tokenFail; });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ballot = (slug, choice) => ({ pollId: "m1", name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice, sessionId: "dev-" + slug });

// One phone: every tap is numbered, and only the newest may land (as js/vote.js does).
function phone(a) {
  let latest = 0;
  return (slug, choice) => {
    const seq = ++latest;
    return a.castVote(ballot(slug, choice), { isLatest: () => seq === latest })
      .catch((e) => { if (e && e.code === "superseded") return "superseded"; throw e; });
  };
}

describe("last tap wins (the real castVote)", () => {
  for (const gap of [0, 5]) {
    it(`a correction ${gap} ms after the first tap is what is stored, 30 times out of 30`, async () => {
      const a = await app();
      as(ed());
      let wrong = 0;
      for (let i = 0; i < 30; i++) {
        const slug = `voter-${gap}-${i}`;
        if (i % 2) await seed(`polls/m1/votes/${slug}`, ballotFor(slug, "abstain", { sessionIds: ["dev-" + slug] }));   // half had voted already
        const tap = phone(a);
        const first = tap(slug, "favour");
        if (gap) await sleep(gap);
        const second = tap(slug, "against");
        const [r1, r2] = await Promise.all([first, second]);
        assert.notEqual(r2, "superseded");
        assert.ok(r1 === "superseded" || typeof r1 === "number");
        if ((await readRaw(`polls/m1/votes/${slug}`)).choice !== "against") wrong++;
      }
      assert.equal(wrong, 0, `the first tap was stored ${wrong} times of 30`);
      assert.equal((await readRaw("polls/m1")).voteCount, 15);   // the 15 new voters, once each
    });
  }
  it("without isLatest a vote works as before (older pages and callers)", async () => {
    const a = await app();
    as(ed());
    assert.equal(await a.castVote(ballot("solo", "favour")), 1);
    assert.equal(await a.castVote(ballot("solo", "against")), 2);
    assert.equal((await readRaw("polls/m1/votes/solo")).choice, "against");
  });
  it("a send that is already older when it starts writes nothing", async () => {
    const a = await app();
    as(ed());
    await assert.rejects(a.castVote(ballot("late", "favour"), { isLatest: () => false }), (e) => e.code === "superseded");
    assert.equal(await readRaw("polls/m1/votes/late"), null);
    assert.equal((await readRaw("polls/m1")).voteCount, 0);
  });
});

describe("the sign-in token is checked before every transaction", () => {
  it("no connection to refresh it: the vote and the Close fail at once as no connection, and write nothing", async () => {
    const a = await app();
    globalThis.__tokenFail = "network";
    as(ed());
    let t0 = Date.now();
    await assert.rejects(a.castVote(ballot("waking", "favour")), (e) => a.classify(e) === "offline");
    assert.ok(Date.now() - t0 < 2000, "the vote failed quickly");
    as(leader());
    a.setKnownPolls([{ id: "m1", text: "Motion one", status: "open", openedAt: OPENED }]);
    t0 = Date.now();
    await assert.rejects(a.closeMotion("m1", { openedAt: OPENED, votes: [] }), (e) => a.classify(e) === "offline");
    assert.ok(Date.now() - t0 < 2000, "the Close failed quickly");
    assert.equal(await readRaw("polls/m1/votes/waking"), null);
    assert.equal((await readRaw("polls/m1")).status, "open");
  });
  it("no answer at all: the vote fails as no connection within 9 seconds", async () => {
    const a = await app();
    globalThis.__tokenFail = "hang";
    as(ed());
    const t0 = Date.now();
    await assert.rejects(a.castVote(ballot("asleep", "favour")), (e) => a.classify(e) === "offline");
    assert.ok(Date.now() - t0 < 9000);
    assert.equal(await readRaw("polls/m1/votes/asleep"), null);
  });
  it("once the token is good again, the same vote goes through", async () => {
    const a = await app();
    as(ed());
    globalThis.__tokenFail = "network";
    await assert.rejects(a.castVote(ballot("back", "favour")));
    delete globalThis.__tokenFail;
    assert.equal(await a.castVote(ballot("back", "favour")), 1);
  });
});
