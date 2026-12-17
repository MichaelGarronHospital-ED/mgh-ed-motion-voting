// ============================================================================
//  CONFIG — edit these values, then redeploy.
// ============================================================================

// ---- 1. Firebase ----------------------------------------------------------
// Paste the config object from your Firebase project here.
// (Firebase console → Project settings → "Your apps" → SDK setup & config)
export const firebaseConfig = {
  apiKey: "AIzaSyD1IvlP16tceVfwMUHEvrMrxKf5BVZIok0",
  authDomain: "ed-motion-voting-99b96.firebaseapp.com",
  projectId: "ed-motion-voting-99b96",
  storageBucket: "ed-motion-voting-99b96.firebasestorage.app",
  messagingSenderId: "121642121257",
  appId: "1:121642121257:web:5ef04d3e13f0b84983c438"
};

// ---- 2. Sign-in (the ED tools' shared passwords) ---------------------------
// Two shared Firebase accounts, one per password. The PASSWORDS are the shared
// secrets and live only in Firebase Authentication, never in this public file.
//   • Admin password (account leadership@): the Admin console.
//   • ED password: voting (remembered for a while, per browser).
// Each account is RECOGNISED by its uid (the account's fixed id, public, never
// changes), here and in firestore.rules: keep the two uids identical in both
// (a test checks). The emails are used ONLY to sign in; nobody types them and
// they are not inboxes. Never delete either account: a new one gets a new uid,
// and the rules and this file would refuse it until both are updated.
export const LEADER_UID = "3eigCLaK0RQ5PmVhxfDgI0qoYzQ2";
export const ED_UID = "CXyo7yciWpc78J1TQYRzrPpu77C3";
// The accounts' emails (addresses that can never be registered). The names keep
// "_NEW" from the email move: the live release's js/db.js imports them.
export const LEADER_EMAIL_NEW = "leadership@mgh-ed-voting.invalid";
export const ED_EMAIL_NEW = "ed@mgh-ed-voting.invalid";

// The ED password opens ANY of these forty accounts (twenty since voting-17, forty
// since voting-20). Google pauses an
// account after about 10 wrong passwords in a row (tested 2026-12-12: per account,
// not per network), so one shared account let a few people's wrong tries lock out
// the whole room (2026-12-11). Each device picks one at random and keeps it; if
// Google has paused it, the device tries others (db.js voterSignIn). The first is
// the original ed@ (phones signed in before this keep it). The others' uids were
// chosen when they were made (add-ed-accounts.py), so they are known here and in
// firestore.rules ahead of time; keep both lists identical (a test checks), and keep
// every account's password the ED password (the passwords page changes all forty).
// The list only grows: never remove an account, not even to undo a release. A
// device signed in on a removed account would be asked for the ED password again,
// and the password tools would stop changing its password while the published
// rules may still let it in (tests/test_accounts.py refuses a shorter list).
export const ED_ACCOUNTS = [
  { uid: ED_UID, email: ED_EMAIL_NEW },
  { uid: "ed-pool-1", email: "ed-1@mgh-ed-voting.invalid" },
  { uid: "ed-pool-2", email: "ed-2@mgh-ed-voting.invalid" },
  { uid: "ed-pool-3", email: "ed-3@mgh-ed-voting.invalid" },
  { uid: "ed-pool-4", email: "ed-4@mgh-ed-voting.invalid" },
  { uid: "ed-pool-5", email: "ed-5@mgh-ed-voting.invalid" },
  { uid: "ed-pool-6", email: "ed-6@mgh-ed-voting.invalid" },
  { uid: "ed-pool-7", email: "ed-7@mgh-ed-voting.invalid" },
  { uid: "ed-pool-8", email: "ed-8@mgh-ed-voting.invalid" },
  { uid: "ed-pool-9", email: "ed-9@mgh-ed-voting.invalid" },
  { uid: "ed-pool-10", email: "ed-10@mgh-ed-voting.invalid" },
  { uid: "ed-pool-11", email: "ed-11@mgh-ed-voting.invalid" },
  { uid: "ed-pool-12", email: "ed-12@mgh-ed-voting.invalid" },
  { uid: "ed-pool-13", email: "ed-13@mgh-ed-voting.invalid" },
  { uid: "ed-pool-14", email: "ed-14@mgh-ed-voting.invalid" },
  { uid: "ed-pool-15", email: "ed-15@mgh-ed-voting.invalid" },
  { uid: "ed-pool-16", email: "ed-16@mgh-ed-voting.invalid" },
  { uid: "ed-pool-17", email: "ed-17@mgh-ed-voting.invalid" },
  { uid: "ed-pool-18", email: "ed-18@mgh-ed-voting.invalid" },
  { uid: "ed-pool-19", email: "ed-19@mgh-ed-voting.invalid" },
  { uid: "ed-pool-20", email: "ed-20@mgh-ed-voting.invalid" },
  { uid: "ed-pool-21", email: "ed-21@mgh-ed-voting.invalid" },
  { uid: "ed-pool-22", email: "ed-22@mgh-ed-voting.invalid" },
  { uid: "ed-pool-23", email: "ed-23@mgh-ed-voting.invalid" },
  { uid: "ed-pool-24", email: "ed-24@mgh-ed-voting.invalid" },
  { uid: "ed-pool-25", email: "ed-25@mgh-ed-voting.invalid" },
  { uid: "ed-pool-26", email: "ed-26@mgh-ed-voting.invalid" },
  { uid: "ed-pool-27", email: "ed-27@mgh-ed-voting.invalid" },
  { uid: "ed-pool-28", email: "ed-28@mgh-ed-voting.invalid" },
  { uid: "ed-pool-29", email: "ed-29@mgh-ed-voting.invalid" },
  { uid: "ed-pool-30", email: "ed-30@mgh-ed-voting.invalid" },
  { uid: "ed-pool-31", email: "ed-31@mgh-ed-voting.invalid" },
  { uid: "ed-pool-32", email: "ed-32@mgh-ed-voting.invalid" },
  { uid: "ed-pool-33", email: "ed-33@mgh-ed-voting.invalid" },
  { uid: "ed-pool-34", email: "ed-34@mgh-ed-voting.invalid" },
  { uid: "ed-pool-35", email: "ed-35@mgh-ed-voting.invalid" },
  { uid: "ed-pool-36", email: "ed-36@mgh-ed-voting.invalid" },
  { uid: "ed-pool-37", email: "ed-37@mgh-ed-voting.invalid" },
  { uid: "ed-pool-38", email: "ed-38@mgh-ed-voting.invalid" },
  { uid: "ed-pool-39", email: "ed-39@mgh-ed-voting.invalid" },
];
export const ED_UIDS = ED_ACCOUNTS.map((a) => a.uid);

// The rules this page needs: firestore.rules answers rulesVersion/N for N up to
// its own number, and the console asks for this one on load (db.js
// rulesNeedUpdate), so rules older than the page show "needs a database update".
// A release whose page needs a rules change raises both, the rules first.
export const RULES_NEEDED = 23;

// ---- 3. Branding ----------------------------------------------------------
export const ORG_NAME = "MGH ED - Motion Voting";

// (Quorum is computed automatically as 50% of eligible voters — nothing to set.)
