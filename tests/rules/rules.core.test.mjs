// ============================================================================
//  Security-rule tests for motion voting (../../firestore.rules).
//
//  The promises the rules make, since the three shared passwords (Oct 2026):
//    - only the two shared accounts get in at all: ed@ (the ED password,
//      voters) and leadership@ (the Leadership password). An old anonymous
//      session, any other account, or nobody signed in sees nothing.
//    - a voter can cast or change a ballot only while the motion is open, can
//      only add exactly one to a motion's vote count, and cannot set the
//      leadership-only weight override or delete anything.
//    - a ballot has exactly the shape js/db.js castVote writes: stored under
//      its own slug, a real choice, only the expected fields, a device list
//      that only grows, "flagged" matching that list, server timestamps, and
//      a new ballot always comes with the +1 to the motion's vote count.
//    - only leadership manages motions and settings; since the saved-results
//      rules (R1) a motion is deleted only from the Trash and the ballots of a
//      closed motion are locked, for leadership too (rules.results.test.mjs).
//
//  They run against the local Firestore emulator: no real project, no real
//  data, no credentials. Run with:  npm test   (needs Java)
// ============================================================================

import { before, after, beforeEach, describe, it } from "node:test";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import {
  initializeTestEnvironment, assertSucceeds, assertFails,
} from "@firebase/rules-unit-testing";
import {
  doc, collection, getDoc, getDocs, setDoc, updateDoc, deleteDoc,
  runTransaction, writeBatch, serverTimestamp, increment, Timestamp,
} from "firebase/firestore";

let testEnv;

before(async () => {
  testEnv = await initializeTestEnvironment({
    projectId: "ed-motion-voting-test",
    firestore: {
      rules: readFileSync(new URL("../../firestore.rules", import.meta.url), "utf8"),
      // the port in firebase.json (8181), as the emulator reports it
      host: (process.env.FIRESTORE_EMULATOR_HOST || "127.0.0.1:8181").split(":")[0],
      port: Number((process.env.FIRESTORE_EMULATOR_HOST || "127.0.0.1:8181").split(":")[1]),
    },
  });
});
after(async () => { if (testEnv) await testEnv.cleanup(); });
beforeEach(async () => {
  await testEnv.clearFirestore();
  await seed("polls/open", { text: "Motion A", status: "open", voteCount: 2 });
  await seed("polls/closed", { text: "Motion B", status: "closed", voteCount: 5 });
  await seed("polls/open/votes/ashcombe", storedBallot("favour"));
  await seed("polls/closed/votes/ashcombe", storedBallot("against"));
  await seed("config/roster", { groups: {} });
});

// A ballot as js/db.js castVote stores it (after the server fills the times).
function storedBallot(choice, extra = {}) {
  const t = Timestamp.fromMillis(Date.now() - 60000);
  return {
    name: "Ashcombe", slug: "ashcombe", group: "1", weight: 1, isWriteIn: false, choice,
    sessionIds: ["dev-a"], submissionCount: 1, flagged: false, firstAt: t, lastAt: t, ...extra,
  };
}
// What castVote writes for a first ballot (server timestamps, as the app sends them).
function newBallot(slug, choice, extra = {}) {
  return {
    name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice,
    sessionIds: ["dev-x"], submissionCount: 1, flagged: false,
    firstAt: serverTimestamp(), lastAt: serverTimestamp(), ...extra,
  };
}
// A first ballot written the way castVote does it: ballot + voteCount +1 together.
function castNew(db, poll, id, ballot) {
  const b = writeBatch(db);
  b.set(doc(db, `polls/${poll}/votes/${id}`), ballot);
  b.update(doc(db, `polls/${poll}`), { voteCount: increment(1) });
  return b.commit();
}
// The exact castVote transaction (js/db.js), for a real end-to-end vote.
function castVote(db, poll, slug, choice, sessionId) {
  const ref = doc(db, `polls/${poll}/votes/${slug}`), pollRef = doc(db, `polls/${poll}`);
  return runTransaction(db, async (tx) => {
    const snap = await tx.get(ref);
    if (!snap.exists()) {
      tx.set(ref, {
        name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice,
        sessionIds: [sessionId], submissionCount: 1, flagged: false,
        firstAt: serverTimestamp(), lastAt: serverTimestamp(),
      });
      tx.update(pollRef, { voteCount: increment(1) });
    } else {
      const d = snap.data();
      const sessions = d.sessionIds || [];
      const sessionIds = sessions.includes(sessionId) ? sessions : [...sessions, sessionId];
      const changed = d.choice !== choice;
      tx.update(ref, {
        choice, submissionCount: (d.submissionCount || 1) + (changed ? 1 : 0),
        sessionIds, flagged: sessionIds.length > 1, lastAt: serverTimestamp(),
      });
    }
  });
}

// The two accounts by uid (the same as js/config.js and firestore.rules;
// tests/test_accounts.py checks), signed in with a password as a real token is.
const LEADER_UID = "3eigCLaK0RQ5PmVhxfDgI0qoYzQ2";
const ED_UID = "CXyo7yciWpc78J1TQYRzrPpu77C3";
// Any other email on the right account (as after an email change); the rules go by uid.
const OTHER = { ed: "ed@another-address.invalid", leader: "leadership@another-address.invalid" };
const NEW = { ed: "ed@mgh-ed-voting.invalid", leader: "leadership@mgh-ed-voting.invalid" };
const account = (uid, email, provider = "password") =>
  testEnv.authenticatedContext(uid, { email, firebase: { sign_in_provider: provider, identities: {} } }).firestore();
const ed        = () => account(ED_UID, NEW.ed);
const leader    = () => account(LEADER_UID, NEW.leader);
// the shape of a phone still holding a pre-switch anonymous session
const anonUser  = () => testEnv.authenticatedContext("u-anon").firestore();
const stranger  = () => testEnv.authenticatedContext("u-stranger", { email: "someone@example.com" }).firestore();
const signedOut = () => testEnv.unauthenticatedContext().firestore();

async function seed(path, data) {
  await testEnv.withSecurityRulesDisabled(async (ctx) => {
    await setDoc(doc(ctx.firestore(), path), data);
  });
}

describe("who gets in at all", () => {
  for (const [name, who] of [["ED", ed], ["Leadership", leader]]) {
    it(`${name} can read motions, ballots and settings`, async () => {
      await assertSucceeds(getDocs(collection(who(), "polls")));
      await assertSucceeds(getDocs(collection(who(), "polls/open/votes")));
      await assertSucceeds(getDoc(doc(who(), "config/roster")));
    });
  }
  for (const [name, who] of [["an old anonymous session", anonUser], ["another account", stranger], ["nobody signed in", signedOut]]) {
    it(`${name} can read nothing and vote nowhere`, async () => {
      await assertFails(getDoc(doc(who(), "polls/open")));
      await assertFails(getDocs(collection(who(), "polls/open/votes")));
      await assertFails(getDoc(doc(who(), "config/roster")));
      await assertFails(castNew(who(), "open", "someone", newBallot("someone", "favour")));
      await assertFails(updateDoc(doc(who(), "polls/open"), { voteCount: 3 }));
    });
  }
});

// The rules know each account by uid, so any email on the right account works,
// and a stranger's account that takes one of those emails gets nothing.
describe("accounts are known by uid, never by email", () => {
  const canVote = (db) => castNew(db, "open", "someone", newBallot("someone", "favour"));
  for (const [when, emails] of [["other email", OTHER], ["account email", NEW]]) {
    it(`ED with the right uid and the ${when} reads and votes`, async () => {
      await assertSucceeds(getDoc(doc(account(ED_UID, emails.ed), "config/roster")));
      await assertSucceeds(canVote(account(ED_UID, emails.ed)));
    });
    it(`Leadership with the right uid and the ${when} reads the change log`, async () => {
      await assertSucceeds(getDocs(collection(account(LEADER_UID, emails.leader), "log")));
      await assertSucceeds(setDoc(doc(account(LEADER_UID, emails.leader), "polls/new"), { text: "Motion C", status: "draft" }));
    });
    it(`the right ${when} with another uid is refused`, async () => {
      for (const email of [emails.ed, emails.leader]) {
        const db = account("someone-else", email);
        await assertFails(getDoc(doc(db, "config/roster")));
        await assertFails(getDocs(collection(db, "log")));
        await assertFails(canVote(account("someone-else", email)));
      }
    });
  }
  for (const provider of ["anonymous", "custom"]) {
    it(`the right uid signed in by ${provider} (not a password) is refused`, async () => {
      for (const [uid, email] of [[ED_UID, OTHER.ed], [LEADER_UID, OTHER.leader]]) {
        await assertFails(getDoc(doc(account(uid, email, provider), "config/roster")));
      }
      await assertFails(getDocs(collection(account(LEADER_UID, OTHER.leader, provider), "log")));
    });
  }
  // voting-17 (twenty) and voting-20 (forty): the ED password opens forty accounts (js/config.js ED_ACCOUNTS).
  it("each of the forty ED accounts reads and votes; none acts as Leadership", async () => {
    for (let n = 1; n <= 39; n++) {
      const db = account(`ed-pool-${n}`, `ed-${n}@mgh-ed-voting.invalid`);
      await assertSucceeds(getDoc(doc(db, "config/roster")));
      await assertSucceeds(getDocs(collection(db, "polls/open/votes")));
      await assertSucceeds(castNew(db, "open", `someone-${n}`, newBallot(`someone-${n}`, "favour")));
      await assertFails(getDocs(collection(db, "log")));
      await assertFails(setDoc(doc(db, "polls/new"), { text: "Motion C", status: "draft" }));
    }
  });
  it("a uid outside the forty, or a pool uid not signed in by password, is refused", async () => {
    for (const uid of ["ed-pool-0", "ed-pool-40", "ed-pool-", "ED-POOL-1", "ed-pool-01"])
      await assertFails(getDoc(doc(account(uid, "ed-1@mgh-ed-voting.invalid"), "config/roster")));
    await assertFails(getDoc(doc(account("ed-pool-1", "ed-1@mgh-ed-voting.invalid", "anonymous"), "config/roster")));
  });
  it("the ED account cannot act as Leadership, even with Leadership's email", async () => {
    for (const email of [OTHER.leader, NEW.leader]) {
      await assertFails(getDocs(collection(account(ED_UID, email), "log")));
      await assertFails(setDoc(doc(account(ED_UID, email), "polls/new"), { text: "Motion C", status: "draft" }));
    }
  });
});

describe("ED password (voters)", () => {
  it("can cast and change a ballot while the motion is open (the real castVote)", async () => {
    await assertSucceeds(castVote(ed(), "open", "trelawney", "favour", "dev-1"));
    await assertSucceeds(castVote(ed(), "open", "trelawney", "against", "dev-1"));   // changes their mind
    await assertSucceeds(castVote(ed(), "open", "trelawney", "against", "dev-1"));   // re-taps the same
    await assertSucceeds(castVote(ed(), "open", "trelawney", "abstain", "dev-2"));   // from a second device
    const d = (await getDoc(doc(ed(), "polls/open/votes/trelawney"))).data();
    assert.equal(d.choice, "abstain");
    assert.equal(d.submissionCount, 3);
    assert.deepEqual(d.sessionIds, ["dev-1", "dev-2"]);
    assert.equal(d.flagged, true);
    assert.equal((await getDoc(doc(ed(), "polls/open"))).data().voteCount, 3);   // counted once
  });
  it("can change a seeded ballot", async () => {
    await assertSucceeds(castVote(ed(), "open", "ashcombe", "against", "dev-a"));
  });
  it("cannot vote or change a ballot once the motion is closed", async () => {
    await assertFails(castVote(ed(), "closed", "trelawney", "favour", "dev-1"));
    await assertFails(castVote(ed(), "closed", "ashcombe", "favour", "dev-a"));
  });
  it("cannot set the leadership-only weight override", async () => {
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { weightOverride: 5 }));
  });
});

describe("ballot shape (ED password)", () => {
  it("cannot put a second ballot for a name under another id", async () => {
    await assertFails(castNew(ed(), "open", "ashcombe-2", newBallot("ashcombe", "against")));
    await assertFails(castNew(ed(), "open", "someone-else", newBallot("trelawney", "favour")));
  });
  it("cannot cast a choice the app does not use", async () => {
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "yes")));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "toString")));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { choice: "<img src=x onerror=alert(1)>", lastAt: serverTimestamp() }));
  });
  it("cannot add a field, drop one, or use the wrong type", async () => {
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { note: "hi" })));
    const missing = newBallot("trelawney", "favour"); delete missing.weight;
    await assertFails(castNew(ed(), "open", "trelawney", missing));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { submissionCount: "1" })));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { name: 42 })));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { weight: 5 })));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { name: "Someone Else", lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { extra: true, lastAt: serverTimestamp() }));
  });
  it("cannot store a slug that the app could not have made", async () => {
    await assertFails(castNew(ed(), "open", "Bad Slug", newBallot("Bad Slug", "favour")));
  });
  it("cannot claim one device when the list has two (flagged must match)", async () => {
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { sessionIds: ["a", "b"], flagged: false })));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"),
      { sessionIds: ["dev-a", "dev-b"], flagged: false, lastAt: serverTimestamp() }));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { flagged: true })));
  });
  it("cannot shrink or rewrite the device list, or clear a flag", async () => {
    await seed("polls/open/votes/ashcombe", storedBallot("favour", { sessionIds: ["dev-a", "dev-b"], flagged: true, submissionCount: 2 }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"),
      { sessionIds: ["dev-a"], flagged: false, lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"),
      { sessionIds: ["dev-a", "dev-c"], lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"),
      { sessionIds: ["dev-a", "dev-b", "dev-c", "dev-d"], lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"),
      { sessionIds: ["dev-a", "dev-b", "dev-a"], lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { flagged: false, lastAt: serverTimestamp() }));
    // the real app adding a third device still works
    await assertSucceeds(castVote(ed(), "open", "ashcombe", "favour", "dev-c"));
  });
  it("cannot fake the submission count or the times", async () => {
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { submissionCount: 9, lastAt: serverTimestamp() }));
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { choice: "against", lastAt: serverTimestamp() }));   // a change must count
    await assertFails(updateDoc(doc(ed(), "polls/open/votes/ashcombe"), { lastAt: Timestamp.fromMillis(0) }));
    await assertFails(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour", { firstAt: Timestamp.fromMillis(0) })));
  });
  it("cannot land a new ballot without adding one to the vote count", async () => {
    await assertFails(setDoc(doc(ed(), "polls/open/votes/trelawney"), newBallot("trelawney", "favour")));
    await assertSucceeds(castNew(ed(), "open", "trelawney", newBallot("trelawney", "favour")));
  });
});

describe("ED password (voters), motions and settings", () => {
  it("can add exactly one to an open motion's vote count, and nothing else", async () => {
    await assertSucceeds(updateDoc(doc(ed(), "polls/open"), { voteCount: 3 }));
    await assertFails(updateDoc(doc(ed(), "polls/open"), { voteCount: 5 }));
    await assertFails(updateDoc(doc(ed(), "polls/open"), { status: "closed" }));
    await assertFails(updateDoc(doc(ed(), "polls/closed"), { voteCount: 6 }));
  });
  it("cannot create, delete or manage motions, ballots or settings", async () => {
    await assertFails(setDoc(doc(ed(), "polls/new"), { text: "x", status: "open" }));
    await assertFails(deleteDoc(doc(ed(), "polls/open")));
    await assertFails(deleteDoc(doc(ed(), "polls/open/votes/ashcombe")));
    await assertFails(setDoc(doc(ed(), "config/roster"), { groups: { x: "y" } }));
  });
});

describe("Leadership password", () => {
  it("manages motions and settings", async () => {
    await assertSucceeds(setDoc(doc(leader(), "polls/new"), { text: "Motion C", status: "draft" }));
    await assertSucceeds(updateDoc(doc(leader(), "polls/open"), { status: "closed" }));
    await assertSucceeds(setDoc(doc(leader(), "config/roster"), { groups: { ashcombe: "2" } }, { merge: true }));
    await assertFails(deleteDoc(doc(leader(), "polls/new")));            // not in the Trash
    await assertSucceeds(updateDoc(doc(leader(), "polls/new"), { deleted: true }));
    await assertSucceeds(deleteDoc(doc(leader(), "polls/new")));         // from the Trash
  });
  it("can adjust and remove ballots while open, never after closing", async () => {
    await assertSucceeds(updateDoc(doc(leader(), "polls/open/votes/ashcombe"), { weightOverride: 2 }));
    await assertSucceeds(deleteDoc(doc(leader(), "polls/open/votes/ashcombe")));
    await assertFails(updateDoc(doc(leader(), "polls/closed/votes/ashcombe"), { weightOverride: 2 }));
    await assertFails(deleteDoc(doc(leader(), "polls/closed/votes/ashcombe")));
  });
  it("removes an open motion's ballot with a 'remove-vote' change-log entry in the same write (voting-21)", async () => {
    // As clearVote does it: the ballot, the vote count and the log entry together.
    const L = leader();
    const b = writeBatch(L);
    b.delete(doc(L, "polls/open/votes/ashcombe"));
    b.update(doc(L, "polls/open"), { voteCount: 1 });
    b.set(doc(collection(L, "log")), { at: serverTimestamp(), action: "remove-vote", pollId: "open",
      text: "Removed the vote of Ashcombe", before: { name: "Ashcombe", choice: "favour" } });
    await assertSucceeds(b.commit());
    // a voter still cannot remove anything, log entry or not
    await seed("polls/open/votes/ashcombe", storedBallot("favour"));
    const E = ed();
    const v = writeBatch(E);
    v.delete(doc(E, "polls/open/votes/ashcombe"));
    v.set(doc(collection(E, "log")), { at: serverTimestamp(), action: "remove-vote", pollId: "open" });
    await assertFails(v.commit());
  });
});

// ---- R3: the voting rules (config/settings) ----------------------------------
describe("settings (R3)", () => {
  const good = (extra = {}) => ({ v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority",
    tieRule: "tie", checkIn: true, retentionYears: 7, updatedAt: serverTimestamp(), ...extra });
  it("leadership saves valid settings; a voter cannot", async () => {
    await assertSucceeds(setDoc(doc(leader(), "config/settings"), good()));
    await assertSucceeds(setDoc(doc(leader(), "config/settings"), good({ weights: { "1": 1, "2": 0.75, courtesy: 0.05 }, quorumPercent: 66, threshold: "twoThirds", tieRule: "fails", retentionYears: 10 })));
    await assertFails(setDoc(doc(ed(), "config/settings"), good()));
  });
  it("refuses weights above 1, negative or text", async () => {
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ weights: { "1": 2, "2": 0.5, courtesy: 0 } })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ weights: { "1": 1, "2": -0.5, courtesy: 0 } })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ weights: { "1": "1", "2": 0.5, courtesy: 0 } })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ weights: { "1": 1, "2": 0.5 } })));
  });
  it("refuses quorum 0, 101 or 50.5", async () => {
    for (const q of [0, 101, 50.5]) await assertFails(setDoc(doc(leader(), "config/settings"), good({ quorumPercent: q })));
  });
  it("refuses keeping the change history under 7 years, or over 50", async () => {
    for (const y of [1, 6, 51, 7.5]) await assertFails(setDoc(doc(leader(), "config/settings"), good({ retentionYears: y })));
  });
  it("refuses unknown keys (proxies included), unknown rules and the laptop's own time", async () => {
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ proxies: { allowed: true } })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ threshold: "unanimous" })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ tieRule: "coin" })));
    await assertFails(setDoc(doc(leader(), "config/settings"), good({ updatedAt: Timestamp.now() })));
  });
  it("other config documents are unchanged: leadership writes, everyone signed in reads", async () => {
    await assertSucceeds(setDoc(doc(leader(), "config/roster"), { writeins: { zed: { name: "Zed", status: "dismissed" } } }, { merge: true }));
    await assertSucceeds(getDoc(doc(ed(), "config/roster")));
  });
});
