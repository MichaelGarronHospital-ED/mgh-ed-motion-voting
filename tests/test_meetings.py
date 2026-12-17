"""Meetings (voting upgrade step 4, V3) and agenda preparation (V6).

Motions belong to a meeting and are numbered 1, 2, 2a, 2a.1 on its agenda;
voters see the open (or last ended) meeting's title and results. Old motions
stay under "Earlier motions". A meeting can be exported (five sheets), and a
trashed meeting deleted permanently with a record kept in the change history.
"""
import datetime
import io
import time
import unittest
import zipfile
from zoneinfo import ZoneInfo

import harness as h
from base import Base
from test_saved_results import seed_open, wait_result, NOW
from test_voter_board import seed_closed_saved, build_board, saved_result

TODAY = time.strftime("%Y-%m-%d")


def seed_meeting(pg, mid="m1", title="ED department meeting", date=None, status="planned", **extra):
    """A meeting dated today unless said otherwise (the console asks about any other day)."""
    date = date or TODAY
    d = {"title": title, "date": date, "status": status, "chair": "", "notes": "", "checkIn": True,
         "archived": False, "deleted": False, "createdAt": h.ts(NOW - 99999)}
    d.update(extra)
    h.seed(pg, f"meetings/{mid}", d)


def seed_motion(pg, pid, text, order=0, meeting="m1", status="draft", **extra):
    d = {"text": text, "order": order, "status": status, "voteCount": 0, "archived": False, "deleted": False,
         "meetingId": meeting, "threshold": "majority", "createdAt": h.ts(NOW - 50000 + order)}
    d.update(extra)
    h.seed(pg, f"polls/{pid}", d)


class Console(Base):
    allowed_errors = ("permission-denied",)

    def console(self, seed=None, clock=False):
        pg = self.page
        if clock:
            pg.clock.install()
        h.load_admin(pg, self.base)
        if seed:
            seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_function("() => window.__store.get('config/live') !== null")
        pg.wait_for_timeout(300)
        return pg

    def logs(self, pg, action=None):
        return [v for k, v in h.store(pg).items() if k.startswith("log/") and (action is None or v["action"] == action)]

    def excel_numbers(self, pg, mid):
        """The meeting's Excel (records.js exportMeeting): {motion text: number}."""
        with pg.expect_download() as dl:
            pg.evaluate("async (m) => (await import('./js/records.js?v=' + window.__V)).exportMeeting(m)", mid)
        rows = h.sheet_rows(zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes())), 2)
        return {r[1]: r[0] for r in rows[1:]}

    def agree(self, pg, mid="m1"):
        """Kept numbers (voting-21): every place a motion's number shows says
        the same. The console's agenda rows, phones and the projector
        (config/live: the open motion and the meeting's results) and the
        meeting's Excel agree with count.js, no number is shown twice, and
        every saved number is the number shown. Returns {id: number}."""
        truth = pg.evaluate("""async (mid) => { const c = await import('./js/count.js?v=' + window.__V);
            const st = window.__store.dump();
            const polls = Object.entries(st).filter(([k]) => /^polls\\/[^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
            return c.agendaNumbers(polls.filter((p) => p.meetingId === mid)); }""", mid)
        self.assertEqual(len(set(truth.values())), len(truth), truth)
        for pid, n in truth.items():
            saved = h.get(pg, f"polls/{pid}").get("number")
            if saved:
                self.assertEqual(saved, n, f"{pid}: saved {saved}, shown {n}")
        rows = pg.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#motion-list .poll-item')]
            .filter((el) => el.querySelector('.agenda-num') && el.querySelector('[data-id]'))
            .map((el) => [el.querySelector('[data-id]').dataset.id, el.querySelector('.agenda-num').textContent]))""")
        for pid, n in rows.items():
            if pid in truth:
                self.assertEqual(n, truth[pid], f"console row {pid}")
        live = h.get(pg, "config/live") or {}
        if live.get("open") and live["open"]["id"] in truth:
            self.assertEqual(live["open"]["number"], truth[live["open"]["id"]], "phones: the open motion")
        for pid, e in (live.get("results") or {}).items():
            if pid in truth:
                self.assertEqual(e["number"], truth[pid], f"phones: result {pid}")
        texts = {k.split("/")[1]: v.get("text") for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("polls/")}
        excel = self.excel_numbers(pg, mid)
        self.assertEqual(excel, {texts[pid]: n for pid, n in truth.items()}, "the meeting's Excel")
        return truth


class TestMeetings(Console):
    def test_new_motion_without_a_meeting_creates_todays_meeting(self):
        pg = self.console()
        h.tab(pg, "motions")
        pg.fill("#new-motion", "Motion to approve the summer schedule.")
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).some(k => k.startsWith('meetings/'))")
        mid, m = [(k.split("/")[1], v) for k, v in h.store(pg).items() if k.startswith("meetings/")][0]
        self.assertEqual((m["title"], m["date"], m["status"]), ("ED department meeting", TODAY, "planned"))
        pg.wait_for_function("() => Object.entries(window.__store.dump()).some(([k, v]) => k.startsWith('polls/') && v.meetingId)")
        p = [v for k, v in h.store(pg).items() if k.startswith("polls/")][0]
        self.assertEqual(p["meetingId"], mid)
        pg.wait_for_timeout(200)
        self.assertIn("Agenda\nED department meeting", pg.inner_text("#agenda-header"))

    def test_start_and_end_meeting_record_times(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        h.tab(pg, "meeting")
        pg.click("#meeting-start")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'open'")
        m = h.get(pg, "meetings/m1")
        self.assertIsNotNone(m["startedAt"])
        pg.wait_for_function("() => (window.__store.get('config/live').meeting || {}).id === 'm1'")
        pg.wait_for_selector("#meeting-end")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        self.assertIsNotNone(h.get(pg, "meetings/m1")["endedAt"])
        self.assertEqual(h.get(pg, "config/live")["meeting"]["status"], "closed")
        self.assertEqual([l["text"] for l in self.logs(pg, "meeting")][-2:], ["Meeting started: ED department meeting", "Meeting ended: ED department meeting"])

    def test_end_meeting_closes_and_saves_the_open_motion(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        p = h.get(pg, "polls/p1")
        self.assertEqual(p["status"], "closed")
        self.assertEqual(p["result"]["outcome"], "pass")

    def test_history_failure_never_blocks_end_meeting(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_meeting(pg, "m0", title="Earlier meeting", date="2026-10-01", status="closed", endedAt=h.ts(NOW - 86400000 * 9))
            seed_closed_saved(pg, "c0", NOW - 86400000 * 9, meetingId="m0")
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
        pg.evaluate("window.__store.fail('config/history', 'permission-denied', 'w')")
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        p = h.get(pg, "polls/p1")
        self.assertIsNotNone(p["closedAt"])
        self.assertIsNotNone(p["result"]["savedAt"])

    # F69 (voting-23): End meeting asks first, naming the open vote and check-in.
    def test_end_meeting_asks_first_and_names_the_open_vote(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, ballots=h.GROUP1[:30], meetingId="m1")
        pg = self.console(seed)
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return false; }; }")
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_timeout(400)
        q = pg.evaluate("() => window.__asked")
        self.assertEqual(len(q), 1, q)
        self.assertIn("End ED department meeting", q[0])
        self.assertIn("Voting on motion 1 closes now and its result is saved.", q[0])
        self.assertIn("Phones can no longer check in.", q[0])
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "open")
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    def test_end_meeting_with_no_open_vote_says_only_check_in(self):
        pg = self.console(lambda pg: seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000)))
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        q = pg.evaluate("() => window.__asked")
        self.assertEqual(len(q), 1, q)
        self.assertNotIn("Voting on", q[0])
        self.assertIn("Phones can no longer check in.", q[0])

    def test_mover_seconder_notes_editable_after_close(self):
        def seed(pg):
            seed_meeting(pg)
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click("#motion-list .details-fold summary")
        pg.fill('#motion-list form[data-details="c1"] input[name=mover]', "Pat Example")
        pg.fill('#motion-list form[data-details="c1"] input[name=seconder]', "Sam Sample")
        pg.fill('#motion-list form[data-details="c1"] textarea[name=notes]', "Friendly amendment accepted.")
        pg.click('#motion-list form[data-details="c1"] button[type=submit]')
        pg.wait_for_function("() => window.__store.get('polls/c1').mover === 'Pat Example'")
        p = h.get(pg, "polls/c1")
        self.assertEqual((p["seconder"], p["notes"]), ("Sam Sample", "Friendly amendment accepted."))

    def test_old_motions_listed_under_earlier_motions(self):
        def seed(pg):
            seed_meeting(pg)
            h.seed_poll(pg, pid="old1", status="closed", text="An old motion")
            seed_motion(pg, "n1", "A motion on the agenda")
        pg = self.console(seed)
        h.tab(pg, "motions")
        text = pg.inner_text("#motion-list")
        self.assertIn("Earlier motions (before meetings)", text)
        self.assertNotIn("An old motion", text)                 # folded
        self.assertIn("A motion on the agenda", text)
        pg.click("#earlier-header")
        self.assertIn("An old motion", pg.inner_text("#motion-list"))
        pg.click('#motion-list button[data-act="move-to"][data-id="old1"]')
        pg.wait_for_function("() => window.__store.get('polls/old1').meetingId === 'm1'")

    def test_current_motion_auto_picks_latest_closed_by_time(self):
        def seed(pg):
            seed_closed_saved(pg, "late", NOW - 1000, text="Closed last", order=0)
            seed_closed_saved(pg, "early", NOW - 900000, text="Closed first", order=5)
        pg = self.console(seed)
        h.tab(pg, "results")
        self.assertIn("Closed last", pg.inner_text("#results-body"))

    def test_meeting_purge_removes_its_data_and_logs_it(self):
        def seed(pg):
            seed_meeting(pg, deleted=True, title="TEST, please ignore")
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3)
            seed_motion(pg, "d1", "A draft", order=1)
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.evaluate("window.confirm = () => true")
        pg.click("#meeting-trash [data-m-purge]")
        pg.wait_for_function("() => window.__store.get('meetings/m1') === null")
        keys = list(h.store(pg).keys())
        self.assertFalse([k for k in keys if k.startswith("polls/")])
        purges = self.logs(pg, "purge")
        self.assertEqual(len(purges), 3)                       # two motions and the meeting
        self.assertTrue(any("TEST, please ignore" in p.get("text", "") for p in purges))

    def test_meeting_with_an_open_motion_cannot_be_trashed_or_deleted(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000))
            seed_open(pg, ballots=[], meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.evaluate("window.confirm = () => true")
        h.edit_meeting(pg)
        pg.click("#meeting-trash-btn")
        pg.wait_for_selector("text=Close the open motion first.")
        self.assertFalse(h.get(pg, "meetings/m1")["deleted"])
        r = pg.evaluate("async () => { const m = await import('./js/db.js?v=' + window.__V); try { await m.purgeMeeting('m1'); return 'deleted'; } catch (e) { return e.why; } }")
        self.assertEqual(r, "open")
        self.assertIsNotNone(h.get(pg, "polls/p1"))

    def test_meeting_purge_trashes_motions_with_board_and_log(self):
        def seed(pg):
            seed_meeting(pg, status="closed", endedAt=h.ts(NOW - 1000), deleted=True)
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.evaluate("window.confirm = () => true")
        pg.click("#meeting-trash [data-m-purge]")
        pg.wait_for_function("() => window.__store.get('meetings/m1') === null")
        self.assertIn("trash", [l["action"] for l in self.logs(pg)])

    def test_meeting_export_has_five_sheets_and_saved_results(self):
        def seed(pg):
            seed_meeting(pg, chair="Pat Example", date="2026-11-20")
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, text="Approve the schedule", mover="Pat Example")
            who = h.GROUP1[1]                                  # one of the three voters
            h.seed(pg, f"meetings/m1/attendance/{h.slugify(who)}", {"name": who, "slug": h.slugify(who), "mode": "room", "by": "leadership", "at": h.ts(NOW)})
        pg = self.console(seed)
        h.tab(pg, "results")                                   # "Records of this meeting" is on Results
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        self.assertEqual(dl.value.suggested_filename, "motion-voting-2026-11-20-ed-department-meeting.xlsx")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        wb = z.read("xl/workbook.xml").decode()
        for name in ("Meeting", "Motions", "Ballots", "Attendance", "Changes"):
            self.assertIn(f'name="{name}"', wb)
        everything = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xml"))
        self.assertIn("Approve the schedule", everything)
        self.assertIn("Passed", everything)                      # the saved result's words
        self.assertIn("Pat Example", everything)
        self.assertIn("Voted, did not check in", everything)
        self.assertIn("In the room (added in the Admin console)", everything)   # stored as by: "leadership"
        self.assertNotIn("leadership", everything.lower())

    def test_meeting_export_names_quorum_and_the_two_thirds_rule_plainly(self):
        """F85, F380 (voting-23, G55): the Motions sheet has "Eligible who
        voted" and "Quorum needed" (never "30 of 24"), and a two-thirds
        motion's pass rule says abstentions are not counted. The printed
        minutes say "Quorum met: 30 voted, 24 needed"."""
        two = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "twoThirds", "tieRule": "tie"}
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            res = saved_result(30)
            res["rule"] = two
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=30, text="Approve the schedule", rule=two, result=res)
        pg = self.console(seed)
        h.tab(pg, "results")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        rows = h.sheet_rows(zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes())), 2)
        head, row = rows[0], rows[1]
        self.assertNotIn("Quorum", head)
        self.assertEqual((row[head.index("Eligible who voted")], row[head.index("Quorum needed")]), ("30", "24"))
        self.assertIn("At least two-thirds of the points for and against (abstentions not counted)", row[head.index("Pass rule")])
        self.assertNotIn("30 of 24", " ".join(row))
        pg.evaluate("window.print = () => {}")
        pg.evaluate("async () => (await import('./js/records.js?v=' + window.__V)).printMeeting('m1')")
        pg.wait_for_selector("#printReport .pr-motion", state="attached")   # shown only when printing
        printed = pg.text_content("#printReport")
        self.assertIn("Quorum met: 30 voted, 24 needed", printed)
        self.assertNotIn("30 of 24", printed)

    def test_all_records_file_named_with_the_local_date_in_the_evening(self):
        """voting-22: at 8:30 pm on Dec 12 in Toronto (01:30 on Dec 13 in
        UTC) the file of all records is named for Dec 12, the day the Summary
        sheet says it was exported, on a laptop in any zone."""
        for zone in ("America/Toronto", "Europe/London"):
            pg = self.browser.new_page(timezone_id=zone)
            h.wire(pg, self.errors)
            self.addCleanup(pg.close)
            pg.clock.install(time=datetime.datetime(2026, 12, 13, 1, 30, tzinfo=datetime.timezone.utc))
            h.open_admin(pg, self.base)
            pg.click("#export-menu summary")
            with pg.expect_download() as dl:
                pg.click("#export-all")
            self.assertEqual(dl.value.suggested_filename, "motion-voting-records-2026-12-12.xlsx", zone)

    def test_meeting_export_gives_no_opened_time_for_a_draft(self):
        """Fix round 11: a motion opened by mistake and moved to the Trash
        before its first vote is a draft again, and keeps its opening time
        (the rules keep a server time once written). Restored and never voted,
        the Excel leaves its Opened cell empty, as the console does, so the
        minutes never say it was opened."""
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            seed_closed_saved(pg, "c1", NOW - 60000, meetingId="m1", ballots=3, order=0, text="Approve the schedule")
            seed_motion(pg, "d2", "Opened by mistake", order=1, openedAt=h.ts(NOW - 30000))
        pg = self.console(seed)
        h.tab(pg, "results")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        rows = h.sheet_rows(z, 2)
        col = rows[0].index("Opened")
        by = {r[1]: r for r in rows[1:]}
        self.assertNotEqual(by["Approve the schedule"][col], "")
        self.assertEqual(by["Opened by mistake"][col], "")

    def test_opening_a_motion_starts_its_planned_meeting(self):
        """Planned meeting -> open -> close -> save: the board has the meeting and the entry."""
        def seed(pg):
            seed_meeting(pg)                              # planned
            seed_motion(pg, "n1", "Approve the schedule")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # Close just after Open, below quorum, asks first (voting-23)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="n1"]')
        pg.wait_for_function("() => window.__store.get('polls/n1').status === 'open'")
        m = h.get(pg, "meetings/m1")
        self.assertEqual(m["status"], "open")
        self.assertIsNotNone(m["startedAt"])
        live = h.get(pg, "config/live")
        self.assertEqual((live["meeting"]["id"], live["open"]["id"]), ("m1", "n1"))
        self.assertIn("Meeting started: ED department meeting", [l.get("text") for l in self.logs(pg, "meeting")])
        h.tab(pg, "results")
        pg.click("#r-close")
        pg.wait_for_function("() => (window.__store.get('polls/n1') || {}).result")
        pg.wait_for_timeout(200)
        self.assertTrue(h.get(pg, "config/live")["results"]["n1"]["result"])

    def test_new_planned_meeting_after_last_months_ended_one(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Last month", date=day(-30), status="closed", endedAt=h.ts(NOW - 30 * 86400000))
            seed_closed_saved(pg, "c0", NOW - 30 * 86400000, meetingId="m0")
            seed_meeting(pg, "m1", title="This month", date=TODAY)
            seed_motion(pg, "n1", "A new motion")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        self.assertEqual(h.get(pg, "config/live")["meeting"]["id"], "m0")   # the last one ended, until this one starts
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="n1"]')
        pg.wait_for_function("() => (window.__store.get('config/live').meeting || {}).id === 'm1'")
        h.tab(pg, "results")
        pg.click("#r-close")
        pg.wait_for_function("() => ((window.__store.get('config/live').results || {}).n1 || {}).result")
        live = h.get(pg, "config/live")
        self.assertNotIn("c0", live["results"])
        pg.wait_for_function("() => (window.__store.get('config/history').entries || []).some(e => e.id === 'c0')")

    def test_opening_in_a_planned_meeting_ends_the_other_open_one_first(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Running", status="open", startedAt=h.ts(NOW - 600000))
            seed_meeting(pg, "m1", title="Next")
            seed_motion(pg, "n1", "In the next meeting")
        pg = self.console(seed)
        pg.evaluate("window.confirm = () => true")
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m1")       # show the next meeting's agenda
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="n1"]')
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'open'")
        self.assertEqual(h.get(pg, "meetings/m0")["status"], "closed")

    def test_board_meeting_ignores_trashed_meetings(self):
        pg = self.page
        h.load_admin(pg, self.base)
        r = pg.evaluate("""async () => { const b = await import('./js/board.js?v=' + window.__V); const ts = window.__store.ts;
            const ms = [{ id: 'a', title: 'A', date: '2026-11-01', status: 'closed', endedAt: ts(5000), deleted: true },
                        { id: 'b', title: 'B', date: '2026-10-01', status: 'closed', endedAt: ts(4000) },
                        { id: 'c', title: 'C', date: '2026-12-01', status: 'open', archived: true }];
            return b.buildBoard([], ms).meeting.id; }""")
        self.assertEqual(r, "b")

    def test_reorder_and_meeting_rename_never_show_the_banner(self):
        """A reorder and a meeting rename keep the board in step on their own:
        no heal, no "out of date" banner. A voted motion may move on the
        agenda (voting-21): it keeps its saved number, and its own write
        patches the board. Two drafts swapping leave the board as it is."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "c1", NOW - 90000, meetingId="m1", order=0, text="First", number="1")
            seed_closed_saved(pg, "c2", NOW - 60000, meetingId="m1", order=1, text="Second", number="2")
            seed_motion(pg, "d3", "Draft three", order=2)
            seed_motion(pg, "d4", "Draft four", order=3)
        pg = self.console(seed, clock=True)
        live = h.get(pg, "config/live")
        h.tab(pg, "motions")
        # A voted motion moves down; its number stays.
        pg.click('#motion-list button[data-act="down"][data-id="c1"]')
        pg.wait_for_function("() => window.__store.get('polls/c1').order === 1 && window.__store.get('polls/c2').order === 0")
        pg.wait_for_timeout(200)
        self.assertEqual({k: v["number"] for k, v in h.get(pg, "config/live")["results"].items()}, {"c1": "1", "c2": "2"})
        writes = h.writes(pg, "config/live")
        live = h.get(pg, "config/live")
        # Two drafts below the voted motions swap; the board stays as it is.
        pg.click('#motion-list button[data-act="down"][data-id="d3"]')
        pg.wait_for_function("() => window.__store.get('polls/d3').order === 3 && window.__store.get('polls/d4').order === 2")
        pg.wait_for_timeout(200)
        self.assertEqual(h.writes(pg, "config/live"), writes)
        self.assertEqual(h.get(pg, "config/live")["results"], live["results"])
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.fill("#meeting-title", "ED meeting (renamed)")
        pg.click("#meeting-form button[type=submit]")
        pg.wait_for_function("() => window.__store.get('config/live').meeting.title === 'ED meeting (renamed)'")
        pg.clock.fast_forward(15000)
        pg.wait_for_timeout(300)
        self.assertNotIn("out of date", pg.inner_text("#banners"))
        self.assertEqual(h.writes(pg, "config/live") - writes, 1)     # the rename's patch, no heal
        self.assertEqual(h.get(pg, "config/live")["results"], live["results"])

    def test_page_on_rules_without_meetings_says_database_update(self):
        pg = self.page
        h.load_admin(pg, self.base)
        pg.evaluate("window.__store.fail('meetings', 'permission-denied', 'r')")
        h.seed_poll(pg, pid="pd", status="draft")
        h.unlock_admin(pg)
        pg.wait_for_selector("#banners .banner")
        self.assertIn("needs a database update", pg.inner_text("#banners"))
        self.assertIn("Open and Close are off until it is", pg.inner_text("#banners"))
        h.tab(pg, "motions")
        self.assertTrue(pg.is_disabled('#motion-list button[data-act="open"]'))

    def test_revote_of_an_ended_meetings_motion_goes_to_the_open_meeting(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Last month", date="2026-10-01", status="closed", endedAt=h.ts(NOW - 86400000))
            seed_meeting(pg, "m1", status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c0", NOW - 86400000 * 2, meetingId="m0")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "c0")
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Quorum was disputed.")
        pg.click("#revote-go")
        pg.wait_for_function("() => window.__store.get('polls/c0').supersededBy")
        self.assertEqual(h.get(pg, "polls/" + h.get(pg, "polls/c0")["supersededBy"])["meetingId"], "m1")


def day(n):
    """The local date n days from today, YYYY-MM-DD (so these tests work any day)."""
    return (datetime.date.today() + datetime.timedelta(days=n)).isoformat()


DAY_MS = 86400000


def today_at(ago, now=None):
    """A time ago ms before now (the clock when the test runs, not NOW from
    import), but never before midnight today in Toronto: a seed that must be
    today stays today when the run reaches just after midnight."""
    now = int(time.time() * 1000) if now is None else now
    zone = ZoneInfo(h.ED_TZ)
    midnight = datetime.datetime.fromtimestamp(now / 1000, zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int(midnight.timestamp() * 1000), now - ago)


class TestSeedTimes(unittest.TestCase):
    """Resume needs a meeting that started today in Toronto, so the Resume
    tests seed their times with today_at. Run just after midnight, a plain
    "ten minutes ago" falls on the day before and the button never shows."""

    def test_times_stay_inside_today_just_after_midnight(self):
        zone = ZoneInfo(h.ED_TZ)
        now = int(datetime.datetime(2026, 12, 16, 0, 5, tzinfo=zone).timestamp() * 1000)
        for ago in (600000, 900000, 300000, 200000):
            t = today_at(ago, now)
            self.assertEqual(datetime.datetime.fromtimestamp(t / 1000, zone).date(), datetime.date(2026, 12, 16))
            self.assertLessEqual(t, now)
        self.assertLess(today_at(900000, now), today_at(300000, now) + 1)   # order kept (or equal)

    def test_times_are_unchanged_later_in_the_day(self):
        now = int(datetime.datetime(2026, 12, 16, 14, 0, tzinfo=ZoneInfo(h.ED_TZ)).timestamp() * 1000)
        self.assertEqual(today_at(600000, now), now - 600000)


class TestMeetingByDate(Console):
    """The meeting on screen, and every write into a meeting, follow the date:
    a meeting left open, last month's ended one, next month's prepared one."""

    def dialogs(self, pg, answers=()):
        """Record every dialog; answer them in turn (True = OK), then Cancel."""
        msgs, left = [], list(answers)
        pg.on("dialog", lambda d: (msgs.append(d.message), d.accept() if (left.pop(0) if left else False) else d.dismiss()))
        return msgs

    def label(self, pg, mid):
        return pg.evaluate("""async (id) => { const s = await import('./js/admin-state.js?v=' + window.__V);
            const m = window.__store.get('meetings/' + id); return s.meetingLabel(m); }""", mid)

    def nice(self, pg, d):
        return pg.evaluate("async (d) => (await import('./js/admin-state.js?v=' + window.__V)).niceDate(d)", d)

    def meetings(self, pg):
        return {k.split("/")[1]: v for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("meetings/")}

    def add_motion(self, pg, text="Motion to approve the winter schedule."):
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        pg.fill("#new-motion", text)
        pg.click("#add-motion")

    # F16
    def test_meeting_left_open_from_an_earlier_day_is_flagged(self):
        pg = self.console(lambda pg: seed_meeting(pg, "old", title="November meeting", date=day(-30), status="open",
                                                  startedAt=h.ts(NOW - 30 * DAY_MS)))
        h.tab(pg, "meeting")
        old_date = self.nice(pg, day(-30))
        card = pg.inner_text("#meeting-card")
        self.assertIn(f"Still open from {old_date}. End it before today's meeting.", card)
        self.assertIn(old_date, card.split("Open since")[1])       # the day it started, not only a time
        msgs = self.dialogs(pg, [True])
        self.add_motion(pg)
        pg.wait_for_function("() => window.__store.get('meetings/old').status === 'closed'")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'Motion to approve the winter schedule.')")
        self.assertEqual(len(msgs), 1)
        self.assertIn(self.label(pg, "old"), msgs[0])
        self.assertIn("End it and start a meeting for today?", msgs[0])
        today = [k for k, v in self.meetings(pg).items() if v["date"] == TODAY]
        self.assertEqual(len(today), 1)
        p = [v for k, v in h.store(pg).items() if k.startswith("polls/") and v.get("text") == "Motion to approve the winter schedule."][0]
        self.assertEqual(p["meetingId"], today[0])

    def test_meeting_left_open_cancel_adds_nothing(self):
        pg = self.console(lambda pg: seed_meeting(pg, "old", date=day(-30), status="open", startedAt=h.ts(NOW - 30 * DAY_MS)))
        msgs = self.dialogs(pg)
        self.add_motion(pg)
        pg.wait_for_selector("text=Not added.")
        self.assertEqual(len(msgs), 1)
        self.assertEqual(h.get(pg, "meetings/old")["status"], "open")
        self.assertFalse([k for k in h.store(pg) if k.startswith("polls/")])

    def test_opening_a_draft_in_a_meeting_left_open_moves_it_to_today(self):
        def seed(pg):
            seed_meeting(pg, "old", date=day(-30), status="open", startedAt=h.ts(NOW - 30 * DAY_MS))
            seed_motion(pg, "d1", "Tabled last month", meeting="old")
            seed_motion(pg, "d1a", "Amendment to it", meeting="old", amends="d1")
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        self.assertIn("End it and start a meeting for today?", msgs[-1])
        new = h.get(pg, "polls/d1")["meetingId"]
        self.assertNotEqual(new, "old")
        self.assertEqual((h.get(pg, f"meetings/{new}")["date"], h.get(pg, f"meetings/{new}")["status"]), (TODAY, "open"))
        self.assertEqual(h.get(pg, "polls/d1a")["meetingId"], new)       # its amendment goes with it
        self.assertEqual(h.get(pg, "meetings/old")["status"], "closed")

    def test_opening_in_a_meeting_left_open_leaves_voted_motions_in_it(self):
        """Motion 1 and amendment 1a were voted yesterday in a meeting nobody
        ended; today the chair opens amendment 1b. Its group was voted there,
        so it opens there, after one question (voting-21: a group moves whole
        or not at all): yesterday's records keep every motion and result."""
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_closed_saved(pg, "c1", NOW - DAY_MS + 60000, meetingId="old", ballots=3, number="1")
            seed_closed_saved(pg, "c1a", NOW - DAY_MS + 30000, meetingId="old", ballots=3, amends="c1", number="1a")
            seed_motion(pg, "d1b", "Second amendment, not voted yet", order=1, meeting="old", amends="c1")
        pg = self.console(seed)
        before = {p: h.get(pg, f"polls/{p}")["result"] for p in ("c1", "c1a")}
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1b"]')
        pg.wait_for_function("() => window.__store.get('polls/d1b').status === 'open'")
        self.assertEqual(len(msgs), 2)                        # its motion was voted; then the meeting
        self.assertIn("a motion in this group was opened or voted in it", msgs[-1])
        self.assertEqual(h.get(pg, "polls/d1b")["meetingId"], "old")
        self.assertEqual(h.get(pg, "polls/d1b")["number"], "1b")
        for p in ("c1", "c1a"):
            self.assertEqual(h.get(pg, f"polls/{p}")["meetingId"], "old")
            self.assertEqual(h.get(pg, f"polls/{p}")["result"], before[p])
        self.assertEqual(self.logs(pg, "move"), [])
        self.assertEqual(len(self.meetings(pg)), 1)

    def numbers_in(self, pg, mid):
        return pg.evaluate("""async (mid) => { const c = await import('./js/count.js?v=' + window.__V);
            const st = window.__store.dump();
            const polls = Object.entries(st).filter(([k]) => /^polls\\/[^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
            return c.agendaNumbers(polls.filter((p) => p.meetingId === mid)); }""", mid)

    def test_opening_a_main_motion_whose_amendment_was_voted_keeps_them_together(self):
        """Yesterday: motion 1 voted, amendment 2a voted, motion 2 not voted
        yet, and End meeting forgotten. Today the chair opens motion 2. It
        stays in yesterday's meeting with its amendment (asked first), so
        yesterday's records keep 1, 2 and 2a as they were voted."""
        same = h.ts(NOW - DAY_MS)
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_closed_saved(pg, "zz1", NOW - DAY_MS + 30000, meetingId="old", ballots=3, order=0, createdAt=same, number="1")
            seed_motion(pg, "aa2", "Main motion, not voted yet", order=1, meeting="old", createdAt=same)
            seed_closed_saved(pg, "bb3", NOW - DAY_MS + 60000, meetingId="old", ballots=3, order=0, amends="aa2", createdAt=same, number="2a")
        pg = self.console(seed)
        before = self.numbers_in(pg, "old")
        self.assertEqual(before, {"zz1": "1", "aa2": "2", "bb3": "2a"})
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="aa2"]')
        pg.wait_for_function("() => window.__store.get('polls/aa2').status === 'open'")
        self.assertEqual(len(msgs), 2)
        self.assertIn("Amendment 2a passed. Is its change already in this motion's wording?", msgs[0])   # voting-22
        self.assertIn("a motion in this group was opened or voted in it", msgs[1])
        for p in ("zz1", "aa2", "bb3"):
            self.assertEqual(h.get(pg, f"polls/{p}")["meetingId"], "old")
        self.assertEqual(self.numbers_in(pg, "old"), before)
        self.assertEqual(h.get(pg, "polls/aa2")["number"], "2")
        self.assertEqual(self.logs(pg, "move"), [])
        self.assertEqual(h.get(pg, "meetings/old")["status"], "open")

    def test_opening_a_main_motion_whose_amendment_was_voted_cancel_does_nothing(self):
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_motion(pg, "d1", "Main motion, not voted yet", meeting="old")
            seed_closed_saved(pg, "c1a", NOW - DAY_MS + 30000, meetingId="old", ballots=3, amends="d1")
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True])   # yes, the passed amendment is in its wording (voting-22)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_timeout(400)
        self.assertEqual(len(msgs), 2)
        self.assertIn("a motion in this group was opened or voted in it", msgs[1])
        self.assertEqual(h.get(pg, "polls/d1")["status"], "draft")
        self.assertEqual(h.get(pg, "polls/d1")["meetingId"], "old")
        self.assertEqual(h.get(pg, "meetings/old")["status"], "open")
        self.assertEqual(len(self.meetings(pg)), 1)

    def test_an_all_draft_group_moves_to_today_and_yesterdays_numbers_hold(self):
        """Yesterday: motion 1 tabled (a draft), motion 2 voted, End meeting
        forgotten. Today the chair opens motion 1: nothing in its group was
        opened, so it moves to today's meeting and opens there as motion 1.
        Yesterday's voted motion 2 is still 2 in the earlier results and in
        that meeting's Excel (saved numbers are kept, voting-21)."""
        same = h.ts(NOW - DAY_MS)
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_motion(pg, "aa1", "Tabled yesterday", order=0, meeting="old", createdAt=same)
            seed_closed_saved(pg, "bb2", NOW - DAY_MS + 60000, meetingId="old", ballots=3, order=1, createdAt=same, number="2")
        pg = self.console(seed)
        self.assertEqual(self.numbers_in(pg, "old"), {"aa1": "1", "bb2": "2"})
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="aa1"]')
        pg.wait_for_function("() => window.__store.get('polls/aa1').status === 'open'")
        self.assertIn("This motion moves to today's meeting.", msgs[0])
        new = h.get(pg, "polls/aa1")["meetingId"]
        self.assertNotEqual(new, "old")
        self.assertEqual(h.get(pg, "polls/aa1")["number"], "1")
        self.assertEqual(self.numbers_in(pg, "old"), {"bb2": "2"})
        self.assertEqual([l.get("pollId") for l in self.logs(pg, "move")], ["aa1"])
        self.assertEqual(self.excel_numbers(pg, "old"), {"Motion bb2": "2"})

    def test_a_group_with_a_voted_member_opens_in_the_earlier_meeting(self):
        """Under voted motion 1, draft amendment 1a and voted amendment 1b,
        yesterday. Opening 1a asks once and opens it there: its group was
        voted in that meeting. Every number holds."""
        same = h.ts(NOW - DAY_MS)
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_closed_saved(pg, "c1", NOW - DAY_MS + 30000, meetingId="old", ballots=3, order=0, createdAt=same, number="1")
            seed_motion(pg, "d1a", "Amendment tabled yesterday", order=0, meeting="old", amends="c1", createdAt=same)
            seed_closed_saved(pg, "c1b", NOW - DAY_MS + 60000, meetingId="old", ballots=3, order=1, amends="c1", createdAt=same, number="1b")
        pg = self.console(seed)
        before = self.numbers_in(pg, "old")
        self.assertEqual(before, {"c1": "1", "d1a": "1a", "c1b": "1b"})
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1a"]')
        pg.wait_for_function("() => window.__store.get('polls/d1a').status === 'open'")
        self.assertEqual(len(msgs), 2)                        # its motion was voted; then the meeting
        self.assertIn("is still open from an earlier day, and a motion in this group was opened or voted in it. This motion opens there", msgs[-1])
        self.assertEqual(h.get(pg, "polls/d1a")["meetingId"], "old")
        self.assertEqual(h.get(pg, "polls/d1a")["number"], "1a")
        self.assertEqual(self.numbers_in(pg, "old"), before)
        self.assertEqual(self.logs(pg, "move"), [])

    def test_an_amendment_to_a_voted_motion_opens_with_it(self):
        """Yesterday's motion 1 was voted; its amendment 1a, not voted yet,
        stays with it in yesterday's meeting and opens there (voting-21:
        a group never leaves the meeting it was voted in). Phones say
        "Amendment to motion 1", and the records name motion 1."""
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_closed_saved(pg, "c1", NOW - DAY_MS + 60000, meetingId="old", ballots=3, number="1")
            seed_motion(pg, "d1a", "An amendment, not voted yet", order=0, meeting="old", amends="c1")
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True, True])
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1a"]')
        pg.wait_for_function("() => window.__store.get('polls/d1a').status === 'open'")
        self.assertEqual(len(msgs), 2)                        # its motion was voted; then the meeting
        self.assertEqual(h.get(pg, "polls/d1a")["meetingId"], "old")
        live = h.get(pg, "config/live")["open"]
        self.assertEqual((live["number"], live["amendsNumber"]), ("1a", "1"))
        with pg.expect_download() as dl:
            pg.evaluate("async () => (await import('./js/records.js?v=' + window.__V)).exportMeeting('old')")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        rows = h.sheet_rows(z, 2)
        col = rows[0].index("Amendment of")
        self.assertEqual([r[col] for r in rows[1:]], ["", "1"])

    def test_add_motion_in_a_meeting_left_open_names_the_open_vote(self):
        """A vote is open in a meeting left open from an earlier day. Add
        motion asks to end that meeting, and says first that this closes the
        vote and saves its result. Cancel changes nothing."""
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_open(pg, "o1", text="Being voted on", meetingId="old", order=0)
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        self.add_motion(pg, "A motion from the floor")
        pg.wait_for_selector("text=Not added.")
        self.assertEqual(len(msgs), 1)
        self.assertIn("its vote on item 1 is open", msgs[0])
        self.assertIn("closes that vote and saves its result", msgs[0])
        self.assertEqual(h.get(pg, "polls/o1")["status"], "open")
        self.assertEqual(h.get(pg, "meetings/old")["status"], "open")

    def test_opening_in_a_meeting_left_open_names_its_open_vote(self):
        """The same question when the chair opens a draft there that moves on
        to today: the open vote it closes is named."""
        def seed(pg):
            seed_meeting(pg, "old", date=day(-1), status="open", startedAt=h.ts(NOW - DAY_MS))
            seed_open(pg, "o1", text="Being voted on", meetingId="old", order=0)
            seed_motion(pg, "d2", "Not voted yet", order=1, meeting="old")
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d2"]')
        pg.wait_for_timeout(400)
        self.assertEqual(len(msgs), 1)
        self.assertIn("its vote on item 1 is open", msgs[0])
        self.assertIn("This motion moves to today's meeting.", msgs[0])
        self.assertEqual(h.get(pg, "polls/o1")["status"], "open")

    def test_meeting_started_today_but_dated_earlier_is_not_left_open(self):
        """A planned meeting dated yesterday, started today after the 'not
        today' question: it is today's live meeting. Open and Add motion work
        in it without asking to end it."""
        def seed(pg):
            seed_meeting(pg, "m1", date=day(-1))
            seed_motion(pg, "d1", "Approve the minutes", meeting="m1")
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True])
        h.tab(pg, "meeting")
        pg.click("#meeting-start")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'open' && window.__store.get('meetings/m1').startedAt")
        pg.wait_for_timeout(200)
        self.assertEqual(len(msgs), 1)
        self.assertIn("not today", msgs[0])
        self.assertNotIn("Still open from", pg.inner_text("#meeting-card"))
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        self.assertEqual(len(msgs), 1)                                 # nothing more was asked
        self.assertEqual(h.get(pg, "polls/d1")["meetingId"], "m1")
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "open")
        h.open_add_motion(pg)
        self.assertIn("Adds to " + self.label(pg, "m1"), pg.inner_text("#add-motion-card"))
        self.add_motion(pg, "A motion from the floor")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'A motion from the floor')")
        p = [v for v in h.store(pg).values() if v.get("text") == "A motion from the floor"][0]
        self.assertEqual(p["meetingId"], "m1")
        self.assertEqual(len(msgs), 1)
        self.assertEqual(len(self.meetings(pg)), 1)

    def test_meeting_running_past_midnight_stays_todays_meeting(self):
        """An evening meeting started at 10:30 PM is still the live meeting at
        12:30 AM: Open and Add motion work in it without asking."""
        start = datetime.datetime(2026, 12, 12, 22, 30)
        start_ms = int(start.timestamp() * 1000)
        def seed(pg):
            seed_meeting(pg, "m1", date="2026-12-12", status="open", startedAt=h.ts(start_ms))
            seed_motion(pg, "d1", "Approve the minutes", meeting="m1")
        pg = self.page
        pg.clock.install(time=start + datetime.timedelta(minutes=5))
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        pg.clock.fast_forward("02:00:00")                         # 12:35 AM, the next day
        pg.wait_for_timeout(200)
        h.tab(pg, "meeting")
        self.assertNotIn("Still open from", pg.inner_text("#meeting-card"))
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        self.assertEqual(msgs, [])
        self.assertEqual(h.get(pg, "polls/d1")["meetingId"], "m1")
        self.add_motion(pg, "A motion after midnight")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'A motion after midnight')")
        p = [v for v in h.store(pg).values() if v.get("text") == "A motion after midnight"][0]
        self.assertEqual(p["meetingId"], "m1")
        self.assertEqual(msgs, [])
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "open")

    def test_meeting_left_open_overnight_is_flagged_next_morning(self):
        """The same evening meeting, forgotten: by the next morning it is left
        open from an earlier day."""
        start = datetime.datetime(2026, 12, 12, 19, 0)
        def seed(pg):
            seed_meeting(pg, "m1", date="2026-12-12", status="open", startedAt=h.ts(int(start.timestamp() * 1000)))
        pg = self.page
        pg.clock.install(time=start + datetime.timedelta(minutes=5))
        pg = self.console(seed)
        pg.clock.fast_forward("13:00:00")                         # 8:05 AM, the next day
        pg.wait_for_timeout(200)
        h.tab(pg, "meeting")
        self.assertIn("Still open from " + self.nice(pg, "2026-12-12"), pg.inner_text("#meeting-card"))

    def test_agenda_row_can_move_to_another_meeting(self):
        """A draft and its amendment, filed under the wrong meeting, move
        together; a draft that kept a number (opened by mistake, then back
        to a draft) leaves it behind."""
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
            seed_motion(pg, "d1", "Filed under the wrong meeting", meeting="m1", number="1")
            seed_motion(pg, "d1a", "Its amendment", meeting="m1", amends="d1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        h.motion_act(pg, "move-pick", "d1")
        pg.select_option('#motion-list select[data-move-target="d1"]', "m2")
        pg.click('#motion-list button[data-act="move-to"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').meetingId === 'm2' && window.__store.get('polls/d1a').meetingId === 'm2'")
        self.assertNotIn("number", h.get(pg, "polls/d1"))
        self.assertTrue([l for l in self.logs(pg, "move") if l.get("pollId") == "d1"])

    def test_motion_whose_amendment_is_open_cannot_move(self):
        """Amendment 1a is open and phones are voting: its main motion (a
        draft) offers no "Move to a meeting", and the move itself is refused,
        so the vote stays in the meeting it is held in."""
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
            seed_motion(pg, "d1", "Main motion, not voted yet", meeting="m1")
            seed_open(pg, "o1a", text="Amendment being voted", meetingId="m1", amends="d1", order=0)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click('#motion-list details.row-more[data-id="d1"] summary')
        self.assertEqual(pg.locator('#motion-list details.row-more[data-id="d1"] [data-act="move-pick"]').count(), 0)
        self.assertEqual(pg.locator('#motion-list [data-act="move-to"]').count(), 0)
        why = pg.evaluate("""async () => { const d = await import('./js/db.js?v=' + window.__V);
            try { await d.moveToMeeting('d1', 'm2'); return 'moved'; } catch (e) { return e.why || String(e); } }""")
        self.assertEqual(why, "voted")
        self.assertEqual((h.get(pg, "polls/d1")["meetingId"], h.get(pg, "polls/o1a")["meetingId"]), ("m1", "m1"))
        self.assertEqual(self.logs(pg, "move"), [])

    def test_move_is_offered_only_for_a_group_not_voted_in_a_meeting(self):
        """Today: motion 1 deferred (a draft), motion 2 voted, motion 3 a
        draft. Motion 2's More menu offers no Move (its result belongs to
        today's meeting; db.js refuses it too). Motion 1 moves to next month,
        and motion 2 is still 2 everywhere. A motion voted before meetings
        (Earlier motions) moves in, and gets its number saved there."""
        same = h.ts(NOW - 60000)
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
            seed_motion(pg, "d1", "Deferred", order=0, meeting="m1", createdAt=same)
            seed_closed_saved(pg, "c2", NOW - 30000, meetingId="m1", ballots=3, order=1, createdAt=same, text="Voted two", number="2")
            seed_motion(pg, "d3", "Also deferred", order=2, meeting="m1", createdAt=same)
            seed_closed_saved(pg, "e0", NOW - 9000000, meetingId=None, ballots=3, order=0, text="Voted before meetings")
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agree(pg, "m1"), {"d1": "1", "c2": "2", "d3": "3"})
        pg.click('#motion-list details.row-more[data-id="c2"] summary')
        self.assertEqual(pg.locator('#motion-list details.row-more[data-id="c2"] [data-act="move-pick"]').count(), 0)
        why = pg.evaluate("""async () => { const d = await import('./js/db.js?v=' + window.__V);
            try { await d.moveToMeeting('c2', 'm2'); return 'moved'; } catch (e) { return e.why || String(e); } }""")
        self.assertEqual(why, "voted")
        h.motion_act(pg, "move-pick", "d1")
        pg.select_option('#motion-list select[data-move-target="d1"]', "m2")
        pg.click('#motion-list button[data-act="move-to"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').meetingId === 'm2'")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agree(pg, "m1"), {"c2": "2", "d3": "3"})
        # The Earlier motion moves in last, with its number saved.
        pg.click("#earlier-header")
        pg.select_option('#motion-list select[data-move-target="e0"]', "m1")
        pg.click('#motion-list button[data-act="move-to"][data-id="e0"]')
        pg.wait_for_function("() => window.__store.get('polls/e0').meetingId === 'm1'")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "polls/e0")["number"], "4")
        self.assertEqual(self.agree(pg, "m1"), {"c2": "2", "d3": "3", "e0": "4"})

    # F88
    def test_new_motion_after_last_months_ended_meeting_makes_todays_meeting(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Last month", date=day(-30), status="closed", endedAt=h.ts(NOW - 30 * DAY_MS))
            seed_closed_saved(pg, "c0", NOW - 30 * DAY_MS, meetingId="m1")
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        self.assertIn("Adds to a new meeting for today", pg.inner_text("#add-motion-card"))
        self.add_motion(pg)
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'Motion to approve the winter schedule.')")
        self.assertEqual(msgs, [])
        today = [k for k, v in self.meetings(pg).items() if v["date"] == TODAY]
        self.assertEqual(len(today), 1)
        p = [v for k, v in h.store(pg).items() if k.startswith("polls/") and v.get("text") == "Motion to approve the winter schedule."][0]
        self.assertEqual(p["meetingId"], today[0])

    def test_adding_to_a_meeting_on_another_day_asks_once(self):
        """Next month's meeting on screen, nothing for today: Cancel adds nothing;
        OK adds, and the next motion or pasted agenda does not ask again today."""
        pg = self.console(lambda pg: seed_meeting(pg, "m2", title="Next month", date=day(30)))
        msgs = self.dialogs(pg, [False, True])
        self.add_motion(pg, "First try at a motion")
        pg.wait_for_selector("text=Not added.")
        self.assertFalse([k for k in h.store(pg) if k.startswith("polls/")])
        self.assertIn("is dated " + self.nice(pg, day(30)) + ", not today", msgs[0])
        pg.click("#add-motion")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'First try at a motion' && v.meetingId === 'm2')")
        pg.wait_for_timeout(200)
        h.open_add_motion(pg)
        pg.click("#agenda-fold summary")
        pg.fill("#agenda-text", "Approve the minutes")
        pg.click("#agenda-preview")
        pg.click("#agenda-add")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'Approve the minutes' && v.meetingId === 'm2')")
        self.assertEqual(len(msgs), 2)

    def test_add_form_names_the_meeting(self):
        pg = self.console(lambda pg: seed_meeting(pg, "m1", title="December meeting", date=TODAY))
        h.tab(pg, "motions")
        h.open_add_motion(pg)
        self.assertIn("Adds to " + self.label(pg, "m1"), pg.inner_text("#add-motion-card"))

    def test_opening_into_an_ended_meeting_asks_first(self):
        def seed(pg):
            seed_meeting(pg, "m1", date=day(-30), status="closed", endedAt=h.ts(NOW - 30 * DAY_MS))
            seed_motion(pg, "d1", "Left over", meeting="m1")
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn("has ended", msgs[0])
        self.assertEqual(h.get(pg, "polls/d1")["status"], "draft")

    def test_start_asks_when_meeting_is_not_dated_today(self):
        pg = self.console(lambda pg: seed_meeting(pg, "m1", date=day(-7)))
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        pg.click("#meeting-start")
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn(self.nice(pg, day(-7)), msgs[0])
        self.assertIn("not today", msgs[0])
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "planned")

    # F167
    def test_new_meeting_during_an_open_meeting_keeps_it_on_screen(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Today's meeting", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.click("#meeting-new")
        pg.fill("#meeting-new-title", "Next month's meeting")
        pg.fill("#meeting-new-date", day(30))
        pg.click("#meeting-new-form button[type=submit]")
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.title === \"Next month's meeting\")")
        pg.wait_for_selector("text=pick the new one from the list")
        h.tab(pg, "motions")
        self.assertIn("Today's meeting", pg.inner_text("#agenda-header"))

    def test_open_in_another_meeting_names_both_dates_and_the_live_vote(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Today's meeting", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, "d2", ballots=h.GROUP1[:3], meetingId="m0", order=1)
            seed_meeting(pg, "m1", title="Next month", date=day(30))
            seed_motion(pg, "n1", "Floor motion", meeting="m1")
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m1")
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="n1"]')
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn(self.label(pg, "m0"), msgs[0])
        self.assertIn(self.label(pg, "m1"), msgs[0])
        self.assertIn("closes that vote", msgs[0])
        self.assertIn("not today", msgs[0])
        self.assertEqual(h.get(pg, "meetings/m0")["status"], "open")
        self.assertEqual(h.get(pg, "polls/d2")["status"], "open")
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "planned")

    def test_pin_from_an_earlier_day_is_dropped(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Picked yesterday", date=TODAY, status="closed", endedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m1", title="Running tomorrow", date=day(1), status="open", startedAt=h.ts(NOW - 30000))
        pg = self.console(seed, clock=True)
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m0")
        h.tab(pg, "motions")
        self.assertIn("Picked yesterday", pg.inner_text("#agenda-header"))
        pg.clock.fast_forward("24:00:00")
        h.tab(pg, "meeting")
        h.tab(pg, "motions")
        pg.wait_for_timeout(200)
        self.assertIn("Running tomorrow", pg.inner_text("#agenda-header"))

    # F244
    def test_revote_after_end_stays_in_its_meeting(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Today", date=TODAY, status="closed", endedAt=h.ts(NOW - 30000))
            seed_closed_saved(pg, "c0", NOW - 60000, meetingId="m0")
            seed_meeting(pg, "m2", title="Next month", date=day(30))
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "c0")
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Quorum was disputed.")
        pg.click("#revote-go")
        pg.wait_for_function("() => window.__store.get('polls/c0').supersededBy")
        new = h.get(pg, "polls/c0")["supersededBy"]
        self.assertEqual(h.get(pg, f"polls/{new}")["meetingId"], "m0")
        pg.click("#revote-open")
        pg.wait_for_timeout(300)
        self.assertTrue(msgs and "has ended" in msgs[-1])
        self.assertEqual(h.get(pg, f"polls/{new}")["status"], "draft")
        self.assertEqual(h.get(pg, "meetings/m2")["status"], "planned")

    # F264
    def test_end_meeting_keeps_the_ended_meeting_on_screen(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=TODAY, status="open", startedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True])       # End meeting asks first (voting-23), once
        h.tab(pg, "meeting")
        pg.dblclick("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        pg.wait_for_timeout(400)
        self.assertEqual(h.get(pg, "meetings/m2")["status"], "planned")
        self.assertEqual(pg.locator("#meeting-start").count(), 0)
        card = pg.inner_text("#meeting-card")
        self.assertIn("Ended", card)
        self.assertIn("Today", pg.eval_on_selector("#meeting-pick", "s => s.selectedOptions[0].textContent"))
        self.assertEqual(len(msgs), 1, msgs)
        self.assertTrue(msgs[0].startswith("End Today, "), msgs)

    def test_meeting_ended_today_is_shown_before_next_months(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=TODAY, status="closed", endedAt=h.ts(NOW - 60000))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertIn("Today", pg.inner_text("#agenda-header"))
        self.assertNotIn("Next month", pg.inner_text("#agenda-header"))

    # F428
    def test_attendance_names_the_meeting_and_asks_for_one_not_started(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Yesterday", date=day(-1), status="closed", endedAt=h.ts(NOW - DAY_MS))
            seed_meeting(pg, "m2", title="Next month", date=day(30))
        pg = self.console(seed)
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        self.assertIn("Attendance: " + self.label(pg, "m2"), pg.inner_text("#attendance-card h2"))
        pg.click("#att-add")
        pg.fill("#att-name", "Pat Example")
        pg.click("#att-form button[type=submit]")
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn("has not started", msgs[0])
        self.assertFalse([k for k in h.store(pg) if k.startswith("meetings/m2/attendance/")])


class TestStartEndChecks(Console):
    """Start and End checks (voting-22, G97): an ended meeting can be resumed
    the same day, two open meetings are named, and a vote left open past its
    day is flagged before anyone closes it."""

    def dialogs(self, pg, answers=()):
        msgs, left = [], list(answers)
        pg.on("dialog", lambda d: (msgs.append(d.message), d.accept() if (left.pop(0) if left else False) else d.dismiss()))
        return msgs

    def label(self, pg, mid):
        return pg.evaluate("""async (id) => { const s = await import('./js/admin-state.js?v=' + window.__V);
            return s.meetingLabel(window.__store.get('meetings/' + id)); }""", mid)

    def day_time(self, pg, ms):
        return pg.evaluate("async (t) => (await import('./js/count.js?v=' + window.__V)).dayTime(t)", ms)

    # F245 (voting-23, G56): a vote left open after End meeting is never
    # carried quietly into the next meeting, and the Meeting tab shows it.
    def seed_old_open_vote(self, pg):
        seed_meeting(pg, "m1", title="November meeting", date="2026-11-20", status="closed",
                     startedAt=h.ts(NOW - 7200000), endedAt=h.ts(NOW - 3600000))
        seed_open(pg, "p1", text="Approve the summer schedule.", meetingId="m1", number="1", openedAt=h.ts(NOW - 600000))
        seed_meeting(pg, "m2", title="Today", date=day(0))

    def test_start_meeting_names_an_old_open_vote(self):
        pg = self.console(self.seed_old_open_vote)
        msgs = self.dialogs(pg, [False])
        h.tab(pg, "meeting")
        pg.click("#meeting-start")
        pg.wait_for_timeout(400)
        label = self.label(pg, "m1")
        self.assertEqual(msgs, [f'Motion 1, "Approve the summer schedule.", from {label} is still open. '
                                "Phones can still vote on it. Close it and save its result before starting?"])
        self.assertEqual(h.get(pg, "meetings/m2")["status"], "planned")     # Cancel: nothing started
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    def test_start_meeting_closes_the_old_vote_first_when_asked(self):
        pg = self.console(self.seed_old_open_vote)
        msgs = self.dialogs(pg, [True])
        h.tab(pg, "meeting")
        pg.click("#meeting-start")
        pg.wait_for_function("() => window.__store.get('meetings/m2').status === 'open'")
        p = h.get(pg, "polls/p1")
        self.assertEqual(p["status"], "closed")
        self.assertIn("result", p)                                # saved before the meeting started
        self.assertEqual(len(msgs), 1)
        starts = [l for l in self.logs(pg) if l.get("text", "").startswith("Meeting started")]
        closes = [l for l in self.logs(pg) if l.get("action") == "close" and l.get("pollId") == "p1"]
        self.assertEqual((len(starts), len(closes)), (1, 1))
        self.assertLess(closes[0]["at"]["__ts"], starts[0]["at"]["__ts"])

    def test_meeting_tab_shows_a_vote_still_open_on_an_ended_meeting(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=day(0), status="closed",
                         startedAt=h.ts(today_at(900000)), endedAt=h.ts(today_at(300000)))
            seed_open(pg, "p1", text="Approve the summer schedule.", meetingId="m1", number="1")
        pg = self.console(seed)
        self.dialogs(pg, [True])
        h.tab(pg, "meeting")
        card = pg.inner_text("#meeting-card")
        self.assertIn("Ended", card)
        self.assertIn('A vote is still open: motion 1, "Approve the summer schedule." It stays open on phones until it is closed.', card)
        pg.click("#meeting-close-vote")
        pg.wait_for_function("() => window.__store.get('polls/p1').status === 'closed'")
        wait_result(pg)
        pg.wait_for_function("() => !document.querySelector('#meeting-close-vote')")
        self.assertNotIn("A vote is still open", pg.inner_text("#meeting-card"))

    def test_meeting_tab_does_not_repeat_the_open_meetings_own_vote(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", date=day(0), status="open", startedAt=h.ts(today_at(900000)))
            seed_open(pg, "p1", text="Approve the summer schedule.", meetingId="m1", number="1")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        self.assertNotIn("A vote is still open", pg.inner_text("#meeting-card"))
        self.assertEqual(pg.locator("#meeting-close-vote").count(), 0)

    # F168
    def test_ended_meeting_can_be_resumed_the_same_day(self):
        started = today_at(600000)            # today in Toronto even just after midnight (TestSeedTimes)
        pg = self.console(lambda pg: seed_meeting(pg, "m1", title="Today", date=day(0), status="open", startedAt=h.ts(started)))
        msgs = self.dialogs(pg, [True, True, True])
        h.tab(pg, "meeting")
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'closed'")
        pg.wait_for_function("() => (window.__store.get('config/live').meeting || {}).status === 'closed'")
        before = len(msgs)
        pg.click("#meeting-resume")
        pg.wait_for_function("() => window.__store.get('meetings/m1').status === 'open'")
        self.assertEqual(len(msgs), before + 1)
        self.assertIn(f"Resume {self.label(pg, 'm1')}?", msgs[-1])
        self.assertIn("keeps its first start time", msgs[-1])
        m = h.get(pg, "meetings/m1")
        self.assertEqual(m["startedAt"]["__ts"], started)          # the first start time
        self.assertIsNone(m.get("endedAt"))
        pg.wait_for_function("() => (window.__store.get('config/live').meeting || {}).status === 'open'")
        self.assertTrue(any(e.get("text") == "Meeting resumed: Today" for e in self.logs(pg, "meeting")))
        pg.wait_for_selector("#meeting-end")
        self.assertEqual(pg.locator("#meeting-resume").count(), 0)

    def test_resume_not_offered_for_an_earlier_days_meeting(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Yesterday", date=day(-1), status="closed",
                         startedAt=h.ts(NOW - DAY_MS - 3600000), endedAt=h.ts(NOW - DAY_MS))
        pg = self.console(seed)
        h.tab(pg, "meeting")
        self.assertIn("Ended", pg.inner_text("#meeting-card"))
        self.assertEqual(pg.locator("#meeting-resume").count(), 0)

    def test_resume_not_offered_for_an_earlier_days_meeting_ended_today(self):
        # The chair forgot End meeting last week and ends it now: ended today,
        # but it is still last week's meeting, so it never goes back on phones.
        pg = self.console(lambda pg: seed_meeting(pg, "old", title="Last week", date=day(-7), status="open",
                                                  startedAt=h.ts(NOW - 7 * DAY_MS)))
        self.dialogs(pg, [True, True, True])
        h.tab(pg, "meeting")
        self.assertIn("Still open from", pg.inner_text("#meeting-card"))
        pg.click("#meeting-end")
        pg.wait_for_function("() => window.__store.get('meetings/old').status === 'closed'")
        pg.wait_for_timeout(300)
        self.assertIn("Ended", pg.inner_text("#meeting-card"))
        self.assertEqual(pg.locator("#meeting-resume").count(), 0)
        self.assertEqual(h.get(pg, "meetings/old")["status"], "closed")

    def test_resume_not_offered_for_a_meeting_in_the_trash(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", status="closed", deleted=True,
                         startedAt=h.ts(NOW - 600000), endedAt=h.ts(NOW - 60000))
        pg = self.console(seed)
        h.tab(pg, "meeting")
        self.assertEqual(pg.locator("#meeting-resume").count(), 0)

    def test_resume_asks_to_end_the_other_open_meeting_first(self):
        def seed(pg):
            seed_meeting(pg, "m0", title="Ended by mistake", date=day(0), status="closed",
                         startedAt=h.ts(today_at(900000)), endedAt=h.ts(today_at(300000)))
            seed_meeting(pg, "m1", title="Started since", date=day(0), status="open", startedAt=h.ts(today_at(200000)))
        pg = self.console(seed)
        msgs = self.dialogs(pg, [True, False])
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m0")
        pg.click("#meeting-resume")
        pg.wait_for_timeout(400)
        self.assertEqual(len(msgs), 2)
        self.assertIn(self.label(pg, "m1"), msgs[1])
        self.assertIn("End it first?", msgs[1])
        self.assertEqual((h.get(pg, "meetings/m0")["status"], h.get(pg, "meetings/m1")["status"]), ("closed", "open"))

    # F335
    def test_two_open_meetings_show_a_warning(self):
        def seed(pg):
            seed_meeting(pg, "a", title="Meeting A", status="open", startedAt=h.ts(NOW - 600000))
            seed_meeting(pg, "b", title="Meeting B", status="open", startedAt=h.ts(NOW - 500000))
        pg = self.console(seed)
        h.tab(pg, "meeting")
        card = pg.inner_text("#meeting-card")
        self.assertIn(f"Two meetings are open: {self.label(pg, 'a')} and {self.label(pg, 'b')}. End the one you are not using.", card)

    def test_start_refused_by_the_server_says_end_the_other_first(self):
        """Another laptop started a meeting a moment ago and this console has
        not heard yet: Start reads the board first and says so."""
        def seed(pg):
            seed_meeting(pg, "m1", title="Here")
        pg = self.console(seed)
        h.tab(pg, "meeting")
        # The other laptop's start, on the server only (this console hears of it later).
        pg.evaluate("""() => { window.__store.set('meetings/m2', { title: 'There', date: window.__store.get('meetings/m1').date,
            status: 'open', startedAt: { __ts: Date.now(), seconds: Math.floor(Date.now() / 1000), nanoseconds: 0 },
            chair: '', notes: '', checkIn: true, archived: false, deleted: false });
            const live = window.__store.get('config/live');
            window.__store.set('config/live', { ...live, meeting: { id: 'm2', title: 'There', date: live.meeting ? live.meeting.date : '', status: 'open', checkIn: true } }); }""")
        r = pg.evaluate("""async () => { const db = await import('./js/db.js?v=' + window.__V);
            db.setKnownMeetings(db.currentMeetings().filter((m) => m.id !== 'm2'));
            try { await db.startMeeting('m1'); return 'started'; } catch (e) { return e.why || e.code; } }""")
        self.assertEqual(r, "meeting-open")
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "planned")

    # F303
    def test_motion_open_since_yesterday_is_flagged(self):
        opened = NOW - DAY_MS
        def seed(pg):
            seed_meeting(pg, "old", title="Yesterday", date=day(-1), status="open", startedAt=h.ts(opened - 3600000))
            seed_open(pg, "o1", text="Left open overnight", meetingId="old", order=0, openedAt=h.ts(opened),
                      ballots=h.GROUP1[:2], number="1")
            pg.evaluate("""([p, t]) => { const k = 'polls/' + p + '/votes/' + Object.keys(window.__store.dump())
                .filter((x) => x.startsWith('polls/' + p + '/votes/'))[0].split('/').pop();
                window.__store.set(k, { ...window.__store.get(k), lastAt: t }); }""", ["o1", h.ts(NOW - 3600000)])
            seed_meeting(pg, "m1", title="Today")
        pg = self.console(seed)
        when = self.day_time(pg, opened)
        self.assertIn(self.nice_day(pg, -1), when)
        banner = pg.inner_text("#banners")
        self.assertIn(f"Motion 1 has been open since {when}. Votes may have come in after the meeting. Check Who voted before you close it.", banner)
        h.tab(pg, "motions")
        self.assertIn(f"Opened {when}", pg.text_content("#motion-list"))     # under the row's Details
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table th:has-text('Last change')")
        self.assertIn(self.day_time(pg, NOW - 3600000), pg.inner_text("#voters-table"))
        msgs = self.dialogs(pg)
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m1")
        pg.click("#meeting-start")
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertIn(self.label(pg, "old"), msgs[0])
        self.assertIn("item 1", msgs[0])
        self.assertIn(f"opened {when}", msgs[0])
        self.assertIn("saves its result from every vote it has now", msgs[0])
        self.assertEqual(h.get(pg, "polls/o1")["status"], "open")
        self.assertEqual(h.get(pg, "meetings/m1")["status"], "planned")

    def test_motion_opened_today_is_not_flagged(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="Today", status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, "o1", text="Being voted on", meetingId="m1", ballots=h.GROUP1[:1], number="1")
        pg = self.console(seed)
        self.assertNotIn("has been open since", pg.inner_text("#banners"))
        h.tab(pg, "results")
        pg.wait_for_selector("#voters-table th:has-text('Vote')")
        self.assertNotIn("Last change", pg.inner_text("#voters-table"))

    def nice_day(self, pg, n):
        return pg.evaluate("""(d) => { const [y, m, day] = d.split('-').map(Number);
            return new Date(y, m - 1, day).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }); }""", day(n))

    def test_day_time_unit(self):
        pg = self.console()
        r = pg.evaluate("""async () => { const c = await import('./js/count.js?v=' + window.__V);
            const now = new Date(2026, 11, 12, 15, 0).getTime();
            const t = new Date(2026, 11, 11, 19, 40).getTime();
            return [c.dayTime(new Date(2026, 11, 12, 9, 5).getTime(), now), c.clockTime(new Date(2026, 11, 12, 9, 5).getTime()),
              c.dayTime(t, now), c.dayTime(new Date(2025, 11, 11, 19, 40).getTime(), now), c.clockTime(t),
              c.dayTime(null, now)]; }""")
        self.assertEqual(r[0], r[1])                                   # today: the time only
        self.assertEqual(r[2], f"Fri, Dec 11, {r[4]}")                  # another day: with the date
        self.assertEqual(r[3], f"Thu, Dec 11, 2025, {r[4]}")            # another year: with the year
        self.assertIn("7:40", r[4])
        self.assertEqual(r[5], "")


# Every change in the console waits for its data (voting-22): before the
# motions have arrived, a meeting action would rebuild the voters' screen from
# an empty list, and a delete would miss the meeting's motions.
DB_CALLS = """async () => {
    const db = await import('./js/db.js?v=' + window.__V);
    const calls = [() => db.setMeetingDeleted('mt', false), () => db.setMeetingDeleted('m0', true),
      () => db.updateMeeting('m1', { title: 'Renamed' }), () => db.purgeMeeting('mt'),
      () => db.healBoard({ force: true }), () => db.writeHistory(),
      () => db.addPoll('A late motion', 'majority', 'm1'), () => db.addPolls([{ text: 'An item', parent: null }], 'm1'),
      () => db.createMeeting('ED department meeting', '2026-12-13')];
    const out = [];
    for (const f of calls) { try { await f(); out.push('done'); } catch (e) { out.push(e.why || e.code || String(e)); } }
    return out; }"""


class TestLoadGate(Console):
    def seed_scene(self, pg):
        """Today's open meeting with two saved results and a vote under way, last
        month's ended meeting, and a practice meeting in the Trash."""
        seed_meeting(pg, "m1", "December department meeting", status="open", startedAt=h.ts(NOW - 3600000))
        seed_closed_saved(pg, "c1", NOW - 1800000, order=0, meetingId="m1", ballots=3)
        seed_closed_saved(pg, "c2", NOW - 900000, order=1, meetingId="m1")
        seed_open(pg, "p1", text="Approve the holiday schedule", ballots=h.GROUP1[:4], order=2, meetingId="m1")
        seed_meeting(pg, "m0", "November department meeting", date="2026-11-14", status="closed",
                     endedAt=h.ts(NOW - 86400000 * 28))
        seed_closed_saved(pg, "o1", NOW - 86400000 * 28, meetingId="m0")
        seed_meeting(pg, "mt", "Practice meeting", status="closed", endedAt=h.ts(NOW - 7200000), deleted=True)
        seed_closed_saved(pg, "t1", NOW - 7200000, meetingId="mt", ballots=2)
        h.build_board(pg)

    def test_meeting_actions_wait_for_the_motions(self):
        pg = self.page
        h.load_admin(pg, self.base)
        self.seed_scene(pg)
        live, hist = h.get(pg, "config/live"), h.get(pg, "config/history")
        self.assertEqual(live["open"]["id"], "p1")
        pg.evaluate("window.__store.stall('polls')")      # the motions are slow to arrive
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_selector('#meeting-trash [data-m-restore="mt"]')
        pg.wait_for_timeout(300)
        h.edit_meeting(pg)
        for sel in ('[data-m-restore="mt"]', '[data-m-purge="mt"]', "#meeting-form button[type=submit]"):
            self.assertTrue(pg.is_disabled(sel), sel)
        pg.evaluate("document.activeElement.blur()")     # out of the details form, so the card redraws
        pg.select_option("#meeting-pick", "m0")
        h.edit_meeting(pg)
        self.assertTrue(pg.is_disabled("#meeting-trash-btn"))
        # A tap that gets through anyway (a page drawn a moment earlier) is refused, and said plainly.
        pg.evaluate("window.confirm = () => true")
        pg.evaluate("""() => { const b = document.querySelector('[data-m-restore="mt"]'); b.disabled = false; b.click(); }""")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('Still loading')")
        self.assertEqual(pg.inner_text("#toast"), "Still loading the meetings and motions. Try again in a moment.")
        # The page's own code refuses every change until the motions have arrived.
        self.assertEqual(pg.evaluate(DB_CALLS), ["loading"] * 9)
        pg.wait_for_timeout(200)
        self.assertEqual(h.get(pg, "config/live"), live)
        self.assertEqual(h.get(pg, "config/history"), hist)
        self.assertTrue(h.get(pg, "meetings/mt")["deleted"])
        self.assertFalse(h.get(pg, "meetings/m0")["deleted"])
        self.assertEqual(h.get(pg, "meetings/m1")["title"], "December department meeting")
        self.assertIsNotNone(h.get(pg, "polls/t1"))
        self.assertEqual(h.writes(pg, "meetings/"), 0)
        self.assertEqual(h.writes(pg, "polls/"), 0)
        # Once they arrive, everything works again.
        pg.evaluate("window.__store.release('polls')")
        pg.wait_for_function("""() => !document.querySelector('[data-m-restore="mt"]').disabled""")
        self.assertFalse(pg.is_disabled('[data-m-purge="mt"]'))
        h.edit_meeting(pg)
        self.assertFalse(pg.is_disabled("#meeting-trash-btn"))
        self.assertFalse(pg.is_disabled("#meeting-form button[type=submit]"))

    def test_slow_start_never_offers_first_run(self):
        pg = self.page
        pg.clock.install()
        h.load_admin(pg, self.base)
        seed_meeting(pg, "m1", "December department meeting")
        seed_motion(pg, "d1", "Approve the minutes")
        h.build_board(pg)
        pg.evaluate("window.__store.stall('meetings'); window.__store.stall('polls')")
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        # Whatever redraws the tabs meanwhile (the roster, settings, a cached copy).
        pg.evaluate("async () => { const { R } = await import('./js/admin-state.js?v=' + window.__V); R.meeting(); R.motions(); }")
        card = pg.inner_text("#meeting-card")
        self.assertIn("Loading meetings and motions", card)
        self.assertNotIn("Add your first meeting", card)
        self.assertIsNone(pg.query_selector("#meeting-new-form"))
        self.assertTrue(pg.is_hidden("#share-card"))
        h.tab(pg, "motions")
        self.assertTrue(pg.is_hidden("#add-motion-card"))
        self.assertTrue(pg.is_disabled("#add-motion"))
        # Forced anyway: nothing is made, and it says why.
        pg.click("#add-motion-toggle")
        pg.fill("#new-motion", "A late motion about parking.")
        pg.evaluate("() => { const b = document.querySelector('#add-motion'); b.disabled = false; b.click(); }")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('Still loading')")
        self.assertEqual(h.writes(pg, "meetings/"), 0)
        self.assertEqual(h.writes(pg, "polls/"), 0)
        # A slow link is not "No connection".
        pg.clock.run_for(16000)
        banner = pg.inner_text("#banners")
        self.assertIn("Still loading from the voting database: the connection is slow.", banner)
        self.assertNotIn("No connection", banner)
        pg.evaluate("window.__store.release('meetings'); window.__store.release('polls')")
        pg.wait_for_function("() => !document.querySelector('#add-motion').disabled")
        h.tab(pg, "meeting")
        self.assertIn("December department meeting", pg.inner_text("#meeting-card"))
        self.assertNotIn("Loading meetings and motions", pg.inner_text("#meeting-card"))
        self.assertEqual(pg.inner_text("#banners").strip(), "")
        self.assertEqual([k for k in h.store(pg) if k.startswith("meetings/")], ["meetings/m1"])


class TestHistoryPurge(Console):
    def test_delete_history_older_than_7_years_keeps_newer_entries(self):
        def seed(pg):
            h.seed(pg, "log/old", {"at": h.ts(NOW - 8 * 366 * 86400000), "action": "close", "pollId": "x"})
            h.seed(pg, "log/new", {"at": h.ts(NOW - 6 * 365 * 86400000), "action": "close", "pollId": "x"})
        pg = self.console(seed)
        pg.click("#open-settings")
        self.assertEqual(pg.inner_text("#history-purge"), "Delete history older than 7 years")
        pg.evaluate("window.confirm = () => true")
        pg.click("#history-purge")
        pg.wait_for_function("() => window.__store.get('log/old') === null")
        self.assertIsNotNone(h.get(pg, "log/new"))
        # The log line is its own write after the delete: wait for it (a busy machine is slower).
        pg.wait_for_function("() => Object.entries(window.__store.dump()).some(([k, v]) => k.startsWith('log/') && v && v.action === 'history-purge')")
        purge = self.logs(pg, "history-purge")
        self.assertEqual(purge[0]["text"], "Deleted 1 change-history entry older than 7 years")


class TestAgenda(Console):
    def agenda_numbers(self, pg):
        return pg.eval_on_selector_all("#motion-list .agenda-num", "els => els.map(e => e.textContent)")

    def test_paste_agenda_previews_then_adds_in_order(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        h.tab(pg, "motions")
        pg.click("#agenda-fold summary")
        pg.fill("#agenda-text", "1. Approve the minutes\n2) Approve the summer schedule\n\n- Adopt the new triage policy\n* ok")
        pg.click("#agenda-preview")
        out = pg.inner_text("#agenda-result")
        self.assertIn("Too short", out)
        self.assertIn("Add 3 motions to ED department meeting", out)
        pg.click("#agenda-add")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).filter(k => /^polls\\/[^/]+$/.test(k)).length === 3")
        pg.wait_for_timeout(200)
        self.assertEqual(self.agenda_numbers(pg), ["1", "2", "3"])
        text = pg.inner_text("#motion-list")
        self.assertLess(text.index("Approve the minutes"), text.index("Approve the summer schedule"))
        self.assertLess(text.index("Approve the summer schedule"), text.index("Adopt the new triage policy"))

    def test_paste_links_amendments(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        h.tab(pg, "motions")
        pg.click("#agenda-fold summary")
        pg.fill("#agenda-text", "Approve the schedule\nAmendment: add Dec 24\nAmendment to the amendment: and Dec 31\nAmendment: remove Jan 1\nAdopt the policy")
        pg.click("#agenda-preview")
        pg.click("#agenda-add")
        pg.wait_for_function("() => Object.keys(window.__store.dump()).filter(k => /^polls\\/[^/]+$/.test(k)).length === 5")
        pg.wait_for_timeout(200)
        self.assertEqual(self.agenda_numbers(pg), ["1", "1a", "1a.1", "1b", "2"])
        polls = {v["text"]: (k.split("/")[1], v) for k, v in h.store(pg).items() if k.count("/") == 1 and k.startswith("polls/")}
        main_id = polls["Approve the schedule"][0]
        a_id = polls["Amendment: add Dec 24"][0]
        self.assertEqual(polls["Amendment: add Dec 24"][1]["amends"], main_id)
        self.assertEqual(polls["Amendment to the amendment: and Dec 31"][1]["amends"], a_id)

    def test_amendment_of_amendment_cannot_be_amended(self):
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "m", "Main")
            seed_motion(pg, "a", "Amendment A", amends="m")
            seed_motion(pg, "aa", "Amendment to A", amends="a")
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1", "1a", "1a.1"])
        self.assertEqual(pg.locator('#motion-list button[data-act="amend"][data-id="aa"]').count(), 0)
        self.assertEqual(pg.locator('#motion-list button[data-act="amend"][data-id="a"]').count(), 1)
        h.motion_act(pg, "amend", "m")
        pg.fill("#amend-m", "Amendment B: change the date")
        pg.click('#motion-list form[data-amend="m"] button[type=submit]')
        pg.wait_for_function("() => Object.values(window.__store.dump()).some(v => v.text === 'Amendment B: change the date' && v.amends === 'm')")

    def test_move_up_and_down_keeps_amendments_with_their_motion(self):
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "x", "Motion X", order=0)
            seed_motion(pg, "y", "Motion Y", order=1)
            seed_motion(pg, "ya", "Amendment to Y", amends="y")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="up"][data-id="y"]')
        pg.wait_for_function("() => window.__store.get('polls/y').order === 0")
        pg.wait_for_timeout(200)
        text = pg.inner_text("#motion-list")
        self.assertLess(text.index("Motion Y"), text.index("Amendment to Y"))
        self.assertLess(text.index("Amendment to Y"), text.index("Motion X"))
        self.assertEqual(self.agenda_numbers(pg), ["1", "1a", "2"])

    def test_up_and_down_move_a_draft_past_a_voted_motion(self):
        """Motion 1 was voted. Up on the draft below it moves the draft above
        it (voting-21: nothing is refused); no saved number changes, so the
        draft shows 2 above motion 1, everywhere."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c1", NOW - 30000, meetingId="m1", ballots=3, order=0, text="Voted one", number="1")
            seed_motion(pg, "d2", "Draft two", order=1)
            seed_motion(pg, "d3", "Draft three", order=2)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agree(pg), {"c1": "1", "d2": "2", "d3": "3"})
        pg.click('#motion-list button[data-act="up"][data-id="d2"]')
        pg.wait_for_function("() => window.__store.get('polls/d2').order === 0")
        pg.wait_for_timeout(300)
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("d2", "c1", "d3")], [0, 1, 2])
        self.assertEqual(self.agenda_numbers(pg), ["2", "1", "3"])
        self.assertEqual(self.agree(pg), {"c1": "1", "d2": "2", "d3": "3"})
        self.assertEqual(h.get(pg, "polls/c1")["number"], "1")

    def test_trash_never_changes_a_voted_motions_number(self):
        """Item 1 was skipped and item 2 voted as Motion 2. Item 1 goes to the
        Trash; phones, the projector and the Excel still say Motion 2 and 3.
        Restored, item 1 is 1 again and nothing else changes."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "Skipped", order=0)
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted two", number="2")
            seed_closed_saved(pg, "c3", NOW - 30000, meetingId="m1", ballots=3, order=2, text="Voted three", number="3")
            seed_motion(pg, "d4", "Draft four", order=3)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "d1")
        pg.wait_for_function("() => window.__store.get('polls/d1').deleted === true")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agree(pg), {"c2": "2", "c3": "3", "d4": "4"})
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').deleted === false")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agree(pg), {"d1": "1", "c2": "2", "c3": "3", "d4": "4"})

    def test_trash_takes_a_withdrawn_motion_and_its_amendments_after_voted_ones(self):
        """Motions 1 and 2 voted; motion 3, a draft with a draft amendment 3a,
        is withdrawn. Delete (yes to its amendment) moves both to the Trash,
        the amendment first; 1 and 2 hold everywhere."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c1", NOW - 50000, meetingId="m1", ballots=3, order=0, text="Voted one", number="1")
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted two", number="2")
            seed_motion(pg, "d3", "Withdrawn", order=2)
            seed_motion(pg, "d3a", "Its amendment", order=0, amends="d3")
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1", "2", "3", "3a"])
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "d3")
        pg.wait_for_function("() => window.__store.get('polls/d3').deleted === true && window.__store.get('polls/d3a').deleted === true")
        pg.wait_for_timeout(300)
        self.assertEqual([l["pollId"] for l in self.logs(pg, "trash")], ["d3a", "d3"])
        self.assertEqual(self.agree(pg), {"c1": "1", "c2": "2"})

    def test_trash_takes_the_amendments_first_so_a_withdrawn_last_motion_goes(self):
        """Fix round 8: the amendments go to the Trash before their motion,
        so no amendment ever stands alone on the agenda. With No to the
        amendments, the motion goes alone and its amendment stays; the voted
        motions 1 and 2 hold either way (voting-21)."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c1", NOW - 50000, meetingId="m1", ballots=3, order=0, text="Voted one", number="1")
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted two", number="2")
            seed_motion(pg, "d3", "Withdrawn", order=2)
            seed_motion(pg, "d3a", "Its amendment", order=0, amends="d3")
            seed_motion(pg, "d4", "Also withdrawn", order=3)
            seed_motion(pg, "d4a", "Its amendment too", order=0, amends="d4")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "d4")
        pg.wait_for_function("() => window.__store.get('polls/d4').deleted === true && window.__store.get('polls/d4a').deleted === true")
        pg.wait_for_timeout(300)
        self.assertEqual([l["pollId"] for l in self.logs(pg, "trash")], ["d4a", "d4"])
        h.by_hand(pg)                    # one question, three answers (voting-23): the motion only
        h.motion_act(pg, "del", "d3")
        h.answer(pg, "Move the motion only")
        pg.wait_for_function("() => window.__store.get('polls/d3').deleted === true")
        pg.wait_for_timeout(300)
        self.assertFalse(h.get(pg, "polls/d3a")["deleted"])
        nums = self.agree(pg)
        self.assertEqual((nums["c1"], nums["c2"]), ("1", "2"))

    def test_a_voted_motion_in_the_trash_keeps_its_number_reserved(self):
        """Voted motion 3 goes to the Trash (the question says number 3 stays
        reserved). The next motion opens as 4, never as a second motion 3,
        and Restore lists 3 again, in its place, on phones and in the
        records."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "c1", NOW - 50000, meetingId="m1", ballots=3, order=0, text="Voted one", number="1")
            seed_closed_saved(pg, "c2", NOW - 45000, meetingId="m1", ballots=3, order=1, text="Voted two", number="2")
            seed_closed_saved(pg, "c3", NOW - 40000, meetingId="m1", ballots=3, order=2, text="Voted last", number="3")
            seed_motion(pg, "d4", "Next item", order=3)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        h.motion_act(pg, "del", "c3")
        pg.wait_for_function("() => window.__store.get('polls/c3').deleted === true")
        asked = pg.evaluate("window.__asked")
        self.assertEqual(len(asked), 1)
        self.assertIn("Move motion 3 to the Trash?", asked[0])
        self.assertIn("Number 3 stays reserved for it.", asked[0])
        pg.wait_for_timeout(300)
        self.assertNotIn("c3", h.get(pg, "config/live")["results"])
        self.assertEqual(self.agree(pg), {"c1": "1", "c2": "2", "d4": "4"})
        pg.click("#trash-header")
        self.assertIn("Motion 3, ED department meeting", pg.inner_text("#trash-body"))
        pg.click('#motion-list button[data-act="open"][data-id="d4"]')
        pg.wait_for_function("() => window.__store.get('polls/d4').status === 'open'")
        self.assertEqual(h.get(pg, "polls/d4")["number"], "4")
        pg.click('#motion-list button[data-act="restore"][data-id="c3"]')
        pg.wait_for_function("() => window.__store.get('polls/c3').deleted === false")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "config/live")["results"]["c3"]["number"], "3")
        self.assertEqual(self.agree(pg), {"c1": "1", "c2": "2", "c3": "3", "d4": "4"})

    def test_a_motion_opened_by_mistake_goes_to_the_trash_before_its_first_vote(self):
        """Motion 2 was opened by mistake. Before anyone votes, More > Delete
        still moves it to the Trash, after the question, as it did before fix
        round 8: no ballot and no saved result, so nothing in the records is
        lost (Archive is not offered on an open motion). Voters stop seeing it."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "First", order=0)
            seed_open(pg, "o2", "Opened by mistake", order=1, meetingId="m1")
            seed_motion(pg, "d3", "Third", order=2)
        pg = self.console(seed)
        h.tab(pg, "motions")
        acts = pg.eval_on_selector_all('#motion-list .menu-item[data-id="o2"]', "els => els.map(e => e.dataset.act)")
        self.assertIn("del", acts)
        self.assertNotIn("archive", acts)
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        h.motion_act(pg, "del", "o2")
        pg.wait_for_function("() => window.__store.get('polls/o2').deleted === true")
        self.assertEqual(len(pg.evaluate("window.__asked")), 1)
        self.assertNotIn("already voted", pg.inner_text("#toast"))
        pg.wait_for_function("() => !window.__store.get('config/live').open")
        self.assertEqual(len(self.logs(pg, "trash")), 1)

    def test_a_motion_trashed_before_its_first_vote_goes_back_to_a_draft(self):
        """An open motion moved to the Trash before its first vote stops being
        open in the same write: it is a draft in the Trash. Opening the next
        motion then asks nothing about another open motion and saves no result
        for it, and Restore brings it back as a draft, never as a live vote."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "First", order=0)
            seed_open(pg, "o2", "Opened by mistake", order=1, meetingId="m1")
            seed_motion(pg, "d3", "Third", order=2)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        h.motion_act(pg, "del", "o2")
        pg.wait_for_function("() => window.__store.get('polls/o2').deleted === true")
        o2 = h.get(pg, "polls/o2")
        self.assertEqual(o2["status"], "draft")
        self.assertNotIn("rule", o2)          # a draft follows today's settings
        pg.wait_for_function("() => !window.__store.get('config/live').open")
        pg.wait_for_timeout(300)
        pg.evaluate("() => { window.__asked = []; }")
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        pg.wait_for_timeout(500)
        self.assertFalse([q for q in pg.evaluate("window.__asked") if "saves its result for good" in q])   # the close question (voting-22 words)
        o2 = h.get(pg, "polls/o2")
        self.assertEqual((o2["status"], "result" in o2), ("draft", False))
        self.assertEqual([l["action"] for l in self.logs(pg) if l.get("pollId") == "o2"], ["trash"])
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="o2"]')
        pg.wait_for_function("() => window.__store.get('polls/o2').deleted === false")
        pg.wait_for_timeout(300)
        live = h.get(pg, "config/live")
        self.assertEqual((live.get("open") or {}).get("id"), "d1")
        self.assertNotIn("o2", live.get("results") or {})
        self.assertEqual(h.get(pg, "polls/o2")["status"], "draft")

    def test_a_motion_trashed_by_an_older_console_while_open_is_not_closed_or_reopened(self):
        """A motion left open in the Trash (an older console's Delete) with no
        vote: Restore brings it back as a draft, not as a live vote, and Open
        on another motion turns it back into a draft without asking or saving
        a result for it."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "First", order=0)
            seed_open(pg, "o2", "Left open in the Trash", order=1, meetingId="m1", deleted=True)
            seed_open(pg, "o3", "Also left open in the Trash", order=2, meetingId="m1", deleted=True)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return true; }; }")
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="o2"]')
        pg.wait_for_function("() => window.__store.get('polls/o2').deleted === false")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "polls/o2")["status"], "draft")
        self.assertFalse((h.get(pg, "config/live").get("open") or {}).get("id"))
        pg.click('#motion-list button[data-act="open"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
        pg.wait_for_function("() => window.__store.get('polls/o3').status === 'draft'")
        self.assertFalse([q for q in pg.evaluate("window.__asked") if "saves its result for good" in q])   # the close question (voting-22 words)
        self.assertNotIn("result", h.get(pg, "polls/o3"))
        self.assertFalse(self.logs(pg, "close"))

    def test_a_vote_that_lands_just_before_the_trash_keeps_the_motion_open(self):
        """A voter's first ballot reaches the server while the chair confirms
        Delete: the Trash write reads the motion and refuses, so the ballot
        is never hidden in the Trash on an open motion."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "First", order=0)
            seed_open(pg, "o2", "Opened by mistake", order=1, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("""() => { window.confirm = () => {
            const p = window.__store.get('polls/o2');
            window.__store.set('polls/o2', { ...p, voteCount: 1 });
            return true; }; }""")
        h.motion_act(pg, "del", "o2")
        pg.wait_for_selector("text=Not moved to Trash: a vote on it arrived just now")
        o2 = h.get(pg, "polls/o2")
        self.assertEqual((o2["status"], o2["deleted"]), ("open", False))
        self.assertFalse(self.logs(pg, "trash"))

    def test_withdrawing_an_item_before_an_open_one_keeps_its_number(self):
        """The chair skips item 1 and opens item 2; before anyone votes, item 1
        is withdrawn. It goes to the Trash, and phones still show Motion 2
        (voting-21: a number shown is kept). A draft restored from the Trash
        says only that it was restored."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "Skipped", order=0)
            seed_open(pg, "o2", "Open, no votes yet", order=1, meetingId="m1", number="2")
            seed_motion(pg, "t0", "In the Trash", order=0.5, deleted=True)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "del", "d1")
        pg.wait_for_function("() => window.__store.get('polls/d1').deleted === true")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "config/live")["open"]["number"], "2")
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="t0"]')
        pg.wait_for_function("() => window.__store.get('polls/t0').deleted === false")
        pg.wait_for_selector("text=Motion restored.")
        self.assertEqual(self.agree(pg)["o2"], "2")

    def test_the_archived_list_shows_a_voted_motions_saved_number(self):
        """Motion 2 was voted, then archived: its row is gone from the agenda
        (which reads 1, 3), but it keeps its number, and its row under
        Archived shows it. Down on motion 1 steps over it (fix round 11): the
        two drafts swap and Motion 2 keeps its place."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "First", order=0)
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted then archived", archived=True, number="2")
            seed_motion(pg, "d3", "Third", order=2)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1", "3"])
        pg.click("#arch-header")
        self.assertIn("Motion 2, ED department meeting", pg.inner_text("#arch-body"))
        pg.click('#motion-list button[data-act="down"][data-id="d1"]')
        pg.wait_for_function("() => window.__store.get('polls/d1').order === 2")
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("d3", "c2", "d1")], [0, 1, 2])
        pg.wait_for_timeout(300)
        self.assertEqual(self.agree(pg), {"d3": "1", "c2": "2", "d1": "3"})

    def test_restore_never_changes_a_voted_motions_number(self):
        """A draft trashed before the motion after it was voted as Motion 1
        comes back in its old place (voting-21): Motion 1 keeps its number and
        the draft takes the next free one, 2, above it."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "t1", "Withdrawn", order=0, deleted=True)
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted one", number="1")
            seed_motion(pg, "t3", "Trashed last", order=2, deleted=True)
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="t1"]')
        pg.wait_for_function("() => window.__store.get('polls/t1').deleted === false")
        pg.wait_for_selector("text=Motion restored.")
        self.assertEqual(h.get(pg, "polls/t1")["order"], 0)                # its own place
        pg.wait_for_timeout(300)
        self.assertEqual(self.agenda_numbers(pg), ["2", "1"])
        self.assertEqual(self.agree(pg), {"t1": "2", "c2": "1"})
        self.assertEqual(len(self.logs(pg, "restore")), 1)

    def test_restore_always_puts_a_motion_back_in_its_old_place(self):
        """A voted motion in the Trash, and a draft whose amendment was voted
        on its own while the draft was in the Trash, both come back in their
        old places (voting-21): every saved number holds, none is shown twice."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_closed_saved(pg, "tc", NOW - 50000, meetingId="m1", ballots=3, order=0, text="Voted then trashed", deleted=True, number="1")
            seed_closed_saved(pg, "c2", NOW - 40000, meetingId="m1", ballots=3, order=1, text="Voted two", number="2")
            seed_motion(pg, "t5", "Withdrawn with amendment", order=2, deleted=True)
            seed_closed_saved(pg, "a5", NOW - 30000, meetingId="m1", ballots=3, order=5, amends="t5", text="Its amendment, voted alone", number="3")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click("#trash-header")
        pg.click('#motion-list button[data-act="restore"][data-id="tc"]')
        pg.wait_for_function("() => window.__store.get('polls/tc').deleted === false")
        pg.click('#motion-list button[data-act="restore"][data-id="t5"]')
        pg.wait_for_function("() => window.__store.get('polls/t5').deleted === false")
        pg.wait_for_timeout(300)
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("tc", "t5")], [0, 2])
        nums = self.agree(pg)
        self.assertEqual((nums["tc"], nums["c2"], nums["a5"]), ("1", "2", "3"))
        self.assertEqual(len(self.logs(pg, "restore")), 2)

    def test_a_long_refusal_stays_up_long_enough_to_read(self):
        """A long message with the way forward in it (a first vote that
        arrived just as the chair moved the motion to the Trash) stays up for
        as long as it takes to read (fix round 7). A short message still goes
        after about five seconds (voting-22), and the toast is never display:none."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, "o2", "Opened by mistake", order=1, meetingId="m1")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("""() => { window.confirm = () => {
            const p = window.__store.get('polls/o2');
            window.__store.set('polls/o2', { ...p, voteCount: 1 });
            return true; }; }""")
        h.motion_act(pg, "del", "o2")
        pg.wait_for_selector("text=Not moved to Trash: a vote on it arrived just now")
        pg.wait_for_timeout(5000)
        self.assertFalse(pg.is_hidden("#toast"))
        self.assertIn("Close it instead", pg.inner_text("#toast"))
        pg.evaluate("async () => (await import('./js/util.js?v=' + window.__V)).toast('Saved.')")
        pg.wait_for_selector("#toast.toast-off", state="attached", timeout=6500)
        self.assertEqual(pg.inner_text("#toast"), "")
        self.assertNotEqual(pg.evaluate("getComputedStyle(document.getElementById('toast')).display"), "none")

    def test_an_archived_draft_takes_no_number(self):
        """An archived draft early on the agenda has no number anywhere (the
        console, phones, the records), so the chair reads the number the room
        sees. Unarchived and opened, it saves the number it shows."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "a1", "Tabled", order=0, archived=True)
            seed_motion(pg, "b2", "Next item", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1"])
        self.assertEqual(pg.get_attribute('#motion-list button[data-act="down"][data-id="b2"]', "aria-label"), "Move motion 1 down")
        self.assertEqual(self.agree(pg), {"b2": "1"})
        self.assertNotIn("Tabled", self.excel_numbers(pg, "m1"))
        pg.click("#arch-header")
        pg.click('#motion-list button[data-act="unarchive"][data-id="a1"]')
        pg.wait_for_function("() => window.__store.get('polls/a1').archived === false")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agree(pg), {"a1": "1", "b2": "2"})
        pg.click('#motion-list button[data-act="open"][data-id="a1"]')
        pg.wait_for_function("() => window.__store.get('polls/a1').status === 'open'")
        self.assertEqual(h.get(pg, "polls/a1")["number"], "1")
        self.assertEqual(self.agree(pg), {"a1": "1", "b2": "2"})

    def test_up_and_down_step_over_an_archived_motion(self):
        """Fix round 11: an archived motion has no row on the agenda (and,
        never opened, no number: voting-21). Down on motion 1 swaps it with the
        next motion the chair can see (motion 2), never with the hidden one:
        the archived motion keeps its place. With only archived motions after
        it, it is already last."""
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "a", "Alpha", order=0)
            seed_motion(pg, "t", "Tabled", order=1, archived=True)
            seed_motion(pg, "c", "Charlie", order=2)
            seed_motion(pg, "z", "Also tabled", order=3, archived=True)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1", "2"])        # archived drafts have no number (voting-21)
        pg.click('#motion-list button[data-act="down"][data-id="a"]')
        pg.wait_for_function("() => window.__store.get('polls/a').order === 2")
        pg.wait_for_timeout(200)
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("c", "t", "a", "z")], [0, 1, 2, 3])
        text = pg.inner_text("#motion-list")
        self.assertLess(text.index("Charlie"), text.index("Alpha"))
        self.assertEqual(self.agenda_numbers(pg), ["1", "2"])
        pg.click('#motion-list button[data-act="down"][data-id="a"]')
        pg.wait_for_selector("text=Already last.")
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("c", "t", "a", "z")], [0, 1, 2, 3])
        pg.click('#motion-list button[data-act="up"][data-id="a"]')
        pg.wait_for_function("() => window.__store.get('polls/a').order === 0")
        self.assertEqual([h.get(pg, f"polls/{i}")["order"] for i in ("a", "t", "c", "z")], [0, 1, 2, 3])

    def test_archive_takes_the_motions_amendments_with_it(self):
        """Fix round 11: archiving a motion (as the Trash refusal advises)
        archives its amendments in the same write, after asking, so no
        amendment stays on the agenda under the motion before it. One that is
        open stops it. Unarchive offers to bring them back, and an amendment
        whose motion is still archived is not unarchived alone."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "d1", "Alpha", order=0)
            seed_motion(pg, "d2", "Tabled", order=1)
            seed_motion(pg, "d2a", "Its amendment", order=0, amends="d2")
            seed_motion(pg, "d2b", "Another amendment", order=1, amends="d2")
            seed_closed_saved(pg, "c3", NOW - 40000, meetingId="m1", ballots=3, order=2, text="Voted three")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.evaluate("() => { window.__asked = []; window.confirm = (q) => { window.__asked.push(q); return false; }; }")
        h.motion_act(pg, "archive", "d2")
        pg.wait_for_timeout(300)
        self.assertEqual(len(pg.evaluate("window.__asked")), 1)
        self.assertIn("2 amendments", pg.evaluate("window.__asked")[0])
        self.assertEqual([h.get(pg, f"polls/{i}")["archived"] for i in ("d2", "d2a", "d2b")], [False, False, False])
        pg.evaluate("window.confirm = () => true")
        h.motion_act(pg, "archive", "d2")
        pg.wait_for_function("() => ['d2', 'd2a', 'd2b'].every(k => window.__store.get('polls/' + k).archived === true)")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agenda_numbers(pg), ["1", "3"])
        self.assertNotIn("Its amendment", pg.inner_text("#agenda-body"))
        self.assertEqual(sorted(l["pollId"] for l in self.logs(pg, "archive")), ["d2", "d2a", "d2b"])
        # An amendment alone cannot come back while its motion is archived.
        pg.click("#arch-header")
        pg.click('#motion-list button[data-act="unarchive"][data-id="d2a"]')
        pg.wait_for_selector('text=Not unarchived: its motion, "Tabled", is archived.')
        self.assertTrue(h.get(pg, "polls/d2a")["archived"])
        # Unarchive the motion: yes to its amendments.
        pg.click('#motion-list button[data-act="unarchive"][data-id="d2"]')
        pg.wait_for_function("() => ['d2', 'd2a', 'd2b'].every(k => window.__store.get('polls/' + k).archived === false)")
        pg.wait_for_timeout(300)
        self.assertEqual(self.agenda_numbers(pg), ["1", "2", "2a", "2b", "3"])
        # An open amendment stops the archive, with nothing written.
        h.seed(pg, "polls/d2a", {**h.get(pg, "polls/d2a"), "status": "open", "openedAt": h.ts(NOW - 1000)})
        pg.wait_for_timeout(300)
        h.motion_act(pg, "archive", "d2")
        pg.wait_for_selector("text=Not archived: Amendment 2a is open for voting. Close it first.")
        self.assertEqual([h.get(pg, f"polls/{i}")["archived"] for i in ("d2", "d2a", "d2b")], [False, False, False])

    def test_an_amendment_whose_motion_is_archived_says_so(self):
        """An amendment left on the agenda when its motion was archived (by an
        older console, before fix round 11) names its archived motion, so it
        never reads as an amendment to the motion above it."""
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "a", "Alpha", order=0)
            seed_motion(pg, "t", "Tabled", order=1, archived=True)
            seed_motion(pg, "ta", "Its amendment", order=0, amends="t")
            seed_motion(pg, "c", "Charlie", order=2)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(self.agenda_numbers(pg), ["1", "2", "3"])   # its archived draft motion has no number (voting-21)
        self.assertIn('Amendment to "Tabled", which is archived (listed under Archived).', self.agenda_text(pg))

    def agenda_text(self, pg):
        return pg.inner_text("#motion-list")

    def test_move_keeps_keyboard_focus(self):
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "x", "Motion X", order=0)
            seed_motion(pg, "y", "Motion Y", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertEqual(pg.get_attribute('#motion-list button[data-act="down"][data-id="x"]', "aria-label"), "Move motion 1 down")
        pg.focus('#motion-list button[data-act="down"][data-id="x"]')
        pg.keyboard.press("Enter")
        pg.wait_for_function("() => window.__store.get('polls/x').order === 1")
        pg.wait_for_timeout(300)
        self.assertEqual(pg.evaluate("[document.activeElement.dataset.act, document.activeElement.dataset.id]"), ["down", "x"])
        self.assertEqual(pg.get_attribute('#motion-list button[data-act="down"][data-id="x"]', "aria-label"), "Move motion 2 down")

    def test_opening_main_motion_warns_about_unvoted_amendment(self):
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "m", "Main motion")
            seed_motion(pg, "a", "Amendment", amends="m")
        pg = self.console(seed)
        h.tab(pg, "motions")
        msgs = []
        pg.on("dialog", lambda d: (msgs.append(d.message), d.dismiss()))
        pg.click('#motion-list button[data-act="open"][data-id="m"]')
        pg.wait_for_timeout(300)
        self.assertEqual(msgs, ["Amendment 1a hasn't been voted yet. Open the main motion anyway?"])
        self.assertEqual(h.get(pg, "polls/m")["status"], "draft")

    # Amendment order (voting-22, G14): amendments are voted before their main
    # motion, and a passed one is edited into the main wording before it opens.
    def dialogs(self, pg, ok=None):
        """Every confirm() the console asks, answered Cancel (or OK once
        ok["yes"] is set)."""
        msgs = []
        ok = ok if ok is not None else {}
        pg.on("dialog", lambda d: (msgs.append(d.message), d.accept() if ok.get("yes") else d.dismiss()))
        return msgs

    def test_opening_main_motion_asks_about_a_passed_amendment(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_motion(pg, "m", "Approve the summer schedule as circulated.")
            seed_closed_saved(pg, "a", NOW - 60000, text="Amendment: add Dec 24.", amends="m", meetingId="m1", number="1a")
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertIn("An amendment to this motion passed", pg.inner_text("#motion-list"))
        ok = {}
        msgs = self.dialogs(pg, ok)
        pg.click('#motion-list button[data-act="open"][data-id="m"]')
        pg.wait_for_timeout(300)
        self.assertEqual(msgs, ["Amendment 1a passed. Is its change already in this motion's wording? "
                                "The wording locks at the first vote."])
        self.assertEqual(h.get(pg, "polls/m")["status"], "draft")
        self.assertIn("Use Edit on motion 1 to put amendment 1a's change in.", pg.inner_text("#toast"))
        ok["yes"] = True
        pg.click('#motion-list button[data-act="open"][data-id="m"]')
        pg.wait_for_function("() => window.__store.get('polls/m').status === 'open'")

    def test_results_draft_card_says_an_amendment_passed(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_motion(pg, "m", "Approve the summer schedule as circulated.")
            seed_closed_saved(pg, "a", NOW - 60000, text="Amendment: add Dec 24.", amends="m", meetingId="m1", number="1a")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "m")
        pg.wait_for_selector("#results-body #r-open")
        self.assertIn("An amendment to this motion passed", pg.inner_text("#results-body"))

    def test_opening_an_amendment_of_an_open_motion_says_the_result_is_saved(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, "m", text="Approve the summer schedule as circulated.", ballots=h.GROUP1[:3], meetingId="m1", number="1")
            seed_motion(pg, "a", "Amendment: add Dec 24.", amends="m")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click('#motion-list details.row-more[data-id="m"] summary')
        pg.click('#motion-list button[data-act="amend"][data-id="m"]')
        self.assertIn("Motion 1 is open. Opening this amendment closes motion 1 and saves its result.",
                      pg.inner_text('#motion-list form[data-amend="m"]'))
        pg.click('#motion-list button[data-act="amend-cancel"][data-id="m"]')
        msgs = self.dialogs(pg)
        pg.click('#motion-list button[data-act="open"][data-id="a"]')
        pg.wait_for_timeout(300)
        self.assertEqual(msgs, ["Motion 1 is open. 3 people have voted. Closing it saves its result for good (only Re-open, "
                                "with a reason, changes that), and phones and the projector show it. Amendments are usually "
                                "voted before the main motion opens. Then amendment 1a opens."])
        m = h.get(pg, "polls/m")
        self.assertEqual((m["status"], m.get("result")), ("open", None))
        self.assertEqual(h.get(pg, "polls/a")["status"], "draft")

    def test_opening_another_motion_says_the_open_ones_result_is_saved(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_open(pg, "m", text="Approve the summer schedule as circulated.", ballots=h.GROUP1[:3], meetingId="m1", number="1")
            seed_motion(pg, "n", "Approve the winter schedule.", order=1)
        pg = self.console(seed)
        h.tab(pg, "motions")
        msgs = self.dialogs(pg)
        pg.click('#motion-list button[data-act="open"][data-id="n"]')
        pg.wait_for_timeout(300)
        self.assertEqual(msgs, ["Motion 1 is open. 3 people have voted. Closing it saves its result for good (only Re-open, "
                                "with a reason, changes that), and phones and the projector show it. Then motion 2 opens."])
        self.assertEqual(h.get(pg, "polls/m")["status"], "open")

    def test_amendment_passed_after_main_points_to_revote(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "m", NOW - 120000, text="Approve the summer schedule as circulated.", meetingId="m1", number="1")
            seed_open(pg, "a", text="Amendment: add Dec 24.", ballots=h.GROUP1[:30], meetingId="m1", amends="m", number="1a")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"][data-id="a"]')
        wait_result(pg, "a")
        self.assertEqual(h.get(pg, "polls/a")["result"]["outcome"], "pass")
        pg.wait_for_function("() => document.getElementById('toast').textContent.includes('Amendment 1a passed')", timeout=5000)
        said = pg.inner_text("#toast")
        self.assertEqual(said, "Amendment 1a passed, but motion 1 was already voted. To vote on the amended wording, "
                               "use Re-vote on motion 1 and edit its wording before opening.")

    def test_revote_copy_of_main_reminds_about_the_passed_amendment(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "m", NOW - 120000, text="Approve the summer schedule as circulated.", meetingId="m1",
                              number="1", supersededBy="r")
            seed_closed_saved(pg, "a", NOW - 60000, text="Amendment: add Dec 24.", amends="m", meetingId="m1", number="1a")
            seed_motion(pg, "r", "Approve the summer schedule as circulated.", order=0.5, revoteOf="m", round=2,
                        revoteReason="The amendment passed after the vote.")
        pg = self.console(seed)
        h.tab(pg, "motions")
        row = pg.locator('#motion-list .poll-item', has=pg.locator('button[data-act="open"][data-id="r"]'))
        self.assertIn("An amendment to this motion passed", row.inner_text())
        msgs = self.dialogs(pg)
        pg.click('#motion-list button[data-act="open"][data-id="r"]')
        pg.wait_for_timeout(300)
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0].startswith("Amendment 1a passed. Is its change already in this motion's wording?"), msgs)
        self.assertEqual(h.get(pg, "polls/r")["status"], "draft")

    def test_revote_copy_is_not_reminded_of_an_amendment_voted_before_the_original(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "a", NOW - 300000, text="Amendment: add Dec 24.", amends="m", meetingId="m1", number="1a")
            seed_closed_saved(pg, "m", NOW - 120000, text="Approve the summer schedule, with Dec 24.", meetingId="m1",
                              number="1", supersededBy="r")
            seed_motion(pg, "r", "Approve the summer schedule, with Dec 24.", order=0.5, revoteOf="m", round=2,
                        revoteReason="Counted wrong.")
        pg = self.console(seed)
        h.tab(pg, "motions")
        row = pg.locator('#motion-list .poll-item', has=pg.locator('button[data-act="open"][data-id="r"]'))
        self.assertNotIn("An amendment to this motion passed", row.inner_text())

    def test_reopening_amendment_after_main_voted_warns(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "a", NOW - 300000, text="Amendment: add Dec 24.", amends="m", meetingId="m1", number="1a",
                              result=saved_result(outcome="fail", favour=10, against=20))
            seed_closed_saved(pg, "m", NOW - 120000, text="Approve the summer schedule as circulated.", meetingId="m1", number="1")
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "a")
        pg.wait_for_timeout(200)
        pg.click("#r-open")
        pg.fill("#reopen-reason", "Closed early by mistake.")
        msgs = self.dialogs(pg)
        pg.click("#reopen-go")
        pg.wait_for_timeout(400)
        self.assertEqual(msgs, ["Motion 1 has already been voted. Re-open amendment 1a anyway? "
                                "If it passes, use Re-vote on motion 1 to vote on the amended wording."])
        a = h.get(pg, "polls/a")
        self.assertEqual((a["status"], a["result"]["outcome"]), ("closed", "fail"))

    def test_open_saves_the_agenda_number_and_voters_see_the_amendment(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_motion(pg, "m", "Approve the summer schedule as circulated.")
            seed_motion(pg, "a", "Amendment: add Dec 24 to the holiday list.", amends="m")
        pg = self.console(seed)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="open"][data-id="a"]')
        pg.wait_for_function("() => window.__store.get('polls/a').status === 'open'")
        self.assertEqual(h.get(pg, "polls/a")["number"], "1a")
        live = h.get(pg, "config/live")
        self.assertEqual((live["open"]["number"], live["open"]["amendsNumber"]), ("1a", "1"))
        self.assertEqual(live["open"]["amendsText"], "Approve the summer schedule as circulated.")

    def test_passed_amendments_unit(self):
        pg = self.console()
        r = pg.evaluate("""async () => { const c = await import('./js/count.js?v=' + window.__V);
            const pass = { outcome: 'pass' }, fail = { outcome: 'fail' };
            const polls = [
              { id: 'm', status: 'closed', openedAt: 100, supersededBy: 'r' },
              { id: 'r', status: 'draft', revoteOf: 'm' },
              { id: 'before', amends: 'm', order: 0, closedAt: 50, result: pass },    // voted before m opened
              { id: 'after', amends: 'm', order: 1, closedAt: 200, result: pass },
              { id: 'failed', amends: 'm', order: 2, closedAt: 210, result: fail },
              { id: 'trashed', amends: 'm', order: 3, closedAt: 220, result: pass, deleted: true },
              { id: 'replaced', amends: 'm', order: 4, closedAt: 230, result: pass, supersededBy: 'again' },
              { id: 'again', amends: 'm', order: 4.5, closedAt: 240, result: fail },
              { id: 'own', amends: 'r', order: 5, closedAt: 300, result: pass },
            ];
            return [c.passedAmendments(polls, 'm').map((p) => p.id), c.passedAmendments(polls, 'r').map((p) => p.id),
                    c.passedAmendments(polls, 'nothing')]; }""")
        self.assertEqual(r, [["before", "after"], ["after", "own"], []])

    def test_parse_agenda_unit(self):
        pg = self.console()
        r = pg.evaluate("""async () => { const c = await import('./js/count.js?v=' + window.__V);
            const p = c.parseAgenda('a. First\\nAmendment to the amendment: orphan\\nb) Second\\nAmendment: x');
            return p.rows.map((x) => [x.number, x.depth, x.problem]); }""")
        self.assertEqual(r, [["1", 0, None], ["", 2, "Amendment to an amendment with no amendment above it"], ["2", 0, None], ["2a", 1, "Too short"]])

    # ---- no motion is ever left off the agenda (voting-23, G67) -------------
    def agenda_unit(self, pg, polls_js):
        return pg.evaluate("""async () => { const c = await import('./js/count.js?v=' + window.__V);
            const polls = %s;
            return c.agendaOrder(polls).map((r) => [r.poll.id, r.number, r.depth, r.parent]); }""" % polls_js)

    def test_amendment_of_trashed_main_stays_on_agenda(self):
        """F352: an amendment whose main motion is in the Trash is a main
        motion of the agenda (number 1, depth 0), and its own amendment comes
        under it. Older data can hold one, so a tidy-up that lists only
        motions with no `amends` as main motions must fail here."""
        def seed(pg):
            seed_meeting(pg)
            seed_motion(pg, "m", "Main motion in the Trash", order=0, deleted=True)
            seed_closed_saved(pg, "a", NOW - 60000, meetingId="m1", amends="m", order=0, text="Amendment voted alone", number="1a")
            seed_motion(pg, "a1", "Amendment to it", order=0, amends="a")
            seed_motion(pg, "x", "Next item", order=1)
        pg = self.console(seed)
        # In its own place, before the next main motion (not added at the end).
        self.assertEqual(self.agenda_unit(pg, """[{ id: 'm', order: 0, deleted: true }, { id: 'amd', order: 0, amends: 'm' }, { id: 'n', order: 1 }]"""),
                         [["amd", "1", 0, None], ["n", "2", 0, None]])
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list button[data-act="view-results"][data-id="a"]')
        self.assertIn("Amendment voted alone", pg.inner_text("#motion-list"))
        nums = self.agree(pg)
        self.assertEqual((sorted(nums), nums["a"], nums["x"]), (["a", "a1", "x"], "1a", "2"))   # a keeps its saved number
        self.assertIn("Amendment to it", pg.inner_text("#motion-list"))

    def test_agenda_never_drops_a_deep_amendment(self):
        """F119: an amendment three levels down (left by trashing a main
        motion on its own, amending what was left, then restoring the main
        motion) is on the agenda as 1a.1.1, and the levels above keep the
        numbers they always had. Motions whose `amends` go round in a circle
        (only possible by hand) still appear, at the end, as main motions."""
        def seed(pg):
            seed_meeting(pg, date="2026-11-20")
            seed_motion(pg, "m", "Main motion", order=0)
            seed_motion(pg, "a", "Amendment A", order=0, amends="m")
            seed_motion(pg, "b", "Amendment to A", order=0, amends="a")
            seed_closed_saved(pg, "c", NOW - 60000, meetingId="m1", amends="b", order=0, text="Deep amendment voted")
            seed_motion(pg, "x", "Next item", order=1)
        pg = self.console(seed)
        got = self.agenda_unit(pg, """[{ id: 'm', order: 0 }, { id: 'a', order: 0, amends: 'm' }, { id: 'b', order: 0, amends: 'a' },
            { id: 'c', order: 0, amends: 'b' }, { id: 'd', order: 0, amends: 'c' }, { id: 'n', order: 1 },
            { id: 'p', order: 5, amends: 'q' }, { id: 'q', order: 6, amends: 'p' }, { id: 's', order: 7, amends: 's' }]""")
        self.assertEqual(got, [["m", "1", 0, None], ["a", "1a", 1, "m"], ["b", "1a.1", 2, "a"], ["c", "1a.1.1", 3, "b"],
                               ["d", "1a.1.1.1", 4, "c"], ["n", "2", 0, None],
                               ["p", "3", 0, None], ["q", "3a", 1, "p"], ["s", "4", 0, None]])
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list button[data-act="view-results"][data-id="c"]')
        self.assertEqual(self.agree(pg), {"m": "1", "a": "1a", "b": "1a.1", "c": "1a.1.1", "x": "2"})
        # Never amended further: two levels of amendment is the most the console adds.
        self.assertNotIn("amend", [a for a in pg.evaluate("""() => [...document.querySelectorAll('#motion-list details.row-more[data-id="c"] .menu-pop button')].map((b) => b.dataset.act)""")])
        # In this meeting's records too.
        h.tab(pg, "results")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        z = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        everything = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xml"))
        self.assertIn("Deep amendment voted", everything)
        self.assertIn("1a.1.1", everything)


class TestReopenAcrossMeetings(Console):
    """F438 (voting-23, G79): a motion whose meeting has ended is not
    re-opened. Its ballots would be added to today's, and the earlier
    meeting's minutes would show a decision that meeting never made. Re-vote
    starts a fresh vote in today's meeting instead."""

    ENDED = "This motion's meeting has ended. To vote on it again, use Re-vote: it starts a fresh vote in today's meeting."

    def seed_two(self, pg, ended_today=False):
        if ended_today:
            seed_meeting(pg, "m0", title="Ended earlier today", date=day(0), status="closed",
                         startedAt=h.ts(today_at(900000)), endedAt=h.ts(today_at(300000)))
        else:
            seed_meeting(pg, "m0", title="November meeting", date="2026-11-20", status="closed",
                         startedAt=h.ts(NOW - 30 * 86400000), endedAt=h.ts(NOW - 30 * 86400000 + 3600000))
        seed_meeting(pg, "m1", title="December meeting", date=day(0), status="open", startedAt=h.ts(NOW - 600000))
        seed_closed_saved(pg, "p1", NOW - 3600000, text="Approve the summer schedule.", meetingId="m0", number="1",
                          result=saved_result(outcome="noq", favour=8, against=5))

    def test_reopen_refused_after_its_meeting_ended(self):
        pg = self.console(self.seed_two)
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "p1")
        pg.wait_for_selector("#results-body #r-revote")
        self.assertEqual(pg.locator("#results-body #r-open").count(), 0)
        self.assertIn(self.ENDED, pg.inner_text("#results-body"))
        # The Motions tab's row menu offers Re-vote, not Re-open.
        h.tab(pg, "meeting")
        pg.select_option("#meeting-pick", "m0")
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list details.row-more[data-id="p1"]', state="attached")
        acts = pg.evaluate("""() => [...document.querySelectorAll('#motion-list details.row-more[data-id="p1"] .menu-pop button')].map((b) => b.dataset.act)""")
        self.assertIn("revote", acts)
        self.assertNotIn("reopen", acts)
        # A stale form or a second laptop's menu: Re-open is refused, nothing asked.
        before = len(self.logs(pg))
        pg.evaluate("window.confirm = () => true")
        done = pg.evaluate("""async () => { const s = await import('./js/admin-state.js?v=' + window.__V);
            return s.R.reopenFlow('p1', 'Finish the vote.'); }""")
        self.assertIs(done, False)
        self.assertIn(self.ENDED, pg.inner_text("#toast"))
        self.assertEqual(h.get(pg, "polls/p1")["status"], "closed")
        self.assertEqual(h.get(pg, "polls/p1")["meetingId"], "m0")
        self.assertEqual(len(self.logs(pg)), before)
        # The menu action set before the meeting ended shows no Re-open form.
        pg.evaluate("async () => (await import('./js/admin-motions.js?v=' + window.__V)).motionAction('reopen', 'p1')")
        pg.wait_for_selector("#results-body #r-revote")
        self.assertEqual(pg.locator("#reopen-form").count(), 0)

    def test_reopen_refused_by_the_server_check_too(self):
        """The meeting was ended on another laptop a moment ago: the re-open
        transaction reads the meeting itself and refuses."""
        pg = self.console(self.seed_two)
        why = pg.evaluate("""async () => { const db = await import('./js/db.js?v=' + window.__V);
            try { await db.reopenMotion('p1', 'Finish the vote.'); return 'reopened'; } catch (e) { return e.why || String(e); } }""")
        self.assertEqual(why, "meeting-ended")
        p = h.get(pg, "polls/p1")
        self.assertEqual((p["status"], p["meetingId"]), ("closed", "m0"))
        self.assertEqual(self.logs(pg, "reopen"), [])

    def test_reopen_after_an_end_today_points_to_resume(self):
        pg = self.console(lambda pg: self.seed_two(pg, ended_today=True))
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "p1")
        pg.wait_for_selector("#results-body #r-revote")
        self.assertEqual(pg.locator("#results-body #r-open").count(), 0)
        body = pg.inner_text("#results-body")
        self.assertIn(self.ENDED, body)
        self.assertIn("Ended by mistake? Resume it on the Meeting tab, then Re-open.", body)

    def test_reopen_still_offered_while_its_meeting_is_open(self):
        def seed(pg):
            seed_meeting(pg, "m1", title="December meeting", date=day(0), status="open", startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "p1", NOW - 60000, text="Approve the summer schedule.", meetingId="m1", number="1")
            seed_closed_saved(pg, "p2", NOW - 50000, text="An earlier motion with no meeting.")
        pg = self.console(seed)
        h.tab(pg, "results")
        for pid in ("p1", "p2"):
            pg.select_option("#results-selector select", pid)
            pg.wait_for_selector("#results-body #r-open")
            self.assertNotIn("meeting has ended", pg.inner_text("#results-body"))

    def test_print_shows_reopen(self):
        def seed(pg):
            seed_meeting(pg, "m1", date=day(0), status="open", startedAt=h.ts(NOW - 600000))
            prior = saved_result(outcome="noq", favour=8, against=5)
            seed_closed_saved(pg, "p1", NOW - 60000, text="Approve the summer schedule.", meetingId="m1", number="1",
                              reopenCount=1, priorResults=[prior])
        pg = self.console(seed)
        pg.evaluate("window.print = () => {}")
        pg.evaluate("async () => (await import('./js/records.js?v=' + window.__V)).printMeeting('m1')")
        pg.wait_for_selector("#printReport .pr-motion", state="attached")
        printed = pg.text_content("#printReport")
        self.assertIn("Re-opened once; earlier count: No quorum", printed)


class TestVoterMeeting(Base):
    def test_voter_sees_the_meeting_and_the_amendment(self):
        pg = self.voter()
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000), date="2026-11-20")
        seed_motion(pg, "m", "Approve the summer schedule as circulated.", status="closed",
                    closedAt=h.ts(NOW - 30000), result=None)
        seed_motion(pg, "a", "Amendment: add Dec 24.", amends="m", status="open", openedAt=h.ts(NOW - 1000))
        build_board(pg)
        pg.evaluate("""async () => { const b = await import('./js/board.js?v=' + window.__V); const st = window.__store.dump();
            const polls = Object.entries(st).filter(([k]) => /^polls[/][^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
            const ms = Object.entries(st).filter(([k]) => /^meetings[/][^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
            window.__store.set('config/live', b.buildBoard(polls, ms)); }""")
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        text = pg.inner_text("#app")
        self.assertIn("ED department meeting, Fri, Nov 20", text)
        self.assertIn("Motion 1a", text)
        self.assertIn("Amendment to motion 1", text)
        pg.click("#app details.amend-fold summary")
        self.assertIn("Approve the summer schedule as circulated.", pg.inner_text("#app details.amend-fold"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
