// ============================================================================
//  Starting list. Categories are changed in the Admin console (config/roster).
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

// ---- derived helpers (no need to edit below) -------------------------------

export const WEIGHTS = { 1: 1, 2: 0.5, courtesy: 0 };

export function slugify(name) {
  return name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

// Build a flat, sorted roster with group + weight on each entry.
export const ROSTER = [
  ...GROUP1.map((n) => ({ name: n, group: "1", weight: 1 })),
  ...GROUP2.map((n) => ({ name: n, group: "2", weight: 0.5 })),
  ...COURTESY.map((n) => ({ name: n, group: "courtesy", weight: 0 })),
]
  .map((p) => ({ ...p, slug: slugify(p.name) }))
  .sort((a, b) => a.name.localeCompare(b.name));

export const ROSTER_BY_SLUG = Object.fromEntries(ROSTER.map((p) => [p.slug, p]));
