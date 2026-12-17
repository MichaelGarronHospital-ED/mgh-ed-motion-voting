"""The console while votes come in (voting-22, G63).

Every ballot used to rebuild the console's buttons, tables and pickers. A
mouse click pressed on the old button and released on the new one did
nothing (Close voting, End meeting); a name table re-sorted between aiming and
clicking put the click on another person's row (Remove a vote, a category
button); the pickers lost focus; the warnings line was read out again and
again. Now a redraw waits while a click is being pressed, the two name tables
wait while the mouse is aiming in them, every one-tap change names its
person, and a redraw that changes nothing is skipped.

Made-up names only (never a name from js/roster.js): the ballots here are
seeded straight into the stub, and the Physicians tests use harness lists.
"""
import time
import unittest

import harness as h
from base import Base
from test_saved_results import seed_open, NOW

TODAY = time.strftime("%Y-%m-%d")

# A first ballot every `ms` ms (with the motion's voteCount going up, as a
# phone's vote does), or a change of an existing one.
BURST = """([pid, ms, first, start, prefix]) => {
  window.__n = start; clearInterval(window.__burstT);
  window.__burstT = setInterval(() => {
    const st = window.__store;
    const p = st.get('polls/' + pid);
    if (!p || p.status !== 'open') return;
    const i = window.__n++;
    const slug = prefix + '-' + i;
    if (first) {
      st.set('polls/' + pid + '/votes/' + slug, { name: 'Voter ' + prefix + ' ' + i, slug, choice: 'favour', group: '1', weight: 1,
        flagged: false, submissionCount: 1, sessionIds: ['d-' + slug] });
      st.set('polls/' + pid, Object.assign({}, p, { voteCount: (p.voteCount || 0) + 1 }));
    } else {
      const k = 'polls/' + pid + '/votes/' + prefix + '-' + (i % 10);
      const b = st.get(k) || {};
      st.set(k, Object.assign({}, b, { choice: b.choice === 'favour' ? 'against' : 'favour', submissionCount: (b.submissionCount || 1) + 1 }));
    }
  }, ms);
}"""
STOP = "() => clearInterval(window.__burstT)"

# Counts every change under an element from now on.
OBSERVE = """(sel) => {
  window.__mut = window.__mut || {};
  window.__mut[sel] = 0;
  new MutationObserver((list) => { window.__mut[sel] += list.length; })
    .observe(document.querySelector(sel), { childList: true, subtree: true, attributes: true, characterData: true });
}"""


def ballot(name, choice="favour", **extra):
    d = {"name": name, "slug": h.slugify(name), "choice": choice, "group": "1", "weight": 1,
         "flagged": False, "submissionCount": 1, "sessionIds": ["d-" + h.slugify(name)]}
    d.update(extra)
    return d


def seed_meeting(pg, mid="m1", status="open", date=None, title="ED department meeting"):
    h.seed(pg, f"meetings/{mid}", {"title": title, "date": date or TODAY, "status": status, "chair": "", "notes": "",
                                   "checkIn": True, "archived": False, "deleted": False,
                                   "createdAt": h.ts(NOW - 99999), "startedAt": h.ts(NOW - 60000)})


def centre(pg, sel):
    pg.evaluate("s => document.querySelector(s).scrollIntoView({ block: 'center' })", sel)
    b = pg.evaluate("s => { const r = document.querySelector(s).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }", sel)
    return b["x"], b["y"]


class WhoVotedRemove(Base):
    def test_remove_vote_hits_the_row_aimed_at_and_names_it(self):
        """F445: aiming at one X while a ballot from a name sorting above arrives
        removes the ballot aimed at, and the question names it and its vote."""
        pg = self.admin()
        names = ["Pat Lindqvist", "Robin Marlowe", "Sam Okonkwo-Test", "Terry Vandermeer", "Uma Westbrook"]
        for n in names:
            h.seed(pg, f"polls/p1/votes/{h.slugify(n)}", ballot(n, "against" if n.startswith("Sam") else "favour"))
        seed_open(pg, ballots=[], voteCount=len(names))
        h.build_board(pg)
        h.tab(pg, "results")
        target = "Sam Okonkwo-Test"
        sel = f'#voters-table button[data-del="{h.slugify(target)}"]'
        pg.wait_for_selector(sel)
        x, y = centre(pg, sel)
        pg.mouse.move(x - 2, y)
        pg.mouse.move(x, y)
        said = []
        pg.on("dialog", lambda d: (said.append(d.message), d.accept()))
        # Someone whose name sorts first votes while the pointer is on the X.
        h.seed(pg, "polls/p1/votes/abe-aardvark-test", ballot("Abe Aardvark-Test"))
        p = h.get(pg, "polls/p1"); p["voteCount"] += 1; h.seed(pg, "polls/p1", p)
        pg.wait_for_timeout(80)
        pg.mouse.down(); pg.mouse.up()
        pg.wait_for_function("() => Object.keys(window.__store.dump()).filter((k) => k.startsWith('polls/p1/votes/')).length < 6")
        self.assertEqual(len(said), 1, said)
        self.assertIn(target, said[0])
        self.assertIn("(Against)", said[0])
        self.assertIsNone(h.get(pg, f"polls/p1/votes/{h.slugify(target)}"), "the ballot aimed at is removed")
        for n in names + ["Abe Aardvark-Test"]:
            if n != target:
                self.assertIsNotNone(h.get(pg, f"polls/p1/votes/{h.slugify(n)}"), n + " keeps their vote")
        # Once the pointer stops, the table catches up (the new ballot shows).
        pg.wait_for_function("() => document.querySelector('#voters-table').textContent.includes('Abe Aardvark-Test')", timeout=4000)


class PhysiciansTap(Base):
    def test_category_tap_hits_the_row_aimed_at_when_a_write_in_arrives(self):
        """F339: a write-in arriving while the pointer is on a category button
        does not move the row under it; the question (a motion is open,
        voting-23) and the toast name the person."""
        pg = self.admin()
        h.by_hand(pg)
        seed_open(pg, ballots=h.GROUP1[:3])
        h.build_board(pg)
        pg.wait_for_timeout(300)
        h.tab(pg, "roster")
        pg.wait_for_selector("#roster-table button[data-setgrp]")
        target = sorted(h.GROUP1)[3]
        slug = h.slugify(target)
        sel = f'#roster-table button[data-setgrp="2"][data-slug="{slug}"]'
        x, y = centre(pg, sel)
        pg.mouse.move(x - 3, y)
        pg.mouse.move(x, y)
        h.seed(pg, "polls/p1/votes/aaa-writein-test", {"name": "Aaa Writein-Test", "slug": "aaa-writein-test", "choice": "favour",
                                                      "group": "writein", "weight": 0, "isWriteIn": True, "flagged": False,
                                                      "submissionCount": 1})
        pg.wait_for_timeout(80)
        pg.mouse.down(); pg.mouse.up()
        self.assertIn(f"Change {target} from Full vote to Half vote?", h.asked(pg)[1])
        h.answer(pg, "Change")
        pg.wait_for_function("() => (window.__store.get('config/roster') || {}).groups")
        self.assertEqual(h.get(pg, "config/roster")["groups"], {slug: "2"})
        pg.wait_for_function("t => document.getElementById('toast').textContent.includes(t)", arg=target)
        self.assertIn(f"{target}: Half vote.", pg.inner_text("#toast"))
        # The button pressed shows the new category at once.
        self.assertEqual(pg.get_attribute(sel, "aria-pressed"), "true")
        # Once the pointer leaves the tab, the write-in row shows.
        pg.mouse.move(5, 5)
        pg.wait_for_function("() => document.querySelector('#roster-table').textContent.includes('Aaa Writein-Test')", timeout=3000)


class ClicksLand(Base):
    def press(self, pg, sel, hold=100):
        x, y = centre(pg, sel)
        pg.mouse.move(x, y)
        pg.mouse.down(); pg.wait_for_timeout(hold); pg.mouse.up()
        pg.wait_for_timeout(250)

    def close_trial(self, where, t):
        pg = self.browser.new_page()
        h.wire(pg, self.errors)
        h.open_admin(pg, self.base)
        pg.evaluate("window.confirm = () => true")   # Close below quorum asks first (voting-23)
        seed_open(pg, ballots=[])
        h.build_board(pg)
        if where == "motions":
            h.tab(pg, "motions"); sel = '#motion-list button[data-act="close"]'
        else:
            h.tab(pg, "results"); sel = "#r-close"
        pg.wait_for_selector(sel + ":not([disabled])")
        pg.evaluate(BURST, ["p1", 60, True, 0, f"t{t}"])
        pg.wait_for_timeout(150 + (t * 37) % 120)      # a different phase each time
        self.press(pg, sel)
        started = pg.evaluate("() => !document.getElementById('sheet').classList.contains('hide') || window.__store.get('polls/p1').status === 'closed'")
        pg.evaluate(STOP)
        pg.close()
        return started

    def test_close_click_lands_while_first_votes_arrive(self):
        """F422: a mouse click on Close voting (Motions and Results) is never lost
        to a redraw while the room's first votes arrive."""
        for where in ("motions", "results"):
            got = [self.close_trial(where, t) for t in range(6)]
            self.assertEqual(got, [True] * 6, where)

    def test_end_meeting_click_lands_while_votes_arrive(self):
        """F422: End meeting too."""
        for t in range(6):
            pg = self.browser.new_page()
            h.wire(pg, self.errors)
            h.open_admin(pg, self.base)
            pg.evaluate("window.confirm = () => true")   # End meeting asks first (voting-23)
            seed_meeting(pg)
            seed_open(pg, ballots=[], meetingId="m1", number="1")
            h.build_board(pg)
            h.tab(pg, "meeting")
            pg.wait_for_selector("#meeting-end:not([disabled])")
            pg.evaluate(BURST, ["p1", 60, True, 0, f"e{t}"])
            pg.wait_for_timeout(150 + (t * 37) % 120)
            self.press(pg, "#meeting-end")
            started = pg.evaluate("() => !document.getElementById('sheet').classList.contains('hide') || window.__store.get('polls/p1').status === 'closed'")
            pg.evaluate(STOP)
            pg.close()
            self.assertTrue(started, f"trial {t}")

    def test_results_and_meeting_pickers_keep_focus_during_votes(self):
        """F422: the Results motion picker and the Meeting picker stay put (and keep
        the focus) while ballots arrive."""
        pg = self.admin()
        seed_meeting(pg)
        seed_meeting(pg, "m2", status="planned", title="Next meeting")
        seed_open(pg, ballots=[], meetingId="m1", number="1")
        h.build_board(pg)
        for tab, sel in (("results", "#results-selector select"), ("meeting", "#meeting-pick")):
            h.tab(pg, tab)
            pg.wait_for_selector(sel)
            pg.focus(sel)
            pg.evaluate("s => { window.__picker = document.querySelector(s); }", sel)
            pg.evaluate(BURST, ["p1", 500, True, 0, tab])
            pg.wait_for_timeout(1600)
            pg.evaluate(STOP)
            self.assertTrue(pg.evaluate("() => window.__picker.isConnected && document.activeElement === window.__picker"), tab)
            pg.evaluate("() => document.activeElement.blur()")
        # Once it loses focus, the Results picker catches up.
        h.tab(pg, "results")
        self.assertIn("Open", pg.inner_text("#results-selector"))


class NothingChanged(Base):
    def test_later_votes_do_not_redraw_the_agenda_or_the_meeting(self):
        """F112: after the first vote, more votes change nothing on the Motions
        and Meeting tabs, so they are not rebuilt."""
        pg = self.admin()
        seed_meeting(pg)
        seed_open(pg, ballots=["First Voter-Test"], meetingId="m1", number="1")
        h.build_board(pg)
        h.tab(pg, "motions")
        pg.wait_for_selector('#motion-list button[data-act="close"]')
        pg.wait_for_timeout(200)
        pg.evaluate(OBSERVE, "#motion-list")
        pg.evaluate(OBSERVE, "#meeting-card")
        pg.evaluate(BURST, ["p1", 30, True, 0, "m"])
        pg.wait_for_function("() => window.__store.get('polls/p1').voteCount >= 21")
        pg.evaluate(STOP)
        pg.wait_for_timeout(200)
        self.assertEqual(pg.evaluate("() => window.__mut['#motion-list']"), 0)
        self.assertEqual(pg.evaluate("() => window.__mut['#meeting-card']"), 0)
        # A real change still shows: the wording changes.
        p = h.get(pg, "polls/p1"); p["notes"] = "Seconded from the floor"; h.seed(pg, "polls/p1", p)
        pg.wait_for_function("() => window.__mut['#motion-list'] > 0")

    def test_collapsed_meetings_build_no_rows(self):
        """F112: a folded meeting's card shows its count and no rows."""
        pg = self.admin()
        seed_meeting(pg)
        seed_meeting(pg, "m0", status="closed", date="2026-01-05", title="January meeting")
        for i in range(3):
            h.seed(pg, f"polls/old{i}", {"text": f"Old motion {i}", "order": i, "status": "draft", "voteCount": 0, "archived": False,
                                         "deleted": False, "meetingId": "m0", "threshold": "majority", "createdAt": h.ts(NOW - 90000)})
        h.tab(pg, "motions")
        pg.wait_for_selector("#m-m0-header")
        self.assertEqual(pg.get_attribute("#m-m0-header", "aria-expanded"), "false")
        self.assertIn("3", pg.inner_text("#m-m0-header"))
        self.assertNotIn("Old motion", pg.inner_text("#motion-list"))
        pg.click("#m-m0-header")
        pg.wait_for_selector("text=Old motion 2")


class Banners(Base):
    def test_banners_are_not_rewritten_when_nothing_changes(self):
        """F313: the warnings line (a live region) is not rewritten by ballots, so a
        screen reader does not read it again; a pressed Fix it stays off."""
        pg = self.admin()
        seed_open(pg, ballots=["First Voter-Test"])
        h.build_board(pg)
        pg.route("**/version.txt", lambda r: r.fulfill(status=200, body="voting-99\n"))
        pg.evaluate("window.dispatchEvent(new Event('focus'))")
        pg.wait_for_selector("text=A newer version is available.")
        pg.wait_for_timeout(200)
        pg.evaluate(OBSERVE, "#banners")
        pg.evaluate(BURST, ["p1", 40, True, 0, "b"])
        pg.wait_for_function("() => window.__store.get('polls/p1').voteCount >= 21")
        pg.evaluate(STOP)
        for i in range(10):     # changes of a vote already cast
            pg.evaluate(BURST.replace("setInterval", "setTimeout"), ["p1", 0, False, i, "b"])
        pg.wait_for_timeout(200)
        self.assertEqual(pg.evaluate("() => window.__mut['#banners']"), 0)

    def test_a_pressed_fix_it_stays_off_while_votes_arrive(self):
        pg = self.admin()
        seed_open(pg, ballots=["First Voter-Test"])
        h.build_board(pg)
        pg.wait_for_timeout(300)
        # The voters' screen out of date (another laptop a step behind).
        live = h.get(pg, "config/live"); live["open"] = None; h.seed(pg, "config/live", live)
        pg.wait_for_timeout(200)
        pg.evaluate("""async () => { const st = await import('./js/admin-state.js?v=' + window.__V);
          st.R.setBanner('board', "The voters' screen is out of date. <button type='button' class='ed-btn ed-btn-tinted btn-sm' data-fix='board'>Fix it</button>"); }""")
        # The last fix was over 30 s ago (else it says "Just fixed"), and this one
        # waits on its first read from the server.
        pg.evaluate("() => { const real = Date.now; Date.now = () => real() + 60000; window.__store.stall('config/live'); }")
        pg.click("[data-fix]")
        pg.evaluate("() => { window.__fix = document.querySelector('[data-fix]'); }")
        pg.evaluate(BURST, ["p1", 60, True, 0, "f"])
        pg.wait_for_timeout(700)
        pg.evaluate(STOP)
        self.assertTrue(pg.evaluate("() => window.__fix.isConnected && window.__fix.disabled"))
        pg.evaluate("() => window.__store.release('config/live')")
        pg.wait_for_timeout(300)


if __name__ == "__main__":
    unittest.main()
