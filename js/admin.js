// ============================================================================
//  Admin console: the shell (sign-in, tabs), the live listeners, the load
//  gate, the banners, and the close / save / open / re-open flows.
//  Each tab lives in its own module; they share state through admin-state.js.
// ============================================================================
import { ORG_NAME } from "./config.js?v=voting-24";
import {
  onPolls, onVotesFor, onRosterOverrides, onSettings, watchAuth, leaderSignIn, leaderSignOut, isLeader,
  gateNeed, gateIsOpen, gateMissing, whenReady, classify, withTimeout, rulesNeedUpdate, DB_UPDATE_MSG,
  closeMotion, saveResult, saveMissingResults, openPoll, reopenMotion, whyCloseRefused, finishPurges,
  setKnownPolls, tsMillis, resultSaved, onLive, onHistoryDoc, ensureBoard, healBoard, writeHistory, boardIsCurrent,
  historyIsCurrent, revoteMotion, runoffMotion, setLogName, currentLive, onMeetings, currentMeetings,
  isLimit, LIMIT_MSG, DB_SILENT_MSG, moveToMeeting, todayLocal, isBusy, draftsToMove,
  trashPoll, saveMissingNumbers, numbersToSave, passedAmendments, localDate, dayTime, pollStatusNow, resultOf,
  writesSettled,
} from "./db.js?v=voting-24";
import { toast, icon, escapeHtml, siteAnswers, watchRelease, sayIfMixedPage } from "./util.js?v=voting-24";
import { $, S, R, infoButton, wireInfo, wireMenus, meetingLabel, niceDate, holdable, inTrashedMeeting, hasDrafts, hold, isVisible, reopenBlocked } from "./admin-state.js?v=voting-24";
import { signInGuard, holdButton, watchFilled, watchCapsLock, ADMIN_WORDS } from "./signin-guard.js?v=voting-24";
import { wireMotions } from "./admin-motions.js?v=voting-24";
import { wireResults } from "./admin-results.js?v=voting-24";
import { wireRoster } from "./admin-roster.js?v=voting-24";
import { wireRecords } from "./records.js?v=voting-24";
import { wireSettings } from "./admin-settings.js?v=voting-24";
import { wireMeeting } from "./admin-meeting.js?v=voting-24";

sayIfMixedPage();   // a cached page of another release running this code says so (util.js)
document.title = ORG_NAME + " · Admin";
// The code loaded: the "Starting..." line (there in case a browser mixes old
// and new files after an update) goes.
$("boot-note")?.remove();   // a page from before this version has none

// The page's line icons and (i) info buttons (see the comment in the page).
document.querySelectorAll("#console [data-icon]").forEach((el) => el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon, 18)));
document.querySelectorAll("#console span[data-info]").forEach((el) => { el.outerHTML = infoButton(el.dataset.info, el.dataset.about); });
wireInfo();
wireMenus();

// ----------------------------------------------------------------- gate (sign-in)
let booted = false;
function unlock() {
  $("gate").classList.add("hide");
  $("console").classList.remove("hide");
  if (!booted) { booted = true; boot(); gate.flush(); }   // failed sign-ins noted earlier on this device
  updateTabHint();
}
// A real form: Enter in the field and a tap on Continue both submit it.
$("gate-form").addEventListener("submit", (e) => { e.preventDefault(); tryEnter(); });
// Only now can the form be used (see the comment in admin-9f4k2x7q.html).
$("gate-fields").disabled = false;
// The Admin password is checked by Firebase itself (it is the password of
// the Admin account, leadership@); nothing about it is stored in this public code, and
// the console opens only on a real sign-in, so writes are always authorised.
// Fewer wrong passwords reach Google (signin-guard.js): its own count, the Admin account's.
const gate = signInGuard("leader", "admin");
const passFilled = watchFilled($("pass"));   // a saved password the browser filled in
watchCapsLock($("pass"), $("pass-caps"));
function sayGate(msg) {
  const err = $("gate-err");
  err.innerHTML = icon("alert", 18) + `<span>${escapeHtml(msg)}</span>`;
  err.classList.remove("hide");
}
async function tryEnter() {
  const typed = $("pass").value.trim(), err = $("gate-err");   // passwords never start or end with a space
  if (!typed || $("enter").disabled) return;
  $("enter").disabled = true; err.classList.add("hide");
  const msg = await gate.attempt(typed, leaderSignIn, ADMIN_WORDS, { filled: passFilled() });
  if (msg === null) { $("enter").disabled = false; unlock(); return; }
  sayGate(msg); holdButton($("enter"), gate, "Continue");
}
// After the database refused this sign-in (for example once a password change
// ended old sessions), the page reloads logged out and says so. After Log out,
// it says "You are logged out." in grey.
try {
  if (sessionStorage.getItem("mv_signin_again")) {
    sessionStorage.removeItem("mv_signin_again");
    const err = $("gate-err");
    err.innerHTML = icon("alert", 18) + "<span>You were logged out. Please log in again.</span>";
    err.classList.remove("hide");
  } else if (sessionStorage.getItem("mv_logged_out")) {
    $("gate-note")?.classList.remove("hide");
  }
  sessionStorage.removeItem("mv_logged_out");
} catch (e) { /* private mode */ }
// A wait from an earlier try on this device still holds after a reload.
{ const waiting = gate.pending(ADMIN_WORDS); if (waiting) { sayGate(waiting); holdButton($("enter"), gate, "Continue"); } }
// Auto-unlock on reload if an Admin session is already persisted.
watchAuth((user) => { if (isLeader(user)) unlock(); });

// Log out (the ED standard): the button says "Logging out…" and is disabled.
// It asks first (focus on Stay) about what logging out would leave behind
// (logoutWorries): a vote still open, a meeting open (one sign-in per browser,
// so the projector and any voting page in this browser go too), a result not
// saved yet, typing not saved. Then it finishes this page's work and waits for
// changes queued with no connection to reach the database, at most
// S.logoutWait (voting-23, G56); if they have not, it asks again. So Log out
// always ends at the Admin password screen or back on Stay, never stuck.
const logoutBtn = $("logout");
let leaving = false;          // Log out was answered: the page is reloading to the gate
function logoutReset() { logoutBtn.disabled = false; logoutBtn.textContent = "Log out"; }
const UNSAVED_LINE = "Details you typed are not saved yet.";
const PROJECTOR_LINE = "Logging out also logs out the projector screen and any voting page open in this browser.";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// A motion's number and the start of its wording, for a question.
function quoted(p) {
  const t = String(p.text || "").replace(/\s+/g, " ").trim();
  return t ? `${nameOf(p)}, "${t.length > 80 ? t.slice(0, 80) + "..." : t}"` : nameOf(p);
}
R.quoted = quoted;
// Typed and not saved: a draft (admin-state.js), or a field in a form marked
// data-guard (Add meeting, Add motion, a motion's wording, a Re-open or
// Re-vote reason, Add physician, the pasted lists) that differs from what it
// was drawn with. A form folded away (Cancel) does not count.
function unsavedTyping() {
  if (hasDrafts()) return true;
  return [...document.querySelectorAll("#console [data-guard]")].some((f) => !f.classList.contains("hide")
    && [...f.querySelectorAll("textarea, input[type=text], input[type=date]")].some((el) => el.value !== el.defaultValue));
}
// Closed with a closedAt by this release, and its result not saved yet: only
// a console that is open saves it (healResults).
const unsavedResults = () => (S.polls || []).filter((p) => p.status === "closed" && !p.result && tsMillis(p.closedAt) !== null);
function logoutWorries() {
  const lines = [];
  const votes = (S.polls || []).filter((p) => p.status === "open" && !p.deleted && !p.archived);
  const full = (t) => (/[.?!]"?$/.test(t) ? t : t + ".");
  votes.forEach((p) => lines.push(`${full(`A vote is still open: ${quoted(p)}`)} It stays open on phones until it is closed.`));
  const meetingOpen = (currentMeetings() || []).some((m) => m.status === "open" && !m.deleted);
  if (votes.length) lines.push(PROJECTOR_LINE);
  else if (meetingOpen) lines.push(`A meeting is open. ${PROJECTOR_LINE}`);
  unsavedResults().forEach((p) => lines.push(`The result of ${nameOf(p)} is not saved yet. It saves only while an Admin console is open.`));
  if (unsavedTyping()) lines.push(UNSAVED_LINE);
  return lines;
}
logoutBtn.addEventListener("click", async (e) => {
  e.preventDefault();
  if (logoutBtn.disabled) return;
  logoutBtn.disabled = true; logoutBtn.textContent = "Logging out…";
  const stay = () => { logoutReset(); logoutBtn.focus(); };
  const worries = logoutWorries();
  // Focus on Stay: Enter keeps you logged in.
  if (worries.length && !(await ask({ title: "Log out?", yes: "Log out anyway", no: "Stay", text: worries.join(" ") }))) { stay(); return; }
  const until = Date.now() + S.logoutWait;
  if (S.busy + S.working > 0) {
    toast("Finishing changes first...");
    while (S.busy + S.working > 0 && Date.now() < until) await sleep(200);
  }
  // At least a moment: with nothing queued it answers at once.
  const sent = await writesSettled(Math.max(1000, until - Date.now()));
  if ((S.busy + S.working > 0 || !sent) && !(await ask({ title: "Not saved yet: no connection", yes: "Log out anyway", no: "Stay",
    text: "Some changes have not reached the database. Logging out now loses them." }))) { stay(); return; }
  try { sessionStorage.setItem("mv_logged_out", "1"); } catch (x) { /* private mode */ }
  leaving = true;
  leaderSignOut().finally(() => location.reload());
});
// Closing the tab or reloading asks first (desktop browsers; iPad and iPhone
// Safari skip this, so the saving sheet says so) while something would be
// lost: a result being saved or not saved yet, other work under way, a change
// still queued with no connection, or typing not saved. An open vote or
// meeting is not asked about here: a reload does not close it. Not after Log
// out: it has asked already, and the reload that ends it must not ask again.
const wouldLose = () => S.busy > 0 || S.working > 0 || S.unsent || unsavedTyping() || unsavedResults().length > 0;
window.addEventListener("beforeunload", (e) => { if (!leaving && wouldLose()) { e.preventDefault(); e.returnValue = ""; } });
// A write still queued (a listener's snapshot says so): S.unsent until every
// write queued so far has reached the server. One watch at a time; a write
// queued while it waits starts it again.
let unsentSeen = 0, unsentWatch = false;
R.noteUnsent = noteUnsent;     // the projector's listener too (admin-meeting.js)
function noteUnsent(snap) {
  if (!(snap && snap.metadata && snap.metadata.hasPendingWrites)) return;
  S.unsent = true;
  unsentSeen += 1;
  if (unsentWatch) return;
  unsentWatch = true;
  (async () => {
    for (;;) {
      const seen = unsentSeen;
      await writesSettled();
      if (seen === unsentSeen) break;
    }
    S.unsent = false;
    unsentWatch = false;
  })();
}

// ----------------------------------------------------------------- tabs
let lastTab = "meeting";      // the tab Settings' Done goes back to
function showTab(name) {
  if (name !== "settings") lastTab = name;
  document.querySelectorAll(".tab").forEach((x) => {
    x.classList.toggle("active", x.dataset.tab === name);
    x.setAttribute("aria-pressed", String(x.dataset.tab === name));
  });
  ["meeting", "roster", "motions", "results", "settings"].forEach((n) =>
    $("tab-" + n).classList.toggle("hide", n !== name));
  $("open-settings").setAttribute("aria-pressed", String(name === "settings"));
}
R.showTab = showTab;
// Leaving Settings with edits not saved asks first; OK throws them away
// (voting-23, admin-settings.js settingsCanLeave).
const canLeaveSettings = async () => !R.settingsCanLeave || R.settingsCanLeave();
R.leaveSettings = async () => {
  if (!(await canLeaveSettings())) return;
  showTab(lastTab); const t = document.querySelector(`.tab[data-tab="${lastTab}"]`); if (t) t.focus();
};
document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", async () => {
    if (!(await canLeaveSettings())) return;
    showTab(t.dataset.tab); t.scrollIntoView({ block: "nearest", inline: "nearest" });
  }));
// On a narrow phone the tabs can run past the edge: fade the edge so it is
// clear there is more to scroll to.
const tabsNav = document.querySelector("#console .tabs");
function updateTabHint() {
  tabsNav.parentElement.classList.toggle("more", tabsNav.scrollLeft + tabsNav.clientWidth < tabsNav.scrollWidth - 2);
}
tabsNav.addEventListener("scroll", updateTabHint, { passive: true });
window.addEventListener("resize", updateTabHint);

// ----------------------------------------------------------------- banners
// One line per problem, at the top of the console, until it clears.
const banners = new Map();
let connT = null, connSilent = false;   // see connWatch
function setBanner(key, html, kind = "warn") {
  if (key === "conn") { connWatch(!!html); if (html && connSilent) html = escapeHtml(DB_SILENT_MSG); }
  // Nothing changed: the line is a live region, so rewriting it would have a
  // screen reader read it again, and would turn a pressed Fix it back on (voting-22).
  const was = banners.get(key);
  if (html ? was && was.html === html && was.kind === kind : !was) return;
  if (html) banners.set(key, { html, kind }); else banners.delete(key);
  const el = $("banners");
  el.innerHTML = [...banners.entries()].map(([k, b]) =>
    `<div class="banner ${b.kind}" data-banner="${k}">${icon(b.kind === "warn" ? "alert" : "check", 20)}<div>${b.html}</div></div>`).join("");
}
R.setBanner = setBanner;
// "No connection" for a minute while the site itself answers: the internet works
// and only the database is silent (its daily limit, say). Asked once per outage.
function connWatch(on) {
  if (!on) { clearTimeout(connT); connT = null; connSilent = false; return; }
  if (connT) return;
  connT = setTimeout(async () => {
    if (await siteAnswers() && connT && banners.has("conn")) { connSilent = true; setBanner("conn", DB_SILENT_MSG); }
  }, 60000);
}
// Another version on the site (an update, or an update undone, reached it while
// this tab was open). util.js watchRelease.
watchRelease(() => setBanner("version", `A newer version is available. <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-reload="1">Reload</button> If this keeps showing, wait 10 minutes and reload.`));
$("banners").addEventListener("click", (e) => {
  if (e.target.closest("[data-reload]")) location.reload();
  const d = e.target.closest("[data-dismiss]");
  if (d) setBanner(d.dataset.dismiss, null);
});
const NO_CONN = "No connection to the voting database. Open and Close will work again when it reconnects.";
// Slow, not gone (voting-22): the browser says it is online, the data is still on its way.
const SLOW_LOAD = "Still loading from the voting database: the connection is slow. Open and Close will work once everything has arrived.";
const LOADING_MSG = "Still loading the meetings and motions. Try again in a moment.";
const DB_UPDATE_CONSOLE = "This page needs a database update that has not been published yet. Open and Close are off until it is.";

// Open and Close (and everything that saves a result) wait for the gate.
S.ready = false; S.dbUpdate = false; S.offline = false; S.busy = 0;
S.saving = new Set();       // motions whose result this laptop is saving now
S.opening = null;           // { id, run }: an Open or Re-open from this laptop on its way
S.reopenFor = null;         // motion whose Re-open form is showing
// From step 2 the voters' board must be known too (actions patch it).
R.canOpenClose = () => S.ready && !S.dbUpdate && currentLive() !== undefined;
// The list of who votes has arrived from the server (voting-22): until then an
// unsaved count would use the built-in categories.
R.rosterKnown = () => !gateMissing().includes("roster");

// ----------------------------------------------------------------- boot
let votesUnsub = null;
let pollsKey = null;           // the motions as the Motions tab sees them (see onPolls)
// What the listeners redraw goes once per frame, however many snapshots came
// in it (the room's votes come in bursts). A hidden tab gets no frames: the
// timer draws it anyway.
const soonFns = new Set();
let soonF = 0, soonT = null;
function soon(...fns) {
  fns.forEach((f) => { if (f) soonFns.add(f); });
  if (soonF) return;
  const go = () => {
    cancelAnimationFrame(soonF); clearTimeout(soonT); soonF = 0;
    const list = [...soonFns];
    soonFns.clear();
    list.forEach((f) => f());
  };
  soonF = requestAnimationFrame(go);
  soonT = setTimeout(go, 200);
}
function boot() {
  // share tab
  const url = location.origin + location.pathname.replace(/[^/]*$/, "") + "index.html";
  $("vote-url").textContent = url;
  $("copy-url").addEventListener("click", () => { navigator.clipboard.writeText(url); toast("Link copied."); });

  wireMotions();
  wireResults();
  wireRoster();
  wireRecords();
  wireSettings();
  wireMeeting();
  // Redraws wait while a click is pressed, and the two name tables (Who voted,
  // with the count above it, and the Physicians tab) while the mouse aims in
  // them (admin-state.js holdable, voting-22).
  R.motions = holdable(R.motions);
  R.meeting = holdable(R.meeting);
  R.results = holdable(R.results, "voters-card");
  R.voters = holdable(R.voters, "voters-card");
  R.roster = holdable(R.roster, "tab-roster");
  R.writeins = holdable(R.writeins, "tab-roster");
  R.attendanceCard = holdable(R.attendanceCard);

  // The load gate: these three, each from the server, before anything that
  // saves a result or opens and closes runs.
  ["roster", "settings", "polls", "meetings"].forEach(gateNeed);
  const onErr = (src) => (e) => sourceFailed(src, e);
  // category changes re-weight everything live
  onRosterOverrides((g, snap) => { noteUnsent(snap); soon(R.roster, R.results, R.voters, R.meeting); }, { gate: "roster", onError: onErr("roster") });
  onSettings((st, snap) => {
    noteUnsent(snap);
    R.roster(); R.results(); R.syncDefaultThreshold();
    if (!$("tab-settings").classList.contains("hide")) R.renderSettings();
  }, { gate: "settings", onError: onErr("settings") });
  R.roster();

  onPolls((p, snap) => {
    noteUnsent(snap);
    S.polls = p;
    setKnownPolls(p);
    S.offline = !!snap.metadata.fromCache;
    // Offline after loading (voting-22): say so, as Open, Re-open, Archive,
    // Trash, Fix it and Save in Settings now fail at once instead of waiting.
    if (S.ready && S.offline) setBanner("conn", NO_CONN);
    else if (!S.offline && gateIsOpen()) setBanner("conn", null);
    // Same filter the voter page uses (js/vote.js): an archived motion is
    // hidden from voters, so leadership must not treat one as the live motion.
    const open = S.polls.find((x) => x.status === "open" && !x.archived && !x.deleted) || null;
    const changed = (S.activePoll && S.activePoll.id) !== (open && open.id);
    S.activePoll = open;
    if (changed) {
      if (votesUnsub) { votesUnsub(); votesUnsub = null; }
      S.activeVotes = []; S.activeLoaded = false;
      if (S.activePoll) votesUnsub = onVotesFor(S.activePoll.id, (vs) => { S.activeVotes = vs; S.activeLoaded = true; R.collectWriteins(vs); soon(R.results, R.voters, R.attendanceCard); });
    }
    // A vote only raises a motion's voteCount. Past the first vote (the edit
    // lock) that changes nothing on the Motions and Meeting tabs, the write-ins
    // or the voters' board (board.js never reads voteCount), so those are not
    // redrawn or checked again on every vote (voting-22). The frozen
    // categories are read only by the Results tab, which is always redrawn:
    // whether there are any is enough here (and keeps this quick).
    const key = JSON.stringify([p.map((x) => ({ ...x, voteCount: (x.voteCount || 0) > 0, lockedGroups: !!x.lockedGroups })),
      S.offline, !!snap.metadata.hasPendingWrites]);
    const same = key === pollsKey;
    pollsKey = key;
    if (same) soon(R.results, R.voters);
    else soon(R.motions, R.results, R.voters, R.writeins, R.meeting);
    S.pending = !!snap.metadata.hasPendingWrites;
    if (S.ready && !S.offline) healResults();
    // Past results are written in their own write after an action, once the
    // server has confirmed it (so every copied time is real).
    if (S.ready && !S.pending && !S.offline && S.historyDirty) flushHistory();
    if (!same) checkBoard();
  }, { gate: "polls", onError: onErr("polls") });

  // Meetings (from the step-4 rules on): part of the gate.
  onMeetings((ms, snap) => { noteUnsent(snap); soon(R.meeting, R.motions, R.results); checkBoard(); }, { gate: "meetings", onError: onErr("meetings") });

  // The voters' board and past results: compared with what the motions say.
  onLive((b, snap) => { noteUnsent(snap); checkBoard(); }, { meta: true, onError: onErr("live") });
  onHistoryDoc((hd, snap) => { noteUnsent(snap); checkBoard(); }, { onError: onErr("history") });

  setTimeout(() => { if (!gateIsOpen()) setBanner("conn", navigator.onLine === false ? NO_CONN : SLOW_LOAD); }, 15000);
  whenReady().then(afterGate);
}

// A listener the gate waits on failed.
function sourceFailed(src, e) {
  const kind = classify(e);
  console.warn("listener failed", src, e && e.code);
  if (kind === "refused" && src === "polls") {
    // The sign-in itself is gone: sign out and ask again.
    try { sessionStorage.setItem("mv_signin_again", "1"); } catch (x) { /* private mode */ }
    leaving = true;        // nothing more can be saved with this sign-in: no question on the way out
    leaderSignOut().finally(() => location.reload());
    return;
  }
  if (kind === "refused") { S.dbUpdate = true; setBanner("db", DB_UPDATE_CONSOLE); }
  else setBanner("conn", NO_CONN + (kind === "other" ? " If this stays, reload the page." : ""));
  R.motions(); R.results();
}

async function afterGate() {
  setBanner("conn", null);
  if (await rulesNeedUpdate()) {
    S.dbUpdate = true;
    setBanner("db", DB_UPDATE_MSG);
  }
  if (!S.dbUpdate) {
    // The last step of the gate: the board must exist before Open and Close,
    // because every later change to it is a field-path patch.
    try { await ensureBoard(); }
    catch (e) {
      console.warn("board", e);
      if (classify(e) === "refused") { S.dbUpdate = true; setBanner("db", DB_UPDATE_CONSOLE); }
      else setBanner("conn", NO_CONN);
    }
  }
  S.ready = true;
  R.motions(); R.results(); R.voters(); R.meeting();
  if (S.dbUpdate) return;
  finishPurges();
  healResults();
  checkBoard();
}

// ----------------------------------------------------------------- board checks
// Never writes on its own: if the stored board differs from what the motions
// say for 10 seconds (and this laptop has nothing pending), a banner offers
// "Fix it". This catches a board written by a laptop that was a second behind.
let boardT = null, historyT = null;
function checkBoard() {
  if (!S.ready || S.dbUpdate || S.pending || S.offline) return;
  if (boardIsCurrent()) { clearTimeout(boardT); boardT = null; setBanner("board", null); }
  else if (!boardT) boardT = setTimeout(() => { boardT = null; if (!S.pending && !boardIsCurrent()) showFix("board"); }, 10000);
  if (historyIsCurrent()) { clearTimeout(historyT); historyT = null; if (!S.historyFailed) setBanner("history", null); }
  else if (!historyT && !S.historyDirty) historyT = setTimeout(() => { historyT = null; if (!S.pending && !historyIsCurrent()) showFix("history"); }, 10000);
}
R.checkBoard = checkBoard;
function showFix(which) {
  const text = which === "board" ? "The voters' screen is out of date." : "Past results for voters are out of date.";
  setBanner(which, `${text} <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-fix="${which}">Fix it</button>`);
}
$("banners").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-fix]");
  if (!b) return;
  if (b.disabled) return;
  b.disabled = true;
  // Past results: write them again now. The board: the heal (at most every 30 s).
  if (b.dataset.fix === "history") await flushHistory();
  else if ((await fixBoard()) === "wait") toast("Just fixed. Try again in a moment if it is still out of date.");
  // Still showing once it has finished: it can be pressed again (the line is
  // no longer rewritten by every vote, which used to turn it back on).
  if (b.isConnected) b.disabled = false;
});
async function fixBoard() {
  try {
    const r = await healBoard({ pending: S.pending });
    // Another laptop changed the board while this one read (voting-22):
    // nothing written; the banner comes back if it is still out of date.
    if (r === "moved") { toast("The board changed on another laptop. Check again in a moment."); return r; }
    if (r !== "wait" && r !== "pending") { S.historyFailed = false; setBanner("board", null); setBanner("history", null); actionDone("board"); }
    return r;
  } catch (e) { await actionFailed(e, "Not allowed: the database refused the voters' screen.", "board"); return "failed"; }
}
R.fixBoard = fixBoard;
S.historyDirty = false; S.historyFailed = false;
async function flushHistory() {
  S.historyDirty = false;
  try { await writeHistory(); S.historyFailed = false; setBanner("history", null); }
  catch (e) {
    // A history failure never blocks or undoes the action; the next heal retries.
    console.warn("history", e);
    S.historyFailed = true;
    showFix("history");
  }
}
// After an action: past results need writing, once the server has confirmed it.
function historyChanged() {
  S.historyDirty = true;
  if (S.ready && !S.pending && !S.offline) flushHistory();
}
R.historyChanged = historyChanged;

// ----------------------------------------------------------------- saving results
// Old motions (closed before results were saved) are saved once, after the
// gate; a result that failed to save is tried again on a later snapshot.
let catchUpRunning = false, catchUpBlocked = false;
const retryAt = new Map();     // motion id -> time to try its save again
S.catchup = null;              // { kind, text } for the catch-up card
function healResults() {
  if (!S.ready || S.dbUpdate) return;
  const old = S.polls.filter((p) => p.status === "closed" && !p.result && (p.closedAt === undefined || p.closedAt === null) && !p._pending);
  if (old.length && !catchUpRunning && !catchUpBlocked) runCatchUp();
  else if (!catchUpRunning) healNumbers();
  const now = Date.now();
  S.polls.filter((p) => p.status === "closed" && !p.result && tsMillis(p.closedAt) !== null && !S.saving.has(p.id)).forEach((p) => {
    if (!retryAt.has(p.id)) {
      // Another laptop may be saving it right now: give it 30 seconds first.
      retryAt.set(p.id, now + 30000);
      setTimeout(() => healResults(), 30500);
    } else if (now >= retryAt.get(p.id)) {
      retryAt.set(p.id, now + 30000);
      backgroundSave(p.id);
    }
  });
}
R.healResults = healResults;
async function runCatchUp() {
  catchUpRunning = true;
  try {
    const r = await saveMissingResults(S.polls);
    if (r.saved) {
      healBoard({ force: true, pending: false }).then(() => historyChanged(), (e) => console.warn("board", e));
      toast(r.saved === 1 ? "Saved the result of 1 earlier motion. Nothing it shows has changed."
        : `Saved the results of ${r.saved} earlier motions. Nothing they show has changed.`);
      // Nothing to report on screen: the toast says it, flagged motions show in their own card.
      S.catchup = null;
    }
  } catch (e) {
    const n = S.polls.filter((p) => p.status === "closed" && !p.result && !p.closedAt).length;
    const kind = classify(e);
    console.warn("catch-up failed", e);
    if (kind === "refused") {
      catchUpBlocked = true;
      const why = (await rulesNeedUpdate()) ? DB_UPDATE_MSG : "the database refused it";
      S.catchup = { kind: "fail", text: `${n} earlier result${n === 1 ? "" : "s"} could not be saved: ${why}` };
    } else {
      S.catchup = { kind: "offline", text: `${n} earlier result${n === 1 ? " is" : "s are"} not saved yet: no connection. They save on the next sign-in.` };
      catchUpBlocked = true;
    }
  } finally { catchUpRunning = false; R.results(); healNumbers(); }
}
// Right after the results catch-up, behind the same gate: opened motions whose
// agenda number was never saved (or was saved twice by older data) get the
// number they show saved (db.js saveMissingNumbers, voting-21). Never while
// this laptop has writes pending. Each motion and number is tried once per
// page; a failure is said once and not tried again until the next sign-in.
let numbersRunning = false, numbersBlocked = false;
const numbersTried = new Set();
async function healNumbers() {
  if (!S.ready || S.dbUpdate || S.pending || S.offline || numbersRunning || numbersBlocked) return;
  const todo = numbersToSave(S.polls).filter((r) => !numbersTried.has(`${r.id}:${r.number}`));
  if (!todo.length) return;
  todo.forEach((r) => numbersTried.add(`${r.id}:${r.number}`));
  numbersRunning = true;
  try {
    const n = await saveMissingNumbers();
    actionDone("numbers");
    if (n) toast(n === 1 ? "Saved the agenda number of 1 earlier motion. Nothing it shows has changed."
      : `Saved the agenda numbers of ${n} earlier motions. Nothing they show has changed.`);
  } catch (e) {
    numbersBlocked = true;
    console.warn("number catch-up failed", e);
    await actionFailed(e, "Agenda numbers of earlier motions were not saved: the database refused it.", "numbers");
  } finally { numbersRunning = false; }
}
R.retryCatchUp = () => { catchUpBlocked = false; S.catchup = null; healResults(); R.results(); };
async function backgroundSave(id) {
  if (S.saving.has(id)) return;
  S.busy += 1;
  try { await withTimeout(runSave(id), 20000); }
  catch (e) { console.warn("save failed", id, e && e.code); }
  finally { S.busy -= 1; R.results(); }
}
// One save per motion at a time (voting-22, G59): Try again, Save result now
// and the retry in the background join the save already running instead of
// starting a second one, which the rules would refuse (a result is saved
// once). S.saving holds the motion until its save really ends, even when the
// console stopped waiting for it after 20 s.
const saveRuns = new Map();    // motion id -> the save running now
function runSave(id) {
  if (saveRuns.has(id)) return saveRuns.get(id);
  S.saving.add(id);
  const run = saveResult(id);
  saveRuns.set(id, run);
  const done = () => { if (saveRuns.get(id) === run) { saveRuns.delete(id); S.saving.delete(id); R.results(); } };
  run.then(done, done);
  return run;
}

// ----------------------------------------------------------------- the saving sheet
// A real dialog: focus moves into it, the status line is read out.
const sheet = {
  n: 0,             // which sheet is showing: each open() is a new one
  waiting: null,    // a choose() waiting for a button
  open(title, status, hint) {
    this.n += 1;
    delete $("sheet").dataset.ask; delete $("sheet-actions").dataset.wait;   // not a question (ask sets them)
    $("sheet-title").textContent = title;
    this.status(status);
    this.hint(hint || "");
    this.actions([]);
    $("sheet").classList.remove("hide");
    $("sheet-title").focus();
    return this.n;
  },
  status(t) { $("sheet-status").textContent = t; },
  hint(t) { $("sheet-hint").textContent = t; $("sheet-hint").classList.toggle("hide", !t); },
  actions(list, keep) {
    if (!keep) this.settle(null);
    const el = $("sheet-actions");
    el.innerHTML = list.map(([label], i) => `<button type="button" class="ed-btn ${i === 0 ? "ed-btn-filled" : "ed-btn-tinted"}" data-i="${i}">${escapeHtml(label)}</button>`).join("");
    el.querySelectorAll("button").forEach((b) => b.addEventListener("click", (e) => list[Number(b.dataset.i)][1](e)));
    if (list.length) el.querySelector("button").focus();
  },
  // Wait for one of these buttons (voting-22, G59): resolves with its label,
  // or null when the sheet is closed or another takes its place first.
  choose(labels) {
    this.settle(null);
    return new Promise((res) => {
      this.waiting = res;
      this.actions(labels.map((l) => [l, () => this.settle(l)]), true);
    });
  },
  settle(v) { const w = this.waiting; this.waiting = null; if (w) w(v); },
  close() { $("sheet").classList.add("hide"); this.settle(null); },
  isOn(n) { return this.n === n && !$("sheet").classList.contains("hide"); },
};
const IOS_HINT = "On an iPad or iPhone, keep this screen open until it says Result saved.";

// ----------------------------------------------------------------- questions
// Every question the console asks is asked on this sheet (voting-23, G71),
// never with the browser's confirm(): a browser can be told to stop showing
// those ("Don't allow this site to prompt you again"), and every question
// then answers No without a word. Resolves true (yes), false (no, Escape, a
// tap outside the box, or another sheet taking its place) or "third" (the
// middle button, when there is one). Focus starts on `no`, the safe answer.
// The sheet is closed before it resolves, so a Close that follows opens its
// own sheet on a clean box. A tap in the first 0.4 s is the second tap of a
// double tap on the button that asked (the box opens over it): ignored. The
// keyboard is never held up. Focus goes back where it was (a More menu's
// item: the menu's button), as after the browser's own box. Exposed as R.ask:
// modules never import admin.js.
const ASK_TAP_MS = 400;
let askNo = null;              // the question showing now: its "no", for Escape and a tap outside
function focusBack(el) {
  if (!el || el === document.body) return;
  const menu = el.closest && el.closest("details");
  const again = menu && !menu.isConnected && menu.dataset.id ? document.querySelector(`details.row-more[data-id="${CSS.escape(menu.dataset.id)}"]`) : menu;
  const to = el.isConnected && isVisible(el) ? el : again && again.isConnected ? again.querySelector("summary") : null;
  if (to && isVisible(to)) to.focus();
}
function ask({ title, text = "", yes = "OK", no = "Cancel", third = "" }) {
  const back = document.activeElement;
  const mine = sheet.open(title, text, "");
  const box = $("sheet"), acts = $("sheet-actions"), at = Date.now();
  box.dataset.ask = "1";
  acts.dataset.wait = "1";       // the tests wait for it to go before a tap
  setTimeout(() => { if (sheet.n === mine) delete acts.dataset.wait; }, ASK_TAP_MS);
  return new Promise((resolve) => {
    sheet.waiting = (v) => {
      askNo = null;
      if (sheet.n === mine) { box.classList.add("hide"); delete box.dataset.ask; focusBack(back); }
      resolve(v === null ? false : v);
    };
    const tap = (v) => (e) => { if (!(e && e.detail > 0 && Date.now() - at < ASK_TAP_MS)) sheet.settle(v); };
    askNo = tap(false);
    sheet.actions([[yes, tap(true)], ...(third ? [[third, tap("third")]] : []), [no, tap(false)]], true);
    const btns = acts.querySelectorAll("button");
    btns[btns.length - 1].focus();
  });
}
R.ask = ask;
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && askNo && !$("sheet").classList.contains("hide")) { e.preventDefault(); askNo(); }
});
$("sheet").addEventListener("click", (e) => { if (e.target === $("sheet") && askNo) askNo(e); });

// Close a motion: step 1 freezes it (voting stops), step 2 saves its result.
// Returns true once closed (even if the save is still to come). "No
// connection" waits for the chair's choice here (voting-22, G59), so Try again
// gives End meeting, Open and Start the final answer and they carry on; and a
// motion found already closed (another laptop, or this one's close whose
// answer was lost) is the goal reached: its result is saved, and it counts as
// closed unless it was re-opened since.
async function closeFlow(id) {
  for (;;) {
    const r = await closeOnce(id);
    if (r !== "again") return r;
  }
}
async function closeOnce(id) {
  const p = S.polls.find((x) => x.id === id);
  if (!p) return false;
  const seen = { openedAt: p.openedAt === undefined ? null : p.openedAt,
    votes: S.activePoll && S.activePoll.id === id ? S.activeVotes : [] };
  S.busy += 1;
  let released = false;   // this Close no longer holds the page (it ended, or the chair reloads)
  const unbusy = () => { if (!released) { released = true; S.busy -= 1; } };
  const waiting = "Closing... waiting for the connection. Voting is still open until this finishes.";
  sheet.open("Closing the vote", S.offline ? waiting : "Closing... Voting is still open until this finishes.", IOS_HINT);
  let stuckT, turns = 0;
  const slowT = setTimeout(() => sheet.status(waiting), 3000);
  // From the second "Still waiting" on, a reload is offered too: a Close is
  // all or nothing, and the console reads what the server holds when it loads.
  const stuck = () => {
    stuckT = setTimeout(() => {
      turns += 1;
      sheet.status("Still waiting for the connection.");
      sheet.hint(turns > 1 ? "If it does not come back, reload this page and close it again, or close the vote from another device."
        : "If it does not come back, close the vote from another device.");
      const keep = ["Keep waiting", () => { sheet.status(waiting); sheet.hint(IOS_HINT); sheet.actions([]); stuck(); }];
      sheet.actions(turns > 1 ? [keep, ["Reload this page", () => { unbusy(); location.reload(); }]] : [keep]);
    }, 20000);
  };
  stuck();
  try {
    await closeMotion(id, seen);
  } catch (e) {
    clearTimeout(slowT); clearTimeout(stuckT);
    unbusy();
    if (isLimit(e)) {
      sheet.status(LIMIT_MSG);
      sheet.hint(""); sheet.actions([["OK", () => sheet.close()]]);
      return false;
    }
    if ((e && e.why === "closed") || (classify(e) === "refused" && (await pollStatusNow(id)) === "closed")) {
      return (await saveFlow(id, "It was already closed. Saving its result...")) !== "changed";
    }
    if (classify(e) !== "refused") {
      // A transaction is never queued: nothing happened, voting is still open.
      // Only a connection code is "no connection" (voting-23): the database
      // busy with the room's votes says so, and any other error (one with no
      // code is a fault in this page) says the page hit an error.
      const offline = classify(e) === "offline", busy = !offline && isBusy(e);
      sheet.status(offline ? "Not closed: no connection. Voting is still open."
        : busy ? "Not closed: the database is busy with the room's votes. Voting is still open."
          : "Not closed: this page hit an error. Voting is still open.");
      sheet.hint(offline || busy ? ""
        : "Try again. If it happens again, reload this page and close it again, or close the vote from another device.");
      if (!offline && !busy) console.warn("Close failed:", e);
      const c = await sheet.choose(["Try again", "Cancel"]);
      if (c) sheet.close();
      return c === "Try again" ? "again" : false;
    }
    const why = await whyCloseRefused(id, seen.openedAt);
    sheet.status(`Could not close: ${why}${/[.]$/.test(why) ? "" : "."}`);
    sheet.hint("");
    sheet.actions([["OK", () => sheet.close()]]);
    return false;
  }
  clearTimeout(slowT); clearTimeout(stuckT);
  unbusy();
  return (await saveFlow(id)) !== "changed";
}
R.closeFlow = closeFlow;

// The Close buttons (a Motions row, and Close voting on the Results tab) go
// through here (voting-23). Close sits where Open was, so a second tap on Open
// or a slip lands on it: it asks first when the ballots have not arrived
// here, when quorum is not met, or when this laptop saw the motion open a
// moment ago. Turnout only, never the for and against split (the count may be
// hidden). While it asks or runs, another tap on its Close does nothing.
// closeFlow itself, and the closes inside Open, Re-open and End meeting, ask
// in their own words.
S.openSeen = {};               // motion id -> when this laptop saw it open
const JUST_OPENED_MS = 5000;
function closeQuestion(p) {
  const name = nameOf(p);
  const then = "Its result is saved and cannot change.";
  const q = (text, title = `Close voting on ${name} anyway?`) => ({ title, text, yes: "Close voting" });
  if (!(S.activePoll && S.activePoll.id === p.id) || !S.activeLoaded || !R.rosterKnown()) {
    return q(`The votes on ${name} have not reached this laptop yet. Close voting on ${name} anyway? ${then}`);
  }
  const r = resultOf(p, S.activeVotes);
  if (r.quorumCount < r.quorumNeeded) return q(`Only ${r.quorumCount} of the ${r.quorumNeeded} needed for quorum have voted. Close voting on ${name} anyway? ${then}`);
  if (Date.now() - (S.openSeen[p.id] || 0) < JUST_OPENED_MS) return q(`Voting on ${name} opened a moment ago. Close voting on ${name} now? ${then}`, `Close voting on ${name} now?`);
  return null;
}
function askClose(id) {
  return hold("close:" + id, async () => {
    const p = S.polls.find((x) => x.id === id);
    if (!p || p.status !== "open") return false;
    // One an older page left open in the Trash (its Close is in the Trash
    // list, with its own words): its ballots are never loaded here.
    const q = p.deleted ? null : closeQuestion(p);
    if (q && !(await ask(q))) return false;
    return closeFlow(id);
  });
}
R.askClose = askClose;

// A hold (admin-state.js) started or ended: redraw the buttons it turns off.
R.redrawHeld = () => {
  if ($("console").classList.contains("hide")) return;
  R.motions(); R.results(); R.meeting(); R.writeins();
  if (R.addMotionButton) R.addMotionButton();
};

// Save a closed motion's result. Returns "saved", "pending" (no connection, or
// still saving after 20 s: the motion stays closed and the save goes on),
// "changed" (re-opened or changed since it closed) or "failed".
async function saveFlow(id, first) {
  S.busy += 1;
  const mine = sheet.open("Saving the result", first || "Saving the result... Keep this page open.", IOS_HINT);
  const run = runSave(id);
  try {
    const r = await withTimeout(run, 20000);
    return await saveDone(id, r, mine);
  } catch (e) {
    // Slow, not failed (voting-22, G59): the save is still running. Say so,
    // and say how it ended when it does; End meeting does not wait for it.
    if (e && e.code === "timeout" && saveRuns.get(id) === run) {
      sheet.status("Still saving: the connection is slow. Keep this page open.");
      sheet.hint("");
      sheet.actions([["Hide this message", () => sheet.close()]]);
      run.then((r) => saveDone(id, r, mine), (e2) => saveFailed(id, e2, mine)).catch((e3) => console.warn("save", e3));
      return "pending";
    }
    return await saveFailed(id, e, mine);
  } finally {
    S.busy -= 1;
    R.results();
  }
}
R.saveFlow = saveFlow;
// A save that ended (mine: its sheet).
async function saveDone(id, r, mine) {
  try {
    // "Saved" only when a result really exists (another laptop may have saved
    // it, or the motion may have been re-opened since).
    if (r !== "saved" && !(await resultSaved(id))) {
      const text = "Result not saved: the motion was re-opened or changed since it closed.";
      if (onMine(mine, text)) sheet.actions([["OK", () => sheet.close()]]);
      else toast(text);
      return "changed";
    }
  } catch (e) { return saveFailed(id, e, mine); }
  historyChanged();
  if (sheet.n === mine) sheet.close();
  toast("Motion closed. Result saved.");
  const p = S.polls.find((x) => x.id === id);
  if (p && p.amends) {
    setTimeout(() => {
      const q = S.polls.find((x) => x.id === id);
      if (!(q && q.result && q.result.outcome === "pass")) return;
      // The main motion already voted has no Edit: the way to the amended
      // wording is a re-vote (voting-22).
      const main = S.polls.find((x) => x.id === q.amends);
      const copy = main && main.supersededBy ? S.polls.find((x) => x.id === main.supersededBy && !x.deleted) : null;
      if (main && main.status === "closed" && copy && copy.status === "draft") {
        toast(`${cap(nameOf(q))} passed, but ${nameOf(main)} was already voted. Edit the wording of its re-vote to include it before opening.`);
      } else if (main && main.status === "closed") {
        toast(`${cap(nameOf(q))} passed, but ${nameOf(main)} was already voted. To vote on the amended wording, use Re-vote on ${nameOf(main)} and edit its wording before opening.`);
      } else toast(`${cap(nameOf(q))} passed. Edit the main motion's wording to include it before opening.`);
    }, 2400);
  }
  return "saved";
}
// A save that failed, with Try again (which joins a save still running).
async function saveFailed(id, e, mine) {
  console.warn("save failed", e);
  let text, out = "failed";
  if (isLimit(e)) text = LIMIT_MSG;
  else if (classify(e) === "refused") text = `Result not saved: ${(await rulesNeedUpdate()) ? DB_UPDATE_MSG : "the database refused it."}`;
  else {
    text = "Result not saved yet: no connection. It saves by itself when the connection is back, if this page stays open.";
    out = "pending";
    retryAt.set(id, 0);   // the next snapshot from the server tries again
  }
  if (onMine(mine, text)) sheet.actions([["Try again", () => saveFlow(id)], ["Hide this message", () => sheet.close()]]);
  else toast(text);
  return out;
}
// Say how a save ended on its own sheet (shown again if it was hidden).
// False when another sheet has taken its place: the caller uses a toast.
function onMine(mine, text) {
  const shown = !$("sheet").classList.contains("hide");
  if (sheet.n !== mine && shown) return false;
  if (sheet.n !== mine || !shown) sheet.open("Saving the result", text, "");
  else { sheet.status(text); sheet.hint(""); }
  return true;
}

// A refused or failed action, in plain words: a toast, and a line at the top
// of the console that stays until Dismiss, until the same action on the same
// item succeeds (actionDone), or until an Open, Re-open, Start or End succeeds
// (voting-23, F160): a chair looking at the room misses a toast, and believes
// voting is open while phones say nothing is. key: the action and the item it
// was about ("ballot:<motion>/<vote>", "roster:group:<person>",
// "motion:trash:<motion>", ...). A retry that saves takes the line away, so it
// never says "Not saved" about a change that is saved; the same action saving
// for another item leaves it, since the line names no item and the first one
// is still not saved.
let failedKey = null;
async function actionFailed(e, refusedText, key = "other") {
  console.warn(e);
  // Pressed before the console's data arrived (db.js assertLoaded, voting-22):
  // a moment later it works, so nothing stays on screen.
  if (e && e.why === "loading") { toast(LOADING_MSG); return; }
  const text = await failedText(e, refusedText);
  toast(text);
  failedKey = key;
  setBanner("action", `${escapeHtml(text)} <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-dismiss="action">Dismiss</button>`);
}
async function failedText(e, refusedText) {
  // A name the console does not take (voting-23, db.js addPhysician): why, in plain words.
  if (e && e.why === "name") return `Not added. ${e.message}`;
  // The server held something this laptop had not heard of yet (voting-22).
  if (e && e.why === "other-open") return "Not opened: another laptop has a motion open. Close it first.";
  if (e && e.why === "changed") return "Not done: another laptop changed this motion a moment ago.";
  if (isLimit(e)) return LIMIT_MSG;
  // The database gave up under the room's votes (voting-21): not the Wi-Fi.
  if (isBusy(e)) return "Not saved: the database is busy with the room's votes. Try again in a few seconds.";
  if (classify(e) === "refused") return (await rulesNeedUpdate()) ? DB_UPDATE_MSG : refusedText;
  return "Not saved: no connection. Try again.";
}
R.actionFailed = actionFailed;
function clearFailed() { failedKey = null; setBanner("action", null); }
R.clearFailed = clearFailed;
// This action on this item has saved: the line goes if it was about it.
function actionDone(key) { if (failedKey === key && banners.has("action")) clearFailed(); }
R.actionDone = actionDone;

// A motion an older console left open in the Trash with no vote yet goes back
// to a draft (trashPoll) before Open, Re-open or End meeting closes the open
// motion: nothing hidden is closed with a result nobody voted, and nobody is
// asked about an open motion they cannot see (fix round 10). Returns the ids
// done, or null if one failed (said on screen).
async function draftTrashedOpen() {
  const done = new Set();
  for (const p of S.polls.filter((x) => x.status === "open" && x.deleted && !((x.voteCount || 0) > 0) && !x.result)) {
    try { await trashPoll(p.id); done.add(p.id); }
    catch (e) { if (!(e && e.why === "voted")) { await actionFailed(e, "Not allowed: the database refused the change."); return null; } }
  }
  return done;
}
R.draftTrashedOpen = draftTrashedOpen;

// An Open or Re-open from this laptop on its way to the server (voting-22,
// G59). Since voting-22 both are transactions: the motion shows as open only
// once the server has it, so End meeting pressed a moment after Open would
// find nothing open, end the meeting, and the vote would then open in an
// ended meeting. End meeting waits for it first (openingDone).
function tracked(id, run) {
  const o = { id, run };
  S.opening = o;
  const done = () => { if (S.opening === o) S.opening = null; };
  run.then(done, done);
  return run;
}
async function openingDone() {
  const o = S.opening;
  if (!o) return;
  try { await withTimeout(o.run, 15000); } catch (e) { return; }
  // Opened: the motions list hears of it a moment later.
  for (let i = 0; i < 50 && (S.polls.find((x) => x.id === o.id) || {}).status !== "open"; i++) {
    await new Promise((r) => setTimeout(r, 100));
  }
}
R.openingDone = openingDone;

// "motion 1", "amendment 1a" (its agenda number, else its saved one), else
// "the main motion" / "the amendment"; cap() for the start of a sentence.
function nameOf(p) {
  if (!p) return "the motion";
  const r = R.numbers()[p.id];
  const num = (r && r.number) || (typeof p.number === "string" && p.number) || "";
  return num ? `${p.amends ? "amendment" : "motion"} ${num}` : p.amends ? "the amendment" : "the main motion";
}
R.nameOf = nameOf;
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);

// Opening or re-opening closes the motion that is open, with its result
// saved: say so (voting-22), and say more when that is the motion this one
// amends. Returns whether to go on. `again`: Re-open.
// The question names both motions by number, says how many have voted on
// the one that closes, and that its result is then saved for good (voting-23,
// F134). Focus starts on Cancel.
function closeOthersOk(p, others, again) {
  if (!others.length) return true;
  const verb = again ? "re-open" : "open";
  const then = `Then ${nameOf(p)} ${again ? "opens again" : "opens"}.`;
  // One nobody can see (an older page left it open in the Trash, or its
  // meeting is in the Trash): name it, so nobody is asked about a motion they
  // cannot find (voting-22).
  const hidden = others.find((o) => o.deleted || inTrashedMeeting(o, currentMeetings()));
  if (hidden) {
    const t = String(hidden.text || "");
    return ask({ title: "Close the motion still open in the Trash?", yes: `Close it and ${verb}`,
      text: `A motion in the Trash is still open: "${t.length > 80 ? t.slice(0, 80) + "..." : t}". Closing it saves its result. ${then}` });
  }
  const saved = "saves its result for good (only Re-open, with a reason, changes that), and phones and the projector show it.";
  if (others.length > 1) {
    return ask({ title: "Close the open motions and save their results?", yes: `Close them and ${verb}`,
      text: `${others.map(nameOf).join(", ")} are open. Closing each one ${saved} ${then}` });
  }
  const o = others[0];
  const on = nameOf(o), num = (x) => (R.numbers()[x.id] || {}).number || (typeof x.number === "string" && x.number) || "";
  // How many have voted, once its ballots have reached this laptop.
  const n = S.activePoll && S.activePoll.id === o.id && S.activeLoaded ? S.activeVotes.length : null;
  const voted = n === null ? "" : n === 0 ? " No one has voted yet." : n === 1 ? " 1 person has voted." : ` ${n} people have voted.`;
  const amend = p.amends === o.id ? " Amendments are usually voted before the main motion opens." : "";
  return ask({ title: `Close ${on} and save its result?`,
    text: `${cap(on)} is open.${voted} Closing it ${saved}${amend} ${then}`,
    yes: num(o) && num(p) ? `Close ${num(o)} and ${verb} ${num(p)}` : `Close it and ${verb}` });
}

// Its meeting is in the Trash (voting-22): restore the meeting first. Its
// motions are not listed, but a second laptop's list may still offer one.
function meetingTrashed(p) {
  if (!inTrashedMeeting(p, currentMeetings())) return false;
  toast("Its meeting is in the Trash. Restore the meeting first.");
  return true;
}

// Open a draft motion (closing any other open motion first, with its result).
async function openFlow(id) {
  const p = S.polls.find((x) => x.id === id) || {};
  if (meetingTrashed(p)) return;
  const nums = R.numbers();
  const n = (x) => (nums[x] ? nums[x].number : "");
  const draftKids = S.polls.filter((a) => a.amends === id && !a.deleted && !a.archived && a.status === "draft");
  if (draftKids.length && !(await ask({ title: "Open the main motion anyway?", yes: "Open anyway",
    text: `Amendment ${n(draftKids[0].id)} hasn't been voted yet. Open the main motion anyway?` }))) return;
  const main = p.amends ? S.polls.find((x) => x.id === p.amends) : null;
  if (main && main.status === "closed" && !(await ask({ title: "Open this amendment anyway?", yes: "Open anyway",
    text: "The main motion has already been voted. Open this amendment anyway?" }))) return;
  // An amendment passed: its change belongs in this motion's wording, which
  // locks at the first vote (voting-22). A re-vote copy asks too.
  const passed = p.status === "draft" ? passedAmendments(S.polls, id) : [];
  if (passed.length) {
    const names = passed.map(nameOf);
    const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
    const one = passed.length === 1;
    if (!(await ask({ title: `Is ${one ? "its change" : "their change"} in the wording?`, yes: "Open the vote", no: "Edit the wording first",
      text: `${cap(list)} passed. Is ${one ? "its change" : "their change"} already in this motion's wording? The wording locks at the first vote.` }))) {
      toast(`Use Edit on ${nameOf(p).replace(/^the main motion$/, "this motion")} to put ${list}'s change${one ? "" : "s"} in.`);
      return;
    }
  }
  let m = currentMeetings().find((x) => x.id === p.meetingId && !x.deleted);
  // Its meeting was left open from an earlier day: end it, and open this
  // motion (with its amendments) in today's meeting instead. A group with a
  // motion opened or voted there stays with that day's records (count.js
  // draftsToMove: whole group or nothing): it opens there, asked first.
  let top = p;
  while (top.amends) top = S.polls.find((x) => x.id === top.amends) || { id: top.id };
  const stale = m && m.status === "open" && R.staleOpenMeeting() && R.staleOpenMeeting().id === m.id;
  if (stale && !draftsToMove(S.polls, top.id).includes(id)) {
    if (!(await ask({ title: "Open it in the earlier meeting?", yes: "Open it there",
      text: `${meetingLabel(m)} is still open from an earlier day, and a motion in this group was opened or voted in it. This motion opens there, so its results stay together. Open it there?` }))) return;
  } else if (stale) {
    if (!(await ask({ title: "End the earlier meeting?", yes: "End it and open", text: `${R.staleAsk(m)} This motion moves to today's meeting.` }))) return;
    if (!(await R.endFlow(m.id))) return;
    let today;
    try {
      today = await R.todaysMeeting();
      await moveToMeeting(top.id, today, { draftsOnly: true });
      historyChanged();
    } catch (e) { await actionFailed(e, "Not allowed: the database refused the change."); return; }
    m = currentMeetings().find((x) => x.id === today && !x.deleted);
    // Not seen here yet: never open it in the meeting that just ended.
    if (!m || (S.polls.find((x) => x.id === id) || {}).meetingId !== today) { toast("Moved to today's meeting. Press Open again."); return; }
  } else if (m && m.status === "closed") {
    // Its meeting has ended (as Re-open asks).
    if (!(await R.confirmMeetingDate(m, "Open this motion in it"))) return;
  }
  // Its meeting has not started and another one is open: end that one first
  // (which closes its open motion with its result), as Start meeting does.
  const otherM = m && m.status === "planned" ? currentMeetings().find((x) => x.status === "open" && !x.deleted && x.id !== m.id) : null;
  if (otherM) {
    const vote = S.polls.find((x) => x.status === "open" && x.meetingId === otherM.id && !x.deleted);
    const item = vote && n(vote.id) ? `item ${n(vote.id)}` : "a motion";
    // The day it opened, when not today (voting-22): a vote left open overnight.
    const since = vote && tsMillis(vote.openedAt) !== null && localDate(vote.openedAt) !== todayLocal() ? ` (opened ${dayTime(vote.openedAt)})` : "";
    const notToday = m.date !== todayLocal() ? `, which is dated ${niceDate(m.date)}, not today` : "";
    if (!(await ask({ title: "End the other meeting?", yes: "End it and open",
      text: `${meetingLabel(otherM)} is still open${vote ? ` and its vote on ${item} is open${since}` : ""}. Opening this ends that meeting${vote ? ", closes that vote and saves its result from every vote it has now," : ""} and starts ${meetingLabel(m)}${notToday}. Continue?` }))) return;
    if (!(await R.endFlow(otherM.id))) return;
  } else if (m && m.status === "planned" && !(await R.confirmMeetingDate(m, "Open this motion and start the meeting today"))) return;
  const drafted = await draftTrashedOpen();
  if (!drafted) return;
  const others = S.polls.filter((p) => p.status === "open" && p.id !== id && !drafted.has(p.id));
  if (!(await closeOthersOk(p, others))) return;
  for (const o of others) {
    // Say what did not happen (voting-22, G59): the sheet says why.
    if (!(await closeFlow(o.id))) { toast(`${cap(nameOf(p))} was not opened. Press Open again.`); return; }
  }
  try {
    await tracked(id, openPoll(id));
    S.openSeen[id] = Date.now();
    // The Results tab shows what was just opened (voting-23), not a motion
    // picked there earlier: held on it until the motion list hears it open,
    // then it follows the open motion again (admin-results.js displayPoll).
    S.selectedPollId = id; S.openedHere = id;
    clearFailed();
    toast(m && m.status === "planned" ? "Meeting started and motion opened. Voters can vote now." : "Motion opened. Voters can vote now.");
  } catch (e) {
    if (e && e.why === "meeting-open") toast("Another meeting is still open. End it first (Meeting tab).");
    else await actionFailed(e, "Not allowed: this motion cannot be opened.");
  }
}
R.openFlow = openFlow;

// Re-open a closed motion with a reason (its result is saved first).
async function reopenFlow(id, reason) {
  const p = S.polls.find((x) => x.id === id) || {};
  if (meetingTrashed(p)) return false;
  // Its meeting has ended (voting-23, F438): refused, not asked. The new
  // ballots would be added to that meeting's count and change its minutes.
  // A form or menu drawn before the meeting ended ends here too.
  const ended = reopenBlocked(p, currentMeetings());
  if (ended) { toast(ended); return false; }
  // As Open asks (voting-22): the main motion was decided on its old wording.
  const main = p.amends ? S.polls.find((x) => x.id === p.amends && !x.deleted) : null;
  if (main && main.status === "closed") {
    const mn = nameOf(main);
    const then = main.supersededBy ? `put its change in the re-vote of ${mn} before opening that` : `use Re-vote on ${mn} to vote on the amended wording`;
    if (!(await ask({ title: `Re-open ${nameOf(p)} anyway?`, yes: "Re-open anyway", text: `${cap(mn)} has already been voted. Re-open ${nameOf(p)} anyway? If it passes, ${then}.` }))) return false;
  }
  const drafted = await draftTrashedOpen();
  if (!drafted) return false;
  const others = S.polls.filter((p) => p.status === "open" && p.id !== id && !drafted.has(p.id));
  if (!(await closeOthersOk(p, others, true))) return false;
  for (const o of others) {
    if (!(await closeFlow(o.id))) { toast(`${cap(nameOf(p))} was not re-opened. Press Re-open again.`); return false; }
  }
  S.busy += 1;
  try {
    const r = await tracked(id, reopenMotion(id, reason));
    if (r === "reopened") { S.openSeen[id] = Date.now(); S.selectedPollId = id; S.openedHere = id; S.reopenFor = null; clearFailed(); historyChanged(); toast("Motion re-opened. Voters can vote again."); }
    return true;
  } catch (e) {
    if (e && e.why === "replaced") toast("Not allowed: this motion was replaced by a re-vote. Re-open the re-vote instead.");
    else if (e && e.why === "meeting-ended") toast("Not done: this motion's meeting was ended on another laptop. To vote on it again, use Re-vote.");
    else await actionFailed(e, "Not allowed: this motion's result is saved and cannot be re-opened.");
    return false;
  } finally { S.busy -= 1; R.results(); }
}
R.reopenFlow = reopenFlow;

// A clean re-vote: the original keeps its result, marked "Replaced by a re-vote".
async function revoteFlow(id, reason) {
  S.busy += 1;
  try {
    // Same meeting, unless it has ended: then the open meeting, else a planned
    // one dated today, else still its own (never a meeting planned for later).
    const p = S.polls.find((x) => x.id === id) || {};
    const m = currentMeetings().find((x) => x.id === p.meetingId);
    let target = p.meetingId;
    if (m && m.status === "closed") {
      const openM = currentMeetings().find((x) => x.status === "open" && !x.deleted);
      const todays = currentMeetings().find((x) => x.status === "planned" && !x.deleted && x.date === todayLocal());
      target = (openM && openM.id) || (todays && todays.id) || p.meetingId;
    }
    const newId = await revoteMotion(id, reason, target);
    actionDone(`revote:${id}`);
    historyChanged();
    S.revoteReady = newId;
    toast("Re-vote ready. Open it when everyone is ready to vote again.");
    return newId;
  } catch (e) {
    if (e && e.why === "replaced") toast("Not allowed: this motion was already replaced by a re-vote.");
    else if (e && e.why === "unsaved") toast("Save the result first, then start the re-vote.");
    // Another laptop re-opened it a moment ago (db.js read the server, voting-22, G59).
    else if (e && e.why === "reopened") toast("Not done: this motion was re-opened on another laptop. Close it first, then start the re-vote.");
    // "Needs a database update" only when the rules really are older.
    else if (classify(e) === "refused") toast((await rulesNeedUpdate()) ? "This page needs a database update that has not been published yet. Re-vote is off until it is." : "Not allowed: the database refused the re-vote.");
    else await actionFailed(e, "Not allowed: the database refused the re-vote.", `revote:${id}`);
    return null;
  } finally { S.busy -= 1; R.results(); }
}
R.revoteFlow = revoteFlow;
// Run-off of a question nobody won with more than half: the top two.
async function runoffFlow(id, reason) {
  S.busy += 1;
  try {
    const newId = await runoffMotion(id, reason);
    actionDone(`runoff:${id}`);
    historyChanged();
    S.revoteReady = newId;
    toast("Run-off ready. Open it when everyone is ready to vote again.");
    return newId;
  } catch (e) {
    if (e && e.why === "replaced") toast("Not allowed: this question was already replaced by a re-vote or run-off.");
    else if (e && e.why === "reopened") toast("Not done: this question was re-opened on another laptop. Close it first, then start the run-off.");
    else if (classify(e) === "refused") toast((await rulesNeedUpdate()) ? "This page needs a database update that has not been published yet. Run-off is off until it is." : "Not allowed: the database refused the run-off.");
    else await actionFailed(e, "Not allowed: the database refused the run-off.", `runoff:${id}`);
    return null;
  } finally { S.busy -= 1; R.results(); }
}
R.runoffFlow = runoffFlow;

// Your name for the change history: asked once per laptop, kept on it.
try { setLogName(localStorage.getItem("mv_log_name") || ""); } catch (e) { /* private mode */ }
