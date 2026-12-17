"""Check-in, remote and vote receipts (voting upgrade step 7, V11; no proxies).

A check-in is one optional tap ("In the room" or "Remote") while the meeting is
open; it never blocks voting. The Admin console shows attendance, can add or remove
someone, and shows "Remote" and each ballot's receipt code. The phone keeps its
receipt and can check what is recorded under its name.
"""
import io
import unittest
import zipfile

import harness as h
from base import Base
from test_saved_results import seed_open, wait_result, NOW
from test_meetings import seed_meeting
from test_choice import seed_choice


def board(pg):
    pg.evaluate("""async () => { const b = await import('./js/board.js?v=' + window.__V); const st = window.__store.dump();
        const polls = Object.entries(st).filter(([k]) => /^polls[/][^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
        const ms = Object.entries(st).filter(([k]) => /^meetings[/][^/]+$/.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
        window.__store.set('config/live', b.buildBoard(polls, ms)); }""")


def reload_phone(pg, snapshot):
    """Reload the phone page. The test database and sign-in start empty again,
    so the data is put back and the ED password typed again; what the phone
    kept (localStorage) stays, as on a real phone."""
    pg.reload()
    pg.wait_for_function("() => window.__store !== undefined")
    for k, v in snapshot.items():
        h.seed(pg, k, v)
    pg.wait_for_selector("#edpw")
    pg.fill("#edpw", "test-ed-password")
    pg.click("#edgo")


class TestCheckIn(Base):
    allowed_errors = ("permission-denied",)

    def setup_voter(self, check_in=True, status="open", text="Test motion", clock=False):
        pg = self.page
        if clock:
            pg.clock.install()
        h.open_voter(pg, self.base)
        seed_meeting(pg, status=status, startedAt=h.ts(NOW - 60000), checkIn=check_in)
        seed_open(pg, ballots=[], meetingId="m1", text=text)
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        return pg

    def test_double_tap_skip_never_casts_a_vote(self):
        """F1: a quick second tap on Skip landed on a vote tile that had just
        moved up under the finger. The card now sits under the ballot."""
        self.page.set_viewport_size({"width": 360, "height": 740})
        pg = self.setup_voter(text="Approve the minutes")
        slug = h.slugify(h.GROUP1[0])
        before = pg.eval_on_selector(".votes", "e => e.getBoundingClientRect().top + window.scrollY")
        pg.locator('button[data-ci="skip"]').scroll_into_view_if_needed()
        box = pg.locator('button[data-ci="skip"]').bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.click(x, y)
        pg.mouse.click(x, y)
        pg.wait_for_timeout(400)
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{slug}"))
        after = pg.eval_on_selector(".votes", "e => e.getBoundingClientRect().top + window.scrollY")
        self.assertEqual(before, after)

    def test_ballot_comes_first_on_a_small_phone(self):
        """F243: on an iPhone SE view the check-in card pushed the vote tiles
        below the screen."""
        self.page.set_viewport_size({"width": 375, "height": 553})
        pg = self.setup_voter()
        bottom = pg.eval_on_selector(".votes", "e => e.getBoundingClientRect().bottom")
        self.assertLessEqual(bottom, 553)
        follows = pg.evaluate("""() => !!(document.querySelector('.votes').compareDocumentPosition(
            document.querySelector('.checkin-card')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
        self.assertTrue(follows)

    def test_card_stays_above_the_empty_state_with_no_motion_open(self):
        pg = self.voter()
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector(".checkin-card")
        above = pg.evaluate("""() => !!(document.querySelector('.checkin-card').compareDocumentPosition(
            document.querySelector('.ed-empty')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
        self.assertTrue(above)

    def test_room_and_remote_look_the_same(self):
        """F284: 'In the room' was the one filled button, so a fast tap listed a
        remote person as in the room. The vote tiles are the only filled action."""
        pg = self.setup_voter()
        for mode in ("room", "remote"):
            self.assertIn("ed-btn-tinted", pg.get_attribute(f'button[data-ci="{mode}"]', "class"))
        self.assertIsNone(pg.query_selector(".checkin-card .ed-btn-filled"))

    def test_after_skip_check_in_can_be_reopened(self):
        """F240: Skip used to hide check-in for the rest of the meeting."""
        pg = self.setup_voter()
        slug = h.slugify(h.GROUP1[0])
        pg.click('button[data-ci="skip"]')
        pg.wait_for_selector("#ci-again")
        self.assertIn("Not checked in.", pg.inner_text("#app"))
        # 'Not you?' and the same name: the line is still there
        pg.click("#change-name")
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector("#ci-again")
        pg.click("#ci-again")
        pg.click('button[data-ci="remote"]')
        pg.wait_for_function(f"() => (window.__store.get('meetings/m1/attendance/{slug}') || {{}}).mode === 'remote'")
        pg.wait_for_selector("text=Checked in: remote.")

    def test_change_offers_keep_not_skip(self):
        """F308: Change then Skip looked like taking back a check-in that the
        server still holds. Only Admin can take a name off attendance."""
        pg = self.setup_voter()
        slug = h.slugify(h.GROUP1[0])
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Checked in: in the room.")
        pg.click("#ci-change")
        pg.wait_for_selector(".checkin-card")
        self.assertIsNone(pg.query_selector('button[data-ci="skip"]'))
        self.assertIn("To take your name off attendance, ask the chair.", pg.inner_text(".checkin-card"))
        pg.click('button[data-ci="keep"]')
        pg.wait_for_selector("text=Checked in: in the room.")
        self.assertIsNone(pg.query_selector(".checkin-card"))
        self.assertEqual(h.get(pg, f"meetings/m1/attendance/{slug}")["mode"], "room")

    def test_check_in_offline_is_never_queued(self):
        """F61: offline, the check-in said 'Not sent' but was queued and sent
        later while the phone still asked the person to check in."""
        pg = self.setup_voter()
        slug = h.slugify(h.GROUP1[0])
        pg.evaluate("window.__store.offline(true)")
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Not sent: no connection. Try again.")
        self.assertEqual(pg.evaluate("window.__store.pending()"), 0)
        pg.evaluate("window.__store.offline(false)")
        pg.wait_for_timeout(400)
        self.assertIsNone(h.get(pg, f"meetings/m1/attendance/{slug}"))

    def test_check_in_that_answers_late_is_shown(self):
        """F61: no answer in 10 s says so and keeps waiting; a late answer for
        the same open meeting is shown as checked in."""
        pg = self.setup_voter(clock=True)
        slug = h.slugify(h.GROUP1[0])
        pg.evaluate("window.__store.stall('meetings/m1/attendance')")
        pg.click('button[data-ci="room"]')
        pg.clock.run_for(11000)
        pg.wait_for_selector("text=No answer yet. Tap again, or wait.")
        self.assertNotIn("Not sent", pg.inner_text("#app"))
        pg.evaluate("window.__store.release('meetings/m1/attendance')")
        pg.clock.run_for(1000)
        pg.wait_for_selector("text=Checked in: in the room.")
        self.assertEqual(h.get(pg, f"meetings/m1/attendance/{slug}")["mode"], "room")
        self.assertIsNone(pg.query_selector(".checkin-card"))

    def test_failed_message_does_not_carry_to_next_meeting(self):
        """F221: a failed check-in message showed again on the next meeting's card."""
        pg = self.setup_voter()
        pg.evaluate("window.__store.fail('meetings/m1/attendance', 'unavailable', 'w')")
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Not sent: no connection. Try again.")
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        h.seed(pg, "meetings/m1", {**h.get(pg, "meetings/m1"), "status": "closed", "endedAt": h.ts(NOW)})
        seed_meeting(pg, mid="m2", title="Second meeting", date="2026-11-21", status="open", startedAt=h.ts(NOW))
        board(pg)
        pg.wait_for_selector("text=Second meeting, Sat, Nov 21.")
        pg.click('[data-vtab="vote"]')   # a motion closing shows Results
        pg.wait_for_selector("text=Checking in to Second meeting.")
        self.assertNotIn("Not sent", pg.inner_text(".checkin-card"))

    def test_check_in_is_offered_once_and_never_required(self):
        pg = self.setup_voter()
        self.assertIn("Checking in to ED department meeting.", pg.inner_text("#app"))
        pg.click('button[data-c="favour"]')                 # voting works without checking in
        pg.wait_for_function(f"() => window.__store.get('polls/p1/votes/{h.slugify(h.GROUP1[0])}')")
        pg.click('button[data-ci="room"]')
        pg.wait_for_function(f"() => window.__store.get('meetings/m1/attendance/{h.slugify(h.GROUP1[0])}')")
        a = h.get(pg, f"meetings/m1/attendance/{h.slugify(h.GROUP1[0])}")
        self.assertEqual((a["mode"], a["name"]), ("room", h.GROUP1[0]))
        pg.wait_for_selector("text=Checked in: in the room.")
        self.assertNotIn("Checking in to", pg.inner_text("#app"))
        snapshot = h.store(pg)
        reload_phone(pg, snapshot)
        pg.wait_for_selector('button[data-c="favour"]')
        self.assertNotIn("Checking in to", pg.inner_text("#app"))   # once per meeting on this phone
        pg.click("#ci-change")
        pg.click('button[data-ci="remote"]')
        pg.wait_for_function(f"() => window.__store.get('meetings/m1/attendance/{h.slugify(h.GROUP1[0])}').mode === 'remote'")

    # ---- voting-21: a shared phone (F75, F157) ----
    def test_shared_phone_keeps_each_names_receipt_and_check_in(self):
        """F75: on a shared phone the second person's receipt and check-in
        replaced the first person's."""
        pg = self.setup_voter()
        a, b = h.GROUP1[0], h.GROUP1[1]
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Checked in: in the room.")
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        code_a = pg.inner_text(".receipt-line .receipt-code")
        pg.evaluate("window.confirm = () => true")
        h.switch_voter(pg)
        h.pick_voter(pg, b)
        pg.wait_for_selector(".checkin-card")                     # B has not checked in
        pg.click('button[data-ci="remote"]')
        pg.wait_for_selector("text=Checked in: remote.")
        pg.click('button[data-c="against"]')
        pg.wait_for_selector(".receipt-line")
        self.assertNotEqual(pg.inner_text(".receipt-line .receipt-code"), code_a)
        h.switch_voter(pg)
        h.pick_voter(pg, a)
        pg.wait_for_selector('button[data-c="favour"][aria-pressed="true"]')
        self.assertIn("You voted In favour", pg.inner_text("#app"))
        self.assertEqual(pg.inner_text(".receipt-line .receipt-code"), code_a)
        self.assertIn("Checked in: in the room.", pg.inner_text("#app"))
        self.assertIsNone(pg.query_selector(".checkin-card"))
        # After close, A's result card still has her receipt.
        p = h.get(pg, "polls/p1")
        h.seed(pg, "polls/p1", {**p, "status": "closed", "closedAt": h.ts(NOW), "result": {"v": 1, "kind": "motion", "outcome": "noq",
            "weight": {"favour": 1, "against": 1, "abstain": 0}, "count": {"favour": 1, "against": 1, "abstain": 0}, "totalVotes": 2,
            "quorumCount": 2, "quorumNeeded": 24, "eligible": 48, "rule": p["rule"], "savedAt": h.ts(NOW)}})
        board(pg)
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector(".receipt-box")
        self.assertIn(code_a, pg.inner_text(".receipt-box"))

    def test_not_you_after_check_in_warns(self):
        """F157: a check-in under a mis-tapped name stays; Not you? says so and
        tells the voter to tell the chair. Cancel keeps the name."""
        pg = self.setup_voter()
        a = h.GROUP1[0]
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Checked in: in the room.")
        # Asked on the page (voting-23), never in a browser box.
        boxes = []
        pg.on("dialog", lambda d: (boxes.append(d.message), d.dismiss()))
        pg.click("#change-name")
        pg.wait_for_selector("#name-ask-box")
        said = pg.inner_text("#name-ask-box")
        self.assertIn(f"You checked in as {a}.", said)
        self.assertIn("That check-in stays. Tell the chair", said)
        pg.click("#name-ask-no")
        pg.wait_for_selector("#name-ask-box", state="detached")
        self.assertIn(f"Voting as {a}", pg.inner_text("#app"))   # Cancel keeps the name
        pg.click("#change-name")
        pg.click("#name-ask-yes")
        pg.wait_for_selector("#search")
        self.assertEqual(boxes, [])
        self.assertEqual(h.get(pg, f"meetings/m1/attendance/{h.slugify(a)}")["mode"], "room")

    def test_not_you_without_a_check_in_asks_nothing(self):
        pg = self.setup_voter()
        said = []
        pg.on("dialog", lambda d: (said.append(d.message), d.dismiss()))
        pg.click("#change-name")
        pg.wait_for_selector("#search")
        self.assertEqual(said, [])

    def test_skip_hides_the_card(self):
        pg = self.setup_voter()
        pg.click('button[data-ci="skip"]')
        pg.wait_for_selector("#ci-again")
        self.assertNotIn("Checking in to", pg.inner_text("#app"))
        self.assertIn("Not checked in. Check in", pg.inner_text("#app"))
        self.assertIsNone(h.get(pg, f"meetings/m1/attendance/{h.slugify(h.GROUP1[0])}"))

    def test_no_card_when_check_in_is_off(self):
        pg = self.setup_voter(check_in=False)
        self.assertNotIn("Checking in to", pg.inner_text("#app"))

    def test_check_in_on_rules_without_it_says_not_available_yet(self):
        pg = self.setup_voter()
        pg.evaluate("window.__store.fail('meetings/m1/attendance', 'permission-denied', 'w')")
        pg.click('button[data-ci="room"]')
        pg.wait_for_selector("text=Check-in is not available yet.")

    def test_check_in_offline_says_not_sent(self):
        pg = self.setup_voter()
        pg.evaluate("window.__store.fail('meetings/m1/attendance', 'unavailable', 'w')")
        pg.click('button[data-ci="remote"]')
        pg.wait_for_selector("text=Not sent: no connection. Try again.")


class TestReceipts(Base):
    def test_receipt_matches_leadership_view(self):
        pg = self.voter()
        seed_open(pg, ballots=[])
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="against"]')
        pg.wait_for_selector(".receipt-line")
        code = pg.inner_text(".receipt-line .receipt-code")
        # voting-23 (F106): five characters, a hyphen, five more
        self.assertRegex(code, r"^[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}$")
        self.assertIn("Recorded: Against. Receipt", pg.inner_text(".receipt-line"))
        ballot = h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[0])}")
        # what the console computes from the stored ballot
        console = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceiptFull('p1', v)", ballot)
        self.assertEqual(console, code)
        # the first five characters are the code earlier releases showed
        old = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceipt('p1', v)", ballot)
        self.assertEqual(code[:5], old)
        pg.click('button[data-c="favour"]')                 # a change: a new receipt
        pg.wait_for_function(f"() => document.querySelector('.receipt-line').textContent.includes('In favour')")
        self.assertNotEqual(pg.inner_text(".receipt-line .receipt-code"), code)

    def test_with_storage_refused_the_receipt_stays_while_the_page_is_open(self):
        # Safari "Block All Cookies", some in-app browsers (review round 4): the page
        # used to forget "Recorded" on the next redraw.
        self.page.add_init_script("""for (const n of ['localStorage', 'sessionStorage'])
            Object.defineProperty(window, n, { configurable: true,
              get() { throw new DOMException('The operation is insecure.', 'SecurityError'); } });""")
        pg = self.voter()
        seed_open(pg, ballots=[])
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="against"]')
        pg.wait_for_selector(".receipt-line")
        code = pg.inner_text(".receipt-line .receipt-code")
        pg.click('[data-vtab="results"]')
        pg.click('[data-vtab="vote"]')
        pg.wait_for_selector(".receipt-line")
        self.assertEqual(pg.inner_text(".receipt-line .receipt-code"), code)

    def test_with_storage_refused_the_device_id_is_marked(self):
        """F9 (voting-23): with no storage at all the device id lives only for
        this page, so it starts "m-" and the console can say why a reload
        looks like a second device."""
        self.page.add_init_script("""for (const n of ['localStorage', 'sessionStorage'])
            Object.defineProperty(window, n, { configurable: true,
              get() { throw new DOMException('The operation is insecure.', 'SecurityError'); } });""")
        pg = self.voter()
        seed_open(pg, ballots=[])
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="against"]')
        pg.wait_for_selector(".receipt-line")
        ids = h.get(pg, f"polls/p1/votes/{h.slugify(h.GROUP1[0])}")["sessionIds"]
        self.assertEqual(len(ids), 1)
        self.assertTrue(ids[0].startswith("m-"), ids)
        self.assertLessEqual(len(ids[0]), 100)   # firestore.rules isSessionId

    def test_with_only_local_storage_refused_a_reload_keeps_the_device_id(self):
        """F9 (voting-23): sessionStorage still works in some browsers that
        refuse localStorage; the device id kept there survives a reload, so
        the same phone is not flagged as two."""
        self.page.add_init_script("""Object.defineProperty(window, 'localStorage', { configurable: true,
              get() { throw new DOMException('The operation is insecure.', 'SecurityError'); } });""")
        pg = self.page
        pg.goto(f"{self.base}/index.html")
        pg.wait_for_function("() => window.__store !== undefined")
        sid = "async () => (await import('./js/db.js?v=' + window.__V)).getSessionId()"
        before = pg.evaluate(sid)
        self.assertFalse(before.startswith("m-"), before)
        pg.reload()
        pg.wait_for_function("() => window.__store !== undefined")
        self.assertEqual(pg.evaluate(sid), before)

    def test_vote_that_times_out_but_landed_is_shown_as_recorded(self):
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        # the vote reaches the server but the answer never comes back in time
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        sid = pg.evaluate("localStorage.getItem('ed_session_id')")
        h.seed(pg, f"polls/p1/votes/{slug}", {"name": h.GROUP1[0], "slug": slug, "group": "1", "weight": 1, "isWriteIn": False,
            "choice": "favour", "sessionIds": [sid], "submissionCount": 1, "flagged": False})
        pg.clock.run_for(16000)
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_selector(".receipt-line")
        self.assertNotIn("not sent", pg.inner_text("#app"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)
        expected = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceiptFull('p1', v)", h.get(pg, f"polls/p1/votes/{slug}"))
        self.assertEqual(pg.inner_text(".receipt-line .receipt-code"), expected)

    def test_vote_that_times_out_as_the_motion_closes_is_not_called_unsent(self):
        """The vote landed, then Admin closed before the answer came back: the
        phone's own check is refused (closed ballots are Admin only), so it must
        not say "not sent", only that it may have counted."""
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")
        pg.click('button[data-c="favour"]')
        sid = pg.evaluate("localStorage.getItem('ed_session_id')")
        h.seed(pg, f"polls/p1/votes/{slug}", {"name": h.GROUP1[0], "slug": slug, "group": "1", "weight": 1, "isWriteIn": False,
            "choice": "favour", "sessionIds": [sid], "submissionCount": 1, "flagged": False})
        pg.clock.run_for(16000)
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_selector("text=Voting closed before this phone heard back.")
        self.assertNotIn("not sent", pg.inner_text("#app"))
        # F237: once the phone hears of the close it moves to Results; the card
        # still says what happened, and the phone is locked to the name (a
        # ballot may be stored under it)
        board(pg)
        pg.wait_for_selector("#r-p1")
        self.assertIn("This phone could not confirm your vote. Ask ED leadership to check under your name.", pg.inner_text("#r-p1"))
        self.assertNotIn("This phone sent no vote", pg.inner_text("#r-p1"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)

    def test_vote_answered_after_both_timeouts_gets_receipt_and_lock(self):
        """F59: no answer to the vote (15 s) nor to the check (10 s): the phone
        does not say "not sent", because the send is still trying. When it lands,
        the phone keeps the receipt and the lock, as for any vote."""
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.wait_for_selector('button[data-c="favour"]')
        pg.evaluate(f"window.__store.stall('polls/p1/votes/{slug}')")   # the send and the check both wait
        pg.click('button[data-c="favour"]')
        pg.clock.run_for(26000)
        pg.wait_for_selector("text=Not confirmed yet")
        text = pg.inner_text("#app")
        self.assertNotIn("not sent", text)
        self.assertIn("It keeps trying while this page is open. If this stays, tap your choice again.", text)
        self.assertIsNone(pg.evaluate("localStorage.getItem('ed_bound')"))
        pg.evaluate(f"window.__store.release('polls/p1/votes/{slug}')")
        pg.wait_for_selector(".receipt-line")
        self.assertNotIn("Not confirmed yet", pg.inner_text("#app"))
        self.assertEqual(pg.evaluate("localStorage.getItem('ed_bound')"), slug)
        self.assertEqual(h.get(pg, f"polls/p1/votes/{slug}")["choice"], "favour")
        self.assertEqual(pg.get_attribute('button[data-c="favour"]', "aria-pressed"), "true")

    def test_check_my_vote_detects_a_change(self):
        """The check reads this name's ballot while the motion is open (once it
        closes, only Admin can read ballots)."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        pg.click("button[data-check='p1']")
        pg.wait_for_selector("text=It matches this phone's receipt.")
        self.assertIn("Recorded under your name: In favour.", pg.inner_text("#app"))
        # a new vote replaces the receipt, so the earlier check goes
        pg.click('button[data-c="against"]')
        pg.wait_for_selector("button[data-check='p1']")
        # someone changes the stored ballot under this name before this phone's
        # own-ballot watch (voting-21) has heard: the check still finds it
        pg.evaluate("window.__store.mute('polls/p1/votes')")
        b = h.get(pg, f"polls/p1/votes/{slug}")
        h.seed(pg, f"polls/p1/votes/{slug}", {**b, "choice": "favour", "submissionCount": 3})
        pg.click("button[data-check='p1']")
        pg.wait_for_selector("text=It does not match this phone's receipt. Please tell leadership.")
        # and once the watch hears, the phone says so by itself
        pg.evaluate("window.__store.unmute('polls/p1/votes')")
        pg.wait_for_selector("text=Your recorded vote was changed from another device. It now says In favour.")

    def test_receipt_matches_takes_old_and_new_codes_only(self):
        """F106: a five-character receipt from a phone of an earlier release
        still checks; an empty or cut-short code never matches."""
        pg = self.voter()
        r = pg.evaluate("""async () => { const c = await import('./js/count.js?v=' + window.__V);
            const v = { slug: 'pat-example', choice: 'pick', picks: ['o3', 'o1'], submissionCount: 2 };
            const full = c.ballotReceiptFull('q1', v), old = c.ballotReceipt('q1', v);
            const sorted = c.ballotReceiptFull('q1', { ...v, picks: ['o1', 'o3'] });
            return { full, old, sorted, fullOk: c.receiptMatches(full, 'q1', v), oldOk: c.receiptMatches(old, 'q1', v),
              empty: c.receiptMatches('', 'q1', v), part: c.receiptMatches(old.slice(0, 3), 'q1', v),
              head: c.receiptMatches(full.slice(0, 8), 'q1', v), none: c.receiptMatches(undefined, 'q1', v),
              other: c.receiptMatches(full, 'q2', v),
              direct: c.receiptCodeFull('q1', 'pat-example', 'pick', ['o3', 'o1'], 2) }; }""")
        self.assertRegex(r["full"], r"^[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}$")
        self.assertEqual(r["full"][:5], r["old"])
        self.assertEqual(r["direct"], r["full"])
        self.assertEqual(r["sorted"][6:], r["full"][6:])     # the second part ignores the stored order of picks
        self.assertTrue(r["fullOk"])
        self.assertTrue(r["oldOk"])
        for k in ("empty", "part", "head", "none", "other"):
            self.assertFalse(r[k], k)

    def test_check_compares_picks_not_only_the_code(self):
        """F106: in a large election someone could change a colleague's picks
        many times until the short code came out the same, and Check my
        recorded vote said it matched. The phone now also compares what it
        recorded, and names the picks."""
        pg = self.voter()
        opts = [{"id": f"o{i}", "label": f"Dr {chr(64 + i)}"} for i in range(1, 9)]
        seed_choice(pg, seats=5, style="election", options=opts, optionIds=[o["id"] for o in opts])
        board(pg)
        slug = h.slugify(h.GROUP1[0])
        h.pick_voter(pg, h.GROUP1[0])
        for i in range(1, 6):
            pg.click(f'button[data-pick="o{i}"]')
        pg.click("#submit-picks")
        pg.wait_for_selector(".receipt-line")
        # Someone else changes the picks, and this phone's code is made to be
        # the stored ballot's code (as if a search had found a ballot with the
        # same code). The own-ballot watch does not hear it in time. The
        # receipt's change count is made to match too, so only the picks
        # comparison can tell the two apart.
        pg.evaluate("window.__store.mute('polls/q1/votes')")
        b = h.get(pg, f"polls/q1/votes/{slug}")
        tampered = {**b, "picks": ["o2", "o6", "o7", "o8", "o3"], "submissionCount": 2}
        h.seed(pg, f"polls/q1/votes/{slug}", tampered)
        pg.evaluate("""async (v) => { const c = await import('./js/count.js?v=' + window.__V);
            const r = JSON.parse(localStorage.getItem('ed_receipts'));
            const set = (e) => { e.code = c.ballotReceipt('q1', v); if (c.ballotReceiptFull) e.full = c.ballotReceiptFull('q1', v);
              e.n = v.submissionCount; };
            set(r.q1); Object.values(r.q1.bySlug || {}).forEach(set);
            localStorage.setItem('ed_receipts', JSON.stringify(r)); }""", tampered)
        pg.click("button[data-check='q1']")
        pg.wait_for_selector("text=It does not match this phone's receipt. Please tell leadership.")
        self.assertNotIn("It matches", pg.inner_text("#app"))
        # The watch hears it; a new vote, checked, names the picks it found.
        pg.evaluate("window.__store.unmute('polls/q1/votes')")
        pg.wait_for_selector("text=Your recorded vote was changed from another device.")
        for i in (1, 3, 5):
            pg.click(f'button[data-pick="o{i}"]')
        pg.click("#submit-picks")
        pg.wait_for_selector("button[data-check='q1']")
        pg.click("button[data-check='q1']")
        pg.wait_for_selector("text=It matches this phone's receipt.")
        self.assertIn("Recorded under your name: Dr A, Dr C, Dr E. It matches", pg.inner_text("#app"))

    def test_check_my_vote_after_close_points_to_the_receipt(self):
        """Checked just as the chair closes, before this phone heard of it: the
        ballot read is refused (closed ballots are Admin only), which is normal,
        so the phone points to the receipt code instead of "tell leadership"."""
        pg = self.page
        pg.clock.install()
        h.open_voter(pg, self.base)
        seed_open(pg, ballots=[])
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        h.seed(pg, "polls/p1", {**h.get(pg, "polls/p1"), "status": "closed", "closedAt": h.ts(NOW)})   # the board still says open
        pg.click("button[data-check='p1']")
        pg.wait_for_selector("text=Voting on this motion has closed. To check what was recorded, show your receipt code to ED leadership.")
        self.assertNotIn("Please tell leadership", pg.inner_text("#app"))
        pg.clock.run_for(5000)
        pg.wait_for_timeout(100)
        self.assertIn("Voting on this motion has closed.", pg.inner_text("#app"))

    def test_after_close_the_receipt_is_checked_by_admin(self):
        """Closed: the phone keeps the receipt code, offers no check (the ballots
        are Admin only) and never reads the ballot."""
        pg = self.voter()
        seed_open(pg, ballots=[])
        board(pg)
        h.pick_voter(pg, h.GROUP1[0])
        pg.click('button[data-c="favour"]')
        pg.wait_for_selector(".receipt-line")
        # the own-ballot watch's first snapshot (while open) arrives just after the
        # receipt is drawn: let it land before counting, or a busy machine counts it
        pg.wait_for_function("() => window.__store.listenerPaths().some((p) => p.includes('/votes/'))")
        pg.wait_for_timeout(200)
        pg.evaluate("window.__store.resetCounts()")    # voting read its own ballot while open
        p = h.get(pg, "polls/p1")
        h.seed(pg, "polls/p1", {**p, "status": "closed", "closedAt": h.ts(NOW), "result": {"v": 1, "kind": "motion", "outcome": "noq",
            "weight": {"favour": 1, "against": 0, "abstain": 0}, "count": {"favour": 1, "against": 0, "abstain": 0}, "totalVotes": 1,
            "quorumCount": 1, "quorumNeeded": 24, "eligible": 48, "rule": p["rule"], "savedAt": h.ts(NOW)}})
        board(pg)
        pg.click('[data-vtab="results"]')
        pg.wait_for_selector(".receipt-box")
        self.assertIn("show this code to ED leadership", pg.inner_text(".receipt-box"))
        self.assertIsNone(pg.query_selector("button[data-check]"))
        self.assertEqual(pg.evaluate("window.__store.readPaths('polls/p1/votes').length"), 0)


class TestLeadershipAttendance(Base):
    def console(self, seed):
        pg = self.page
        h.load_admin(pg, self.base)
        seed(pg)
        h.unlock_admin(pg)
        pg.wait_for_selector("#console:not(.hide)")
        pg.wait_for_timeout(300)
        return pg

    def test_attendance_card_add_and_remove(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            h.seed(pg, "meetings/m1/attendance/pat-example", {"name": "Pat Example", "slug": "pat-example", "mode": "room", "sessionId": "d", "at": h.ts(NOW)})
            h.seed(pg, "meetings/m1/attendance/sam-sample", {"name": "Sam Sample", "slug": "sam-sample", "mode": "remote", "sessionId": "e", "at": h.ts(NOW)})
        pg = self.console(seed)
        self.assertIn("Checked in: 2 (in the room 1, remote 1)", pg.inner_text("#attendance-card"))
        pg.click("#att-add")
        pg.fill("#att-name", "Lee Testname")
        pg.fill("#att-note", "Present, did not use a phone")
        pg.click("#att-form button[type=submit]")
        pg.wait_for_function("() => window.__store.get('meetings/m1/attendance/lee-testname')")
        a = h.get(pg, "meetings/m1/attendance/lee-testname")
        self.assertEqual((a["by"], a["note"], a["mode"]), ("leadership", "Present, did not use a phone", "room"))   # stored value stays "leadership"
        pg.wait_for_selector("#attendance-card :text('Lee Testname')")
        self.assertIn("in the room, added in the Admin console: Present, did not use a phone", pg.inner_text("#attendance-card"))
        pg.evaluate("window.confirm = () => true")
        pg.click('#attendance-card [data-att-remove="sam-sample"]')
        pg.wait_for_function("() => window.__store.get('meetings/m1/attendance/sam-sample') === null")
        acts = [v["text"] for k, v in h.store(pg).items() if k.startswith("log/") and v["action"] == "attendance"]
        self.assertEqual(sorted(acts), ["Added to attendance: Lee Testname (in the room)", "Removed from attendance: Sam Sample"])

    def test_checked_in_but_not_voted_is_named_before_close(self):
        """F375 (voting-23, G55): quorum counts ballots (Abstain included),
        never check-ins. With 30 eligible people checked in and 13 ballots,
        the count is unchanged ("No quorum") and the console says so plainly
        and asks the room to vote or tap Abstain before Close."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            h.seed_ballots(pg, "p1", h.GROUP1[:10], choice="favour")
            h.seed_ballots(pg, "p1", h.GROUP1[10:13], choice="against")
            seed_open(pg, ballots=[], meetingId="m1")
            for n in h.GROUP1[:30]:
                h.seed(pg, f"meetings/m1/attendance/{h.slugify(n)}", {"name": n, "slug": h.slugify(n), "mode": "room", "sessionId": "s-" + h.slugify(n), "at": h.ts(NOW)})
            # a write-in has no points: never counted as checked in for quorum
            h.seed(pg, "meetings/m1/attendance/zed-locum", {"name": "Zed Locum", "slug": "zed-locum", "mode": "room", "sessionId": "s-z", "at": h.ts(NOW)})
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-body :text('checked in but only')")
        body = pg.inner_text("#results-body")
        self.assertIn("30 checked in but only 13 voted. Ask everyone present to vote or tap Abstain before you close.", body)
        self.assertIn("Only ballots count toward quorum, Abstain included. Anyone present who does not tap is not counted.",
                      pg.text_content("#results-body .quorum .info-pop"))
        self.assertEqual(h.outcomes(body), ["No quorum: cannot pass"])     # the count is unchanged

    def test_no_check_in_hint_when_too_few_checked_in(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:5], meetingId="m1")
            for n in h.GROUP1[:10]:
                h.seed(pg, f"meetings/m1/attendance/{h.slugify(n)}", {"name": n, "slug": h.slugify(n), "mode": "room", "sessionId": "s-" + h.slugify(n), "at": h.ts(NOW)})
        pg = self.console(seed)
        h.tab(pg, "results")
        pg.wait_for_selector("#results-body .quorum")
        pg.wait_for_timeout(300)
        body = pg.inner_text("#results-body")
        self.assertIn("Only ballots count toward quorum", pg.text_content("#results-body .quorum .info-pop"))
        self.assertNotIn("checked in but only", body)

    def test_remote_shows_in_voters_tab(self):
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=h.GROUP1[:2], meetingId="m1")
            h.seed(pg, f"meetings/m1/attendance/{h.slugify(h.GROUP1[1])}", {"name": h.GROUP1[1], "slug": h.slugify(h.GROUP1[1]), "mode": "remote", "sessionId": "d", "at": h.ts(NOW)})
        pg = self.console(seed)
        h.tab(pg, "results")   # Who voted is on the Results tab
        pg.wait_for_selector("#voters-table .ed-pill:has-text('Remote')")
        rows = pg.inner_text("#voters-table")
        self.assertEqual(rows.count("Remote"), 1)
        # No Receipt column: the code is the vote's hover text.
        self.assertNotIn("Receipt", pg.inner_text("#voters-table thead"))
        self.assertTrue(pg.get_attribute("#voters-table td.choice", "title").startswith("Receipt code: "))

    def test_console_flags_two_check_ins_from_one_phone(self):
        """F157: two names checked in from one phone (and a vote under a third
        from it) are marked "same phone as" on the Attendance card and in the
        meeting's Excel file."""
        def seed(pg):
            seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
            seed_open(pg, ballots=[], meetingId="m1")
            h.seed(pg, "meetings/m1/attendance/pat-example", {"name": "Pat Example", "slug": "pat-example", "mode": "room", "sessionId": "phone-1", "at": h.ts(NOW)})
            h.seed(pg, "meetings/m1/attendance/sam-sample", {"name": "Sam Sample", "slug": "sam-sample", "mode": "room", "sessionId": "phone-1", "at": h.ts(NOW)})
            h.seed(pg, "meetings/m1/attendance/lee-alone", {"name": "Lee Alone", "slug": "lee-alone", "mode": "remote", "sessionId": "phone-2", "at": h.ts(NOW)})
            h.seed(pg, "polls/p1/votes/kim-third", {"name": "Kim Third", "slug": "kim-third", "choice": "favour", "group": "1", "weight": 1,
                                                  "flagged": False, "submissionCount": 1, "sessionIds": ["phone-2"]})
        pg = self.console(seed)
        h.tab(pg, "meeting")
        pg.wait_for_selector("#attendance-card :text('same phone as Sam Sample')")
        card = pg.inner_text("#attendance-card")
        self.assertIn("same phone as Pat Example (check-in)", card)
        self.assertIn("same phone as Kim Third (motion 1)", card)
        h.tab(pg, "results")
        with pg.expect_download() as dl:
            pg.click("#meeting-export")
        zf = zipfile.ZipFile(io.BytesIO(dl.value.path().read_bytes()))
        # voting-23 (F106): the Ballots sheet carries the full receipt code
        ballots = h.sheet_rows(zf, 3)
        kim = next(r for r in ballots[1:] if r[2] == "Kim Third")
        want = pg.evaluate("async (v) => (await import('./js/count.js?v=' + window.__V)).ballotReceiptFull('p1', v)", h.get(pg, "polls/p1/votes/kim-third"))
        self.assertEqual(kim[ballots[0].index("Receipt")], want)
        self.assertRegex(want, r"^[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}$")
        rows = h.sheet_rows(zf, 4)   # Attendance
        col = rows[0].index("Same phone as")
        by_name = {r[0]: r for r in rows[1:]}
        self.assertEqual(by_name["Pat Example"][col], "Sam Sample (check-in)")
        self.assertEqual(by_name["Sam Sample"][col], "Pat Example (check-in)")
        self.assertEqual(by_name["Lee Alone"][col], "Kim Third (motion 1)")

    def test_check_in_setting_and_meeting_switch(self):
        pg = self.console(lambda pg: seed_meeting(pg))
        pg.click("#open-settings")
        self.assertTrue(pg.is_checked("#check-in"))
        # voting-23 (F206): the box says it is for meetings added later
        self.assertIn("New meetings", pg.inner_text("label:has(#check-in)"))
        pg.uncheck("#check-in")
        pg.once("dialog", lambda d: d.accept())      # Save lists the change and asks
        pg.click("#settings-save")
        pg.wait_for_function("() => (window.__store.get('config/settings') || {}).checkIn === false")
        h.tab(pg, "meeting")
        h.edit_meeting(pg)
        pg.uncheck("#meeting-checkin")
        pg.click("#meeting-form button[type=submit]")
        pg.wait_for_function("() => window.__store.get('meetings/m1').checkIn === false")


class TestProjectorCheckIns(Base):
    def test_screen_shows_check_in_counts_while_waiting(self):
        pg = self.page
        pg.add_init_script(h.auth_init(h.ED_EMAIL))
        h.open_screen(pg, self.base)
        seed_meeting(pg, status="open", startedAt=h.ts(NOW - 60000))
        for i, mode in enumerate(["room", "room", "remote"]):
            s = h.slugify(h.GROUP1[i])
            h.seed(pg, f"meetings/m1/attendance/{s}", {"name": h.GROUP1[i], "slug": s, "mode": mode, "sessionId": "d", "at": h.ts(NOW)})
        board(pg)
        pg.wait_for_selector("text=Checked in: 3 (in the room 2, remote 1)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
