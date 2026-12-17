"""The Admin console's layout after the UX pass (2026-10-18).

Tabs follow the order of work (Meeting, Physicians, Motions, Results); "Who
voted" is part of Results; receipts are the vote's hover text instead of a
column; the name for the change history lives in a chip in the header; rarely
used motion actions sit under each row's More menu; explanations sit behind
(i) buttons that work with a mouse, a keyboard and a tap.
"""
import unittest

import harness as h
from base import Base
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import seed_open, wait_result, NOW
from test_voter_board import seed_closed_saved


class TestTabs(Console):
    def test_tab_order_follows_the_work(self):
        pg = self.console(lambda pg: (seed_meeting(pg), seed_motion(pg, "d1", "A draft")))
        self.assertEqual(pg.eval_on_selector_all(".tab", "els => els.map(e => e.textContent.trim())"),
                         ["Meeting", "Physicians", "Motions", "Results"])
        self.assertEqual(pg.locator('.tab[data-tab="voters"]').count(), 0)
        h.tab(pg, "results")
        # Who voted and the meeting's records are part of Results, under the one motion picker.
        self.assertEqual(pg.locator("#tab-results .motion-select").count(), 1)
        self.assertEqual(pg.locator("#tab-results #voters-table").count(), 1)
        self.assertEqual(pg.locator("#tab-results #meeting-export").count(), 1)

    def test_who_voted_follows_the_results_picker(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="First motion")
            seed_open(pg, ballots=h.GROUP1[3:5], meetingId="m1", order=1, text="Second motion")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table td.who")
        self.assertEqual(pg.locator("#voters-table td.who").count(), 2)       # the open motion
        pg.select_option("#results-selector .motion-select", "c1")
        pg.wait_for_function("() => document.querySelectorAll('#voters-table td.who').length === 3")
        self.assertIn("First motion", pg.inner_text("#results-body"))


class TestWhoVoted(Base):
    def test_no_receipt_or_weight_column_but_the_receipt_is_on_the_vote(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:2])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table td.choice")
        head = pg.eval_on_selector_all("#voters-table thead th", "els => els.map(e => e.textContent.trim())")
        self.assertEqual(head[:3], ["Name", "Category", "Vote"])
        self.assertNotIn("Receipt", head)
        self.assertNotIn("Weight", head)
        self.assertNotIn("Submissions", head)                  # nobody flagged
        slug = h.slugify(h.GROUP1[0])
        ballot = h.get(pg, f"polls/p1/votes/{slug}")
        code = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceiptFull('p1', v)", ballot)
        row = pg.locator("#voters-table tr", has_text=h.GROUP1[0])
        self.assertEqual(row.locator("td.choice").get_attribute("title"), f"Receipt code: {code}")

    def test_submissions_column_only_when_someone_is_flagged(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:1])
        h.seed(pg, "polls/p1/votes/x", {"name": h.GROUP1[1], "slug": h.slugify(h.GROUP1[1]), "choice": "against",
                                        "group": "1", "weight": 1, "flagged": True, "submissionCount": 3})
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table .ed-pill-warn")
        self.assertIn("Submissions", pg.inner_text("#voters-table thead"))
        self.assertIn("1 to review", pg.inner_text("#voters-note"))

    def test_result_footer_shows_only_counts_above_zero(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:3])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-body .foot-line")
        foot = pg.inner_text("#results-body .foot-line")
        self.assertIn("3 ballots", foot)
        self.assertNotIn("write-in", foot)
        self.assertNotIn("flagged", foot)


class TestNameChip(Base):
    def test_name_chip_saves_the_name_the_change_log_uses(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        self.assertEqual(pg.locator("#log-name").count(), 1)       # one name field, never two
        self.assertEqual(pg.locator("#name-card, #ask-form").count(), 0)
        self.assertEqual(pg.inner_text("#name-chip-text"), "Add your name")
        self.assertTrue(pg.is_visible("#name-chip-dot"))           # the first-run nudge
        pg.click("#name-chip")
        pg.wait_for_selector("#name-chip-dot", state="hidden")
        pg.fill("#log-name", "Kyle")
        pg.click("#name-form button[type=submit]")
        self.assertTrue(pg.is_hidden("#name-form"))
        self.assertEqual(pg.inner_text("#name-chip-text"), "Kyle")
        self.assertEqual(pg.evaluate("localStorage.getItem('mv_log_name')"), "Kyle")
        seed_open(pg, ballots=h.GROUP1[:3])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        closes = [v for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "close"]
        self.assertEqual([c.get("by") for c in closes], ["Kyle"])

    def test_saved_name_shows_on_the_chip_after_a_reload(self):
        pg = self.page
        h.load_admin(pg, self.base)
        pg.evaluate("localStorage.setItem('mv_log_name', 'Kyle'); localStorage.setItem('mv_log_name_asked', '1')")
        pg.reload()
        pg.wait_for_function("() => window.__auth !== undefined")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        self.assertEqual(pg.inner_text("#name-chip-text"), "Kyle")
        self.assertTrue(pg.is_hidden("#name-chip-dot"))


class TestMoreMenu(Console):
    def seed(self, pg):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Closed one", order=0)
        seed_motion(pg, "d1", "A draft", order=1)

    def test_rows_show_only_what_is_needed_now(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        visible = lambda pid: pg.eval_on_selector_all(
            f'#motion-list button[data-act][data-id="{pid}"]',
            "els => els.filter(e => e.checkVisibility()).map(e => e.dataset.act)")
        self.assertEqual(visible("c1"), ["view-results", "up", "down"])
        self.assertEqual(visible("d1"), ["open", "edit", "up", "down"])
        hidden = pg.eval_on_selector_all('#motion-list details.row-more[data-id="c1"] .menu-item', "els => els.map(e => e.dataset.act)")
        self.assertEqual(hidden, ["reopen", "revote", "archive", "del"])
        self.assertEqual(pg.get_attribute('#motion-list details.row-more[data-id="c1"] summary', "aria-label"), "More actions for motion 1")

    def test_more_menu_actions_still_work(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.click('#motion-list details.row-more[data-id="d1"] summary')
        self.assertTrue(pg.is_visible('#motion-list button[data-act="archive"][data-id="d1"]'))
        pg.keyboard.press("Escape")                                  # Escape closes it
        self.assertTrue(pg.is_hidden('#motion-list button[data-act="archive"][data-id="d1"]'))
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "d1")
        pg.wait_for_function("() => window.__store.get('polls/d1').deleted === true")
        h.motion_act(pg, "archive", "c1")       # a voted motion is archived, never trashed (fix round 8)
        pg.wait_for_function("() => window.__store.get('polls/c1').archived === true")

    def test_reopen_from_the_menu_opens_the_form_on_results(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        h.motion_act(pg, "reopen", "c1")
        pg.wait_for_selector("#reopen-form")
        self.assertTrue(pg.is_visible("#tab-results"))
        self.assertEqual(pg.evaluate("document.activeElement.id"), "reopen-reason")

    def test_results_button_shows_that_motion(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="view-results"][data-id="c1"]')
        self.assertTrue(pg.is_visible("#tab-results"))
        self.assertIn("Closed one", pg.inner_text("#results-body"))
        self.assertEqual(pg.input_value("#results-selector .motion-select"), "c1")

    def test_lock_line_is_an_icon_with_hover_text(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        self.assertEqual(pg.get_attribute("#motion-list .locknote", "title"), "Result saved")

    def test_add_form_opens_by_default_only_on_an_empty_agenda(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        self.assertTrue(pg.is_hidden("#add-motion-card"))
        pg.click("#add-motion-toggle")
        self.assertTrue(pg.is_visible("#new-motion"))
        self.assertEqual(pg.get_attribute("#add-motion-toggle", "aria-expanded"), "true")
        pg2 = self.browser.new_page()
        try:
            h.wire(pg2, self.errors)
            h.load_admin(pg2, self.base)
            seed_meeting(pg2)
            h.unlock_admin(pg2)
            pg2.wait_for_selector("#console:not(.hide)")
            pg2.wait_for_timeout(300)
            h.tab(pg2, "motions")
            self.assertTrue(pg2.is_visible("#new-motion"))
        finally:
            pg2.close()


class TestInfoAndIcons(Console):
    def test_info_button_shows_on_hover_focus_and_tap_and_closes_on_escape(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        btn = "#projector-card .info-btn"
        pop_id = pg.get_attribute(btn, "aria-describedby")
        pop = f"#{pop_id}"
        self.assertTrue(pg.get_attribute(btn, "aria-label").startswith("About"))
        self.assertIn("A screen for the room", pg.text_content(pop))   # the text screen readers get
        self.assertTrue(pg.is_hidden(pop))
        pg.hover(btn)
        self.assertTrue(pg.is_visible(pop))
        pg.mouse.move(0, 0)
        self.assertTrue(pg.is_hidden(pop))
        pg.focus(btn)                                                # keyboard
        self.assertTrue(pg.is_visible(pop))
        pg.keyboard.press("Escape")
        self.assertTrue(pg.is_hidden(pop))
        pg.click(btn)                                                # a tap keeps it open
        pg.mouse.move(0, 0)
        self.assertTrue(pg.is_visible(pop))
        self.assertEqual(pg.get_attribute(btn, "aria-expanded"), "true")
        pg.click("#meeting-card h2")                                 # a tap elsewhere closes it
        self.assertTrue(pg.is_hidden(pop))

    def test_every_icon_button_has_a_name_and_hover_text(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
            h.seed(pg, f"meetings/m1/attendance/{h.slugify(h.GROUP1[0])}", {"name": h.GROUP1[0], "slug": h.slugify(h.GROUP1[0]), "mode": "room", "sessionId": "d", "at": h.ts(NOW)})
        pg = self.console(seed)
        for t in ("meeting", "roster", "motions", "results"):
            h.tab(pg, t)
            missing = pg.eval_on_selector_all(
                "#console .icon-btn",
                "els => els.filter(e => !e.getAttribute('aria-label') || !e.getAttribute('title')).map(e => e.outerHTML.slice(0, 80))")
            self.assertEqual(missing, [], t)
            infos = pg.eval_on_selector_all(
                "#console .info-btn", "els => els.filter(e => !e.getAttribute('aria-label') || !document.getElementById(e.getAttribute('aria-describedby'))).length")
            self.assertEqual(infos, 0, t)

    def test_no_paragraph_hints_left_on_the_tabs(self):
        # At most one short grey line per card: no long hint text in view.
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        for t in ("meeting", "roster", "motions", "results"):
            h.tab(pg, t)
            long = pg.eval_on_selector_all(
                f"#tab-{t} .ed-hint", "els => els.filter(e => e.checkVisibility() && e.innerText.trim().length > 90).map(e => e.innerText.trim())")
            self.assertEqual(long, [], t)


class TestRoundTwo(Console):
    def test_settings_has_a_heading_and_done_goes_back(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        h.tab(pg, "motions")
        pg.click("#open-settings")
        self.assertTrue(pg.is_visible("#tab-settings"))
        self.assertEqual(pg.inner_text("#settings-title"), "Settings")
        self.assertEqual(pg.get_attribute("#open-settings", "aria-pressed"), "true")
        self.assertEqual(pg.inner_text("#tab-settings legend").strip(), "Points per vote")   # the range is on its (i)
        self.assertIn("From 0 to 1, in steps of 0.05.", pg.text_content("#tab-settings legend .info-pop"))
        pg.click("#settings-done")
        self.assertTrue(pg.is_visible("#tab-motions"))
        self.assertEqual(pg.get_attribute("#open-settings", "aria-pressed"), "false")
        pg.click("#open-settings")
        pg.click("#open-settings")                                # the gear again also goes back
        self.assertTrue(pg.is_visible("#tab-motions"))

    def test_results_picker_says_motion_in_plain_words(self):
        pg = self.console(lambda pg: (seed_meeting(pg), seed_motion(pg, "d1", "A draft")))
        h.tab(pg, "results")
        self.assertTrue(pg.inner_text("#results-selector label").startswith("Motion"))
        self.assertEqual(pg.eval_on_selector("#results-selector option", "o => [o.value, o.textContent]"),
                         ["", "The open motion, or the latest one"])

    def test_who_voted_has_no_count_line_unless_something_needs_a_look(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table td.who")
        self.assertTrue(pg.is_hidden("#voters-note"))
        h.seed(pg, "polls/p1/votes/zed", {"name": "Zed Locum", "slug": "zed", "choice": "favour", "group": "writein",
                                          "weight": 0, "isWriteIn": True, "flagged": False, "submissionCount": 1})
        pg.wait_for_selector("#voters-note:not(.hide)")
        self.assertEqual(pg.inner_text("#voters-note"), "1 write-in")

    def test_first_run_shows_one_obvious_first_step(self):
        pg = self.console()
        # Meeting: only "Add meeting" (no QR or projector before a meeting exists).
        self.assertTrue(pg.is_visible("#meeting-new-form"))
        self.assertTrue(pg.is_hidden("#share-card"))
        self.assertTrue(pg.is_hidden("#projector-card"))
        h.tab(pg, "motions")
        self.assertTrue(pg.is_visible("#new-motion"))                 # the Add form, nothing else
        self.assertEqual(pg.inner_text("#motion-list").strip(), "")
        h.tab(pg, "results")
        self.assertTrue(pg.is_hidden("#results-selector"))
        self.assertIn("No results yet", pg.inner_text("#results-body"))
        self.assertTrue(pg.is_hidden("#meeting-records"))

    def test_a_draft_shows_no_verdict(self):
        pg = self.console(lambda pg: (seed_meeting(pg), seed_motion(pg, "d1", "A draft")))
        h.tab(pg, "results")
        pg.select_option("#results-selector .motion-select", "d1")
        body = pg.inner_text("#results-body")
        self.assertIn("Not open yet.", body)
        self.assertEqual(h.outcomes(body), [])
        self.assertTrue(pg.is_visible("#r-open"))


class TestRoundThree(Console):
    def seed(self, pg):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Closed one", order=0)
        seed_motion(pg, "d1", "A draft", order=1)

    def test_tapping_a_vote_shows_its_receipt_code(self):
        pg = self.console(self.seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector .motion-select", "c1")
        pg.wait_for_selector("#voters-table button.vote-btn")
        slug = h.slugify(h.GROUP1[0])
        code = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceiptFull('c1', v)", h.get(pg, f"polls/c1/votes/{slug}"))
        btn = f'#voters-table button[data-receipt="{slug}"]'
        self.assertEqual(pg.get_attribute(btn, "aria-expanded"), "false")
        box = "#" + pg.get_attribute(btn, "aria-controls")
        self.assertTrue(pg.is_hidden(box))
        pg.click(btn)                                                # a tap or a click
        self.assertEqual(pg.get_attribute(btn, "aria-expanded"), "true")
        self.assertTrue(pg.is_visible(box))
        self.assertIn(code, pg.inner_text(box))
        self.assertTrue(pg.get_attribute(f"{btn} >> xpath=..", "title").startswith("Receipt code: "))   # hover text stays
        pg.click(btn)
        self.assertTrue(pg.is_hidden(box))

    def test_focus_returns_to_the_more_button_after_a_cancelled_delete(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        summary = '#motion-list details.row-more[data-id="c1"] summary'
        pg.focus(summary)
        pg.keyboard.press("Enter")
        pg.evaluate("window.confirm = () => false")
        pg.focus('#motion-list button[data-act="del"][data-id="c1"]')
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(100)
        self.assertFalse(pg.evaluate("document.querySelector('details.row-more[data-id=\"c1\"]').open"))
        self.assertEqual(pg.evaluate("document.activeElement.getAttribute('aria-label')"), "More actions for motion 1")
        self.assertFalse(h.get(pg, "polls/c1").get("deleted"))
        self.assertEqual(pg.locator("#motion-list [role=menuitem], #motion-list [role=menu]").count(), 0)   # plain buttons

    def test_tabbing_out_of_a_more_menu_closes_it(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.focus('#motion-list details.row-more[data-id="c1"] summary')
        pg.keyboard.press("Enter")
        for _ in range(6):
            pg.keyboard.press("Tab")
        self.assertFalse(pg.evaluate("document.querySelector('details.row-more[data-id=\"c1\"]').open"))

    def test_an_open_menu_closes_after_a_redraw_only_if_its_items_changed(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.click('#motion-list details.row-more[data-id="c1"] summary')
        h.seed(pg, "polls/d1", {**h.get(pg, "polls/d1"), "text": "A draft, renamed"})
        pg.wait_for_selector("#motion-list :text('A draft, renamed')")
        self.assertTrue(pg.evaluate("document.querySelector('details.row-more[data-id=\"c1\"]').open"))
        h.seed(pg, "polls/c1", {**h.get(pg, "polls/c1"), "supersededBy": "gone"})        # Re-vote is no longer offered
        pg.wait_for_function("() => !document.querySelector('#motion-list button[data-act=\"revote\"]')")
        self.assertFalse(pg.evaluate("document.querySelector('details.row-more[data-id=\"c1\"]').open"))

    def test_attendance_stays_while_the_meeting_is_open_even_with_check_in_off(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="open", checkIn=False, startedAt=h.ts(NOW - 60000)))
        self.assertTrue(pg.is_visible("#attendance-card"))
        self.assertTrue(pg.is_visible("#att-add"))
        pg2 = self.browser.new_page()
        try:
            h.wire(pg2, self.errors)
            h.load_admin(pg2, self.base)
            seed_meeting(pg2, status="planned", checkIn=False)
            h.unlock_admin(pg2)
            pg2.wait_for_selector("#console:not(.hide)")
            pg2.wait_for_timeout(400)
            self.assertTrue(pg2.is_hidden("#attendance-card"))
        finally:
            pg2.close()

    def test_live_redraws_keep_focus_on_the_eye_and_a_tapped_info_open(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.click("#results-body .foot-line .info-btn")                 # tap the pass rule (i)
        pop = "#results-body .foot-line .info-pop"
        self.assertTrue(pg.is_visible(pop))
        h.seed_ballots(pg, "p1", h.GROUP1[2:3])                         # a vote arrives: the card redraws
        pg.wait_for_function("() => document.querySelector('#results-body .foot-line').textContent.includes('3 ballots')")
        self.assertTrue(pg.is_visible(pop))
        pg.focus("#hide-live")
        h.seed_ballots(pg, "p1", h.GROUP1[3:4])
        pg.wait_for_function("() => document.querySelector('#results-body .foot-line').textContent.includes('4 ballots')")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "hide-live")

    def test_name_chip_label_and_unsaved_text_is_dropped(self):
        pg = self.console()
        self.assertEqual(pg.get_attribute("#name-chip", "aria-label"), "Add your name for the change history")
        pg.click("#name-chip")
        pg.fill("#log-name", "Kyle")
        pg.click("#name-form button[type=submit]")
        self.assertEqual(pg.get_attribute("#name-chip", "aria-label"), "Your name for the change history: Kyle")
        pg.click("#name-chip")
        pg.fill("#log-name", "Somebody else")
        pg.keyboard.press("Escape")                                    # closed without Save
        pg.wait_for_function("() => document.querySelector('#log-name').value === 'Kyle'")
        self.assertEqual(pg.evaluate("localStorage.getItem('mv_log_name')"), "Kyle")

    def test_records_follow_the_motion_picked_on_results(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000), title="November meeting")
            seed_motion(pg, "d1", "A draft", order=0)
            seed_meeting(pg, mid="m0", status="closed", date="2026-09-15", title="September meeting")
            seed_closed_saved(pg, "c0", NOW - 600000, meetingId="m0", ballots=2, text="An old one")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector .motion-select", "c0")
        self.assertIn("September meeting", pg.inner_text("#records-meeting"))
        pg.select_option("#results-selector .motion-select", "d1")
        self.assertIn("November meeting", pg.inner_text("#records-meeting"))

    def test_add_form_reopens_for_another_empty_meeting(self):
        def seed(pg):
            seed_meeting(pg, title="First", status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "A draft")
            seed_meeting(pg, mid="m2", title="Second", date="2026-12-01")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click("#add-motion-toggle")
        pg.click("#add-motion-cancel")                               # closed once on a meeting with motions
        self.assertTrue(pg.is_hidden("#add-motion-card"))
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m2")                      # an empty meeting
        h.tab(pg, "motions")
        self.assertTrue(pg.is_visible("#add-motion-card"))           # never a blank Agenda card
        self.assertNotIn("A draft", pg.inner_text("#agenda-body") if pg.locator("#agenda-body").count() else "")

    def test_physicians_tab_badge(self):
        pg = self.console(lambda pg: h.seed_roster(pg, writeins={"zed": {"name": "Zed Locum", "status": "new", "firstPollId": "x"}}))
        badge = '.tab[data-tab="roster"] .tab-badge'
        self.assertEqual(pg.text_content(badge), "1")
        self.assertEqual(pg.get_attribute(badge, "aria-hidden"), "true")
        self.assertEqual(pg.get_attribute(badge, "title"), "1 write-in to review")
        self.assertEqual(pg.text_content('.tab[data-tab="roster"] .sr'), ", 1 write-in to review")


class TestFinalNits(Console):
    def seed(self, pg):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Closed one", order=0)
        seed_motion(pg, "d1", "A draft", order=1)

    def test_menus_work_without_check_visibility(self):
        # Safari before 17.4 has no Element.checkVisibility.
        self.page.add_init_script("delete Element.prototype.checkVisibility;")
        pg = self.console(self.seed)
        self.assertFalse(pg.evaluate("typeof Element.prototype.checkVisibility === 'function'"))
        h.tab(pg, "motions")
        pg.focus('#motion-list details.row-more[data-id="c1"] summary')
        pg.keyboard.press("Enter")
        pg.evaluate("window.confirm = () => false")
        pg.focus('#motion-list button[data-act="del"][data-id="c1"]')
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(100)
        self.assertEqual(pg.evaluate("document.activeElement.getAttribute('aria-label')"), "More actions for motion 1")

    def test_remove_buttons_have_stable_ids(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "results")
        slug = h.slugify(h.GROUP1[1])
        btn = f"#rm-{slug}"
        pg.wait_for_selector(btn)
        pg.focus(btn)
        h.seed_ballots(pg, "p1", h.GROUP1[2:3])                         # a redraw
        pg.wait_for_function("() => document.querySelectorAll('#voters-table button[data-del]').length === 3")
        self.assertEqual(pg.evaluate("document.activeElement.id"), f"rm-{slug}")

    def test_focus_moves_to_the_row_button_when_its_menu_closes_on_change(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.focus('#motion-list details.row-more[data-id="c1"] summary')
        pg.keyboard.press("Enter")
        pg.focus('#motion-list button[data-act="archive"][data-id="c1"]')
        h.seed(pg, "polls/c1", {**h.get(pg, "polls/c1"), "supersededBy": "gone"})   # the menu's actions change
        pg.wait_for_function("() => !document.querySelector('#motion-list button[data-act=\"revote\"]')")
        self.assertFalse(pg.evaluate("document.querySelector('details.row-more[data-id=\"c1\"]').open"))
        self.assertEqual(pg.evaluate("document.activeElement.getAttribute('aria-label')"), "More actions for motion 1")


class TestAskOnThePage(Console):
    """F298, F160 (voting-23): the console asks on its own sheet, never with the
    browser's confirm() (which a browser can be told to stop showing, after which
    every question silently answers No), and a refused action stays on screen."""

    def seed(self, pg):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_motion(pg, "p1", "First motion", order=0, status="open", openedAt=h.ts(NOW - 30000))
        seed_motion(pg, "p2", "Second motion", order=1)
        seed_motion(pg, "p3", "Third motion", order=2)
        seed_motion(pg, "p3a", "Its amendment", order=3, amends="p3")

    def test_actions_work_with_dialogs_blocked(self):
        pg = self.console(self.seed)
        h.by_hand(pg)
        pg.evaluate("window.confirm = () => false")      # the browser stopped showing questions
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        h.answer(pg, "Close 1 and open 2")
        pg.wait_for_function("() => window.__store.get('polls/p2').status === 'open'")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")
        # Trash with amendments: one question, three answers.
        h.motion_act(pg, "del", "p3")
        self.assertEqual(h.asked(pg)[2], ["Move it and its 1 amendment", "Move the motion only", "Cancel"])
        h.answer(pg, "Move it and its 1 amendment")
        pg.wait_for_function("() => window.__store.get('polls/p3').deleted === true")
        self.assertTrue(h.get(pg, "polls/p3a")["deleted"])

    def test_a_double_tap_never_answers_the_question(self):
        """The sheet opens over the button that asked: the second tap of a
        double tap lands on it. For 0.4 s a tap there (or outside the box) is
        ignored; the keyboard is not held up."""
        pg = self.console(self.seed)
        h.by_hand(pg)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_selector("#sheet:not(.hide)")
        tap = """(sel) => document.querySelector(sel).dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))"""
        pg.evaluate(tap, "#sheet-actions button")         # Close 1 and open 2, at once
        pg.evaluate(tap, "#sheet")                        # outside the box, at once
        pg.wait_for_timeout(500)
        self.assertTrue(pg.is_visible("#sheet"))
        self.assertEqual(h.get(pg, "polls/p2")["status"], "draft")
        pg.evaluate(tap, "#sheet")                        # outside the box, later: Cancel
        pg.wait_for_selector("#sheet", state="hidden")
        pg.wait_for_timeout(200)
        self.assertEqual((h.get(pg, "polls/p1")["status"], h.get(pg, "polls/p2")["status"]), ("open", "draft"))

    def test_unarchive_asks_once_and_cancel_unarchives_nothing(self):
        """Unarchive of a motion with amendments asked "Also unarchive its
        amendments?", and Cancel still unarchived the motion. One question,
        three answers; Cancel (or Escape) changes nothing."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d2", "Tabled", order=1, archived=True)
            seed_motion(pg, "d2a", "Its amendment", order=0, amends="d2", archived=True)
        pg = self.console(seed)
        h.by_hand(pg)
        h.tab(pg, "motions")
        pg.click("#arch-header")
        pg.click('#motion-list button[data-act="unarchive"][data-id="d2"]')
        self.assertEqual(h.asked(pg)[2], ["Unarchive it and its 1 amendment", "Unarchive the motion only", "Cancel"])
        h.answer(pg, "Cancel")
        pg.wait_for_selector("#sheet", state="hidden")
        pg.wait_for_timeout(300)
        self.assertTrue(h.get(pg, "polls/d2")["archived"])
        pg.click('#motion-list button[data-act="unarchive"][data-id="d2"]')
        h.answer(pg, "Unarchive the motion only")
        pg.wait_for_function("() => window.__store.get('polls/d2').archived === false")
        self.assertTrue(h.get(pg, "polls/d2a")["archived"])

    def test_refused_open_leaves_a_banner(self):
        pg = self.console(self.seed)
        h.by_hand(pg)
        pg.evaluate("window.__store.fail('polls/p2', 'permission-denied', 'w')")
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        h.answer(pg, "Close 1 and open 2")
        pg.wait_for_selector('#banners [data-banner="action"]')
        pg.wait_for_timeout(6000)                        # long after a toast would have gone
        said = pg.inner_text('#banners [data-banner="action"]')
        self.assertIn("cannot be opened", said)
        pg.click('#banners [data-banner="action"] button:text-is("Dismiss")')
        pg.wait_for_selector('#banners [data-banner="action"]', state="detached")
        # Refused again, then an Open that works: the line goes by itself.
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_selector('#banners [data-banner="action"]')
        pg.evaluate("window.__store.unfail('polls/p2')")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_function("() => window.__store.get('polls/p2').status === 'open'")
        pg.wait_for_selector('#banners [data-banner="action"]', state="detached")

    def test_toast_live_region_and_time(self):
        """F160: the console's toast was display:none until its words changed (a
        screen reader may not read a region hidden at that moment) and went after
        about 2 s (voting-21 kept long ones longer; a short refusal still went in
        about 3 s). It is always there, and every message stays at least 5 s."""
        pg = self.console()
        self.assertEqual(pg.inner_text("#toast"), "")                   # nothing said yet
        self.assertNotEqual(pg.evaluate("getComputedStyle(document.getElementById('toast')).display"), "none")
        self.assertEqual(pg.get_attribute("#toast", "role"), "status")
        said = "Not allowed: this motion cannot be opened."
        pg.evaluate("async (w) => (await import('./js/util.js?v=' + window.__V)).toast(w)", said)
        pg.wait_for_timeout(4500)
        self.assertEqual(pg.inner_text("#toast"), said)
        self.assertTrue(pg.is_visible("#toast"))
        words = " ".join(["word"] * 22) + "."
        pg.evaluate("async (w) => (await import('./js/util.js?v=' + window.__V)).toast(w)", words)
        pg.wait_for_timeout(4000)
        self.assertEqual(pg.inner_text("#toast"), words)

    def test_page_code_never_uses_browser_dialogs(self):
        import re
        call = re.compile(r"(?<![\w$.])(window\.)?(confirm|alert|prompt)\s*\(")
        for f in sorted((h.TOOL / "js").glob("*.js")):
            for n, line in enumerate(f.read_text().splitlines(), 1):
                code = line.split("// ", 1)[0]               # comments may name it
                self.assertIsNone(call.search(code), f"{f.name}:{n}: {line.strip()}")


class TestFailureLineClears(Console):
    """The "Not saved" line at the top of the console (F160) goes when the
    same action on the same item is tried again and saves, so it never says a
    change failed once it is saved. Another kind of action saving leaves it,
    and so does the same action saving for another item (another person's
    category, another ballot): the line names no item, and the first one is
    still not saved."""
    allowed_errors = ("permission-denied", "unavailable")
    LINE = '#banners [data-banner="action"]'

    def half(self, pg, slug):
        pg.click(f'#roster-table button[data-setgrp="2"][data-slug="{slug}"]')

    def test_a_category_that_saves_on_a_retry_takes_the_line_away(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        slug = h.slugify(h.GROUP1[0])
        h.tab(pg, "roster")
        pg.wait_for_selector("#roster-table button[data-setgrp]")
        pg.evaluate("window.__store.fail('config/roster', 'unavailable', 'w')")
        self.half(pg, slug)
        pg.wait_for_selector(self.LINE)
        self.assertIn("Not saved: no connection", pg.inner_text(self.LINE))
        pg.evaluate("window.__store.unfail('config/roster')")
        pg.wait_for_selector(f'#roster-table button[data-setgrp="2"][data-slug="{slug}"]')
        self.half(pg, slug)
        pg.wait_for_function("k => ((window.__store.get('config/roster') || {}).groups || {})[k] === '2'", arg=slug)
        pg.wait_for_selector(self.LINE, state="detached")

    def test_another_kind_of_action_leaves_the_line(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        slug = h.slugify(h.GROUP1[0])
        h.tab(pg, "roster")
        pg.wait_for_selector("#roster-table button[data-setgrp]")
        pg.evaluate("window.__store.fail('config/roster', 'unavailable', 'w')")
        self.half(pg, slug)
        pg.wait_for_selector(self.LINE)
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.fill("#new-motion", "Motion to approve the winter schedule.")
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).some(k => /^polls\\/[^/]+$/.test(k))")
        pg.wait_for_timeout(300)
        self.assertIn("Not saved: no connection", pg.inner_text(self.LINE))

    def test_a_category_saved_for_someone_else_leaves_the_line(self):
        """The line is about one person: another person's category saving
        does not take it away, since the first one is still not saved."""
        pg = self.console(lambda pg: seed_meeting(pg))
        first, other = h.slugify(h.GROUP1[0]), h.slugify(h.GROUP1[1])
        h.tab(pg, "roster")
        pg.wait_for_selector("#roster-table button[data-setgrp]")
        pg.evaluate("window.__store.fail('config/roster', 'unavailable', 'w')")
        self.half(pg, first)
        pg.wait_for_selector(self.LINE)
        pg.evaluate("window.__store.unfail('config/roster')")
        pg.wait_for_selector(f'#roster-table button[data-setgrp="2"][data-slug="{other}"]')
        self.half(pg, other)
        pg.wait_for_function("k => ((window.__store.get('config/roster') || {}).groups || {})[k] === '2'", arg=other)
        pg.wait_for_timeout(300)
        self.assertIn("Not saved: no connection", pg.inner_text(self.LINE))
        self.assertNotEqual(((h.get(pg, "config/roster") or {}).get("groups") or {}).get(first), "2")
        # The first person's category saved on a retry: now it goes.
        self.half(pg, first)
        pg.wait_for_function("k => ((window.__store.get('config/roster') || {}).groups || {})[k] === '2'", arg=first)
        pg.wait_for_selector(self.LINE, state="detached")

    def test_removing_another_ballot_leaves_the_line(self):
        """A ballot not removed stays counted: removing a different one does
        not take the line about it away; removing it on a retry does."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")
        first, other = h.slugify(h.GROUP1[0]), h.slugify(h.GROUP1[1])
        h.tab(pg, "results")
        pg.wait_for_selector(f"#rm-{first}")
        pg.evaluate("window.__store.failTx('unavailable', 1)")
        pg.click(f"#rm-{first}")
        pg.wait_for_selector(self.LINE)
        self.assertIsNotNone(h.get(pg, f"polls/p1/votes/{first}"))
        pg.wait_for_selector(f"#rm-{other}:not([disabled])")
        pg.click(f"#rm-{other}")
        pg.wait_for_function("k => !window.__store.get('polls/p1/votes/' + k)", arg=other)
        pg.wait_for_timeout(300)
        self.assertIn("Not saved: no connection", pg.inner_text(self.LINE))
        pg.wait_for_selector(f"#rm-{first}:not([disabled])")
        pg.click(f"#rm-{first}")
        pg.wait_for_function("k => !window.__store.get('polls/p1/votes/' + k)", arg=first)
        pg.wait_for_selector(self.LINE, state="detached")

    def test_a_motion_added_on_a_retry_takes_the_line_away(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        pg.evaluate("window.__store.fail('polls', 'unavailable', 'w')")
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.fill("#new-motion", "Motion to approve the winter schedule.")
        pg.click("#add-motion")
        pg.wait_for_selector(self.LINE)
        pg.evaluate("window.__store.unfail('polls')")
        pg.wait_for_timeout(500)
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).some(k => /^polls\\/[^/]+$/.test(k))")
        pg.wait_for_selector(self.LINE, state="detached")


class TestResultsPicker(Console):
    """F129, F130 (voting-23): the Results tab follows the motion just opened,
    says so when it shows another one while a motion is open, and its picker
    tells a re-vote, its original and repeat wordings apart."""

    def seed(self, pg, open_d1=False):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Adopt the holiday schedule.", order=0, number="1")
        if open_d1:
            seed_open(pg, "d1", ballots=h.GROUP1[3:5], meetingId="m1", order=1, text="Adopt the parking plan.", number="2")
        else:
            seed_motion(pg, "d1", "Adopt the parking plan.", order=1)

    def test_results_follows_opened_motion(self):
        pg = self.console(self.seed)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="view-results"][data-id="c1"]')
        self.assertIn("Adopt the holiday schedule.", pg.inner_text("#results-body h2"))
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        h.tab(pg, "results")
        pg.wait_for_selector("#r-close")
        self.assertEqual(pg.inner_text("#results-body h2"), "Adopt the parking plan.")
        self.assertEqual(pg.locator("#other-open").count(), 0)
        # Once it is seen open, the tab follows the open motion again: another
        # laptop closing it and opening the next one is followed, as before.
        self.assertEqual(pg.input_value("#results-selector .motion-select"), "")
        pg.evaluate("""() => {
            const d1 = window.__store.get('polls/d1');
            window.__store.set('polls/d1', { ...d1, status: 'closed', closedAt: d1.openedAt });
            window.__store.set('polls/d2', { text: 'Adopt the budget.', order: 2, status: 'open', voteCount: 0, archived: false,
              deleted: false, meetingId: 'm1', threshold: 'majority', number: '3', openedAt: d1.openedAt, createdAt: d1.openedAt, rule: d1.rule });
        }""")
        pg.wait_for_function("() => document.querySelector('#results-body h2').textContent === 'Adopt the budget.'")
        # The motion can show "Counting votes..." for a moment until its
        # ballots arrive; then Close voting is there.
        pg.wait_for_selector("#r-close")
        self.assertEqual(pg.locator("#r-close").count(), 1)

    def test_reopen_follows_too(self):
        pg = self.console(self.seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector .motion-select", "c1")
        pg.click("#r-open")
        pg.fill("#reopen-reason", "Counted too early.")
        pg.click("#reopen-go")
        pg.wait_for_function("() => window.__store.get('polls/c1').status === 'open'")
        pg.wait_for_selector("#r-close")
        self.assertEqual(pg.inner_text("#results-body h2"), "Adopt the holiday schedule.")
        pg.wait_for_function("() => document.querySelector('#results-selector .motion-select').value === ''")
        self.assertEqual(pg.locator("#other-open").count(), 0)

    def test_results_notice_when_other_motion_open(self):
        pg = self.console(lambda pg: self.seed(pg, open_d1=True))
        h.tab(pg, "results")
        pg.wait_for_selector("#r-close")
        self.assertEqual(pg.locator("#other-open").count(), 0)       # the open motion: no notice
        pg.select_option("#results-selector .motion-select", "c1")
        pg.wait_for_selector("#other-open")
        said = pg.inner_text("#other-open")
        self.assertIn("Another motion is open now: Motion 2, Adopt the parking plan.", said)
        self.assertEqual(pg.locator("#r-close").count(), 0)
        pg.click("#show-open")
        pg.wait_for_selector("#r-close")
        self.assertEqual(pg.inner_text("#results-body h2"), "Adopt the parking plan.")
        self.assertEqual(pg.locator("#other-open").count(), 0)
        self.assertEqual(pg.input_value("#results-selector .motion-select"), "")
        pg.wait_for_function("() => document.querySelectorAll('#voters-table td.who').length === 2")

    def test_results_picker_tells_twins_apart(self):
        same = "Adopt the holiday schedule."
        def seed(pg):
            seed_meeting(pg, mid="m0", status="closed", date="2026-09-15", title="September meeting")
            seed_closed_saved(pg, "o1", NOW - 900000, meetingId="m0", ballots=2, text=same, number="1")
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000), title="December meeting")
            seed_closed_saved(pg, "a1", NOW - 300000, meetingId="m1", ballots=2, text="Approve the minutes.", order=0, number="1")
            seed_closed_saved(pg, "c1", NOW - 200000, meetingId="m1", ballots=2, text=same, order=1, number="2", supersededBy="r1")
            seed_closed_saved(pg, "r1", NOW - 100000, meetingId="m1", ballots=3, text=same, order=1.5, number="3",
                              revoteOf="c1", revoteReason="Counted on the wrong list.")
            seed_motion(pg, "u1", "Election: ED site lead", order=2, revoteOf="x1",
                        revoteReason="Run-off: no option had more than half of the points.")
            seed_closed_saved(pg, "e1", NOW - 9000000, ballots=2, text=same)      # made before meetings
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-selector optgroup", state="attached")
        label = lambda pid: pg.eval_on_selector(f'#results-selector option[value="{pid}"]', "o => o.textContent")
        labels = [label(p) for p in ("o1", "c1", "r1", "e1")]
        self.assertEqual(len(set(labels)), 4, labels)
        self.assertTrue(label("c1").startswith("2 · Closed · "), label("c1"))
        self.assertIn("Replaced", label("c1"))
        self.assertTrue(label("r1").startswith("3 · Closed · "), label("r1"))
        self.assertTrue(label("r1").endswith("· Re-vote"), label("r1"))
        self.assertTrue(label("u1").endswith("· Run-off"), label("u1"))
        groups = pg.eval_on_selector_all("#results-selector optgroup", "els => els.map(e => e.label)")
        self.assertEqual(len(groups), 3, groups)
        self.assertIn("December meeting", groups[0])
        self.assertIn("September meeting", groups[1])
        self.assertEqual(groups[2], "Earlier motions")
        # Agenda order inside a meeting.
        ids = pg.eval_on_selector_all("#results-selector optgroup:first-of-type option", "els => els.map(e => e.value)")
        self.assertEqual(ids, ["a1", "c1", "r1", "u1"])
        pg.select_option("#results-selector .motion-select", "r1")
        head = pg.inner_text("#results-body .result-head")
        self.assertIn("Motion 3", head)
        self.assertIn("December meeting", head)
        pg.select_option("#results-selector .motion-select", "e1")
        self.assertNotIn("Motion", pg.inner_text("#results-body .result-head"))

    def test_picker_labels_are_escaped(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000), title='Q4 "<b>x</b>" & co')
            seed_motion(pg, "d1", "<img src=x onerror=window.__pwn=1>", order=0)
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-selector optgroup", state="attached")
        self.assertEqual(pg.eval_on_selector("#results-selector optgroup", "e => e.label").split(",")[0], 'Q4 "<b>x</b>" & co')
        self.assertIn("<img src=x", pg.eval_on_selector('#results-selector option[value="d1"]', "o => o.textContent"))
        pg.select_option("#results-selector .motion-select", "d1")
        self.assertIsNone(pg.evaluate("window.__pwn"))


class TestCatchUpQuiet(Base):
    def test_nothing_to_report_shows_no_card(self):
        from test_saved_results import seed_old_closed
        pg = self.page
        h.load_admin(pg, self.base)
        seed_old_closed(pg, "p1", h.GROUP1[:25])
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        wait_result(pg)
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        self.assertTrue(pg.is_hidden("#catchup-card"))
        self.assertNotIn("could have been changed", pg.inner_text("#console"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
