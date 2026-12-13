"""The Admin password can never be sent by the browser itself.

Before js/admin.js has taken over the sign-in form (slow network, or a mix of
old and new cached files after an update), the form's fields are disabled and
it posts nowhere, so the password never lands in the address bar, the history
or server logs. The voter page and the meeting screen build their password
forms in JavaScript, with the handler attached at once.
"""
import re
import unittest

import harness as h
from base import Base


class TestGateSafety(Base):
    allowed_errors = ("Failed to load resource", "net::ERR_FAILED")

    def test_console_form_is_disabled_until_its_code_runs(self):
        pg = self.page
        pg.route(re.compile(r"/js/admin\.js(\?|$)"), lambda r: r.abort())   # the code never arrives
        pg.goto(f"{self.base}/admin-9f4k2x7q.html")
        pg.wait_for_selector("#gate-form")
        self.assertTrue(pg.is_disabled("#pass"))
        self.assertTrue(pg.is_disabled("#enter"))
        self.assertEqual(pg.get_attribute("#gate-form", "method"), "post")
        pg.evaluate("document.querySelector('#pass').value = 'secret'; document.querySelector('#enter').click();")
        pg.wait_for_timeout(300)
        self.assertNotIn("password", pg.url)
        self.assertNotIn("secret", pg.url)

    def test_console_form_works_once_the_code_runs(self):
        pg = self.page
        h.load_admin(pg, self.base)
        pg.wait_for_function("() => !document.querySelector('#gate-fields').disabled")
        pg.fill("#pass", "a-password")
        pg.click("#enter")
        pg.wait_for_selector("#console:not(.hide)")
        self.assertNotIn("password", pg.url)
        self.assertEqual(pg.input_value("#gate-form input[autocomplete=username]"), "Leadership password")

    def test_both_password_screens_say_what_to_do_on_iphone(self):
        help_text = "Not working on iPhone? Clear the box, type the password by hand, then tap Save when your phone offers."
        pg = self.page
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_selector("#edpw")
        self.assertIn(help_text, pg.inner_text("#edgate"))
        self.assertEqual(pg.get_attribute("#edpw", "aria-describedby"), "edpw-help")
        h.load_admin(pg, self.base)
        self.assertIn(help_text, pg.inner_text("#gate-form"))
        self.assertEqual(pg.get_attribute("#pass", "aria-describedby"), "pass-help")

    def test_console_says_admin_never_leadership(self):
        # Step 11: the password, its sign-in and the console are called "Admin" in
        # every word people see (the account email and the stored values stay).
        pg = self.page
        h.load_admin(pg, self.base)
        gate = pg.inner_text("#gate")
        self.assertIn("Admin console", gate)
        self.assertIn("Enter the Admin password to manage motions and see results.", gate)
        self.assertEqual(pg.inner_text("label[for=pass]").strip(), "Admin password")
        self.assertNotIn("leadership", gate.lower())
        self.assertTrue(pg.title().endswith("· Admin"), pg.title())
        pg.fill("#pass", "a-password")
        pg.click("#enter")
        pg.wait_for_selector("#console:not(.hide)")
        self.assertEqual(pg.inner_text(".page-title"), "Admin console")
        self.assertTrue(pg.title().endswith("· Admin"), pg.title())
        self.assertNotIn("leadership", pg.inner_text("body").lower())

    def refused_sign_in(self, pg):
        """Type the ED password while the database refuses the board (rules that
        do not list this phone's account); the page signs out and reloads."""
        pg.wait_for_selector("#edpw")
        pg.evaluate("window.__store.fail('config/live', 'permission-denied', 'r')")
        pg.evaluate("window.__reloaded = 1")
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_function("() => window.__reloaded === undefined && !!document.querySelector('#edpw')")

    def test_refused_board_moves_the_phone_to_another_account(self):
        """A rules rollback that no longer lists this phone's ED account: the
        phone moves to ed@ (listed by every rules version) instead of signing in
        to the refused account again and again (voting-21)."""
        pg = self.page
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_selector("#edpw")
        pg.evaluate("localStorage.setItem('mv_ed_slot', '25')")
        self.refused_sign_in(pg)
        self.assertEqual(pg.evaluate("localStorage.getItem('mv_ed_slot')"), "0")
        gate = pg.inner_text("#app")
        self.assertIn("This phone's sign-in was not accepted. Enter the ED password again.", gate)
        self.assertNotIn("Please enter the ED password again.", gate)
        # refused again (on ed@ too): the database needs an update (the console says so too), tell the chair
        self.refused_sign_in(pg)
        self.assertIn("The voting database needs an update. Tell the chair, then enter the ED password again.", pg.inner_text("#app"))
        self.assertNotEqual(pg.evaluate("localStorage.getItem('mv_ed_slot')"), "0")
        # accepted: the count starts again
        pg.fill("#edpw", "test-ed-password")
        pg.click("#edgo")
        pg.wait_for_selector("#search")
        pg.wait_for_function("() => sessionStorage.getItem('mv_ed_refused') === null")

    def test_voter_password_form_is_built_by_its_code(self):
        html = (h.REPO / "index.html").read_text()
        self.assertNotIn("<form", html)
        self.assertNotIn('type="password"', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
