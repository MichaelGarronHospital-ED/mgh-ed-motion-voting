// Stand-in for firebase-firestore.js in the stress test. Only the sign-in report
// (setDoc on signins/) is called; it is counted and accepted. A report the rules
// would refuse (more than 30 lines, or over 3000 characters: firestore.rules
// signinReportOk) is counted as bad, and stress.mjs --check fails on it.
const ok = () => Promise.resolve();
const obj = () => ({});
export const getFirestore = obj, collection = obj, doc = obj, query = obj, orderBy = obj, limit = obj,
  where = obj, startAfter = obj, serverTimestamp = obj, increment = obj, deleteField = obj;
export function setDoc(ref, data) {
  globalThis.__simReports = (globalThis.__simReports || 0) + 1;
  const lines = data && typeof data.lines === "string" ? data.lines : "";
  if (!lines || lines.length > 3000 || lines.split("\n").length > 30 || !["ed", "leader"].includes(data.acct))
    globalThis.__simBadReports = (globalThis.__simBadReports || 0) + 1;
  return ok();
}
export const updateDoc = ok, deleteDoc = ok, getDocs = () => Promise.resolve({ docs: [] }),
  getDocFromServer = () => Promise.resolve({ exists: () => false, data: () => undefined }),
  getDocsFromServer = () => Promise.resolve({ docs: [] }),
  getDoc = () => Promise.resolve({ exists: () => false, data: () => undefined }),
  runTransaction = ok, waitForPendingWrites = ok;
export function onSnapshot() { return () => {}; }
export function writeBatch() { return { set() {}, update() {}, delete() {}, commit: ok }; }
export class FieldPath { constructor(...p) { this.p = p; } }
