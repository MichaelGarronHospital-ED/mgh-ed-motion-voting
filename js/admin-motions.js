// Admin console: the Motions tab. "Add a motion" (a form that opens inline,
// with "Paste an agenda" inside it), then the selected meeting's agenda
// (numbered 1, 2, 2a, 2a.1; move up and down; amendments; mover, seconder,
// notes), then other meetings and earlier motions (folded), then Archived and
// Trash. Each row shows only the actions needed now; the rest are under More.
import {
  addPoll, addPolls, updatePoll, trashPoll, restorePoll, purgePoll, setArchived, currentSettings, currentMeetings,
  movePoll, moveToMeeting, agendaOrder, parseAgenda, localDate, tsMillis, groupIds, groupOpened, gateIsOpen,
  passedAmendments, currentLive, dayTime,
} from "./db.js?v=voting-23";
import { escapeHtml, toast, icon } from "./util.js?v=voting-23";
import { checkChoiceOptions } from "./count.js?v=voting-23";
import { $, S, R, collapsibleCard, statusPill, meetingLabel, niceDate, iconBtn, inTrashedMeeting, setDraft, draftOf, clearDraft, draftReachable, hold, held, noWheelChange, reopenBlocked } from "./admin-state.js?v=voting-23";

let editingId = null;          // motion currently being edited (only allowed before first vote)
let amendingId = null;         // motion getting a new amendment
let movingId = null;           // agenda motion whose "Move to a meeting" choice is shown
const expanded = { agenda: true, arch: false, trash: null };   // others: folded unless opened (trash: null = not chosen yet)
let pendingFocus = null;       // [act, id] to focus after a redraw (Move up / down)
let addOpen = null;            // the Add form: null = open only when the agenda is empty
const openFolds = new Set();   // motions whose Details fold is open (kept through redraws, voting-22)

export function wireMotions() {
  // Type: Motion, Question or Election.
  $("new-kind").querySelectorAll("button[data-kind]").forEach((b) => b.addEventListener("click", () => {
    newKind = b.dataset.kind;
    $("new-kind").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    syncKind();
  }));
  $("new-seats").addEventListener("input", syncKind);
  noWheelChange($("new-seats"));     // the wheel scrolls the page, never the seats (voting-23)
  // Off until the save settles (voting-23): a double click adds it once. The
  // text is cleared only once it is saved, so nothing typed is lost.
  $("add-motion").addEventListener("click", () => hold("add-motion", async () => {
    const text = $("new-motion").value.trim();
    if (text.length < 3) { toast(newKind === "motion" ? "Type the motion first." : "Type the question first."); return; }
    let choice = null;
    if (newKind !== "motion") {
      const c = readChoice();
      if (c.problem) { toast(c.problem); return; }
      choice = c.value;
    }
    try {
      const meetingId = await R.meetingForNewMotion();
      if (!meetingId) return;        // the chair said no (it says why)
      const threshold = choice ? (choice.seats === 1 ? $("new-winner").value : "plurality") : $("new-threshold").value;
      await addPoll(text, threshold, meetingId, null, choice);
      R.actionDone("motion:new");
      $("new-motion").value = ""; $("new-options").value = ""; $("new-seats").value = "1";
      // The pass rule and "Winner needs" go back to their defaults (voting-23,
      // F203): one two-thirds motion never makes the next ones two-thirds.
      $("new-winner").selectedIndex = 0;
      syncDefaultThreshold(true);
      syncKind();   // seats is 1 again, so "Winner needs" shows again (F29)
      toast(choice ? (newKind === "election" ? "Election added" : "Question added")
        : threshold === "twoThirds" ? "Motion added (needs two-thirds)" : "Motion added");
    } catch (e) { R.actionFailed(e, "Not allowed: the database refused the new motion.", "motion:new"); }
  }, 400));
  $("agenda-preview").addEventListener("click", previewAgenda);
  $("add-motion-toggle").addEventListener("click", () => {
    addOpen = $("add-motion-card").classList.contains("hide");
    syncAddForm();
    if (addOpen) { syncKind(); $("new-motion").focus(); }
  });
  $("add-motion-cancel").addEventListener("click", () => { addOpen = false; syncAddForm(); renderMotions(); $("add-motion-toggle").focus(); });
  // A redraw skipped while someone was typing in a row happens when they leave it.
  // Through R: focus leaves at the press of a click, and the redraw waits until the click is done.
  $("motion-list").addEventListener("focusout", () => setTimeout(() => {
    if (R.motionsStale && !$("motion-list").contains(document.activeElement)) R.motions();
  }, 0));
  // What is typed into a row's Details or a new amendment is kept as it is
  // typed (voting-22), so that redraw, and every other, loses nothing.
  ["input", "change"].forEach((t) => $("motion-list").addEventListener(t, recordRowDraft));
  // An open Details fold stays open through redraws.
  $("motion-list").addEventListener("toggle", (e) => {
    const d = e.target;
    if (!d.matches || !d.matches("details.details-fold") || !d.dataset.fold) return;
    if (d.open) openFolds.add(d.dataset.fold); else openFolds.delete(d.dataset.fold);
  }, true);
  syncDefaultThreshold();
  syncAddForm();
}
let newKind = "motion";
// ---- typed but not saved (voting-22) ----
const storedDetails = (p) => ({ mover: (p && p.mover) || "", seconder: (p && p.seconder) || "", notes: (p && p.notes) || "" });
const pollById = (id) => S.polls.find((x) => x.id === id);
// A row's Details is there for a motion on the agenda (not archived, not in
// the Trash, not in a meeting in the Trash); a new amendment only while its
// form is the one open.
const rowShown = (id) => { const p = pollById(id); return !!p && !p.archived && !p.deleted && !inTrashedMeeting(p, currentMeetings() || []); };
draftReachable("row:", rowShown);
draftReachable("amend:", (id) => amendingId === id && rowShown(id));
function recordRowDraft(e) {
  const t = e.target;
  const f = t.closest && t.closest("form[data-details], form[data-amend]");
  if (!f) return;
  if (f.dataset.amend) { if (t.tagName === "TEXTAREA") setDraft("amend:" + f.dataset.amend, "text", t.value, ""); return; }
  if (!["mover", "seconder", "notes"].includes(t.name)) return;
  const id = f.dataset.details, stored = storedDetails(pollById(id));
  setDraft("row:" + id, t.name, t.value, stored[t.name]);
  const line = f.querySelector("[data-unsaved]");
  if (line) line.classList.toggle("hide", !draftOf("row:" + id, stored));
}
// While someone types in a row the list is not redrawn, but its Open, Close,
// Re-open and Re-vote buttons follow the console's state in place (as
// motionRow draws them), so a Close waiting for the server's word on an
// opening is usable as soon as it comes.
function syncRowButtons(el) {
  const ready = R.canOpenClose();
  el.querySelectorAll('button[data-act="close"]').forEach((b) => {
    const p = pollById(b.dataset.id);
    b.disabled = !(ready && !(p && p.status === "open" && (p._pending || p.openedAt === null)) && !held("close:" + b.dataset.id));
  });
  el.querySelectorAll('button[data-act="open"], button[data-act="reopen"], button[data-act="revote"]').forEach((b) => { b.disabled = !ready; });
}
function syncKind() {
  const choice = newKind !== "motion";
  const election = newKind === "election";
  $("choice-fields").classList.toggle("hide", !choice);
  $("new-threshold-wrap").classList.toggle("hide", choice);
  $("new-motion-label").textContent = choice ? (election ? "What the election is for" : "The question") : "Motion wording";
  $("new-options-label").textContent = election ? "Candidates, one per line" : "Options, one per line";
  $("new-seats-label").textContent = election ? "Seats (fewer than the number of candidates)" : "How many can each person pick?";
  $("new-winner-wrap").classList.toggle("hide", Number($("new-seats").value) !== 1);
}
// The options typed for a question or election, checked.
// count.js checkChoiceOptions (voting-23): no typed Abstain line, one
// candidate never twice, and the cleaned labels are what is stored.
function readChoice() {
  const style = newKind === "election" ? "election" : "question";
  const c = checkChoiceOptions($("new-options").value, $("new-seats").value, style);
  if (c.problem) return { problem: c.problem };
  return { value: { style, seats: c.seats, options: c.labels.map((label, i) => ({ id: `o${i + 1}`, label })) } };
}

// The Add form's pass rule starts at the default from Settings. A pick by
// hand holds until that motion is added, or until this laptop saves a new
// default (force, voting-23).
let thresholdTouched = false;
export function syncDefaultThreshold(force) {
  const sel = $("new-threshold");
  if (!sel.dataset.wired) { sel.dataset.wired = "1"; sel.addEventListener("change", () => { thresholdTouched = true; }); }
  if (force === true) thresholdTouched = false;
  if (!thresholdTouched) sel.value = (currentSettings() && currentSettings().threshold) || "majority";
}
R.syncDefaultThreshold = syncDefaultThreshold;
const THRESH_SELECT = (id, v) => `<label class="ed-label">Pass rule
        <select class="ed-field" data-thresh="${id}">
          <option value="majority" ${v !== "twoThirds" ? "selected" : ""}>More points in favour than against</option>
          <option value="twoThirds" ${v === "twoThirds" ? "selected" : ""}>At least two-thirds of the points for and against (abstentions not counted)</option>
        </select></label>`;

// Agenda numbers of every motion (per meeting), for the rows and messages.
// agendaOrder gets each meeting's full list (Trash and Archived too).
export function numbers() {
  const out = {};
  const byM = {};
  S.polls.forEach((p) => { if (p.meetingId) (byM[p.meetingId] = byM[p.meetingId] || []).push(p); });
  Object.values(byM).forEach((list) => agendaOrder(list).forEach((r) => { out[r.poll.id] = r; }));
  return out;
}
R.numbers = numbers;
// "Motion 2" or "Amendment 2a", from its agenda number (else its wording).
function archivedName(p, nums) {
  const r = nums[p.id];
  return r ? `${p.amends ? "Amendment" : "Motion"} ${r.number}` : `"${p.text}"`;
}

// The Add form is open by default only while the meeting on screen has no
// motions, and never before the meetings and motions have arrived: an empty
// list then only means "not loaded yet" (voting-22). Adding waits for the
// console's data too.
function syncAddForm(empty) {
  if (empty !== undefined) lastEmpty = empty;
  const open = addOpen === null ? lastEmpty && gateIsOpen() : addOpen;
  addMotionButton();
  // A previewed agenda waits too; it is let go once (never while its own add is on its way).
  const ag = $("agenda-add");
  if (ag && !S.ready) { ag.disabled = true; ag.dataset.waiting = "1"; }
  else if (ag && ag.dataset.waiting) { delete ag.dataset.waiting; ag.disabled = !(agendaRows && agendaRows.some((r) => !r.problem) && R.selectedMeeting()); }
  $("add-motion-card").classList.toggle("hide", !open);
  $("add-motion-toggle").setAttribute("aria-expanded", String(open));
  $("add-motion-toggle").parentElement.classList.toggle("hide", open && addOpen === null);
  // Cancel only when there is a list to go back to.
  $("add-motion-cancel").classList.toggle("hide", addOpen === null);
  // Which meeting a new motion goes into. (A cached voting-20 page has no such
  // line: Pages ignores ?v=, so that page may run this code for a few minutes.)
  const target = $("add-motion-target");
  if (R.addTarget && target) target.textContent = R.addTarget();
}
let lastEmpty = true;
function addMotionButton() { $("add-motion").disabled = !S.ready || held("add-motion"); }
R.addMotionButton = addMotionButton;
let lastSelId;                 // the meeting the Add form's open state belongs to
let lastHtml = null;           // what #motion-list was last drawn from
// The actions a row's More menu offers, to tell whether it changed in a redraw.
const itemsOf = (d) => [...d.querySelectorAll(".menu-item")].map((b) => b.dataset.act).join(",");

// A meeting's agenda rows, numbered as phones, the projector and the records
// number them (agendaOrder over the meeting's full list: an archived motion
// that was opened keeps its number), then the archived ones left out: they
// are listed under Archived.
function meetingRows(polls, meetingId) {
  return agendaOrder(polls.filter((p) => p.meetingId === meetingId)).filter((r) => !r.poll.archived);
}

export function renderMotions() {
  const el = $("motion-list");
  // Keep what is being typed in a row's details when another device changes something.
  if (el.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) { R.motionsStale = true; syncRowButtons(el); return; }
  // A redraw keeps keyboard focus on the same button of the same motion.
  const fa = document.activeElement;
  if (!pendingFocus && fa && el.contains(fa) && fa.dataset && fa.dataset.act && fa.dataset.id) pendingFocus = [fa.dataset.act, fa.dataset.id];
  // An open More menu stays open through the redraw.
  // (closed if its list of actions changed meanwhile), and focus on its button stays.
  const openMore = el.querySelector("details.row-more[open]");
  const keepMore = openMore ? [openMore.dataset.id, itemsOf(openMore)] : null;
  const moreBtn = fa && el.contains(fa) && fa.matches("details.row-more > summary") ? fa.parentElement.dataset.id : null;
  const polls = S.polls;
  const meetings = currentMeetings().filter((m) => !m.deleted);
  const mIds = new Set(meetings.map((m) => m.id));
  const sel = R.selectedMeeting();
  const active = polls.filter((p) => !p.archived && !p.deleted);
  const archived = polls.filter((p) => p.archived && !p.deleted);
  const trashed = polls.filter((p) => p.deleted);
  const nums = numbers();
  let html = "";
  if (sel) {
    const rows = meetingRows(polls, sel.id);
    // Rows are built only for an open card (voting-22): a folded one shows its count.
    html += collapsibleCard("agenda", "", `Agenda<span class="group-sub">${escapeHtml(meetingLabel(sel))}</span>`, rows.length, expanded.agenda, "",
      !expanded.agenda ? "" : rows.length ? rows.map((r) => motionRow(r.poll, r)).join("")
        : (sel.id === lastSelId && addOpen === false ? `<p class="ed-hint">No motions yet.</p>` : ""));
  }
  meetings.filter((m) => !sel || m.id !== sel.id).sort((a, b) => (b.date || "").localeCompare(a.date || "")).forEach((m) => {
    const rows = meetingRows(polls, m.id);
    if (!rows.length) return;
    const key = "m-" + m.id;
    html += collapsibleCard(key, "folder", escapeHtml(meetingLabel(m)), rows.length, !!expanded[key], "", expanded[key] ? rows.map((r) => motionRow(r.poll, r)).join("") : "");
  });
  // Motions made before meetings existed (or whose meeting is gone), by the
  // date added. A meeting in the Trash takes its motions with it (voting-22),
  // except one still open: phones can vote on it, so it stays here to be closed.
  const all = currentMeetings();
  const earlier = active.filter((p) => !p.meetingId || (!mIds.has(p.meetingId) && (!inTrashedMeeting(p, all) || p.status === "open")));
  // Before any meeting or motion exists, the Add form above is the whole tab.
  if (earlier.length) {
    // Before any meeting exists this is the whole list, so it starts open; so
    // does a card holding an open motion, until it is folded.
    const open = meetings.length ? (expanded.earlier === undefined ? earlier.some((p) => p.status === "open") : !!expanded.earlier)
      : expanded.earlier !== false;
    const byDate = {};
    if (open) earlier.forEach((p) => { const d = localDate(p.createdAt) || ""; (byDate[d] = byDate[d] || []).push(p); });
    const body = !open ? "" : Object.keys(byDate).sort().reverse().map((d) => `${d ? `<h3 class="group-title">Added ${escapeHtml(niceDate(d))}</h3>` : ""}`
      + byDate[d].sort((a, b) => (Number(a.order) || 0) - (Number(b.order) || 0)).map((p) => motionRow(p, null)).join("")).join("");
    html += collapsibleCard("earlier", "", meetings.length ? "Earlier motions (before meetings)" : "Motions", earlier.length, open, "", body);
  }
  if (archived.length) {
    html += collapsibleCard("arch", "folder", "Archived", archived.length, expanded.arch,
      "Kept for reference, hidden from voters. Unarchive to see full results again.",
      expanded.arch ? archived.map((p) => archivedRow(p, nums)).join("") : "");
  }
  if (trashed.length) {
    // One an older page left open in the Trash with votes shows at once (voting-22), until folded.
    const tOpen = expanded.trash === null ? trashed.some((p) => p.status === "open" && (p.voteCount || 0) > 0) : expanded.trash;
    html += collapsibleCard("trash", "trash", "Trash", trashed.length, tOpen,
      "Hidden from voters. Restore a motion, or delete it permanently.",
      tOpen ? trashed.map(trashedRow).join("") : "");
  }
  R.motionsStale = false;
  // The same as on screen (a vote that changed nothing here): leave it as it
  // is, so a button under the mouse, an open menu or fold, and the focus stay (voting-22).
  if (html === lastHtml && el.childElementCount) {
    pendingFocus = null;
    const selId = sel ? sel.id : null;
    if (selId !== lastSelId) { lastSelId = selId; addOpen = null; }
    syncAddForm(sel ? !active.some((p) => p.meetingId === sel.id) : !active.length);
    return;
  }
  lastHtml = html;
  el.innerHTML = html;
  const moreOf = (id) => el.querySelector(`details.row-more[data-id="${CSS.escape(id)}"]`);
  if (keepMore) { const d = moreOf(keepMore[0]); if (d && itemsOf(d) === keepMore[1]) d.open = true; }
  if (moreBtn && moreOf(moreBtn)) moreOf(moreBtn).querySelector("summary").focus();
  // A different meeting on screen: the Add form goes back to "open when its agenda is empty".
  const selId = sel ? sel.id : null;
  if (selId !== lastSelId) { lastSelId = selId; addOpen = null; }
  // Open the Add form by default while this meeting (or, with no meetings, the list) is empty.
  syncAddForm(sel ? !active.some((p) => p.meetingId === sel.id) : !active.length);
  el.querySelectorAll("button[data-act]").forEach((b) =>
    b.addEventListener("click", () => motionAction(b.dataset.act, b.dataset.id)));
  el.querySelectorAll("button.disclosure").forEach((b) => b.addEventListener("click", () => {
    const key = b.id.replace(/-header$/, "");
    const isOpen = b.getAttribute("aria-expanded") === "true";
    expanded[key] = !isOpen;
    renderMotions();
  }));
  el.querySelectorAll("form[data-details]").forEach((f) => f.addEventListener("submit", (e) => { e.preventDefault(); saveDetails(f); }));
  el.querySelectorAll("form[data-amend]").forEach((f) => f.addEventListener("submit", (e) => { e.preventDefault(); addAmendment(f); }));
  $("agenda-fold").classList.toggle("hide", !sel);
  if (sel) $("agenda-fold").querySelector("summary").textContent = "Paste an agenda instead";
  if (pendingFocus) {
    const [act, id] = pendingFocus;
    pendingFocus = null;
    const b = el.querySelector(`button[data-act="${act}"][data-id="${CSS.escape(id)}"]`) || el.querySelector(`button[data-act="${act === "up" ? "down" : "up"}"][data-id="${CSS.escape(id)}"]`);
    // An item of a menu that closed (its actions changed), or one that is gone: the row's three-dot button.
    const menu = b && b.closest("details.row-more");
    if (b && !(menu && !menu.open)) b.focus();
    else if (menu) menu.querySelector("summary").focus();
    else if (moreOf(id)) moreOf(id).querySelector("summary").focus();
  }
}

function motionRow(p, agenda) {
  // editing allowed only before the first vote, and never once a result is saved
  const locked = (p.voteCount || 0) > 0 || !!p.result;
  const canDelete = p.status !== "open" || !locked;  // closed/draft deletable; an OPEN motion only before its first vote
  const ready = R.canOpenClose();
  // Close waits until the server has confirmed the opening (its time is known).
  const pendingOpen = p.status === "open" && (p._pending || p.openedAt === null);
  const id = escapeHtml(p.id);
  const num = agenda ? agenda.number : "";
  const label = num ? `motion ${num}` : "this motion";
  if (editingId === p.id) {
    return `<div class="poll-item editing" data-guard>
      <label class="ed-label">Motion wording
        <textarea class="ed-field" data-edit="${id}" rows="3">${escapeHtml(p.text)}</textarea>
      </label>
      ${p.status === "draft" && p.kind !== "choice" ? THRESH_SELECT(id, p.threshold) : ""}
      <div class="row"><button type="button" class="ed-btn ed-btn-filled btn-sm" data-act="save" data-id="${id}">Save</button>
        <button type="button" class="ed-btn ed-btn-plain btn-sm" data-act="cancel" data-id="${id}">Cancel</button></div></div>`;
  }
  // An amendment whose motion is archived (by an older console, before fix
  // round 11) says so: it never reads as an amendment to the motion above it.
  const orphan = agenda && p.amends ? S.polls.find((x) => x.id === p.amends && x.archived && !x.deleted) : null;
  // A re-vote copy is reminded too (voting-22): it copied the old wording.
  const amendPassed = p.status === "draft" && passedAmendments(S.polls, p.id).length > 0;
  // With the day when it was not today (voting-22): a vote left open overnight shows it.
  const times = [p.status !== "draft" && p.openedAt && `Opened ${dayTime(p.openedAt)}`, p.status === "closed" && p.closedAt && `closed ${dayTime(p.closedAt)}`].filter(Boolean).join(", ");
  const meetings = currentMeetings().filter((m) => !m.deleted && m.id !== p.meetingId);
  // A main motion can be moved (a motion filed under the wrong meeting):
  // "Move to a meeting" in More shows the choice. Never once it or one of its
  // amendments was opened in a meeting: its results and numbers belong to the
  // meeting it was voted in (re-vote it in the other meeting instead).
  const canMove = !p.amends && meetings.length && (!p.meetingId || !groupOpened(S.polls, p.id));
  const move = canMove && (!agenda || movingId === p.id) ? `<span class="row move-to">
      <label class="sr" for="move-${id}">Meeting to move ${escapeHtml(label)} to</label>
      <select class="ed-field btn-sm" id="move-${id}" data-move-target="${id}">${meetings.sort((a, b) => (b.date || "").localeCompare(a.date || "")).map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(meetingLabel(m))}</option>`).join("")}</select>
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="move-to" data-id="${id}">Move to a meeting</button></span>` : "";
  const order = agenda ? iconBtn("up", `Move ${label} up`, `data-act="up" data-id="${id}"`, "ed-btn-plain", "Move up")
      + iconBtn("down", `Move ${label} down`, `data-act="down" data-id="${id}"`, "ed-btn-plain", "Move down") : "";
  const canAmend = agenda && agenda.depth < 2 && p.status !== "closed";
  // Amendments are voted before their motion (voting-22): under an open one, say what Open will do.
  const amendForm = amendingId === p.id ? `<form class="card-inset stack-sm" data-amend="${id}">
      <label class="ed-label" for="amend-${id}">Amendment wording (what it changes)
        <textarea class="ed-field" id="amend-${id}" rows="2">${escapeHtml((draftOf("amend:" + p.id) || {}).text || "")}</textarea></label>
      ${p.status === "open" ? `<p class="ed-hint">${escapeHtml(num ? `Motion ${num} is open. Opening this amendment closes motion ${num} and saves its result.` : "This motion is open. Opening this amendment closes it and saves its result.")}</p>` : ""}
      <div class="row"><button type="submit" class="ed-btn ed-btn-filled btn-sm">Add amendment</button>
        <button type="button" class="ed-btn ed-btn-plain btn-sm" data-act="amend-cancel" data-id="${id}">Cancel</button></div></form>` : "";
  // Filled from what was typed and not saved yet, if anything (voting-22).
  const stored = storedDetails(p);
  const draft = draftOf("row:" + p.id, stored);
  const dv = { ...stored, ...(draft || {}) };
  const details = `<details class="about details-fold" data-fold="${id}" ${draft || openFolds.has(p.id) ? "open" : ""}><summary>Details</summary>
      <form class="stack-sm" data-details="${id}">
        <div class="rules-grid two">
          <label class="ed-label">Mover<input class="ed-field" name="mover" type="text" maxlength="200" list="roster-names" autocorrect="off" autocapitalize="words" spellcheck="false" value="${escapeHtml(dv.mover)}" /></label>
          <label class="ed-label">Seconder<input class="ed-field" name="seconder" type="text" maxlength="200" list="roster-names" autocorrect="off" autocapitalize="words" spellcheck="false" value="${escapeHtml(dv.seconder)}" /></label>
        </div>
        <label class="ed-label">Notes<textarea class="ed-field" name="notes" rows="2" maxlength="2000">${escapeHtml(dv.notes)}</textarea></label>
        ${times ? `<p class="ed-hint">${escapeHtml(times)}</p>` : ""}
        <p class="ed-hint ${draft ? "" : "hide"}" data-unsaved>Not saved yet. Press Save details.</p>
        <div><button type="submit" class="ed-btn ed-btn-tinted btn-sm">Save details</button></div>
      </form></details>`;
  // Only what is needed now is on the row; the rest is under More.
  const dis = ready ? "" : "disabled";
  const more = [
    p.status === "open" && !locked ? `<button type="button" class="menu-item" data-act="edit" data-id="${id}">Edit</button>` : "",
    // Not once its meeting has ended (voting-23, F438): Re-vote instead.
    p.status === "closed" && !reopenBlocked(p, currentMeetings()) ? `<button type="button" class="menu-item" data-act="reopen" data-id="${id}" ${dis}>Re-open</button>` : "",
    p.status === "closed" && p.result && !p.supersededBy ? `<button type="button" class="menu-item" data-act="revote" data-id="${id}" ${dis}>Re-vote</button>` : "",
    canAmend ? `<button type="button" class="menu-item" data-act="amend" data-id="${id}">Add amendment</button>` : "",
    canMove && agenda ? `<button type="button" class="menu-item" data-act="move-pick" data-id="${id}">Move to a meeting</button>` : "",
    p.status !== "open" ? `<button type="button" class="menu-item" data-act="archive" data-id="${id}">Archive</button>` : "",
    canDelete ? `<button type="button" class="menu-item danger" data-act="del" data-id="${id}">Delete</button>` : "",
  ].filter(Boolean).join("");
  const moreMenu = more ? `<details class="menu row-more" data-id="${id}">
      <summary class="ed-btn ed-btn-plain icon-btn no-caret" aria-label="More actions for ${escapeHtml(label)}" title="More">${icon("more", 18)}</summary>
      <div class="menu-pop">${more}</div></details>` : "";
  const lockWords = p.result ? "Result saved" : "Locked: voting started";
  return `<div class="poll-item depth-${agenda ? Math.min(agenda.depth, 2) : 0}">
    <div class="text"><div class="meta">${num ? `<span class="agenda-num">${escapeHtml(num)}</span>` : ""}${statusPill(p.status)}${p.amends ? '<span class="ed-pill ed-pill-quiet">Amendment</span>' : ""}${p.kind === "choice" ? `<span class="ed-pill ed-pill-quiet">${p.style === "election" ? "Election" : "Question"}</span>` : ""}${(p.threshold || (p.rule && p.rule.threshold)) === "twoThirds" ? '<span class="ed-pill ed-pill-quiet">Two-thirds</span>' : ""}${locked ? `<span class="locknote" title="${lockWords}">${icon("lock", 16)}<span class="sr">${lockWords}</span></span>` : ""}</div>
      <p>${escapeHtml(p.text)}</p>
      ${p.kind === "choice" ? `<p class="ed-hint">${escapeHtml((p.options || []).map((o) => o.label).join(", "))}. ${p.seats > 1 ? `Pick up to ${p.seats}.` : "Pick 1."}${p.seats === 1 && p.threshold === "majority" ? " Winner needs more than half." : ""}</p>` : ""}
      ${orphan ? `<p class="ed-hint">${escapeHtml(`Amendment to ${archivedName(orphan, numbers())}, which is archived (listed under Archived).`)}</p>` : ""}
      ${amendPassed ? `<p class="ed-hint">An amendment to this motion passed. Edit this motion's wording to include it before opening.</p>` : ""}
      ${p.status === "open" && inTrashedMeeting(p, currentMeetings()) ? `<p class="ed-hint">Its meeting is in the Trash. Close this vote, then restore the meeting to see its results there.</p>` : ""}
      ${details}</div>
    <div class="row acts">
      ${p.status === "draft"
        ? `<button type="button" class="ed-btn ed-btn-filled btn-sm" data-act="open" data-id="${id}" ${dis}>Open</button>`
          + (!locked ? `<button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="edit" data-id="${id}">Edit</button>` : "")
        : p.status === "open"
        ? `<button type="button" class="ed-btn ed-btn-filled btn-sm" data-act="close" data-id="${id}" ${ready && !pendingOpen && !held("close:" + p.id) ? "" : "disabled"}>Close</button>`
          + `<button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="goto-results" data-id="${id}">Live results</button>`
        : `<button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="view-results" data-id="${id}">Results</button>`}
      ${move}<span class="row-end">${order}${moreMenu}</span>
    </div>${amendForm}
  </div>`;
}

// Where an archived or trashed motion was on its agenda: its saved number (or,
// archived, the number it keeps for an opened amendment) and its meeting. The
// number stays reserved for it.
function whereWas(p, nums) {
  const r = p.meetingId && nums[p.id];
  const n = (typeof p.number === "string" && p.number) || (r && r.number) || "";
  const m = n && p.meetingId ? currentMeetings().find((x) => x.id === p.meetingId && !x.deleted) : null;
  return n ? `${p.amends ? "Amendment" : "Motion"} ${n}${m ? `, ${meetingLabel(m)}` : ""}` : "";
}
function archivedRow(p, nums) {
  const where = whereWas(p, nums);
  return `<div class="poll-item">
    <div class="text"><div class="meta"><span class="ed-pill ed-pill-quiet">Archived</span>${where ? `<span class="ed-hint">${escapeHtml(where)}</span>` : ""}</div><p>${escapeHtml(p.text)}</p></div>
    <div class="row">
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="unarchive" data-id="${escapeHtml(p.id)}">Unarchive</button>
    </div>
  </div>`;
}
// A motion an older page left open in the Trash (voting-22) says so. With
// votes: Close counts and saves them (Restore puts the vote back on phones).
// With none: Restore makes it a draft (fix round 10). Never deleted
// permanently while open.
function trashedRow(p) {
  const where = whereWas(p, {});
  const id = escapeHtml(p.id);
  const open = p.status === "open";
  const voted = open && (p.voteCount || 0) > 0;
  const hint = !open ? "" : voted ? "Voters cannot see it, but its vote is still open. Close it to count and save its votes."
    : "Voters cannot see it. Restore makes it a draft.";
  return `<div class="poll-item">
    <div class="text"><div class="meta">${open ? '<span class="ed-pill ed-pill-warn">Still open</span>' : '<span class="ed-pill ed-pill-quiet">In trash</span>'}${where ? `<span class="ed-hint">${escapeHtml(where)}</span>` : ""}</div><p>${escapeHtml(p.text)}</p>
      ${hint ? `<p class="ed-hint">${hint}</p>` : ""}</div>
    <div class="row">
      ${voted ? `<button type="button" class="ed-btn ed-btn-filled btn-sm" data-act="close" data-id="${id}" ${R.canOpenClose() && !held("close:" + p.id) ? "" : "disabled"}>Close</button>` : ""}
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-act="restore" data-id="${id}">Restore</button>
      ${open ? "" : `<button type="button" class="ed-btn ed-btn-danger btn-sm" data-act="purge" data-id="${id}">Delete permanently</button>`}
    </div>
  </div>`;
}

async function saveDetails(f) {
  const id = f.dataset.details;
  const patch = { mover: f.mover.value.trim().slice(0, 200), seconder: f.seconder.value.trim().slice(0, 200), notes: f.notes.value.slice(0, 2000) };
  const b = f.querySelector("button[type=submit]");
  b.disabled = true;
  try {
    await updatePoll(id, patch);
    R.actionDone(`motion:details:${id}`);
    clearDraft("row:" + id);
    const line = f.querySelector("[data-unsaved]"); if (line) line.classList.add("hide");
    toast("Details saved.");
  }
  catch (e) { R.actionFailed(e, "Not allowed: the database refused this change.", `motion:details:${id}`); }
  finally { b.disabled = false; if (R.motionsStale) renderMotions(); }
}
async function addAmendment(f) {
  const id = f.dataset.amend;
  const text = f.querySelector("textarea").value.trim();
  if (text.length < 3) { toast("Type the amendment first."); return; }
  const parent = S.polls.find((p) => p.id === id);
  try {
    await addPoll(text, parent.threshold, parent.meetingId, id);
    R.actionDone(`motion:amend:${id}`);
    amendingId = null; clearDraft("amend:" + id);
    toast("Amendment added.");
    renderMotions();
  } catch (e) { R.actionFailed(e, "Not allowed: the database refused the amendment.", `motion:amend:${id}`); }
}

export async function motionAction(act, id) {
  const polls = S.polls;
  const nums = numbers();
  if (act === "open") {
    await R.openFlow(id);
  } else if (act === "close") {
    await R.askClose(id);
  } else if (act === "reopen") {
    // Re-open needs a reason: the form is on the Results tab.
    S.selectedPollId = id; S.reopenFor = id;
    R.showTab("results"); R.results(); R.voters();
    const r = $("reopen-reason"); if (r) r.focus();
  } else if (act === "revote") {
    // Same as on the Results tab: closed, result saved, not yet replaced.
    S.selectedPollId = id; S.revoteFor = id; S.reopenFor = null;
    R.showTab("results"); R.results(); R.voters();
    const r = $("revote-reason"); if (r) r.focus();
  } else if (act === "view-results") {
    S.selectedPollId = id; S.reopenFor = null; S.revoteFor = null;
    R.showTab("results"); R.results(); R.voters();
  } else if (act === "goto-results") {
    S.selectedPollId = null;          // follow the live/open motion
    R.showTab("results"); R.results(); R.voters();
  } else if (act === "up" || act === "down") {
    pendingFocus = [act, id];
    try { if (!(await movePoll(id, act))) { toast(act === "up" ? "Already first." : "Already last."); renderMotions(); } else R.actionDone(`motion:order:${id}`); }
    catch (e) { pendingFocus = null; R.actionFailed(e, "Not allowed: the database refused this change.", `motion:order:${id}`); }
  } else if (act === "amend") {
    const r = nums[id];
    if (r && r.depth >= 2) { toast("Vote on this amendment first."); return; }
    amendingId = amendingId === id ? null : id; renderMotions();
    const t = document.getElementById("amend-" + id); if (t) t.focus();
  } else if (act === "amend-cancel") {
    amendingId = null; clearDraft("amend:" + id); renderMotions();
  } else if (act === "move-pick") {
    movingId = movingId === id ? null : id; renderMotions();
    const s = document.getElementById("move-" + id); if (s) s.focus();
  } else if (act === "move-to") {
    const sel = document.querySelector(`select[data-move-target="${CSS.escape(id)}"]`);
    if (!sel) return;
    const m = currentMeetings().find((x) => x.id === sel.value);
    if (!m) return;
    try { await moveToMeeting(id, m.id); R.actionDone(`motion:meeting:${id}`); toast(`Moved to ${meetingLabel(m)}.`); R.historyChanged(); movingId = null; }
    catch (e) {
      // Voted or opened in its meeting meanwhile (another laptop): it stays there.
      if (e && e.why === "voted") { toast("Not moved: a motion in it was voted in this meeting, and its result stays there. Re-vote it in the other meeting instead."); movingId = null; renderMotions(); }
      else await R.actionFailed(e, "Not allowed: the database refused this change.", `motion:meeting:${id}`);
    }
  } else if (act === "archive") {
    // Its amendments go with it, in the same write (fix round 11): left on the
    // agenda they would sit under the motion before it, numbered as its own.
    const pollOf = (k) => polls.find((p) => p.id === k) || {};
    const kids = groupIds(polls.filter((p) => !p.deleted), id).slice(1).filter((k) => !pollOf(k).archived);
    const openKid = kids.map(pollOf).find((p) => p.status === "open");
    if (openKid) { toast(`Not archived: ${archivedName(openKid, nums)} is open for voting. Close it first.`); return; }
    const amendments = (k) => `${k.length} amendment${k.length === 1 ? "" : "s"}`;
    if (kids.length && !(await R.ask({ title: "Archive this motion and its amendments?", yes: `Archive it and its ${amendments(kids)}`,
      text: `Archive this motion and its ${amendments(kids)}? They are hidden from voters and keep their numbers. An amendment is never left on the agenda without its motion.${onProjector(id)}` }))) return;
    // A saved result leaves phones (and the projector, if it is on it): ask
    // first (voting-22). Archive sits right under Re-vote in the menu.
    const me = pollOf(id);
    if (!kids.length && me.status === "closed" && me.result
      && !(await R.ask({ title: "Archive this saved result?", yes: "Archive",
        text: `Archive ${archivedName(me, nums).replace(/^[AM]/, (c) => c.toLowerCase())}? Its result leaves the phones' results until you unarchive it.${onProjector(id)}` }))) return;
    await guard(`motion:archive:${id}`, setArchived(id, true, kids), kids.length ? "Motion and its amendments archived." : "Motion archived.");
  } else if (act === "unarchive") {
    // An amendment comes back only with its motion (fix round 11).
    const pollOf = (k) => polls.find((p) => p.id === k) || {};
    const parent = pollOf(id).amends ? polls.find((p) => p.id === pollOf(id).amends && !p.deleted) : null;
    if (parent && parent.archived) {
      const name = archivedName(parent, nums);
      toast(`Not unarchived: its ${parent.amends ? "amendment" : "motion"}, ${name}, is archived. Unarchive ${name} first: an amendment never stands on the agenda without its motion.`);
      return;
    }
    const kids = groupIds(polls.filter((p) => !p.deleted), id).slice(1).filter((k) => pollOf(k).archived);
    // One question, three answers (voting-23): Cancel unarchives nothing.
    const n = kids.length, some = `${n} amendment${n === 1 ? "" : "s"}`;
    const said = n ? await R.ask({ title: `Also unarchive its ${some}?`, text: `Also unarchive its ${some}?`,
      yes: `Unarchive it and its ${some}`, third: "Unarchive the motion only" }) : "third";
    if (!said) return;
    const withKids = said === true;
    await guard(`motion:archive:${id}`, setArchived(id, false, withKids ? kids : []), withKids ? "Motion and its amendments unarchived." : "Motion unarchived.");
  } else if (act === "edit") {
    editingId = id; renderMotions();
  } else if (act === "cancel") {
    editingId = null; renderMotions();
  } else if (act === "save") {
    const poll = polls.find((p) => p.id === id);
    if ((poll.voteCount || 0) > 0) { toast("Locked: voting has started."); editingId = null; renderMotions(); return; }
    const ta = document.querySelector(`textarea[data-edit="${id}"]`);
    const text = ta.value.trim();
    if (text.length < 3) { toast("Motion text too short."); return; }
    const patch = { text };
    const th = document.querySelector(`select[data-thresh="${id}"]`);
    if (th && poll.status === "draft") patch.threshold = th.value;
    if (await guard(`motion:edit:${id}`, updatePoll(id, patch), "Motion updated.", "Not allowed: voting has started, so the wording is locked.")) { editingId = null; renderMotions(); }
  } else if (act === "del") {
    // Its amendments (and theirs), deepest first: they go before the motion,
    // so no amendment ever stands alone on the agenda (fix round 8). Nothing
    // is refused for its number (voting-21): a saved number stays reserved in
    // the Trash, so no other motion's number changes.
    const shown = polls.filter((p) => !p.deleted);
    const kids = groupIds(shown, id).slice(1).reverse();
    const p = polls.find((x) => x.id === id) || {};
    // An amendment being voted is closed, never hidden (voting-22): nothing
    // in the group goes to the Trash while one has a vote in.
    const votedKid = kids.map((k) => polls.find((x) => x.id === k) || {}).find((x) => x.status === "open" && (x.voteCount || 0) > 0);
    if (votedKid) { toast(`Not moved to Trash: ${archivedName(votedKid, nums)} is open for voting. Close it first.`); return; }
    const n = (typeof p.number === "string" && p.number) || (nums[id] && nums[id].number) || "";
    // An open one (no vote yet) stops being open in the same write and waits
    // in the Trash as a draft (db.js trashPoll, fix round 10).
    // With amendments, one question with three answers (voting-23): two
    // questions in a row is what lets a browser offer to stop asking.
    const some = `${kids.length} amendment${kids.length === 1 ? "" : "s"}`;
    const said = await R.ask({ title: "Move to Trash?", yes: kids.length ? `Move it and its ${some}` : "Move to Trash",
      third: kids.length ? "Move the motion only" : "",
      text: (p.status === "open"
        ? "Move this motion to Trash? Voting on it stops now. It's hidden from voters, and you can restore it from the Trash section below as a draft, to open again later."
        : p.status === "closed" && p.meetingId && n
        ? `Move motion ${n} to the Trash? Its saved result leaves phones and this meeting's records until you restore it. Number ${n} stays reserved for it.${onProjector(id)}`
        : `Move this motion to Trash? It's hidden from voters but you can restore it from the Trash section below.${onProjector(id)}`)
        + (kids.length ? ` It has ${some}.` : "") });
    if (!said) return;
    const withKids = kids.length > 0 && said === true;
    // A first vote that reached the motion meanwhile keeps it open (why "voted").
    const trash = async (k) => {
      try { await trashPoll(k); R.actionDone(`motion:trash:${k}`); toast("Moved to Trash."); R.historyChanged(); return true; }
      catch (e) {
        if (e && e.why === "voted") toast("Not moved to Trash: a vote on it arrived just now, so it stays open. Close it instead: its result is saved with this meeting.");
        else await R.actionFailed(e, "Not allowed: the database refused this change.", `motion:trash:${k}`);
        return false;
      }
    };
    for (const k of withKids ? kids : []) if (!(await trash(k))) return;
    await trash(id);
  } else if (act === "restore") {
    // Back in its old place, under its own number (kept while it was in the
    // Trash). One left open in the Trash with no vote comes back as a draft
    // (fix round 10).
    const p = polls.find((x) => x.id === id) || {};
    const openNoVote = p.status === "open" && !((p.voteCount || 0) > 0) && !p.result;
    const byMistake = p.status === "draft" && typeof p.number === "string" && p.number;   // opened by mistake, then trashed
    await guard(`motion:restore:${id}`, restorePoll(id), openNoVote || byMistake ? "Restored as a draft."
      : p.status === "open" ? "Motion restored. Its vote is open again on phones: close it if it should not be." : "Motion restored.");
  } else if (act === "purge") {
    const poll = polls.find((p) => p.id === id);
    const n = poll && poll.voteCount ? poll.voteCount : 0;
    if (await R.ask({ title: "Delete this motion permanently?", yes: "Delete permanently",
      text: `Permanently delete this motion${n ? ` and its ${n} recorded vote(s)` : ""}? This cannot be undone.${poll && poll.number ? ` Its number, ${poll.number}, can then go to another motion.` : ""}` })) {
      try { await purgePoll(id); R.actionDone(`motion:purge:${id}`); toast("Permanently deleted."); R.historyChanged(); }
      catch (e) {
        if (e && e.why === "open") toast("Close the motion first.");
        else await R.actionFailed(e, "Not allowed: only a motion in the Trash can be deleted permanently.", `motion:purge:${id}`);
      }
    }
  }
}

// ---- paste an agenda ------------------------------------------------------------
let agendaRows = null;
function previewAgenda() {
  const m = R.selectedMeeting();
  const { rows, tooMany } = parseAgenda($("agenda-text").value);
  agendaRows = rows;
  const good = rows.filter((r) => !r.problem);
  $("agenda-result").innerHTML = (tooMany ? `<p class="notice">Only the first 50 lines are read.</p>` : "")
    + `<ul class="plain-list agenda-preview">${rows.map((r) => `<li class="depth-${r.depth}">${r.problem ? `<span class="ed-pill ed-pill-warn">${escapeHtml(r.problem)}</span> ` : `<span class="agenda-num">${escapeHtml(r.number)}</span> `}${escapeHtml(r.text)}</li>`).join("") || `<li class="ed-muted">Nothing to add.</li>`}</ul>`
    + `<div class="row"><button type="button" id="agenda-add" class="ed-btn ed-btn-filled btn-sm" ${good.length && m && S.ready ? "" : "disabled"} ${S.ready ? "" : 'data-waiting="1"'}>Add ${good.length} motion${good.length === 1 ? "" : "s"} to ${escapeHtml(m ? meetingLabel(m) : "the meeting")}</button>
      ${rows.length > good.length ? `<span class="ed-hint">Lines with a problem are left out, with anything that amends them.</span>` : ""}</div>`;
  $("agenda-add").addEventListener("click", addAgenda);
}
async function addAgenda() {
  const m = R.selectedMeeting();
  if (!m || !agendaRows) return;
  if (!(await R.confirmMeetingDate(m, "Add these motions to it", true))) return;
  // Keep only good rows whose parents are also kept; re-point parents.
  const keep = [];
  const map = {};
  agendaRows.forEach((r, i) => {
    if (r.problem) return;
    if (r.parent !== null && map[r.parent] === undefined) return;
    map[i] = keep.length;
    keep.push({ text: r.text, parent: r.parent === null ? null : map[r.parent] });
  });
  $("agenda-add").disabled = true;
  try {
    await addPolls(keep, m.id);
    R.actionDone("motion:agenda");
    toast(`Added ${keep.length} motion${keep.length === 1 ? "" : "s"} to ${meetingLabel(m)}.`);
    $("agenda-text").value = ""; $("agenda-result").innerHTML = ""; agendaRows = null;
  } catch (e) { $("agenda-add").disabled = false; R.actionFailed(e, "Not allowed: the database refused the agenda.", "motion:agenda"); }
}

// " The projector goes back to the QR code." when this motion's verdict is
// what the projector shows now (nothing open, it closed last; voting-22).
function onProjector(id) {
  const live = currentLive();
  return live && !live.open && live.lastClosedId === id ? " The projector goes back to the QR code." : "";
}

// Run a save; toast on success, or say in plain words why it failed. key:
// the action and the motion, for the console's "Not saved" line (R.actionFailed).
async function guard(key, promise, okText, refusedText = "Not allowed: the database refused this change.") {
  try { await promise; R.actionDone(key); toast(okText); R.historyChanged(); return true; }
  catch (e) { await R.actionFailed(e, refusedText, key); return false; }
}

R.motions = renderMotions;
R.motionAction = motionAction;
