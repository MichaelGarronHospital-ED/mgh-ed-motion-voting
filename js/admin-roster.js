// Admin console: the Physicians tab (one line of counts, categories, add,
// remove, restore, write-ins to review, and updating the list by pasting).
import { ROSTER_BY_SLUG } from "./roster.js?v=voting-23";
import {
  setPersonGroup, resolvedRoster, effectiveGroup, addPhysician, removePhysician, restorePhysician,
  removedRoster, rosterPerson, isRemoved, rosterWriteins, dismissWritein, applyRosterChanges, currentRule,
  liveEligible, quorumNeededFor, weightIn, parseRoster, sameAsListed, likelyPeople, findPersonTyped, tidyPersonName,
  ruleFor, listedPeople, addWritein, undoDismiss, writeinsToReview, dismissedWriteins, localDate, gateMissing,
} from "./db.js?v=voting-23";
import { escapeHtml, fmt, csv, toast } from "./util.js?v=voting-23";
import { $, S, R, catLabel, download, namedFileToast, infoButtonHtml, iconBtn, hold, held, niceDate } from "./admin-state.js?v=voting-23";

let rosterFilter = "";
const knownWriteins = Object.create(null);   // slug -> name, from ballots seen this session (also kept in config/roster.writeins); own keys only (voting-23)

export function wireRoster() {
  $("roster-filter").addEventListener("input", (e) => { rosterFilter = e.target.value; renderRosterTab(); });
  $("export-roster").addEventListener("click", exportRoster);
  $("paste-preview").addEventListener("click", () => { pasteSame = {}; preview(); });
  // An edit after Preview takes the preview away (voting-23, G74): Apply only
  // ever saves what is on screen.
  $("paste-text").addEventListener("input", () => {
    if (!pasteDiff && !$("paste-result").innerHTML.trim()) return;
    pasteDiff = null; pasteShown = null;
    $("paste-result").innerHTML = `<p class="ed-hint">The list was edited. Press Preview again to see the changes.</p>`;
  });
  // "Add physician" and "Paste a list" each open their own section under the toolbar.
  const fold = (btn, box, focus) => (open) => {
    $(btn).setAttribute("aria-expanded", String(open));
    $(box).classList.toggle("hide", !open);
    if (open) $(focus).focus();
  };
  const add = fold("add-toggle", "add-form", "add-name"), paste = fold("paste-toggle", "paste-box", "paste-text");
  $("add-toggle").addEventListener("click", () => { const o = $("add-form").classList.contains("hide"); add(o); if (o) paste(false); });
  $("paste-toggle").addEventListener("click", () => { const o = $("paste-box").classList.contains("hide"); paste(o); if (o) add(false); });
  $("add-cancel").addEventListener("click", () => add(false));
  $("paste-cancel").addEventListener("click", () => paste(false));
  wireAddPhysician();
}

export function collectWriteins(votes) {
  let changed = false;
  votes.forEach((v) => { if (v.isWriteIn && !Object.prototype.hasOwnProperty.call(knownWriteins, v.slug)) { knownWriteins[v.slug] = v.name; changed = true; } });
  // Through R: it waits while the mouse aims at a row of this tab (voting-22).
  if (changed) R.roster();
}
const pts = (w) => (w === 1 ? "1 point" : `${fmt(w)} point${w === 1 ? "" : "s"}`);
export function renderRosterTab() {
  const rule = currentRule();
  const eligible = liveEligible(rule);
  const quorum = quorumNeededFor(eligible, rule.quorumPercent);
  // Everyone who counts as listed, write-ins given a category before
  // voting-23 included (db.js listedPeople, voting-23, G26).
  const listed = listedPeople();
  // What the categories mean, and the totals, sit behind the (i) by the counts.
  const info = $("roster-info");
  if (!info.contains(document.activeElement)) {
    info.innerHTML = infoButtonHtml(`<span id="roster-summary">${listed.length} listed physicians, ${eligible} currently eligible. Quorum = ${quorum} (${rule.quorumPercent}% of eligible).</span>
      <ul class="keylist" id="keylist">
        <li><strong>Full vote</strong> (Group 1, ${pts(rule.weights["1"])}): active staff, 8 or more shifts a month</li>
        <li><strong>Half vote</strong> (Group 2, ${pts(rule.weights["2"])}): active under 8 shifts, provisional active, active secondary site</li>
        <li><strong>No vote</strong> (Courtesy, ${fmt(rule.weights.courtesy)}): ${rule.weights.courtesy > 0 ? "counted" : "recorded but not counted"}</li></ul>`, "the categories");
  }
  // Write-ins still to review, at 0 points ("New"): status "new" in
  // config/roster.writeins, or seen on this session's ballots and not stored
  // yet. One marked Not a physician, added, or matched with Same person is
  // never a row of its own (voting-23, G26: a tap gave a dismissed name full points).
  const wi = rosterWriteins();
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const onList = new Set(listed.map((p) => p.slug));
  const fresh = Object.create(null);
  Object.keys(wi).forEach((slug) => { if (wi[slug] && wi[slug].status === "new") fresh[slug] = wi[slug].name; });
  Object.keys(knownWriteins).forEach((slug) => { if (!own(wi, slug)) fresh[slug] = knownWriteins[slug]; });
  const writeins = Object.keys(fresh)
    .filter((slug) => !onList.has(slug) && !ROSTER_BY_SLUG[slug] && !rosterPerson(slug) && !isRemoved(slug))
    .map((slug) => { const g = effectiveGroup(slug); return { name: fresh[slug], slug, group: g, weight: weightIn(rule, g), isWriteIn: true, fresh: true }; });
  const roster = listed.map((p) => ({ ...p, weight: weightIn(rule, p.group), isWriteIn: !!p.writeIn })).concat(writeins);
  const g1 = roster.filter((p) => p.group === "1").length;
  const g2 = roster.filter((p) => p.group === "2").length;
  const cy = roster.filter((p) => p.group === "courtesy").length;
  $("roster-counts").innerHTML =
    [["Full", g1], ["Half", g2], ["No vote", cy], ["Quorum", quorum]].map(([l, n]) => `<span class="nw">${l} <strong>${n}</strong></span>`).join(" · ");

  const f = rosterFilter.trim().toLowerCase();
  const list = roster.filter((p) => String(p.name).toLowerCase().includes(f)).sort((a, b) => String(a.name).localeCompare(String(b.name)));
  const rows = list.map((p) => {
    // The category picker is a segmented control: one track, the current one raised.
    // A new write-in's tap adds them (addWritein, voting-23); data-wi marks it.
    const btn = (g, l) => `<button type="button" data-setgrp="${g}" data-slug="${escapeHtml(p.slug)}" data-name="${escapeHtml(p.name)}"${p.fresh ? ' data-wi="1"' : ""} aria-pressed="${p.group === g}">${l}</button>`;
    const pill = p.fresh ? ' <span class="ed-pill ed-pill-info">New</span>' : p.isWriteIn ? ' <span class="ed-pill ed-pill-quiet">Write-in</span>' : "";
    return `<tr>
      <td class="who">${escapeHtml(p.name)}${pill}</td>
      <td class="seg"><div class="ed-seg cat-seg" role="group" aria-label="Category for ${escapeHtml(p.name)}">${btn("1", "Full")}${btn("2", "Half")}${btn("courtesy", "No vote")}</div></td>
      <td class="act">${p.fresh ? "" : iconBtn("x", `Remove ${p.name} from the list`, `data-remove="${escapeHtml(p.slug)}" data-name="${escapeHtml(p.name)}"`, "btn-quiet", "Remove from the list")}</td>
    </tr>`;
  }).join("");
  $("roster-table").innerHTML =
    `<thead><tr><th>Name</th><th>Category</th><th><span class="sr">Remove</span></th></tr></thead><tbody>${rows || `<tr><td colspan="3" class="ed-muted">No match.</td></tr>`}</tbody>`;
  // One tap saves: the row shows it at once and the toast names the person
  // (voting-22), so a tap that landed on another row is seen. While a motion
  // is open it asks first, as Remove does (voting-23): the change applies to
  // the open vote's points and quorum, and is frozen with them at close.
  $("roster-table").querySelectorAll("button[data-setgrp]").forEach((b) =>
    b.addEventListener("click", async () => {
      const q = categoryQuestion(b.dataset.slug, b.dataset.name, b.dataset.setgrp);
      if (q && !(await R.ask(q))) return;
      b.parentElement.querySelectorAll("button[data-setgrp]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      if (b.dataset.wi) { addFromTable(b.dataset.slug, b.dataset.setgrp); return; }
      const key = `roster:group:${b.dataset.slug}`;
      setPersonGroup(b.dataset.slug, b.dataset.setgrp).then(() => { R.actionDone(key); toast(`${b.dataset.name}: ${catLabel(b.dataset.setgrp)}.`); },
        (e) => { R.roster(); R.actionFailed(e, "Not allowed: the database refused this change.", key); });
    }));
  $("roster-table").querySelectorAll("button[data-remove]").forEach((b) =>
    b.addEventListener("click", async () => {
      const live = S.activePoll ? " If they have voted on the open motion, that vote stops counting." : "";
      if (!(await R.ask({ title: "Remove from the list?", yes: "Remove",
        text: `Remove ${b.dataset.name} from the list? They can no longer pick their name to vote; a phone using it will ask them to find their name again. Closed motions keep their results.${live} You can restore them below.` }))) return;
      removePhysician(b.dataset.remove).then(() => { R.actionDone(`roster:remove:${b.dataset.remove}`); toast(`${b.dataset.name} removed.`); }, () => toast("Could not save. Check your connection and try again."));
    }));
  renderRemoved();
  renderWriteins();
}

// A category tap on a new write-in's row (voting-23, G26): adds them to the
// list under the reviewed key, as Add as does, so they are on every list,
// leave the review card and can be removed. The name is the stored one.
async function addFromTable(slug, group) {
  const w = rosterWriteins()[slug];
  const name = (w && w.name) || knownWriteins[slug] || slug;
  try {
    let r = await addWritein(slug, name, group);
    if (r && r.alike) {
      if (!(await R.ask({ title: "Add a new person?", yes: "Add anyway",
        text: `${name} looks like ${r.alike.name}, already on the list (${catLabel(r.alike.group)}). Add a separate new person anyway? If it is the same person, use Same person in Write-ins to review instead.` }))) { R.roster(); return; }
      r = await addWritein(slug, name, group, { force: true });
    }
    if (r === "added") { R.actionDone(`roster:group:${slug}`); toast(`${name} added as ${catLabel(group)}.`); }
    else { R.roster(); toast(writeinRefusal(r, name)); }
  } catch (e) { R.roster(); R.actionFailed(e, "Not allowed: the database refused this change.", `roster:group:${slug}`); }
}
// What addWritein's refusals mean, in plain words.
function writeinRefusal(r, name) {
  return r === "exists" ? `${name} is already on the list. If this is them, use Same person.`
    : r === "removed" ? `${name} was taken off the list. Use Restore to put them back.`
    : r === "mismatch" ? "The name on this ballot does not match its record. Not added: check Who voted."
    : "Not added.";
}

// The question a category tap asks while a motion is open (voting-23), or
// null: no open motion, or the category it already has. Points are the open
// motion's own rule.
function categoryQuestion(slug, name, group) {
  const poll = S.activePoll;
  const from = effectiveGroup(slug);
  if (!poll || from === group) return null;
  const change = `Change ${name} from ${catLabel(from)} to ${catLabel(group)}?`;
  const ballot = S.activeVotes.some((v) => v.slug === slug);
  const rule = ruleFor(poll);
  const tail = ballot
    ? ` They have voted on the open motion: that vote will count as ${pts(weightIn(rule, group))} instead of ${fmt(weightIn(rule, from))}, and is kept that way when the motion closes.`
    : (weightIn(rule, from) > 0) !== (weightIn(rule, group) > 0) ? " This changes the open motion's quorum."
    : ` If they vote on the open motion, their vote counts as ${pts(weightIn(rule, group))}.`;
  return { title: `Change ${name}'s category?`, yes: "Change", text: change + tail };
}

// ---- write-ins to review (always visible: kept in config/roster.writeins) ------
const samePick = Object.create(null);   // write-in key -> the listed key picked in its "Same person as" menu
function renderWriteins() {
  const wi = rosterWriteins();
  const motion = (id) => { const p = S.polls.find((x) => x.id === id); return p ? p.text : "a motion since deleted"; };
  const cut = (t) => (t.length > 70 ? t.slice(0, 70) + "..." : t);
  // Status "new" only, and not on the list now (db.js writeinsToReview, voting-23, G26).
  const list = writeinsToReview();
  const tab = document.querySelector('.tab[data-tab="roster"]');
  // "Physicians" with a small round badge (read out as ", N write-ins to review").
  tab.textContent = "Physicians";
  if (list.length) {
    const words = `${list.length} write-in${list.length === 1 ? "" : "s"} to review`;
    const badge = document.createElement("span");
    badge.className = "tab-badge"; badge.setAttribute("aria-hidden", "true"); badge.title = words; badge.textContent = String(list.length);
    const sr = document.createElement("span");
    sr.className = "sr"; sr.textContent = ", " + words;
    tab.append(badge, sr);
  }
  renderDismissed();
  const card = $("writeins-card");
  card.classList.toggle("hide", !list.length);
  if (!list.length) { card.innerHTML = ""; return; }
  // One write-in at a time (voting-23): the first click takes its person off
  // the list and the next person's same button moves under the pointer, so
  // every button in the card is off until the change settles.
  const off = held("writein") ? " disabled" : "";
  // A listed person the write-in probably is (voting-23, G5): "Looks like
  // <Name>", first in the "Same person as" menu, and "Add as" asks first.
  const listed = resolvedRoster();
  const likely = (w) => likelyPeople(w.name, listed);
  card.innerHTML = `<div class="card-head"><h2>Write-ins to review</h2>${infoButtonHtml("People who typed their own name. Their votes count 0 points until they are added with a category, or matched to a listed physician with Same person.", "write-ins")}</div>
    <ul class="plain-list writein-list">${list.map((w) => {
      const s = escapeHtml(w.slug);
      // Why it is here again (voting-23, G26), else the motion it first voted on.
      const day = w.dismissedAt ? localDate(w.dismissedAt) : "";
      const note = w.removed ? "Taken off the list, voted at 0 points."
        : w.again === "dismissed" ? `Marked not a physician${day ? ` on ${niceDate(day)}` : ""}, voted again on ${cut(motion(w.lastPollId || ""))}.`
        : `first voted on: ${cut(motion(w.firstPollId || ""))}`;
      const dismiss = (label) => `<button type="button" class="ed-btn btn-quiet btn-sm" data-wi-dismiss="${s}"${off}>${label}</button>`;
      // A name that does not give its own key (a ballot written by hand):
      // never added, only Not a physician (F392).
      if (w.mismatch) {
        return `<li><div><strong>${escapeHtml(w.name)}</strong> <span class="ed-muted">${escapeHtml(note)}</span></div>
          <p class="notice">The name on this ballot does not match its record. Not added: check Who voted.</p>
          <div class="row">${dismiss("Not a physician")}</div></li>`;
      }
      const like = w.removed ? [] : likely(w);
      const rest = listed.filter((p) => !like.includes(p));
      const opt = (p) => `<option value="${escapeHtml(p.slug)}"${samePick[w.slug] === p.slug ? " selected" : ""}>${escapeHtml(p.name)}</option>`;
      const same = w.removed ? "" : `<span class="row"><select class="ed-field btn-sm" data-wi-same-pick="${s}" aria-label="Same person as, for ${escapeHtml(w.name)}"${off}>
           <option value="">Same person as...</option>${like.length
             ? `<optgroup label="Looks like">${like.map(opt).join("")}</optgroup><optgroup label="Everyone listed">${rest.map(opt).join("")}</optgroup>`
             : rest.map(opt).join("")}</select>
           <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-same="${s}"${off}>Same person</button></span>`;
      // Removed: Restore, or keep them off. A category that counts (given
      // before voting-23): no Not a physician; No vote or Remove takes it away.
      const actions = w.removed
        ? `<button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-restore="${s}"${off}>Restore ${escapeHtml(w.name)}</button>${dismiss("Keep off the list")}`
        : `<button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-add="1" data-slug="${s}"${off}>Add as Full</button>
           <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-add="2" data-slug="${s}"${off}>Add as Half</button>
           <button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-add="courtesy" data-slug="${s}"${off}>Add as No vote</button>${w.counts ? "" : dismiss("Not a physician")}`;
      const counts = w.counts ? `<p class="ed-hint">Counts as ${escapeHtml(catLabel(effectiveGroup(w.slug)))} already. To take that away, use No vote or Remove in the list.</p>` : "";
      return `<li><div><strong>${escapeHtml(w.name)}</strong> <span class="ed-muted">${escapeHtml(note)}</span>${like.length
          ? ` <span class="ed-pill ed-pill-info">Looks like ${escapeHtml(like[0].name)}</span>` : ""}</div>${counts}
        <div class="row">${actions}</div>${same ? `<div class="row">${same}</div>` : ""}</li>`;
    }).join("")}</ul>`;
  const nameOf = (slug) => (wi[slug] && wi[slug].name) || slug;
  const one = (fn) => () => hold("writein", fn, 800);
  // Return values are read before any toast (voting-23, G26).
  card.querySelectorAll("[data-wi-add]").forEach((b) => b.addEventListener("click", one(async () => {
    const slug = b.dataset.slug, n = nameOf(slug);
    try {
      let r = await addWritein(slug, n, b.dataset.wiAdd);
      if (r && r.alike) {
        if (!(await R.ask({ title: "Add a new person?", yes: "Add anyway",
          text: `${n} looks like ${r.alike.name}, already on the list (${catLabel(r.alike.group)}). Add a separate new person anyway? If it is the same person, use Same person instead.` }))) return;
        r = await addWritein(slug, n, b.dataset.wiAdd, { force: true });
      }
      if (r === "added") R.actionDone(`roster:group:${slug}`);
      toast(r === "added" ? `${n} added as ${catLabel(b.dataset.wiAdd)}.` : writeinRefusal(r, n));
    } catch (e) { R.actionFailed(e, "Not allowed: the database refused this change.", `roster:group:${slug}`); }
  })));
  // The name picked in a row's menu is kept through redraws of the card.
  card.querySelectorAll("select[data-wi-same-pick]").forEach((sel) => sel.addEventListener("change", () => {
    if (sel.value) samePick[sel.dataset.wiSamePick] = sel.value; else delete samePick[sel.dataset.wiSamePick];
  }));
  card.querySelectorAll("[data-wi-same]").forEach((b) => b.addEventListener("click", () => {
    const slug = b.dataset.wiSame, n = nameOf(slug);
    const to = samePick[slug] ? rosterPerson(samePick[slug]) : null;
    if (!to) {
      toast(`Choose who ${n} is in the Same person as menu first.`);
      const pick = card.querySelector(`select[data-wi-same-pick="${CSS.escape(slug)}"]`);
      if (pick) pick.focus();
      return;
    }
    one(async () => { if (!(await R.ask({ title: `${n} is ${to.name}?`, yes: "Same person",
      text: `Their vote on the open motion moves to ${to.name}. Closed motions keep their saved results.` }))) return;
    try {
      const r = await sameAsListed(slug, to.slug);
      R.actionDone(`roster:same:${slug}`);
      delete samePick[slug];
      const skipped = r && r.skipped && r.skipped.length;
      toast(skipped ? `${n} is now ${to.name}. ${to.name} had already voted on the open motion: that vote counts, and the one under ${n} stays at 0 points.`
        : `${n} is now ${to.name}.${r && r.moved && r.moved.length ? " Their vote on the open motion moved." : ""}`);
    } catch (e) { R.actionFailed(e, "Not allowed: the database refused this change.", `roster:same:${slug}`); }
    })();
  }));
  card.querySelectorAll("[data-wi-restore]").forEach((b) => b.addEventListener("click", one(() =>
    restorePhysician(b.dataset.wiRestore).then(() => { R.actionDone(`roster:restore:${b.dataset.wiRestore}`); toast(`${nameOf(b.dataset.wiRestore)} restored.`); },
      (e) => R.actionFailed(e, "Not allowed: the database refused this change.", `roster:restore:${b.dataset.wiRestore}`)))));
  card.querySelectorAll("[data-wi-dismiss]").forEach((b) => b.addEventListener("click", one(async () => {
    const slug = b.dataset.wiDismiss, n = nameOf(slug), gone = isRemoved(slug);
    try {
      const r = await dismissWritein(slug);
      if (r === "dismissed") R.actionDone(`roster:dismiss:${slug}`);
      toast(r === "has-category" ? `${n} has a category, so their votes count. To take it away, use No vote or Remove in the list.`
        : gone ? `${n} stays off the list. Their votes stay at 0 points.`
        : "Marked as not a physician. Their votes stay at 0 points. Their phone will ask them to check their name.");
    } catch (e) { R.actionFailed(e, "Not allowed: the database refused this change.", `roster:dismiss:${slug}`); }
  })));
}

// Write-ins marked Not a physician (or kept off the list), folded, each with
// Undo, which puts them back under Write-ins to review (voting-23, G26).
let dismissedOpen = false;
function renderDismissed() {
  const card = $("dismissed-card");
  if (!card) return;   // a cached page of the previous release has no such card
  const gone = dismissedWriteins();
  card.classList.toggle("hide", !gone.length);
  if (!gone.length) { card.innerHTML = ""; return; }
  const off = held("writein") ? " disabled" : "";
  card.innerHTML = `<details class="about" id="dismissed-fold" ${dismissedOpen ? "open" : ""}><summary>Marked not a physician (${gone.length})</summary>
    <ul class="removed-list">${gone.map((w) => {
      const day = w.dismissedAt ? localDate(w.dismissedAt) : "";
      return `<li><span>${escapeHtml(w.name)}${day ? ` <span class="ed-muted">${escapeHtml(niceDate(day))}</span>` : ""}</span><button type="button" class="ed-btn ed-btn-tinted btn-sm" data-wi-undo="${escapeHtml(w.slug)}" aria-label="Undo Not a physician for ${escapeHtml(w.name)}"${off}>Undo</button></li>`;
    }).join("")}</ul></details>`;
  const fold = $("dismissed-fold");
  fold.addEventListener("toggle", () => { dismissedOpen = fold.open; });
  card.querySelectorAll("[data-wi-undo]").forEach((b) => b.addEventListener("click", () => hold("writein", async () => {
    const slug = b.dataset.wiUndo, n = (rosterWriteins()[slug] || {}).name || slug;
    try {
      const r = await undoDismiss(slug);
      if (r === "new") R.actionDone(`roster:undo-dismiss:${slug}`);
      toast(r === "new" ? `${n} is back under Write-ins to review.` : `${n} was already changed on another laptop.`);
    } catch (e) { R.actionFailed(e, "Not allowed: the database refused this change.", `roster:undo-dismiss:${slug}`); }
  }, 800)));
}

// ---- update the list by pasting ---------------------------------------------------
let pasteSame = {};   // answers to "same person?": pastedSlug -> existingSlug | "new"
let pasteDiff = null;
// What the preview on screen was built from (voting-23, G74): the text and a
// signature of what it showed. Apply reads the box and today's list again and
// saves only if they still give the same preview.
let pasteShown = null;
const pasteSig = (d) => JSON.stringify([d.added, d.changed, d.restored || [], d.missing, d.held || [],
  d.problems.map((p) => [p.line, p.kind, p.msg])]);
function readPaste() {
  // Everyone who counts as listed (voting-23, G26): a write-in given a
  // category before voting-23 can be taken off with "Also remove".
  const roster = listedPeople().map((p) => ({ name: p.name, slug: p.slug, group: p.group }));
  // Removed people pasted again are "Back on the list", with their old category (voting-23).
  return parseRoster($("paste-text").value, roster, pasteSame, removedRoster());
}
// The names a removal takes off, for its question: the first 10, then how many more.
function someNames(list) {
  const names = list.map((m) => m.name);
  return names.length > 10 ? `${names.slice(0, 10).join(", ")} and ${names.length - 10} more` : names.join(", ");
}
// keepTick: a redraw after a "same person?" answer (or a stale Apply) keeps
// "Also remove" as it was; a fresh Preview starts unticked. note: a line shown
// above the preview.
function preview(keepTick = false, note = "") {
  const box = $("paste-result");
  const tick = keepTick && !!($("paste-remove") && $("paste-remove").checked);
  // Never against the built-in list (voting-23, G74): wait for the saved one.
  if (gateMissing().includes("roster")) {
    pasteDiff = null; pasteShown = null;
    box.innerHTML = `<p class="notice">The physician list has not arrived from the server yet. Wait a moment, then press Preview again.</p>`;
    return;
  }
  pasteDiff = readPaste();
  pasteShown = { text: $("paste-text").value, sig: pasteSig(pasteDiff) };
  const d = pasteDiff;
  // Long lists fold, so the changes stay in view. "Not in the pasted list"
  // folds only past 40 (voting-23): who would be removed stays in view.
  const section = (title, items, fold) => !items.length ? ""
    : fold && items.length > fold
      ? `<details class="about"><summary>${title} (${items.length})</summary><ul class="plain-list">${items.join("")}</ul></details>`
      : `<h3 class="group-title">${title} (${items.length})</h3><ul class="plain-list">${items.join("")}</ul>`;
  const html = [];
  if (note) html.push(`<p class="notice">${escapeHtml(note)}</p>`);
  if (d.tooMany) html.push(`<p class="notice">Only the first 300 lines are read.</p>`);
  html.push(section("New", d.added.map((p) => `<li>${escapeHtml(p.name)}: ${escapeHtml(catLabel(p.group))}</li>`)));
  html.push(section("Back on the list", (d.restored || []).map((p) => `<li>${escapeHtml(p.name)}: ${escapeHtml(catLabel(p.before))} before, ${escapeHtml(catLabel(p.to))} now</li>`)));
  html.push(section("Category changes", d.changed.map((c) => `<li>${escapeHtml(c.name)}: ${escapeHtml(catLabel(c.from))} to ${escapeHtml(catLabel(c.to))}</li>`)));
  html.push(section("Unchanged", d.unchanged.map((n) => `<li>${escapeHtml(n)}</li>`), 8));
  if (d.missing.length) {
    html.push(section("Not in the pasted list", d.missing.map((m) => `<li>${escapeHtml(m.name)}</li>`), 40));
    html.push(`<label class="check"><input type="checkbox" id="paste-remove" /> Also remove these ${d.missing.length} name${d.missing.length === 1 ? "" : "s"} (they leave the voters' list; nothing is deleted)</label>`);
  }
  html.push(section("Problems", d.problems.map((p) => `<li><strong>Line ${p.line}:</strong> ${escapeHtml(p.msg)}${p.kind === "alike"
    ? ` <span class="row"><button type="button" class="ed-btn ed-btn-tinted btn-sm" data-same="${escapeHtml(p.slug)}" data-other="${escapeHtml(p.other)}">Same person</button><button type="button" class="ed-btn ed-btn-plain btn-sm" data-new="${escapeHtml(p.slug)}">New person</button></span>`
    : ` <span class="ed-muted">(${escapeHtml(p.text)})</span>`}</li>`)));
  if (d.notes) html.push(`<p class="ed-hint">Columns after the category (points, notes) are not read.</p>`);
  const n = d.added.length + d.changed.length + (d.restored || []).length;
  const hint = d.open ? "Answer each 'same person?' question. Unanswered lines are left out and that physician is kept."
    : d.problems.length ? "Lines with a problem are left out." : "";
  html.push(`<div class="row"><button type="button" id="paste-apply" class="ed-btn ed-btn-filled btn-sm" ${n || d.missing.length ? "" : "disabled"}>Apply changes</button>
    ${hint ? `<span class="ed-hint">${escapeHtml(hint)}</span>` : ""}</div>`);
  box.innerHTML = html.join("");
  if (tick && $("paste-remove")) $("paste-remove").checked = true;
  box.querySelectorAll("[data-same]").forEach((b) => b.addEventListener("click", () => { pasteSame[b.dataset.same] = b.dataset.other; preview(true); }));
  box.querySelectorAll("[data-new]").forEach((b) => b.addEventListener("click", () => { pasteSame[b.dataset.new] = "new"; preview(true); }));
  $("paste-apply").addEventListener("click", applyPaste);
}
// Is the preview on screen still what the box and today's list give? If not,
// it is drawn again (the tick kept) with a line saying so. Returns the diff
// to save, or null.
function currentPaste() {
  if (!pasteDiff || !pasteShown) return null;
  const now = gateMissing().includes("roster") ? null : readPaste();
  if (now && $("paste-text").value === pasteShown.text && pasteSig(now) === pasteShown.sig) return now;
  preview(true, "The list changed since the preview. Check it, then press Apply again.");
  return null;
}
async function applyPaste() {
  let d = currentPaste();
  if (!d) return;
  const remove = !!($("paste-remove") && $("paste-remove").checked);
  if (remove && d.missing.length) {
    const live = S.activePoll ? " If any of them voted on the open motion, that vote stops counting." : "";
    const some = `${d.missing.length} name${d.missing.length === 1 ? "" : "s"}`;
    if (!(await R.ask({ title: `Remove ${some} from the list?`, yes: `Remove ${some}`,
      text: `Remove ${some} from the list: ${someNames(d.missing)}? Closed motions keep their results.${live} You can restore them later.` }))) return;
    d = currentPaste();   // the list may have changed while the question was up
    if (!d) return;
  }
  $("paste-apply").disabled = true;
  // Lines with a problem are not applied (voting-23, G74): they stay in the
  // box, are listed, and the toast and the change history count them.
  const left = d.problems;
  try {
    const n = await applyRosterChanges(d, remove, left.map((p) => p.text));
    R.actionDone("roster:paste");
    const changes = `${n} change${n === 1 ? "" : "s"}`;
    const m = left.length;
    toast(`List updated: ${changes}${m ? `, ${m} line${m === 1 ? "" : "s"} left out` : ""}.`);
    pasteDiff = null; pasteShown = null;
    $("paste-text").value = left.map((p) => p.text).join("\n");
    $("paste-result").innerHTML = !m ? "" : `<p class="notice">List updated: ${changes}. These lines were not applied: fix them and press Preview again.</p>
      <ul class="plain-list">${left.map((p) => `<li>${escapeHtml(p.msg)} <span class="ed-muted">(${escapeHtml(p.text)})</span></li>`).join("")}</ul>`;
  } catch (e) { $("paste-apply").disabled = false; R.actionFailed(e, "Not allowed: the database refused this change.", "roster:paste"); }
}

// Removed physicians, each with Restore (nothing is ever deleted).
// Folded when there are more than 5.
let removedOpen = false;
function renderRemoved() {
  const gone = removedRoster();
  const card = $("removed-card");
  card.classList.toggle("hide", !gone.length);
  if (!gone.length) { card.innerHTML = ""; return; }
  const list = `<ul id="removed-list" class="removed-list">${gone.map((p) => `<li><span>${escapeHtml(p.name)}</span><button type="button" class="ed-btn ed-btn-tinted btn-sm" data-restore="${escapeHtml(p.slug)}" data-name="${escapeHtml(p.name)}">Restore</button></li>`).join("")}</ul>`;
  const info = infoButtonHtml("Not in the voters' name list and not counted toward quorum. Closed motions keep their results. Restore puts them back with the same category.", "removed physicians");
  card.innerHTML = gone.length > 5
    ? `<details class="about" id="removed-fold" ${removedOpen ? "open" : ""}><summary>Removed (${gone.length})</summary>${list}</details>`
    : `<div class="card-head"><h2>Removed</h2>${info}</div>${list}`;
  const fold = $("removed-fold");
  if (fold) fold.addEventListener("toggle", () => { removedOpen = fold.open; });
  $("removed-list").querySelectorAll("button[data-restore]").forEach((b) =>
    b.addEventListener("click", () => restorePhysician(b.dataset.restore).then(() => { R.actionDone(`roster:restore:${b.dataset.restore}`); toast(`${b.dataset.name} restored.`); }, () => toast("Could not save. Check your connection and try again."))));
}
// Add a physician: a name and a category. Same name as a removed physician
// restores them with the category they had (voting-23); same name as someone
// listed, however it is written ("Example, Pat", "Dr. Pat Example"), changes
// nothing; a name that looks like a listed one asks first.
function wireAddPhysician() {
  let group = "1";
  const seg = $("add-cat");
  seg.querySelectorAll("button[data-grp]").forEach((b) => b.addEventListener("click", () => {
    group = b.dataset.grp;
    seg.querySelectorAll("button[data-grp]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  }));
  $("add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("add-name").value.trim().replace(/\s+/g, " ");
    if (name.length < 3) { toast("Type the physician's full name."); return; }   // other problems: addPhysician says why
    const btn = $("add-go");
    btn.disabled = true;
    try {
      let r = await addPhysician(name, group);
      if (r && r.alike) {
        if (!(await R.ask({ title: "Add a new person?", yes: "Add anyway",
          text: `${name} looks like ${r.alike.name}, already on the list (${catLabel(r.alike.group)}). Add a separate new person anyway?` }))) return;
        r = await addPhysician(name, group, "roster", undefined, { force: true });
      }
      const who = findPersonTyped(name);
      if (r === "exists") toast(`${who && who.name !== who.slug ? who.name : name} is already on the list.`);
      else { toast(r && r.restored ? `${r.name} restored as ${catLabel(r.group)}, as before.` : `${tidyPersonName(name)} added.`); $("add-name").value = ""; }
    } catch (err) {
      if (err && err.why === "name") toast(`Not added. ${err.message}`);
      else { console.error(err); toast("Could not save. Check your connection and try again."); }
    }
    finally { btn.disabled = false; }
  });
}
function exportRoster() {
  const rule = currentRule();
  const lines = ["Name,Category,Points per vote"];
  listedPeople().forEach((p) => lines.push([csv(p.name), catLabel(p.group), weightIn(rule, p.group)].join(",")));
  download(new Blob([lines.join("\n")], { type: "text/csv" }), "physician-roster.csv");
  namedFileToast("names and categories");
}

R.roster = renderRosterTab;
R.collectWriteins = collectWriteins;
R.writeins = renderWriteins;
