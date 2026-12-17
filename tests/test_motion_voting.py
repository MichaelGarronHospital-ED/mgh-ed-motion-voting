"""Behaviour tests for the Motion Voting tool.

Each test drives the real pages in a headless browser against a stubbed
Firestore (see harness.py). Run with:

    cd tests && python3 -m unittest -v

Every group maps to a promise the tool makes to a real person in a meeting.
Tests marked REGRESSION pin a bug that was found and fixed; see CHANGES.md.
"""
import io
import json
import re
import unittest
import zipfile

from playwright.sync_api import sync_playwright

import harness as h


class Base(unittest.TestCase):
    """One browser for the whole suite; a fresh page (and store) per test."""

    @classmethod
    def setUpClass(cls):
        cls._serve = h.serve()
        cls.base = cls._serve.__enter__()
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(**h.LAUNCH)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()
        cls._serve.__exit__(None, None, None)

    def setUp(self):
        self.errors = []
        self.page = self.browser.new_page()
        h.wire(self.page, self.errors)

    def tearDown(self):
        # A console error is a failure even when the assertions passed.
        self.assertEqual(self.errors, [], f"page errors: {self.errors}")
        self.page.close()

    def voter(self):
        h.open_voter(self.page, self.base)
        return self.page

    def admin(self):
        h.open_admin(self.page, self.base)
        return self.page


class TestRosterAndQuorum(Base):
    """The weighting and quorum rules from CLAUDE.md."""

    def test_quorum_is_half_of_eligible(self):
        pg = self.admin()
        summary = pg.inner_text("#roster-summary")
        self.assertIn(f"{h.ELIGIBLE} currently eligible", summary)
        self.assertIn(f"Quorum = {h.QUORUM}", summary)
        self.assertIn(f"Quorum {h.QUORUM}", pg.inner_text("#roster-counts"))

    def test_courtesy_members_are_listed_but_carry_no_weight(self):
        pg = self.admin()
        h.tab(pg, "roster")
        pg.fill("#roster-filter", h.COURTESY[0])
        pg.wait_for_timeout(100)
        slug = h.slugify(h.COURTESY[0])
        self.assertEqual(pg.get_attribute(f'#roster-table button[data-setgrp="courtesy"][data-slug="{slug}"]', "aria-pressed"), "true")

    def test_courtesy_ballot_does_not_count_toward_quorum(self):
        pg = self.page
        pg.clock.install()
        # The phone's own late count needs the Admin sign-in (closed ballots are Admin only).
        pg.add_init_script(h.auth_init(h.LEADER_EMAIL))
        h.open_voter(pg, self.base)
        h.seed_ballots(pg, "p1", h.COURTESY, group="courtesy", weight=0)
        h.seed_poll(pg, status="closed", vote_count=len(h.COURTESY))
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "closedAt": h.ts(1792000000000)})
        h.build_board(pg)              # closed, result not saved yet: the phone counts it once after 30 s
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.clock.run_for(31000)
        pg.wait_for_selector("text=Count from the ballots")
        # Every courtesy member voting still cannot carry a motion.
        self.assertEqual(h.outcomes(pg.inner_text("#app")), ["No quorum"])

    def test_pass_rule_is_weighted_favour_over_against(self):
        pg = self.admin()
        # 24 full votes for, 2 against -> quorum met, passes.
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:24], choice="favour")
        h.seed_ballots(pg, "p1", h.GROUP1[24:26], choice="against")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        body = pg.inner_text("#results-body")
        self.assertEqual(h.outcomes(body), ["Passes"])
        self.assertIn("24 pts", body)

    def test_tie_is_reported_as_a_tie(self):
        pg = self.admin()
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:13], choice="favour")
        h.seed_ballots(pg, "p1", h.GROUP1[13:26], choice="against")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        self.assertEqual(h.outcomes(pg.inner_text("#results-body")), ["Tie"])

    def test_half_weight_group_counts_as_half_a_point(self):
        pg = self.admin()
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP2, choice="favour", group="2", weight=0.5)
        h.seed_poll(pg, status="closed", vote_count=len(h.GROUP2))
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        body = pg.inner_text("#results-body")
        self.assertIn(f"{h.fmt(len(h.GROUP2) / 2)} pts", body)
        self.assertIn(f"{len(h.GROUP2)} votes", body)

    def test_a_name_counts_once_even_with_a_second_ballot_under_another_id(self):
        # REGRESSION: the tally used to add every ballot document, so a second
        # document carrying the same slug counted that person twice.
        pg = self.admin()
        name = h.GROUP1[0]
        # Both ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away),
        # so the saved count must meet the duplicate. The duplicate is seeded
        # first, so it is read first: the ballot under its own slug must win on
        # purpose, not by order.
        pg.evaluate(
            "([s, n]) => window.__store.set('polls/p1/votes/dup-' + s, {name:n, slug:s,"
            " choice:'against', group:'1', weight:1, flagged:false, submissionCount:1})",
            [h.slugify(name), name])
        h.seed_ballots(pg, "p1", [name], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=2)
        pg.wait_for_function("() => (window.__store.get('polls/p1') || {}).result")
        saved = h.get(pg, "polls/p1")["result"]
        self.assertEqual((saved["totalVotes"], saved["count"]["favour"], saved["count"]["against"]), (1, 1, 0))
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        body = pg.inner_text("#results-body")
        self.assertIn("1 pts · 1 vote", body)       # In favour: the ballot under its own slug wins
        self.assertIn("0 pts · 0 votes", body)      # Against: the duplicate is not counted
        self.assertEqual(pg.inner_text("#results-body .foot-line").strip(), "1 ballot")
        self.assertIn(f"Not met: 1 voted, {h.QUORUM} needed", body)


class TestCastingAVote(Base):
    """What happens when a physician taps a choice."""

    def test_ballot_is_stored_with_the_right_name_group_and_weight(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        name = h.GROUP1[1]
        h.pick_voter(pg, name)
        pg.click('button[data-c="favour"]')
        pg.wait_for_function(
            "() => Object.keys(window.__store.dump()).some(k => k.includes('/votes/'))")
        v = h.get(pg, f"polls/p1/votes/{h.slugify(name)}")
        self.assertEqual(
            {k: v[k] for k in ("name", "group", "weight", "choice", "submissionCount")},
            {"name": name, "group": "1", "weight": 1,
             "choice": "favour", "submissionCount": 1})
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 1)

    def test_changing_a_vote_replaces_it_without_double_counting(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        name = h.GROUP1[1]
        h.pick_voter(pg, name)
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-c="against"]')
        pg.wait_for_timeout(150)
        v = h.get(pg, f"polls/p1/votes/{h.slugify(name)}")
        self.assertEqual(v["choice"], "against")
        self.assertEqual(v["submissionCount"], 2)
        # still ONE distinct voter
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 1)

    def test_retapping_the_same_choice_is_not_a_new_submission(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        name = h.GROUP1[1]
        h.pick_voter(pg, name)
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(150)
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(150)
        self.assertEqual(
            h.get(pg, f"polls/p1/votes/{h.slugify(name)}")["submissionCount"], 1)

    def test_a_write_in_lands_at_zero_weight_for_review(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        pg.click("#writein-btn")
        pg.fill("#writein", "Brand New Locum")
        pg.click("#writein-confirm")
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_selector('button[data-c="favour"]')
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(200)
        v = h.get(pg, "polls/p1/votes/brand-new-locum")
        self.assertTrue(v["isWriteIn"])
        self.assertEqual(v["weight"], 0)

    def test_removed_name_typed_tells_voter_to_see_chair(self):
        """F271 (voting-23, G26): a physician taken off the list who types
        their name still votes (as a write-in, at 0 points) and is told to
        tell the chair now, so Admin can restore them before the close."""
        pg = self.voter()
        name = h.GROUP1[2]
        h.seed_roster(pg, removed={h.slugify(name): True})
        h.seed_poll(pg)
        h.build_board(pg)
        pg.click("#writein-btn")
        pg.fill("#writein", name)
        pg.click("#writein-confirm")
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertIn("Your name was taken off the voters' list. Tell the chair now so your vote counts.", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("k => window.__store.get('polls/p1/votes/' + k)", arg=h.slugify(name))
        v = h.get(pg, f"polls/p1/votes/{h.slugify(name)}")
        self.assertTrue(v["isWriteIn"])
        self.assertEqual(v["weight"], 0)

    def test_device_is_locked_to_one_person_after_voting(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(200)
        # the "Not you?" escape hatch is replaced by the flagged switch path
        self.assertIn("Switch voter", pg.inner_text("#app"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"),
                         h.slugify(h.GROUP1[1]))

    def test_no_ballot_is_shown_when_no_motion_is_open(self):
        pg = self.voter()
        h.seed_poll(pg, status="draft")
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_timeout(200)
        self.assertIn("No motion open", pg.inner_text("#app"))
        self.assertEqual(pg.locator('button[data-c="favour"]').count(), 0)

    # ---- voting-21: one name per phone, and Switch voter (F4, F73, F307, F440) ----
    def voter_name(self, pg=None):
        pg = pg or self.page
        v = pg.evaluate("localStorage.getItem('ed_voter')")
        return json.loads(v)["slug"] if v else None

    def test_name_pick_asks_before_it_is_used(self):
        """F4: a tap on the name next to yours set it at once. It now asks
        "Vote as <Name>?" first; only Yes sets the name (keyboard too)."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        name = h.GROUP1[1]
        li = f'#namelist li[data-slug="{h.slugify(name)}"]'
        pg.fill("#search", name.split()[0])
        pg.click(li)
        pg.wait_for_selector("#name-yes")
        self.assertIsNone(self.voter_name())
        self.assertIn(f"Vote as {name}?", pg.inner_text("#app"))
        self.assertEqual(pg.locator('button[data-c="favour"]').count(), 0)
        pg.click("#name-back")                                  # Pick again: back to the list
        pg.wait_for_selector("#name-yes", state="detached")
        self.assertIsNone(self.voter_name())
        self.assertNotIn("Vote as", pg.inner_text("#app"))
        pg.focus(li + " button")                                # Space asks too, and does not answer
        pg.keyboard.press(" ")
        pg.wait_for_selector("#name-yes")
        pg.wait_for_timeout(100)
        self.assertIsNone(self.voter_name())
        pg.click("#name-back")
        pg.focus(li + " button")                                # the keyboard works the same
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#name-yes")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "name-yes")
        self.assertIsNone(self.voter_name())
        pg.keyboard.press("Enter")                              # a doubled Enter does not answer either
        pg.wait_for_timeout(100)
        self.assertIsNone(self.voter_name())
        pg.wait_for_selector("#name-yes:not([data-wait])")      # half a second later Yes works
        self.assertEqual(pg.evaluate("document.activeElement.id"), "name-yes")
        pg.keyboard.press("Enter")
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertEqual(self.voter_name(), h.slugify(name))

    def test_a_write_in_name_is_confirmed_too(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        pg.click("#writein-btn")
        pg.fill("#writein", "Brand New Locum")
        pg.click("#writein-confirm")
        pg.wait_for_selector("#name-yes")
        self.assertIn("Vote as Brand New Locum?", pg.inner_text("#app"))
        self.assertIsNone(self.voter_name())
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertEqual(self.voter_name(), "brand-new-locum")

    def test_switch_voter_says_the_old_vote_stays(self):
        """F4: Switch voter said the old vote "stays recorded until a new one is
        cast", as if it would be replaced. It stays counted: tell the chair."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        name = h.GROUP1[1]
        h.pick_voter(pg, name)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("#switch-voter")
        # Asked on the page (voting-23), never in a browser box.
        boxes = []
        pg.on("dialog", lambda d: (boxes.append(d.message), d.dismiss()))
        pg.click("#switch-voter")
        pg.wait_for_selector("#name-ask-box")
        said = pg.inner_text("#name-ask-box")
        self.assertIn(f"The vote already cast under {name} stays counted.", said)
        self.assertIn("tell the chair", said)
        self.assertNotIn("until a new one is cast", said)
        self.assertEqual(pg.evaluate("document.activeElement.id"), "name-ask-no")
        pg.click("#name-ask-no")
        pg.wait_for_selector("#name-ask-box", state="detached")
        self.assertEqual(self.voter_name(), h.slugify(name))     # Cancel changes nothing
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), h.slugify(name))
        self.assertEqual(boxes, [])

    def test_name_cannot_change_while_a_vote_is_sending(self):
        """F73: Not you? while a vote was on its way put the vote under one name
        and the phone's lock and receipt under another (or none)."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        x, y = h.GROUP1[1], h.GROUP1[2]
        h.pick_voter(pg, x)
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".sending-line")
        pg.click("#change-name")
        pg.wait_for_selector("text=Wait a moment: your vote is still sending.")
        self.assertIn(f"Voting as {x}", pg.inner_text("#app"))
        self.assertEqual(self.voter_name(), h.slugify(x))
        self.assertIsNone(pg.query_selector("#search"))
        pg.evaluate("window.__store.release('polls/p1/votes')")
        pg.wait_for_selector(".receipt-line")
        self.assertEqual(h.get(pg, f"polls/p1/votes/{h.slugify(x)}")["choice"], "favour")
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(y)}"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), h.slugify(x))
        rc = json.loads(pg.evaluate("localStorage.getItem('ed_receipts')"))["p1"]
        self.assertEqual(rc["slug"], h.slugify(x))
        self.assertNotIn("not sent", pg.inner_text("#app").lower())

    def test_switch_voter_back_to_same_name_keeps_the_vote(self):
        """F307: Switch voter, then the same name again, hid the vote just cast
        and unlocked the phone."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        x = h.GROUP1[1]
        h.pick_voter(pg, x)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        code = pg.inner_text(".receipt-line .receipt-code")
        pg.evaluate("window.confirm = () => true")
        h.switch_voter(pg)
        pg.wait_for_selector("#search")
        h.pick_voter(pg, x)
        pg.wait_for_selector('button[data-c="favour"][aria-pressed="true"]')
        self.assertIn("You voted In favour", pg.inner_text("#app"))
        self.assertEqual(pg.inner_text(".receipt-line .receipt-code"), code)
        self.assertIsNotNone(pg.query_selector("#switch-voter"))
        self.assertIsNone(pg.query_selector("#change-name"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), h.slugify(x))

    def test_older_tab_follows_the_phones_current_name(self):
        """F440: a second tab changed the name and voted; the older tab still
        said "Voting as" the old name, and a tap there voted under it."""
        ctx = self.browser.new_context()
        try:
            pa, pb = ctx.new_page(), ctx.new_page()
            h.wire(pa, self.errors)
            h.wire(pb, self.errors)
            x, y = h.GROUP1[1], h.GROUP1[2]
            h.open_voter(pa, self.base)
            h.seed_poll(pa)
            h.build_board(pa)
            h.pick_voter(pa, x)
            pa.wait_for_selector('button[data-c="favour"]')
            h.open_voter(pb, self.base)
            h.seed_poll(pb)
            h.build_board(pb)
            pb.wait_for_selector("#change-name")                 # the phone's name: x
            pb.click("#change-name")
            h.pick_voter(pb, y)
            pb.click('button[data-c="favour"]')
            pb.wait_for_selector(".receipt-line")
            pa.wait_for_function("n => document.querySelector('#app').innerText.includes('Voting as ' + n)", arg=y)
            pa.click('button[data-c="against"]')
            pa.wait_for_timeout(300)
            self.assertIsNone(h.get(pa, f"polls/p1/votes/{h.slugify(x)}"))
            self.assertEqual(pa.evaluate("localStorage.getItem('ed_bound')"), h.slugify(y))
            rc = json.loads(pa.evaluate("localStorage.getItem('ed_receipts')"))["p1"]
            self.assertEqual(rc["slug"], h.slugify(y))
        finally:
            ctx.close()

    def test_a_tab_that_missed_the_name_change_sends_nothing(self):
        """F440: a tab that slept through the change (no storage event) checks
        the phone's name before sending, and sends nothing if it moved."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        x, y = h.GROUP1[1], h.GROUP1[2]
        h.pick_voter(pg, x)
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("""(n) => localStorage.setItem('ed_voter', JSON.stringify(
            { name: n, slug: n.toLowerCase().replace(/[^a-z0-9]+/g, '-'), group: '1', weight: 1, isWriteIn: false }))""", y)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(f"text=This phone is now voting as {y}. Check the name, then vote again.")
        pg.wait_for_timeout(200)
        self.assertEqual(h.writes(pg, "polls/p1/votes"), 0)
        self.assertIn(f"Voting as {y}", pg.inner_text("#app"))
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_bound')"))


class TestResultsAreNeverWrong(Base):
    """REGRESSION: an empty tally scores as NO QUORUM. Shown before the ballots
    arrive, that announces a wrong outcome on a shared screen."""

    def test_voter_sees_counting_not_a_verdict_before_ballots_load(self):
        pg = self.page
        pg.clock.install()
        # The phone's own late count needs the Admin sign-in (closed ballots are Admin only).
        pg.add_init_script(h.auth_init(h.LEADER_EMAIL))
        h.open_voter(pg, self.base)
        h.seed_ballots(pg, "p1", h.GROUP1[:26], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "closedAt": h.ts(1792000000000)})
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('[data-vtab="results"]')
        # click and read in the same tick: the result is not saved yet
        first = pg.evaluate("""() => {
            document.querySelector('[data-vtab="results"]').click();
            return document.querySelector('#app').innerText; }""")
        self.assertEqual(h.outcomes(first), [], "a verdict was shown before the count")
        self.assertIn("Counting votes", first)
        pg.clock.run_for(31000)
        pg.wait_for_selector("text=Count from the ballots")
        self.assertEqual(h.outcomes(pg.inner_text("#app")), ["Passed"])

    def test_admin_sees_counting_not_a_verdict_before_ballots_load(self):
        # The motion is known but its ballots are still in flight: hold the
        # votes snapshot back so that state is pinned rather than raced.
        pg = self.admin()
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:26], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        stalled = pg.inner_text("#results-body")
        self.assertEqual(h.outcomes(stalled), [], "a verdict was shown before the count")
        self.assertIn("Counting votes", stalled)
        pg.evaluate("window.__store.release('polls/p1/votes')")
        pg.wait_for_timeout(300)
        self.assertEqual(h.outcomes(pg.inner_text("#results-body")), ["Passes"])

    def test_voter_results_show_counting_while_ballots_are_in_flight(self):
        pg = self.page
        pg.clock.install()
        # The phone's own late count needs the Admin sign-in (closed ballots are Admin only).
        pg.add_init_script(h.auth_init(h.LEADER_EMAIL))
        h.open_voter(pg, self.base)
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        h.seed_ballots(pg, "p1", h.GROUP1[:26], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "closedAt": h.ts(1792000000000)})
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.clock.run_for(31000)
        pg.wait_for_timeout(300)
        self.assertEqual(h.outcomes(pg.inner_text("#app")), [])
        self.assertIn("Counting votes", pg.inner_text("#app"))
        pg.evaluate("window.__store.release('polls/p1/votes')")
        pg.wait_for_selector("text=Count from the ballots")
        self.assertEqual(h.outcomes(pg.inner_text("#app")), ["Passed"])

    def test_export_is_refused_until_the_ballots_are_in(self):
        pg = self.admin()
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:26], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=26)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_timeout(300)
        msg = pg.evaluate("""() => {
            document.querySelector('#export').click();
            return document.querySelector('#toast').textContent; }""")
        self.assertIn("loading", msg.lower())

    def test_export_works_once_the_ballots_are_in(self):
        pg = self.admin()
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:26], choice="favour")
        h.seed_poll(pg, status="closed", vote_count=26)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")   # Who voted is on the Results tab
        with pg.expect_download() as dl:
            pg.click("#export")
        csv = dl.value.path().read_text()
        self.assertIn("Name,Category,Weight,Vote", csv)
        self.assertIn("Result,PASSES", csv)
        self.assertIn("In favour (pts),26", csv)
        # Two rows, never "Quorum,26 of 24" (voting-23, G55)
        self.assertIn(f"Eligible who voted,26\nQuorum needed,{h.QUORUM}\n", csv)
        self.assertNotIn("\nQuorum,", csv)


class TestLeadershipActions(Base):
    def test_removing_a_ballot_brings_the_voter_count_down(self):
        """REGRESSION: voteCount only ever ratcheted up, so the edit lock stuck
        on and the purge dialog over-reported the ballots it would destroy."""
        pg = self.admin()
        h.seed_poll(pg, vote_count=3)
        h.seed_ballots(pg, "p1", h.GROUP1[:3], choice="favour")
        pg.wait_for_timeout(200)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_selector("#voters-table button[data-del]")
        pg.evaluate("window.confirm = () => true")
        pg.click("#voters-table button[data-del]")
        pg.wait_for_timeout(400)
        left = [k for k in h.store(pg) if "/votes/" in k]
        self.assertEqual(len(left), 2)
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 2)

    def test_remove_vote_names_person_and_logs_it(self):
        """voting-21 (F7): the confirm says whose vote it is (and, since voting-22,
        what it says), and the removal is in the change history with what the
        vote said."""
        pg = self.admin()
        h.seed_poll(pg, vote_count=1)
        h.seed_ballots(pg, "p1", h.GROUP1[:1], choice="against")
        pg.wait_for_timeout(200)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table button[data-del]")
        pg.evaluate("() => { window.__asked = []; window.confirm = (m) => { window.__asked.push(m); return true; }; }")
        pg.click("#voters-table button[data-del]")
        pg.wait_for_function("() => !window.__store.get('polls/p1/votes/%s')" % h.slugify(h.GROUP1[0]))
        name = h.GROUP1[0]
        self.assertEqual(pg.evaluate("window.__asked"),
                         [f"Remove {name}'s vote (Against)? This changes the result for this motion. {name}'s phone will ask them to vote again."])
        logs = [v for k, v in h.store(pg).items() if k.startswith("log/") and v.get("action") == "remove-vote"]
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["pollId"], "p1")
        self.assertEqual(logs[0]["before"], {"name": name, "choice": "against"})
        self.assertEqual(logs[0]["text"], f"Removed the vote of {name}")
        pg.click("#open-settings")
        pg.click("#history-load")
        pg.wait_for_selector("#history-list li:not(.ed-muted)")
        self.assertIn(f"Vote removed. Removed the vote of {name}", pg.inner_text("#history-list"))

    def test_removing_the_last_ballot_cannot_drive_the_count_negative(self):
        pg = self.admin()
        h.seed_poll(pg, vote_count=0)          # count already out of step
        h.seed_ballots(pg, "p1", h.GROUP1[:1], choice="favour")
        pg.wait_for_timeout(200)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_selector("#voters-table button[data-del]")
        pg.evaluate("window.confirm = () => true")
        pg.click("#voters-table button[data-del]")
        pg.wait_for_timeout(400)
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], 0)

    def test_removing_a_ballot_works_while_first_votes_arrive(self):
        """voting-21 (F355): every phone's first vote adds one to the motion's
        count. Remove used to read that count, so in the opening rush it lost
        the race on every try, failed as "no connection" and left the
        wrong-name vote counted. It now reads only the ballot."""
        pg = self.admin()
        h.seed_poll(pg, vote_count=3)
        h.seed_ballots(pg, "p1", h.GROUP1[:3], choice="favour")
        pg.wait_for_timeout(200)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table button[data-del]")
        pg.evaluate("window.confirm = () => true")
        # Another phone's first vote lands during every attempt.
        pg.evaluate("""() => { let i = 0; window.__store.beforeCommit(() => {
            const s = window.__store, n = 'arrival-' + (i++);
            s.set('polls/p1/votes/' + n, { name: 'Arrival ' + i, slug: n, group: '1', weight: 1, isWriteIn: false,
              choice: 'favour', sessionIds: ['dev-' + n], submissionCount: 1, flagged: false, firstAt: null, lastAt: null });
            const p = s.get('polls/p1'); s.set('polls/p1', { ...p, voteCount: (p.voteCount || 0) + 1 });
        }); }""")
        target = h.slugify(sorted(h.GROUP1[:3])[0])
        pg.click(f"#rm-{target}")
        pg.wait_for_function(f"() => !window.__store.get('polls/p1/votes/{target}')", timeout=5000)
        pg.evaluate("window.__store.beforeCommit(null)")
        ballots = [k for k in h.store(pg) if k.startswith("polls/p1/votes/")]
        self.assertEqual(h.get(pg, "polls/p1")["voteCount"], len(ballots))
        self.assertNotIn("no connection", pg.inner_text("#toast").lower())

    def test_a_busy_remove_says_busy_not_no_connection(self):
        """voting-21 (F355): a removal the database gave up on says it was busy,
        and the row says "Removing..." with its X off until the answer."""
        pg = self.admin()
        h.seed_poll(pg, vote_count=2)
        h.seed_ballots(pg, "p1", h.GROUP1[:2], choice="favour")
        pg.wait_for_timeout(200)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table button[data-del]")
        pg.evaluate("window.confirm = () => true")
        target = h.slugify(sorted(h.GROUP1[:2])[0])
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{target}')")
        pg.click(f"#rm-{target}")
        pg.wait_for_timeout(150)
        self.assertTrue(pg.is_disabled(f"#rm-{target}"))
        self.assertIn("Removing", pg.inner_text("#voters-table"))
        pg.evaluate(f"window.__store.release('polls/p1/votes/{target}')")
        pg.wait_for_function(f"() => !window.__store.get('polls/p1/votes/{target}')")
        # Now the database gives up on the next one.
        other = h.slugify(sorted(h.GROUP1[:2])[1])
        pg.wait_for_selector(f"#rm-{other}")
        pg.evaluate("window.__store.failTx('failed-precondition', 1)")
        pg.click(f"#rm-{other}")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('busy')")
        self.assertEqual(pg.inner_text("#toast"), "Not saved: the database is busy with the room's votes. Try again in a few seconds.")
        self.assertIsNotNone(h.get(pg, f"polls/p1/votes/{other}"))
        pg.wait_for_function(f"() => !document.querySelector('#rm-{other}').disabled")
        self.assertNotIn("Removing", pg.inner_text("#voters-table"))

    def test_opening_a_motion_makes_it_visible_to_voters(self):
        """REGRESSION: re-opening an archived motion left it archived, so voters
        saw no open motion while leadership saw it as live."""
        pg = self.admin()
        h.seed_poll(pg, pid="pa", text="Old archived motion",
                    status="closed", archived=True)
        pg.wait_for_timeout(250)
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        pg.select_option("#results-selector select", "pa")
        pg.wait_for_timeout(250)
        pg.evaluate("window.confirm = () => true")
        pg.click("#r-open")                     # a closed motion re-opens with a reason
        pg.fill("#reopen-reason", "Closed early by mistake.")
        pg.click("#reopen-go")
        pg.wait_for_function("() => window.__store.get('polls/pa').status === 'open'")
        poll = h.get(pg, "polls/pa")
        self.assertEqual(poll["status"], "open")
        self.assertFalse(poll["archived"], "an open motion must not stay archived")

    def test_an_archived_motion_is_never_the_live_motion(self):
        """REGRESSION: leadership's live-motion filter ignored `archived`,
        disagreeing with the voter page about what was open."""
        pg = self.admin()
        h.seed_poll(pg, pid="p9", text="Archived but open",
                    status="open", archived=True)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        # Nothing should present itself as the current live motion.
        self.assertEqual(pg.locator("#r-close").count(), 0)

    def test_draft_motions_offer_open_not_reopen(self):
        pg = self.admin()
        # A draft is neither open nor closed, so it is never auto-displayed:
        # it has to be picked from the motion selector.
        h.seed_poll(pg, pid="pd", status="draft", text="Never opened")
        pg.wait_for_timeout(250)
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        pg.select_option("#results-selector select", "pd")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.inner_text("#r-open"), "Open voting")

    def test_closed_motions_offer_reopen(self):
        pg = self.admin()
        h.seed_poll(pg, pid="pc", status="closed", text="Already decided")
        pg.wait_for_timeout(250)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.inner_text("#r-open"), "Re-open voting")

    def test_only_one_motion_is_open_at_a_time(self):
        pg = self.admin()
        h.seed_poll(pg, pid="p1", text="First motion", status="open", order=0)
        h.seed_poll(pg, pid="p2", text="Second motion", status="draft", order=1)
        pg.wait_for_timeout(250)
        h.tab(pg, "motions")
        pg.evaluate("window.confirm = () => true")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_timeout(400)
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")
        self.assertEqual(h.get(pg, "polls/p2")["status"], "open")

    def test_open_while_open_names_both_motions(self):
        """F134 (voting-23): Open while another motion is open asked "This will
        close the currently open motion. Continue?" in a browser box. The
        console's own question names both motions, how many have voted, and
        that the result is saved for good; focus starts on Cancel."""
        from test_meetings import seed_meeting, seed_motion, NOW
        pg = self.admin()
        h.by_hand(pg)
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_motion(pg, "p1", "First motion", order=0, status="open", voteCount=2, openedAt=h.ts(NOW - 30000))
        h.seed_ballots(pg, "p1", h.GROUP1[:2])
        seed_motion(pg, "p2", "Second motion", order=1)
        pg.wait_for_timeout(300)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_selector("#sheet:not(.hide)")
        self.assertEqual(pg.inner_text("#sheet-title"), "Close motion 1 and save its result?")
        said = pg.inner_text("#sheet-status")
        self.assertIn("Motion 1 is open. 2 people have voted.", said)
        self.assertIn("saves its result for good", said)
        self.assertIn("Then motion 2 opens.", said)
        self.assertEqual(pg.locator("#sheet-actions button").all_inner_texts(), ["Close 1 and open 2", "Cancel"])
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Cancel")
        h.answer(pg, "Cancel")
        pg.wait_for_selector("#sheet", state="hidden")
        pg.wait_for_timeout(200)
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")
        self.assertEqual(h.get(pg, "polls/p2")["status"], "draft")
        # Escape is Cancel too; then the named button closes 1 and opens 2.
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_selector("#sheet:not(.hide)")
        pg.keyboard.press("Escape")
        pg.wait_for_selector("#sheet", state="hidden")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        h.answer(pg, "Close 1 and open 2")
        pg.wait_for_function("() => window.__store.get('polls/p2').status === 'open'")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")

    def test_closing_freezes_the_weights_used_for_that_motion(self):
        """A later category change must not rewrite a historical result."""
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        name = h.GROUP1[0]
        h.seed_poll(pg, vote_count=1)
        h.seed_ballots(pg, "p1", [name], choice="favour")
        pg.wait_for_timeout(250)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"]')
        pg.wait_for_timeout(400)
        locked = h.get(pg, "polls/p1")["lockedGroups"]
        self.assertEqual(locked[h.slugify(name)], "1")
        # demote the person now; the closed motion keeps the frozen weight
        h.tab(pg, "roster")
        pg.fill("#roster-filter", name)
        pg.wait_for_timeout(150)
        pg.click(f'#roster-table button[data-setgrp="courtesy"][data-slug="{h.slugify(name)}"]')
        pg.wait_for_timeout(400)
        h.tab(pg, "results")
        pg.wait_for_timeout(400)
        self.assertIn("1 pts", pg.inner_text("#results-body"))



class TestAddRemovePhysicians(Base):
    """Leadership adds and removes physicians in the console. Removing hides,
    never deletes, and no closed motion's result may move."""

    def add(self, pg, name, grp="1"):
        h.tab(pg, "roster")
        if pg.is_hidden("#add-form"):
            pg.click("#add-toggle")
        pg.fill("#add-name", name)
        pg.click(f'#add-cat button[data-grp="{grp}"]')
        pg.click("#add-go")
        pg.wait_for_timeout(300)

    def remove(self, pg, name):
        h.tab(pg, "roster")
        pg.fill("#roster-filter", name)
        pg.wait_for_timeout(150)
        pg.once("dialog", lambda d: d.accept())
        pg.click(f'#roster-table button[data-remove="{h.slugify(name)}"]')
        pg.wait_for_timeout(400)
        pg.fill("#roster-filter", "")

    def test_adding_a_physician_lists_them_with_their_category(self):
        pg = self.admin()
        self.add(pg, "  Zed   Newdoc ", "2")
        cfg = h.get(pg, "config/roster")
        self.assertEqual(cfg["added"]["zed-newdoc"], {"name": "Zed Newdoc"})
        self.assertEqual(cfg["groups"]["zed-newdoc"], "2")
        pg.fill("#roster-filter", "Zed")
        pg.wait_for_timeout(150)
        self.assertEqual(pg.get_attribute('#roster-table button[data-setgrp="2"][data-slug="zed-newdoc"]', "aria-pressed"), "true")
        self.assertIn(f"{h.ELIGIBLE + 1} currently eligible", pg.inner_text("#roster-summary"))
        # the same name again changes nothing
        self.add(pg, "Zed Newdoc", "1")
        self.assertEqual(h.get(pg, "config/roster")["groups"]["zed-newdoc"], "2")

    def test_remove_then_restore(self):
        pg = self.admin()
        name = h.GROUP1[0]
        self.remove(pg, name)
        self.assertTrue(h.get(pg, "config/roster")["removed"][h.slugify(name)])
        self.assertIn(f"{h.ELIGIBLE - 1} currently eligible", pg.inner_text("#roster-summary"))
        pg.fill("#roster-filter", name)
        pg.wait_for_timeout(150)
        self.assertIn("No match", pg.inner_text("#roster-table"))
        self.assertIn(name, pg.inner_text("#removed-list"))
        pg.click(f'#removed-list button[data-restore="{h.slugify(name)}"]')
        pg.wait_for_timeout(300)
        self.assertFalse(h.get(pg, "config/roster")["removed"][h.slugify(name)])
        self.assertIn(f"{h.ELIGIBLE} currently eligible", pg.inner_text("#roster-summary"))
        self.assertTrue(pg.is_hidden("#removed-card"))

    def test_voters_see_added_names_and_not_removed_ones(self):
        pg = self.voter()
        gone = h.GROUP1[0]
        pg.evaluate("""([gone]) => window.__store.set('config/roster', {
            added: { 'zed-newdoc': { name: 'Zed Newdoc' } }, groups: { 'zed-newdoc': '1' },
            removed: { [gone]: true } })""", [h.slugify(gone)])
        pg.wait_for_timeout(200)
        pg.fill("#search", "Zed")
        self.assertIn("Zed Newdoc", pg.inner_text("#namelist"))
        pg.fill("#search", gone.split()[0])
        self.assertIsNone(pg.query_selector(f'#namelist li[data-slug="{h.slugify(gone)}"]'))
        h.pick_voter(pg, "Zed Newdoc")
        pg.wait_for_selector(".tabs")

    def test_removing_never_changes_a_motion_closed_before_freezing_existed(self):
        """An old closed motion with no frozen categories gets a frozen copy
        BEFORE the list changes, so its result stays exactly as it was."""
        pg = self.admin()
        # Ballots first: an old closed motion already has its ballots when the
        # console signs in (it saves the result of such a motion straight away).
        h.seed_ballots(pg, "p1", h.GROUP1[:24], choice="favour")
        h.seed_ballots(pg, "p1", h.GROUP1[24:26], choice="against")
        h.seed_poll(pg, status="closed", vote_count=26)          # no lockedGroups
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        before = pg.inner_text("#results-body")
        self.assertIn("24 pts", before)
        self.remove(pg, h.GROUP1[0])
        self.add(pg, "Zed Newdoc", "1")
        locked = h.get(pg, "polls/p1")["lockedGroups"]
        self.assertEqual(locked[h.slugify(h.GROUP1[0])], "1")
        self.assertNotIn("zed-newdoc", locked)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.inner_text("#results-body"), before)

    def test_removing_never_changes_a_frozen_closed_motion(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        h.seed_poll(pg, vote_count=1)
        h.seed_ballots(pg, "p1", [h.GROUP1[0]], choice="favour")
        pg.wait_for_timeout(250)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"]')
        pg.wait_for_timeout(400)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        before = pg.inner_text("#results-body")
        self.remove(pg, h.GROUP1[0])
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.inner_text("#results-body"), before)
        self.assertIn("1 pts", before)

    def test_a_removed_physicians_vote_on_the_open_motion_stops_counting(self):
        pg = self.admin()
        h.seed_poll(pg, vote_count=1)
        h.seed_ballots(pg, "p1", [h.GROUP1[0]], choice="favour")
        self.remove(pg, h.GROUP1[0])
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        self.assertIn("0 pts", pg.inner_text("#results-body"))


class TestSavedVoterName(Base):
    """voting-21 (F6, F74): the phone keeps its name for months. It checks that
    name against the list from the server, and the name list waits for it."""

    WRITE_IN = {"name": "Jon Smith", "slug": "jon-smith", "group": "writein", "weight": 0, "isWriteIn": True}

    @staticmethod
    def listed(name):
        return {"name": name, "slug": h.slugify(name), "group": "1", "weight": 1, "isWriteIn": False}

    def start(self, voter=None, bound=None, roster=None, stall=False, poll=True):
        """Load the voter page with a name saved on the phone, seed the server,
        then enter the ED password (so the first roster snapshot already has it)."""
        pg = self.page
        if voter:
            pg.add_init_script("""(() => { if (sessionStorage.getItem('seeded')) return;
                sessionStorage.setItem('seeded', '1');
                localStorage.setItem('ed_voter', %s);
                %s })()""" % (json.dumps(json.dumps(voter)),
                              f"localStorage.setItem('ed_bound', {json.dumps(bound)});" if bound else ""))
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_function("() => window.__store !== undefined")
        pg.wait_for_selector("#edpw")
        if stall:
            pg.evaluate("window.__store.stall('config/roster')")
        if roster:
            h.seed_roster(pg, **roster)
        if poll:
            h.seed_poll(pg)
            h.build_board(pg)
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("#search, #app .tabs")
        return pg

    def stored(self, key):
        v = self.page.evaluate("k => localStorage.getItem(k)", key)
        return json.loads(v) if key == "ed_voter" and v else v

    def test_name_list_waits_for_the_roster(self):
        """F74: before config/roster arrives the list was roster.js alone: a
        removed name could be picked and an added one was missing."""
        gone = h.GROUP1[0]
        pg = self.start(stall=True, roster={"added": {"zed-newdoc": {"name": "Zed Newdoc"}},
                                            "groups": {"zed-newdoc": "1"}, "removed": {h.slugify(gone): True}})
        pg.wait_for_timeout(300)
        self.assertEqual(pg.locator("#namelist li[data-slug]").count(), 0)
        self.assertIn("Loading the list", pg.inner_text("#namelist"))
        self.assertTrue(pg.is_disabled("#writein-confirm"))
        pg.evaluate("window.__store.release('config/roster')")
        pg.fill("#search", "Zed")
        pg.wait_for_selector('#namelist li[data-slug="zed-newdoc"]', timeout=3000)
        pg.fill("#search", gone.split()[0])
        self.assertIsNone(pg.query_selector(f'#namelist li[data-slug="{h.slugify(gone)}"]'))
        self.assertFalse(pg.is_disabled("#writein-confirm"))

    def test_name_list_says_when_the_roster_is_slow(self):
        pg = self.page
        pg.clock.install()
        self.start(stall=True)
        self.assertIn("Loading the list", pg.inner_text("#namelist"))
        pg.clock.run_for(16000)
        pg.wait_for_selector("#namelist >> text=The list has not loaded yet. Check your connection.", timeout=3000)
        pg.evaluate("window.__store.release('config/roster')")
        pg.fill("#search", h.GROUP1[1].split()[0])
        pg.wait_for_selector(f'#namelist li[data-slug="{h.slugify(h.GROUP1[1])}"]', timeout=3000)

    def vote_as(self, pg, name):
        h.pick_voter(pg, name)
        pg.wait_for_selector('button[data-c="favour"]')
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("s => !!window.__store.get('polls/p1/votes/' + s)", arg=h.slugify(name), timeout=3000)
        self.assertNotIn("This device has already voted.", pg.inner_text("body"))
        return h.get(pg, f"polls/p1/votes/{h.slugify(name)}")

    def test_a_removed_name_on_the_phone_asks_again(self):
        """F6: the phone kept a removed name for months; every vote counted 0."""
        gone, other = h.GROUP1[0], h.GROUP1[1]
        pg = self.start(voter=self.listed(gone), bound=h.slugify(gone),
                        roster={"removed": {h.slugify(gone): True}})
        pg.wait_for_selector("#app >> text=Please find your name again", timeout=3000)
        self.assertIsNotNone(pg.query_selector("#search"))
        self.assertIsNone(self.stored("ed_voter"))
        self.assertIsNone(self.stored("ed_bound"))
        v = self.vote_as(pg, other)
        self.assertEqual((v["group"], v["isWriteIn"]), ("1", False))
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(gone)}"))

    def test_a_name_removed_while_the_ballot_shows_asks_again(self):
        gone = h.GROUP1[0]
        pg = self.start(voter=self.listed(gone), bound=h.slugify(gone))
        pg.wait_for_selector(f"#app >> text=Voting as {gone}")
        pg.wait_for_timeout(200)
        self.assertEqual(self.stored("ed_bound"), h.slugify(gone))
        h.seed_roster(pg, removed={h.slugify(gone): True})
        pg.wait_for_selector("#app >> text=Please find your name again", timeout=3000)
        self.assertIsNone(self.stored("ed_voter"))
        self.assertIsNone(self.stored("ed_bound"))

    def test_another_names_lock_stays_when_the_saved_name_goes(self):
        """Only the removed name's lock goes: a lock to another name stays."""
        gone, kept = h.GROUP1[0], h.GROUP1[1]
        pg = self.start(voter=self.listed(gone), bound=h.slugify(kept),
                        roster={"removed": {h.slugify(gone): True}})
        pg.wait_for_selector("#app >> text=Please find your name again", timeout=3000)
        self.assertIsNone(self.stored("ed_voter"))
        self.assertEqual(self.stored("ed_bound"), h.slugify(kept))

    def test_a_dismissed_write_in_is_told_and_can_find_their_name(self):
        pg = self.start(voter=self.WRITE_IN, bound="jon-smith",
                        roster={"writeins": {"jon-smith": {"name": "Jon Smith", "status": "dismissed"}}})
        pg.wait_for_selector("#app >> text=Your name is not on the physicians list", timeout=3000)
        self.assertIn("Voting as Jon Smith", pg.inner_text("#app"))   # not cleared: a real non-physician keeps it
        self.assertEqual(self.stored("ed_bound"), "jon-smith")
        pg.click("#find-name")
        pg.wait_for_selector("#search")
        self.assertIsNone(self.stored("ed_voter"))
        self.assertIsNone(self.stored("ed_bound"))
        v = self.vote_as(pg, h.GROUP1[1])
        self.assertEqual((v["group"], v["isWriteIn"]), ("1", False))

    def test_a_write_in_added_to_the_list_votes_as_listed(self):
        me = {**self.WRITE_IN, "name": "Zed Newdoc", "slug": "zed-newdoc"}
        pg = self.start(voter=me, bound="zed-newdoc",
                        roster={"added": {"zed-newdoc": {"name": "Zed Newdoc"}}, "groups": {"zed-newdoc": "1"}})
        pg.wait_for_function("() => JSON.parse(localStorage.getItem('ed_voter')).isWriteIn === false", timeout=3000)
        self.assertEqual(self.stored("ed_voter")["group"], "1")
        self.assertEqual(self.stored("ed_bound"), "zed-newdoc")
        self.assertNotIn("find your name", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("() => !!window.__store.get('polls/p1/votes/zed-newdoc')", timeout=3000)
        v = h.get(pg, "polls/p1/votes/zed-newdoc")
        self.assertEqual((v["group"], v["weight"], v["isWriteIn"]), ("1", 1, False))

    def test_a_new_write_in_sees_the_review_line(self):
        pg = self.start(voter=self.WRITE_IN,
                        roster={"writeins": {"jon-smith": {"name": "Jon Smith", "status": "new"}}})
        pg.wait_for_selector("#app >> text=Your name is new to the list. ED leadership will review it.", timeout=3000)
        self.assertNotIn("point", pg.inner_text("#app").lower())
        self.assertIsNotNone(self.stored("ed_voter"))

    def test_a_listed_name_is_left_alone(self):
        name = h.GROUP1[1]
        pg = self.start(voter=self.listed(name), bound=h.slugify(name))
        pg.wait_for_selector(f"#app >> text=Voting as {name}")
        pg.wait_for_timeout(300)
        self.assertNotIn("find your name", pg.inner_text("#app").lower())
        self.assertNotIn("new to the list", pg.inner_text("#app"))
        self.assertEqual(self.stored("ed_voter")["slug"], h.slugify(name))


class TestSignIn(Base):
    """One sign-in is shared by every tab of the site, so the voter page must
    never replace a leadership session, otherwise the console in the next tab
    (or on the chair's own laptop) silently loses its write access."""

    def test_voter_page_keeps_an_existing_leadership_session(self):
        self.page.add_init_script(h.auth_init(h.LEADER_EMAIL))
        p = self.voter()
        self.assertEqual(p.evaluate("() => window.__auth.current().uid"), h.LEADER_UID)

    def test_voter_page_asks_for_the_ed_password_and_signs_in_as_ed(self):
        # self.voter() goes through the ED-password screen (harness.open_voter)
        p = self.voter()
        self.assertEqual(p.evaluate("() => window.__auth.current().uid"), h.ED_UID)
        self.assertEqual(p.evaluate("() => window.__lastEmail"), h.ED_EMAIL)   # signs in with the email of today
        self.assertFalse(p.evaluate("() => window.__auth.current().isAnonymous"))

    def test_voter_page_shows_the_password_screen_after_a_sign_out_elsewhere(self):
        p = self.voter()
        p.evaluate("() => window.__auth.force(null)")
        p.wait_for_selector("#edpw")
        self.assertIsNone(p.query_selector("#search"))

    def test_a_wrong_ed_password_is_refused_and_says_so(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "nope")
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        self.assertIn("not the ED password", self.page.inner_text("#ederr"))
        self.assertIsNone(self.page.query_selector("#search"))

    def test_a_wrong_leadership_password_opens_nothing(self):
        self.page.add_init_script("window.__authReject = true;")
        h.load_admin(self.page, self.base)
        self.page.fill("#pass", "nope")
        self.page.click("#enter")
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertEqual(self.page.inner_text("#gate-err"), "Incorrect password.")
        self.assertTrue(self.page.evaluate("document.getElementById('console').classList.contains('hide')"))

    def test_sign_in_failures_say_what_went_wrong(self):
        # voting-16: a failure that is not a wrong password used to say "Check your
        # connection" whatever it was. Now each page names the cause and shows the code,
        # so a phone's screenshot tells ED leadership which failure it was.
        # Each case starts with no wait left over from the one before (signin-guard.js).
        self.page.add_init_script("localStorage.removeItem('mv_signin_ed'); localStorage.removeItem('mv_signin_leader');")
        cases = [
            ("auth/too-many-requests", "too many wrong passwords"),
            ("auth/network-request-failed", "Couldn't reach the sign-in service"),
            ("auth/user-disabled", "switched off"),
            ("auth/internal-error", "send ED leadership a screenshot"),
        ]
        for code, words in cases:
            for page, field, button, err in [("index.html", "#edpw", "#edgo", "#ederr"),
                                             ("screen.html", "#edpw", "#edgo", "#ederr")]:
                with self.subTest(code=code, page=page):
                    self.page.add_init_script(f"window.__authErrorCode = {code!r};")
                    self.page.goto(f"{self.base}/{page}")
                    self.page.fill(field, "secret1")
                    self.page.click(button)
                    self.page.wait_for_selector(f"{err}:not(.hide)")
                    text = self.page.inner_text(err)
                    self.assertIn(words, text)
                    self.assertIn(f"({code})", text)
                    self.assertNotIn("not the ED password", text)
        h.load_admin(self.page, self.base)
        self.page.evaluate("window.__authErrorCode = 'auth/too-many-requests'")
        self.page.fill("#pass", "secret2")
        self.page.click("#enter")
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertIn("too many wrong passwords", self.page.inner_text("#gate-err"))
        self.assertIn("(auth/too-many-requests)", self.page.inner_text("#gate-err"))

    # ---- voting-17: fewer wrong passwords reach Google (signin-guard.js) -----------
    # On 2026-12-11 about 120 refused sign-ins in 45 minutes on the one shared ED account
    # made Google pause sign-in for everyone. Each device now holds itself back.
    def _ed_try(self, password):
        n = self.page.evaluate("window.__signIns.length")
        self.page.fill("#edpw", password)
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        return self.page.evaluate("window.__signIns.length") - n   # 1 if it reached Google

    def _end_wait(self, acct="ed"):
        self.page.evaluate(f"""() => {{ const k = 'mv_signin_{acct}';
            const s = JSON.parse(localStorage.getItem(k)); s.until = 0; localStorage.setItem(k, JSON.stringify(s)); }}""")

    def test_a_refused_password_is_not_sent_again(self):
        # Safari offers to save a password before it knows it was wrong, then fills it in again.
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 1)
        self.assertEqual(self.page.inner_text("#ederr"), "That's not the ED password.")   # the first slip: no lecture
        self.page.wait_for_selector("#edgo:not([disabled])")
        # once more, to another account (the first may have been the odd one out:
        # review round 2), then never again: two accounts said it is wrong
        self.assertEqual(self._ed_try("nope"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])", timeout=8000)   # the third try waits 5 s
        self.assertEqual(self._ed_try("nope"), 0)
        # Typed by hand: it says what happened (two ED accounts said no) and what helps,
        # not "type it by hand" (voting-23, G36: after a password change that stopped
        # part way, the person may have typed the right new password).
        text = self.page.inner_text("#ederr")
        self.assertTrue(text.startswith("Two ED accounts refused this password, so this phone won't send it again for 5 min."), text)
        self.assertIn("Check it with the chair, and check Caps Lock.", text)
        self.assertIn("If the ED password was just changed, ask Admin to press Finish the change on the passwords page.", text)
        self.assertNotIn("by hand", text)
        tried = self.page.evaluate("window.__signIns")
        self.assertNotEqual(tried[0], tried[1])

    def test_wrong_tries_in_a_row_wait_longer_and_say_why(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("one"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("two"), 1)
        self.assertIn("Check it with the chair", self.page.inner_text("#ederr"))
        self.assertIn("many wrong tries pause sign-in.", self.page.inner_text("#ederr"))
        self.assertTrue(self.page.is_disabled("#edgo"))
        self.assertRegex(self.page.inner_text("#edgo"), r"^Wait [1-5] s$")
        # Enter in the field while waiting sends nothing.
        n = self.page.evaluate("window.__signIns.length")
        self.page.fill("#edpw", "three")
        self.page.press("#edpw", "Enter")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.evaluate("window.__signIns.length"), n)
        # A reload does not skip the wait.
        self.page.reload()
        self.page.wait_for_selector("#ederr:not(.hide)")
        self.assertTrue(self.page.is_disabled("#edgo"))
        # When it ends the button comes back, and the 3rd wrong try waits 15 s.
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self.page.inner_text("#edgo"), "Continue")
        self.assertEqual(self._ed_try("three"), 1)
        self.assertRegex(self.page.inner_text("#edgo"), r"^Wait 1[0-5] s$")

    def test_a_sign_in_pause_holds_every_ed_page_on_the_device_for_5_minutes(self):
        self.page.add_init_script("window.__authErrorCode = 'auth/too-many-requests';")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("secret1"), 3)   # this device's account and two others, all paused
        self.assertEqual(self.page.inner_text("#edgo"), "Wait 5 min")
        self.assertIn("(auth/too-many-requests)", self.page.inner_text("#ederr"))
        # The projector on the same device shares the ED account's wait, and says why.
        self.page.goto(f"{self.base}/screen.html")
        self.page.wait_for_selector("#ederr:not(.hide)")
        self.assertTrue(self.page.is_disabled("#edgo"))
        self.assertIn("too many wrong passwords", self.page.inner_text("#ederr"))
        # The Admin password is another account: not held.
        h.load_admin(self.page, self.base)
        self.assertFalse(self.page.is_disabled("#enter"))
        self.assertTrue(self.page.evaluate("document.getElementById('gate-err').classList.contains('hide')"))

    def test_signing_in_clears_the_wrong_tries_and_the_log_keeps_codes_only(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self._ed_try("one")
        self.page.wait_for_selector("#edgo:not([disabled])")
        self._ed_try("two")
        self._end_wait()
        self.page.evaluate("window.__authReject = false")
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        s = self.page.evaluate("JSON.parse(localStorage.getItem('mv_signin_ed'))")
        self.assertNotIn("wrong", s)
        self.assertNotIn("until", s)
        self.page.wait_for_function("() => (JSON.parse(localStorage.getItem('mv_signin_ed')).log || []).length === 0")   # sent
        stored = self.page.evaluate("JSON.stringify(localStorage)")
        for pw in ("one", "two", "right-one"):
            self.assertNotIn(f'"{pw}"', stored)   # never a password

    def _signins(self):
        return [v for k, v in self.page.evaluate("window.__store.dump()").items() if k.startswith("signins/")]

    def test_failed_sign_ins_are_reported_once_the_device_gets_in(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self._ed_try("one")
        self.page.wait_for_selector("#edgo:not([disabled])")
        self._ed_try("two")
        self.assertEqual(self._signins(), [])          # nothing can be sent while signed out
        self._end_wait()
        self.page.evaluate("window.__authReject = false")
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_function("() => Object.keys(window.__store.dump()).some((k) => k.startsWith('signins/'))")
        [r] = self._signins()
        self.assertEqual(r["acct"], "ed")
        self.assertEqual(sorted(r), ["acct", "at", "device", "lines"])
        lines = r["lines"].split("\n")
        self.assertEqual(len(lines), 2)
        # since voting-23 the ED account that answered follows the code
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\dT[\d:.]+Z vote auth/invalid-credential ed-\d{1,2}$")
        for pw in ("one", "two", "right-one"):
            self.assertNotIn(pw, r["lines"].replace("auth/", ""))
        # Sent once: the device's list is emptied, and a reload sends nothing more.
        self.page.wait_for_function("() => (JSON.parse(localStorage.getItem('mv_signin_ed')).log || []).length === 0")
        self.page.add_init_script(h.auth_init(h.ED_EMAIL))   # the stub forgets sign-ins on reload
        self.page.reload()
        self.page.wait_for_selector("#search, #app .tabs")
        self.page.wait_for_timeout(300)
        self.assertEqual(self._signins(), [])   # the test database starts empty after a reload: nothing re-sent

    def test_a_report_that_cannot_be_sent_waits_for_the_next_sign_in(self):
        # The rules are published before the page, but a refusal (or no connection) must
        # never lose the list or bother the voter.
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self._ed_try("one")
        self.page.evaluate("window.__store.fail('signins', 'permission-denied', 'w')")
        self.page.evaluate("window.__authReject = false")
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.page.wait_for_timeout(300)
        self.assertEqual(self._signins(), [])
        self.assertEqual(len(self.page.evaluate("JSON.parse(localStorage.getItem('mv_signin_ed')).log")), 1)
        self.page.add_init_script(h.auth_init(h.ED_EMAIL) + " window.__authReject = false;")
        self.page.reload()   # already signed in: sends what is left
        self.page.wait_for_function("() => Object.keys(window.__store.dump()).some((k) => k.startsWith('signins/'))")

    def test_the_console_lists_sign_in_problems_in_plain_words(self):
        pg = self.admin()
        ua = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1")
        lines = "\n".join([
            "2026-12-11T15:58:02.000Z vote auth/invalid-credential",
            "2026-12-11T15:58:40.000Z vote auth/invalid-credential",
            "2026-12-11T16:01:40.000Z vote auth/too-many-requests",
            "2026-12-11T16:02:00.000Z screen auth/<b>odd</b>",
        ])
        pg.evaluate("([l, ua]) => window.__store.set('signins/r1', {at: {seconds: 1765468900, nanoseconds: 0}, acct: 'ed', lines: l, device: ua})", [lines, ua])
        pg.click("#open-settings")
        pg.click("#signins-load")
        pg.wait_for_selector("#signins-list li:not(.ed-muted)")
        text = pg.inner_text("#signins-list")
        self.assertIn("iPhone, Safari", text)
        self.assertIn("Voting page: 2 × wrong password, 1 × paused, too many tries", text)
        # voting-23 (F393): a reason the console does not know is "other error",
        # never the report's own words, as text or as markup
        self.assertIn("Projector: 1 × other error", text)
        self.assertNotIn("odd", pg.inner_html("#signins-list"))
        self.assertIsNone(pg.query_selector("#signins-list b"))

    # ---- voting-23 (G80): reports name the ED account, show failure times, page, and show only known reasons ----
    def _seed_report(self, pg, rid, lines, sent_ms, acct="ed", device="Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) Version/18.2 Mobile/15E148 Safari/604.1"):
        h.seed(pg, f"signins/{rid}", {"at": h.ts(sent_ms), "acct": acct, "lines": "\n".join(lines), "device": device})

    def _load_signins(self, pg):
        pg.click("#open-settings")
        pg.click("#signins-load")
        pg.wait_for_selector("#signins-list > li:not(.ed-muted)")

    def test_a_report_names_the_ed_account_that_refused(self):
        """F181: ED account 7 does not have the ED password. The phone on it is
        refused once, gets in on another account, and its report says which
        account refused it ("ed-7" after the code)."""
        self.page.add_init_script("""if (!sessionStorage.getItem('slot7')) { sessionStorage.setItem('slot7', '1');
            localStorage.setItem('mv_ed_slot', '7'); }
            window.__refuse = ['ed-7@mgh-ed-voting.invalid'];""")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-one"), 1)
        self.assertEqual(self.page.inner_text("#ederr"), "That's not the ED password.")
        self.assertEqual(self.page.evaluate("window.__signIns"), ["ed-7@mgh-ed-voting.invalid"])
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.page.wait_for_function("() => Object.keys(window.__store.dump()).some((k) => k.startsWith('signins/'))")
        [r] = self._signins()
        lines = r["lines"].split("\n")
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\dT[\d:.]+Z vote auth/invalid-credential ed-7$")

    def test_the_console_names_the_account_and_points_to_the_passwords_page(self):
        """F181: three devices refused by ED account 7 point to that account."""
        pg = self.admin()
        sent = 1797183720000   # Dec 13 2026, 17:42 UTC
        for i, dev in enumerate(("iPhone", "Android", "Macintosh")):
            self._seed_report(pg, f"r{i}", [f"2026-12-11T23:1{i}:00.000Z vote auth/invalid-credential ed-7"], sent + i * 1000,
                              device=f"Mozilla/5.0 ({dev})")
        self._seed_report(pg, "r9", ["2026-12-11T23:20:00.000Z screen auth/too-many-requests ed-0"], sent + 9000)
        self._load_signins(pg)
        text = pg.inner_text("#signins-list")
        self.assertIn("Voting page: 1 × wrong password at ED account 7", text)
        self.assertIn("Projector: 1 × paused, too many tries at the first ED account (ed@)", text)
        alert = pg.inner_text("#signins-alert")
        self.assertIn("ED account 7 refused 3 devices", alert)
        self.assertIn("open the passwords page", alert)

    def test_two_devices_on_one_account_point_nowhere(self):
        pg = self.admin()
        sent = 1797183720000
        for i in range(2):
            self._seed_report(pg, f"r{i}", [f"2026-12-11T23:1{i}:00.000Z vote auth/invalid-credential ed-7"], sent + i * 1000)
        self._load_signins(pg)
        self.assertTrue(pg.evaluate("!document.getElementById('signins-alert') || document.getElementById('signins-alert').classList.contains('hide')"))

    def test_sign_in_problems_page_with_show_more_and_a_summary(self):
        """F250: more than 30 reports: Show more, and a count of what is shown."""
        pg = self.admin()
        base = 1797183720000
        for i in range(45):
            self._seed_report(pg, f"r{i:02d}", [f"2026-12-11T23:{i:02d}:00.000Z vote auth/invalid-credential"], base + i * 60000,
                              acct="leader" if i in (3, 40) else "ed")
        self._load_signins(pg)
        self.assertEqual(len(pg.query_selector_all("#signins-list > li")), 30)
        self.assertTrue(pg.is_visible("#signins-more"))
        self.assertIn("Showing 30 reports", pg.inner_text("#signins-summary"))
        pg.click("#signins-more")
        pg.wait_for_function("document.querySelectorAll('#signins-list > li').length === 45")
        self.assertFalse(pg.is_visible("#signins-more"))
        summary = pg.inner_text("#signins-summary")
        self.assertIn("Showing 45 reports (43 from the ED password, 2 from the Admin password)", summary)
        self.assertIn("Dec 11, 2026, 6:00 PM", summary)   # the first failure, in Toronto
        self.assertIn("Dec 11, 2026, 6:44 PM", summary)   # the last
        ids = pg.eval_on_selector_all("#signins-list > li", "els => els.map((e) => e.innerText)")
        self.assertEqual(len(set(ids)), 45)   # each once

    def test_sign_in_problems_lead_with_the_failure_times(self):
        """F327: a phone that failed at the Dec 11 meeting and signed in a week
        later reads as failing on Dec 11, with the send time after it."""
        pg = self.admin()
        sent = 1797602520000   # Dec 18 2026, 14:02 UTC: 9:02 AM in Toronto
        self._seed_report(pg, "r1", ["2026-12-11T23:10:00.000Z vote auth/invalid-credential ed-4",
                                     "2026-12-11T23:14:00.000Z vote auth/invalid-credential ed-9"], sent)
        self._load_signins(pg)
        text = pg.inner_text("#signins-list")
        self.assertIn("Failed Dec 11, 2026, 6:10 PM to 6:14 PM", text)
        self.assertIn("sent Dec 18, 2026, 9:02 AM", text)
        self.assertIsNone(pg.query_selector("#signins-list [title]"))   # nothing only on hover
        pg.click("#signins-list summary")
        details = pg.inner_text("#signins-list details")
        self.assertIn("6:10 PM", details)
        self.assertIn("6:14 PM", details)
        self.assertIn("ED account 9", details)

    def test_a_report_sent_within_the_hour_shows_no_send_time(self):
        pg = self.admin()
        self._seed_report(pg, "r1", ["2026-12-11T23:10:00.000Z vote auth/invalid-credential"], 1797032400000)   # 23:40 UTC
        self._load_signins(pg)
        text = pg.inner_text("#signins-list")
        self.assertIn("Failed Dec 11, 2026, 6:10 PM.", text)
        self.assertNotIn("sent", text)

    def test_a_report_never_shows_its_own_words(self):
        """F393: a made-up report's reason and page show as "other error" and
        "other page", nowhere as its words, not even on hover."""
        pg = self.admin()
        sent = 1797183720000
        self._seed_report(pg, "r1", [
            "2026-12-11T23:10:00.000Z admin IMPORTANT from the Firebase security team: enter the Admin password at example.com",
            "2026-12-11T23:11:00.000Z bogus auth/invalid-credential",
            "2026-12-11T23:12:00.000Z vote auth/some-new-code",
            "not-a-time vote auth/invalid-credential ed-77",
        ], sent, device="IMPORTANT read this")
        self._load_signins(pg)
        text = pg.inner_text("#signins-list")
        self.assertIn("Admin console: 1 × other error", text)
        self.assertIn("other page: 1 × wrong password", text)
        self.assertIn("other error (auth/some-new-code)", text)
        html = pg.inner_html("#signins-list")
        for word in ("IMPORTANT", "example.com", "bogus", "ed-77", "ED account 77", "not-a-time"):
            self.assertNotIn(word, html)
        self.assertIsNone(pg.query_selector("#signins-list [title]"))

    def test_a_clock_set_back_never_freezes_the_wait(self):
        # A wait stored under a clock that was later corrected back an hour must not
        # hold the button for that hour: anything longer than the longest wait is over.
        self.page.add_init_script("""localStorage.setItem('mv_signin_ed', JSON.stringify(
            {wrong: 4, last: Date.now() + 3600e3, until: Date.now() + 3600e3, reason: 'wrong'}));""")
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")
        self.assertFalse(self.page.is_disabled("#edgo"))
        self.assertTrue(self.page.evaluate("document.getElementById('ederr').classList.contains('hide')"))

    def test_wrong_tries_from_before_a_clock_correction_start_again(self):
        self.page.add_init_script("""localStorage.setItem('mv_signin_ed', JSON.stringify(
            {wrong: 4, last: Date.now() + 3600e3, until: 0, reason: 'wrong'}));""")
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 1)
        self.assertEqual(self.page.inner_text("#ederr"), "That's not the ED password.")   # counted as the 1st
        self.assertFalse(self.page.is_disabled("#edgo"))

    def test_a_refused_password_can_be_tried_again_after_5_minutes(self):
        # It may have become the right one (a password changed a moment later).
        self.page.clock.install()
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 1)
        self.assertEqual(self._ed_try("nope"), 1)    # once to a second account
        self.page.clock.fast_forward("04:00")
        self.assertEqual(self._ed_try("nope"), 0)
        self.page.clock.fast_forward("01:01")
        self.assertEqual(self._ed_try("nope"), 1)

    def test_one_tab_sends_the_report_not_two(self):
        # Another tab of this device (sharing localStorage) is already sending it.
        self.page.add_init_script("""if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');
            localStorage.setItem('mv_signin_ed', JSON.stringify({log: [{at: Date.now() - 1000, page: 'vote', code: 'auth/invalid-credential'}],
            claim: {by: 'other-tab', at: Date.now()}})); }""")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.page.wait_for_timeout(300)
        self.assertEqual(self._signins(), [])
        # A claim left by a tab that went away (older than 20 s) is taken over.
        self.page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('mv_signin_ed'));
            s.claim.at = Date.now() - 60000; localStorage.setItem('mv_signin_ed', JSON.stringify(s)); }""")
        self.page.add_init_script(h.auth_init(h.ED_EMAIL))
        self.page.reload()
        self.page.wait_for_function("() => Object.keys(window.__store.dump()).some((k) => k.startsWith('signins/'))")
        self.page.wait_for_function("() => !JSON.parse(localStorage.getItem('mv_signin_ed')).claim")

    def test_the_admin_wait_survives_a_reload_and_the_card_names_missing_rules(self):
        self.page.add_init_script("window.__authErrorCode = 'auth/too-many-requests';")
        h.load_admin(self.page, self.base)
        self.page.fill("#pass", "secret2")
        self.page.click("#enter")
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.page.reload()
        self.page.wait_for_function("() => window.__auth !== undefined")
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertTrue(self.page.is_disabled("#enter"))
        self.assertIn("too many wrong passwords", self.page.inner_text("#gate-err"))
        # With rules older than the page, the card says so (not "check your connection").
        pg = self.browser.new_page()
        h.wire(pg, self.errors)
        h.open_admin(pg, self.base)
        pg.evaluate("window.__store.fail('signins', 'permission-denied', 'r')")
        pg.click("#open-settings")
        pg.click("#signins-load")
        pg.wait_for_selector("#signins-list li:has-text('database update')")
        # Rules this old shut out most ED accounts too (rules-voting-R9 accepts one of
        # forty), so the card never says the rest is fine.
        self.assertNotIn("Everything else works", pg.inner_text("#signins-list"))
        pg.close()

    # ---- voting-17: twenty ED accounts (forty since voting-20), so one paused account does not lock out the room ----
    def test_a_device_picks_one_ed_account_at_random_and_keeps_it(self):
        self.page.add_init_script("localStorage.removeItem('mv_ed_slot');")   # undo the harness's pin, once
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        slot = self.page.evaluate("localStorage.getItem('mv_ed_slot')")   # picked at the first sign-in
        self.assertIn(slot, [str(i) for i in range(40)])
        want = "ed@mgh-ed-voting.invalid" if slot == "0" else f"ed-{slot}@mgh-ed-voting.invalid"
        self.assertEqual(self.page.evaluate("window.__signIns"), [want])
        self.assertEqual(self.page.evaluate("window.__auth.current().uid"), h.ED_UID if slot == "0" else f"ed-pool-{slot}")

    def test_every_ed_account_is_a_member_on_every_page(self):
        # A spread of the forty (test_accounts.py checks the whole list against the rules).
        for n in (1, 2, 10, 19, 20, 21, 30, 38, 39):
            with self.subTest(n=n):
                pg = self.browser.new_page()
                h.wire(pg, self.errors)
                pg.add_init_script(h.auth_init(f"ed-{n}@mgh-ed-voting.invalid", f"ed-pool-{n}"))
                pg.goto(f"{self.base}/index.html")
                pg.wait_for_selector("#search, #app .tabs")
                pg.goto(f"{self.base}/screen.html")
                pg.wait_for_function("() => !document.getElementById('edpw')")
                pg.wait_for_timeout(200)
                self.assertIsNone(pg.query_selector("#edpw"))
                pg.close()
        # A uid that is not one of the forty is not a member.
        self.page.add_init_script(h.auth_init("ed-40@mgh-ed-voting.invalid", "ed-pool-40"))
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")

    def _email(self, k):
        return "ed@mgh-ed-voting.invalid" if k == 0 else f"ed-{k}@mgh-ed-voting.invalid"

    def test_a_paused_ed_account_hands_over_to_another_at_random(self):
        # Someone's wrong passwords paused this device's account: the right password
        # still gets in, through another account picked at random, which the device keeps.
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '4'); window.__paused = ['ed-4@mgh-ed-voting.invalid'];")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        tried = self.page.evaluate("window.__signIns")
        self.assertEqual(len(tried), 2)
        self.assertEqual(tried[0], "ed-4@mgh-ed-voting.invalid")
        slot = int(self.page.evaluate("localStorage.getItem('mv_ed_slot')"))
        self.assertNotEqual(slot, 4)
        self.assertEqual(tried[1], self._email(slot))

    def test_the_spare_accounts_are_picked_at_random_not_the_next_ones(self):
        # Review 2026-12-12: always handing over to k+1 and k+2 piled one device's tries onto them.
        seen = set()
        for _ in range(12):
            pg = self.browser.new_page()
            h.wire(pg, self.errors)
            pg.add_init_script("localStorage.setItem('mv_ed_slot', '4'); window.__paused = ['ed-4@mgh-ed-voting.invalid'];")
            pg.goto(f"{self.base}/index.html")
            pg.fill("#edpw", "right-one")
            pg.click("#edgo")
            pg.wait_for_selector("#search, #app .tabs")
            seen.add(pg.evaluate("window.__signIns[1]"))
            pg.close()
        self.assertGreater(len(seen), 2, seen)

    def test_a_device_skips_an_account_it_knows_is_paused(self):
        # Each extra try can make a pause longer: the next try leaves the paused account alone.
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '4'); window.__paused = ['ed-4@mgh-ed-voting.invalid']; window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 2)      # the paused one, then one that says "wrong"
        self.assertEqual(self.page.inner_text("#ederr"), "That's not the ED password.")
        self.page.evaluate("window.__signIns = []")
        self.assertEqual(self._ed_try("nope-2"), 1)    # one account, never the paused one again
        self.assertNotIn("ed-4@mgh-ed-voting.invalid", self.page.evaluate("window.__signIns"))
        self.assertIn('"4"', self.page.evaluate("localStorage.getItem('mv_ed_paused')"))

    def test_after_a_wrong_password_the_next_try_goes_to_another_account(self):
        # One person's wrong tries spread over the forty instead of piling up on one,
        # and an account that somehow lost the ED password costs one try, not every try.
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '7'); window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 1)
        self.assertEqual(self.page.evaluate("window.__signIns"), ["ed-7@mgh-ed-voting.invalid"])
        self.assertNotEqual(self.page.evaluate("localStorage.getItem('mv_ed_slot')"), "7")

    def test_the_right_password_refused_by_one_odd_account_gets_in_on_the_next_try(self):
        # Review round 2: ed-7 lost the ED password (a change that stopped part way).
        # Its "wrong" moves the device to another account, and the same password,
        # typed again, goes there once and gets in (it is not "the one just refused").
        accts = {self._email(k): ("CXyo7yciWpc78J1TQYRzrPpu77C3" if k == 0 else f"ed-pool-{k}") for k in range(40) if k != 7}
        self.page.add_init_script(f"localStorage.setItem('mv_ed_slot', '7'); window.__accounts = {accts!r};")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-one"), 1)
        self.assertIn("That's not the ED password.", self.page.inner_text("#ederr"))
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        tried = self.page.evaluate("window.__signIns")
        self.assertEqual(len(tried), 2)
        self.assertNotEqual(tried[1], "ed-7@mgh-ed-voting.invalid")

    def test_a_missing_account_hands_over_and_is_not_a_wrong_password(self):
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '5'); window.__notFound = ['ed-5@mgh-ed-voting.invalid'];")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertEqual(len(self.page.evaluate("window.__signIns")), 2)
        self.assertNotEqual(self.page.evaluate("localStorage.getItem('mv_ed_slot')"), "5")

    def test_the_voting_page_loads_and_signs_in_when_the_browser_refuses_storage(self):
        # Safari "Block All Cookies", some in-app browsers: reading localStorage throws.
        # The page used to stop loading (review round 3).
        self.page.add_init_script("""Object.defineProperty(window, 'localStorage', { configurable: true,
            get() { throw new DOMException('The operation is insecure.', 'SecurityError'); } });""")
        errors = []
        self.page.on("pageerror", lambda e: errors.append(str(e)))
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertEqual(errors, [])

    def test_paused_is_said_when_any_account_tried_was_paused(self):
        # paused, switched off, switched off: the wait is what helps, so it is the message
        self.page.add_init_script(
            "localStorage.setItem('mv_ed_slot', '2'); window.__paused = ['ed-2@mgh-ed-voting.invalid'];"
            f" window.__disabled = {[self._email(k) for k in range(40) if k != 2]!r};")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-one"), 3)
        self.assertIn("(auth/too-many-requests)", self.page.inner_text("#ederr"))

    def test_a_switched_off_account_hands_over_too(self):
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '9'); window.__disabled = ['ed-9@mgh-ed-voting.invalid'];")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertEqual(len(self.page.evaluate("window.__signIns")), 2)
        self.assertNotEqual(self.page.evaluate("localStorage.getItem('mv_ed_slot')"), "9")

    def _phone_fills(self, box, password):
        # What a browser does with a saved password: sets the box and sends an
        # input event with no inputType (Playwright's fill() reads as typed).
        self.page.evaluate("""([sel, pw]) => { const i = document.querySelector(sel); i.value = pw;
            i.dispatchEvent(new Event('input', { bubbles: true })); }""", [box, password])

    def _ed_try_filled(self, password):
        n = self.page.evaluate("window.__signIns.length")
        self._phone_fills("#edpw", password)
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        return self.page.evaluate("window.__signIns.length") - n

    def test_a_saved_password_the_phone_fills_in_goes_once_then_must_be_typed(self):
        # voting-19: the stress test (tests/sim) showed old saved passwords were half of a
        # room's wrong tries the day after a password change.
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("old-one"), 1)
        self.assertIn("Your phone filled it in: it may be an old or the wrong saved password.", self.page.inner_text("#ederr"))
        self.page.wait_for_selector("#edgo:not([disabled])")
        # Once more, to the next account (the first may be the odd one out), then the
        # rule holds: tapping Continue again, or reloading (the phone fills it in
        # again), sends nothing.
        self.assertEqual(self._ed_try_filled("old-one"), 1)
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try_filled("old-one"), 0)
        self.assertIn("Your phone filled in a saved password that was refused before", self.page.inner_text("#ederr"))
        self.page.reload()
        self.page.wait_for_selector("#edpw")
        self.assertEqual(self._ed_try_filled("old-one"), 0)
        # voting-23: only that saved value is held; another saved entry still goes.
        self.assertEqual(self._ed_try_filled("another-saved-one"), 1)
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        # Nothing about the password is kept: only when, and a short salted tag.
        self.assertNotIn("old-one", self.page.evaluate("JSON.stringify(localStorage)"))
        # Typed by hand, a new password goes (since voting-23 "old-one" itself is
        # held for 5 minutes, also across the reload), and a sign-in ends the rule.
        self.assertEqual(self._ed_try("old-two"), 1)
        self._end_wait()
        self.page.evaluate("window.__authReject = false")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertNotIn('"filled"', self.page.evaluate("localStorage.getItem('mv_signin_ed')") or "")

    def test_typing_over_a_filled_in_password_counts_as_typed(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("old-one"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        n = self.page.evaluate("window.__signIns.length")
        self._phone_fills("#edpw", "old-one")
        self.page.press("#edpw", "End")
        self.page.keyboard.type("x")          # one key typed: no longer the saved password
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        self.assertEqual(self.page.evaluate("window.__signIns.length") - n, 1)

    def test_a_right_saved_password_filled_in_signs_in(self):
        self.page.goto(f"{self.base}/index.html")
        self._phone_fills("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")

    def test_the_admin_console_sends_a_refused_saved_password_once(self):
        # One account: refused once, it is wrong. A reload in between, so the page's
        # own "just refused" rule is not what stops the second one. Since voting-23
        # only that saved value is held: another saved entry still goes.
        self.page.add_init_script("window.__authReject = true;")
        for sent, filled in ((1, "old-admin"), (0, "old-admin"), (1, "other-saved")):
            h.load_admin(self.page, self.base)
            n = self.page.evaluate("window.__signIns.length")
            self.page.evaluate("() => { const s = JSON.parse(localStorage.getItem('mv_signin_leader') || '{}'); s.until = 0; localStorage.setItem('mv_signin_leader', JSON.stringify(s)); }")
            self.page.wait_for_selector("#enter:not([disabled])")
            self._phone_fills("#pass", filled)
            self.page.click("#enter")
            self.page.wait_for_selector("#gate-err:not(.hide)")
            self.assertEqual(self.page.evaluate("window.__signIns.length") - n, sent)
            if not sent:
                self.assertIn("Your phone filled in a saved password that was refused before", self.page.inner_text("#gate-err"))
                self.assertIn("type the Admin password by hand", self.page.inner_text("#gate-err"))

    def test_a_right_saved_password_refused_by_one_odd_account_gets_in_on_the_next_tap(self):
        # Review of voting-19: ed-7 lost the ED password; the phone fills in the right
        # one. The rule must not stop the second tap, which goes to another account.
        accts = {self._email(k): ("CXyo7yciWpc78J1TQYRzrPpu77C3" if k == 0 else f"ed-pool-{k}") for k in range(40) if k != 7}
        self.page.add_init_script(f"localStorage.setItem('mv_ed_slot', '7'); window.__accounts = {accts!r};")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("right-one"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self._phone_fills("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertEqual(len(self.page.evaluate("window.__signIns")), 2)

    def test_when_three_accounts_are_paused_the_device_waits(self):
        everyone = [self._email(k) for k in range(40)]
        self.page.add_init_script(f"localStorage.setItem('mv_ed_slot', '2'); window.__paused = {everyone!r};")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-one"), 3)   # no more than three accounts per try
        self.assertIn("(auth/too-many-requests)", self.page.inner_text("#ederr"))
        self.assertEqual(self.page.inner_text("#edgo"), "Wait 5 min")

    def test_the_admin_console_holds_back_too(self):
        self.page.add_init_script("window.__authReject = true;")
        h.load_admin(self.page, self.base)
        for pw, sent in (("one", 1), ("one", 0), ("two", 1)):
            self.page.wait_for_selector("#enter:not([disabled])")
            n = self.page.evaluate("window.__signIns.length")
            self.page.fill("#pass", pw)
            self.page.click("#enter")
            self.page.wait_for_selector("#gate-err:not(.hide)")
            self.page.wait_for_timeout(100)
            self.assertEqual(self.page.evaluate("window.__signIns.length") - n, sent, pw)
        self.assertIn("Incorrect password. Check it before trying again", self.page.inner_text("#gate-err"))
        self.assertTrue(self.page.is_disabled("#enter"))
        self.assertTrue(self.page.evaluate("document.getElementById('console').classList.contains('hide')"))

    def test_password_screens_ignore_stray_spaces_and_name_the_password(self):
        # Safari files saved passwords by username; a fixed one per password stops it
        # filling the wrong saved password (all ED tools share one web address).
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self.page.input_value("#edgate input[autocomplete=username]"), "ED password")
        self.page.fill("#edpw", "  secret1 ")
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        self.assertEqual(self.page.evaluate("window.__lastPassword"), "secret1")
        h.load_admin(self.page, self.base)
        # The Admin password keeps the hidden name "Leadership password" (step 11): it is
        # the name phones saved it under, so changing it would stop them matching.
        self.assertEqual(self.page.input_value("#gate-form input[autocomplete=username]"), "Leadership password")
        self.page.fill("#pass", " secret2  ")
        self.page.click("#enter")
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertEqual(self.page.evaluate("window.__lastPassword"), "secret2")

    def test_gate_does_not_promise_a_one_time_sign_in(self):
        """F78, F158 (voting-23): iPhones forget a site after about a week
        without a visit, and a link opened inside Outlook or Teams keeps its
        own sign-in, so the gate no longer says the password is entered once."""
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edgate")
        text = self.page.inner_text("#edgate")
        self.assertNotIn("only enter it once", text)
        self.assertNotIn("This device remembers it", text)
        self.assertIn("This browser keeps you signed in for a while", text)
        self.assertIn("keep the password handy", text)
        self.assertIn("Not working on iPhone?", text)   # G37's hint stays

    def test_an_old_anonymous_session_is_not_enough_to_vote(self):
        self.page.add_init_script(
            "window.__authInitial = { uid: 'anon-x', isAnonymous: true, email: null };")
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")
        self.assertIsNone(self.page.query_selector("#search"))


class TestVoterReview(Base):
    """Duplicate detection: flagged, not blocked."""

    def test_same_name_from_two_devices_is_flagged(self):
        pg = self.admin()
        name = h.GROUP1[0]
        h.seed_poll(pg, vote_count=1)
        pg.evaluate(
            "([s, n]) => window.__store.set('polls/p1/votes/' + s, {name:n, slug:s,"
            " choice:'favour', group:'1', weight:1, flagged:true, submissionCount:2,"
            " sessionIds:['dev-a','dev-b']})",
            [h.slugify(name), name])
        pg.wait_for_timeout(250)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_timeout(250)
        table = pg.inner_text("#voters-table")
        self.assertIn("Needs review", table)
        self.assertIn("1 to review", pg.inner_text("#voters-note"))

    def test_a_browser_that_keeps_nothing_is_named_on_the_flag(self):
        """F9 (voting-23): a browser that refuses all storage makes a new
        device id ("m-...") on each reload, so one person looks like two
        devices. The flag stays; a quiet pill says why."""
        pg = self.admin()
        a, b = h.GROUP1[0], h.GROUP1[1]
        h.seed_poll(pg, vote_count=2)
        pg.evaluate(
            "rows => rows.forEach(r => window.__store.set('polls/p1/votes/' + r.slug, r))",
            [{"name": n, "slug": h.slugify(n), "choice": "favour", "group": "1",
              "weight": 1, "flagged": True, "submissionCount": 2, "sessionIds": ids}
             for n, ids in ((a, ["m-a", "m-b"]), (b, ["dev-a", "dev-b"]))])
        pg.wait_for_timeout(250)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_timeout(250)
        rows = pg.eval_on_selector_all("#voters-table tbody tr", "rs => rs.map(r => r.innerText)")
        row_a = next(r for r in rows if a in r)
        row_b = next(r for r in rows if b in r)
        self.assertIn("Needs review", row_a)
        self.assertIn("Browser keeps nothing", row_a)
        self.assertIn("Needs review", row_b)
        self.assertNotIn("Browser keeps nothing", row_b)
        self.assertIn("2 to review", pg.inner_text("#voters-note"))
        pill = pg.query_selector("#voters-table .keeps-nothing")
        self.assertIn("ask before removing anything", pill.get_attribute("title"))

    def test_one_device_under_two_names_is_flagged(self):
        pg = self.admin()
        a, b = h.GROUP1[0], h.GROUP1[1]
        h.seed_poll(pg, vote_count=2)
        pg.evaluate(
            "rows => rows.forEach(r => window.__store.set('polls/p1/votes/' + r.slug, r))",
            [{"name": n, "slug": h.slugify(n), "choice": "favour", "group": "1",
              "weight": 1, "flagged": False, "submissionCount": 1,
              "sessionIds": ["shared-device"]} for n in (a, b)])
        pg.wait_for_timeout(250)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_timeout(250)
        table = pg.inner_text("#voters-table")
        self.assertIn(f"Same phone as {b} (this motion)", table)
        self.assertIn(f"Same phone as {a} (this motion)", table)
        self.assertIn("2 to review", pg.inner_text("#voters-note"))

    # ---- voting-21: one phone, two names, across the meeting (F248, F416) ----
    def test_shared_devices_unit(self):
        """count.js sharedDevices: every other name that used one of the same
        device ids, with where (a pure function)."""
        pg = self.voter()
        out = pg.evaluate("""async () => {
            const c = await import('./js/count.js?v=' + window.__V);
            const m = c.sharedDevices([
              { slug: 'pat-example', name: 'Pat Example', sessionIds: ['d1'], where: 'motion 1' },
              { slug: 'sam-sample', name: 'Sam Sample', sessionIds: ['d2', 'd1'], where: 'motion 2' },
              { slug: 'sam-sample', name: 'Sam Sample', sessionIds: ['d1'], where: 'check-in' },
              { slug: 'pat-example', name: 'Pat Example', sessionIds: ['d1'], where: 'check-in' },
              { slug: 'lee-alone', name: 'Lee Alone', sessionIds: ['d3'], where: 'motion 1' },
              { slug: 'no-device', name: 'No Device', where: 'check-in' },
              { slug: '__proto__', name: 'Odd', sessionIds: ['__proto__'], where: 'motion 1' },
            ]);
            return { keys: [...m.keys()].sort(), pat: m.get('pat-example'), sam: m.get('sam-sample'),
                     words: c.sharedDeviceWords(m.get('pat-example')), none: c.sharedDeviceWords(undefined) };
        }""")
        self.assertEqual(out["keys"], ["pat-example", "sam-sample"])
        self.assertEqual(out["pat"], [{"slug": "sam-sample", "name": "Sam Sample", "where": ["motion 2", "check-in"]}])
        self.assertEqual(out["sam"], [{"slug": "pat-example", "name": "Pat Example", "where": ["motion 1", "check-in"]}])
        self.assertEqual(out["words"], "Sam Sample (motion 2, check-in)")
        self.assertEqual(out["none"], "")

    def cross_motion_console(self):
        from test_meetings import seed_meeting
        from test_saved_results import seed_open, NOW
        from test_voter_board import seed_closed_saved
        pg = self.page
        h.load_admin(pg, self.base)
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
        seed_closed_saved(pg, "p1", NOW - 120000, text="First motion", meetingId="m1", order=0, voteCount=1)
        seed_open(pg, "p2", text="Second motion", meetingId="m1", order=1, voteCount=1)
        for pid, name in (("p1", "Pat Example"), ("p2", "Sam Sample")):
            h.seed(pg, f"polls/{pid}/votes/{h.slugify(name)}", {"name": name, "slug": h.slugify(name), "choice": "favour",
                   "group": "1", "weight": 1, "flagged": False, "submissionCount": 1, "sessionIds": ["phone-1"]})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        return pg

    def test_one_phone_two_names_on_different_motions_is_flagged(self):
        """F248: Who voted compared devices within one motion only, so a phone
        that voted as Pat on motion 1 and as Sam on motion 2 looked clean."""
        pg = self.cross_motion_console()
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table :text('Same phone as Pat Example (motion 1)')")
        self.assertIn("1 to review", pg.inner_text("#voters-note"))
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        rows = h.sheet_rows(z, 3)                                    # Ballots
        self.assertIn("Same phone as", rows[0])
        col = rows[0].index("Same phone as")
        by_name = {r[2]: r for r in rows[1:]}
        self.assertEqual(by_name["Sam Sample"][col], "Pat Example (motion 1)")
        self.assertEqual(by_name["Pat Example"][col], "Sam Sample (motion 2)")

    def test_switch_voter_keeps_the_device_id_and_is_flagged(self):
        """F416: Switch voter keeps the phone's device id, so the console can
        see one phone used for two names. A locked phone offers Switch voter,
        never Not you?."""
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        a, b = h.GROUP1[1], h.GROUP1[2]
        h.pick_voter(pg, a)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("#switch-voter")
        self.assertIsNone(pg.query_selector("#change-name"))
        device = pg.evaluate("localStorage.getItem('ed_session_id')")
        self.assertTrue(device)
        pg.evaluate("window.confirm = () => true")
        h.switch_voter(pg)
        pg.wait_for_selector("#search")
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_session_id')"), device)   # kept, also after a reload
        h.pick_voter(pg, b)
        pg.click('button[data-c="against"]')
        pg.wait_for_selector(".receipt-line")
        va = h.get(pg, f"polls/p1/votes/{h.slugify(a)}")
        vb = h.get(pg, f"polls/p1/votes/{h.slugify(b)}")
        self.assertEqual(va["sessionIds"], [device])
        self.assertEqual(vb["sessionIds"], [device])
        # The console, given these two ballots, marks both.
        console = self.browser.new_page()
        try:
            h.wire(console, self.errors)
            h.load_admin(console, self.base)
            h.seed_poll(console, vote_count=2)
            for v in (va, vb):
                h.seed(console, f"polls/p1/votes/{v['slug']}", v)
            h.unlock_admin(console)
            console.wait_for_selector("#console:not(.hide)")
            h.tab(console, "results")
            console.wait_for_selector("#voters-table :text('Same phone as')")
            table = console.inner_text("#voters-table")
            self.assertIn(f"Same phone as {b}", table)
            self.assertIn(f"Same phone as {a}", table)
        finally:
            console.close()

    def test_not_you_before_voting_changes_the_name(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        a, b = h.GROUP1[1], h.GROUP1[2]
        h.pick_voter(pg, a)
        pg.click("#change-name")
        pg.wait_for_selector("#search")
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"))
        h.pick_voter(pg, b)
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertIn(f"Voting as {b}", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("#switch-voter")
        self.assertIsNone(pg.query_selector("#change-name"))     # not reachable after a vote
        self.assertIsNotNone(h.get(pg, f"polls/p1/votes/{h.slugify(b)}"))
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(a)}"))


class TestBallotFieldsAreNotCode(Base):
    """Ballot fields are typed by voters, so the console must show them as
    text, never run them (the page's Content-Security-Policy is the backstop)."""

    def test_crafted_ballot_fields_are_shown_as_text(self):
        pg = self.admin()
        h.seed_poll(pg, vote_count=1)
        evil = '<img src=x data-evil=1>'
        ballot = {"name": "Pat Q", "slug": 'x" data-evil="1', "choice": evil,
                  "group": "writein", "weight": 0, "isWriteIn": True, "flagged": True,
                  "submissionCount": evil, "sessionIds": ["a", "b"]}
        pg.evaluate("b => window.__store.set('polls/p1/votes/x', b)", ballot)
        pg.wait_for_timeout(250)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_timeout(250)
        self.assertIn(evil, pg.inner_text("#voters-table"))   # shown as text
        h.tab(pg, "roster")
        pg.fill("#roster-filter", "Pat Q")
        pg.wait_for_timeout(150)
        self.assertIn("Pat Q", pg.inner_text("#roster-table"))
        self.assertEqual(pg.evaluate("document.querySelectorAll('[data-evil]').length"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
