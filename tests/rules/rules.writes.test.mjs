// ============================================================================
//  Every console write, through the REAL page code (js/db.js), against the
//  real rules. The browser tests use a stand-in database that checks no write
//  rules, so a write the rules would refuse (for example a run-off that forgets
//  to name its change-log entry) can pass every browser test and then fail in
//  a meeting. Here each console action runs once, as the account the console
//  uses (Admin), and the test checks what was stored.
//
//  The last test is a guard: every exported db.js function that writes must
//  be called by name in some tests/rules file, so a new write cannot ship
//  without a test here.
// ============================================================================
import { before, after, beforeEach, afterEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { collection, doc, getDoc, getDocs, Timestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, leader, seed, readRaw, past, ballotFor, app, as } from "./helpers.mjs";

before(setUp);
after(tearDown);

const RULE = { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" };
const OPTS = [{ id: "o1", label: "Option A" }, { id: "o2", label: "Option B" }, { id: "o3", label: "Option C" }];
const CLOSED = past(600000);
// A "more than half" question nobody won, its result saved as saveResult saves it.
const noMajority = () => ({
  v: 1, kind: "choice", seats: 1, style: "question", outcome: "noMajority",
  options: [{ id: "o2", label: "Option B", weight: 10, count: 10 }, { id: "o3", label: "Option C", weight: 8, count: 8 },
    { id: "o1", label: "Option A", weight: 7, count: 7 }],
  abstain: { weight: 0, count: 0 }, winners: [], tied: [], note: "",
  weight: { favour: 0, against: 0, abstain: 0 }, count: { favour: 0, against: 0, abstain: 0 },
  totalVotes: 25, quorumCount: 25, quorumNeeded: 24, eligible: 48, writeIns: 0, flags: 0, rule: RULE,
  closedAt: CLOSED, savedAt: past(590000), savedBy: "close",
});
const draft = (text, order, extra = {}) => ({ text, order, status: "draft", voteCount: 0, archived: false, deleted: false,
  threshold: "majority", meetingId: "m1", createdAt: past(), ...extra });

beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("config/roster", { groups: {} });
  await seed("meetings/m1", { title: "ED department meeting", date: "2026-11-20", status: "open", startedAt: past(3600000),
    chair: "", notes: "", checkIn: true, archived: false, deleted: false, createdAt: past(7200000) });
  await seed("polls/d1", draft("First draft", 0));
  await seed("polls/d2", draft("Second draft", 1));
  await seed("polls/q1", q1Doc());
});
// A question closed with a saved result (no saved agenda number: older data).
const q1Doc = (extra = {}) => ({ text: "Who should lead the project?", order: 2, status: "closed", voteCount: 25, archived: false,
  deleted: false, meetingId: "m1", kind: "choice", style: "question", options: OPTS, optionIds: ["o1", "o2", "o3"], seats: 1,
  threshold: "majority", rule: RULE, openedAt: past(900000), closedAt: CLOSED, closeOfOpenedAt: past(900000),
  lockedGroups: {}, result: noMajority(), createdAt: past(999999), ...extra });

// The console as it stands after loading: the motions and meetings it knows,
// and the board it read from the server (built now if missing), kept current
// by a listener as the console keeps it. refresh(): what the console's
// listeners would have delivered after a write.
let stopLive = null;
afterEach(() => { if (stopLive) stopLive(); stopLive = null; });
async function console_() {
  const a = await app();
  as(leader());
  const L = leader();
  const polls = async () => (await getDocs(collection(L, "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  const meetings = async () => (await getDocs(collection(L, "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  const refresh = async () => {
    a.setKnownPolls(await polls());
    a.setKnownMeetings(await meetings());
    const want = JSON.stringify((await getDoc(doc(L, "config/live"))).data() || null);
    for (let i = 0; i < 100 && JSON.stringify(a.currentLive() || null) !== want; i++) await new Promise((r) => setTimeout(r, 20));
  };
  a.setKnownPolls(await polls());
  a.setKnownMeetings(await meetings());
  a.forgetBoard();
  await a.ensureBoard();
  stopLive = a.onLive(() => {});
  await refresh();
  return { a, refresh };
}
const logsFor = async (pollId) => (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.pollId === pollId);

describe("motions (the real page code)", () => {
  it("the real runoffMotion passes: a new draft with the top two, linked both ways, on the board", async () => {
    const { a } = await console_();
    const newId = await a.runoffMotion("q1", "Nobody had more than half.");
    const orig = await readRaw("polls/q1");
    const copy = await readRaw(`polls/${newId}`);
    assert.equal(orig.supersededBy, newId);
    const log = await readRaw(`log/${orig.lastLog}`);
    assert.equal(log.action, "runoff");
    assert.equal(log.pollId, "q1");
    assert.deepEqual(copy.optionIds, ["o2", "o3"]);
    assert.deepEqual(copy.options, [{ id: "o2", label: "Option B" }, { id: "o3", label: "Option C" }]);
    assert.deepEqual([copy.status, copy.kind, copy.seats, copy.threshold, copy.revoteOf, copy.round, copy.meetingId],
      ["draft", "choice", 1, "majority", "q1", 2, "m1"]);
    assert.equal((await readRaw("config/live")).results.q1.supersededBy, newId);
    assert.equal((await readRaw("polls/q1")).result.outcome, "noMajority", "the saved result never moves");
  });
  it("updatePoll: details of a saved motion, wording of a draft, and the open motion's wording on the board", async () => {
    await seed("polls/o1", draft("Open motion", 3, { status: "open", openedAt: past(60000), rule: RULE }));
    const { a, refresh } = await console_();
    await assertSucceeds(a.updatePoll("q1", { mover: "Pat Example", seconder: "Sam Sample", notes: "Friendly amendment." }));
    await refresh();
    await assertSucceeds(a.updatePoll("d1", { text: "First draft, reworded", threshold: "twoThirds" }));
    await refresh();
    await assertSucceeds(a.updatePoll("o1", { text: "Open motion, reworded" }));
    const q1 = await readRaw("polls/q1");
    assert.deepEqual([q1.mover, q1.seconder, q1.notes], ["Pat Example", "Sam Sample", "Friendly amendment."]);
    const d1 = await readRaw("polls/d1");
    assert.deepEqual([d1.text, d1.threshold], ["First draft, reworded", "twoThirds"]);
    assert.equal((await readRaw("config/live")).open.text, "Open motion, reworded");
  });
  it("saveMissingNumbers: a closed motion with a saved result gets the number it shows, with a catch-up log entry (voting-21)", async () => {
    const { a, refresh } = await console_();
    assert.equal((await readRaw("config/live")).results.q1.number, "3");
    let n;
    await assertSucceeds((async () => { n = await a.saveMissingNumbers(); })());
    assert.equal(n, 1);
    assert.equal((await readRaw("polls/q1")).number, "3");
    assert.equal((await readRaw("config/live")).results.q1.number, "3");
    const log = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "catch-up");
    assert.equal(log.length, 1);
    assert.deepEqual([log[0].before, log[0].after], [{ q1: null }, { q1: "3" }]);
    await refresh();
    assert.equal(await a.saveMissingNumbers(), 0, "nothing left to save");
  });
  it("movePoll: a draft and a saved motion move on the agenda; the saved number never changes (voting-21)", async () => {
    await seed("polls/q1", q1Doc({ number: "3" }));
    const { a, refresh } = await console_();
    assert.equal((await readRaw("config/live")).results.q1.number, "3");
    await assertSucceeds(a.movePoll("q1", "up"));
    assert.deepEqual([(await readRaw("polls/q1")).order, (await readRaw("polls/d2")).order], [1, 2]);
    assert.equal((await readRaw("config/live")).results.q1.number, "3");
    await refresh();
    assert.equal(await a.movePoll("d2", "up"), true);
    assert.equal((await readRaw("polls/d2")).order, 1);
    assert.equal((await readRaw("polls/q1")).order, 2);
    assert.equal((await readRaw("polls/q1")).number, "3");
    assert.equal((await readRaw("config/live")).results.q1.number, "3");
  });
  it("moveToMeeting: a moved draft leaves its number behind; a closed motion from before meetings gets one; a voted group stays (voting-21)", async () => {
    await seed("meetings/m2", { title: "Next month", date: "2026-12-20", status: "planned", chair: "", notes: "", checkIn: true,
      archived: false, deleted: false, createdAt: past(7200000) });
    await seed("polls/d1", draft("Opened by mistake, back to a draft", 0, { number: "1" }));
    await seed("polls/e1", q1Doc({ meetingId: null, order: 0, text: "Voted before meetings" }));
    const { a, refresh } = await console_();
    // A group voted in its meeting never moves (why voted), and nothing is written.
    await assert.rejects(a.moveToMeeting("q1", "m2"), (e) => e.why === "voted");
    assert.equal((await readRaw("polls/q1")).meetingId, "m1");
    assert.deepEqual(await logsFor("q1"), []);
    // A draft that kept a number: moved, the number is deleted.
    await assertSucceeds(a.moveToMeeting("d1", "m2"));
    const d1 = await readRaw("polls/d1");
    assert.deepEqual([d1.meetingId, "number" in d1], ["m2", false]);
    await refresh();
    // A closed motion from Earlier motions: moved in last, its number saved.
    await assertSucceeds(a.moveToMeeting("e1", "m1"));
    const e1 = await readRaw("polls/e1");
    assert.deepEqual([e1.meetingId, e1.number], ["m1", "3"]);
    assert.equal(e1.result.outcome, "noMajority");                       // its saved result never changes
    assert.equal((await readRaw("config/live")).results.e1.number, "3");
  });
  it("movePoll steps over an archived motion: it keeps its place and number (fix round 11)", async () => {
    await seed("polls/d1", draft("First draft", 0, { archived: true }));
    const { a } = await console_();
    assert.equal(await a.movePoll("d2", "up"), false, "only an archived motion is above it");
    assert.deepEqual([(await readRaw("polls/d1")).order, (await readRaw("polls/d2")).order], [0, 1]);
  });
  it("setArchived with its amendments: one write the rules accept, a log entry each, and back again (fix round 11)", async () => {
    await seed("polls/d2a", draft("A draft amendment", 0, { amends: "d2" }));
    await seed("polls/d2b", draft("A voted amendment", 1, { amends: "d2", status: "closed", voteCount: 25, rule: RULE,
      openedAt: past(900000), closedAt: CLOSED, closeOfOpenedAt: past(900000), lockedGroups: {},
      kind: "choice", style: "question", options: OPTS, optionIds: ["o1", "o2", "o3"], seats: 1, result: noMajority() }));
    const { a, refresh } = await console_();
    await assertSucceeds(a.setArchived("d2", true, ["d2a", "d2b"]));
    for (const k of ["d2", "d2a", "d2b"]) assert.equal((await readRaw(`polls/${k}`)).archived, true);
    assert.equal((await readRaw("config/live")).results.d2b, undefined, "archived motions leave the board");
    await refresh();
    await assertSucceeds(a.setArchived("d2", false, ["d2a", "d2b"]));
    for (const k of ["d2", "d2a", "d2b"]) assert.equal((await readRaw(`polls/${k}`)).archived, false);
    assert.equal((await readRaw("config/live")).results.d2b.result.outcome, "noMajority");
    for (const k of ["d2", "d2a", "d2b"]) assert.deepEqual((await logsFor(k)).map((e) => e.action).sort(), ["archive", "unarchive"]);
  });
  it("trashPoll and restorePoll: the motion leaves the board and comes back, each with a log entry", async () => {
    const { a, refresh } = await console_();
    await assertSucceeds(a.trashPoll("q1"));
    assert.equal((await readRaw("polls/q1")).deleted, true);
    assert.equal((await readRaw("config/live")).results.q1, undefined);
    await refresh();
    await assertSucceeds(a.restorePoll("q1"));
    assert.equal((await readRaw("polls/q1")).deleted, false);
    const back = (await readRaw("config/live")).results.q1;
    assert.equal(back.result.outcome, "noMajority");
    assert.ok(back.closedAt instanceof Timestamp);
    assert.deepEqual((await logsFor("q1")).map((e) => e.action).sort(), ["restore", "trash"]);
  });
  it("trashPoll on an open motion before its first vote: a draft in the Trash, off the board, in one write the rules accept (fix round 10)", async () => {
    await seed("polls/o1", draft("Opened by mistake", 3, { status: "open", openedAt: past(60000), rule: RULE }));
    // One an older console left open in the Trash, with no vote.
    await seed("polls/o9", draft("Left open in the Trash", 4, { status: "open", openedAt: past(90000), rule: RULE, deleted: true }));
    const { a, refresh } = await console_();
    assert.equal((await readRaw("config/live")).open.id, "o1");
    await assertSucceeds(a.trashPoll("o1"));
    const o1 = await readRaw("polls/o1");
    assert.deepEqual([o1.deleted, o1.status, "rule" in o1, "result" in o1], [true, "draft", false, false]);
    assert.equal((await readRaw("config/live")).open, null);
    await refresh();
    await assertSucceeds(a.restorePoll("o1"));
    assert.deepEqual([(await readRaw("polls/o1")).deleted, (await readRaw("polls/o1")).status], [false, "draft"]);
    await refresh();
    await assertSucceeds(a.restorePoll("o9"));
    const o9 = await readRaw("polls/o9");
    assert.deepEqual([o9.deleted, o9.status, "rule" in o9], [false, "draft", false]);
    assert.equal((await readRaw("config/live")).open, null, "Restore never brings back a live vote");
    assert.deepEqual((await logsFor("o1")).map((e) => e.action).sort(), ["restore", "trash"]);
  });
  it("trashPoll refuses an open motion whose first vote has landed (why voted)", async () => {
    await seed("polls/o1", draft("Opened, one vote in", 3, { status: "open", openedAt: past(60000), rule: RULE }));
    const { a } = await console_();
    await seed("polls/o1", draft("Opened, one vote in", 3, { status: "open", openedAt: past(60000), rule: RULE, voteCount: 1 }));
    await assert.rejects(a.trashPoll("o1"), (e) => e.why === "voted");
    const o1 = await readRaw("polls/o1");
    assert.deepEqual([o1.deleted, o1.status], [false, "open"]);
    assert.deepEqual(await logsFor("o1"), []);
  });
  it("restorePoll: back in its old place, in one write the rules accept; every saved number holds (voting-21)", async () => {
    await seed("polls/q1", q1Doc({ number: "3" }));
    await seed("polls/t0", draft("Withdrawn", -1, { deleted: true }));
    await seed("polls/qt", q1Doc({ text: "Voted, then trashed", order: -2, deleted: true, number: "4" }));
    const { a, refresh } = await console_();
    await assertSucceeds(a.restorePoll("qt"));
    await refresh();
    await assertSucceeds(a.restorePoll("t0"));
    const t0 = await readRaw("polls/t0"), qt = await readRaw("polls/qt");
    assert.deepEqual([t0.deleted, t0.order, qt.deleted, qt.order, qt.number], [false, -1, false, -2, "4"]);
    const live = await readRaw("config/live");
    assert.deepEqual([live.results.q1.number, live.results.qt.number], ["3", "4"], "the voted motions keep their numbers");
    await refresh();
    assert.deepEqual((await logsFor("t0")).map((e) => e.action), ["restore"]);
    assert.deepEqual((await logsFor("qt")).map((e) => e.action), ["restore"]);
  });
  it("openPoll on an archived draft opens it and unarchives it, so voters see it", async () => {
    await seed("polls/d3", draft("Archived draft", 3, { archived: true }));
    const { a } = await console_();
    await assertSucceeds(a.openPoll("d3"));
    const d3 = await readRaw("polls/d3");
    assert.equal(d3.status, "open");
    assert.equal(d3.archived, false);
    assert.ok(d3.openedAt instanceof Timestamp);
    assert.equal((await readRaw("config/live")).open.id, "d3");
  });
  it("addPoll: a motion and a question", async () => {
    const { a, refresh } = await console_();
    const m = await a.addPoll("A new motion", "majority", "m1");
    await refresh();
    const q = await a.addPoll("A new question", "majority", "m1", null,
      { style: "question", options: [{ label: "Yes, now" }, { label: "Next year" }], seats: 1 });
    const pm = await readRaw(`polls/${m}`);
    const pq = await readRaw(`polls/${q}`);
    assert.deepEqual([pm.status, pm.meetingId, pm.order], ["draft", "m1", 3]);
    assert.deepEqual([pq.kind, pq.optionIds, pq.seats, pq.order], ["choice", ["o1", "o2"], 1, 4]);
  });
  it("addPolls: a pasted agenda with an amendment, after the meeting's motions", async () => {
    const { a } = await console_();
    const [first, amend] = await a.addPolls([{ text: "Pasted motion", parent: null }, { text: "Its amendment", parent: 0 }], "m1");
    const p1 = await readRaw(`polls/${first}`);
    const p2 = await readRaw(`polls/${amend}`);
    assert.deepEqual([p1.status, p1.order, p1.meetingId, p1.amends], ["draft", 3, "m1", undefined]);
    assert.deepEqual([p2.status, p2.order, p2.amends], ["draft", 0, first]);
  });
});

describe("ballots (the real page code)", () => {
  it("clearVote removes a ballot of an open motion and brings voteCount down; a closed motion's ballots stay", async () => {
    await seed("polls/o1", draft("Open motion", 3, { status: "open", openedAt: past(60000), rule: RULE, voteCount: 2 }));
    await seed("polls/o1/votes/pat-example", ballotFor("pat-example", "favour"));
    await seed("polls/o1/votes/sam-sample", ballotFor("sam-sample", "against"));
    await seed("polls/q1/votes/lee-placeholder", ballotFor("lee-placeholder", "pick", { picks: ["o2"] }));
    const { a } = await console_();
    await assertSucceeds(a.clearVote("o1", "pat-example"));
    assert.equal(await readRaw("polls/o1/votes/pat-example"), null);
    assert.equal((await readRaw("polls/o1")).voteCount, 1);
    await assertFails(a.clearVote("q1", "lee-placeholder"));
    assert.ok(await readRaw("polls/q1/votes/lee-placeholder"));
  });
  it("finishPurges deletes the ballots a stopped permanent delete left behind", async () => {
    const store = new Map();
    const had = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
    Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
      getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) } });
    try {
      await seed("polls/gone/votes/pat-example", ballotFor("pat-example", "favour"));   // its motion was deleted
      store.set("mv_purge_pending", JSON.stringify(["gone", "d1"]));                   // d1 still exists: not touched
      const { a } = await console_();
      await a.finishPurges();
      assert.equal(await readRaw("polls/gone/votes/pat-example"), null);
      assert.ok(await readRaw("polls/d1"));
      assert.deepEqual(JSON.parse(store.get("mv_purge_pending")), []);
    } finally {
      if (had) Object.defineProperty(globalThis, "localStorage", had); else delete globalThis.localStorage;
    }
  });
});

describe("physicians, meetings, projector and board (the real page code)", () => {
  it("addPhysician, removePhysician, restorePhysician", async () => {
    const { a } = await console_();
    assert.equal(await a.addPhysician("Pat  Example", "2"), "added");
    let r = await readRaw("config/roster");
    assert.deepEqual([r.groups["pat-example"], r.removed["pat-example"], r.added["pat-example"].name], ["2", false, "Pat Example"]);
    await assertSucceeds(a.removePhysician("pat-example"));
    assert.equal((await readRaw("config/roster")).removed["pat-example"], true);
    await assertSucceeds(a.restorePhysician("pat-example"));
    r = await readRaw("config/roster");
    assert.equal(r.removed["pat-example"], false);
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "roster");
    assert.equal(logs.length, 3);
  });
  it("addWritein, dismissWritein and undoDismiss (voting-23, G26): one roster write each, status kept", async () => {
    const { a } = await console_();
    await seed("config/roster", { writeins: {
      "zed-locum": { name: "Zed Locum", firstPollId: "p1", status: "new" },
      "kim-guest": { name: "Kim Guest", firstPollId: "p1", status: "new" },
      "zz-temp": { name: "Someone Else", firstPollId: "p1", status: "new" } } });
    // The listener brings the stored write-ins in.
    await new Promise((res) => { const off = a.onRosterOverrides(() => { if (a.rosterWriteins()["zz-temp"]) { off(); res(); } }); });
    assert.equal(await a.addWritein("zz-temp", "Someone Else", "1"), "mismatch");
    assert.equal(await a.addWritein("zed-locum", "Zed Locum", "2"), "added");
    let r = await readRaw("config/roster");
    assert.deepEqual([r.groups["zed-locum"], r.added["zed-locum"].name, r.writeins["zed-locum"].status, r.writeins["zed-locum"].name],
      ["2", "Zed Locum", "added", "Zed Locum"]);
    assert.equal(r.added["zz-temp"], undefined);
    assert.equal(await a.dismissWritein("kim-guest"), "dismissed");
    r = await readRaw("config/roster");
    assert.equal(r.writeins["kim-guest"].status, "dismissed");
    assert.ok(r.writeins["kim-guest"].dismissedAt);
    await new Promise((res) => { const off = a.onRosterOverrides(() => { if ((a.rosterWriteins()["kim-guest"] || {}).status === "dismissed") { off(); res(); } }); });
    assert.equal(await a.undoDismiss("kim-guest"), "new");
    r = await readRaw("config/roster");
    assert.equal(r.writeins["kim-guest"].status, "new");
    assert.equal(r.writeins["kim-guest"].name, "Kim Guest");
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "writein");
    assert.equal(logs.length, 3);
    // The page module is shared by the tests that follow: leave it with an empty list.
    await seed("config/roster", { groups: {} });
    await new Promise((res) => { const off = a.onRosterOverrides(() => { if (!Object.keys(a.rosterWriteins()).length) { off(); res(); } }); });
  });
  it("updateMeeting: details saved, logged, and the board's meeting title follows", async () => {
    const { a } = await console_();
    await assertSucceeds(a.updateMeeting("m1", { title: "December meeting", date: "2026-12-04", chair: "Pat Example",
      notes: "Agenda sent.", checkIn: false }));
    const m = await readRaw("meetings/m1");
    assert.deepEqual([m.title, m.date, m.chair, m.notes, m.checkIn], ["December meeting", "2026-12-04", "Pat Example", "Agenda sent.", false]);
    const live = await readRaw("config/live");
    assert.deepEqual([live.meeting.title, live.meeting.checkIn], ["December meeting", false]);
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data());
    assert.ok(logs.some((e) => e.action === "meeting" && e.meetingId === "m1"));
  });
  it("writesSettled (Log out's wait, voting-23): true once a queued write has reached the server", async () => {
    const { a } = await console_();
    const w = a.updateMeeting("m1", { notes: "Minutes to follow." });   // not awaited: Log out pressed at once
    assert.equal(await a.writesSettled(10000), true);
    await w;
    assert.equal((await readRaw("meetings/m1")).notes, "Minutes to follow.");
    assert.equal(await a.writesSettled(10000), true);                  // nothing queued: at once
  });
  it("setScreen: the projector controls and its timer", async () => {
    const { a } = await console_();
    await assertSucceeds(a.setScreen({ showQr: false }));
    await assertSucceeds(a.setScreen({ showTally: true }));
    await assertSucceeds(a.setScreen({ timer: { pollId: "d1", startedAt: a.serverTimestamp(), seconds: 120 } }));
    let s = await readRaw("config/screen");
    assert.deepEqual([s.showQr, s.showTally, s.timer.pollId, s.timer.seconds], [false, true, "d1", 120]);
    assert.ok(s.timer.startedAt instanceof Timestamp);
    await assertSucceeds(a.setScreen({ timer: null }));
    s = await readRaw("config/screen");
    assert.equal(s.timer, null);
  });
  it("healBoard (direct): rewrites a wrong board and the history once, then leaves them", async () => {
    // an earlier motion with a saved result, in no meeting: it belongs in past results
    await seed("polls/h1", { text: "An earlier motion", order: 0, status: "closed", voteCount: 1, archived: false, deleted: false,
      closedAt: past(86400000 * 30), lockedGroups: {}, rule: RULE,
      result: { v: 1, kind: "motion", outcome: "pass", weight: { favour: 30, against: 0, abstain: 0 },
        count: { favour: 30, against: 0, abstain: 0 }, totalVotes: 30, quorumCount: 30, quorumNeeded: 24, eligible: 48,
        rule: RULE, closedAt: past(86400000 * 30), savedAt: past(86400000 * 30 - 1000), savedBy: "close" } });
    const { a } = await console_();
    await seed("config/live", { v: 2, meeting: null, open: null, results: {}, lastClosedId: null });   // wrong
    a.forgetBoard();
    assert.equal(await a.healBoard({ force: true }), "wrote");
    const live = await readRaw("config/live");
    assert.equal(live.meeting.id, "m1");
    assert.equal(live.results.q1.result.outcome, "noMajority");
    assert.ok(live.changedAt instanceof Timestamp);
    const h = await readRaw("config/history");
    assert.deepEqual(h.entries.map((e) => e.id), ["h1"]);
    assert.equal(h.entries[0].result.outcome, "pass");
    assert.equal(await a.healBoard({ force: true }), "same");
  });
});

// ---- the guard -------------------------------------------------------------
// Exported db.js functions that write (directly, or through a db.js helper
// that does), but are deliberately not run by name in any tests/rules file.
// Each needs a reason. Keep it short.
const NOT_COVERED = new Map([
  // ["name", "why"],
]);

describe("every console write has an emulator test", () => {
  it("each exported db.js function that writes is called in some tests/rules file", () => {
    const strip = (s) => s.split("\n").map((l) => l.replace(/(^|\s)\/\/.*$/, "$1")).join("\n");
    const src = strip(readFileSync(new URL("../../js/db.js", import.meta.url), "utf8"));
    // Top-level declarations, each with its text up to the next one.
    const DECL = /^(export\s+)?(async\s+)?function\s+(\w+)|^(export\s+)?const\s+(\w+)\s*=/;
    const chunks = [];
    for (const line of src.split("\n")) {
      const m = DECL.exec(line);
      if (m) chunks.push({ name: m[3] || m[5], exported: !!(m[1] || m[4]), body: "" });
      if (chunks.length) chunks[chunks.length - 1].body += line + "\n";
    }
    const own = (c) => c.body.replace(new RegExp(`function\\s+${c.name}\\b`), "");
    const calls = (c, fn) => new RegExp(`(^|[^.\\w])${fn}\\s*\\(`).test(own(c));
    const PRIMITIVES = ["writeBatch", "runTransaction", "setDoc", "updateDoc", "deleteDoc", "addDoc"];
    const writes = new Set(chunks.filter((c) => PRIMITIVES.some((p) => calls(c, p))).map((c) => c.name));
    for (let grew = true; grew;) {
      grew = false;
      for (const c of chunks) if (!writes.has(c.name) && [...writes].some((w) => calls(c, w))) { writes.add(c.name); grew = true; }
    }
    const writers = chunks.filter((c) => c.exported && writes.has(c.name)).map((c) => c.name);
    assert.ok(writers.includes("runoffMotion") && writers.includes("castVote") && writers.length > 30, "the scan found the writers");
    const dir = new URL("./", import.meta.url);
    const tests = readdirSync(dir).filter((f) => f.endsWith(".mjs") && f !== "app-hooks.mjs" && f !== "app-loader.mjs")
      .map((f) => readFileSync(new URL(f, dir), "utf8")).join("\n");
    // Only real calls count (a.name( ), not the guard's own text or a comment.
    const called = (fn) => new RegExp(`\\.${fn}\\s*\\(`).test(strip(tests));
    const missing = writers.filter((w) => !NOT_COVERED.has(w) && !called(w));
    assert.deepEqual(missing, [], `db.js writes with no emulator test: add one to tests/rules (rules.writes) for ${missing.join(", ")}`);
    for (const k of NOT_COVERED.keys()) assert.ok(writers.includes(k), `NOT_COVERED lists ${k}, which is not a db.js write any more`);
  });
});
