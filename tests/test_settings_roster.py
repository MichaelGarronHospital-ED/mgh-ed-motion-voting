"""Voting rules in Settings (voting upgrade step 3, V7) and the physician list:
paste to update, write-ins always visible (V8).

A settings change applies only to motions opened afterwards: closed motions
keep their saved results, the open motion keeps the rules it opened with, and
any motion without its own rule copy counts with today's old rules (LEGACY_RULE).
"""
import io
import json
import zipfile
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, seed_old_closed, wait_result, NOW
from test_meetings import seed_meeting


def settings(**kw):
    s = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "majority",
         "tieRule": "tie", "checkIn": True, "retentionYears": 7, "updatedAt": h.ts(NOW - 1000)}
    s.update(kw)
    return s


def save_rules(pg, **fields):
    """Fill the Settings form and press Save, accepting the question that lists
    the changes (voting-23: Save asks first; Playwright would say Cancel)."""
    pg.click("#open-settings")
    for k, v in fields.items():
        if k in ("threshold", "tie-rule"):
            pg.select_option(f"#{k}", v)
        else:
            pg.fill(f"#{k}", str(v))
    asked = []
    pg.once("dialog", lambda d: (asked.append(d.message), d.accept()))
    pg.click("#settings-save")
    return asked


class TestSettings(Base):
    def unit(self, body):
        return self.page.evaluate("async () => { const c = await import('./js/count.js?v=' + window.__V); %s }" % body)

    def test_decide_table(self):
        self.admin()
        rows = self.unit("""
            const r = (t, q) => ({ ...c.LEGACY_RULE, threshold: t, quorumPercent: q || 50 });
            const T = (f, a, qc = 30) => ({ units: { favour: f * 100, against: a * 100 }, quorumCount: qc });
            return [
              c.decide(T(10, 5), r('majority'), 24), c.decide(T(5, 10), r('majority'), 24), c.decide(T(5, 5), r('majority'), 24),
              c.decide(T(0, 0), r('majority'), 24), c.decide(T(10, 5, 10), r('majority'), 24),
              c.decide(T(10, 5), r('twoThirds'), 24), c.decide(T(9, 5), r('twoThirds'), 24), c.decide(T(5, 5), r('twoThirds'), 24),
              c.decide(T(0, 0), r('twoThirds'), 24), c.decide(T(10, 5, 23), r('twoThirds'), 24) ];""")
        self.assertEqual(rows, ["pass", "fail", "tie", "tie", "noq", "pass", "fail", "fail", "fail", "noq"])

    def test_two_thirds_exactly_passes(self):
        self.admin()
        self.assertEqual(self.unit("return c.decide({ units: { favour: 1000, against: 500 }, quorumCount: 30 }, { threshold: 'twoThirds' }, 24);"), "pass")
        self.assertEqual(self.unit("return c.decide({ units: { favour: 650, against: 350 }, quorumCount: 30 }, { threshold: 'twoThirds' }, 24);"), "fail")

    def test_two_thirds_equal_points_fails_not_tie(self):
        self.admin()
        words = self.unit("""
            const rule = { ...c.LEGACY_RULE, threshold: 'twoThirds' };
            const eq = { outcome: c.decide({ units: { favour: 500, against: 500 }, quorumCount: 30 }, rule, 24), rule, weight: { favour: 5, against: 5 } };
            const none = { outcome: c.decide({ units: { favour: 0, against: 0 }, quorumCount: 30 }, rule, 24), rule, weight: { favour: 0, against: 0 } };
            return [eq.outcome, c.outcomeWords(eq, 'voter'), none.outcome, c.outcomeWords(none, 'voter')];""")
        self.assertEqual(words, ["fail", "Did not pass (needed two-thirds)", "fail", "Did not pass: no points for or against"])

    def test_quorum_percent_rounds_up(self):
        self.admin()
        self.assertEqual(self.unit("return [c.quorumNeededFor(48, 50), c.quorumNeededFor(49, 50), c.quorumNeededFor(48, 60), c.quorumNeededFor(7, 33), c.quorumNeededFor(48, 100)];"),
                         [24, 25, 29, 3, 48])

    def test_tie_wording_follows_the_motion_not_todays_settings(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "config/settings", settings(tieRule="fails"))
        seed_old_closed(pg, "p1", [])          # an old motion: 0 and 0, no quorum
        h.seed_ballots(pg, "p2", h.GROUP1[:13], choice="favour")
        h.seed_ballots(pg, "p2", h.GROUP1[13:26], choice="against")
        h.seed(pg, "polls/p2", {"text": "Tie motion", "order": 1, "status": "closed", "voteCount": 26, "archived": False, "deleted": False})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        p = wait_result(pg, "p2")
        self.assertEqual(p["result"]["rule"]["tieRule"], "tie")    # old motion: the old rules
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "p2")
        pg.wait_for_timeout(200)
        self.assertEqual(h.outcomes(pg.inner_text("#results-body")), ["Tie"])

    def test_tie_says_it_does_not_pass_and_where_a_casting_vote_goes(self):
        """F379 (voting-23, G55): the words of a tie are unchanged, so saved
        records keep them. The pass rule's (i) says a tie does not pass and
        that a casting vote is written in the motion's Notes; under "Tie: does
        not pass" the verdict has the fail style, not the amber tie style."""
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_ballots(pg, "p1", h.GROUP1[:13], choice="favour")
        h.seed_ballots(pg, "p1", h.GROUP1[13:26], choice="against")
        seed_open(pg, ballots=[], rule={"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50,
                                        "threshold": "majority", "tieRule": "fails"})
        h.seed_ballots(pg, "p2", h.GROUP1[:13], choice="favour")
        h.seed_ballots(pg, "p2", h.GROUP1[13:26], choice="against")
        seed_open(pg, pid="p2", order=1, ballots=[], status="closed", text="Default tie")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        wait_result(pg, "p2")
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "p1")
        pg.wait_for_selector("#results-body .verdict")
        self.assertIn("Tie: does not pass", pg.inner_text("#results-body .verdict"))
        self.assertEqual(pg.get_attribute("#results-body .verdict", "class"), "verdict fail")
        info = pg.text_content("#results-body .foot-line .info-pop")
        self.assertIn("A tie does not pass", info)
        self.assertIn("Notes", info)
        pg.select_option("#results-selector select", "p2")
        pg.wait_for_timeout(200)
        self.assertEqual(h.outcomes(pg.inner_text("#results-body")), ["Tie"])     # the default words, unchanged
        self.assertEqual(pg.get_attribute("#results-body .verdict", "class"), "verdict tie")
        pg.click("#open-settings")
        form = pg.inner_text("#rules-form")
        self.assertIn("Either way a tie does not pass; this only sets the words.", form)
        # F375, F380: what quorum counts, and one two-thirds phrase in every list
        self.assertIn("Quorum: percent of eligible voters who must cast a ballot (Abstain counts; rounded up)", form)
        two = "At least two-thirds of the points for and against (abstentions not counted)"
        self.assertEqual(pg.text_content('#threshold option[value="twoThirds"]'), two)
        self.assertEqual(pg.text_content('#new-threshold option[value="twoThirds"]'), two)

    def test_points_show_up_to_two_decimals(self):
        """F104 (voting-23, G55): with Half vote at 0.45, 9 half votes for and
        4 full votes against is 4.05 to 4, shown as 4.05, never "4.0". The
        Physicians tab names a 0.25 point value as 0.25."""
        pg = self.admin()
        self.assertEqual(pg.evaluate("""async () => { const u = await import('./js/util.js?v=' + window.__V);
            return [u.fmt(4.05), u.fmt(10.25), u.fmt(1.45), u.fmt(1.5), u.fmt(0.5), u.fmt(2), u.fmt(0)]; }"""),
            ["4.05", "10.25", "1.45", "1.5", "0.5", 2, 0])
        h.seed_ballots(pg, "p1", h.GROUP2[:9], choice="favour", group="2", weight=0.45)
        h.seed_ballots(pg, "p1", h.GROUP1[:4], choice="against")
        seed_open(pg, ballots=[], rule={"v": 1, "weights": {"1": 1, "2": 0.45, "courtesy": 0}, "quorumPercent": 1,
                                        "threshold": "majority", "tieRule": "tie"})
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-body .verdict")
        body = pg.inner_text("#results-body")
        self.assertIn("4.05 pts", body)
        self.assertNotIn("4.0 pts", body)
        self.assertEqual(h.outcomes(body), ["Passes"])
        save_rules(pg, **{"w-2": 0.25})
        pg.wait_for_function("() => ((window.__store.get('config/settings') || {}).weights || {})['2'] === 0.25")
        h.tab(pg, "roster")
        self.assertIn("Group 2, 0.25 points", pg.inner_text("#keylist"))

    def test_old_motion_uses_the_legacy_rule_after_a_settings_change(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "config/settings", settings(quorumPercent=60, weights={"1": 1, "2": 1, "courtesy": 0}))
        seed_old_closed(pg, "p1", h.GROUP1[:25])
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        p = wait_result(pg)
        self.assertEqual(p["result"]["rule"]["quorumPercent"], 50)
        self.assertEqual(p["result"]["quorumNeeded"], h.QUORUM)
        self.assertEqual(p["result"]["outcome"], "pass")

    def test_settings_change_never_changes_a_closed_result(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:24])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        before = wait_result(pg)["result"]
        h.tab(pg, "results")
        text = pg.inner_text("#results-body")
        save_rules(pg, **{"q-pct": 80, "w-2": 1})
        pg.wait_for_function("() => (window.__store.get('config/settings') || {}).quorumPercent === 80")
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        self.assertEqual(h.get(pg, "polls/p1")["result"], before)
        self.assertEqual(pg.inner_text("#results-body"), text)

    def test_open_motion_keeps_the_rules_it_opened_with(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum and End meeting ask first (voting-23)
        h.seed_ballots(pg, "p1", h.GROUP2[:2], choice="favour", group="2", weight=0.5)
        seed_open(pg, ballots=[])
        pg.wait_for_timeout(300)
        save_rules(pg, **{"w-2": 1, "q-pct": 75})
        pg.wait_for_function("() => (window.__store.get('config/settings') || {}).quorumPercent === 75")
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        body = pg.inner_text("#results-body")
        self.assertIn("1 pts · 2 votes", body)          # still half a point each
        self.assertIn(f"Not met: 2 voted, {h.QUORUM} needed", body)          # still 50%
        pg.click("#r-close")
        r = wait_result(pg)["result"]
        self.assertEqual(r["weight"]["favour"], 1)
        self.assertEqual(r["rule"]["quorumPercent"], 50)

    def test_custom_weights_used_for_new_motions(self):
        pg = self.admin()
        h.seed_ballots(pg, "pd", h.GROUP2[:2], choice="favour", group="2", weight=0.5)
        h.seed_poll(pg, pid="pd", status="draft", text="Next motion")
        pg.wait_for_timeout(300)
        save_rules(pg, **{"w-2": 1})
        pg.wait_for_function("() => ((window.__store.get('config/settings') || {}).weights || {})['2'] === 1")
        self.assertIn("Saved. Applies to motions opened from now on.", pg.inner_text("#toast"))
        h.tab(pg, "roster")
        self.assertIn("Group 2, 1 point", pg.inner_text("#keylist"))
        self.assertIn(f"{h.ELIGIBLE} currently eligible", pg.text_content("#roster-summary"))
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="pd"]')
        pg.wait_for_function("() => window.__store.get('polls/pd').status === 'open'")
        self.assertEqual(h.get(pg, "polls/pd")["rule"]["weights"]["2"], 1)
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        self.assertIn("2 pts · 2 votes", pg.inner_text("#results-body"))
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "settings"]
        self.assertEqual(log[0]["after"]["weights"]["2"], 1)

    def test_motion_opened_after_settings_change_uses_new_rule(self):
        pg = self.admin()
        h.seed_poll(pg, pid="pd", status="draft", text="Next motion")
        h.seed(pg, "polls/pd", {**h.get(pg, "polls/pd"), "threshold": "majority"})
        pg.wait_for_timeout(300)
        save_rules(pg, **{"q-pct": 60, "threshold": "twoThirds", "tie-rule": "fails"})
        pg.wait_for_function("() => (window.__store.get('config/settings') || {}).quorumPercent === 60")
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="pd"]')
        pg.wait_for_function("() => window.__store.get('polls/pd').status === 'open'")
        rule = h.get(pg, "polls/pd")["rule"]
        self.assertEqual((rule["quorumPercent"], rule["tieRule"]), (60, "fails"))
        # the draft was added before the change: it keeps the pass rule it was added with
        self.assertEqual(rule["threshold"], "majority")
        h.tab(pg, "results")
        pg.wait_for_timeout(200)
        self.assertIn("Not met: 0 voted, 29 needed", pg.inner_text("#results-body"))
        # a motion added now gets the new default pass rule
        h.tab(pg, "motions")
        self.assertEqual(pg.input_value("#new-threshold"), "twoThirds")

    def test_change_history_lines_show_the_year(self):
        """voting-22: the change history is kept for years, so every line (and
        every "Sign-in problems" line) carries the year. Two entries at the
        same time of day a year apart read differently."""
        pg = self.admin()
        this_year, last_year = 1797093360000, 1765557360000      # Dec 12 2026 and Dec 12 2025, 16:36 UTC
        for i, ms in enumerate((this_year, last_year)):
            h.seed(pg, f"log/r{i}", {"at": h.ts(ms), "action": "reopen", "by": "Chair", "pollId": "p1", "reason": "Closed by mistake."})
            h.seed(pg, f"signins/s{i}", {"at": h.ts(ms), "acct": "ed", "lines": "2026-12-11T15:58:02.000Z vote auth/invalid-credential",
                                         "device": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X)"})
        pg.click("#open-settings")
        pg.click("#history-load")
        pg.wait_for_selector("#history-list li:not(.ed-muted)")
        pg.click("#signins-load")
        pg.wait_for_selector("#signins-list li:not(.ed-muted)")
        for box in ("#history-list", "#signins-list"):
            lines = pg.eval_on_selector_all(f"{box} > li", "els => els.map((e) => e.innerText)")   # not a Details list
            self.assertEqual(len(lines), 2, lines)
            self.assertNotEqual(lines[0], lines[1])
            self.assertIn("Dec 12, 2026", lines[0])
            self.assertIn("Dec 12, 2025", lines[1])

    # F205 (voting-23): a double click on "Show more" lists the next page once.
    def test_show_more_double_click_appends_once(self):
        pg = self.admin()
        for i in range(70):
            h.seed(pg, f"log/e{i:02d}", {"at": h.ts(NOW - i * 60000), "action": "reopen", "by": "Chair",
                                         "pollId": f"p{i}", "reason": f"Entry {i}."})
        pg.click("#open-settings")
        pg.click("#history-load")
        pg.wait_for_function("() => document.querySelectorAll('#history-list li:not(.ed-muted)').length === 50")
        pg.evaluate("window.__store.stall('log')")
        pg.locator("#history-more").scroll_into_view_if_needed()
        b = pg.locator("#history-more").bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        pg.mouse.click(x, y)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(100)
        pg.evaluate("window.__store.release('log')")
        pg.wait_for_timeout(400)
        lines = pg.eval_on_selector_all("#history-list li", "els => els.map((e) => e.innerText)")
        self.assertEqual(len(lines), 70, len(lines))
        self.assertEqual(len(set(lines)), 70)
        self.assertFalse(pg.is_disabled("#history-load"))

    def test_settings_screen_refuses_invalid_values(self):
        pg = self.admin()
        pg.wait_for_timeout(200)
        save_rules(pg, **{"w-1": 1.5, "q-pct": 50.5, "keep-years": 6})
        pg.wait_for_selector("#rules-err:not(.hide)")
        err = pg.inner_text("#rules-err")
        self.assertIn("between 0 and 1", err)
        self.assertIn("whole number from 1 to 100", err)
        self.assertIn("at least 7 years", err)
        self.assertIsNone(h.get(pg, "config/settings"))

    def test_voter_ballot_says_two_thirds_when_it_applies(self):
        pg = self.voter()
        seed_open(pg, ballots=[], threshold="twoThirds",
                  rule={"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "twoThirds", "tieRule": "tie"})
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Needs two-thirds of the points for and against to pass. Abstaining does not count either way.")

    def test_voter_ballot_follows_the_rule_the_motion_opened_with(self):
        """F273 (voting-23, G25): a motion with no pass rule of its own (made
        before voting upgrade step 3) that an older console opened under a
        two-thirds default. The board says "majority" for it, but it is
        counted by its rule copy: the phone says two-thirds."""
        pg = self.voter()
        seed_open(pg, ballots=[],
                  rule={"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "twoThirds", "tieRule": "tie"})
        h.build_board(pg)
        self.assertEqual(h.get(pg, "config/live")["open"]["threshold"], "majority")
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Needs two-thirds of the points for and against to pass. Abstaining does not count either way.")


class TestAddFormPassRule(Base):
    """F203 (voting-23, G25): the Add form's pass rule goes back to the
    Settings default after each Add, so one two-thirds motion never makes the
    ones added after it two-thirds too. A new default from Settings always
    reaches the form."""

    def test_add_form_pass_rule_resets_after_add(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "config/settings", settings())
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        self.assertEqual(pg.input_value("#new-threshold"), "majority")

        def add(text):
            pg.fill("#new-motion", text)
            pg.click("#add-motion")
            pg.wait_for_function("t => Object.values(window.__store.dump()).some((v) => v && v.text === t)", arg=text)
            pg.wait_for_selector("#add-motion:not([disabled])", state="attached")
            h.open_add_motion(pg)       # the form closes once the agenda has a motion
            return [v for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("polls/") and v["text"] == text][0]

        pg.select_option("#new-threshold", "twoThirds")
        a = add("Bylaw change")
        self.assertEqual(a["threshold"], "twoThirds")
        self.assertIn("Motion added (needs two-thirds)", pg.inner_text("#toast"))
        self.assertEqual(pg.input_value("#new-threshold"), "majority")
        b = add("Approve the minutes")
        self.assertEqual(b["threshold"], "majority")
        self.assertNotIn("two-thirds", pg.inner_text("#toast"))
        # An election's "Winner needs" goes back to its first choice too.
        pg.click('#new-kind button[data-kind="election"]')
        pg.fill("#new-options", "Dr Quill\nDr Fenn")
        pg.select_option("#new-winner", "majority")
        c = add("Site lead")
        self.assertEqual(c["threshold"], "majority")
        self.assertEqual(pg.input_value("#new-winner"), "plurality")
        pg.click('#new-kind button[data-kind="motion"]')
        # The box is touched (picked by hand), then Settings saves a new
        # default: the form follows it.
        pg.select_option("#new-threshold", "majority")
        save_rules(pg, threshold="twoThirds")
        pg.wait_for_function("() => (window.__store.get('config/settings') || {}).threshold === 'twoThirds'")
        pg.click("#settings-done")
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        self.assertEqual(pg.input_value("#new-threshold"), "twoThirds")


class TestSettingsForm(Base):
    """voting-23 (G75): Save lists what changes and asks; a blank box or no
    points at all is refused; Save with nothing changed writes nothing; leaving
    with edits not saved asks, and OK throws them away; the mouse wheel never
    changes a number box."""

    def console(self, **kw):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "config/settings", settings(**kw))
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        return pg

    def logs(self, pg):
        return [v for k, v in h.store(pg).items() if k.startswith("log/") and v.get("action") == "settings"]

    def test_settings_changes_lists_each_field_in_plain_words(self):
        pg = self.admin()
        out = pg.evaluate("""async () => {
          const c = await import('./js/count.js?v=' + window.__V);
          const was = { weights: { '1': 1, '2': 0.5, courtesy: 0 }, quorumPercent: 50, threshold: 'majority', tieRule: 'tie', retentionYears: 7, checkIn: true };
          const now = { weights: { '1': 0.5, '2': 0, courtesy: 0.05 }, quorumPercent: 60, threshold: 'twoThirds', tieRule: 'fails', retentionYears: 10, checkIn: false };
          return [c.settingsChanges(was, now), c.settingsChanges(was, { ...was }), c.settingsChanges(null, was)];
        }""")
        self.assertEqual(out[0], [
            "Full vote 1 to 0.5 points", "Half vote 0.5 to 0 points", "No vote 0 to 0.05 points",
            "Quorum 50% to 60%", "Pass rule for new motions: more in favour to two-thirds",
            "Tie shows as Tie to Tie: does not pass", "Keep history 7 to 10 years",
            "New meetings ask phones to check in: yes to no"])
        self.assertEqual(out[1], [])
        self.assertEqual(out[2], [])          # nothing saved yet reads as the defaults

    # ---- F143: edits never saved do not stay on the form ----

    def test_leaving_settings_unsaved_asks_and_discards(self):
        pg = self.console()
        pg.click("#open-settings")
        pg.fill("#q-pct", "60")
        self.assertEqual(pg.inner_text("#rules-unsaved"), "Not saved yet.")
        asked = []
        pg.once("dialog", lambda d: (asked.append(d.message), d.accept()))
        pg.click("#settings-done")
        self.assertEqual(len(asked), 1)
        self.assertIn("Leave without saving?", asked[0])
        self.assertIn("Quorum 50% to 60%", asked[0])
        self.assertTrue(pg.is_hidden("#tab-settings"))
        pg.click("#open-settings")
        self.assertEqual(pg.input_value("#q-pct"), "50")
        self.assertEqual(pg.inner_text("#rules-unsaved"), "")
        self.assertEqual(h.get(pg, "config/settings")["quorumPercent"], 50)
        self.assertEqual(self.logs(pg), [])

    def test_leaving_settings_unsaved_cancel_stays(self):
        pg = self.console()
        pg.click("#open-settings")
        pg.fill("#q-pct", "60")
        for leave in ('.tab[data-tab="motions"]', "#open-settings", "#settings-done"):
            asked = []
            pg.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
            pg.click(leave)
            self.assertEqual(len(asked), 1, leave)
            self.assertFalse(pg.is_hidden("#tab-settings"), leave)
            self.assertEqual(pg.input_value("#q-pct"), "60")
        # typed back to what is stored: leaving does not ask
        pg.fill("#q-pct", "50")
        self.assertEqual(pg.inner_text("#rules-unsaved"), "")
        pg.click("#settings-done")
        self.assertTrue(pg.is_hidden("#tab-settings"))

    def test_log_out_asks_while_settings_are_edited(self):
        pg = self.console()
        pg.click("#open-settings")
        pg.fill("#q-pct", "60")
        h.by_hand(pg)
        pg.click("#logout")
        pg.wait_for_selector("#sheet:not(.hide)")
        self.assertIn("Details you typed are not saved yet.", pg.inner_text("#sheet-status"))
        h.answer(pg, "Stay")
        self.assertEqual(pg.input_value("#q-pct"), "60")

    # ---- F145: a blank box, or no points for anyone, is refused ----

    def test_blank_points_box_is_refused(self):
        pg = self.admin()
        pg.wait_for_timeout(200)
        asked = save_rules(pg, **{"w-2": ""})
        pg.wait_for_selector("#rules-err:not(.hide)")
        self.assertIn("Enter the points for Half vote.", pg.inner_text("#rules-err"))
        self.assertEqual(asked, [])
        self.assertIsNone(h.get(pg, "config/settings"))

    def test_all_zero_points_refused(self):
        pg = self.admin()
        pg.wait_for_timeout(200)
        save_rules(pg, **{"w-1": 0, "w-2": 0, "w-c": 0})
        pg.wait_for_selector("#rules-err:not(.hide)")
        self.assertIn("At least one category needs points above 0, or nobody can vote.", pg.inner_text("#rules-err"))
        self.assertIsNone(h.get(pg, "config/settings"))

    def test_dropping_a_category_to_zero_is_named_in_the_confirm(self):
        pg = self.console()
        asked = save_rules(pg, **{"w-2": 0})
        pg.wait_for_function("() => window.__store.get('config/settings').weights['2'] === 0")
        self.assertEqual(len(asked), 1)
        self.assertIn("Half vote 0.5 to 0 points", asked[0])
        self.assertIn("Half vote members will have no vote on motions opened from now on", asked[0])

    def test_cancel_in_the_save_question_saves_nothing(self):
        pg = self.console()
        pg.click("#open-settings")
        pg.fill("#q-pct", "60")
        pg.once("dialog", lambda d: d.dismiss())
        pg.click("#settings-save")
        pg.wait_for_timeout(200)
        self.assertEqual(h.get(pg, "config/settings")["quorumPercent"], 50)
        self.assertEqual(pg.input_value("#q-pct"), "60")       # still there to save or change
        self.assertEqual(self.logs(pg), [])

    # ---- F411: Save with nothing changed writes nothing; the log names the change ----

    def test_save_with_no_changes_writes_nothing(self):
        pg = self.console()
        before = h.get(pg, "config/settings")
        asked = save_rules(pg)
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('Nothing changed')")
        self.assertEqual(pg.inner_text("#toast"), "Nothing changed. Nothing was saved.")
        self.assertEqual(asked, [])
        self.assertEqual(h.get(pg, "config/settings"), before)
        self.assertEqual(self.logs(pg), [])

    def test_settings_log_text_names_the_change(self):
        pg = self.console()
        asked = save_rules(pg, **{"q-pct": 60})
        pg.wait_for_function("() => window.__store.get('config/settings').quorumPercent === 60")
        self.assertIn("Quorum 50% to 60%", asked[0])
        log = self.logs(pg)
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["text"], "Voting rules changed: Quorum 50% to 60%")
        self.assertEqual((log[0]["before"]["checkIn"], log[0]["after"]["checkIn"]), (True, True))
        pg.click("#history-load")
        pg.wait_for_selector("#history-list li:not(.ed-muted)")
        self.assertIn("Voting rules changed: Quorum 50% to 60%", pg.inner_text("#history-list"))

    def test_check_in_change_says_it_is_for_new_meetings(self):
        pg = self.console()
        pg.click("#open-settings")
        self.assertIn("New meetings ask phones to check in", pg.inner_text("#tab-settings"))
        pg.uncheck("#check-in")
        asked = []
        pg.once("dialog", lambda d: (asked.append(d.message), d.accept()))
        pg.click("#settings-save")
        pg.wait_for_function("() => window.__store.get('config/settings').checkIn === false")
        self.assertIn("New meetings ask phones to check in: yes to no", asked[0])
        self.assertIn("The meeting under way keeps its own check-in setting", asked[0])
        toast = pg.inner_text("#toast")
        self.assertIn("meetings added from now on", toast)
        self.assertNotIn("motions opened", toast)

    # ---- F356: the wheel scrolls the page, never the number ----

    def test_wheel_over_focused_number_box_keeps_value(self):
        pg = self.console()
        pg.set_viewport_size({"width": 1000, "height": 500})
        pg.click("#open-settings")
        for box, value in (("#w-2", "0.5"), ("#q-pct", "50")):
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.focus(box)
            pg.locator(box).scroll_into_view_if_needed()
            y0 = pg.evaluate("() => window.scrollY")
            pg.hover(box)
            for _ in range(25):
                pg.mouse.wheel(0, 20)
            pg.wait_for_timeout(300)
            self.assertEqual(pg.input_value(box), value, box)
            self.assertGreater(pg.evaluate("() => window.scrollY"), y0, box)


class TestRosterPaste(Base):
    def preview(self, pg, text):
        h.tab(pg, "roster")
        if pg.is_hidden("#paste-box"):
            pg.click("#paste-toggle")
        pg.fill("#paste-text", text)
        pg.click("#paste-preview")
        pg.wait_for_selector("#paste-apply")
        return pg.inner_text("#paste-result")

    def test_paste_preview_lists_new_changed_unchanged_missing(self):
        pg = self.admin()
        g2 = h.GROUP2[0]
        text = "\n".join([f"{n}\tFull" for n in h.GROUP1] + [f"{g2}\tFull", "Zed Newdoc\tHalf"])
        out = self.preview(pg, text)
        self.assertIn("New (1)", out)
        self.assertIn("Zed Newdoc: Half vote", out)
        self.assertIn("Category changes (1)", out)
        self.assertIn(f"{g2}: Half vote to Full vote", out)
        self.assertIn(f"Unchanged ({len(h.GROUP1)})", out)
        missing = len(h.GROUP2) - 1 + len(h.COURTESY)
        self.assertIn(f"Not in the pasted list ({missing})", out)
        pg.click("#paste-apply")
        pg.wait_for_function("() => (window.__store.get('config/roster') || {}).groups")
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"][h.slugify(g2)], "1")
        self.assertEqual(r["added"]["zed-newdoc"], {"name": "Zed Newdoc"})
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "roster-bulk"]
        self.assertEqual(len(log), 1)
        self.assertIn("Zed Newdoc (Half vote)", log[0]["after"]["added"])

    def test_paste_does_not_remove_unless_ticked(self):
        pg = self.admin()
        out = self.preview(pg, f"{h.GROUP1[0]}, Full")
        self.assertIn("Also remove these", out)
        self.assertFalse(pg.is_checked("#paste-remove"))
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.startsWith('List updated')")
        self.assertNotIn("removed", h.get(pg, "config/roster") or {})
        # ticked: they are hidden (never deleted)
        self.preview(pg, f"{h.GROUP1[0]}, Full")
        pg.check("#paste-remove")
        pg.evaluate("window.confirm = () => true")
        pg.click("#paste-apply")
        pg.wait_for_function("() => (window.__store.get('config/roster') || {}).removed")
        removed = h.get(pg, "config/roster")["removed"]
        self.assertTrue(removed[h.slugify(h.GROUP1[1])])
        self.assertNotIn(h.slugify(h.GROUP1[0]), [k for k, v in removed.items() if v])

    def test_paste_understands_last_first_and_category_words(self):
        pg = self.admin()
        out = self.preview(pg, "Newdoc, Zed, Group 2\nOther, Amy\t0\nThird Person, courtesy\nFourth Person, 1\nBad Line, maybe")
        self.assertIn("Zed Newdoc: Half vote", out)
        self.assertIn("Amy Other: No vote", out)
        self.assertIn("Third Person: No vote", out)
        self.assertIn("Fourth Person: Full vote", out)
        self.assertIn("Line 5:", out)
        self.assertIn("No category for a new name: maybe Bad Line", out)   # read as "Last, First"

    def test_paste_flags_a_likely_duplicate(self):
        pg = self.admin()
        # A full-vote name from the roster, pasted "Last, First" with a longer
        # first name (as Meg / Megan): same surname, one first name starts the other.
        name = next(n for n in h.GROUP1 if len(n.split()) == 2 and len(n.split()[0]) >= 3)
        first, last = name.split()
        out = self.preview(pg, f"{last}, {first}ina, Half")
        self.assertIn(f"Looks like {name}: same person?", out)
        pg.click("#paste-result [data-same]")
        pg.wait_for_timeout(100)
        out = pg.inner_text("#paste-result")
        self.assertIn(f"{name}: Full vote to Half vote", out)
        self.assertNotIn("New (", out)

    def test_paste_never_merges_a_slug_collision_silently(self):
        pg = self.admin()
        out = self.preview(pg, "Zed Newdoc, Full\nzed  newdoc, Half")
        self.assertIn("Listed twice: zed newdoc", out)

    # ---- voting-23, G73: reading the paste ----
    MADE_UP = {"robin-testa": "Robin Testa", "lee-quill": "Lee Quill", "kit-varga": "Kit Varga", "ray-pennick": "Ray Pennick"}

    def console(self, seed=None):
        pg = self.page
        h.load_admin(pg, self.base)
        if seed:
            seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        return pg

    def made_up_console(self):
        return self.console(lambda pg: h.seed_roster(
            pg, groups={k: ("2" if k == "ray-pennick" else "1") for k in self.MADE_UP},
            added={k: {"name": v} for k, v in self.MADE_UP.items()}))

    def section(self, pg, title):
        """The text of one preview section (folded ones too), up to the next."""
        text = pg.text_content("#paste-result")
        if title not in text:
            return ""
        rest = text.split(title, 1)[1]
        for nxt in ("New (", "Back on the list (", "Category changes (", "Unchanged (", "Not in the pasted list (", "Also remove", "Problems ("):
            if nxt != title and nxt in rest:
                rest = rest.split(nxt, 1)[0]
        return rest

    def test_paste_asks_about_middle_names_and_near_spellings(self):
        """F138, F337: a middle name or initial, a second given name, or a
        surname one letter off asks "same person?"; while unanswered the listed
        physician is kept off "Not in the pasted list", so Also remove spares them."""
        pg = self.made_up_console()
        out = self.preview(pg, "Testa, Robin Q\tFull\nQuill, Lee Mai Ann\tFull\nVarga, Omar Kit\tFull\nPinnick, Ray\tHalf")
        self.assertNotIn("New (", out)
        for n in self.MADE_UP.values():
            self.assertIn(f"Looks like {n}: same person?", out)
            self.assertNotIn(n, self.section(pg, "Not in the pasted list ("))
        self.assertIn("Unanswered lines are left out and that physician is kept", out)
        pg.check("#paste-remove")
        pg.evaluate("window.confirm = () => true")
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.startsWith('List updated')")
        removed = (h.get(pg, "config/roster") or {}).get("removed", {})
        self.assertEqual([k for k in self.MADE_UP if removed.get(k)], [])
        self.assertTrue(removed[h.slugify(h.GROUP1[0])])
        # Answered "Same person" for all four: nobody added.
        pg.fill("#paste-text", "Testa, Robin Q\tFull\nQuill, Lee Mai Ann\tFull\nVarga, Omar Kit\tFull\nPinnick, Ray\tHalf")
        pg.click("#paste-preview")
        for _ in range(4):
            pg.click("#paste-result [data-same]")
            pg.wait_for_timeout(50)
        out = pg.inner_text("#paste-result")
        self.assertNotIn("same person?", out)
        self.assertIn("Unchanged (4)", out)
        self.assertNotIn("New (", out)

    def test_paste_reads_the_exported_roster_back(self):
        """F142: the console's roster file, opened as text and pasted back."""
        pg = self.admin()
        rows = ([f'"{n}",Full vote,1' for n in h.GROUP1] + [f'"{n}",Half vote,0.5' for n in h.GROUP2]
                + [f'"{n}",No vote,0' for n in h.COURTESY])
        out = self.preview(pg, "\n".join(["Name,Category,Points per vote"] + rows))
        self.assertNotIn("New (", out)
        self.assertNotIn("Not in the pasted list", out)
        self.assertNotIn("Problems", out)
        self.assertIn(f"Unchanged ({len(rows)})", out)

    def test_paste_never_counts_a_problem_line_as_missing(self):
        """F198: a listed physician on a line with an odd category or a notes
        column is never under "Not in the pasted list"."""
        pg = self.admin()
        a, b = h.GROUP2[0], h.GROUP2[1]
        text = "\n".join([f"{n}\tFull" for n in h.GROUP1] + [f"{a}\tHalf-vote (provisional)", f"{b}, Half, on leave"])
        out = self.preview(pg, text)
        missing = self.section(pg, "Not in the pasted list (")
        self.assertNotIn(a, missing)
        self.assertNotIn(b, missing)
        self.assertIn(b, self.section(pg, "Unchanged ("))
        self.assertIn(f'{a}: category not understood ("Half-vote (provisional)"), left as is', out)
        pg.check("#paste-remove")
        pg.evaluate("window.confirm = () => true")
        pg.click("#paste-apply")
        pg.wait_for_function("() => (window.__store.get('config/roster') || {}).removed")
        removed = h.get(pg, "config/roster")["removed"]
        self.assertFalse(removed.get(h.slugify(a)))
        self.assertFalse(removed.get(h.slugify(b)))
        self.assertTrue(removed[h.slugify(h.GROUP2[2])])

    def test_paste_ignores_titles_and_credentials(self):
        """F338: Dr. and MD are left out; a fragment like MD" is a problem."""
        pg = self.admin()
        a, b, c = h.GROUP1[0], h.GROUP1[1], h.GROUP1[2]
        last, first = a.split()[-1], " ".join(a.split()[:-1])
        out = self.preview(pg, f"{last}, {first}, MD\tFull\nDr. {b}\tFull\n{c} MD FRCPC\tFull\nMD\"\tFull")
        self.assertNotIn("New (", out)
        self.assertIn("Unchanged (3)", out)
        self.assertIn("Line 4:", out)

    def test_paste_reads_quoted_csv(self):
        """F408: lines copied from a CSV file keep no quote marks."""
        pg = self.admin()
        out = self.preview(pg, '"Doe, Jane",Full\n"Richard Roe",Half')
        self.assertIn("Jane Doe: Full vote", out)
        self.assertIn("Richard Roe: Half vote", out)
        pg.click("#paste-apply")
        pg.wait_for_function("() => (window.__store.get('config/roster') || {}).added")
        self.assertEqual(h.get(pg, "config/roster")["added"], {"jane-doe": {"name": "Jane Doe"}, "richard-roe": {"name": "Richard Roe"}})

    # ---- voting-23, G74: preview and apply ----
    def logs(self, pg, action="roster-bulk"):
        return [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == action]

    def test_editing_after_preview_needs_a_new_preview(self):
        """F139: an edit after Preview takes the Apply button away; an Apply
        of a stale preview writes nothing and shows the list as it is now."""
        pg = self.admin()
        x = h.GROUP1[0]
        self.preview(pg, f"{x}, Half")
        pg.fill("#paste-text", f"{x}, Full\nZed Newdoc, Half")
        self.assertIsNone(pg.query_selector("#paste-apply"))
        self.assertIn("Press Preview again", pg.inner_text("#paste-result"))
        self.assertIsNone(h.get(pg, "config/roster"))
        # A box changed with no input event (as by a script or an old handler).
        self.preview(pg, f"{x}, Half")
        pg.evaluate(f"document.querySelector('#paste-text').value = {json.dumps(x + ', Full' + chr(10) + 'Zed Newdoc, Half')}")
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#paste-result').textContent.includes('changed since the preview')")
        out = pg.inner_text("#paste-result")
        self.assertIn("Zed Newdoc: Half vote", out)
        self.assertNotIn("Category changes", out)
        self.assertIsNone(h.get(pg, "config/roster"))
        self.assertEqual(self.logs(pg), [])

    def test_paste_preview_waits_for_the_list(self):
        """F272: no preview against the built-in list while config/roster is on its way."""
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={h.slugify(h.GROUP1[0]): "2"})
        pg.evaluate("window.__store.stall('config/roster')")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.click("#paste-toggle")
        pg.fill("#paste-text", f"{h.GROUP1[0]}, Full")
        pg.click("#paste-preview")
        pg.wait_for_function("() => document.querySelector('#paste-result').textContent.includes('has not arrived from the server yet')")
        self.assertIsNone(pg.query_selector("#paste-apply"))
        pg.evaluate("window.__store.release('config/roster')")
        pg.wait_for_timeout(300)
        pg.click("#paste-preview")
        pg.wait_for_selector("#paste-apply")
        self.assertIn(f"{h.GROUP1[0]}: Half vote to Full vote", pg.inner_text("#paste-result"))

    def test_apply_rechecks_when_the_list_changed(self):
        """F272: the list changed under the preview (a second console): Apply
        writes nothing and redraws the preview."""
        pg = self.admin()
        x = h.GROUP1[0]
        self.preview(pg, f"{x}, Full")
        h.seed_roster(pg, groups={h.slugify(x): "2"})
        pg.wait_for_timeout(300)
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#paste-result').textContent.includes('changed since the preview')")
        self.assertIn(f"{x}: Half vote to Full vote", pg.inner_text("#paste-result"))
        self.assertEqual(self.logs(pg), [])
        self.assertEqual(h.get(pg, "config/roster")["groups"], {h.slugify(x): "2"})

    def test_answering_same_person_keeps_also_remove_ticked(self):
        """F199: a Same person / New person answer keeps the tick, and the
        remove question names who goes."""
        pg = self.made_up_console()
        # Everyone pasted but one leaver (GROUP1[0]); one made-up name spelled the sheet's way.
        text = "\n".join([f"{n}\tFull" for n in h.GROUP1[1:]] + [f"{n}\tHalf" for n in h.GROUP2]
                         + [f"{n}\tNo vote" for n in h.COURTESY]
                         + ["Robin Testa\tFull", "Lee Quill\tFull", "Kit Varga\tFull", "Pennick, Raymond\tHalf"])
        out = self.preview(pg, text)
        self.assertIn("Looks like Ray Pennick: same person?", out)
        pg.check("#paste-remove")
        pg.click("#paste-result [data-same]")
        pg.wait_for_function("() => !document.querySelector('#paste-result').textContent.includes('same person?')")
        self.assertTrue(pg.is_checked("#paste-remove"))
        pg.evaluate("window.__asked = []; window.confirm = (m) => (window.__asked.push(m), true)")
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.startsWith('List updated')")
        self.assertIn(h.GROUP1[0], pg.evaluate("window.__asked.join(' ')"))
        removed = h.get(pg, "config/roster")["removed"]
        self.assertEqual([k for k, v in removed.items() if v], [h.slugify(h.GROUP1[0])])

    def test_left_out_lines_stay_in_the_box(self):
        """F407: lines with a problem stay in the box after Apply, and the
        toast and the change history say how many were left out."""
        pg = self.admin()
        self.preview(pg, "Ava Newhire, Full\nBen Newhire")
        pg.click("#paste-apply")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.startsWith('List updated')")
        self.assertIn("1 line left out", pg.text_content("#toast"))
        self.assertEqual(pg.input_value("#paste-text"), "Ben Newhire")
        self.assertIn("not applied", pg.inner_text("#paste-result"))
        log = self.logs(pg)
        self.assertEqual(len(log), 1)
        self.assertIn("1 line left out", log[0]["text"])
        self.assertEqual(log[0]["after"]["leftOut"], ["Ben Newhire"])
        self.assertEqual(h.get(pg, "config/roster")["added"], {"ava-newhire": {"name": "Ava Newhire"}})


class TestPasteParse(Base):
    """count.js parseRoster on made-up lists (voting-23, G73 and G74)."""
    ROSTER = """[{ name: 'Robin Testa', slug: 'robin-testa', group: '1' }, { name: 'Lee Quill', slug: 'lee-quill', group: '1' },
        { name: 'Kit Varga', slug: 'kit-varga', group: '1' }, { name: 'Ray Pennick', slug: 'ray-pennick', group: '2' },
        { name: 'Morgan Pike', slug: 'morgan-pike', group: 'courtesy' }, { name: 'Meg Lorne', slug: 'meg-lorne', group: '1' },
        { name: 'Amy Other', slug: 'amy-other', group: '1' }]"""

    def parse(self, text, same=None):
        if not self.page.url.startswith("http"):
            self.admin()
        return self.page.evaluate(
            "async ([t, s]) => { const c = await import('./js/count.js?v=' + window.__V); return c.parseRoster(t, %s, s || {}); }" % self.ROSTER,
            [text, same])

    def kinds(self, d):
        return [(p["line"], p["kind"]) for p in d["problems"]]

    def test_parse_reads_quoted_csv_and_skips_the_header(self):
        d = self.parse('Name,Category,Points per vote\n"Robin Testa",Full vote,1\n"Doe, Jane",Full\n"Richard Roe",Half\n"Ray Pennick",Half vote,0.5\n"Lee Quill",Uncategorized,0')
        self.assertEqual(d["added"], [{"name": "Jane Doe", "slug": "jane-doe", "group": "1"},
                                      {"name": "Richard Roe", "slug": "richard-roe", "group": "2"}])
        self.assertEqual(d["unchanged"], ["Robin Testa", "Ray Pennick", "Lee Quill"])
        self.assertEqual(d["problems"], [])

    def test_parse_category_then_notes(self):
        d = self.parse("Robin Testa, Full vote, 1\nQuill, Lee, Half\nKit Varga, Half-vote\nRay Pennick, full_vote, on leave")
        self.assertEqual(d["problems"], [])
        self.assertEqual(d["unchanged"], ["Robin Testa"])
        self.assertEqual([(c["slug"], c["to"]) for c in d["changed"]], [("lee-quill", "2"), ("kit-varga", "2"), ("ray-pennick", "1")])

    def test_parse_titles_and_credentials(self):
        d = self.parse('Robin Testa, MD\tFull\nDr. Lee Quill\tFull\nKit Varga MD FRCPC\tFull\nMD"\tFull\nTesta, Robin, M.D., Full\nPennick, Dr. Ray, Half')
        self.assertEqual(d["added"], [])
        self.assertEqual(d["unchanged"], ["Robin Testa", "Lee Quill", "Kit Varga", "Ray Pennick"])
        self.assertEqual(self.kinds(d), [(4, "check"), (5, "twice")])

    def test_parse_refuses_a_fragment_as_a_new_name(self):
        d = self.parse("Newdoc\tFull\nJ Li\tFull\nZed Newdoc\tFull\nBo Li\tFull")
        self.assertEqual([p["slug"] for p in d["added"]], ["zed-newdoc", "bo-li"])
        self.assertEqual(self.kinds(d), [(1, "check"), (2, "check")])

    def test_parse_lookalikes_middle_names_and_near_spellings(self):
        d = self.parse("Testa, Robin Q\tFull\nQuill, Lee Mai Ann\tFull\nVarga, Omar Kit\tFull\nPinnick, Ray\tHalf")
        self.assertEqual(d["added"], [])
        self.assertEqual([(p["kind"], p["other"]) for p in d["problems"]],
                         [("alike", "robin-testa"), ("alike", "lee-quill"), ("alike", "kit-varga"), ("alike", "ray-pennick")])
        self.assertEqual(sorted(p["slug"] for p in d["missing"]), ["amy-other", "meg-lorne", "morgan-pike"])
        self.assertEqual(d["open"], 4)

    def test_parse_problem_line_keeps_listed(self):
        d = self.parse("Robin Testa\tHalf-vote (provisional)\nLee Quill, Half, on leave\nKit Varga, on leave\nZed Newdoc\tsometimes")
        self.assertEqual(self.kinds(d), [(1, "kept"), (3, "kept"), (4, "unclear")])
        self.assertIn('Robin Testa: category not understood ("Half-vote (provisional)"), left as is', d["problems"][0]["msg"])
        self.assertEqual([(c["slug"], c["to"]) for c in d["changed"]], [("lee-quill", "2")])
        self.assertEqual(sorted(p["slug"] for p in d["missing"]), ["amy-other", "meg-lorne", "morgan-pike", "ray-pennick"])

    def test_parse_roster_lookalike_skips_matched(self):
        """F201: a new hire is never asked about a physician whose own line matched."""
        d = self.parse("Morgan Pike, No vote\nMorgana Pike, Half")
        self.assertEqual(d["added"], [{"name": "Morgana Pike", "slug": "morgana-pike", "group": "2"}])
        self.assertEqual(d["problems"], [])
        d = self.parse("Morgana Pike, Half\nMorgan Pike, No vote")
        self.assertEqual(d["problems"], [])
        self.assertEqual([p["slug"] for p in d["added"]], ["morgana-pike"])
        d = self.parse("Morgan Pike, No vote\nMorgana Pike, Half", {"morgana-pike": "morgan-pike"})
        self.assertEqual(self.kinds(d), [(2, "taken")])
        self.assertIn("Morgan Pike is already on line 1", d["problems"][0]["msg"])
        self.assertEqual(d["changed"], [])
        self.assertEqual(d["added"], [])

    def test_parse_roster_unanswered_lookalike_not_missing(self):
        """F337: an unanswered "same person?" keeps that physician out of missing."""
        d = self.parse("Lorne, Megan, Half\nRobin Testa\nLee Quill\nKit Varga\nRay Pennick\nMorgan Pike")
        self.assertEqual([p["slug"] for p in d["missing"]], ["amy-other"])
        self.assertEqual(d["open"], 1)
        self.assertEqual([p["slug"] for p in d["held"]], ["meg-lorne"])
        d = self.parse("Lorne, Megan, Half\nRobin Testa\nLee Quill\nKit Varga\nRay Pennick\nMorgan Pike", {"megan-lorne": "meg-lorne"})
        self.assertEqual(d["open"], 0)
        self.assertEqual([(c["slug"], c["to"]) for c in d["changed"]], [("meg-lorne", "2")])


class TestWriteins(Base):
    def seed_writein(self, pg, status="new"):
        h.seed_roster(pg, writeins={"brand-new-locum": {"name": "Brand New Locum", "firstPollId": "p1", "status": status}})
        h.seed_ballots(pg, "p1", [])
        h.seed(pg, "polls/p1/votes/brand-new-locum", {"name": "Brand New Locum", "slug": "brand-new-locum", "choice": "favour",
                                                    "group": "writein", "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})

    def test_writeins_show_after_reload(self):
        pg = self.page
        h.load_admin(pg, self.base)
        self.seed_writein(pg)
        h.seed_poll(pg, status="draft", text="A motion")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.text_content('.tab[data-tab="roster"] .tab-badge'), "1")   # the write-ins badge
        self.assertEqual(pg.text_content('.tab[data-tab="roster"]'), "Physicians1, 1 write-in to review")
        h.tab(pg, "roster")
        card = pg.inner_text("#writeins-card")
        self.assertIn("Brand New Locum", card)
        self.assertIn("first voted on: A motion", card)

    def test_writein_add_as_full_counts_for_quorum(self):
        pg = self.page
        h.load_admin(pg, self.base)
        self.seed_writein(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.click('#writeins-card [data-wi-add="1"]')
        pg.wait_for_function("() => (window.__store.get('config/roster').added || {})['brand-new-locum']")
        pg.wait_for_timeout(200)
        self.assertIn(f"{h.ELIGIBLE + 1} currently eligible", pg.inner_text("#roster-summary"))
        self.assertTrue(pg.is_hidden("#writeins-card"))
        self.assertEqual(pg.text_content('.tab[data-tab="roster"]'), "Physicians")             # no badge
        log = [v for k, v in h.store(pg).items() if k.startswith("log/")]
        self.assertEqual([l["action"] for l in log], ["writein"])

    # F340 (voting-23): the first click takes its write-in off the list, and the
    # next one's identical button moves under the pointer. A second click must
    # not act on that next person.
    def double_click_writein(self, sel, gap):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, writeins={
            "brand-new-locum": {"name": "Brand New Locum", "firstPollId": "p1", "status": "new"},
            "carl-visitor": {"name": "Carl Visitor", "firstPollId": "p1", "status": "new"}})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.wait_for_selector("#writeins-card li")
        self.assertIn("Brand New Locum", pg.inner_text("#writeins-card li:first-child"))
        b = pg.locator(f"#writeins-card li:first-child {sel}").bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        pg.mouse.click(x, y)
        pg.wait_for_timeout(gap)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(1200)
        return pg, h.get(pg, "config/roster")

    def check_added_one(self, gap):
        pg, r = self.double_click_writein('[data-wi-add="1"]', gap)
        self.assertEqual((r.get("groups") or {}).get("brand-new-locum"), "1", r)
        self.assertNotIn("carl-visitor", r.get("groups") or {})
        self.assertNotIn("carl-visitor", r.get("added") or {})
        self.assertEqual(r["writeins"]["carl-visitor"]["status"], "new")
        self.assertIn("Carl Visitor", pg.inner_text("#writeins-card"))
        self.assertFalse(pg.is_disabled('#writeins-card [data-wi-add="1"]'))
        log = [v for k, v in h.store(pg).items() if k.startswith("log/")]
        self.assertEqual(len(log), 1, log)

    def test_double_click_writein_add_acts_on_one(self):
        self.check_added_one(150)

    def test_double_click_writein_add_300ms_acts_on_one(self):
        self.check_added_one(300)

    def test_double_click_not_a_physician_dismisses_one(self):
        pg, r = self.double_click_writein("[data-wi-dismiss]", 150)
        self.assertEqual(r["writeins"]["brand-new-locum"]["status"], "dismissed")
        self.assertEqual(r["writeins"]["carl-visitor"]["status"], "new")
        self.assertIn("Carl Visitor", pg.inner_text("#writeins-card"))

    def test_dismissed_writein_stays_at_zero(self):
        pg = self.page
        h.load_admin(pg, self.base)
        self.seed_writein(pg)
        h.seed(pg, "polls/p1", {"text": "Open", "order": 0, "status": "open", "voteCount": 1, "archived": False, "deleted": False})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        h.tab(pg, "roster")
        pg.click("#writeins-card [data-wi-dismiss]")
        pg.wait_for_function("() => window.__store.get('config/roster').writeins['brand-new-locum'].status === 'dismissed'")
        pg.wait_for_timeout(200)
        self.assertTrue(pg.is_hidden("#writeins-card"))
        h.tab(pg, "results")
        self.assertIn("1 ballot · 1 write-in", pg.inner_text("#results-body"))
        self.assertIn("0 pts · 1 vote", pg.inner_text("#results-body"))

    def test_close_gathers_write_ins_for_review(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum and End meeting ask first (voting-23)
        h.seed(pg, "polls/p1/votes/zed-locum", {"name": "Zed Locum", "slug": "zed-locum", "choice": "favour",
                                              "group": "writein", "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})
        seed_open(pg, ballots=[], voteCount=1)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        self.assertEqual(h.get(pg, "config/roster")["writeins"]["zed-locum"]["status"], "new")
        pg.wait_for_timeout(200)
        self.assertEqual(pg.text_content('.tab[data-tab="roster"] .tab-badge'), "1")   # the write-ins badge
        self.assertEqual(pg.text_content('.tab[data-tab="roster"]'), "Physicians1, 1 write-in to review")

    def test_roster_change_never_changes_a_closed_result(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:24])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        before = wait_result(pg)["result"]
        h.tab(pg, "roster")
        pg.fill("#roster-filter", h.GROUP1[0])
        pg.wait_for_timeout(150)
        pg.click(f'#roster-table button[data-setgrp="courtesy"][data-slug="{h.slugify(h.GROUP1[0])}"]')
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "polls/p1")["result"], before)
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "roster"]
        self.assertIn("Full vote to No vote", log[0]["text"])

    def test_category_change_during_open_vote_asks_first(self):
        """F25 (voting-23): during an open motion a category tap asks first,
        as Remove does. Cancel saves nothing; with a ballot it says the vote
        counts at the new points and is kept that way at close."""
        pg = self.admin()
        h.by_hand(pg)
        seed_open(pg, ballots=[h.GROUP1[0]], choice="against")
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")
        voted, other = h.slugify(h.GROUP1[0]), h.slugify(h.GROUP1[1])
        pg.fill("#roster-filter", h.GROUP1[0])
        pg.wait_for_timeout(150)
        no_vote = f'#roster-table button[data-setgrp="courtesy"][data-slug="{voted}"]'
        pg.click(no_vote)
        title, text, buttons = h.asked(pg)
        self.assertIn(h.GROUP1[0], title)
        self.assertIn("from Full vote to No vote", text)
        self.assertIn("voted on the open motion", text)
        self.assertIn("0 points instead of 1", text)
        self.assertIn("kept that way when the motion closes", text)
        h.answer(pg, "Cancel")
        pg.wait_for_timeout(300)
        self.assertNotIn(voted, (h.get(pg, "config/roster") or {}).get("groups", {}))
        self.assertEqual([v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "roster"], [])
        self.assertEqual(pg.get_attribute(f'#roster-table button[data-setgrp="1"][data-slug="{voted}"]', "aria-pressed"), "true")
        pg.click(no_vote)
        h.asked(pg)
        h.answer(pg, "Change")
        pg.wait_for_function(f"() => ((window.__store.get('config/roster') || {{}}).groups || {{}})['{voted}'] === 'courtesy'")
        # Someone who has not voted: Full to Half keeps the quorum, No vote changes it.
        pg.fill("#roster-filter", h.GROUP1[1])
        pg.wait_for_timeout(150)
        pg.click(f'#roster-table button[data-setgrp="2"][data-slug="{other}"]')
        title, text, buttons = h.asked(pg)
        self.assertIn("from Full vote to Half vote", text)
        self.assertIn("their vote counts as 0.5 points", text)
        self.assertNotIn("voted on the open motion", text)
        h.answer(pg, "Change")
        pg.wait_for_function(f"() => ((window.__store.get('config/roster') || {{}}).groups || {{}})['{other}'] === '2'")
        pg.wait_for_timeout(300)
        pg.click(f'#roster-table button[data-setgrp="courtesy"][data-slug="{other}"]')
        title, text, buttons = h.asked(pg)
        self.assertIn("from Half vote to No vote", text)
        self.assertIn("This changes the open motion's quorum.", text)
        h.answer(pg, "Cancel")
        # The category it already has: nothing to ask.
        pg.wait_for_timeout(300)
        pg.click(f'#roster-table button[data-setgrp="2"][data-slug="{other}"]')
        pg.wait_for_timeout(300)
        self.assertTrue(pg.is_hidden("#sheet"))

    def test_bad_roster_entry_does_not_break_the_list(self):
        """F433 (voting-23, G88): an added entry whose name is not text (only
        possible by hand) is left out as the list arrives. Phones still list
        every name and vote; the console still closes and saves."""
        pg = self.page
        h.open_voter(pg, self.base)
        h.seed_roster(pg, added={"zz-new": {"name": 5}})
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        everyone = len(h.GROUP1) + len(h.GROUP2) + len(h.COURTESY)
        self.assertEqual(pg.locator("#namelist li[data-slug]").count(), everyone)
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("k => window.__store.get('polls/p1/votes/' + k)", arg=h.slugify(h.GROUP1[1]))

    def test_bad_roster_entry_does_not_stop_close(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, added={"zz-new": {"name": 5}}, groups={"x-odd": 7})
        seed_open(pg, ballots=h.GROUP1[:3])
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        p = wait_result(pg)
        self.assertEqual(p["status"], "closed")
        self.assertEqual(p["result"]["eligible"], h.ELIGIBLE)
        self.assertNotIn("zz-new", p["lockedGroups"])
        h.tab(pg, "roster")
        self.assertIn(f"{len(h.GROUP1) + len(h.GROUP2) + len(h.COURTESY)} listed physicians", pg.inner_text("#roster-summary"))

    def test_uncategorized_has_no_dash(self):
        pg = self.admin()
        label = pg.evaluate("async () => (await import('./js/admin-state.js?v=' + window.__V)).catLabel('writein')")
        self.assertEqual(label, "Uncategorized")


class TestWriteinReview(Base):
    """G26 (voting-23): one state per write-in in config/roster.writeins
    (new, added, dismissed, same), set by every path that handles one, and
    read by the review card, the Physicians table and the close."""

    def console(self, seed):
        pg = self.page
        h.load_admin(pg, self.base)
        seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")
        return pg

    def db(self, pg, body, arg=None):
        return pg.evaluate("async (arg) => { const db = await import('./js/db.js?v=' + window.__V);\n%s\n}" % body, arg)

    def row(self, pg, name):
        pg.fill("#roster-filter", name)
        pg.wait_for_timeout(150)
        return pg.inner_text("#roster-table")

    def badge(self, pg):
        return pg.text_content('.tab[data-tab="roster"]')

    def writein_ballot(self, pg, pid, slug, name):
        h.seed(pg, f"polls/{pid}/votes/{slug}", {"name": name, "slug": slug, "choice": "favour", "group": "writein",
                                                "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})

    def close_p1(self, pg, pid="p1"):
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg, pid)
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")

    def test_table_category_then_not_a_physician_cannot_leave_points(self):
        """F37: a category tap on a write-in's table row adds them properly
        (added, status added), so the card no longer offers Not a physician;
        dismissWritein refuses anyone with a category."""
        def seed(pg):
            h.seed_roster(pg, writeins={"jon-smyth": {"name": "Jon Smyth", "firstPollId": "p1", "status": "new"},
                                        "old-locum": {"name": "Old Locum", "firstPollId": "p1", "status": "new"}},
                          groups={"old-locum": "1"})
        pg = self.console(seed)
        # Data from before the fix: a category and no added entry. Listed, never "Not a physician".
        card = pg.inner_text("#writeins-card")
        self.assertIn("Old Locum", card)
        self.assertEqual(pg.locator('#writeins-card [data-wi-dismiss="old-locum"]').count(), 0)
        self.row(pg, "Jon Smyth")
        pg.click('#roster-table button[data-setgrp="1"][data-slug="jon-smyth"]')
        pg.wait_for_function("() => (window.__store.get('config/roster').added || {})['jon-smyth']")
        pg.wait_for_timeout(300)
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"]["jon-smyth"], "1")
        self.assertEqual(r["added"]["jon-smyth"]["name"], "Jon Smyth")
        self.assertEqual(r["writeins"]["jon-smyth"]["status"], "added")
        self.assertNotIn("Jon Smyth", [t.strip() for t in pg.locator("#writeins-card li strong").all_inner_texts()])
        self.assertEqual(pg.locator('#roster-table button[data-remove="jon-smyth"]').count(), 1)
        self.assertEqual(self.db(pg, "return db.dismissWritein('jon-smyth')"), "has-category")
        self.assertEqual(self.db(pg, "return db.dismissWritein('old-locum')"), "has-category")
        r = h.get(pg, "config/roster")
        self.assertEqual(r["groups"]["jon-smyth"], "1")
        self.assertEqual(r["writeins"]["jon-smyth"]["status"], "added")
        self.assertEqual(r["writeins"]["old-locum"]["status"], "new")
        self.assertIn(f"{h.ELIGIBLE + 2} currently eligible", pg.inner_text("#roster-summary"))

    def test_writein_given_category_is_on_every_list(self):
        """F116: a write-in given a category before this fix (groups only) is
        on the list everywhere it counts: the table (labelled Write-in, with
        Remove), the roster file, the Excel Roster and Summary sheets and the
        paste preview. A counted write-in ballot reads Full vote (write-in)."""
        def seed(pg):
            h.seed_roster(pg, groups={"old-locum": "1"},
                          writeins={"old-locum": {"name": "Old Locum", "firstPollId": "p1", "status": "new"}})
            seed_open(pg, ballots=h.GROUP1[:2])
            self.writein_ballot(pg, "p1", "old-locum", "Old Locum")
        pg = self.console(seed)
        table = self.row(pg, "Old Locum")
        self.assertIn("Old Locum", table)
        self.assertIn("Write-in", table)
        self.assertNotIn("New", table)
        self.assertEqual(pg.locator('#roster-table button[data-remove="old-locum"]').count(), 1)
        with pg.expect_download() as dl:
            pg.click("#export-roster")
        self.assertIn('"Old Locum",Full vote,1', dl.value.path().read_text())
        pg.click("#export-menu summary")
        with pg.expect_download() as dl:
            pg.click("#export-all")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        summary = {r[0]: r[1] for r in h.sheet_rows(z, 1)}
        self.assertEqual(int(summary["Eligible voters (today)"]), h.ELIGIBLE + 1)
        self.assertEqual(int(summary["Full vote"]) + int(summary["Half vote"]), int(summary["Eligible voters (today)"]))
        ballots = h.sheet_rows(z, 3)
        cat = ballots[0].index("Category")
        self.assertEqual([r[cat] for r in ballots if r[2] == "Old Locum"], ["Full vote (write-in)"])
        self.assertIn(["Old Locum", "Full vote", "1"], h.sheet_rows(z, 4))
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table td.cat")
        self.assertIn("Full vote (write-in)", pg.inner_text("#voters-table"))
        h.tab(pg, "roster")
        pg.click("#paste-toggle")
        pg.fill("#paste-text", "\n".join(f"{n}\tFull" for n in h.GROUP1))
        pg.click("#paste-preview")
        pg.wait_for_selector("#paste-apply")
        missing = pg.text_content("#paste-result").split("Not in the pasted list")[1]   # folded: text_content
        self.assertIn("Old Locum", missing)

    def test_dismissed_writein_leaves_the_table(self):
        """F200: a write-in marked Not a physician leaves the table (even one
        seen on this session's ballots) and goes to a folded list with Undo."""
        def seed(pg):
            h.seed_roster(pg, writeins={"pat-visitor": {"name": "Pat Visitor", "firstPollId": "p1", "status": "dismissed",
                                                        "dismissedAt": h.ts(NOW - 5000)}})
            seed_open(pg, ballots=[])
            self.writein_ballot(pg, "p1", "pat-visitor", "Pat Visitor")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")
        self.assertNotIn("Pat Visitor", self.row(pg, "Pat"))
        self.assertTrue(pg.is_hidden("#writeins-card"))
        fold = pg.inner_text("#dismissed-card")
        self.assertIn("Marked not a physician (1)", fold)
        pg.click("#dismissed-card summary")
        self.assertIn("Pat Visitor", pg.inner_text("#dismissed-card"))
        pg.click('#dismissed-card [data-wi-undo="pat-visitor"]')
        pg.wait_for_function("() => window.__store.get('config/roster').writeins['pat-visitor'].status === 'new'")
        pg.wait_for_timeout(300)
        self.assertIn("Pat Visitor", pg.inner_text("#writeins-card"))
        self.assertEqual(self.badge(pg), "Physicians1, 1 write-in to review")
        log = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "writein"]
        self.assertEqual(len(log), 1)

    def test_not_a_physician_stores_when(self):
        """F249: Not a physician stores status dismissed and when (dismissedAt)."""
        def seed(pg):
            h.seed_roster(pg, writeins={"pat-visitor": {"name": "Pat Visitor", "firstPollId": "p1", "status": "new"}})
        pg = self.console(seed)
        pg.click('#writeins-card [data-wi-dismiss="pat-visitor"]')
        pg.wait_for_function("() => window.__store.get('config/roster').writeins['pat-visitor'].status === 'dismissed'")
        w = h.get(pg, "config/roster")["writeins"]["pat-visitor"]
        self.assertIn("dismissedAt", w)
        self.assertEqual(w["name"], "Pat Visitor")

    def test_dismissed_name_that_votes_again_is_reviewed_again(self):
        """F249: a name marked Not a physician that votes on a later day, on
        another motion, is back on the card; one dismissed today, or voting
        again on the motion it first voted on, is not."""
        def seed(pg):
            h.seed_roster(pg, writeins={
                "jordan-lee": {"name": "Jordan Lee", "firstPollId": "old1", "status": "dismissed"},
                "kim-guest": {"name": "Kim Guest", "firstPollId": "old1", "status": "dismissed", "dismissedAt": h.ts(NOW - 60000)},
                "ray-guest": {"name": "Ray Guest", "firstPollId": "p1", "status": "dismissed", "dismissedAt": h.ts(NOW - 40 * 86400000)}})
            seed_open(pg, ballots=[])
            self.writein_ballot(pg, "p1", "jordan-lee", "Jordan Lee")
            self.writein_ballot(pg, "p1", "kim-guest", "Kim Guest")
            self.writein_ballot(pg, "p1", "ray-guest", "Ray Guest")
        pg = self.console(seed)
        self.close_p1(pg)
        wi = h.get(pg, "config/roster")["writeins"]
        self.assertEqual(wi["jordan-lee"]["status"], "new")
        self.assertEqual(wi["jordan-lee"]["again"], "dismissed")
        self.assertEqual(wi["jordan-lee"]["lastPollId"], "p1")
        self.assertEqual(wi["jordan-lee"]["firstPollId"], "old1")
        self.assertEqual(wi["kim-guest"]["status"], "dismissed")
        self.assertEqual(wi["ray-guest"]["status"], "dismissed")
        self.assertEqual(self.badge(pg), "Physicians1, 1 write-in to review")
        card = pg.inner_text("#writeins-card")
        self.assertIn("Jordan Lee", card)
        self.assertIn("voted again on Test motion", card)
        self.assertNotIn("Kim Guest", card)

    def test_added_writein_removed_later_does_not_come_back(self):
        """F270: Add as sets the write-in's status to added, so taking the
        person off the list later does not put them back on the card."""
        def seed(pg):
            h.seed_roster(pg, writeins={"brand-new-locum": {"name": "Brand New Locum", "firstPollId": "p1", "status": "new"}})
        pg = self.console(seed)
        pg.click('#writeins-card [data-wi-add="1"]')
        pg.wait_for_function("() => window.__store.get('config/roster').writeins['brand-new-locum'].status === 'added'")
        pg.wait_for_timeout(900)
        self.row(pg, "Brand New Locum")
        pg.evaluate("window.confirm = () => true")
        pg.click('#roster-table button[data-remove="brand-new-locum"]')
        pg.wait_for_function("() => (window.__store.get('config/roster').removed || {})['brand-new-locum'] === true")
        pg.wait_for_timeout(300)
        self.assertEqual(self.badge(pg), "Physicians")
        self.assertTrue(pg.is_hidden("#writeins-card"))

    def test_added_writein_removed_before_the_fix_stays_off_the_card(self):
        """F270, data from before the fix: status still new, added and removed."""
        def seed(pg):
            h.seed_roster(pg, writeins={"brand-new-locum": {"name": "Brand New Locum", "firstPollId": "p1", "status": "new"}},
                          groups={"brand-new-locum": "1"}, added={"brand-new-locum": {"name": "Brand New Locum"}},
                          removed={"brand-new-locum": True})
        pg = self.console(seed)
        self.assertEqual(self.badge(pg), "Physicians")
        self.assertTrue(pg.is_hidden("#writeins-card"))

    def test_add_physician_and_paste_mark_the_writein_added(self):
        """F270: the Add form and the pasted list set the write-in's status too."""
        def seed(pg):
            h.seed_roster(pg, writeins={"zed-newdoc": {"name": "Zed Newdoc", "firstPollId": "p1", "status": "new"},
                                        "amy-other": {"name": "Amy Other", "firstPollId": "p1", "status": "new"}})
        pg = self.console(seed)
        self.assertEqual(self.db(pg, "return db.addPhysician('Zed Newdoc', '2')"), "added")
        pg.click("#paste-toggle")
        pg.fill("#paste-text", "Amy Other, Full")
        pg.click("#paste-preview")
        pg.wait_for_selector("#paste-apply")
        pg.click("#paste-apply")
        pg.wait_for_function("() => window.__store.get('config/roster').writeins['amy-other'].status === 'added'")
        wi = h.get(pg, "config/roster")["writeins"]
        self.assertEqual(wi["zed-newdoc"]["status"], "added")
        self.assertEqual(wi["zed-newdoc"]["name"], "Zed Newdoc")
        pg.wait_for_timeout(300)
        self.assertEqual(self.badge(pg), "Physicians")

    def test_removed_physician_who_writes_in_is_shown_for_restore(self):
        """F271: a physician taken off the list who votes by typing their name
        is recorded at close for review (again: removed), with Restore."""
        name = h.GROUP1[3]
        slug = h.slugify(name)

        def seed(pg):
            h.seed_roster(pg, removed={slug: True})
            seed_open(pg, ballots=[])
            self.writein_ballot(pg, "p1", slug, name)
        pg = self.console(seed)
        self.close_p1(pg)
        w = h.get(pg, "config/roster")["writeins"][slug]
        self.assertEqual(w["status"], "new")
        self.assertEqual(w["again"], "removed")
        self.assertEqual(self.badge(pg), "Physicians1, 1 write-in to review")
        card = pg.inner_text("#writeins-card")
        self.assertIn(f"Restore {name}", card)
        self.assertIn("Taken off the list, voted at 0 points", card)
        self.assertEqual(pg.locator("#writeins-card [data-wi-add]").count(), 0)
        pg.click(f'#writeins-card [data-wi-restore="{slug}"]')
        pg.wait_for_function("k => window.__store.get('config/roster').removed[k] === false", arg=slug)
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "config/roster")["writeins"][slug]["status"], "added")
        self.assertTrue(pg.is_hidden("#writeins-card"))

    def test_add_as_uses_the_reviewed_record(self):
        """F392: a write-in whose stored name does not give its key is shown
        with a warning and is never added; addWritein says mismatch and
        writes nothing."""
        name = h.GROUP1[4]
        slug = h.slugify(name)

        def seed(pg):
            h.seed_roster(pg, removed={slug: True},
                          writeins={"zz-temp": {"name": name, "firstPollId": "p1", "status": "new"}})
        pg = self.console(seed)
        card = pg.inner_text("#writeins-card")
        self.assertIn("The name on this ballot does not match its record. Not added: check Who voted.", card)
        self.assertEqual(pg.locator("#writeins-card [data-wi-add]").count(), 0)
        self.assertEqual(pg.locator("#writeins-card [data-wi-restore]").count(), 0)
        self.assertEqual(pg.locator('#writeins-card [data-wi-dismiss="zz-temp"]').count(), 1)
        self.assertEqual(self.db(pg, "return db.addWritein('zz-temp', arg, '1')", name), "mismatch")
        r = h.get(pg, "config/roster")
        self.assertTrue(r["removed"][slug])
        self.assertNotIn("zz-temp", r.get("added") or {})
        self.assertIn(f"{h.ELIGIBLE - 1} currently eligible", pg.inner_text("#roster-summary"))
        # The reviewed key and its own name: added under that key.
        self.assertEqual(self.db(pg, "return db.addWritein('zed-locum', 'Zed Locum', '2')"), "added")
        self.assertEqual(self.db(pg, "return db.addWritein('zed-locum', 'Zed Locum', '2')"), "exists")
        self.assertEqual(self.db(pg, "return db.addWritein(arg, 'x' + arg, '1')", slug), "mismatch")


class TestRespelledName(Base):
    """F383 (voting-23, G88): a name in js/roster.js is the person's key
    (slugify(name)), stored on their category, removal, ballots and phone. A
    spelling fix goes through SLUG_KEPT (new spelling to the old key), so the
    person keeps everything stored under the old key. Served here: a roster.js
    with a made-up Half vote name, spelled anew, kept on its old key."""
    OLD, NEW, KEY = "Ash Testperson", "Ash Testpersen", "ash-testperson"

    def setUp(self):
        super().setUp()
        src = (h.TOOL / "js" / "roster.js").read_text()
        self.assertTrue("export const SLUG_KEPT = {" in src, "js/roster.js has no SLUG_KEPT")
        src = src.replace("export const GROUP2 = [", 'export const GROUP2 = [\n  "%s",' % self.NEW, 1)
        src = src.replace("export const SLUG_KEPT = {", 'export const SLUG_KEPT = {\n  "%s": "%s",' % (self.NEW, self.KEY), 1)
        self.page.route("**/js/roster.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=src))

    def test_respelled_name_keeps_its_category_and_the_count(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_roster(pg, groups={self.KEY: "1"})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(200)
        self.assertIn(f"{h.ELIGIBLE + 1} currently eligible", pg.inner_text("#roster-summary"))
        h.tab(pg, "roster")
        pg.fill("#roster-filter", self.NEW)
        pg.wait_for_timeout(150)
        self.assertEqual(pg.locator("#roster-table tbody tr").count(), 1)
        self.assertEqual(pg.get_attribute(f'#roster-table button[data-setgrp="1"][data-slug="{self.KEY}"]', "aria-pressed"), "true")

    def test_a_phone_saved_under_the_old_spelling_votes_at_its_category(self):
        pg = self.page
        voter = {"name": self.OLD, "slug": self.KEY, "group": "2", "weight": 0.5, "isWriteIn": False}
        pg.add_init_script("localStorage.setItem('ed_voter', %s);" % json.dumps(json.dumps(voter)))
        h.open_voter(pg, self.base)
        h.seed_roster(pg, groups={self.KEY: "1"})
        h.seed_poll(pg)
        h.build_board(pg)
        pg.wait_for_function("() => document.querySelector('#app .votes button') && !document.querySelector('#app .votes button[disabled]')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("k => window.__store.get('polls/p1/votes/' + k)", arg=self.KEY)
        v = h.get(pg, f"polls/p1/votes/{self.KEY}")
        self.assertEqual((v["group"], v["weight"], v["isWriteIn"]), ("1", 1, False))

    def write_in(self, typed):
        pg = self.page
        h.open_voter(pg, self.base)
        h.seed_poll(pg)
        h.build_board(pg)
        pg.click("#writein-btn")
        pg.fill("#writein", typed)
        pg.click("#writein-confirm")
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_function("() => localStorage.getItem('ed_voter')")
        me = json.loads(pg.evaluate("localStorage.getItem('ed_voter')"))
        self.assertEqual((me["slug"], me["name"], me["isWriteIn"]), (self.KEY, self.NEW, False))

    def test_typing_the_new_spelling_picks_the_listed_person(self):
        self.write_in(self.NEW)

    def test_typing_the_old_spelling_picks_the_listed_person(self):
        self.write_in(self.OLD)


if __name__ == "__main__":
    unittest.main(verbosity=2)
