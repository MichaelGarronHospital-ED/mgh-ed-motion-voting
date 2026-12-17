"""Sign-in guard, voting-23 (group G37 of the December review).

js/signin-guard.js and js/db.js voterSignIn, driven through the real password
screens against the stubbed Firebase. The older sign-in tests are in
test_motion_voting.py (TestSignIn); these cover what voting-23 changed:

- a refused password is remembered across a reload, as a short salted tag only;
- the saved-password rule stops the refused saved value, not every saved one;
- the Admin account (one account, no hand-over) waits longer;
- a device moves off accounts it found paused and remembers them past its wait;
- a lost answer moves the device to another account, and a second one in a row waits;
- new devices start on accounts spread over the forty;
- the password boxes say when Caps Lock is on.
"""
import unittest

import harness as h
from base import Base

ED_EMAIL = lambda k: "ed@mgh-ed-voting.invalid" if k == 0 else f"ed-{k}@mgh-ed-voting.invalid"


class TestSignInGuard(Base):

    # ---- helpers (the same moves as TestSignIn's) ----------------------------------
    def _sent(self):
        return self.page.evaluate("window.__signIns.length")

    def _ed_try(self, password):
        n = self._sent()
        self.page.fill("#edpw", password)
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        return self._sent() - n

    def _fills(self, box, password):
        # What a browser does with a saved password: sets the box and sends an
        # input event with no inputType (Playwright's fill() reads as typed).
        self.page.evaluate("""([sel, pw]) => { const i = document.querySelector(sel); i.value = pw;
            i.dispatchEvent(new Event('input', { bubbles: true })); }""", [box, password])

    def _ed_try_filled(self, password):
        n = self._sent()
        self._fills("#edpw", password)
        self.page.click("#edgo")
        self.page.wait_for_selector("#ederr:not(.hide)")
        return self._sent() - n

    def _admin_try(self, password, filled=False):
        self.page.wait_for_selector("#enter:not([disabled])")
        n = self._sent()
        if filled:
            self._fills("#pass", password)
        else:
            self.page.fill("#pass", password)
        self.page.click("#enter")
        self.page.wait_for_selector("#gate-err:not(.hide), #console:not(.hide)")
        self.page.wait_for_timeout(100)
        return self._sent() - n

    def _end_wait(self, acct="ed"):
        self.page.evaluate(f"""() => {{ const k = 'mv_signin_{acct}';
            const s = JSON.parse(localStorage.getItem(k)); s.until = 0; localStorage.setItem(k, JSON.stringify(s)); }}""")

    def _state(self, acct="ed"):
        return self.page.evaluate(f"JSON.parse(localStorage.getItem('mv_signin_{acct}') || 'null')")

    # ---- F113: a password refused twice is not sent again after a reload ------------
    def test_a_refused_password_survives_a_reload(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("nope"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("nope"), 1)      # once more, to another account
        self.page.reload()
        self.page.wait_for_selector("#edpw")
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("nope"), 0)      # the reload does not resend it
        text = self.page.inner_text("#ederr")
        self.assertTrue(text.startswith("Two ED accounts refused this password, so this phone won't send it again for 5 min."), text)
        self.assertIn("Check it with the chair, and check Caps Lock.", text)
        self.assertIn("Finish the change", text)
        self.assertNotIn("by hand", text)
        # Kept only as a short tag made with this device's own salt: never the password.
        stored = self.page.evaluate("JSON.stringify(localStorage)")
        self.assertNotIn("nope", stored)
        self.assertRegex(self.page.evaluate("localStorage.getItem('mv_signin_salt')") or "", r"^[0-9a-f]{32}$")
        tags = [r["h"] for r in self._state()["refused"]]
        self.assertEqual(len(tags), 1)
        self.assertRegex(tags[0], r"^[0-9a-f]{8}$")
        # After 5 minutes it may go again (it may have become the right password).
        self.page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('mv_signin_ed'));
            s.refused.forEach((r) => { r.t -= 5 * 60e3 + 1000; }); s.until = 0;
            localStorage.setItem('mv_signin_ed', JSON.stringify(s)); }""")
        self.page.reload()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("nope"), 1)

    def test_a_password_one_account_refused_still_goes_once_more_after_a_reload(self):
        # One refusal may be an odd account out (a password change that stopped part
        # way): the stored tag counts it once, so the next account still gets a try.
        self.page.add_init_script("""if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');
            localStorage.setItem('mv_ed_slot', '7'); } window.__authReject = true;""")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("maybe-right"), 1)
        self.page.reload()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("maybe-right"), 1)
        self.assertNotIn("ed-7@mgh-ed-voting.invalid", self.page.evaluate("window.__signIns")[1:])
        self.page.reload()
        self.page.wait_for_selector("#edpw")
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("maybe-right"), 0)   # two accounts said no

    # ---- F50 (G36): what the "two accounts refused it" stop says ---------------------
    def test_the_two_accounts_message_counts_down_and_a_filled_in_copy_says_type_it(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("new-one"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("new-one"), 1)
        # Three minutes later it says how long is left of the 5.
        self.page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('mv_signin_ed'));
            s.refused.forEach((r) => { r.t -= 3 * 60e3; }); s.until = 0;
            localStorage.setItem('mv_signin_ed', JSON.stringify(s)); }""")
        self.page.reload()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("new-one"), 0)
        self.assertIn("won't send it again for 2 min.", self.page.inner_text("#ederr"))
        # The phone fills in that same password by itself: then it does say to type it.
        self.page.reload()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try_filled("new-one"), 0)
        text = self.page.inner_text("#ederr")
        self.assertIn("Your phone filled in a saved password that was refused before.", text)
        self.assertIn("type the ED password by hand", text)

    def test_the_admin_console_holds_a_refused_password_across_a_reload(self):
        # One account: refused once, it is wrong ("Check it", no chair to ask).
        self.page.add_init_script("window.__authReject = true;")
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("not-it"), 1)
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("not-it"), 0)
        self.assertIn("just refused. Check it, and check Caps Lock.", self.page.inner_text("#gate-err"))
        self.assertNotIn("not-it", self.page.evaluate("JSON.stringify(localStorage)"))

    # ---- F397: the saved-password rule matches the refused value ----------------------
    def test_a_different_saved_password_still_goes_after_one_was_refused(self):
        # A browser with both passwords saved: the ED one was picked by mistake.
        self.page.add_init_script("window.__authReject = true;")
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("ed-saved", filled=True), 1)
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("ed-saved", filled=True), 0)   # the same saved value: held
        text = self.page.inner_text("#gate-err")
        self.assertIn("Your phone filled in a saved password that was refused before.", text)
        self.assertIn("type the Admin password by hand (pasting is fine)", text)
        self.assertNotIn("probably an old one", text)
        self.page.evaluate("window.__authReject = false")
        self._end_wait("leader")
        self.assertEqual(self._admin_try("admin-saved", filled=True), 1)   # the right saved one goes
        self.page.wait_for_selector("#console:not(.hide)")
        self.assertNotIn("saved", self.page.evaluate("JSON.stringify(localStorage)"))

    def test_on_the_voting_page_a_different_saved_password_still_goes(self):
        self.page.add_init_script("window.__authReject = true;")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("admin-saved"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try_filled("admin-saved"), 1)   # a second account
        self.page.reload()
        self.page.wait_for_selector("#edpw")
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try_filled("admin-saved"), 0)
        self.assertIn("refused before", self.page.inner_text("#ederr"))
        self.page.evaluate("window.__authReject = false")
        self._fills("#edpw", "ed-saved")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        s = self._state()
        self.assertNotIn("filled", s)
        self.assertNotIn("filledH", s)
        self.assertNotIn("refused", s)

    def test_a_filled_flag_from_an_older_page_still_blocks_every_saved_ed_password(self):
        # A number left by voting-22 or earlier (no list of tags): every filled-in ED
        # password stays held until a sign-in, as that page promised.
        self.page.add_init_script("""if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');
            localStorage.setItem('mv_signin_ed', JSON.stringify({filled: Date.now() - 60e3})); }""")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("any-saved-one"), 0)
        self.assertIn("refused before", self.page.inner_text("#ederr"))
        self.page.fill("#edpw", "typed-by-hand")   # typed still goes
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")

    def test_a_filled_flag_from_an_older_page_does_not_hold_the_admin_password(self):
        # On the Admin account that number may be the trap one wrong pick set (one
        # account: one refusal counted), so it is not honoured there.
        self.page.add_init_script("localStorage.setItem('mv_signin_leader', JSON.stringify({filled: Date.now() - 60e3}));")
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("right-saved", filled=True), 1)
        self.page.wait_for_selector("#console:not(.hide)")

    # ---- F321: the Admin account waits longer -------------------------------------------
    def test_admin_wrong_tries_wait_longer_than_ed_ones(self):
        self.page.add_init_script("window.__authReject = true;")
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("one"), 1)
        self.assertEqual(self._admin_try("two"), 1)
        self.assertRegex(self.page.inner_text("#enter"), r"^Wait (2\d|30) s$")
        self.assertIn("Incorrect password. Check it before trying again", self.page.inner_text("#gate-err"))
        # A reload does not skip it.
        h.load_admin(self.page, self.base)
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertTrue(self.page.is_disabled("#enter"))
        # The third: 2 minutes.
        self._end_wait("leader")
        self.assertEqual(self._admin_try("three"), 1)
        self.assertEqual(self.page.inner_text("#enter"), "Wait 2 min")
        # The ED password's waits are unchanged.
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("one"), 1)
        self.page.wait_for_selector("#edgo:not([disabled])")
        self.assertEqual(self._ed_try("two"), 1)
        self.assertRegex(self.page.inner_text("#edgo"), r"^Wait [1-5] s$")

    def test_an_admin_pause_waits_10_minutes_and_says_to_stop(self):
        self.page.add_init_script("window.__authErrorCode = 'auth/too-many-requests';")
        h.load_admin(self.page, self.base)
        self.assertEqual(self._admin_try("right-maybe"), 1)
        self.assertEqual(self.page.inner_text("#enter"), "Wait 10 min")
        text = self.page.inner_text("#gate-err")
        self.assertIn("too many wrong passwords", text)
        self.assertIn("This device waits 10 minutes.", text)
        self.assertIn("Ask anyone else trying the Admin password to stop too", text)
        self.assertIn("A console that is already signed in keeps working.", text)
        self.assertIn("(auth/too-many-requests)", text)
        h.load_admin(self.page, self.base)
        self.page.wait_for_selector("#gate-err:not(.hide)")
        self.assertTrue(self.page.is_disabled("#enter"))
        self.assertIn("Ask anyone else trying the Admin password to stop too", self.page.inner_text("#gate-err"))
        # The ED password's pause is still 5 minutes, in its own words.
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-maybe"), 3)
        self.assertEqual(self.page.inner_text("#edgo"), "Wait 5 min")
        self.assertNotIn("Admin", self.page.inner_text("#ederr"))

    def test_the_shared_error_texts_are_unchanged_for_older_pages(self):
        # A cached voting-22 guard calls signInErrorText(e, wrong) with two arguments.
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")
        texts = self.page.evaluate("""async () => {
            const d = await import('./js/db.js?v=' + window.__V);
            return ['auth/too-many-requests', 'auth/network-request-failed', 'auth/invalid-credential', 'auth/internal-error']
              .map((code) => d.signInErrorText({ code }, 'Wrong.')); }""")
        self.assertEqual(texts, [
            "Sign-in is paused after too many wrong passwords. Every extra try can make the pause longer, so this device waits 5 minutes. Then type the password once, by hand. At a meeting, tell the chair. (auth/too-many-requests)",
            "Couldn't reach the sign-in service. Check your signal or Wi-Fi. If it keeps happening, open the link in Safari or Chrome, and turn off content blockers and iCloud Private Relay. (auth/network-request-failed)",
            "Wrong.",
            "Couldn't sign in. Try again in a minute; if it still fails, send ED leadership a screenshot of this message. (auth/internal-error)",
        ])

    # ---- F51: paused accounts ---------------------------------------------------------------
    def test_after_every_account_tried_is_paused_the_device_moves_off_them(self):
        everyone = [ED_EMAIL(k) for k in range(40)]
        self.page.add_init_script(f"localStorage.setItem('mv_ed_slot', '2'); window.__paused = {everyone!r};")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try("right-one"), 3)
        tried = self.page.evaluate("window.__signIns")
        slot = int(self.page.evaluate("localStorage.getItem('mv_ed_slot')"))
        self.assertNotIn(ED_EMAIL(slot), tried)          # the next press starts elsewhere
        left = self.page.evaluate("""() => { const m = JSON.parse(localStorage.getItem('mv_ed_paused'));
            return Object.values(m).map((u) => u - Date.now()); }""")
        self.assertEqual(len(left), 3)
        for ms in left:
            self.assertGreater(ms, 5 * 60e3 + 30e3)        # remembered past the guard's 5-minute wait
            self.assertLessEqual(ms, 12 * 60e3)

    def test_a_paused_account_is_skipped_for_12_minutes(self):
        self.page.add_init_script("""localStorage.setItem('mv_ed_slot', '4');
            localStorage.setItem('mv_ed_paused', JSON.stringify({4: Date.now() + 11 * 60e3}));""")
        self.page.goto(f"{self.base}/index.html")
        self.page.fill("#edpw", "right-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        tried = self.page.evaluate("window.__signIns")
        self.assertEqual(len(tried), 1)
        self.assertNotEqual(tried[0], ED_EMAIL(4))

    def test_a_browser_that_refuses_storage_remembers_paused_accounts_while_open(self):
        self.page.add_init_script("""Object.defineProperty(window, 'localStorage', { configurable: true,
            get() { throw new DOMException('The operation is insecure.', 'SecurityError'); } });""")
        everyone = [ED_EMAIL(k) for k in range(40)]
        self.page.add_init_script(f"window.__paused = {everyone!r};")
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")
        # Five sign-ins from this page (the guard's wait aside): each tries three accounts.
        codes = self.page.evaluate("""async () => {
            const d = await import('./js/db.js?v=' + window.__V);
            const out = [];
            for (let i = 0; i < 5; i++) { try { await d.voterSignIn('right-one'); out.push('in'); } catch (e) { out.push(e.code); } }
            return out; }""")
        self.assertEqual(codes, ["auth/too-many-requests"] * 5)
        tried = self.page.evaluate("window.__signIns")
        self.assertEqual(len(tried), 15)
        self.assertEqual(len(set(tried)), 15, tried)    # never an account it already found paused

    # ---- F449: a lost answer -----------------------------------------------------------------
    def test_a_lost_answer_moves_the_device_to_another_account_and_waits_on_repeat(self):
        self.page.add_init_script("localStorage.setItem('mv_ed_slot', '5'); window.__authErrorCode = 'auth/network-request-failed';")
        self.page.goto(f"{self.base}/index.html")
        self.assertEqual(self._ed_try_filled("saved-one"), 1)
        self.assertIn("Couldn't reach the sign-in service", self.page.inner_text("#ederr"))
        self.assertNotEqual(self.page.evaluate("localStorage.getItem('mv_ed_slot')"), "5")
        self.assertFalse(self.page.is_disabled("#edgo"))   # the first: no wait
        self.assertEqual(self._ed_try_filled("saved-one"), 1)
        tried = self.page.evaluate("window.__signIns")
        self.assertNotEqual(tried[0], tried[1])
        self.assertRegex(self.page.inner_text("#edgo"), r"^Wait [1-5] s$")   # the second in a row waits
        # A lost answer never counts toward the saved-password rule: the right saved
        # password still goes once the signal is back.
        self.page.evaluate("window.__authErrorCode = null")
        self._end_wait()
        self.page.wait_for_selector("#edgo:not([disabled])")
        self._fills("#edpw", "saved-one")
        self.page.click("#edgo")
        self.page.wait_for_selector("#search, #app .tabs")
        self.assertNotIn("net", self._state())

    # ---- F349: new devices spread over the accounts ---------------------------------------
    def test_new_devices_spread_over_the_accounts(self):
        self.page.goto(f"{self.base}/index.html")
        self.page.wait_for_selector("#edpw")
        picks = self.page.evaluate("""async () => {
            const d = await import('./js/db.js?v=' + window.__V);
            const out = [];
            for (let i = 0; i < 30; i++) { localStorage.removeItem('mv_ed_slot'); out.push(d.edSlot()); }
            return out; }""")
        self.assertTrue(all(isinstance(k, int) and 0 <= k < 40 for k in picks), picks)
        self.assertGreaterEqual(len(set(picks)), 8, picks)
        self.assertLess(picks.count(0), 8, picks)

    # ---- F241: Caps Lock ------------------------------------------------------------------------
    def _caps(self, box, on):
        self.page.evaluate("""([sel, on]) => document.querySelector(sel).dispatchEvent(
            new KeyboardEvent('keydown', { key: 'a', modifierCapsLock: on, bubbles: true }))""", [box, on])

    def test_the_password_box_says_when_caps_lock_is_on(self):
        for url, box, hint in (("index.html", "#edpw", "#edpw-caps"), ("screen.html", "#edpw", "#edpw-caps"),
                               ("admin-9f4k2x7q.html", "#pass", "#pass-caps")):
            with self.subTest(page=url):
                self.page.goto(f"{self.base}/{url}")
                self.page.wait_for_selector(box)
                self.page.wait_for_function("() => !document.querySelector('#gate-fields') || !document.querySelector('#gate-fields').disabled")
                self.assertTrue(self.page.is_hidden(hint))
                self._caps(box, True)
                self.page.wait_for_selector(f"{hint}:visible")
                self.assertEqual(self.page.inner_text(hint), "Caps Lock is on.")
                self._caps(box, False)
                self.page.wait_for_selector(hint, state="hidden")


if __name__ == "__main__":
    unittest.main()
