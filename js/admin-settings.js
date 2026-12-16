// Admin console: the Settings view (the gear). The voting rules (points per
// vote, quorum, pass rule, tie wording, how long the change history is kept)
// and the change history itself. Also the name chip in the header: your name
// for the change history.
import {
  getLogPage, setLogName, classify, rulesNeedUpdate, DB_UPDATE_MSG, currentSettings, saveSettings, DEFAULT_RULE,
  keepYears, purgeOldHistory, getSignInReports, tsMillis, gateMissing,
} from "./db.js?v=voting-22";
import { escapeHtml, toast } from "./util.js?v=voting-22";
import { $, R } from "./admin-state.js?v=voting-22";
import { logLine } from "./admin-results.js?v=voting-22";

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
  $("signins-load")?.addEventListener("click", loadSignIns);   // ?.: an older cached page has no card
  $("rules-form").addEventListener("submit", (e) => { e.preventDefault(); saveRules(); });
  $("history-purge").addEventListener("click", async () => {
    const n = keepYears();
    if (!confirm(`Delete change-history entries older than ${n} years? Entries from the last ${n} years are kept. This cannot be undone.`)) return;
    $("history-purge").disabled = true;
    try { const d = await purgeOldHistory(); toast(d ? `Deleted ${d} old entr${d === 1 ? "y" : "ies"}.` : `Nothing older than ${n} years.`); }
    catch (e) { toast(classify(e) === "refused" ? ((await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Not allowed: some entries are not old enough yet.") : "Not deleted: no connection. Try again."); }
    finally { $("history-purge").disabled = false; }
  });
  $("rules-form").addEventListener("input", () => { formDirty = true; });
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
let formDirty = false;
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
  $("w-1").value = st.weights["1"]; $("w-2").value = st.weights["2"]; $("w-c").value = st.weights.courtesy;
  $("q-pct").value = st.quorumPercent;
  $("threshold").value = st.threshold;
  $("tie-rule").value = st.tieRule;
  $("keep-years").value = st.retentionYears || 7;
  $("check-in").checked = st.checkIn !== false;
  $("rules-err").classList.add("hide");
  $("history-purge").textContent = `Delete history older than ${keepYears()} years`;
  formDirty = false;
}
R.renderSettings = renderSettings;
// The screen refuses invalid values before saving (the rules refuse them too).
function readRules() {
  const num = (id) => Number(String($(id).value).trim());
  const w = { "1": num("w-1"), "2": num("w-2"), courtesy: num("w-c") };
  const problems = [];
  const okW = (x) => Number.isFinite(x) && x >= 0 && x <= 1 && Math.abs(Math.round(x * 20) - x * 20) < 1e-9;
  if (!okW(w["1"]) || !okW(w["2"]) || !okW(w.courtesy)) problems.push("Points per vote must be between 0 and 1, in steps of 0.05.");
  const q = num("q-pct");
  if (!Number.isInteger(q) || q < 1 || q > 100) problems.push("Quorum must be a whole number from 1 to 100.");
  const keep = num("keep-years");
  if (!Number.isInteger(keep) || keep < 7 || keep > 50) problems.push("Keep the change history at least 7 years (whole years, up to 50).");
  return { problems, value: { weights: w, quorumPercent: q, threshold: $("threshold").value, tieRule: $("tie-rule").value, retentionYears: keep, checkIn: $("check-in").checked } };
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
  $("settings-save").disabled = true;
  try {
    // Right after this laptop's own save, before its time is back, no check.
    const base = formBase === OWN ? undefined : formBase;
    await saveSettings(value, base);
    formDirty = false;
    // The form now holds what was saved: its time, if the server's answer is
    // already here, else OWN until it comes (renderSettings).
    const cs = currentSettings();
    const at = cs ? (cs.updatedAt ?? null) : null;
    formBase = at !== null && tsMillis(at) !== tsMillis(base) ? at : OWN;
    toast("Saved. Applies to motions opened from now on. Closed motions keep their results. The open motion keeps the rules it opened with.");
  } catch (e) {
    if (e && e.why === "settings-moved") {
      formDirty = false;
      renderSettings(true);
      toast("Not saved: another laptop changed the voting rules. The form now shows them. Make your change again.");
      return;
    }
    const why = classify(e) === "refused" ? ((await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Not allowed: the database refused these settings.") : "Not saved: no connection. Try again.";
    toast(why);
  } finally { $("settings-save").disabled = false; }
}

let lastEntry = null;
async function loadHistory(more) {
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
  }
}

// ---- sign-in problems (voting-17) ----------------------------------------------------
// What devices noted about their failed sign-ins (signin-guard.js), one report per
// device per sign-in, summed per page: "Voting page: 3 wrong passwords, 2 paused".
const PAGE_NAMES = { vote: "Voting page", screen: "Projector", admin: "Admin console" };
export function reasonName(code) {
  const c = String(code);
  if (/wrong-password|invalid-credential|invalid-login/.test(c)) return "wrong password";
  if (c.includes("user-not-found")) return "account missing";
  if (c.includes("too-many-requests")) return "paused, too many tries";
  if (/network-request-failed|timeout/.test(c)) return "no connection";
  return c;
}
export function deviceName(ua) {
  const u = String(ua || "");
  const what = /iPhone/.test(u) ? "iPhone" : /iPad/.test(u) ? "iPad" : /Android/.test(u) ? "Android"
    : /Macintosh/.test(u) ? "Mac" : /Windows/.test(u) ? "Windows" : "Other device";
  const app = /CriOS|Chrome\//.test(u) && !/Edg/.test(u) ? "Chrome" : /FxiOS|Firefox\//.test(u) ? "Firefox"
    : /EdgiOS|Edg\//.test(u) ? "Edge" : /Safari\//.test(u) ? "Safari" : "an app's browser";
  return `${what}, ${app}`;
}
export function signInReportText(r) {
  const per = {};
  for (const line of String(r.lines || "").split("\n")) {
    const [, page, ...code] = line.trim().split(" ");
    if (!page) continue;
    const k = PAGE_NAMES[page] || page, why = reasonName(code.join(" "));
    (per[k] = per[k] || {})[why] = (per[k][why] || 0) + 1;
  }
  const parts = Object.entries(per).map(([pg, whys]) =>
    `${pg}: ${Object.entries(whys).map(([w, n]) => `${n} \u00d7 ${w}`).join(", ")}`);
  const when = tsMillis(r.at) ? new Date(tsMillis(r.at)).toLocaleString([], { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "Sending";
  return `${when}. ${deviceName(r.device)}${r.acct === "leader" ? " (Admin password)" : ""}. ${parts.join("; ")}`;
}
async function loadSignIns() {
  const box = $("signins-list");
  box.innerHTML = `<li class="ed-muted">Loading...</li>`;
  try {
    const list = await getSignInReports(30);
    box.innerHTML = list.map((r) =>
      `<li title="${escapeHtml(String(r.lines || "") + "\n" + String(r.device || ""))}">${escapeHtml(signInReportText(r))}</li>`).join("")
      || `<li class="ed-muted">No sign-in problems reported.</li>`;
  } catch (e) {
    // Admin may read these once the voting-17 rules are published, so a refusal means they are not.
    const why = classify(e) === "refused"
      ? "This list needs a database update that has not been published yet."
      : "Could not load the sign-in problems. Check your connection and try again.";
    box.innerHTML = `<li class="ed-muted">${escapeHtml(why)}</li>`;
  }
}
