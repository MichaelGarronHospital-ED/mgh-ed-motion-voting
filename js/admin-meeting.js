// Admin console: the Meeting tab. Pick or add a meeting, Start and End, its
// details behind "Edit details" (title, date, chair, notes, check-in), the
// link and QR code for voters, attendance, the projector, and meetings in the
// Trash. Also fills the "Records of this meeting" card on the Results tab.
import {
  onScreen, setScreen, onAttendance, addAttendance, removeAttendance, findPerson, createMeeting, updateMeeting, startMeeting, endMeeting, setMeetingDeleted, purgeMeeting, currentMeetings,
  resolvedRoster, todayLocal, clockTime, localDate, tsMillis, serverTimestamp, sharedDevices, sharedDeviceWords, gateIsOpen,
  resumeMeeting, dayTime,
} from "./db.js?v=voting-24";
import { escapeHtml, toast, icon } from "./util.js?v=voting-24";
import { personSlug, nameProblem } from "./roster.js?v=voting-24";
import { $, S, R, niceDate, meetingLabel, dayOf, leftOpenFrom, voteLeftOpenAt, pinMeeting, pinnedMeetingId, infoButton, iconBtn, setDraft, draftOf, clearDraft, draftReachable, hold, held, meetingResumable } from "./admin-state.js?v=voting-24";
import { exportMeeting, printMeeting } from "./records.js?v=voting-24";

const STATUS = { planned: "Planned", open: "Open", closed: "Ended" };
const live = () => currentMeetings().filter((m) => !m.deleted);
// The meeting on screen: the one picked on this laptop today, else the open
// one, else a planned one dated today, else the one that ended today, else the
// next planned one, else the latest by date.
export function selectedMeeting() {
  const ms = live();
  const pin = pinnedMeetingId();
  const picked = pin && ms.find((m) => m.id === pin);
  if (picked) return picked;
  const open = ms.find((m) => m.status === "open");
  if (open) return open;
  const today = todayLocal();
  const planned = ms.filter((m) => m.status === "planned");
  const todays = planned.find((m) => m.date === today);
  if (todays) return todays;
  const ended = ms.filter((m) => m.status === "closed" && localDate(m.endedAt) === today)
    .sort((a, b) => (tsMillis(b.endedAt) || 0) - (tsMillis(a.endedAt) || 0))[0];
  if (ended) return ended;
  const next = planned.filter((m) => (m.date || "") > today).sort((a, b) => a.date.localeCompare(b.date))[0];
  if (next) return next;
  return ms.slice().sort((a, b) => (b.date || "").localeCompare(a.date || ""))[0] || null;
}
R.selectedMeeting = selectedMeeting;

// One date check before writing into a meeting: asks when it has ended, when
// it is planned for another day, or when it is still open from an earlier day.
// `adding`: a meeting picked on this laptop today and not started yet is being
// prepared ahead, so adding to it does not ask. Resolves true to go on
// (asked on the console's sheet, R.ask, since voting-23: await it).
export async function confirmMeetingDate(m, what, adding = false) {
  if (!m) return true;
  const day = dayOf(m);
  const q = (text) => R.ask({ title: `${what} anyway?`, text, yes: `${what.split(" ")[0]} anyway` });
  if (m.status === "closed") return q(`${meetingLabel(m)} has ended. ${what} anyway?`);
  if (m.status === "open") return !leftOpenFrom(m) || q(`${meetingLabel(m)} is still open from an earlier day. ${what} anyway?`);
  if (day === "today" || (adding && pinnedMeetingId() === m.id)) return true;
  const ok = await q(`${m.title || "This meeting"} is dated ${niceDate(m.date)}, not today. ${what} anyway?`);
  // Yes once to adding: it is being prepared, so the next one does not ask today.
  if (ok && adding) pinMeeting(m.id);
  return ok;
}
R.confirmMeetingDate = confirmMeetingDate;
// An open meeting left open from an earlier day (someone forgot End meeting),
// if any: by when it started (leftOpenFrom), never by its date.
export function staleOpenMeeting() {
  return live().find((m) => leftOpenFrom(m)) || null;
}
R.staleOpenMeeting = staleOpenMeeting;
// The open vote that ending meeting m would close (endFlow closes every open
// vote): its own first, else any. Named, with the day it opened when that was
// not today (voting-22), so a vote left open overnight is seen before its
// result is saved from every vote it has, late ones included.
function voteToClose(m) {
  const vote = S.polls.find((x) => x.status === "open" && x.meetingId === m.id && !x.deleted)
    || S.polls.find((x) => x.status === "open" && !x.deleted);
  if (!vote) return null;
  const nums = R.numbers ? R.numbers() : {};
  const item = nums[vote.id] ? `item ${nums[vote.id].number}` : "a motion";
  const opened = tsMillis(vote.openedAt);
  const since = opened !== null && localDate(opened) !== todayLocal() ? ` (opened ${dayTime(opened)})` : "";
  return `${vote.meetingId === m.id ? "its" : "a"} vote on ${item} is open${since}`;
}
// Ending it closes any open vote and saves its result (endFlow): say so first.
const STALE_ASK = (m) => {
  const vote = voteToClose(m);
  return vote
    ? `${meetingLabel(m)} is still open from an earlier day, and ${vote}. Ending it closes that vote and saves its result from every vote it has now. End it and start a meeting for today?`
    : `${meetingLabel(m)} is still open from an earlier day. End it and start a meeting for today?`;
};
R.staleAsk = STALE_ASK;
// Start and Resume while another meeting is open: end that one first.
const END_OTHER_ASK = (other) => {
  const vote = voteToClose(other);
  const head = `${meetingLabel(other)} is still open${leftOpenFrom(other) ? " from an earlier day" : ""}`;
  return vote
    ? `${head}, and ${vote}. Ending the meeting closes that vote and saves its result from every vote it has now. End it first?`
    : `${head}. End it first?`;
};
// A vote left open past its meeting (voting-22): one line at the top of every
// tab until it is closed. Votes may have come in after the meeting; Who voted
// shows when each ballot last changed.
function flagLeftOpenVote() {
  if (!R.setBanner) return;
  const p = S.polls.find((x) => voteLeftOpenAt(x));
  if (!p) { R.setBanner("left-open", null); return; }
  const name = R.nameOf ? R.nameOf(p) : "the motion";
  R.setBanner("left-open", escapeHtml(`${name.charAt(0).toUpperCase()}${name.slice(1)} has been open since ${dayTime(p.openedAt)}. Votes may have come in after the meeting. Check Who voted before you close it.`));
}
// Today's meeting: a planned one dated today, else a new one. Picked on this laptop.
export async function todaysMeeting() {
  const t = live().find((m) => m.status === "planned" && m.date === todayLocal());
  const id = t ? t.id : await createMeeting("ED department meeting", todayLocal());
  pinMeeting(id);
  return id;
}
R.todaysMeeting = todaysMeeting;

let newOpen = false;
let newTyped = null;           // { title, date } typed for a new meeting being added (voting-23)
let editFor = null;            // meeting whose "Edit details" is open
export function wireMeeting() {
  // The projector's controls: each is one write to config/screen.
  onScreen((d, snap) => {
    if (R.noteUnsent) R.noteUnsent(snap);     // a change still queued (admin.js, voting-23)
    S.screen = d || {};
    $("screen-qr").checked = !d || d.showQr !== false;
    $("screen-tally").checked = !!(d && d.showTally);
  });
  // One line per setting (QR code, tally, timer): another one saving leaves it.
  const save = (patch, ok) => {
    const key = `screen:${Object.keys(patch).join(",")}`;
    return setScreen(patch).then(() => { R.actionDone(key); if (ok) toast(ok); }, (e) => R.actionFailed(e, "Not allowed: the database refused the change.", key));
  };
  $("screen-qr").addEventListener("change", (e) => save({ showQr: e.target.checked }));
  $("screen-tally").addEventListener("change", (e) => save({ showTally: e.target.checked }));
  document.querySelectorAll("[data-timer]").forEach((b) => b.addEventListener("click", () => {
    const secs = Number(b.dataset.timer);
    if (!secs) { save({ timer: null }, "Timer stopped."); return; }
    if (!S.activePoll) { toast("Open a motion first."); return; }
    save({ timer: { pollId: S.activePoll.id, startedAt: serverTimestamp(), seconds: secs } }, `Timer started: ${secs / 60} min.`);
  }));
  // The records card is on the Results tab and follows the motion picked there.
  $("meeting-export").addEventListener("click", () => { const m = R.recordsMeeting(); if (m) exportMeeting(m.id); else toast("Add a meeting first."); });
  $("meeting-print").addEventListener("click", () => { const m = R.recordsMeeting(); if (m) printMeeting(m.id); else toast("Add a meeting first."); });
  // A redraw skipped while the picker or a field had focus happens when focus leaves the card.
  $("meeting-card").addEventListener("focusout", () => setTimeout(() => {
    if (meetingStale && !$("meeting-card").contains(document.activeElement)) R.meeting();
  }, 0));
  // What is typed into Edit details is kept as it is typed (voting-22), so no
  // redraw drops it before Save details; the same for Add someone.
  ["input", "change"].forEach((t) => {
    $("meeting-card").addEventListener(t, recordMeetingDraft);
    $("attendance-card").addEventListener(t, recordAttendanceDraft);
  });
  // A console left open overnight: redraw when the day changes (yesterday's
  // pick goes), or when an open meeting becomes left open from an earlier day.
  const dayKey = () => `${todayLocal()} ${(staleOpenMeeting() || {}).id || ""} ${(S.polls.find((x) => voteLeftOpenAt(x)) || {}).id || ""}`;
  let day = dayKey();
  setInterval(() => {
    if (dayKey() === day) return;
    day = dayKey();
    if (!$("console").classList.contains("hide")) renderAll();
  }, 60000);
}

// ---- typed but not saved (voting-22) ----
// The details form's fields, and what is stored for each.
const FIELDS = { "meeting-title": "title", "meeting-date": "date", "meeting-chair": "chair", "meeting-notes": "notes", "meeting-checkin": "checkIn" };
const storedDetails = (m) => ({ title: m.title || "", date: m.date || "", chair: m.chair || "", notes: m.notes || "", checkIn: m.checkIn !== false });
const fieldValue = (el) => (el.type === "checkbox" ? el.checked : el.value);
function recordMeetingDraft(e) {
  const f = e.target.closest && e.target.closest("#meeting-form");
  const field = f && FIELDS[e.target.id];
  const m = field && currentMeetings().find((x) => x.id === f.dataset.meeting);
  if (!m) return;
  setDraft("meeting:" + m.id, field, fieldValue(e.target), storedDetails(m)[field]);
  const line = $("meeting-unsaved");
  if (line) line.classList.toggle("hide", !draftOf("meeting:" + m.id, storedDetails(m)));
}
function recordAttendanceDraft(e) {
  const f = e.target.closest && e.target.closest("#att-form");
  if (!f || !f.dataset.meeting) return;
  const field = e.target.name === "att-mode" ? "mode" : e.target.id;
  if (!["att-name", "att-note", "mode"].includes(field)) return;
  setDraft("att:" + f.dataset.meeting, field, e.target.value, field === "mode" ? "room" : "");
}

// Every change here waits for the console's data (voting-22): before the
// motions have arrived, a meeting change would rebuild the voters' screen from
// an empty list. Start and End wait the same way.
const canChange = () => R.canOpenClose() && !flowBusy;
function syncMeetingButtons() {
  const off = !canChange();
  ["#meeting-form button[type=submit]", "#meeting-trash-btn", "[data-m-restore]", "[data-m-purge]"].forEach((sel) =>
    document.querySelectorAll(sel).forEach((b) => { b.disabled = off; }));
  document.querySelectorAll("#meeting-new-form button[type=submit]").forEach((b) => { b.disabled = !S.ready || held("new-meeting"); });
}

let lastHtml = null;           // what #meeting-card was last drawn from
let meetingStale = false;      // a redraw was skipped while something in it had focus
let drawnState = null, drawnTrash = null;   // what #meeting-state and the Trash button show now
export function renderMeeting(force = false) {
  flagLeftOpenVote();
  const el = $("meeting-card");
  const m = selectedMeeting();
  const ms = live().sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  // Nothing has arrived yet: never the first-run screen ("Add your first
  // meeting") before the server has said there are none (voting-22).
  const loading = !ms.length && !gateIsOpen();
  // Before the first meeting or motion, adding the meeting is the only thing on this tab.
  const firstRun = loading || (!ms.length && !S.polls.some((p) => !p.deleted));
  $("share-card").classList.toggle("hide", firstRun);
  $("projector-card").classList.toggle("hide", firstRun);
  renderMeetingTrash();
  // Keep typing in the details form, and the meeting picker open, when another
  // device changes something (the picker since voting-22). `force`: the
  // picker's own choice.
  if (!force && el.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) {
    meetingStale = true;
    // Typing in Edit details: the rest of the card stays current (voting-22),
    // so its Start, End or Trash never acts on a meeting another laptop changed.
    const form = document.activeElement.closest("#meeting-form");
    const fm = form && live().find((x) => x.id === form.dataset.meeting);
    if (fm) refreshState(fm);
    syncMeetingButtons();
    return;
  }
  meetingStale = false;
  if (loading) {
    lastHtml = null;
    // From the cache only: the database said it is offline, so say what it waits for.
    el.innerHTML = `<h2>Meeting</h2><p class="ed-hint">${S.offline ? "Waiting for the connection: meetings and motions show once they arrive." : "Loading meetings and motions…"}</p>`;
    $("attendance-card").classList.add("hide");
    return;
  }
  const names = resolvedRoster().map((p) => `<option value="${escapeHtml(p.name)}"></option>`).join("");
  // The picker only when there is a choice; one meeting is just named.
  const picker = ms.length > 1 ? `<label class="sr" for="meeting-pick">Meeting</label>
      <select class="ed-field" id="meeting-pick">${ms.map((x) => `<option value="${escapeHtml(x.id)}" ${m && x.id === m.id ? "selected" : ""}>${escapeHtml(meetingLabel(x))} (${STATUS[x.status] || x.status})</option>`).join("")}</select>`
    : m ? `<p class="meeting-name">${escapeHtml(meetingLabel(m))}</p>`
    : `<div class="card-head"><p class="ed-hint">Add your first meeting.</p>${infoButton("Or just add a motion on the Motions tab: today's meeting is made for you.", "meetings")}</div>`;
  // While a new meeting is being added the form keeps what was typed, and its
  // button says so (voting-23): a redraw never offers a fresh default form to
  // a second tap. A save that failed keeps what was typed too. Once it is
  // saved the form goes, and New meeting comes back when the hold ends.
  const adding = held("new-meeting");
  const nt = newTyped || { title: "ED department meeting", date: todayLocal() };
  const newForm = newOpen || !ms.length || (adding && newTyped) ? `<form id="meeting-new-form" class="card-inset stack-sm" data-guard>
      <label class="ed-label" for="meeting-new-title">Title
        <input class="ed-field" id="meeting-new-title" type="text" maxlength="200" value="${escapeHtml(nt.title)}" /></label>
      <label class="ed-label" for="meeting-new-date">Date
        <input class="ed-field narrow-date" id="meeting-new-date" type="date" value="${escapeHtml(nt.date)}" /></label>
      <div class="row"><button type="submit" class="ed-btn ed-btn-filled btn-sm" ${S.ready && !adding ? "" : "disabled"}>${adding ? "Adding..." : "Add meeting"}</button>
        ${ms.length ? `<button type="button" id="meeting-new-cancel" class="ed-btn ed-btn-plain btn-sm">Cancel</button>` : ""}</div>
    </form>` : "";
  // Two meetings open (an older console, or two laptops before voting-22):
  // phones show only one, so say which are open.
  const opens = ms.filter((x) => x.status === "open");
  const twoOpen = opens.length > 1 ? `<p class="notice">${icon("alert", 20)}<span>${opens.length === 2 ? "Two" : opens.length} meetings are open: ${escapeHtml(opens.slice(0, -1).map(meetingLabel).join(", "))} and ${escapeHtml(meetingLabel(opens[opens.length - 1]))}. End the one you are not using.</span></p>` : "";
  const newBtn = newOpen || !ms.length || adding ? "" : `<button type="button" id="meeting-new" class="ed-btn ed-btn-tinted btn-sm">${icon("plus", 18)}New meeting</button>`;
  let details = "";
  if (m) {
    // Collapsed once the meeting has a title (every saved meeting has one), and
    // open while it holds typing not saved yet (voting-22): filled from it.
    const stored = storedDetails(m);
    const draft = draftOf("meeting:" + m.id, stored);
    const v = { ...stored, ...(draft || {}) };
    const editOpen = editFor === m.id || !m.title || !!draft;
    const can = canChange() ? "" : "disabled";
    drawnState = stateHtml(m, editOpen);
    drawnTrash = trashHtml(m);
    details = `<div id="meeting-state">${drawnState}</div>
      <form id="meeting-form" data-meeting="${escapeHtml(m.id)}" class="card-inset stack-sm ${editOpen ? "" : "hide"}">
        <label class="ed-label" for="meeting-title">Title<input class="ed-field" id="meeting-title" type="text" maxlength="200" value="${escapeHtml(v.title)}" /></label>
        <label class="ed-label" for="meeting-date">Date<input class="ed-field narrow-date" id="meeting-date" type="date" value="${escapeHtml(v.date)}" /></label>
        <label class="ed-label" for="meeting-chair">Chair<input class="ed-field" id="meeting-chair" type="text" maxlength="200" list="roster-names" autocorrect="off" autocapitalize="words" spellcheck="false" value="${escapeHtml(v.chair)}" /></label>
        <label class="ed-label" for="meeting-notes">Notes<textarea class="ed-field" id="meeting-notes" rows="2" maxlength="2000">${escapeHtml(v.notes)}</textarea></label>
        <label class="check"><input type="checkbox" id="meeting-checkin" ${v.checkIn ? "checked" : ""} /> Ask phones to check in (in the room or remote)</label>
        <p class="ed-hint ${draft ? "" : "hide"}" id="meeting-unsaved">Not saved yet. Press Save details.</p>
        <div class="row"><button type="submit" class="ed-btn ed-btn-tinted btn-sm" ${can}>Save details</button>
          <span id="meeting-trash-slot">${drawnTrash}</span></div>
      </form>`;
  }
  const html = `<div class="spread"><h2>Meeting</h2>${newBtn}</div>${twoOpen}${picker}${newForm}${details}<datalist id="roster-names">${names}</datalist>`;
  // The same as on screen (a vote that changed nothing here): leave it, so a
  // press on End meeting is never lost to a redraw (voting-22).
  if (html === lastHtml) { syncMeetingButtons(); renderAttendance(); return; }
  lastHtml = html;
  el.innerHTML = html;
  if (m) { wireState(m); wireTrash(m); }
  const pick = $("meeting-pick");
  if (pick) pick.addEventListener("change", () => { pinMeeting(pick.value); renderAll(true); if ($("meeting-pick")) $("meeting-pick").focus(); });
  const nb = $("meeting-new"); if (nb) nb.addEventListener("click", () => { newOpen = true; newTyped = null; renderMeeting(); $("meeting-new-title").focus(); });
  const nc = $("meeting-new-cancel"); if (nc) nc.addEventListener("click", () => { newOpen = false; newTyped = null; renderMeeting(); });
  const nf = $("meeting-new-form");
  if (nf) nf.addEventListener("submit", (e) => {
    e.preventDefault();
    // Once, until the save settles (voting-23): a double click adds one meeting.
    if (held("new-meeting")) return;
    const title = $("meeting-new-title").value.trim() || "ED department meeting";
    const date = $("meeting-new-date").value || todayLocal();
    newTyped = { title: $("meeting-new-title").value, date };
    hold("new-meeting", async () => {
      try {
        // While a meeting is open it stays on screen (its agenda is where a
        // floor motion goes); the new one is picked from the list to prepare it.
        const openM = live().find((x) => x.status === "open");
        const id = await createMeeting(title, date);
        R.actionDone("meeting:new");
        newOpen = false; newTyped = null;
        if (openM) toast("Meeting added. The open meeting stays on screen; pick the new one from the list to prepare it.");
        else { pinMeeting(id); toast("Meeting added."); }
      } catch (err) { R.actionFailed(err, "Not allowed: the database refused the meeting.", "meeting:new"); }
      renderAll();
    }, 400);
  });
  const f = $("meeting-form");
  if (f) f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const patch = { title: $("meeting-title").value.trim() || "ED department meeting", date: $("meeting-date").value || m.date,
      chair: $("meeting-chair").value.trim().slice(0, 200), notes: $("meeting-notes").value.slice(0, 2000),
      checkIn: $("meeting-checkin").checked };
    try {
      await updateMeeting(m.id, patch);
      R.actionDone(`meeting:details:${m.id}`);
      clearDraft("meeting:" + m.id);
      const line = $("meeting-unsaved"); if (line) line.classList.add("hide");   // focus may still be in a field (Enter)
      editFor = null; toast("Meeting details saved."); renderMeeting();
    }
    catch (err) { R.actionFailed(err, "Not allowed: the database refused the change.", `meeting:details:${m.id}`); }
  });
  renderAttendance();
}

// The status line and the Start, End, Edit details and Resume buttons, drawn
// with the card and again in place while focus is in Edit details (voting-22).
function stateHtml(m, editOpen) {
  const at = (t) => { const d = localDate(t); return (d && d !== todayLocal() ? `${niceDate(d)} at ` : "") + clockTime(t); };
  // The day too, when it was not today ("Open since Fri, Nov 13, 2026 at 7:02 PM").
  const when = m.status === "open" ? `Open since ${escapeHtml(at(m.startedAt))}` : m.status === "closed" ? (m.endedAt ? `Ended at ${escapeHtml(at(m.endedAt))}` : "") : "";
  // Left open from an earlier day (End meeting was forgotten).
  const from = leftOpenFrom(m);
  const stale = from ? `<p class="notice">${icon("alert", 20)}<span>Still open from ${escapeHtml(niceDate(from))}. End it before today's meeting.</span></p>` : "";
  const can = canChange() ? "" : "disabled";
  return `<div class="meeting-status">
        <span class="ed-pill ${m.status === "open" ? "ed-pill-good" : m.status === "closed" ? "ed-pill-quiet" : "ed-pill-info"}">${m.status === "open" ? '<span class="dot"></span>' : ""}${STATUS[m.status] || m.status}</span>${when ? `<span class="ed-hint">${when}</span>` : ""}
        ${m.status !== "closed" ? infoButton("Start the meeting when it begins: voters then see its title, and this meeting's results. End it at the end: any open motion is closed and its result saved first.", "starting and ending") : ""}
      </div>${stale}${votesLeftHtml(m)}
      <div class="row">
        ${m.status === "open" ? `<button type="button" id="meeting-end" class="ed-btn ed-btn-filled" ${can || (held("meeting:" + m.id) || m._pending ? "disabled" : "")}>End meeting</button>`
          : m.status === "planned" ? `<button type="button" id="meeting-start" class="ed-btn ed-btn-filled" ${can}>Start meeting</button>` : ""}
        <button type="button" id="meeting-edit" class="ed-btn ed-btn-plain btn-sm" aria-expanded="${editOpen}" aria-controls="meeting-form">${icon("pencil", 18)}Edit details</button>
        ${resumable(m) ? `<button type="button" id="meeting-resume" class="ed-btn ed-btn-plain btn-sm" ${can}>Resume meeting</button>` : ""}
      </div>`;
}
// A vote still open whose meeting is not open (voting-23, G56): left open
// after End meeting, by a Re-open or a re-vote opened in an ended meeting.
// Phones keep taking ballots on it, so it shows here with its Close.
const endSentence = (t) => (/[.?!]"?$/.test(t) ? t : t + ".");
function votesLeftOpen(exceptMeeting) {
  const ms = currentMeetings() || [];
  return S.polls.filter((p) => p.status === "open" && !p.deleted && !p.archived && p.meetingId !== exceptMeeting
    && !ms.some((x) => x.id === p.meetingId && x.status === "open" && !x.deleted));
}
function votesLeftHtml(m) {
  if (!R.quoted) return "";           // admin.js names them
  return votesLeftOpen().map((p, i) => {
    const pm = p.meetingId !== m.id && (currentMeetings() || []).find((x) => x.id === p.meetingId);
    const line = endSentence(`A vote is still open: ${R.quoted(p)}${pm ? `, from ${meetingLabel(pm)}` : ""}`);
    const off = !R.canOpenClose() || held("close:" + p.id) ? "disabled" : "";
    return `<p class="notice">${icon("alert", 20)}<span>${escapeHtml(line)} It stays open on phones until it is closed.
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" ${i ? "" : 'id="meeting-close-vote"'} data-close-vote="${escapeHtml(p.id)}" ${off}>Close voting</button></span></p>`;
  }).join("");
}
const trashHtml = (m) => (m.status !== "open"
  ? `<button type="button" id="meeting-trash-btn" class="ed-btn btn-quiet btn-sm" ${canChange() ? "" : "disabled"}>${icon("trash", 18)}Move meeting to Trash</button>` : "");
// Draw the status and buttons again where they are, leaving the form's fields
// (and the caret in them) alone. Only what changed is redrawn.
function refreshState(m) {
  const st = $("meeting-state"), slot = $("meeting-trash-slot");
  if (!st || !slot) return;     // a card drawn by the page before this one
  const sh = stateHtml(m, true), th = trashHtml(m);
  if (sh !== drawnState) { st.innerHTML = sh; drawnState = sh; lastHtml = null; wireState(m); }
  if (th !== drawnTrash) { slot.innerHTML = th; drawnTrash = th; lastHtml = null; wireTrash(m); }
}
// The meeting as it is now (another laptop may have changed it since the
// card was drawn): Start, End and Trash check it when pressed and, if it
// changed, say so and draw the card again instead of acting.
const meetingNow = (id) => currentMeetings().find((x) => x.id === id) || null;
function changedElsewhere(id, want) {
  const now = meetingNow(id);
  if (now && !now.deleted && want.includes(now.status)) return false;
  toast(!now || now.deleted ? "This meeting was moved to the Trash on another laptop."
    : now.status === "open" ? "This meeting was started on another laptop."
    : now.status === "closed" ? "This meeting was ended on another laptop." : "This meeting changed on another laptop.");
  renderMeeting(true);
  return true;
}
function wireState(m) {
  document.querySelectorAll("#meeting-state [data-close-vote]").forEach((b) =>
    b.addEventListener("click", () => { if (!b.disabled) R.askClose(b.dataset.closeVote); }));
  const ed = $("meeting-edit");
  if (ed) ed.addEventListener("click", () => {
    const open = ed.getAttribute("aria-expanded") === "true";
    editFor = open ? null : m.id;
    ed.setAttribute("aria-expanded", String(!open));
    $("meeting-form").classList.toggle("hide", open);
    if (!open) $("meeting-title").focus();
  });
  // Start and End are off while either runs, so a second tap does nothing.
  // End sits where Start was: it stays off for 2 seconds after a start
  // settles (voting-23), so a double tap on Start never ends the meeting.
  const sb = $("meeting-start");
  if (sb) sb.addEventListener("click", () => {
    if (!changedElsewhere(m.id, ["planned"])) busyWhile(() => hold("meeting:" + m.id, () => startFlow(m.id), 2000));
  });
  const rb = $("meeting-resume"); if (rb) rb.addEventListener("click", () => busyWhile(() => resumeFlow(m.id)));
  // End asks first (voting-23), and keeps the ended meeting on screen (not
  // next month's, with Start where End was).
  const eb = $("meeting-end");
  if (eb) eb.addEventListener("click", async () => {
    if (flowBusy || held("meeting:" + m.id) || changedElsewhere(m.id, ["open"])) return;
    if (!(await R.ask(endQuestion(meetingNow(m.id))))) return;
    // Another tap or another laptop may have ended it while the question showed.
    if (flowBusy || held("meeting:" + m.id) || changedElsewhere(m.id, ["open"])) return;
    pinMeeting(m.id);
    busyWhile(() => endFlow(m.id));
  });
}
function wireTrash(m) {
  const tb = $("meeting-trash-btn");
  if (tb) tb.addEventListener("click", async () => {
    if (changedElsewhere(m.id, ["planned", "closed"])) return;
    // Its motions go with it (voting-22): they leave the lists, and Restore
    // brings them all back. The motions themselves are not written.
    const mine = motionsOf(m.id);
    const saved = mine.filter((p) => p.result).length;
    if (!(await R.ask({ title: "Move this meeting to Trash?", yes: "Move to Trash", text: mine.length
      ? `Move ${meetingLabel(m)} to Trash? ${mine.length === 1 ? "Its motion goes" : `Its ${mine.length} motions go`} with it${saved ? ` (${saved} with ${saved === 1 ? "a saved result" : "saved results"})` : ""}. They leave your lists and the projector. Restore brings them all back.`
      : `Move ${meetingLabel(m)} to Trash? It is hidden from voters and from your lists. You can restore it, or delete it permanently, from the Trash below.` }))) return;
    // One an older page left open in the Trash with no vote becomes a draft
    // first (as before Open); one with votes must be closed (why "open").
    if (!(await R.draftTrashedOpen())) return;
    try { await setMeetingDeleted(m.id, true); R.actionDone(`meeting:trash:${m.id}`); clearDraft("meeting:" + m.id); pinMeeting(null); toast("Meeting moved to Trash."); renderAll(); }
    catch (err) {
      if (err && err.why === "open") toast("Close the open motion first.");
      else if (err && err.why === "meeting-open") { toast("This meeting is open. End the meeting first."); renderMeeting(true); }
      else R.actionFailed(err, "Not allowed: the database refused the change.", `meeting:trash:${m.id}`);
    }
  });
}

// ---- attendance: who checked in (a claim, never a lock), plus who leadership added
const attendance = new Map();     // meetingId -> { list, loaded, unsub, failed }
export function attendanceFor(meetingId) {
  if (!meetingId) return null;
  if (!attendance.has(meetingId)) {
    const a = { list: [], loaded: false, failed: null };
    attendance.set(meetingId, a);
    // The Results card too: it names check-ins that have not voted (voting-23).
    a.unsub = onAttendance(meetingId, (list) => { a.list = list; a.loaded = true; renderAttendance(); R.voters(); if (R.results) R.results(); },
      (e) => { a.failed = e; renderAttendance(); });
    // keep at most the two meetings on screen (Meeting tab and Voters tab)
    if (attendance.size > 2) {
      const [old] = [...attendance.keys()].filter((k) => k !== meetingId && k !== (selectedMeeting() || {}).id);
      if (old) { attendance.get(old).unsub(); attendance.delete(old); }
    }
  }
  return attendance.get(meetingId);
}
R.attendanceFor = attendanceFor;
let addOpen = false;
// Typed details count while their form can be reached (admin-state.js): a
// meeting's Edit details while it is not in the Trash, Add someone while it
// is open for the meeting on screen.
draftReachable("meeting:", (id) => (currentMeetings() || []).some((m) => m.id === id && !m.deleted));
draftReachable("att:", (id) => { const m = addOpen && selectedMeeting(); return !!m && m.id === id; });
function renderAttendance() {
  const el = $("attendance-card");
  const m = selectedMeeting();
  el.classList.toggle("hide", !m);
  if (!m) return;
  if (el.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) return;
  const a = attendanceFor(m.id);
  // Check-in off and nobody checked in: nothing to show, except while the
  // meeting is open (someone may still need adding by hand).
  el.classList.toggle("hide", m.status !== "open" && m.checkIn === false && a.loaded && !a.list.length && !addOpen && !a.failed);
  const head = `<div class="card-head"><h2>Attendance: ${escapeHtml(meetingLabel(m))}</h2>${infoButton("A check-in is what someone said on a phone (one tap; never needed to vote). Anyone who votes is listed as present in the meeting's Excel file even without one.", "attendance")}</div>`;
  if (a.failed) {
    el.innerHTML = `${head}<p class="notice">${icon("alert", 20)}<span>${a.failed.code && String(a.failed.code).includes("permission") ? "This page needs a database update that has not been published yet. Attendance shows once it is." : "Could not load attendance. Check your connection."}</span></p>`;
    return;
  }
  const list = a.list.slice().sort((x, y) => x.name.localeCompare(y.name));
  const room = list.filter((x) => x.mode === "room").length, remote = list.filter((x) => x.mode === "remote").length;
  // One phone, more than one name (voting-21): these check-ins and the ballots
  // already loaded (Who voted reads the closed motions' ballots).
  const shared = sharedDevices(R.meetingDeviceEntries ? R.meetingDeviceEntries(m.id) : []);
  const same = (x) => (x.sessionId && shared.has(x.slug) ? `, same phone as ${escapeHtml(sharedDeviceWords(shared.get(x.slug)))}` : "");
  // Add someone keeps what was typed through a redraw (voting-22).
  const typed = draftOf("att:" + m.id) || {};
  const typedRemote = typed.mode === "remote";
  el.innerHTML = `${head}
    <p>${a.loaded && !list.length ? "No check-ins yet." : a.loaded ? `Checked in: <strong>${list.length}</strong>${list.length ? ` (${[room ? `in the room ${room}` : "", remote ? `remote ${remote}` : ""].filter(Boolean).join(", ")})` : ""}` : "Loading attendance..."}</p>
    ${list.length ? `<ul class="removed-list">${list.map((x) => `<li><span>${escapeHtml(x.name)} <span class="ed-muted">${x.mode === "remote" ? "remote" : "in the room"}${x.by === "leadership" ? ", added in the Admin console" : ""}${same(x)}${x.note ? `: ${escapeHtml(x.note)}` : ""}</span></span>
      ${iconBtn("x", `Remove ${x.name} from attendance`, `data-att-remove="${escapeHtml(x.slug)}" data-name="${escapeHtml(x.name)}"`, "btn-quiet")}</li>`).join("")}</ul>` : ""}
    ${addOpen ? `<form id="att-form" data-meeting="${escapeHtml(m.id)}" class="card-inset stack-sm">
      <label class="ed-label" for="att-name">Name<input class="ed-field" id="att-name" type="text" list="roster-names" autocomplete="off" autocorrect="off" autocapitalize="words" spellcheck="false" value="${escapeHtml(typed["att-name"] || "")}" /></label>
      <div class="row" role="radiogroup" aria-label="Where"><label class="check"><input type="radio" name="att-mode" value="room" ${typedRemote ? "" : "checked"} /> In the room</label>
        <label class="check"><input type="radio" name="att-mode" value="remote" ${typedRemote ? "checked" : ""} /> Remote</label></div>
      <label class="ed-label" for="att-note">Note (optional)<input class="ed-field" id="att-note" type="text" maxlength="300" placeholder="Present, did not use a phone" value="${escapeHtml(typed["att-note"] || "")}" /></label>
      <div class="row"><button type="submit" class="ed-btn ed-btn-filled btn-sm">Add</button><button type="button" id="att-cancel" class="ed-btn ed-btn-plain btn-sm">Cancel</button></div>
    </form>` : `<div><button type="button" id="att-add" class="ed-btn ed-btn-tinted btn-sm">${icon("plus", 18)}Add someone</button></div>`}`;
  const add = $("att-add"); if (add) add.addEventListener("click", () => { addOpen = true; renderAttendance(); $("att-name").focus(); });
  const cancel = $("att-cancel"); if (cancel) cancel.addEventListener("click", () => { addOpen = false; clearDraft("att:" + m.id); renderAttendance(); });
  const f = $("att-form");
  if (f) f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("att-name").value.trim().replace(/\s+/g, " ");
    if (name.length < 3) { toast("Type the name first."); return; }
    // A listed name is that person, under the key their votes use (voting-23);
    // a name picked from the list as it is is never refused.
    const p = findPerson(name);
    const bad = p && p.name === name ? null : nameProblem(name, { max: 80, admin: true });
    if (bad) { toast(`Not added. ${bad}`); return; }
    const slug = p ? p.slug : personSlug(name);   // a respelled name's kept key (voting-23)
    // A write-in given a category before voting-23 may be known by its key alone.
    const who = p && p.name !== p.slug ? p.name : name;
    if (m.status === "planned" && !(await R.ask({ title: "Add to attendance anyway?", yes: "Add anyway",
      text: `${meetingLabel(m)} has not started. Add ${who} to its attendance anyway?` }))) return;
    try {
      await addAttendance(m.id, { name: who, slug }, f.querySelector("input[name=att-mode]:checked").value, $("att-note").value.trim());
      R.actionDone(`attendance:add:${m.id}/${slug}`); addOpen = false; clearDraft("att:" + m.id); toast("Added to attendance."); renderAttendance();
    } catch (err) { R.actionFailed(err, "Not allowed: the database refused the change.", `attendance:add:${m.id}/${slug}`); }
  });
  el.querySelectorAll("[data-att-remove]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await R.ask({ title: "Remove from attendance?", yes: "Remove",
      text: `Remove ${b.dataset.name} from this meeting's attendance? Their votes are not affected.` }))) return;
    const key = `attendance:remove:${m.id}/${b.dataset.attRemove}`;
    try { await removeAttendance(m.id, b.dataset.attRemove, b.dataset.name); R.actionDone(key); toast("Removed from attendance."); }
    catch (err) { R.actionFailed(err, "Not allowed: the database refused the change.", key); }
  }));
}

R.attendanceCard = renderAttendance;

// A meeting's motions that go to the Trash and come back with it: the ones
// not already in the Trash on their own (voting-22).
const motionsOf = (id) => S.polls.filter((p) => p.meetingId === id && !p.deleted);

function renderMeetingTrash() {
  const el = $("meeting-trash");
  const gone = currentMeetings().filter((m) => m.deleted);
  if (!gone.length) { el.innerHTML = ""; return; }
  const can = canChange() ? "" : "disabled";
  const count = (id) => { const n = motionsOf(id).length; return n ? `, ${n} motion${n === 1 ? "" : "s"}` : ""; };
  el.innerHTML = `<section class="card stack"><div class="card-head"><h2>Meetings in Trash</h2>${infoButton("Hidden from voters and from your lists, with their motions. Restore one (its motions come back with it), or delete it permanently (its motions and ballots too; the change history keeps a record).", "the trash")}</div>
    <ul class="removed-list">${gone.map((m) => `<li><span>${escapeHtml(meetingLabel(m) + count(m.id))}</span><span class="row">
      <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-m-restore="${escapeHtml(m.id)}" ${can}>Restore</button>
      <button type="button" class="ed-btn ed-btn-danger btn-sm" data-m-purge="${escapeHtml(m.id)}" ${can}>Delete meeting permanently</button></span></li>`).join("")}</ul></section>`;
  el.querySelectorAll("[data-m-restore]").forEach((b) => b.addEventListener("click", () => {
    const n = motionsOf(b.dataset.mRestore).length;
    const key = `meeting:restore:${b.dataset.mRestore}`;
    setMeetingDeleted(b.dataset.mRestore, false).then(() => { R.actionDone(key); toast(n ? `Meeting restored with its ${n} motion${n === 1 ? "" : "s"}.` : "Meeting restored."); },
      (e) => R.actionFailed(e, "Not allowed: the database refused the change.", key));
  }));
  el.querySelectorAll("[data-m-purge]").forEach((b) => b.addEventListener("click", async () => {
    const m = currentMeetings().find((x) => x.id === b.dataset.mPurge);
    const n = S.polls.filter((p) => p.meetingId === m.id).length;
    if (!(await R.ask({ title: "Delete this meeting permanently?", yes: "Delete permanently",
      text: `Delete ${meetingLabel(m)} permanently? This deletes the meeting and its ${n} motion${n === 1 ? "" : "s"} with their ballots. The change history keeps a record of each result. This cannot be undone.` }))) return;
    if (!(await R.draftTrashedOpen())) return;
    b.disabled = true;
    // Motion by motion: Log out waits for it, and closing the tab asks, so it
    // never stops halfway unasked (voting-23, G56). Running it again finishes it.
    S.working += 1;
    try { await purgeMeeting(m.id); R.actionDone(`meeting:purge:${m.id}`); toast("Meeting deleted permanently."); }
    catch (e) {
      b.disabled = false;
      if (e && e.why === "open") toast("Close the open motion first.");
      else R.actionFailed(e, "Not allowed: only a meeting in the Trash can be deleted permanently.", `meeting:purge:${m.id}`);
    } finally { S.working -= 1; }
  }));
}

let flowBusy = false;          // Start or End is running: both buttons are off
async function busyWhile(fn) {
  if (flowBusy) return;
  flowBusy = true; renderMeeting();
  try { await fn(); } finally { flowBusy = false; renderMeeting(); }
}
// End meeting's own question (voting-23): it closes the open vote with its
// result, and phones can no longer check in. Ending from Start, Open or Add
// (another meeting, or one left open) asks in their own words, once.
function endQuestion(m) {
  // An Open from this laptop still on its way is closed too (endFlow waits for it).
  const opening = S.opening && S.polls.find((x) => x.id === S.opening.id);
  const open = S.polls.filter((x) => (x.status === "open" || x === opening) && !x.deleted);
  const name = R.nameOf ? R.nameOf : () => "the open motion";
  const vote = open.length > 1 ? " Voting on the open motions closes now and their results are saved."
    : open.length ? ` Voting on ${name(open[0])} closes now and its result is saved.` : "";
  return { title: "End the meeting?", yes: "End meeting",
    text: `End ${meetingLabel(m)}?${vote}${m.checkIn !== false ? " Phones can no longer check in." : ""}` };
}
// Only one meeting is open at a time: another open meeting is ended first,
// after asking. The server is checked again inside Start and Resume (another
// laptop may have started one a moment ago): why "meeting-open".
async function endOtherFirst(id, verb = "started") {
  const other = currentMeetings().find((x) => x.status === "open" && !x.deleted && x.id !== id);
  if (!other) return true;
  if (!(await R.ask({ title: "End the other meeting first?", yes: "End it first", text: END_OTHER_ASK(other) }))) return false;
  if (await endFlow(other.id)) return true;
  // Say what did not happen (voting-22, G59).
  toast(`The other meeting was not ended, so this one was not ${verb}.`);
  return false;
}
// A vote left open from another meeting (or from none) while no other
// meeting is open (voting-23, G56, F245): phones would show it under this
// meeting's title, and its result would be counted from ballots cast long
// after. Name it with its meeting's date; Close it (with its result) first,
// or nothing starts. Another open meeting is asked about by endOtherFirst,
// whose End closes every open vote.
async function closeOldVotesFirst(id) {
  if (live().some((x) => x.status === "open" && x.id !== id)) return true;
  const old = votesLeftOpen(id);
  if (!old.length || !R.quoted) return true;
  const from = (p) => {
    const pm = (currentMeetings() || []).find((x) => x.id === p.meetingId);
    return pm ? `from ${meetingLabel(pm)}` : tsMillis(p.openedAt) !== null ? `opened ${dayTime(p.openedAt)}` : "from no meeting";
  };
  const names = old.map((p) => { const q = R.quoted(p); return `${q.charAt(0).toUpperCase()}${q.slice(1)}, ${from(p)}`; });
  const one = old.length === 1;
  if (!(await R.ask({ title: one ? "Close the vote still open?" : "Close the votes still open?", yes: one ? "Close it and start" : "Close them and start",
    text: one ? `${names[0]} is still open. Phones can still vote on it. Close it and save its result before starting?`
      : `${names.join("; ")} are still open. Phones can still vote on them. Close them and save their results before starting?` }))) return false;
  for (const p of old) {
    if (!(await R.closeFlow(p.id))) { toast("The meeting was not started."); return false; }
  }
  return true;
}
function startRefused(e) {
  if (e && e.why === "meeting-open") toast("Another meeting is still open. End it first.");
  else R.actionFailed(e, "Not allowed: the database refused the change.");
}
// A meeting dated another day asks first.
async function startFlow(id) {
  const m = live().find((x) => x.id === id);
  if (m && dayOf(m) !== "today" && !(await confirmMeetingDate(m, "Start it today"))) return;
  if (!(await closeOldVotesFirst(id))) return;
  if (!(await endOtherFirst(id))) return;
  try {
    const did = await startMeeting(id);
    pinMeeting(id);
    const now = meetingNow(id);
    R.clearFailed?.();
    toast(did !== false ? "Meeting started." : now && now.status === "closed" ? "This meeting was ended on another laptop." : "This meeting was already started on another laptop.");
  }
  catch (e) { startRefused(e); }
}
// An ended meeting can be resumed the same day (voting-22), after an End
// pressed by mistake or too early: phones get check-in back and the projector
// shows it open. An earlier day's meeting is never put back on phones, even
// one left open and ended today: it must have started today too. The test is
// in admin-state.js (voting-23): the Results tab's Re-open hint uses it too.
const resumable = meetingResumable;
async function resumeFlow(id) {
  const m = live().find((x) => x.id === id);
  if (!resumable(m)) return;
  if (!(await R.ask({ title: "Resume the meeting?", yes: "Resume meeting",
    text: `Resume ${meetingLabel(m)}? Phones and the projector will show it as open again. It keeps its first start time.` }))) return;
  if (!(await endOtherFirst(id, "resumed"))) return;
  try { await resumeMeeting(id); pinMeeting(id); R.clearFailed?.(); toast("Meeting resumed."); }
  catch (e) { startRefused(e); }
}
// End: any open motion is closed (both steps), saves are waited for, then the
// meeting ends; past results are written after it, in their own write.
async function endFlow(id) {
  // An Open pressed a moment ago, still on its way: wait for it, so its vote
  // is closed with the meeting (voting-22, G59).
  await R.openingDone();
  const drafted = await R.draftTrashedOpen();    // fix round 10
  if (!drafted) return false;
  for (const p of S.polls.filter((x) => x.status === "open" && !drafted.has(x.id))) {
    // The sheet says why; say what did not happen (voting-22, G59).
    if (!(await R.closeFlow(p.id))) { toast("The meeting was not ended."); return false; }
  }
  while (S.busy > 0) await new Promise((r) => setTimeout(r, 200));
  try {
    const did = await endMeeting(id);
    R.historyChanged();
    R.clearFailed?.();
    toast(did === false ? "This meeting had already ended on another laptop." : "Meeting ended.");
    return true;
  } catch (e) { await R.actionFailed(e, "Not allowed: the database refused the change."); return false; }
}
R.endFlow = endFlow;

// A motion needs a meeting. The one on screen when it is open or dated today,
// or when it was picked on this laptop to prepare it; today's meeting (made
// now) when there is none or the one on screen ended on an earlier day; a
// meeting left open from an earlier day is ended first, if the chair says so.
// Anything else asks, naming the meeting. Returns null when nothing should be added.
export async function meetingForNewMotion() {
  // Before the meetings and motions arrive, "no meeting" may only mean "not
  // loaded yet": never make one then (voting-22). R.actionFailed says why.
  if (!S.ready) throw Object.assign(new Error("the console is still loading"), { code: "failed-precondition", why: "loading" });
  const m = selectedMeeting();
  if (!m) return todaysMeeting();
  if (leftOpenFrom(m)) {
    if (!(await R.ask({ title: "End the earlier meeting?", yes: "End it and add", text: STALE_ASK(m) }))) { toast("Not added. Choose the meeting on the Meeting tab."); return null; }
    if (!(await endFlow(m.id))) return null;
    return todaysMeeting();
  }
  if (m.status === "closed" && dayOf(m) === "past" && pinnedMeetingId() !== m.id) return todaysMeeting();
  if (!(await confirmMeetingDate(m, "Add this motion to it", true))) { toast("Not added. Choose the meeting on the Meeting tab."); return null; }
  return m.id;
}
R.meetingForNewMotion = meetingForNewMotion;
// What the Add form says it adds to (the same choice as meetingForNewMotion).
export function addTarget() {
  const m = selectedMeeting();
  if (!m || (m.status === "closed" && dayOf(m) === "past" && pinnedMeetingId() !== m.id)) return "Adds to a new meeting for today.";
  if (leftOpenFrom(m)) return `${meetingLabel(m)} is still open from an earlier day: you are asked before anything is added.`;
  return `Adds to ${meetingLabel(m)}.`;
}
R.addTarget = addTarget;

function renderAll(force = false) { renderMeeting(force); R.motions(); R.results(); R.voters(); }
R.meeting = renderMeeting;
