// Stand-in for Firebase Auth when the rules tests load js/db.js. The sign-in
// the rules see comes from the test context the test picks (see helpers.mjs).
// currentUser.getIdToken(): db.js checks the sign-in token before every
// transaction (voting-21). globalThis.__tokenFail = "network" makes it fail as
// Google answers with no connection; "hang" makes it never answer.
const user = {
  uid: "rules-test",
  getIdToken() {
    if (globalThis.__tokenFail === "hang") return new Promise(() => {});
    if (globalThis.__tokenFail === "network") {
      return Promise.reject(Object.assign(new Error("Firebase: Error (auth/network-request-failed)."),
        { name: "FirebaseError", code: "auth/network-request-failed" }));
    }
    return Promise.resolve("rules-test-token");
  },
};
export function getAuth() { return { get currentUser() { return user; } }; }
// db.js starts sign-in with initializeAuth since voting-23 (G82).
export function initializeAuth() { return getAuth(); }
export const indexedDBLocalPersistence = {}, browserLocalPersistence = {}, browserSessionPersistence = {};
export function onAuthStateChanged() { return () => {}; }
export async function signInWithEmailAndPassword() { throw new Error("no sign-in in rules tests"); }
export async function signOut() {}
