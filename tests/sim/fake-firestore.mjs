// Stand-in for firebase-firestore.js in the stress test. Only the sign-in report
// (setDoc on signins/) is called; it is counted and accepted.
const ok = () => Promise.resolve();
const obj = () => ({});
export const getFirestore = obj, collection = obj, doc = obj, query = obj, orderBy = obj, limit = obj,
  where = obj, startAfter = obj, serverTimestamp = obj, increment = obj, deleteField = obj;
export function setDoc() { globalThis.__simReports = (globalThis.__simReports || 0) + 1; return ok(); }
export const updateDoc = ok, deleteDoc = ok, getDocs = () => Promise.resolve({ docs: [] }),
  getDocFromServer = () => Promise.resolve({ exists: () => false, data: () => undefined }),
  getDocsFromServer = () => Promise.resolve({ docs: [] }),
  getDoc = () => Promise.resolve({ exists: () => false, data: () => undefined }),
  runTransaction = ok;
export function onSnapshot() { return () => {}; }
export function writeBatch() { return { set() {}, update() {}, delete() {}, commit: ok }; }
export class FieldPath { constructor(...p) { this.p = p; } }
