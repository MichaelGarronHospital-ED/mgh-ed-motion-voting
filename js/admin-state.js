// ============================================================================
//  Admin console: state and helpers shared by its modules.
//  admin.js (shell, sign-in, tabs) loads admin-motions.js, admin-results.js,
//  admin-roster.js and records.js; they share state through S and redraw each
//  other through R, so no module imports another (no import cycles).
// ============================================================================
import { escapeHtml, icon, toast } from "./util.js?v=voting-23";
import { todayLocal, tsMillis, localDate } from "./count.js?v=voting-23";

export const $ = (id) => document.getElementById(id);

// Shared state, filled by admin.js's listeners.
export const S = {
  polls: [],
  activePoll: null,
  activeVotes: [],
  activeLoaded: false,   // has the open motion's first ballot snapshot arrived?
  selectedPollId: null,  // Results/Voters: which motion to view (null = current/open)
  openedHere: null,      // a motion this laptop just opened or re-opened, shown until it is seen open
  // Log out and closing the tab (voting-23, G56): work of several steps that is
  // not a result save (a permanent delete; End meeting does not wait on it),
  // a write still queued with no connection (from the listeners), and how long
  // Log out waits for both before it asks (tests set it lower).
  working: 0,
  unsent: false,
  logoutWait: 8000,
};

// Redraw hooks, set by each module: R.motions(), R.results(), R.voters(),
// R.roster(), and R.showTab(name), R.motionAction(act, id).
export const R = {};

// A collapsible card. The header is a real button (keyboard and screen-reader
// reachable) that says whether it is open; it expands to an optional hint + rows.
export function collapsibleCard(id, ic, title, count, expanded, blurb, rowsHtml) {
  return `<section class="card group">
    <h2 class="group-head"><button type="button" class="disclosure" id="${id}-header" aria-expanded="${expanded}" aria-controls="${id}-body">
      ${ic ? icon(ic, 20) : ""}<span class="t">${title}</span>${count ? `<span class="count">${count}</span>` : ""}${icon("chevron", 20)}
    </button></h2>
    ${expanded ? `<div class="group-body" id="${id}-body">${blurb ? `<p class="ed-hint">${blurb}</p>` : ""}${rowsHtml}</div>` : ""}
  </section>`;
}
export const STATUS_PILL = { open: "ed-pill-good", closed: "ed-pill-quiet", draft: "ed-pill-info" };
export const STATUS_WORD = { open: "Open", closed: "Closed", draft: "Draft" };
export function statusPill(status) {
  return `<span class="ed-pill ${STATUS_PILL[status] || "ed-pill-quiet"}">${status === "open" ? '<span class="dot"></span>' : ""}${STATUS_WORD[status] || escapeHtml(status)}</span>`;
}

// ----------------------------------------------------------------- category labels
// catLabel feeds the CSV and Excel records: keep its words exactly as they are.
export function catLabel(g){return g==="1"?"Full vote":g==="2"?"Half vote":g==="courtesy"?"No vote":g==="removed"?"Removed":"Uncategorized";}
export function uiCat(g){return g==="1"||g==="2"||g==="courtesy"?catLabel(g):"Uncategorized";}   // on screen
export function groupLabel(g){return catLabel(g);}   // same short labels in the Voters table / CSV
// A ballot's category in Who voted and the records (voting-23, G26): a
// write-in whose vote counts says so ("Full vote (write-in)"); "Write-in"
// only when it counts 0 points.
export function ballotCategory(v, group, weight) {
  if (!v || !v.isWriteIn) return groupLabel(group);
  return weight > 0 ? `${catLabel(group)} (write-in)` : "Write-in";
}

// "Fri, Nov 20, 2026" from a stored YYYY-MM-DD date (local text, never shifted).
export function niceDate(d, withYear = true) {
  if (!d) return "";
  const [y, m, day] = String(d).split("-").map(Number);
  return new Date(y, m - 1, day).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", ...(withYear ? { year: "numeric" } : {}) });
}
// A motion whose meeting is in the Trash (voting-22): it goes with its
// meeting, out of the console's lists, and is not opened until the meeting is
// restored. `meetings`: currentMeetings(), the Trash included.
export function inTrashedMeeting(p, meetings) {
  return !!(p && p.meetingId) && (meetings || []).some((m) => m.id === p.meetingId && m.deleted);
}
// An ended meeting can be resumed the same day (voting-22), after an End
// pressed by mistake or too early. An earlier day's meeting never is.
export function meetingResumable(m) {
  const today = todayLocal();
  return !!m && m.status === "closed" && !m.deleted && localDate(m.endedAt) === today && localDate(m.startedAt) === today;
}
// A closed motion whose meeting has ended is not re-opened (voting-23, F438):
// its new ballots would be added to the old ones and that meeting's minutes
// would change. Re-vote starts a fresh vote in today's meeting instead.
// Motions with no meeting ("Earlier motions") can still be re-opened.
export function reopenBlocked(p, meetings) {
  const m = p && p.meetingId ? (meetings || []).find((x) => x.id === p.meetingId) : null;
  if (!m || m.deleted || m.status !== "closed") return "";
  return "This motion's meeting has ended. To vote on it again, use Re-vote: it starts a fresh vote in today's meeting."
    + (meetingResumable(m) ? " Ended by mistake? Resume it on the Meeting tab, then Re-open." : "");
}
export function meetingLabel(m) { return m ? `${m.title || "Meeting"}, ${niceDate(m.date)}` : ""; }
// "today", "past" or "future": a meeting's date against today's (both local text).
export function dayOf(m) {
  const t = todayLocal(), d = (m && m.date) || "";
  return d === t ? "today" : d < t ? "past" : "future";
}
// The day an open meeting started, when that was on an earlier day and long
// enough ago that End meeting was forgotten (voting-21): it started before
// today and more than 8 hours ago. Judged from when it started, not its date:
// a meeting dated yesterday and started today, or an evening meeting running
// past midnight, is still the live meeting. null when it is not left open.
export const LEFT_OPEN_MS = 8 * 3600000;
export function leftOpenFrom(m) {
  if (!m || m.status !== "open") return null;
  const started = tsMillis(m.startedAt);
  if (started === null) return null;          // just started on this laptop (the time is on its way)
  const d = localDate(started);
  return d < todayLocal() && Date.now() - started > LEFT_OPEN_MS ? d : null;
}
// The same for a vote (voting-22): an open motion opened before today and
// more than 8 hours ago was left open past its meeting, so votes may have
// come in after it. Its opening time, or null.
export function voteLeftOpenAt(p) {
  if (!p || p.status !== "open" || p.deleted) return null;
  const opened = tsMillis(p.openedAt);
  if (opened === null) return null;
  return localDate(opened) < todayLocal() && Date.now() - opened > LEFT_OPEN_MS ? opened : null;
}
// The meeting this laptop picked, kept for the rest of the day only: a tab
// left open since last month stops pointing at last month's meeting.
export function pinMeeting(id) {
  S.meetingId = id || null;
  S.meetingPinnedOn = id ? todayLocal() : null;
}
export function pinnedMeetingId() { return S.meetingPinnedOn === todayLocal() ? S.meetingId : null; }

// ----------------------------------------------------------------- small controls
// The (i) info button: one per explanation, next to the thing it explains. The
// text shows on hover, on keyboard focus and on a tap, and closes on Escape or a
// tap elsewhere (wireInfo). Screen readers get the text as the button's
// description. `text` is plain text (escaped here); infoButtonHtml takes markup
// the caller has already escaped.
let infoN = 0;
export function infoButtonHtml(html, about) {
  const id = "info-pop-" + (++infoN);
  return `<span class="info"><button type="button" class="info-btn" aria-label="${escapeHtml(about ? "About " + about : "More information")}" aria-describedby="${id}" aria-expanded="false">${icon("info", 18)}</button><span class="info-pop" id="${id}" role="tooltip">${html}</span></span>`;
}
export function infoButton(text, about) { return infoButtonHtml(escapeHtml(text), about); }
// A button that is only an icon: always a name for screen readers and hover text.
export function iconBtn(ic, label, attrs = "", cls = "", title = label) {
  return `<button type="button" class="ed-btn icon-btn ${cls}" aria-label="${escapeHtml(label)}" title="${escapeHtml(title)}" ${attrs}>${icon(ic, 18)}</button>`;
}

// One set of listeners for every (i) on the page, now and redrawn later.
let infoShown = null, infoPinned = false;
const popOf = (btn) => btn.parentElement.querySelector(".info-pop");
function hideInfo() {
  if (!infoShown) return;
  if (infoShown.isConnected) { infoShown.setAttribute("aria-expanded", "false"); popOf(infoShown).classList.remove("show"); }
  infoShown = null; infoPinned = false;
}
function showInfo(btn, pin) {
  if (infoShown !== btn) hideInfo();
  const pop = popOf(btn);
  infoShown = btn; infoPinned = infoPinned || !!pin;
  btn.setAttribute("aria-expanded", "true");
  pop.classList.add("show");
  // Fixed to the window and kept inside it, so it never makes the page scroll sideways.
  const r = btn.getBoundingClientRect(), w = pop.offsetWidth, ht = pop.offsetHeight;
  const left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
  const below = r.bottom + 6 + ht <= window.innerHeight - 8;
  pop.style.left = left + "px";
  pop.style.top = (below ? r.bottom + 6 : Math.max(8, r.top - 6 - ht)) + "px";
}
export function wireInfo() {
  const btnFrom = (e) => e.target.closest && e.target.closest(".info-btn");
  document.addEventListener("mouseover", (e) => { const b = btnFrom(e); if (b && !infoPinned) showInfo(b); });
  document.addEventListener("mouseout", (e) => {
    const b = btnFrom(e);
    if (b && b === infoShown && !infoPinned && document.activeElement !== b && !b.contains(e.relatedTarget)) hideInfo();
  });
  document.addEventListener("focusin", (e) => { const b = btnFrom(e); if (b) showInfo(b); else if (infoShown && !infoPinned) hideInfo(); });
  document.addEventListener("focusout", (e) => { const b = btnFrom(e); if (b && b === infoShown && !infoPinned) hideInfo(); });
  document.addEventListener("click", (e) => {
    const b = btnFrom(e);
    if (b) { e.preventDefault(); if (b === infoShown && infoPinned) hideInfo(); else showInfo(b, true); return; }
    if (infoShown) hideInfo();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && infoShown) { const b = infoShown; hideInfo(); if (b.isConnected) b.focus(); } });
  // Follow the button when the page scrolls (a tap can scroll it into view).
  window.addEventListener("scroll", () => { if (infoShown && infoShown.isConnected) showInfo(infoShown); else hideInfo(); }, { passive: true });
  window.addEventListener("resize", hideInfo);
}

// Redraw part of the page without losing the person's place: keyboard focus
// (found again by id, else by its aria-label) and an (i) opened with a tap.
export function redrawKeeping(el, paint) {
  const fa = document.activeElement;
  const had = fa && fa !== document.body && el.contains(fa)
    ? { id: fa.id, label: fa.getAttribute("aria-label"), sel: "selectionStart" in fa && fa.selectionStart !== null ? [fa.selectionStart, fa.selectionEnd] : null } : null;
  const info = infoShown && infoPinned && el.contains(infoShown) ? infoShown.getAttribute("aria-label") : null;
  paint();
  const find = (label) => [...el.querySelectorAll("[aria-label]")].find((x) => x.getAttribute("aria-label") === label);
  if (had) {
    const t = (had.id && el.querySelector("#" + CSS.escape(had.id))) || (had.label && find(had.label));
    if (t && t !== document.activeElement) {
      t.focus();
      if (had.sel && t.setSelectionRange) { try { t.setSelectionRange(had.sel[0], had.sel[1]); } catch (e) { /* not a text field */ } }
    }
  }
  if (info) {
    if (infoShown && !infoShown.isConnected) { infoShown = null; infoPinned = false; }
    const b = find(info);
    if (b && b.classList.contains("info-btn")) showInfo(b, true);
  }
}

// ---- redraws wait for the mouse (voting-22) ----------------------------------
// Every vote redraws parts of the console. A click pressed on a button that a
// redraw then replaces is lost (the release lands on the new one), and a name
// table re-sorted while the mouse aims at a row puts the click on another
// person's row. So a redraw made through holdable() waits:
//  - while a click is being pressed (any pointer): it runs once, right after
//    the click has reached the button it was pressed on;
//  - for a `zone` (element ids): while the mouse is in it and has moved in the
//    last 1.5 s since its last click (aiming). It runs when the mouse leaves,
//    stops for 1.5 s, clicks, or 10 s after it was first held. After a click
//    the answer to it shows at once (until the mouse moves again). Touch has
//    no hover, so taps only wait for the press.
// A redraw that waits runs once, however many were asked for. Calls made by a
// click's own handler run at once (the press is over by then).
const AIM_MS = 1500, AIM_MAX_MS = 10000, PRESS_MAX_MS = 3000;
let pressed = false, pressT = null, aimT = null;
let aimAt = 0, aimEl = null, aimXY = null;   // the mouse's last move: when, over what, where
const waiting = new Map();                   // redraw -> { zone, since }
function inZone(zone) {
  if (!zone || !aimEl) return false;
  // Over something a redraw has since replaced: what is there now.
  const el = aimEl.isConnected ? aimEl : document.elementFromPoint(aimXY[0], aimXY[1]);
  return !!el && zone.some((id) => { const z = document.getElementById(id); return !!z && z.contains(el); });
}
const aiming = (zone) => inZone(zone) && Date.now() - aimAt < AIM_MS;
function runWaiting(all) {
  if (pressed) return;
  const now = Date.now();
  [...waiting].forEach(([fn, w]) => {
    if (!all && aiming(w.zone) && now - w.since < AIM_MAX_MS) return;
    waiting.delete(fn);
    try { fn(); } catch (e) { setTimeout(() => { throw e; }, 0); }
  });
  clearTimeout(aimT); aimT = null;
  if (waiting.size) aimT = setTimeout(() => runWaiting(false), 250);
}
function release() {
  if (!pressed) return;
  pressed = false;
  clearTimeout(pressT);
  setTimeout(() => runWaiting(false), 0);    // after the click has been dispatched
}
let holdWired = false;
function wireHold() {
  if (holdWired) return;
  holdWired = true;
  document.addEventListener("pointerdown", () => {
    pressed = true;
    clearTimeout(pressT);
    pressT = setTimeout(() => { pressed = false; runWaiting(false); }, PRESS_MAX_MS);   // a lost pointerup
  }, true);
  // A click ends the aiming: what it changes shows at once, until the mouse moves again.
  document.addEventListener("pointerup", () => { aimAt = 0; release(); }, true);
  ["pointercancel", "click", "change"].forEach((t) => document.addEventListener(t, release, true));
  window.addEventListener("blur", release);
  document.addEventListener("visibilitychange", release);
  document.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    const was = aimEl;
    aimAt = Date.now(); aimEl = e.target; aimXY = [e.clientX, e.clientY];
    // Left a zone: what waited for it runs now.
    if (waiting.size && was !== aimEl && [...waiting.values()].some((w) => w.zone && !inZone(w.zone))) setTimeout(() => runWaiting(false), 0);
  }, { capture: true, passive: true });
  document.addEventListener("pointerout", (e) => {
    if (e.pointerType !== "touch" && !e.relatedTarget) { aimEl = null; if (waiting.size) setTimeout(() => runWaiting(false), 0); }   // left the page
  }, true);
}
export function holdable(fn, zone) {
  if (typeof fn !== "function") return fn;
  const ids = zone ? [].concat(zone) : null;
  const run = () => fn();
  wireHold();
  return function waitsForClick(...args) {
    if (!pressed && !aiming(ids)) { waiting.delete(run); return fn(...args); }   // this run covers one that waited
    if (!waiting.has(run)) waiting.set(run, { zone: ids, since: Date.now() });
    if (!pressed && !aimT) aimT = setTimeout(() => runWaiting(false), 250);
    return undefined;
  };
}

// ---- double taps (voting-23) -------------------------------------------------
// A console button that saves holds until its save settles: a second tap, or
// a tap on the button a redraw put in its place, does nothing. hold(key, fn,
// settleMs) runs fn once and ignores the same key while fn runs and for
// settleMs after it ends. It is keyed, not just b.disabled: rows and cards are
// rebuilt from the local copy a moment after each write, and a fresh button
// would be enabled. Each renderer draws a held key's buttons disabled
// (held(key)), and R.redrawHeld() redraws them when a hold starts and ends.
S.holds = new Set();
export function held(key) { return S.holds.has(key); }
export async function hold(key, fn, settleMs = 800) {
  if (S.holds.has(key)) return undefined;
  S.holds.add(key);
  if (R.redrawHeld) R.redrawHeld();
  try { return await fn(); }
  finally {
    setTimeout(() => { S.holds.delete(key); if (R.redrawHeld) R.redrawHeld(); }, settleMs);
  }
}

// ---- typed but not saved (voting-22) -----------------------------------------
// What is typed into a details form (the meeting's Edit details, a motion's
// Details, Attendance's Add someone) is kept here as it is typed, so a redraw
// from the stored values never drops it. Keys: "meeting:<id>", "row:<pollId>",
// "att:<meetingId>", and the Settings form while edited ("settings:rules",
// voting-23). A field typed back to what is stored is no longer a
// draft; Save details clears the key. Log out and closing the tab ask while
// there is one (hasDrafts).
const drafts = new Map();               // key -> { field: value }
// Record one field. `stored`: what is saved for it (undefined: never compared).
export function setDraft(key, field, value, stored) {
  const d = { ...(drafts.get(key) || {}) };
  if (stored !== undefined && value === stored) delete d[field]; else d[field] = value;
  if (Object.keys(d).length) drafts.set(key, d); else drafts.delete(key);
}
// The draft for a key, with every field now equal to what is stored dropped
// (another laptop may have saved the same words). `stored`: { field: value }.
// null when nothing typed differs.
export function draftOf(key, stored) {
  const d = drafts.get(key);
  if (!d) return null;
  if (stored) Object.keys(d).forEach((f) => { if (f in stored && d[f] === stored[f]) setDraft(key, f, d[f], stored[f]); });
  return drafts.get(key) || null;
}
export function clearDraft(key) { drafts.delete(key); }
// Which keys' forms can still be reached, said by the module that draws them
// for its own prefix: a motion not in the Trash or archived, a meeting not in
// the Trash, the Add amendment or Add someone form that is open. A draft whose
// form is gone (moved to the Trash, another amendment opened, another meeting
// picked) is not asked about: nothing on screen says it is there.
const reachable = {};                   // "row:" -> (id) => true or false
export function draftReachable(prefix, fn) { reachable[prefix] = fn; }
// Anything typed and not saved, in a form that can still be reached.
// `only`: a key prefix ("meeting:", "row:").
export function hasDrafts(only) {
  return [...drafts.keys()].some((k) => {
    if (only && !k.startsWith(only)) return false;
    const i = k.indexOf(":") + 1, fn = reachable[k.slice(0, i)];
    return !fn || !!fn(k.slice(i));
  });
}

// A number box the mouse wheel never changes (voting-23, F356). In Chrome and
// Edge the wheel over a box that has focus steps its number instead of
// scrolling the page: a quorum of 50 became 25 on the way down the form. The
// box lets go of focus as the wheel turns, so the page scrolls and the number
// stays. The arrow keys still step it: that is done on purpose.
export function noWheelChange(el) {
  if (!el) return;
  el.addEventListener("wheel", () => { if (document.activeElement === el) el.blur(); }, { passive: true });
}

// Shown on screen? checkVisibility() is missing before Safari 17.4.
export function isVisible(el) {
  return typeof el.checkVisibility === "function" ? el.checkVisibility() : el.getClientRects().length > 0;
}

// Drop-down menus (<details class="menu">) hold plain buttons (.menu-item).
// One open at a time; a tap outside, Escape, focus leaving it, or choosing an
// item closes it. After an item, focus goes back to the menu's button unless
// the item moved it somewhere else (a form, another tab).
export function wireMenus() {
  const closeAll = (except) => document.querySelectorAll("details.menu[open]").forEach((d) => { if (d !== except) d.open = false; });
  // The menu's button, found again if the list was redrawn meanwhile.
  const summaryOf = (d) => (d.isConnected ? d : (d.id && document.getElementById(d.id))
    || (d.dataset.id && document.querySelector(`details.row-more[data-id="${CSS.escape(d.dataset.id)}"]`)) || d).querySelector("summary");
  document.addEventListener("click", (e) => {
    const inMenu = e.target.closest("details.menu");
    closeAll(inMenu);
    if (inMenu && e.target.closest(".menu-pop .menu-item")) {
      inMenu.open = false;
      setTimeout(() => {
        const a = document.activeElement;
        if (!a || a === document.body || inMenu.contains(a) || !a.isConnected) {
          const s = summaryOf(inMenu);
          if (s && s.isConnected && isVisible(s)) s.focus();
        }
      }, 0);
    }
  });
  document.addEventListener("focusout", (e) => {
    const d = e.target.closest && e.target.closest("details.menu[open]");
    if (d && e.relatedTarget && !d.contains(e.relatedTarget)) d.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const open = document.querySelector("details.menu[open]");
    if (!open) return;
    open.open = false;
    const s = open.querySelector("summary"); if (s) s.focus();
  });
}

// Download a Blob as a file.
export function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
}
// The one message after a download with names (voting-23, F358): it stays in
// Downloads, where the next user of a shared computer would find it.
export function namedFileToast(what = "names and votes") {
  toast(`Saved to Downloads. It has ${what}: move it to OneDrive, and on a shared computer delete it from Downloads.`);
}
