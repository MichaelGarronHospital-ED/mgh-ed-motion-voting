// Admin console: the Results tab (the count, then "Who voted", the ballots of
// the same motion), and the one-motion CSV.
import {
  onVotesFor, clearVote, weightForVote, groupForVote, resultOf, outcomeWords, outcomeKind, clockTime,
  classify, rulesNeedUpdate, DB_UPDATE_MSG, sortMotions, getVotesFor, getLogFor, currentMeetings,
  passedAmendments, dayTime,
} from "./db.js?v=voting-21";
import { escapeHtml, labelOf, fmt, csv, toast, icon, verdictHTML, stackedBar, choiceBars, voteWords } from "./util.js?v=voting-21";
import { ballotReceipt, sharedDevices, sharedDeviceWords } from "./count.js?v=voting-21";
import { $, S, R, STATUS_WORD, statusPill, groupLabel, download, infoButton, iconBtn, meetingLabel, redrawKeeping, inTrashedMeeting, voteLeftOpenAt } from "./admin-state.js?v=voting-21";
import { tsMillis } from "./count.js?v=voting-21";

let hideLive = false;
try { hideLive = localStorage.getItem("mv_hide_live") === "1"; } catch (e) { /* private mode */ }
export function wireResults() {
  $("export").addEventListener("click", exportCsv);
  // The motion picker is not rebuilt while it is in use; once it is left, it catches up.
  $("results-selector").addEventListener("focusout", () => setTimeout(() => {
    if (selStale && !$("results-selector").contains(document.activeElement)) renderSelector();
  }, 0));
}
// The eye on the result card: keeps the live count off this screen (for when
// it is on the projector). Kept on this laptop.
function toggleHideLive() {
  hideLive = !hideLive;
  try { localStorage.setItem("mv_hide_live", hideLive ? "1" : "0"); } catch (x) { /* private mode */ }
  renderResults();
  if ($("hide-live")) $("hide-live").focus();
}
const HIDE_WORDS = "Hide the count (for when this screen is on the projector)";

// Which motion the Results tab (and its Who voted) shows: an explicit selection, else the
// open motion, else the most recent (non-archived, non-deleted) closed one.
function displayPoll() {
  if (S.selectedPollId) {
    const p = S.polls.find((x) => x.id === S.selectedPollId);
    if (p && !p.deleted) return p;
  }
  if (S.activePoll) return S.activePoll;
  // The most recent closed motion, by when it closed (old motions: when added).
  const closed = S.polls.filter((p) => p.status === "closed" && !p.archived && !p.deleted);
  const t = (p) => tsMillis(p.closedAt) ?? tsMillis(p.createdAt) ?? -1;
  return closed.reduce((best, p) => (!best || t(p) >= t(best) ? p : best), null);
}
function motionSelectorHTML() {
  // A meeting in the Trash takes its motions with it (voting-22), except one still open.
  const ms = currentMeetings();
  const choosable = sortMotions(S.polls.filter((p) => !p.deleted && (p.status === "open" || !inTrashedMeeting(p, ms))));
  if (!choosable.length) return "";
  const opts = [`<option value="">The open motion, or the latest one</option>`].concat(
    choosable.map((p) => {
      const tag = p.archived ? "Archived" : STATUS_WORD[p.status] || escapeHtml(p.status);
      const short = p.text.length > 60 ? p.text.slice(0, 60) + "…" : p.text;
      return `<option value="${escapeHtml(p.id)}" ${p.id === S.selectedPollId ? "selected" : ""}>${tag} · ${escapeHtml(short)}</option>`;
    })).join("");
  return `<label class="ed-label">Motion
    <select class="ed-field motion-select">${opts}</select></label>`;
}
function wireMotionSelect(scope) {
  const s = scope.querySelector(".motion-select");
  if (s) s.addEventListener("change", () => { S.selectedPollId = s.value || null; renderResults(); renderVoters(); });
}
// Rebuilt only when its list changed, and never while it is open or focused
// (voting-22: every vote used to rebuild it, closing it under the mouse).
let selHtml = null, selStale = false;
function renderSelector() {
  const sel = $("results-selector");
  const html = motionSelectorHTML();
  if (html === selHtml) { selStale = false; return; }
  if (sel.contains(document.activeElement)) { selStale = true; return; }
  selHtml = html; selStale = false;
  sel.innerHTML = html;
  sel.classList.toggle("hide", !html);
  wireMotionSelect(sel);
}

// Ballots for the motion on screen. The open motion: the live listener.
// A closed motion: read once and kept (closed ballots cannot change), and only
// when something on screen needs them (the Voters tab, or a result not saved).
let displayUnsub = null, displayId = null, displayVotes = [], displayLoaded = false;
const closedCache = new Map();     // "id@closedAt" -> ballots
const closedLoading = new Set();
const cacheKey = (p) => `${p.id}@${tsMillis(p.closedAt)}`;
function ensureDisplay(needVotes = true) {
  const poll = displayPoll();
  const stopListener = () => { if (displayUnsub) { displayUnsub(); displayUnsub = null; } displayId = null; displayLoaded = false; };
  if (!poll) { stopListener(); displayVotes = []; return null; }
  if (S.activePoll && poll.id === S.activePoll.id) {
    stopListener();
    return { poll, votes: S.activeVotes, loaded: S.activeLoaded };   // reuse the live subscription
  }
  if (poll.status === "closed") {
    stopListener();
    const key = cacheKey(poll);
    if (closedCache.has(key)) return { poll, votes: closedCache.get(key), loaded: true };
    if (needVotes && !closedLoading.has(key)) {
      closedLoading.add(key);
      getVotesFor(poll.id).then((vs) => {
        closedCache.set(key, vs); R.collectWriteins(vs); R.results(); R.voters();
      }).catch((e) => { console.warn(e); toast("Could not load the ballots. Check your connection and try again."); })
        .finally(() => closedLoading.delete(key));
    }
    return { poll, votes: [], loaded: false };
  }
  if (poll.id !== displayId) {                          // a draft (or an archived open motion): listen
    stopListener();
    displayId = poll.id; displayVotes = []; displayLoaded = false;
    displayUnsub = onVotesFor(poll.id, (vs) => { displayVotes = vs; displayLoaded = true; R.collectWriteins(vs); R.results(); R.voters(); });
  }
  return { poll, votes: displayVotes, loaded: displayLoaded };
}

export function renderResults() {
  renderCatchUp();
  renderSelector();
  const el = $("results-body");
  const shown = displayPoll();
  renderRecords();
  const d = ensureDisplay(!(shown && shown.status === "closed" && shown.result));
  if (!d) { el.innerHTML = `<p class="ed-hint">No results yet. Open a motion on the Motions tab.</p>`; return; }
  // Keep a half-typed reason, an open History fold, keyboard focus and a
  // tapped-open (i) when the card redraws.
  const keep = ["reopen-reason", "revote-reason"].map((id) => [id, $(id) ? $(id).value : ""]);
  const histOpen = $("motion-history") && $("motion-history").open;
  redrawKeeping(el, () => {
    paintResults(el, d.poll, d.votes, d.loaded);
    keep.forEach(([id, v]) => { if ($(id) && v) $(id).value = v; });
  });
  if (histOpen && $("motion-history")) { $("motion-history").open = true; loadMotionHistory(d.poll.id); }
}

// "Records of this meeting": the meeting of the motion picked above, else the
// one on the Meeting tab. Shown once that meeting has a motion.
export function recordsMeeting() {
  const p = displayPoll();
  const m = p && p.meetingId ? currentMeetings().find((x) => x.id === p.meetingId && !x.deleted) : null;
  return m || (R.selectedMeeting ? R.selectedMeeting() : null);
}
R.recordsMeeting = recordsMeeting;
function renderRecords() {
  const m = recordsMeeting();
  const has = m && S.polls.some((p) => p.meetingId === m.id && !p.deleted);
  $("meeting-records").classList.toggle("hide", !has);
  $("records-meeting").textContent = m ? meetingLabel(m) : "";
}
// "Passed, 21.5 to 6 points, quorum 29 of 24."
export function resultLine(r) {
  return `${outcomeWords(r, "voter")}, ${fmt(r.weight.favour)} to ${fmt(r.weight.against)} points, quorum ${r.quorumCount} of ${r.quorumNeeded}`;
}
function ruleHint(rule, r) {
  if (r && r.kind === "choice") {
    return `Each pick adds the voter's points. ${(r.seats || 1) > 1 ? `The top ${r.seats} with points are elected.` : rule && rule.threshold === "majority" ? "The winner needs more than half of the points cast for options." : "The option with the most points wins."} Abstentions count only toward quorum.`;
  }
  const pass = rule && rule.threshold === "twoThirds"
    ? "Passes with at least two-thirds of the weighted votes for or against; abstentions count only toward quorum."
    : "Passes when weighted In favour beats weighted Against; abstentions count only toward quorum.";
  return pass;
}
const rosterReady = () => !R.rosterKnown || R.rosterKnown();
function paintResults(el, poll, votes, loaded) {
  // An empty tally scores as "No quorum: cannot pass". Shown before the
  // ballots arrive that is a wrong result on a shared screen, so hold off.
  // The eye shows for a draft or open motion: the count can be hidden before it opens.
  const eye = poll.status === "closed" ? ""
    : iconBtn(hideLive ? "eye-off" : "eye", HIDE_WORDS, `id="hide-live" aria-pressed="${hideLive}"`, "ed-btn-plain eye-toggle");
  const top = `<div class="result-head">${statusPill(poll.status)}${eye}</div><h2 class="motion-text">${escapeHtml(poll.text)}</h2>`;
  // A draft has no count yet: no verdict, just the way to open it.
  if (poll.status === "draft") {
    // As on its Motions row (voting-22): a passed amendment goes into the wording first.
    const amended = passedAmendments(S.polls, poll.id).length
      ? `<p class="ed-hint">An amendment to this motion passed. Edit this motion's wording (Motions tab) to include it before opening.</p>` : "";
    el.innerHTML = `${top}<p class="ed-hint">Not open yet.</p>${amended}
      <div class="row"><button type="button" class="ed-btn ed-btn-filled" id="r-open" ${R.canOpenClose() ? "" : "disabled"}>Open voting</button></div>`;
    $("r-open").addEventListener("click", () => R.openFlow(poll.id));
    if ($("hide-live")) $("hide-live").addEventListener("click", toggleHideLive);
    return;
  }
  const saved = poll.status === "closed" && poll.result ? poll.result : null;
  // The same until the list of who votes has arrived (voting-22): the built-in
  // list would count with the wrong categories.
  if (!saved && (!loaded || !rosterReady())) {
    el.innerHTML = `${top}<p class="ed-hint">Counting votes…</p>`;
    if ($("hide-live")) $("hide-live").addEventListener("click", toggleHideLive);
    return;
  }
  if (poll.status === "open" && hideLive) {
    el.innerHTML = `${top}<p class="ed-hint">The live count is hidden on this screen. Tap the eye to show it.</p>
      <div class="row"><button type="button" class="ed-btn ed-btn-filled" id="r-close" ${R.canOpenClose() && !(poll._pending || poll.openedAt === null) ? "" : "disabled"}>Close voting</button></div>`;
    $("r-close").addEventListener("click", () => R.closeFlow(poll.id));
    $("hide-live").addEventListener("click", toggleHideLive);
    return;
  }
  const r = saved || resultOf(poll, votes);
  const quorum = r.quorumNeeded;
  const quorumMet = r.quorumCount >= quorum;
  const need = quorum - r.quorumCount;
  const ready = R.canOpenClose();
  const pendingOpen = poll.status === "open" && (poll._pending || poll.openedAt === null);
  let savedLine = "";
  if (saved) {
    savedLine = `<p class="saved-line has-info">${icon("lock", 18)}<span>Result saved at ${escapeHtml(clockTime(saved.savedAt))}.</span>${infoButton("A saved result can't be changed. If it was closed by mistake, use Re-open. To vote again from the start, use Re-vote.", "the saved result")}</p>`;
    if (saved.quorumNote) savedLine += `<p class="notice">${icon("warn", 20)}<span>Quorum may have been counted too low when this closed (a write-in given a vote may have been left out). Shown as recorded.</span></p>`;
  } else if (poll.status === "closed") {
    savedLine = S.saving.has(poll.id)
      ? `<p class="saved-line">${icon("clock", 18)}<span>Saving the result...</span></p>`
      : `<div class="saved-line warn">${icon("alert", 18)}<span>Result not saved yet.</span><button type="button" class="ed-btn ed-btn-tinted btn-sm" id="r-save" ${ready ? "" : "disabled"}>Save result now</button></div>`;
  }
  const replacedBy = poll.supersededBy ? S.polls.find((x) => x.id === poll.supersededBy) : null;
  let links = "";
  if (poll.supersededBy) links += `<p class="saved-line">${icon("alert", 18)}<span><span class="ed-pill ed-pill-quiet">Replaced by a re-vote</span> ${replacedBy ? `The re-vote is "${escapeHtml(replacedBy.text.slice(0, 80))}" (${escapeHtml(STATUS_WORD[replacedBy.status] || replacedBy.status)}).` : "The re-vote was deleted."}</span></p>`;
  if (poll.revoteOf) links += `<p class="ed-hint"><span class="ed-pill ed-pill-info">Re-vote</span> ${S.polls.some((x) => x.id === poll.revoteOf) ? "Re-vote of an earlier motion." : "Re-vote of a motion that was later deleted."} Reason: ${escapeHtml(poll.revoteReason || "")}</p>`;
  const prior = (poll.priorResults || []);
  const priorLine = prior.length ? `<p class="ed-hint">Re-opened ${prior.length === 1 ? "once" : prior.length + " times"}. Earlier count: ${escapeHtml(outcomeWords(prior[prior.length - 1], "voter"))} (${fmt(prior[prior.length - 1].weight.favour)} to ${fmt(prior[prior.length - 1].weight.against)} points).</p>` : "";
  let actions;
  if (poll.status === "open") {
    actions = `<button type="button" class="ed-btn ed-btn-filled" id="r-close" ${ready && !pendingOpen ? "" : "disabled"}>Close voting</button>`;
  } else if (poll.status === "draft") {
    actions = `<button type="button" class="ed-btn ed-btn-filled" id="r-open" ${ready ? "" : "disabled"}>Open voting</button>`;
  } else if (poll.supersededBy) {
    actions = `<p class="ed-hint">Re-open the re-vote instead.</p>`;
  } else {
    actions = `<button type="button" class="ed-btn ed-btn-tinted" id="r-open" aria-expanded="${S.reopenFor === poll.id}" aria-controls="reopen-form" ${ready ? "" : "disabled"}>Re-open voting</button>`
      + (saved ? `<button type="button" class="ed-btn ed-btn-tinted" id="r-revote" aria-expanded="${S.revoteFor === poll.id}" aria-controls="revote-form" ${ready ? "" : "disabled"}>Re-vote</button>` : "")
      + (saved && saved.outcome === "noMajority" ? `<button type="button" class="ed-btn ed-btn-tinted" id="r-runoff" ${ready ? "" : "disabled"}>Run-off with the top two</button>` : "");
  }
  if (S.revoteReady && S.revoteReady === poll.supersededBy && replacedBy && replacedBy.status === "draft") {
    actions += `<button type="button" class="ed-btn ed-btn-filled" id="revote-open" ${ready ? "" : "disabled"}>Open the re-vote now</button>`;
  }
  const form = poll.status === "closed" && S.reopenFor === poll.id ? `
    <form class="card-inset stack-sm" id="reopen-form">
      <p><strong>Re-open this motion?</strong> Ballots already cast stay and people can vote or change their vote again. The earlier totals are kept as the earlier count.</p>
      <label class="ed-label" for="reopen-reason">Reason
        <textarea class="ed-field" id="reopen-reason" rows="2" maxlength="1000" aria-required="true"></textarea>
      </label>
      <p class="ed-hint">Kept with the record for at least 7 years. Do not include health or other private details.</p>
      ${!saved ? `<p class="ed-hint" id="reopen-first">The result is saved first, so the earlier count is never lost.</p>` : ""}
      <div class="row"><button type="submit" class="ed-btn ed-btn-filled btn-sm" id="reopen-go">Re-open</button>
        <button type="button" class="ed-btn ed-btn-plain btn-sm" id="reopen-cancel">Cancel</button></div>
    </form>` : "";
  const revoteForm = poll.status === "closed" && saved && !poll.supersededBy && S.revoteFor === poll.id ? `
    <form class="card-inset stack-sm" id="revote-form">
      <p><strong>Start a clean re-vote?</strong> The original result stays on record, marked "Replaced by a re-vote". Everyone votes again from the start.</p>
      <label class="ed-label" for="revote-reason">Reason (voters see this)
        <textarea class="ed-field" id="revote-reason" rows="2" maxlength="1000" aria-required="true"></textarea>
      </label>
      <p class="ed-hint">Kept with the record for at least 7 years. Do not include health or other private details.</p>
      <div class="row"><button type="submit" class="ed-btn ed-btn-filled btn-sm" id="revote-go">Start the re-vote</button>
        <button type="button" class="ed-btn ed-btn-plain btn-sm" id="revote-cancel">Cancel</button></div>
    </form>` : "";
  const history = poll.status !== "draft" ? `<details class="about" id="motion-history"><summary>History</summary><ul class="plain-list" id="motion-history-list"></ul></details>` : "";
  el.innerHTML = `${top}
    ${verdictHTML(outcomeKind(r), escapeHtml(outcomeWords(r, "console")))}
    ${r.kind === "choice" ? choiceBars(r) : bars(r)}
    <div class="quorum ${quorumMet ? "met" : "short"}">
      <div class="spread"><span class="q-label">Quorum${poll.status === "closed" ? `${icon("lock", 16)}<span class="ed-muted">frozen at close</span>` : ""}</span>
        <span class="q-state">${icon(quorumMet ? "check" : "alert", 18)}${r.quorumCount} of ${quorum} ${quorumMet ? "met" : "not met"}</span></div>
      <div class="bar" aria-hidden="true"><span class="${quorumMet ? "favour" : "short"}" style="width:${quorum > 0 ? Math.min(100, (r.quorumCount / quorum) * 100) : 0}%"></span></div>
      ${!quorumMet && poll.status === "open" ? `<p class="ed-hint">${need} more eligible ${need === 1 ? "voter is" : "voters are"} needed before this motion can be decided.</p>` : ""}
    </div>
    <p class="ed-hint foot-line">${[`${r.totalVotes} ${r.totalVotes === 1 ? "ballot" : "ballots"}`, r.writeIns > 0 ? `${r.writeIns} write-in${r.writeIns === 1 ? "" : "s"}` : "", r.flags > 0 ? `${r.flags} flagged` : ""].filter(Boolean).join(" · ")}${infoButton(ruleHint(r.rule, r), "the pass rule")}</p>
    ${savedLine}${links}${priorLine}
    <div class="row">${actions}</div>${form}${revoteForm}${history}`;
  const c = $("r-close"), o = $("r-open"), sv = $("r-save");
  if ($("hide-live")) $("hide-live").addEventListener("click", toggleHideLive);
  if (c) c.addEventListener("click", () => R.closeFlow(poll.id));
  if (sv) sv.addEventListener("click", () => { R.saveFlow(poll.id).then(() => R.fixBoard()); });
  const rv = $("r-revote");
  if (rv) rv.addEventListener("click", () => {
    S.revoteFor = S.revoteFor === poll.id ? null : poll.id; S.reopenFor = null;
    renderResults();
    if ($("revote-reason")) $("revote-reason").focus();
  });
  const rr = $("r-runoff");
  if (rr) rr.addEventListener("click", async () => {
    const top = saved.options.slice(0, 2).map((o) => o.label).join(" and ");
    if (!confirm(`Start a run-off between ${top}? It is a new question, linked to this one; this result stays on record, marked "Replaced by a re-vote".`)) return;
    rr.disabled = true;
    const id = await R.runoffFlow(poll.id, "Run-off: no option had more than half of the points.");
    if (!id) rr.disabled = false;
    renderResults();
  });
  const ro = $("revote-open");
  if (ro) ro.addEventListener("click", async () => {
    const id = S.revoteReady;
    S.revoteReady = null;
    S.selectedPollId = id;
    await R.openFlow(id);
    renderResults(); renderVoters();
  });
  const rf = $("revote-form");
  if (rf) {
    $("revote-cancel").addEventListener("click", () => { S.revoteFor = null; renderResults(); });
    rf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const reason = $("revote-reason").value.trim();
      if (reason.length < 3) { toast("Type the reason first."); $("revote-reason").focus(); return; }
      $("revote-go").disabled = true;
      const id = await R.revoteFlow(poll.id, reason);
      if (id) S.revoteFor = null;
      else if ($("revote-go")) $("revote-go").disabled = false;
      renderResults();
    });
  }
  const hist = $("motion-history");
  if (hist) hist.addEventListener("toggle", () => { if (hist.open) loadMotionHistory(poll.id); });
  if (o) o.addEventListener("click", () => {
    if (poll.status === "draft") { R.openFlow(poll.id); return; }
    S.reopenFor = S.reopenFor === poll.id ? null : poll.id; S.revoteFor = null;
    renderResults();
    if ($("reopen-reason")) $("reopen-reason").focus();
  });
  const f = $("reopen-form");
  if (f) {
    $("reopen-cancel").addEventListener("click", () => { S.reopenFor = null; renderResults(); });
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const reason = $("reopen-reason").value.trim();
      if (reason.length < 3) { toast("Type the reason first."); $("reopen-reason").focus(); return; }
      $("reopen-go").disabled = true;
      if ($("reopen-first")) $("reopen-first").textContent = "Saving the result first...";
      const ok = await R.reopenFlow(poll.id, reason);
      if (!ok && $("reopen-go")) $("reopen-go").disabled = false;
    });
  }
}

// The catch-up card: old results saved this session, failures, and motions
// the write-in quorum check flagged (from the saved results themselves).
function renderCatchUp() {
  const el = $("catchup-card");
  const flagged = S.polls.filter((p) => p.result && p.result.quorumNote);
  const c = S.catchup;
  let html = "";
  if (flagged.length) {
    html += `<h2>Please check</h2>
      <p>${flagged.length} earlier motion${flagged.length === 1 ? "" : "s"} may have counted quorum too low, and the quorum outcome could have been different.</p>
      <ul class="plain-list">${flagged.map((p) => `<li>${escapeHtml(p.text)} <span class="ed-muted">(${escapeHtml(resultLine(p.result))})</span></li>`).join("")}</ul>
      <div class="row">${infoButton("Each is shown as recorded. For each one, keep it as recorded, or hold a re-vote at the next meeting.", "what to do")}</div>`;
  }
  // Only something to act on: a save that failed (never a "nothing changed" note).
  if (c && c.text && c.kind !== "ok") {
    html += `<p class="notice">${icon("warn", 20)}<span>${escapeHtml(c.text)}</span></p>`;
    html += `<div><button type="button" class="ed-btn ed-btn-tinted btn-sm" id="catchup-retry">Try again</button></div>`;
  }
  el.innerHTML = html;
  el.classList.toggle("hide", !html);
  const b = $("catchup-retry"); if (b) b.addEventListener("click", () => R.retryCatchUp());
}

// ---- change history (on demand: one read of the latest 50 entries) ----------
const ACTION_WORDS = {
  open: "Opened", close: "Closed", "catch-up": "Saved earlier results", reopen: "Re-opened",
  revote: "Re-vote started", runoff: "Run-off started", archive: "Archived", unarchive: "Unarchived",
  trash: "Moved to Trash", restore: "Restored", purge: "Deleted permanently", move: "Moved",
  settings: "Settings changed", roster: "Physician list changed", "roster-bulk": "Physician list updated by paste",
  writein: "Write-in reviewed", meeting: "Meeting changed", attendance: "Attendance changed",
  "history-purge": "Old history deleted", "remove-vote": "Vote removed",
};
R.logAction = (a) => ACTION_WORDS[a] || a;
// Every line carries the year: the history is kept for years (voting-22).
export function logLine(e) {
  const ms = tsMillis(e.at);
  const when = ms === null ? "" : new Date(ms).toLocaleString([], { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  let s = `${when}. ${ACTION_WORDS[e.action] || e.action}${e.by ? ` by ${e.by}` : ""}.`;
  if (e.text) s += ` ${e.text}`;
  if (e.reason && e.action !== "catch-up") s += ` Reason: ${e.reason}`;
  if (e.before && e.before.outcome) s += ` Earlier count: ${resultLine(e.before)}.`;
  return s;
}
// This motion's change history: one read of its entries, on demand, kept.
const motionLog = new Map();
async function loadMotionHistory(id) {
  const box = $("motion-history-list");
  if (!box) return;
  const show = (list) => {
    box.innerHTML = list.length ? list.map((e) => `<li>${escapeHtml(logLine(e))}</li>`).join("") : `<li class="ed-muted">No changes recorded for this motion.</li>`;
  };
  if (motionLog.has(id)) { show(motionLog.get(id)); return; }
  box.innerHTML = `<li class="ed-muted">Loading...</li>`;
  try {
    const list = await getLogFor(id);
    motionLog.set(id, list);
    setTimeout(() => motionLog.delete(id), 30000);   // read again later, not on every redraw
    if ($("motion-history-list")) show(list);
  } catch (e) {
    const why = classify(e) === "refused" && (await rulesNeedUpdate()) ? DB_UPDATE_MSG : "Could not load the history. Check your connection and try again.";
    if ($("motion-history-list")) $("motion-history-list").innerHTML = `<li class="ed-muted">${escapeHtml(why)}</li>`;
  }
}

// One stacked bar plus a legend with the weighted points and head counts.
function bars(t) {   // t: a result (weight and count per choice)
  const row = (key, label) => `<li><i class="sw ${key}"></i><span class="lbl">${label}</span>
      <span class="num"><strong>${fmt(t.weight[key])} pts</strong> · ${t.count[key]} ${t.count[key] === 1 ? "vote" : "votes"}</span></li>`;
  return `${stackedBar(t.weight)}<ul class="tally">${row("favour", "In favour")}${row("against", "Against")}${row("abstain", "Abstain")}</ul>`;
}

// ----------------------------------------------------------------- voters
// "Who voted": the ballots of the motion picked at the top of the Results tab.
export function renderVoters() {
  const d = ensureDisplay(true);
  $("voters-card").classList.toggle("hide", !d);
  if (!d) {
    $("voters-table").innerHTML = "";
    $("voters-note").textContent = "";
    return;
  }
  if (d.poll.status === "draft" && !d.votes.length) { $("voters-card").classList.add("hide"); return; }
  if (!d.loaded || !rosterReady()) {
    $("voters-table").innerHTML = "";
    $("voters-note").textContent = "Loading ballots…";
    $("voters-note").classList.remove("hide");
    return;
  }
  paintVoters(d.poll, d.votes);
}
const receiptOpen = new Set();    // "motion/ballot" whose receipt code is shown
const removing = new Set();       // "motion/ballot" whose Remove is on its way (voting-21)

// ---- one phone, more than one name, across the meeting (voting-21) -----------
// The ballots of a meeting's motions and its check-ins, as sharedDevices
// entries. The open motion's ballots come from its listener; a closed motion's
// are read once and kept (closedCache: closed ballots never change). Drafts have
// none. `except`: the motion on screen, whose ballots the caller adds itself.
// Nothing here is read unless `load` is set (Who voted); the Meeting tab uses
// only what is already loaded.
function motionWhere(p, nums) {
  const n = (nums[p.id] && nums[p.id].number) || p.number;
  return n ? `motion ${n}` : "another motion";
}
function meetingDeviceEntries(meetingId, { except = null, load = false } = {}) {
  const out = [];
  if (!meetingId) return out;
  const nums = R.numbers ? R.numbers() : {};
  S.polls.filter((p) => p.meetingId === meetingId && p.id !== except && !p.deleted).forEach((p) => {
    let vs = null;
    if (S.activePoll && p.id === S.activePoll.id) vs = S.activeLoaded ? S.activeVotes : null;
    else if (p.id === displayId && displayLoaded) vs = displayVotes;
    else if (p.status === "closed") {
      const key = cacheKey(p);
      if (closedCache.has(key)) vs = closedCache.get(key);
      else if (load && !closedLoading.has(key)) {
        closedLoading.add(key);
        getVotesFor(p.id).then((got) => {
          closedCache.set(key, got); R.collectWriteins(got); R.voters();
          if (R.attendanceCard) R.attendanceCard();
        }).catch((e) => console.warn("shared-phone check", e && e.code))
          .finally(() => closedLoading.delete(key));
      }
    }
    const where = motionWhere(p, nums);
    (vs || []).forEach((v) => out.push({ slug: v.slug, name: v.name, sessionIds: v.sessionIds, where }));
  });
  const att = R.attendanceFor ? R.attendanceFor(meetingId) : null;
  (att ? att.list : []).forEach((a) => {
    if (a.sessionId) out.push({ slug: a.slug, name: a.name, sessionIds: [a.sessionId], where: "check-in" });
  });
  return out;
}
R.meetingDeviceEntries = meetingDeviceEntries;

function paintVoters(poll, votes) {
  // One phone (device id) used under MORE THAN ONE name: on this motion, on
  // another motion of the same meeting, or to check in (voting-21; it was this
  // motion only).
  const here = votes.map((v) => ({ slug: v.slug, name: v.name, sessionIds: v.sessionIds, where: "this motion" }));
  const shared = sharedDevices(here.concat(meetingDeviceEntries(poll.meetingId, { except: poll.id, load: true })));
  const sharedDevice = new Set(votes.filter((v) => shared.has(v.slug)).map((v) => v.slug));
  const reviewCount = votes.filter((v) => v.flagged || sharedDevice.has(v.slug)).length;

  // Only what needs a look (the ballot count is on the result card); the flags are explained behind the (i).
  const writeIns = votes.filter((v) => v.isWriteIn).length;
  $("voters-note").textContent = [reviewCount ? `${reviewCount} to review` : "",
    writeIns ? `${writeIns} write-in${writeIns === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ");
  $("voters-note").classList.toggle("hide", !$("voters-note").textContent);
  const frozen = poll.status === "closed";
  // Who checked in remotely to this motion's meeting.
  const att = poll.meetingId && R.attendanceFor ? R.attendanceFor(poll.meetingId) : null;
  const remote = new Set(att ? att.list.filter((a) => a.mode === "remote").map((a) => a.slug) : []);
  const sorted = [...votes].sort((a, b) => a.name.localeCompare(b.name));
  // Submissions only when someone is flagged; the weight is what the category says.
  const anyFlag = sorted.some((v) => v.flagged || sharedDevice.has(v.slug));
  // A vote left open past its meeting (voting-22): when each ballot last
  // changed (the server's time), so a late vote can be found and removed
  // before Close.
  const late = !!voteLeftOpenAt(poll);
  const rows = sorted.map((v, i) => {
    const g = v.isWriteIn ? "Write-in" : groupLabel(groupForVote(v, poll));
    const same = sharedDevice.has(v.slug) ? sharedDeviceWords(shared.get(v.slug)) : "";
    // The receipt code a phone showed: the vote's hover text, and a tap on the vote shows it (iPad).
    const receipt = ballotReceipt(poll.id, v);
    const open = receiptOpen.has(`${poll.id}/${v.id}`);
    return `<tr class="${v.flagged || same ? "flagged" : ""}">
      <td class="who">${escapeHtml(v.name)}${v.flagged ? ' <span class="ed-pill ed-pill-warn">Needs review</span>' : ""}${same ? ` <span class="ed-pill ed-pill-warn same-phone">Same phone as ${escapeHtml(same)}</span>` : ""}${v.isWriteIn ? ' <span class="ed-pill ed-pill-info">New</span>' : ""}${remote.has(v.slug) ? ' <span class="ed-pill ed-pill-quiet">Remote</span>' : ""}</td>
      <td class="cat">${g}</td>
      <td class="choice" title="Receipt code: ${escapeHtml(receipt)}"><button type="button" class="vote-btn" id="vr-${escapeHtml(v.id)}" data-receipt="${escapeHtml(v.id)}" aria-expanded="${open}" aria-controls="rc-${i}">${escapeHtml(voteWords(v, poll))}<span class="sr">, receipt code</span></button><span class="receipt-inline${open ? "" : " hide"}" id="rc-${i}">Receipt <code>${escapeHtml(receipt)}</code></span></td>
      ${anyFlag ? `<td class="num subs">${(v.flagged || same) ? escapeHtml(v.submissionCount || 1) : ""}</td>` : ""}
      ${late ? `<td class="when">${escapeHtml(dayTime(v.lastAt))}</td>` : ""}
      ${frozen ? "" : `<td class="act">${removing.has(`${poll.id}/${v.id}`) ? '<span class="ed-muted removing" role="status">Removing…</span> ' : ""}${iconBtn("x", `Remove ${v.name}'s vote`, `id="rm-${escapeHtml(v.id)}" data-del="${escapeHtml(v.id)}"${removing.has(`${poll.id}/${v.id}`) ? " disabled" : ""}`, "btn-quiet", "Remove this vote")}</td>`}
    </tr>`;
  }).join("");
  const cols = 3 + (anyFlag ? 1 : 0) + (late ? 1 : 0) + (frozen ? 0 : 1);
  redrawKeeping($("voters-table"), () => { $("voters-table").innerHTML =
    `<thead><tr><th>Name</th><th>Category${frozen ? `${icon("lock", 14)}<span class="sr">, frozen</span>` : ""}</th><th>Vote</th>${anyFlag ? `<th class="num">Submissions</th>` : ""}${late ? "<th>Last change</th>" : ""}${frozen ? "" : `<th><span class="sr">Remove</span></th>`}</tr></thead><tbody>${rows || `<tr><td colspan="${cols}" class="ed-muted">No votes yet.</td></tr>`}</tbody>`; });
  $("voters-table").querySelectorAll("button[data-receipt]").forEach((b) => b.addEventListener("click", () => {
    const key = `${poll.id}/${b.dataset.receipt}`;
    const open = !receiptOpen.has(key);
    if (open) receiptOpen.add(key); else receiptOpen.delete(key);
    b.setAttribute("aria-expanded", String(open));
    $(b.getAttribute("aria-controls")).classList.toggle("hide", !open);
  }));
  $("voters-table").querySelectorAll("button[data-del]").forEach((b) =>
    b.addEventListener("click", () => {
      // The ballot of the row clicked, as it is now: the question names the
      // person and their vote (voting-22), so a click that landed on another
      // row is seen before anything is removed.
      const now = S.activePoll && S.activePoll.id === poll.id ? S.activeVotes : poll.id === displayId ? displayVotes : votes;
      const v = now.find((x) => x.id === b.dataset.del) || votes.find((x) => x.id === b.dataset.del);
      const name = v && v.name;
      if (!confirm(name ? `Remove ${name}'s vote (${voteWords(v, poll)})? This changes the result for this motion. ${name}'s phone will ask them to vote again.`
        : "Remove this vote? This changes the result for this motion.")) return;
      // The X stays off and the row says "Removing…" until the answer (voting-21),
      // shown on the row itself: the other rows stay where they are.
      const key = `${poll.id}/${b.dataset.del}`;
      if (removing.has(key)) return;
      removing.add(key);
      if (b.isConnected) {
        b.disabled = true;
        b.insertAdjacentHTML("beforebegin", '<span class="ed-muted removing" role="status">Removing…</span> ');
      } else renderVoters();
      clearVote(poll.id, b.dataset.del, v && v.name)
        .catch((e) => R.actionFailed(e, "Not allowed: ballots of a closed motion are locked."))
        .finally(() => { removing.delete(key); R.voters(); });
    }));
}

function exportCsv() {
  const d = ensureDisplay(true);
  if (!d) { toast("No motion selected."); return; }
  // Exporting before the ballots land would write a confident, empty, wrong
  // result to a file someone then circulates.
  if (!d.loaded || !rosterReady()) { toast("Still loading ballots. Try again in a moment."); return; }
  const poll = d.poll, list = d.votes || [];
  const t = poll.status === "closed" && poll.result ? poll.result : resultOf(poll, list);
  const header = ["Name", "Category", "Weight", "Vote", "Submissions", "Flagged", "WriteIn", "Receipt"];
  const lines = [header.join(",")];
  [...list].sort((a, b) => a.name.localeCompare(b.name)).forEach((v) => {
    lines.push([
      csv(v.name), v.isWriteIn ? "write-in" : groupLabel(groupForVote(v, poll)), weightForVote(v, poll),
      csv(v.choice === "pick" ? voteWords(v, poll) : v.choice), v.submissionCount || 1, v.flagged ? "YES" : "", v.isWriteIn ? "YES" : "", ballotReceipt(poll.id, v),
    ].join(","));
  });
  lines.push("");
  lines.push(csv("MOTION:") + "," + csv(poll.text));
  if (t.kind === "choice") (t.options || []).forEach((o) => lines.push(`${csv(o.label)} (pts),${o.weight}`));
  else {
    lines.push(`In favour (pts),${t.weight.favour}`);
    lines.push(`Against (pts),${t.weight.against}`);
  }
  lines.push(`Abstain (pts),${t.weight.abstain}`);
  lines.push(`Quorum,${t.quorumCount} of ${t.quorumNeeded}`);
  const words = outcomeWords(t, "console").toUpperCase().replace("NO QUORUM: CANNOT PASS", "NO QUORUM");
  lines.push(`Result,${t.kind === "choice" ? csv(words) : words}`);
  download(new Blob([lines.join("\n")], { type: "text/csv" }), "motion-result.csv");
}

R.results = renderResults;
R.voters = renderVoters;
