// ============================================================================
//  VOTER PAGE. Phones listen to two small documents: config/live (the board:
//  the open motion and this meeting's results) and config/roster (the name
//  list). Earlier results are one read of config/history, on a tap.
//  "You voted ..." comes from this phone's own record of what it sent. Since
//  voting-21 a phone also listens to ONE ballot: its own, while that motion is
//  open and it has voted on it, so it can say when Admin removed the vote or
//  another phone voted under the same name. Never anyone else's ballot, and
//  never after the motion closes. Coming back to the page (unlocked, back from
//  another app, back online) reads the board once from the server.
// ============================================================================
import { personSlug, nameProblem } from "./roster.js?v=voting-24";
import { ORG_NAME } from "./config.js?v=voting-24";
import {
  onLive, castVote, getSessionId, onRosterOverrides, resolvedPerson, currentRoster, rosterPerson,
  watchMember, voterSignIn, leaderSignOut, classify, withTimeout, getHistoryOnce,
  countOnce, outcomeWords, outcomeKind, localDate, tsMillis, checkIn, getOwnBallot,
  receiptCode, receiptCodeFull, receiptMatches, clockTime, isLeader, pollStatusNow, isLimit, LIMIT_MSG, DB_SILENT_MSG,
  leaveRefusedAccount, edRefusals, edAccepted, onOwnBallot, getLiveOnce, ownBallotState, rosterWriteins, isBusy,
  findPersonTyped, likelyPeople, nameMatches, tidyPersonName, isRemoved, listedPeople,
} from "./db.js?v=voting-24";
import { escapeHtml, labelOf, toast, icon, verdictHTML, stackedBar, fmt, choiceBars, siteAnswers, watchRelease, sayIfMixedPage } from "./util.js?v=voting-24";
import { signInGuard, holdButton, watchFilled, watchCapsLock, ED_WORDS } from "./signin-guard.js?v=voting-24";

sayIfMixedPage();   // a cached page of another release running this code says so (util.js)
const gate = signInGuard("ed", "vote");   // fewer wrong passwords reach Google (signin-guard.js)

document.title = ORG_NAME;
const app = document.getElementById("app");
const sessionId = getSessionId();

// ---- what a screen reader hears (voting-21) --------------------------------------
// #app is redrawn on every board or roster change, so nothing inside it is a
// live region (it would be read again on each redraw). Every message is said
// once, when it is new, from one line outside #app (#sr-say). It is emptied
// first and filled a moment later, so the same words said twice are read twice;
// messages that come together are said together. The toast shows the same
// words and is hidden from screen readers on this page.
let sayT = null, saying = "";
function announce(msg) {
  const el = document.getElementById("sr-say");
  if (!el || !msg) return;
  if (!sayT) el.textContent = "";
  saying = saying ? `${saying} ${msg}` : msg;
  clearTimeout(sayT);
  sayT = setTimeout(() => { el.textContent = saying; saying = ""; sayT = null; }, 100);
}
function notify(msg) { toast(msg); announce(msg); }
// A notice drawn from state (a vote removed elsewhere, a write-in turned down):
// said when it first appears, not on every redraw. tag tells two notices with the
// same words apart (another motion).
const saidLast = {};
function sayOnce(key, text, tag = text) {
  if (text && tag !== saidLast[key]) announce(text);
  saidLast[key] = text ? tag : "";
}

// ---- state -----------------------------------------------------------------
// The phone's storage, or memory where the browser refuses it (Safari "Block All
// Cookies", some in-app browsers): reading localStorage then throws, and the page
// used to stop loading (review 2026-12-12). Without it the name, "You voted" and
// check-in last only while the page is open. A value is held in memory only while
// saving it fails (storage refused or full), so memory never hides what storage has.
const kept = {};
const ls = {
  get(k) {
    let v = null;
    try { v = localStorage.getItem(k); } catch (e) { v = null; }
    return v === null && k in kept ? kept[k] : v;
  },
  set(k, v) {
    try { localStorage.setItem(k, v); delete kept[k]; } catch (e) { kept[k] = String(v); }
  },
  del(k) { delete kept[k]; try { localStorage.removeItem(k); } catch (e) { /* memory only */ } },
};
let me = null;                  // {name,slug,group,weight,isWriteIn}
function storedVoter() { try { return JSON.parse(ls.get("ed_voter") || "null"); } catch (e) { return null; } }
me = storedVoter();
// The name list from the server (voting-21). Until config/roster has come from
// the server the picker shows no names: the built-in list alone may still hold a
// name Admin removed and miss one Admin added. Then the saved name is checked
// against it on every redraw (checkMe).
let rosterReady = false;        // config/roster has come from the server
let rosterSlow = false;         // ...not within 15 s
let nameNote = "";              // why the picker is back, said above it
let voterTab = "vote";          // "vote" | "results"
let board;                      // undefined: not known yet; null: not created yet; else config/live
let boardFromCache = false;     // the last board came from the phone's cache (no connection)
let boardSlow = false;          // no answer from the server within 15 s
// A casting problem: { pollId, number, kind, text, at }. It belongs to its
// motion: under that motion's ballot it says text; anywhere else it names the
// motion (msgText). kind: "late", "unknown", "notyet", "offline", "busy", "refused", "limit".
let voteMsg = null;
let earlier = { state: "idle" };   // "Show earlier results"
const stale = new Map();        // motion id -> { timer, state, result } for a late result

// What this phone sent (kept on the phone, last 50 motions): pollId -> { slug,
// choice, at, code, full, n, picks, bySlug }. code: the five-character receipt
// earlier releases showed (an open tab of one still reads it); full: the
// receipt shown since voting-23 (count.js receiptCodeFull). Since voting-21 every name used on this
// phone keeps its own receipt in bySlug (a shared phone: the second person's
// vote no longer replaces the first's). The top level is the newest one, as
// before, so a tab of the previous release still reads it. Read through receiptFor.
function receipts() { try { return JSON.parse(ls.get("ed_receipts") || "{}") || {}; } catch (e) { return {}; } }
const own1 = (o, k) => !!o && typeof o === "object" && Object.prototype.hasOwnProperty.call(o, k);
// The latest of what this phone recorded under this name for this motion, or null.
function receiptFor(pollId, slug, r = receipts()) {
  const e = own1(r, pollId) ? r[pollId] : null;
  if (!e || !slug) return null;
  const top = e.slug === slug ? e : null;
  const by = own1(e.bySlug, slug) ? e.bySlug[slug] : null;
  if (top && by) return (top.at || 0) >= (by.at || 0) ? top : by;
  return top || by;
}
// Each name's entry, an older top-level entry included (it had no bySlug).
function bySlugOf(e) {
  const out = e && e.bySlug && typeof e.bySlug === "object" ? { ...e.bySlug } : {};
  if (e && e.slug && (!own1(out, e.slug) || (out[e.slug].at || 0) < (e.at || 0))) {
    const { bySlug, ...flat } = e;
    out[e.slug] = flat;
  }
  return out;
}
function keepReceipt(pollId, slug, choice, picks, count) {
  const r = receipts();
  const entry = { slug, choice, at: Date.now(), code: receiptCode(pollId, slug, choice, picks, count),
    full: receiptCodeFull(pollId, slug, choice, picks, count), n: count || 1 };
  if (picks) entry.picks = picks;
  r[pollId] = { ...entry, bySlug: { ...bySlugOf(r[pollId]), [slug]: entry } };
  ls.set("ed_receipts", JSON.stringify(newest50(r)));
  forgetAttempt(pollId);   // recorded after all
  checks.delete(pollId);   // a new receipt: an earlier check no longer applies
  ownStopped = null;
}
function newest50(m) {
  const out = {};
  Object.keys(m).sort((a, b) => m[b].at - m[a].at).slice(0, 50).forEach((id) => { out[id] = m[id]; });
  return out;
}
// A vote this phone could not confirm (voting-21; last 50 motions): pollId ->
// { slug, state, at }. "late": it reached the server after voting closed and
// was not counted. "unknown": no answer, and voting closed before the phone
// could check. The motion's result card says it, after the toast has gone.
// A receipt replaces it.
function attempts() { try { return JSON.parse(ls.get("ed_attempts") || "{}") || {}; } catch (e) { return {}; } }
function keepAttempt(pollId, slug, state) {
  const a = attempts();
  a[pollId] = { slug, state, at: Date.now() };
  ls.set("ed_attempts", JSON.stringify(newest50(a)));
}
function forgetAttempt(pollId) {
  const a = attempts();
  if (!a[pollId]) return;
  delete a[pollId];
  ls.set("ed_attempts", JSON.stringify(a));
}
const ATTEMPT_WORDS = {
  late: "This phone's vote reached the server after voting closed. It was not counted.",
  unknown: "This phone could not confirm your vote. Ask ED leadership to check under your name.",
};

const openMotion = () => (board ? board.open : null);

// ---- data subscriptions ----------------------------------------------------
function startData() {
  // Keep current categories loaded (names for the picker; a late result is
  // counted with them). Not while the name picker is up: re-rendering it would
  // wipe what they are part-way through typing, so only its list is redrawn.
  const rosterT = setTimeout(() => { if (!rosterReady) { rosterSlow = true; namesChanged(); } }, 15000);
  onRosterOverrides((groups, snap) => {
    if (!(snap && snap.metadata && snap.metadata.fromCache)) { rosterReady = true; rosterSlow = false; clearTimeout(rosterT); }
    if (me) { render(); return; }
    namesChanged();
  }, { meta: true });
  const slowT = setTimeout(() => { if (board === undefined || boardFromCache) { boardSlow = true; render(); } }, 15000);
  onLive((data, snap) => {
    liveSeq++;
    const fromCache = !!(snap.metadata && snap.metadata.fromCache);
    if (!fromCache) { clearTimeout(slowT); boardSlow = false; edAccepted(); }
    boardFromCache = fromCache;
    if (fromCache && !data && board !== undefined) { render(); return; }   // keep the last screen
    const prevOpen = openMotion();
    // No board yet (only before leadership's console first signs in after the
    // upgrade): nothing is open for phones until it exists.
    if (data) board = data;
    else if (!fromCache) board = null;
    boardChanged(prevOpen);
  }, { meta: true, onError: failed });
}
// A new board (from the listener, or read on coming back to the page).
function boardChanged(prevOpen) {
  const now = openMotion();
  if ((prevOpen && prevOpen.id) !== (now && now.id)) {
    ownStopped = null;
    // A tab in the background (a laptop behind Zoom) says so in its title. A
    // phone asleep cannot be alerted at all: the chair says it aloud.
    if (now && document.hidden) document.title = `Vote open${now.number ? `: Motion ${now.number}` : ""}`;
    else if (!now) document.title = ORG_NAME;
  }
  navigate(prevOpen, now);
  render();
}

// ---- coming back to the page --------------------------------------------------
// A phone woken from the background may hold a connection that has quietly
// died: the board listener says nothing and the screen still shows a vote the
// chair has closed. So on coming back (visible again, restored from the back
// button, back online; at most every 5 s) the board is read once from the
// server. The answer is used only if the listener said nothing meanwhile (its
// news is newer). No answer within 8 s: "No connection". Nothing waits on it,
// so it never blocks a vote. A late answer still counts (fix round 6): after a
// reconnect the listener says nothing when the board has not changed, so that
// answer, or the next vote the server confirms (a fresh read), is what clears
// "No connection".
let liveSeq = 0, lastRecheck = 0, recheckGen = 0;
async function recheckBoard(force) {
  if (!started || !member) return false;
  if (!force && Date.now() - lastRecheck < 5000) return false;
  lastRecheck = Date.now();
  const seq = liveSeq, gen = ++recheckGen;
  const use = (data) => {
    boardSlow = false; boardFromCache = false;
    const prevOpen = openMotion();
    board = data;
    boardChanged(prevOpen);
  };
  const read = getLiveOnce();
  try {
    const data = await withTimeout(read, 8000);
    if (seq !== liveSeq) return true;
    use(data);
    return true;
  } catch (e) {
    console.warn("board check", e && e.code);
    if (seq === liveSeq && classify(e) !== "refused") {
      boardSlow = true; render();
      if (e && e.code === "timeout") {
        read.then((data) => { if (seq === liveSeq && gen === recheckGen && boardSlow) use(data); }, () => {});
      }
    }
    return false;
  }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  document.title = ORG_NAME;
  recheckBoard();
});
window.addEventListener("pageshow", (e) => { if (e.persisted) recheckBoard(); });
window.addEventListener("online", () => { recheckBoard(); render(); });
// Before the first board, the wait says "Still connecting" while the phone is
// online and "No connection" while it is not (voting-23, G82).
window.addEventListener("offline", () => render());

// ---- another version on the site (voting-21) -----------------------------------
// A tab left open between meetings would keep running old code. The page says
// "A newer version is available" with a Reload button (util.js watchRelease: a
// small version.txt fetch, no database read). Coming back to the tab, with no
// motion open and nothing being sent, it reloads by itself; never at load or
// while open (that could repeat while the site still serves older files), and
// at most once in 10 minutes.
let newer = false, cameBack = 0, checkInsOut = 0;
function reloadIfSafe() {
  if (!newer || document.visibilityState !== "visible" || Date.now() - cameBack > 5000) return;
  if (openMotion() || sending || sendingTap || checkInsOut) return;
  try {
    if (Date.now() - Number(sessionStorage.getItem("mv_reloaded_at") || 0) < 10 * 60 * 1000) return;
    sessionStorage.setItem("mv_reloaded_at", String(Date.now()));
  } catch (e) { return; }   // cannot remember it: never reload by itself
  location.reload();
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  cameBack = Date.now();
  reloadIfSafe();
});
watchRelease(() => {
  if (!newer) announce("A newer version is available. Reload the page.");
  newer = true; render(); reloadIfSafe();
});
app.addEventListener("click", (e) => { if (e.target.closest("[data-reload]")) location.reload(); });

// ---- this phone's own ballot --------------------------------------------------
// While a motion is open and this phone has voted on it under the chosen name,
// one listener on that ballot: Admin may remove it, or another phone may vote
// under the same name. Snapshots from the cache, or while this phone's own vote
// is on its way, are ignored, so a phone's own vote never reads as "changed".
// A refusal (normal once the motion closes) only stops the watch: never a sign-out.
let own = null;          // { key, pollId, unsub, ballot: undefined (not known yet) | null (gone) | the ballot }
let ownStopped = null;   // the watch that was refused (not tried again for that motion)
let sending = 0;         // votes on their way
function watchOwn() {
  const open = openMotion();
  const r = open && me && member ? receiptFor(open.id, me.slug) : null;
  const key = r ? `${open.id}/${me.slug}` : null;
  if ((own ? own.key : null) === key) return;
  if (own) own.unsub();
  own = null;
  if (!key || key === ownStopped) return;
  const pollId = open.id, slug = me.slug;
  const w = { key, pollId, ballot: undefined, unsub: () => {} };
  own = w;
  w.unsub = onOwnBallot(pollId, slug, (b, snap) => {
    const meta = snap.metadata || {};
    if (own !== w || meta.fromCache || meta.hasPendingWrites || sending) return;
    const rc = receiptFor(pollId, slug);
    // An older copy of this phone's own ballot (its count is behind the receipt).
    if (b && rc && rc.n && (b.submissionCount || 1) < rc.n && (b.sessionIds || []).includes(sessionId)) return;
    w.ballot = b;
    render();
  }, (e) => {
    console.warn("own ballot", e && e.code);
    if (own !== w) return;
    w.unsub(); own = null; ownStopped = key;
    render();
  });
}
// "ok", "missing", "changed" or "shared" (count.js ownBallotState); "ok" until known.
function ownState(open, mine) {
  if (!mine || !own || own.pollId !== open.id || own.ballot === undefined) return "ok";
  return ownBallotState(mine, own.ballot, sessionId);
}
function ownNote(open, state) {
  let text = "";
  if (state === "missing") text = "Your vote is no longer recorded under your name. Please vote again.";
  else if (state === "changed") text = `Your recorded vote was changed from another device. It now says ${choiceWords(open, own.ballot)}. If that was not you, vote again and tell the chair.`;
  else if (state === "shared") text = "This name was also used from another device or browser on this motion. If that was not you, tell the chair.";
  sayOnce("own", text, `${open.id} ${text}`);
  return text ? `<p class="notice own-note">${icon("alert", 20)}<span>${escapeHtml(text)}</span></p>` : "";
}
// What a ballot or receipt says, in words: "Against", "Abstain", "Dr B and Dr C".
function choiceWords(open, v, extraLabels) {
  if (v.choice !== "pick") return labelOf(v.choice);
  const labels = { ...(extraLabels || {}), ...Object.fromEntries((open.options || []).map((o) => [o.id, o.label])) };
  return (v.picks || []).map((id) => labels[id] || id).join(" and ");
}
// A re-vote or run-off says plainly that the earlier round does not carry over,
// and, if this phone voted in it under this name, what it said then.
function againHTML(open, mine) {
  if (!open.revoteOf || mine) return "";
  const runoff = /^run-off/i.test(open.revoteReason || "");
  let text = runoff ? "This is a run-off. Please vote again." : "This is a new vote. Votes from the earlier round do not count here. Please vote again.";
  const r = receiptFor(open.revoteOf, me.slug);
  if (r) {
    const prior = board && board.results && board.results[open.revoteOf];
    const opts = (prior && ((prior.result && prior.result.options) || prior.options)) || [];
    const said = r.choice === "abstain" ? "abstained"
      : r.choice === "pick" ? (() => {
        const labels = Object.fromEntries(opts.map((o) => [o.id, o.label]));
        const known = (r.picks || []).every((id) => labels[id] || (open.options || []).some((o) => o.id === id));
        return known ? `voted for ${choiceWords(open, r, labels)}` : "voted";
      })()
      : `voted ${labelOf(r.choice)}`;
    text += ` In the earlier round this phone ${said}. That vote does not carry over.`;
  }
  return `<p class="ed-hint again-note"><strong>${escapeHtml(text)}</strong></p>`;
}
// Auto-navigate the voter: to the result when the open motion closes, back to
// the ballot when the next motion opens.
// A message about another motion stays (it names that motion) for a minute;
// one about the motion now open is from an earlier round, so it goes.
function navigate(prev, now) {
  if (!me || (prev && prev.id) === (now && now.id)) return;
  if (now) {
    voterTab = "vote";
    if (voteMsg && (voteMsg.pollId === now.id || Date.now() - voteMsg.at > 60000)) voteMsg = null;
    // Another motion's ballot was on screen just now (a direct swap, or a
    // close and then an open): a tap meant for it must not land on this one,
    // drawn in the same place. The tiles wait 1.5 s under "New motion". Not on
    // first load, nor after a quiet gap.
    const recent = (shownBallot && shownBallot !== now.id) || (goneId && goneId !== now.id && Date.now() - goneAt < 5000);
    if (recent) holdTiles(1500, true);
    const text = String(now.text || "");
    announce(`Voting open. ${now.number ? `Motion ${now.number}: ` : ""}${text.length > 200 ? `${text.slice(0, 200)}...` : text}`);
  } else if (prev) {
    voterTab = "results";
    announce("Voting closed. The result is under Results.");
  }
}
// Which motion's ballot is on screen, and which one left it last (and when).
let shownBallot = null, goneId = null, goneAt = 0, holdUntil = 0, holdT = null, holdNew = false;
const holding = () => Date.now() < holdUntil;
// The tiles are off for ms (never shortening a longer hold). isNew: a new
// motion, said under "New motion"; otherwise a name just chosen.
function holdTiles(ms, isNew) {
  const until = Date.now() + ms;
  if (until <= holdUntil) return;
  holdUntil = until; holdNew = isNew;
  clearTimeout(holdT); holdT = setTimeout(render, ms);
}
function trackShown(id) {
  if (shownBallot && shownBallot !== id) { goneId = shownBallot; goneAt = Date.now(); }
  shownBallot = id;
}
// A listener was refused (the ED sign-in is gone) or failed.
function failed(e) {
  console.warn("listener failed", e && e.code);
  if (classify(e) === "refused") { signedOutAgain(); return; }
  boardSlow = true; render();
}
let askAgain = false;
try { askAgain = !!sessionStorage.getItem("mv_ed_again"); sessionStorage.removeItem("mv_ed_again"); } catch (e) { /* private mode */ }
// After Log out the password screen says "You are logged out." once (a later
// reload of it does not).
let loggedOut = false;
try { loggedOut = !!sessionStorage.getItem("mv_voter_out"); sessionStorage.removeItem("mv_voter_out"); } catch (e) { /* private mode */ }
function signedOutAgain() {
  // An ED sign-in the database refuses (rules that do not list this phone's
  // account) would be refused again after the right password: move first.
  if (member && !isLeader(member)) leaveRefusedAccount();
  try { sessionStorage.setItem("mv_ed_again", "1"); } catch (e) { /* private mode */ }
  leaderSignOut();
}

// ---- Log out (the ED standard; Alvin asked for it here, 2026-12-17) -----------------
// "Log out" in words, last at the top right of the header, on every signed-in
// screen (the name list and the ballot). On a tap it says "Logging out…", waits
// a few seconds for a vote or check-in still on its way, and asks first (on the
// page, focus on Stay) only when something would be lost: a vote or check-in
// that has not reached the database, or an Admin sign-in in this browser (one
// sign-in per browser, so the console and projector would go too). Then the
// password screen says "You are logged out."
// It ends the sign-in only. The chosen name, the lock after voting and the
// receipts stay on this phone, so logging out and back in never frees a phone
// to vote under a second name: that is still Switch voter, which tells Admin.
const LOGOUT_WAIT = 8000;
let leaving = false;     // Log out pressed: "Logging out…" until the page reloads, or Stay
let logoutAsk = null;    // the lines of the question on the page, while asking
let gone = false;        // signing out now
let reloading = false;   // the page is on its way to the password screen
function reloadOnce() { if (!reloading) { reloading = true; location.reload(); } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const logoutKey = () => (leaving ? "1" : "0") + (logoutAsk ? logoutAsk.length : "");
function logoutButtonHTML() {
  return `<button type="button" id="logout" class="ed-btn ed-btn-plain logout-btn"${leaving ? " disabled" : ""}>${leaving ? "Logging out…" : "Log out"}</button>`;
}
function logoutAskHTML() {
  if (!logoutAsk) return "";
  return `<div id="logout-ask" class="card-inset stack-sm" role="group" aria-labelledby="logout-ask-text">
    <div id="logout-ask-text" class="stack-sm"><p><strong>Log out?</strong></p>${logoutAsk.map((l) => `<p>${escapeHtml(l)}</p>`).join("")}</div>
    <div class="row"><button type="button" id="logout-yes" class="ed-btn ed-btn-filled btn-sm">Log out anyway</button>
      <button type="button" id="logout-no" class="ed-btn ed-btn-plain btn-sm">Stay</button></div></div>`;
}
// The name list is not redrawn on a change (what is typed would go): the
// header and the question are brought in step here instead.
function syncLogout() {
  const b = document.getElementById("logout"), slot = document.getElementById("logout-slot");
  if (b) { b.disabled = leaving; b.textContent = leaving ? "Logging out…" : "Log out"; }
  if (slot && slot.dataset.k !== logoutKey()) { slot.dataset.k = logoutKey(); slot.innerHTML = logoutAskHTML(); }
}
function logoutChanged(focus) {
  render(); syncLogout();
  if (focus) focusId(focus);
}
const voteOnItsWay = () => !!(sending || sendingTap);
async function logOut() {
  if (leaving || gone) return;
  leaving = true; logoutAsk = null; logoutChanged();
  if (voteOnItsWay() || checkInsOut) {
    notify(voteOnItsWay() ? "Finishing your vote first..." : "Finishing your check-in first...");
    const until = Date.now() + LOGOUT_WAIT;
    while ((voteOnItsWay() || checkInsOut) && Date.now() < until) await sleep(200);
  }
  const lines = [];
  if (voteOnItsWay()) lines.push("Your vote has not reached the voting system yet. Logging out now may lose it.");
  if (checkInsOut) lines.push("Your check-in has not reached the voting system yet. Logging out now may lose it.");
  if (isLeader(member)) lines.push("This browser is also signed in to the Admin console. Logging out logs out the console and the projector screen too.");
  if (lines.length) { logoutAsk = lines; logoutChanged("logout-no"); return; }
  goOut();
}
function goOut() {
  if (gone) return;
  gone = true;
  try { sessionStorage.setItem("mv_voter_out", "1"); } catch (e) { /* private mode */ }
  // Signing out reloads the page (watchMember); only if it did not, reload here.
  leaderSignOut().finally(() => { if (!reloading) reloadOnce(); });
}
function stayIn() {
  leaving = false; logoutAsk = null; logoutChanged("logout");
}
app.addEventListener("click", (e) => {
  const t = e.target.closest("#logout, #logout-yes, #logout-no");
  if (!t || t.disabled) return;
  e.preventDefault();
  if (t.id === "logout") logOut(); else if (t.id === "logout-yes") goOut(); else stayIn();
});

// ---- the ED password ---------------------------------------------------------
// Voting needs the ED password; Firebase remembers the sign-in for a while, per
// browser, so a voter who signed in recently scans the QR code and goes
// straight to the ballot. iPhones clear a site's saved data after about 7 days
// without a visit, and a link opened inside Outlook, Teams or Gmail has its own
// storage, so most voters enter the password again at each monthly meeting. A
// leadership session in the same browser also counts (see db.js). Data starts
// only once someone is signed in: the rules refuse everyone else.
let member = null, authKnown = false, started = false;
// Firebase has not said yet whether this phone is signed in: after 8 s the
// wait says it is taking longer (voting-23, G82).
let authSlow = false;
setTimeout(() => { if (!authKnown) { authSlow = true; render(); } }, 8000);
watchMember((u) => {
  member = u; authKnown = true;
  if (u && !started) { started = true; startData(); gate.flush(); }   // failed sign-ins noted earlier on this device
  if (!u && started) { reloadOnce(); return; }   // signed out (here or elsewhere): start clean
  render();
});

// ---- render ----------------------------------------------------------------
// "No connection" for a minute while the site itself answers: the internet works
// and only the database is silent (its daily limit, say). Asked once per outage.
let dbSilent = false, silentT = null;
function watchSilence() {
  if (!(boardSlow || (boardFromCache && board !== undefined))) { clearTimeout(silentT); silentT = null; dbSilent = false; return; }
  if (silentT) return;
  silentT = setTimeout(async () => { if (await siteAnswers() && silentT) { dbSilent = true; render(); } }, 60000);
}
// "No connection" is said when it has lasted 3 s (the first snapshot often comes
// from the phone's cache), and "Connected again" only after it was said.
let connSaid = false, connT = null;
function sayConnection(off) {
  if (off) {
    if (!connSaid && !connT) connT = setTimeout(() => { connT = null; connSaid = true; announce("No connection. This screen may be out of date."); }, 3000);
    return;
  }
  clearTimeout(connT); connT = null;
  if (connSaid) { connSaid = false; announce("Connected again."); }
}
// What is on screen now, so a redraw that changes nothing is skipped (voting-21):
// no blip, nothing typed or opened is lost. "picker": the name picker, which a
// board or roster change never rebuilds (only its list and the meeting line).
let lastHtml = null;
function render() {
  checkMe();
  watchSilence();
  watchOwn();
  if (!authKnown || !member || !me) trackShown(null);
  if (!authKnown) {
    lastHtml = null;
    app.innerHTML = `<div class="card"><p class="ed-hint center">Checking sign-in...${authSlow ? " This is taking longer than usual. Keep this page open." : ""}</p></div>`;
    return;
  }
  // The password screen is drawn once: a redraw would empty the box being typed in.
  if (!member) { if (lastHtml !== "gate" || !document.getElementById("edgate")) { lastHtml = "gate"; app.innerHTML = gateHTML(); wireGate(); } return; }
  if (!me) {
    if (lastHtml === "picker" && document.getElementById("search")) { pickerChanged(); syncLogout(); return; }
    // Focus on a control that is now gone (Not you?, Continue) goes to the page
    // title, not the page body; not to the search box (a phone would open its keyboard).
    const f = document.activeElement, inApp = !!f && f !== app && app.contains(f);
    lastHtml = "picker"; app.innerHTML = shell(pickerHTML()); wirePicker();
    if (inApp) app.querySelector(".page-title").focus({ preventScroll: true });
    return;
  }
  trackShown(voterTab === "vote" && openMotion() ? openMotion().id : null);

  const tabBtn = (k, l) => `<button type="button" class="tab ${voterTab === k ? "active" : ""}" data-vtab="${k}" aria-pressed="${voterTab === k}">${l}</button>`;
  const tabs = `<nav class="tabs ed-seg" aria-label="Vote or results">${tabBtn("vote", "Vote")}${tabBtn("results", "Results")}</nav>`;
  const off = (boardFromCache || boardSlow) && board !== undefined;
  sayConnection(off);
  const conn = off
    ? `<p class="notice">${icon("alert", 20)}<span>${dbSilent ? DB_SILENT_MSG : "No connection. Voting will work again when it reconnects. This screen may be out of date."}</span></p>` : "";
  const body = voterTab === "vote" ? `<div class="card stack">${voteBody()}</div>` : resultsBody();
  const html = shell(conn + tabs + body);
  if (html === lastHtml) return;
  // A redraw keeps keyboard focus on the same control (a vote tile, an
  // option, a tab or any button with an id), so voting by keyboard works,
  // without scrolling to it (Android scrolled back to the tapped tile). If that
  // control is gone (a name just chosen, the tab switched at close, the check
  // answered), focus lands on the heading of what is shown, or the check's
  // answer, never on the page body. Focus outside #app is never moved.
  const f = document.activeElement;
  const inApp = !!f && f !== app && app.contains(f);
  const key = inApp ? ["data-c", "data-pick", "data-draft-abstain", "data-vtab", "data-check", "data-ci", "data-fold", "id"].find((a) => f.hasAttribute(a)) : null;
  const val = key ? f.getAttribute(key) : null;
  app.innerHTML = html;
  lastHtml = html;
  wireVoter();
  let again = key ? app.querySelector(`[${key}="${CSS.escape(val)}"]`) : null;
  if (!again && key === "data-check") again = app.querySelector(`[data-checknote="${CSS.escape(val)}"]`);
  // A control that is there but off (Submit vote while sending, the tiles
  // held for a new motion) cannot take focus: the heading takes it instead.
  if (again && again.disabled) again = null;
  if (!again && inApp) again = app.querySelector("[data-land]") || app.querySelector(".page-title");
  if (again) again.focus({ preventScroll: true });
}

function shell(inner) {
  return `<header class="topbar"><span class="ed-badge" aria-hidden="true">ED</span><span class="brand">MGH Emergency Department</span>${logoutButtonHTML()}</header>
    <div id="logout-slot" data-k="${logoutKey()}">${logoutAskHTML()}</div>
    <h1 class="ed-title page-title" tabindex="-1">Motion Voting</h1>
    <p class="lede">${ledeHTML()}</p>${updateHTML()}${inner}`;
}
function ledeHTML() {
  const m = board && board.meeting;
  return `${m ? `${escapeHtml(m.title)}, ${escapeHtml(niceDate(m.date))}. ` : ""}Tap to cast your vote. Results update live.`;
}
function updateHTML() {
  return newer ? `<p class="notice update-note">${icon("alert", 20)}<span>A newer version is available. <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-reload="1">Reload</button></span></p>` : "";
}
function niceDate(d) {
  if (!d) return "";
  const [y, mo, da] = String(d).split("-").map(Number);
  return new Date(y, mo - 1, da).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
}

// ---- ED password screen ------------------------------------------------------
// The same sign-in card as every ED tool (see css/ed-ui.css): badge, title, one
// labelled field, one button.
function gateHTML() {
  return `<div class="gate-screen"><div class="card gate">
    <span class="ed-badge" aria-hidden="true">ED</span>
    <h1>Motion Voting</h1>
    ${loggedOut && !askAgain ? `<p class="ed-muted gate-note" role="status">You are logged out.</p>` : ""}
    <p class="ed-muted">${!askAgain ? "Enter the ED password to vote."
      : edRefusals() >= 2 ? "The voting database needs an update. Tell the chair, then enter the ED password again."
      : "This phone's sign-in was not accepted. Enter the ED password again."}</p>
    <form id="edgate" class="gate-form" autocomplete="on">
      <input class="pw-user" type="text" name="username" autocomplete="username" value="ED password" tabindex="-1" aria-hidden="true" />
      <label class="ed-label" for="edpw">ED password
        <input class="ed-field" id="edpw" name="password" type="password" autocomplete="current-password" aria-describedby="edpw-help" required />
      </label>
      <p class="ed-hint hide" id="edpw-caps">Caps Lock is on.</p>
      <p class="ed-hint" id="edpw-help">Not working on iPhone? Clear the box, type the password by hand, then tap Save when your phone offers.</p>
      <p id="ederr" class="ed-error err hide" role="alert"></p>
      <button id="edgo" class="ed-btn ed-btn-filled" type="submit">Continue</button>
      <p class="ed-hint">This browser keeps you signed in for a while. iPhones forget after about a week without a visit, so keep the password handy for each meeting.</p>
    </form>
  </div></div>`;
}
function wireGate() {
  const f = document.getElementById("edgate"), pw = document.getElementById("edpw"), err = document.getElementById("ederr");
  const btn = document.getElementById("edgo");
  const say = (msg) => { err.innerHTML = icon("alert", 18) + `<span>${escapeHtml(msg)}</span>`; err.classList.remove("hide"); };
  const filled = watchFilled(pw);   // a saved password the phone filled in (signin-guard.js)
  watchCapsLock(pw, document.getElementById("edpw-caps"));
  pw.focus();
  // A wait from an earlier try (a reload, or the projector on this device) still holds.
  const waiting = gate.pending(ED_WORDS);
  if (waiting) { say(waiting); holdButton(btn, gate, "Continue"); }
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const typed = pw.value.trim();   // the passwords never start or end with a space
    if (!typed || btn.disabled) return;
    btn.disabled = true; err.classList.add("hide");
    const msg = await gate.attempt(typed, voterSignIn, ED_WORDS, { filled: filled() });   // watchMember re-renders on success
    if (msg === null) return;
    say(msg); holdButton(btn, gate, "Continue"); pw.select();
  });
}

// ---- name picker -----------------------------------------------------------
function pickerHTML() {
  return `<div class="card stack">${nameNote ? `
    <p class="notice name-note">${icon("alert", 20)}<span>${escapeHtml(nameNote)}</span></p>` : ""}
    <p class="notice">${icon("warn", 20)}<span>Choose <strong>your own name only</strong> and vote once. Votes are linked to your name and device and checked for duplicates.</span></p>
    <label class="ed-label" for="search">Find your name
      <input class="ed-field" id="search" type="text" placeholder="Start typing your name" autocomplete="off" autocorrect="off" autocapitalize="words" spellcheck="false" />
    </label>
    <div id="name-confirm" class="card-inset stack-sm name-confirm hide" role="group" aria-labelledby="name-ask"></div>
    <ul id="namelist" class="namelist" aria-label="Physicians"></ul>
    <button id="writein-btn" type="button" class="ed-btn ed-btn-plain linkbtn" aria-expanded="false" aria-controls="writein-box">My name isn't listed</button>
    <div id="writein-box" class="hide stack">
      <label class="ed-label" for="writein">Type your full name
        <input class="ed-field" id="writein" type="text" placeholder="First Last" autocomplete="off" autocorrect="off" autocapitalize="words" spellcheck="false" maxlength="80" />
      </label>
      <button id="writein-confirm" type="button" class="ed-btn ed-btn-filled"${rosterReady ? "" : " disabled"}>Continue</button>
      <p class="ed-hint">Admin checks new names before their vote counts.</p>
    </div>
  </div>`;
}
function renderNames(filter = "") {
  const el = document.getElementById("namelist");
  if (!el) return;
  if (!rosterReady) {
    el.innerHTML = `<li class="none">${rosterSlow
      ? "The list has not loaded yet. Check your connection." : "Loading the list of names..."}</li>`;
    return;
  }
  // Accents folded on both sides (voting-23): "helene" finds "Hélène Côté".
  // Each typed word starts a word of the name, "Dr" and punctuation ignored
  // (voting-23, G5): "Example, Pat" and "Dr Example" find Pat Example.
  const list = currentRoster().filter((p) => nameMatches(filter, p.name));
  el.innerHTML = list.length
    ? list.map((p) => `<li data-slug="${escapeHtml(p.slug)}"><button type="button" class="name notranslate" translate="no">${escapeHtml(p.name)}</button></li>`).join("")
    : `<li class="none">No match. Use “My name isn't listed” below.</li>`;
}
// Said when typing pauses: how many names match the search box.
let matchT = null;
function sayMatches() {
  const search = document.getElementById("search");
  if (!search || !rosterReady || !search.value.trim()) return;
  const n = document.querySelectorAll("#namelist li[data-slug]").length;
  announce(n === 0 ? "No match. Use My name isn't listed." : n === 1 ? "1 name matches." : `${n} names match.`);
}
// The picker is up and the board or the roster changed: only the meeting line,
// the newer-version notice and the list change. The search box, the write-in
// box and what is typed in them, and the keyboard, stay as they are.
function pickerChanged() {
  const lede = app.querySelector(".lede");
  if (lede) lede.innerHTML = ledeHTML();
  if (newer && lede && !app.querySelector(".update-note")) lede.insertAdjacentHTML("afterend", updateHTML());
  namesChanged();
}
// The list (or the roster's arrival) changed while the picker is up.
// Keyboard or screen-reader focus on a name stays on that name (or goes to
// the search box if the name left the list), never down to the page.
function namesChanged() {
  const search = document.getElementById("search");
  const was = document.activeElement && document.activeElement.closest ? document.activeElement.closest("#namelist li") : null;
  const slug = was ? was.dataset.slug || "" : null;
  renderNames(search ? search.value : "");
  if (was) {
    const b = slug ? document.querySelector(`#namelist li[data-slug="${CSS.escape(slug)}"] button`) : null;
    (b || search || document.getElementById("namelist")).focus();
  }
  const go = document.getElementById("writein-confirm");
  if (go) go.disabled = !rosterReady;
}
function wirePicker() {
  renderNames();
  const search = document.getElementById("search");
  search.addEventListener("input", () => {
    renderNames(search.value);
    clearTimeout(matchT); matchT = setTimeout(sayMatches, 600);
  });
  // Each name is a button: a tap, Enter or Space, or a screen reader, all click it.
  document.getElementById("namelist").addEventListener("click", (e) => {
    const li = e.target.closest("li[data-slug]"); if (!li) return;
    const p = rosterPerson(li.dataset.slug); if (!p) return;
    askName({ name: p.name, slug: p.slug, group: p.group, weight: p.weight, isWriteIn: false }, li.dataset.slug);
  });
  document.getElementById("writein-btn").addEventListener("click", (e) => {
    const open = !document.getElementById("writein-box").classList.toggle("hide");
    e.currentTarget.setAttribute("aria-expanded", String(open));
    if (open) document.getElementById("writein").focus();
  });
  document.getElementById("writein-confirm").addEventListener("click", () => {
    if (!rosterReady) return;
    const typed = document.getElementById("writein").value.trim();
    // Tidied first (voting-23, G5): "Example, Pat" is "Pat Example", and a
    // leading "Dr" goes, so a listed physician is never a new name.
    const name = tidyPersonName(typed);
    if (name.length < 3) { notify("Please type your full name."); return; }
    // Another alphabet, hidden marks, nothing to key it by, or too long for the
    // database: say why now, not "No connection" at the vote (voting-23).
    // A listed name, however it is written, is that person (findPersonTyped:
    // also one stored under its key from before voting-23).
    const p = findPersonTyped(typed);
    const bad = p && (p.name === name || p.name === typed) ? null : nameProblem(name, { max: 80 });
    if (bad) { notify(bad); return; }
    const slug = personSlug(name);   // a respelled name's kept key (voting-23)
    // A write-in given a category before voting-23 (writeIn: true) stays a
    // write-in under its stored key, as it voted then: its category counts
    // there. Its name as stored, else as typed (the text that gave the key).
    const listed = (q) => (q.writeIn
      ? { name: q.name !== q.slug ? q.name : typed, slug: q.slug, group: "writein", weight: 0, isWriteIn: true }
      : { name: q.name, slug: q.slug, group: q.group, weight: q.weight, isWriteIn: false });
    const writeIn = { name, slug, group: "writein", weight: 0, isWriteIn: true };
    if (p) { askName(listed(p), null); return; }
    // A name that looks like a listed one asks "Is this you?" first: only
    // "No, I'm not on the list" makes a write-in. Write-ins with a category
    // only by a stored name (one known only by its key has no name to show).
    const like = likelyPeople(name, listedPeople().filter((q) => !q.writeIn || q.name !== q.slug))[0];
    askName(like ? listed(like) : writeIn, null, like ? writeIn : null);
  });
}
// A tap on a name asks first, in large type: the name next to yours is one
// slip away, and a vote under it counts for that person (voting-21). Only
// "Yes, that's me" sets the name; "Pick again" goes back to the list.
const YES_WAIT_MS = 500;
let askedAt = 0;   // when the "Vote as" question last appeared (0: not showing)
// The card pushes the list down about two rows, so the second tap of a double
// tap lands on "Yes, that's me" or on a name above the one tapped (or, from
// the write-in Continue, on a listed name). For half a second after the
// question appears those taps are ignored: the question keeps the name tapped
// first (fix round 4).
function justAsked() { return askedAt > 0 && Date.now() - askedAt < YES_WAIT_MS; }
// orElse (voting-23, G5): the write-in a typed name would be when it only
// looks like the listed name v: the question is "Is this you: <Name>?" and
// "No, I'm not on the list" votes as the typed name.
function askName(v, fromSlug, orElse) {
  const box = document.getElementById("name-confirm");
  if (!box) return;
  if (!box.classList.contains("hide") && justAsked()) return;
  box.innerHTML = orElse
    ? `<p class="ask" id="name-ask">Is this you: <strong class="notranslate" translate="no">${escapeHtml(v.name)}</strong>?</p>
    <div class="row"><button type="button" id="name-yes" class="ed-btn ed-btn-filled" data-wait="1">Yes, that's me</button>
      <button type="button" id="name-no" class="ed-btn ed-btn-plain" data-wait="1">No, I'm not on the list</button></div>`
    : `<p class="ask" id="name-ask">Vote as <strong class="notranslate" translate="no">${escapeHtml(v.name)}</strong>?</p>
    <div class="row"><button type="button" id="name-yes" class="ed-btn ed-btn-filled" data-wait="1">Yes, that's me</button>
      <button type="button" id="name-back" class="ed-btn ed-btn-plain">Pick again</button></div>`;
  box.classList.remove("hide");
  askedAt = Date.now();
  // Yes ignores a tap in that half second by the clock alone: no
  // aria-disabled, so a screen reader landing on it never hears "dimmed" or
  // "disabled" (data-wait only tells the tests when the wait is over).
  const yes = document.getElementById("name-yes");
  const no = document.getElementById("name-no");
  setTimeout(() => { yes.removeAttribute("data-wait"); if (no) no.removeAttribute("data-wait"); }, YES_WAIT_MS);
  yes.addEventListener("click", () => { if (!justAsked()) setVoter(v); });
  if (no) { no.addEventListener("click", () => { if (!justAsked()) setVoter(orElse); }); yes.focus(); return; }
  document.getElementById("name-back").addEventListener("click", () => {
    askedAt = 0;
    box.classList.add("hide"); box.innerHTML = "";
    const li = fromSlug ? document.querySelector(`#namelist li[data-slug="${CSS.escape(fromSlug)}"] button`) : null;
    (li || document.getElementById(fromSlug ? "search" : "writein")).focus();
  });
  yes.focus();
}
function setVoter(v) {
  if (deviceBound() && deviceBound() !== v.slug) { notify("This device has already voted."); return; }
  me = v; ls.set("ed_voter", JSON.stringify(v));
  nameChanged();
  // Back to a name this phone voted under on the open motion: its vote is
  // shown again and the phone is locked to it, as before Switch voter.
  const open = openMotion();
  if (!deviceBound() && open && receiptFor(open.id, v.slug)) ls.set("ed_bound", v.slug);
  // The ballot is drawn where "Yes, that's me" was: a quick second tap must
  // not land on a vote tile. The tiles wait a moment (voting-21).
  if (open) holdTiles(700, false);
  render();
}
// A new name on this phone: messages about the last name's vote or check-in
// are not this person's.
function nameChanged() {
  nameAsk = null;
  voteMsg = null; checkInMsg = ""; checkInAgain = false; checks.clear();
  voterTab = "vote"; clearDraft(); nameNote = "";
}
function deviceBound() { return ls.get("ed_bound"); }

// ---- the saved name against the list (voting-21) --------------------------------
// A phone keeps its name for months. Once the list has come from the server:
// a listed name that is no longer listed (Admin removed it, or re-spelled it)
// is cleared and the picker asks again. Its lock goes too: a removed name has no
// vote, so the lock protects nothing. ed_session_id stays, so Admin still sees
// one phone used for two names. A write-in Admin has since added under the same
// spelling becomes the listed name. A write-in is never cleared (a real
// non-physician would only type it again): voteBody says where it stands.
// Not while a vote is on its way: its lock and receipt follow it.
function checkMe() {
  if (!me || !rosterReady || sending || sendingTap) return;
  // A write-in an older page took that the database never takes (voting-23):
  // no English letter (an empty key) or too long. Every vote under it failed
  // as "No connection"; ask again, saying why.
  if (me.isWriteIn && (!me.slug || me.slug.length > 100 || String(me.name || "").length > 200)) {
    dropName(me.slug ? "Please type just your first and last name." : "Please type your name in English letters.");
    return;
  }
  if (!me.slug) return;
  // Admin matched this write-in to a listed person (voting-23, G5: "Same
  // person as"): the phone becomes that person, as if the name were picked.
  if (me.isWriteIn) {
    const wi = rosterWriteins();
    const w = own1(wi, me.slug) ? wi[me.slug] : null;
    const to = w && w.status === "same" && typeof w.as === "string" ? rosterPerson(w.as) : null;
    if (to) { matchedTo(to, Array.isArray(w.moved) ? w.moved : []); return; }
  }
  const p = rosterPerson(me.slug);
  if (p && me.isWriteIn) {
    me = { name: p.name, slug: p.slug, group: p.group, weight: p.weight, isWriteIn: false };
    ls.set("ed_voter", JSON.stringify(me));
  } else if (!p && !me.isWriteIn) {
    dropName("Your name was changed on the list. Please find your name again.");
  }
}
// The write-in on this phone is the listed person `to`: the name, the lock
// and the receipts of the motions whose ballot Admin moved (moved: their ids)
// follow. A closed motion's ballot stays under the typed name, so its receipt does too.
function matchedTo(to, moved) {
  const was = me.slug;
  me = { name: to.name, slug: to.slug, group: to.group, weight: to.weight, isWriteIn: false };
  ls.set("ed_voter", JSON.stringify(me));
  if (deviceBound() === was) ls.set("ed_bound", to.slug);
  const r = receipts();
  let changed = false;
  moved.forEach((pid) => {
    const e = receiptFor(pid, was, r);
    if (!e) return;
    const entry = { ...e, slug: to.slug, code: receiptCode(pid, to.slug, e.choice, e.picks, e.n || 1),
      full: receiptCodeFull(pid, to.slug, e.choice, e.picks, e.n || 1) };
    delete entry.bySlug;
    const by = bySlugOf(r[pid]);
    delete by[was];
    r[pid] = { ...entry, bySlug: { ...by, [to.slug]: entry } };
    changed = true;
  });
  if (changed) ls.set("ed_receipts", JSON.stringify(r));
  checks.clear();
  notify(`Admin matched you to ${to.name}.`);
}
// Back to the picker: the name goes, and the lock if it is this name's.
function dropName(note) {
  if (deviceBound() === me.slug) ls.del("ed_bound");
  ls.del("ed_voter"); me = null;
  nameChanged(); nameNote = note;
  announce(note);
}
// Under "Voting as", for a write-in: marked "Not a physician" (with a way back
// to the list), or still new. Points are never mentioned to voters.
function writeinNote() {
  if (!rosterReady || !me.isWriteIn || rosterPerson(me.slug)) return "";
  // A physician taken off the list who typed their name (voting-23, G26):
  // the vote is sent as a write-in at 0 points, and Admin sees it for Restore.
  if (isRemoved(me.slug)) {
    const t = "Your name was taken off the voters' list. Tell the chair now so your vote counts.";
    sayOnce("writein", t);
    return `<div class="notice writein-note">${icon("alert", 20)}<span>${t}</span></div>`;
  }
  const wi = rosterWriteins();
  if (own1(wi, me.slug) && wi[me.slug] && wi[me.slug].status === "dismissed") {
    sayOnce("writein", "Your name is not on the physicians list. If you are on it under another spelling, tap Find my name.");
    return `<div class="notice writein-note">${icon("alert", 20)}<span>Your name is not on the physicians list. If you are on it under another spelling, tap Find my name.
      <button type="button" id="find-name" class="ed-btn ed-btn-tinted btn-sm">Find my name</button></span></div>`;
  }
  sayOnce("writein", "");
  // Given a category before voting-23: already counted, nothing to review.
  if (resolvedPerson(me.slug).group !== "writein") return "";
  return `<p class="ed-hint writein-note">Your name is new to the list. ED leadership will review it.</p>`;
}

// ---- every tab on the phone follows the phone's name (voting-21) ----------------
// Each QR scan can open a new tab. A name changed in one tab (Not you?, Switch
// voter) is the phone's name in every tab: another tab hears it (a storage
// event) or reads it on coming back (pageshow, visible again). Before sending,
// a tab checks the name once more; if it moved, nothing is sent.
const nameSlug = (v) => (v && v.slug) || null;
function syncVoter() {
  const now = storedVoter();
  if (nameSlug(now) === nameSlug(me)) {
    if (now) { me = now; render(); }   // the same name: receipts or check-ins may have changed
    return false;                      // no name on either side: the picker stays as typed
  }
  me = now; nameChanged(); render();
  return true;
}
// The phone's name moved since this tab last drew: switch to it, send nothing.
function nameMoved(what = "vote") {
  if (nameSlug(storedVoter()) === nameSlug(me)) return false;
  syncVoter();
  notify(me ? `This phone is now voting as ${me.name}. Check the name, then ${what} again.`
    : `The name on this phone was changed. Choose your name, then ${what} again.`);
  return true;
}
const PHONE_KEYS = new Set(["ed_voter", "ed_bound", "ed_receipts", "ed_checkin"]);
window.addEventListener("storage", (e) => { if (e.key === null || PHONE_KEYS.has(e.key)) syncVoter(); });
window.addEventListener("pageshow", (e) => { if (e.persisted) syncVoter(); });
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") syncVoter(); });

// ---- vote tab --------------------------------------------------------------
const CHOICES = [["favour", "In favour", "check"], ["against", "Against", "x"], ["abstain", "Abstain", "minus"]];
const amendOpen = new Set();   // motions whose "Amendment to motion N" fold is open: a redraw keeps it open
function voteBody() {
  // Every voter (courtesy and write-ins included) sees the same ballot. The
  // weighting (0 for courtesy) is applied behind the scenes; leadership sees it
  // in the Voters table, but it is never surfaced to the voter.
  // Once a vote is cast on this device it is locked to that name: "Not you?"
  // becomes "Switch voter", which says the vote already cast stays counted and
  // to tell the chair if it was not yours (only Admin can remove it). A name is
  // confirmed before it is used ("Vote as <Name>?"), so a mis-tap is caught
  // before the first vote. The console marks a phone used for more than one name.
  const bound = deviceBound();
  const head = `<div class="voter-line"><span class="ed-muted">Voting as <strong class="notranslate" translate="no">${escapeHtml(me.name)}</strong></span>
    ${bound ? `<button type="button" id="switch-voter" class="ed-btn ed-btn-plain linkbtn">Switch voter</button>`
            : `<button type="button" id="change-name" class="ed-btn ed-btn-plain linkbtn">Not you?</button>`}</div>${nameAskHTML(bound)}${writeinNote()}`;
  if (board === undefined && !boardSlow) return head + `<p class="ed-hint">Connecting...</p>`;
  const ci = checkInHTML();
  // No board yet after 15 s. Online (a slow first load, voting-23, G82): still
  // connecting. "No connection" only while the phone reports being offline.
  if (board === undefined) {
    const msg = dbSilent ? DB_SILENT_MSG : navigator.onLine === false ? "No connection. Voting will work again when it reconnects."
      : "Still connecting... Voting will start when it connects. If this stays, switch to mobile data.";
    return head + `<p class="notice">${icon("alert", 20)}<span>${msg}</span></p>`;
  }
  const open = openMotion();
  if (open) {
    // Only reveal a choice THIS device sent under this name (its receipt):
    // you can't peek at how another person voted.
    const sent = receiptFor(open.id, me.slug);
    // What the server holds under this name, once known: gone or changed
    // elsewhere, the phone no longer shows its vote as recorded.
    const state = ownState(open, sent);
    const mine = state === "missing" || state === "changed" ? null : sent;
    const note = ownNote(open, state);
    // Several picks: the tiles this phone sent are unticked once, too.
    if (!mine && sent && draft.pollId === open.id && draft.slug === me.slug && !draft.cleared) draft = { ...freshDraft(open.id, me.slug, null), cleared: true };
    // The check-in card goes under the ballot while a motion is open, so
    // nothing it does (a tap, Skip, a message) can move the vote tiles.
    if (open.kind === "choice") return head + choiceBallot(open, mine, note) + receiptLine(open, mine) + ci;
    const busy = busyTap(open);
    const tile = ([c, l, ic]) => `<button type="button" class="vote${busy && busy.choice === c ? " sending" : ""}" data-c="${c}" aria-pressed="${!!(mine && mine.choice === c)}"${busy && busy.choice === c ? ` aria-busy="true"` : ""}${holding() ? " disabled" : ""}>${icon(ic, 26)}${l}</button>`;
    const revote = open.revoteOf ? `<p class="ed-hint"><span class="ed-pill ed-pill-info">Re-vote</span> Reason: ${escapeHtml(open.revoteReason || "")}</p>` : "";
    return head + `
      <span class="ed-pill ed-pill-good"><span class="dot"></span>Voting open</span>${newMotionPill()}
      ${open.number ? `<p class="motion-num">Motion ${escapeHtml(open.number)}</p>` : ""}
      <h2 class="motion-text notranslate" translate="no" data-land tabindex="-1">${escapeHtml(open.text)}</h2>${revote}${againHTML(open, mine)}
      ${open.amendsNumber ? `<details class="about amend-fold" data-amend="${escapeHtml(open.id)}"${amendOpen.has(open.id) ? " open" : ""}><summary data-fold="${escapeHtml(open.id)}">Amendment to motion ${escapeHtml(open.amendsNumber)}</summary><p class="ed-hint notranslate" translate="no">${escapeHtml(open.amendsText || "")}</p></details>` : ""}
      ${((open.rule && open.rule.threshold) || open.threshold) === "twoThirds" ? `<p class="ed-hint">Needs two-thirds of the points for and against to pass. Abstaining does not count either way.</p>` : ""}
      <div class="votes" role="group" aria-label="Your vote">${CHOICES.map(tile).join("")}</div>
      ${sendingLine(busy)}${voteMsgHTML(open)}${note}
      <p class="ed-hint">${mine ? `You voted <strong>${escapeHtml(labelOf(mine.choice))}</strong>. You can change it until voting closes.`
        : "You have not voted on this yet."}</p>${receiptLine(open, mine)}${ci}`;
  }
  return head + voteMsgHTML(null) + ci + `<div class="ed-empty">${icon("clock", 40)}
    <strong data-land tabindex="-1">No motion open right now</strong>
    <span>${board === null ? "Voting starts once the Admin console has been opened." : "Closed motions appear under Results."}</span></div>`;
}

// "Recorded: In favour. Receipt 7F3KQ. 12:04." and, while the motion is open,
// "Check my recorded vote" (once it closes, only Admin can read ballots).
function receiptLine(open, mine) {
  if (!mine || !mine.code) return "";
  const what = mine.choice === "pick" ? "your picks" : labelOf(mine.choice);
  return `<p class="ed-hint receipt-line">Recorded${open.number ? ` for Motion ${escapeHtml(open.number)}` : ""}: ${escapeHtml(what)}. Receipt <span class="receipt-code notranslate" translate="no">${escapeHtml(mine.full || mine.code)}</span>. ${escapeHtml(clockTime(mine.at))}.</p>
    ${checks.has(open.id) ? checkNote(open.id, checks.get(open.id))
      : `<div><button type="button" class="ed-btn ed-btn-tinted btn-sm" data-check="${escapeHtml(open.id)}">Check my recorded vote</button></div>`}`;
}
// The newest tap, while it is on its way to this motion.
function busyTap(open) { return sendingTap && sendingTap.pollId === open.id ? sendingTap : null; }
function sendingLine(busy) {
  return busy ? `<p class="ed-hint sending-line">Sending your vote... keep this page open.</p>` : "";
}
function newMotionPill() {
  return holding() && holdNew ? ` <span class="ed-pill ed-pill-warn new-motion">New motion</span>` : "";
}
// What a casting problem says where it is shown. Under its own motion's ballot,
// its text. Anywhere else it names its motion (the phone may have moved on to
// the next one before the answer came), and says what is open now.
function msgText(m, open) {
  if (open && m.pollId === open.id) return m.text;
  if ((!open && !m.number) || m.kind === "limit") return m.text;
  const subject = m.number ? `Motion ${m.number}` : open ? "The last motion" : "Voting";
  let t = m.kind === "late" ? `${subject} closed before your vote reached it. It was not counted.${/earlier vote stands/.test(m.text) ? " Your earlier vote stands." : ""}`
    : m.kind === "unknown" || m.kind === "notyet" ? `${subject} closed before this phone heard back. Your vote may have been counted. Ask ED leadership to check under your name.`
    : `${subject} closed. Your vote on it was not recorded.`;
  if (open) t += ` ${open.number ? `Motion ${open.number}` : "A new motion"} is open now: vote below.`;
  return t;
}
function voteMsgHTML(open) {
  return voteMsg ? `<p class="ed-error err">${icon("alert", 18)}<span>${escapeHtml(msgText(voteMsg, open))}</span></p>` : "";
}
function checkNote(id, c) {
  return `<p class="${c.ok ? "ed-hint" : "notice"}" data-checknote="${escapeHtml(id)}" tabindex="-1">${c.ok ? "" : icon("alert", 18)}<span>${escapeHtml(c.text)}</span></p>`;
}

// ---- check-in (only while the meeting is open and check-in is on) -----------
// One tap, never needed to vote. Kept on the phone: meetingId -> { slug, mode,
// bySlug } (since voting-21 one per name, like the receipts; the top level is
// the newest, for a tab of the previous release). Read through checkInOf.
// checkInFor: the meeting the message and the Change view belong to.
let checkInMsg = "", checkInAgain = false, checkInFor = null, checkInSeq = 0;
function checkIns() { try { return JSON.parse(ls.get("ed_checkin") || "{}") || {}; } catch (e) { return {}; } }
function keepCheckIn(mid, rec) {
  const c = checkIns();
  const e = own1(c, mid) ? c[mid] : null;
  const by = e && e.bySlug && typeof e.bySlug === "object" ? { ...e.bySlug } : {};
  if (e && e.slug && !own1(by, e.slug)) by[e.slug] = { slug: e.slug, mode: e.mode };
  c[mid] = { ...rec, bySlug: { ...by, [rec.slug]: rec } };
  ls.set("ed_checkin", JSON.stringify(c));
}
// What this phone recorded for this name at this meeting, or null.
function checkInOf(mid, slug) {
  const c = checkIns();
  const e = own1(c, mid) ? c[mid] : null;
  if (!e || !slug) return null;
  if (e.slug === slug) return { slug, mode: e.mode };   // the newest (also what an older tab wrote)
  return own1(e.bySlug, slug) ? e.bySlug[slug] : null;
}
function checkInHTML() {
  const m = board && board.meeting;
  if (!m || m.status !== "open" || !m.checkIn) return "";
  // A new meeting starts clean: nothing left over from the last one.
  if (m.id !== checkInFor) { checkInFor = m.id; checkInMsg = ""; checkInAgain = false; }
  const rec = checkInOf(m.id, me.slug);
  if (rec && !checkInAgain) {
    if (rec.mode === "skip") return `<p class="ed-hint checked-in">Not checked in. <button type="button" id="ci-again" class="ed-btn ed-btn-plain linkbtn">Check in</button></p>`;
    return `<p class="ed-hint checked-in">Checked in: ${rec.mode === "remote" ? "remote" : "in the room"}. <button type="button" id="ci-change" class="ed-btn ed-btn-plain linkbtn">Change</button></p>`;
  }
  // Change (a check-in is on the server): only Admin can take a name off
  // attendance, so the phone offers no Skip that would look like it did.
  const changing = rec && rec.mode !== "skip";
  return `<div class="card-inset stack-sm checkin-card" role="group" aria-labelledby="ci-title">
    <p id="ci-title"><strong>Checking in to ${escapeHtml(m.title)}.</strong> Where are you joining from?</p>
    <div class="row"><button type="button" class="ed-btn ed-btn-tinted btn-sm" data-ci="room">In the room</button>
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-ci="remote">Remote</button>
      ${changing ? `<button type="button" class="ed-btn ed-btn-plain btn-sm" data-ci="keep">Keep as is</button>`
        : `<button type="button" class="ed-btn ed-btn-plain btn-sm" data-ci="skip">Skip</button>`}</div>
    ${changing ? `<p class="ed-hint">To take your name off attendance, ask the chair.</p>` : ""}
    ${checkInMsg ? `<p class="ed-error err">${icon("alert", 18)}<span>${escapeHtml(checkInMsg)}</span></p>` : ""}
  </div>`;
}
async function doCheckIn(mode) {
  const m = board && board.meeting;
  if (!m || !me) return;
  if (nameMoved("check in")) return;
  checkInMsg = "";
  if (mode === "keep") { checkInAgain = false; render(); focusId("ci-change"); return; }
  if (mode === "skip") { keepCheckIn(m.id, { slug: me.slug, mode: "skip" }); checkInAgain = false; render(); focusId("ci-again"); return; }
  const who = me, seq = ++checkInSeq;
  // Still this meeting, still open, and no newer tap since this one.
  const current = () => seq === checkInSeq && board && board.meeting && board.meeting.id === m.id && board.meeting.status === "open";
  const sent = checkIn(m.id, who, mode, sessionId);
  checkInsOut++;
  const out = () => { checkInsOut--; };
  sent.then(out, out);
  const done = () => {
    keepCheckIn(m.id, { slug: who.slug, mode });
    if (!me || me.slug !== who.slug) return;
    checkInMsg = "";
    checkInAgain = false;
    notify(mode === "remote" ? "Checked in: remote." : "Checked in: in the room.");
  };
  // Refused: this phone's board may be out of date (the meeting may have
  // ended), so read it once before choosing the words.
  const failed = async (e) => {
    console.warn(e);
    if (classify(e) !== "refused") { checkInMsg = "Not sent: no connection. Try again."; announce(checkInMsg); return; }
    await recheckBoard(true);
    const now = board && board.meeting;
    if (now && now.id === m.id && now.status === "open") { checkInMsg = "Check-in is not available yet."; announce(checkInMsg); return; }
    checkInMsg = "Check-in is closed for this meeting.";
    notify(checkInMsg);   // the card itself has gone with the meeting
  };
  try {
    await withTimeout(sent, 10000);
    done();
  } catch (e) {
    if (e && e.code === "timeout") {
      // Nothing is queued: the answer may still come. If it does, it counts.
      checkInMsg = "No answer yet. Tap again, or wait.";
      announce(checkInMsg);
      sent.then(() => { if (current()) { done(); render(); } },
        async (err) => { if (current()) { await failed(err); render(); } });
    } else if (current()) await failed(e);
    else console.warn(e);
  }
  render();
}
// Keyboard focus stays on the check-in line or card after it is redrawn.
function focusId(id) { const el = document.getElementById(id); if (el) el.focus({ preventScroll: true }); }
function focusCard() { const el = document.querySelector('button[data-ci="room"]'); if (el) el.focus({ preventScroll: true }); }

// A question or election: one tile per option, plus Abstain. Picking 1: a tap
// is the vote. Picking more (voting-21): the tiles and Abstain only choose, and
// "Submit vote" sends. What is ticked is a draft that belongs to one motion and
// one name (a new name on a shared phone starts empty), and the screen always
// says whether it has been sent. While it is on its way the ballot is locked.
let draft = { pollId: null, slug: null, picks: new Set(), abstain: false };
function freshDraft(pollId, slug, mine) {
  return { pollId, slug, picks: new Set(mine && mine.choice === "pick" ? mine.picks || [] : []), abstain: !!(mine && mine.choice === "abstain") };
}
function clearDraft() { draft = freshDraft(null, null, null); }
// The draft as a ballot: Abstain, or the picks in the question's option order
// (so the same picks are never a new submission).
function draftBallot(open) {
  return draft.abstain ? ["abstain", []] : ["pick", (open.optionIds || []).filter((id) => draft.picks.has(id))];
}
function choiceBallot(open, mine, note) {
  const seats = open.seats || 1;
  const multi = seats > 1;
  if (multi && (draft.pollId !== open.id || draft.slug !== me.slug)) draft = freshDraft(open.id, me.slug, mine);
  // What this phone recorded under this name, and whether the ticks differ from it.
  const sentPicks = mine && mine.choice === "pick" ? mine.picks || [] : [];
  const sentAbstain = !!(mine && mine.choice === "abstain");
  const dirty = multi && (draft.abstain !== sentAbstain || draft.picks.size !== sentPicks.length || sentPicks.some((id) => !draft.picks.has(id)));
  const valid = draft.abstain || draft.picks.size > 0;
  const chosen = (id) => (multi ? draft.picks.has(id) : !!(mine && mine.choice === "pick" && (mine.picks || []).includes(id)));
  const unsent = (id) => multi && draft.picks.has(id) && !sentPicks.includes(id);
  // On its way: the tapped tile (one pick), Abstain, or Submit (several picks).
  const busy = busyTap(open);
  const off = holding() ? " disabled" : "";
  const lock = multi && busy ? " disabled" : off;   // several picks: nothing changes under a send
  const sendingAttrs = (on) => (on ? ` aria-busy="true"` : "");
  const unsentAttrs = (on) => (on ? ` data-unsent="true"` : "");
  const unsentTag = (on) => (on ? `<span class="unsent-tag" aria-hidden="true">Not sent</span><span class="sr">, not sent yet</span>` : "");
  const pickBusy = (id) => !!busy && !multi && busy.choice === "pick" && (busy.picks || []).includes(id);
  const tiles = (open.options || []).map((o) => `<button type="button" class="vote option${pickBusy(o.id) ? " sending" : ""}" data-pick="${escapeHtml(o.id)}" aria-pressed="${chosen(o.id)}"${sendingAttrs(pickBusy(o.id))}${unsentAttrs(unsent(o.id))}${lock}><span class="opt-label notranslate" translate="no">${escapeHtml(o.label)}</span>${unsentTag(unsent(o.id))}</button>`).join("");
  const abstainBusy = !!busy && !multi && busy.choice === "abstain";
  const abstainUnsent = multi && draft.abstain && !sentAbstain;
  // Several picks: Abstain is drafted like a name (data-draft-abstain), not sent.
  const abstain = multi
    ? `<button type="button" class="vote option abstain-tile" data-draft-abstain="1" aria-pressed="${draft.abstain}"${unsentAttrs(abstainUnsent)}${lock}>${icon("minus", 22)}<span class="opt-label">Abstain</span>${unsentTag(abstainUnsent)}</button>`
    : `<button type="button" class="vote option abstain-tile${abstainBusy ? " sending" : ""}" data-c="abstain" aria-pressed="${!!(mine && mine.choice === "abstain")}"${sendingAttrs(abstainBusy)}${off}>${icon("minus", 22)}Abstain</button>`;
  const revote = open.revoteOf ? `<p class="ed-hint"><span class="ed-pill ed-pill-info">${/^run-off/i.test(open.revoteReason || "") ? "Run-off" : "Re-vote"}</span> Reason: ${escapeHtml(open.revoteReason || "")}</p>` : "";
  const labels = Object.fromEntries((open.options || []).map((o) => [o.id, o.label]));
  const said = mine ? (mine.choice === "abstain" ? "You abstained." : `You voted for <span class="notranslate" translate="no">${escapeHtml((mine.picks || []).map((id) => labels[id] || id).join(" and "))}</span>.`) : "";
  return `
    <span class="ed-pill ed-pill-good"><span class="dot"></span>Voting open</span>${newMotionPill()}
    ${open.number ? `<p class="motion-num">Motion ${escapeHtml(open.number)}</p>` : ""}
    <h2 class="motion-text notranslate" translate="no" data-land tabindex="-1">${escapeHtml(open.text)}</h2>${revote}${againHTML(open, mine)}
    <p class="ed-hint">${multi ? `Pick up to ${seats}, or Abstain, then tap Submit vote.` : open.style === "election" ? "Pick 1 candidate." : "Pick 1."}${seats === 1 && open.threshold === "majority" ? " The winner needs more than half of the points." : ""}</p>
    <div class="votes options" role="group" aria-label="Your vote">${tiles}
      ${abstain}</div>
    ${multi ? pickBar(open, { busy, off, dirty, valid, mine, recordedNow: mine ? choiceWords(open, mine) : "" }) : sendingLine(busy)}
    ${voteMsgHTML(open)}${note || ""}
    <p class="ed-hint">${said ? `${said} You can change it until voting closes.` : "You have not voted on this yet."}</p>`;
}
// Several picks: one line that says whether the ticks have been sent, and
// Submit vote, in a bar that stays at the bottom of the screen.
function pickBar(open, { busy, off, dirty, valid, mine, recordedNow }) {
  const seats = open.seats || 1;
  const now = recordedNow ? ` Recorded now: ${escapeHtml(recordedNow)}.` : "";
  let line;
  if (busy) line = `<p class="ed-hint sending-line" id="pick-count">Sending your vote... keep this page open.</p>`;
  else if (dirty && valid) line = `<p class="notice" id="pick-count">${icon("alert", 20)}<span>Not sent yet. Tap Submit vote to ${draft.abstain ? "abstain" : "record your picks"}.${now}</span></p>`;
  else if (dirty) line = `<p class="ed-hint" id="pick-count">Pick up to ${seats}, or Abstain.${now}</p>`;
  else if (mine) line = `<p class="ed-hint" id="pick-count">${mine.choice === "abstain" ? "Your vote is recorded." : "Your picks are recorded."}</p>`;
  else line = `<p class="ed-hint" id="pick-count">Nothing picked yet.</p>`;
  const label = busy ? "Sending..." : !dirty && mine ? "Recorded" : "Submit vote";
  const can = !busy && !off && dirty && valid;
  return `<div class="pick-bar">${line}<div><button type="button" id="submit-picks" class="ed-btn ed-btn-filled"${busy ? ` aria-busy="true"` : ""}${can ? "" : " disabled"}>${label}</button></div></div>`;
}

// ---- results tab (from the board; earlier ones on a tap) -------------------
// An entry with no wording is never shown (voting-22): a laptop a step behind
// can leave a part-entry ({ number, pos }) for a motion another laptop moved
// to the Trash or archived.
const shownEntry = (e) => !!e && typeof e.text === "string";
function resultsBody() {
  const entries = board && board.results ? Object.entries(board.results).filter(([, e]) => shownEntry(e)).sort((a, b) => b[1].pos - a[1].pos) : [];
  // The motion that closed last comes first (after an amendment, or a re-open,
  // agenda order would put another motion's verdict on top).
  const latest = board && board.lastClosedId && board.results && shownEntry(board.results[board.lastClosedId]) ? board.lastClosedId : null;
  if (latest) entries.sort((a, b) => (b[0] === latest) - (a[0] === latest));
  const title = board && board.meeting ? "This meeting" : "Latest results";
  const cards = entries.map(([id, e]) => resultCard(id, e, { latest: id === latest, onBoard: true })).join("");
  let html = entries.length ? `<h2 class="section-title" data-land tabindex="-1">${title}</h2>${cards}`
    : `<div class="card"><div class="ed-empty"><strong data-land tabindex="-1">No results yet</strong><span>Closed motions will appear here.</span></div></div>`;
  html += earlierHTML();
  return html;
}
function resultWords(r) { return verdictHTML(outcomeKind(r), escapeHtml(outcomeWords(r, "voter"))); }
function resultCard(id, e, opts = {}) {
  const pills = [];
  if (opts.latest) pills.push(`<span class="ed-pill ed-pill-info">Latest result</span>`);
  if (e.supersededBy) pills.push(`<span class="ed-pill ed-pill-quiet">Replaced by a re-vote</span>`);
  else if (e.revoteOf) pills.push(`<span class="ed-pill ed-pill-info">Re-vote</span>`);
  else pills.push(`<span class="ed-pill ed-pill-quiet">Closed</span>`);
  const top = `<div class="row">${pills.join("")}</div>${e.number ? `<p class="motion-num">Motion ${escapeHtml(e.number)}</p>` : ""}<h2 class="motion-text notranslate" translate="no">${escapeHtml(e.text)}</h2>`;
  let body;
  let r = e.result;
  let note = "";
  if (!r) {
    const st = staleFor(id, e);
    if (st.result) { r = st.result; note = `<p class="ed-hint">Count from the ballots. The saved result will replace it.</p>`; }
    else if (st.state === "failed") note = `<p class="ed-hint">The result will appear when leadership's laptop saves it.</p>`;
  } else stale.delete(id);
  // Until a result exists we know nothing: an empty count reads "No quorum",
  // which on a meeting-room screen looks like a real result.
  body = r && r.kind === "choice" ? `${resultWords(r)}${choiceBars(r)}`
    : r ? `${resultWords(r)}${stackedBar(r.weight)}
    <p class="legend"><span><i class="sw favour"></i>In favour</span><span><i class="sw against"></i>Against</span><span><i class="sw abstain"></i>Abstain</span></p>`
    : `<p class="ed-hint">Counting votes…</p>`;
  const extra = [];
  if (e.revoteOf) extra.push(`<p class="ed-hint">Reason for the re-vote: ${escapeHtml(e.revoteReason || "")}</p>`);
  if (e.supersededBy) extra.push(`<p class="ed-hint">${board && board.results && board.results[e.supersededBy] ? `<a href="#r-${escapeHtml(e.supersededBy)}">See the re-vote result.</a>` : "See the re-vote result when it closes."}</p>`);
  const rc = me && receiptFor(id, me.slug);
  const at = me && attempts()[id];
  const tried = at && at.slug === me.slug ? ATTEMPT_WORDS[at.state] : "";
  if (rc && rc.code) {
    const what = rc.choice === "pick" ? "your picks" : labelOf(rc.choice);
    // Closed: the ballots are Admin only, so the check is Admin's (the console
    // shows the same code from the stored ballot).
    extra.push(`<div class="stack-sm receipt-box"><p class="ed-hint">Your receipt: <span class="receipt-code notranslate" translate="no">${escapeHtml(rc.full || rc.code)}</span> (${escapeHtml(what)})</p>
      ${checks.has(id) ? checkNote(id, checks.get(id)) : ""}
      <p class="ed-hint">To check what was recorded under your name, show this code to ED leadership (the Admin console shows the same code). It does not prove who tapped.</p></div>`);
  } else if (tried) {
    // A vote that came too late, or that this phone could not confirm: it
    // stays said here after the toast has gone.
    extra.push(`<p class="notice attempt-note">${icon("alert", 18)}<span>${escapeHtml(tried)}</span></p>`);
  } else if (opts.onBoard && me) {
    // A vote missed behind another app: say so plainly on this meeting's results.
    // On a shared phone (or a name re-spelled since), another name's vote from
    // this phone is not "no vote": say it went under another name (fix round 6).
    const other = Object.keys(bySlugOf(receipts()[id])).some((k) => k !== me.slug);
    extra.push(`<p class="ed-hint no-vote">${other ? "This phone sent no vote under your name on this motion. It sent one under another name."
      : "This phone sent no vote on this motion."}</p>`);
  }
  if (e.reopenCount && e.priorOutcome) extra.push(`<p class="ed-hint">Re-opened ${e.reopenCount === 1 ? "once" : e.reopenCount + " times"}. Earlier count: ${escapeHtml(outcomeWords(e.priorOutcome, "voter"))} (${fmt(e.priorOutcome.weight.favour)} to ${fmt(e.priorOutcome.weight.against)} points).</p>`);
  return `<div class="card stack" id="r-${escapeHtml(id)}">${top}${body}${note}${extra.join("")}</div>`;
}
// "Check my recorded vote": one read of this name's ballot, compared with the
// phone's receipt: the code (count.js receiptMatches) AND what the phone
// recorded (the choice, the picks as a set, the change count), so a ballot
// with other picks never reads as a match even if its code came out the same
// (voting-23). On a match it names the picks.
const checks = new Map();   // motion id -> { ok, text }
function sameAsReceipt(id, v, rc) {
  if (!receiptMatches(rc.full || rc.code, id, v) || v.choice !== rc.choice) return false;
  if (rc.n && (v.submissionCount || 1) !== rc.n) return false;
  if (rc.choice !== "pick") return true;
  const set = (x) => JSON.stringify((Array.isArray(x) ? x : []).map(String).sort());
  return set(v.picks) === set(rc.picks);
}
// "Dr A, Dr C" from the open motion's options (an id it does not know: "your picks").
function picksWords(id, v) {
  const open = openMotion();
  const labels = open && open.id === id ? Object.fromEntries((open.options || []).map((o) => [o.id, o.label])) : {};
  const ids = Array.isArray(v.picks) ? v.picks : [];
  return ids.length && ids.every((p) => own1(labels, p)) ? ids.map((p) => labels[p]).join(", ") : "your picks";
}
async function checkMyVote(id) {
  const rc = receiptFor(id, me.slug);
  if (!rc) return;
  try {
    const v = await withTimeout(getOwnBallot(id, rc.slug), 10000);
    if (!v) checks.set(id, { ok: false, text: "No vote is recorded under your name. Please tell leadership." });
    else if (sameAsReceipt(id, v, rc)) {
      const what = v.choice === "pick" ? picksWords(id, v) : labelOf(v.choice);
      checks.set(id, { ok: true, text: `Recorded under your name: ${what}. It matches this phone's receipt.` });
    } else checks.set(id, { ok: false, text: "It does not match this phone's receipt. Please tell leadership." });
  } catch (e) {
    // Refused: normal once the motion has closed (its ballots are Admin only),
    // which may reach the server before this phone hears of it.
    const closed = classify(e) === "refused" && await closedNow(id);
    if (closed) checks.set(id, { ok: false, text: "Voting on this motion has closed. To check what was recorded, show your receipt code to ED leadership." });
    else {
      checks.set(id, { ok: false, text: classify(e) === "refused" ? "Could not check right now. Please tell leadership." : "No connection. Try again." });
      setTimeout(() => { checks.delete(id); render(); }, 4000);
    }
  }
  announce(checks.get(id).text);
  render();
}

// Has this motion closed on the server (one read; false if it cannot tell)?
async function closedNow(id) {
  try { const st = await withTimeout(pollStatusNow(id), 5000); return !!st && st !== "open"; } catch (e) { return false; }
}

// A board entry still without a result 30 seconds after THIS phone received it
// (the phone's own timer: phone clocks can be minutes off) is counted once from
// its ballots, the same way the console saves it. Only with the Admin sign-in:
// a closed motion's ballots are Admin only, so an ED phone waits for the save.
function staleFor(id, e) {
  let st = stale.get(id);
  if (!st) {
    st = { state: "waiting", result: null };
    stale.set(id, st);
    st.timer = setTimeout(async () => {
      if (!board || !board.results || !board.results[id] || board.results[id].result) return;
      if (!isLeader(member)) { st.state = "failed"; render(); return; }
      st.state = "counting";
      try { st.result = await withTimeout(countOnce(id), 15000); st.state = "done"; }
      catch (err) { console.warn(err); st.state = "failed"; }
      render();
    }, 30000);
  }
  return st;
}

function earlierHTML() {
  const e = earlier;
  if (e.state === "idle") return `<div class="card"><button type="button" id="earlier-load" class="ed-btn ed-btn-tinted">Show earlier results</button></div>`;
  if (e.state === "loading") return `<div class="card"><p class="ed-hint">Loading earlier results...</p></div>`;
  if (e.state === "error") return `<div class="card stack"><p class="notice">${icon("alert", 20)}<span>Could not load earlier results. Check your connection.</span></p><button type="button" id="earlier-load" class="ed-btn ed-btn-tinted">Try again</button></div>`;
  const onBoard = new Set(Object.keys((board && board.results) || {}));
  const list = e.entries.filter((x) => !onBoard.has(x.id));
  if (!list.length) return `<div class="card"><p class="ed-hint">No earlier results.</p></div>`;
  // Grouped by meeting (or by the day they closed), newest first.
  const groups = [];
  list.forEach((x) => {
    const key = x.meetingId || x.meetingDate || "";
    let g = groups.find((y) => y.key === key);
    if (!g) { g = { key, title: x.meetingTitle ? `${x.meetingTitle}, ${niceDate(x.meetingDate)}` : (x.meetingDate ? niceDate(x.meetingDate) : "Earlier"), items: [] }; groups.push(g); }
    g.items.push(x);
  });
  return `<h2 class="section-title">Earlier results</h2>` + groups.map((g) => `<h3 class="group-title">${escapeHtml(g.title)}</h3>`
    + g.items.map((x) => resultCard(x.id, { ...x, pos: 0 })).join("")).join("")
    + (e.truncated ? `<p class="ed-hint">Older results are in leadership's records.</p>` : "");
}
async function loadEarlier() {
  earlier = { state: "loading" };
  render();
  try {
    const h = await withTimeout(getHistoryOnce(), 10000);
    earlier = { state: "ok", entries: (h && h.entries) || [], truncated: !!(h && h.truncated) };
  } catch (err) {
    console.warn(err);
    if (classify(err) === "refused") { signedOutAgain(); return; }
    earlier = { state: "error" };
  }
  render();
}

// Switch voter, and Not you? after a check-in, ask on the page (voting-23,
// G71): a tap shows the question under the link, with Yes and Cancel; never
// the browser's confirm(), which a phone browser can stop showing, leaving the
// link doing nothing. It belongs to the name on screen and survives redraws.
let nameAsk = null;   // { kind: "switch" | "change", slug } while asking
function nameAskOf(bound) {
  return nameAsk && me && nameAsk.slug === me.slug && nameAsk.kind === (bound ? "switch" : "change") ? nameAsk : null;
}
function nameAskHTML(bound) {
  const a = nameAskOf(bound);
  if (!a) return "";
  const lines = a.kind === "switch"
    ? ["Switch to another name on this phone?",
      `The vote already cast under ${me.name} stays counted. If that is not your name, tell the chair now, before voting closes, so Admin can remove it.`,
      "Admin sees when one phone is used for more than one name."]
    : [`You checked in as ${me.name}. That check-in stays. Tell the chair so Admin can remove it.`, "Pick another name?"];
  return `<div id="name-ask-box" class="card-inset stack-sm" role="group" aria-labelledby="name-ask-text">
    <div id="name-ask-text" class="stack-sm">${lines.map((l) => `<p>${escapeHtml(l)}</p>`).join("")}</div>
    <div class="row"><button type="button" id="name-ask-yes" class="ed-btn ed-btn-filled btn-sm">${a.kind === "switch" ? "Yes, switch" : "Yes, pick another name"}</button>
      <button type="button" id="name-ask-no" class="ed-btn ed-btn-plain btn-sm">Cancel</button></div></div>`;
}
function askNameChange(kind) {
  if (!nameAskOf(deviceBound())) { nameAsk = { kind, slug: me.slug }; render(); }
  const no = document.getElementById("name-ask-no");
  if (no) no.focus({ preventScroll: true });
}
function dropNameAsk(focusId) {
  nameAsk = null; render();
  const el = focusId && document.getElementById(focusId);
  if (el) el.focus({ preventScroll: true });
}

// ---- wiring ----------------------------------------------------------------
function wireVoter() {
  document.querySelectorAll("details[data-amend]").forEach((d) => d.addEventListener("toggle", () => {
    if (d.open) amendOpen.add(d.dataset.amend); else amendOpen.delete(d.dataset.amend);
  }));
  document.querySelectorAll("[data-vtab]").forEach((t) =>
    t.addEventListener("click", () => { voterTab = t.dataset.vtab; render(); }));
  const cn = document.getElementById("change-name");
  if (cn) cn.addEventListener("click", (e) => {
    e.preventDefault();
    if (stillSending()) return;
    if (deviceBound()) { notify("This device is locked after voting."); return; }
    // A check-in under this name stays on the meeting's attendance (only
    // Admin can take it off): say so before the name goes.
    const m = board && board.meeting;
    const ci = m && m.status === "open" ? checkInOf(m.id, me.slug) : null;
    if (ci && (ci.mode === "room" || ci.mode === "remote")) { askNameChange("change"); return; }
    ls.del("ed_voter"); me = null; nameChanged(); render();
  });
  const ay = document.getElementById("name-ask-yes");
  if (ay) ay.addEventListener("click", () => {
    const a = nameAskOf(deviceBound());
    if (!a || stillSending()) return;
    nameAsk = null;
    // Switch voter clears the lock and the name, but KEEPS the device id
    // (ed_session_id), so the console still sees one phone used for more than one name.
    if (a.kind === "switch") ls.del("ed_bound");
    ls.del("ed_voter"); me = null; nameChanged(); render();
  });
  const an = document.getElementById("name-ask-no");
  if (an) an.addEventListener("click", () => dropNameAsk(deviceBound() ? "switch-voter" : "change-name"));
  const fn = document.getElementById("find-name");
  if (fn) fn.addEventListener("click", () => {
    if (stillSending()) return;
    dropName(""); render();
  });
  const sv = document.getElementById("switch-voter");
  if (sv) sv.addEventListener("click", (e) => {
    e.preventDefault();
    if (stillSending()) return;
    askNameChange("switch");
  });
  document.querySelectorAll("button[data-c]").forEach((b) =>
    b.addEventListener("click", () => submit(b.dataset.c, b.dataset.c === "abstain" && openMotion() && openMotion().kind === "choice" ? [] : undefined)));
  document.querySelectorAll("button[data-pick]").forEach((b) => b.addEventListener("click", () => {
    const open = openMotion();
    if (!open) return;
    const id = b.dataset.pick;
    if ((open.seats || 1) === 1) { submit("pick", [id]); return; }
    if (busyTap(open) || draft.pollId !== open.id || draft.slug !== me.slug) return;   // locked while sending
    if (draft.picks.has(id)) draft.picks.delete(id);
    else if (draft.picks.size < open.seats) { draft.picks.add(id); draft.abstain = false; }
    else { notify(`Pick up to ${open.seats}. Untick one first.`); return; }
    announce(`You picked ${draft.picks.size}.`);
    render();
    const again = document.querySelector(`button[data-pick="${CSS.escape(id)}"]`); if (again) again.focus();
  }));
  const da = document.querySelector("button[data-draft-abstain]");
  if (da) da.addEventListener("click", () => {
    const open = openMotion();
    if (!open || busyTap(open) || draft.pollId !== open.id || draft.slug !== me.slug) return;
    draft.abstain = !draft.abstain;
    if (draft.abstain) draft.picks.clear();
    render();
    const again = document.querySelector("button[data-draft-abstain]"); if (again) again.focus();
  });
  const sp = document.getElementById("submit-picks");
  if (sp) sp.addEventListener("click", () => {
    const open = openMotion();
    if (!open || busyTap(open) || draft.pollId !== open.id || draft.slug !== me.slug) return;
    submit(...draftBallot(open));
  });
  const el = document.getElementById("earlier-load");
  if (el) el.addEventListener("click", loadEarlier);
  document.querySelectorAll("button[data-ci]").forEach((b) => b.addEventListener("click", () => doCheckIn(b.dataset.ci)));
  const cc = document.getElementById("ci-change"); if (cc) cc.addEventListener("click", () => { checkInAgain = true; render(); focusCard(); });
  const ca = document.getElementById("ci-again"); if (ca) ca.addEventListener("click", () => { checkInAgain = true; render(); focusCard(); });
  document.querySelectorAll("button[data-check]").forEach((b) => b.addEventListener("click", () => { b.disabled = true; checkMyVote(b.dataset.check); }));
}
// ---- sending a vote (voting-21) ----------------------------------------------
// Every tap is numbered. The newest tap on a motion is the one that counts:
// castVote's isLatest makes an older send still on its way give up without
// writing, so a quick correction can never be overwritten by the first tap.
// The tiles stay live while a vote is on its way, and the tapped one says so
// at once. Only the newest tap shows a message or a toast; the receipt
// follows the newest tap the server confirmed.
let tapSeq = 0;                 // every vote tap on this phone
const latestTap = new Map();    // motion id -> its newest tap
const okTap = new Map();        // motion id -> the newest tap the server confirmed
let sendingTap = null;          // the newest tap, while on its way: { pollId, number, seq, choice, picks, who }
// While a vote is on its way the name stays: a change now would leave the vote
// under one name and the phone's lock and receipt under another.
function stillSending() {
  if (!sending && !sendingTap) return false;
  notify("Wait a moment: your vote is still sending.");
  return true;
}
function submit(choice, picks) {
  const open = openMotion();
  if (!open || !me || holding()) return;
  if (nameMoved()) return;
  const tap = { pollId: open.id, number: open.number || "", seq: ++tapSeq, choice, picks, who: me };
  latestTap.set(open.id, tap.seq);
  sendingTap = tap;
  voteMsg = null;   // a new tap: earlier messages are done with
  render();         // "Sending" before any answer
  send(tap);
}
async function send(tap) {
  const isLatest = () => latestTap.get(tap.pollId) === tap.seq;
  let sent;
  try {
    // resolve the voter's CURRENT category/weight at submit time (reflects any
    // leadership edits); write-ins keep their 0-weight snapshot.
    const v = tap.who;
    const rp = v.isWriteIn ? { group: v.group, weight: v.weight } : resolvedPerson(v.slug);
    sent = castVote({ pollId: tap.pollId, name: v.name, slug: v.slug, group: rp.group, weight: rp.weight,
      isWriteIn: v.isWriteIn, choice: tap.choice, sessionId, picks: tap.picks }, { isLatest });
    sending++;
    const done = () => { sending--; };
    sent.then(done, done);
    recorded(tap, await withTimeout(sent, 15000));
    // The server answered: if the screen still says "No connection", read the
    // board again (its listener may say nothing until the board changes).
    if (boardSlow) recheckBoard(true);
  } catch (e) {
    if (sent && e && e.code === "timeout") await notHeard(tap, sent);
    else await notRecorded(tap, e);
  }
  render();
}
// "Motion 2: In favour recorded." (no number: "Vote recorded: In favour").
function recordedWords(tap) {
  if (!tap.number) return tap.choice === "pick" ? "Vote recorded." : "Vote recorded: " + labelOf(tap.choice);
  return `Motion ${tap.number}: ${tap.choice === "pick" ? "Vote" : labelOf(tap.choice)} recorded.`;
}
function recorded(tap, count) {
  if (sendingTap === tap) sendingTap = null;
  if (tap.seq > (okTap.get(tap.pollId) || 0)) {
    okTap.set(tap.pollId, tap.seq);
    ls.set("ed_bound", tap.who.slug);   // lock this device to this person
    keepReceipt(tap.pollId, tap.who.slug, tap.choice, tap.picks, count);
    // The draft is left as it is: it was locked while this was on its way, and
    // ticks changed after a slow answer stay marked "Not sent".
  }
  // What the own-ballot listener held is older than this vote, and what it
  // heard while the vote was on its way was not used. The next snapshot says
  // what the server holds now.
  if (own && own.pollId === tap.pollId) own.ballot = undefined;
  if (tap.seq !== tapSeq) return;   // a newer tap speaks for itself
  if (voteMsg && voteMsg.pollId === tap.pollId) voteMsg = null;
  notify(recordedWords(tap));
}
function say(tap, kind, text) {
  if (tap.seq !== tapSeq) return;   // only the newest tap speaks
  voteMsg = { pollId: tap.pollId, number: tap.number, kind, text, at: Date.now() };
  notify(msgText(voteMsg, openMotion()));
}
// The send failed (it wrote nothing).
async function notRecorded(tap, e) {
  if (e && e.code === "superseded") return;   // a newer tap replaced it
  console.warn(e);
  if (sendingTap === tap) sendingTap = null;
  if (isLimit(e)) { say(tap, "limit", LIMIT_MSG); return; }
  // The database gave up under the room's votes (voting-21): not the Wi-Fi.
  if (isBusy(e)) { say(tap, "busy", "Not sent: many people are voting at once. Wait a few seconds and tap again."); return; }
  if (classify(e) !== "refused") { say(tap, "offline", "No connection. Your vote was not sent. Try again."); return; }
  const earlier = !!receiptFor(tap.pollId, tap.who.slug);
  const late = () => { if (!earlier && latestTap.get(tap.pollId) === tap.seq) keepAttempt(tap.pollId, tap.who.slug, "late"); };
  const still = openMotion();
  if (!still || still.id !== tap.pollId) { late(); say(tap, "late", "Voting on this motion has closed."); return; }
  // The close may have reached the server before this phone's board: ask once.
  // A refused vote writes nothing, so a vote sent earlier still stands.
  if (await closedNow(tap.pollId)) {
    late();
    say(tap, "late", "Voting closed before your vote arrived. It was not counted." + (earlier ? " Your earlier vote stands." : ""));
  } else say(tap, "refused", "Your vote could not be recorded. Please tell leadership.");
}
// No answer in 15 seconds. The vote may still have landed: read this name's
// ballot once; if it says what was sent, it counts as recorded. Otherwise the
// send keeps trying (Firebase does), so the phone never says "not sent" here:
// if it lands later, it counts like any vote.
async function notHeard(tap, sent) {
  const latest = () => latestTap.get(tap.pollId) === tap.seq;
  if (!latest()) { sent.then((count) => { recorded(tap, count); render(); }, (e) => { notRecorded(tap, e).then(render); }); return; }
  const anyway = await recordedAnyway(tap);
  if (anyway === true) { sent.then(() => {}, () => {}); return; }
  if (sendingTap === tap) sendingTap = null;
  if (anyway === "closed") {
    // Voting closed before the phone could check, and only Admin can read a
    // closed motion's ballots: a ballot may be stored under the name.
    keepAttempt(tap.pollId, tap.who.slug, "unknown");
    ls.set("ed_bound", tap.who.slug);
    say(tap, "unknown", "Voting closed before this phone heard back. Your vote may have been counted. Ask leadership to check under your name.");
    // A refusal now proves nothing (the vote may have landed first); only a success adds.
    sent.then((count) => { recorded(tap, count); render(); }, (e) => { console.warn(e); });
    return;
  }
  say(tap, "notyet", "Not confirmed yet: this phone has not heard back. It keeps trying while this page is open. If this stays, tap your choice again.");
  sent.then((count) => { recorded(tap, count); render(); }, (e) => { notRecorded(tap, e).then(render); });
}
// true: recorded. "closed": the read was refused, which for a ballot means the
// motion closed meanwhile (closed ballots are Admin only), so nobody here can
// tell whether the vote landed first. false: not recorded, or no answer.
async function recordedAnyway(tap) {
  try {
    const v = await withTimeout(getOwnBallot(tap.pollId, tap.who.slug), 10000);
    const same = v && v.choice === tap.choice && JSON.stringify(v.picks || []) === JSON.stringify(tap.picks || [])
      && (v.sessionIds || []).includes(sessionId);
    if (!same) return false;
    recorded(tap, v.submissionCount);
    return true;
  } catch (err) { console.warn(err); return classify(err) === "refused" ? "closed" : false; }
}

render();
