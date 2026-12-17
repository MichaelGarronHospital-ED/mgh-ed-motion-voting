// Admin console: the Settings view (the gear). The voting rules (points per
// vote, quorum, pass rule, tie wording, how long the change history is kept)
// and the change history itself. Also the name chip in the header: your name
// for the change history.
import {
  getLogPage, setLogName, classify, rulesNeedUpdate, DB_UPDATE_MSG, currentSettings, saveSettings, DEFAULT_RULE,
  keepYears, purgeOldHistory, getSignInPage, tsMillis, gateMissing, settingsChanges,
} from "./db.js?v=voting-24";
import { escapeHtml, toast } from "./util.js?v=voting-24";
import { ED_ACCOUNTS } from "./config.js?v=voting-24";
import { $, R, setDraft, clearDraft, draftReachable, noWheelChange } from "./admin-state.js?v=voting-24";
import { logLine } from "./admin-results.js?v=voting-24";

const NAME_KEY = "mv_log_name", ASKED_KEY = "mv_log_name_asked";
const store = {
  get: (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
};

export function wireSettings() {
  // The gear opens Settings; the gear again, or Done, goes back to the tab you came from.
  $("open-settings").addEventListener("click", () => {
    if (!$("tab-settings").classList.contains("hide")) { R.leaveSettings(); return; }
    R.showTab("settings"); renderSettings(); $("settings-title").focus();
  });
  $("settings-done").addEventListener("click", () => R.leaveSettings());
  wireNameChip();
  $("history-load").addEventListener("click", () => loadHistory(false));
  $("history-more").addEventListener("click", () => loadHistory(true));
  $("signins-load")?.addEventListener("click", () => loadSignIns(false));   // ?.: an older cached page has no card
  $("signins-more")?.addEventListener("click", () => loadSignIns(true));
  $("rules-form").addEventListener("submit", (e) => { e.preventDefault(); saveRules(); });
  $("history-purge").addEventListener("click", async () => {
    const n = keepYears();
    if (!(await R.ask({ title: "Delete old change history?", yes: "Delete old entries",
      text: `Delete change-history entries older than ${n} years? Entries from the last ${n} years are kept. This cannot be undone.` }))) return;
    $("history-purge").disabled = true;
    try { const d = await purgeOldHistory(); toast(d ? `Deleted ${d} old entr${d === 1 ? "y" : "ies"}.` : `Nothing older than ${n} years.`); }
    catch (e) { toast(classify(e) === "refused" ? ((await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Not allowed: some entries are not old enough yet.") : "Not deleted: no connection. Try again."); }
    finally { $("history-purge").disabled = false; }
  });
  $("rules-form").addEventListener("input", formChanged);
  // The wheel scrolls the page, never these numbers (voting-23, F356).
  ["w-1", "w-2", "w-c", "q-pct", "keep-years"].forEach((id) => noWheelChange($(id)));
}

// ---- the name chip ---------------------------------------------------------------
// Shows the saved name, or "Add your name" with a small dot until it has been
// looked at once on this laptop. Same storage as before (mv_log_name).
function paintChip() {
  const name = store.get(NAME_KEY);
  $("name-chip-text").textContent = name || "Add your name";
  $("name-chip").setAttribute("aria-label", name ? `Your name for the change history: ${name}` : "Add your name for the change history");
  $("name-chip").classList.toggle("empty", !name);
  $("name-chip-dot").classList.toggle("hide", !!name || !!store.get(ASKED_KEY));
}
function wireNameChip() {
  const menu = $("name-menu");
  $("log-name").value = store.get(NAME_KEY);
  paintChip();
  menu.addEventListener("toggle", () => {
    // Closed without Save: the field goes back to the saved name.
    if (!menu.open) { $("log-name").value = store.get(NAME_KEY); return; }
    store.set(ASKED_KEY, "1");
    paintChip();
    // The field already holds the saved name (set on load and on Save); never
    // overwrite here, as this event can arrive after someone started typing.
    if (document.activeElement !== $("log-name")) $("log-name").focus();
  });
  $("name-form").addEventListener("submit", (e) => {
    e.preventDefault();
    saveName($("log-name").value);
    menu.open = false;
    toast($("log-name").value.trim() ? "Saved on this laptop." : "Name cleared on this laptop.");
  });
}
function saveName(v) {
  const name = String(v || "").trim().slice(0, 80);
  store.set(NAME_KEY, name); store.set(ASKED_KEY, "1");
  setLogName(name);
  paintChip();
}
// ---- the voting rules ------------------------------------------------------------
// formDirty: the form differs from the saved rules it was filled from
// (formFrom), or has a blank or invalid box. Then a redraw leaves it alone,
// "Not saved yet." shows beside Save, and leaving Settings asks first
// (voting-23, F143); Log out and closing the tab ask too (a typed draft).
let formDirty = false;
let formFrom = null;
// The saved rules' updatedAt the form was filled from (voting-22): Save checks
// the server still has it, so a form filled before another laptop saved never
// puts its older values back. OWN: this laptop's own save, whose time has not
// come back from the server yet.
const OWN = {};
let formBase = null;
const DEFAULTS = { weights: DEFAULT_RULE.weights, quorumPercent: DEFAULT_RULE.quorumPercent,
  threshold: DEFAULT_RULE.threshold, tieRule: DEFAULT_RULE.tieRule, retentionYears: 7 };
export function renderSettings(force) {
  if (formDirty && !force) return;
  const cs = currentSettings();
  const at = cs ? (cs.updatedAt ?? null) : null;
  if (!(formBase === OWN && at === null)) formBase = at;
  const st = { ...DEFAULTS, ...(cs || {}) };
  formFrom = { weights: st.weights, quorumPercent: st.quorumPercent, threshold: st.threshold, tieRule: st.tieRule,
    retentionYears: st.retentionYears || 7, checkIn: st.checkIn !== false };
  $("w-1").value = st.weights["1"]; $("w-2").value = st.weights["2"]; $("w-c").value = st.weights.courtesy;
  $("q-pct").value = st.quorumPercent;
  $("threshold").value = st.threshold;
  $("tie-rule").value = st.tieRule;
  $("keep-years").value = st.retentionYears || 7;
  $("check-in").checked = st.checkIn !== false;
  $("rules-err").classList.add("hide");
  $("history-purge").textContent = `Delete history older than ${keepYears()} years`;
  markDirty(false);
}
R.renderSettings = renderSettings;
function markDirty(dirty) {
  formDirty = dirty;
  const line = $("rules-unsaved");               // a cached older page has none
  if (line) line.textContent = dirty ? "Not saved yet." : "";
  if (dirty) setDraft("settings:rules", "form", true); else clearDraft("settings:rules");
}
// Settings' edits are asked about only while Settings shows: leaving it asks,
// and OK throws them away.
draftReachable("settings:", () => !$("tab-settings").classList.contains("hide"));
function formEdits() {
  const r = readRules();
  return { ...r, changes: settingsChanges(formFrom, r.value) };
}
function formChanged() {
  const { problems, changes } = formEdits();
  markDirty(problems.length > 0 || changes.length > 0);
}
// Leaving Settings (Done, the gear, a tab) with edits not saved: ask. Leave
// throws them away, so the form never shows rules that are not in force
// (voting-23, F143); Stay keeps Settings with the edits. Resolves true to go.
export async function settingsCanLeave() {
  if ($("tab-settings").classList.contains("hide") || !formDirty) return true;
  const { changes } = formEdits();
  if (!(await R.ask({ title: "Leave without saving?", yes: "Leave without saving", no: "Stay",
    text: `Leave without saving? Not saved: ${changes.length ? changes.join("; ") : "the voting rules you typed"}.` }))) return false;
  renderSettings(true);
  return true;
}
R.settingsCanLeave = settingsCanLeave;
const CATS = [["1", "Full vote"], ["2", "Half vote"], ["courtesy", "No vote"]];
// The screen refuses invalid values before saving (the rules refuse them too).
// A blank box is refused, never read as 0 (voting-23, F145): Number("") is 0,
// and Safari gives "" for a word it cannot read as a number.
function readRules() {
  const raw = (id) => String($(id).value).trim();
  const num = (id) => Number(raw(id));
  const w = { "1": num("w-1"), "2": num("w-2"), courtesy: num("w-c") };
  const problems = [];
  const boxes = { "1": "w-1", "2": "w-2", courtesy: "w-c" };
  const blank = CATS.filter(([k]) => raw(boxes[k]) === "");
  blank.forEach(([, name]) => problems.push(`Enter the points for ${name}.`));
  const okW = (x) => Number.isFinite(x) && x >= 0 && x <= 1 && Math.abs(Math.round(x * 20) - x * 20) < 1e-9;
  const typed = CATS.filter(([k]) => raw(boxes[k]) !== "");
  if (typed.some(([k]) => !okW(w[k]))) problems.push("Points per vote must be between 0 and 1, in steps of 0.05.");
  else if (!blank.length && CATS.every(([k]) => w[k] === 0)) problems.push("At least one category needs points above 0, or nobody can vote.");
  const q = num("q-pct");
  if (raw("q-pct") === "") problems.push("Enter the quorum percent.");
  else if (!Number.isInteger(q) || q < 1 || q > 100) problems.push("Quorum must be a whole number from 1 to 100.");
  const keep = num("keep-years");
  if (raw("keep-years") === "") problems.push("Enter how many years to keep the change history.");
  else if (!Number.isInteger(keep) || keep < 7 || keep > 50) problems.push("Keep the change history at least 7 years (whole years, up to 50).");
  return { problems, value: { weights: w, quorumPercent: q, threshold: $("threshold").value, tieRule: $("tie-rule").value, retentionYears: keep, checkIn: $("check-in").checked } };
}
// What Save asks (voting-23): each change, then what it means. A category
// going to 0 points has no vote from the next motion; check-in is for meetings
// added later, as the meeting under way keeps its own.
function saveQuestion(changes, value, ruleChanged, checkInChanged) {
  const notes = CATS.filter(([k]) => Number(formFrom.weights[k]) > 0 && value.weights[k] === 0)
    .map(([, name]) => `${name} members will have no vote on motions opened from now on.`);
  if (ruleChanged) notes.push("Voting rules apply to motions opened from now on. The open motion keeps the rules it opened with.");
  if (checkInChanged) notes.push("Check-in applies to meetings added from now on. The meeting under way keeps its own check-in setting (Meeting, Edit details).");
  return { title: "Save these changes?", yes: "Save",
    text: `Save these changes?\n\n${changes.join("\n")}${notes.length ? `\n\n${notes.join("\n")}` : ""}` };
}
async function saveRules() {
  const { problems, value } = readRules();
  const err = $("rules-err");
  if (problems.length) {
    err.innerHTML = problems.map((p) => escapeHtml(p)).join("<br>");
    err.classList.remove("hide");
    return;
  }
  err.classList.add("hide");
  // The saved rules have not arrived yet: the form shows the defaults, which
  // must never be saved over them (voting-22).
  if (gateMissing().includes("settings")) { toast("Still loading the voting rules. Try again in a moment."); return; }
  // Nothing changed: nothing is written, so the history never shows a change
  // that was not made (voting-23, F411). The form catches up with any save
  // from another laptop it held back while it had edits.
  const changes = settingsChanges(formFrom, value);
  if (!changes.length) { renderSettings(true); toast("Nothing changed. Nothing was saved."); return; }
  const checkInChanged = (formFrom.checkIn !== false) !== (value.checkIn !== false);
  const keepChanged = Number(formFrom.retentionYears) !== value.retentionYears;
  const ruleChanged = changes.length > (checkInChanged ? 1 : 0) + (keepChanged ? 1 : 0);
  const thresholdChanged = formFrom.threshold !== value.threshold;
  if (!(await R.ask(saveQuestion(changes, value, ruleChanged, checkInChanged)))) return;
  $("settings-save").disabled = true;
  try {
    // Right after this laptop's own save, before its time is back, no check.
    const base = formBase === OWN ? undefined : formBase;
    await saveSettings(value, base);
    formFrom = { ...value };
    markDirty(false);
    // The form now holds what was saved: its time, if the server's answer is
    // already here, else OWN until it comes (renderSettings).
    const cs = currentSettings();
    const at = cs ? (cs.updatedAt ?? null) : null;
    formBase = at !== null && tsMillis(at) !== tsMillis(base) ? at : OWN;
    // A new default pass rule reaches the Add form, even one picked by hand (F203).
    if (thresholdChanged) R.syncDefaultThreshold(true);
    toast(["Saved.",
      ruleChanged ? "Applies to motions opened from now on. Closed motions keep their results. The open motion keeps the rules it opened with." : "",
      checkInChanged ? "Check-in applies to meetings added from now on; the meeting under way keeps its own setting." : ""].filter(Boolean).join(" "));
  } catch (e) {
    if (e && e.why === "settings-moved") {
      renderSettings(true);
      toast("Not saved: another laptop changed the voting rules. The form now shows them. Make your change again.");
      return;
    }
    const why = classify(e) === "refused" ? ((await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Not allowed: the database refused these settings.") : "Not saved: no connection. Try again.";
    toast(why);
  } finally { $("settings-save").disabled = false; }
}

let lastEntry = null;
let historyLoading = false;     // a page is on its way: another click waits for it (voting-23)
async function loadHistory(more) {
  if (historyLoading) return;
  historyLoading = true;
  const btns = [$("history-load"), $("history-more")];
  btns.forEach((b) => { b.disabled = true; });
  const box = $("history-list");
  if (!more) { box.innerHTML = `<li class="ed-muted">Loading...</li>`; lastEntry = null; }
  try {
    const list = await getLogPage(50, more ? lastEntry : null);
    const html = list.map((e) => `<li>${escapeHtml(logLine(e))}</li>`).join("");
    if (more) box.insertAdjacentHTML("beforeend", html);
    else box.innerHTML = html || `<li class="ed-muted">No changes recorded yet.</li>`;
    lastEntry = list.length ? list[list.length - 1] : lastEntry;
    $("history-more").classList.toggle("hide", list.length < 50);
  } catch (e) {
    const why = classify(e) === "refused" && (await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Could not load the change history. Check your connection and try again.";
    box.innerHTML = `<li class="ed-muted">${escapeHtml(why)}</li>`;
  } finally {
    historyLoading = false;
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ---- sign-in problems (voting-17) ----------------------------------------------------
// What devices noted about their failed sign-ins (signin-guard.js), one report per
// device per sign-in, summed per page: "Voting page: 3 wrong passwords, 2 paused".
// A report is a device's claim, and anyone with the ED password can write one
// (HONEST LIMITS), so since voting-23 nothing a report says is shown as it is:
// each line is read into a time, a known page, a known reason and an ED account
// number, and only those are shown (F393).
const PAGE_NAMES = { vote: "Voting page", screen: "Projector", admin: "Admin console" };
const LINES_MAX = 30;            // a device keeps no more (signin-guard.js LOG_MAX; the rules refuse more)
const PAGE_SIZE = 30;
export function reasonName(code) {
  const c = String(code);
  if (/wrong-password|invalid-credential|invalid-login/.test(c)) return "wrong password";
  if (c.includes("user-not-found")) return "account missing";
  if (c.includes("too-many-requests")) return "paused, too many tries";
  if (/network-request-failed|timeout/.test(c)) return "no connection";
  // Another error code is named (it helps a maintainer); anything else is not shown.
  return /^auth\/[a-z0-9-]{1,50}$/.test(c) ? `other error (${c})` : "other error";
}
// The same numbering as the passwords page: ED account 7 is ed-7@, 0 is ed@.
export function edAccountName(k) { return k === 0 ? "the first ED account (ed@)" : `ED account ${k}`; }
export function deviceName(ua) {
  const u = String(ua || "");
  const what = /iPhone/.test(u) ? "iPhone" : /iPad/.test(u) ? "iPad" : /Android/.test(u) ? "Android"
    : /Macintosh/.test(u) ? "Mac" : /Windows/.test(u) ? "Windows" : "Other device";
  const app = /CriOS|Chrome\//.test(u) && !/Edg/.test(u) ? "Chrome" : /FxiOS|Firefox\//.test(u) ? "Firefox"
    : /EdgiOS|Edg\//.test(u) ? "Edge" : /Safari\//.test(u) ? "Safari" : "an app's browser";
  return `${what}, ${app}`;
}
// A report's lines, read (at most LINES_MAX): { at: ms or null, page: shown name,
// why: shown reason, ed: ED account number or null }. "time page code", and since
// voting-23 "ed-K" after the code (signin-guard.js).
export function reportFailures(r) {
  const out = [];
  for (const line of String((r && r.lines) || "").split("\n")) {
    if (out.length >= LINES_MAX) break;
    const [iso, page, ...rest] = line.trim().split(" ");
    if (!page) continue;
    const m = rest.length > 1 ? /^ed-(\d{1,2})$/.exec(rest[rest.length - 1]) : null;
    if (m) rest.pop();
    const k = m ? Number(m[1]) : NaN;
    const t = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/.test(iso) ? Date.parse(iso) : NaN;
    out.push({ at: Number.isFinite(t) ? t : null, page: PAGE_NAMES[page] || "other page", why: reasonName(rest.join(" ")),
      ed: Number.isInteger(k) && k >= 0 && k < ED_ACCOUNTS.length ? k : null });
  }
  return out;
}
// The reason with its account, where the account matters: "wrong password at ED account 7".
const whyAt = (f) => f.ed !== null && /^(wrong password|paused)/.test(f.why) ? `${f.why} at ${edAccountName(f.ed)}` : f.why;
const DAY = { year: "numeric", month: "short", day: "numeric" };
const TIME = { hour: "numeric", minute: "2-digit" };
const fmtAt = (ms) => new Date(ms).toLocaleString([], { ...DAY, ...TIME });
const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
// "Dec 11, 2026, 6:10 PM to 6:14 PM" (the device's zone; one failure: one time).
function span(a, b) {
  if (a === b) return fmtAt(a);
  return `${fmtAt(a)} to ${sameDay(a, b) ? new Date(b).toLocaleTimeString([], TIME) : fmtAt(b)}`;
}
const HOUR = 3600 * 1000;
// The visible line (voting-23, F327): when the sign-ins failed, by the device's own
// clock, then the send time if it is more than an hour away from the last failure
// (a phone that only got in days later, or a clock that is wrong).
export function signInReportText(r) {
  const fails = reportFailures(r);
  const per = {};
  for (const f of fails) { const why = whyAt(f); (per[f.page] = per[f.page] || {})[why] = (per[f.page][why] || 0) + 1; }
  const parts = Object.entries(per).map(([pg, whys]) =>
    `${pg}: ${Object.entries(whys).map(([w, n]) => `${n} \u00d7 ${w}`).join(", ")}`);
  const sent = tsMillis(r.at) || 0;
  const times = fails.map((f) => f.at).filter((t) => t !== null);
  let when;
  if (times.length) {
    const first = Math.min(...times), last = Math.max(...times);
    when = `Failed ${span(first, last)}${sent && Math.abs(sent - last) > HOUR ? ` (sent ${fmtAt(sent)})` : ""}`;
  } else when = sent ? `Sent ${fmtAt(sent)}` : "Sending";
  return `${when}. ${deviceName(r.device)}${r.acct === "leader" ? " (Admin password)" : ""}. ${parts.join("; ")}`;
}
// Each failure on its own line, for the Details fold (works on touch screens).
function failureList(r) {
  return reportFailures(r).map((f) => `<li>${escapeHtml(`${f.at !== null ? fmtAt(f.at) : "Time not readable"}: ${f.page}, ${whyAt(f)}`)}</li>`).join("");
}
function reportItem(r) {
  return `<li>${escapeHtml(signInReportText(r))}
    <details class="about"><summary>Details</summary><ul class="keylist">${failureList(r)}</ul></details></li>`;
}
// One ED account that refused the password on 3 or more devices (that then got
// in) probably does not have the ED password (F181).
export function suspectAccounts(list) {
  const by = new Map();
  list.filter((r) => r.acct === "ed").forEach((r) => {
    new Set(reportFailures(r).filter((f) => f.ed !== null && f.why === "wrong password").map((f) => f.ed))
      .forEach((k) => by.set(k, (by.get(k) || 0) + 1));
  });
  return [...by].filter(([, n]) => n >= 3).sort((a, b) => b[1] - a[1] || a[0] - b[0]);
}
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
let signinsShown = [];
let signinsLoading = false;
// Above the list: how many reports are shown, from which password, over which
// failure times; and an account that refused many devices.
function paintSignInSummary() {
  const sum = $("signins-summary"), alert = $("signins-alert");   // an older cached page has neither
  const list = signinsShown;
  if (sum) {
    const n = list.length, admin = list.filter((r) => r.acct === "leader").length;
    const times = list.flatMap((r) => reportFailures(r).map((f) => f.at)).filter((t) => t !== null);
    sum.textContent = n ? `Showing ${n} report${n === 1 ? "" : "s"} (${n - admin} from the ED password, ${admin} from the Admin password)`
      // reduce, not Math.min(...): after many Show more pages a spread can pass a browser's argument limit
      + (times.length ? `, failures from ${fmtAt(times.reduce((a, b) => Math.min(a, b)))} to ${fmtAt(times.reduce((a, b) => Math.max(a, b)))}.` : ".") : "";
    sum.classList.toggle("hide", !n);
  }
  if (alert) {
    const lines = suspectAccounts(list).map(([k, n]) =>
      `${cap(edAccountName(k))} refused ${n} devices that then signed in. It may not have the ED password: open the passwords page.`);
    alert.textContent = lines.join(" ");
    alert.classList.toggle("hide", !lines.length);
  }
}
async function loadSignIns(more) {
  if (signinsLoading) return;
  signinsLoading = true;
  const box = $("signins-list"), moreBtn = $("signins-more");
  const btns = [$("signins-load"), moreBtn].filter(Boolean);
  btns.forEach((b) => { b.disabled = true; });
  if (!more) { box.innerHTML = `<li class="ed-muted">Loading...</li>`; signinsShown = []; paintSignInSummary(); }
  try {
    const last = more && signinsShown.length ? signinsShown[signinsShown.length - 1] : null;
    if (more && !last) return;
    const list = await getSignInPage(PAGE_SIZE, last);
    const html = list.map(reportItem).join("");
    if (more) box.insertAdjacentHTML("beforeend", html);
    else box.innerHTML = html || `<li class="ed-muted">No sign-in problems reported.</li>`;
    signinsShown = signinsShown.concat(list);
    if (moreBtn) moreBtn.classList.toggle("hide", list.length < PAGE_SIZE);
    paintSignInSummary();
  } catch (e) {
    // Admin may read these once the voting-17 rules are published, so a refusal means they are not.
    const why = classify(e) === "refused"
      ? "This list needs a database update that has not been published yet."
      : "Could not load the sign-in problems. Check your connection and try again.";
    if (more) toast(why);
    else box.innerHTML = `<li class="ed-muted">${escapeHtml(why)}</li>`;
  } finally {
    signinsLoading = false;
    btns.forEach((b) => { b.disabled = false; });
  }
}
