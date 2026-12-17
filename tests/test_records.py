"""Records that say when they are incomplete (voting-23, G27), and records
that use the saved result (voting-23, G68 F415).

The records (Excel of everything, one meeting's Excel, Print) and Who voted
read every ballot, the attendance list and the change history from the
server. When a read cannot reach the server (the console laptop offline) or
is refused, they stop with a message and never build a file, or show "No
votes yet.", from a partial list.

A closed motion's saved result is the record: all four outputs (Export >
Download Excel, Export > Print all, the meeting's Excel and the meeting's
Print) show it, never a fresh count of the ballots on hand.
"""
import io
import unittest
import zipfile

import harness as h
from test_meetings import Console, seed_meeting, seed_motion
from test_saved_results import NOW, roster_locked
from test_voter_board import seed_closed_saved


def seed_unseen_ballots(pg, pid="c1", ballots=3, **extra):
    """A closed motion whose ballots this laptop never read: its local copy is
    frozen empty before the ballots exist, so a cache read finds none."""
    pg.evaluate(f"window.__store.staleCache('polls/{pid}/votes')")
    seed_closed_saved(pg, pid, NOW - 60000, meetingId="m1", ballots=ballots, text="Approve the schedule", **extra)


class TestRecordsComplete(Console):
    allowed_errors = ("permission-denied", "unavailable")

    def toast_after(self, pg, click):
        pg.evaluate("document.querySelector('#toast').textContent = ''")
        downloads = []
        pg.on("download", lambda d: downloads.append(d))
        click()
        pg.wait_for_function("() => document.querySelector('#toast').textContent !== ''")
        pg.wait_for_timeout(300)
        return pg.text_content("#toast"), downloads

    def count_prints(self, pg):
        pg.evaluate("() => { window.__printed = 0; window.print = () => { window.__printed += 1; }; }")

    def test_offline_export_stops_instead_of_leaving_out_ballots(self):
        """F38: offline, Download Excel and the meeting's Excel stop with a
        message. Before, both were built from the laptop's empty copy and said
        "Records downloaded."."""
        pg = self.console(lambda pg: (seed_meeting(pg, date="2026-11-20"), seed_unseen_ballots(pg)))
        h.tab(pg, "results")
        pg.evaluate("window.__store.offline(true)")
        def all_records():
            pg.click("#export-menu summary")
            pg.click("#export-all")
        msg, got = self.toast_after(pg, all_records)
        self.assertIn("Could not export", msg)
        self.assertEqual(got, [])
        msg, got = self.toast_after(pg, lambda: pg.click("#meeting-export"))
        self.assertIn("Could not export", msg)
        self.assertEqual(got, [])
        self.count_prints(pg)
        msg, _ = self.toast_after(pg, lambda: pg.click("#meeting-print"))
        self.assertIn("Could not", msg)
        self.assertEqual(pg.evaluate("window.__printed"), 0)
        # Back online, the file has every ballot.
        pg.evaluate("window.__store.offline(false)")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        rows = h.sheet_rows(zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes())), 3)
        self.assertEqual(len(rows) - 1, 3)

    def test_closed_ballots_offline_are_not_kept_empty(self):
        """F38: Who voted for a closed motion, read while offline, never says
        "No votes yet." and fills in once the connection is back (it tries
        again after 10 seconds). Before, the empty list was kept all session."""
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            seed_unseen_ballots(pg)
            pg.evaluate("window.__store.stall('polls/c1/votes')")   # the read is on its way when the Wi-Fi drops
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.evaluate("window.__store.offline(true)")
        pg.evaluate("window.__store.release('polls/c1/votes')")
        pg.wait_for_timeout(800)
        self.assertNotIn("No votes yet", pg.inner_text("#voters-card"))
        self.assertEqual(pg.inner_text("#voters-note"), "Loading ballots…")
        self.assertIn("Could not load the ballots", pg.text_content("#toast"))
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_function("() => document.querySelectorAll('#voters-table td.who').length === 3", timeout=15000)
        self.assertNotIn("No votes yet", pg.inner_text("#voters-card"))

    def test_meeting_export_marks_unsaved_result(self):
        """F38: a closed motion whose result is not saved yet says so in the
        meeting's Motions sheet, as the file of all records does."""
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            # Closed with a time and no result: the console waits 30 seconds
            # before saving it (another laptop may be saving it).
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Approve the schedule", result=None)
        pg = self.console(seed)
        h.tab(pg, "results")
        self.assertIsNone(h.get(pg, "polls/c1").get("result"))
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        rows = h.sheet_rows(zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes())), 2)
        head, row = rows[0], rows[1]
        self.assertIn("(result not saved yet)", row[head.index("Result")])

    def _ended_meeting(self, pg):
        seed_meeting(pg, date="2026-11-20", status="closed", endedAt=h.ts(NOW - 1000))
        seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Approve the schedule")
        who = h.GROUP1[0]
        h.seed(pg, f"meetings/m1/attendance/{h.slugify(who)}", {"name": who, "slug": h.slugify(who), "mode": "room", "by": "self", "at": h.ts(NOW)})
        h.seed(pg, "log/l1", {"action": "open", "meetingId": "m1", "pollId": "c1", "text": "Opened", "by": "Admin", "at": h.ts(NOW - 61000)})

    def test_meeting_export_stops_when_attendance_cannot_be_read(self):
        """F400: the meeting's Excel never says "Checked in 0" because the
        attendance list could not be read: it stops and names the list."""
        pg = self.console(self._ended_meeting)
        h.tab(pg, "results")
        pg.evaluate("window.__store.fail('meetings/m1/attendance', 'unavailable', 'r')")
        msg, got = self.toast_after(pg, lambda: pg.click("#meeting-export"))
        self.assertEqual(got, [])
        self.assertIn("Could not export: the attendance list could not be read.", msg)
        pg.evaluate("window.__store.unfail('meetings/m1/attendance')")
        with pg.expect_download():
            pg.click("#meeting-export")

    def test_meeting_export_stops_when_the_change_history_cannot_be_read(self):
        """F400: the same for the change history (an empty Changes sheet)."""
        pg = self.console(self._ended_meeting)
        h.tab(pg, "results")
        pg.evaluate("window.__store.fail('log', 'unavailable', 'r')")
        msg, got = self.toast_after(pg, lambda: pg.click("#meeting-export"))
        self.assertEqual(got, [])
        self.assertIn("Could not export: the change history could not be read.", msg)
        pg.evaluate("window.__store.unfail('log')")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        self.assertEqual(h.sheet_rows(z, 1)[[r[0] for r in h.sheet_rows(z, 1)].index("Checked in")][1], "1")
        self.assertGreaterEqual(len(h.sheet_rows(z, 5)) - 1, 1)

    def test_meeting_print_does_not_read_the_change_history(self):
        """F400: the printed minutes use no change history, so a failed
        history read does not stop them and none is read."""
        pg = self.console(self._ended_meeting)
        h.tab(pg, "results")
        pg.evaluate("window.__store.fail('log', 'unavailable', 'r')")
        self.count_prints(pg)
        pg.click("#meeting-print")
        pg.wait_for_timeout(1500)
        self.assertEqual(pg.evaluate("window.__printed"), 1)


class TestRecordsUseSavedResult(Console):
    """F415: before voting-23 no test ran Download Excel, Print all or the
    meeting's Print, so a change that counted closed motions again instead of
    using the saved result would have passed every test."""

    def seed(self, pg):
        seed_meeting(pg, date="2026-11-20", status="closed", endedAt=h.ts(NOW - 1000))
        # Saved as Passed, 30 to 0 points. The ballots on hand count as
        # 2 against (c1) or none at all (c2): a fresh count would say
        # "Did not pass" or "No ballots".
        seed_closed_saved(pg, "c1", NOW - 120000, order=0, meetingId="m1", text="Approve the schedule", voteCount=30)
        h.seed_ballots(pg, "c1", h.GROUP1[:2], choice="against")
        seed_closed_saved(pg, "c2", NOW - 60000, order=1, meetingId="m1", text="Approve the budget", voteCount=30)

    def print_sections(self, pg, click):
        pg.evaluate("() => { window.print = () => {}; const el = document.getElementById('printReport'); if (el) el.innerHTML = ''; }")
        click()
        pg.wait_for_selector("#printReport .pr-motion", state="attached")   # shown only when printing
        # Each motion's printed text, its points table as "Vote points votes" lines.
        return pg.evaluate("""() => [...document.querySelectorAll('#printReport .pr-motion')].map((s) => ({
            text: s.textContent.replace(/\\s+/g, ' '),
            table: [...s.querySelectorAll('tbody tr')].map((tr) => [...tr.cells].map((c) => c.textContent.trim()).join(' ')),
        }))""")

    def excel_motions(self, pg, click):
        with pg.expect_download() as dl:
            click()
        rows = h.sheet_rows(zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes())), 2)
        return [dict(zip(rows[0], r)) for r in rows[1:]]

    def assert_saved(self, where, text):
        self.assertIn("Passed", text, where)
        for wrong in ("Did not pass", "No ballots", "not saved"):
            self.assertNotIn(wrong, text, where)

    def test_records_use_the_saved_result_not_a_recount(self):
        pg = self.console(self.seed)
        h.tab(pg, "results")
        def menu(item):
            return lambda: (pg.click("#export-menu summary"), pg.click(item))
        for where, click in (("Download Excel", menu("#export-all")), ("meeting Excel", lambda: pg.click("#meeting-export"))):
            rows = self.excel_motions(pg, click)
            self.assertEqual([r["Motion"] for r in rows], ["Approve the schedule", "Approve the budget"], where)
            for r in rows:
                self.assert_saved(f"{where}: {r['Motion']}", r["Result"])
                self.assertEqual((r["In favour (pts)"], r["Against (pts)"]), ("30", "0"), where)
        for where, click in (("Print all", menu("#print-all")), ("meeting Print", lambda: pg.click("#meeting-print"))):
            sections = self.print_sections(pg, click)
            self.assertEqual(len(sections), 2, where)
            for sec in sections:
                self.assert_saved(f"{where}: {sec['text'][:40]}", sec["text"])
                self.assertEqual(sec["table"], ["In favour 30 30", "Against 0 0", "Abstain 0 0"], where)
        # The saved results were only read, never written again.
        for pid in ("c1", "c2"):
            self.assertEqual(h.get(pg, f"polls/{pid}")["result"]["weight"], {"favour": 30, "against": 0, "abstain": 0})


def toast_after(pg, click):
    """The toast a click leaves, and the files it downloads."""
    pg.evaluate("document.querySelector('#toast').textContent = ''")
    downloads = []
    pg.on("download", lambda d: downloads.append(d))
    click()
    pg.wait_for_function("() => document.querySelector('#toast').textContent !== ''")
    pg.wait_for_timeout(300)
    return pg.text_content("#toast"), downloads


class TestPaperBackupAndSharedComputer(Console):
    """voting-23 (G96). F429: a paper or show-of-hands backup can be counted
    with the weighted rule from the meeting's own records: its Excel has a
    Roster sheet (each person's category and points, as frozen when the
    meeting's last motion closed, else today's list) and the Attendance sheet
    gives a category to someone added by hand who has no ballot. F358: every
    download with names tells the chair to move it to OneDrive and, on a
    shared computer, delete it from Downloads."""

    def meeting_file(self, pg):
        h.tab(pg, "results")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        return zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))

    def add_by_hand(self, pg, who):
        h.seed(pg, f"meetings/m1/attendance/{h.slugify(who)}", {"name": who, "slug": h.slugify(who), "mode": "room", "by": "leadership", "at": h.ts(NOW)})

    def test_meeting_file_has_the_roster_frozen_at_the_last_close(self):
        moved, raised, late = h.GROUP2[0], h.COURTESY[0], h.GROUP2[1]
        def seed(pg):
            seed_meeting(pg, date="2026-11-20", status="closed", endedAt=h.ts(NOW - 1000))
            seed_closed_saved(pg, "c1", NOW - 120000, meetingId="m1", ballots=2, order=0, text="Approve the schedule")
            frozen = roster_locked()
            frozen[h.slugify(moved)] = "1"       # categories at the second close differ from today's list
            frozen[h.slugify(raised)] = "2"
            seed_closed_saved(pg, "c2", NOW - 60000, meetingId="m1", order=1, text="Approve the budget", lockedGroups=frozen)
            self.add_by_hand(pg, moved)          # checked in by Admin, never voted
            self.add_by_hand(pg, late)
        pg = self.console(seed)
        z = self.meeting_file(pg)
        self.assertIn('name="Roster"', z.read("xl/workbook.xml").decode())
        roster = h.sheet_rows(z, 6)
        self.assertEqual(roster[0], ["Name", "Category", "Points per vote"])
        by = {r[0]: r for r in roster[1:]}
        self.assertEqual(len(by), len(h.GROUP1) + len(h.GROUP2) + len(h.COURTESY))
        self.assertEqual(by[moved][1:], ["Full vote", "1"])
        self.assertEqual(by[raised][1:], ["Half vote", "0.5"])
        self.assertEqual(by[late][1:], ["Half vote", "0.5"])
        self.assertEqual(by[h.COURTESY[1]][1:], ["No vote", "0"])
        meeting = {r[0]: r[1] for r in h.sheet_rows(z, 1)}
        self.assertIn("as frozen when motion 2 closed", meeting["Roster sheet"])
        self.assertEqual(int(meeting["Eligible on the Roster sheet"]), h.ELIGIBLE + 1)
        self.assertEqual(int(meeting["Quorum on the Roster sheet"]), -(-(h.ELIGIBLE + 1) // 2))
        att = h.sheet_rows(z, 4)
        cat = att[0].index("Category")
        rows = {r[0]: r for r in att[1:]}
        self.assertEqual(rows[moved][cat], "Full vote")
        self.assertEqual(rows[late][cat], "Half vote")
        self.assertEqual(rows[h.GROUP1[0]][cat], "Full vote")   # a voter keeps the ballot's category

    def test_meeting_file_with_nothing_closed_uses_today_and_says_so(self):
        who = h.GROUP2[0]
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            seed_motion(pg, "d1", "Approve the schedule")
            self.add_by_hand(pg, who)
        pg = self.console(seed)
        z = self.meeting_file(pg)
        meeting = {r[0]: r[1] for r in h.sheet_rows(z, 1)}
        self.assertIn("as of today (no motion closed yet)", meeting["Roster sheet"])
        self.assertEqual(int(meeting["Eligible on the Roster sheet"]), h.ELIGIBLE)
        by = {r[0]: r for r in h.sheet_rows(z, 6)[1:]}
        self.assertEqual(by[who][1:], ["Half vote", "0.5"])
        att = h.sheet_rows(z, 4)
        self.assertEqual({r[0]: r for r in att[1:]}[who][att[0].index("Category")], "Half vote")

    def test_every_named_download_says_to_delete_it_on_a_shared_computer(self):
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Approve the schedule")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_function("() => document.querySelectorAll('#voters-table td.who').length === 3")
        def all_records():
            pg.click("#export-menu summary")
            pg.click("#export-all")
        for what, click in (("all records", all_records),
                            ("meeting", lambda: pg.click("#meeting-export")),
                            ("motion", lambda: pg.click("#export"))):
            msg, got = toast_after(pg, click)
            self.assertEqual(len(got), 1, what)
            self.assertEqual(msg, "Saved to Downloads. It has names and votes: move it to OneDrive, and on a shared computer delete it from Downloads.", what)
        h.tab(pg, "roster")
        msg, got = toast_after(pg, lambda: pg.click("#export-roster"))
        self.assertEqual(len(got), 1)
        self.assertEqual(msg, "Saved to Downloads. It has names and categories: move it to OneDrive, and on a shared computer delete it from Downloads.")


if __name__ == "__main__":
    unittest.main()
