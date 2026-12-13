// ============================================================================
//  Attendance (R7): check-in only while the meeting is open, under its own
//  name, in the room or remote, the server's time, no extra fields. Leadership
//  adds and removes. (No proxies: Alvin's decision, Oct 2026.)
// ============================================================================
import { before, after, beforeEach, describe, it } from "node:test";
import assert from "node:assert/strict";
import { assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDocs, collection, setDoc, deleteDoc, updateDoc, serverTimestamp, Timestamp } from "firebase/firestore";
import { setUp, tearDown, testEnv, ed, leader, seed, readRaw, app, as } from "./helpers.mjs";

before(setUp);
after(tearDown);
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("meetings/open", { title: "Open meeting", date: "2026-11-20", status: "open" });
  await seed("meetings/planned", { title: "Planned", date: "2026-12-01", status: "planned" });
});
const ci = (slug, extra = {}) => ({ name: "Pat Example", slug, mode: "room", sessionId: "dev-1", at: serverTimestamp(), ...extra });

describe("check-in (ED)", () => {
  it("the real checkIn passes while the meeting is open, and can change mode", async () => {
    const a = await app();
    as(ed());
    await assertSucceeds(a.checkIn("open", { name: "Pat Example", slug: "pat-example" }, "room", "dev-1"));
    await assertSucceeds(a.checkIn("open", { name: "Pat Example", slug: "pat-example" }, "remote", "dev-1"));
    assert.equal((await readRaw("meetings/open/attendance/pat-example")).mode, "remote");
  });
  it("refused when the meeting is not open", async () => {
    await assertFails(setDoc(doc(ed(), "meetings/planned/attendance/pat-example"), ci("pat-example")));
  });
  it("the real checkIn (a transaction since voting-21) is refused when the meeting is not open", async () => {
    const a = await app();
    as(ed());
    await assertFails(a.checkIn("planned", { name: "Pat Example", slug: "pat-example" }, "room", "dev-1"));
    assert.equal(await readRaw("meetings/planned/attendance/pat-example"), null);
  });
  it("the real checkIn replaces a record Admin added", async () => {
    await seed("meetings/open/attendance/pat-example", { name: "Pat Example", slug: "pat-example", mode: "room", by: "leadership", at: Timestamp.now() });
    const a = await app();
    as(ed());
    await assertSucceeds(a.checkIn("open", { name: "Pat Example", slug: "pat-example" }, "remote", "dev-1"));
    const r = await readRaw("meetings/open/attendance/pat-example");
    assert.equal(r.mode, "remote");
    assert.equal(r.by, undefined);
  });
  it("refused under another name, with a wrong mode, the phone's own time, or extra fields", async () => {
    await assertFails(setDoc(doc(ed(), "meetings/open/attendance/someone-else"), ci("pat-example")));
    await assertFails(setDoc(doc(ed(), "meetings/open/attendance/pat-example"), ci("pat-example", { mode: "here" })));
    await assertFails(setDoc(doc(ed(), "meetings/open/attendance/pat-example"), ci("pat-example", { at: Timestamp.now() })));
    await assertFails(setDoc(doc(ed(), "meetings/open/attendance/pat-example"), ci("pat-example", { note: "hi" })));
    await assertFails(setDoc(doc(ed(), "meetings/open/attendance/Bad Slug"), ci("Bad Slug")));
  });
  it("a voter cannot delete a check-in; leadership can add and remove", async () => {
    await seed("meetings/open/attendance/pat-example", { name: "Pat Example", slug: "pat-example", mode: "room", sessionId: "d", at: Timestamp.now() });
    await assertFails(deleteDoc(doc(ed(), "meetings/open/attendance/pat-example")));
    const a = await app();
    as(leader());
    await assertSucceeds(a.addAttendance("planned", { name: "Sam Sample", slug: "sam-sample" }, "room", "Present, did not use a phone"));
    await assertSucceeds(a.removeAttendance("open", "pat-example", "Pat Example"));
    const logs = (await getDocs(collection(leader(), "log"))).docs.map((d) => d.data().action);
    assert.deepEqual(logs.sort(), ["attendance", "attendance"]);
  });
  it("there is no proxies collection to write", async () => {
    await assertFails(setDoc(doc(leader(), "meetings/open/proxies/sam-sample"), { holder: "pat-example" }));
  });
  it("a motion without a meeting behaves exactly as before", async () => {
    await seed("polls/p1", { text: "x", status: "open", voteCount: 0 });
    const a = await app();
    as(ed());
    await assertSucceeds(a.castVote({ pollId: "p1", name: "Zed", slug: "zed", group: "1", weight: 1, isWriteIn: false, choice: "favour", sessionId: "d" }));
  });
});
