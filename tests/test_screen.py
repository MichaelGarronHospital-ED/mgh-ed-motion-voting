"""The meeting screen for the projector (voting upgrade step 5, V5).

It only displays: turnout and quorum while voting is open (the for and
against split hidden unless leadership turns it on), the saved result after,
the QR code, and a timer that never closes the vote. It never signs in over
an existing sign-in.
"""
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, NOW
from test_voter_board import seed_closed_saved, build_board, STALL_BOARD_FROM_START


class Screen(Base):
    allowed_errors = ("permission-denied", "unavailable")

    def screen(self, signed_in_as=h.ED_EMAIL, clock=False):
        pg = self.page
        if clock:
            pg.clock.install()
        if signed_in_as:
            pg.add_init_script(h.auth_init(signed_in_as))
        h.open_screen(pg, self.base)
        return pg

    def test_screen_reuses_a_leadership_session_and_never_signs_in(self):
        pg = self.screen(h.LEADER_EMAIL)
        pg.wait_for_selector(".screen-head")
        self.assertIsNone(pg.query_selector("#edpw"))
        self.assertEqual(pg.evaluate("window.__auth.current().email"), h.LEADER_EMAIL)
        self.assertIsNone(pg.evaluate("window.__lastPassword || null"))

    def test_screen_asks_for_the_ed_password_when_signed_out(self):
        pg = self.screen(None)
        pg.wait_for_selector("#edpw")
        self.assertIn("Enter the ED password to show the meeting screen.", pg.inner_text("#screen"))
        self.assertNotIn("Leadership", pg.inner_text("#screen"))
        self.assertNotIn("Admin", pg.inner_text("#screen"))
        pg.fill("#edpw", "the-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector(".screen-head")
        self.assertEqual(pg.evaluate("window.__auth.current().email"), h.ED_EMAIL)

    def test_screen_waiting_shows_the_qr_code(self):
        pg = self.screen()
        h.seed(pg, "config/live", {"v": 2, "meeting": {"id": "m1", "title": "ED department meeting", "date": "2026-11-20", "status": "open", "checkIn": True},
                                    "open": None, "results": {}, "lastClosedId": None})
        pg.wait_for_selector(".screen-qr")
        text = pg.inner_text("#screen")
        self.assertIn("Scan to vote. You need the ED password.", text)
        self.assertIn("ED department meeting, Fri, Nov 20", text)

    def test_screen_waits_after_the_newest_result_is_trashed(self):
        """Never the motion before it, as if it were the latest (voting-22)."""
        pg = self.screen()
        seed_closed_saved(pg, "c1", NOW - 120000, text="First motion", order=0)
        seed_closed_saved(pg, "c2", NOW - 60000, text="Second motion", order=1, deleted=True)
        build_board(pg)
        pg.wait_for_selector(".screen-qr")
        text = pg.inner_text("#screen")
        self.assertIn("Scan to vote", text)
        self.assertNotIn("First motion", text)
        self.assertNotIn("Passed", text)

    def test_screen_hides_the_split_by_default(self):
        pg = self.screen()
        seed_open(pg, ballots=h.GROUP1[:10])
        build_board(pg)
        pg.wait_for_selector(".screen-count")
        text = pg.inner_text("#screen")
        self.assertNotIn("In favour", text)
        self.assertNotIn("pts", text)
        h.seed(pg, "config/screen", {"showQr": True, "showTally": True, "timer": None})
        pg.wait_for_selector(".screen-tally")
        self.assertIn("10 pts", pg.inner_text("#screen"))

    def test_reload_mid_vote_waits_for_ballots(self):
        """A projector (re)opened mid-vote says 'Counting votes...' until the
        ballots arrive: never '0 of 48 eligible voters have voted', and no
        for and against bars, even with the live count ticked."""
        pg = self.screen()
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        h.seed(pg, "config/screen", {"showQr": True, "showTally": True, "timer": None})
        seed_open(pg, ballots=h.GROUP1[:10])
        build_board(pg)
        pg.wait_for_selector(".screen-motion")
        pg.wait_for_timeout(300)
        text = pg.inner_text("#screen")
        self.assertIn("Counting votes...", text)
        self.assertNotIn("0 of", text)
        self.assertNotIn("eligible voters have voted", text)
        self.assertEqual(pg.locator(".screen-count").count(), 0)
        self.assertEqual(pg.locator(".screen-tally").count(), 0)
        self.assertEqual(pg.locator(".screen-quorum").count(), 0)
        pg.evaluate("window.__store.release('polls/p1/votes')")
        pg.wait_for_selector(".screen-tally")
        text = pg.inner_text("#screen")
        self.assertIn(f"of {h.ELIGIBLE} eligible voters have voted", text)
        self.assertIn("10 pts", text)
        self.assertNotIn("Counting votes...", text)

    def test_no_count_before_the_roster(self):
        """F40: the ballots can arrive before the list of who votes. Until the
        list has arrived from the server the projector counts nothing (the
        built-in list would give a wrong turnout and quorum)."""
        pg = self.page
        # The list is held back from the moment the page's database starts.
        pg.add_init_script("""Object.defineProperty(window, '__store', { configurable: true,
            get() { return this.__s; }, set(v) { this.__s = v; v.stall('config/roster'); } });""")
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_screen(pg, self.base)
        h.seed(pg, "config/screen", {"showQr": True, "showTally": True, "timer": None})
        h.seed_roster(pg, groups={h.slugify(n): "courtesy" for n in h.GROUP1[:12]})   # 12 people moved to No vote
        seed_open(pg, ballots=h.GROUP1[12:24])
        build_board(pg)
        pg.wait_for_selector(".screen-motion")
        pg.wait_for_timeout(300)
        text = pg.inner_text("#screen")
        self.assertIn("Counting votes...", text)
        self.assertNotIn("eligible voters have voted", text)
        self.assertNotIn("Quorum", text)
        self.assertEqual(pg.locator(".screen-tally").count(), 0)
        pg.evaluate("window.__store.release('config/roster')")
        pg.wait_for_selector(".screen-count")
        eligible = h.ELIGIBLE - 12
        text = pg.inner_text("#screen")
        self.assertIn(f"of {eligible} eligible voters have voted", text)
        self.assertIn(f"Quorum: {eligible // 2 + eligible % 2} ballots needed (Abstain counts).", text)

    def test_screen_shows_turnout_and_quorum_progress(self):
        pg = self.screen()
        seed_open(pg, ballots=h.GROUP1[:17] + h.COURTESY[:3])
        build_board(pg)
        pg.wait_for_selector(".screen-count")
        text = pg.inner_text("#screen")
        self.assertIn("17", text)
        self.assertIn(f"of {h.ELIGIBLE} eligible voters have voted", text)
        self.assertIn(f"Quorum: {h.QUORUM} ballots needed (Abstain counts).", text)
        self.assertIn(f"{h.QUORUM - 17} more needed", text)

    def test_screen_shows_the_saved_result_after_close(self):
        pg = self.screen()
        seed_closed_saved(pg, "c1", NOW - 60000, text="Approve the schedule")
        build_board(pg)
        pg.wait_for_selector(".screen-verdict")
        text = pg.inner_text("#screen")
        self.assertIn("Passed", text)
        # One quorum phrase (voting-23, G55): never "30 of 24", which reads as
        # more voters than could vote.
        self.assertIn("Quorum met: 30 voted, 24 needed.", text)
        self.assertNotIn("30 of 24", text)
        self.assertIn("Closed at", text)

    def test_screen_never_shows_a_verdict_before_the_result(self):
        # The screen's own late count needs the Admin sign-in (closed ballots are Admin only).
        pg = self.screen(h.LEADER_EMAIL, clock=True)
        h.seed_ballots(pg, "c1", h.GROUP1[:30])
        pg.evaluate("window.__store.stall('polls/c1')")
        seed_closed_saved(pg, "c1", NOW - 5000, ballots=0)
        live = None
        build_board(pg)
        live = h.get(pg, "config/live")
        live["results"]["c1"]["result"] = None
        h.seed(pg, "config/live", live)
        pg.wait_for_selector("text=Counting votes...")
        pg.clock.run_for(31000)
        pg.wait_for_timeout(200)
        self.assertEqual(h.outcomes(pg.inner_text("#screen")), [])
        self.assertIn("Counting votes...", pg.inner_text("#screen"))
        pg.evaluate("window.__store.release('polls/c1')")
        pg.wait_for_selector("text=Count from the ballots")
        self.assertEqual(h.outcomes(pg.inner_text("#screen")), ["Passed"])

    def test_screen_timer_counts_down_and_says_time_is_up(self):
        pg = self.screen(clock=True)
        seed_open(pg, ballots=h.GROUP1[:3])
        build_board(pg)
        pg.wait_for_selector(".screen-count")
        h.seed(pg, "config/screen", {"showQr": True, "showTally": False,
                                      "timer": {"pollId": "p1", "startedAt": h.ts(NOW - 999999), "seconds": 120}})
        pg.wait_for_selector(".screen-timer")
        self.assertIn("2:00 left", pg.inner_text(".screen-timer"))     # from when this screen got it
        pg.clock.run_for(36000)
        self.assertRegex(pg.inner_text(".screen-timer"), r"1:2[345] left")
        pg.clock.run_for(60000)
        self.assertIn("soon", pg.get_attribute(".screen-timer", "class"))
        pg.clock.run_for(30000)
        self.assertIn("Time is up. Leadership will close the vote.", pg.inner_text("#screen"))
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")       # it never closes the vote

    def test_a_logged_out_screen_keeps_what_is_typed_while_a_timer_runs(self):
        # Review 2026-12-12: the timer redraw emptied the password box every second.
        pg = self.screen(clock=True)
        seed_open(pg, ballots=h.GROUP1[:3])
        build_board(pg)
        pg.wait_for_selector(".screen-count")
        h.seed(pg, "config/screen", {"showQr": True, "showTally": False,
                                      "timer": {"pollId": "p1", "startedAt": h.ts(NOW), "seconds": 120}})
        pg.wait_for_selector(".screen-timer")
        pg.evaluate("window.__auth.force(null)")
        pg.wait_for_selector("#edpw")
        pg.fill("#edpw", "half-typed")
        pg.evaluate("document.getElementById('edgate').dataset.mark = '1'")
        pg.clock.run_for(5000)
        self.assertEqual(pg.input_value("#edpw"), "half-typed")
        self.assertEqual(pg.get_attribute("#edgate", "data-mark"), "1")

    def test_projector_offline_marks_out_of_date(self):
        pg = self.screen()
        seed_closed_saved(pg, "c1", NOW - 60000)
        build_board(pg)
        pg.wait_for_selector(".screen-verdict")
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_selector("text=No connection. May be out of date.")
        self.assertIn("Passed", pg.inner_text("#screen"))

    def test_projector_board_late_while_online_says_still_connecting(self):
        """voting-23, G82 (F448): before the first board, an online projector says
        it is still connecting; offline, "No connection"."""
        pg = self.page
        pg.add_init_script(STALL_BOARD_FROM_START)
        pg = self.screen(clock=True)
        pg.wait_for_selector("text=Connecting...")
        pg.clock.run_for(16000)
        pg.wait_for_selector("text=Still connecting... Voting will start when it connects. If this stays, switch to mobile data.")
        self.assertNotIn("No connection", pg.inner_text("#screen"))
        pg.context.set_offline(True)
        pg.wait_for_selector("text=No connection. May be out of date.")
        pg.context.set_offline(False)
        pg.wait_for_selector("text=Still connecting...")
        pg.evaluate("window.__store.release('config/live')")
        pg.wait_for_selector(".screen-head")
        self.assertNotIn("onnect", pg.inner_text("#screen"))

    def test_screen_logged_out_by_the_rules_says_so(self):
        pg = self.screen()
        pg.evaluate("window.__store.fail('config/live', 'permission-denied', 'r')")
        pg.wait_for_selector("text=This screen is logged out. Ask ED leadership, or enter the ED password.")

    def test_projector_database_silent_but_site_up_mentions_limit(self):
        pg = self.screen(clock=True)
        seed_closed_saved(pg, "c1", NOW - 60000)
        build_board(pg)
        pg.wait_for_selector(".screen-verdict")
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_selector("text=No connection. May be out of date.")
        pg.clock.run_for(61000)
        pg.wait_for_selector("text=The internet works but the voting database is not answering.")
        self.assertNotIn("No connection", pg.inner_text("#screen"))

    def test_refused_screen_moves_to_another_account(self):
        """Rules that do not list this screen's ED account: it moves to ed@ before
        asking again, so the password does not lead back to the refused account."""
        pg = self.screen(None)
        pg.wait_for_selector("#edpw")
        pg.evaluate("localStorage.setItem('mv_ed_slot', '25')")
        pg.evaluate("window.__store.fail('config/live', 'permission-denied', 'r')")
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("text=This screen is logged out. Ask ED leadership, or enter the ED password.")
        self.assertEqual(pg.evaluate("localStorage.getItem('mv_ed_slot')"), "0")
        # the password again: it reloads, and is refused again (on ed@ too)
        pg.evaluate("window.__reloaded = 1")
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_function("() => window.__reloaded === undefined && !!document.querySelector('#edpw')")
        pg.evaluate("window.__store.fail('config/live', 'permission-denied', 'r')")
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("text=The voting database needs an update. Tell the chair, then enter the ED password again.")
        self.assertNotEqual(pg.evaluate("localStorage.getItem('mv_ed_slot')"), "0")

    def test_ed_screen_waits_for_the_saved_result_without_reading_ballots(self):
        """Closed ballots are Admin only (voting-14): signed in with the ED password,
        a late result is never counted from the ballots; the screen waits."""
        pg = self.screen(clock=True)
        h.seed_ballots(pg, "c1", h.GROUP1[:30])
        seed_closed_saved(pg, "c1", NOW - 5000, ballots=0)
        build_board(pg)
        live = h.get(pg, "config/live")
        live["results"]["c1"]["result"] = None
        h.seed(pg, "config/live", live)
        pg.wait_for_selector("text=Counting votes...")
        pg.clock.run_for(61000)
        pg.wait_for_timeout(200)
        self.assertEqual(h.outcomes(pg.inner_text("#screen")), [])
        self.assertIn("Counting votes...", pg.inner_text("#screen"))
        self.assertIn("The result will appear when leadership's laptop saves it.", pg.inner_text("#screen"))
        self.assertEqual(h.reads(pg, "polls/c1/votes"), 0)

    def test_refused_ballots_do_not_sign_the_screen_out(self):
        """The open motion's ballots are refused once it closes, which can reach the
        screen before the board does. That is not a sign-out."""
        pg = self.screen()
        seed_open(pg, ballots=h.GROUP1[:3])
        build_board(pg)
        pg.wait_for_selector(".screen-count")
        pg.evaluate("window.__store.fail('polls/p1/votes', 'permission-denied', 'r')")
        pg.wait_for_timeout(500)
        self.assertNotIn("logged out", pg.inner_text("#screen"))
        self.assertNotIn("signed out", pg.inner_text("#screen"))
        self.assertIsNone(pg.query_selector("#edpw"))
        self.assertIsNotNone(pg.query_selector(".screen-head"))


    def test_two_thirds_line_follows_the_rule_the_motion_opened_with(self):
        """F273 (voting-23, G25): an old motion with no pass rule of its own,
        opened under a two-thirds default by an older console: the board says
        "majority", the rule copy says two-thirds, and the projector says
        what it is counted by."""
        pg = self.screen()
        seed_open(pg, ballots=h.GROUP1[:3],
                  rule={"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50,
                        "threshold": "twoThirds", "tieRule": "tie"})
        build_board(pg)
        pg.wait_for_selector(".screen-motion")
        self.assertIn("Needs two-thirds of the points for and against to pass.", pg.inner_text("#screen"))


class TestConsoleControls(Base):
    def test_console_projector_controls_write_config_screen(self):
        pg = self.admin()
        seed_open(pg, ballots=[])
        pg.wait_for_timeout(300)
        pg.uncheck("#screen-qr")
        pg.wait_for_function("() => (window.__store.get('config/screen') || {}).showQr === false")
        pg.check("#screen-tally")
        pg.wait_for_function("() => (window.__store.get('config/screen') || {}).showTally === true")
        pg.click('[data-timer="120"]')
        pg.wait_for_function("() => ((window.__store.get('config/screen') || {}).timer || {}).seconds === 120")
        t = h.get(pg, "config/screen")["timer"]
        self.assertEqual(t["pollId"], "p1")
        self.assertIsNotNone(t["startedAt"])
        pg.click('[data-timer="0"]')
        pg.wait_for_function("() => window.__store.get('config/screen').timer === null")
        self.assertEqual(pg.get_attribute("#open-screen", "href"), "screen.html")

    def test_hide_the_live_count_on_this_screen(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        seed_open(pg, ballots=h.GROUP1[:5])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#hide-live")                                       # the eye on the result card
        self.assertEqual(pg.get_attribute("#hide-live", "aria-pressed"), "true")
        body = pg.inner_text("#results-body")
        self.assertNotIn("pts", body)
        self.assertIn("The live count is hidden on this screen.", body)
        self.assertEqual(pg.evaluate("localStorage.getItem('mv_hide_live')"), "1")
        pg.click("#r-close")
        pg.wait_for_function("() => (window.__store.get('polls/p1') || {}).result")
        pg.wait_for_timeout(200)
        self.assertIn("5 pts", pg.inner_text("#results-body"))         # closed: shown again


if __name__ == "__main__":
    unittest.main(verbosity=2)
