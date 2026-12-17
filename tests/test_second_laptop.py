"""A second console laptop a step behind, or offline (voting-22, G13).

Two laptops run the console in one meeting (the chair and a secretary). One of
them may not have heard of the other's change yet, or may have pressed a
button with no connection. Its change must never land on top of the other's:
no two motions open, no open vote archived, the voters' board never rewritten
from an older list, the voting rules never saved back over newer ones. The
console also says "No connection" whenever it goes offline after loading.
The database rules and the page code against the Firestore emulator are in
tests/rules/rules.results.test.mjs ("a laptop a step behind (G13)").
"""
import unittest

import harness as h
from base import Base
from test_saved_results import NOW
from test_voter_board import seed_closed_saved, build_board

NO_CONN = "No connection to the voting database"


def toast_has(pg, text):
    pg.wait_for_function("t => document.querySelector('#toast').textContent.includes(t)", arg=text)
    return pg.inner_text("#toast")


class TestSecondLaptop(Base):
    allowed_errors = ("unavailable", "permission-denied")

    def console(self, seed, clock=False):
        """Seed first (data exists before the console signs in), then unlock."""
        pg = self.page
        if clock:
            pg.clock.install()
        h.load_admin(pg, self.base)
        seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_function("() => window.__store.get('config/live') !== null && window.__store.get('config/history') !== null")
        pg.wait_for_timeout(300)
        return pg

    # ---- F17: an Open never waits offline, and never opens a second motion ----

    def test_console_says_no_connection_when_it_goes_offline_after_loading(self):
        pg = self.console(lambda pg: h.seed_poll(pg, pid="pd", status="draft", text="A draft"))
        self.assertNotIn(NO_CONN, pg.inner_text("#banners"))
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_function("t => document.querySelector('#banners').innerText.includes(t)", arg=NO_CONN)
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_function("t => !document.querySelector('#banners').innerText.includes(t)", arg=NO_CONN)

    def test_open_pressed_offline_is_never_saved_up_to_land_later(self):
        pg = self.console(lambda pg: h.seed_poll(pg, pid="pd", status="draft", text="A draft"))
        h.tab(pg, "motions")
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_function("t => document.querySelector('#banners').innerText.includes(t)", arg=NO_CONN)
        pg.click('#motion-list button[data-act="open"][data-id="pd"]')
        self.assertEqual(toast_has(pg, "no connection"), "Not saved: no connection. Try again.")
        self.assertEqual(pg.evaluate("window.__store.pending()"), 0)
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_timeout(500)
        self.assertEqual(h.get(pg, "polls/pd")["status"], "draft")
        self.assertIsNone(h.get(pg, "config/live")["open"])

    def test_open_is_refused_when_another_laptop_opened_a_motion_this_one_has_not_heard_of(self):
        pg = self.console(lambda pg: (h.seed_poll(pg, pid="p1", status="draft", text="First draft"),
                                      h.seed_poll(pg, pid="p2", status="draft", text="Second draft", order=1)))
        h.tab(pg, "motions")
        # this laptop stops hearing about the motions; the other laptop opens p2
        pg.evaluate("window.__store.mute('polls')")
        h.seed_poll(pg, pid="p2", status="open", text="Second draft", order=1)
        build_board(pg)
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "p2")
        pg.click('#motion-list button[data-act="open"][data-id="p1"]')
        self.assertEqual(toast_has(pg, "another laptop"), "Not opened: another laptop has a motion open. Close it first.")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "draft")
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "p2")
        pg.evaluate("window.__store.unmute('polls')")

    def test_open_goes_ahead_when_the_board_names_a_motion_already_closed(self):
        pg = self.console(lambda pg: (seed_closed_saved(pg, "c0", NOW - 120000),
                                      h.seed_poll(pg, pid="p1", status="draft", text="Next draft", order=1)))
        live = h.get(pg, "config/live")
        live["open"] = {"id": "c0", "text": "Motion c0"}     # a board a step behind
        h.seed(pg, "config/live", live)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="p1"]')
        pg.wait_for_function("() => (window.__store.get('config/live').open || {}).id === 'p1'")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    # ---- F403: a late Archive or Delete never lands on an open vote ----

    def test_late_archive_or_delete_of_a_draft_opened_meanwhile_is_refused(self):
        pg = self.console(lambda pg: h.seed_poll(pg, pid="pd", status="draft", text="A draft"))
        h.tab(pg, "motions")
        pg.evaluate("window.__store.mute('polls')")
        # the chair's laptop opens pd and votes come in; this laptop has not heard
        h.seed_poll(pg, pid="pd", status="open", text="A draft", vote_count=5)
        build_board(pg)
        h.motion_act(pg, "archive", "pd")
        self.assertEqual(toast_has(pg, "another laptop"), "Not done: another laptop changed this motion a moment ago.")
        pg.evaluate("document.querySelector('#toast').textContent = ''")
        pg.once("dialog", lambda d: d.accept())
        h.motion_act(pg, "del", "pd")
        self.assertEqual(toast_has(pg, "another laptop"), "Not done: another laptop changed this motion a moment ago.")
        p = h.get(pg, "polls/pd")
        self.assertEqual((p["status"], p["archived"], p["deleted"]), ("open", False, False))
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "pd")
        self.assertEqual([k for k, v in h.store(pg).items() if k.startswith("log/") and v.get("action") in ("archive", "trash")], [])
        pg.evaluate("window.__store.unmute('polls')")

    # ---- F26: Fix it never writes over a board another laptop just changed ----

    def test_fix_it_stands_down_when_the_board_changes_while_it_reads(self):
        pg = self.console(lambda pg: seed_closed_saved(pg, "c0", NOW - 120000), clock=True)
        live = h.get(pg, "config/live")
        live["results"]["c0"]["text"] = "Old wording from a laptop a second behind"
        h.seed(pg, "config/live", live)
        pg.clock.fast_forward(11000)
        pg.wait_for_selector("text=The voters' screen is out of date.")
        pg.clock.fast_forward(31000)          # the 30-second cap since the load heal
        # Fix it reads the board, then the motions and meetings: while it reads
        # the meetings, another laptop changes the board.
        pg.evaluate("window.__store.stall('meetings')")
        pg.click('#banners [data-fix="board"]')
        pg.wait_for_timeout(200)
        other = {**h.get(pg, "config/live"), "changedAt": h.ts(NOW + 5000)}
        other["results"]["c0"]["text"] = "Written by the other laptop"
        h.seed(pg, "config/live", other)
        pg.evaluate("window.__store.release('meetings')")
        self.assertEqual(toast_has(pg, "board changed"), "The board changed on another laptop. Check again in a moment.")
        self.assertEqual(h.get(pg, "config/live")["results"]["c0"]["text"], "Written by the other laptop")

    def test_console_load_heal_never_takes_off_a_motion_opened_on_the_server(self):
        """The heal on load builds from the motions read from the server, not
        from the console's own list (which may be a step behind)."""
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed_poll(pg, pid="p1", status="draft", text="A draft")
        h.seed(pg, "config/live", {"v": 2, "meeting": None, "open": None, "results": {}, "lastClosedId": None})
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_function("() => window.__store.get('config/history') !== null")
        pg.wait_for_timeout(300)
        pg.evaluate("window.__store.mute('polls')")
        h.seed_poll(pg, pid="p1", status="open", text="A draft")       # another laptop opens it
        build_board(pg)
        pg.evaluate("async () => { const db = await import('./js/db.js?v=' + window.__V); await db.healBoard({ force: true }); }")
        self.assertEqual(h.get(pg, "config/live")["open"]["id"], "p1")
        pg.evaluate("window.__store.unmute('polls')")

    # ---- F146: Save in Settings never undoes another laptop's change ----

    def settings(self, **kw):
        s = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "majority",
             "tieRule": "tie", "checkIn": True, "retentionYears": 7, "updatedAt": h.ts(NOW - 60000)}
        s.update(kw)
        return s

    def test_settings_save_from_an_out_of_date_form_is_refused(self):
        pg = self.console(lambda pg: h.seed(pg, "config/settings", self.settings()))
        pg.on("dialog", lambda d: d.accept())          # Save lists the changes and asks (voting-23)
        pg.click("#open-settings")
        pg.fill("#keep-years", "9")                    # an edit on this laptop
        # another laptop saves quorum 60 and two-thirds
        h.seed(pg, "config/settings", self.settings(quorumPercent=60, threshold="twoThirds", updatedAt=h.ts(NOW - 1000)))
        pg.wait_for_timeout(200)
        pg.click("#settings-save")
        self.assertEqual(toast_has(pg, "another laptop"),
                         "Not saved: another laptop changed the voting rules. The form now shows them. Make your change again.")
        st = h.get(pg, "config/settings")
        self.assertEqual((st["quorumPercent"], st["threshold"], st["retentionYears"]), (60, "twoThirds", 7))
        self.assertEqual(pg.input_value("#q-pct"), "60")
        self.assertEqual(pg.input_value("#threshold"), "twoThirds")
        # made again from the form as it is now: saved
        pg.fill("#keep-years", "9")
        pg.click("#settings-save")
        toast_has(pg, "Saved.")
        st = h.get(pg, "config/settings")
        self.assertEqual((st["quorumPercent"], st["threshold"], st["retentionYears"]), (60, "twoThirds", 9))
        # and a second change right after the first is not taken for another laptop's
        pg.wait_for_timeout(200)
        pg.fill("#keep-years", "10")
        pg.click("#settings-save")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.startsWith('Saved.')")
        self.assertEqual(h.get(pg, "config/settings")["retentionYears"], 10)

    def test_settings_save_waits_for_the_saved_settings(self):
        pg = self.page
        h.load_admin(pg, self.base)
        h.seed(pg, "config/settings", self.settings(quorumPercent=60))
        pg.evaluate("window.__store.stall('config/settings')")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.click("#open-settings")
        pg.fill("#keep-years", "9")
        pg.click("#settings-save")
        self.assertEqual(toast_has(pg, "Still loading"), "Still loading the voting rules. Try again in a moment.")
        self.assertEqual(h.get(pg, "config/settings")["quorumPercent"], 60)
        pg.evaluate("window.__store.release('config/settings')")

    # ---- F336: a results entry with no wording is never shown ----

    def test_results_entry_without_text_is_not_shown_on_phones_or_the_projector(self):
        pg = self.voter()
        seed_closed_saved(pg, "c0", NOW - 120000)
        build_board(pg)
        live = h.get(pg, "config/live")
        live["results"]["x"] = {"number": "2", "pos": 1}      # a part-entry from a laptop a step behind
        h.seed(pg, "config/live", live)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("text=Motion c0")
        text = pg.inner_text("#app")
        self.assertNotIn("undefined", text)
        self.assertNotIn("Counting votes", text)

    def test_projector_never_shows_a_results_entry_without_text(self):
        pg = self.page
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_screen(pg, self.base)
        seed_closed_saved(pg, "c0", NOW - 120000)
        build_board(pg)
        live = h.get(pg, "config/live")
        live["results"]["x"] = {"number": "2", "pos": 1}      # the latest closed one, as a part-entry
        live["lastClosedId"] = "x"
        h.seed(pg, "config/live", live)
        pg.wait_for_selector(".screen-head")
        pg.wait_for_timeout(300)
        text = pg.inner_text("#screen")
        self.assertNotIn("undefined", text)
        self.assertNotIn("Counting votes", text)


if __name__ == "__main__":
    unittest.main()
