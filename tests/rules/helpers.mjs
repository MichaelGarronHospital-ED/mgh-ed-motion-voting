// Shared set-up for the rules tests: the emulator, the two shared accounts,
// seeding, and the page code itself (js/db.js), run against the emulator.
import { readFileSync } from "node:fs";
import { initializeTestEnvironment } from "@firebase/rules-unit-testing";
import { doc, collection, setDoc, writeBatch, deleteField, Timestamp, serverTimestamp } from "firebase/firestore";

import * as ROSTER from "../../js/roster.js";

// A person from the shipped roster (js/roster.js), for a case where the page
// code must know the category. Names are read, never typed into a test file
// (the repo is public; tests/test_public_surface.py checks). Elsewhere use
// made-up names: the rules never look at the roster.
export function rosterPerson(group, i) {
  const name = ROSTER[group][i];
  return { name, slug: ROSTER.slugify(name) };
}

export let testEnv;
export async function setUp() {
  testEnv = await initializeTestEnvironment({
    projectId: "ed-motion-voting-test",
    firestore: {
      rules: readFileSync(new URL("../../firestore.rules", import.meta.url), "utf8"),
      // the port in firebase.json (8181), as the emulator reports it
      host: (process.env.FIRESTORE_EMULATOR_HOST || "127.0.0.1:8181").split(":")[0],
      port: Number((process.env.FIRESTORE_EMULATOR_HOST || "127.0.0.1:8181").split(":")[1]),
    },
  });
  return testEnv;
}
export async function tearDown() { if (testEnv) await testEnv.cleanup(); }

// The two accounts, by uid (the same as LEADER_UID and ED_UID in js/config.js
// and firestore.rules; tests/test_accounts.py checks). A real sign-in token
// carries the email too and the provider "password".
export const LEADER_UID = "3eigCLaK0RQ5PmVhxfDgI0qoYzQ2";
export const ED_UID = "CXyo7yciWpc78J1TQYRzrPpu77C3";
export const account = (uid, email, provider = "password") =>
  testEnv.authenticatedContext(uid, { email, firebase: { sign_in_provider: provider, identities: {} } }).firestore();
export const ed = () => account(ED_UID, "ed@mgh-ed-voting.invalid");
export const leader = () => account(LEADER_UID, "leadership@mgh-ed-voting.invalid");
export const anonUser = () => testEnv.authenticatedContext("u-anon").firestore();
export const stranger = () => testEnv.authenticatedContext("u-stranger", { email: "someone@example.com" }).firestore();
export const signedOut = () => testEnv.unauthenticatedContext().firestore();

export async function seed(path, data) {
  await testEnv.withSecurityRulesDisabled(async (ctx) => { await setDoc(doc(ctx.firestore(), path), data); });
}
export async function readRaw(path) {
  let out;
  await testEnv.withSecurityRulesDisabled(async (ctx) => {
    const { getDoc } = await import("firebase/firestore");
    const s = await getDoc(doc(ctx.firestore(), path));
    out = s.exists() ? s.data() : null;
  });
  return out;
}
export const past = (ms = 60000) => Timestamp.fromMillis(Date.now() - ms);

// A ballot as js/db.js castVote stores it (after the server fills the times).
export function storedBallot(choice, extra = {}) {
  const t = past();
  return {
    name: "Ashcombe", slug: "ashcombe", group: "1", weight: 1, isWriteIn: false, choice,
    sessionIds: ["dev-a"], submissionCount: 1, flagged: false, firstAt: t, lastAt: t, ...extra,
  };
}
export function ballotFor(slug, choice, extra = {}) {
  const t = past();
  return {
    name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice,
    sessionIds: ["dev-" + slug], submissionCount: 1, flagged: false, firstAt: t, lastAt: t, ...extra,
  };
}
// What castVote writes for a first ballot (server timestamps, as the app sends them).
export function newBallot(slug, choice, extra = {}) {
  return {
    name: slug, slug, group: "1", weight: 1, isWriteIn: false, choice,
    sessionIds: ["dev-x"], submissionCount: 1, flagged: false,
    firstAt: serverTimestamp(), lastAt: serverTimestamp(), ...extra,
  };
}

// The page code. `as(db)` picks the sign-in it runs with.
let appMod = null;
export async function app() {
  if (!appMod) appMod = await import("../../js/db.js");
  return appMod;
}
export function as(db) { globalThis.__appDb = db; return db; }

// ---- saved results: shared by rules.results and rules.frozen ----
// Close a motion and save its result with the REAL page code (closeMotion,
// then saveResult), as the console does. `openedAt` is the opening it closes.
export async function closeAndSave(id, openedAt) {
  const a = await app();
  as(leader());
  const votes = await a.getVotesFromServer(id);
  await a.closeMotion(id, { openedAt, votes });
  return a.saveResult(id);
}
// A well-formed saved result, as saveResult writes it.
export const resultObj = (extra = {}) => ({
  v: 1, kind: "motion", outcome: "pass", weight: { favour: 1, against: 0.5, abstain: 0 },
  count: { favour: 1, against: 1, abstain: 0 }, totalVotes: 2, quorumCount: 2, quorumNeeded: 24, eligible: 48,
  rule: { v: 1, weights: { "1": 1, "2": 0.5, courtesy: 0 }, quorumPercent: 50, threshold: "majority", tieRule: "tie" },
  closedAt: null, savedAt: serverTimestamp(), savedBy: "close", ...extra,
});
// A hand-made re-open of a saved motion: a change-log entry (logData; none if
// null) and the motion update in one batch. By default the update is exactly
// what reopenMotion sends. `edit(update)` may add, drop or change one field
// before the commit, so a test can break one thing at a time.
export async function reopenWrites(L, logData, priorOverride, edit, id = "m1") {
  const cur = await readRaw(`polls/${id}`);
  const b = writeBatch(L);
  const logRef = doc(collection(L, "log"));
  if (logData) b.set(logRef, { at: serverTimestamp(), ...logData });
  const upd = { status: "open", openedAt: serverTimestamp(), result: deleteField(), lockedGroups: deleteField(),
    priorResults: priorOverride || [...(cur.priorResults || []), cur.result], reopenCount: 1, lastLog: logRef.id };
  if (edit) edit(upd, cur);
  b.update(doc(L, `polls/${id}`), upd);
  return b.commit();
}
