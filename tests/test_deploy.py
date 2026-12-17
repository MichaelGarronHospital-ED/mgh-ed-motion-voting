"""What helps during and after an update: the "Starting..." line until the
code runs, the "newer version" banner, and the console listening only to what
this step's rules let it read (checked from the real page)."""
import re
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open


class TestAfterAnUpdate(Base):
    def test_pages_say_starting_until_the_code_runs(self):
        html = (h.REPO / "index.html").read_text()
        # The reload advice comes from js/boot.js since voting-23 (tests/test_boot.py).
        self.assertIn('<p class="boot-note">Starting...</p>', html)
        self.assertIn('<p id="boot-note" class="boot-note">Starting...</p>', (h.REPO / "admin-9f4k2x7q.html").read_text())
        pg = self.voter()
        self.assertNotIn("Starting...", pg.inner_text("#app"))
        h.load_admin(pg, self.base)
        self.assertIsNone(pg.query_selector("#boot-note"))

    def test_console_says_a_newer_version_is_available(self):
        pg = self.admin()
        pg.evaluate("window.dispatchEvent(new Event('focus'))")
        pg.wait_for_timeout(300)
        self.assertNotIn("newer version", pg.inner_text("#banners"))   # same version: nothing
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        pg.evaluate("window.dispatchEvent(new Event('focus'))")
        pg.wait_for_selector("text=A newer version is available.")
        self.assertEqual(pg.evaluate("window.__store.reads()") >= 0, True)

    def test_version_banner_for_another_version(self):
        """A higher number: at once. A lower one (a rollback): only once the page
        has been open more than 10 minutes, so a page loaded just after a deploy
        never says it from a briefly stale copy of version.txt. The same number
        or nonsense: nothing."""
        for body, shown, later in (("voting-99\n", True, True), ("voting-0\n", False, True), ("garbage", False, False),
                                   ("voting-1x", False, False), (h.version() + "\n", False, False)):
            pg = self.browser.new_page()
            errs = []
            h.wire(pg, errs)
            pg.clock.install()
            pg.route("**/version.txt", (lambda b: lambda route: route.fulfill(status=200, body=b))(body))
            h.open_admin(pg, self.base)              # checked at load too
            pg.wait_for_timeout(400)
            self.assertEqual("newer version" in pg.inner_text("#banners"), shown, body)
            if shown:
                self.assertIn("If this keeps showing, wait 10 minutes and reload.", pg.inner_text("#banners"))
            pg.clock.fast_forward("09:00")
            pg.evaluate("window.dispatchEvent(new Event('focus'))")
            pg.wait_for_timeout(300)
            self.assertEqual("newer version" in pg.inner_text("#banners"), shown, body + " at 9 minutes")
            pg.clock.fast_forward("01:30")
            pg.evaluate("window.dispatchEvent(new Event('focus'))")
            pg.wait_for_timeout(300)
            self.assertEqual("newer version" in pg.inner_text("#banners"), later, body + " after 10 minutes")
            self.assertEqual([e for e in errs if "permission-denied" not in e], [])
            pg.close()

    def test_voter_page_says_a_newer_version_is_available(self):
        pg = self.page
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        h.open_voter(pg, self.base)
        pg.wait_for_selector("text=A newer version is available.")
        self.assertTrue(pg.is_visible("#app [data-reload]"))
        pg.evaluate("window.__stay = 1")
        pg.wait_for_timeout(500)
        self.assertEqual(pg.evaluate("window.__stay"), 1)    # never reloads by itself at load

    def back_to_the_page(self, pg):
        """The phone comes back to the tab (unlocked, or back from another app)."""
        pg.evaluate("""() => {
            Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
            document.dispatchEvent(new Event('visibilitychange'));
            Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
            document.dispatchEvent(new Event('visibilitychange'));
        }""")

    def test_voter_page_reloads_by_itself_when_nothing_is_open(self):
        """Back on the tab with a newer version out: no motion open, nothing being
        sent, so it reloads. Once per 10 minutes, so a briefly stale copy of the
        site never makes it reload over and over."""
        pg = self.page
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        h.open_voter(pg, self.base)
        pg.wait_for_selector("text=A newer version is available.")
        pg.evaluate("window.__stay = 1")
        with pg.expect_navigation():
            self.back_to_the_page(pg)
        pg.wait_for_selector("#edpw, #search")
        if pg.query_selector("#edpw"):    # the stub's sign-in does not outlast a reload
            pg.fill("#edpw", "test-ed-password")
            pg.click("#edgo")
        pg.wait_for_selector("text=A newer version is available.")
        pg.evaluate("window.__stay = 1")
        self.back_to_the_page(pg)
        pg.wait_for_timeout(500)
        self.assertEqual(pg.evaluate("window.__stay"), 1)    # not again so soon

    def test_voter_page_never_reloads_by_itself_while_a_motion_is_open(self):
        pg = self.page
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        h.open_voter(pg, self.base)
        h.seed_poll(pg)
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.wait_for_selector("text=A newer version is available.")
        pg.evaluate("window.__stay = 1")
        self.back_to_the_page(pg)
        pg.wait_for_timeout(500)
        self.assertEqual(pg.evaluate("window.__stay"), 1)
        self.assertTrue(pg.is_visible('button[data-c="favour"]'))

    def test_page_version_mismatch_says_reload(self):
        """A cached page of another release running this release's code (Pages
        ignores ?v=) says so, and the page still works."""
        for page, ready in (("index.html", "#edpw"), ("screen.html", "#edpw"), ("admin-9f4k2x7q.html", "#pass")):
            for meta in ('<meta name="mv-version" content="voting-1" />', ""):
                pg = self.browser.new_page()
                errs = []
                h.wire(pg, errs)
                html = re.sub(r'<meta name="mv-version" content="[^"]*" />', meta, (h.REPO / page).read_text())
                pg.route(f"**/{page}", (lambda b: lambda r: r.fulfill(status=200, content_type="text/html", body=b))(html))
                pg.goto(f"{self.base}/{page}")
                pg.wait_for_selector(ready)
                pg.wait_for_selector("text=This page is a mix of two versions.")
                self.assertTrue(pg.is_visible(".mix-note button"), page)
                self.assertEqual(errs, [], page)
                pg.close()
        pg = self.page
        for page, ready in (("index.html", "#edpw"), ("screen.html", "#edpw"), ("admin-9f4k2x7q.html", "#pass")):
            pg.goto(f"{self.base}/{page}")
            pg.wait_for_selector(ready)
            pg.wait_for_timeout(200)
            self.assertNotIn("mix of two versions", pg.inner_text("body"), page)

    def test_new_code_on_an_old_cached_page_does_not_fail(self):
        """A page from before this version (no "Starting..." line) with the new code."""
        old = (h.REPO / "admin-9f4k2x7q.html").read_text().replace(
            '<p id="boot-note" class="boot-note">Starting...</p>', "")
        self.page.route("**/admin-9f4k2x7q.html", lambda r: r.fulfill(status=200, content_type="text/html", body=old))
        h.open_admin(self.page, self.base)
        self.page.wait_for_selector("#console:not(.hide)")

    def test_version_file_matches_the_code(self):
        txt = (h.REPO / "version.txt").read_text().strip()
        js = (h.REPO / "js" / "version.js").read_text()
        self.assertIn(f'VERSION = "{txt}"', js)


class TestConsoleListeners(Base):
    """The real console listens only to sources rules.listeners.test.mjs
    checks are readable under this step's rules."""

    def test_console_listens_only_to_what_the_rules_allow(self):
        pg = self.page
        h.load_admin(pg, self.base)
        seed_open(pg, ballots=h.GROUP1[:2])
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(400)
        self.assertEqual(sorted(set(pg.evaluate("window.__store.listenerPaths()"))),
                         sorted(EXPECTED_CONSOLE))

    def test_console_and_projector_listen_to_the_open_meetings_attendance(self):
        """Step 7: with an open meeting (check-in on), both add its attendance."""
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "meetings/m1", {"title": "ED department meeting", "date": "2026-11-20", "status": "open", "checkIn": True,
                                   "archived": False, "deleted": False})
        seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(400)
        self.assertEqual(sorted(set(pg.evaluate("window.__store.listenerPaths()"))),
                         sorted(EXPECTED_CONSOLE + ["meetings/m1/attendance"]))
        pg2 = self.browser.new_page()
        errs = []
        h.wire(pg2, errs)
        pg2.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_screen(pg2, self.base)
        for k, v in h.store(pg).items():
            h.seed(pg2, k, v)
        pg2.wait_for_selector(".screen-count")
        self.assertEqual(sorted(set(pg2.evaluate("window.__store.listenerPaths()"))),
                         sorted(EXPECTED_PROJECTOR + ["meetings/m1/attendance"]))
        self.assertEqual(errs, [])
        pg2.close()

    def test_projector_listens_only_to_what_the_rules_allow(self):
        pg = self.page
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_screen(pg, self.base)
        seed_open(pg, ballots=h.GROUP1[:2])
        h.build_board(pg)
        pg.wait_for_selector(".screen-count")
        self.assertEqual(sorted(set(pg.evaluate("window.__store.listenerPaths()"))), sorted(EXPECTED_PROJECTOR))

    def test_projector_says_starting_and_a_newer_version(self):
        self.assertIn('<p class="boot-note">Starting...</p>', (h.REPO / "screen.html").read_text())
        pg = self.page
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        h.open_screen(pg, self.base)
        pg.wait_for_selector(".screen-head")
        self.assertNotIn("Starting...", pg.inner_text("#screen"))
        pg.evaluate("window.dispatchEvent(new Event('focus'))")
        pg.wait_for_selector("text=A newer version is available.")


# Step 1: motions, the open motion's ballots, the roster and the settings.
# Step 2: + the voters' board and past results.
# Step 4: + meetings. Step 5: + the projector's controls.
EXPECTED_CONSOLE = ["polls", "polls/p1/votes", "config/roster", "config/settings", "config/live", "config/history", "meetings",
                    "config/screen"]
# The projector (step 5): the board, its controls, the names, the open motion's ballots.
EXPECTED_PROJECTOR = ["config/live", "config/screen", "config/roster", "polls/p1/votes"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
