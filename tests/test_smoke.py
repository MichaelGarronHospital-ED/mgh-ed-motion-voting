"""Smoke checks for a deployed copy of the site.

Run against the LIVE site after a deploy, with Firebase routed to the stubs so
no real data is read or written:

    MV_BASE_URL=https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting \\
      ~/.venvs/mgh-ed-tools/bin/python -m unittest discover -s tests -p "test_smoke.py" -v

Without MV_BASE_URL they run against this folder, like every other test.

Run them from main after `git pull`: the first test checks that the site serves
exactly this folder's files (the same release, every page, script and
stylesheet), so it fails while the site still serves an older release.
"""
import secrets
import unittest
import urllib.request

import harness as h
from base import Base

PAGES = ("index.html", "screen.html", "admin-9f4k2x7q.html")


def fetch(base, path):
    """The file as the site serves it now: a fresh query string gets past the
    browser's and GitHub's cache (both keep a page up to 10 minutes)."""
    url = f"{base}/{path}?nocache={secrets.token_hex(8)}"
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.read()


class TestDeployedFiles(unittest.TestCase):
    """Named to run before TestSmoke: if the site is not this folder, say so first."""

    def test_the_site_serves_this_folder(self):
        with h.serve() as base:
            served = fetch(base, "version.txt").decode().strip()
            here = h.version()
            self.assertEqual(served, here,
                             f"the site still serves {served}, this folder is {here}: "
                             "wait for Pages (up to 10 minutes) and run again")
            files = list(PAGES) + ["version.txt"] + sorted(
                str(f.relative_to(h.REPO)) for d in ("js", "css") for f in (h.REPO / d).glob("*.*"))
            differ = [f for f in files if fetch(base, f) != (h.REPO / f).read_bytes()]
            self.assertEqual(differ, [],
                             f"the site serves {here}, but these files differ from this folder: "
                             "a half-finished Pages build, or this folder is not main after git pull")


class TestSmoke(Base):
    def test_voter_page_reaches_the_ballot_and_votes(self):
        pg = self.voter()
        h.seed_poll(pg)
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("() => window.__store.get('polls/p1').voteCount === 1")

    def test_console_shows_the_password_screen_then_closes_a_motion(self):
        h.load_admin(self.page, self.base)
        self.assertTrue(self.page.is_visible("#pass"))
        h.unlock_admin(self.page)
        self.page.wait_for_selector("#console:not(.hide)")
        h.seed_poll(self.page)
        h.tab(self.page, "motions")
        self.page.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        self.page.click('#motion-list button[data-act="close"]')
        self.page.wait_for_function("() => window.__store.get('polls/p1').status === 'closed'")

    def test_meeting_screen_shows_the_ed_card_when_signed_out(self):
        h.open_screen(self.page, self.base)
        self.page.wait_for_selector("#edpw")
        self.assertIn("Enter the ED password to show the meeting screen.", self.page.inner_text("#screen"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
