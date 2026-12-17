// ============================================================================
//  Meetings and the change log's retention (R4).
//    - everyone signed in reads meetings; only leadership writes them; a
//      meeting is deleted only from the Trash
//    - a change-log entry can be deleted only by leadership, and only from
//      the day after its Nth anniversary (N = settings.retentionYears, never
//      less than 7, also when the stored setting is lower or missing)
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDoc, getDocs, collection, setDoc, updateDoc, deleteDoc, Timestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, seed, readRaw, past, ballotFor, app, as } from "./helpers.mjs";

before(setUp);
after(tearDown);
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("meetings/m1", { title: "ED department meeting", date: "2026-11-20", status: "planned", deleted: false });
});

describe("meetings", () => {
  it("ED reads meetings and cannot write them; leadership writes", async () => {
    await assertSucceeds(getDoc(doc(ed(), "meetings/m1")));
    await assertSucceeds(getDocs(collection(ed(), "meetings")));
    await assertFails(setDoc(doc(ed(), "meetings/m2"), { title: "x" }));
    await assertFails(updateDoc(doc(ed(), "meetings/m1"), { status: "open" }));
    await assertSucceeds(setDoc(doc(leader(), "meetings/m2"), { title: "x", date: "2026-12-01", status: "planned" }));
    await assertSucceeds(updateDoc(doc(leader(), "meetings/m1"), { status: "open" }));
  });
  it("a meeting is deleted only from the Trash", async () => {
    await assertFails(deleteDoc(doc(leader(), "meetings/m1")));
    await assertSucceeds(updateDoc(doc(leader(), "meetings/m1"), { deleted: true }));
    await assertFails(deleteDoc(doc(ed(), "meetings/m1")));
    await assertSucceeds(deleteDoc(doc(leader(), "meetings/m1")));
  });
  it("the real meeting code: create, start, move a motion in, end, trash, purge", async () => {
    const a = await app();
    as(leader());
    await seed("polls/p1", { text: "Old motion", order: 0, status: "closed", voteCount: 1, archived: false, deleted: false,
      result: { v: 1, kind: "motion", outcome: "pass", totalVotes: 1, quorumCount: 1, quorumNeeded: 1, eligible: 1, rule: {}, savedAt: past(), weight: { favour: 1, against: 0, abstain: 0 }, count: { favour: 1, against: 0, abstain: 0 } } });
    await seed("polls/p1/votes/ash", ballotFor("ash", "favour"));
    const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const meetings = async () => (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const sync = async () => { a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings()); };
    a.forgetBoard();
    await sync();
    await a.ensureBoard();
    const id = await a.createMeeting("TEST, please ignore", "2026-11-21");
    await sync();
    const un = a.onLive(() => {});
    await new Promise((r) => setTimeout(r, 200));
    await assertSucceeds(a.startMeeting(id));
    await sync();
    await new Promise((r) => setTimeout(r, 200));
    let live = await readRaw("config/live");
    assert.equal(live.meeting.id, id);
    await assertSucceeds(a.moveToMeeting("p1", id));      // a motion voted before meetings can move; its result never changes
    assert.equal((await readRaw("polls/p1")).number, "1", "it gets the number it takes there, saved (voting-21)");
    await sync();
    await new Promise((r) => setTimeout(r, 200));
    live = await readRaw("config/live");
    assert.ok(live.results.p1, "the moved motion is on the open meeting's board");
    await assertSucceeds(a.endMeeting(id));
    await sync();
    await new Promise((r) => setTimeout(r, 200));
    live = await readRaw("config/live");
    assert.equal(live.meeting.status, "closed");
    await assertSucceeds(a.setMeetingDeleted(id, true));
    await sync();
    await assertSucceeds(a.purgeMeeting(id));
    assert.equal(await readRaw(`meetings/${id}`), null);
    assert.equal(await readRaw("polls/p1"), null);
    assert.equal(await readRaw("polls/p1/votes/ash"), null);
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data());
    assert.ok(logs.some((e) => e.action === "purge" && e.meetingId === id));
    un();
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real move of a group left in an earlier meeting (voting-21): the whole group or nothing", async () => {
    const a = await app();
    as(leader());
    const result = { v: 1, kind: "motion", outcome: "pass", totalVotes: 1, quorumCount: 1, quorumNeeded: 1, eligible: 1, rule: {}, savedAt: past(), weight: { favour: 1, against: 0, abstain: 0 }, count: { favour: 1, against: 0, abstain: 0 } };
    await seed("polls/c1", { text: "Main motion", order: 0, status: "closed", voteCount: 1, archived: false, deleted: false, meetingId: "m1", result, number: "1" });
    await seed("polls/d1b", { text: "Second amendment", order: 1, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1", amends: "c1" });
    await seed("polls/d1c", { text: "Amendment to it", order: 0, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1", amends: "d1b" });
    await seed("polls/d5", { text: "A draft motion", order: 1, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1" });
    await seed("polls/d5a", { text: "Its draft amendment", order: 0, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1", amends: "d5" });
    await seed("meetings/m2", { title: "Today", date: "2026-11-21", status: "planned", deleted: false });
    const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const meetings = async () => (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const sync = async () => { a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings()); };
    a.forgetBoard();
    await sync();
    await a.ensureBoard();
    await sync();
    // A group voted in its meeting stays there, its drafts too.
    assert.equal(await a.moveToMeeting("c1", "m2", { draftsOnly: true }), 0);
    for (const id of ["c1", "d1b", "d1c"]) assert.equal((await readRaw(`polls/${id}`)).meetingId, "m1");
    assert.deepEqual((await readRaw("polls/c1")).result, result);
    // A group of drafts moves whole, at the end of the new agenda.
    let moved;
    await assertSucceeds((async () => { moved = await a.moveToMeeting("d5", "m2", { draftsOnly: true }); })());
    assert.equal(moved, 2);
    assert.equal((await readRaw("polls/d5")).meetingId, "m2");
    assert.equal((await readRaw("polls/d5")).order, 0);
    assert.equal((await readRaw("polls/d5a")).meetingId, "m2");
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "move");
    assert.deepEqual(logs.map((e) => e.pollId), ["d5"]);
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real move (voting-21): a draft with a voted amendment stays with it, and a group with an open vote never moves (why voted)", async () => {
    const a = await app();
    as(leader());
    const result = { v: 1, kind: "motion", outcome: "pass", totalVotes: 1, quorumCount: 1, quorumNeeded: 1, eligible: 1, rule: {}, savedAt: past(), weight: { favour: 1, against: 0, abstain: 0 }, count: { favour: 1, against: 0, abstain: 0 } };
    await seed("polls/d2", { text: "Main motion", order: 1, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1" });
    await seed("polls/c2a", { text: "Voted amendment", order: 0, status: "closed", voteCount: 1, archived: false, deleted: false, meetingId: "m1", amends: "d2", result });
    await seed("polls/d3", { text: "Another main motion", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m1" });
    await seed("polls/o3a", { text: "Amendment being voted", order: 0, status: "open", voteCount: 0, archived: false, deleted: false, meetingId: "m1", amends: "d3" });
    await seed("meetings/m2", { title: "Today", date: "2026-11-21", status: "planned", deleted: false });
    const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const meetings = async () => (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    a.forgetBoard();
    a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings());
    await a.ensureBoard();
    assert.equal(await a.moveToMeeting("d2", "m2", { draftsOnly: true }), 0);
    assert.equal(await a.moveToMeeting("d3", "m2", { draftsOnly: true }), 0);
    await assert.rejects(a.moveToMeeting("d2", "m2"), (e) => e.why === "voted");
    await assert.rejects(a.moveToMeeting("d3", "m2"), (e) => e.why === "voted");
    for (const id of ["d2", "c2a", "d3", "o3a"]) assert.equal((await readRaw(`polls/${id}`)).meetingId, "m1");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real move (voting-21): a draft before a voted motion moves on, and the voted motion keeps its number", async () => {
    const a = await app();
    as(leader());
    const result = { v: 1, kind: "motion", outcome: "pass", totalVotes: 1, quorumCount: 1, quorumNeeded: 1, eligible: 1, rule: {}, savedAt: past(), weight: { favour: 1, against: 0, abstain: 0 }, count: { favour: 1, against: 0, abstain: 0 } };
    await seed("polls/e1", { text: "Tabled motion", order: 0, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m5" });
    await seed("polls/f2", { text: "Voted motion", order: 1, status: "closed", voteCount: 1, archived: false, deleted: false, meetingId: "m5", result, number: "2" });
    await seed("polls/g3", { text: "Last motion", order: 2, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId: "m5" });
    await seed("meetings/m5", { title: "Earlier", date: "2026-11-20", status: "open", deleted: false });
    await seed("meetings/m6", { title: "Today", date: "2026-11-21", status: "planned", deleted: false });
    await load(a);
    assert.equal((await readRaw("config/live")).results.f2.number, "2");
    assert.equal(await a.moveToMeeting("e1", "m6", { draftsOnly: true }), 1);
    assert.equal((await readRaw("polls/e1")).meetingId, "m6");
    await load(a);
    assert.equal(await a.moveToMeeting("g3", "m6"), 1);
    assert.equal((await readRaw("polls/g3")).meetingId, "m6");
    assert.equal((await readRaw("polls/f2")).number, "2");
    assert.equal((await readRaw("config/live")).results.f2.number, "2");
    assert.deepEqual(await agendaOf(a, "m5"), { f2: "2" });
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });

  // Fix round 4: an amendment that moved on without its motion is a main
  // motion of today's agenda (agendaOrder numbers it so). Whatever is added or
  // moved in later goes after it, so its saved number holds.
  const result = { v: 1, kind: "motion", outcome: "pass", totalVotes: 1, quorumCount: 1, quorumNeeded: 1, eligible: 1, rule: {}, savedAt: past(), weight: { favour: 1, against: 0, abstain: 0 }, count: { favour: 1, against: 0, abstain: 0 } };
  const voted = (text, order, meetingId, extra = {}) => ({ text, order, status: "closed", voteCount: 1, archived: false, deleted: false, meetingId, result, ...extra });
  const draft = (text, order, meetingId, extra = {}) => ({ text, order, status: "draft", voteCount: 0, archived: false, deleted: false, meetingId, ...extra });
  async function agendaOf(a, meetingId) {
    const all = (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    return a.agendaNumbers(all.filter((p) => p.meetingId === meetingId));
  }
  async function load(a) {
    const polls = (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const meetings = (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    a.forgetBoard();
    a.setKnownPolls(polls); a.setKnownMeetings(meetings);
    await a.ensureBoard();
    a.setKnownPolls((await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() })));
  }
  it("the real move (fix round 4): a motion moved in goes after an amendment that came on by itself", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/y", { title: "Yesterday", date: "2026-11-20", status: "closed", deleted: false });
    await seed("meetings/t", { title: "Today", date: "2026-11-21", status: "open", deleted: false });
    await seed("polls/mm", voted("Motion voted yesterday", 0, "y", { createdAt: past(90000) }));
    await seed("polls/dd", draft("Draft made before the amendment", 1, "y", { createdAt: past(80000) }));
    await seed("polls/a1", voted("Amendment moved on and voted today", 0, "t", { amends: "mm", createdAt: past(70000), number: "1" }));
    await load(a);
    assert.deepEqual(await agendaOf(a, "t"), { a1: "1" });
    assert.equal(await a.moveToMeeting("dd", "t"), 1);
    assert.equal((await readRaw("polls/dd")).order, 1);
    assert.deepEqual(await agendaOf(a, "t"), { a1: "1", dd: "2" });
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real addPoll and paste (fix round 4): a new motion goes after two amendments that came on by themselves", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/y", { title: "Yesterday", date: "2026-11-20", status: "closed", deleted: false });
    await seed("meetings/t", { title: "Today", date: "2026-11-21", status: "open", deleted: false });
    await seed("polls/mm", voted("Motion voted yesterday", 0, "y", { createdAt: past(90000) }));
    await seed("polls/a1", voted("First amendment, voted today", 0, "t", { amends: "mm", createdAt: past(70000), number: "1" }));
    await seed("polls/a2", voted("Second amendment, voted today", 1, "t", { amends: "mm", createdAt: past(60000), number: "2" }));
    await load(a);
    const id = await a.addPoll("A new motion today", "majority", "t");
    assert.equal((await readRaw(`polls/${id}`)).order, 2);
    await load(a);
    const [p1] = await a.addPolls([{ text: "A pasted motion", parent: null }], "t");
    assert.equal((await readRaw(`polls/${p1}`)).order, 3);
    assert.deepEqual(await agendaOf(a, "t"), { a1: "1", a2: "2", [id]: "3", [p1]: "4" });
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real Up/Down (fix round 4): an amendment that came on by itself is on the main level", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/y", { title: "Yesterday", date: "2026-11-20", status: "closed", deleted: false });
    await seed("meetings/t", { title: "Today", date: "2026-11-21", status: "open", deleted: false });
    await seed("polls/mm", voted("Motion voted yesterday", 0, "y", { createdAt: past(90000) }));
    await seed("polls/ee", draft("Older draft", 2, "t", { createdAt: past(95000) }));
    await seed("polls/dd", draft("Another draft", 1, "t", { createdAt: past(85000) }));
    await seed("polls/a1", voted("Amendment moved on and voted today", 0, "t", { amends: "mm", createdAt: past(70000), number: "1" }));
    await load(a);
    assert.equal(await a.movePoll("ee", "up"), true);
    assert.deepEqual(await agendaOf(a, "t"), { a1: "1", ee: "2", dd: "3" });
    // Voting-21: a second Move up puts the draft above the voted amendment,
    // and Move down moves the amendment itself. Both are accepted; the room
    // voted on it as motion 1, and it stays motion 1 everywhere.
    await load(a);
    assert.equal(await a.movePoll("ee", "up"), true);
    await load(a);
    assert.equal(await a.movePoll("a1", "down"), true);
    assert.deepEqual(await agendaOf(a, "t"), { ee: "2", dd: "3", a1: "1" });
    assert.equal((await readRaw("polls/a1")).number, "1");
    assert.equal((await readRaw("config/live")).results.a1.number, "1");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real Up/Down (voting-21): a draft moves past a voted motion and one with a voted amendment; no saved number changes", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/t", { title: "Today", date: "2026-11-21", status: "open", deleted: false });
    await seed("polls/v1", voted("Voted motion", 0, "t", { createdAt: past(90000), number: "1" }));
    await seed("polls/d2", draft("Draft two", 1, "t", { createdAt: past(80000) }));
    await seed("polls/d3", draft("Draft three", 2, "t", { createdAt: past(70000) }));
    await seed("polls/v3a", voted("Voted amendment of draft three", 0, "t", { amends: "d3", createdAt: past(60000), number: "3a" }));
    await seed("polls/d4", draft("Draft four", 3, "t", { createdAt: past(50000) }));
    await load(a);
    assert.equal(await a.movePoll("d2", "up"), true);
    await load(a);
    assert.equal(await a.movePoll("d2", "down"), true);
    await load(a);
    assert.equal(await a.movePoll("d2", "down"), true);
    await load(a);
    assert.equal(await a.movePoll("d4", "up"), true);
    // Drafts take the next free number: d2, now after motion 3, shows 5.
    assert.deepEqual(await agendaOf(a, "t"), { v1: "1", d3: "3", v3a: "3a", d4: "4", d2: "5" });
    assert.deepEqual([(await readRaw("polls/v1")).number, (await readRaw("polls/v3a")).number], ["1", "3a"]);
    const live = await readRaw("config/live");
    assert.deepEqual([live.results.v1.number, live.results.v3a.number], ["1", "3a"]);
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real re-vote (voting-21): the copy goes right after the original, and no voted motion changes number", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/y", { title: "Ended", date: "2026-11-20", status: "closed", deleted: false });
    await seed("polls/ra", voted("First motion", 0, "y", { createdAt: past(90000), number: "1" }));
    await seed("polls/rb", voted("Second motion", 1, "y", { createdAt: past(80000), number: "2" }));
    await seed("polls/ra1", voted("First amendment", 0, "y", { amends: "ra", createdAt: past(85000), number: "1a" }));
    await seed("polls/ra2", voted("Second amendment", 1, "y", { amends: "ra", createdAt: past(84000), number: "1b" }));
    await seed("polls/rc", draft("A draft left over", 2, "y", { createdAt: past(70000) }));
    await load(a);
    const r1 = await a.revoteMotion("ra", "Two ballots were cast under the wrong name.", "y");
    assert.equal((await readRaw(`polls/${r1}`)).order, 0.5);            // right after it: motion 2 keeps its number anyway
    assert.equal((await readRaw(`polls/${r1}`)).threshold, "majority");   // F273: never left without one
    await load(a);
    const r2 = await a.revoteMotion("ra1", "Two ballots were cast under the wrong name.", "y");
    assert.equal((await readRaw(`polls/${r2}`)).amends, "ra");
    assert.equal((await readRaw(`polls/${r2}`)).order, 0.5);            // right after 1a: 1b keeps its letter
    await load(a);
    const r3 = await a.revoteMotion("rb", "Two ballots were cast under the wrong name.", "y");
    assert.equal((await readRaw(`polls/${r3}`)).order, 1.5);
    assert.deepEqual(await agendaOf(a, "y"),
      { ra: "1", ra1: "1a", [r2]: "1c", ra2: "1b", [r1]: "3", rb: "2", [r3]: "4", rc: "5" });
    for (const [id, n] of [["ra", "1"], ["rb", "2"], ["ra1", "1a"], ["ra2", "1b"]]) assert.equal((await readRaw(`polls/${id}`)).number, n);
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real run-off (voting-21): the copy goes right after the question, and the motion voted after it keeps its number", async () => {
    const a = await app();
    as(leader());
    const opts = [{ id: "o1", label: "Option A" }, { id: "o2", label: "Option B" }, { id: "o3", label: "Option C" }];
    const noMajority = { v: 1, kind: "choice", seats: 1, style: "question", outcome: "noMajority",
      options: [{ id: "o2", label: "Option B", weight: 3, count: 3 }, { id: "o3", label: "Option C", weight: 2, count: 2 },
        { id: "o1", label: "Option A", weight: 1, count: 1 }],
      abstain: { weight: 0, count: 0 }, winners: [], tied: [], note: "",
      weight: { favour: 0, against: 0, abstain: 0 }, count: { favour: 0, against: 0, abstain: 0 },
      totalVotes: 6, quorumCount: 6, quorumNeeded: 4, eligible: 8, rule: {}, savedAt: past() };
    await seed("meetings/y", { title: "Today", date: "2026-11-20", status: "open", deleted: false });
    await seed("polls/qq", voted("Who should lead the project?", 0, "y", { createdAt: past(90000), number: "1",
      kind: "choice", style: "question", options: opts, optionIds: ["o1", "o2", "o3"], seats: 1, threshold: "majority", result: noMajority }));
    await seed("polls/rb", voted("A motion voted after it", 1, "y", { createdAt: past(80000), number: "2" }));
    await load(a);
    const r = await a.runoffMotion("qq", "Nobody had more than half.");
    assert.equal((await readRaw(`polls/${r}`)).order, 0.5);
    assert.deepEqual(await agendaOf(a, "y"), { qq: "1", [r]: "3", rb: "2" });
    assert.equal((await readRaw("config/live")).results.rb.number, "2");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("the real re-vote into another meeting (fix round 4): the copy goes after an amendment that came on by itself", async () => {
    const a = await app();
    as(leader());
    await seed("meetings/y", { title: "Ended", date: "2026-11-20", status: "closed", deleted: false });
    await seed("meetings/t", { title: "Today", date: "2026-11-21", status: "open", deleted: false });
    await seed("polls/mm", voted("Motion voted at the ended meeting", 0, "y", { createdAt: past(99000), number: "1" }));
    await seed("polls/rv", voted("Motion to vote again", 1, "y", { createdAt: past(98000), number: "2" }));
    await seed("polls/dd", draft("Today's first draft", 0, "t", { createdAt: past(90000) }));
    await seed("polls/a1", voted("Amendment moved on and voted today", 2, "t", { amends: "mm", createdAt: past(70000), number: "2" }));
    await load(a);
    assert.deepEqual(await agendaOf(a, "t"), { dd: "1", a1: "2" });
    const r = await a.revoteMotion("rv", "Two ballots were cast under the wrong name.", "t");
    assert.equal((await readRaw(`polls/${r}`)).order, 3);                // after the amendment, not between
    assert.deepEqual(await agendaOf(a, "t"), { dd: "1", a1: "2", [r]: "3" });
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
});

describe("change-log retention", () => {
  const day = 86400000;
  const utc = (y, m, d, h = 12) => Timestamp.fromMillis(Date.UTC(y, m - 1, d, h));
  const now = new Date();
  const cases = [
    ["8 years old, no settings document: deletable", () => Timestamp.fromMillis(Date.now() - 8 * 366 * day), null, true],
    ["6 years old, no settings document: kept", () => Timestamp.fromMillis(Date.now() - 6 * 365 * day), null, false],
    ["2 years old, a stored setting of 1 (before the settings rules): kept (7 is the floor)", () => Timestamp.fromMillis(Date.now() - 2 * 365 * day), { retentionYears: 1 }, false],
    ["8 years old with a setting of 10: kept", () => Timestamp.fromMillis(Date.now() - 8 * 365 * day), { retentionYears: 10 }, false],
    ["11 years old with a setting of 10: deletable", () => Timestamp.fromMillis(Date.now() - 11 * 366 * day), { retentionYears: 10 }, true],
    ["exactly 7 x 365 days old: kept", () => Timestamp.fromMillis(Date.now() - 7 * 365 * day), null, false],
    ["the 7th anniversary is today: kept", () => utc(now.getUTCFullYear() - 7, now.getUTCMonth() + 1, now.getUTCDate(), 0), null, false],
    ["the 7th anniversary was yesterday: deletable", () => { const n = new Date(Date.now() - day); return utc(n.getUTCFullYear() - 7, n.getUTCMonth() + 1, n.getUTCDate(), 23); }, null, true],
    ["Feb 29 2016: anniversary Mar 1 2023, deletable", () => utc(2016, 2, 29), null, true],
    ["Feb 29 2020: anniversary Mar 1 2027, kept", () => utc(2020, 2, 29), null, false],
  ];
  for (const [name, at, settings, ok] of cases) {
    it(name, async () => {
      if (settings) await seed("config/settings", settings);
      await seed("log/e1", { at: at(), action: "close", pollId: "p1" });
      if (ok) await assertSucceeds(deleteDoc(doc(leader(), "log/e1")));
      else await assertFails(deleteDoc(doc(leader(), "log/e1")));
    });
  }
  it("ED can never delete a log entry", async () => {
    await seed("log/e1", { at: Timestamp.fromMillis(Date.now() - 20 * 366 * 86400000), action: "close" });
    await assertFails(deleteDoc(doc(ed(), "log/e1")));
  });
});

describe("Delete history older than 7 years (the real page code)", () => {
  it("deletes only entries past the retention period and records it", async () => {
    await seed("log/old", { at: Timestamp.fromMillis(Date.now() - 8 * 366 * 86400000), action: "close", pollId: "x" });
    await seed("log/new", { at: Timestamp.fromMillis(Date.now() - 6 * 365 * 86400000), action: "close", pollId: "x" });
    const a = await app();
    as(leader());
    assert.equal(await a.purgeOldHistory(), 1);
    assert.equal(await readRaw("log/old"), null);
    assert.ok(await readRaw("log/new"));
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data());
    assert.ok(logs.some((e) => e.action === "history-purge"));
  });
});

describe("meeting delete with an open motion (the real page code)", () => {
  it("is refused before anything is written", async () => {
    await seed("polls/p1", { text: "Open", order: 0, status: "open", voteCount: 0, meetingId: "m1", archived: false, deleted: false });
    const a = await app();
    as(leader());
    a.setKnownPolls([{ id: "p1", ...(await readRaw("polls/p1")) }]);
    a.setKnownMeetings([{ id: "m1", ...(await readRaw("meetings/m1")) }]);
    await assert.rejects(a.setMeetingDeleted("m1", true), (e) => e.why === "open");
    await assert.rejects(a.purgeMeeting("m1"), (e) => e.why === "open");
    assert.equal((await readRaw("meetings/m1")).deleted, false);
    assert.ok(await readRaw("polls/p1"));
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
});

describe("opening a motion in a planned meeting (the real page code)", () => {
  it("starts the meeting once, even from a laptop that has not seen another laptop start it", async () => {
    await seed("polls/a1", { text: "First", order: 0, status: "draft", voteCount: 0, meetingId: "m1", archived: false, deleted: false });
    await seed("polls/a2", { text: "Second", order: 1, status: "draft", voteCount: 0, meetingId: "m1", archived: false, deleted: false });
    const a = await app();
    as(leader());
    const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
    const planned = [{ id: "m1", ...(await readRaw("meetings/m1")) }];
    a.forgetBoard(); a.setKnownPolls(await polls()); a.setKnownMeetings(planned);
    await a.ensureBoard();
    await assertSucceeds(a.openPoll("a1"));          // starts the meeting
    // a draft with no pass rule of its own opens with the one it shows (voting-23, F273)
    assert.equal((await readRaw("polls/a1")).threshold, "majority");
    assert.equal((await readRaw("polls/a1")).rule.threshold, "majority");
    const started = (await readRaw("meetings/m1")).startedAt;
    await assertSucceeds(a.closeMotion("a1", { openedAt: (await readRaw("polls/a1")).openedAt, votes: [] }));
    a.setKnownPolls(await polls()); a.setKnownMeetings(planned);   // still thinks it is planned
    await assertSucceeds(a.openPoll("a2"));
    assert.ok((await readRaw("meetings/m1")).startedAt.isEqual(started), "started once");
    const starts = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "meeting");
    assert.equal(starts.length, 1);
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
});

// Start and End checks (voting-22, G97). One meeting open at a time is checked
// against the server inside the start transaction (the board names the open
// meeting), and an ended meeting can be resumed.
describe("starting and resuming a meeting (the real page code)", () => {
  const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  const meetings = async () => (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  async function load(a) {
    a.forgetBoard();
    a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings());
    await a.ensureBoard();
  }
  it("the real meeting code: resume an ended meeting", async () => {
    const a = await app();
    as(leader());
    await load(a);
    await assertSucceeds(a.startMeeting("m1"));
    const started = (await readRaw("meetings/m1")).startedAt;
    await load(a);
    await assertSucceeds(a.endMeeting("m1"));
    assert.equal((await readRaw("config/live")).meeting.status, "closed");
    await load(a);
    await assertSucceeds(a.resumeMeeting("m1"));
    const m = await readRaw("meetings/m1");
    assert.equal(m.status, "open");
    assert.equal(m.endedAt, null);
    assert.ok(m.startedAt.isEqual(started), "keeps its first start time");
    assert.equal((await readRaw("config/live")).meeting.status, "open");
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "meeting");
    assert.ok(logs.some((e) => /^Meeting resumed: /.test(e.text) && e.meetingId === "m1"));
    // Phones can check in again.
    as(ed());
    await assertSucceeds(a.checkIn("m1", { name: "Pat Example", slug: "pat-example" }, "room", "dev-1"));
    as(leader());
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("a second meeting is never started while another is open (two laptops)", async () => {
    await seed("meetings/m2", { title: "Another meeting", date: "2026-11-20", status: "planned", deleted: false });
    await seed("polls/d2", { text: "A draft in the other meeting", order: 0, status: "draft", voteCount: 0, meetingId: "m2", archived: false, deleted: false });
    const a = await app();
    as(leader());
    await load(a);
    const stale = await meetings();                  // laptop B's list: both planned
    await assertSucceeds(a.startMeeting("m1"));       // laptop A
    a.setKnownPolls(await polls()); a.setKnownMeetings(stale);
    await assert.rejects(a.openPoll("d2"), (e) => e.why === "meeting-open");
    a.setKnownMeetings(stale);
    await assert.rejects(a.startMeeting("m2"), (e) => e.why === "meeting-open");
    a.setKnownMeetings(stale);
    await assert.rejects(a.resumeMeeting("m2"), (e) => e.why === "meeting-open" || e.why === "changed");
    assert.equal((await readRaw("meetings/m2")).status, "planned");
    assert.equal((await readRaw("polls/d2")).status, "draft");
    const live = await readRaw("config/live");
    assert.equal(live.meeting.id, "m1");
    assert.equal(live.open, null);
    // Starting the meeting already open changes nothing.
    await load(a);
    const before = (await readRaw("meetings/m1")).startedAt;
    await assertSucceeds(a.startMeeting("m1"));
    assert.ok((await readRaw("meetings/m1")).startedAt.isEqual(before));
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("a board a step behind (it names a meeting already ended) is no reason to refuse", async () => {
    await seed("meetings/m2", { title: "Another meeting", date: "2026-11-20", status: "planned", deleted: false });
    const a = await app();
    as(leader());
    await load(a);
    await assertSucceeds(a.startMeeting("m1"));
    // m1 ended on the server, but the board still names it open.
    await seed("meetings/m1", { ...(await readRaw("meetings/m1")), status: "closed", endedAt: past() });
    await load(a);
    await testEnv.withSecurityRulesDisabled(async (c) => {
      const { updateDoc: up, doc: d } = await import("firebase/firestore");
      await up(d(c.firestore(), "config/live"), { "meeting.status": "open", "meeting.id": "m1" });
    });
    await assertSucceeds(a.startMeeting("m2"));
    assert.equal((await readRaw("meetings/m2")).status, "open");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
});

// End and Trash read the meeting on the server (voting-22, G70): a laptop a
// step behind (its Meeting card still says Planned, or Open) never ends a
// meeting twice or moves an open one to the Trash.
describe("ending and trashing a meeting another laptop changed (the real page code)", () => {
  const polls = async () => (await getDocs(collection(leader(), "polls"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  const meetings = async () => (await getDocs(collection(leader(), "meetings"))).docs.map((d) => ({ id: d.id, ...d.data() }));
  const meetingLogs = async () => (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data()).filter((e) => e.action === "meeting");
  it("an open meeting is never moved to the Trash, even by a laptop that has not seen it start", async () => {
    const a = await app();
    as(leader());
    a.forgetBoard(); a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings());
    await a.ensureBoard();
    const planned = await meetings();                  // laptop B's list
    await assertSucceeds(a.startMeeting("m1"));        // laptop A
    a.setKnownMeetings(planned);
    await assert.rejects(a.setMeetingDeleted("m1", true), (e) => e.why === "meeting-open");
    assert.equal((await readRaw("meetings/m1")).deleted, false);
    assert.equal((await readRaw("config/live")).meeting.id, "m1", "phones still show it");
    // From this laptop's own list too, before anything is sent.
    a.setKnownMeetings(await meetings());
    await assert.rejects(a.setMeetingDeleted("m1", true), (e) => e.why === "meeting-open");
    // Ended, it goes to the Trash and comes back as before.
    await assertSucceeds(a.endMeeting("m1"));
    a.setKnownMeetings(await meetings());
    await assertSucceeds(a.setMeetingDeleted("m1", true));
    assert.equal((await readRaw("meetings/m1")).deleted, true);
    a.setKnownMeetings(await meetings());
    await assertSucceeds(a.setMeetingDeleted("m1", false));
    assert.equal((await readRaw("meetings/m1")).deleted, false);
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
  it("a meeting already ended keeps its end time and is not logged again", async () => {
    const a = await app();
    as(leader());
    a.forgetBoard(); a.setKnownPolls(await polls()); a.setKnownMeetings(await meetings());
    await a.ensureBoard();
    assert.equal(await a.startMeeting("m1"), true);
    const open = await meetings();                     // laptop B still sees it open
    assert.equal(await a.endMeeting("m1"), true);      // laptop A ends it
    const ended = (await readRaw("meetings/m1")).endedAt;
    const logs = (await meetingLogs()).length;
    a.setKnownMeetings(open);
    assert.equal(await a.endMeeting("m1"), false);
    assert.ok((await readRaw("meetings/m1")).endedAt.isEqual(ended));
    assert.equal((await meetingLogs()).length, logs);
    assert.equal(await a.startMeeting("m1"), false, "an ended meeting is not started again by Start (Resume does that)");
    a.setKnownPolls([]); a.setKnownMeetings([]);
  });
});
