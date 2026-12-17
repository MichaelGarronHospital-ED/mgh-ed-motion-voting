"""The real Firebase sign-in code on an iPhone (voting-23, G82).

The page signs in only with a password, so it never needs Google's popup
helper (apis.google.com and a frame). Since voting-23 js/db.js starts sign-in
without it: on an iPhone or in Safari, Firebase no longer waits for that helper
before it says whether anyone is signed in, so a network that blocks or hangs
apis.google.com cannot hold the page on "Checking sign-in...".

This runs the real Firebase 12.19.0 files (tests/rules/node_modules, from
npm install there) in place of www.gstatic.com, with an iPhone user agent and a
made-up project. Nothing reaches Google: apis.google.com never answers (as a
network filter that hangs it) and every other Google address is refused.
Skipped when tests/rules/node_modules is missing.
"""
import re
import unittest

from playwright.sync_api import sync_playwright

import harness as h

SDK_DIR = h.REPO / "tests" / "rules" / "node_modules" / "firebase"
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")


@unittest.skipUnless((SDK_DIR / "firebase-auth.js").is_file(), "needs npm install in tests/rules")
class TestRealAuthStart(unittest.TestCase):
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

    def open(self, page_name):
        ctx = self.browser.new_context(user_agent=IPHONE, viewport={"width": 390, "height": 844}, is_mobile=True)
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        asked = []
        pg.on("request", lambda r: asked.append(r.url))

        def sdk(r):
            name = r.request.url.rsplit("/", 1)[-1]
            f = SDK_DIR / name
            if h.SDK in r.request.url and f.is_file():
                r.fulfill(status=200, content_type="application/javascript", body=f.read_text())
            else:
                r.abort()
        pg.route("https://www.gstatic.com/firebasejs/**", sdk)
        # A made-up project: the real one is never named, let alone reached.
        cfg = (h.REPO / "js" / "config.js").read_text()
        cfg = re.sub(r"export const firebaseConfig = \{.*?\};",
                     'export const firebaseConfig = { apiKey: "test-key-not-real", authDomain: "made-up-project.invalid", '
                     'projectId: "made-up-project", appId: "1:1:web:1" };', cfg, count=1, flags=re.S)
        pg.route("**/js/config.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=cfg))
        pg.route(re.compile(r"^https://[^/]*(googleapis\.com|firebaseapp\.com|google\.com|invalid)/"), lambda r: r.abort())
        # Registered last, so it comes first (Playwright tries the newest route first).
        hung = []   # never answered (released when the test ends)
        pg.route("https://apis.google.com/**", lambda r: hung.append(r))
        pg.goto(f"{self.base}/{page_name}")
        return pg, asked

    def test_iphone_voter_page_offers_the_password_without_google_helper(self):
        pg, asked = self.open("index.html")
        pg.wait_for_selector("#edpw", timeout=5000)
        self.assertEqual([u for u in asked if "apis.google.com" in u], [])
        self.assertEqual([u for u in asked if "firebaseapp.com" in u], [])

    def test_iphone_projector_offers_the_password_without_google_helper(self):
        pg, asked = self.open("screen.html")
        pg.wait_for_selector("#edpw", timeout=5000)
        self.assertEqual([u for u in asked if "apis.google.com" in u], [])


if __name__ == "__main__":
    unittest.main()
