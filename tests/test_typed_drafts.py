"""Typed details are kept until saved (voting-22, G70).

The secretary types the mover and seconder into an open motion's Details, or
the chair and notes into the meeting's Edit details, and does not press Save
details yet. Votes keep arriving and the console redraws: the typed text used
to vanish, the Details fold closed, and nothing warned. Now what is typed is
kept (admin-state.js drafts) until Save details or until it matches what is
stored, the form shows "Not saved yet", Log out and closing the tab ask first,
and the Meeting card stays current (status, Start or End, Trash) while focus
is in its form.

Made-up names only (never a name from js/roster.js).
"""
import unittest

import harness as h
from test_logout import wait_gate
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import seed_open, NOW


# A phone's first vote on the motion: a ballot, and voteCount up by one.
VOTE = """([pid, slug, name]) => {
  const st = window.__store, p = st.get('polls/' + pid);
  st.set('polls/' + pid + '/votes/' + slug, { name, slug, choice: 'favour', group: '1', weight: 1,
    flagged: false, submissionCount: 1, sessionIds: ['d-' + slug] });
  st.set('polls/' + pid, Object.assign({}, p, { voteCount: (p.voteCount || 0) + 1 }));
}"""
DETAILS = '#motion-list form[data-details="p1"]'


def start_elsewhere(pg, mid="m1"):
    """Another laptop starts the meeting: the meeting and the voters' board
    change together, as its startMeeting writes them."""
    pg.evaluate("""async (mid) => {
        const st = window.__store, now = Date.now();
        st.set('meetings/' + mid, Object.assign({}, st.get('meetings/' + mid), { status: 'open',
          startedAt: { __ts: now, seconds: Math.floor(now / 1000), nanoseconds: 0 } }));
        const b = await import('./js/board.js?v=' + window.__V);
        const all = st.dump();
        const list = (re) => Object.entries(all).filter(([k]) => re.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
        st.set('config/live', b.buildBoard(list(/^polls[/][^/]+$/), list(/^meetings[/][^/]+$/)));
    }""", mid)


class TestRowDetails(Console):
    def open_motion(self, **extra):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, meetingId="m1", **extra)
        pg = self.console(seed)
        h.tab(pg, "motions")
        return pg

    def test_row_details_typed_but_not_saved_survive_a_vote_arriving(self):
        pg = self.open_motion()
        pg.click('#motion-list .poll-item:has(button[data-id="p1"]) .details-fold summary')
        pg.fill(f"{DETAILS} input[name=mover]", "Pat Example")
        pg.fill(f"{DETAILS} input[name=seconder]", "Sam Sample")
        # The first vote locks the motion, so its row is drawn again.
        pg.evaluate(VOTE, ["p1", "voter-a", "Voter Alpha"])
        pg.wait_for_timeout(150)
        pg.evaluate("document.activeElement.blur()")       # click away
        pg.wait_for_function("() => document.querySelector('#motion-list .locknote')")
        pg.wait_for_timeout(300)
        self.assertTrue(pg.evaluate(f"document.querySelector('{DETAILS}').closest('details').open"))
        self.assertEqual(pg.input_value(f"{DETAILS} input[name=mover]"), "Pat Example")
        self.assertEqual(pg.input_value(f"{DETAILS} input[name=seconder]"), "Sam Sample")
        self.assertIn("Not saved yet", pg.inner_text(DETAILS))
        # Nothing was written behind her back.
        self.assertNotIn("mover", h.get(pg, "polls/p1"))
        pg.click(f"{DETAILS} button[type=submit]")
        pg.wait_for_function("() => window.__store.get('polls/p1').mover === 'Pat Example'")
        self.assertEqual(h.get(pg, "polls/p1")["seconder"], "Sam Sample")
        pg.wait_for_timeout(300)
        self.assertNotIn("Not saved yet", pg.inner_text("#motion-list"))
        # Saved: nothing left to ask about.
        self.assertFalse(pg.evaluate("async () => (await import('./js/admin-state.js?v=' + window.__V)).hasDrafts()"))

    def test_typing_back_what_is_stored_is_not_a_draft(self):
        pg = self.open_motion(mover="Pat Example")
        pg.click('#motion-list .poll-item:has(button[data-id="p1"]) .details-fold summary')
        pg.fill(f"{DETAILS} input[name=mover]", "Pat Exam")
        self.assertIn("Not saved yet", pg.inner_text(DETAILS))
        pg.fill(f"{DETAILS} input[name=mover]", "Pat Example")
        self.assertNotIn("Not saved yet", pg.inner_text(DETAILS))
        self.assertFalse(pg.evaluate("async () => (await import('./js/admin-state.js?v=' + window.__V)).hasDrafts()"))

    def test_close_becomes_usable_while_typing_in_details(self):
        # The opening is on its way to the server: Close waits for it.
        pg = self.open_motion(openedAt=None)
        close = '#motion-list button[data-act="close"][data-id="p1"]'
        self.assertTrue(pg.is_disabled(close))
        pg.click('#motion-list .poll-item:has(button[data-id="p1"]) .details-fold summary')
        pg.focus(f"{DETAILS} input[name=mover]")
        pg.keyboard.type("Pat")
        # The server confirms the opening while she types.
        pg.evaluate("() => { const st = window.__store; st.set('polls/p1', Object.assign({}, st.get('polls/p1'), { openedAt: { __ts: Date.now(), seconds: Math.floor(Date.now() / 1000), nanoseconds: 0 } })); }")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.evaluate("document.activeElement.name"), "mover")
        self.assertTrue(pg.is_enabled(close))
        self.assertEqual(pg.input_value(f"{DETAILS} input[name=mover]"), "Pat")


class TestMeetingDetails(Console):
    def test_meeting_notes_typed_but_not_saved_survive_a_tab_switch(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.fill("#meeting-notes", "Quorum reached at 12:10.")
        pg.fill("#meeting-chair", "Pat Example")
        h.tab(pg, "motions")
        pg.evaluate(VOTE, ["p1", "voter-a", "Voter Alpha"])
        pg.wait_for_timeout(300)
        h.tab(pg, "meeting")
        pg.wait_for_timeout(100)
        self.assertTrue(pg.is_visible("#meeting-form"))
        self.assertEqual(pg.input_value("#meeting-notes"), "Quorum reached at 12:10.")
        self.assertEqual(pg.input_value("#meeting-chair"), "Pat Example")
        self.assertIn("Not saved yet. Press Save details.", pg.inner_text("#meeting-card"))
        self.assertEqual(h.get(pg, "meetings/m1")["notes"], "")
        pg.click("#meeting-form button[type=submit]")
        pg.wait_for_function("() => window.__store.get('meetings/m1').notes === 'Quorum reached at 12:10.'")
        self.assertEqual(h.get(pg, "meetings/m1")["chair"], "Pat Example")
        pg.wait_for_timeout(300)
        self.assertNotIn("Not saved yet", pg.inner_text("#meeting-card"))

    def test_meeting_card_stays_current_while_typing_in_details(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.focus("#meeting-notes")
        pg.keyboard.type("Opening remarks")
        self.assertTrue(pg.is_visible("#meeting-start"))
        self.assertTrue(pg.is_visible("#meeting-trash-btn"))
        start_elsewhere(pg)
        pg.wait_for_selector("#meeting-end")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "meeting-notes")
        self.assertIn("Open", pg.inner_text("#meeting-card .meeting-status"))
        self.assertEqual(pg.locator("#meeting-start").count(), 0)
        self.assertEqual(pg.locator("#meeting-trash-btn").count(), 0)
        self.assertEqual(pg.input_value("#meeting-notes"), "Opening remarks")
        # End, drawn in place, works (it asks first, voting-23).
        pg.evaluate("window.confirm = () => true")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")

    def test_trash_pressed_on_a_card_a_step_behind_does_nothing(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.evaluate("window.confirm = () => true")
        pg.locator("#meeting-trash-btn").scroll_into_view_if_needed()
        box = pg.locator("#meeting-trash-btn").bounding_box()
        pg.mouse.move(box["x"] + 5, box["y"] + 5)
        pg.mouse.down()               # the redraw waits for the click (G63)
        start_elsewhere(pg)
        pg.wait_for_timeout(200)
        pg.mouse.up()
        pg.wait_for_timeout(600)
        self.assertFalse(h.get(pg, "meetings/m1")["deleted"])
        self.assertIn("started on another laptop", pg.inner_text("#toast"))

    def test_trash_start_and_end_check_the_meetings_current_state(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_meeting(pg, "m2", title="Earlier meeting", status="closed", startedAt=h.ts(NOW - 900000), endedAt=h.ts(NOW - 800000))
        pg = self.console(seed)
        logs = len(self.logs(pg, "meeting"))
        r = pg.evaluate("""async () => { const db = await import('./js/db.js?v=' + window.__V);
            let trash; try { await db.setMeetingDeleted('m1', true); trash = 'trashed'; } catch (e) { trash = e.why; }
            const start = await db.startMeeting('m1');
            const end = await db.endMeeting('m2');
            return { trash, start, end }; }""")
        self.assertEqual(r, {"trash": "meeting-open", "start": False, "end": False})
        self.assertFalse(h.get(pg, "meetings/m1")["deleted"])
        self.assertEqual(h.get(pg, "meetings/m1")["startedAt"]["__ts"], h.ts(NOW - 600000)["__ts"])
        self.assertEqual(h.get(pg, "meetings/m2")["endedAt"]["__ts"], h.ts(NOW - 800000)["__ts"])
        self.assertEqual(len(self.logs(pg, "meeting")), logs)

    def test_typed_attendance_name_survives_a_redraw(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000)))
        h.tab(pg, "meeting")
        pg.click("#att-add")
        pg.fill("#att-name", "Pat Exam")
        pg.check("#att-form input[value=remote]")
        pg.fill("#att-note", "Joined by phone")
        pg.evaluate("document.activeElement.blur()")
        h.seed(pg, "meetings/m1/attendance/someone-else", {"name": "Someone Else", "slug": "someone-else", "mode": "room", "at": h.ts(NOW)})
        pg.wait_for_selector("#attendance-card :text('Someone Else')")
        self.assertEqual(pg.input_value("#att-name"), "Pat Exam")
        self.assertEqual(pg.input_value("#att-note"), "Joined by phone")
        self.assertTrue(pg.is_checked("#att-form input[value=remote]"))


class TestAskBeforeLosingTypedDetails(Console):
    def test_unsaved_details_ask_before_log_out(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000)))
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.fill("#meeting-notes", "Minutes to follow.")
        h.by_hand(pg)
        pg.click("#logout")
        pg.wait_for_selector("#sheet:not(.hide)")
        self.assertEqual(pg.inner_text("#sheet-title"), "Log out?")
        self.assertIn("Details you typed are not saved yet.", pg.inner_text("#sheet-status"))
        self.assertEqual(pg.evaluate("document.activeElement.textContent"), "Stay")
        h.answer(pg, "Stay")
        pg.wait_for_timeout(300)
        self.assertIsNotNone(pg.evaluate("window.__auth.current()"))
        self.assertEqual(pg.input_value("#meeting-notes"), "Minutes to follow.")
        self.assertTrue(pg.is_enabled("#logout"))

    def test_closing_the_tab_asks_while_details_are_not_saved(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        unload = "() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; }"
        self.assertFalse(pg.evaluate(unload))
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.fill("#meeting-chair", "Pat Example")
        self.assertTrue(pg.evaluate(unload))

    def test_log_out_anyway_with_unsaved_details_asks_once(self):
        # "Log out anyway" is the answer: the reload that follows does not ask
        # again (the browser's own "changes may not be saved"), so the page
        # never stays signed out on "Logging out...".
        pg = self.console(lambda pg: seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000)))
        asked = []
        pg.on("dialog", lambda d: (asked.append(d.type), d.dismiss()))
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.fill("#meeting-notes", "Minutes to follow.")
        h.by_hand(pg)
        pg.click("#logout")
        h.answer(pg, "Log out anyway")
        wait_gate(pg)
        self.assertEqual(asked, [])
        self.assertIsNone(pg.evaluate("window.__auth.current()"))
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")


HAS_DRAFTS = "async () => (await import('./js/admin-state.js?v=' + window.__V)).hasDrafts()"


class TestOnlyFormsStillThereAsk(Console):
    """Typed details count as not saved only while their form can still be
    reached: a motion moved to the Trash, an Add amendment form replaced by
    another, or Add someone for a meeting no longer on screen does not keep
    Log out and closing the tab asking."""

    def test_details_of_a_motion_moved_to_the_trash_do_not_ask(self):
        def seed(pg):
            seed_meeting(pg, status="planned")
            seed_motion(pg, "d1", "A draft motion")
        pg = self.console(seed)
        asked = []
        pg.on("dialog", lambda d: (asked.append(d.type), d.accept()))
        h.tab(pg, "motions")
        pg.click('#motion-list .poll-item:has(button[data-id="d1"]) .details-fold summary')
        pg.fill('#motion-list form[data-details="d1"] input[name=mover]', "Pat Example")
        pg.evaluate("document.activeElement.blur()")
        self.assertTrue(pg.evaluate(HAS_DRAFTS))
        h.motion_act(pg, "del", "d1")
        pg.wait_for_function("() => window.__store.get('polls/d1').deleted === true")
        self.assertEqual(asked, ["confirm"])
        self.assertFalse(pg.evaluate(HAS_DRAFTS))
        pg.click("#logout")
        wait_gate(pg)
        self.assertEqual(asked, ["confirm"])          # no sheet, no browser question
        self.assertEqual(pg.inner_text("#gate-note"), "You are logged out.")

    def test_an_amendment_form_replaced_by_another_does_not_ask(self):
        def seed(pg):
            seed_meeting(pg, status="planned")
            seed_motion(pg, "a", "First motion", order=0)
            seed_motion(pg, "b", "Second motion", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        h.motion_act(pg, "amend", "a")
        pg.fill("#amend-a", "Strike the second clause.")
        pg.evaluate("document.activeElement.blur()")
        self.assertTrue(pg.evaluate(HAS_DRAFTS))
        h.motion_act(pg, "amend", "b")
        pg.wait_for_selector("#amend-b")
        self.assertEqual(pg.locator("#amend-a").count(), 0)
        self.assertFalse(pg.evaluate(HAS_DRAFTS))

    def test_add_someone_for_a_meeting_no_longer_shown_does_not_ask(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", status="open", startedAt=h.ts(NOW - 600000))
            seed_meeting(pg, "m2", title="Another", status="planned")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m1")
        pg.click("#att-add")
        pg.fill("#att-name", "Pat Exam")
        pg.evaluate("document.activeElement.blur()")
        self.assertTrue(pg.evaluate(HAS_DRAFTS))
        pg.select_option("#meeting-pick", "m2")
        pg.wait_for_timeout(300)
        self.assertNotEqual(pg.evaluate("(document.querySelector('#att-form') || {dataset: {}}).dataset.meeting"), "m1")
        self.assertFalse(pg.evaluate(HAS_DRAFTS))


if __name__ == "__main__":
    unittest.main()
