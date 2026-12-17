"""How a typed name becomes a key, and which names are refused (voting-23, G7).

A name is keyed by slugify(name): accents are folded first ("Hélène Côté" and
"Helene Cote" are one key), and only English (Latin) letters, digits, spaces,
apostrophes, hyphens, periods and commas are taken (nameProblem). A name with
letters from another alphabet, hidden marks (right-to-left, zero-width) or no
letters at all is refused on the phone's write-in, the console's Add, Add as,
attendance and the paste preview, with a message that says why. So is a name too
long for the database. A key stored under the old rule (legacySlug) is still
found (findPerson), so nobody already listed is added twice.

All names here are made up, or built from harness.GROUP1 (test_public_surface).
"""
import json
import unittest

import harness as h
from base import Base
from test_saved_results import NOW
from test_meetings import seed_meeting

# Cyrillic letters that look like Latin capitals.
CYRILLIC = {"A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К",
            "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х"}
ENGLISH = "Please type your name in English letters."
TOO_LONG = "Please type just your first and last name."
LONG_NAME = ("Dr. Alexandra Catherine Montgomery-Fitzwilliam, MD FRCPC (Emergency Medicine), "
             "Staff Physician, Example General Hospital")


def twin():
    """A listed full-vote name with its first letter swapped for a Cyrillic look-alike."""
    name = next(n for n in h.GROUP1 if n[0] in CYRILLIC)
    return name, CYRILLIC[name[0]] + name[1:]


def quiet(pg):
    """Hide the toast, so the next one read is the next action's."""
    pg.evaluate("document.querySelector('#toast').classList.add('hide')")


def toast(pg):
    pg.wait_for_function("() => !document.querySelector('#toast').classList.contains('hide')")
    return pg.text_content("#toast")


class TestNameRules(Base):
    def roster(self, body):
        return self.page.evaluate("async () => { const r = await import('./js/roster.js?v=' + window.__V); %s }" % body)

    def test_no_stored_key_moves(self):
        """Every name in roster.js keys exactly as before (ASCII only), so no
        ballot, category, attendance or removal stored under it moves."""
        self.voter()
        moved = self.roster("return r.ROSTER.filter((p) => r.slugify(p.name) !== r.legacySlug(p.name) || p.slug !== r.legacySlug(p.name)).map((p) => p.slug);")
        self.assertEqual(moved, [])
        self.assertEqual(self.roster("return r.ROSTER.filter((p) => /[^\\x20-\\x7e]/.test(p.name)).length;"), 0)

    def test_accents_fold_to_one_key(self):
        self.voter()
        got = self.roster("""return [r.slugify('Hélène Côté'), r.slugify('Helene Cote'), r.legacySlug('Hélène Côté'),
            r.slugify('Zoé Tremblay'), r.slugify('Zoë Tremblay'), r.slugify('Zo Tremblay'),
            r.slugify('Jürgen Straße'), r.slugify('Søren Ærø-Łukasz'), r.slugify('Ｊａｎｅ Ｄｏｅ'),
            r.foldName('Hélène Côté'), r.slugify("Seán O’Brien")];""")
        self.assertEqual(got, ["helene-cote", "helene-cote", "h-l-ne-c-t",
                               "zoe-tremblay", "zoe-tremblay", "zo-tremblay",
                               "jurgen-strasse", "soren-aero-lukasz", "jane-doe",
                               "Helene Cote", "sean-o-brien"])

    def test_name_problems(self):
        self.voter()
        name, lookalike = twin()
        got = self.page.evaluate("""async ([twin, long]) => { const r = await import('./js/roster.js?v=' + window.__V);
            return [r.nameProblem('Hélène Côté'), r.nameProblem("Seán O’Brien-Smith, Jr."), r.nameProblem('王小明'), r.nameProblem('---'),
              r.nameProblem(twin), r.nameProblem('Pat Exa\\u202Elpme'), r.nameProblem('Pat\\u200BExample'), r.nameProblem('Pat 123'),
              r.nameProblem(long, { max: 80 }), r.nameProblem('Pat ' + 'x'.repeat(100)), r.nameProblem('Pat Example', { max: 80 }),
              r.nameProblem('Pat Example (Locum) 😀')]; }""", [lookalike, LONG_NAME])
        self.assertEqual(got, [None, None, ENGLISH, ENGLISH, ENGLISH, ENGLISH, ENGLISH, None,
                               TOO_LONG, TOO_LONG, None, ENGLISH])


class TestPhoneWriteIn(Base):
    def phone(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_selector("#writein-btn")
        pg.click("#writein-btn")
        return pg

    def refused(self, pg, typed, said):
        quiet(pg)
        pg.evaluate("v => { document.getElementById('writein').value = v; }", typed)   # past maxlength too
        pg.click("#writein-confirm")
        self.assertEqual(toast(pg), said)
        self.assertTrue(pg.is_hidden("#name-confirm"))      # no "Vote as" question
        self.assertTrue(pg.is_visible("#search"))           # still picking a name
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"))

    def test_a_write_in_without_english_letters_is_refused_with_a_clear_message(self):
        pg = self.phone()
        self.refused(pg, "王小明", ENGLISH)
        self.refused(pg, "---", ENGLISH)
        self.assertEqual(h.writes(pg, "polls/p1/votes"), 0)

    def test_a_lookalike_or_hidden_mark_write_in_is_refused(self):
        pg = self.phone()
        self.refused(pg, twin()[1], ENGLISH)
        self.refused(pg, "Pat Exa‮lpme", ENGLISH)
        self.assertEqual(h.writes(pg, "polls/p1/votes"), 0)

    def test_a_too_long_write_in_is_refused_before_voting(self):
        pg = self.phone()
        self.assertEqual(pg.get_attribute("#writein", "maxlength"), "80")
        self.refused(pg, LONG_NAME, TOO_LONG)
        self.assertEqual(h.writes(pg, "polls/p1/votes"), 0)

    def test_an_accented_write_in_votes_under_the_folded_key(self):
        pg = self.phone()
        pg.fill("#writein", "Zoé Newdoc")
        pg.click("#writein-confirm")
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("() => window.__store.get('polls/p1/votes/zoe-newdoc')")
        self.assertEqual(h.get(pg, "polls/p1/votes/zoe-newdoc")["name"], "Zoé Newdoc")


class TestPhoneFindsAccents(Base):
    def phone(self, key):
        pg = self.voter()
        h.seed_roster(pg, groups={key: "1"}, added={key: {"name": "Hélène Côté"}})
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_selector("#search")
        return pg

    def test_search_without_accents_finds_the_name(self):
        pg = self.phone("helene-cote")
        for typed in ("helene", "HELENE cote", "Hélène", "côte"):
            pg.fill("#search", typed)
            pg.wait_for_timeout(50)
            self.assertIn("Hélène Côté", pg.inner_text("#namelist"), typed)

    def test_writing_in_a_name_stored_under_the_old_key_is_that_person(self):
        pg = self.phone("h-l-ne-c-t")    # added by an earlier release
        pg.click("#writein-btn")
        pg.fill("#writein", "Helene Cote")
        pg.click("#writein-confirm")
        pg.wait_for_selector("#name-yes")
        self.assertIn("Vote as Hélène Côté?", pg.inner_text("#app"))
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("() => window.__store.get('polls/p1/votes/h-l-ne-c-t')")
        self.assertFalse(h.get(pg, "polls/p1/votes/h-l-ne-c-t")["isWriteIn"])
        self.assertIsNone(h.get(pg, "polls/p1/votes/helene-cote"))


class TestConsoleNames(Base):
    def console(self, seed=None):
        pg = self.page
        h.load_admin(pg, self.base)
        if seed:
            seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        return pg

    def add(self, pg, name):
        h.tab(pg, "roster")
        if pg.is_hidden("#add-form"):
            pg.click("#add-toggle")
        pg.fill("#add-name", name)
        quiet(pg)
        pg.click("#add-go")
        return toast(pg)

    def preview(self, pg, text):
        h.tab(pg, "roster")
        if pg.is_hidden("#paste-box"):
            pg.click("#paste-toggle")
        pg.fill("#paste-text", text)
        pg.click("#paste-preview")
        pg.wait_for_selector("#paste-apply")
        return pg.inner_text("#paste-result")

    def test_add_as_refuses_a_lookalike_write_in(self):
        name, lookalike = twin()
        key = h.legacy_slug(lookalike)      # as a phone of the previous release keyed it
        self.assertNotEqual(key, h.slugify(name))

        def seed(pg):
            h.seed_roster(pg, writeins={key: {"name": lookalike, "firstPollId": "p1", "status": "new"}})
            h.seed_ballots(pg, "p1", [])
            h.seed(pg, f"polls/p1/votes/{key}", {"name": lookalike, "slug": key, "choice": "favour", "group": "writein",
                                                "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})
            h.seed(pg, "polls/p1", {"text": "A motion", "order": 0, "status": "closed", "voteCount": 1, "archived": False, "deleted": False})
        pg = self.console(seed)
        h.tab(pg, "roster")
        quiet(pg)
        pg.click('#writeins-card [data-wi-add="1"]')
        self.assertIn("English letters", toast(pg))
        self.assertNotIn(key, (h.get(pg, "config/roster") or {}).get("added", {}))
        self.assertIn(f"{h.ELIGIBLE} currently eligible", pg.inner_text("#roster-summary"))
        self.assertEqual([v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] in ("writein", "roster")], [])

    def test_the_add_form_says_why_a_name_is_refused(self):
        pg = self.console()
        self.assertIn("English letters", self.add(pg, twin()[1]))
        self.assertIn("first and last name", self.add(pg, "Pat " + "Example" * 30))
        self.assertEqual((h.get(pg, "config/roster") or {}).get("added", {}), {})

    def test_an_accented_name_is_one_person(self):
        pg = self.console()
        self.assertEqual(self.add(pg, "Hélène Côté"), "Hélène Côté added.")
        pg.wait_for_function("() => ((window.__store.get('config/roster') || {}).added || {})['helene-cote']")
        # The toast names the listed person, however the name was typed (voting-23, G5).
        self.assertEqual(self.add(pg, "Helene Cote"), "Hélène Côté is already on the list.")
        out = self.preview(pg, "Cote, Helene, Full")
        self.assertIn("Unchanged (1)", out)
        self.assertNotIn("New (", out)

    def test_a_name_stored_under_the_old_key_is_still_found(self):
        def seed(pg):
            h.seed_roster(pg, groups={"h-l-ne-c-t": "1"}, added={"h-l-ne-c-t": {"name": "Hélène Côté"}})
        pg = self.console(seed)
        self.assertEqual(self.add(pg, "Hélène Côté"), "Hélène Côté is already on the list.")
        self.assertEqual(self.add(pg, "helene cote"), "Hélène Côté is already on the list.")
        self.assertEqual(list(h.get(pg, "config/roster")["added"]), ["h-l-ne-c-t"])
        out = self.preview(pg, "Cote, Helene, Half")
        self.assertIn("Hélène Côté: Full vote to Half vote", out)
        self.assertNotIn("New (", out)

    def test_a_removed_name_under_the_old_key_is_restored_not_added_again(self):
        def seed(pg):
            h.seed_roster(pg, groups={"h-l-ne-c-t": "2"}, added={"h-l-ne-c-t": {"name": "Hélène Côté"}},
                          removed={"h-l-ne-c-t": True})
        pg = self.console(seed)
        # Restored under the listed spelling, with the category kept (voting-23, G5).
        self.assertEqual(self.add(pg, "Helene Cote"), "Hélène Côté restored as Half vote, as before.")
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"]["h-l-ne-c-t"], "2")   # the old category is kept
        self.assertEqual(list(r["added"]), ["h-l-ne-c-t"])
        self.assertIs(r["removed"]["h-l-ne-c-t"], False)

    def test_a_name_listed_before_with_symbols_is_never_refused_as_listed(self):
        """A name added before voting-23 with a symbol nameProblem now refuses
        is still that person when typed or pasted exactly as listed."""
        def seed(pg):
            h.seed_roster(pg, groups={"pat-example-locum": "2"}, added={"pat-example-locum": {"name": "Pat Example (Locum)"}})
        pg = self.console(seed)
        self.assertEqual(self.add(pg, "Pat Example (Locum)"), "Pat Example (Locum) is already on the list.")
        out = self.preview(pg, "Pat Example (Locum), Half")
        self.assertIn("Unchanged (1)", out)
        self.assertNotIn("Problems", out)

    def test_the_paste_preview_says_why_a_line_is_refused(self):
        pg = self.console()
        out = self.preview(pg, f"{twin()[1]}, Full\nPat Example, Full")
        self.assertIn("Line 1:", out)
        self.assertIn("English letters", out)
        self.assertIn("New (1)", out)
        self.assertIn("Pat Example: Full vote", out)

    def test_attendance_add_refuses_a_lookalike_and_finds_the_old_key(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            h.seed_roster(pg, groups={"h-l-ne-c-t": "1"}, added={"h-l-ne-c-t": {"name": "Hélène Côté"}})
        pg = self.console(seed)
        pg.click("#att-add")
        pg.fill("#att-name", twin()[1])
        quiet(pg)
        pg.click("#att-form button[type=submit]")
        self.assertIn("Not added. Use English letters only.", toast(pg))
        self.assertEqual(h.writes(pg, "meetings/m1/attendance"), 0)
        pg.fill("#att-name", "Helene Cote")
        pg.click("#att-form button[type=submit]")
        pg.wait_for_function("() => window.__store.get('meetings/m1/attendance/h-l-ne-c-t')")
        self.assertEqual(h.get(pg, "meetings/m1/attendance/h-l-ne-c-t")["name"], "Hélène Côté")


class TestSavedWriteInTheDatabaseRefuses(Base):
    """A phone of the previous release took a write-in with no English letter
    (an empty key) or one too long: every vote failed as "No connection".
    Its saved name is dropped, and the picker says why."""

    def start(self, voter):
        pg = self.page
        pg.add_init_script("""(() => { if (sessionStorage.getItem('seeded')) return; sessionStorage.setItem('seeded', '1');
            localStorage.setItem('ed_voter', %s); })()""" % json.dumps(json.dumps(voter)))
        h.open_voter(pg, self.base)
        h.seed_poll(pg)
        h.build_board(pg)
        return pg

    def test_an_empty_key_is_asked_again(self):
        pg = self.start({"name": "王小明", "slug": "", "group": "writein", "weight": 0, "isWriteIn": True})
        pg.wait_for_selector("#search")
        self.assertIn(ENGLISH, pg.inner_text("#app"))
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"))

    def test_a_key_too_long_is_asked_again(self):
        name = "Pat " + "Example " * 15
        pg = self.start({"name": name.strip(), "slug": h.slugify(name), "group": "writein", "weight": 0, "isWriteIn": True})
        pg.wait_for_selector("#search")
        self.assertIn(TOO_LONG, pg.inner_text("#app"))


class TestOldKeysStayPut(Base):
    """Keys stored before voting-23 under the old rule (an accented write-in's
    "h-l-ne-c-t") are used as stored: never worked out again from the name."""
    OLD = "h-l-ne-c-t"

    def test_a_phone_saved_under_the_old_key_votes_under_it(self):
        pg = self.page
        voter = {"name": "Hélène Côté", "slug": self.OLD, "group": "writein", "weight": 0, "isWriteIn": True}
        pg.add_init_script("localStorage.setItem('ed_voter', %s);" % json.dumps(json.dumps(voter)))
        h.open_voter(pg, self.base)
        h.seed_roster(pg, writeins={self.OLD: {"name": "Hélène Côté", "firstPollId": "p0", "status": "new"}})
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("k => window.__store.get('polls/p1/votes/' + k)", arg=self.OLD)
        self.assertIsNone(h.get(pg, "polls/p1/votes/helene-cote"))

    def test_add_as_keeps_the_write_ins_own_key(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, writeins={self.OLD: {"name": "Hélène Côté", "firstPollId": "p1", "status": "new"}})
        h.seed_ballots(pg, "p1", [])
        h.seed(pg, f"polls/p1/votes/{self.OLD}", {"name": "Hélène Côté", "slug": self.OLD, "choice": "favour", "group": "writein",
                                                 "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})
        h.seed(pg, "polls/p1", {"text": "Open", "order": 0, "status": "open", "voteCount": 1, "archived": False, "deleted": False})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.click('#writeins-card [data-wi-add="1"]')
        pg.wait_for_function("k => ((window.__store.get('config/roster') || {}).added || {})[k]", arg=self.OLD)
        r = h.get(pg, "config/roster")
        self.assertEqual(list(r["added"]), [self.OLD])
        self.assertEqual(r["groups"][self.OLD], "1")
        pg.wait_for_timeout(200)
        self.assertTrue(pg.is_hidden("#writeins-card"))
        self.assertIn(f"{h.ELIGIBLE + 1} currently eligible", pg.inner_text("#roster-summary"))
        h.tab(pg, "results")
        self.assertIn("1 pt", pg.inner_text("#results-body"))


class TestGrantedWriteInsKeepTheirKey(Base):
    """A write-in given a category before voting-23 has only a category in
    config/roster.groups, under the key the phone made then from the text as
    typed (legacySlug): "Dr. Pat Example" was "dr-pat-example". Typing the same
    name again on voting-23 votes under that key, so the vote counts."""

    def phone(self, groups, **extra):
        pg = self.voter()
        h.seed_roster(pg, groups=groups, **extra)
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_selector("#writein-btn")
        pg.click("#writein-btn")
        return pg

    def vote_as(self, pg, typed, key, asked):
        pg.fill("#writein", typed)
        pg.click("#writein-confirm")
        pg.wait_for_selector("#name-yes")
        self.assertIn(asked, pg.inner_text("#name-confirm"))
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        self.assertNotIn("new to the list", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("k => window.__store.get('polls/p1/votes/' + k)", arg=key)
        self.assertEqual(h.writes(pg, "polls/p1/votes"), 1)   # one ballot, under the stored key
        return h.get(pg, f"polls/p1/votes/{key}")

    def typed_again(self, typed, key):
        pg = self.phone({key: "1"})
        v = self.vote_as(pg, typed, key, f"Vote as {typed}?")
        self.assertTrue(v["isWriteIn"])
        self.assertEqual(v["name"], typed)
        weight = pg.evaluate("""async (k) => { const d = await import('./js/db.js?v=' + window.__V);
            return d.resolvedPerson(k).weight; }""", key)
        self.assertEqual(weight, 1)

    def test_dr_and_a_period_keep_the_old_key(self):
        self.typed_again("Dr. Pat Example", "dr-pat-example")

    def test_last_name_first_keeps_the_old_key(self):
        self.typed_again("Example, Pat", "example-pat")

    def test_accents_keep_the_old_key(self):
        self.typed_again("Hélène Côté", "h-l-ne-c-t")

    def test_a_stored_name_is_found_however_it_is_typed(self):
        pg = self.phone({"dr-pat-example": "1"},
                        writeins={"dr-pat-example": {"name": "Dr. Pat Example", "firstPollId": "p0", "status": "new"}})
        v = self.vote_as(pg, "Example, Pat", "dr-pat-example", "Vote as Dr. Pat Example?")
        self.assertEqual(v["name"], "Dr. Pat Example")
        self.assertTrue(v["isWriteIn"])

    def test_a_typo_of_a_stored_name_asks_is_this_you(self):
        pg = self.phone({"dr-pat-example": "1"},
                        writeins={"dr-pat-example": {"name": "Dr. Pat Example", "firstPollId": "p0", "status": "new"}})
        v = self.vote_as(pg, "Pat Exampel", "dr-pat-example", "Is this you: Dr. Pat Example?")
        self.assertEqual(v["name"], "Dr. Pat Example")

    def test_the_console_add_form_finds_the_granted_write_in(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={"dr-pat-example": "1"})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        r = pg.evaluate("""async () => { const d = await import('./js/db.js?v=' + window.__V);
            return [d.findPersonTyped('Dr. Pat Example'), d.findPerson('Dr. Pat Example'), d.findPersonTyped('Zoe Other')]; }""")
        self.assertEqual(r[0]["slug"], "dr-pat-example")
        self.assertTrue(r[0]["writeIn"])
        self.assertEqual(r[1]["slug"], "dr-pat-example")
        self.assertIsNone(r[2])

    def test_a_stored_name_is_not_a_different_name_with_the_same_old_key(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={"zo-tremblay": "1"},
                      writeins={"zo-tremblay": {"name": "Zo Tremblay", "firstPollId": "p0", "status": "new"}})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        r = pg.evaluate("""async () => { const d = await import('./js/db.js?v=' + window.__V);
            return [d.findPersonTyped('Zoé Tremblay'), (d.findPersonTyped('Tremblay, Zo') || {}).slug]; }""")
        self.assertEqual(r, [None, "zo-tremblay"])

    def test_the_add_form_does_not_add_a_granted_write_in_twice(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={"dr-pat-example": "1"})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")
        if pg.is_hidden("#add-form"):
            pg.click("#add-toggle")
        pg.fill("#add-name", "Dr. Pat Example")
        quiet(pg)
        pg.click("#add-go")
        self.assertEqual(toast(pg), "Dr. Pat Example is already on the list.")
        self.assertEqual((h.get(pg, "config/roster") or {}).get("added", {}), {})

    def test_add_as_still_works_on_a_granted_write_in(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={"dr-pat-example": "1"},
                      writeins={"dr-pat-example": {"name": "Dr. Pat Example", "firstPollId": "p1", "status": "new"}})
        h.seed_ballots(pg, "p1", [])
        h.seed(pg, "polls/p1", {"text": "A motion", "order": 0, "status": "closed", "voteCount": 0, "archived": False, "deleted": False})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.click('#writeins-card [data-wi-add="2"]')
        pg.wait_for_function("() => ((window.__store.get('config/roster') || {}).added || {})['dr-pat-example']")
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"]["dr-pat-example"], "2")
        self.assertEqual(r["added"]["dr-pat-example"], {"name": "Pat Example"})


if __name__ == "__main__":
    unittest.main()
