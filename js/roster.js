// ============================================================================
//  Starting list. Categories are changed in the Admin console (config/roster).
//  A name's key (slugify(name), "pat-example") is that person's permanent id:
//  their category, a removal, their ballots and the name saved on their phone
//  are stored under it. So:
//    - never take a name out of this file: use the console's Remove (it hides
//      the person and never deletes);
//    - fix a spelling only together with SLUG_KEPT below (new spelling to the
//      old key), or the person splits in two.
//  tests/test_roster_slugs.py checks both.
// ============================================================================

export const GROUP1 = [
  "Adam Kaufman",
  "Alvin Yang",
  "Andrew Shum",
  "Angela Marrocco",
  "Brendan McCullough",
  "Brittany Cameron",
  "Cristina Pastia",
  "David Phillips",
  "David Rosenstein",
  "David Sheps",
  "David Smith",
  "George Porfiris",
  "Jason Lam",
  "Jefferson Hayre",
  "Karen Ho",
  "Kasia Stefanski",
  "Kate Lazier",
  "Kristin Malcolm",
  "Kyle Vojdani",
  "Lingli Ma",
  "Lisa Ballinger",
  "Manpreet Lamba",
  "Marlee Klaiman",
  "Meg Reynolds",
  "Michael Charnish",
  "Muneesh Jha",
  "Nadia Incardona",
  "Rajani Vairavanathan",
  "Ruchi Mohindra",
  "Salvatore Sirna",
  "Tania Philip",
  "Tom Klosek",
  "Walter Himmel",
  "Zachary Hickey",
];

export const GROUP2 = [
  "Aran Balachandran",
  "David Ng",
  "Eileen Cheung",
  "Francis Sem",
  "Indy Sahota",
  "James Fairbairn",
  "Mazen Jazi",
  "Nadia Primiani",
  "Natalie Mamen",
  "Rakesh Kumar",
  "Rey Kishmiri",
  "Rob Soegtrop",
  "Russell Bahar",
  "Santosh Kanjeekal",
];

export const COURTESY = [
  "Adil Shamji",
  "Alex Chan",
  "Alex Florea",
  "Amanda Fitzgibbon",
  "Andrea Lo",
  "Andrew Maeng",
  "Brandon Lam",
  "Dan Tsoy",
  "Diana",
  "Fatemeh Bakhtiari",
  "Fraser Kegel",
  "Henry Becker",
  "Jane Wang",
  "Justin Losier",
  "Lucas Mastropaolo",
  "Luke Kyne",
  "Maria Leis",
  "Matthew Skelly",
  "Nicole Falzone",
  "Nima Farkhani",
  "Rana Kamhawy",
  "Rebecca Chang",
  "Ryan Gotesman",
  "Sara Brade",
  "Sebastian Przech",
  "Vivian Tam",
  "Yusuf Malik",
];

// A respelled name keeps the key of its old spelling (voting-23): the new
// spelling, as it is in the list above, to the old key. For example, after
// "Pat Exampel" is corrected to "Pat Example" above: "Pat Example": "pat-exampel".
// Each key here must be one the person had (tests/roster-slugs.json).
export const SLUG_KEPT = {
};

// ---- derived helpers (no need to edit below) -------------------------------

export const WEIGHTS = { 1: 1, 2: 0.5, courtesy: 0 };

// A name's key (ballots, categories, attendance) is slugify(name): accents are
// folded first (voting-23), so "Hélène Côté" and "Helene Cote" are one key,
// "helene-cote". Every name below is plain English letters, so none of their
// keys changed. A name typed before voting-23 with an accent may be stored
// under the old key (legacySlug: "h-l-ne-c-t"): db.js findPerson still finds it.
const FOLD = { "ß": "ss", "ẞ": "SS", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O",
  "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "TH", "ı": "i" };
export function foldName(name) {
  return String(name || "").normalize("NFKD").replace(/\p{M}/gu, "")
    .replace(/[ßẞæÆœŒøØłŁđĐðÐþÞı]/g, (c) => FOLD[c]);
}
export function legacySlug(name) {
  return String(name || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}
export function slugify(name) {
  return legacySlug(foldName(name));
}
// Why a typed name cannot be taken, in plain words, or null (voting-23). Only
// English (Latin) letters, accents, digits, spaces, apostrophes, hyphens,
// periods and commas: a letter from another alphabet can look exactly like a
// listed name ("А" in Cyrillic), and hidden marks (right-to-left, zero-width)
// can make a name display as another. Keys over 100 characters and names over
// max (the database's caps; 80 on the phone's write-in) are refused too.
// opts: { max = 200, admin } (admin: the console's wording).
const NAME_CHARS = /^[\p{Script=Latin}\p{M}0-9\p{Zs}'’‘.,-]+$/u;
export function nameProblem(name, opts = {}) {
  const max = opts.max || 200;
  const words = opts.admin
    ? { letters: "Use English letters only. This name has letters from another alphabet, symbols or hidden marks.",
        long: "Too long. Type just the first and last name.", short: "Type the full name." }
    : { letters: "Please type your name in English letters.", long: "Please type just your first and last name.",
        short: "Please type your full name." };
  const s = String(name || "").trim();
  if (/[\p{Cc}\p{Cf}]/u.test(s)) return words.letters;
  if (s.length > max) return words.long;
  if (!NAME_CHARS.test(s) || !/[a-z]/i.test(foldName(s))) return words.letters;
  if (s.length < 3) return words.short;
  const key = slugify(s);
  if (!key) return words.letters;
  if (key.length > 100) return words.long;
  return null;
}

function keptSlug(name) {
  return Object.prototype.hasOwnProperty.call(SLUG_KEPT, name) ? SLUG_KEPT[name] : null;
}

// Build a flat, sorted roster with group + weight on each entry.
export const ROSTER = [
  ...GROUP1.map((n) => ({ name: n, group: "1", weight: 1 })),
  ...GROUP2.map((n) => ({ name: n, group: "2", weight: 0.5 })),
  ...COURTESY.map((n) => ({ name: n, group: "courtesy", weight: 0 })),
]
  .map((p) => ({ ...p, slug: keptSlug(p.name) || slugify(p.name) }))
  .sort((a, b) => a.name.localeCompare(b.name));

// Own keys only (voting-23): a key that is also a name every JavaScript object
// has ("constructor") is not on the list unless it is.
export const ROSTER_BY_SLUG = Object.assign(Object.create(null), Object.fromEntries(ROSTER.map((p) => [p.slug, p])));

// The key for a typed name (voting-23): a respelled name's new spelling gives
// its kept key, so typing either spelling is the same person; any other name
// gives slugify(name).
const KEPT_BY_SLUG = Object.create(null);
Object.keys(SLUG_KEPT).forEach((n) => { KEPT_BY_SLUG[slugify(n)] = SLUG_KEPT[n]; });
export function personSlug(name) {
  const s = slugify(name);
  return Object.prototype.hasOwnProperty.call(KEPT_BY_SLUG, s) ? KEPT_BY_SLUG[s] : s;
}
