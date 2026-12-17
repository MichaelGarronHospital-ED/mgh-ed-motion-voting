"""Lost answers and overlapping saves (voting-22, G59).

Before the console says an action was refused or failed, it looks at what the
server already has. If what the chair wanted is already true (the change
landed and only its answer was lost, another laptop closed the motion a moment
earlier, or another save of the same result won), it says so and carries on:
End meeting, Open and Start finish what they set out to do.
"""
import unittest

import harness as h
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import seed_open, wait_result, NOW
from test_voter_board import seed_closed_saved


def watch(pg):
    """Keep every text the sheet's status line and the toast show from now on."""
    pg.evaluate("""() => {
      window.__said = { sheet: [], toast: [] };
      const keep = (sel, list) => new MutationObserver(() => list.push(document.querySelector(sel).textContent))
        .observe(document.querySelector(sel), { childList: true, characterData: true, subtree: true });
      keep('#sheet-status', window.__said.sheet);
      keep('#toast', window.__said.toast);
    }""")


def said(pg, what):
    return pg.evaluate("w => window.__said[w]", what)


def toast_has(pg, text):
    pg.wait_for_function("t => window.__said.toast.some((x) => x.includes(t))", arg=text)


class TestLostReplies(Console):
    allowed_errors = ("permission-denied", "unavailable")

    def open_meeting(self, pg):
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))

    # ---- F431: a batch that landed, whose copy sent again was refused ----
    def test_end_meeting_reports_success_when_a_resend_is_refused(self):
        """End meeting is a transaction since G70, so this batch case no longer
        reaches it; kept as a guard. The lost answer of End, Start and Trash
        is in test_end_meeting_reports_ended_when_its_answer_is_lost and the
        tests after it."""
        pg = self.console(self.open_meeting)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        watch(pg)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.applyThenFail('permission-denied')")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        toast_has(pg, "Meeting ended.")
        self.assertFalse([t for t in said(pg, "toast") if "refused" in t or "Not allowed" in t], said(pg, "toast"))
        self.assertEqual(len(self.logs(pg, "meeting")), 1)

    def test_revote_reports_success_when_a_resend_is_refused(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_closed_saved(pg, "c1", NOW - 600000, meetingId="m1", number="1")
        pg = self.console(seed)
        watch(pg)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "c1")
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Quorum was disputed.")
        pg.evaluate("window.__store.applyThenFail('permission-denied')")
        pg.click("#revote-go")
        toast_has(pg, "Re-vote ready")
        self.assertTrue(h.get(pg, "polls/c1").get("supersededBy"))
        self.assertFalse([t for t in said(pg, "toast") if "database update" in t or "refused" in t], said(pg, "toast"))

    def test_open_reports_success_when_its_answer_is_lost(self):
        """Open is a transaction (voting-22): Firebase runs it again after a lost
        answer, and that run sees the motion already open. Not "another laptop
        changed this motion": this laptop opened it."""
        def seed(pg):
            self.open_meeting(pg)
            seed_motion(pg, "d1", "Approve the winter schedule.")
        pg = self.console(seed)
        watch(pg)
        h.tab(pg, "motions")
        pg.evaluate("window.__store.loseReply()")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        toast_has(pg, "Motion opened.")
        self.assertEqual(h.get(pg, "polls/d1")["status"], "open")
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "d1")
        self.assertFalse([t for t in said(pg, "toast") if "Not done" in t], said(pg, "toast"))
        self.assertEqual(len(self.logs(pg, "open")), 1)

    # ---- F124: a close whose answer was lost ----
    def test_end_meeting_carries_on_when_the_close_answer_is_lost(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        watch(pg)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.loseReply()")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        p = wait_result(pg)
        self.assertEqual(p["status"], "closed")
        self.assertFalse([t for t in said(pg, "sheet") if "already closed" in t or "Could not" in t], said(pg, "sheet"))
        self.assertEqual(len(self.logs(pg, "close")), 1)

    def test_close_already_done_by_another_laptop_saves_and_says_so(self):
        """Another laptop closed the motion a moment before this one heard of it:
        the goal is reached, so its result is saved (or found saved), not
        "Could not close"."""
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        watch(pg)
        h.tab(pg, "results")
        pg.evaluate("window.__store.mute('polls')")      # this laptop has not heard yet
        pg.evaluate("""() => { const p = window.__store.get('polls/p1');
            window.__store.set('polls/p1', { ...p, status: 'closed', closedAt: window.__store.ts(Date.now()) });
            const b = window.__store.get('config/live');
            window.__store.set('config/live', { ...b, open: null, results: { ...(b.results || {}), p1: { id: 'p1', text: p.text, closedAt: window.__store.ts(Date.now()) } } }); }""")
        pg.click("#r-close")
        p = wait_result(pg)
        self.assertEqual(p["result"]["savedBy"], "close")
        toast_has(pg, "Result saved.")
        pg.evaluate("window.__store.unmute('polls')")
        self.assertTrue([t for t in said(pg, "sheet") if "already closed" in t], said(pg, "sheet"))
        self.assertFalse([t for t in said(pg, "sheet") if "Could not" in t], said(pg, "sheet"))

    # ---- F314: Try again finishes the outer action ----
    def test_end_meeting_finishes_after_try_again(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.offline(true)")
        pg.click("#meeting-end")
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Not closed')")
        pg.evaluate("window.__store.offline(false)")
        pg.click("#sheet-actions button:first-child")      # Try again
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        self.assertEqual(wait_result(pg)["status"], "closed")

    def test_end_meeting_cancelled_says_the_meeting_was_not_ended(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        watch(pg)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.offline(true)")
        pg.click("#meeting-end")
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Not closed')")
        pg.click("#sheet-actions button:nth-child(2)")     # Cancel
        toast_has(pg, "The meeting was not ended.")
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "open")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    def test_open_next_finishes_after_try_again(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:3], meetingId="m1", number="1")
            seed_motion(pg, "p2", "Approve the winter schedule.", order=1)
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")
        h.tab(pg, "motions")
        pg.evaluate("window.__store.offline(true)")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Not closed')")
        pg.evaluate("window.__store.offline(false)")
        pg.click("#sheet-actions button:first-child")      # Try again
        pg.wait_for_function("() => (window.__store.get('polls/p2') || {}).status === 'open'")
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "p2")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")

    def test_open_next_cancelled_says_it_was_not_opened(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_open(pg, ballots=h.GROUP1[:3], meetingId="m1", number="1")
            seed_motion(pg, "p2", "Approve the winter schedule.", order=1)
        pg = self.console(seed)
        watch(pg)
        pg.evaluate("window.confirm = () => true")
        h.tab(pg, "motions")
        pg.evaluate("window.__store.offline(true)")
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Not closed')")
        pg.click("#sheet-actions button:nth-child(2)")     # Cancel
        toast_has(pg, "Motion 2 was not opened. Press Open again.")
        self.assertEqual(h.get(pg, "polls/p2")["status"], "draft")

    # ---- F268: End meeting right after Open ----
    def test_end_meeting_right_after_open_waits_for_the_opening(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_motion(pg, "d1", "Approve the winter schedule.")
        pg = self.console(seed)
        watch(pg)
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        h.tab(pg, "motions")
        pg.evaluate("window.__store.holdTxRead('config/live')")      # the Open is on its way
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_timeout(200)
        # End asks first (voting-23), naming the vote still on its way.
        q = pg.evaluate("() => window.__asked")
        self.assertEqual(len(q), 1, q)
        self.assertIn("Voting on motion 1 closes now", q[0])
        pg.evaluate("window.__store.releaseTxRead('config/live')")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        p = wait_result(pg, "d1")
        self.assertEqual(p["status"], "closed")
        self.assertIsNone(h.get(pg, "config/live").get("open"))
        self.assertFalse([t for t in said(pg, "sheet") if "re-opened since" in t], said(pg, "sheet"))

    # ---- F447: a save slower than 20 s ----
    def test_slow_save_says_saved_when_it_lands(self):
        pg = self.console(lambda pg: seed_open(pg, ballots=h.GROUP1[:3]), clock=True)
        pg.evaluate("window.confirm = () => true")   # Close before the ballots arrive asks first (voting-23)
        watch(pg)
        h.tab(pg, "results")
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        pg.click("#r-close")
        pg.wait_for_function("() => window.__store.get('polls/p1').status === 'closed'")
        pg.clock.fast_forward(21000)
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Still saving')")
        self.assertNotIn("Try again", pg.inner_text("#sheet-actions"))
        self.assertNotIn("not saved", pg.inner_text("#sheet-status"))
        pg.evaluate("window.__store.release('polls/p1/votes')")
        wait_result(pg)
        toast_has(pg, "Result saved.")
        pg.wait_for_function("() => document.querySelector('#sheet').classList.contains('hide')")
        self.assertFalse([t for t in said(pg, "sheet") if "not saved" in t], said(pg, "sheet"))
        # one close and one save, never a second save
        self.assertEqual(pg.evaluate("window.__store.writePaths('polls/p1').filter((p) => p === 'polls/p1').length"), 2)

    def test_try_again_while_a_slow_save_runs_reuses_it(self):
        pg = self.console(lambda pg: seed_open(pg, ballots=h.GROUP1[:3]), clock=True)
        pg.evaluate("window.confirm = () => true")   # Close before the ballots arrive asks first (voting-23)
        watch(pg)
        h.tab(pg, "results")
        pg.evaluate("window.__store.stall('polls/p1/votes')")
        pg.click("#r-close")
        pg.wait_for_function("() => window.__store.get('polls/p1').status === 'closed'")
        pg.clock.fast_forward(21000)
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Still saving')")
        pg.click("#sheet-actions button:first-child")      # Hide this message
        # the Results card's "Save result now" while the first save still runs
        pg.evaluate("() => { import('./js/admin-state.js?v=' + window.__V).then((m) => { m.R.saveFlow('p1'); }); }")
        pg.wait_for_function("() => document.querySelector('#sheet-status').textContent.includes('Saving the result')")
        pg.evaluate("window.__store.release('polls/p1/votes')")
        wait_result(pg)
        toast_has(pg, "Result saved.")
        pg.wait_for_timeout(300)
        self.assertFalse([t for t in said(pg, "sheet") if "refused" in t or "not saved" in t], said(pg, "sheet"))
        self.assertEqual(pg.evaluate("window.__store.writePaths('polls/p1').filter((p) => p === 'polls/p1').length"), 2)

    # ---- F269: a re-vote refused because another laptop re-opened it ----
    def test_revote_after_another_laptop_reopened_says_so(self):
        def seed(pg):
            self.open_meeting(pg)
            seed_closed_saved(pg, "c1", NOW - 600000, meetingId="m1", number="1")
        pg = self.console(seed)
        watch(pg)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "c1")
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Quorum was disputed.")
        # Another laptop re-opens it; this one has not heard yet, and the rules
        # refuse its re-vote of a motion that is open again.
        pg.evaluate("window.__store.mute('polls')")
        pg.evaluate("""() => { const p = window.__store.get('polls/c1');
            const { result, ...rest } = p;
            window.__store.set('polls/c1', { ...rest, status: 'open', priorResults: [result], openedAt: window.__store.ts(Date.now()) }); }""")
        pg.evaluate("window.__store.fail('polls/c1', 'permission-denied', 'w')")
        pg.click("#revote-go")
        toast_has(pg, "re-opened on another laptop")
        pg.evaluate("window.__store.unmute('polls')")
        self.assertFalse([t for t in said(pg, "toast") if "database update" in t], said(pg, "toast"))

    # ---- G59 with G70: End, Start and Trash read the meeting on the server ----
    # They are transactions now: after a lost answer Firebase runs them again,
    # and that run finds the meeting already ended, started or in the Trash.
    # This laptop did it, so it says so, and the change history has one entry.
    def test_end_meeting_reports_ended_when_its_answer_is_lost(self):
        pg = self.console(self.open_meeting)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        watch(pg)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.loseReply()")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        toast_has(pg, "Meeting ended.")
        self.assertFalse([t for t in said(pg, "toast") if "another laptop" in t or "refused" in t], said(pg, "toast"))
        self.assertEqual(len(self.logs(pg, "meeting")), 1)

    def test_start_meeting_reports_started_when_its_answer_is_lost(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        watch(pg)
        h.tab(pg, "meeting")
        pg.evaluate("window.__store.loseReply()")
        pg.click("#meeting-start")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'open'")
        toast_has(pg, "Meeting started.")
        self.assertFalse([t for t in said(pg, "toast") if "another laptop" in t or "refused" in t], said(pg, "toast"))
        self.assertEqual(len(self.logs(pg, "meeting")), 1)

    def test_trash_meeting_logs_once_when_its_answer_is_lost(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        watch(pg)
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.evaluate("window.confirm = () => true")
        pg.evaluate("window.__store.loseReply()")
        pg.click("#meeting-trash-btn")
        pg.wait_for_function("() => window.__store.get('meetings/m1').deleted === true")
        toast_has(pg, "Meeting moved to Trash.")
        self.assertEqual(len(self.logs(pg, "meeting")), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
