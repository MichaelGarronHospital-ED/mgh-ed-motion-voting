// In-memory stand-in for firebase-auth.js (module-compatible subset).
// A test can start the page already signed in (as if another tab had signed in)
// by setting window.__authInitial in an init script.
let current = window.__authInitial || null;
const watchers = [];
function emit() { watchers.forEach((cb) => cb(current)); }

// currentUser.getIdToken(): js/db.js refreshes the sign-in token before every
// transaction (voting-21). window.__tokenFail = true makes it fail as with no
// connection (auth/network-request-failed).
function withToken(u) {
  if (!u) return null;
  return { ...u, getIdToken: async () => {
    if (window.__tokenFail) { const e = new Error("Firebase: Error (auth/network-request-failed)."); e.code = "auth/network-request-failed"; throw e; }
    return "test-token";
  } };
}
export function getAuth() { return { __auth: true, get currentUser() { return withToken(current); } }; }
// js/db.js starts sign-in with initializeAuth and the browser's three storage
// kinds, without Google's popup helper (voting-23, G82). The stand-in keeps
// what it was given so a test can check it.
export const indexedDBLocalPersistence = { type: "LOCAL", __kind: "indexedDB" };
export const browserLocalPersistence = { type: "LOCAL", __kind: "localStorage" };
export const browserSessionPersistence = { type: "SESSION", __kind: "sessionStorage" };
export function initializeAuth(app, deps) {
  window.__authDeps = { persistence: ((deps && deps.persistence) || []).map((p) => p.__kind),
                        popupRedirectResolver: !!(deps && deps.popupRedirectResolver) };
  return getAuth();
}
// window.__authHold = true (an init script): the saved sign-in is not known
// until window.__auth.release(), as when Firebase is slow to start.
const held = [];
export function onAuthStateChanged(auth, cb) {
  watchers.push(cb);
  if (window.__authHold) { held.push(cb); return () => { const i = watchers.indexOf(cb); if (i >= 0) watchers.splice(i, 1); }; }
  // Like the real SDK, the first call comes after the caller's code has run
  // (Firebase first restores the saved sign-in), never during the subscribe.
  Promise.resolve().then(() => { if (watchers.includes(cb)) cb(current); });
  return () => { const i = watchers.indexOf(cb); if (i >= 0) watchers.splice(i, 1); };
}
export async function signInAnonymously() {
  current = { uid: "anon-" + Math.random().toString(36).slice(2, 8), isAnonymous: true, email: null };
  emit();
  return { user: current };
}
window.__signIns = [];   // every email a sign-in was tried with, in order
export async function signInWithEmailAndPassword(auth, email, password) {
  // The harness accepts whatever password the page sends; rule enforcement is not
  // modelled. window.__authReject = true makes every sign-in fail like a wrong
  // password, the way Firebase answers once email-enumeration protection is on.
  // window.__authOffline = true fails it like no connection.
  // window.__authErrorCode = "auth/..." fails it with that code (any other failure).
  // window.__accounts = { email: uid } (optional) says which emails exist right
  // now (before or after the account email move); any other email is refused
  // the same way as a wrong password.
  window.__lastPassword = password;
  window.__signIns.push(email);
  // window.__paused = [emails]: Google has paused these accounts (too many wrong passwords).
  if ((window.__paused || []).includes(email)) { const e = new Error("paused"); e.code = "auth/too-many-requests"; throw e; }
  // window.__notFound = [emails]: these accounts do not exist (with email-enumeration
  // protection off; with it on, Firebase answers like a wrong password).
  if ((window.__notFound || []).includes(email)) { const e = new Error("missing"); e.code = "auth/user-not-found"; throw e; }
  // window.__disabled = [emails]: these accounts are switched off in Firebase.
  if ((window.__disabled || []).includes(email)) { const e = new Error("disabled"); e.code = "auth/user-disabled"; throw e; }
  if (window.__authErrorCode) { const e = new Error("failed"); e.code = window.__authErrorCode; throw e; }
  if (window.__authOffline) { const e = new Error("offline"); e.code = "auth/network-request-failed"; throw e; }
  const bad = () => { const e = new Error("bad password"); e.code = "auth/invalid-credential"; return e; };
  // window.__refuse = [emails]: these accounts do not have this password (an
  // account left on an old password), answered like a wrong password.
  if (!password || window.__authReject || (window.__refuse || []).includes(email)) throw bad();
  // The two accounts' real uids (the same as js/config.js and firestore.rules;
  // test_accounts.py checks). The page recognises them by uid, never by email.
  let uid = email && email.startsWith("leadership") ? "3eigCLaK0RQ5PmVhxfDgI0qoYzQ2" : "CXyo7yciWpc78J1TQYRzrPpu77C3";
  const pool = /^ed-(\d+)@/.exec(email || "");          // voting-17/20: ed-1@ to ed-39@ are ed-pool-1 to 39
  if (pool) uid = `ed-pool-${pool[1]}`;
  if (window.__accounts) { uid = window.__accounts[email]; if (!uid) throw bad(); }
  window.__lastEmail = email;
  current = { uid, isAnonymous: false, email };
  emit();
  return { user: current };
}
export async function signOut() { current = null; emit(); }

window.__auth = { current: () => current, force: (u) => { current = u; emit(); },
  release: () => { window.__authHold = false; held.splice(0).forEach((cb) => { if (watchers.includes(cb)) cb(current); }); } };
