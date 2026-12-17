"""The Trash (voting-22, G20).

Restore brings a motion or a meeting back as it was. A motion that is still
open never waits hidden in the Trash: Delete is not offered once it has a
vote (Close is the way out), and one an older page left there says so and can
be closed. A meeting in the Trash takes its motions with it, and the
projector never puts up an older verdict as if it were the latest.
"""
import unittest

import harness as h
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import seed_open, NOW
from test_voter_board import seed_closed_saved


def dialogs(pg, answers=()):
    """Record every dialog; answer them in turn (True = OK), then Cancel."""
    msgs, left = [], list(answers)
    pg.on("dialog", lambda d: (msgs.append(d.message), d.accept() if (left.pop(0) if left else False) else d.dismiss()))
    return msgs


def menu_items(pg, pid):
    return pg.evaluate("""(id) => [...document.querySelectorAll(`#motion-list details.row-more[data-id="${id}"] .menu-pop button`)]
        .map((b) => b.dataset.act)""", pid)


def toast_has(pg, words):
    pg.wait_for_function("(w) => document.querySelector('#toast').textContent.includes(w)", arg=words)


class TestRestore(Console):
    """Restore is pressed (F417): a broken Restore would otherwise ship unnoticed."""

    def test_restore_a_motion_from_the_trash(self):
        pg = self.console(lambda pg: seed_closed_saved(pg, "c1", NOW - 60000, text="Approve the schedule"))
        h.tab(pg, "motions")
        self.assertEqual(h.get(pg, "config/live")["lastClosedId"], "c1")
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "c1")
        pg.wait_for_function("() => window.__store.get('polls/c1').deleted === true")
        pg.wait_for_function("() => !(window.__store.get('config/live').results || {}).c1")
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="c1"]')
        pg.wait_for_function("() => window.__store.get('polls/c1').deleted === false")
        self.assertEqual([l["action"] for l in self.logs(pg) if l.get("pollId") == "c1"].count("restore"), 1)
        pg.wait_for_function("() => (window.__store.get('config/live').results || {}).c1")
        self.assertEqual(h.get(pg, "config/live")["lastClosedId"], "c1")
        self.assertEqual(h.get(pg, "config/live")["results"]["c1"]["result"]["outcome"], "pass")
        pg.wait_for_selector('#motion-list button[data-act="view-results"][data-id="c1"]')
        self.assertIsNone(pg.query_selector('#motion-list button[data-act="restore"]'))

    def test_restore_a_meeting_from_the_trash(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 60000), deleted=True, title="Wrong meeting")
            seed_closed_saved(pg, "c1", NOW - 120000, meetingId="m1", order=0)
            seed_motion(pg, "d1", "A draft", order=1)
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.click("#meeting-trash [data-m-restore]")
        pg.wait_for_function("() => window.__store.get('meetings/m1').deleted === false")
        toast_has(pg, "Meeting restored")
        logs = [l for l in self.logs(pg, "meeting") if l.get("meetingId") == "m1"]
        self.assertTrue(any(l["text"].startswith("Meeting restored") for l in logs), logs)
        pg.wait_for_function("() => document.querySelector('#meeting-trash').innerText.trim() === ''")
        pg.wait_for_function("() => document.querySelector('#meeting-card, #tab-meeting').innerText.includes('Wrong meeting')")
        # Its motions come back with it (F132): the draft is on its agenda with Open.
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list button[data-act="open"][data-id="d1"]')


class TestOpenNeverInTheTrash(Console):
    """F24: an open motion with a vote is closed, never hidden in the Trash."""

    def test_open_motion_with_a_vote_offers_no_delete(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, "p1", ballots=h.GROUP1[:2], meetingId="m1")
            seed_motion(pg, "d2", "Next item", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list button[data-act="close"][data-id="p1"]')
        self.assertNotIn("del", menu_items(pg, "p1"))
        self.assertIn("del", menu_items(pg, "d2"))

    def test_db_refuses_to_delete_an_open_motion_permanently(self):
        def seed(pg):
            seed_open(pg, "p3", ballots=h.GROUP1[:2], deleted=True, text="Wrong item")
        pg = self.console(seed)
        r = pg.evaluate("async () => { const m = await import('./js/db.js?v=' + window.__V); try { await m.purgePoll('p3'); return 'deleted'; } catch (e) { return e.why || String(e); } }")
        self.assertEqual(r, "open")
        self.assertIsNotNone(h.get(pg, "polls/p3"))
        self.assertEqual(len([k for k in h.store(pg) if k.startswith("polls/p3/votes/")]), 2)

    def test_trashed_open_motion_is_named_and_can_be_closed(self):
        """One an older page left open in the Trash with votes: the Trash says
        so and offers Close, and Open names it before closing it."""
        def seed(pg):
            seed_open(pg, "p3", ballots=h.GROUP1[:30], deleted=True, text="Wrong item")
            seed_motion(pg, "p2", "The right item", meeting=None, order=1)
        pg = self.console(seed, clock=True)
        h.tab(pg, "motions")
        row = pg.wait_for_selector('#motion-list .poll-item:has(button[data-act="close"][data-id="p3"])')
        self.assertIn("Still open", row.inner_text())
        self.assertIsNone(pg.query_selector('#motion-list button[data-act="purge"][data-id="p3"]'))
        msgs = dialogs(pg, [True])
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_function("() => window.__store.get('polls/p2').status === 'open'")
        self.assertTrue(any('A motion in the Trash is still open: "Wrong item"' in m for m in msgs), msgs)
        pg.wait_for_function("() => (window.__store.get('polls/p3') || {}).result")
        p3 = h.get(pg, "polls/p3")
        self.assertEqual((p3["status"], p3["deleted"]), ("closed", True))
        self.assertIsNone(h.get(pg, "config/live")["lastClosedId"])
        pg.clock.fast_forward(15000)
        pg.wait_for_timeout(300)
        self.assertNotIn("out of date", pg.inner_text("#banners"))

    def test_close_from_the_trash_saves_its_votes(self):
        pg = self.console(lambda pg: seed_open(pg, "p3", ballots=h.GROUP1[:30], deleted=True, text="Wrong item"))
        h.tab(pg, "motions")
        pg.evaluate("window.confirm = () => true")
        pg.click('#motion-list button[data-act="close"][data-id="p3"]')
        pg.wait_for_function("() => (window.__store.get('polls/p3') || {}).result")
        p3 = h.get(pg, "polls/p3")
        self.assertEqual((p3["status"], p3["deleted"], p3["result"]["totalVotes"]), ("closed", True, 30))
        self.assertIsNone(h.get(pg, "config/live")["lastClosedId"])

    def test_meeting_with_a_trashed_open_motion_cannot_be_trashed(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000))
            seed_open(pg, "p3", ballots=h.GROUP1[:2], deleted=True, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.evaluate("window.confirm = () => true")
        h.edit_meeting(pg)
        pg.click("#meeting-trash-btn")
        toast_has(pg, "Close the open motion first.")
        self.assertFalse(h.get(pg, "meetings/m1")["deleted"])

    def test_delete_refuses_when_an_amendment_is_being_voted(self):
        """Nothing goes to the Trash, not even part of the group."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "Main motion", order=0)
            seed_open(pg, "a1", ballots=h.GROUP1[:2], meetingId="m1", amends="d1", order=0)
            seed_motion(pg, "a2", "Second amendment", order=1, amends="d1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        msgs = dialogs(pg, [True, True])
        h.motion_act(pg, "del", "d1")
        toast_has(pg, "is open for voting. Close it first.")
        self.assertEqual(msgs, [])
        for pid in ("d1", "a1", "a2"):
            self.assertFalse(h.get(pg, f"polls/{pid}")["deleted"], pid)

    def test_delete_refuses_when_an_amendment_two_levels_down_is_being_voted(self):
        """F149 (G67): the amendment being voted is under an amendment. Delete
        on the main motion moves nothing, so the vote stays on phones, and
        Delete permanently is never offered for it."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "Main motion", order=0)
            seed_motion(pg, "a1", "Amendment", order=0, amends="d1")
            seed_open(pg, "a11", ballots=h.GROUP1[:3], meetingId="m1", amends="a1", order=0)
        pg = self.console(seed)
        h.tab(pg, "motions")
        msgs = dialogs(pg, [True, True])
        h.motion_act(pg, "del", "d1")
        toast_has(pg, "Amendment 1a.1 is open for voting. Close it first.")
        self.assertEqual(msgs, [])
        self.assertIsNone(pg.query_selector("#sheet[data-ask]:not(.hide)"))
        for pid in ("d1", "a1", "a11"):
            self.assertFalse(h.get(pg, f"polls/{pid}")["deleted"], pid)
        self.assertEqual(h.get(pg, "polls/a11")["status"], "open")
        self.assertEqual(len([k for k in h.store(pg) if k.startswith("polls/a11/votes/")]), 3)
        self.assertIsNone(pg.query_selector('#motion-list button[data-act="purge"]'))


class TestTrashedMeeting(Console):
    """F132: a meeting in the Trash takes its motions with it."""

    def test_trashed_meeting_hides_its_motions(self):
        def seed(pg):
            seed_meeting(pg, deleted=True, title="Wrong meeting")
            seed_meeting(pg, "m2", title="Right meeting")
            seed_motion(pg, "d1", "A draft of the trashed meeting", order=0)
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", order=1)
            seed_motion(pg, "e1", "Made before meetings", meeting=None, order=0)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click("#earlier-header")
        pg.wait_for_selector('#motion-list button[data-act="open"][data-id="e1"]')
        self.assertIsNone(pg.query_selector('#motion-list [data-id="d1"]'))
        self.assertIsNone(pg.query_selector('#motion-list [data-id="c1"]'))
        h.tab(pg, "results")
        opts = pg.evaluate("() => [...document.querySelectorAll('#results-selector option')].map((o) => o.value)")
        self.assertNotIn("d1", opts)
        self.assertNotIn("c1", opts)

    def test_open_motion_of_a_trashed_meeting_stays_listed(self):
        def seed(pg):
            seed_meeting(pg, deleted=True, status="closed", endedAt=h.ts(NOW - 1000))
            seed_open(pg, "p1", ballots=h.GROUP1[:2], meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        if not pg.query_selector('#motion-list button[data-act="close"][data-id="p1"]'):
            pg.click("#earlier-header")
        row = pg.wait_for_selector('#motion-list .poll-item:has(button[data-act="close"][data-id="p1"])')
        self.assertIn("Its meeting is in the Trash", row.inner_text())

    def test_meeting_trash_confirm_counts_its_motions(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000))
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", order=0)
            seed_motion(pg, "d1", "A draft", order=1)
        pg = self.console(seed)
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        msgs = dialogs(pg, [True])
        pg.click("#meeting-trash-btn")
        pg.wait_for_function("() => window.__store.get('meetings/m1').deleted === true")
        self.assertIn("Its 2 motions go with it (1 with a saved result)", msgs[0])
        pg.wait_for_selector("#meeting-trash li")
        self.assertIn("2 motions", pg.inner_text("#meeting-trash li"))
        self.assertFalse(h.get(pg, "polls/d1")["deleted"])          # the motions are not written
        pg.click("#meeting-trash [data-m-restore]")
        toast_has(pg, "Meeting restored with its 2 motions.")

    def test_open_refused_when_its_meeting_is_trashed(self):
        def seed(pg):
            seed_meeting(pg, deleted=True)
            seed_motion(pg, "d1", "A draft")
        pg = self.console(seed)
        pg.evaluate("async () => (await import('./js/admin-motions.js?v=' + window.__V)).motionAction('open', 'd1')")
        toast_has(pg, "Its meeting is in the Trash. Restore the meeting first.")
        self.assertEqual(h.get(pg, "polls/d1")["status"], "draft")

    def test_reopen_refused_when_its_meeting_is_trashed(self):
        def seed(pg):
            seed_meeting(pg, deleted=True, status="closed", endedAt=h.ts(NOW - 1000))
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")
        done = pg.evaluate("""async () => { const s = await import('./js/admin-state.js?v=' + window.__V);
            return s.R.reopenFlow('c1', 'A reason'); }""")
        self.assertIs(done, False)
        toast_has(pg, "Its meeting is in the Trash. Restore the meeting first.")
        self.assertEqual(h.get(pg, "polls/c1")["status"], "closed")


class TestProjectorWaits(Console):
    """F263: trash or archive the motion just voted, and the projector waits."""

    def test_trash_newest_result_projector_waits(self):
        def seed(pg):
            seed_closed_saved(pg, "c1", NOW - 120000, text="First", order=0)
            seed_closed_saved(pg, "c2", NOW - 60000, text="Second", order=1)
        pg = self.console(seed, clock=True)
        self.assertEqual(h.get(pg, "config/live")["lastClosedId"], "c2")
        h.tab(pg, "motions")
        msgs = dialogs(pg, [True])
        h.motion_act(pg, "del", "c2")
        pg.wait_for_function("() => window.__store.get('polls/c2').deleted === true")
        self.assertIn("The projector goes back to the QR code.", msgs[0])
        self.assertIsNone(h.get(pg, "config/live")["lastClosedId"])
        pg.clock.fast_forward(15000)
        pg.wait_for_timeout(300)
        self.assertNotIn("out of date", pg.inner_text("#banners"))
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="c2"]')
        pg.wait_for_function("() => window.__store.get('config/live').lastClosedId === 'c2'")

    def test_archive_of_a_saved_result_asks_first(self):
        def seed(pg):
            seed_closed_saved(pg, "c1", NOW - 120000, text="First", order=0)
            seed_closed_saved(pg, "c2", NOW - 60000, text="Second", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        msgs = dialogs(pg)
        h.motion_act(pg, "archive", "c2")
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn("projector", msgs[0])
        self.assertFalse(h.get(pg, "polls/c2")["archived"])
        self.assertEqual(h.get(pg, "config/live")["lastClosedId"], "c2")


if __name__ == "__main__":
    unittest.main()
