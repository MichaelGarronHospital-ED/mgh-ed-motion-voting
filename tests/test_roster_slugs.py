"""Every name's key in js/roster.js stays put (voting-23, G88, F383).

A name's key (slugify(name)) is the person's permanent id: their category,
a removal, their ballots and the name saved on their phone are all stored
under it. A spelling fixed in place gives a new key, and the person splits in
two (the old key keeps the category as a hidden write-in, the phone votes at
0 points). So a spelling is fixed only through SLUG_KEPT (new spelling to the
old key), and a name is never taken out of js/roster.js: the console's Remove
hides a person and never deletes.

tests/roster-slugs.json pins the keys of voting-22 as SHA-256 prefixes, so no
name is written here (test_public_surface). After a name is added to
js/roster.js, run `tests/test_roster_slugs.py --pin` with the test tools'
Python (~/.venvs/mgh-ed-tools/bin/python on Alvin's Mac) to add its key; it
only ever adds.
"""
import hashlib
import json
import re
import sys
import unittest

import harness as h
from base import Base

PINS = h.HERE / "roster-slugs.json"
GONE = ("gone from js/roster.js. Never take a name out: use the console's Remove, which never "
        "deletes. Fix a spelling only with SLUG_KEPT (new spelling to the old key)")


def pin(slug):
    return hashlib.sha256(slug.encode()).hexdigest()[:16]


def pinned():
    return set(json.loads(PINS.read_text())["sha256_16"])


class TestRosterSlugs(Base):
    def setUp(self):
        super().setUp()
        # The real roster.js, run in the browser (its slugify, SLUG_KEPT and ROSTER).
        self.page.goto(f"{self.base}/index.html")
        self.got = self.page.evaluate("""async () => {
            const r = await import('./js/roster.js?v=' + window.__V);
            return { slugs: r.ROSTER.map((p) => p.slug), kept: r.SLUG_KEPT || null, names: r.ROSTER.map((p) => p.name),
              bySlug: Object.keys(r.ROSTER_BY_SLUG).length, protoless: Object.getPrototypeOf(r.ROSTER_BY_SLUG) === null,
              person: r.ROSTER.map((p) => (r.personSlug ? r.personSlug(p.name) : null)) }; }""")

    def test_every_pinned_key_is_still_in_roster_js(self):
        missing = pinned() - {pin(s) for s in self.got["slugs"]}
        self.assertEqual(len(missing), 0, f"{len(missing)} pinned key{'' if len(missing) == 1 else 's'} {GONE}")

    def test_keys_are_unique(self):
        self.assertEqual(len(set(self.got["slugs"])), len(self.got["slugs"]), "two names in js/roster.js share one key")
        self.assertEqual(self.got["bySlug"], len(self.got["slugs"]))
        self.assertTrue(self.got["protoless"], "ROSTER_BY_SLUG must hold only the list's own keys")

    def test_slug_kept_maps_a_listed_name_to_a_pinned_key(self):
        kept = self.got["kept"]
        self.assertIsInstance(kept, dict, "js/roster.js exports SLUG_KEPT")
        for name, slug in kept.items():
            self.assertIn(name, self.got["names"], "a SLUG_KEPT spelling must be a name in js/roster.js")
            self.assertIn(pin(slug), pinned(), "a SLUG_KEPT key must be a pinned key (the person's key before the respelling)")
            self.assertIn(slug, self.got["slugs"])

    def test_person_slug_is_the_listed_key(self):
        self.assertEqual(self.got["person"], self.got["slugs"])


def pin_new():
    """Add the key of every name in js/roster.js not pinned yet (only adds)."""
    data = json.loads(PINS.read_text())
    src = (h.TOOL / "js" / "roster.js").read_text()
    kept = dict(re.findall(r'"([^"]+)"\s*:\s*"([^"]+)"', re.search(r"SLUG_KEPT\s*=\s*\{(.*?)\}", src, re.S).group(1)))
    now = {pin(kept.get(n) or h.slugify(n)) for n in h.GROUP1 + h.GROUP2 + h.COURTESY}
    added = sorted(now - set(data["sha256_16"]))
    data["sha256_16"] = sorted(set(data["sha256_16"]) | now)
    PINS.write_text(json.dumps(data, indent=1) + "\n")
    print(f"pinned {len(added)} new key{'' if len(added) == 1 else 's'}")


if __name__ == "__main__":
    if "--pin" in sys.argv:
        pin_new()
    else:
        unittest.main(verbosity=2)
