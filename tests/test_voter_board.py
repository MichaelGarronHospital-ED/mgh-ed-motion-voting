"""The voters' board (voting upgrade step 2, V2) and contested results (V4).

Phones listen to config/live and config/roster only, never to ballots; past
results are one read of config/history on a tap. The console patches the
board inside each action, never rewrites it on its own, and offers "Fix it"
when it is out of date. Re-vote keeps the original result and links both.
"""
import time
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, wait_result, roster_locked, NOW

RULE = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50,
        "threshold": "majority", "tieRule": "tie"}


def saved_result(favour=30, against=0, outcome="pass", ms=None):
    ms = ms or NOW - 3600000
    return {"v": 1, "kind": "motion", "outcome": outcome,
            "weight": {"favour": favour, "against": against, "abstain": 0},
            "count": {"favour": favour, "against": against, "abstain": 0},
            "totalVotes": favour + against, "quorumCount": favour + against, "quorumNeeded": 24, "eligible": 48,
            "writeIns": 0, "flags": 0, "rule": RULE, "closedAt": h.ts(ms), "savedAt": h.ts(ms + 1000), "savedBy": "close"}


def seed_closed_saved(pg, pid, ms, text=None, order=0, ballots=0, **extra):
    if ballots:
        h.seed_ballots(pg, pid, h.GROUP1[:ballots])
    d = {"text": text or f"Motion {pid}", "order": order, "status": "closed", "voteCount": ballots, "archived": False,
         "deleted": False, "closedAt": h.ts(ms), "openedAt": h.ts(ms - 60000), "createdAt": h.ts(ms - 99999),
         "lockedGroups": roster_locked(), "rule": RULE, "result": saved_result(ballots or 30, ms=ms)}
    d.update(extra)
    h.seed(pg, f"polls/{pid}", d)


def build_board(pg):
    """Write config/live and config/history as the console would build them."""
    pg.evaluate("""async () => {
        const b = await import('./js/board.js?v=' + window.__V);
        const st = window.__store.dump();
        const polls = Object.entries(st).filter(([k]) => /^polls\\/[^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
        const bd = b.buildBoard(polls, []);
        window.__store.set('config/live', bd);
        window.__store.set('config/history', b.buildHistory(polls, [], bd));
    }""")


class TestVoterBoard(Base):
    allowed_errors = ("permission-denied", "unavailable")

    def test_voter_page_never_reads_ballots_of_closed_motions(self):
        pg = self.voter()
        day = 86400000
        for i in range(10):
            seed_closed_saved(pg, f"c{i}", NOW - (10 - i) * day if i < 7 else NOW - 3600000 + i * 1000, order=i, ballots=40)
        build_board(pg)
        pg.wait_for_timeout(200)
        h.pick_voter(pg, h.GROUP1[0])
        pg.evaluate("window.__store.resetCounts()")
        pg.click('[data-vtab="results"]')
        pg.click("#earlier-load")
        pg.wait_for_selector("text=Earlier results")
        pg.wait_for_timeout(300)
        self.assertEqual(len([p for p in pg.evaluate("window.__store.readPaths('polls/')") if "/votes/" in p]), 0)
        self.assertEqual(h.reads(pg, "config/history"), 1)
        self.assertEqual(h.outcomes(pg.inner_text("#app")).count("Passed"), 10)

    def test_voter_page_only_listens_to_two_docs(self):
        """Two documents, plus (voting-21) its own ballot while that motion is
        open and this phone has voted on it; never a ballot after close."""
        pg = self.voter()
        seed_open(pg, ballots=h.GROUP1[1:4])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.wait_for_timeout(200)
        self.assertEqual(sorted(pg.evaluate("window.__store.listenerPaths()")), ["config/live", "config/roster"])
        pg.click('button[data-c="favour"]')
        pg.wait_for_timeout(300)
        slug = h.slugify(h.GROUP1[0])
        self.assertEqual(sorted(pg.evaluate("window.__store.listenerPaths()")),
                         ["config/live", "config/roster", f"polls/p1/votes/{slug}"])
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        build_board(pg)
        pg.wait_for_timeout(300)
        self.assertEqual(sorted(pg.evaluate("window.__store.listenerPaths()")), ["config/live", "config/roster"])

    def test_results_tab_shows_saved_totals_from_the_board(self):
        pg = self.voter()
        seed_closed_saved(pg, "c1", NOW - 60000, text="Approve the schedule", ballots=0)
        h.seed(pg, "polls/c1", {**h.get(pg, "polls/c1"), "result": saved_result(20, 5)})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_timeout(200)
        text = pg.inner_text("#app")
        self.assertIn("Approve the schedule", text)
        self.assertEqual(h.outcomes(text), ["Passed"])
        self.assertEqual(pg.evaluate("window.__store.readPaths('polls/c1')"), [])

    def test_stale_unsaved_entry_is_counted_once(self):
        """The phone counts a late result itself 30 s after IT received the entry,
        whatever its clock says, with the motion's frozen categories and rule."""
        pg = self.page
        pg.clock.install(time=NOW + 600000)          # the phone's clock is 10 minutes off
        # The phone's own late count needs the Admin sign-in (closed ballots are Admin only).
        pg.add_init_script(h.auth_init(h.LEADER_EMAIL))
        h.open_voter(pg, self.base)
        h.seed_ballots(pg, "c1", h.GROUP2[:4], group="2", weight=0.5)
        locked = roster_locked()
        locked[h.slugify(h.GROUP2[0])] = "1"         # frozen at close as a full vote
        h.seed(pg, "polls/c1", {"text": "Late result", "order": 0, "status": "closed", "voteCount": 4, "archived": False,
                                "deleted": False, "closedAt": h.ts(NOW - 5000), "openedAt": h.ts(NOW - 60000),
                                "lockedGroups": locked, "rule": RULE})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("text=Counting votes")
        pg.clock.run_for(25000)
        self.assertIn("Counting votes", pg.inner_text("#app"))
        self.assertEqual(h.reads(pg, "polls/c1/votes"), 0)
        pg.clock.run_for(6000)
        pg.wait_for_selector("text=Count from the ballots")
        self.assertEqual(h.reads(pg, "polls/c1/votes"), 4)
        # 1 + 0.5 + 0.5 + 0.5 points in favour: the frozen category counted
        self.assertEqual(pg.evaluate("window.__store.reads('polls/c1')"), 5)
        pg.clock.run_for(60000)
        self.assertEqual(h.reads(pg, "polls/c1/votes"), 4)            # once only

    def test_ed_phone_waits_for_the_saved_result_without_reading_ballots(self):
        """Closed ballots are Admin only (voting-14): with the ED password, a late
        result is never counted on the phone; it says the result will come."""
        pg = self.page
        pg.clock.install(time=NOW)
        h.open_voter(pg, self.base)
        h.seed_ballots(pg, "c1", h.GROUP1[:4])
        h.seed(pg, "polls/c1", {"text": "Late result", "order": 0, "status": "closed", "voteCount": 4, "archived": False,
                                "deleted": False, "closedAt": h.ts(NOW - 5000), "openedAt": h.ts(NOW - 60000),
                                "lockedGroups": roster_locked(), "rule": RULE})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("text=Counting votes")
        pg.clock.run_for(31000)
        pg.wait_for_selector("text=The result will appear when leadership's laptop saves it.")
        self.assertEqual(h.outcomes(pg.inner_text("#app")), [])
        pg.clock.run_for(60000)
        self.assertEqual(h.reads(pg, "polls/c1/votes"), 0)

    def test_voter_waits_for_the_board_without_reading_motions(self):
        """No fallback any more: before the board exists, nothing is open for
        phones, and they never listen to the motions."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector("text=Voting starts once the Admin console has been opened.")
        self.assertNotIn("polls", pg.evaluate("window.__store.listenerPaths()"))
        build_board(pg)
        pg.wait_for_selector('button[data-c="favour"]')

    def test_voter_sees_replaced_and_reopened_wording(self):
        pg = self.voter()
        seed_closed_saved(pg, "c1", NOW - 120000, text="Original", supersededBy="c2")
        prior = saved_result(21.5, 6)
        seed_closed_saved(pg, "c2", NOW - 60000, text="The re-vote", order=1, revoteOf="c1",
                          revoteReason="Two ballots were cast under the wrong name.", reopenCount=1, priorResults=[prior])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_timeout(200)
        text = pg.inner_text("#app")
        self.assertIn("Replaced by a re-vote", text)
        self.assertIn("See the re-vote result.", text)
        self.assertIn("Re-vote", text)
        self.assertIn("Reason for the re-vote: Two ballots were cast under the wrong name.", text)
        self.assertIn("Re-opened once. Earlier count: Passed (21.5 to 6 points).", text)

    def test_keyboard_focus_stays_on_the_tile_after_voting(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.focus('button[data-c="against"]')
        pg.keyboard.press("Enter")
        pg.wait_for_selector(".vote[aria-pressed='true']")
        pg.wait_for_timeout(200)
        self.assertEqual(pg.evaluate("document.activeElement.dataset.c"), "against")

    def test_vote_offline_is_not_shown_as_chosen(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.offline(true)")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=No connection. Your vote was not sent. Try again.")
        self.assertEqual(pg.get_attribute('button[data-c="favour"]', "aria-pressed"), "false")
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[1])}"))

    def test_a_busy_database_says_busy_not_no_connection(self):
        """voting-21 (F297): when the whole room votes at once, a vote the
        database gave up on ("aborted", "failed-precondition") says so, not
        "No connection", which sent voters to check a Wi-Fi that was fine."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        for code in ("aborted", "failed-precondition"):
            pg.evaluate(f"window.__store.failTx('{code}', 1)")
            pg.click('button[data-c="favour"]')
            pg.wait_for_selector("text=Not sent: many people are voting at once. Wait a few seconds and tap again.")
            text = pg.inner_text("#app") + pg.inner_text("#toast")
            self.assertNotIn("No connection", text)
            self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[1])}"))
        # The next tap goes through.
        pg.click('button[data-c="favour"]')
        pg.wait_for_function(f"() => window.__store.get('polls/p1/votes/{h.slugify(h.GROUP1[1])}')")

    def test_two_quick_taps_land_in_order(self):
        """voting-21 (F423): a voter who already voted taps Against, then
        Abstain before the first answer: the second tap is what is stored, and
        the phone never says "tell leadership". (The rules' refusal of the
        slower change is covered on the emulator in rules.contention.)"""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{slug}') || {{}}).choice === 'favour'")
        pg.wait_for_selector(".receipt-line")
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="against"]')
        pg.click('button[data-c="abstain"]')
        pg.wait_for_timeout(150)
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{slug}') || {{}}).choice === 'abstain'")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, f"polls/p1/votes/{slug}")["choice"], "abstain")
        self.assertEqual(pg.get_attribute('button[data-c="abstain"]', "aria-pressed"), "true")
        text = pg.inner_text("#app") + pg.inner_text("#toast")
        self.assertNotIn("tell leadership", text)

    def test_a_first_tap_that_lands_late_never_replaces_the_second(self):
        """voting-21 (F76), the page's part: the first tap's send is held up
        and reaches the database only after the second tap's has landed. It
        gives up without writing: the stored ballot and the receipt are the
        second tap. (Without the page passing isLatest, the first tap would
        land last and replace it.)"""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.evaluate(f"window.__store.holdTxRead('polls/p1/votes/{slug}')")
        pg.click('button[data-c="against"]')
        pg.click('button[data-c="abstain"]')
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{slug}') || {{}}).choice === 'abstain'")
        pg.evaluate(f"window.__store.releaseTxRead('polls/p1/votes/{slug}')")
        pg.wait_for_timeout(400)
        b = h.get(pg, f"polls/p1/votes/{slug}")
        self.assertEqual((b["choice"], b["submissionCount"]), ("abstain", 1))
        self.assertIn("Recorded: Abstain.", pg.inner_text(".receipt-line"))
        self.assertEqual(pg.get_attribute('button[data-c="abstain"]', "aria-pressed"), "true")
        text = pg.inner_text("#app") + pg.inner_text("#toast")
        self.assertNotIn("tell leadership", text)
        self.assertNotIn("changed from another device", text)

    def test_vote_refused_after_close_says_closed(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        # meanwhile leadership closed it: the board no longer shows it, and the rules refuse the ballot
        pg.evaluate("window.__store.fail('polls/p1', 'permission-denied', 'w')")
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        build_board(pg)
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('Voting on this motion has closed.')")
        # F237: the phone moved to Results and the toast goes, but the motion's
        # card still says this phone's vote came too late (kept on the phone)
        pg.wait_for_timeout(3000)
        self.assertIn("after voting closed. It was not counted.", pg.inner_text("#r-p1"))
        self.assertNotIn("This phone sent no vote", pg.inner_text("#r-p1"))

    def test_vote_refused_while_open_says_tell_leadership(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.fail('polls/p1', 'permission-denied', 'w')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=Your vote could not be recorded. Please tell leadership.")

    def test_vote_refused_after_close_says_voting_closed(self):
        """The close reached the server first but not yet this phone's board: one
        read of the motion tells the voter voting closed (voting-21)."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})   # config/live left open
        pg.evaluate("window.__store.fail('polls/p1/votes', 'permission-denied', 'w')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=Voting closed before your vote arrived. It was not counted.")
        text = pg.inner_text("#app") + pg.inner_text("#toast")
        self.assertNotIn("Please tell leadership", text)
        self.assertNotIn("Your earlier vote stands", text)

    def test_vote_refused_after_close_keeps_the_earlier_vote(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        pg.click('button[data-c="against"]')
        pg.wait_for_selector("text=Voting closed before your vote arrived. It was not counted. Your earlier vote stands.")
        self.assertEqual(h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[1])}")["choice"], "favour")

    def test_vote_at_daily_limit_says_paper(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.fail('polls/p1/votes', 'resource-exhausted', 'w')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=reached its free daily limit")
        self.assertIn("paper or by show of hands", pg.inner_text("#app"))
        self.assertNotIn("No connection", pg.inner_text("#app"))

    def test_database_silent_but_site_up_mentions_limit(self):
        """No answer from the database for over a minute while the site itself
        answers: the phone says the database is not answering, not "No connection"."""
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.")
        pg.clock.run_for(61000)
        pg.wait_for_selector("text=The internet works but the voting database is not answering.")
        self.assertIn("daily limit may be used up", pg.inner_text("#app"))
        self.assertNotIn("No connection", pg.inner_text("#app"))

    def test_voter_listener_refused_shows_ed_card(self):
        pg = self.voter()
        pg.evaluate("window.__store.fail('config/live', 'permission-denied', 'r')")
        pg.wait_for_selector("#edpw")
        self.assertIn("This phone's sign-in was not accepted. Enter the ED password again.", pg.inner_text("#app"))
        self.assertNotIn("Please enter the ED password again.", pg.inner_text("#app"))

    def test_earlier_results_offline_offers_try_again(self):
        pg = self.voter()
        seed_closed_saved(pg, "c1", NOW - 86400000 * 3)
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        # no connection (the phone has no copy of the history to fall back on)
        pg.evaluate("window.__store.fail('config/history', 'unavailable', 'r')")
        pg.click("#earlier-load")
        pg.wait_for_selector("text=Could not load earlier results. Check your connection.")
        pg.evaluate("window.__store.unfail('config/history')")
        pg.click("#earlier-load")
        pg.wait_for_selector("text=Earlier results")

    def test_voter_page_offline_keeps_the_screen_and_says_so(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.")
        self.assertIn("may be out of date", pg.inner_text("#app"))
        self.assertEqual(pg.locator('button[data-c="favour"]').count(), 1)


# Hold back config/live from the moment the store exists (before the page
# subscribes): the board never arrives until the test releases it.
STALL_BOARD_FROM_START = """Object.defineProperty(window, '__store', { configurable: true, get() { return undefined; },
  set(v) { Object.defineProperty(window, '__store', { value: v, writable: true, configurable: true }); v.stall('config/live'); } });"""


class TestStartingWaits(Base):
    """voting-23, G82 (F448, F187): before the first board arrives, a phone that
    is online says it is still connecting, not "No connection"; "No connection"
    is for a phone that is offline. Sign-in that takes long says so."""

    def test_board_late_while_online_says_still_connecting(self):
        pg = self.page
        pg.clock.install()
        pg.add_init_script(STALL_BOARD_FROM_START)
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_voter(pg, self.base)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Connecting...")
        pg.clock.run_for(16000)
        pg.wait_for_selector("text=Still connecting... Voting will start when it connects. If this stays, switch to mobile data.")
        self.assertNotIn("No connection", pg.inner_text("#app"))
        pg.context.set_offline(True)
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.")
        self.assertNotIn("Still connecting", pg.inner_text("#app"))
        pg.context.set_offline(False)
        pg.wait_for_selector("text=Still connecting...")
        pg.evaluate("window.__store.release('config/live')")
        pg.wait_for_selector("text=No motion open right now")
        self.assertNotIn("connect", pg.inner_text("#app").lower())

    def test_a_board_received_then_lost_still_says_no_connection(self):
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__store.offline(true)")
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.")
        self.assertNotIn("Still connecting", pg.inner_text("#app"))

    def test_slow_sign_in_check_says_keep_open(self):
        pg = self.page
        pg.clock.install()
        pg.add_init_script("window.__authHold = true;")
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_selector("text=Checking sign-in...")
        self.assertNotIn("longer than usual", pg.inner_text("#app"))
        pg.clock.run_for(9000)
        pg.wait_for_selector("text=Checking sign-in... This is taking longer than usual. Keep this page open.")
        pg.evaluate("window.__auth.release()")
        pg.wait_for_selector("#edpw")
        self.assertNotIn("Checking sign-in", pg.inner_text("#app"))


def seed_meeting(pg, mid="m1", **extra):
    d = {"title": "ED department meeting", "date": "2026-11-20", "status": "open", "chair": "", "notes": "",
         "checkIn": True, "archived": False, "deleted": False, "createdAt": h.ts(NOW - 99999)}
    d.update(extra)
    h.seed(pg, f"meetings/{mid}", d)


def keep_receipt(pg, pid, name, choice="favour", picks=None):
    """What a phone keeps after voting (as vote.js keepReceipt), put in by hand."""
    pg.evaluate("""([pid, slug, choice, picks]) => {
        const r = JSON.parse(localStorage.getItem('ed_receipts') || '{}');
        r[pid] = { slug, choice, at: Date.now(), code: 'TEST1' };
        if (picks) r[pid].picks = picks;
        localStorage.setItem('ed_receipts', JSON.stringify(r));
        localStorage.setItem('ed_bound', slug); }""", [pid, h.slugify(name), choice, picks])


def watch_text(pg, *words):
    """Record whether any of these words ever appear on the page (a flash)."""
    pg.evaluate("""(words) => { window.__seen = [];
        new MutationObserver(() => { const t = document.body.innerText;
          words.forEach((w) => { if (t.includes(w) && !window.__seen.includes(w)) window.__seen.push(w); }); })
          .observe(document.body, { childList: true, subtree: true, characterData: true }); }""", list(words))


def set_visible(pg, visible):
    """Hide or show the page as a phone does (Safari behind Zoom, a locked screen)."""
    pg.evaluate("""(v) => {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => !v });
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (v ? 'visible' : 'hidden') });
        document.dispatchEvent(new Event('visibilitychange')); }""", visible)


class TestOwnBallot(Base):
    """voting-21: the phone watches its own ballot while the motion is open
    (F7, F109), and the wording around a missed or repeated vote (F193, F216,
    F218, F414)."""
    allowed_errors = ("permission-denied", "unavailable")

    def voted(self, name=None, choice="favour"):
        name = name or h.GROUP1[0]
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, name)
        pg.click(f'button[data-c="{choice}"]')
        pg.wait_for_selector(".receipt-line")
        pg.wait_for_timeout(200)
        return pg, h.slugify(name)

    def test_phone_says_vote_removed_after_admin_removes_it(self):
        pg, slug = self.voted()
        self.assertIn("You voted", pg.inner_text("#app"))
        pg.evaluate(f"window.__store.del('polls/p1/votes/{slug}')")
        pg.wait_for_selector("text=Your vote is no longer recorded under your name. Please vote again.")
        text = pg.inner_text("#app")
        self.assertNotIn("You voted", text)
        self.assertNotIn("Recorded:", text)
        self.assertEqual(pg.locator(".vote[aria-pressed='true']").count(), 0)
        # voting again puts it right
        pg.click('button[data-c="against"]')
        pg.wait_for_selector("text=You voted Against")
        pg.wait_for_timeout(200)
        self.assertNotIn("no longer recorded", pg.inner_text("#app"))

    def test_phone_says_its_vote_was_changed_elsewhere(self):
        pg, slug = self.voted()
        b = h.get(pg, f"polls/p1/votes/{slug}")
        h.seed(pg, f"polls/p1/votes/{slug}", {**b, "choice": "against", "submissionCount": 2,
                                              "sessionIds": b["sessionIds"] + ["another-device"], "flagged": True})
        pg.wait_for_selector("text=Your recorded vote was changed from another device.")
        text = pg.inner_text("#app")
        self.assertIn("It now says Against. If that was not you, vote again and tell the chair.", text)
        self.assertNotIn("You voted In favour", text)

    def test_phone_says_another_phone_used_its_name(self):
        """Another device or browser (a chat app's own browser, then Safari,
        on one phone) voted under this name: the words allow for both."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        slug = h.slugify(h.GROUP1[0])
        h.seed(pg, f"polls/p1/votes/{slug}", {"name": h.GROUP1[0], "slug": slug, "group": "1", "weight": 1,
                                              "isWriteIn": False, "choice": "favour", "sessionIds": ["another-device"],
                                              "submissionCount": 1, "flagged": False})
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=This name was also used from another device or browser on this motion. If that was not you, tell the chair.")
        self.assertNotIn("Another phone", pg.inner_text("#app"))
        self.assertIn("You voted In favour", pg.inner_text("#app"))

    def test_own_ballot_watch_never_flashes_on_own_vote(self):
        pg, slug = self.voted()
        watch_text(pg, "changed from another device", "no longer recorded", "also used from another device")
        for c in ("against", "abstain", "favour", "favour"):
            pg.click(f'button[data-c="{c}"]')
            pg.wait_for_timeout(150)
        pg.wait_for_timeout(300)
        self.assertEqual(pg.evaluate("window.__seen"), [])
        self.assertIn("You voted In favour", pg.inner_text("#app"))

    def test_results_put_the_latest_closed_motion_first(self):
        pg = self.voter()
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000))
        seed_closed_saved(pg, "main", NOW - 60000, text="The main motion", order=0, meetingId="m1")
        seed_closed_saved(pg, "amd", NOW - 120000, text="The amendment", order=0, meetingId="m1", amends="main")
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('[data-vtab="results"]')
        pg.wait_for_timeout(200)
        first = pg.locator("#app .card.stack").first.inner_text()
        self.assertIn("The main motion", first)
        self.assertIn("Latest result", first)
        self.assertEqual(pg.locator("text=Latest result").count(), 1)

    def test_revote_tells_the_voter_to_vote_again(self):
        pg = self.voter()
        seed_closed_saved(pg, "c1", NOW - 120000, text="Same wording")
        seed_open(pg, "p2", text="Same wording", order=1, revoteOf="c1", revoteReason="Two ballots under the wrong name.")
        h.pick_voter(pg, h.GROUP1[0])
        keep_receipt(pg, "c1", h.GROUP1[0])
        build_board(pg)
        pg.wait_for_selector('button[data-c="favour"]')
        text = pg.inner_text("#app")
        self.assertIn("This is a new vote. Votes from the earlier round do not count here. Please vote again.", text)
        self.assertIn("In the earlier round this phone voted In favour. That vote does not carry over.", text)
        self.assertIn("You have not voted on this yet.", text)
        self.assertNotIn("You can change your vote", text)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=You voted In favour")
        self.assertNotIn("Please vote again", pg.inner_text("#app"))

    def test_hidden_tab_title_says_vote_open(self):
        pg = self.voter()
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 600000), checkIn=False)
        h.seed_poll(pg, pid="p1", status="draft", text="A motion")
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "meetingId": "m1"})
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=No motion open right now")
        normal = pg.title()
        set_visible(pg, False)
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "open", "openedAt": h.ts(NOW)})
        h.build_board(pg)
        pg.wait_for_function("() => document.title.includes('Vote open')")
        self.assertEqual(pg.title(), "Vote open: Motion 1")
        set_visible(pg, True)
        pg.wait_for_function("(t) => document.title === t", arg=normal)

    def test_result_card_says_this_phone_sent_no_vote(self):
        pg = self.voter()
        seed_closed_saved(pg, "c1", NOW - 120000, text="Voted on", order=0)
        seed_closed_saved(pg, "c2", NOW - 60000, text="Missed", order=1)
        h.pick_voter(pg, h.GROUP1[0])
        keep_receipt(pg, "c1", h.GROUP1[0])
        build_board(pg)
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("#r-c2")
        self.assertIn("This phone sent no vote on this motion.", pg.inner_text("#r-c2"))
        self.assertNotIn("This phone sent no vote", pg.inner_text("#r-c1"))

    def test_shared_phone_result_card_says_the_vote_went_under_another_name(self):
        """Fix round 6: the first person votes, taps Switch voter, and the next
        person picks their name. Their result card never says this phone sent
        no vote: it sent one, under another name (which it does not show)."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        a, b = h.GROUP1[1], h.GROUP1[2]
        h.pick_voter(pg, a)
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        pg.on("dialog", lambda d: d.accept())
        h.switch_voter(pg)
        h.pick_voter(pg, b)
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        build_board(pg)
        pg.wait_for_selector("#r-p1 .no-vote")
        card = pg.inner_text("#r-p1")
        self.assertIn("This phone sent no vote under your name on this motion. It sent one under another name.", card)
        self.assertNotIn("This phone sent no vote on this motion.", card)
        self.assertNotIn(a, card)

    def test_switch_voter_without_confirm(self):
        """F298 (voting-23): Switch voter asked with the browser's confirm(); a
        phone browser that stopped showing them made it do nothing. It asks on
        the page: the link, then "Yes, switch"."""
        pg = self.voter()
        pg.evaluate("window.confirm = () => false")
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        pg.click("#switch-voter")
        pg.click("#name-ask-yes")
        pg.wait_for_selector("#search")
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_bound')"))

    def test_resume_rechecks_the_board(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Voting open")
        pg.evaluate("window.__store.mute('config/live')")
        seed_closed_saved(pg, "p1", NOW - 1000, text="Test motion")
        build_board(pg)
        pg.wait_for_timeout(300)
        self.assertIn("Voting open", pg.inner_text("#app"))          # the listener stays silent
        pg.evaluate("window.__store.resetCounts()")
        set_visible(pg, True)
        pg.wait_for_function("() => !document.querySelector('#app').innerText.includes('Voting open')", timeout=9000)
        self.assertEqual(h.reads(pg, "config/live"), 1)
        pg.click('[data-vtab="vote"]')
        pg.wait_for_selector("text=No motion open right now")
        set_visible(pg, True)                                         # again within 5 s: no second read
        pg.wait_for_timeout(300)
        self.assertEqual(h.reads(pg, "config/live"), 1)

    def test_resume_offline_shows_no_connection(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Voting open")
        pg.evaluate("window.__store.mute('config/live')")
        pg.evaluate("window.__store.fail('config/live', 'unavailable', 'r')")
        set_visible(pg, True)
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.", timeout=9000)
        self.assertEqual(pg.locator('button[data-c="favour"]').count(), 1)    # never blocks a vote

    def test_slow_board_check_clears_when_its_answer_comes_late(self):
        """Fix round 6: the board read on coming back took more than 8 s (a slow
        reconnect). The board has not changed, so its listener says nothing:
        the late answer clears "No connection" (it never turns into "finish on
        paper" a minute later)."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Voting open")
        pg.evaluate("window.__store.mute('config/live')")
        pg.evaluate("window.__store.stall('config/live')")
        set_visible(pg, True)
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.", timeout=12000)
        pg.evaluate("window.__store.release('config/live')")
        pg.evaluate("window.__store.unmute('config/live')")
        pg.wait_for_selector("text=No connection", state="detached", timeout=3000)
        self.assertIn("Voting open", pg.inner_text("#app"))

    def test_a_confirmed_vote_clears_no_connection(self):
        """The board read on coming back failed, then the connection came back
        with the board unchanged (no listener news). A vote the server confirms
        reads the board again, and "No connection" goes."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Voting open")
        pg.evaluate("window.__store.mute('config/live')")
        pg.evaluate("window.__store.fail('config/live', 'unavailable', 'r')")
        set_visible(pg, True)
        pg.wait_for_selector("text=No connection. Voting will work again when it reconnects.", timeout=9000)
        pg.evaluate("window.__store.unfail('config/live')")
        pg.evaluate("window.__store.unmute('config/live')")
        pg.wait_for_timeout(500)
        self.assertIn("No connection", pg.inner_text("#app"))    # nothing new from the listener
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        pg.wait_for_selector("text=No connection", state="detached", timeout=3000)

    def test_checkin_refused_after_meeting_ended_says_closed(self):
        pg = self.voter()
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000), checkIn=True)
        h.build_board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-ci="remote"]')
        pg.evaluate("window.__store.mute('config/live')")
        h.seed(pg, "meetings/m1", {**h.get(pg, "meetings/m1"), "status": "closed", "endedAt": h.ts(NOW)})
        h.build_board(pg)
        pg.evaluate("window.__store.fail('meetings/m1/attendance', 'permission-denied', 'w')")
        pg.click('button[data-ci="remote"]')
        pg.wait_for_selector("text=Check-in is closed for this meeting.")
        self.assertNotIn("not available yet", pg.inner_text("#app"))


class TestConsoleBoard(Base):
    allowed_errors = ("permission-denied", "unavailable")

    def live(self, pg):
        return h.get(pg, "config/live")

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

    def test_console_creates_the_board_when_missing_before_enabling_open(self):
        pg = self.admin()
        h.seed_poll(pg, pid="pd", status="draft", text="A draft")
        pg.wait_for_function("() => window.__store.get('config/live') !== null")
        h.tab(pg, "motions")
        # a forced not-found: the board vanished after load; Open heals and tries once more
        pg.evaluate("window.__store.del('config/live')")
        pg.click('#motion-list button[data-act="open"][data-id="pd"]')
        pg.wait_for_function("() => (window.__store.get('config/live') || {}).open")
        self.assertEqual(self.live(pg)["open"]["id"], "pd")
        self.assertEqual(h.get(pg, "polls/pd")["status"], "open")

    def test_save_result_patches_only_its_own_board_entry(self):
        pg = self.console(lambda pg: (seed_closed_saved(pg, "c0", NOW - 120000, order=0), seed_open(pg, "p1", ballots=h.GROUP1[:30], order=1)))
        before = self.live(pg)["results"]["c0"]
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        pg.wait_for_timeout(200)
        live = self.live(pg)
        self.assertEqual(live["results"]["c0"], before)
        self.assertEqual(live["results"]["p1"]["result"]["outcome"], "pass")
        self.assertIsNotNone(live["results"]["p1"]["closedAt"])
        self.assertIsNone(live["open"])
        self.assertEqual(live["lastClosedId"], "p1")

    def test_normal_close_never_shows_the_out_of_date_banner(self):
        pg = self.console(lambda pg: seed_open(pg, ballots=h.GROUP1[:30]), clock=True)
        writes = h.writes(pg, "config/live")
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        pg.clock.fast_forward(15000)
        pg.wait_for_timeout(300)
        self.assertNotIn("out of date", pg.inner_text("#banners"))
        self.assertEqual(h.writes(pg, "config/live") - writes, 2)    # the close and the save, no heal

    def test_stale_board_from_another_laptop_shows_fix_it_banner_and_never_writes_by_itself(self):
        pg = self.console(lambda pg: seed_closed_saved(pg, "c0", NOW - 120000), clock=True)
        live = self.live(pg)
        live["results"]["c0"]["text"] = "Old wording from a laptop a second behind"
        h.seed(pg, "config/live", live)
        writes = h.writes(pg, "config/live")
        pg.clock.fast_forward(11000)
        pg.wait_for_selector("text=The voters' screen is out of date.")
        self.assertEqual(h.writes(pg, "config/live"), writes)
        pg.clock.fast_forward(31000)          # the 30-second cap since the load heal
        pg.click('#banners [data-fix="board"]')
        pg.wait_for_function("() => window.__store.get('config/live').results.c0.text === 'Motion c0'")
        pg.wait_for_function("() => !document.querySelector('#banners').innerText.includes('out of date')")

    def test_board_compare_uses_content_not_a_stored_hash(self):
        pg = self.console(lambda pg: seed_closed_saved(pg, "c0", NOW - 120000), clock=True)
        live = self.live(pg)
        live["changedAt"] = h.ts(1)
        live["results"]["c0"]["closedAt"] = h.ts(2)     # times are left out of the compare
        self.assertNotIn("hash", live)
        h.seed(pg, "config/live", live)
        pg.clock.fast_forward(11000)
        pg.wait_for_timeout(200)
        self.assertNotIn("out of date", pg.inner_text("#banners"))

    def test_board_is_repaired_on_console_load(self):
        pg = self.page
        h.load_admin(pg, self.base)
        seed_closed_saved(pg, "c0", NOW - 120000)
        h.seed(pg, "config/live", {"v": 2, "meeting": None, "open": None, "results": {}, "lastClosedId": None})
        h.unlock_admin(pg)
        pg.wait_for_function("() => (window.__store.get('config/live').results || {}).c0")
        pg.wait_for_function("() => window.__store.get('config/history') !== null")

    def test_board_check_sees_a_motion_whose_id_ends_in_At(self):
        """Motion ids are random, and about 1 in 3,844 ends in "At". Time
        fields are left out of the board compare, but a motion id is never a
        time: the load repair adds such a motion's missing result, and a stale
        entry for it raises the banner (voting-23)."""
        pid = "kQ7vX2mN9pL4rT8wYzAt"
        pg = self.page
        pg.clock.install()
        h.load_admin(pg, self.base)
        seed_closed_saved(pg, pid, NOW - 120000)
        # only its entry is missing (lastClosedId already names it)
        h.seed(pg, "config/live", {"v": 2, "meeting": None, "open": None, "results": {}, "lastClosedId": pid})
        h.unlock_admin(pg)
        pg.wait_for_function("(id) => (window.__store.get('config/live').results || {})[id]", arg=pid)
        pg.wait_for_function("() => window.__store.get('config/history') !== null")
        pg.wait_for_timeout(300)
        live = self.live(pg)
        live["results"][pid]["text"] = "Old wording from a laptop a second behind"
        h.seed(pg, "config/live", live)
        writes = h.writes(pg, "config/live")
        pg.clock.fast_forward(11000)
        pg.wait_for_selector("text=The voters' screen is out of date.")
        self.assertEqual(h.writes(pg, "config/live"), writes)

    def test_board_is_not_rewritten_on_ordinary_snapshots(self):
        pg = self.console(lambda pg: seed_open(pg, ballots=h.GROUP1[:3]))
        writes = h.writes(pg, "config/live")
        for i in range(5):     # votes arriving: the motion's count changes, the board does not
            h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "voteCount": 4 + i})
            pg.wait_for_timeout(50)
        pg.wait_for_timeout(300)
        self.assertEqual(h.writes(pg, "config/live"), writes)

    def test_two_consoles_with_different_roster_names_write_the_board_at_most_once_each(self):
        pg = self.page
        h.load_admin(pg, self.base)
        seed_closed_saved(pg, "c0", NOW - 120000)
        h.unlock_admin(pg)
        pg.wait_for_function("() => window.__store.get('config/live') !== null")
        pg.wait_for_timeout(300)
        first = h.writes(pg, "config/live")
        self.assertLessEqual(first, 1)
        snapshot = h.store(pg)
        # the second laptop: same motions and board, a different list of names
        pg2 = self.browser.new_page()
        errs = []
        h.wire(pg2, errs)
        h.load_admin(pg2, self.base)
        for k, v in snapshot.items():
            h.seed(pg2, k, v)
        h.seed_roster(pg2, added={"zed-other": {"name": "Zed Other"}}, groups={"zed-other": "1"})
        h.unlock_admin(pg2)
        pg2.wait_for_selector("#console:not(.hide)")
        pg2.wait_for_timeout(600)
        self.assertEqual(h.writes(pg2, "config/live"), 0)
        self.assertEqual(errs, [])
        pg2.close()

    def test_close_then_open_quickly_keeps_the_closed_time_on_the_board(self):
        pg = self.console(lambda pg: (seed_open(pg, "p1", ballots=h.GROUP1[:3]), h.seed_poll(pg, pid="p2", status="draft", text="Next", order=1)))
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        h.tab(pg, "motions")
        pg.click('#motion-list button[data-act="close"][data-id="p1"]')
        pg.click('#motion-list button[data-act="open"][data-id="p2"]')
        pg.wait_for_function("() => (window.__store.get('config/live').open || {}).id === 'p2'")
        wait_result(pg)
        pg.wait_for_timeout(200)
        entry = self.live(pg)["results"]["p1"]
        self.assertIsNotNone(entry["closedAt"])
        self.assertIsNotNone(entry["result"])

    def test_reopen_of_the_latest_never_shows_the_banner(self):
        """Re-open of the motion closed last: lastClosedId goes to the next latest
        closed motion by the board's own rule (here one from an earlier day)."""
        def seed(pg):
            seed_closed_saved(pg, "y0", NOW - 2 * 86400000, text="Yesterday", order=0)
            seed_closed_saved(pg, "x0", NOW - 60000, text="Today", order=1)
        pg = self.console(seed, clock=True)
        self.assertEqual(self.live(pg)["lastClosedId"], "x0")
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "x0")
        pg.wait_for_timeout(200)
        pg.click("#r-open")
        pg.fill("#reopen-reason", "Closed early by mistake.")
        pg.click("#reopen-go")
        pg.wait_for_function("() => window.__store.get('polls/x0').status === 'open'")
        self.assertEqual(self.live(pg)["lastClosedId"], "y0")
        pg.clock.fast_forward(15000)
        pg.wait_for_timeout(300)
        self.assertNotIn("out of date", pg.inner_text("#banners"))

    def test_late_close_never_clears_another_motions_open(self):
        pg = self.console(lambda pg: seed_open(pg, "x1", ballots=h.GROUP1[:3]))
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        live = self.live(pg)
        live["open"] = {**live["open"], "id": "y1", "text": "Opened on laptop B"}
        h.seed(pg, "config/live", live)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg, "x1")
        self.assertEqual(self.live(pg)["open"]["id"], "y1")

    def test_offline_close_is_not_queued_so_it_cannot_land_after_a_reopen(self):
        """A close tapped offline fails at once (a transaction, never queued), so
        it cannot land later on a motion re-opened meanwhile. The rules case (a
        close naming an older opening is refused) is in rules.results.test.mjs."""
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        seed_open(pg, ballots=h.GROUP1[:3])
        pg.wait_for_timeout(300)
        pg.evaluate("window.__store.offline(true)")
        h.tab(pg, "results")
        pg.click("#r-close")
        pg.wait_for_selector("text=Not closed: no connection")
        self.assertEqual(pg.evaluate("window.__store.pending()"), 0)
        # another laptop closes and re-opens it meanwhile
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "openedAt": h.ts(NOW + 5000)})
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_timeout(300)
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")

    def test_history_write_failure_never_blocks_the_action(self):
        # an earlier day's motion is on the board; closing today's moves it to history
        pg = self.console(lambda pg: (seed_closed_saved(pg, "c0", NOW - 3 * 86400000), seed_open(pg, ballots=h.GROUP1[:30], order=1)))
        self.assertIn("c0", self.live(pg)["results"])
        pg.evaluate("window.__store.fail('config/history', 'permission-denied', 'w')")
        h.tab(pg, "results")
        pg.click("#r-close")
        p = wait_result(pg)
        self.assertIsNotNone(p["closedAt"])
        self.assertIsNotNone(p["result"]["savedAt"])
        pg.wait_for_selector("text=Past results for voters are out of date.")
        self.assertNotIn("c0", self.live(pg)["results"])
        pg.evaluate("window.__store.unfail('config/history')")
        pg.click('#banners [data-fix="history"]')
        pg.wait_for_function("() => window.__store.get('config/history').entries.some(e => e.id === 'c0')")

    def test_history_is_capped_by_size(self):
        pg = self.admin()
        r = pg.evaluate("""async () => {
            const b = await import('./js/board.js?v=' + window.__V);
            const opts = Array.from({ length: 20 }, (_, i) => ({ id: 'o' + i, label: 'Candidate ' + 'x'.repeat(110) + i, weight: i, count: i }));
            const polls = Array.from({ length: 300 }, (_, i) => ({ id: 'e' + i, text: 'Election ' + 'y'.repeat(480), status: 'closed',
                archived: false, deleted: false, order: i, closedAt: window.__store.ts(1000000 + i * 1000),
                result: { v: 1, kind: 'choice', outcome: 'decided', options: opts, savedAt: window.__store.ts(1) } }));
            const h = b.buildHistory(polls, [], { results: {} });
            return [JSON.stringify(h).length, h.truncated, h.entries.length, h.entries[0].id]; }""")
        size, truncated, n, first = r
        self.assertLess(size, 600000)
        self.assertTrue(truncated)
        self.assertLess(n, 300)
        self.assertEqual(first, "e299")            # newest first


class TestBoardLogic(Base):
    """What phones and the projector are shown is built by js/board.js alone.
    These pin its choices directly (pure functions, no page actions)."""

    def board(self, body):
        """Run `body` with board.js as `b` and `ts(ms)` for a server time."""
        return self.page.evaluate("""async () => {
            const b = await import('./js/board.js?v=' + window.__V);
            const ts = (ms) => window.__store.ts(ms);
            const P = (id, extra) => ({ id, text: 'Motion ' + id, status: 'closed', archived: false, deleted: false, order: 0, ...extra });
            %s
        }""" % body)

    def setUp(self):
        super().setUp()
        self.voter()

    def test_board_meeting_is_the_last_ended(self):
        r = self.board("""
            const a = { id: 'mA', title: 'March', status: 'closed', endedAt: ts(1000000) };
            const c = { id: 'mC', title: 'June', status: 'closed', endedAt: ts(3000000) };
            const later = { id: 'mL', title: 'Trashed', status: 'closed', endedAt: ts(9000000), deleted: true };
            const arch = { id: 'mR', title: 'Archived', status: 'closed', endedAt: ts(8000000), archived: true };
            const open = { id: 'mO', title: 'Today', status: 'open' };
            const id = (m) => (m ? m.id : null);
            return {
              ac: id(b.boardMeeting([a, c])), ca: id(b.boardMeeting([c, a])),
              hidden: id(b.boardMeeting([later, a, arch, c])),
              open: id(b.boardMeeting([a, open, c])),
              openTrashed: id(b.boardMeeting([a, { ...open, deleted: true }])),
              planned: id(b.boardMeeting([{ id: 'mP', status: 'planned' }])),
              board: b.buildBoard([P('p1', { meetingId: 'mA', closedAt: ts(900000) }), P('p2', { meetingId: 'mC', closedAt: ts(2900000) })], [c, a]).meeting.id,
            };""")
        self.assertEqual(r, {"ac": "mC", "ca": "mC", "hidden": "mC", "open": "mO", "openTrashed": "mA",
                             "planned": None, "board": "mC"})

    def test_open_motion_trashed_or_archived_is_not_offered(self):
        r = self.board("""
            const open = (extra) => b.buildBoard([P('p1', { status: 'open', ...extra })], []).open;
            return { shown: open({}) && open({}).id, archived: open({ archived: true }), deleted: open({ deleted: true }) };""")
        self.assertEqual(r, {"shown": "p1", "archived": None, "deleted": None})

    def test_last_closed_never_falls_back_to_an_older_motion(self):
        """The motion closed last in the Trash or archived: the projector waits
        (lastClosedId null), never puts up the verdict before it (voting-22)."""
        r = self.board("""
            const c1 = P('c1', { closedAt: ts(1000000) }), c2 = P('c2', { closedAt: ts(2000000) });
            const last = (polls) => b.buildBoard(polls, []).lastClosedId;
            return {
              both: last([c1, c2]),
              c2Trashed: last([c1, { ...c2, deleted: true }]),
              c2Archived: last([c1, { ...c2, archived: true }]),
              c1Trashed: last([{ ...c1, deleted: true }, c2]),
              c2Reopened: last([c1, { ...c2, status: 'open' }]),
            };""")
        self.assertEqual(r, {"both": "c2", "c2Trashed": None, "c2Archived": None, "c1Trashed": "c2", "c2Reopened": "c1"})

    def test_board_results_follow_the_agenda_not_the_list(self):
        r = self.board("""
            const m = { id: 'm1', status: 'closed', endedAt: ts(5000000) };
            const polls = [
              P('pa', { meetingId: 'm1', order: 2, closedAt: ts(4000000) }),
              P('pz', { meetingId: 'm1', order: 0, closedAt: ts(4100000) }),
              P('pm', { meetingId: 'm1', order: 1, closedAt: ts(4200000) }),
            ];
            const r = b.buildBoard(polls, [m]).results;
            return { keys: Object.keys(r), pos: Object.keys(r).map((k) => r[k].pos), nums: Object.keys(r).map((k) => r[k].number) };""")
        self.assertEqual(r, {"keys": ["pz", "pm", "pa"], "pos": [0, 1, 2], "nums": ["1", "2", "3"]})

    def test_prior_outcome_is_the_latest_earlier_count(self):
        r = self.board("""
            const res = (outcome, f, a) => ({ outcome, weight: { favour: f, against: a, abstain: 0 }, rule: { threshold: 'majority', tieRule: 'tie' } });
            const p = P('p1', { closedAt: ts(4000000), reopenCount: 2, priorResults: [res('fail', 3, 9), res('noq', 2, 1)] });
            const e = b.buildBoard([p], []).results.p1;
            return [e.priorOutcome.outcome, e.priorOutcome.weight];""")
        self.assertEqual(r, ["noq", {"favour": 2, "against": 1}])

    def test_history_leaves_out_a_motion_with_no_saved_result(self):
        """A closed motion whose result is not saved yet stays out of past
        results (and its missing result would make the real database refuse
        the whole history write)."""
        r = self.board("""
            const polls = [P('old', { closedAt: ts(1000000), result: { outcome: 'pass' } }),
                           P('unsaved', { closedAt: ts(1100000) })];
            return b.buildHistory(polls, [], { results: {} }).entries.map((e) => e.id);""")
        self.assertEqual(r, ["old"])

    def test_board_compare_skips_times_but_never_a_motion_id_ending_in_At(self):
        r = self.board("""
            const entry = (extra) => ({ pos: 0, number: '1', text: 'Motion', result: { outcome: 'pass', savedAt: ts(1) }, closedAt: ts(1), ...extra });
            const board = (results, extra) => ({ v: 2, meeting: null, open: null, lastClosedId: null, changedAt: ts(1), results, ...extra });
            return {
              missingAt: b.sameBoard(board({ kQ7vAt: entry() }), board({})),
              staleAt: b.sameBoard(board({ kQ7vAt: entry() }), board({ kQ7vAt: entry({ text: 'Old' }) })),
              missingOther: b.sameBoard(board({ kQ7vA1: entry() }), board({})),
              // times still left out: the board's, an entry's, a result's
              times: b.sameBoard(board({ kQ7vAt: entry() }),
                board({ kQ7vAt: entry({ closedAt: ts(9), result: { outcome: 'pass', savedAt: ts(9) } }) }, { changedAt: ts(9) })),
              keyKept: Object.keys(b.canonical({ results: { xAt: 1 }, changedAt: 1 })),
              idKept: Object.keys(b.canonical({ results: { xAt: 1 } }).results),
              // a map keyed by option ids, deeper down, is compared too
              optionKept: Object.keys(b.canonical({ results: { a: { result: { tally: { oAt: 2, o2: 1 } } } } }).results.a.result.tally),
              // every named time field is still left out, wherever it is
              namedTimes: b.canonical({ x: { changedAt: 1, closedAt: 1, savedAt: 1, openedAt: 1, startedAt: 1, endedAt: 1, createdAt: 1, keep: 1 } }),
              // the entry patch compares an id-like key too, and still never touches a time
              patch: b.boardPatch(board({ kQ7vAt: entry({ closedAt: ts(1) }) }), board({ kQ7vAt: entry({ text: 'New', closedAt: ts(9) }) }))
                .map(([path]) => path.join('.')),
              arity: b.canonical.length,
            };""")
        self.assertEqual(r, {"missingAt": False, "staleAt": False, "missingOther": False, "times": True,
                             "keyKept": ["results"], "idKept": ["xAt"], "optionKept": ["o2", "oAt"],
                             "namedTimes": {"x": {"keep": 1}}, "patch": ["results.kQ7vAt.text"], "arity": 1})

    def test_board_patch_keeps_times_and_writes_new_entries_whole(self):
        r = self.board("""
            const entry = (extra) => ({ pos: 0, number: null, text: 'Motion', kind: 'motion', threshold: 'majority', result: null,
              closedAt: null, revoteOf: null, revoteReason: null, supersededBy: null, reopenCount: 0, priorOutcome: null, ...extra });
            const cur = { v: 2, meeting: null, open: null, lastClosedId: 'p1',
                          results: { p1: entry({ closedAt: ts(1000), text: 'Old wording' }) } };
            const next = { v: 2, meeting: null, open: null, lastClosedId: 'p2',
                           results: { p1: entry({ closedAt: ts(5000), text: 'New wording' }), p2: entry({ pos: 1, closedAt: null }) } };
            const ops = b.boardPatch(cur, next, (id) => 'SERVER-TIME-' + id);
            const same = b.boardPatch(cur, { ...cur }, () => 'X');
            return { ops: ops.map(([p, v]) => [p.join('/'), v]), same };""")
        ops = dict(r["ops"])
        # an existing entry: patched key by key, its time never touched
        self.assertEqual(ops.get("results/p1/text"), "New wording")
        self.assertNotIn("results/p1", ops)
        self.assertFalse([p for p in ops if p.startswith("results/p1/") and p.endswith("At")], ops)
        # a new entry: written whole, its closing time from timeFor
        self.assertIn("results/p2", ops)
        self.assertEqual(ops["results/p2"]["closedAt"], "SERVER-TIME-p2")
        self.assertEqual(ops["results/p2"]["pos"], 1)
        self.assertEqual(ops["results/p2"]["text"], "Motion")
        # the latest closed motion moves
        self.assertEqual(ops.get("lastClosedId"), "p2")
        self.assertEqual(r["same"], [])


class TestRevote(Base):
    allowed_errors = ("permission-denied",)
    def test_revote_keeps_the_original_result_and_links_both(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:30])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        first = wait_result(pg)["result"]
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Two ballots were cast under the wrong name.")
        pg.click("#revote-go")
        pg.wait_for_function("() => window.__store.get('polls/p1').supersededBy")
        orig = h.get(pg, "polls/p1")
        new_id = orig["supersededBy"]
        copy = h.get(pg, f"polls/{new_id}")
        self.assertEqual(orig["result"], first)                 # kept on record
        self.assertEqual(copy["revoteOf"], "p1")
        self.assertEqual(copy["status"], "draft")
        self.assertEqual(copy["text"], orig["text"])
        self.assertEqual(copy["revoteReason"], "Two ballots were cast under the wrong name.")
        log = h.get(pg, "log/" + orig["lastLog"])
        self.assertEqual(log["action"], "revote")
        pg.wait_for_timeout(200)
        self.assertIn("Replaced by a re-vote", pg.inner_text("#results-body"))
        self.assertEqual(pg.locator("#r-open").count(), 0)      # re-open the re-vote instead
        pg.click("#revote-open")
        pg.wait_for_function(f"() => window.__store.get('polls/{new_id}').status === 'open'")
        self.assertEqual(h.get(pg, "config/live")["open"]["revoteOf"], "p1")

    def test_motions_list_has_re_vote_only_when_allowed_and_it_works(self):
        """Re-vote also sits on the motion card (where Re-open is), only when closed, saved and not replaced."""
        pg = self.admin()
        seed_closed_saved(pg, "s1", NOW - 3600000, text="Saved motion", order=0, ballots=30)
        seed_closed_saved(pg, "s2", NOW - 3500000, text="Replaced motion", order=1, supersededBy="s3")
        h.seed(pg, "polls/s3", {"text": "Replaced motion", "order": 2, "status": "draft", "voteCount": 0,
                                "archived": False, "deleted": False, "createdAt": h.ts(NOW - 3400000),
                                "revoteOf": "s2", "revoteReason": "Wrong names."})
        h.seed(pg, "polls/s4", {"text": "Closed, not saved", "order": 3, "status": "closed", "voteCount": 0,
                                "archived": False, "deleted": False, "closedAt": h.ts(NOW - 3300000),
                                "openedAt": h.ts(NOW - 3360000), "createdAt": h.ts(NOW - 3399999),
                                "lockedGroups": roster_locked(), "rule": RULE})
        build_board(pg)
        pg.wait_for_timeout(300)
        h.tab(pg, "motions")
        btn = '#motion-list button[data-act="revote"]'
        pg.wait_for_selector(btn, state="attached")         # under the row's More menu
        self.assertEqual(pg.locator(btn).count(), 1)           # only the saved, not-replaced motion
        self.assertEqual(pg.get_attribute(btn, "data-id"), "s1")
        pg.wait_for_function(f"() => !document.querySelector('{btn}').disabled")
        h.motion_act(pg, "revote", "s1")
        pg.wait_for_selector("#revote-form")
        self.assertTrue(pg.is_visible("#tab-results"))         # switched to Results with this motion
        self.assertEqual(pg.evaluate("document.activeElement.id"), "revote-reason")
        self.assertIn("Saved motion", pg.inner_text("#results-body"))
        pg.fill("#revote-reason", "Two ballots were cast under the wrong name.")
        pg.click("#revote-go")
        pg.wait_for_function("() => window.__store.get('polls/s1').supersededBy")
        new_id = h.get(pg, "polls/s1")["supersededBy"]
        copy = h.get(pg, f"polls/{new_id}")
        self.assertEqual(copy["revoteOf"], "s1")
        self.assertEqual(copy["status"], "draft")
        h.tab(pg, "motions")
        pg.wait_for_timeout(200)
        self.assertEqual(pg.locator(btn).count(), 0)           # replaced now, so no second re-vote

    def test_revote_on_rules_without_it_says_database_update(self):
        """Step-2 page on the step-1 rules (R1): the re-vote link is refused."""
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:30])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        pg.wait_for_timeout(200)
        pg.evaluate("window.__store.fail('polls/p1', 'permission-denied', 'w')")
        # Older rules do not answer this page's rulesVersion (rulesNeedUpdate):
        # since voting-22 (G59) the database-update text needs that, and any
        # other refusal says the database refused the re-vote.
        pg.evaluate("window.__store.fail('rulesVersion', 'permission-denied', 'r')")
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Wrong names.")
        pg.click("#revote-go")
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('needs a database update')")
        self.assertNotIn("supersededBy", h.get(pg, "polls/p1"))

    def test_history_lists_entries_for_a_motion(self):
        pg = self.admin()
        seed_open(pg, ballots=h.GROUP1[:30])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        pg.click("#r-open")
        pg.fill("#reopen-reason", "Closed early by mistake.")
        pg.click("#reopen-go")
        pg.wait_for_function("() => window.__store.get('polls/p1').status === 'open'")
        pg.wait_for_timeout(200)
        pg.click("#motion-history summary")
        pg.wait_for_selector("#motion-history-list li:not(.ed-muted)")
        text = pg.inner_text("#motion-history-list")
        self.assertIn("Re-opened", text)
        self.assertIn("Reason: Closed early by mistake.", text)
        self.assertIn("Earlier count: Passed, 30 to 0 points, quorum met: 30 voted, 24 needed", text)
        self.assertIn("Closed", text)

    def test_change_history_in_settings_with_the_typed_name(self):
        pg = self.admin()
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        pg.click("#name-chip")                             # the name chip in the header
        pg.fill("#log-name", "Kyle")
        pg.click("#name-form button[type=submit]")
        seed_open(pg, ballots=h.GROUP1[:3])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.click("#r-close")
        wait_result(pg)
        pg.click("#open-settings")
        pg.click("#history-load")
        pg.wait_for_selector("#history-list li:not(.ed-muted)")
        self.assertIn("Closed by Kyle.", pg.inner_text("#history-list"))


def close_poll(pg, pid):
    h.seed(pg, f"polls/{pid}", {**h.get(pg, f"polls/{pid}"), "status": "closed", "closedAt": h.ts(NOW)})


class TestVoteSending(Base):
    """A vote on its way (voting-21, G3): the phone shows it is sending at once,
    a message belongs to the motion it is about, a new motion does not take the
    next tap, and the toast never covers the tiles."""
    allowed_errors = ("permission-denied", "unavailable")

    def test_tap_shows_sending_at_once(self):
        """F382: before the server answers, the tapped tile is busy and the phone
        says it is sending."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector('button[data-c="favour"][aria-busy="true"]', timeout=300)
        self.assertIn("Sending your vote... keep this page open.", pg.inner_text("#app"))
        self.assertFalse(pg.is_disabled('button[data-c="against"]'))   # a correction is still possible
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_selector('button[data-c="favour"][aria-pressed="true"]')
        self.assertNotIn("Sending your vote", pg.inner_text("#app"))
        self.assertIsNone(pg.get_attribute('button[data-c="favour"]', "aria-busy"))

    def test_new_motion_holds_tiles_and_toast_names_it(self):
        """F3: motion 2 drawn where motion 1's tiles were does not take the next
        tap: its tiles wait 1.5 s under "New motion", and the toast names it."""
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], number="1", text="First motion")
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertFalse(pg.is_disabled('button[data-c="favour"]'))   # no hold once the name is chosen
        self.assertNotIn("New motion", pg.inner_text("#app"))
        close_poll(pg, "p1")
        seed_open(pg, "p2", ballots=[], number="2", text="Second motion", order=1)
        build_board(pg)
        pg.wait_for_selector("text=Second motion")
        self.assertTrue(pg.is_disabled('button[data-c="favour"]'))
        self.assertIn("New motion", pg.inner_text("#app"))
        pg.clock.run_for(1600)
        pg.wait_for_selector('button[data-c="favour"]:not([disabled])')
        self.assertNotIn("New motion", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')
        pg.wait_for_function("() => document.querySelector('#toast').textContent.includes('Motion 2: In favour recorded.')")
        self.assertIn("Recorded for Motion 2: In favour.", pg.inner_text(".receipt-line"))
        self.assertEqual(h.get(pg, f"polls/p2/votes/{h.slugify(h.GROUP1[1])}")["choice"], "favour")

    def test_new_motion_after_a_quiet_gap_is_not_held(self):
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], number="1")
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        close_poll(pg, "p1")
        build_board(pg)
        pg.wait_for_selector("#r-p1")
        pg.clock.run_for(6000)
        seed_open(pg, "p2", ballots=[], number="2", text="Second motion", order=1)
        build_board(pg)
        pg.wait_for_selector("text=Second motion")
        self.assertFalse(pg.is_disabled('button[data-c="favour"]'))
        self.assertNotIn("New motion", pg.inner_text("#app"))

    def test_toast_does_not_block_a_correction(self):
        """F159: on a small phone with the tiles at the bottom, "recorded" must not
        sit over Against and swallow a quick correction."""
        self.page.set_viewport_size({"width": 375, "height": 548})
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        # room above, so the tiles can sit at the bottom edge of the screen
        pg.evaluate("document.getElementById('app').style.paddingTop = '700px'")
        pg.evaluate("""() => { const r = document.querySelector('.votes').getBoundingClientRect();
            window.scrollBy(0, r.top + r.height / 2 - (window.innerHeight - 44)); }""")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("#toast:not(.hide)")
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{slug}') || {{}}).choice === 'favour'")
        # The page redraws the tiles when the server confirms the vote, so read
        # where Against is and what sits on top of it in one step: a redraw in
        # between would leave the old tile detached, with no position.
        x, y, hit = pg.evaluate("""() => {
            const r = document.querySelector('button[data-c="against"]').getBoundingClientRect();
            const x = r.left + r.width / 2, y = r.top + r.height / 2;
            const e = document.elementFromPoint(x, y); const b = e && e.closest('button');
            return [x, y, b ? b.dataset.c || b.id : (e ? e.id || e.className : null)]; }""")
        self.assertEqual(hit, "against")
        self.assertFalse(pg.is_hidden("#toast"))   # the toast is still up
        pg.mouse.click(x, y)
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{slug}') || {{}}).choice === 'against'")

    def test_late_refusal_names_the_old_motion(self):
        """F281: the phone hears that motion 2 opened before it hears that its vote
        on motion 1 was refused. The message names motion 1, not the ballot on screen."""
        pg = self.voter()
        seed_open(pg, ballots=[], number="1", text="First motion")
        build_board(pg)
        slug = h.slugify(h.GROUP1[1])
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        close_poll(pg, "p1")
        seed_open(pg, "p2", ballots=[], number="2", text="Second motion", order=1)
        build_board(pg)
        pg.wait_for_selector("text=Second motion")
        pg.evaluate("window.__store.fail('polls/p1', 'permission-denied')")
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_selector("text=Motion 1 closed before your vote reached it. It was not counted.")
        text = pg.inner_text("#app")
        self.assertIn("Motion 2 is open now: vote below.", text)
        self.assertNotIn("Voting on this motion has closed.", text)
        self.assertNotIn("Sending your vote", text)
        for c in ("favour", "against", "abstain"):
            self.assertEqual(pg.get_attribute(f'button[data-c="{c}"]', "aria-pressed"), "false")
        self.assertIsNone(h.get(pg, f"polls/p2/votes/{slug}"))
        # and motion 1's result says it
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector("#r-p1")
        self.assertIn("after voting closed. It was not counted.", pg.inner_text("#r-p1"))

    def test_vote_with_no_sign_in_refresh_says_not_sent(self):
        """F348: the sign-in token cannot be refreshed (a phone waking with no
        connection yet): nothing is sent, and the phone says so at once."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate("window.__tokenFail = true")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("text=No connection. Your vote was not sent. Try again.", timeout=3000)
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[1])}"))
        pg.evaluate("window.__tokenFail = false")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")

    def test_close_that_waits_long_offers_reload(self):
        """F348, belt and braces: a Close still waiting after the second "Still
        waiting" offers "Reload this page" (Close is all or nothing)."""
        pg = self.page
        pg.clock.install()
        h.open_admin(pg, self.base)
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        seed_open(pg, ballots=h.GROUP1[:2])
        pg.wait_for_timeout(300)
        h.tab(pg, "results")
        pg.evaluate("window.__store.stall('config/live')")
        pg.click("#r-close")
        pg.clock.run_for(21000)
        pg.wait_for_selector("text=Still waiting for the connection.")
        self.assertEqual(pg.locator("#sheet-actions button").all_inner_texts(), ["Keep waiting"])
        pg.click("#sheet-actions button")
        pg.clock.run_for(21000)
        pg.wait_for_selector("#sheet-actions button >> nth=1")
        self.assertEqual(pg.locator("#sheet-actions button").all_inner_texts(), ["Keep waiting", "Reload this page"])
        self.assertEqual(h.get(pg, "polls/p1")["status"], "open")



def patch_live(pg, **fields):
    """Change the board as the console would (another field, a new meeting title)."""
    live = h.get(pg, "config/live")
    live.update(fields)
    h.seed(pg, "config/live", live)


def meeting(title):
    return {"id": "m1", "title": title, "date": "2026-12-13", "status": "open", "checkIn": False}


SAID = """() => {
    window.__said = [];
    new MutationObserver(() => { const t = document.getElementById('sr-say').textContent; if (t) window.__said.push(t); })
        .observe(document.getElementById('sr-say'), { childList: true, characterData: true, subtree: true });
}"""


class TestVoterRedraw(Base):
    """The voter page redraws on every board or roster change (voting-21, G9):
    what someone typed, opened or scrolled to stays, focus never drops to the
    page body, and a screen reader hears each message once, from one line
    outside the redrawn part."""
    allowed_errors = ("permission-denied", "unavailable")

    def said(self, pg, words, timeout=3000):
        pg.wait_for_function("w => document.getElementById('sr-say').textContent.includes(w)", arg=words, timeout=timeout)

    def test_board_update_keeps_what_is_typed_in_the_name_picker(self):
        """F10: the chair opening a motion, or the Wi-Fi blipping, wiped the
        name being typed, closed the write-in box and dropped the keyboard."""
        pg = self.voter()
        build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        typed = h.GROUP1[0]
        pg.fill("#search", typed)
        n = pg.locator("#namelist li[data-slug]").count()
        self.assertGreaterEqual(n, 1)
        seed_open(pg)                                   # the chair opens a motion
        build_board(pg)
        pg.wait_for_timeout(300)
        pg.evaluate("window.__store.offline(true)")    # and the Wi-Fi blips
        pg.wait_for_timeout(300)
        self.assertEqual(pg.input_value("#search"), typed)
        self.assertEqual(pg.evaluate("document.activeElement.id"), "search")
        self.assertEqual(pg.locator("#namelist li[data-slug]").count(), n)
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_timeout(200)
        pg.click("#writein-btn")                        # the write-in box, part typed
        pg.fill("#writein", "Pat Newlocum-Smi")
        patch_live(pg, meeting=meeting("Department meeting"))
        pg.wait_for_selector("text=Department meeting")
        pg.wait_for_timeout(200)
        self.assertFalse(pg.is_hidden("#writein-box"))
        self.assertEqual(pg.input_value("#writein"), "Pat Newlocum-Smi")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "writein")

    def test_board_update_keeps_focus_on_a_name_in_the_list(self):
        """Voting-21, round 3: keyboard or screen-reader focus on a name
        button dropped to the page when the chair opened a motion (the list
        is drawn again). It stays on that name, with or without a search,
        and goes to the search box if the name left the list."""
        pg = self.voter()
        build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        slug = h.slugify(h.GROUP1[2])
        btn = f'#namelist li[data-slug="{slug}"] button'
        focused = "() => { const a = document.activeElement; const li = a && a.closest('#namelist li'); return li ? li.dataset.slug : a.id || a.tagName; }"
        pg.focus(btn)
        seed_open(pg)                                   # the chair opens a motion
        build_board(pg)
        pg.wait_for_timeout(400)
        self.assertEqual(pg.evaluate(focused), slug)
        pg.fill("#search", h.GROUP1[2][:4])
        pg.focus(btn)
        patch_live(pg, meeting=meeting("Department meeting"))
        pg.wait_for_selector("text=Department meeting")
        pg.wait_for_timeout(200)
        self.assertEqual(pg.evaluate(focused), slug)
        self.assertEqual(pg.input_value("#search"), h.GROUP1[2][:4])
        roster = h.get(pg, "config/roster") or {"groups": {}, "added": {}, "removed": {}}
        h.seed(pg, "config/roster", {**roster, "removed": {slug: True}})   # the name leaves the list
        pg.wait_for_function("(s) => !document.querySelector(`#namelist li[data-slug=\"${s}\"]`)", arg=slug)
        self.assertEqual(pg.evaluate(focused), "search")

    def test_refresh_keeps_the_amendment_fold_open_and_the_scroll_place(self):
        """F156: a refresh closed the amendment fold and scrolled the phone back
        to the tile it had tapped."""
        pg = self.page
        pg.set_viewport_size({"width": 375, "height": 600})
        h.open_voter(pg, self.base)
        seed_open(pg, text="A long motion. " * 60)
        build_board(pg)
        patch_live(pg, open={**h.get(pg, "config/live")["open"], "amendsNumber": "2", "amendsText": "The motion it amends."})
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector("details.amend-fold")
        pg.focus('button[data-c="favour"]')
        pg.evaluate("document.querySelector('details.amend-fold').open = true")
        pg.evaluate("window.scrollTo(0, 0)")
        pg.wait_for_timeout(100)
        roster = h.get(pg, "config/roster") or {"groups": {}, "added": {}, "removed": {}}
        h.seed(pg, "config/roster", {**roster, "writeins": {"zed-locum": {"name": "Zed Locum", "status": "new"}}})
        pg.wait_for_timeout(200)
        patch_live(pg, meeting=meeting("Department meeting"))
        pg.wait_for_selector("text=Department meeting")
        pg.wait_for_timeout(200)
        self.assertTrue(pg.evaluate("document.querySelector('details.amend-fold').open"))
        self.assertLess(pg.evaluate("window.scrollY"), 5)
        self.assertEqual(pg.evaluate("document.activeElement.dataset.c"), "favour")

    def test_screen_reader_hears_voting_open_and_close(self):
        """F14: nothing was spoken when voting opened or closed, and focus
        dropped to the page body after a name was picked or the tab switched."""
        pg = self.voter()
        build_board(pg)
        self.assertEqual(pg.evaluate("document.getElementById('app').contains(document.getElementById('sr-say'))"), False)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector("text=No motion open right now")
        self.assertNotEqual(pg.evaluate("document.activeElement.tagName"), "BODY")
        seed_open(pg, text="Approve the new schedule", number="3")
        build_board(pg)
        self.said(pg, "Voting open. Motion 3: Approve the new schedule")
        pg.focus('button[data-c="favour"]')
        seed_closed_saved(pg, "p1", NOW - 1000, text="Approve the new schedule", number="3")
        build_board(pg)
        self.said(pg, "Voting closed")
        pg.wait_for_function("() => document.activeElement.classList.contains('section-title')")
        seed_open(pg, pid="p2", text="Second motion", order=1)
        build_board(pg)
        pg.wait_for_selector('button[data-c="favour"]:not([disabled])')
        pg.click('button[data-c="favour"]')
        self.said(pg, "recorded")

    def test_messages_are_said_once_and_never_inside_the_redrawn_page(self):
        """F242: a refused vote's alert was read again on every redraw, and the
        answer to Check my recorded vote was never read out."""
        pg = self.voter()
        seed_open(pg)
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(SAID)
        pg.evaluate("window.__store.fail('polls/p1', 'permission-denied', 'w')")
        pg.click('button[data-c="favour"]')
        self.said(pg, "could not be recorded")
        for i in range(3):
            patch_live(pg, meeting=meeting(f"Meeting {i}"))
            pg.wait_for_selector(f"text=Meeting {i}")
        pg.wait_for_timeout(300)
        said = pg.evaluate("window.__said")
        self.assertEqual(len([t for t in said if "could not be recorded" in t]), 1, said)
        self.assertEqual(pg.locator("#app [role=alert], #app [role=status], #app [aria-live]").count(), 0)
        pg.evaluate("window.__store.unfail('polls/p1')")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector("button[data-check]")
        pg.click("button[data-check]")
        self.said(pg, "Recorded under your name")
        self.assertIsNotNone(pg.evaluate("document.activeElement.getAttribute('data-checknote')"))

    def test_name_list_is_buttons_and_says_how_many_match(self):
        """F163: the list claimed to be a pick list (arrow keys did nothing) and
        a search that matched nobody was silent."""
        pg = self.voter()
        pg.wait_for_selector("#namelist li[data-slug]")
        self.assertEqual(pg.locator("#namelist[role=listbox], #namelist [role=option]").count(), 0)
        rows = pg.locator("#namelist li[data-slug]").count()
        self.assertEqual(pg.locator("#namelist li[data-slug] > button").count(), rows)
        pg.fill("#search", "zzz")
        pg.wait_for_timeout(800)
        self.said(pg, "No match")
        pg.fill("#search", h.GROUP1[0].split()[0])
        pg.wait_for_timeout(800)
        n = pg.locator("#namelist li[data-slug]").count()
        self.said(pg, f"{n} name matches" if n == 1 else f"{n} names match")
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("text=Voting as")

    def double_tap_yes(self, width, height):
        """Pick a name, read the question, then tap "Yes, that's me" twice,
        120 ms apart, at one spot."""
        pg = self.page
        pg.set_viewport_size({"width": width, "height": height})
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], text="Motion to approve the revised summer call schedule for the full-time staff.")
        build_board(pg)
        name = h.GROUP1[2]
        pg.fill("#search", name.split()[0])
        pg.click(f'#namelist li[data-slug="{h.slugify(name)}"]')
        pg.wait_for_selector("#name-yes:not([data-wait])")           # Yes waits half a second (voting-21)
        pg.locator("#name-yes").scroll_into_view_if_needed()
        box = pg.locator("#name-yes").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.click(x, y)
        pg.wait_for_timeout(120)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(500)
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(name)}"))
        self.assertNotIn("recorded", pg.inner_text("#toast"))
        self.assertNotIn("New motion", pg.inner_text("#app"))     # a name just chosen, not a new motion
        # A moment later the tiles take a tap as usual.
        pg.click('button[data-c="against"]')
        pg.wait_for_function(f"() => (window.__store.get('polls/p1/votes/{h.slugify(name)}') || {{}}).choice === 'against'")

    def test_double_tap_on_yes_never_casts_a_vote_375(self):
        """A rushed double tap on "Yes, that's me": the second tap landed on
        the vote tile drawn in its place and cast a vote nobody chose."""
        self.double_tap_yes(375, 667)

    def test_double_tap_on_yes_never_casts_a_vote_390(self):
        self.double_tap_yes(390, 844)

    def test_double_tap_on_yes_never_casts_a_vote_320(self):
        self.double_tap_yes(320, 568)

    def double_tap_name(self, width, height):
        """A list of two names; double tap the second, 120 ms apart, at one
        spot. The "Vote as" card drawn above the list pushes "Yes, that's me"
        under the finger: the second tap must not set the name."""
        pg = self.page
        pg.set_viewport_size({"width": width, "height": height})
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], text="Motion to approve the revised summer call schedule for the full-time staff.")
        build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        # A search that two names share, as a shared first name would be.
        q = pg.evaluate("""() => {
            const all = [...document.querySelectorAll('#namelist li[data-slug] button')].map((x) => x.textContent.toLowerCase());
            for (const n of all) for (let i = 0; i + 3 <= n.length; i++) {
              const s = n.slice(i, i + 3);
              if (!s.includes(' ') && all.filter((m) => m.includes(s)).length === 2) return s;
            }
            return null; }""")
        self.assertTrue(q)
        pg.fill("#search", q)
        names = pg.locator("#namelist li[data-slug]")
        self.assertEqual(names.count(), 2)
        second = names.nth(1)
        second.scroll_into_view_if_needed()
        box = second.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.click(x, y)
        pg.wait_for_timeout(120)
        under = pg.evaluate("([x, y]) => (document.elementFromPoint(x, y) || {}).id || ''", [x, y])
        pg.mouse.click(x, y)
        pg.wait_for_timeout(300)
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"), f"second tap landed on #{under}")
        self.assertTrue(pg.locator("#name-yes").is_visible())
        # A moment later "Yes, that's me" takes a tap as usual.
        pg.click("#name-yes:not([data-wait])")
        pg.wait_for_selector("text=Voting as")
        return under

    def test_double_tap_on_a_name_never_skips_the_question_390(self):
        self.double_tap_name(390, 844)

    def test_double_tap_on_a_name_never_skips_the_question_375(self):
        self.double_tap_name(375, 667)

    def double_tap_deep_name(self, width, height, row):
        """The whole list, nothing typed; double tap the name in `row`, 120 ms
        apart, at one spot. The "Vote as" card pushes the list down about two
        rows, so the second tap lands on a name above: the question must
        still name the person tapped first (fix round 4)."""
        pg = self.page
        pg.set_viewport_size({"width": width, "height": height})
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], text="Motion to approve the revised summer call schedule for the full-time staff.")
        build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        target = pg.locator("#namelist li[data-slug]").nth(row)
        target.scroll_into_view_if_needed()
        tapped = target.inner_text().strip()
        box = target.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.click(x, y)
        pg.wait_for_timeout(120)
        under = pg.evaluate("([x, y]) => ((document.elementFromPoint(x, y) || {}).textContent || '').trim()", [x, y])
        pg.mouse.click(x, y)
        pg.wait_for_timeout(200)
        self.assertNotEqual(under, tapped, "the card should move the list under the finger")
        self.assertIn(f"Vote as {tapped}?", pg.inner_text("#name-confirm"), f"second tap landed on {under!r}")
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"))
        # Later, a tap on another name is a real change of mind.
        pg.wait_for_timeout(500)
        pg.locator("#namelist li[data-slug]").nth(0).click()
        first = pg.locator("#namelist li[data-slug]").nth(0).inner_text().strip()
        pg.wait_for_function("(n) => document.querySelector('#name-confirm').textContent.includes('Vote as ' + n + '?')", arg=first)

    def test_double_tap_on_a_name_deep_in_the_list_keeps_the_question_390(self):
        self.double_tap_deep_name(390, 844, 4)
        self.double_tap_deep_name(390, 844, 6)

    def test_double_tap_on_a_name_deep_in_the_list_keeps_the_question_375(self):
        self.double_tap_deep_name(375, 667, 3)
        self.double_tap_deep_name(375, 667, 5)

    def double_tap_write_in(self, width, height):
        """Double tap the write-in Continue: the second tap lands in the list
        moved down by the card, and must not ask about a listed physician."""
        pg = self.page
        pg.set_viewport_size({"width": width, "height": height})
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[], text="Motion to approve the revised summer call schedule for the full-time staff.")
        build_board(pg)
        pg.wait_for_selector("#namelist li[data-slug]")
        pg.click("#writein-btn")
        pg.fill("#writein", "Brand New Locum")
        go = pg.locator("#writein-confirm")
        go.scroll_into_view_if_needed()
        box = go.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.click(x, y)
        pg.wait_for_timeout(120)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(200)
        self.assertIn("Vote as Brand New Locum?", pg.inner_text("#name-confirm"))
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_voter')"))

    def test_double_tap_on_write_in_continue_keeps_the_typed_name_375(self):
        self.double_tap_write_in(375, 667)

    def test_double_tap_on_write_in_continue_keeps_the_typed_name_320(self):
        self.double_tap_write_in(320, 568)

    def test_yes_is_never_read_as_dimmed(self):
        """Focus lands on "Yes, that's me" at once; a screen reader must not
        hear it as dimmed or disabled (aria-disabled), even in the half second
        when a tap on it is ignored (fix round 4)."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        build_board(pg)
        name = h.GROUP1[2]
        pg.fill("#search", name.split()[0])
        pg.evaluate("""() => { window.__ariaOff = [];
            new MutationObserver((ms) => ms.forEach((m) => { if (m.target.id === 'name-yes') window.__ariaOff.push(m.target.getAttribute('aria-disabled')); }))
              .observe(document.getElementById('name-confirm'), { subtree: true, attributes: true, attributeFilter: ['aria-disabled', 'disabled'] }); }""")
        pg.click(f'#namelist li[data-slug="{h.slugify(name)}"]')
        pg.wait_for_selector("#name-yes")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "name-yes")
        self.assertIsNone(pg.get_attribute("#name-yes", "aria-disabled"))
        self.assertFalse(pg.is_disabled("#name-yes"))
        pg.wait_for_timeout(700)
        self.assertEqual(pg.evaluate("window.__ariaOff"), [])
        self.assertEqual(pg.evaluate("document.activeElement.id"), "name-yes")

    def test_focus_stays_in_the_page_after_submitting_several_picks(self):
        """Submit vote is off while sending and once recorded: focus goes to
        the motion's heading, never to the page body."""
        from test_choice import seed_choice          # test_choice imports this file
        pg = self.voter()
        seed_choice(pg, seats=2, style="election")
        build_board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-pick="o1"]')
        pg.click('button[data-pick="o2"]')
        pg.focus("#submit-picks")
        pg.keyboard.press("Enter")
        pg.wait_for_function(f"() => window.__store.get('polls/q1/votes/{slug}')")
        pg.wait_for_selector("#submit-picks[disabled]")
        pg.wait_for_timeout(200)
        self.assertNotEqual(pg.evaluate("document.activeElement.tagName"), "BODY")
        self.assertTrue(pg.evaluate("document.getElementById('app').contains(document.activeElement)"))

    def test_focus_stays_in_the_page_when_the_next_motion_is_held(self):
        """The next motion arrives in one board update while focus is on a
        vote tile: the tiles are off for the hold, so focus goes to the
        motion's heading, and stays in the page after the hold."""
        pg = self.voter()
        seed_open(pg, ballots=[], number="1", text="First motion")
        build_board(pg)
        h.pick_voter(pg, h.GROUP1[1])
        pg.wait_for_selector('button[data-c="favour"]:not([disabled])')
        pg.focus('button[data-c="favour"]')
        close_poll(pg, "p1")
        seed_open(pg, "p2", ballots=[], number="2", text="Second motion", order=1)
        build_board(pg)
        pg.wait_for_selector("text=Second motion")
        self.assertTrue(pg.is_disabled('button[data-c="favour"]'))
        self.assertNotEqual(pg.evaluate("document.activeElement.tagName"), "BODY")
        pg.wait_for_selector('button[data-c="favour"]:not([disabled])')
        pg.wait_for_timeout(100)
        self.assertNotEqual(pg.evaluate("document.activeElement.tagName"), "BODY")


# Fixed evening times (voting-22). 2026-12-13 00:30 UTC is 7:30 pm on Dec 12 in
# Toronto; 2026-10-15 02:30 UTC is 10:30 pm on Oct 14.
DEC12_630PM = 1797118200000    # Date.UTC(2026, 11, 12, 23, 30)
DEC12_730PM = 1797121800000    # Date.UTC(2026, 11, 13, 0, 30)
OCT14_1030PM = 1792031400000   # Date.UTC(2026, 9, 15, 2, 30)
OCT20_NOON = 1792512000000     # Date.UTC(2026, 9, 20, 16, 0)


class TestDatesInAnyZone(Base):
    """Stored and compared dates are Toronto dates (count.js localDate,
    ED_TIME_ZONE) on every device, whatever its own zone. Pages here are opened
    in other zones with fixed evening times, so a date taken in UTC or in the
    device's zone fails on any test machine."""
    allowed_errors = ("permission-denied", "unavailable")

    def zone_page(self, zone):
        pg = self.browser.new_page(timezone_id=zone)
        h.wire(pg, self.errors)
        self.addCleanup(pg.close)
        return pg

    def test_dates_are_toronto_dates_in_any_zone(self):
        for zone in ("UTC", "Europe/London", "Asia/Tokyo", "America/Vancouver"):
            pg = self.zone_page(zone)
            h.open_voter(pg, self.base)
            r = pg.evaluate("""async ([a, b]) => {
                const c = await import('./js/count.js?v=' + window.__V);
                const bd = await import('./js/board.js?v=' + window.__V);
                const ts = (ms) => window.__store.ts(ms);
                const P = (id, ms) => ({ id, text: 'Motion ' + id, status: 'closed', archived: false, deleted: false, order: 0,
                                         closedAt: ts(ms), createdAt: ts(ms - 60000) });
                return { zone: Intl.DateTimeFormat().resolvedOptions().timeZone, tz: c.ED_TIME_ZONE,
                         day: c.localDate(b), early: c.localDate(a), fromTs: c.localDate(ts(b)),
                         board: Object.keys(bd.buildBoard([P('six', a), P('seven', b)], []).results).sort() };
            }""", [DEC12_630PM, DEC12_730PM])
            self.assertEqual(r["zone"], zone)
            self.assertEqual((r["day"], r["early"], r["fromTs"]), ("2026-12-12",) * 3, zone)
            # both closed on Dec 12 in Toronto: both stay on the voters' board
            self.assertEqual(r["board"], ["seven", "six"], zone)
            self.assertEqual(r["tz"], "America/Toronto")

    def test_consoles_in_other_time_zones_agree_on_dates(self):
        """An older motion with no meeting that closed at 10:30 pm in Toronto
        is dated Oct 14 in past results by a console in Toronto and by one in
        London. The London console finds the history the Toronto one wrote
        current (writes nothing), and what London builds never makes the
        Toronto console say past results are out of date."""
        def console(zone, seed, clock=False):
            pg = self.zone_page(zone)
            if clock:
                pg.clock.install()
            h.load_admin(pg, self.base)
            seed_closed_saved(pg, "e1", OCT14_1030PM, text="Older motion")
            seed_closed_saved(pg, "e2", OCT20_NOON, text="Later motion")
            seed(pg)
            h.unlock_admin(pg)
            pg.wait_for_selector("#console:not(.hide)")
            pg.wait_for_function("() => window.__store.get('config/live') !== null && window.__store.get('config/history') !== null")
            pg.wait_for_timeout(500)
            return pg

        def dates(pg):
            return [(e["id"], e["meetingDate"]) for e in h.get(pg, "config/history")["entries"]]

        # The Toronto console builds the board and past results on load.
        toronto = console("America/Toronto", lambda pg: None, clock=True)
        self.assertEqual(dates(toronto), [("e1", "2026-10-14")])
        # The London console signs in to the same database (what Toronto wrote).
        wrote = {p: h.get(toronto, p) for p in ("config/live", "config/history")}
        london = console("Europe/London", lambda pg: [h.seed(pg, p, d) for p, d in wrote.items()])
        self.assertEqual(dates(london), [("e1", "2026-10-14")])
        self.assertEqual(h.writes(london, "config/history"), 0)
        self.assertEqual(h.writes(london, "config/live"), 0)
        built = london.evaluate("""async () => {
            const b = await import('./js/board.js?v=' + window.__V);
            const st = window.__store.dump();
            const polls = Object.entries(st).filter(([k]) => /^polls\\/[^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
            const bd = b.buildBoard(polls, []);
            return b.buildHistory(polls, [], bd).entries.map((e) => [e.id, e.meetingDate]);
        }""")
        self.assertEqual(built, [["e1", "2026-10-14"]])
        # What the London console holds reaches the Toronto console's database.
        h.seed(toronto, "config/history", h.get(london, "config/history"))
        toronto.clock.fast_forward(15000)
        toronto.wait_for_timeout(300)
        for pg in (toronto, london):
            self.assertNotIn("out of date", pg.inner_text("#banners"))



class TestLegacyPassRule(Base):
    """F273 (voting-23, G25): a motion made before voting upgrade step 3 has
    no pass rule of its own. Its row, its Edit box and the board all say
    "more in favour"; with Settings on two-thirds it must not be counted as
    two-thirds when it is re-voted or, as an old draft, opened."""

    TWO = {"v": 1, "weights": {"1": 1, "2": 0.5, "courtesy": 0}, "quorumPercent": 50, "threshold": "twoThirds",
           "tieRule": "tie", "checkIn": True, "retentionYears": 7, "updatedAt": h.ts(NOW - 1000)}
    console = TestConsoleBoard.console
    live = TestConsoleBoard.live

    def open_it(self, pg, pid):
        h.tab(pg, "motions")
        pg.click(f'#motion-list button[data-act="open"][data-id="{pid}"]')
        pg.wait_for_function("p => (window.__store.get('polls/' + p) || {}).status === 'open'", arg=pid)
        return h.get(pg, "polls/" + pid)

    def test_revote_of_legacy_motion_keeps_its_pass_rule(self):
        def seed(pg):
            h.seed(pg, "config/settings", self.TWO)
            seed_meeting(pg, startedAt=h.ts(NOW - 600000))
            seed_closed_saved(pg, "c1", NOW - 300000, meetingId="m1", number="1")
        pg = self.console(seed)
        self.assertNotIn("threshold", h.get(pg, "polls/c1"))
        h.tab(pg, "results")
        pg.select_option("#results-selector select", "c1")
        pg.wait_for_timeout(200)
        pg.click("#r-revote")
        pg.fill("#revote-reason", "Quorum was disputed.")
        pg.click("#revote-go")
        pg.wait_for_function("() => window.__store.get('polls/c1').supersededBy")
        nid = h.get(pg, "polls/c1")["supersededBy"]
        self.assertEqual(h.get(pg, "polls/" + nid)["threshold"], "majority")
        pg.wait_for_selector(f'#motion-list button[data-act="open"][data-id="{nid}"]', state="attached")
        p = self.open_it(pg, nid)
        self.assertEqual(p["rule"]["threshold"], "majority")
        self.assertEqual(self.live(pg)["open"]["threshold"], "majority")

    def test_old_draft_opens_with_the_rule_it_shows(self):
        def seed(pg):
            h.seed(pg, "config/settings", self.TWO)
            seed_meeting(pg, startedAt=h.ts(NOW - 600000))
            h.seed(pg, "polls/pd", {"text": "Old draft", "order": 0, "status": "draft", "voteCount": 0,
                                    "archived": False, "deleted": False, "meetingId": "m1"})
        pg = self.console(seed)
        h.tab(pg, "motions")
        self.assertNotIn("Two-thirds", pg.inner_text("#motion-list"))
        p = self.open_it(pg, "pd")
        self.assertEqual((p["threshold"], p["rule"]["threshold"]), ("majority", "majority"))
        self.assertEqual(p["rule"]["quorumPercent"], 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
