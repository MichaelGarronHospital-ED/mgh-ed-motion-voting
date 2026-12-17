"""Questions and elections (voting upgrade step 6, V10).

Each pick adds the voter's full points to that option; winners are the top
`seats` options with points; a tie only when an option outside the winners is
level with the last winner; "more than half" for single-pick questions, with a
run-off of the top two.
"""
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, wait_result, NOW
from test_voter_board import build_board

OPTS = [{"id": "o1", "label": "Dr A"}, {"id": "o2", "label": "Dr B"}, {"id": "o3", "label": "Dr C"}]
RULE = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "plurality", "tieRule": "tie"}


def seed_choice(pg, pid="q1", seats=1, style="question", threshold="plurality", status="open", **extra):
    d = {"text": "Which schedule?" if style == "question" else "Elect the committee", "order": 0, "status": status,
         "voteCount": 0, "archived": False, "deleted": False, "kind": "choice", "style": style, "options": OPTS,
         "optionIds": ["o1", "o2", "o3"], "seats": seats, "threshold": threshold, "openedAt": h.ts(NOW - 60000),
         "rule": {**RULE, "threshold": threshold}}
    d.update(extra)
    h.seed(pg, f"polls/{pid}", d)


def pick_ballots(pg, pid, names, picks, group="1", weight=1):
    for n in names:
        h.seed(pg, f"polls/{pid}/votes/{h.slugify(n)}", {"name": n, "slug": h.slugify(n), "choice": "pick" if picks else "abstain",
                                                       "picks": picks, "group": group, "weight": weight, "flagged": False, "submissionCount": 1})


class TestChoiceCounting(Base):
    def count(self, seats, threshold, ballots, style="election"):
        """ballots: list of (group, picks or None for abstain)."""
        return self.page.evaluate("""async ([seats, threshold, ballots, style]) => {
            const c = await import('./js/count.js?v=' + window.__V);
            const poll = { kind: 'choice', status: 'open', seats, style, threshold,
              options: [{ id: 'o1', label: 'Dr A' }, { id: 'o2', label: 'Dr B' }, { id: 'o3', label: 'Dr C' }],
              rule: { ...c.LEGACY_RULE, threshold } };
            const votes = ballots.map(([g, p], i) => ({ slug: 's' + i, group: g, choice: p ? 'pick' : 'abstain', picks: p || [] }));
            const groups = Object.fromEntries(votes.map((v) => [v.slug, v.group]));
            const r = c.computeResult(poll, votes, { groupOf: (s) => groups[s], liveEligible: () => 4, settings: null });
            return { outcome: r.outcome, words: c.outcomeWords(r), winners: r.winners, tied: r.tied, note: r.note,
                     points: r.options.map((o) => [o.id, o.weight]) }; }""", [seats, threshold, ballots, style])

    def setUp(self):
        super().setUp()
        h.open_admin(self.page, self.base)

    def test_question_single_pick_counts_weighted_points(self):
        r = self.count(1, "plurality", [["1", ["o2"]], ["2", ["o1"]], ["2", ["o1"]], ["2", ["o1"]]], style="question")
        self.assertEqual(r["points"], [["o1", 1.5], ["o2", 1], ["o3", 0]])
        self.assertEqual(r["words"], "Chosen: Dr A")

    def test_election_two_seats(self):
        r = self.count(2, "plurality", [["1", ["o1", "o2"]], ["1", ["o1", "o3"]], ["1", ["o2"]]])
        self.assertEqual((r["outcome"], r["winners"], r["words"]), ("decided", ["o1", "o2"], "Elected: Dr A, Dr B"))

    def test_level_options_inside_the_winners_are_not_a_tie(self):
        r = self.count(2, "plurality", [["1", ["o1", "o2"]], ["1", ["o1", "o2"]], ["1", ["o3"]]])
        self.assertEqual((r["outcome"], r["winners"]), ("decided", ["o1", "o2"]))

    def test_tie_for_last_seat_is_reported(self):
        r = self.count(2, "plurality", [["1", ["o1", "o2"]], ["1", ["o1", "o3"]]])
        self.assertEqual((r["outcome"], r["winners"], r["tied"]), ("tie", ["o1"], ["o2", "o3"]))
        self.assertEqual(r["words"], "Tie for the last seat: Dr B and Dr C")
        r = self.count(1, "plurality", [["1", ["o1"]], ["1", ["o2"]]], style="question")
        self.assertEqual(r["words"], "Tie for first place: Dr A and Dr B")

    def test_zero_point_option_never_wins(self):
        r = self.count(2, "plurality", [["1", ["o1"]], ["1", ["o1"]], ["courtesy", ["o3"]]])
        self.assertEqual((r["outcome"], r["winners"]), ("decided", ["o1"]))
        self.assertEqual(r["note"], "Only 1 option received points.")

    def test_fewer_options_with_points_than_seats(self):
        r = self.count(2, "plurality", [["1", ["o2"]], ["1", ["o2"]], ["1", None]])
        self.assertEqual((r["outcome"], r["winners"], r["note"]), ("decided", ["o2"], "Only 1 option received points."))
        r = self.count(2, "plurality", [["1", None], ["1", None]])
        self.assertEqual((r["outcome"], r["words"]), ("none", "No choice made"))

    def test_more_than_half_rule(self):
        r = self.count(1, "majority", [["1", ["o1"]], ["1", ["o1"]], ["1", ["o2"]], ["1", ["o3"]]], style="question")
        self.assertEqual((r["outcome"], r["words"]), ("noMajority", "No option has more than half. Dr A leads."))
        r = self.count(1, "majority", [["1", ["o1"]], ["1", ["o1"]], ["1", ["o2"]], ["1", None]], style="question")
        self.assertEqual(r["outcome"], "decided")         # abstentions not counted: 2 of 3

    def test_more_than_half_applies_only_to_one_seat(self):
        # Two seats: Dr A 2 pts, Dr B 2 pts, Dr C 1 pt of 5 cast. Neither leader
        # has more than half, and that does not matter with two seats.
        r = self.count(2, "majority", [["1", ["o1", "o2"]], ["1", ["o1", "o2"]], ["1", ["o3"]]])
        self.assertEqual((r["outcome"], r["winners"], r["words"]), ("decided", ["o1", "o2"], "Elected: Dr A, Dr B"))

    def test_as_many_options_with_points_as_seats(self):
        r = self.count(2, "plurality", [["1", ["o1", "o2"]], ["1", ["o1", "o2"]]])
        self.assertEqual((r["outcome"], r["winners"], r["note"], r["words"]), ("decided", ["o1", "o2"], "", "Elected: Dr A, Dr B"))
        r = self.count(1, "plurality", [["1", ["o2"]], ["1", ["o2"]]], style="question")
        self.assertEqual((r["outcome"], r["winners"], r["note"], r["words"]), ("decided", ["o2"], "", "Chosen: Dr B"))

    def check(self, text, seats=1, style="election"):
        return self.page.evaluate("""async ([text, seats, style]) => {
            const c = await import('./js/count.js?v=' + window.__V);
            return c.checkChoiceOptions(text, seats, style); }""", [text, seats, style])

    def test_check_choice_options(self):
        """F94 and F170 (voting-23): an option meaning abstain is refused for
        both styles, labels are cleaned before they are stored, and two
        candidates written two ways are one candidate."""
        ok = self.check("Dr  Lee\nDr\u00a0Kim\n  Dr Wu ")
        self.assertEqual(ok, {"labels": ["Dr Lee", "Dr Kim", "Dr Wu"], "seats": 1})
        for text in ["Yes\nNo\nAbstain", "Yes\nNo\n abstention.", "Yes\nNo\nI abstain", "Yes\nNo\nAbstaining"]:
            for style in ("question", "election"):
                self.assertIn("Every ballot already has an Abstain button", self.check(text, 1, style)["problem"], (text, style))
        # "No vote" is no candidate, but it can be a real answer to a question
        # (it is the name of a voting category).
        self.assertIn("Every ballot already has an Abstain button", self.check("Dr A\nDr B\nNO VOTE!", 1, "election")["problem"])
        self.assertEqual(self.check("Full vote\nHalf vote\nNo vote", 1, "question"),
                         {"labels": ["Full vote", "Half vote", "No vote"], "seats": 1})
        r = self.check("Dr. Smith\nDr Smith\nDr Jones")
        self.assertEqual(r["problem"], '"Dr. Smith" and "Dr Smith" look like the same candidate. Keep one.')
        self.assertIn("look like the same candidate", self.check("Smith, John\nJohn Smith\nDr Lee")["problem"])
        self.assertIn("look like the same candidate", self.check("Dr  Jones\nDr Jones\nDr Lee")["problem"])
        self.assertIn("look like the same candidate", self.check("Dr Jones\nDr\u00a0Jones\nDr Lee")["problem"])
        # Questions compare case and spaces only: these are two answers.
        self.assertEqual(self.check("1.5 hours\n15 hours", 1, "question"), {"labels": ["1.5 hours", "15 hours"], "seats": 1})
        r = self.check("Yes\nyes\nNo", 1, "question")
        self.assertEqual(r["problem"], '"Yes" and "yes" are the same option. Keep one.')
        # Counts, lengths and seats as before.
        self.assertEqual(self.check("Dr A")["problem"], "Type 2 to 20 candidates, one per line.")
        self.assertEqual(self.check("Dr A\nDr B", 2)["problem"], "Seats must be fewer than the number of candidates.")
        self.assertEqual(self.check("A\n" + "B" * 121, 1, "question")["problem"], "Each of the options can be up to 120 characters.")
        self.assertEqual(self.check("Dr A\nDr B\nDr C", 2), {"labels": ["Dr A", "Dr B", "Dr C"], "seats": 2})

    def pick(self, ballots):
        """runoffPick for a 1-seat "more than half" question with these ballots."""
        return self.page.evaluate("""async (ballots) => {
            const c = await import('./js/count.js?v=' + window.__V);
            const poll = { kind: 'choice', status: 'open', seats: 1, style: 'question', threshold: 'majority',
              options: [{ id: 'o1', label: 'Dr A' }, { id: 'o2', label: 'Dr B' }, { id: 'o3', label: 'Dr C' }],
              optionIds: ['o1', 'o2', 'o3'], rule: { ...c.LEGACY_RULE, threshold: 'majority' } };
            const votes = ballots.map((p, i) => ({ slug: 's' + i, group: '1', choice: 'pick', picks: [p] }));
            poll.result = c.computeResult(poll, votes, { groupOf: () => '1', liveEligible: () => 4, settings: null });
            return [poll.result.outcome, c.runoffPick(poll)]; }""", ballots)

    def test_runoff_pick_takes_everyone_tied_for_second(self):
        """F27 (voting-23): Dr A 4, Dr B 3, Dr C 3 of 10 points: nobody has more
        than half, and Dr B and Dr C are level in second place. Both go through,
        never just the one typed first."""
        outcome, pick = self.pick(["o1"] * 4 + ["o2"] * 3 + ["o3"] * 3)
        self.assertEqual(outcome, "noMajority")
        self.assertEqual(pick, {"ids": ["o1", "o2", "o3"], "seats": 1, "kept": [], "tiedFor": ["o2", "o3"]})
        outcome, pick = self.pick(["o1"] * 4 + ["o2"] * 3 + ["o3"] * 2)
        self.assertEqual(outcome, "noMajority")
        self.assertEqual(pick, {"ids": ["o1", "o2"], "seats": 1, "kept": [], "tiedFor": []})
        outcome, pick = self.pick(["o1"] * 6 + ["o2"] * 3)
        self.assertEqual((outcome, pick), ("decided", None))


class TestChoiceConsole(Base):
    def test_add_an_election_from_the_console(self):
        pg = self.admin()
        h.tab(pg, "motions")
        pg.click('#new-kind button[data-kind="election"]')
        self.assertIn("Candidates, one per line", pg.inner_text("#choice-fields"))
        pg.fill("#new-motion", "Elect two members of the scheduling committee")
        pg.fill("#new-options", "Dr A\nDr B")
        pg.fill("#new-seats", "2")
        pg.click("#add-motion")
        self.assertIn("Seats must be fewer than the number of candidates.", pg.inner_text("#toast"))
        pg.fill("#new-options", "Dr A\nDr B\nDr C")
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.kind === 'choice')")
        p = [v for k, v in h.store(pg).items() if k.startswith("polls/") and v.get("kind") == "choice"][0]
        self.assertEqual((p["style"], p["seats"], p["optionIds"], p["threshold"]), ("election", 2, ["o1", "o2", "o3"], "plurality"))
        self.assertEqual([o["label"] for o in p["options"]], ["Dr A", "Dr B", "Dr C"])

    def choice_polls(self, pg):
        return sorted([v for k, v in h.store(pg).items() if k.startswith("polls/") and v.get("kind") == "choice"],
                      key=lambda v: v["text"])

    def open_add(self, pg):
        """The Add form folds away once the agenda has a motion; Add opens it."""
        if not pg.is_visible("#add-motion-card"):
            pg.click("#add-motion-toggle")

    def add_choice(self, pg, kind, text, options, seats="1"):
        self.open_add(pg)
        pg.click(f'#new-kind button[data-kind="{kind}"]')
        pg.fill("#new-motion", text)
        pg.fill("#new-options", options)
        pg.fill("#new-seats", seats)
        pg.click("#add-motion")

    def test_winner_rule_comes_back_after_a_multi_seat_add(self):
        """F29 (voting-23): after a 2-seat election was added, "Winner needs"
        stayed hidden, so the next single-winner item was quietly "Most points"."""
        pg = self.admin()
        h.tab(pg, "motions")
        self.add_choice(pg, "election", "Elect two members", "Dr A\nDr B\nDr C", "2")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.kind === 'choice')")
        pg.wait_for_function("() => document.getElementById('new-options').value === ''")
        self.open_add(pg)
        self.assertEqual(pg.input_value("#new-seats"), "1")
        self.assertTrue(pg.is_visible("#new-winner"))
        self.assertEqual(pg.input_value("#new-winner"), "plurality")
        pg.fill("#new-motion", "Elect the chair")
        pg.fill("#new-options", "Dr D\nDr E\nDr F")
        pg.select_option("#new-winner", "majority")
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.values(window.__store.dump()).filter(v => v.kind === 'choice').length === 2")
        got = [(p["text"], p["seats"], p["threshold"]) for p in self.choice_polls(pg)]
        self.assertEqual(got, [("Elect the chair", 1, "majority"), ("Elect two members", 2, "plurality")])

    def test_abstain_line_is_refused(self):
        """F94 (voting-23): a typed "Abstain" option was a second Abstain
        button on phones that counted as a real answer."""
        pg = self.admin()
        h.tab(pg, "motions")
        for options in ["Yes\nNo\nAbstain", "Yes\nNo\n abstention."]:
            self.add_choice(pg, "question", "Move the retreat?", options)
            self.assertIn("Every ballot already has an Abstain button. Remove the Abstain line.", pg.inner_text("#toast"))
        self.assertIn("Abstain is on every ballot already", pg.inner_text("#choice-fields"))
        pg.wait_for_timeout(200)
        self.assertEqual(self.choice_polls(pg), [])

    def test_look_alike_candidates_are_refused(self):
        """F170 (voting-23): one candidate typed two ways was two buttons, and
        that person's supporters split between them."""
        pg = self.admin()
        h.tab(pg, "motions")
        for options in ["Dr. Smith\nDr Smith\nDr Jones", "Dr  Jones\nDr Jones\nDr Lee", "Smith, John\nJohn Smith\nDr Lee"]:
            self.add_choice(pg, "election", "Elect the chair", options)
            self.assertIn("look like the same candidate. Keep one.", pg.inner_text("#toast"))
        pg.wait_for_timeout(200)
        self.assertEqual(self.choice_polls(pg), [])
        self.add_choice(pg, "election", "Elect the chair", "Dr  Lee\nDr\u00a0Kim\nDr Wu")
        pg.wait_for_function("() => Object.values(window.__store.dump()).filter(v => v.kind === 'choice').length === 1")
        self.assertEqual([o["label"] for o in self.choice_polls(pg)[0]["options"]], ["Dr Lee", "Dr Kim", "Dr Wu"])
        pg.wait_for_function("() => document.getElementById('new-options').value === ''")
        self.add_choice(pg, "question", "How long?", "1.5 hours\n15 hours")
        pg.wait_for_function("() => Object.values(window.__store.dump()).filter(v => v.kind === 'choice').length === 2")
        q = [p for p in self.choice_polls(pg) if p["style"] == "question"][0]
        self.assertEqual([o["label"] for o in q["options"]], ["1.5 hours", "15 hours"])

    def test_wheel_over_seats_keeps_value(self):
        """F356 (voting-23): in Chrome and Edge the mouse wheel over a focused
        number box changed it; a 2-seat election was added as 1 seat."""
        pg = self.admin()
        pg.set_viewport_size({"width": 1000, "height": 500})
        h.tab(pg, "motions")
        pg.click('#new-kind button[data-kind="election"]')
        pg.fill("#new-seats", "2")
        pg.locator("#new-seats").scroll_into_view_if_needed()
        pg.hover("#new-seats")
        for _ in range(25):
            pg.mouse.wheel(0, 20)
        pg.wait_for_timeout(300)
        self.assertEqual(pg.input_value("#new-seats"), "2")

    def test_more_than_half_rule_and_runoff(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        pick_ballots(pg, "q1", h.GROUP1[:5], ["o1"])
        pick_ballots(pg, "q1", h.GROUP1[5:9], ["o2"])
        pick_ballots(pg, "q1", h.GROUP1[9:12], ["o3"])
        seed_choice(pg, threshold="majority", voteCount=12)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        r = wait_result(pg, "q1")["result"]
        self.assertEqual(r["outcome"], "noq")              # 12 of 48: no quorum yet
        # with quorum: a fresh question
        pick_ballots(pg, "q2", h.GROUP1[:12], ["o1"])
        pick_ballots(pg, "q2", h.GROUP1[12:22], ["o2"])
        pick_ballots(pg, "q2", h.GROUP1[22:30], ["o3"])
        seed_choice(pg, "q2", threshold="majority", voteCount=30, order=1)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "q2")
        pg.wait_for_timeout(200)
        pg.click("#r-close")
        r = wait_result(pg, "q2")["result"]
        self.assertEqual(r["outcome"], "noMajority")
        pg.wait_for_timeout(200)
        self.assertIn("No option has more than half. Dr A leads.", pg.inner_text("#results-body"))
        pg.evaluate("window.confirm = () => true")
        pg.click("#r-runoff")
        pg.wait_for_function("() => window.__store.get('polls/q2').supersededBy")
        new = h.get(pg, "polls/" + h.get(pg, "polls/q2")["supersededBy"])
        self.assertEqual([o["label"] for o in new["options"]], ["Dr A", "Dr B"])
        self.assertEqual((new["seats"], new["threshold"], new["revoteOf"]), (1, "majority", "q2"))
        self.assertTrue(any(v["action"] == "runoff" for k, v in h.store(pg).items() if k.startswith("log/")))

    def test_runoff_keeps_everyone_tied_for_second(self):
        """F27 (voting-23): Dr A 12, Dr B 9, Dr C 9 points under "more than half".
        The run-off took the top two by typing order and quietly left Dr C out;
        now everyone level with second place goes through, and the chair is told."""
        pg = self.admin()
        pick_ballots(pg, "q1", h.GROUP1[:12], ["o1"])
        pick_ballots(pg, "q1", h.GROUP1[12:21], ["o2"])
        pick_ballots(pg, "q1", h.GROUP1[21:30], ["o3"])
        seed_choice(pg, threshold="majority", voteCount=30)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        r = wait_result(pg, "q1")["result"]
        self.assertEqual(r["outcome"], "noMajority")
        pg.wait_for_selector("#r-runoff")
        self.assertEqual(pg.inner_text("#r-runoff"), "Run-off with the top 3")
        h.by_hand(pg)
        pg.click("#r-runoff")
        title, text, _ = h.asked(pg)
        self.assertIn("Start a run-off between Dr A, Dr B and Dr C?", text)
        self.assertIn("Dr B and Dr C are tied for second.", text)
        h.answer(pg, "Start the run-off")
        pg.wait_for_function("() => window.__store.get('polls/q1').supersededBy")
        new = h.get(pg, "polls/" + h.get(pg, "polls/q1")["supersededBy"])
        self.assertEqual([o["label"] for o in new["options"]], ["Dr A", "Dr B", "Dr C"])
        self.assertEqual((new["optionIds"], new["seats"], new["threshold"]), (["o1", "o2", "o3"], 1, "majority"))
        self.assertTrue(new["revoteReason"].startswith("Run-off"))
        self.assertIn("Dr B and Dr C are tied for second", new["revoteReason"])
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "runoff"][0]
        self.assertEqual(log["after"]["options"], ["o1", "o2", "o3"])

    def test_options_lock_after_first_vote(self):
        pg = self.admin()
        pick_ballots(pg, "q1", h.GROUP1[:1], ["o1"])
        seed_choice(pg, voteCount=1)
        pg.wait_for_timeout(300)
        h.tab(pg, "motions")
        self.assertEqual(pg.locator('#motion-list button[data-act="edit"][data-id="q1"]').count(), 0)
        self.assertIn("Locked: voting started", pg.inner_text("#motion-list"))

    def test_voters_tab_shows_the_picks(self):
        pg = self.admin()
        pick_ballots(pg, "q1", h.GROUP1[:1], ["o1", "o3"])
        seed_choice(pg, seats=2, style="election", voteCount=1)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")   # Who voted is on the Results tab
        self.assertIn("Dr A, Dr C", pg.inner_text("#voters-table"))


class TestChoiceVoter(Base):
    allowed_errors = ("permission-denied",)

    def test_single_pick_is_a_tap(self):
        pg = self.voter()
        seed_choice(pg)
        build_board(pg)
        h.pick_voter(pg, h.GROUP2[0])
        pg.click('button[data-pick="o2"]')
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{h.slugify(h.GROUP2[0])}')")
        b = h.get(pg, f"polls/q1/votes/{h.slugify(h.GROUP2[0])}")
        self.assertEqual((b["choice"], b["picks"]), ("pick", ["o2"]))
        pg.wait_for_selector("text=You voted for Dr B.")
        self.assertEqual(pg.get_attribute('button[data-pick="o2"]', "aria-pressed"), "true")

    def test_same_picks_in_another_order_is_not_a_new_submission(self):
        pg = self.voter()
        seed_choice(pg, seats=2, style="election")
        build_board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-pick="o3"]')
        self.assertEqual(pg.inner_text("#pick-count"), "Not sent yet. Tap Submit vote to record your picks.")
        # Said once from the line outside the redrawn page, not from #pick-count (voting-21, F242)
        self.assertIsNone(pg.get_attribute("#pick-count", "aria-live"))
        pg.wait_for_function("() => document.getElementById('sr-say').textContent.includes('You picked 1.')")
        pg.click('button[data-pick="o1"]')
        pg.click("#submit-picks")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{slug}')")
        self.assertEqual(h.get(pg, f"polls/q1/votes/{slug}")["picks"], ["o1", "o3"])     # option order
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o3"]')
        pg.click('button[data-pick="o3"]')
        pg.click('button[data-pick="o1"]')
        self.assertTrue(pg.is_disabled("#submit-picks"))     # the same picks: nothing new to send
        self.assertEqual(pg.inner_text("#submit-picks"), "Recorded")
        self.assertEqual(h.get(pg, f"polls/q1/votes/{slug}")["submissionCount"], 1)
        pg.click('button[data-pick="o3"]')
        pg.click('button[data-pick="o2"]')
        pg.click("#submit-picks")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{slug}').submissionCount === 2")
        self.assertEqual(h.get(pg, f"polls/q1/votes/{slug}")["picks"], ["o1", "o2"])

    def test_abstain_on_a_question(self):
        pg = self.voter()
        seed_choice(pg)
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="abstain"]')
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{h.slugify(h.GROUP1[0])}')")
        b = h.get(pg, f"polls/q1/votes/{h.slugify(h.GROUP1[0])}")
        self.assertEqual((b["choice"], b["picks"]), ("abstain", []))
        pg.wait_for_selector("text=You abstained.")

    def test_voter_sees_the_election_result(self):
        pg = self.voter()
        seed_choice(pg, seats=2, style="election", status="closed", closedAt=h.ts(NOW - 5000), result={
            "v": 1, "kind": "choice", "seats": 2, "style": "election", "outcome": "decided",
            "options": [{"id": "o2", "label": "Dr B", "weight": 18, "count": 20}, {"id": "o1", "label": "Dr A", "weight": 15.5, "count": 17},
                        {"id": "o3", "label": "Dr C", "weight": 4, "count": 5}],
            "abstain": {"weight": 1, "count": 1}, "winners": ["o2", "o1"], "tied": [], "note": "",
            "weight": {"favour": 0, "against": 0, "abstain": 1}, "count": {"favour": 0, "against": 0, "abstain": 1},
            "totalVotes": 30, "quorumCount": 29, "quorumNeeded": 24, "eligible": 48, "rule": RULE, "savedAt": h.ts(NOW - 4000)})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        text = pg.inner_text("#app")
        self.assertIn("Elected: Dr B, Dr A", text)
        self.assertIn("18 pts · 20 votes", text)
        self.assertNotIn("options", h.get(pg, "config/live")["results"]["q1"])     # labels only in the result

    def test_runoff_says_vote_again(self):
        """voting-21 (F414): a run-off says plainly that the earlier round does not carry over."""
        pg = self.voter()
        seed_choice(pg, "q1", threshold="majority", status="closed", closedAt=h.ts(NOW - 60000))
        seed_choice(pg, "q2", threshold="majority", order=1, revoteOf="q1", revoteReason="Run-off: no option had more than half.",
                    options=OPTS[:2], optionIds=["o1", "o2"])
        h.pick_voter(pg, h.GROUP1[0])
        pg.evaluate("""(slug) => { localStorage.setItem('ed_receipts', JSON.stringify({ q1: { slug, choice: 'pick', picks: ['o2'], at: Date.now(), code: 'TEST1' } }));
            localStorage.setItem('ed_bound', slug); }""", h.slugify(h.GROUP1[0]))
        build_board(pg)
        pg.wait_for_selector('button[data-pick="o1"]')
        text = pg.inner_text("#app")
        self.assertIn("This is a run-off. Please vote again.", text)
        self.assertIn("In the earlier round this phone voted for Dr B. That vote does not carry over.", text)
        self.assertIn("You have not voted on this yet.", text)
        self.assertNotIn("You can change your vote", text)

    # ---- several seats: tiles only choose, Submit vote sends (voting-21, G2) ----
    def election(self, pg, n=3):
        opts = [{"id": f"o{i}", "label": f"Dr {chr(64 + i)}"} for i in range(1, n + 1)]
        seed_choice(pg, seats=2, style="election", options=opts, optionIds=[o["id"] for o in opts])
        build_board(pg)

    def pressed(self, pg):
        return pg.eval_on_selector_all("button[data-pick]", "els => els.filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.dataset.pick)")

    def test_unsent_picks_say_not_sent(self):
        """F2: ticked names that have not been sent look different and say so,
        and Submit vote stays on screen on a small phone."""
        pg = self.voter()
        pg.set_viewport_size({"width": 375, "height": 667})
        self.election(pg, 8)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o2"]')
        for o in ("o1", "o2"):
            self.assertEqual(pg.get_attribute(f'button[data-pick="{o}"]', "data-unsent"), "true")
            self.assertIn("not sent yet", pg.inner_text(f'button[data-pick="{o}"]').lower())
        self.assertIsNone(pg.get_attribute('button[data-pick="o3"]', "data-unsent"))
        self.assertTrue(pg.is_visible("text=Not sent yet. Tap Submit vote to record your picks."))
        self.assertIsNone(h.get(pg, f"polls/q1/votes/{slug}"))
        box = pg.locator("#submit-picks").bounding_box()
        self.assertGreaterEqual(box["y"], 0)
        self.assertLessEqual(box["y"] + box["height"], 667)
        self.assertFalse(pg.is_disabled("#submit-picks"))
        pg.click("#submit-picks")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{slug}')")
        pg.wait_for_selector("text=Your picks are recorded.")
        self.assertEqual(pg.eval_on_selector_all("[data-unsent]", "els => els.length"), 0)
        self.assertNotIn("Not sent yet", pg.inner_text("#app"))
        self.assertTrue(pg.is_disabled("#submit-picks"))
        self.assertEqual(pg.inner_text("#submit-picks"), "Recorded")
        self.assertEqual(self.pressed(pg), ["o1", "o2"])
        # Change the ticks without sending: it says so, and names what is recorded.
        pg.click('button[data-pick="o2"]')
        pg.click('button[data-pick="o3"]')
        self.assertIsNone(pg.get_attribute('button[data-pick="o1"]', "data-unsent"))   # sent and still ticked
        self.assertEqual(pg.get_attribute('button[data-pick="o3"]', "data-unsent"), "true")
        self.assertIn("Not sent yet. Tap Submit vote to record your picks. Recorded now: Dr A and Dr B.", pg.inner_text("#app"))
        self.assertEqual(h.get(pg, f"polls/q1/votes/{slug}")["picks"], ["o1", "o2"])
        # Back to what is recorded: nothing to send.
        pg.click('button[data-pick="o3"]')
        pg.click('button[data-pick="o2"]')
        self.assertNotIn("Not sent yet", pg.inner_text("#app"))
        self.assertTrue(pg.is_disabled("#submit-picks"))

    def test_switch_voter_clears_election_ticks(self):
        """F28: the next person on a shared phone never inherits the last one's ticks."""
        pg = self.voter()
        pg.on("dialog", lambda d: d.accept())
        self.election(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o3"]')
        pg.click("#submit-picks")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{h.slugify(h.GROUP1[0])}')")
        pg.wait_for_selector("#switch-voter")
        h.switch_voter(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-pick="o1"]')
        self.assertEqual(self.pressed(pg), [])
        self.assertTrue(pg.is_disabled("#submit-picks"))
        self.assertIn("You have not voted on this yet.", pg.inner_text("#app"))
        # Not you? before anything is sent: the ticks go with the name.
        pg.click('button[data-pick="o2"]')
        pg.click("#change-name")
        h.pick_voter(pg, h.GROUP1[2])
        pg.wait_for_selector('button[data-pick="o1"]')
        self.assertEqual(self.pressed(pg), [])
        self.assertTrue(pg.is_disabled("#submit-picks"))
        self.assertIsNone(h.get(pg, f"polls/q1/votes/{h.slugify(h.GROUP1[1])}"))

    def test_ticks_locked_while_sending(self):
        """F238: ticks cannot change under a send on its way, and its answer
        does not put back older ticks."""
        pg = self.voter()
        self.election(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o2"]')
        pg.evaluate(f"window.__store.stall('polls/q1/votes/{slug}')")
        pg.click("#submit-picks")
        pg.wait_for_selector('#submit-picks[aria-busy="true"]', timeout=300)
        self.assertEqual(pg.inner_text("#submit-picks"), "Sending...")
        self.assertTrue(pg.is_disabled("#submit-picks"))
        for o in ("o1", "o2", "o3"):
            self.assertTrue(pg.is_disabled(f'button[data-pick="{o}"]'))
        self.assertTrue(pg.is_disabled("button[data-draft-abstain]"))
        pg.evaluate(f"window.__store.release('polls/q1/votes/{slug}')")
        pg.wait_for_selector("text=Your picks are recorded.")
        self.assertEqual(h.get(pg, f"polls/q1/votes/{slug}")["picks"], ["o1", "o2"])
        self.assertEqual(self.pressed(pg), ["o1", "o2"])
        self.assertNotIn("Not sent yet", pg.inner_text("#app"))
        self.assertFalse(pg.is_disabled('button[data-pick="o3"]'))

    def test_failed_send_keeps_ticks_marked_not_sent(self):
        """F238: a send that fails leaves the ticks as they were, still not sent."""
        pg = self.voter()
        self.election(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.evaluate("window.__store.fail('polls/q1/votes', 'unavailable', 'w')")
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o3"]')
        pg.click("#submit-picks")
        pg.wait_for_selector("text=No connection. Your vote was not sent. Try again.")
        self.assertEqual(self.pressed(pg), ["o1", "o3"])
        self.assertIn("Not sent yet. Tap Submit vote to record your picks.", pg.inner_text("#app"))
        self.assertFalse(pg.is_disabled("#submit-picks"))

    def test_multi_seat_abstain_waits_for_submit(self):
        """F239: on a ballot of several picks, Abstain is a choice like the
        others: Submit vote sends it."""
        pg = self.voter()
        self.election(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        self.assertIn("Pick up to 2, or Abstain, then tap Submit vote.", pg.inner_text("#app"))
        self.assertEqual(pg.locator('button[data-c="abstain"]').count(), 0)
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o2"]')
        pg.click("button[data-draft-abstain]")
        pg.wait_for_timeout(200)
        self.assertIsNone(h.get(pg, f"polls/q1/votes/{slug}"))
        self.assertEqual(self.pressed(pg), [])
        self.assertEqual(pg.get_attribute("button[data-draft-abstain]", "aria-pressed"), "true")
        self.assertEqual(pg.get_attribute("button[data-draft-abstain]", "data-unsent"), "true")
        self.assertIn("Not sent yet.", pg.inner_text("#app"))
        self.assertFalse(pg.is_disabled("#submit-picks"))
        # A name ticked clears Abstain; Abstain again clears the name.
        pg.click('button[data-pick="o3"]')
        self.assertEqual(pg.get_attribute("button[data-draft-abstain]", "aria-pressed"), "false")
        pg.click("button[data-draft-abstain]")
        self.assertEqual(self.pressed(pg), [])
        pg.click("#submit-picks")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{slug}')")
        b = h.get(pg, f"polls/q1/votes/{slug}")
        self.assertEqual((b["choice"], b["picks"]), ("abstain", []))
        pg.wait_for_selector("text=You abstained.")
        self.assertIsNone(pg.get_attribute("button[data-draft-abstain]", "data-unsent"))
        self.assertTrue(pg.is_disabled("#submit-picks"))

    def test_choice_vote_on_rules_without_questions_says_tell_leadership(self):
        """Step-6 page on the step-5 rules: a question ballot is refused."""
        pg = self.voter()
        seed_choice(pg)
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.evaluate("window.__store.fail('polls/q1/votes', 'permission-denied', 'w')")
        pg.click('button[data-pick="o1"]')
        pg.wait_for_selector("text=Your vote could not be recorded. Please tell leadership.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
