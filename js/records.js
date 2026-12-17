// Admin console: records (Excel download and printed results).
// A meeting's votes live only in Firestore, so leadership needs a copy it keeps:
// every motion with its result, every named ballot, and the roster, in one Excel
// file; or the results on paper / as a PDF. Ballots are read fresh for every
// motion (not just the one on screen), so the file is complete. Every read is
// from the server (voting-23): offline or refused, the file is not made and a
// message says so, never a file with ballots, attendance or changes left out.
import { ORG_NAME } from "./config.js?v=voting-23";
import {
  weightForVote, groupForVote, getVotesFromServer, resolvedRoster, eligibleCount, quorumThreshold, listedPeople,
  resultOf, outcomeWords, sortMotions, currentRule, liveEligible, quorumNeededFor, weightIn,
  currentMeetings, agendaOrder, getLogForMeeting, tsMillis, getAttendanceOnce, ballotReceiptFull,
  sharedDevices, sharedDeviceWords, todayLocal, personName,
} from "./db.js?v=voting-23";
import { escapeHtml, labelOf, fmt, toast, voteWords, quorumWords } from "./util.js?v=voting-23";
import { buildXlsx, XLSX_MIME } from "./xlsx.js?v=voting-23";
import { $, S, R, catLabel, groupLabel, download, namedFileToast, meetingLabel, niceDate, ballotCategory } from "./admin-state.js?v=voting-23";

export function wireRecords() {
  $("export-all").addEventListener("click", () => { closeMenu(); exportAll(); });
  $("print-all").addEventListener("click", () => { closeMenu(); printAll(); });
  document.addEventListener("click", (e) => { if (!e.target.closest("#export-menu")) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
}

function closeMenu() { const m = $("export-menu"); if (m) m.open = false; }
// A read that could not reach the server, or was refused, is expected (the
// message says so); anything else is a fault in the page.
const logFailure = (e) => (e && (e.code || e.what) ? console.warn : console.error)(e);
const statusWord = (p) => p.deleted ? "In trash" : p.status === "open" ? "Open" : p.status === "closed" ? "Closed" : "Draft";

// Closed motions use their saved result; others are counted from their ballots.
async function gatherRecords() {
  const list = sortMotions(S.polls);
  const votes = await Promise.all(list.map((p) => getVotesFromServer(p.id)));
  return list.map((p, i) => {
    const vs = votes[i];
    const t = p.status === "closed" && p.result ? p.result : resultOf(p, vs);
    const verdict = !t.totalVotes ? (p.status === "draft" ? "Not yet voted" : "No ballots") : outcomeWords(t, "record");
    let result = p.status === "open" && vs.length ? `${verdict} (voting still open)` : verdict;
    if (p.status === "closed" && !p.result && vs.length) result += " (result not saved yet)";
    return { n: i + 1, poll: p, votes: vs, t, quorum: t.quorumNeeded, result };
  });
}

function recordTables(recs) {
  // Everyone who counts as listed (voting-23, G26): Full + Half = eligible.
  const roster = listedPeople();
  const motions = [["#", "Motion", "Status", "Archived", "Result",
    "In favour (pts)", "Against (pts)", "Abstain (pts)", "In favour (votes)", "Against (votes)", "Abstain (votes)",
    "Ballots", "Eligible who voted", "Quorum needed", "Write-ins", "Flagged for review", "Options (points, votes)"]];
  const ballots = [["#", "Motion", "Name", "Category", "Weight", "Vote", "Submissions", "Flagged", "Write-in"]];
  recs.forEach((r) => {
    const { poll: p, t } = r;
    motions.push([r.n, p.text, statusWord(p), p.archived ? "Yes" : "", r.result,
      t.weight.favour, t.weight.against, t.weight.abstain, t.count.favour, t.count.against, t.count.abstain,
      t.totalVotes, t.quorumCount, r.quorum, t.writeIns, t.flags, optionsText(t)]);
    [...r.votes].sort((a, b) => a.name.localeCompare(b.name)).forEach((v) => ballots.push([
      r.n, p.text, v.name, ballotCategory(v, groupForVote(v, p), weightForVote(v, p)), weightForVote(v, p),
      voteWords(v, p), v.submissionCount || 1, v.flagged ? "Yes" : "", v.isWriteIn ? "Yes" : ""]));
  });
  const rosterRows = [["Name", "Category", "Points per vote"]];
  const rule = currentRule();
  [...roster].sort((a, b) => a.name.localeCompare(b.name)).forEach((p) => rosterRows.push([p.name, catLabel(p.group), weightIn(rule, p.group)]));
  const eligibleNow = liveEligible(rule), quorumNow = quorumNeededFor(eligibleNow, rule.quorumPercent);
  const live = recs.filter((r) => !r.poll.deleted);
  const summary = [["Item", "Value"],
    ["Exported", new Date().toLocaleString()],
    ["Tool", ORG_NAME],
    ["Motions", live.length],
    ["In trash", recs.length - live.length],
    ["Eligible voters (today)", eligibleNow],
    ["Quorum (today)", quorumNow],
    ["Full vote", roster.filter((p) => p.group === "1").length],
    ["Half vote", roster.filter((p) => p.group === "2").length],
    ["No vote", roster.filter((p) => p.group === "courtesy").length],
    ["Pass rule", `Today's default for new motions: ${rule.threshold === "twoThirds" ? "at least two-thirds of the weighted votes for or against" : "weighted In favour must exceed weighted Against"}; abstentions count toward quorum only. Quorum is ${rule.quorumPercent}% of eligible voters, rounded up. Each motion is counted with the rules it opened with, and closed motions keep their saved results.`]];
  return { summary, motions, ballots, roster: rosterRows };
}

async function exportAll() {
  const btn = $("export-menu").querySelector("summary");
  btn.classList.add("busy");
  try {
    const t = recordTables(await gatherRecords());
    const bytes = buildXlsx([
      { name: "Summary", rows: t.summary, widths: [26, 80] },
      { name: "Motions", rows: t.motions }, { name: "Ballots", rows: t.ballots }, { name: "Roster", rows: t.roster },
    ]);
    download(new Blob([bytes], { type: XLSX_MIME }), `motion-voting-records-${todayLocal()}.xlsx`);
    namedFileToast();
  } catch (e) { logFailure(e); toast("Could not export. Check your connection and try again."); }
  finally { btn.classList.remove("busy"); }
}

async function printAll() {
  let recs;
  try { recs = (await gatherRecords()).filter((r) => !r.poll.deleted); }
  catch (e) { logFailure(e); toast("Could not load the results. Check your connection and try again."); return; }
  const t = recordTables(recs);
  const blocks = recs.map((r) => {
    const { poll: p, t: tt } = r;
    return `<section class="pr-motion"><h2>${r.n}. ${escapeHtml(p.text)}</h2>
      <p class="pr-line"><b>${escapeHtml(r.result)}</b> &middot; ${escapeHtml(statusWord(p))}${p.archived ? " (archived)" : ""}
        &middot; ${escapeHtml(quorumWords(tt.quorumCount, r.quorum))} &middot; ${tt.totalVotes} ballot${tt.totalVotes === 1 ? "" : "s"}</p>
      <table><thead><tr><th>Vote</th><th>Points</th><th>Votes</th></tr></thead><tbody>
        ${tt.kind === "choice" ? (tt.options || []).map((o) => `<tr><td>${escapeHtml(o.label)}</td><td>${fmt(o.weight)}</td><td>${o.count}</td></tr>`).join("")
          : `<tr><td>In favour</td><td>${fmt(tt.weight.favour)}</td><td>${tt.count.favour}</td></tr>
        <tr><td>Against</td><td>${fmt(tt.weight.against)}</td><td>${tt.count.against}</td></tr>`}
        <tr><td>Abstain</td><td>${fmt(tt.weight.abstain)}</td><td>${tt.count.abstain}</td></tr>
      </tbody></table></section>`;
  }).join("");
  showPrint(`<h1>${escapeHtml(ORG_NAME)}: results</h1>
    <p class="pr-sub">Printed ${escapeHtml(new Date().toLocaleString())} &middot; eligible voters today ${liveEligible(currentRule())}, quorum ${quorumNeededFor(liveEligible(currentRule()), currentRule().quorumPercent)}</p>
    ${blocks || "<p>No motions yet.</p>"}
    <p class="pr-sub">${escapeHtml(t.summary[t.summary.length - 1][1])} Named ballots are in the Excel export.</p>`);
}

export function showPrint(html) {
  let el = document.getElementById("printReport");
  if (!el) { el = document.createElement("div"); el.id = "printReport"; document.body.appendChild(el); }
  el.innerHTML = html;
  document.body.classList.add("printing-report");
  const done = () => { document.body.classList.remove("printing-report"); window.removeEventListener("afterprint", done); };
  window.addEventListener("afterprint", done);
  window.print();
  setTimeout(done, 1000);
}

// A question's or election's options with their points and votes.
function optionsText(t) {
  return t.kind === "choice" ? (t.options || []).map((o) => `${o.label}: ${o.weight} pts, ${o.count} votes`).join("; ") : "";
}

// ---- one meeting's records -------------------------------------------------------
// Six sheets: Meeting, Motions, Ballots, Attendance, Changes, Roster. Built from the
// saved results; each motion's ballots read once. `full` (the Excel) also reads
// the change history; Print uses only the attendance (its same-phone line). A
// list that cannot be read stops the file with its name (MissingPart).
const when = (t) => { const ms = tsMillis(t); return ms === null ? "" : new Date(ms).toLocaleString(); };
const ruleWords = (r) => !r ? "" : `${r.threshold === "twoThirds" ? "At least two-thirds of the points for and against (abstentions not counted)" : "More points in favour than against"}; quorum ${r.quorumPercent}%; points ${r.weights["1"]} / ${r.weights["2"]} / ${r.weights.courtesy}${r.tieRule === "fails" ? "; a tie does not pass" : ""}`;
class MissingPart extends Error {
  constructor(what, cause) { super(`${what} could not be read`); this.what = what; this.cause = cause; }
}
// All three read at once; a failed ballot read is reported first (the plain
// connection message), then a missing list by its name.
async function readAll(votes, parts) {
  const got = await Promise.allSettled([votes, ...parts.map(([, read]) => read)]);
  got.forEach((g, i) => {
    if (g.status === "rejected") throw i === 0 ? g.reason : new MissingPart(parts[i - 1][0], g.reason);
  });
  return got.map((g) => g.value);
}
const missingWords = (verb, e) => e instanceof MissingPart
  ? `Could not ${verb}: ${e.what} could not be read. Check your connection and try again.`
  : null;
async function gatherMeeting(meetingId, { full = false } = {}) {
  const m = currentMeetings().find((x) => x.id === meetingId);
  const rows = agendaOrder(S.polls.filter((p) => p.meetingId === meetingId));   // the meeting's full list: archived drafts take no row
  const [votes, attendance, log] = await readAll(Promise.all(rows.map((r) => getVotesFromServer(r.poll.id))), [
    ["the attendance list", getAttendanceOnce(meetingId, { server: true })],
    ["the change history", full ? getLogForMeeting(meetingId, { server: true }) : Promise.resolve([])],
  ]);
  const recs = rows.map((r, i) => {
    const p = r.poll, vs = votes[i];
    const t = p.status === "closed" && p.result ? p.result : resultOf(p, vs);
    const verdict = !t.totalVotes ? (p.status === "draft" ? "Not yet voted" : "No ballots") : outcomeWords(t, "record");
    let result = p.status === "open" && vs.length ? `${verdict} (voting still open)` : verdict;
    if (p.status === "closed" && !p.result && vs.length) result += " (result not saved yet)";
    return { number: r.number, poll: p, votes: vs, t, result };
  });
  return { m, recs, log, attendance };
}
// One phone (device id) under more than one name anywhere in the meeting, its
// ballots and check-ins (voting-21): slug -> "Pat Example (motion 1)". From what
// is already loaded; nothing extra is read.
function samePhone(recs, attendance) {
  const entries = [];
  recs.forEach((r) => r.votes.forEach((v) => entries.push({ slug: v.slug, name: v.name, sessionIds: v.sessionIds, where: `motion ${r.number}` })));
  attendance.forEach((a) => { if (a.sessionId) entries.push({ slug: a.slug, name: a.name, sessionIds: [a.sessionId], where: "check-in" }); });
  const shared = sharedDevices(entries);
  return (slug) => sharedDeviceWords(shared.get(slug));
}
// The categories and points a paper or show-of-hands vote at this meeting is
// counted with (voting-23, F429): as frozen when the meeting's last motion
// closed (the categories its result used), else today's list, said so. Full,
// Half and No vote only; the eligible count and quorum are that motion's.
const PAPER_GROUPS = ["1", "2", "courtesy"];
function meetingRoster(recs, nameOf) {
  const at = (r) => tsMillis(r.poll.closedAt) ?? Infinity;   // a close not stamped yet is the latest
  const last = recs.filter((r) => r.poll.status === "closed" && r.poll.lockedGroups)
    .reduce((a, r) => (!a || at(r) >= at(a) ? r : a), null);
  const rule = (last && (last.t.rule || last.poll.rule)) || currentRule();
  const people = last
    ? Object.entries(last.poll.lockedGroups).filter(([, g]) => PAPER_GROUPS.includes(g)).map(([slug, group]) => ({ slug, group, name: nameOf(slug) }))
    : listedPeople().filter((p) => PAPER_GROUPS.includes(p.group)).map((p) => ({ slug: p.slug, group: p.group, name: nameOf(p.slug, p.name) }));
  const closedAt = last ? when(last.poll.closedAt) : "";
  const source = last ? `Categories and points as frozen when motion ${last.number} closed${closedAt ? ` (${closedAt})` : ""}`
    : "Categories and points as of today (no motion closed yet)";
  const eligible = people.filter((p) => weightIn(rule, p.group) > 0).length;
  const rows = [["Name", "Category", "Points per vote"]];
  [...people].sort((a, b) => String(a.name).localeCompare(String(b.name)))
    .forEach((p) => rows.push([p.name, catLabel(p.group), weightIn(rule, p.group)]));
  return { rows, source, eligible, quorum: quorumNeededFor(eligible, rule.quorumPercent),
    groupOf: new Map(people.map((p) => [p.slug, p.group])) };
}
function meetingTables({ m, recs, log, attendance = [] }) {
  const att = Object.fromEntries(attendance.map((a) => [a.slug, a]));
  const same = samePhone(recs, attendance);
  const numOf = Object.fromEntries(recs.map((r) => [r.poll.id, r.number]));
  const people = new Map();   // slug -> { name, group, motions }
  recs.forEach((r) => r.votes.forEach((v) => {
    const e = people.get(v.slug) || { name: v.name, label: ballotCategory(v, groupForVote(v, r.poll), weightForVote(v, r.poll)), motions: [] };
    e.motions.push(r.number);
    people.set(v.slug, e);
  }));
  const paper = meetingRoster(recs, (slug, name) => (people.get(slug) || {}).name || (att[slug] || {}).name || name || personName(slug));
  const rules = [...new Set(recs.filter((r) => r.poll.status !== "draft").map((r) => ruleWords(r.t.rule)))];
  const meeting = [["Item", "Value"],
    ["Meeting", m.title || ""], ["Date", niceDate(m.date)], ["Status", m.status === "open" ? "Open" : m.status === "closed" ? "Ended" : "Planned"],
    ["Started", when(m.startedAt)], ["Ended", when(m.endedAt)], ["Chair", m.chair || ""], ["Notes", m.notes || ""],
    ["Checked in", attendance.length], ["In the room", attendance.filter((a) => a.mode === "room").length],
    ["Remote", attendance.filter((a) => a.mode === "remote").length],
    ["Voted at this meeting", people.size], ["Motions", recs.length], ["Pass rules used", rules.join(" | ")],
    ["Roster sheet", `${paper.source}. Count a paper or show-of-hands vote with these.`],
    ["Eligible on the Roster sheet", paper.eligible], ["Quorum on the Roster sheet", paper.quorum],
    ["Exported", new Date().toLocaleString()]];
  const motions = [["Number", "Motion", "Amendment of", "Type", "Mover", "Seconder", "Opened", "Closed", "Pass rule", "Result",
    "In favour (pts)", "Against (pts)", "Abstain (pts)", "In favour (votes)", "Against (votes)", "Abstain (votes)", "Eligible who voted",
    "Quorum needed", "Re-vote or re-open", "Notes", "Options (points, votes)"]];
  recs.forEach((r) => {
    const p = r.poll, t = r.t;
    const notes = [];
    if (p.revoteOf) notes.push(`Re-vote. Reason: ${p.revoteReason || ""}`);
    if (p.supersededBy) notes.push("Replaced by a re-vote");
    if ((p.priorResults || []).length) notes.push(`Re-opened ${p.priorResults.length} time(s); earlier count: ${outcomeWords(p.priorResults[p.priorResults.length - 1], "record")}`);
    motions.push([r.number, p.text, p.amends ? (numOf[p.amends] || "") : "", p.amends ? "Amendment" : "Motion", p.mover || "", p.seconder || "",
      // A draft has no Opened time, as on the console: one opened by mistake
      // and put back to a draft keeps its old openedAt (fix round 11).
      p.status !== "draft" ? when(p.openedAt) : "", p.status === "closed" ? when(p.closedAt) : "", ruleWords(t.rule), r.result,
      t.weight.favour, t.weight.against, t.weight.abstain, t.count.favour, t.count.against, t.count.abstain,
      t.quorumCount, t.quorumNeeded, notes.join("; "), p.notes || "", optionsText(t)]);
  });
  const ballots = [["Number", "Motion", "Name", "Category", "Weight", "Vote", "Remote", "Receipt", "Submissions", "Flagged", "Write-in", "Same phone as"]];
  recs.forEach((r) => [...r.votes].sort((a, b) => a.name.localeCompare(b.name)).forEach((v) => ballots.push([
    r.number, r.poll.text, v.name, ballotCategory(v, groupForVote(v, r.poll), weightForVote(v, r.poll)), weightForVote(v, r.poll),
    voteWords(v, r.poll), att[v.slug] && att[v.slug].mode === "remote" ? "Yes" : "", ballotReceiptFull(r.poll.id, v),
    v.submissionCount || 1, v.flagged ? "Yes" : "", v.isWriteIn ? "Yes" : "", same(v.slug)])));
  // Everyone who checked in, was added, or voted. Someone with no ballot
  // takes the Roster sheet's category (F429).
  const sheet = [["Name", "Category", "Checked in as", "Time", "Motions voted on", "Note", "Same phone as"]];
  const slugs = new Set([...Object.keys(att), ...people.keys()]);
  [...slugs].map((s) => {
    const a = att[s], e = people.get(s);
    const name = (a && a.name) || (e && e.name) || s;
    const how = a ? `${a.mode === "remote" ? "Remote" : "In the room"}${a.by === "leadership" ? " (added in the Admin console)" : ""}` : "Voted, did not check in";
    return [name, e ? e.label : paper.groupOf.has(s) ? catLabel(paper.groupOf.get(s)) : "", how, a ? when(a.at) : "", e ? e.motions.join(", ") : "", (a && a.note) || "", same(s)];
  }).sort((x, y) => x[0].localeCompare(y[0])).forEach((row) => sheet.push(row));
  const changes = [["Time", "Change", "By", "Details", "Reason"]];
  log.forEach((e) => changes.push([when(e.at), R.logAction ? R.logAction(e.action) : e.action, e.by || "", e.text || "", e.action === "catch-up" ? "" : (e.reason || "")]));
  return { meeting, motions, ballots, attendance: sheet, changes, roster: paper.rows };
}
export async function exportMeeting(meetingId) {
  const btn = $("meeting-export");
  btn.disabled = true;
  try {
    const data = await gatherMeeting(meetingId, { full: true });
    const t = meetingTables(data);
    const bytes = buildXlsx([
      { name: "Meeting", rows: t.meeting, widths: [24, 80] }, { name: "Motions", rows: t.motions },
      { name: "Ballots", rows: t.ballots }, { name: "Attendance", rows: t.attendance }, { name: "Changes", rows: t.changes },
      { name: "Roster", rows: t.roster },
    ]);
    const slug = String(data.m.title || "meeting").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    download(new Blob([bytes], { type: XLSX_MIME }), `motion-voting-${data.m.date || todayLocal()}-${slug}.xlsx`);
    namedFileToast();
  } catch (e) { logFailure(e); toast(missingWords("export", e) || "Could not export. Check your connection and try again."); }
  finally { btn.disabled = false; }
}
// Minutes style: no named ballots.
export async function printMeeting(meetingId) {
  let data;
  try { data = await gatherMeeting(meetingId); }
  catch (e) { logFailure(e); toast(missingWords("print", e) || "Could not load the results. Check your connection and try again."); return; }
  const { m, recs } = data;
  // Minutes name no one; the names are in the Excel download's "Same phone as".
  const same = samePhone(recs, data.attendance);
  const names = new Set([...recs.flatMap((r) => r.votes.map((v) => v.slug)), ...data.attendance.map((a) => a.slug)]);
  const sharedCount = [...names].filter((s) => same(s)).length;
  const blocks = recs.map((r) => {
    const p = r.poll, t = r.t;
    // A re-opened motion says so, with its earlier count (voting-23, F438), as the Excel does.
    const prior = p.priorResults || [];
    const reopened = prior.length ? ` &middot; Re-opened ${prior.length === 1 ? "once" : `${prior.length} times`}; earlier count: ${escapeHtml(outcomeWords(prior[prior.length - 1], "record"))}` : "";
    return `<section class="pr-motion"><h2>${escapeHtml(r.number)}. ${escapeHtml(p.text)}</h2>
      ${p.mover || p.seconder ? `<p class="pr-line">Moved by ${escapeHtml(p.mover || "(not recorded)")}; seconded by ${escapeHtml(p.seconder || "(not recorded)")}</p>` : ""}
      <p class="pr-line"><b>${escapeHtml(r.result)}</b> &middot; ${escapeHtml(quorumWords(t.quorumCount, t.quorumNeeded))} &middot; ${t.totalVotes} ballot${t.totalVotes === 1 ? "" : "s"}${p.revoteOf ? ` &middot; Re-vote (${escapeHtml(p.revoteReason || "")})` : ""}${p.supersededBy ? " &middot; Replaced by a re-vote" : ""}${reopened}</p>
      <table><thead><tr><th>Vote</th><th>Points</th><th>Votes</th></tr></thead><tbody>
        ${t.kind === "choice" ? (t.options || []).map((o) => `<tr><td>${escapeHtml(o.label)}</td><td>${fmt(o.weight)}</td><td>${o.count}</td></tr>`).join("")
          : `<tr><td>In favour</td><td>${fmt(t.weight.favour)}</td><td>${t.count.favour}</td></tr>
        <tr><td>Against</td><td>${fmt(t.weight.against)}</td><td>${t.count.against}</td></tr>`}
        <tr><td>Abstain</td><td>${fmt(t.weight.abstain)}</td><td>${t.count.abstain}</td></tr>
      </tbody></table>${p.notes ? `<p class="pr-line">Notes: ${escapeHtml(p.notes)}</p>` : ""}</section>`;
  }).join("");
  showPrint(`<h1>${escapeHtml(meetingLabel(m))}</h1>
    <p class="pr-sub">${m.startedAt ? `Started ${escapeHtml(when(m.startedAt))}. ` : ""}${m.endedAt ? `Ended ${escapeHtml(when(m.endedAt))}. ` : ""}${m.chair ? `Chair: ${escapeHtml(m.chair)}. ` : ""}Printed ${escapeHtml(new Date().toLocaleString())}.</p>
    ${blocks || "<p>No motions on this agenda.</p>"}
    ${sharedCount ? `<p class="pr-sub">A phone used for more than one name: ${sharedCount} names (votes or check-ins). See "Same phone as" in the Excel download.</p>` : ""}
    <p class="pr-sub">Named ballots are in the Excel download.</p>`);
}
