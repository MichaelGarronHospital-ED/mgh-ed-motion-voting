"""Before the page's code runs (voting-23, G82): js/boot.js, a plain script
loaded before the module, says what is happening while the "Starting..." line
is still there. If the Firebase files cannot load (a content blocker, a VPN or
a network filter), it says so and what to try. On a slow connection it says to
keep the page open at 8 s, and only at 45 s to reload or switch to mobile data.
A page that has started has no "Starting..." line, so boot.js never touches it.
"""
import re
import unittest

import harness as h
from base import Base

PAGES = (("index.html", "#app"), ("screen.html", "#screen"), ("admin-9f4k2x7q.html", "#gate"))
STARTED = {"index.html": "#edpw", "screen.html": "#edpw", "admin-9f4k2x7q.html": "#gate-fields:not([disabled])"}


class TestBootPage(unittest.TestCase):
    def test_each_page_loads_boot_js_first_and_says_only_starting(self):
        for name, _ in PAGES:
            html = (h.REPO / name).read_text()
            self.assertIn('class="boot-note">Starting...</p>', html, name)
            self.assertNotIn("If this message stays", html, name)
            boot = html.find('<script src="js/boot.js?v=')
            module = html.find('<script type="module"')
            self.assertGreater(boot, 0, name)
            self.assertLess(boot, module, name)


class TestBoot(Base):
    def blocked(self, page):
        """The Firebase files cannot be fetched: the page says it could not load."""
        pg = self.browser.new_page()
        pg.route("https://www.gstatic.com/firebasejs/**", lambda r: r.abort())
        pg.goto(f"{self.base}/{page}")
        pg.wait_for_selector("text=Could not load this page.", timeout=3000)
        text = pg.inner_text("body")
        pg.close()
        return text

    def test_firebase_blocked_says_could_not_load_and_what_to_try(self):
        for name, _ in PAGES:
            text = self.blocked(name)
            self.assertIn("turn off any content blocker or VPN", text, name)
            self.assertIn("mobile data", text, name)
            self.assertNotIn("If this message stays", text, name)

    def test_slow_start_says_keep_open_then_mobile_data(self):
        pg = self.page
        held = []
        pg.route("**/firebasejs/*/firebase-firestore.js", lambda r: held.append(r))
        pg.clock.install()
        pg.goto(f"{self.base}/index.html", wait_until="commit")   # the module never finishes: no load event
        pg.wait_for_selector(".boot-note")
        self.assertEqual(pg.inner_text("#app").strip(), "Starting...")
        pg.clock.run_for(9000)
        pg.wait_for_selector("text=Still loading. On a slow connection this can take a minute. Keep this page open.")
        self.assertNotIn("reload", pg.inner_text("#app").lower())
        self.assertNotIn("mobile data", pg.inner_text("#app"))
        pg.clock.run_for(40000)
        pg.wait_for_selector("text=switch to mobile data")
        self.assertIn("reload the page", pg.inner_text("#app"))
        self.assertIn("Keep this page open.", pg.inner_text("#app"))
        # The file arrives at last: the page starts, and boot.js leaves it alone.
        stub = (h.STUBS / "firebase-firestore.js").read_text()
        for r in held:
            r.fulfill(status=200, content_type="application/javascript", body=stub)
        pg.wait_for_selector("#edpw")
        pg.clock.run_for(60000)
        self.assertNotIn("Still loading", pg.inner_text("#app"))
        self.assertNotIn("Could not load", pg.inner_text("#app"))

    def test_a_started_page_is_never_touched(self):
        for name, box in PAGES:
            pg = self.browser.new_page()
            errs = []
            h.wire(pg, errs)
            pg.clock.install()
            pg.goto(f"{self.base}/{name}")
            pg.wait_for_selector(STARTED[name])
            pg.clock.run_for(60000)
            body = pg.inner_text("body")
            for words in ("Starting...", "Still loading. On a slow", "Could not load this page", "mobile data"):
                self.assertNotIn(words, body, name)
            self.assertIsNone(pg.query_selector(f"{box} .boot-note"), name)
            self.assertEqual(errs, [], name)
            pg.close()

    def test_a_broken_page_script_elsewhere_does_not_change_a_started_page(self):
        """Only a script failing while the "Starting..." line is there counts."""
        pg = self.voter()
        pg.evaluate("""() => new Promise((ok) => { const s = document.createElement('script');
            s.src = 'js/no-such-file.js'; s.onerror = ok; document.body.appendChild(s); })""")
        self.assertNotIn("Could not load this page", pg.inner_text("body"))

    allowed_errors = ("404",)   # the missing file, on purpose


if __name__ == "__main__":
    unittest.main()
