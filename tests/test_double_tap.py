"""Double taps on the console's buttons (voting-23, G19).

On slow Wi-Fi a button that saves is often tapped twice ("did it work?"). The
second tap must never land on what the first one drew in its place: Close
where Open was, End meeting where Start was, a second copy of a motion or
meeting. Buttons that save hold until the save settles (admin-state.js hold),
and Close (below quorum, before the ballots arrive, or just after Open) and
End meeting ask first.

Taps go through page.mouse at a fixed point, as a finger does, or as a forced
click on the button wherever it is now: Playwright's plain click() would wait
for a disabled button to come back. window.__store.latency(ms) slows the
stub's writes and transactions, as slow Wi-Fi does.
"""
import unittest

import harness as h
from test_meetings import Console, seed_meeting, seed_motion, TODAY
from test_saved_results import seed_open, NOW


class TestDoubleTap(Console):
    def asked(self, pg, answer=False):
        """Record every confirm() and answer it (False = Cancel)."""
        pg.evaluate("(a) => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return a; }; }", answer)

    def questions(self, pg):
        return pg.evaluate("() => window.__asked")

    def point(self, pg, sel):
        b = pg.locator(sel).bounding_box()
        return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

    def actions(self, pg):
        return [a for _, a in sorted((v["at"]["__ts"] if v.get("at") else 0, v["action"])
                                     for k, v in h.store(pg).items() if k.startswith("log/"))]

    # F23: Close sits where Open was.
    def test_double_tap_open_does_not_close(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "p1", "Motion to approve the winter schedule.")
        # A phone's width: Close is drawn right where Open was.
        self.page.set_viewport_size({"width": 390, "height": 844})
        pg = self.console(seed)
        self.asked(pg)
        pg.evaluate("window.__store.latency(300)")
        h.tab(pg, "motions")
        x, y = self.point(pg, '#motion-list button[data-act="open"][data-id="p1"]')
        pg.mouse.click(x, y)
        pg.wait_for_timeout(400)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(1500)
        p = h.get(pg, "polls/p1")
        self.assertEqual(p["status"], "open")
        self.assertNotIn("result", p)
        self.assertEqual(self.actions(pg), ["open"])
        # The second tap met a question about Close, and Cancel kept it open.
        q = self.questions(pg)
        self.assertEqual(len(q), 1, q)
        self.assertIn("Close voting on motion 1", q[0])

    def test_close_below_quorum_asks_first(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, meetingId="m1")
        pg = self.console(seed)
        self.asked(pg)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"][data-id="p1"]')
        pg.wait_for_timeout(500)
        q = self.questions(pg)
        self.assertEqual(len(q), 1, q)
        self.assertIn(f"Only 0 of the {h.QUORUM} needed for quorum have voted", q[0])
        self.assertIn("Close voting on motion 1 anyway?", q[0])
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")
        # OK closes it and saves the result.
        self.asked(pg, True)
        pg.wait_for_selector('#motion-list button[data-act="close"][data-id="p1"]:not([disabled])', timeout=3000)
        pg.click('#motion-list button[data-act="close"][data-id="p1"]')
        pg.wait_for_function("() => (window.__store.get('polls/p1').result || {}).outcome")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")
        self.assertEqual(len(self.questions(pg)), 1)

    def test_close_with_quorum_long_after_open_does_not_ask(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, ballots=h.GROUP1[:h.QUORUM], meetingId="m1")
        pg = self.console(seed)
        self.asked(pg)
        h.tab(pg, "results")
        pg.click("#r-close")
        pg.wait_for_function("() => (window.__store.get('polls/p1').result || {}).outcome === 'pass'")
        self.assertEqual(self.questions(pg), [])

    def test_close_while_the_count_is_hidden_asks_turnout_only(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, ballots=h.GROUP1[:3], meetingId="m1")
        pg = self.console(seed)
        self.asked(pg)
        h.tab(pg, "results")
        pg.click("#hide-live")
        pg.click("#r-close")
        pg.wait_for_timeout(300)
        q = self.questions(pg)
        self.assertEqual(len(q), 1, q)
        self.assertIn(f"Only 3 of the {h.QUORUM} needed", q[0])
        # Never the for and against split: the count is hidden on this screen.
        for word in ("favour", "against", "pass", "points"):
            self.assertNotIn(word, q[0].lower())
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    def test_close_before_the_ballots_arrive_asks(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, ballots=h.GROUP1[:h.QUORUM], meetingId="m1")
            pg.evaluate("window.__store.stall('polls/p1/votes')")
        pg = self.console(seed)
        self.asked(pg)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"][data-id="p1"]')
        pg.wait_for_timeout(300)
        q = self.questions(pg)
        self.assertEqual(len(q), 1, q)
        self.assertIn("have not reached this laptop", q[0])
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")
        pg.evaluate("window.__store.release('polls/p1/votes')")

    # F69: End meeting sits where Start was.
    def test_double_tap_start_meeting_does_not_end_it(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        self.asked(pg, True)          # even a chair who says yes to everything
        pg.evaluate("window.__store.latency(300)")
        h.tab(pg, "meeting")
        x, y = self.point(pg, "#meeting-start")
        pg.mouse.click(x, y)
        pg.wait_for_timeout(200)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(200)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(1000)
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "open")
        texts = [v.get("text", "") for k, v in h.store(pg).items() if k.startswith("log/")]
        self.assertFalse([t for t in texts if t.startswith("Meeting ended")], texts)
        self.assertEqual(self.questions(pg), [])
        # End comes back once the start has settled.
        pg.wait_for_selector("#meeting-end:not([disabled])", timeout=4000)

    # F89
    def test_double_click_add_motion_adds_one(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "p0", "Motion to approve last month's minutes.")
        pg = self.console(seed)
        pg.evaluate("window.__store.latency(300)")
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.fill("#new-motion", "Motion to approve the ultrasound rota.")
        pg.click("#add-motion")
        pg.wait_for_timeout(150)
        pg.click("#add-motion", force=True)
        pg.wait_for_timeout(1200)
        polls = [v for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("polls/") and k != "polls/p0"]
        self.assertEqual([p["text"] for p in polls], ["Motion to approve the ultrasound rota."])
        self.assertEqual(pg.input_value("#new-motion"), "")
        pg.wait_for_selector("#add-motion:not([disabled])", timeout=3000)

    def test_add_motion_refused_keeps_the_text(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000)))
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.evaluate("window.__store.fail('polls', 'permission-denied', 'w')")
        pg.fill("#new-motion", "Motion to approve the ultrasound rota.")
        pg.click("#add-motion")
        pg.wait_for_timeout(500)
        self.assertEqual(pg.input_value("#new-motion"), "Motion to approve the ultrasound rota.")
        pg.evaluate("window.__store.unfail('polls')")
        pg.wait_for_selector("#add-motion:not([disabled])", timeout=3000)

    def test_double_submit_add_meeting_adds_one(self):
        pg = self.console(lambda pg: seed_meeting(pg, "m0", title="November meeting", date="2026-11-20", status="closed",
                                                  startedAt=h.ts(NOW - 30 * 86400000), endedAt=h.ts(NOW - 30 * 86400000 + 3600000)))
        pg.evaluate("window.__store.latency(300)")
        h.tab(pg, "meeting")
        pg.click("#meeting-new")
        pg.fill("#meeting-new-title", "January ED meeting")
        x, y = self.point(pg, "#meeting-new-form button[type=submit]")
        pg.mouse.click(x, y)
        pg.wait_for_timeout(150)
        # The second click: on the same spot, and on the button wherever it is now.
        pg.mouse.click(x, y)
        pg.click("#meeting-new-form button[type=submit]", force=True, timeout=500)
        pg.wait_for_timeout(1500)
        new = {k.split("/")[1]: v for k, v in h.store(pg).items()
               if k.count("/") == 1 and k.startswith("meetings/") and k != "meetings/m0"}
        self.assertEqual([m["title"] for m in new.values()], ["January ED meeting"], new)
        self.assertEqual(list(new.values())[0]["date"], TODAY)
        mid = list(new)[0]
        # The next motion goes into the meeting the chair named.
        pg.evaluate("window.__store.latency(2)")
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.fill("#new-motion", "Motion to approve the January schedule.")
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).some(k => /^polls[/][^/]+$/.test(k))")
        p = [v for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("polls/")][0]
        self.assertEqual(p["meetingId"], mid)

    def test_add_meeting_keeps_what_was_typed_while_it_saves(self):
        pg = self.console(lambda pg: seed_meeting(pg, "m0", title="November meeting", date="2026-11-20", status="closed",
                                                  startedAt=h.ts(NOW - 30 * 86400000), endedAt=h.ts(NOW - 30 * 86400000 + 3600000)))
        pg.evaluate("window.__store.latency(600)")
        h.tab(pg, "meeting")
        pg.click("#meeting-new")
        pg.fill("#meeting-new-title", "January ED meeting")
        pg.click("#meeting-new-form button[type=submit]")
        pg.wait_for_timeout(100)
        # A redraw meanwhile (another laptop's change) never offers a fresh default form.
        pg.evaluate("window.__store.set('meetings/m0', { ...window.__store.get('meetings/m0'), notes: 'Changed elsewhere.' })")
        pg.wait_for_timeout(200)
        self.assertEqual(pg.input_value("#meeting-new-title"), "January ED meeting")
        self.assertTrue(pg.is_disabled("#meeting-new-form button[type=submit]"))
        self.assertIn("Adding", pg.inner_text("#meeting-new-form button[type=submit]"))


if __name__ == "__main__":
    unittest.main()
