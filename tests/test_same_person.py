"""One person, one entry, however the name is typed (voting-23, G5: F5, F140, F141).

A listed physician who types their name another way ("Dr. First Last",
"Last, First") is that listed person, not a new write-in worth 0 points. The
phone's search matches each typed word and ignores accents, punctuation and
"Dr". A name that only looks like a listed one asks "Is this you?". In the
console, Add refuses a name already listed however it is written, asks before
adding a look-alike, and a removed physician brought back keeps their category.
The Write-ins card can mark a write-in as the same person as a listed name: the
open motion's ballot moves to that name, closed motions keep their saved
results, and the phone follows.

All names are made up, or built from harness.GROUP1 (test_public_surface).
"""
import json
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, NOW


def two_word(group=None, min_first=4):
    """A listed two-word name whose first name has at least min_first letters."""
    return next(n for n in (group or h.GROUP1) if len(n.split()) == 2 and len(n.split()[0]) >= min_first)


def quiet(pg):
    pg.evaluate("document.querySelector('#toast').classList.add('hide')")


def toast(pg):
    pg.wait_for_function("() => !document.querySelector('#toast').classList.contains('hide')")
    return pg.text_content("#toast")


class TestNameHelpers(Base):
    def count(self, body, arg=None):
        return self.page.evaluate(
            "async (arg) => { const c = await import('./js/count.js?v=' + window.__V); %s }" % body, arg)

    def test_tidy_person_name(self):
        self.voter()
        got = self.count("""return ['Dr. Pat Example', 'Example, Pat', '  dr   pat   example ', 'Doctor Pat Example',
            'Example, Dr. Pat', 'Dr Example, Pat', 'Drew Example', 'Dr', 'Pat Example', 'Pat Example, Jr.'].map(c.tidyPersonName);""")
        self.assertEqual(got, ["Pat Example", "Pat Example", "pat example", "Pat Example",
                               "Pat Example", "Pat Example", "Drew Example", "Dr", "Pat Example", "Pat Example, Jr."])

    def test_name_key(self):
        self.voter()
        got = self.count("""return ['Dr. Hélène  Côté', 'Côté, Hélène', "Pat O'Example", 'Pat OExample', 'Mary-Jo Example']
            .map(c.nameKey);""")
        self.assertEqual(got, ["helene cote", "helene cote", "pat oexample", "pat oexample", "mary jo example"])

    def test_name_matches(self):
        self.voter()
        got = self.count("""return [['Example, Pat', 'Pat Example'], ['Dr Example', 'Pat Example'], ['exa pa', 'Pat Example'],
            ['pat x', 'Pat Example'], ['', 'Pat Example'], ['helene', 'Hélène Côté'], ['Dr. Côté', 'Hélène Côté'],
            ['ample', 'Pat Example'], ["o'ex", "Pat O'Example"]].map(([q, n]) => c.nameMatches(q, n));""")
        self.assertEqual(got, [True, True, True, False, True, True, True, True, True])

    def test_likely_people(self):
        self.voter()
        got = self.count("""const roster = [{ name: 'Megan Example', slug: 'megan-example', group: '1' },
              { name: 'Pat Sample', slug: 'pat-sample', group: '2' }, { name: 'Jo Ann Other', slug: 'jo-ann-other', group: '1' }];
            const names = (t) => c.likelyPeople(t, roster).map((p) => p.slug);
            return [names('Meg Example'), names('Example Megan'), names('Dr. Megan Example'), names('Example, Megan'),
              names('Zed Newdoc'), names('Pat Example'), names('Jo Other'), names('Sample'),
              names('Megan Exampel'), names('Megan Exmaple'), names('Megan Exampl'), names('Megan Examples'), names('Pat Sampel'),
              names('Megan Exzmpel')];""")
        self.assertEqual(got, [["megan-example"], ["megan-example"], ["megan-example"], ["megan-example"],
                               [], [], ["jo-ann-other"], [],
                               ["megan-example"], ["megan-example"], ["megan-example"], ["megan-example"], ["pat-sample"],
                               []])

    def test_paste_puts_a_removed_name_back_on_the_list(self):
        self.voter()
        got = self.count("""const roster = [{ name: 'Megan Example', slug: 'megan-example', group: '1' }];
            const removed = [{ name: 'Pat Sample', slug: 'pat-sample', group: '2' }];
            const a = c.parseRoster('Pat Sample, Full', roster, {}, removed);
            const b = c.parseRoster('Pat Sample', roster, {}, removed);
            const old = c.parseRoster('Pat Sample, Full', roster, {});
            return [a.restored, a.added, a.problems, b.restored, b.problems, old.added, old.restored];""")
        self.assertEqual(got, [[{"name": "Pat Sample", "slug": "pat-sample", "before": "2", "to": "1"}], [], [],
                               [{"name": "Pat Sample", "slug": "pat-sample", "before": "2", "to": "2"}], [],
                               [{"name": "Pat Sample", "slug": "pat-sample", "group": "1"}], []])


class TestPhone(Base):
    def phone(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_selector("#writein-btn")
        return pg

    def write_in(self, pg, typed):
        if pg.is_hidden("#writein-box"):
            pg.click("#writein-btn")
        pg.fill("#writein", typed)
        pg.click("#writein-confirm")
        pg.wait_for_selector("#name-yes")

    def vote(self, pg, slug):
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("s => !!window.__store.get('polls/p1/votes/' + s)", arg=slug, timeout=3000)
        return h.get(pg, f"polls/p1/votes/{slug}")

    def test_writein_dr_prefix_offers_the_listed_name(self):
        name = h.GROUP1[1]
        pg = self.phone()
        self.write_in(pg, f"Dr. {name}")
        self.assertIn(name, pg.inner_text("#name-confirm"))
        pg.click("#name-yes:not([data-wait])")
        v = self.vote(pg, h.slugify(name))
        self.assertEqual((v["name"], v["isWriteIn"], v["group"]), (name, False, "1"))
        self.assertIsNone(h.get(pg, f"polls/p1/votes/dr-{h.slugify(name)}"))

    def test_writein_surname_first_offers_the_listed_name(self):
        name = two_word(min_first=2)
        first, last = name.split()
        pg = self.phone()
        self.write_in(pg, f"{last}, {first}")
        self.assertIn(name, pg.inner_text("#name-confirm"))
        pg.click("#name-yes:not([data-wait])")
        v = self.vote(pg, h.slugify(name))
        self.assertFalse(v["isWriteIn"])

    def test_writein_lookalike_asks_is_this_you(self):
        name = two_word()
        first, last = name.split()
        typed = f"{first[:3]} {last}"
        pg = self.phone()
        self.write_in(pg, typed)
        self.assertIn(f"Is this you: {name}?", pg.inner_text("#name-confirm"))
        self.assertEqual(pg.text_content("#name-yes"), "Yes, that's me")
        self.assertEqual(pg.text_content("#name-no"), "No, I'm not on the list")
        pg.click("#name-yes:not([data-wait])")
        v = self.vote(pg, h.slugify(name))
        self.assertFalse(v["isWriteIn"])

    def test_writein_lookalike_no_makes_a_write_in(self):
        name = two_word()
        first, last = name.split()
        typed = f"{first[:3]} {last}"
        pg = self.phone()
        self.write_in(pg, typed)
        pg.click("#name-no:not([data-wait])")
        v = self.vote(pg, h.slugify(typed))
        self.assertTrue(v["isWriteIn"])
        self.assertEqual(v["name"], typed)

    def test_search_finds_surname_first_and_dr_prefix(self):
        name = h.GROUP1[1]
        first, last = name.split()[0], name.split()[-1]
        pg = self.phone()
        li = f'#namelist li[data-slug="{h.slugify(name)}"]'
        for typed in (f"{last}, {first}", f"Dr {last}", f"Dr. {first} {last}", f"{last.lower()} {first[:2]}"):
            pg.fill("#search", typed)
            pg.wait_for_timeout(50)
            self.assertEqual(pg.locator(li).count(), 1, typed)

    def test_writein_box_turns_off_autocorrect(self):
        pg = self.phone()
        for box in ("#search", "#writein"):
            self.assertEqual(pg.get_attribute(box, "autocapitalize"), "words", box)
            self.assertEqual(pg.get_attribute(box, "autocorrect"), "off", box)
            self.assertEqual(pg.get_attribute(box, "spellcheck"), "false", box)
        hint = pg.inner_text("#writein-box")
        self.assertIn("Admin checks new names before their vote counts.", hint)
        self.assertNotIn("point", hint.lower())


class TestPhoneFollowsMatch(Base):
    WI = {"name": "Pat Exampel", "slug": "pat-exampel", "group": "writein", "weight": 0, "isWriteIn": True}

    def start(self, roster, receipts):
        pg = self.page
        pg.add_init_script("""(() => { if (sessionStorage.getItem('seeded')) return;
            sessionStorage.setItem('seeded', '1');
            localStorage.setItem('ed_voter', %s);
            localStorage.setItem('ed_bound', 'pat-exampel');
            localStorage.setItem('ed_receipts', %s); })()""" % (json.dumps(json.dumps(self.WI)), json.dumps(json.dumps(receipts))))
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_function("() => window.__store !== undefined")
        pg.wait_for_selector("#edpw")
        h.seed_roster(pg, **roster)
        h.seed_poll(pg)
        h.build_board(pg)
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("#app .tabs")
        return pg

    def test_phone_follows_same_person_match(self):
        name = h.GROUP1[2]
        slug = h.slugify(name)
        entry = {"slug": "pat-exampel", "choice": "favour", "at": NOW, "code": "x", "n": 1}
        old = {"slug": "pat-exampel", "choice": "against", "at": NOW - 5000, "code": "y", "n": 1}
        receipts = {"p1": {**entry, "bySlug": {"pat-exampel": entry}}, "p0": {**old, "bySlug": {"pat-exampel": old}}}
        pg = self.start({"writeins": {"pat-exampel": {"name": "Pat Exampel", "status": "same", "as": slug, "moved": ["p1"]}}}, receipts)
        pg.wait_for_function("() => JSON.parse(localStorage.getItem('ed_voter')).isWriteIn === false", timeout=3000)
        me = json.loads(pg.evaluate("localStorage.getItem('ed_voter')"))
        self.assertEqual((me["slug"], me["name"], me["group"]), (slug, name, "1"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)
        r = json.loads(pg.evaluate("localStorage.getItem('ed_receipts')"))
        self.assertIn(slug, r["p1"]["bySlug"])
        self.assertEqual(r["p1"]["slug"], slug)
        want = pg.evaluate("async (s) => (await import('./js/count.js?v=' + window.__V)).receiptCode('p1', s, 'favour', undefined, 1)", slug)
        self.assertEqual(r["p1"]["bySlug"][slug]["code"], want)
        full = pg.evaluate("async (s) => (await import('./js/count.js?v=' + window.__V)).receiptCodeFull('p1', s, 'favour', undefined, 1)", slug)
        self.assertEqual(r["p1"]["bySlug"][slug]["full"], full)     # voting-23: the full code follows too
        self.assertEqual(r["p0"]["slug"], "pat-exampel")            # a closed motion keeps its ballot where it is
        self.assertNotIn(slug, r["p0"]["bySlug"])
        self.assertIn(f"Admin matched you to {name}.", toast(pg))
        self.assertIn(f"Voting as {name}", pg.inner_text("#app"))


class TestConsole(Base):
    def console(self, seed=None):
        pg = self.page
        h.load_admin(pg, self.base)
        if seed:
            seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        return pg

    def add(self, pg, name, grp=None):
        h.tab(pg, "roster")
        if pg.is_hidden("#add-form"):
            pg.click("#add-toggle")
        pg.fill("#add-name", name)
        if grp:
            pg.click(f'#add-cat button[data-grp="{grp}"]')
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

    def summary(self, pg):
        return pg.inner_text("#roster-summary")

    # ---- F141: Add refuses a name already listed, however it is written ----
    def test_add_form_refuses_surname_first_and_dr_duplicates(self):
        name = two_word(min_first=2)
        first, last = name.split()
        pg = self.console()
        h.tab(pg, "roster")
        before = self.summary(pg)
        for typed in (f"{last}, {first}", f"Dr. {first} {last}", f"dr {first.lower()}  {last.lower()}"):
            self.assertEqual(self.add(pg, typed), f"{name} is already on the list.", typed)
        r = h.get(pg, "config/roster") or {}
        self.assertEqual(r.get("added") or {}, {})
        self.assertEqual(self.summary(pg), before)

    def test_add_form_stores_a_new_name_tidied(self):
        pg = self.console()
        self.assertEqual(self.add(pg, "Newdoc, Zed"), "Zed Newdoc added.")
        self.assertEqual(h.get(pg, "config/roster")["added"], {"zed-newdoc": {"name": "Zed Newdoc"}})

    def test_add_form_asks_on_lookalike(self):
        name = two_word()
        first, last = name.split()
        typed = f"{first[:3]} {last}"
        pg = self.console()
        h.tab(pg, "roster")
        before = self.summary(pg)
        asked = []
        pg.evaluate("window.confirm = (m) => { window.__asked = m; return false; }")
        h.tab(pg, "roster")
        if pg.is_hidden("#add-form"):
            pg.click("#add-toggle")
        pg.fill("#add-name", typed)
        pg.click("#add-go")
        pg.wait_for_function("() => window.__asked")
        asked.append(pg.evaluate("window.__asked"))
        self.assertEqual(asked[0], f"{typed} looks like {name}, already on the list (Full vote). Add a separate new person anyway?")
        pg.wait_for_timeout(300)
        self.assertEqual((h.get(pg, "config/roster") or {}).get("added") or {}, {})
        self.assertEqual(self.summary(pg), before)
        self.assertEqual(pg.input_value("#add-name"), typed)        # Cancel keeps what was typed
        pg.evaluate("window.confirm = (m) => true")
        quiet(pg)
        pg.click("#add-go")
        self.assertEqual(toast(pg), f"{typed} added.")
        self.assertEqual(h.get(pg, "config/roster")["added"], {h.slugify(typed): {"name": typed}})

    # ---- F140: a restore keeps the category ----
    def test_add_form_restore_keeps_category(self):
        name = h.GROUP2[0]
        slug = h.slugify(name)
        pg = self.console(lambda pg: h.seed_roster(pg, removed={slug: True}))
        before = self.summary(pg)
        self.assertEqual(self.add(pg, name), f"{name} restored as Half vote, as before.")   # the form starts on Full
        r = h.get(pg, "config/roster")
        self.assertFalse(r["removed"][slug])
        self.assertEqual((r.get("groups") or {}).get(slug, "2"), "2")
        self.assertNotIn(slug, r.get("added") or {})
        log = [v for k, v in h.store(pg).items() if k.startswith("log/")]
        self.assertEqual([l["text"] for l in log], [f"Restored {name} (Half vote, as before)"])
        self.assertNotEqual(self.summary(pg), before)

    def test_add_form_restore_of_a_surname_first_name(self):
        name = two_word(h.GROUP2, 2)
        first, last = name.split()
        slug = h.slugify(name)
        pg = self.console(lambda pg: h.seed_roster(pg, removed={slug: True}, groups={slug: "courtesy"}))
        self.assertEqual(self.add(pg, f"{last}, {first}", "1"), f"{name} restored as No vote, as before.")
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"][slug], "courtesy")
        self.assertNotIn(h.slugify(f"{last} {first}"), r.get("added") or {})

    def test_paste_restore_shows_as_back_on_the_list(self):
        name = h.GROUP2[0]
        slug = h.slugify(name)
        other = h.GROUP2[1]
        pg = self.console(lambda pg: h.seed_roster(pg, removed={slug: True, h.slugify(other): True}))
        out = self.preview(pg, f"{name}, Full\n{other}")
        self.assertIn("Back on the list (2)", out)
        self.assertIn(f"{name}: Half vote before, Full vote now", out)
        self.assertIn(f"{other}: Half vote before, Half vote now", out)
        self.assertNotIn("New (", out)
        self.assertNotIn("Problems", out)
        pg.click("#paste-apply")
        pg.wait_for_function("s => (window.__store.get('config/roster').removed || {})[s] === false", arg=slug)
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"][slug], "1")
        self.assertFalse(r["removed"][h.slugify(other)])
        self.assertNotIn(h.slugify(other), r.get("groups") or {})
        self.assertEqual(r.get("added") or {}, {})
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "roster-bulk"]
        self.assertEqual(log[0]["after"]["restored"], [f"{name} (Half vote before, Full vote now)", f"{other} (Half vote)"])

    def test_old_paste_preview_without_restored_still_applies(self):
        pg = self.console()
        n = pg.evaluate("""async () => { const d = await import('./js/db.js?v=' + window.__V);
            return d.applyRosterChanges({ added: [{ name: 'Zed Newdoc', slug: 'zed-newdoc', group: '2' }], changed: [], missing: [] }, false); }""")
        self.assertEqual(n, 1)
        self.assertEqual(h.get(pg, "config/roster")["groups"]["zed-newdoc"], "2")

    # ---- F5: the Write-ins card ----
    WI = "pat-exampel"

    def seed_writein(self, pg, listed, listed_voted=False):
        h.seed_roster(pg, writeins={self.WI: {"name": "Pat Exampel", "firstPollId": "p0", "status": "new"}})
        wi = {"name": "Pat Exampel", "slug": self.WI, "choice": "against", "group": "writein", "weight": 0, "isWriteIn": True,
              "flagged": False, "submissionCount": 2, "sessionIds": ["dev-wi"], "firstAt": h.ts(NOW - 50000), "lastAt": h.ts(NOW - 40000)}
        h.seed(pg, f"polls/p0/votes/{self.WI}", {**wi, "choice": "favour", "submissionCount": 1})
        h.seed(pg, "polls/p0", {"text": "Closed motion", "order": 0, "status": "closed", "voteCount": 1, "archived": False, "deleted": False})
        h.seed(pg, f"polls/p1/votes/{self.WI}", wi)
        n = 1
        if listed_voted:
            h.seed_ballots(pg, "p1", [listed], choice="favour")
            n = 2
        seed_open(pg, "p1", text="Open motion", order=1, voteCount=n)

    def same(self, pg, listed):
        h.tab(pg, "roster")
        pg.wait_for_selector("#writeins-card li")
        pg.evaluate("window.confirm = (m) => { window.__asked = m; return true; }")
        pg.select_option(f'#writeins-card select[data-wi-same-pick="{self.WI}"]', h.slugify(listed))
        quiet(pg)
        pg.click(f'#writeins-card [data-wi-same="{self.WI}"]')
        return toast(pg)

    def test_writein_card_says_looks_like(self):
        listed = "Pat Example"     # one letter off the write-in "Pat Exampel"
        pg = self.console(lambda pg: (self.seed_writein(pg, listed),
                                      h.seed_roster(pg, added={"pat-example": {"name": listed}}, groups={"pat-example": "1"},
                                                    writeins={self.WI: {"name": "Pat Exampel", "firstPollId": "p0", "status": "new"}})))
        h.tab(pg, "roster")
        pg.wait_for_selector("#writeins-card li")
        self.assertIn("Looks like Pat Example", pg.inner_text("#writeins-card"))
        first = pg.evaluate(f"() => [...document.querySelector('#writeins-card select[data-wi-same-pick=\"{self.WI}\"]').options].filter((o) => o.value)[0].value")
        self.assertEqual(first, "pat-example")

    def test_writein_same_person_moves_open_ballot(self):
        listed = h.GROUP1[3]
        slug = h.slugify(listed)
        pg = self.console(lambda pg: self.seed_writein(pg, listed))
        before = self.summary(pg)
        said = self.same(pg, listed)
        self.assertEqual(pg.evaluate("window.__asked"),
                         f"Their vote on the open motion moves to {listed}. Closed motions keep their saved results.")
        self.assertIn(f"Pat Exampel is now {listed}", said)
        v = h.get(pg, f"polls/p1/votes/{slug}")
        self.assertEqual((v["name"], v["slug"], v["group"], v["weight"], v["isWriteIn"], v["choice"]),
                         (listed, slug, "1", 1, False, "against"))
        self.assertEqual((v["sessionIds"], v["submissionCount"], v["flagged"]), (["dev-wi"], 2, False))
        self.assertEqual((v["firstAt"]["__ts"], v["lastAt"]["__ts"]), (NOW - 50000, NOW - 40000))
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{self.WI}"))
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 1)
        self.assertEqual(h.get(pg, f"polls/p0/votes/{self.WI}")["choice"], "favour")          # closed: untouched
        self.assertIsNone(h.get(pg, f"polls/p0/votes/{slug}"))
        w = h.get(pg, "config/roster")["writeins"][self.WI]
        self.assertEqual((w["status"], w["as"], w["moved"]), ("same", slug, ["p1"]))
        pg.wait_for_timeout(300)
        self.assertEqual(self.summary(pg), before)
        self.assertTrue(pg.is_hidden("#writeins-card"))
        pg.fill("#roster-filter", "Exampel")
        pg.wait_for_timeout(150)
        self.assertIn("No match.", pg.inner_text("#roster-table"))      # not in the table either
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "writein"]
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["text"], f"Pat Exampel is the same person as {listed}. Their vote on the open motion moved to them.")

    def test_writein_same_person_never_makes_two_ballots(self):
        listed = h.GROUP1[3]
        slug = h.slugify(listed)
        pg = self.console(lambda pg: self.seed_writein(pg, listed, listed_voted=True))
        said = self.same(pg, listed)
        self.assertIn(f"{listed} had already voted on the open motion", said)
        self.assertEqual(h.get(pg, f"polls/p1/votes/{slug}")["choice"], "favour")
        self.assertEqual(h.get(pg, f"polls/p1/votes/{self.WI}")["choice"], "against")
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 2)
        w = h.get(pg, "config/roster")["writeins"][self.WI]
        self.assertEqual((w["status"], w["moved"]), ("same", []))

    def test_add_as_asks_when_name_looks_listed(self):
        name = two_word()
        first, last = name.split()
        typed = f"{first[:3]} {last}"
        key = h.slugify(typed)

        def seed(pg):
            h.seed_roster(pg, writeins={key: {"name": typed, "firstPollId": "p0", "status": "new"}})
            h.seed(pg, "polls/p0", {"text": "Closed motion", "order": 0, "status": "closed", "voteCount": 0, "archived": False, "deleted": False})
        pg = self.console(seed)
        before = self.summary(pg)
        h.tab(pg, "roster")
        pg.evaluate("window.confirm = (m) => { window.__asked = m; return false; }")
        pg.click('#writeins-card [data-wi-add="1"]')
        pg.wait_for_function("() => window.__asked")
        self.assertIn(f"looks like {name}", pg.evaluate("window.__asked"))
        pg.wait_for_timeout(1000)
        r = h.get(pg, "config/roster")
        self.assertNotIn(key, r.get("added") or {})
        self.assertNotIn(key, r.get("groups") or {})
        self.assertEqual(self.summary(pg), before)
        pg.evaluate("window.confirm = (m) => true")
        pg.click('#writeins-card [data-wi-add="1"]')
        pg.wait_for_function("k => (window.__store.get('config/roster').added || {})[k]", arg=key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
