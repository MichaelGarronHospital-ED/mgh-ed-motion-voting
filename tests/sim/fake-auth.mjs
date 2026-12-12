// Stand-in for firebase-auth.js in the stress test: every sign-in goes to the
// simulated Google (globalThis.__simGoogle, see run.mjs).
export function getAuth() { return {}; }
export function onAuthStateChanged() { return () => {}; }
export function signInWithEmailAndPassword(auth, email, password) { return globalThis.__simGoogle.signIn(email, password); }
export async function signOut() {}
