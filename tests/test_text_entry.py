"""The browser does not rewrite names or the official wording (voting-23, G94).

F299: a phone or iPad keyboard can replace a name it does not know as it is
typed (autocorrect), so a write-in, or a name typed in the Admin console, is
saved with the wrong spelling. Every box where a person's name is typed says
autocorrect="off" autocapitalize="words" spellcheck="false". Boxes for motion
wording keep spell check.

F444: a phone set to translate English shows a machine translation of the
motion and the names, with no sign it is not the official wording. What was
stored (motion text, amendment text, option labels, names, receipt codes) is
marked translate="no" plus class="notranslate" on the voter page; the words
around it stay translatable. The projector and the console are not translated
at all (translate="no" on their <html>).

Made-up names only, apart from the shipped list the picker draws.
"""
import unittest

import harness as h
from base import Base
from test_choice import seed_choice
from test_meetings import Console, seed_meeting
from test_saved_results import seed_open, NOW
from test_voter_board import build_board, patch_live

NAME_BOX = {"autocorrect": "off", "autocapitalize": "words", "spellcheck": "false"}

# Is this element's text kept from translation? (the nearest translate attribute
# says no, and it or a parent carries the older class too)
NO_TRANSLATE = """(el) => !el.translate && !!el.closest('.notranslate')"""


class NameBoxes:
    def assert_name_box(self, sel):
        pg = self.page
        pg.wait_for_selector(sel, state="attached")
        got = {a: pg.get_attribute(sel, a) for a in NAME_BOX}
        self.assertEqual(got, NAME_BOX, sel)

    def assert_wording_box(self, sel):
        """Motion wording keeps the keyboard's help with sentences."""
        pg = self.page
        pg.wait_for_selector(sel, state="attached")
        self.assertIsNone(pg.get_attribute(sel, "autocorrect"), sel)
        self.assertNotEqual(pg.get_attribute(sel, "spellcheck"), "false", sel)

    def kept(self, sel):
        """Every element the selector finds is kept from translation."""
        pg = self.page
        pg.wait_for_selector(sel, state="attached")
        res = pg.eval_on_selector_all(sel, f"els => els.map({NO_TRANSLATE})")
        self.assertTrue(res and all(res), f"{sel}: {res}")


class TestVoterPage(NameBoxes, Base):
    allowed_errors = ("permission-denied",)

    def test_name_boxes_have_no_autocorrect(self):
        pg = self.voter()
        self.assert_name_box("#search")
        pg.click("#writein-btn")
        self.assert_name_box("#writein")

    def test_page_stays_translatable_but_names_do_not(self):
        pg = self.voter()
        self.assertTrue(pg.evaluate("document.documentElement.translate"))
        pg.wait_for_selector("#namelist li[data-slug]")
        self.kept("#namelist li[data-slug] button")
        # The interface words around them stay translatable.
        self.assertTrue(pg.evaluate("document.querySelector('label[for=search]').translate"))
        # "Vote as <Name>?": the name is kept, the question is not.
        name = h.GROUP1[0]
        pg.fill("#search", name.split()[0])
        pg.click(f'#namelist li[data-slug="{h.slugify(name)}"]')
        self.kept("#name-ask strong")
        self.assertTrue(pg.evaluate("document.getElementById('name-ask').translate"))

    def test_motion_amendment_name_and_receipt_are_kept(self):
        pg = self.voter()
        seed_open(pg, text="Motion to approve the summer schedule")
        build_board(pg)
        patch_live(pg, open={**h.get(pg, "config/live")["open"], "amendsNumber": "2", "amendsText": "The motion it amends."})
        h.pick_voter(pg, h.GROUP1[0])
        self.kept(".voter-line strong")
        self.kept("h2.motion-text")
        self.kept("details.amend-fold p")
        self.assertTrue(pg.evaluate("document.querySelector('details.amend-fold summary').translate"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line .receipt-code")
        self.kept(".receipt-line .receipt-code")
        self.assertTrue(pg.evaluate("document.querySelector('.receipt-line').translate"))

    def test_option_labels_are_kept_and_abstain_is_not(self):
        pg = self.voter()
        seed_choice(pg, style="election")
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        self.kept("h2.motion-text")
        self.kept('button[data-pick] .opt-label')
        # The tile itself (and Abstain) stay translatable.
        self.assertTrue(pg.evaluate("document.querySelector('button[data-pick]').translate"))
        self.assertTrue(pg.evaluate("document.querySelector('.abstain-tile').translate"))
        self.assertFalse(pg.evaluate("!!document.querySelector('.abstain-tile').closest('.notranslate')"))
        pg.click('button[data-pick="o2"]')
        pg.wait_for_selector("text=You voted for Dr B.")
        self.kept(".receipt-line .receipt-code")

    def test_result_card_wording_and_names_are_kept(self):
        pg = self.voter()
        seed_choice(pg, seats=2, style="election", status="closed", closedAt=h.ts(NOW - 5000), result={
            "v": 1, "kind": "choice", "seats": 2, "style": "election", "outcome": "decided",
            "options": [{"id": "o2", "label": "Dr B", "weight": 18, "count": 20}, {"id": "o1", "label": "Dr A", "weight": 15.5, "count": 17},
                        {"id": "o3", "label": "Dr C", "weight": 4, "count": 5}],
            "abstain": {"weight": 1, "count": 1}, "winners": ["o2", "o1"], "tied": [], "note": "",
            "weight": {"favour": 0, "against": 0, "abstain": 1}, "count": {"favour": 0, "against": 0, "abstain": 1},
            "totalVotes": 30, "quorumCount": 29, "quorumNeeded": 24, "eligible": 48,
            "rule": {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "plurality", "tieRule": "tie"},
            "savedAt": h.ts(NOW - 4000)})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("#app .choice-bars")
        self.kept("#app .card h2.motion-text")
        self.kept("#app .choice-bars .lbl")


class TestSharedScreens(Base):
    def test_projector_is_not_translated(self):
        h.open_screen(self.page, self.base)
        self.assertFalse(self.page.evaluate("document.documentElement.translate"))

    def test_console_is_not_translated(self):
        h.load_admin(self.page, self.base)
        self.assertFalse(self.page.evaluate("document.documentElement.translate"))


class TestConsoleNameBoxes(NameBoxes, Console):
    def test_every_console_name_box_has_no_autocorrect(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, meetingId="m1")
        pg = self.console(seed)
        # Roster: Add physician and the pasted list; the Admin's own name.
        for sel in ("#add-name", "#paste-text", "#log-name", "#roster-filter"):
            self.assert_name_box(sel)
        # Motions: candidate or option lines; mover and seconder.
        self.assert_name_box("#new-options")
        h.tab(pg, "motions")
        pg.click('#motion-list .poll-item:has(button[data-id="p1"]) .details-fold summary')
        self.assert_name_box('#motion-list form[data-details="p1"] input[name=mover]')
        self.assert_name_box('#motion-list form[data-details="p1"] input[name=seconder]')
        # Wording keeps spell check.
        self.assert_wording_box("#new-motion")
        self.assert_wording_box('#motion-list form[data-details="p1"] textarea[name=notes]')
        # Meeting: chair and attendance name.
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        self.assert_name_box("#meeting-chair")
        self.assert_wording_box("#meeting-notes")
        pg.click("#att-add")
        self.assert_name_box("#att-name")


if __name__ == "__main__":
    unittest.main()
