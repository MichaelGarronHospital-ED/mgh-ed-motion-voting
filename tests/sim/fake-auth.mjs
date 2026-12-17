// Stand-in for firebase-auth.js in the stress test: every sign-in goes to the
// simulated Google (globalThis.__simGoogle, see run.mjs).
export function getAuth() { return {}; }
// db.js starts sign-in with initializeAuth since voting-23 (G82).
export function initializeAuth() { return {}; }
export const indexedDBLocalPersistence = {}, browserLocalPersistence = {}, browserSessionPersistence = {};
export function onAuthStateChanged() { return () => {}; }
export function signInWithEmailAndPassword(auth, email, password) { return globalThis.__simGoogle.signIn(email, password); }
export async function signOut() {}
