"""Log out on the voter page (voting-24; Alvin, 2026-12-17).

The ED standard: "Log out" in words, a plain button last at the top right of
the header at every width, on the name list and the ballot. It says
"Logging out..." while it works, waits for a vote still on its way, asks on the
page (focus on Stay) only when something would be lost, then the password
screen says "You are logged out." once. It ends the sign-in only: the name,
the lock after voting and the receipts stay on the phone, so a second name is
still only through Switch voter.
"""
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open

NAME = h.GROUP1[0]


def wait_gate(pg):
    pg.wait_for_function("() => window.__store !== undefined")
    pg.wait_for_selector("#edgate")


class VoterLogout(Base):
    def ballot(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        h.build_board(pg)
        h.pick_voter(pg, NAME)
        pg.wait_for_selector('button[data-c="favour"]')
        return pg

    def header_ok(self, pg, w):
        b = pg.locator("#logout")
        self.assertEqual(b.inner_text(), "Log out")
        self.assertEqual(b.get_attribute("type"), "button")
        self.assertIn("ed-btn-plain", b.get_attribute("class"))
        self.assertEqual(pg.evaluate("document.querySelector('#app .topbar').lastElementChild.id"), "logout")
        self.assertEqual(pg.get_by_role("button", name="Log out").count(), 1)
        box = pg.locator("#logout").bounding_box()
        self.assertLessEqual(box["x"] + box["width"], w, w)
        self.assertLessEqual(box["height"], 48, w)                  # one line
        self.assertLessEqual(pg.evaluate("document.documentElement.scrollWidth"), w, w)


class TestVoterLogoutButton(VoterLogout):
    def test_on_the_name_list_and_the_ballot_at_every_width(self):
        pg = self.page
        for w in (320, 390, 1280):
            pg.set_viewport_size({"width": w, "height": 800})
            if w == 320:
                h.open_voter(pg, self.base)
                pg.wait_for_selector("#search")
            self.header_ok(pg, w)
        seed_open(pg, ballots=[])
        h.build_board(pg)
        h.pick_voter(pg, NAME)
        pg.wait_for_selector('button[data-c="favour"]')
        for w in (320, 390, 1280):
            pg.set_viewport_size({"width": w, "height": 800})
            pg.wait_for_timeout(50)
            self.header_ok(pg, w)

    def test_not_on_the_password_screen(self):
        pg = self.page
        pg.goto(f"{self.base}/index.html")
        wait_gate(pg)
        self.assertEqual(pg.locator("#logout").count(), 0)
        self.assertEqual(pg.locator(".gate-note").count(), 0)    # a first visit is not "logged out"


class TestVoterLogoutFlow(VoterLogout):
    def test_log_out_goes_to_the_password_screen_and_keeps_the_name_and_lock(self):
        pg = self.ballot()
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        slug = h.slugify(NAME)
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)
        with pg.expect_navigation():
            pg.click("#logout")
        wait_gate(pg)
        self.assertIsNone(pg.evaluate("window.__auth.current()"))
        self.assertEqual(pg.inner_text(".gate-note"), "You are logged out.")
        # Only the sign-in ended: the phone still holds the name and its lock.
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)
        self.assertEqual(pg.evaluate("JSON.parse(localStorage.getItem('ed_voter')).slug"), slug)
        # Said once: a reload of the password screen does not say it again.
        pg.reload()
        wait_gate(pg)
        self.assertEqual(pg.locator(".gate-note").count(), 0)
        # Back in, the same name, still locked (Switch voter, not Not you?).
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("#switch-voter")
        self.assertIn(NAME, pg.inner_text(".voter-line"))

    def test_log_out_from_the_name_list(self):
        pg = self.voter()
        pg.wait_for_selector("#search")
        with pg.expect_navigation():
            pg.click("#logout")
        wait_gate(pg)
        self.assertEqual(pg.inner_text(".gate-note"), "You are logged out.")

    def test_waits_for_a_vote_on_its_way_then_asks_and_stay_keeps_you_in(self):
        pg = self.page
        pg.clock.install()
        pg.set_viewport_size({"width": 320, "height": 700})     # "Logging out…" still fits
        pg = self.ballot()
        slug = h.slugify(NAME)
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        pg.click("#logout")
        pg.wait_for_function("() => document.querySelector('#toast').textContent === 'Finishing your vote first...'")
        self.assertTrue(pg.is_disabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Logging out…")
        box = pg.locator("#logout").bounding_box()
        self.assertLessEqual(box["x"] + box["width"], 320)
        self.assertLessEqual(box["height"], 48)
        pg.clock.run_for(9000)
        pg.wait_for_selector("#logout-ask")
        text = pg.inner_text("#logout-ask-text")
        self.assertIn("Log out?", text)
        self.assertIn("Your vote has not reached the voting system yet.", text)
        self.assertEqual(pg.evaluate("document.activeElement.id"), "logout-no")
        self.assertEqual(pg.locator("#logout-ask button").all_inner_texts(), ["Log out anyway", "Stay"])
        pg.click("#logout-no")
        self.assertEqual(pg.locator("#logout-ask").count(), 0)
        self.assertTrue(pg.is_enabled("#logout"))
        self.assertEqual(pg.inner_text("#logout"), "Log out")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "logout")
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")

    def test_a_vote_that_lands_while_waiting_logs_out_without_asking(self):
        pg = self.ballot()
        slug = h.slugify(NAME)
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        pg.click("#logout")
        pg.wait_for_function("() => document.querySelector('#toast').textContent === 'Finishing your vote first...'")
        with pg.expect_navigation():
            pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        wait_gate(pg)
        self.assertEqual(pg.inner_text(".gate-note"), "You are logged out.")
        # The vote landed first: this phone kept its receipt (the stub's database
        # does not outlive the reload; the phone's own record does).
        self.assertIn("p1", pg.evaluate("Object.keys(JSON.parse(localStorage.getItem('ed_receipts') || '{}'))"))


class TestVoterLogoutWithAdmin(VoterLogout):
    def leader_voter(self):
        """The voting page in a browser signed in to the Admin console."""
        pg = self.page
        pg.goto(f"{self.base}/index.html")
        wait_gate(pg)
        pg.evaluate("() => window.__auth.force({ uid: '%s', isAnonymous: false, email: '%s' })"
                    % (h.LEADER_UID, h.LEADER_EMAIL))
        pg.wait_for_selector("#search")
        return pg

    def test_asks_first_and_the_typed_search_stays(self):
        pg = self.leader_voter()
        pg.fill("#search", "Kyl")
        pg.click("#logout")
        pg.wait_for_selector("#logout-ask")
        self.assertIn("also signed in to the Admin console", pg.inner_text("#logout-ask-text"))
        self.assertEqual(pg.evaluate("document.activeElement.id"), "logout-no")
        self.assertEqual(pg.input_value("#search"), "Kyl")
        pg.click("#logout-no")
        self.assertEqual(pg.locator("#logout-ask").count(), 0)
        self.assertEqual(pg.input_value("#search"), "Kyl")
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))

    def test_log_out_anyway(self):
        pg = self.leader_voter()
        pg.click("#logout")
        pg.wait_for_selector("#logout-ask")
        with pg.expect_navigation():
            pg.click("#logout-yes")
        wait_gate(pg)
        self.assertIsNone(pg.evaluate("window.__auth.current()"))
        self.assertEqual(pg.inner_text(".gate-note"), "You are logged out.")


if __name__ == "__main__":
    unittest.main()
