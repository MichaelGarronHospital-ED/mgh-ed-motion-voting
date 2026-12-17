// ============================================================================
//  COUNTING. Pure functions, no Firebase: how ballots become a result.
//  db.js re-exports these and supplies who is in which category.
// ============================================================================
import { slugify, personSlug, foldName, nameProblem } from "./roster.js?v=voting-23";

export const CHOICES = ["favour", "against", "abstain"];

// Each name (slug) counts at most once, in the weights and in quorum. The app
// stores a ballot under its own slug and the rules insist on that, but a
// second ballot carrying the same slug under another id (written before the
// rules did, or by hand) must never count twice. The ballot stored under its
// own slug wins; otherwise the first one seen.
// weightOf(vote) gives that ballot's points.
export function tallyVotes(votes, weightOf) {
  const w = { favour: 0, against: 0, abstain: 0 };
  const c = { favour: 0, against: 0, abstain: 0 };
  const eligibleVoters = new Set();
  const seen = new Set();
  let flags = 0, writeIns = 0, counted = 0;
  const ordered = [...votes].sort((a, b) => (b.id === b.slug) - (a.id === a.slug));
  for (const v of ordered) {
    const key = v.slug !== undefined ? v.slug : v.id;
    if (seen.has(key)) continue;
    seen.add(key);
    counted += 1;
    const ew = weightOf(v);
    if (CHOICES.includes(v.choice)) { w[v.choice] += ew; c[v.choice] += 1; }
    if (ew > 0) eligibleVoters.add(key);
    if (v.flagged) flags += 1;
    if (v.isWriteIn) writeIns += 1;
  }
  return {
    weight: w, count: c,
    totalVotes: counted,
    quorumCount: eligibleVoters.size,   // distinct eligible voters who voted
    flags, writeIns,
  };
}

// ---- rules for counting (voting upgrade, step 1) ---------------------------
// LEGACY_RULE is how every motion was counted before rules were saved with each
// motion: 1 / 0.5 / 0 points, quorum 50% rounded up, more points in favour than
// against passes, a tie is "Tie". Any motion without its own `rule` snapshot
// (old motions, the phones' fallback count) is counted with it, never with
// today's settings. DEFAULT_RULE is what applies when no settings are saved.
export const LEGACY_RULE = Object.freeze({
  v: 1, weights: Object.freeze({ "1": 1, "2": 0.5, courtesy: 0 }), quorumPercent: 50,
  threshold: "majority", tieRule: "tie",
});
export const DEFAULT_RULE = LEGACY_RULE;
export function copyRule(r) { return JSON.parse(JSON.stringify(r)); }

// What a Settings save changes, one plain line per field that differs
// (voting-23): "Quorum 50% to 60%". stored: the settings saved (null: none
// yet, which reads as the defaults); next: the form's values. Settings' Save
// asks with these, and the change history keeps them.
const SETTINGS_DEFAULTS = { weights: DEFAULT_RULE.weights, quorumPercent: DEFAULT_RULE.quorumPercent,
  threshold: DEFAULT_RULE.threshold, tieRule: DEFAULT_RULE.tieRule, retentionYears: 7, checkIn: true };
const PASS_WORDS = { majority: "more in favour", twoThirds: "two-thirds" };
const TIE_WORDS = { tie: "Tie", fails: "Tie: does not pass" };
export function settingsChanges(stored, next) {
  const a = { ...SETTINGS_DEFAULTS, ...(stored || {}) }, b = { ...SETTINGS_DEFAULTS, ...(next || {}) };
  const num = (x) => { const n = Number(x); return x !== null && x !== "" && Number.isFinite(n) ? String(n) : "not set"; };
  const out = [];
  const line = (x, y, say) => { if (x !== y) out.push(say(x, y)); };
  [["1", "Full vote"], ["2", "Half vote"], ["courtesy", "No vote"]].forEach(([k, name]) =>
    line(num((a.weights || {})[k]), num((b.weights || {})[k]), (x, y) => `${name} ${x} to ${y} points`));
  line(num(a.quorumPercent), num(b.quorumPercent), (x, y) => `Quorum ${x}% to ${y}%`);
  line(String(a.threshold), String(b.threshold), (x, y) => `Pass rule for new motions: ${PASS_WORDS[x] || x} to ${PASS_WORDS[y] || y}`);
  line(String(a.tieRule), String(b.tieRule), (x, y) => `Tie shows as ${TIE_WORDS[x] || x} to ${TIE_WORDS[y] || y}`);
  line(num(a.retentionYears), num(b.retentionYears), (x, y) => `Keep history ${x} to ${y} years`);
  line(a.checkIn !== false, b.checkIn !== false, (x, y) => `New meetings ask phones to check in: ${x ? "yes" : "no"} to ${y ? "yes" : "no"}`);
  return out;
}

// The rule a new motion would open with under these settings (null = none saved).
export function ruleFromSettings(settings, threshold) {
  const s = settings || {};
  const base = copyRule(DEFAULT_RULE);
  if (s.weights) base.weights = { "1": s.weights["1"], "2": s.weights["2"], courtesy: s.weights.courtesy };
  if (Number.isInteger(s.quorumPercent)) base.quorumPercent = s.quorumPercent;
  if (s.tieRule) base.tieRule = s.tieRule;
  base.threshold = threshold || s.threshold || base.threshold;
  return base;
}
// Defaults for fields older motions do not have.
export function motionShape(poll) {
  const p = poll || {};
  return { kind: p.kind || "motion", threshold: p.threshold || "majority", meetingId: p.meetingId || null };
}
// Which rule counts this motion: closed with a saved result = the result's own;
// opened = the snapshot taken when it first opened; opened before snapshots
// existed = LEGACY_RULE; a draft = today's settings with its own pass rule.
export function ruleFor(poll, settings) {
  if (poll && poll.status === "closed" && poll.result && poll.result.rule) return poll.result.rule;
  if (poll && poll.rule) return poll.rule;
  if (poll && poll.status && poll.status !== "draft") return LEGACY_RULE;
  return ruleFromSettings(settings, poll && poll.threshold);
}

// Points are added in hundredths, as whole numbers, so 0.5 + 0.5 + ... never drifts.
export function units(x) { return Math.round(Number(x || 0) * 100); }
// Points for one vote in a category; a category missing from the rule counts 0.
export function weightIn(rule, group) {
  const w = rule && rule.weights && Object.prototype.hasOwnProperty.call(rule.weights, group) ? rule.weights[group] : 0;
  return typeof w === "number" && w > 0 ? w : 0;
}
// Quorum needed: quorumPercent of eligible voters, rounded up (50% of 48 = 24).
export function quorumNeededFor(eligible, quorumPercent) {
  return Math.floor((eligible * quorumPercent + 99) / 100);
}

// A motion's tally under a rule. groupOf(vote) gives that ballot's category.
export function tallyMotion(votes, groupOf, rule) {
  const wu = { favour: 0, against: 0, abstain: 0 };
  const t = tallyVotes(votes, (v) => {
    const u = units(weightIn(rule, groupOf(v)));
    if (CHOICES.includes(v.choice)) wu[v.choice] += u;
    return u / 100;
  });
  t.weight = { favour: wu.favour / 100, against: wu.against / 100, abstain: wu.abstain / 100 };
  t.units = wu;
  return t;
}

// pass | fail | tie | noq. No quorum always wins. Majority: more points in
// favour than against; equal is a tie (0 and 0 too). Two-thirds: at least two
// thirds of the points for or against (abstentions not counted); exactly two
// thirds passes; equal points, or none at all, fail (never a tie).
export function decide(t, rule, quorumNeeded) {
  if (t.quorumCount < quorumNeeded) return "noq";
  const f = t.units ? t.units.favour : units(t.weight.favour);
  const a = t.units ? t.units.against : units(t.weight.against);
  if ((rule && rule.threshold) === "twoThirds") return f + a > 0 && 3 * f >= 2 * (f + a) ? "pass" : "fail";
  return f > a ? "pass" : f < a ? "fail" : "tie";
}

// The full result of a motion from its ballots. ctx supplies who is in which
// category today: { groupOf(slug), liveEligible(rule), settings }.
// A closed motion with frozen categories (lockedGroups) uses those.
export function computeResult(poll, votes, ctx) {
  const rule = ruleFor(poll, ctx.settings);
  const frozen = poll.status === "closed" && poll.lockedGroups ? poll.lockedGroups : null;
  const groupOf = (v) => (frozen && Object.prototype.hasOwnProperty.call(frozen, v.slug) ? frozen[v.slug] : ctx.groupOf(v.slug));
  const eligible = frozen
    ? Object.values(frozen).filter((g) => weightIn(rule, g) > 0).length
    : ctx.liveEligible(rule);
  const quorumNeeded = quorumNeededFor(eligible, rule.quorumPercent);
  if ((poll.kind || "motion") === "choice") return computeChoice(poll, votes, groupOf, rule, eligible, quorumNeeded);
  const t = tallyMotion(votes, groupOf, rule);
  return {
    v: 1, kind: "motion",
    outcome: decide(t, rule, quorumNeeded),
    weight: t.weight, count: t.count,
    totalVotes: t.totalVotes, quorumCount: t.quorumCount, quorumNeeded, eligible,
    writeIns: t.writeIns, flags: t.flags,
    rule: copyRule(rule),
  };
}

// ---- questions and elections (voting upgrade, step 6) -------------------------------
// A ballot picks up to `seats` options (or abstains). Each pick adds the voter's
// full points to that option. Options are ranked by points. Winners are the
// top `seats` options with more than 0 points; an option with 0 points never
// wins. "tie" only when an option outside the top `seats` has the same points
// as the last winner (options level with each other but all inside the
// winners are simply winners). Fewer options with points than seats: decided,
// with fewer winners and a note. No option with points: "none". "More than half"
// (one pick): the leader needs over half of the points cast for options
// (abstentions not counted), else "noMajority". No quorum always wins.
export function tallyChoice(votes, groupOf, rule, poll) {
  const opts = (poll.options || []).map((o) => ({ id: o.id, label: o.label, u: 0, count: 0 }));
  const byId = Object.fromEntries(opts.map((o) => [o.id, o]));
  const abst = { u: 0, count: 0 };
  const t = tallyVotes(votes, (v) => {
    const u = units(weightIn(rule, groupOf(v)));
    if (v.choice === "abstain") { abst.u += u; abst.count += 1; }
    else if (v.choice === "pick" && Array.isArray(v.picks)) {
      [...new Set(v.picks)].forEach((id) => { if (byId[id]) { byId[id].u += u; byId[id].count += 1; } });
    }
    return u / 100;
  });
  return { t, opts, abst };
}
function computeChoice(poll, votes, groupOf, rule, eligible, quorumNeeded) {
  const { t, opts, abst } = tallyChoice(votes, groupOf, rule, poll);
  const seats = Math.max(1, poll.seats || 1);
  const ranked = opts.map((o, i) => ({ ...o, i })).sort((a, b) => b.u - a.u || a.i - b.i);
  const scoring = ranked.filter((o) => o.u > 0);
  let outcome, winners = [], tied = [], note = "";
  if (t.quorumCount < quorumNeeded) outcome = "noq";
  else if (!scoring.length) outcome = "none";
  else if (scoring.length <= seats) {
    outcome = "decided"; winners = scoring.map((o) => o.id);
    if (scoring.length < seats) note = `Only ${scoring.length} option${scoring.length === 1 ? "" : "s"} received points.`;
  } else {
    const last = scoring[seats - 1].u;
    if (scoring[seats].u === last) {
      outcome = "tie";
      winners = scoring.filter((o) => o.u > last).map((o) => o.id);
      tied = scoring.filter((o) => o.u === last).map((o) => o.id);
    } else {
      outcome = "decided"; winners = scoring.slice(0, seats).map((o) => o.id);
    }
  }
  const cast = opts.reduce((n, o) => n + o.u, 0);
  if (outcome === "decided" && seats === 1 && rule.threshold === "majority" && !(scoring[0].u * 2 > cast)) {
    outcome = "noMajority"; winners = [];
  }
  return {
    v: 1, kind: "choice", seats, style: poll.style || "question", outcome,
    options: ranked.map((o) => ({ id: o.id, label: o.label, weight: o.u / 100, count: o.count })),
    abstain: { weight: abst.u / 100, count: abst.count }, winners, tied, note,
    weight: { favour: 0, against: 0, abstain: abst.u / 100 }, count: { favour: 0, against: 0, abstain: abst.count },
    totalVotes: t.totalVotes, quorumCount: t.quorumCount, quorumNeeded, eligible,
    writeIns: t.writeIns, flags: t.flags, rule: copyRule(rule),
  };
}
// Who goes into a run-off of a saved choice result, or null when it has none.
// "More than half" not reached ("noMajority"): the leader plus every option
// level with second place, so a tie for second is never broken by the order
// the options were typed (F27, voting-23). Options keep the result's ranked
// order. tiedFor: the options level in second place, when more than one.
export function runoffPick(poll) {
  const r = poll && poll.result;
  if (!r || r.kind !== "choice" || r.outcome !== "noMajority") return null;
  const opts = (r.options || []).filter((o) => units(o.weight) > 0);
  if (opts.length < 2) return null;
  const second = units(opts[1].weight);
  const tiedFor = opts.slice(1).filter((o) => units(o.weight) === second).map((o) => o.id);
  return { ids: [opts[0].id, ...tiedFor], seats: 1, kept: [], tiedFor: tiedFor.length > 1 ? tiedFor : [] };
}
// The options typed for a question or election (one per line), checked
// (voting-23). Returns { problem } or { labels, seats }. Each label is cleaned
// (NFKC, every run of spaces, non-breaking ones too, made one space, ends
// trimmed) and the cleaned label is what is stored.
// - A line meaning abstain is refused: every ballot already has the built-in
//   Abstain, and a typed one would count as a real answer (F94). "No vote" is
//   refused only as a candidate: in a question it can be a real answer (it is
//   the name of a voting category).
// - Two lines for one candidate are refused (F170): for an election the key is
//   nameKey ("Dr. Smith", "Dr Smith" and "Smith, John" / "John Smith" are one);
//   a question compares case and spaces only, so "1.5 hours" and "15 hours" stay.
const ABSTAIN_LINES = new Set(["abstain", "abstention", "abstaining", "i abstain"]);
function cleanOptionLabel(l) {
  return String(l || "").normalize("NFKC").replace(/\s+/g, " ").trim();
}
export function checkChoiceOptions(text, seats, style) {
  const election = style === "election";
  const word = election ? "candidates" : "options";
  const labels = String(text || "").split(/\r?\n/).map(cleanOptionLabel).filter(Boolean);
  const n = Number(seats);
  if (labels.length < 2 || labels.length > 20) return { problem: `Type 2 to 20 ${word}, one per line.` };
  if (labels.some((l) => l.length > 120)) return { problem: `Each of the ${word} can be up to 120 characters.` };
  const plain = (l) => l.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const abstains = (l) => ABSTAIN_LINES.has(l) || (election && l === "no vote");
  if (labels.some((l) => abstains(plain(l)))) return { problem: "Every ballot already has an Abstain button. Remove the Abstain line." };
  const keyOf = (l) => (election && nameKey(l)) || l.toLowerCase();
  const seen = new Map();
  for (const l of labels) {
    const k = keyOf(l);
    if (seen.has(k)) {
      const first = seen.get(k);
      return { problem: election ? `"${first}" and "${l}" look like the same candidate. Keep one.` : `"${first}" and "${l}" are the same option. Keep one.` };
    }
    seen.set(k, l);
  }
  if (!Number.isInteger(n) || n < 1 || n > labels.length - 1)
    return { problem: election ? "Seats must be fewer than the number of candidates." : "People must be able to pick at least 1, and fewer than all the options." };
  return { labels, seats: n };
}
// "Dr A and Dr B", "Dr A, Dr B and Dr C".
export function andList(xs) { return xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`; }
function choiceWords(r) {
  const label = (id) => ((r.options || []).find((o) => o.id === id) || {}).label || id;
  const election = r.style === "election";
  switch (r.outcome) {
    case "decided": return `${election ? "Elected" : "Chosen"}: ${(r.winners || []).map(label).join(", ")}`;
    case "tie": return (r.winners || []).length || (r.seats || 1) > 1
      ? `Tie for the last seat: ${andList((r.tied || []).map(label))}` : `Tie for first place: ${andList((r.tied || []).map(label))}`;
    case "noMajority": return `No option has more than half. ${label((r.options || [])[0] && r.options[0].id)} leads.`;
    case "none": return "No choice made";
    case "noq": return "No quorum";
    default: return "";
  }
}

// The words for an outcome, always from the result's own rule (never today's
// settings). audience: "console" (present tense) or "voter" / "record" (past).
export function outcomeWords(result, audience = "voter") {
  if (result && result.kind === "choice") return choiceWords(result);
  const now = audience === "console";
  const r = (result && result.rule) || LEGACY_RULE;
  const two = r.threshold === "twoThirds";
  switch (result && result.outcome) {
    case "pass": return now ? "Passes" : "Passed";
    case "fail":
      if (two && result.weight && units(result.weight.favour) + units(result.weight.against) === 0)
        return now ? "Does not pass: no points for or against" : "Did not pass: no points for or against";
      if (two) return now ? "Does not pass (needs two-thirds)" : "Did not pass (needed two-thirds)";
      return now ? "Does not pass" : "Did not pass";
    case "tie": return r.tieRule === "fails" ? "Tie: does not pass" : "Tie";
    case "noq": return now ? "No quorum: cannot pass" : "No quorum";
    default: return "";
  }
}
// The verdict style (pass | fail | tie | noq) for an outcome. A motion's tie
// under "Tie: does not pass" has the fail style (voting-23): its words say it
// did not pass. The words themselves are unchanged, so saved records keep them.
export function outcomeKind(result) {
  const o = result && result.outcome;
  if (o === "tie" && result.kind !== "choice" && result.rule && result.rule.tieRule === "fails") return "fail";
  return o === "pass" || o === "decided" ? "pass" : o === "fail" || o === "none" ? "fail" : o === "tie" || o === "noMajority" ? "tie" : "noq";
}

// ---- times -------------------------------------------------------------------
// A stored time as milliseconds (Firestore Timestamp, the test stub's plain
// copy, or a number), or null when missing or still pending.
export function tsMillis(t) {
  if (t === null || t === undefined) return null;
  if (typeof t === "number") return t;
  if (typeof t.toMillis === "function") return t.toMillis();
  if (typeof t.seconds === "number") return t.seconds * 1000 + Math.floor((t.nanoseconds || 0) / 1e6);
  return null;
}
export function sameTime(a, b) { return tsMillis(a) === tsMillis(b); }
// "12:14" in the device's local time.
// One formatter, made once (voting-22): the console shows two times per motion
// row. The same words as toLocaleTimeString with these options.
let clockFormat = null;
export function clockTime(t) {
  const ms = tsMillis(t);
  if (ms === null) return "";
  if (!clockFormat) clockFormat = new Intl.DateTimeFormat([], { hour: "numeric", minute: "2-digit" });
  return clockFormat.format(new Date(ms));
}
// The ED's time zone. Every stored or compared date (past results, the board's
// day, today's meeting, "Earlier motions") is the calendar date there, so two
// laptops in different zones agree (voting-22). Clock times on screen
// (clockTime) stay in the device's own zone.
export const ED_TIME_ZONE = "America/Toronto";
let edDateFormat;
function edDateParts(d) {
  if (edDateFormat === undefined) {
    try {
      edDateFormat = new Intl.DateTimeFormat("en-CA", { timeZone: ED_TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit" });
    } catch (e) { edDateFormat = null; }
  }
  if (!edDateFormat) return null;
  try {
    const p = Object.fromEntries(edDateFormat.formatToParts(d).map((x) => [x.type, x.value]));
    return p.year && p.month && p.day ? p : null;
  } catch (e) { return null; }
}
// Calendar date YYYY-MM-DD of a stored time, in the ED's zone (a browser that
// cannot work that out uses the device's own date).
export function localDate(t) {
  const ms = tsMillis(t);
  if (ms === null) return "";
  const d = new Date(ms);
  const p = edDateParts(d);
  if (p) return `${p.year}-${p.month}-${p.day}`;
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
// A time with its day when that was not today (voting-22): "7:40 PM" today,
// "Fri, Dec 11, 7:40 PM" on another day, with the year when it was another
// year. The day is the ED's (localDate), the time the device's (clockTime).
export function dayTime(t, now = Date.now()) {
  const ms = tsMillis(t);
  if (ms === null) return "";
  const d = localDate(ms), today = localDate(now);
  if (d === today) return clockTime(ms);
  const [y, m, day] = d.split("-").map(Number);
  const date = new Date(y, m - 1, day).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric",
    ...(d.slice(0, 4) === today.slice(0, 4) ? {} : { year: "numeric" }) });
  return `${date}, ${clockTime(ms)}`;
}

// ---- order ---------------------------------------------------------------------
// Everywhere motions are listed or numbered: by meeting date (a motion with no
// meeting uses the date it was added), then agenda order, then closing time,
// then when it was added. meetings: { id: { date } } (optional).
export function sortMotions(polls, meetings) {
  const m = meetings || {};
  const dateOf = (p) => (p.meetingId && m[p.meetingId] && m[p.meetingId].date) || localDate(p.createdAt) || "";
  const num = (x) => (x === null || x === undefined ? Infinity : x);
  return [...polls].sort((a, b) =>
    dateOf(a).localeCompare(dateOf(b))
    || (a.order || 0) - (b.order || 0)
    || num(tsMillis(a.closedAt)) - num(tsMillis(b.closedAt))
    || num(tsMillis(a.createdAt)) - num(tsMillis(b.createdAt)));
}

// ---- the roster document as it arrives (voting-23) -----------------------------
// config/roster made safe to read: four maps with no built-in keys (a key such
// as "constructor" is only there if stored), each keeping only values of the
// kind the console writes. groups: text up to 20 characters ("1", "2",
// "courtesy"); added: { name } with a name in text (trimmed, at most 200);
// removed: true or false; writeins: an object, its name made text (the key if
// it has none). Anything else, only possible by hand, is left out, so one bad
// entry never empties the phones' list or stops a close. Every value the
// console writes passes unchanged. skipped (optional): gets "added/<key>" and
// so on for each entry left out.
export function cleanRoster(d, skipped = []) {
  const src = d && typeof d === "object" ? d : {};
  const map = (k) => (src[k] && typeof src[k] === "object" && !Array.isArray(src[k]) ? src[k] : {});
  const out = { groups: Object.create(null), added: Object.create(null), removed: Object.create(null), writeins: Object.create(null) };
  const keep = (k, slug, v) => { if (v === undefined) skipped.push(`${k}/${slug}`); else out[k][slug] = v; };
  Object.keys(map("groups")).forEach((slug) => {
    const g = src.groups[slug];
    keep("groups", slug, typeof g === "string" && g.length <= 20 ? g : undefined);
  });
  Object.keys(map("added")).forEach((slug) => {
    const a = src.added[slug];
    const name = a && typeof a === "object" && typeof a.name === "string" ? a.name.trim().slice(0, 200) : "";
    keep("added", slug, name ? (name === a.name ? a : { ...a, name }) : undefined);
  });
  Object.keys(map("removed")).forEach((slug) => {
    const r = src.removed[slug];
    keep("removed", slug, typeof r === "boolean" ? r : undefined);
  });
  Object.keys(map("writeins")).forEach((slug) => {
    const w = src.writeins[slug];
    if (!w || typeof w !== "object" || Array.isArray(w)) { keep("writeins", slug, undefined); return; }
    keep("writeins", slug, typeof w.name === "string" ? w : { ...w, name: w.name == null ? slug : String(w.name) });
  });
  return out;
}

// ---- pasting the physician list (voting upgrade, step 3) -----------------------
// Category words people use: Full / Full vote / 1 / Group 1; Half / Half vote /
// 2 / Group 2; No vote / Courtesy / 0.
const CAT_WORDS = {
  "full": "1", "full vote": "1", "1": "1", "group 1": "1", "group1": "1",
  "half": "2", "half vote": "2", "2": "2", "group 2": "2", "group2": "2", "0.5": "2",
  "no vote": "courtesy", "courtesy": "courtesy", "0": "courtesy", "none": "courtesy",
};
// Hyphens and underscores read as spaces (voting-23): "Half-vote", "full_vote".
export function categoryWord(w) {
  const k = String(w || "").trim().toLowerCase().replace(/[-_]/g, " ").replace(/\s+/g, " ");
  return Object.prototype.hasOwnProperty.call(CAT_WORDS, k) ? CAT_WORDS[k] : null;
}
// Same surname, and the first names are related: one starts the other (Pat /
// Patricia), or a given name of one is among the other's given names (Omar
// Kit / Kit, voting-23). Likely one person. Accents folded (voting-23):
// "Zoé" and "Zoe" are one first name.
function looksAlike(a, b) {
  const pa = foldName(a).toLowerCase().split(" "), pb = foldName(b).toLowerCase().split(" ");
  if (pa.length < 2 || pb.length < 2 || pa[pa.length - 1] !== pb[pb.length - 1]) return false;
  const fa = pa[0], fb = pb[0];
  if (fa !== fb && fa.length >= 3 && fb.length >= 3 && (fa.startsWith(fb.slice(0, 3)) || fb.startsWith(fa.slice(0, 3)))) return true;
  const ga = pa.slice(0, -1), gb = pb.slice(0, -1);
  return pa.join(" ") !== pb.join(" ") && ga.some((w) => w.length >= 2 && gb.includes(w));
}

// ---- one person, however the name is typed (voting-23, G5) ----------------------
// A listed physician may type "Dr. Pat Example" or "Example, Pat" (as the
// hospital's sheets write it). These find the listed person, so nobody votes
// as a new name worth 0 points or is added a second time.
// The name as it is meant: spaces collapsed, "Last, First" turned round, and a
// leading title (Dr, Dr., Doctor) dropped when a name follows it.
// A suffix after a comma ("Pat Example, Jr.") is not a first name.
const TITLE = /^(dr\.?|doctor)\s+(?=\S)/i;
const SUFFIX = /^(jr|sr|ii|iii|iv|md|phd)\.?$/i;
export function tidyPersonName(n) {
  let s = String(n || "").replace(/\s+/g, " ").trim().replace(TITLE, "");
  const m = /^([^,]+),\s*(.+)$/.exec(s);
  if (m && !SUFFIX.test(m[2].trim())) s = `${m[2].trim()} ${m[1].trim()}`.replace(TITLE, "");
  return s;
}
// For comparing names only (never stored): the tidied name with accents
// folded, lowercased, apostrophes and periods dropped, other marks a space.
// "Dr. Hélène Côté", "Côté, Hélène" and "helene cote" are one key.
export function nameKey(n) {
  return foldName(tidyPersonName(n)).toLowerCase().replace(/['’‘.]/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();
}
// The phone's name search: every typed word starts some word of the name
// ("exa pa", "Example, Pat", "Dr Example"), accents, punctuation and a
// leading "Dr" ignored. A plain part of the name still matches ("ample").
export function nameMatches(query, name) {
  const fold = (t) => foldName(t).toLowerCase().replace(/\s+/g, " ");
  const q = String(query || "").trim();
  if (!q) return true;
  if (fold(name).includes(fold(q))) return true;
  const words = (t) => foldName(t).toLowerCase().replace(/['’‘.]/g, "").split(/[^a-z0-9]+/).filter(Boolean);
  const typed = words(q);
  if (typed.length > 1 && (typed[0] === "dr" || typed[0] === "doctor")) typed.shift();
  if (typed.length === 1 && (typed[0] === "dr" || typed[0] === "doctor")) return true;
  const have = words(name);
  return typed.every((w) => have.some((h) => h.startsWith(w)));
}
// Listed people a typed name probably means, likeliest first: the same key,
// the same words in another order, the same first and last word (a middle
// name left out), looksAlike (same surname, first names share their first
// three letters: Meg and Megan, or a given name in common: Omar Kit and Kit),
// or the same first name and a surname one
// letter off (a typo: Exampel and Example). roster: [{ name, slug, ... }].
function oneOff(a, b) {
  if (a === b || Math.abs(a.length - b.length) > 1 || Math.min(a.length, b.length) < 4) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  if (a.length === b.length) return a.slice(i + 1) === b.slice(i + 1)
    || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));   // two letters swapped
  return a.length > b.length ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
}
export function likelyPeople(name, roster) {
  const key = nameKey(name);
  if (!key) return [];
  const words = key.split(" ");
  const sorted = words.slice().sort().join(" ");
  const tidy = tidyPersonName(name);
  const rank = (p) => {
    const k = nameKey(p.name);
    if (k === key) return 0;
    const w = k.split(" ");
    if (w.slice().sort().join(" ") === sorted) return 1;
    if (words.length >= 2 && w.length >= 2 && w[0] === words[0] && w[w.length - 1] === words[words.length - 1]) return 2;
    if (looksAlike(p.name, tidy)) return 3;
    if (words.length >= 2 && w.length >= 2 && w[0] === words[0] && oneOff(w[w.length - 1], words[words.length - 1])) return 4;
    return -1;
  };
  return (roster || []).map((p) => ({ p, r: rank(p) })).filter((x) => x.r >= 0)
    .sort((a, b) => a.r - b.r || String(a.p.name).localeCompare(String(b.p.name))).map((x) => x.p);
}

// ---- reading one pasted line (voting-23, G73) -------------------------------------
// A line's fields: split on tabs (a copy from Excel or Google Sheets), or else
// on commas the CSV way (a field in double quotes may hold commas, and ""
// inside it is one quote mark). Each field trimmed, with its surrounding
// quote marks taken off.
function unquote(f) {
  const t = String(f).trim();
  return t.length >= 2 && t[0] === '"' && t[t.length - 1] === '"' ? t.slice(1, -1).replace(/""/g, '"').trim() : t;
}
function splitLine(line) {
  if (line.includes("\t")) return line.split("\t").map(unquote);
  const out = [];
  let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) {
      if (ch !== '"') cur += ch;
      else if (line[i + 1] === '"') { cur += '"'; i++; }
      else q = false;
    } else if (ch === '"' && !cur.trim()) { q = true; cur = ""; }
    else if (ch === ",") { out.push(cur.trim()); cur = ""; }
    else cur += ch;
  }
  out.push(cur.trim());
  return out;
}
// A header row (line 1 only), such as the console's own roster file's
// "Name,Category,Points per vote".
const HEADER = /^(name|names|physician|physicians|full name)$/i;
const UNCATEGORIZED = /^uncategori[sz]ed$/i;
// Credentials after a name ("Pat Example MD FRCPC", "Example, Pat, M.D.") are
// left out, so they are never read as a first name. "DO" only in capitals (Do
// is also a surname).
const CREDENTIAL = /^(md|frcpc|frcp|ccfp|ccfp\(em\)|ccfp-em|phd|msc|mph|mbbs|facep)$/i;
const isCredential = (w) => { const k = w.replace(/\./g, ""); return k === "DO" || CREDENTIAL.test(k); };
// The name as it is meant: credentials taken off the end of each comma part
// (a part made only of credentials goes), then tidyPersonName (a leading Dr,
// "Last, First" turned round).
function cleanName(n) {
  const parts = String(n || "").split(",").map((part) => {
    const w = part.trim().split(/\s+/).filter(Boolean);
    while (w.length && isCredential(w[w.length - 1])) w.pop();
    return w.join(" ");
  }).filter(Boolean);
  return tidyPersonName(parts.join(", "));
}
// A new name that is likely a piece of one (a cell split over two lines, a
// lone word): not added, the Admin checks it. Why, or null.
function oddNewName(name) {
  if (/["“”]/.test(name)) return "it has a quote mark";
  if (!name.includes(" ")) return "only one word";
  if (name.length < 5) return "too short";
  return null;
}

// Read a pasted list (from Excel: two columns; or lines "Name, category") and
// compare it with the list in use. roster: [{ name, slug, group }] (today's
// list, removed people left out). same: { pastedSlug: existingSlug | "new" }
// answers to "same person?". removed (voting-23, optional): [{ name, slug,
// group }], the removed people with their stored category. Returns the preview:
//   added [{name, slug, group}], changed [{name, slug, from, to}], unchanged [names],
//   missing [{name, slug}] (in the list but not pasted), problems [{line, text, kind, ...}],
//   restored [{name, slug, before, to}] (removed people pasted again: back on
//   the list; with no category pasted, their old one),
//   held [{name, slug}] and open (voting-23): listed people an unanswered
//   "same person?" points at, and how many questions are unanswered. Held
//   people are never in missing, so "Also remove" cannot take them off.
//   notes (voting-23): how many lines had columns after the category (points,
//   notes), which are not read.
// How a line is read (voting-23, G73): a tab line is name, category (more
// columns are notes); a comma line is name fields, then the first field that is
// a category word, then notes. Line 1 may be a header. Credentials and a
// leading Dr are left out. Problem kinds: "unclear" (not understood), "twice"
// (listed twice), "kept" (a listed physician on a line not fully understood:
// left as is, never missing), "alike" (same person?), "taken" (the person a
// "Same person" answer points at has their own line), "check" (a new name that
// looks like a piece of one), "nocat" (a new name with no category).
// Two passes (voting-23, G74): first every line that names a listed (or
// removed) physician exactly, then the rest in line order, so a "same
// person?" question only ever points at someone not already matched.
export function parseRoster(text, roster, same = {}, removed = []) {
  const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const out = { added: [], changed: [], unchanged: [], missing: [], problems: [], restored: [], held: [], open: 0, notes: 0, tooMany: lines.length > 300 };
  const gone = Object.create(null);
  (removed || []).forEach((p) => { gone[p.slug] = p; });
  (removed || []).forEach((p) => { const k = slugify(p.name); if (!gone[k]) gone[k] = p; });
  // Keys as slugify gives them (voting-23, accents folded, the same rule as the
  // phone's write-in and Add); a name stored under its key from before
  // (legacySlug) is found by its name too, so it is never added twice. The
  // same nameKey (punctuation, case) is the same person too (voting-23).
  // No built-in keys (voting-23): a pasted "Constructor" is a new name.
  const bySlug = Object.create(null), byKey = Object.create(null);
  roster.forEach((p) => { bySlug[p.slug] = p; });
  roster.forEach((p) => { const k = slugify(p.name); if (!bySlug[k]) bySlug[k] = p; });
  roster.forEach((p) => { const k = nameKey(p.name); if (k && !byKey[k]) byKey[k] = p; });
  const listed = (n) => (n ? bySlug[personSlug(n)] || bySlug[slugify(n)] || byKey[nameKey(n)] || null : null);
  const find = (raw) => listed(tidyPersonName(raw)) || listed(cleanName(raw));
  const seen = Object.create(null);   // slug -> the line number that has them
  const answer = (k) => (same && Object.prototype.hasOwnProperty.call(same, k) ? same[k] : undefined);
  const problem = (r, kind, msg, more) => out.problems.push({ line: r.no, text: r.line, kind, msg, ...(more || {}) });
  const match = (r, target, cat) => {
    seen[target.slug] = r.no;
    if (cat && cat !== target.group) out.changed.push({ name: target.name, slug: target.slug, from: target.group, to: cat });
    else out.unchanged.push(target.name);
  };
  const rest = [];
  // Pass 1.
  lines.slice(0, 300).forEach((line, i) => {
    const r = { no: i + 1, line };
    const f = splitLine(line);
    if (i === 0 && HEADER.test(f[0])) return;
    let nameFields, catText = "", alts = [];
    if (line.includes("\t")) {
      const cols = f.filter(Boolean);
      nameFields = [cols[0] || ""]; catText = cols[1] || "";
      if (cols.length > 2) out.notes++;
    } else {
      // "Uncategorized" (the roster file's word for an odd stored category)
      // ends the name too, with no category: the person is left as is.
      const k = f.findIndex((x, j) => j > 0 && (categoryWord(x) || UNCATEGORIZED.test(x)));
      if (k > 0) {
        nameFields = f.slice(0, k); catText = UNCATEGORIZED.test(f[k]) ? "" : f[k];
        if (f.slice(k + 1).some(Boolean)) out.notes++;
      } else {
        // No category word: the whole line is the name, or a listed name
        // ("Last, First", or the first field) followed by something unread.
        nameFields = f;
        if (f.length > 2) alts.push({ raw: f.slice(0, 2).join(", "), more: f.slice(2).join(", ") });
        if (f.length > 1) alts.push({ raw: f[0], more: f.slice(1).join(", ") });
      }
    }
    const raw = nameFields.join(", ");
    const name = cleanName(raw);
    const cat = catText ? categoryWord(catText) : null;
    let target = find(raw), more = catText && !cat ? catText : "";
    if (!target) {
      const alt = alts.find((a) => find(a.raw));
      if (alt) { target = find(alt.raw); more = alt.more; }
    }
    if (target) {
      if (seen[target.slug]) { problem(r, "twice", `Listed twice: ${target.name}`); return; }
      if (more) {
        seen[target.slug] = r.no;
        problem(r, "kept", `${target.name}: category not understood ("${more}"), left as is`, { slug: target.slug });
        return;
      }
      match(r, target, cat);
      return;
    }
    if (catText && !cat) { problem(r, "unclear", "Line not understood"); return; }
    const slug = personSlug(name);   // a respelled name's kept key (voting-23)
    if (!slug || !/[a-z]/i.test(foldName(name)) || name.length < 3) { problem(r, "unclear", "Line not understood"); return; }
    const odd = /["“”]/.test(name) ? oddNewName(name) : null;   // before nameProblem, which says "English letters"
    if (odd) { problem(r, "check", `Check this name: ${name} (${odd}), not added`); return; }
    const bad = nameProblem(name, { admin: true });
    if (bad) { problem(r, "unclear", `Line not understood: ${bad}`); return; }
    if (seen[slug]) { problem(r, "twice", `Listed twice: ${name}`); return; }
    seen[slug] = r.no;
    const back = gone[slug];
    if (back) {
      if (seen[back.slug] && back.slug !== slug) { problem(r, "twice", `Listed twice: ${back.name}`); return; }
      seen[back.slug] = r.no;
      out.restored.push({ name: back.name, slug: back.slug, before: back.group, to: cat || back.group });
      return;
    }
    rest.push({ r, name, slug, cat });
  });
  // Pass 2: the lines that named nobody listed.
  const held = Object.create(null);
  rest.forEach(({ r, name, slug, cat }) => {
    const ans = answer(slug);
    if (ans && ans !== "new" && bySlug[ans]) {
      const t = bySlug[ans];
      if (seen[t.slug]) { problem(r, "taken", `${t.name} is already on line ${seen[t.slug]}: ${name} is not added`); return; }
      match(r, t, cat);
      return;
    }
    if (ans !== "new") {
      const alike = likelyPeople(name, roster.filter((p) => !seen[p.slug]))[0];
      if (alike) {
        out.open++;
        if (!held[alike.slug]) { held[alike.slug] = true; out.held.push({ name: alike.name, slug: alike.slug }); }
        problem(r, "alike", `Looks like ${alike.name}: same person?`, { slug, other: alike.slug, name });
        return;
      }
    }
    const odd = oddNewName(name);
    if (odd) { problem(r, "check", `Check this name: ${name} (${odd}), not added`); return; }
    if (!cat) { problem(r, "nocat", `No category for a new name: ${name}`); return; }
    out.added.push({ name, slug, group: cat });
  });
  roster.forEach((p) => { if (!seen[p.slug] && !held[p.slug]) out.missing.push({ name: p.name, slug: p.slug }); });
  out.problems.sort((x, y) => x.line - y.line);
  return out;
}

// ---- agendas (voting upgrade, step 4) ---------------------------------------------
// A meeting's motions in agenda order, numbered 1, 2, 2a, 2a.1, 3: main motions
// by `order`, each followed by its amendments (`amends` = the motion they
// change), each followed by amendments to that amendment. The console adds
// two levels at most, but older data can hold a deeper one (voting-23): it is
// numbered on (2a.1.1) and never left out. An amendment whose motion is in
// the Trash, or not in the list, is a main motion in its own place. A motion
// still not reached (`amends` that go round in a circle, only possible by
// hand) comes last as a main motion: no motion outside the Trash is ever
// dropped, so none is missing from the Motions tab, phones or the records.
// Returns [{ poll, number, depth, parent }] (motions in the Trash left out, and
// archived drafts: they have no number).
// EVERY CALLER MUST PASS THE MEETING'S FULL LIST, Trash and Archived included:
// a saved number in the Trash or under Archived is still reserved, and a
// list without them would hand that number to a draft.
//
// Kept numbers (voting-21). Once a motion opens, the number saved then
// (`number`, written by db.js openPoll) is its number everywhere, for good. A
// motion that has not opened, but has an opened amendment, keeps that
// amendment's number cut to its own level ("3a" keeps "3"). Every saved number
// in the meeting, Trash and Archived included, is reserved. Drafts are
// numbered in agenda order: each takes the next number at its level that no
// motion holds and no earlier row shows, so a draft may skip a number or show
// out of sequence (1, 3, 2). Older data with one saved number used twice
// keeps it for the first on the agenda; the second walks on (and the console
// saves its new number: numbersToSave).
const letters = (i) => (i < 26 ? String.fromCharCode(97 + i) : letters(Math.floor(i / 26) - 1) + String.fromCharCode(97 + (i % 26)));
// The number of the motion at level `depth` above a deeper number: level 0
// "2" in "2a" or "2a.1", level 1 "2a" in "2a.1", level 2 "2a.1" in "2a.1.1".
const ABOVE = [/^(\d+)[a-z]/, /^(\d+[a-z]+)\./];
const above = (depth) => ABOVE[depth] || new RegExp(`^(\\d+[a-z]+(?:\\.\\d+){${depth - 1}})\\.`);
const savedNum = (p) => (typeof p.number === "string" && p.number ? p.number : null);
export function agendaOrder(polls) {
  const kidsAll = (id) => polls.filter((x) => x.amends === id);
  // Held: opened (open or closed), a saved number, or an opened amendment
  // below it (Trash included). A held motion keeps its number when archived;
  // an archived draft has none.
  const heldBelow = (id, seen = new Set()) => kidsAll(id).some((k) => !seen.has(k.id) && (seen.add(k.id), savedNum(k) || heldBelow(k.id, seen)));
  const held = (p) => (p.status && p.status !== "draft") || !!savedNum(p) || heldBelow(p.id);
  const list = polls.filter((p) => !p.deleted && (!p.archived || held(p)));
  const ids = new Set(list.map((p) => p.id));
  const byOrder = (a, b) => (Number(a.order) || 0) - (Number(b.order) || 0)
    || (tsMillis(a.createdAt) ?? 0) - (tsMillis(b.createdAt) ?? 0) || String(a.id).localeCompare(String(b.id));
  const kids = (id) => list.filter((p) => p.amends === id).sort(byOrder);
  // Every saved number, and the numbers of the motions above each, is taken.
  const taken = new Set();
  polls.forEach((p) => {
    const s = savedNum(p);
    if (!s) return;
    taken.add(s);
    for (let d = 0, m; (m = above(d).exec(s)); d++) taken.add(m[1]);
  });
  // `seen`: each motion is looked at once, so `amends` in a circle end.
  const kept = (p, depth, seen = new Set([p.id])) => {
    const own = savedNum(p);
    if (own) return own;
    for (const k of kidsAll(p.id).sort(byOrder)) {
      if (seen.has(k.id)) continue;
      seen.add(k.id);
      const m = above(depth).exec(kept(k, depth + 1, seen) || "");
      if (m) return m[1];
    }
    return null;
  };
  const shown = new Set();
  // fmt(i): the i-th number at this level; at(n): its index, or -1 if not of this level.
  const level = (items, depth, fmt, at) => {
    let i = 0;
    return items.map((p) => {
      let n = kept(p, depth);
      if (n && shown.has(n)) n = null;          // older data: a kept number already shown walks on
      if (n) i = Math.max(i, at(n) + 1);
      else { while (taken.has(fmt(i)) || shown.has(fmt(i))) i += 1; n = fmt(i); i += 1; }
      shown.add(n);
      return [p, n];
    });
  };
  const idx = (s) => { let v = 0; for (const c of s) v = v * 26 + (c.charCodeAt(0) - 96); return v - 1; };
  const out = [];
  const reached = new Set();
  // A level's motions are numbered together, then each is followed by its
  // own amendments: 2a, 2b under 2 (letters), 2a.1, 2a.2 under 2a and so on
  // down (dots).
  const under = (p, n, depth) => {
    const ks = kids(p.id).filter((k) => !reached.has(k.id));
    ks.forEach((k) => reached.add(k.id));
    const fmt = depth === 0 ? (j) => n + letters(j) : (k) => `${n}.${k + 1}`;
    const at = depth === 0
      ? (x) => (x.startsWith(n) && /^[a-z]+$/.test(x.slice(n.length)) ? idx(x.slice(n.length)) : -1)
      : (x) => (x.startsWith(n + ".") && /^\d+$/.test(x.slice(n.length + 1)) ? Number(x.slice(n.length + 1)) - 1 : -1);
    level(ks, depth + 1, fmt, at).forEach(([k, kn]) => {
      out.push({ poll: k, number: kn, depth: depth + 1, parent: p.id });
      under(k, kn, depth + 1);
    });
  };
  const mains = (items) => {
    items.forEach((p) => reached.add(p.id));
    level(items, 0, (i) => String(i + 1), (n) => (/^\d+$/.test(n) ? Number(n) - 1 : -1)).forEach(([m, n]) => {
      out.push({ poll: m, number: n, depth: 0, parent: null });
      under(m, n, 0);
    });
  };
  mains(list.filter((p) => !p.amends || !ids.has(p.amends)).sort(byOrder));
  // Never dropped: one not reached above comes last, as a main motion.
  for (const p of list.filter((x) => !reached.has(x.id)).sort(byOrder)) if (!reached.has(p.id)) mains([p]);
  return out;
}
export function agendaNumbers(polls) {
  const out = {};
  agendaOrder(polls).forEach((r) => { out[r.poll.id] = r.number; });
  return out;
}
// A motion and every amendment below it: ids, top first.
export function groupIds(polls, id) {
  const ids = [id];
  for (let i = 0; i < ids.length; i++) polls.filter((p) => p.amends === ids[i] && !ids.includes(p.id)).forEach((p) => ids.push(p.id));
  return ids;
}
// Has any motion of this group (the motion and every amendment below it,
// Trash included) been opened? Its results belong to the meeting it was voted
// in, so the group never moves to another meeting (voting-21).
export function groupOpened(polls, id) {
  const byId = Object.fromEntries(polls.map((p) => [p.id, p]));
  return groupIds(polls, id).some((k) => byId[k] && byId[k].status && byId[k].status !== "draft");
}
// The motions of a group that leave a meeting left open from an earlier day
// (voting-21): the whole group when nothing in it was opened, else none (it
// stays with that day's records and opens there). Returns ids, top first.
export function draftsToMove(polls, topId) {
  return groupOpened(polls, topId) ? [] : groupIds(polls, topId);
}
// The amendments of a motion that passed (voting-22): a saved "pass" result,
// not in the Trash, not replaced by a re-vote. For a re-vote copy, also the
// amendments of the motion it re-votes (and so on back) that passed after
// that motion opened: its wording, copied from the original, never had them.
// One voted before the original opened was put in its wording then.
// Returns the amendments, by their place on the agenda.
export function passedAmendments(polls, id) {
  const byId = Object.fromEntries(polls.map((p) => [p.id, p]));
  const passed = (a) => !a.deleted && !a.supersededBy && a.result && a.result.outcome === "pass";
  const out = polls.filter((a) => a.amends === id && passed(a));
  const seen = new Set([id]);
  let anc = byId[id] && byId[id].revoteOf ? byId[byId[id].revoteOf] : null;
  while (anc && !seen.has(anc.id)) {
    seen.add(anc.id);
    const opened = tsMillis(anc.openedAt);
    const from = anc;
    polls.filter((a) => a.amends === from.id && passed(a) && !(opened && tsMillis(a.closedAt) && tsMillis(a.closedAt) < opened))
      .forEach((a) => out.push(a));
    anc = anc.revoteOf ? byId[anc.revoteOf] : null;
  }
  return out.sort((x, y) => (Number(x.order) || 0) - (Number(y.order) || 0));
}
// Agenda numbers to save (voting-21): opened motions in a meeting (open or
// closed, not in the Trash) whose number on the agenda is not the one saved.
// That is a motion with none (closed in Earlier motions, then moved into a
// meeting by an older console) and the second holder of a number saved twice
// by older data. Saving them keeps what is shown and fixes it for good.
// Returns [{ id, number, was }] (`was`: the old saved number, or null).
export function numbersToSave(polls) {
  const byMeeting = {};
  polls.forEach((p) => { if (p.meetingId) (byMeeting[p.meetingId] = byMeeting[p.meetingId] || []).push(p); });
  const out = [];
  Object.values(byMeeting).forEach((list) => {
    const nums = agendaNumbers(list);
    list.forEach((p) => {
      if (p.deleted || (p.status !== "open" && p.status !== "closed")) return;
      const n = nums[p.id];
      if (n && n !== savedNum(p)) out.push({ id: p.id, number: n, was: savedNum(p) });
    });
  });
  return out;
}
// The highest `order` at one level of a meeting's agenda (meetingId null:
// motions in no meeting), or -1 (voting-21, fix round 4). With no `amends`, or
// one not in that meeting, the main level: every motion agendaOrder numbers as
// a main motion, including an amendment that moved on without its motion.
// Trashed motions count too, so a restored one never shares a place.
// Whatever is added at max + 1 comes last.
export function agendaEnd(polls, meetingId, amends) {
  const here = polls.filter((p) => (meetingId ? p.meetingId === meetingId : !p.meetingId));
  const shown = new Set(here.filter((p) => !p.deleted).map((p) => p.id));
  const level = amends && shown.has(amends)
    ? here.filter((p) => p.amends === amends)
    : here.filter((p) => !p.amends || !shown.has(p.amends));
  return level.reduce((mx, p) => Math.max(mx, Number(p.order) || 0), -1);
}

// Read a pasted agenda: one motion per line. Leading numbering and bullets
// ("1.", "2)", "a.", "-", "*") are removed; a line starting with "Amendment"
// amends the motion above it, "Amendment to the amendment" the amendment above
// that. Blank lines are ignored; up to 50 lines.
// Returns { rows: [{ text, depth, parent (row index), number, problem }], tooMany }.
export function parseAgenda(text) {
  const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const rows = [];
  let lastMain = -1, lastAmend = -1, mains = 0, amendCount = 0, subCount = 0;
  lines.slice(0, 50).forEach((raw) => {
    let t = raw.replace(/^(?:\(?(?:\d+|[a-zA-Z])[.)]|[-*•])\s+/, "").trim();
    let depth = 0;
    if (/^amendment to the amendment\b/i.test(t)) depth = 2;
    else if (/^amendment\b/i.test(t)) depth = 1;
    const row = { text: t, depth, parent: null, number: "", problem: null };
    if (t.replace(/^amendment( to the amendment)?\b[:\s-]*/i, "").length < 3) row.problem = "Too short";
    if (depth === 0) {
      mains += 1; amendCount = 0; lastMain = rows.length; lastAmend = -1;
      row.number = String(mains);
    } else if (depth === 1) {
      if (lastMain < 0) row.problem = row.problem || "Amendment with no motion above it";
      else { row.parent = lastMain; row.number = rows[lastMain].number + letters(amendCount); amendCount += 1; subCount = 0; lastAmend = rows.length; }
    } else {
      if (lastAmend < 0) row.problem = row.problem || "Amendment to an amendment with no amendment above it";
      else { row.parent = lastAmend; subCount += 1; row.number = `${rows[lastAmend].number}.${subCount}`; }
    }
    rows.push(row);
  });
  return { rows, tooMany: lines.length > 50 };
}
// Today's date in the ED's zone as YYYY-MM-DD (meeting dates are local text,
// so time zones never shift them).
export function todayLocal() { return localDate(Date.now()); }

// ---- vote receipts (voting upgrade, step 7) ------------------------------------------
// A short code made from the motion, the name, what was recorded and how many
// times it was changed. The phone keeps the code it got; leadership sees the
// same code next to that ballot, worked out from the stored ballot, so nothing
// extra is stored. If they differ, the vote under that name was changed by
// someone else (or something went wrong). It shows what was recorded under a
// name; it does not prove who tapped, and it is not secret.
// Since voting-23 the code is "7F3KQ-M2XHC": the first five characters are the
// code earlier releases showed (receiptCode, kept as it was, so receipts and
// records from before still line up), the last five come from a second,
// separate hash of the same things (picks in sorted order). A different ballot
// with the same full code would take about 2^50 tries, and the phone also
// compares the choice and picks it recorded (vote.js checkMyVote).
const RECEIPT_ABC = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";   // no 0, O, 1 or I
export function receiptCode(pollId, slug, choice, picks, submissionCount) {
  const what = choice === "pick" ? `pick:${(picks || []).join(",")}` : String(choice);
  const s = `${pollId}|${slug}|${what}|${submissionCount || 1}`;
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  let out = "";
  for (let i = 0; i < 5; i++) { out += RECEIPT_ABC[h & 31]; h >>>= 5; }
  return out;
}
export function ballotReceipt(pollId, v) { return receiptCode(pollId, v.slug, v.choice, v.picks, v.submissionCount); }
// 53 bits from two 32-bit lanes (cyrb53 style), separate from receiptCode's hash.
function hash53(s) {
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761); h2 = Math.imul(h2 ^ c, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return 4294967296 * (2097151 & h2) + (h1 >>> 0);
}
// The full receipt (voting-23): the old five characters, a hyphen, five more.
export function receiptCodeFull(pollId, slug, choice, picks, submissionCount) {
  const what = choice === "pick" ? `pick:${(Array.isArray(picks) ? [...picks].map(String).sort() : []).join(",")}` : String(choice);
  let n = hash53(`${pollId}|${slug}|${what}|${submissionCount || 1}`);
  let tail = "";
  for (let i = 0; i < 5; i++) { tail += RECEIPT_ABC[n % 32]; n = Math.floor(n / 32); }
  return `${receiptCode(pollId, slug, choice, picks, submissionCount)}-${tail}`;
}
export function ballotReceiptFull(pollId, v) { return receiptCodeFull(pollId, v.slug, v.choice, v.picks, v.submissionCount); }
// Does a code a phone kept belong to this stored ballot? A five-character code
// (a phone of an earlier release) is the old code; an eleven-character one is
// the full code. Anything else, an empty or cut-short code included, is not.
export function receiptMatches(code, pollId, v) {
  if (typeof code !== "string" || !v || typeof v !== "object") return false;
  if (code.length === 5) return code === ballotReceipt(pollId, v);
  if (code.length === 11) return code === ballotReceiptFull(pollId, v);
  return false;
}

// The phone's own ballot compared with what this phone sent (voting-21).
// receipt: { choice, picks } kept on the phone; ballot: the stored ballot or
// null; sessionId: this device's id. "ok", "missing" (no ballot under the name
// any more), "changed" (the choice or picks differ) or "shared" (the same
// choice, but another device has also voted under this name).
export function ownBallotState(receipt, ballot, sessionId) {
  if (!receipt) return "ok";
  if (!ballot) return "missing";
  const picks = (x) => JSON.stringify(Array.isArray(x) ? x : []);
  if (ballot.choice !== receipt.choice || picks(ballot.picks) !== picks(receipt.picks)) return "changed";
  if ((Array.isArray(ballot.sessionIds) ? ballot.sessionIds : []).some((s) => s !== sessionId)) return "shared";
  return "ok";
}

// ---- one phone, more than one name (voting-21) -----------------------------------
// entries: [{ slug, name, sessionIds: [device ids], where }] for every ballot
// and check-in of a meeting (where: "motion 2", "check-in", ...). Returns a Map
// from each slug that shares a device id with another name to the list of
// those other names: [{ slug, name, where: [...] }], each name once, in the
// order first seen. A name alone on its devices is not in the Map. Device ids
// are what each phone stored about itself: a claim, like the rest (HONEST LIMITS).
export function sharedDevices(entries) {
  const byDevice = new Map();   // device id -> Map(slug -> { slug, name, where: [] }); Maps, so any id is just a key
  (entries || []).forEach((e) => {
    if (!e || !e.slug) return;
    const ids = Array.isArray(e.sessionIds) ? e.sessionIds : [];
    new Set(ids.filter((s) => typeof s === "string" && s)).forEach((s) => {
      if (!byDevice.has(s)) byDevice.set(s, new Map());
      const names = byDevice.get(s);
      if (!names.has(e.slug)) names.set(e.slug, { slug: e.slug, name: String(e.name || e.slug), where: [] });
      const n = names.get(e.slug);
      if (e.where && !n.where.includes(e.where)) n.where.push(e.where);
    });
  });
  const out = new Map();
  byDevice.forEach((names) => {
    if (names.size < 2) return;
    names.forEach((me, slug) => {
      if (!out.has(slug)) out.set(slug, new Map());
      const others = out.get(slug);
      names.forEach((o, os) => {
        if (os === slug) return;
        if (!others.has(os)) others.set(os, { slug: o.slug, name: o.name, where: [] });
        const x = others.get(os);
        o.where.forEach((w) => { if (!x.where.includes(w)) x.where.push(w); });
      });
    });
  });
  return new Map([...out].map(([slug, others]) => [slug, [...others.values()]]));
}
// "Pat Example (motion 1, check-in); Sam Sample (motion 2)", or "".
export function sharedDeviceWords(list) {
  return (list || []).map((o) => `${o.name}${o.where.length ? ` (${o.where.join(", ")})` : ""}`).join("; ");
}
