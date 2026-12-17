"""Log out in the Admin console (the ED tools' Log out standard, voting-15).

The control says "Log out" in words (it was a grey lock icon), sits last at the
top right of the header at every width, reads "Logging out..." while it works,
waits for a result being saved, asks first when a meeting is open (one sign-in
per browser, so the projector and any voting page in this browser go too), and
lands on the Admin password screen saying "You are logged out."
"""
import unittest

import harness as h
from base import Base
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import NOW, seed_open
from test_voter_board import seed_closed_saved

STATE = "(await import('./js/admin-state.js?v=' + window.__V)).S"
DB = "(await import('./js/db.js?v=' + window.__V))"
UNLOAD = "() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; }"


def wait_gate(pg):
    """The page reloaded to the Admin password screen."""
    pg.wait_for_function("() => window.__auth !== undefined")
    pg.wait_for_selector("#gate:not(.hide)")
    pg.wait_for_function("() => !document.querySelector('#boot-note')")


class TestLogoutButton(Console):
    def test_log_out_is_words_last_in_the_header(self):
        pg = self.console()
        self.assertEqual(pg.locator("#lock").count(), 0)
        b = pg.locator("#logout")
        self.assertEqual(b.inner_text(), "Log out")
        self.assertEqual(b.get_attribute("type"), "button")
        self.assertIn("ed-btn-plain", b.get_attribute("class"))
        self.assertNotIn("icon-btn", b.get_attribute("class"))
        self.assertIsNone(b.get_attribute("aria-label"))       # the words are its name
        self.assertIsNone(b.get_attribute("title"))
        self.assertEqual(b.locator("svg").count(), 0)
        self.assertEqual(pg.evaluate("document.querySelector('.top-actions').lastElementChild.id"), "logout")
        self.assertEqual(pg.get_by_role("button", name="Log out").count(), 1)

    def test_log_out_stays_on_screen_on_one_line_on_a_small_phone(self):
        pg = self.page
        for w in (320, 390, 430, 1280):
            pg.set_viewport_size({"width": w, "height": 800})
            if w == 320:
                self.console()
            pg.wait_for_timeout(50)
            box = pg.locator("#logout").bounding_box()
            self.assertLessEqual(box["x"] + box["width"], w, w)
            self.assertLessEqual(box["height"], 48, w)            # one line
            self.assertLessEqual(pg.evaluate("document.documentElement.scrollWidth"), w, w)
            self.assertTrue(pg.is_visible("#name-chip"), w)        # the chip shrinks, never goes

    def test_log_out_with_no_meeting_open_goes_straight_to_the_gate(self):
        pg = self.console()
        pg.click("#logout")
        wait_gate(pg)
        self.assertIsNone(pg.evaluate("window.__auth.current()"))
        self.assertTrue(pg.is_visible("#gate-note"))
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")
        self.assertTrue(pg.is_hidden("#gate-err"))
        self.assertTrue(pg.is_hidden("#console"))
        # Only once: a later reload of the gate does not say it again.
        pg.reload()
        wait_gate(pg)
        self.assertTrue(pg.is_hidden("#gate-note"))

    def test_a_first_visit_does_not_say_logged_out(self):
        pg = self.page
        h.load_admin(pg, self.base)
        self.assertTrue(pg.is_hidden("#gate-note"))

    def test_logging_out_waits_for_a_result_being_saved(self):
        self.page.set_viewport_size({"width": 320, "height": 700})    # the longer words still fit
        pg = self.console()
        pg.evaluate(f"async () => {{ {STATE}.busy = 1; }}")
        pg.click("#logout")
        pg.wait_for_function("() => document.querySelector('#toast').textContent === 'Finishing changes first...'")
        self.assertTrue(pg.is_disabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Logging out…")
        box = pg.locator("#logout").bounding_box()
        self.assertLessEqual(box["x"] + box["width"], 320)
        self.assertLessEqual(box["height"], 48)
        self.assertGreaterEqual(pg.locator("#name-chip").bounding_box()["width"], 40)
        pg.wait_for_timeout(500)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))     # still waiting
        with pg.expect_navigation():
            pg.evaluate(f"async () => {{ {STATE}.busy = 0; }}")
        wait_gate(pg)
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")


class TestLogoutWithAMeetingOpen(Console):
    def open_console(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000)))
        h.by_hand(pg)                    # these tests answer the sheet themselves
        return pg

    def test_asks_first_and_stay_keeps_you_logged_in(self):
        pg = self.open_console()
        pg.click("#logout")
        pg.wait_for_selector("#sheet:not(.hide)")
        self.assertEqual(pg.inner_text("#sheet-title"), "Log out?")
        self.assertEqual(pg.inner_text("#sheet-status"), "A meeting is open. Logging out also logs out the projector "
                                                          "screen and any voting page open in this browser.")
        self.assertEqual(pg.eval_on_selector_all("#sheet-actions button", "els => els.map(e => e.textContent)"),
                         ["Log out anyway", "Stay"])
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        self.assertTrue(pg.is_disabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Logging out…")
        h.answer(pg, "Stay")
        self.assertTrue(pg.is_hidden("#sheet"))
        self.assertTrue(pg.is_enabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Log out")
        pg.wait_for_timeout(300)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))
        self.assertTrue(pg.is_visible("#console"))

    def test_log_out_anyway_logs_out(self):
        pg = self.open_console()
        pg.click("#logout")
        pg.wait_for_selector("#sheet:not(.hide)")
        h.answer(pg, "Log out anyway")
        wait_gate(pg)
        self.assertIsNone(pg.evaluate("window.__auth.current()"))
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")
        self.assertTrue(pg.is_hidden("#console"))

    def test_a_planned_meeting_does_not_ask(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="planned"))
        pg.click("#logout")
        wait_gate(pg)
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")


class TestLogoutSafetyChecks(Console):
    """Log out (and closing the tab) never throws away what is not saved yet
    without saying so (voting-23, G56): changes still queued with no
    connection, a result not saved, a vote left open after End meeting, a
    permanent delete half done, and typing not saved. The wait is bounded, so
    Log out always either logs out or offers Stay."""

    def wait_lines(self, pg):
        pg.wait_for_selector("#sheet:not(.hide) #sheet-actions:not([data-wait])")
        return pg.inner_text("#sheet-title"), pg.inner_text("#sheet-status")

    def test_log_out_with_a_change_still_queued_offline_asks(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000)))
        h.by_hand(pg)
        pg.evaluate(f"async () => {{ {STATE}.logoutWait = 500; }}")
        pg.evaluate("window.__store.offline(true)")
        # A meeting change made with no connection: shown here, queued for the server.
        pg.evaluate(f"async () => {{ {DB}.updateMeeting('m1', {{ notes: 'Minutes to follow.' }}); }}")
        pg.wait_for_timeout(100)
        self.assertTrue(pg.evaluate(UNLOAD))                    # closing the tab asks too
        pg.click("#logout")
        title, text = self.wait_lines(pg)
        self.assertEqual(title, "Not saved yet: no connection")
        self.assertEqual(text, "Some changes have not reached the database. Logging out now loses them.")
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Stay")
        pg.wait_for_timeout(300)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))
        self.assertTrue(pg.is_enabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Log out")
        # The connection comes back: the change lands, and Log out goes through.
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_function("() => window.__store.get('meetings/m1').notes === 'Minutes to follow.'")
        pg.wait_for_timeout(100)
        self.assertFalse(pg.evaluate(UNLOAD))
        pg.click("#logout")
        wait_gate(pg)
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")

    def test_log_out_does_not_hang_on_work_that_never_finishes(self):
        pg = self.console()
        h.by_hand(pg)
        pg.evaluate(f"async () => {{ const S = {STATE}; S.logoutWait = 500; S.busy = 1; }}")
        pg.click("#logout")
        pg.wait_for_function("() => document.querySelector('#toast').textContent === 'Finishing changes first...'")
        pg.wait_for_selector("#sheet:not(.hide)", timeout=2000)
        self.assertEqual(pg.inner_text("#sheet-title"), "Not saved yet: no connection")
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Log out anyway")
        wait_gate(pg)
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")
        self.assertIsNone(pg.evaluate("window.__auth.current()"))

    def test_log_out_with_an_unsaved_result_asks(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000))
            # Closed by this release (closedAt), its result not saved yet.
            seed_motion(pg, "p1", "Approve the summer schedule.", status="closed", number="1", voteCount=0,
                        openedAt=h.ts(NOW - 90000), closedAt=h.ts(NOW - 30000))
        pg = self.console(seed)
        h.by_hand(pg)
        self.assertTrue(pg.evaluate(UNLOAD))
        pg.click("#logout")
        title, text = self.wait_lines(pg)
        self.assertEqual(title, "Log out?")
        self.assertEqual(text, "The result of motion 1 is not saved yet. It saves only while an Admin console is open.")
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Stay")
        pg.wait_for_timeout(300)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))

    def test_log_out_with_a_vote_open_after_end_meeting_asks(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000))
            seed_open(pg, text="Approve the summer schedule.", meetingId="m1", number="1")
        pg = self.console(seed)
        h.by_hand(pg)
        pg.click("#logout")
        title, text = self.wait_lines(pg)
        self.assertEqual(title, "Log out?")
        self.assertEqual(text, 'A vote is still open: motion 1, "Approve the summer schedule." It stays open on phones '
                               "until it is closed. Logging out also logs out the projector screen and any voting "
                               "page open in this browser.")
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Stay")
        pg.wait_for_timeout(300)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))
        self.assertTrue(pg.is_visible("#console"))
        # An open vote alone is no reason to stop a reload: it stays open either way.
        self.assertFalse(pg.evaluate(UNLOAD))

    def test_log_out_waits_for_a_permanent_delete(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000), deleted=True)
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=2)
            seed_closed_saved(pg, "c2", NOW - 50000, meetingId="m1", ballots=2, order=1)
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.evaluate("window.confirm = () => true")
        # What the store holds the moment the sign-in ends (kept across the reload).
        pg.evaluate(f"""async () => {{ {DB}.watchAuth((u) => {{ if (!u) sessionStorage.setItem('t_left',
            JSON.stringify(Object.keys(window.__store.dump()).filter((k) => /^(polls|meetings)[/]/.test(k)))); }}); }}""")
        pg.evaluate("window.__store.stall('polls/c2/votes')")    # the delete stops halfway
        pg.click("#meeting-trash [data-m-purge]")
        pg.wait_for_function("() => window.__store.get('polls/c2') === null")
        self.assertIsNotNone(h.get(pg, "meetings/m1"))
        self.assertTrue(pg.evaluate(UNLOAD))
        pg.click("#logout")
        pg.wait_for_function("() => document.querySelector('#toast').textContent === 'Finishing changes first...'")
        pg.wait_for_timeout(600)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))      # still waiting
        with pg.expect_navigation():
            pg.evaluate("window.__store.release('polls/c2/votes')")
        wait_gate(pg)
        self.assertEqual(pg.evaluate("JSON.parse(sessionStorage.getItem('t_left'))"), [])

    def test_log_out_with_a_reason_typed_asks(self):
        # A motion with no meeting: one whose meeting has ended has no Re-open (voting-23, F438).
        def seed(pg):
            seed_closed_saved(pg, "c1", NOW - 60000)
        pg = self.console(seed)
        h.tab(pg, "motions")
        h.motion_act(pg, "reopen", "c1")
        pg.wait_for_selector("#reopen-form")
        self.assertFalse(pg.evaluate(UNLOAD))                   # an empty form is nothing lost
        pg.fill("#reopen-reason", "Closed early by mistake.")
        self.assertTrue(pg.evaluate(UNLOAD))
        h.by_hand(pg)
        pg.click("#logout")
        title, text = self.wait_lines(pg)
        self.assertEqual((title, text), ("Log out?", "Details you typed are not saved yet."))
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Stay")
        self.assertEqual(pg.input_value("#reopen-reason"), "Closed early by mistake.")

    def with_a_draft(self, pg):
        seed_meeting(pg)
        seed_motion(pg, "d1", "A draft on the agenda")      # so the Add form starts folded

    def test_log_out_with_new_motion_wording_typed_asks(self):
        pg = self.console(self.with_a_draft)
        h.tab(pg, "motions")
        pg.click("#add-motion-toggle")
        pg.fill("#new-motion", "Motion to approve the new parking rules.")
        h.by_hand(pg)
        pg.click("#logout")
        title, text = self.wait_lines(pg)
        self.assertEqual((title, text), ("Log out?", "Details you typed are not saved yet."))
        h.answer(pg, "Log out anyway")
        wait_gate(pg)

    def test_untouched_forms_do_not_ask(self):
        pg = self.console(self.with_a_draft)
        h.tab(pg, "motions")
        pg.click("#add-motion-toggle")                          # the Add form open, nothing typed
        for t in ("roster", "meeting", "results"):
            h.tab(pg, t)
        self.assertFalse(pg.evaluate(UNLOAD))
        pg.click("#logout")
        wait_gate(pg)


if __name__ == "__main__":
    unittest.main()
