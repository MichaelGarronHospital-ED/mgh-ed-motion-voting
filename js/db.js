// ============================================================================
//  DATA LAYER: Firebase Firestore (real-time). Counting lives in count.js.
// ============================================================================
import { initializeApp } from "https://www.gstatic.com/firebasejs/12.19.0/firebase-app.js";
import {
  getFirestore, collection, doc, setDoc, updateDoc, deleteDoc,
  onSnapshot, query, orderBy, limit, runTransaction, serverTimestamp, getDocs, increment,
  writeBatch, deleteField, getDocFromServer, getDocsFromServer, FieldPath, where, getDoc, startAfter,
  waitForPendingWrites,
} from "https://www.gstatic.com/firebasejs/12.19.0/firebase-firestore.js";
import {
  initializeAuth, indexedDBLocalPersistence, browserLocalPersistence, browserSessionPersistence,
  signInWithEmailAndPassword, onAuthStateChanged, signOut,
} from "https://www.gstatic.com/firebasejs/12.19.0/firebase-auth.js";
import { firebaseConfig, LEADER_EMAIL_NEW, LEADER_UID, ED_ACCOUNTS, ED_UIDS, RULES_NEEDED } from "./config.js?v=voting-24";
import { ROSTER, ROSTER_BY_SLUG, WEIGHTS, slugify, legacySlug, personSlug, nameProblem } from "./roster.js?v=voting-24";
import {
  tallyVotes, computeResult, ruleFor, ruleFromSettings, copyRule, weightIn, quorumNeededFor, sameTime, tsMillis, localDate,
  settingsChanges, cleanRoster, tidyPersonName, nameKey, likelyPeople, runoffPick,
} from "./count.js?v=voting-24";
import { buildBoard, buildHistory, boardPatch, sameBoard } from "./board.js?v=voting-24";
import { agendaOrder, agendaNumbers, draftsToMove, agendaEnd, groupIds, numbersToSave } from "./count.js?v=voting-24";

const app = initializeApp(firebaseConfig);
const db = getFirestore(app);
// Sign-in starts without Google's popup helper (voting-23, G82). Firebase's getAuth adds
// it, and on iPhones and in Safari Firebase then loads it (apis.google.com and a
// frame) before saying whether anyone is signed in: a network that blocks or
// hangs that host held the page on "Checking sign-in...". These pages sign in
// only with a password and never use it. The storage list is the one getAuth
// uses, so a phone signed in before stays signed in. The pages' CSP no longer
// lets the helper load.
const auth = initializeAuth(app, { persistence: [indexedDBLocalPersistence, browserLocalPersistence, browserSessionPersistence] });

// ---- auth ------------------------------------------------------------------
// Two shared accounts, one per password (config.js): ED for voters (the ED
// password) and LEADER for the Admin console (the Admin password). Who is signed
// in is decided by the account's uid, never its email (an email can change, so a
// page and the server could disagree; a uid cannot). The rules accept only these
// two, so the password is enforced by the server, not just by the screen. Firebase keeps the sign-in on the device, so a phone that has
// entered the ED password once goes straight to the ballot afterwards.
//
// Firebase keeps ONE sign-in per browser for the whole site, shared by every tab.
// An Admin session therefore also counts as a member on the voter page (a
// chair voting on the console laptop must not be signed out of the console).
export function watchAuth(cb) { return onAuthStateChanged(auth, cb); }
export const isLeader = (u) => !!u && !u.isAnonymous && u.uid === LEADER_UID;
export const isMember = (u) => !!u && !u.isAnonymous && (ED_UIDS.includes(u.uid) || u.uid === LEADER_UID);
// Calls cb(user) whenever the member state changes: the user when signed in as
// ED or Admin, null otherwise (signed out, or an old anonymous session).
// "Not a member" is passed on once, not again for each non-member change (a
// sign-in that reaches some other account and is signed out again must not
// redraw the password screen and lose its message).
export function watchMember(cb) {
  let last;
  return onAuthStateChanged(auth, (u) => {
    const m = isMember(u) ? u : null;
    if (m === null && last === null) return;
    last = m; cb(m);
  });
}

// Signing in, with the accounts' .invalid emails (the only ones since step 10). Only the
// account's own uid is accepted; anything else is signed out again and counts
// as a wrong password.
const ACCOUNTS = {
  leader: { uid: LEADER_UID, email: LEADER_EMAIL_NEW },
};
const refused = () => Object.assign(new Error("Incorrect password."), { code: "auth/invalid-credential" });
async function signInAs(a, password) {
  const cred = await signInWithEmailAndPassword(auth, a.email, password);
  if (cred && cred.user && cred.user.uid === a.uid) return cred;
  await signOut(auth);                  // some other account under that email: never ours
  throw refused();
}
// The ED password: this device's own one of the forty ED accounts (config.js
// ED_ACCOUNTS), picked at random once and kept. If Google has paused it
// (auth/too-many-requests: someone's wrong passwords) or it is switched off, up to
// two others, picked at random, are tried with the same password; one that works
// becomes this device's account. A device remembers for 12 minutes which accounts
// answered "paused" and skips them (each extra try can make a pause longer; 12 is
// longer than signin-guard.js's 5-minute wait, so the memory outlasts the wait,
// voting-23), and when every account it tried was paused its next try starts on
// another one. A
// wrong password is answered by the first account that is not paused, so it is
// still reported as wrong, and the next try goes to another account picked at
// random (review 2026-12-12): one person's wrong tries are shared out over the
// forty rather than all landing on one, and an account that somehow lost the ED
// password costs one try, not every try. The error says which account answered
// (edAccount), so signin-guard.js lets the same password go once to the next
// account instead of calling it refused. A lost answer (no connection, or no
// answer in time) also moves the device to another account (voting-23): Google
// may have counted it, so an old saved password on a bad signal is spread out
// instead of piling onto one account.
const SLOT_KEY = "mv_ed_slot", PAUSED_KEY = "mv_ed_paused", PAUSED_MS = 12 * 60 * 1000;
export function edSlot() {
  let k = NaN;
  try { k = Number.parseInt(localStorage.getItem(SLOT_KEY), 10); } catch (e) { /* private mode */ }
  if (Number.isInteger(k) && k >= 0 && k < ED_ACCOUNTS.length) return k;
  k = Math.floor(Math.random() * ED_ACCOUNTS.length);
  setSlot(k);
  return k;
}
function setSlot(k) { try { localStorage.setItem(SLOT_KEY, String(k)); } catch (e) { /* private mode: a new pick each time */ } }
// account index -> until when this device leaves it alone. A browser that
// refuses storage keeps it for as long as the page is open (pausedMem).
let pausedMem = {};
function pausedAccounts(now) {
  let m = pausedMem;
  try { m = JSON.parse(localStorage.getItem(PAUSED_KEY) || "{}") || {}; } catch (e) { /* private mode or junk */ }
  const out = {};
  for (const [k, t] of Object.entries(m)) { const u = Number(t); if (u > now && u - now <= PAUSED_MS) out[k] = u; }
  return out;
}
function savePaused(m) { pausedMem = { ...m }; try { localStorage.setItem(PAUSED_KEY, JSON.stringify(m)); } catch (e) { /* private mode */ } }
function shuffled(a) {
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}
const ED_TRIES = 3;
// (user-not-found is an account missing, not a wrong password; with Firebase's
// email-enumeration protection it is never sent: a missing account reads as wrong)
const accountTrouble = (c) => c.includes("too-many-requests") || c.includes("user-disabled") || c.includes("user-not-found");
export async function voterSignIn(password) {
  const n = ED_ACCOUNTS.length, paused = pausedAccounts(Date.now()), first = edSlot();
  const others = shuffled([...Array(n).keys()].filter((k) => k !== first && !paused[k]));
  const order = (paused[first] ? others : [first, ...others]).slice(0, ED_TRIES);
  if (!order.length) order.push(first);          // all known paused: ask once, Google answers
  let last, pause = null;
  for (const k of order) {
    try {
      const cred = await signInAs(ED_ACCOUNTS[k], password);
      if (k !== first) setSlot(k);
      return cred;
    } catch (e) {
      last = e;
      if (e && typeof e === "object") e.edAccount = k;
      const c = String((e && e.code) || "");
      if (accountTrouble(c)) {
        if (c.includes("too-many-requests")) pause = pause || e;
        paused[k] = Date.now() + PAUSED_MS; savePaused(paused); continue;
      }
      if (isWrongPassword(e) || c.includes("network-request-failed") || c.includes("timeout")) {   // the next try goes to another account
        const next = shuffled([...Array(n).keys()].filter((j) => j !== k && !paused[j]))[0];
        if (next !== undefined) setSlot(next);
      }
      throw e;
    }
  }
  // none worked: if any was paused, say so (the wait is what helps), not the last
  // answer, and start the next try on an account not known to be paused (if every
  // one is, on one not just tried), never on the paused one again.
  if (pause) {
    const free = shuffled([...Array(n).keys()].filter((j) => !paused[j]))[0];
    const next = free !== undefined ? free : shuffled([...Array(n).keys()].filter((j) => !order.includes(j)))[0];
    if (next !== undefined) setSlot(next);
  }
  throw pause || last;
}
// The database refused this device's ED sign-in (voting-21): rules that do not list
// its account (put back older than the page) would refuse it after every correct
// password. Move to ed@, the one account every rules version lists; a device
// already on ed@ goes to another at random. Counts the refusals in this tab, so
// the page can say "needs an update" from the second one on; edAccepted() clears
// it once the database answers.
const REFUSED_KEY = "mv_ed_refused";
export function edRefusals() {
  try { return Number.parseInt(sessionStorage.getItem(REFUSED_KEY), 10) || 0; } catch (e) { return 0; }
}
export function edAccepted() { try { sessionStorage.removeItem(REFUSED_KEY); } catch (e) { /* private mode */ } }
export function leaveRefusedAccount() {
  const k = edSlot();
  if (k !== 0) setSlot(0);
  else {
    const paused = pausedAccounts(Date.now());
    const others = [...Array(ED_ACCOUNTS.length).keys()].filter((j) => j !== 0 && !paused[j]);
    if (others.length) setSlot(shuffled(others)[0]);
  }
  const n = edRefusals() + 1;
  try { sessionStorage.setItem(REFUSED_KEY, String(n)); } catch (e) { /* private mode */ }
  return n;
}
export function leaderSignIn(password) { return signInAs(ACCOUNTS.leader, password); }
export function leaderSignOut() { return signOut(auth); }
// Was this a wrong password (as opposed to no connection, or throttling)?
export function isWrongPassword(e) {
  const c = (e && e.code) || "";
  return c.includes("wrong-password") || c.includes("invalid-credential") || c.includes("invalid-login");
}
// What to tell someone whose sign-in failed (voting-16). A wrong password gets
// `wrong` (each page words it its own way); anything else says what went wrong
// and what to do, and ends with Firebase's error code, so a screenshot from a
// phone says exactly which failure it was. Plain text: the caller escapes it.
export function signInErrorText(e, wrong) {
  if (isWrongPassword(e)) return wrong;
  const c = String((e && e.code) || "");
  const code = c ? ` (${c})` : "";
  // voting-17: three ED accounts answered "paused" (or the Admin account did), and every
  // extra try can make a pause longer; signin-guard.js holds this device back 5 minutes.
  if (c.includes("too-many-requests"))
    return "Sign-in is paused after too many wrong passwords. Every extra try can make the pause longer, so this device waits 5 minutes. Then type the password once, by hand. At a meeting, tell the chair." + code;
  if (c.includes("network-request-failed") || c.includes("timeout"))
    return "Couldn't reach the sign-in service. Check your signal or Wi-Fi. If it keeps happening, open the link in Safari or Chrome, and turn off content blockers and iCloud Private Relay." + code;
  if (c.includes("user-disabled"))
    return "This sign-in is switched off. Ask ED leadership." + code;
  if (c.includes("web-storage-unsupported") || c.includes("operation-not-supported"))
    return "This browser won't keep the sign-in. Open the link in Safari or Chrome, not inside another app or a private window." + code;
  return "Couldn't sign in. Try again in a minute; if it still fails, send ED leadership a screenshot of this message." + code;
}

// References are made when used (not once at load), so the rules tests can
// run this file against the emulator with a different sign-in per test.
const pollsCol = () => collection(db, "polls");
const pollRef = (id) => doc(db, "polls", id);
const votesCol = (id) => collection(db, "polls", id, "votes");
const logCol = () => collection(db, "log");
const rosterRef = () => doc(db, "config", "roster");
const liveRef = () => doc(db, "config", "live");
const historyRef = () => doc(db, "config", "history");
const meetingsCol = () => collection(db, "meetings");
const meetingRef = (id) => doc(db, "meetings", id);

// ---- errors ------------------------------------------------------------------
// Every Firestore error is one of: "refused" (the rules said no, or the sign-in
// is gone), "offline" (no connection, or no answer in time), or "other".
export function classify(e) {
  const c = String((e && e.code) || "").replace(/^firestore\//, "");
  if (c === "permission-denied" || c === "unauthenticated") return "refused";
  if (c === "unavailable" || c === "deadline-exceeded" || c === "timeout") return "offline";
  return "other";
}
// The database's free daily limit is used up (voting-21). classify() calls it
// "other"; callers check this first, because it will not come back for hours.
export const isLimit = (e) => /resource-exhausted/.test(String(e && e.code));
// The database gave up on a write because many others hit the same record at
// once (voting-21): "aborted" or "failed-precondition" from Firebase after its
// own retries. classify() calls it "other"; it is not "no connection", and
// trying again in a few seconds works. An error this page made itself (with a
// `why`, such as Close's "already closed") keeps its own meaning, and
// "resource-exhausted" is the daily limit (isLimit), checked first.
export const isBusy = (e) => !!e && !e.why
  && /^(firestore\/)?(aborted|failed-precondition)$/.test(String(e.code || ""));
export const LIMIT_MSG ="The voting database has reached its free daily limit (it resets at 3 am). Nothing was saved. Finish this vote on paper or by show of hands.";
// "No connection" for a minute while the site itself answers (util.js siteAnswers).
export const DB_SILENT_MSG = "The internet works but the voting database is not answering. If this lasts, its daily limit may be used up: tell the chair (the meeting finishes on paper).";
// Reject with code "timeout" if p takes longer than ms.
export function withTimeout(p, ms) {
  let t;
  const timer = new Promise((_, rej) => { t = setTimeout(() => { const e = new Error("timeout"); e.code = "timeout"; rej(e); }, ms); });
  return Promise.race([p, timer]).finally(() => clearTimeout(t));
}
// Every transaction checks the sign-in first (voting-21). A phone or laptop
// waking after its hourly sign-in token ran out, before its Wi-Fi is back,
// could start a transaction that Firebase (SDK 12.19.0) then never finishes:
// the vote, or the chair's Close, just waited. The token is refreshed here
// first; a fresh one lasts about an hour, so that cannot start. If it cannot
// be refreshed within 8 s, nothing is sent and the action fails as "no
// connection", which is then true. A transaction is never queued.
async function runTx(fn) {
  const u = auth.currentUser;
  if (u && typeof u.getIdToken === "function") {
    try { await withTimeout(u.getIdToken(), 8000); }
    catch (e) { throw Object.assign(new Error("No connection: the sign-in could not be refreshed."), { code: "unavailable", cause: e }); }
  }
  return runTransaction(db, fn);
}
// Every write this page has queued so far has reached the server (voting-23,
// G56): true, or false after ms (none: no limit) or on an error. Batches and
// plain writes made with no connection wait in this tab's memory and are lost
// if it closes; Log out waits on this, bounded, then asks.
export async function writesSettled(ms) {
  let t = null;
  try {
    const done = waitForPendingWrites(db).then(() => true);
    if (ms === undefined) return await done;
    return await Promise.race([done, new Promise((r) => { t = setTimeout(() => r(false), Math.max(0, ms)); })]);
  } catch (e) { return false; } finally { clearTimeout(t); }
}
export const DB_UPDATE_MSG = "This page needs a database update that has not been published yet. Some phones may not be able to vote; Open and Close do not work.";
const notFound =(what) => Object.assign(new Error(what + " not found"), { code: "not-found" });
// A change this console stopped itself, because the server holds something it
// had not seen yet (voting-22): "other-open" (another laptop has a motion
// open), "changed" (this motion changed meanwhile), "settings-moved".
const refusedWhy = (why) => Object.assign(new Error(why), { code: "failed-precondition", why, notBoard: true });
// Are the live rules older than this page? Asked on load and after a refusal.
// The change log is readable by Admin from the step-1 rules on, and since
// voting-21 the rules answer rulesVersion/N for N up to their own number
// (config.js RULES_NEEDED), so rules not yet published, or rolled back, refuse
// one or the other. The second matters because rules that shut out ED accounts
// can still let Admin read everything. Two reads; offline is not a "yes".
export async function rulesNeedUpdate() {
  try {
    await Promise.all([getDocs(query(logCol(), limit(1))),
      getDocFromServer(doc(db, "rulesVersion", String(RULES_NEEDED)))]);
    return false;
  } catch (e) { return classify(e) === "refused"; }
}

// ---- session id (per browser): used to flag the same name voting from two
//      different devices, which is the strongest "duplicate person" signal.
//      Kept in localStorage; a browser that refuses it may still keep
//      sessionStorage (this tab, across reloads). A browser that keeps nothing
//      gets an id for this page's life only, starting "m-", so the console can
//      say why one phone looks like a new device after each reload (F9). ---
const SESSION_KEY = "ed_session_id";
let memorySessionId = null;     // storage refused: one id for this page's life
function storedSessionId() {
  for (const store of ["localStorage", "sessionStorage"]) {
    try { const id = globalThis[store].getItem(SESSION_KEY); if (id) return id; } catch (e) { /* refused */ }
  }
  return memorySessionId;
}
function keepSessionId(id) {
  for (const store of ["localStorage", "sessionStorage"]) {
    try { globalThis[store].setItem(SESSION_KEY, id); if (globalThis[store].getItem(SESSION_KEY) === id) return true; }
    catch (e) { /* refused: try the next */ }
  }
  return false;
}
export function getSessionId() {
  let id = storedSessionId();
  if (!id) {
    id = (crypto.randomUUID && crypto.randomUUID()) ||
      "s-" + Math.abs(Array.from(Date.now() + ":" + Math.random() + ":" + navigator.userAgent)
        .reduce((a, c) => (a * 31 + c.charCodeAt(0)) | 0, 7));
    if (!keepSessionId(id)) id = "m-" + id;   // well under the rules' 100 characters
    memorySessionId = id;
  }
  return id;
}

// ---- the console's load gate ---------------------------------------------------
// Nothing that writes a permanent value (a saved result, catch-up) runs until
// the console has real server data for everything a count depends on. Each
// source is marked ready by its first snapshot that came from the server (not
// the local cache); a missing document counts once the server says it is missing.
const gate = { need: new Set(), ready: new Set(), waiters: [] };
export function gateNeed(name) { gate.need.add(name); }
function markReady(name) {
  if (gate.ready.has(name)) return;
  gate.ready.add(name);
  if (gateIsOpen()) { const w = gate.waiters; gate.waiters = []; w.forEach((f) => f()); }
}
export function gateIsOpen() { return gate.need.size > 0 && [...gate.need].every((n) => gate.ready.has(n)); }
export function gateMissing() { return [...gate.need].filter((n) => !gate.ready.has(n)); }
export function whenReady() { return gateIsOpen() ? Promise.resolve() : new Promise((r) => gate.waiters.push(r)); }
function gated(name, snap) { if (snap && snap.metadata && !snap.metadata.fromCache) markReady(name); }
// Every console change waits for the gate too (voting-22): before the motions
// and meetings have arrived, a change would rebuild the voters' board and past
// results from empty lists, or delete a meeting without its motions. Only a
// page that declared a gate (the console) is held; the voter page, the
// projector and the rules tests never declare one.
export function assertLoaded() {
  if (gate.need.size > 0 && !gateIsOpen()) {
    throw Object.assign(new Error("the console is still loading"), { code: "failed-precondition", why: "loading" });
  }
}

// ---- live subscriptions ----------------------------------------------------
// opts: { gate: "name" (counts toward the load gate), onError(e) }.
// cb(list, snap) gets the snapshot too (metadata: fromCache, hasPendingWrites).
export function onPolls(cb, opts = {}) {
  const meta = !!opts.gate;
  return onSnapshot(query(pollsCol(), orderBy("order")), { includeMetadataChanges: meta }, (snap) => {
    if (opts.gate) gated(opts.gate, snap);
    cb(snap.docs.map((d) => ({ id: d.id, ...d.data(), _pending: !!(d.metadata && d.metadata.hasPendingWrites) })), snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}

// One-off read of a motion's ballots (the leadership export reads every motion).
export async function getVotesFor(pollId) {
  const snap = await getDocs(votesCol(pollId));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() }));
}
// The same, always from the server (never the local cache): what a saved
// result is counted from.
export async function getVotesFromServer(pollId) {
  const snap = await getDocsFromServer(votesCol(pollId));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() }));
}

export function onVotesFor(pollId, cb, onError) {
  return onSnapshot(votesCol(pollId), (snap) => {
    cb(snap.docs.map((d) => ({ id: d.id, ...d.data() })));
  }, (e) => { if (onError) onError(e); else console.error(e); });
}

// ---- settings (config/settings) ------------------------------------------------
// Saved from the console's Settings screen (from the next step of the upgrade).
// Until then the doc does not exist and DEFAULT_RULE (today's rules) applies.
let settings = null;
export function currentSettings() { return settings; }
export function onSettings(cb, opts = {}) {
  return onSnapshot(doc(db, "config", "settings"), { includeMetadataChanges: !!opts.gate }, (snap) => {
    if (opts.gate) gated(opts.gate, snap);
    settings = snap.exists() ? snap.data() : null;
    if (cb) cb(settings, snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}

// ---- roster changes made by leadership --------------------------------------
// Editable from the Admin console and saved in Firestore (config/roster)
// so changes persist and sync to everyone. roster.js holds the defaults.
//   groups:  slug -> category ("1" | "2" | "courtesy"), overriding roster.js
//   added:   slug -> { name }   physicians added in the console
//   removed: slug -> true       taken off the list (false = restored)
//   writeins: slug -> { name, firstPollId, status: "new" | "added" | "dismissed" | "same" }
//            "same" (voting-23, sameAsListed): the write-in is a listed
//            person typed another way; as: their key, moved: the motions
//            whose ballot moved to it (the open one, if any).
//            Since voting-23 (G26) every path that handles a write-in sets
//            its status: "added" (Add as, a category tap in the table, Add,
//            a paste, Restore), "dismissed" with dismissedAt (Not a
//            physician; Undo puts it back to "new"). At close a dismissed
//            name voting on a later day, or a removed person typing their
//            name, goes back to "new" with again ("dismissed" or "removed")
//            and lastPollId (newWriteins). The first stored name is kept.
// Nothing is ever deleted: a removed physician keeps their category, so
// restoring them puts them back exactly as they were.
// Read through count.js cleanRoster (voting-23): maps with no built-in keys,
// and a value of the wrong kind (only possible by hand) left out, said once
// in the browser's console.
let { groups: overrideGroups, added: addedPeople, removed: removedSlugs, writeins: writeinsSeen } = cleanRoster({});
let rosterWarned = false;
const own = (o, k) => !!o && Object.prototype.hasOwnProperty.call(o, k);
// Has the list arrived (voting-22)? True from the first snapshot that came from
// the server, or one where the document exists. Until then currentRoster() is
// roster.js alone, so an open motion's count would use the wrong categories.
let rosterSeen = false;
export function rosterKnown() { return rosterSeen; }
// opts: { gate, onError, meta }. meta (voting-21, the voter page): also hear the
// moment the list comes from the server when its content did not change.
export function onRosterOverrides(cb, opts = {}) {
  return onSnapshot(rosterRef(), { includeMetadataChanges: !!opts.gate || !!opts.meta }, (snap) => {
    if (opts.gate) gated(opts.gate, snap);
    if (snap.exists() || !(snap.metadata && snap.metadata.fromCache)) rosterSeen = true;
    const skipped = [];
    ({ groups: overrideGroups, added: addedPeople, removed: removedSlugs, writeins: writeinsSeen } =
      cleanRoster(snap.exists() && snap.data(), skipped));
    if (skipped.length && !rosterWarned) {
      rosterWarned = true;
      console.warn(`config/roster: ${skipped.length} entr${skipped.length === 1 ? "y" : "ies"} of the wrong kind left out: ${skipped.slice(0, 5).join(", ")}`);
    }
    if (cb) cb(overrideGroups, snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}
export const isRemoved = (slug) => removedSlugs[slug] === true;
const isAdded = (slug) => !ROSTER_BY_SLUG[slug] && !!addedPeople[slug] && !!addedPeople[slug].name;
export function rosterWriteins() { return writeinsSeen; }

// Everyone on the list today: roster.js plus added, minus removed. This is
// what voters pick from and what quorum counts.
export function currentRoster() {
  const base = ROSTER.map((p) => ({ name: p.name, slug: p.slug, group: overrideGroups[p.slug] || p.group }));
  const added = Object.keys(addedPeople).filter(isAdded)
    .map((slug) => ({ name: addedPeople[slug].name, slug, group: overrideGroups[slug] || "courtesy", added: true }));
  return base.concat(added)
    .filter((p) => !isRemoved(p.slug))
    .map((p) => ({ ...p, weight: WEIGHTS[p.group] !== undefined ? WEIGHTS[p.group] : 0 }))
    .sort((a, b) => String(a.name).localeCompare(String(b.name)));
}
export function rosterPerson(slug) { return currentRoster().find((p) => p.slug === slug) || null; }
// The listed person a typed name means (voting-23), or null: by its key, or
// by a listed name that folds to the same key (one stored before voting-23
// under its old key, "h-l-ne-c-t" for "Hélène Côté"). Never a different name
// whose old key happens to match ("Zoé" is not "Zo").
function findOnList(name) {
  const slug = slugify(name);
  if (!slug) return null;
  return rosterPerson(slug) || currentRoster().find((p) => slugify(p.name) === slug) || null;
}
// A write-in given a category before voting-23 (listedPeople's writeIn rows:
// a category and no added entry) that a typed name means, under the key its
// ballots and category use. Before voting-23 the phone keyed the text as
// typed, so "Dr. Pat Example" is "dr-pat-example" and "Hélène Côté" is
// "h-l-ne-c-t". One with a stored name is found by that name however it is
// typed (nameKey: "Zoé" is still not "Zo"); one known by its key alone, by
// the same typing as then (writeinNameFits, as the phone keyed it then).
function findGranted(name) {
  const key = nameKey(name);
  return grantedPeople().find((p) => (p.name !== p.slug
    ? !!key && nameKey(p.name) === key : writeinNameFits(p.slug, name))) || null;
}
const grantedPeople = () => listedPeople().filter((p) => p.writeIn);
export function findPerson(name) {
  return findOnList(name) || findGranted(name);
}
// The listed person a typed name means however it is written (voting-23,
// G5): "Dr. Pat Example" and "Example, Pat" are Pat Example. The list first
// (the tidied name, then the same nameKey: accents, punctuation, case), then
// a write-in given a category before voting-23 ({ writeIn: true }: not on
// currentRoster, so a phone keeps it a write-in under its stored key).
export function findPersonTyped(name) {
  const tidy = tidyPersonName(name);
  const key = nameKey(tidy);
  return findOnList(tidy) || findOnList(name) || (key ? currentRoster().find((p) => nameKey(p.name) === key) : null)
    || findGranted(name) || null;
}
// A removed person's category, kept for when they come back: the stored one,
// else roster.js, else No vote.
const keptGroup = (slug) => overrideGroups[slug] || (ROSTER_BY_SLUG[slug] && ROSTER_BY_SLUG[slug].group) || "courtesy";
// Removed physicians, for the console's Restore list, with the category they
// come back with (voting-23).
export function removedRoster() {
  return Object.keys(removedSlugs).filter(isRemoved).map((slug) => {
    const name = ROSTER_BY_SLUG[slug] ? ROSTER_BY_SLUG[slug].name : (addedPeople[slug] && addedPeople[slug].name) || slug;
    return { name, slug, group: keptGroup(slug) };
  }).sort((a, b) => String(a.name).localeCompare(String(b.name)));
}
// A write-in Admin matched to a listed person (voting-23, sameAsListed).
const isSame = (slug) => !ROSTER_BY_SLUG[slug] && !isAdded(slug) && own(writeinsSeen, slug)
  && !!writeinsSeen[slug] && writeinsSeen[slug].status === "same";
// Write-ins who were given a category: not in roster.js, not added through
// the form, not removed, with a category in config/roster.groups. They count
// toward quorum on open motions (eligibleCount) and so must be frozen at close.
// A write-in matched to a listed person is that person, never counted twice.
function grantedWriteins() {
  return Object.keys(overrideGroups).filter((slug) => !ROSTER_BY_SLUG[slug] && !isAdded(slug) && !isRemoved(slug) && !isSame(slug));
}
// Everyone who counts as listed (voting-23, G26): the list today plus the
// write-ins given a category before voting-23 (a category in groups and no
// added entry), each marked writeIn: true. The one list for the Physicians
// table, the roster file, the Excel Roster and Summary sheets and the paste
// preview; liveEligible counts the same people, so Full + Half = eligible.
export function listedPeople() {
  const extra = grantedWriteins().map((slug) => {
    const g = overrideGroups[slug];
    return { name: nameOf(slug), slug, group: g, weight: WEIGHTS[g] !== undefined ? WEIGHTS[g] : 0, writeIn: true };
  });
  return currentRoster().concat(extra).sort((a, b) => String(a.name).localeCompare(String(b.name)));
}
// Does a stored write-in name give its own key (voting-23, G26)? The key the
// phone makes now (tidied, a respelled name's kept key) or made before
// voting-23. A ballot written by hand can carry any name under any key: such
// a write-in is shown with a warning and never added.
export function writeinNameFits(slug, name) {
  const n = String(name || ""), t = tidyPersonName(n);
  return !!slug && [slugify(n), legacySlug(n), personSlug(n), slugify(t), legacySlug(t), personSlug(t)].includes(slug);
}
// The write-ins the review card lists (voting-23, G26), sorted by name:
// status "new", not on the list now, and not one added before this release
// and later taken off (its status was never set) unless it voted again.
// Each: { slug, name (as stored from the ballot), firstPollId, again,
// lastPollId, dismissedAt, removed, mismatch, counts } (counts: it has a category that counts, from
// before voting-23: no Not a physician for it).
export function writeinsToReview() {
  return Object.keys(writeinsSeen).filter((slug) => {
    const w = writeinsSeen[slug];
    return w && w.status === "new" && !rosterPerson(slug) && !(own(addedPeople, slug) && !w.again);
  }).map((slug) => ({
    ...writeinsSeen[slug], slug, removed: isRemoved(slug),
    mismatch: !writeinNameFits(slug, writeinsSeen[slug].name), counts: !isRemoved(slug) && hasCategory(slug),
  })).sort((a, b) => String(a.name).localeCompare(String(b.name)));
}
// Write-ins marked Not a physician (or kept off the list), for the folded
// list with Undo: not on the list now.
export function dismissedWriteins() {
  return Object.keys(writeinsSeen).filter((slug) => writeinsSeen[slug] && writeinsSeen[slug].status === "dismissed" && !rosterPerson(slug))
    .map((slug) => ({ ...writeinsSeen[slug], slug, name: nameOf(slug), removed: isRemoved(slug) }))
    .sort((a, b) => String(a.name).localeCompare(String(b.name)));
}
// A category of their own: in groups, in roster.js or added in the console.
const hasCategory = (slug) => own(overrideGroups, slug) || !!ROSTER_BY_SLUG[slug] || isAdded(slug);
// The write-in's status set to "added" in the same roster write, when there
// is one (voting-23, G26), so a person added any way never comes back to the
// review card once taken off the list.
function markAdded(patch, slug) {
  if (!own(writeinsSeen, slug) || !writeinsSeen[slug]) return patch;
  patch.writeins = { ...(patch.writeins || {}), [slug]: { status: "added" } };
  return patch;
}

// Before any change to who is listed or their category, give every closed
// motion its own frozen copy of the categories, if it doesn't have one yet
// (motions closed before freezing existed). Closed results then never move.
// polls: the console's in-memory list (no re-read of the collection).
let knownPolls = [];
export function setKnownPolls(list) { knownPolls = list; }
let knownMeetings = [];
export function setKnownMeetings(list) { knownMeetings = list; }
export function currentMeetings() { return knownMeetings; }

// ---- meetings (meetings/{id}) ------------------------------------------------------
// { title, date (local YYYY-MM-DD text), status planned | open | closed,
//   startedAt, endedAt, chair, notes, checkIn, archived, deleted, createdAt }
export function onMeetings(cb, opts = {}) {
  return onSnapshot(meetingsCol(), { includeMetadataChanges: !!opts.gate }, (snap) => {
    if (opts.gate) gated(opts.gate, snap);
    knownMeetings = snap.docs.map((d) => ({ id: d.id, ...d.data(), _pending: !!(d.metadata && d.metadata.hasPendingWrites) }));
    cb(knownMeetings, snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}
function simulateMeetings(changes) {
  return knownMeetings.map((m) => (changes[m.id] ? { ...m, ...changes[m.id] } : m));
}
// A meeting change, with its board patch and a "meeting" log entry.
async function meetingWrite(id, patch, logText, extraPolls) {
  return withBoard(async () => {
    const b = writeBatch(db);
    b.update(meetingRef(id), patch);
    const logId = writeLog(b, { action: "meeting", meetingId: id, text: logText });
    const sim = { ...patch };
    ["startedAt", "endedAt"].forEach((k) => { if (k in sim) sim[k] = Date.now(); });
    patchBoard(b, live, buildBoard(extraPolls || knownPolls, simulateMeetings({ [id]: sim })));
    await commitLogged(b, logId);
  });
}
export async function createMeeting(title, date) {
  assertLoaded();
  const ref = doc(meetingsCol());
  const b = writeBatch(db);
  b.set(ref, { title: String(title || "ED department meeting").trim().slice(0, 200), date, status: "planned",
    chair: "", notes: "", checkIn: settings && settings.checkIn === false ? false : true,
    archived: false, deleted: false, createdAt: serverTimestamp() });
  const logId = writeLog(b, { action: "meeting", meetingId: ref.id, text: `Meeting added: ${title}, ${date}` });
  await commitLogged(b, logId);
  return ref.id;
}
export async function updateMeeting(id, patch) {
  const m = knownMeetings.find((x) => x.id === id) || {};
  await meetingWrite(id, patch, `Meeting details changed: ${patch.title || m.title || ""}`);
}
// One meeting open at a time, checked against the server (voting-22): the
// board read in the transaction names the open meeting. If that is another
// meeting and it is still open on the server, refuse (why "meeting-open")
// before anything is written. A board a step behind (it names a meeting
// already ended) is no reason to refuse. Voters never write the board, so
// reading it never waits on the room's votes.
async function refuseOtherMeeting(tx, board, id) {
  const bm = board && board.meeting;
  const o = bm && bm.status === "open" && typeof bm.id === "string" ? bm.id : null;
  if (!o || o === id) return;
  const os = await tx.get(meetingRef(o));
  if (os.exists() && os.data().status === "open" && os.data().deleted !== true) throw refusedWhy("meeting-open");
}
const meetingGone = () => Object.assign(new Error("meeting not found"), { code: "not-found", notBoard: true });
// Start: a transaction (voting-22) that reads the board and the meeting.
// Another meeting still open refuses it; a meeting another laptop already
// started or ended is left as it is (returns false; true when this laptop
// started it). Offline it fails at once, as Close does.
export async function startMeeting(id) {
  return ownMeetingTx((logId) => boardTx(async (tx, board) => {
    const ms = await tx.get(meetingRef(id));
    if (!ms.exists()) throw meetingGone();
    await refuseOtherMeeting(tx, board, id);
    const d = ms.data();
    // Started (or started and ended) on another laptop: nothing written, so its
    // start time and the change history stay as they are (voting-22). An
    // ended meeting opens again only through Resume.
    if (d.status === "open" || d.status === "closed") return false;
    tx.update(meetingRef(id), { status: "open", startedAt: serverTimestamp() });
    writeLog(tx, { action: "meeting", meetingId: id, text: `Meeting started: ${d.title || ""}` }, logId);
    patchBoard(tx, live, buildBoard(knownPolls, simulateMeetings({ [id]: { ...d, status: "open", startedAt: Date.now() } })));
    return true;
  }));
}
// Start and End with a lost answer (voting-22, G59 with G70): Firebase runs
// the transaction again, and that run finds the meeting already started or
// ended. If this laptop's log entry is on the server, this laptop did it:
// true, not "on another laptop".
async function ownMeetingTx(run) {
  const r = await loggedTx(async (logId) => {
    const did = await run(logId);
    return did === false && (await landedByLog(logId)) ? true : did;
  });
  return r === LANDED ? true : r;
}
// Resume a meeting that ended (by mistake or too early): open again, with the
// same guard as Start. It keeps its first start time and loses its end time;
// saved results are untouched. The console offers it the same day only.
export async function resumeMeeting(id) {
  await boardTx(async (tx, board) => {
    const ms = await tx.get(meetingRef(id));
    if (!ms.exists()) throw meetingGone();
    const d = ms.data();
    if (d.status === "open") return;
    if (d.status !== "closed" || d.deleted === true) throw refusedWhy("changed");
    await refuseOtherMeeting(tx, board, id);
    const patch = { status: "open", endedAt: null, ...(d.startedAt ? {} : { startedAt: serverTimestamp() }) };
    tx.update(meetingRef(id), patch);
    writeLog(tx, { action: "meeting", meetingId: id, text: `Meeting resumed: ${d.title || ""}` });
    patchBoard(tx, live, buildBoard(knownPolls, simulateMeetings({ [id]: { ...d, status: "open", endedAt: null, startedAt: d.startedAt || Date.now() } })));
  });
}
// The console closes any open motion of the meeting first (with its result).
// A transaction (voting-22) that reads the meeting: one another laptop already
// ended is left as it is (its end time and the change history stay as they
// are). Returns true when this laptop ended it, false when it had ended.
// Offline it fails at once, as Start and Close do.
export async function endMeeting(id) {
  return ownMeetingTx((logId) => boardTx(async (tx) => {
    const ms = await tx.get(meetingRef(id));
    if (!ms.exists()) throw meetingGone();
    const d = ms.data();
    if (d.status === "closed") return false;
    tx.update(meetingRef(id), { status: "closed", endedAt: serverTimestamp() });
    writeLog(tx, { action: "meeting", meetingId: id, text: `Meeting ended: ${d.title || ""}` }, logId);
    patchBoard(tx, live, buildBoard(knownPolls, simulateMeetings({ [id]: { ...d, status: "closed", endedAt: Date.now() } })));
    return true;
  }));
}
// Trash = hidden from the console's lists and never shown to voters; restorable.
// A meeting with an open motion stays put: close the motion first. One an
// older page left open in the Trash counts too (voting-22): the meeting's
// permanent delete would otherwise stop halfway at it (purgePoll).
const openRefusal = () => Object.assign(new Error("a motion is open"), { code: "failed-precondition", why: "open" });
function refuseIfOpen(id) {
  if (knownPolls.some((p) => p.meetingId === id && p.status === "open")) throw openRefusal();
}
// An open meeting never goes to the Trash (voting-22): phones and the
// projector would fall back to an earlier meeting while this one runs. Refused
// with why "meeting-open" from this laptop's list, then checked again on the
// server in the same transaction as the write (another laptop may have
// started it a moment ago). Restore is one write, as before.
const meetingOpenRefusal = () => refusedWhy("meeting-open");
export async function setMeetingDeleted(id, deleted) {
  const m = knownMeetings.find((x) => x.id === id) || {};
  if (!deleted) {
    await meetingWrite(id, { deleted }, `Meeting restored: ${m.title || ""}`);
    return;
  }
  refuseIfOpen(id);
  if (m.status === "open") throw meetingOpenRefusal();
  await boardTx(async (tx) => {
    const ms = await tx.get(meetingRef(id));
    if (!ms.exists()) throw meetingGone();
    const d = ms.data();
    if (d.status === "open") throw meetingOpenRefusal();
    // Already in the Trash (this laptop's own write whose answer was lost, or
    // another laptop's): nothing to write, so no second log entry (G59 with G70).
    if (d.deleted === true) return;
    tx.update(meetingRef(id), { deleted: true });
    writeLog(tx, { action: "meeting", meetingId: id, text: `Meeting moved to Trash: ${d.title || ""}` });
    patchBoard(tx, live, buildBoard(knownPolls, simulateMeetings({ [id]: { ...d, deleted: true } })));
  });
}
// Delete a trashed meeting permanently: its motions first (each through
// purgePoll: a purge log entry keeps each saved result), then the meeting
// document with a purge log entry, last, in one batch. Running it again
// finishes a delete that stopped halfway. Change-log entries stay until the
// retention period ends.
export async function purgeMeeting(id) {
  assertLoaded();      // the meeting's motions must be known, or they would stay behind
  const m = knownMeetings.find((x) => x.id === id) || {};
  refuseIfOpen(id);
  for (const p of knownPolls.filter((x) => x.meetingId === id)) {
    if (!p.deleted) await trashPoll(p.id);       // the board and the change history hear of it
    await purgePoll(p.id);
  }
  // attendance next (a half-finished delete can be finished: the rules let
  // leadership delete attendance at any time)
  try {
    const att = await getDocs(attendanceCol(id));
    await Promise.all(att.docs.map((d) => deleteDoc(d.ref)));
  } catch (e) { if (classify(e) !== "refused") throw e; }
  const b = writeBatch(db);
  const logId = writeLog(b, { action: "purge", meetingId: id, text: `Meeting deleted permanently: ${m.title || ""}, ${m.date || ""}` });
  b.delete(meetingRef(id));
  await commitLogged(b, logId);
}

// Move a motion (with its amendments) to another meeting, at the end of its
// agenda. A group with a motion opened or voted in a meeting (Trash included),
// or with an open vote, never moves (why "voted"): its results belong to the
// meeting it was voted in, and so do the numbers saved there. Re-vote it in
// the other meeting instead. A moved draft leaves its old number behind (it was never shown as a
// vote), and a motion voted before meetings (Earlier motions) gets the number
// it takes at the end of the new agenda, saved as openPoll would have.
// opts.draftsOnly (voting-21): the group moves only when nothing in it was
// opened (count.js draftsToMove: whole group or nothing). Returns how many
// motions moved.
export async function moveToMeeting(pollId, meetingId, opts = {}) {
  const all = groupIds(knownPolls, pollId);
  const byId = Object.fromEntries(knownPolls.map((p) => [p.id, p]));
  const opened = (q) => !!q && ((q.meetingId && q.status && q.status !== "draft") || q.status === "open");
  if (!opts.draftsOnly && all.some((id) => opened(byId[id]))) {
    throw Object.assign(new Error("a motion in it was voted in its meeting"), { code: "failed-precondition", why: "voted" });
  }
  const group = opts.draftsOnly ? draftsToMove(knownPolls, pollId) : all;
  if (!group.length) return 0;
  const moving = new Set(group);
  let top = agendaEnd(knownPolls, meetingId, null);   // after every main motion, an amendment that came on alone too
  const changes = {}, roots = [];
  group.forEach((id) => {
    const p = byId[id] || {};
    if (id === pollId || !moving.has(p.amends)) { top += 1; changes[id] = { meetingId, order: top }; roots.push(id); }
    else changes[id] = { meetingId };
  });
  // Drafts carry no number to the new meeting (one opened by mistake and put
  // back keeps its number reserved only where it was shown).
  group.forEach((id) => { if (byId[id] && (byId[id].status || "draft") === "draft" && byId[id].number) changes[id].number = null; });
  // Opened before meetings: the number it takes there (agendaOrder over the
  // new meeting's full list, with the move applied), saved for good.
  const there = simulate(changes).filter((p) => p.meetingId === meetingId);
  const nums = agendaNumbers(there);
  group.forEach((id) => {
    const p = byId[id] || {};
    if (p.status && p.status !== "draft" && !p.meetingId && nums[id]) changes[id].number = nums[id];
  });
  const m = knownMeetings.find((x) => x.id === meetingId) || {};
  await withBoard(async () => {
    const b = writeBatch(db);
    Object.entries(changes).forEach(([id, ch]) => b.update(pollRef(id), ch.number === null ? { ...ch, number: deleteField() } : ch));
    const logIds = roots.map((id) => writeLog(b, { action: "move", pollId: id, meetingId, text: `${textOf(id)} moved to ${m.title || "a meeting"}, ${m.date || ""}` }));
    patchBoard(b, live, buildBoard(simulate(changes), knownMeetings));   // number null: none (count.js savedNum)
    await commitLogged(b, logIds[0]);
  });
  return group.length;
}
// Move a motion up or down its agenda (amendments move with their motion).
// Swaps places with its neighbour at the same level; rewrites that level's
// `order` if two shared one. Returns false at the top or bottom. A number
// already shown never changes (count.js agendaOrder keeps it), so nothing is
// refused (voting-21).
export async function movePoll(pollId, dir) {
  const p = knownPolls.find((x) => x.id === pollId);
  if (!p) return false;
  // Its level as agendaOrder numbers it: an amendment that came on without its
  // motion is a main motion here (fix round 4).
  // The meeting's full list (Trash and Archived too). An archived draft has no
  // number but keeps its place, so the level counts it (and steps over it).
  const here = knownPolls.filter((x) => x.meetingId === p.meetingId);
  const byId = Object.fromEntries(here.map((x) => [x.id, x]));
  const rows = agendaOrder(here.map((x) => (x.archived ? { ...x, archived: false } : x)));
  const mine = rows.find((r) => r.poll.id === pollId);
  if (!mine) return false;
  const level = rows.filter((r) => r.parent === mine.parent).map((r) => byId[r.poll.id]);
  const i = level.findIndex((x) => x.id === pollId);
  // It swaps with the next motion the chair can see: an archived one keeps its
  // number but has no row on the agenda, so it keeps its place (fix round 11).
  const step = dir === "up" ? -1 : 1;
  let j = i + step;
  while (j >= 0 && j < level.length && level[j].archived) j += step;
  if (i < 0 || j < 0 || j >= level.length) return false;
  const swapped = level.slice();
  [swapped[i], swapped[j]] = [swapped[j], swapped[i]];
  const changes = {};
  swapped.forEach((x, k) => { if ((Number(x.order) || 0) !== k || level[k].id !== x.id) changes[x.id] = { order: k }; });
  await withBoard(async () => {
    const b = writeBatch(db);
    Object.entries(changes).forEach(([id, ch]) => b.update(pollRef(id), ch));
    patchBoard(b, live, buildBoard(simulate(changes), knownMeetings));
    await b.commit();
  });
  return true;
}
// Add a pasted agenda to a meeting in one batch, after its existing motions.
// rows: [{ text, parent }] where parent is the index (in rows) of the motion
// it amends, or null.
export async function addPolls(rows, meetingId) {
  assertLoaded();
  const b = writeBatch(db);
  const refs = rows.map(() => doc(pollsCol()));
  let top = agendaEnd(knownPolls, meetingId, null);
  const kidCount = {};
  rows.forEach((r, i) => {
    const parent = r.parent !== null && r.parent !== undefined ? refs[r.parent] : null;   // r.parent: an index into rows
    let order;
    if (!parent) order = ++top;
    else { const k = parent.id; kidCount[k] = (kidCount[k] || 0); order = kidCount[k]++; }
    const d = { text: r.text.trim().slice(0, 4000), order, status: "draft", voteCount: 0, archived: false, deleted: false,
      threshold: (settings && settings.threshold) || "majority", meetingId, createdAt: serverTimestamp() };
    if (parent) d.amends = parent.id;
    b.set(refs[i], d);
  });
  await b.commit();
  return refs.map((r) => r.id);
}

// ---- the voters' board (config/live) and past results (config/history) ------
// Every leadership action that changes what voters see patches the board in
// its own batch or transaction, by field path, touching only what changed
// (see board.js boardPatch). Only healBoard writes a whole board.
let live;          // undefined: not known yet; null: confirmed missing; else the board
let history;       // the same for config/history
export function currentLive() { return live; }
// Forget what this laptop remembers of the board and history (tests, and after a reset).
export function forgetBoard() { live = undefined; history = undefined; }
export function currentHistory() { return history; }
export function onLive(cb, opts = {}) {
  return onSnapshot(liveRef(), { includeMetadataChanges: !!opts.meta }, (snap) => {
    if (!(snap.metadata && snap.metadata.fromCache && !snap.exists())) live = snap.exists() ? snap.data() : null;
    if (cb) cb(snap.exists() ? snap.data() : null, snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}
export function onHistoryDoc(cb, opts = {}) {
  return onSnapshot(historyRef(), { includeMetadataChanges: !!opts.meta }, (snap) => {
    if (!(snap.metadata && snap.metadata.fromCache && !snap.exists())) history = snap.exists() ? snap.data() : null;
    if (cb) cb(history, snap);
  }, (e) => { if (opts.onError) opts.onError(e); else console.error(e); });
}
// The motions as they will be once these changes land ({ id: fields }).
function simulate(changes) {
  return knownPolls.map((p) => (changes[p.id] ? { ...p, ...changes[p.id] } : p)).filter((p) => !(changes[p.id] && changes[p.id]._gone));
}
// The board built from the motions (no meetings yet).
export function builtBoard(polls, opts) { return buildBoard(polls || knownPolls, knownMeetings, opts); }
// The board built from these motions (and meetings, from step 4).
function boardFrom(polls, opts, meetings) { return buildBoard(polls, meetings || knownMeetings, opts); }
// Write field-path changes ([path, value], undefined = delete) to the board.
function writeOps(target, ops) {
  if (!ops.length) return false;
  const args = [];
  ops.forEach(([path, v]) => { args.push(new FieldPath(...path), v === undefined ? deleteField() : v); });
  args.push("changedAt", serverTimestamp());
  target.update(liveRef(), ...args);
  return true;
}
// Add the board patch for these changes to a batch. cur: the board as this
// laptop last saw it. Missing, or not known yet: build it first, then the
// action is tried once more (withBoard).
function patchBoard(target, cur, next, timeFor) {
  if (cur === null || cur === undefined) throw notFound("board");
  return writeOps(target, boardPatch(cur, next, timeFor));
}
// Is the board missing (so a field-path patch would fail with not-found)?
// Then build it first, and run the action once more.
async function withBoard(fn) {
  assertLoaded();
  try { return await fn(); }
  catch (e) {
    if (String(e && e.code).replace(/^firestore\//, "") !== "not-found" || e.notBoard) throw e;
    live = null;          // what this laptop remembered is gone
    await healBoard({ force: true });
    return fn();
  }
}
// A change to the board inside a transaction that reads the board from the
// server first (voting-22): fn(tx, board) gets the board as stored now. A
// transaction fails at once offline (never saved up to land later), and of two
// laptops pressing at the same moment only one wins; the other runs again
// with what the first wrote. Missing board: built first (withBoard).
async function boardTx(fn) {
  return withBoard(() => runTx(async (tx) => {
    const ls = await tx.get(liveRef());
    if (!ls.exists()) throw notFound("board");
    return fn(tx, ls.data());
  }));
}
// The board names another motion that is still open on the server: refuse
// (why "other-open"). A board a step behind (it names a motion already
// closed) is no reason to refuse. Reads that motion only when the board names
// one, so an Open never waits on the room's votes.
async function refuseOtherOpen(tx, board, pollId) {
  const o = board && board.open && typeof board.open.id === "string" ? board.open.id : null;
  if (!o || o === pollId) return;
  const os = await tx.get(pollRef(o));
  if (os.exists() && os.data().status === "open") throw refusedWhy("other-open");
}
let lastHeal = 0;
// Rebuild the board and history and write them, only if they differ from what
// is stored, never while this laptop has writes pending, and at most once
// every 30 seconds (unless forced: the board is missing). Since voting-22 it
// builds from the motions and meetings read from the server just now, never
// from this laptop's list (which may be a step behind another laptop's Open),
// and writes only if the board did not change while it read them; otherwise
// it writes nothing and returns "moved". Offline the reads fail at once, so a
// whole board is never saved up to land later.
// Returns "wrote", "same", "moved", "pending" or "wait".
export async function healBoard(opts = {}) {
  assertLoaded();
  if (opts.pending) return "pending";
  if (!opts.force && Date.now() - lastHeal < 30000) return "wait";
  lastHeal = Date.now();
  const s0 = await getDocFromServer(liveRef());
  const [ps, ms] = await Promise.all([getDocsFromServer(query(pollsCol(), orderBy("order"))), getDocsFromServer(meetingsCol())]);
  const polls = ps.docs.map((d) => ({ id: d.id, ...d.data() }));
  const meetings = ms.docs.map((d) => ({ id: d.id, ...d.data() }));
  const board = buildBoard(polls, meetings);
  const r = await runTx(async (tx) => {
    const s = await tx.get(liveRef());
    if (s.exists() !== s0.exists() || (s.exists() && !sameTime(s.data().changedAt, s0.data().changedAt))) return "moved";
    if (s.exists() && sameBoard(board, s.data())) return "same";
    tx.set(liveRef(), { ...board, changedAt: serverTimestamp() });
    return "wrote";
  });
  if (r === "moved") return r;
  live = board;
  const wroteHistory = await writeHistory(board, polls, meetings);
  return r === "wrote" || wroteHistory ? "wrote" : "same";
}
// Write past results if they differ from what is stored. Called only once the
// motions snapshot has no pending writes, so every copied time is real.
// polls, meetings: the lists to build from (healBoard's, read from the server).
export async function writeHistory(board, polls = knownPolls, meetings = knownMeetings) {
  assertLoaded();
  const h = buildHistory(polls, meetings, board || buildBoard(polls, meetings));
  if (history && sameBoard(h, history)) return false;
  await setDoc(historyRef(), { ...h, changedAt: serverTimestamp() });
  history = h;
  return true;
}
// Does the stored board (or history) match what the motions say?
export function boardIsCurrent() { return live !== undefined && sameBoard(buildBoard(knownPolls, knownMeetings), live); }
export function historyIsCurrent() {
  if (history === undefined) return true;
  return sameBoard(buildHistory(knownPolls, knownMeetings, buildBoard(knownPolls, knownMeetings)), history);
}
// Make sure the board exists before Open and Close are offered (every later
// change to it is a field-path patch, which needs the document), and repair it
// once if it is out of date. This is the console-load heal.
export async function ensureBoard() {
  const s = await getDocFromServer(liveRef());
  live = s.exists() ? s.data() : null;
  const h = await getDocFromServer(historyRef());
  history = h.exists() ? h.data() : null;
  // Missing: build it now. Present: repair it once if it differs (on load only).
  await healBoard({ force: !live });
}
async function freezeClosedMotions() {
  const ops = knownPolls.filter((p) => p.status === "closed" && !p.lockedGroups && !p.result)
    .map(async (p) => updateDoc(pollRef(p.id), { lockedGroups: snapshotGroupsFor(await getVotesFor(p.id)) }));
  await Promise.all(ops);
}
// Every roster change: closed motions frozen first, then the change and a
// "roster" change-log entry in one batch.
async function rosterWrite(patch, log) {
  await freezeClosedMotions();
  const b = writeBatch(db);
  b.set(rosterRef(), patch, { merge: true });
  const logId = writeLog(b, log);
  await commitLogged(b, logId);
}
const nameOf = (slug) => (ROSTER_BY_SLUG[slug] && ROSTER_BY_SLUG[slug].name) || (addedPeople[slug] && addedPeople[slug].name)
  || (writeinsSeen[slug] && writeinsSeen[slug].name) || slug;
// A person's name from their key: the list, someone added, a write-in, else
// the key itself (the meeting's Roster sheet, voting-23).
export function personName(slug) { return nameOf(slug); }
const CAT_NAME = { "1": "Full vote", "2": "Half vote", courtesy: "No vote" };
export async function setPersonGroup(slug, group) {
  await rosterWrite({ groups: { [slug]: group } },
    { action: "roster", text: `${nameOf(slug)}: ${CAT_NAME[effectiveGroup(slug)] || "Uncategorized"} to ${CAT_NAME[group] || group}` });
}
// Add a physician (or restore a removed one with the same name). Returns
// "added", "exists", { restored: true, group, name } or { alike: person }.
// A name nameProblem refuses (another alphabet, hidden marks, too long)
// throws an error with why "name" and the console's words as its message
// (voting-23). key: the write-in's own key, for "Add as" (its ballots are
// stored under it, maybe the key from before voting-23).
// Since voting-23 (G5) the name is tidied first ("Example, Pat" and
// "Dr. Pat Example" are Pat Example) and stored tidied. A name already listed
// however it is written is "exists". A removed person comes back with the
// category they had (only removed: false is written; "Add as" still sets the
// category pressed). A name that looks like a listed one (likelyPeople)
// returns { alike } and writes nothing, unless opts.force.
export async function addPhysician(name, group, logAction = "roster", key, opts = {}) {
  const clean = tidyPersonName(name);
  const found = findPersonTyped(name);
  const bad = found && found.name === clean ? null : nameProblem(clean, { admin: true });
  if (bad) { const e = new Error(bad); e.why = "name"; throw e; }
  if (found) return "exists";
  // A removed physician with this name, under its key from before voting-23
  // too, or written another way.
  const ck = nameKey(clean);
  const gone = isRemoved(slugify(clean)) ? null
    : Object.keys(removedSlugs).find((k) => isRemoved(k) && slugify(nameOf(k)) === slugify(clean))
      || Object.keys(removedSlugs).find((k) => isRemoved(k) && nameKey(nameOf(k)) === ck);
  const slug = key || gone || personSlug(clean);   // a respelled name's kept key (voting-23)
  if (!slug) throw new Error("empty name");
  const restoring = isRemoved(slug);
  if (restoring && !key) {
    // Back exactly as they were: their stored category, nothing else touched.
    const was = keptGroup(slug);
    const who = nameOf(slug) === slug ? clean : nameOf(slug);
    const patch = { removed: { [slug]: false } };
    if (!ROSTER_BY_SLUG[slug] && !addedPeople[slug]) patch.added = { [slug]: { name: clean } };
    await rosterWrite(markAdded(patch, slug), { action: logAction, text: `Restored ${who} (${CAT_NAME[was] || was}, as before)` });
    return { restored: true, group: was, name: who };
  }
  if (!restoring && !opts.force) {
    const alike = likelyPeople(clean, currentRoster())[0];
    if (alike) return { alike };
  }
  const patch = { groups: { [slug]: group }, removed: { [slug]: false } };
  if (!ROSTER_BY_SLUG[slug] && !(restoring && addedPeople[slug])) patch.added = { [slug]: { name: clean } };
  await rosterWrite(markAdded(patch, slug), { action: logAction, text: `${restoring ? "Restored" : "Added"} ${clean} (${CAT_NAME[group] || group})` });
  return restoring ? { restored: true, group, name: clean } : "added";
}
export async function removePhysician(slug) {
  await rosterWrite({ removed: { [slug]: true } }, { action: "roster", text: `Removed ${nameOf(slug)}` });
}
export async function restorePhysician(slug) {
  await rosterWrite(markAdded({ removed: { [slug]: false } }, slug), { action: "roster", text: `Restored ${nameOf(slug)}` });
}
// "Add as" on a write-in (voting-23, G26): works on the reviewed key, never
// on a key worked out again from the name. Returns "mismatch" (the stored
// name does not give this key: nothing written), "exists" (on the list
// already, under this key or however the name is written), "removed" (taken
// off the list: the card offers Restore), { alike } (looks like a listed
// person, unless opts.force) or "added": one roster write with the category,
// the added name and the write-in's status "added", and a "writein" log entry.
export async function addWritein(slug, name, group, opts = {}) {
  const typed = String(name || "");
  if (!writeinNameFits(slug, typed)) return "mismatch";
  if (rosterPerson(slug)) return "exists";
  if (isRemoved(slug)) return "removed";
  const clean = tidyPersonName(typed);
  const found = findPersonTyped(typed);
  if (found && found.slug !== slug) return "exists";   // never this write-in itself (one given a category before voting-23)
  const bad = nameProblem(clean, { admin: true });
  if (bad) { const e = new Error(bad); e.why = "name"; throw e; }
  if (!opts.force) {
    const alike = likelyPeople(clean, currentRoster())[0];
    if (alike) return { alike };
  }
  const w = own(writeinsSeen, slug) && writeinsSeen[slug] ? { status: "added" } : { name: clean, status: "added" };
  await rosterWrite({ groups: { [slug]: group }, added: { [slug]: { name: clean } }, writeins: { [slug]: w } },
    { action: "writein", text: `Added ${clean} (${CAT_NAME[group] || group})` });
  return "added";
}
// A write-in who is not a physician: their ballots stay at 0 points. Since
// voting-23 (G26) it refuses ("has-category", nothing written) anyone with a
// category that counts (Add as, a table tap, from before): No vote or Remove
// takes that away. A removed person who voted by typing their name may be
// kept off the list this way. Stores when (dismissedAt), so a vote on a
// later day puts the name back on the card. Returns "dismissed".
export async function dismissWritein(slug) {
  if (!isRemoved(slug) && hasCategory(slug)) return "has-category";
  const w = { status: "dismissed", dismissedAt: serverTimestamp() };
  if (!own(writeinsSeen, slug) || !writeinsSeen[slug]) w.name = nameOf(slug);
  await rosterWrite({ writeins: { [slug]: w } },
    { action: "writein", text: `${nameOf(slug)}: ${isRemoved(slug) ? "kept off the list" : "not a physician"}` });
  return "dismissed";
}
// Undo of Not a physician (voting-23, G26): back to "new", so the card lists
// it again. Returns "new", or "changed" when it is not dismissed (nothing written).
export async function undoDismiss(slug) {
  const w = own(writeinsSeen, slug) ? writeinsSeen[slug] : null;
  if (!w || w.status !== "dismissed") return "changed";
  await rosterWrite({ writeins: { [slug]: { status: "new", again: deleteField() } } },
    { action: "writein", text: `${nameOf(slug)}: back to review (Not a physician undone)` });
  return "new";
}
// Apply a pasted list (count.js parseRoster): one roster write and one
// "roster-bulk" log entry listing every change. remove: also take off the
// names missing from the paste (hides them, never deletes).
// diff.restored (voting-23; a preview from before has none): removed people
// back on the list, with the category pasted or, with none, their old one.
// leftOut (voting-23, optional): the pasted lines not applied (a problem),
// counted in the log text and kept in after.leftOut (each cut to 100
// characters, at most 50), so a new hire on one is recorded somewhere.
// Missing never holds a physician a "same person?" question points at.
export async function applyRosterChanges(diff, remove, leftOut = []) {
  const patch = { groups: {}, added: {}, removed: {} };
  const restored = Array.isArray(diff.restored) ? diff.restored : [];
  restored.forEach((p) => {
    patch.removed[p.slug] = false;
    if (p.to && p.to !== p.before) patch.groups[p.slug] = p.to;
  });
  diff.added.forEach((p) => {
    patch.groups[p.slug] = p.group;
    patch.removed[p.slug] = false;
    if (!ROSTER_BY_SLUG[p.slug] && !addedPeople[p.slug]) patch.added[p.slug] = { name: p.name };
  });
  diff.changed.forEach((c) => {
    patch.groups[c.slug] = c.to;
    // A write-in given a category before voting-23, pasted: now added properly.
    if (!ROSTER_BY_SLUG[c.slug] && !isAdded(c.slug) && !isRemoved(c.slug)) patch.added[c.slug] = { name: c.name || nameOf(c.slug) };
  });
  if (remove) diff.missing.forEach((m) => { patch.removed[m.slug] = true; });
  // Every write-in added, restored or given a category here is "added" (voting-23, G26).
  [...diff.added, ...restored, ...diff.changed].forEach((p) => markAdded(patch, p.slug));
  ["groups", "added", "removed", "writeins"].forEach((k) => { if (patch[k] && !Object.keys(patch[k]).length) delete patch[k]; });
  const n = diff.added.length + diff.changed.length + restored.length + (remove ? diff.missing.length : 0);
  const after = {
    added: diff.added.map((p) => `${p.name} (${CAT_NAME[p.group]})`),
    changed: diff.changed.map((c) => `${c.name}: ${CAT_NAME[c.from] || c.from} to ${CAT_NAME[c.to]}`),
    removed: remove ? diff.missing.map((m) => m.name) : [],
  };
  if (restored.length) {
    after.restored = restored.map((p) => (p.to && p.to !== p.before
      ? `${p.name} (${CAT_NAME[p.before] || p.before} before, ${CAT_NAME[p.to] || p.to} now)` : `${p.name} (${CAT_NAME[p.before] || p.before})`));
  }
  const lo = Array.isArray(leftOut) ? leftOut : [];
  if (lo.length) after.leftOut = lo.slice(0, 50).map((t) => String(t).slice(0, 100));
  const left = lo.length ? `, ${lo.length} line${lo.length === 1 ? "" : "s"} left out` : "";
  await rosterWrite(patch, { action: "roster-bulk", text: `Updated the list by paste: ${n} change${n === 1 ? "" : "s"}${left}`, after });
  return n;
}

// A write-in who is a listed person typed another way (voting-23, G5). On
// the open motion only (closed motions never move: their results are saved),
// in one transaction: the write-in's ballot becomes the listed person's, with
// castVote's fields (the listed name, key, category and points, isWriteIn
// false; the same choice, picks, devices, count, flag and times), and the
// write-in's ballot goes. The vote count does not change. If the listed
// person already voted there, both ballots stay as they are and it is said
// (never two ballots for one person). The write-in is marked
// { status: "same", as, name, moved } in config/roster with a "writein"
// change-log entry, so it leaves the review card and the phone that used it
// switches to the listed name. Returns { moved: [pollId], skipped: [pollId] }.
export async function sameAsListed(wiSlug, listedSlug) {
  assertLoaded();
  const person = rosterPerson(listedSlug);
  if (!person || !wiSlug || wiSlug === listedSlug) throw refusedWhy("changed");
  const wiName = nameOf(wiSlug);
  await freezeClosedMotions();
  const open = knownPolls.find((p) => p.status === "open");
  const rRef = rosterRef();
  return loggedTx((logId) => runTx(async (tx) => {
    const out = { moved: [], skipped: [] };
    if (open) {
      const ps = await tx.get(pollRef(open.id));
      const wRef = doc(db, "polls", open.id, "votes", wiSlug);
      const lRef = doc(db, "polls", open.id, "votes", listedSlug);
      const w = await tx.get(wRef);
      const l = await tx.get(lRef);
      if (ps.exists() && ps.data().status === "open" && w.exists()) {
        if (l.exists()) out.skipped.push(open.id);
        else {
          const d = w.data();
          const rp = resolvedPerson(listedSlug);
          const b = {
            name: person.name, slug: listedSlug, group: rp.group, weight: rp.weight, isWriteIn: false, choice: d.choice,
            sessionIds: Array.isArray(d.sessionIds) ? d.sessionIds : [], submissionCount: d.submissionCount || 1,
            flagged: !!d.flagged, firstAt: d.firstAt || serverTimestamp(), lastAt: d.lastAt || serverTimestamp(),
          };
          if (Array.isArray(d.picks)) b.picks = d.picks;
          tx.set(lRef, b);
          tx.delete(wRef);
          out.moved.push(open.id);
        }
      }
    }
    tx.set(rRef, { writeins: { [wiSlug]: { name: wiName, status: "same", as: listedSlug, moved: out.moved } } }, { merge: true });
    const what = out.moved.length ? " Their vote on the open motion moved to them."
      : out.skipped.length ? " They had already voted on the open motion: both votes stay." : "";
    writeLog(tx, { action: "writein", text: `${wiName} is the same person as ${person.name}.${what}`,
      after: { writein: wiName, as: person.name, moved: out.moved, skipped: out.skipped } }, logId);
    return out;
  }));
}

// ---- settings (the rules for counting) ---------------------------------------------
// One transaction: config/settings and a "settings" change-log entry. Applies
// to motions opened from now on; closed motions keep their results; the open
// motion keeps the rules it opened with. base (voting-22): the updatedAt the
// form was filled from (null: from the defaults). If the stored settings have
// another, another laptop saved meanwhile: nothing is written (why
// "settings-moved"), so an older form never puts back older rules or the
// defaults. Without base (an older Settings screen) there is no check. The
// log's "before" is what the server held, and its text lists each change
// (voting-23: "Voting rules changed: Quorum 50% to 60%"; check-in too). The
// Settings screen never calls this when nothing changed. Fails at once offline.
export async function saveSettings(next, base) {
  const ref = doc(db, "config", "settings");
  await loggedTx((logId) => runTx(async (tx) => {
    const cs = await tx.get(ref);
    const cur = cs.exists() ? cs.data() : null;
    if (base !== undefined && !sameTime(cur ? cur.updatedAt : null, base)) throw refusedWhy("settings-moved");
    const s = {
      v: 1,
      weights: { "1": Number(next.weights["1"]), "2": Number(next.weights["2"]), courtesy: Number(next.weights.courtesy) },
      quorumPercent: Math.round(Number(next.quorumPercent)),
      threshold: next.threshold, tieRule: next.tieRule,
      checkIn: next.checkIn !== undefined ? !!next.checkIn : (cur && cur.checkIn !== undefined ? cur.checkIn : true),
      retentionYears: Math.max(7, Math.round(Number(next.retentionYears) || 7)),
      updatedAt: serverTimestamp(),
    };
    tx.set(ref, s);
    const before = cur ? { weights: cur.weights, quorumPercent: cur.quorumPercent, threshold: cur.threshold,
      tieRule: cur.tieRule, retentionYears: cur.retentionYears, checkIn: cur.checkIn !== false } : null;
    // The entry names what changed (voting-23), from what the server held.
    const changes = settingsChanges(cur, s);
    writeLog(tx, { action: "settings", text: changes.length ? `Voting rules changed: ${changes.join("; ")}` : "Voting rules saved, nothing changed", before,
      after: { weights: s.weights, quorumPercent: s.quorumPercent, threshold: s.threshold, tieRule: s.tieRule, retentionYears: s.retentionYears, checkIn: s.checkIn } }, logId);
  }));
}
// The rule a motion opened now would get (today's settings).
export function currentRule(threshold) { return ruleFromSettings(settings, threshold); }

// A removed physician has no vote from then on (open and future motions);
// closed motions keep the category they were frozen with.
export function effectiveGroup(slug) {
  if (isRemoved(slug)) return "removed";
  if (isSame(slug)) return "writein";   // matched to a listed person: counted under their name (voting-23)
  if (overrideGroups[slug]) return overrideGroups[slug];
  const base = ROSTER_BY_SLUG[slug];
  if (base) return base.group;
  return isAdded(slug) ? "courtesy" : "writein";
}
export function resolvedPerson(slug) {
  const g = effectiveGroup(slug);
  return { group: g, weight: WEIGHTS[g] !== undefined ? WEIGHTS[g] : 0 };
}
// Full roster with categories applied (for the Admin console's Physicians tab).
export function resolvedRoster() { return currentRoster(); }

// Eligible to vote today under a rule (points above 0): the list plus write-ins
// who were given a category.
export function liveEligible(rule) {
  return currentRoster().filter((p) => weightIn(rule, p.group) > 0).length
    + grantedWriteins().filter((slug) => weightIn(rule, overrideGroups[slug]) > 0).length;
}
// Eligible-to-vote count (weight > 0). Frozen for closed motions, live otherwise.
// Includes write-ins who have been granted a category (they live in overrides).
export function eligibleCount(poll) {
  if (poll && poll.status === "closed" && poll.lockedGroups) {
    return Object.values(poll.lockedGroups).filter((g) => WEIGHTS[g] > 0).length;
  }
  let n = currentRoster().filter((p) => p.weight > 0).length;
  grantedWriteins().forEach((slug) => { if (WEIGHTS[overrideGroups[slug]] > 0) n += 1; });
  return n;
}
// Quorum = 50% of eligible, rounded up.
export function quorumThreshold(poll) {
  return Math.ceil(eligibleCount(poll) / 2);
}
// What computeResult needs to know about today's list.
export function countCtx() {
  return { groupOf: effectiveGroup, liveEligible, settings };
}
// The result of a motion from its ballots, counted the way it will be saved.
export function resultOf(poll, votes) { return computeResult(poll, votes, countCtx()); }

// ---- the projector screen (config/screen) ----------------------------------------
// { showQr, showTally, timer: { pollId, startedAt, seconds } | null, changedAt }.
// Only the console writes it; the projector listens. Phones never read it.
export function onScreen(cb, onError) {
  return onSnapshot(doc(db, "config", "screen"), { includeMetadataChanges: true }, (snap) => {
    cb(snap.exists() ? snap.data() : null, snap);
  }, (e) => { if (onError) onError(e); else console.error(e); });
}
export async function setScreen(patch) {
  await setDoc(doc(db, "config", "screen"), { ...patch, changedAt: serverTimestamp() }, { merge: true });
}

// ---- attendance (meetings/{m}/attendance/{slug}) ---------------------------------
// A check-in is a claim made with the shared ED password: who said they are at
// the meeting, in the room or remote. Leadership can add someone ("Present, no
// phone") or remove a mistaken check-in. It is a record for the minutes, never
// a lock: voting never needs it.
const attendanceCol = (m) => collection(db, "meetings", m, "attendance");
export function onAttendance(meetingId, cb, onError) {
  return onSnapshot(attendanceCol(meetingId), (snap) => {
    cb(snap.docs.map((d) => ({ id: d.id, ...d.data() })));
  }, (e) => { if (onError) onError(e); else console.error(e); });
}
// A transaction, like castVote: with no signal it fails at once and is never
// queued, so "Not sent" on the phone is true (a plain write would be sent later).
export async function checkIn(meetingId, person, mode, sessionId) {
  const ref = doc(db, "meetings", meetingId, "attendance", person.slug);
  await runTx(async (tx) => {
    await tx.get(ref);
    tx.set(ref, { name: String(person.name).slice(0, 200), slug: person.slug, mode, sessionId, at: serverTimestamp() });
  });
}
export async function addAttendance(meetingId, person, mode, note) {
  const b = writeBatch(db);
  const d = { name: String(person.name).slice(0, 200), slug: person.slug, mode, by: "leadership", at: serverTimestamp() };
  if (note) d.note = String(note).slice(0, 300);
  b.set(doc(db, "meetings", meetingId, "attendance", person.slug), d);
  const logId = writeLog(b, { action: "attendance", meetingId, text: `Added to attendance: ${person.name} (${mode === "remote" ? "remote" : "in the room"})` });
  await commitLogged(b, logId);
}
export async function removeAttendance(meetingId, slug, name) {
  const b = writeBatch(db);
  b.delete(doc(db, "meetings", meetingId, "attendance", slug));
  const logId = writeLog(b, { action: "attendance", meetingId, text: `Removed from attendance: ${name || slug}` });
  await commitLogged(b, logId);
}
// { server: true }: never the local cache, so a failed read throws (the
// meeting's Excel stops rather than leave anyone out, voting-23).
export async function getAttendanceOnce(meetingId, opts = {}) {
  const snap = await (opts.server ? getDocsFromServer : getDocs)(attendanceCol(meetingId));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() }));
}
// One ballot, from the server ("Check my recorded vote": 1 read).
export async function getOwnBallot(pollId, slug) {
  const s = await getDocFromServer(doc(db, "polls", pollId, "votes", slug));
  return s.exists() ? { id: s.id, ...s.data() } : null;
}
// The phone's own ballot, live, while the motion is open and this phone holds a
// receipt for it (voting-21): cb(ballot or null, snap). A refusal goes to
// onError (normal once the motion closes: closed ballots are Admin only).
export function onOwnBallot(pollId, slug, cb, onError) {
  return onSnapshot(doc(db, "polls", pollId, "votes", slug), { includeMetadataChanges: true }, (snap) => {
    cb(snap.exists() ? { id: snap.id, ...snap.data() } : null, snap);
  }, (e) => { if (onError) onError(e); else console.warn(e); });
}
// The board, read once from the server (a phone coming back to the page).
export async function getLiveOnce() {
  const s = await getDocFromServer(liveRef());
  return s.exists() ? s.data() : null;
}

// ---- the voter page's reads ------------------------------------------------------
// "Show earlier results": one read of config/history (null if it does not exist yet).
// A motion's status, read once from the server ("open", "closed", ...; "missing"
// if it is gone), or null on any error. The ED account may read every motion, so a
// phone can tell "voting closed" from any other refusal (voting-21).
export async function pollStatusNow(pollId) {
  try {
    const s = await getDocFromServer(pollRef(pollId));
    return s.exists() ? String(s.data().status || "") || null : "missing";
  } catch (e) { return null; }
}
export async function getHistoryOnce() {
  const s = await getDoc(historyRef());
  return s.exists() ? s.data() : null;
}
// Count a closed motion once from its ballots (a result that is late, or an
// old motion without one): the motion (its rule and frozen categories) and its
// ballots from the server, counted exactly as the console saves it.
export async function countOnce(pollId, pollData) {
  const p = pollData || (await getDoc(pollRef(pollId))).data();
  if (!p) return null;
  if (p.status === "closed" && p.result) return p.result;
  const votes = await getVotesFromServer(pollId);
  return computeResult({ id: pollId, ...p }, votes, countCtx());
}

// ---- voter action ----------------------------------------------------------
// Stores ONE row per name per poll (clean tally), but tracks every submission
// so leadership can flag duplicates. Re-voting from the SAME device = changing
// your mind. The same name from a DIFFERENT device = flagged for review.
// A question or election ballot also has `picks` (option ids, in the
// question's option order, so the same picks in another order is not a new
// submission); its choice is "pick" or "abstain". A motion ballot never has picks.
// Returns the ballot's submission count.
//
// Last tap wins (voting-21): opts.isLatest() says whether this send is still
// the phone's newest tap. An older one stops with code "superseded" and writes
// nothing, checked before and after its read, and again on every retry, so it
// can never land after a newer tap. Two of the phone's own sends that overlap
// can also see the rules refuse the one whose read was overtaken: the newest
// then tries again, reading what is stored now. Without isLatest every send
// counts as the newest.
export async function castVote({ pollId, name, slug, group, weight, isWriteIn, choice, sessionId, picks }, opts = {}) {
  const isLatest = typeof opts.isLatest === "function" ? opts.isLatest : null;
  const superseded = () => Object.assign(new Error("A newer vote from this phone replaces this one."), { code: "superseded" });
  const ref = doc(db, "polls", pollId, "votes", slug);
  const pRef = pollRef(pollId);
  const hasPicks = Array.isArray(picks);
  const once = () => runTx(async (tx) => {
    if (isLatest && !isLatest()) throw superseded();
    const snap = await tx.get(ref);
    if (isLatest && !isLatest()) throw superseded();
    if (!snap.exists()) {
      const b = {
        name, slug, group, weight, isWriteIn: !!isWriteIn, choice,
        sessionIds: [sessionId], submissionCount: 1, flagged: false,
        firstAt: serverTimestamp(), lastAt: serverTimestamp(),
      };
      if (hasPicks) b.picks = picks;
      tx.set(ref, b);
      tx.update(pRef, { voteCount: increment(1) });   // distinct-voter count: edit lock
      return 1;
    }
    const d = snap.data();
    const sessions = d.sessionIds || [];
    const sessionIds = sessions.includes(sessionId) ? sessions : [...sessions, sessionId];
    // re-tapping the SAME choice (and picks) is a no-op for the count
    const changed = d.choice !== choice || (hasPicks && JSON.stringify(d.picks || []) !== JSON.stringify(picks));
    const count = (d.submissionCount || 1) + (changed ? 1 : 0);
    const u = { choice, submissionCount: count, sessionIds, flagged: sessionIds.length > 1, lastAt: serverTimestamp() };
    if (hasPicks) u.picks = picks;
    tx.update(ref, u);
    return count;
  });
  // A refusal can also come from another device changing this name's ballot
  // at the same moment (voting-21): the rules check a change against the
  // ballot as stored, so the slower writer's counts were out of date. Every
  // caller now tries again from a fresh read, which rebuilds them: up to two
  // more tries, enough for three devices on one name at once. A closed motion
  // refuses every time, and that is thrown as before.
  for (let attempt = 1; ; attempt++) {
    try { return await once(); }
    catch (e) {
      if (e && e.code === "superseded") throw e;
      if (isLatest && !isLatest()) throw superseded();
      if (attempt >= 3 || classify(e) !== "refused") throw e;
    }
  }
}

// ---- change log (log/{id}) -----------------------------------------------------
// Every leadership action that changes a result, or what is open, writes one
// entry in the same batch or transaction. Entries cannot be edited. "by" is the
// name typed on this laptop (not checked). Reasons are kept with the record.
let byName = "";
export function setLogName(n) { byName = String(n || "").trim().slice(0, 80); }
export function writeLog(batchOrTx, entry, id) {
  const ref = id ? doc(logCol(), id) : doc(logCol());
  const e = { at: serverTimestamp(), ...entry };
  if (e.pollId && !e.meetingId) {
    const p = knownPolls.find((x) => x.id === e.pollId);
    if (p && p.meetingId) e.meetingId = p.meetingId;
  }
  if (e.text) e.text = String(e.text).slice(0, 200);
  if (e.reason) e.reason = String(e.reason).slice(0, 1000);
  if (byName && !e.by) e.by = byName;
  Object.keys(e).forEach((k) => { if (e[k] === undefined) delete e[k]; });
  batchOrTx.set(ref, e);
  return ref.id;
}
// ---- answers lost on the way back (voting-22, G59) ----------------------------
// A change can land on the server while its answer is lost (Wi-Fi drops,
// the laptop roams). Firebase then sends a batch again, and its change-log
// entry is already there, so the rules refuse the copy (an entry is never
// edited) although the change was made; a transaction is run again, and that
// run sees its own change (Open: "changed", Close: "already closed"). Before
// saying an action failed, the console looks for its log entry (an id made on
// this laptop) on the server: a batch or a transaction is all or nothing, so
// if the entry is there, the whole change landed.
const newLogId = () => doc(logCol()).id;
async function landedByLog(logId) {
  if (!logId) return false;
  try { return (await getDocFromServer(doc(logCol(), logId))).exists(); } catch (e) { return false; }
}
// A batch that writes a log entry (logId: that entry's id).
async function commitLogged(b, logId) {
  try { await b.commit(); }
  catch (e) {
    if (classify(e) === "refused" && (await landedByLog(logId))) return;
    throw e;
  }
}
// A transaction that writes a log entry: run(logId) writes that entry with
// this id on every run, so a run after a lost answer can never add a second
// entry (the rules refuse it), and a refusal or a "why" (other than
// "loading") is checked against the server. Returns run's value, or LANDED.
const LANDED = "landed";
async function loggedTx(run) {
  const logId = newLogId();
  try { return await run(logId); }
  catch (e) {
    const why = e && e.why;
    if (((why && why !== "loading") || classify(e) === "refused") && (await landedByLog(logId))) return LANDED;
    throw e;
  }
}
export async function getRecentLog(n = 50) {
  const snap = await getDocs(query(logCol(), orderBy("at", "desc"), limit(n)));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() }));
}
// What a log entry keeps of a saved result (numbers only).
function resultSummary(r) {
  if (!r) return null;
  return { outcome: r.outcome, weight: r.weight, count: r.count, quorumCount: r.quorumCount,
    quorumNeeded: r.quorumNeeded, eligible: r.eligible, rule: r.rule };
}

// ---- admin actions ---------------------------------------------------------
// choice (questions and elections): { kind: "choice", style, options: [{id, label}], seats }.
export async function addPoll(text, threshold, meetingId, amends, choice) {
  assertLoaded();     // its place on the agenda comes from the motions
  // A main motion goes after every main motion of the meeting, an amendment
  // that came on without its motion included (fix round 4).
  const siblings = knownPolls.filter((p) => (meetingId ? p.meetingId === meetingId : !p.meetingId) && (p.amends || null) === (amends || null));
  const order = (amends ? siblings.reduce((m, p) => Math.max(m, Number(p.order) || 0), -1) : agendaEnd(knownPolls, meetingId || null, null)) + 1;
  const ref = doc(pollsCol());
  const d = {
    text: text.trim(), order, status: "draft", voteCount: 0, archived: false, deleted: false,
    threshold: threshold || (settings && settings.threshold) || "majority",
    createdAt: serverTimestamp(),
  };
  if (meetingId) d.meetingId = meetingId;
  if (amends) d.amends = amends;
  if (choice) Object.assign(d, choiceFields(choice));
  await setDoc(ref, d);
  return ref.id;
}

// A change to a motion's own fields, with the board patch it needs (for
// example new wording of the open motion) and, if given, a log entry.
// expect (voting-22; Archive and Trash): the status this console saw. A
// transaction reads the motion and refuses (why "changed") if the server has
// another, so an Archive or Trash from a laptop a step behind, or one that
// waited offline, never lands on a motion another laptop opened meanwhile.
// Without it (wording, Unarchive, Restore) a batch as before, so an edit
// never waits on the room's votes.
async function updateWithBoard(pollId, patch, log, expect) {
  const write = (w, logId) => {
    w.update(pollRef(pollId), patch);
    const id = log ? writeLog(w, log, logId) : null;
    patchBoard(w, live, buildBoard(simulate({ [pollId]: patch }), knownMeetings));
    return id;
  };
  if (expect !== undefined) {
    return loggedTx((logId) => boardTx(async (tx) => {
      await refuseIfChanged(tx, { [pollId]: expect });
      write(tx, logId);
    }));
  }
  return withBoard(async () => {
    const b = writeBatch(db);
    const logId = write(b);
    if (logId) await commitLogged(b, logId);
    else await b.commit();
  });
}
// Inside a transaction: each motion must still have the status this console
// saw ({ id: status }), else why "changed". Reads only these motions.
async function refuseIfChanged(tx, seen) {
  const ids = Object.keys(seen);
  const snaps = await Promise.all(ids.map((k) => tx.get(pollRef(k))));
  snaps.forEach((s, i) => {
    if (!s.exists() || s.data().status !== seen[ids[i]]) throw refusedWhy("changed");
  });
}
// The status this console has for a motion (its row), for that check.
const seenStatus = (id) => (knownPolls.find((x) => x.id === id) || {}).status || null;
export async function updatePoll(pollId, patch) {
  await updateWithBoard(pollId, patch, null);
}
const textOf = (id) => (knownPolls.find((x) => x.id === id) || {}).text;

// Archive = keep the motion + its votes for reference, but remove it from the
// active list and from voters' view. Reversible via unarchive. `alsoIds`: its
// amendments, in the same write, so none is left on the agenda without its
// motion (fix round 11). Each gets its own log entry.
// Archiving checks first that each motion still has the status this console
// saw (voting-22, updateWithBoard); Unarchive is a batch as before.
export async function setArchived(pollId, archived, alsoIds = []) {
  if (!alsoIds.length) {
    await updateWithBoard(pollId, { archived }, { action: archived ? "archive" : "unarchive", pollId, text: textOf(pollId) },
      archived ? seenStatus(pollId) : undefined);
    return;
  }
  const ids = [pollId, ...alsoIds.filter((k) => k !== pollId)];
  // The first motion's log entry is the one looked for after a lost answer.
  const write = (w, logId) => {
    const changes = {};
    const logIds = ids.map((k, i) => {
      w.update(pollRef(k), { archived });
      changes[k] = { archived };
      return writeLog(w, { action: archived ? "archive" : "unarchive", pollId: k, text: textOf(k) }, i === 0 ? logId : undefined);
    });
    patchBoard(w, live, buildBoard(simulate(changes), knownMeetings));
    return logIds[0];
  };
  if (archived) {
    await loggedTx((logId) => boardTx(async (tx) => {
      await refuseIfChanged(tx, Object.fromEntries(ids.map((k) => [k, seenStatus(k)])));
      write(tx, logId);
    }));
    return;
  }
  await withBoard(async () => {
    const b = writeBatch(db);
    await commitLogged(b, write(b));
  });
}

// An open motion with no ballot and no saved result (opened by mistake).
const openUnvoted = (d) => !!d && d.status === "open" && !((d.voteCount || 0) > 0) && !("result" in d);
// A change to a motion that is open with no vote yet: in the same write it goes
// back to a draft (fix round 10), so a motion in the Trash is never left open.
// Left open there, the next Open or End meeting would close it and save a
// result nobody voted, and Restore would put the vote back on every phone. A
// transaction reads the motion: a first ballot that lands meanwhile (it adds 1
// to voteCount in its own transaction) makes this refuse (why "voted") instead
// of hiding that ballot in the Trash (Restore then brings it back as it is).
// `rule` goes too: a draft follows today's settings. openedAt stays (the rules
// keep a server time once written).
async function asDraftAgain(pollId, patch, log, refuseVoted) {
  return loggedTx((logId) => withBoard(() => runTx(async (tx) => {
    const s = await tx.get(pollRef(pollId));
    const d = s.exists() ? s.data() : null;
    if (!d) throw Object.assign(new Error("gone"), { code: "not-found", notBoard: true });
    const reset = openUnvoted(d);
    if (refuseVoted && d.status === "open" && !reset) throw Object.assign(new Error("a vote arrived"), { code: "failed-precondition", why: "voted" });
    tx.update(pollRef(pollId), reset ? { ...patch, status: "draft", rule: deleteField() } : patch);
    writeLog(tx, log, logId);
    const next = { ...d, ...patch, ...(reset ? { status: "draft", rule: undefined } : {}) };
    patchBoard(tx, live, buildBoard(simulate({ [pollId]: next }), knownMeetings));
  })));
}
// Soft delete: moves a motion to the Trash (recoverable). Restore undoes it.
// An open motion goes only before its first vote, as a draft (asDraftAgain).
export async function trashPoll(pollId) {
  const p = knownPolls.find((x) => x.id === pollId) || {};
  const log = { action: "trash", pollId, text: textOf(pollId) };
  if (p.status === "open") return asDraftAgain(pollId, { deleted: true }, log, true);
  // Checked against the status this console saw (voting-22): a draft another
  // laptop opened meanwhile is never moved to the Trash from here.
  await updateWithBoard(pollId, { deleted: true }, log, p.status || null);
}
// Back in its old place. Its saved number was reserved while it was in the
// Trash, so it comes back under it, and no other number changes (voting-21).
// A motion an older console left open in the Trash with no vote comes back as
// a draft, never as a live vote (fix round 10).
export async function restorePoll(pollId) {
  const patch = { deleted: false };
  const p = knownPolls.find((x) => x.id === pollId) || {};
  const log = { action: "restore", pollId, text: textOf(pollId) };
  if (openUnvoted(p)) return asDraftAgain(pollId, patch, log, false);
  await updateWithBoard(pollId, patch, log);
}
// Permanent delete (from the Trash). One batch writes a "purge" log entry that
// keeps the saved result, and deletes the motion; its ballots go after it (the
// rules allow that only once the motion is gone). If the ballots step stops
// halfway, the next console load finishes it.
const PURGE_KEY = "mv_purge_pending";
function purgeList() { try { return JSON.parse(localStorage.getItem(PURGE_KEY) || "[]"); } catch (e) { return []; } }
function setPurgeList(l) { try { localStorage.setItem(PURGE_KEY, JSON.stringify(l)); } catch (e) { /* private mode */ } }
export async function purgePoll(pollId) {
  const p = knownPolls.find((x) => x.id === pollId) || {};
  // Never a motion still open (one an older page left open in the Trash):
  // close it first, so its votes are counted and kept (voting-22).
  if (p.status === "open") throw openRefusal();
  const b = writeBatch(db);
  // Its number goes in the log: once deleted, that number can go to another motion.
  const logId = writeLog(b, { action: "purge", pollId, text: p.text, before: { ...(resultSummary(p.result) || {}), number: p.number || null } });
  b.delete(pollRef(pollId));
  await commitLogged(b, logId);
  setPurgeList([...new Set([...purgeList(), pollId])]);
  await purgeBallots(pollId);
}
async function purgeBallots(pollId) {
  const vs = await getDocs(votesCol(pollId));
  await Promise.all(vs.docs.map((d) => deleteDoc(d.ref)));
  setPurgeList(purgeList().filter((x) => x !== pollId));
}
// Finish permanent deletes that stopped halfway (ballots left behind).
export async function finishPurges() {
  for (const id of purgeList()) {
    if (knownPolls.some((p) => p.id === id)) { setPurgeList(purgeList().filter((x) => x !== id)); continue; }
    try { await purgeBallots(id); } catch (e) { /* tried again next load */ }
  }
}

// Every physician's CURRENT category for a motion: the list today, write-ins
// who were given a category (they count toward quorum on an open motion, so
// they must be frozen too), and anyone else who has a ballot on it. This is
// what gets frozen on close, so "eligible" is the same just before and just
// after a close. It holds everyone who had points at close: a ballot that
// reaches the save without a frozen category was 0 points then, and is saved
// at 0 (commitResult, voting-23).
export function snapshotGroupsFor(votes) {
  const lockedGroups = {};
  currentRoster().forEach((p) => { lockedGroups[p.slug] = p.group; });
  grantedWriteins().forEach((slug) => { lockedGroups[slug] = overrideGroups[slug]; });
  (votes || []).forEach((v) => {
    const s = v.slug;
    if (s && !own(lockedGroups, s)) lockedGroups[s] = effectiveGroup(s);  // write-ins too
  });
  return lockedGroups;
}

// The write-ins on these ballots the review card should show (voting-23,
// G26), as a merge patch for config/roster.writeins. Never anyone on the list
// now (or matched with Same person).
// - A key the roster does not know yet: "new". A removed physician (roster.js
//   or added) who typed their name gets again: "removed", so the card offers
//   Restore (before voting-23 their 0-point vote was never shown).
// - "dismissed", voting on a later day than it was marked (no dismissedAt:
//   marked before voting-23) on a motion other than its first or last: back
//   to "new", again: "dismissed", lastPollId. Voting on through the meeting
//   it was marked in does not bring it back.
// - "added" (or added before voting-23, status left "new") and since taken
//   off the list: back to "new", again: "removed".
// A catch-up save (catchUp) only records keys never seen, as before. The
// first stored name and firstPollId are kept (a merge of these fields only).
function newWriteins(votes, pollId, opts = {}) {
  const out = Object.create(null);
  const today = localDate(Date.now());
  const listedOnce = (slug) => !!ROSTER_BY_SLUG[slug] || isAdded(slug);
  (votes || []).forEach((v) => {
    const slug = v.slug;
    if (!v.isWriteIn || !slug || own(out, slug) || rosterPerson(slug) || isSame(slug)) return;
    const w = own(writeinsSeen, slug) ? writeinsSeen[slug] : null;
    if (!w) {
      if (opts.catchUp && listedOnce(slug)) return;
      out[slug] = { name: String(v.name || slug).slice(0, 200), firstPollId: pollId, status: "new" };
      if (!opts.catchUp && isRemoved(slug) && listedOnce(slug)) out[slug].again = "removed";
      return;
    }
    if (opts.catchUp || pollId === w.firstPollId || pollId === w.lastPollId) return;
    if (w.status === "dismissed") {
      // Marked today (or just now: the server's time not back yet): not again.
      if (own(w, "dismissedAt") && (tsMillis(w.dismissedAt) === null || localDate(w.dismissedAt) === today)) return;
      out[slug] = { status: "new", again: "dismissed", lastPollId: pollId };
    } else if ((w.status === "added" || (w.status === "new" && !w.again && own(addedPeople, slug))) && isRemoved(slug)) {
      // (Added before voting-23 left the status "new": the card skips it until it votes again.)
      out[slug] = { status: "new", again: "removed", lastPollId: pollId };
    }
  });
  return out;
}

// Open one motion. Only one is open at a time: the console closes any other
// open motion first, with both steps of a normal close. Opening also
// UNARCHIVES: voters never see archived motions, so an archived motion left
// "open" would be invisible to them while leadership saw it as live.
// The first time a motion opens it keeps a copy of the counting rules
// (`rule`), so a later settings change never changes how it is counted.
// A closed motion is re-opened with reopenMotion (it needs a reason).
export async function openPoll(pollId) {
  const p = knownPolls.find((x) => x.id === pollId) || {};
  const patch = { status: "open", archived: false, openedAt: serverTimestamp() };
  // A motion made before it had a pass rule of its own shows "more in favour"
  // in its row, its Edit box and on the board: it opens with that rule, never
  // with today's default (voting-23, F273).
  if (!p.rule && p.kind !== "choice" && !p.threshold) patch.threshold = "majority";
  if (!p.rule) patch.rule = ruleFromSettings(settings, patch.threshold || p.threshold);
  if (p.meetingId) {
    // The meeting's full list (Trash and Archived too); opening unarchives it.
    const num = agendaNumbers(knownPolls.filter((x) => x.meetingId === p.meetingId).map((x) => (x.id === pollId ? { ...x, archived: false } : x)))[pollId];
    if (num && num !== p.number) patch.number = num;     // the agenda number, saved when it opens
  }
  // A motion in a meeting nobody has started: opening it starts the meeting
  // (same batch, with a "meeting" log entry), so phones and the projector see
  // it. Only one meeting is open at a time: the console ends any other first.
  const m = p.meetingId ? knownMeetings.find((x) => x.id === p.meetingId && !x.deleted) : null;
  const startIt = !!(m && m.status === "planned");
  if (startIt && knownMeetings.some((x) => x.status === "open" && !x.deleted && x.id !== m.id)) {
    throw Object.assign(new Error("another meeting is open"), { code: "failed-precondition", why: "meeting-open" });
  }
  // One transaction (voting-22) that reads the board, the motion and, only if
  // the board names another open motion, that motion, from the server. The
  // motion must still have the status this console saw (why "changed"), and
  // no other motion may still be open (why "other-open": a laptop that had not
  // heard of another laptop's Open). It fails at once offline, so an Open is
  // never saved up to land later, and of two laptops pressing Open at once
  // only one wins. With a meeting nobody has started, it reads the meeting
  // too: it is started (with its time and log entry) only if it is still
  // planned, so two laptops never start it twice.
  const seen = p.status || "draft";
  await loggedTx((logId) => boardTx(async (tx, board) => {
    const ps = await tx.get(pollRef(pollId));
    if (!ps.exists() || ps.data().status !== seen || ps.data().deleted === true) throw refusedWhy("changed");
    await refuseOtherOpen(tx, board, pollId);
    // Starting its meeting: never while another meeting is open on the server
    // (voting-22), which this laptop may not have heard of yet.
    if (startIt) await refuseOtherMeeting(tx, board, m.id);
    const ms = startIt ? await tx.get(meetingRef(m.id)) : null;
    const stillPlanned = !!ms && ms.exists() && ms.data().status === "planned";
    tx.update(pollRef(pollId), patch);
    writeLog(tx, { action: "open", pollId, text: p.text }, logId);
    if (stillPlanned) {
      tx.update(meetingRef(m.id), { status: "open", startedAt: serverTimestamp() });
      writeLog(tx, { action: "meeting", meetingId: m.id, text: `Meeting started: ${m.title || ""}` });
    }
    const meetings = startIt
      ? simulateMeetings({ [m.id]: ms.exists() ? { ...ms.data(), ...(stillPlanned ? { status: "open", startedAt: Date.now() } : {}) } : {} })
      : knownMeetings;
    patchBoard(tx, live, buildBoard(simulate({ [pollId]: { ...patch, openedAt: null } }), meetings));
  }));
}

// Close, step 1: freeze the motion. From this moment the rules refuse every
// voter write, so the ballots cannot change. `closeOfOpenedAt` names the
// opening this close is for, so a close that waited offline can never land on
// a motion that was re-opened since. lockedGroups: today's categories plus
// every slug in the open motion's live ballot list.
// A transaction that reads only the board (voters never write it, so no
// contention with their votes): it clears `open` only if the open motion is
// this one, and leaves the board alone if it already shows this motion closed
// by another laptop. A transaction fails at once offline instead of queuing.
export async function closeMotion(pollId, seen) {
  const p = knownPolls.find((x) => x.id === pollId) || {};
  // Already closed (by another laptop): stop here. The rules refuse a second
  // close too, so a close that waited offline cannot land on a closed motion.
  if (p.status === "closed") throw Object.assign(new Error("already closed"), { code: "failed-precondition", why: "closed" });
  const lockedGroups = snapshotGroupsFor(seen && seen.votes);
  // A run after a lost answer finds the board showing it closed: this
  // laptop's own close, which landed (loggedTx), is not "already closed".
  const r = await loggedTx((logId) => withBoard(() => runTx(async (tx) => {
    const ls = await tx.get(liveRef());
    if (!ls.exists()) throw notFound("board");
    const cur = ls.data();
    // The motion's meeting as the server has it now (is it the board's meeting?).
    const md = p.meetingId ? await tx.get(meetingRef(p.meetingId)) : null;
    const meetingsNow = md && md.exists() ? simulateMeetings({ [p.meetingId]: md.data() }) : knownMeetings;
    tx.update(pollRef(pollId), {
      status: "closed", closedAt: serverTimestamp(),
      closeOfOpenedAt: seen && seen.openedAt !== undefined ? seen.openedAt : (p.openedAt === undefined ? null : p.openedAt),
      lockedGroups,
    });
    writeLog(tx, { action: "close", pollId, text: p.text }, logId);
    const isOpenHere = cur.open && cur.open.id === pollId;
    // The board (read in this transaction) already shows it closed: another
    // laptop closed it. Stop: nothing is written.
    if (cur.results && cur.results[pollId] && !isOpenHere) throw Object.assign(new Error("already closed"), { code: "failed-precondition", why: "closed" });
    // Only this motion's part of the board is written, from the board read in
    // this transaction: this laptop's list of motions may be a second behind,
    // and must never write its older copy of another motion back.
    const mine = boardFrom(simulate({ [pollId]: { status: "closed", closedAt: null, lockedGroups } }), { justClosed: pollId, now: Date.now() }, meetingsNow);
    const ops = [];
    if (isOpenHere) ops.push([["open"], null]);              // never clears another motion's open
    // The projector shows the verdict of the motion closed last only while
    // voters can see it (board.js, voting-22): one closed in the Trash (an
    // older page left it open there) leaves the projector waiting.
    ops.push([["lastClosedId"], p.deleted || p.archived ? null : pollId]);
    if (mine.results[pollId]) {
      ops.push([["results", pollId], { ...mine.results[pollId], closedAt: serverTimestamp() }]);
      // Without meetings the board shows one day: entries (as the board has
      // them) from another day go to past results.
      if (!cur.meeting && !knownMeetings.length) {
        const today = localDate(Date.now());
        Object.entries(cur.results || {}).forEach(([id, e]) => {
          if (id !== pollId && tsMillis(e.closedAt) !== null && localDate(e.closedAt) !== today) ops.push([["results", id], undefined]);
        });
      }
    }
    writeOps(tx, ops);
  })));
  return r === LANDED ? undefined : r;
}

// Close, step 2: count what the server froze and save it once. The ballots are
// read from the server (never the local cache) and counted inside a
// transaction that re-reads the motion: it must still be closed, have no
// result, and have the same closing time as before counting.
// Returns "saved" or "skipped" (already saved, or not closed).
export async function saveResult(pollId, opts = {}) {
  const before = await getDocFromServer(pollRef(pollId));
  if (!before.exists()) return "skipped";
  const b0 = before.data();
  if (b0.status !== "closed" || b0.result) return "skipped";
  const votes = await getVotesFromServer(pollId);
  try {
    return await commitResult(pollId, votes, b0, { savedBy: "close", mergeMissing: true, ...opts });
  } catch (e) {
    // Two saves of the same result at once (Try again, a second laptop, or
    // Re-open's save first): the rules refuse the one that comes second,
    // because a result is saved once. If a result is there now, this save's
    // goal is reached (voting-22, G59).
    if (classify(e) === "refused") {
      try {
        const s = await getDocFromServer(pollRef(pollId));
        if (s.exists() && s.data().result) return "skipped";
      } catch (e2) { /* the refusal stands */ }
    }
    throw e;
  }
}
// The transaction that saves a result. mergeMissing (a normal close): ballots
// that landed after the in-memory list are added to the frozen categories
// before counting, at the 0 points they had when voting stopped (voting-23):
// the close froze everyone who had points then (the whole list and write-ins
// given a category, snapshotGroupsFor), so a key still missing was a removed
// person or a write-in. A category given between the close and a late save
// (no connection, another laptop) never reaches a closed motion. Catch-up
// never adds any, so what an old motion shows today is exactly what is saved.
function commitResult(pollId, votes, b0, opts) {
  return runTx(async (tx) => {
    const snap = await tx.get(pollRef(pollId));
    const ls = await tx.get(liveRef());
    if (!snap.exists()) return "skipped";
    const p = snap.data();
    if (p.status !== "closed" || p.result || !sameTime(p.closedAt, b0.closedAt)) return "skipped";
    const patch = {};
    if (!p.lockedGroups) patch.lockedGroups = snapshotGroupsFor(votes);
    else if (opts.mergeMissing) {
      const groups = { ...p.lockedGroups };
      let added = false;
      votes.forEach((v) => { if (v.slug && !own(groups, v.slug)) { groups[v.slug] = isRemoved(v.slug) ? "removed" : "writein"; added = true; } });
      if (added) patch.lockedGroups = groups;
    }
    const counted = opts.savedBy === "catch-up" ? p : { ...p, ...patch };
    const result = { ...computeResult({ id: pollId, ...counted }, votes, countCtx()),
      closedAt: p.closedAt === undefined ? null : p.closedAt, savedAt: serverTimestamp(), savedBy: opts.savedBy };
    if (opts.quorumNote) result.quorumNote = opts.quorumNote;
    patch.result = result;
    tx.update(pollRef(pollId), patch);
    // The board shows it: fill in its result there too (only that one field).
    if (ls.exists() && ls.data().results && ls.data().results[pollId]) {
      // Option labels now live in the result: the entry's own copy goes.
      const args = [new FieldPath("results", pollId, "result"), result];
      if ("options" in ls.data().results[pollId]) args.push(new FieldPath("results", pollId, "options"), deleteField());
      tx.update(liveRef(), ...args, "changedAt", serverTimestamp());
    }
    const wi = newWriteins(votes, pollId, { catchUp: opts.savedBy === "catch-up" });
    if (Object.keys(wi).length) tx.set(rosterRef(), { writeins: wi }, { merge: true });
    if (opts.log) writeLog(tx, opts.log);
    return "saved";
  });
}

// Catch-up: motions closed before results were saved (no `result` and no
// `closedAt`; archived and trashed too) get their result saved now, counted
// exactly as the screen shows them (LEGACY_RULE, their frozen categories if
// they have them, else today's list including write-ins given a category).
// Also the write-in quorum check (M2): a write-in given a category who did
// not vote was left out of the frozen categories of motions closed before this
// fix, so quorum may have been counted too low there. Only motions where the
// quorum outcome (met or not) could differ are flagged; their results are
// saved exactly as shown, with a note.
// Returns { saved, flagged: [ids] }.
export async function saveMissingResults(polls) {
  const todo = polls.filter((p) => p.status === "closed" && !p.result && (p.closedAt === undefined || p.closedAt === null) && !p._pending);
  if (!todo.length) return { saved: 0, flagged: [] };
  const ballots = new Map();
  for (const p of todo) ballots.set(p.id, await getVotesFromServer(p.id));
  // Candidates: people who were, or may have been, a write-in given a category.
  const cand = new Set();
  ballots.forEach((vs) => vs.forEach((v) => { if (v.isWriteIn && v.slug && !ROSTER_BY_SLUG[v.slug]) cand.add(v.slug); }));
  Object.keys(overrideGroups).forEach((slug) => { if (!ROSTER_BY_SLUG[slug] && !addedPeople[slug]) cand.add(slug); });
  const flagged = [];
  for (const p of todo) {
    if (!p.lockedGroups) continue;
    const r = computeResult(p, ballots.get(p.id), countCtx());
    const rule = ruleFor(p, settings);
    const extra = [...cand].filter((s) => !own(p.lockedGroups, s) && weightIn(rule, effectiveGroup(s)) > 0).length;
    if (extra && r.quorumCount >= r.quorumNeeded && r.quorumCount < quorumNeededFor(r.eligible + extra, rule.quorumPercent)) flagged.push(p.id);
  }
  const note = flagged.length
    ? `Please check: ${flagged.length} earlier motion${flagged.length === 1 ? "" : "s"} may have counted quorum too low, and the quorum outcome could have been different.`
    : "No earlier motion's result could have been changed by the write-in quorum fix.";
  let saved = 0;
  for (const p of todo) {
    const log = saved === 0 ? { action: "catch-up", text: `Saved the results of ${todo.length} earlier motion${todo.length === 1 ? "" : "s"}. ${note}`.slice(0, 200),
      reason: note, after: { motions: todo.length, flagged } } : null;
    const before = await getDocFromServer(pollRef(p.id));
    if (!before.exists()) continue;
    const r = await commitResult(p.id, ballots.get(p.id), before.data(), { savedBy: "catch-up", quorumNote: flagged.includes(p.id) ? "writein-fix" : null, log });
    if (r === "saved") saved += 1;
  }
  return { saved, flagged };
}
// Catch-up of agenda numbers (voting-21): opened motions in a meeting whose
// number on the agenda is not the one saved (count.js numbersToSave: none
// saved, or a number saved twice by older data) get it saved, so it never
// changes again. Nothing shown changes. One batch with one "catch-up" log
// entry (each motion's old and new number) and the board patch. The console
// runs it only once the load gate is open and nothing is pending, like
// saveMissingResults. Returns how many numbers were saved.
export async function saveMissingNumbers() {
  const rows = numbersToSave(knownPolls).filter((r) => !(knownPolls.find((p) => p.id === r.id) || {})._pending).slice(0, 400);
  if (!rows.length) return 0;
  const changes = Object.fromEntries(rows.map((r) => [r.id, { number: r.number }]));
  await withBoard(async () => {
    const b = writeBatch(db);
    rows.forEach((r) => b.update(pollRef(r.id), { number: r.number }));
    const logId = writeLog(b, { action: "catch-up", text: `Saved the agenda numbers of ${rows.length} earlier motion${rows.length === 1 ? "" : "s"}`,
      before: Object.fromEntries(rows.map((r) => [r.id, r.was])), after: Object.fromEntries(rows.map((r) => [r.id, r.number])) });
    patchBoard(b, live, buildBoard(simulate(changes), knownMeetings));
    await commitLogged(b, logId);
  });
  return rows.length;
}
// Re-open a closed motion ("closed by mistake"). Needs a reason, and the
// result saved first (so the earlier count is never lost): it moves to
// priorResults, and the frozen categories go into the log entry's "before"
// (the saved result keeps totals only). The motion keeps its counting rules.
// Refused on a motion already replaced by a re-vote.
export async function reopenMotion(pollId, reason) {
  const cur = await getDocFromServer(pollRef(pollId));
  if (cur.exists() && cur.data().status === "closed" && !cur.data().result) await saveResult(pollId);
  // A run after a lost answer finds the motion open again ("skipped"): if its
  // log entry is on the server, this laptop's re-open landed (voting-22, G59).
  const r = await loggedTx(async (logId) => {
    const out = await reopenTx(pollId, reason, logId);
    return out === "skipped" && (await landedByLog(logId)) ? "reopened" : out;
  });
  return r === LANDED ? "reopened" : r;
}
function reopenTx(pollId, reason, logId) {
  return withBoard(() => runTx(async (tx) => {
    const snap = await tx.get(pollRef(pollId));
    const ls = await tx.get(liveRef());
    if (!snap.exists()) throw Object.assign(new Error("gone"), { code: "not-found", notBoard: true });
    if (!ls.exists()) throw notFound("board");
    const p = snap.data();
    if (p.status !== "closed") return "skipped";
    if (p.supersededBy) throw Object.assign(new Error("replaced"), { code: "failed-precondition", why: "replaced" });
    // Moved to the Trash meanwhile (another laptop): never a vote nobody can see (voting-22).
    if (p.deleted === true) throw refusedWhy("changed");
    if (!p.result) throw Object.assign(new Error("not saved"), { code: "failed-precondition", why: "unsaved" });
    // Its meeting has ended, maybe on another laptop a moment ago (voting-23,
    // F438): never re-opened, so that meeting's count and minutes stay as
    // they were. Re-vote starts a fresh vote in today's meeting instead.
    const md = p.meetingId ? await tx.get(meetingRef(p.meetingId)) : null;
    if (md && md.exists() && md.data().status === "closed" && md.data().deleted !== true) throw refusedWhy("meeting-ended");
    // Another laptop opened a motion this one has not heard of (voting-22).
    await refuseOtherOpen(tx, ls.data(), pollId);
    writeLog(tx, { action: "reopen", pollId, text: p.text, reason,
      before: { ...resultSummary(p.result), lockedGroups: p.lockedGroups || {} }, after: null }, logId);
    const priorResults = [...(p.priorResults || []), p.result];
    tx.update(pollRef(pollId), {
      status: "open", archived: false, openedAt: serverTimestamp(),
      result: deleteField(), lockedGroups: deleteField(),
      priorResults, reopenCount: (p.reopenCount || 0) + 1, lastLog: logId,
    });
    // Only this motion's part of the board, from the board read here (see closeMotion).
    const cur = ls.data();
    // (any other motion this laptop still thinks is open is left out: the
    // console closed it first, and the board read here is what counts)
    const sim = boardFrom(simulate({ [pollId]: { ...p, status: "open", archived: false, result: undefined, lockedGroups: undefined, priorResults, reopenCount: (p.reopenCount || 0) + 1 } })
      .map((x) => (x.id !== pollId && x.status === "open" ? { ...x, status: "draft" } : x)));
    const ops = [[["open"], sim.open && sim.open.id === pollId ? sim.open : null]];
    if (cur.results && cur.results[pollId]) ops.push([["results", pollId], undefined]);
    // The latest closed motion, by the same rule the board is built with (it
    // may be one no longer on the board, from an earlier day).
    const last = sim.lastClosedId === undefined ? null : sim.lastClosedId;
    if ((cur.lastClosedId === undefined ? null : cur.lastClosedId) !== last) {
      ops.push([["lastClosedId"], last]);
      // Without meetings the board shows the latest day: when the motion that
      // closed last re-opens, an earlier day's motions come back. Only entries
      // the board lacks are added; entries already there are never touched.
      if (!cur.meeting && !knownMeetings.length) {
        Object.entries(sim.results || {}).forEach(([id, e]) => {
          if (id !== pollId && !(cur.results && cur.results[id])) ops.push([["results", id], e]);
        });
      }
    }
    writeOps(tx, ops);
    return "reopened";
  }));
}

// The stored fields of a question or election.
export function choiceFields(c) {
  const options = c.options.map((o, i) => ({ id: o.id || `o${i + 1}`, label: String(o.label).trim().slice(0, 120) }));
  return { kind: "choice", style: c.style === "election" ? "election" : "question", options,
    optionIds: options.map((o) => o.id), seats: Math.max(1, Math.min(options.length - 1, Math.round(c.seats || 1))) };
}
// Run-off of a question nobody won with more than half: a new question with
// the leader and everyone level in second place (runoffPick, voting-23),
// linked like a re-vote (a "runoff" log entry).
export async function runoffMotion(pollId, reason) {
  const p = knownPolls.find((x) => x.id === pollId);
  if (!p || !p.result || p.result.kind !== "choice") throw Object.assign(new Error("not saved"), { code: "failed-precondition", why: "unsaved" });
  if (p.supersededBy) throw Object.assign(new Error("replaced"), { code: "failed-precondition", why: "replaced" });
  const pick = runoffPick(p);
  if (!pick) throw Object.assign(new Error("no run-off"), { code: "failed-precondition", why: "unsaved" });
  const top = pick.ids.map((id) => p.result.options.find((o) => o.id === id)).map((o) => ({ id: o.id, label: o.label }));
  reason = String(reason).slice(0, 1000);   // the log entry holds at most 1000 characters too
  const ref = doc(pollsCol());
  const copy = {
    text: p.text, order: (Number(p.order) || 0) + 0.5, status: "draft", voteCount: 0, archived: false, deleted: false,
    createdAt: serverTimestamp(), revoteOf: pollId, round: (p.round || 1) + 1, revoteReason: reason,
    threshold: "majority", ...choiceFields({ style: p.style, options: top, seats: 1 }),
  };
  if (p.meetingId) copy.meetingId = p.meetingId;   // right after the original; it never carries a number
  await linkCopy(pollId, ref.id, () => withBoard(async () => {
    const b = writeBatch(db);
    b.set(ref, copy);
    const logId = writeLog(b, { action: "runoff", pollId, text: p.text, reason, before: resultSummary(p.result), after: { newPollId: ref.id, options: pick.ids } });
    b.update(pollRef(pollId), { supersededBy: ref.id, lastLog: logId });
    patchBoard(b, live, buildBoard(simulate({ [pollId]: { supersededBy: ref.id } }), knownMeetings));
    await commitLogged(b, logId);
  }));
  return ref.id;
}
// A re-vote or run-off the rules refused, with the motion as the server has
// it now (voting-22, G59): another laptop re-opened it (why "reopened") or
// replaced it (why "replaced") a moment ago, before this laptop heard. Any
// other refusal stands (rules older than the page, for example).
async function linkCopy(pollId, newId, write) {
  try { await write(); }
  catch (e) {
    if (classify(e) !== "refused") throw e;
    let p = null;
    try { const s = await getDocFromServer(pollRef(pollId)); p = s.exists() ? s.data() : null; } catch (e2) { /* the refusal stands */ }
    const why = !p ? null : p.status !== "closed" ? "reopened" : p.supersededBy && p.supersededBy !== newId ? "replaced" : null;
    if (why) throw Object.assign(new Error(why), { code: "failed-precondition", why, cause: e });
    throw e;
  }
}

// A clean re-vote of a closed motion with a saved result (the normal way to
// contest one). One batch: a draft copy right after the original (same
// wording, editable before opening; it takes the next free number, so no
// number shown changes), linked both ways; a "revote" log entry;
// the board marks the original "Replaced by a re-vote". Returns the new id.
export async function revoteMotion(pollId, reason, meetingId) {
  const p = knownPolls.find((x) => x.id === pollId);
  if (!p || p.status !== "closed" || !p.result) throw Object.assign(new Error("not saved"), { code: "failed-precondition", why: "unsaved" });
  if (p.supersededBy) throw Object.assign(new Error("replaced"), { code: "failed-precondition", why: "replaced" });
  const ref = doc(pollsCol());
  const copy = {
    text: p.text, order: (Number(p.order) || 0) + 0.5, status: "draft", voteCount: 0, archived: false, deleted: false,
    createdAt: serverTimestamp(), revoteOf: pollId, round: (p.round || 1) + 1, revoteReason: String(reason).slice(0, 1000),
  };
  ["threshold", "amends", "meetingId", "kind", "options", "optionIds", "seats", "style"].forEach((k) => { if (p[k] !== undefined) copy[k] = p[k]; });
  // A motion with no pass rule of its own was counted by the one in its saved
  // result: the re-vote keeps that rule, never today's default (voting-23, F273).
  if (p.kind !== "choice" && !copy.threshold) {
    copy.threshold = (p.result.rule && p.result.rule.threshold) || (p.rule && p.rule.threshold) || "majority";
  }
  if (meetingId && meetingId !== p.meetingId) {
    // the original's meeting has ended: the re-vote goes to the open (or chosen) meeting
    copy.meetingId = meetingId; delete copy.amends;
    copy.order = agendaEnd(knownPolls, meetingId, null) + 1;
  }   // else right after the original (order + 0.5); the copy never carries a number
  await linkCopy(pollId, ref.id, () => withBoard(async () => {
    const b = writeBatch(db);
    b.set(ref, copy);
    const logId = writeLog(b, { action: "revote", pollId, text: p.text, reason, before: resultSummary(p.result), after: { newPollId: ref.id } });
    b.update(pollRef(pollId), { supersededBy: ref.id, lastLog: logId });
    patchBoard(b, live, buildBoard(simulate({ [pollId]: { supersededBy: ref.id } }), knownMeetings));
    await commitLogged(b, logId);
  }));
  return ref.id;
}

// Change history of one motion (one read of its entries, on demand), newest first.
export async function getLogFor(pollId) {
  const snap = await getDocs(query(logCol(), where("pollId", "==", pollId)));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() })).sort((a, b) => (tsMillis(b.at) || 0) - (tsMillis(a.at) || 0));
}
// How many years the change history is kept: the setting, never under 7.
export function keepYears() {
  const y = settings && Number.isInteger(settings.retentionYears) ? settings.retentionYears : 7;
  return Math.max(7, y);
}
// "Delete history older than N years": entries from before the day before the
// Nth anniversary of today (the rules check each one again, by calendar date),
// then one "history-purge" entry saying how many went. Returns the number deleted.
export async function purgeOldHistory() {
  const n = keepYears();
  const now = new Date();
  const cutoff = new Date(Date.UTC(now.getUTCFullYear() - n, now.getUTCMonth(), now.getUTCDate()) - 2 * 86400000);
  const snap = await getDocs(query(logCol(), where("at", "<", cutoff)));
  let deleted = 0;
  for (let i = 0; i < snap.docs.length; i += 400) {
    const b = writeBatch(db);
    snap.docs.slice(i, i + 400).forEach((d) => b.delete(d.ref));
    await b.commit();
    deleted += Math.min(400, snap.docs.length - i);
  }
  const b = writeBatch(db);
  const logId = writeLog(b, { action: "history-purge", text: `Deleted ${deleted} change-history entr${deleted === 1 ? "y" : "ies"} older than ${n} years` });
  await commitLogged(b, logId);
  return deleted;
}
// Change history of one meeting (its own entries and its motions'), newest
// first. { server: true }: never the local cache (as getAttendanceOnce).
export async function getLogForMeeting(meetingId, opts = {}) {
  const snap = await (opts.server ? getDocsFromServer : getDocs)(query(logCol(), where("meetingId", "==", meetingId)));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() })).sort((a, b) => (tsMillis(b.at) || 0) - (tsMillis(a.at) || 0));
}
// The latest entries, newest first; `after` (an entry from the last page) for "Show more".
export async function getLogPage(n = 50, after = null) {
  const mods = [orderBy("at", "desc")];
  if (after && after._snap) mods.push(startAfter(after._snap));
  mods.push(limit(n));
  const snap = await getDocs(query(logCol(), ...mods));
  return snap.docs.map((d) => ({ id: d.id, ...d.data(), _snap: d }));
}

// ---- sign-in problem reports (voting-17) ---------------------------------------
// A device that failed to sign in sends its own list once it is signed in
// (signin-guard.js). `lines`: one failure per line, "ISO-time page code". Never a
// password or a name. The rules keep the shape and size (signinReportOk).
const signinsCol = () => collection(db, "signins");
export function sendSignInReport(acct, lines, device) {
  return setDoc(doc(signinsCol()), {
    at: serverTimestamp(), acct, lines: String(lines).slice(0, 3000), device: String(device || "").slice(0, 300),
  });
}
// Admin: the latest reports, newest first. (Kept for the previous release's
// console; this one pages with getSignInPage.)
export async function getSignInReports(n = 30) {
  const snap = await getDocs(query(signinsCol(), orderBy("at", "desc"), limit(n)));
  return snap.docs.map((d) => ({ id: d.id, ...d.data() }));
}
// Admin: one page of reports, newest first; `after` (a report from the last page)
// for "Show more" (voting-23), like getLogPage.
export async function getSignInPage(n = 30, after = null) {
  const mods = [orderBy("at", "desc")];
  if (after && after._snap) mods.push(startAfter(after._snap));
  mods.push(limit(n));
  const snap = await getDocs(query(signinsCol(), ...mods));
  return snap.docs.map((d) => ({ id: d.id, ...d.data(), _snap: d }));
}

// Is a result saved for this motion (on the server)?
export async function resultSaved(pollId) {
  const s = await getDocFromServer(pollRef(pollId));
  return s.exists() && !!s.data().result;
}

// Why a close was refused, in plain words, from the motion as the server has it.
export async function whyCloseRefused(pollId, openedAtSeen) {
  if (await rulesNeedUpdate()) return DB_UPDATE_MSG;
  try {
    const s = await getDocFromServer(pollRef(pollId));
    if (!s.exists()) return "it was deleted";
    const p = s.data();
    if (p.status === "closed") return "it is already closed";
    // This laptop had no opening time yet (its Open had not reached the
    // server when Close was pressed): nothing was re-opened (voting-22, G59).
    if (openedAtSeen === null && p.status === "open" && tsMillis(p.openedAt) !== null) return "the opening had not reached the server yet. Try again";
    if (!sameTime(p.openedAt, openedAtSeen)) return "it was re-opened since";
  } catch (e) { /* fall through */ }
  return "the database refused it";
}

// Remove one ballot. `voteCount` is the DISTINCT-voter counter that drives the
// "voting started" edit lock and the purge confirmation, so it has to come back
// down with the ballot, otherwise it only ever ratchets up and both of those
// go wrong. Reading the ballot stops a double removal.
// Ballots of a closed motion are locked (the rules refuse this).
// Since voting-21 it writes a "remove-vote" change-log entry (whose vote, and
// what it said) in the same transaction; the voter's phone sees the ballot go.
// It reads only the ballot and takes the count down with increment(-1)
// (voting-21): every phone's first vote adds one to the motion, so a removal
// that read the motion lost the race to the room's votes on every try. The
// floor at 0 comes from the motion as this console last heard it; a motion it
// has not heard of yet is read in the transaction, as before.
export async function clearVote(pollId, voteId, name) {
  const pRef = pollRef(pollId);
  const known = knownPolls.find((p) => p.id === pollId);
  await runTx(async (tx) => {
    const snap = await tx.get(doc(db, "polls", pollId, "votes", voteId));
    if (!snap.exists()) return;                       // already gone
    let down = null;
    if (known) down = (Number(known.voteCount) || 0) > 0 ? increment(-1) : 0;
    else {
      const poll = await tx.get(pRef);
      if (poll.exists()) down = Math.max(0, ((poll.data().voteCount) || 0) - 1);
    }
    const v = snap.data();
    const who = String(v.name || name || voteId).slice(0, 80);
    tx.delete(doc(db, "polls", pollId, "votes", voteId));
    if (down !== null) tx.update(pRef, { voteCount: down });
    writeLog(tx, { action: "remove-vote", pollId, text: `Removed the vote of ${who}`, before: { name: who, choice: v.choice } });
  });
}

// ---- shared tally logic ----------------------------------------------------
// Category that applies to a vote IN THE CONTEXT OF A POLL:
//  • closed poll: the category FROZEN at close time (poll.lockedGroups), so
//    later privilege changes never rewrite a past result.
//  • open/draft: the CURRENT category (live), so mid-meeting fixes apply.
export function groupForVote(v, poll) {
  if (poll && poll.status === "closed" && poll.lockedGroups && own(poll.lockedGroups, v.slug))
    return poll.lockedGroups[v.slug];
  return effectiveGroup(v.slug);
}
export function weightForVote(v, poll) {
  const g = groupForVote(v, poll);
  return poll && (poll.rule || poll.result) ? weightIn(ruleFor(poll, settings), g) : (WEIGHTS[g] !== undefined ? WEIGHTS[g] : 0);
}

// Counting itself is pure and lives in count.js; db.js supplies the weights.
export function tally(votes, poll) {
  return tallyVotes(votes, (v) => weightForVote(v, poll));
}
export * from "./count.js?v=voting-24";

export { serverTimestamp, copyRule };
