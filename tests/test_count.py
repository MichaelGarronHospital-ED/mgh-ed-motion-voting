"""The counting rules in js/count.js, called directly (no Firebase).

A saved result never changes, so a quiet change to how ballots are counted
would be frozen into every motion closed afterwards. Each test here pins one
rule that no other test reaches: a name counts once, points add in exact
hundredths, abstentions add no points for or against, the tie wording under
"tie does not pass", and the order and numbering of the agenda.
Names are made up.
"""
import unittest

from base import Base


class TestCountingRules(Base):
    def setUp(self):
        super().setUp()
        self.admin()

    def unit(self, body):
        return self.page.evaluate("async () => { const c = await import('./js/count.js?v=' + window.__V); %s }" % body)

    def test_a_name_counts_once_and_its_own_ballot_wins(self):
        # The duplicate comes first in the list, so both the "seen" check and
        # the "ballot under its own name first" order are needed.
        t = self.unit("""
            return c.tallyVotes([
              { id: 'dup-ash-test', slug: 'ash-test', choice: 'against' },
              { id: 'ash-test', slug: 'ash-test', choice: 'favour' },
              { id: 'bo-test', slug: 'bo-test', choice: 'against' }], () => 1);""")
        self.assertEqual(t["weight"], {"favour": 1, "against": 1, "abstain": 0})
        self.assertEqual(t["count"], {"favour": 1, "against": 1, "abstain": 0})
        self.assertEqual((t["totalVotes"], t["quorumCount"]), (2, 2))

    def test_odd_point_values_round_to_the_hundredth(self):
        r = self.unit("""
            const rule = { ...c.LEGACY_RULE, weights: { '1': 0.29, '2': 0.57, courtesy: 0 } };
            const votes = ['a', 'b', 'c'].map((s) => ({ id: s, slug: s, choice: 'favour' }));
            const t = c.tallyMotion(votes, () => '1', rule);
            return [c.units(0.29), c.units(0.57), t.units.favour, t.weight.favour];""")
        self.assertEqual(r, [29, 57, 87, 0.87])

    def test_abstentions_add_no_points_for_or_against(self):
        # 14 in favour, 10 against, 6 abstaining: passes. Abstain points put
        # with "against" would make it 14 to 16 and "Did not pass".
        r = self.unit("""
            const votes = [];
            [['favour', 14], ['against', 10], ['abstain', 6]].forEach(([ch, n]) => {
              for (let i = 0; i < n; i++) votes.push({ id: ch + i, slug: ch + i, choice: ch });
            });
            const t = c.tallyMotion(votes, () => '1', c.LEGACY_RULE);
            const need = c.quorumNeededFor(48, c.LEGACY_RULE.quorumPercent);
            return { weight: t.weight, count: t.count, quorum: t.quorumCount, need,
                     outcome: c.decide(t, c.LEGACY_RULE, need) };""")
        self.assertEqual(r["weight"], {"favour": 14, "against": 10, "abstain": 6})
        self.assertEqual(r["count"], {"favour": 14, "against": 10, "abstain": 6})
        self.assertEqual((r["quorum"], r["need"]), (30, 24))
        self.assertEqual(r["outcome"], "pass")

    def test_tie_under_tie_fails_says_does_not_pass(self):
        words = self.unit("""
            const w = (tieRule, audience) => c.outcomeWords({ outcome: 'tie', rule: { ...c.LEGACY_RULE, tieRule } }, audience);
            return [w('fails', 'voter'), w('fails', 'console'), w('tie', 'voter'), w('tie', 'console')];""")
        self.assertEqual(words, ["Tie: does not pass", "Tie: does not pass", "Tie", "Tie"])

    def test_motions_sort_by_agenda_order_then_closing_time(self):
        # One meeting date. a is first on the agenda though it closed last;
        # b and c share a place, so the one that closed first comes first even
        # though c was added earlier.
        ids = self.unit("""
            const m = { m1: { date: '2026-12-01' } };
            const polls = [
              { id: 'c', meetingId: 'm1', order: 1, closedAt: 200, createdAt: 0 },
              { id: 'b', meetingId: 'm1', order: 1, closedAt: 100, createdAt: 2 },
              { id: 'a', meetingId: 'm1', order: 0, closedAt: 300, createdAt: 1 }];
            return c.sortMotions(polls, m).map((p) => p.id);""")
        self.assertEqual(ids, ["a", "b", "c"])

    def test_trashed_motion_takes_no_agenda_number(self):
        nums = self.unit("""
            return c.agendaNumbers([
              { id: 'a', order: 0 }, { id: 'b', order: 1, deleted: true }, { id: 'c', order: 2 }]);""")
        self.assertEqual(nums, {"a": "1", "c": "2"})

    def test_drafts_to_move_take_the_whole_group_or_nothing(self):
        """Which motions of a group leave a meeting left open from an earlier
        day (voting-21): the whole group when nothing in it was opened, top
        first; none when any motion in it (an amendment, or one in the Trash)
        was opened or voted: it stays with that day's records."""
        got = self.unit("""
            const P = (id, status, amends, extra) => ({ id, status, ...(amends ? { amends } : {}), ...(extra || {}) });
            const polls = [
              P('m', 'draft'), P('ma', 'closed', 'm'), P('mb', 'draft', 'm'),
              P('d', 'draft'), P('da', 'draft', 'd'), P('da1', 'draft', 'da'),
              P('t', 'draft'), P('ta', 'closed', 't', { deleted: true }),
              P('o', 'draft'), P('oa', 'open', 'o')];
            return ['m', 'd', 't', 'o'].map((t) => c.draftsToMove(polls, t));""")
        self.assertEqual(got, [[], ["d", "da", "da1"], [], []])

    def test_group_opened(self):
        got = self.unit("""
            const P = (id, status, amends, extra) => ({ id, status, ...(amends ? { amends } : {}), ...(extra || {}) });
            const polls = [P('a', 'draft'), P('a1', 'draft', 'a'), P('b', 'draft'), P('b1', 'draft', 'b'),
              P('b11', 'closed', 'b1', { deleted: true }), P('c', 'open'), P('d', 'draft', null, { number: '4' })];
            return ['a', 'b', 'c', 'd', 'b1'].map((id) => c.groupOpened(polls, id));""")
        # A draft that keeps a number (opened by mistake, back to a draft) is not opened.
        self.assertEqual(got, [False, True, True, False, True])

    def test_agenda_end_counts_an_amendment_that_came_on_alone(self):
        """Fix round 4: an amendment whose motion is in another meeting is a
        main motion of its new meeting, so the next main motion goes after it."""
        got = self.unit("""
            const polls = [
              { id: 'mm', order: 0, meetingId: 'y', status: 'closed' },
              { id: 'a1', order: 0, meetingId: 't', amends: 'mm', status: 'closed' },
              { id: 'a2', order: 1, meetingId: 't', amends: 'mm', status: 'closed' },
              { id: 'k1', order: 4, meetingId: 't', amends: 'a1', status: 'draft' },
              { id: 'old', order: 7, meetingId: 'u', status: 'draft' },
              { id: 'z', order: 3, status: 'draft' }];
            return { main: c.agendaEnd(polls, 't', null), kids: c.agendaEnd(polls, 't', 'a1'),
                     away: c.agendaEnd(polls, 't', 'mm'), empty: c.agendaEnd(polls, 'none', null),
                     noMeeting: c.agendaEnd(polls, null, null) };""")
        self.assertEqual(got, {"main": 1, "kids": 4, "away": 1, "empty": -1, "noMeeting": 3})

    # ---- kept numbers (voting-21) ------------------------------------------
    SCEN = """
        let t = 0;
        const P = (id, order, extra = {}) => ({ id, order, status: 'draft', meetingId: 'm', createdAt: ++t, ...extra });
        const V = (id, order, number, extra = {}) => P(id, order, { status: 'closed', number, ...extra });
        const N = (polls) => c.agendaNumbers(polls);
    """

    def test_kept_numbers_scenarios(self):
        """Once a motion opens, its saved number is its number for good; every
        saved number in the meeting (Trash and Archived too) is reserved;
        drafts take the next free number in agenda order. Each case is a way
        the chair changes the agenda after a vote."""
        got = self.unit(self.SCEN + """
            return {
              trashBeforeVoted: N([P('A', 0, { deleted: true }), V('B', 1, '2'), P('C', 2)]),
              restoredBeforeVoted: N([P('A', 0), V('B', 1, '2'), V('C', 2, '3')]),
              votedTrashedNewOne: N([V('a', 0, '1'), V('b', 1, '2'), V('c', 2, '3', { deleted: true }), P('n', 3)]),
              votedTrashedRestored: N([V('a', 0, '1'), V('b', 1, '2'), V('c', 2, '3'), V('n', 3, '4')]),
              draftAboveVoted: N([P('x', -1), V('d1', 0, '1'), P('y', 1)]),
              amendmentVotedFirst: N([P('X', 0, { deleted: true }), P('M', 1), V('Ma', 0, '2a', { amends: 'M' }), P('Mb', 1, { amends: 'M' }), P('Y', 2)]),
              revoteCopy: N([V('a', 0, '1'), V('b', 1, '2'), P('rv', 1.5), V('c', 2, '3'), P('d', 3)]),
              legacyDuplicate: N([V('b', 1, '2'), V('c', 2, '2'), P('d', 3)]),
              openedNoNumber: N([V('a', 0, '1'), V('z', 5, undefined), P('d', 6)]),
              subAmendmentVoted: N([P('X', 0, { deleted: true }), P('M', 1), P('Ma', 0, { amends: 'M' }), V('Ma1', 0, '2a.1', { amends: 'Ma' })]),
              orphanAmendment: N([V('a', 0, '1'), P('M', 1, { deleted: true }), V('Ma', 0, '2a', { amends: 'M' }), P('d', 2)]),
              byMistakeInTrash: N([V('a', 0, '1'), P('o', 1, { number: '2', deleted: true }), P('d3', 2)]),
              archivedDraft: N([P('A', 0), P('T', 1, { archived: true }), P('C', 2)]),
              archivedVoted: N([P('A', 0), V('T', 1, '2', { archived: true }), P('C', 2)]),
              archivedParentOfVoted: N([P('A', 0), P('T', 1, { archived: true }), V('Ta', 0, '2a', { amends: 'T', archived: true }), P('C', 2)]),
            };""")
        self.assertEqual(got["trashBeforeVoted"], {"B": "2", "C": "3"})
        self.assertEqual(got["restoredBeforeVoted"], {"A": "1", "B": "2", "C": "3"})
        self.assertEqual(got["votedTrashedNewOne"], {"a": "1", "b": "2", "n": "4"})      # 3 stays reserved
        self.assertEqual(got["votedTrashedRestored"], {"a": "1", "b": "2", "c": "3", "n": "4"})
        self.assertEqual(got["draftAboveVoted"], {"x": "2", "d1": "1", "y": "3"})       # out of sequence: 2, 1, 3
        self.assertEqual(got["amendmentVotedFirst"], {"M": "2", "Ma": "2a", "Mb": "2b", "Y": "3"})
        self.assertEqual(got["revoteCopy"], {"a": "1", "b": "2", "rv": "4", "c": "3", "d": "5"})
        self.assertEqual(got["legacyDuplicate"], {"b": "2", "c": "3", "d": "4"})        # the second walks on
        self.assertEqual(got["openedNoNumber"], {"a": "1", "z": "2", "d": "3"})
        self.assertEqual(got["subAmendmentVoted"], {"M": "2", "Ma": "2a", "Ma1": "2a.1"})
        self.assertEqual(got["orphanAmendment"], {"a": "1", "Ma": "2a", "d": "3"})
        self.assertEqual(got["byMistakeInTrash"], {"a": "1", "d3": "3"})                # 2 is not handed on
        self.assertEqual(got["archivedDraft"], {"A": "1", "C": "2"})                    # no number
        self.assertEqual(got["archivedVoted"], {"A": "1", "T": "2", "C": "3"})
        self.assertEqual(got["archivedParentOfVoted"], {"A": "1", "T": "2", "Ta": "2a", "C": "3"})

    def test_opening_a_draft_changes_no_other_number(self):
        """Opening each draft in turn, saving the number it shows (as
        db.js openPoll does), changes no other motion's number."""
        got = self.unit(self.SCEN + """
            const polls = [P('a', 0), P('a1', 0, { amends: 'a' }), P('a2', 1, { amends: 'a' }), P('a21', 0, { amends: 'a2' }),
              V('b', 1, '2'), P('x', 0.5), P('c', 2, { deleted: true, number: '4' }), P('d', 3), P('e', 4, { archived: true }), P('f', 5)];
            const bad = [];
            ['f', 'a21', 'x', 'a1', 'd', 'a', 'a2'].forEach((id) => {
              const before = N(polls);
              const p = polls.find((q) => q.id === id);
              p.status = 'closed'; p.number = before[id];
              const after = N(polls);
              Object.keys(before).forEach((k) => { if (after[k] !== before[k]) bad.push([id, k, before[k], after[k]]); });
            });
            return { bad, end: N(polls) };""")
        self.assertEqual(got["bad"], [])
        self.assertEqual(len(set(got["end"].values())), len(got["end"]))

    def test_numbers_to_save(self):
        """The console's catch-up saves the number shown for an opened motion
        with none, and for the second holder of a number saved twice; nothing
        for drafts, the Trash, or motions in no meeting."""
        got = self.unit(self.SCEN + """
            return c.numbersToSave([V('a', 0, '1'), V('z', 1, undefined), V('b', 2, '3'), V('c', 3, '3'),
              P('d', 4), V('t', 5, undefined, { deleted: true }), { id: 'e', status: 'closed', order: 0 },
              { id: 'o', status: 'open', order: 7, meetingId: 'm2' }]);""")
        self.assertEqual(got, [{"id": "z", "number": "2", "was": None}, {"id": "c", "number": "4", "was": "3"},
                               {"id": "o", "number": "1", "was": None}])

    def test_no_number_is_shown_twice_and_no_saved_number_moves(self):
        """A seeded random chair (about 300 agendas of 40 steps): add, amend,
        Up/Down (stepping over archived rows, as db.js movePoll), Trash,
        Restore, Archive, Unarchive, Open (saving the number shown, as
        db.js openPoll), Close and re-vote. No number is ever shown twice in
        the meeting, no saved number ever moves (one in the Trash keeps it),
        and opening a draft saves the number it showed and moves no other."""
        self.assertEqual(self.random_chair(2, 12345), [])

    def test_deeper_amendments_are_never_dropped(self):
        """The same chair on older data (voting-23, G67): amendments three
        levels down. No motion outside the Trash is ever left off the agenda,
        and the same rules hold: no number twice, no saved number moves."""
        self.assertEqual(self.random_chair(3, 777), [])

    def random_chair(self, max_depth, first_seed):
        return self.unit("""
            const MAXD = %d;
            let seed = %d;
            const rnd = (n) => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed %% n; };
            const fails = [];
            for (let run = 0; run < 300 && fails.length < 5; run++) {
              const polls = []; let nid = 0, t = 0;
              const byId = (id) => polls.find((p) => p.id === id);
              const depth = (p) => (p.amends && byId(p.amends) ? 1 + depth(byId(p.amends)) : 0);
              const add = (amends) => {
                const order = amends ? polls.filter((p) => p.amends === amends).reduce((m, p) => Math.max(m, p.order), -1) + 1 : c.agendaEnd(polls, 'm', null) + 1;
                polls.push({ id: 'p' + (nid++), meetingId: 'm', status: 'draft', order, createdAt: ++t, ...(amends ? { amends } : {}) });
              };
              const nums = () => c.agendaNumbers(polls);
              const pick = (l) => l[rnd(l.length)];
              for (let i = 0; i < 4; i++) add();
              for (let step = 0; step < 40; step++) {
                const live = polls.filter((p) => !p.deleted);
                const before = nums();
                const a = rnd(11);
                let opened = null;
                if (a === 0) add();
                else if (a === 1 && live.length) { const p = pick(live.filter((x) => !x.archived)); if (!p) continue; if (depth(p) < MAXD && p.status !== 'closed') add(p.id); }
                else if (a === 2 && live.length) {            // Up/Down, as db.js movePoll
                  const p = pick(live.filter((x) => !x.archived)); if (!p) continue;
                  const rows = c.agendaOrder(polls.map((x) => (x.archived ? { ...x, archived: false } : x))); const me = rows.find((r) => r.poll.id === p.id); if (!me) continue;
                  const lvl = rows.filter((r) => r.parent === me.parent).map((r) => byId(r.poll.id)); const i = lvl.indexOf(p);
                  const st = rnd(2) ? 1 : -1; let j = i + st; while (j >= 0 && j < lvl.length && lvl[j].archived) j += st;
                  if (j >= 0 && j < lvl.length) { const s = lvl.slice(); [s[i], s[j]] = [s[j], s[i]]; s.forEach((x, k) => { x.order = k; }); }
                }
                else if (a === 3 && live.length) { const p = pick(live); if (!(p.status === 'open' && p.voteCount)) { p.deleted = true; if (p.status === 'open') p.status = 'draft'; } }
                else if (a === 4) { const l = polls.filter((x) => x.deleted); if (l.length) pick(l).deleted = false; }
                else if (a === 5 && live.length) { const p = pick(live); if (p.status !== 'open') c.groupIds(live, p.id).forEach((k) => { byId(k).archived = true; }); }
                else if (a === 6) { const l = polls.filter((x) => x.archived && !x.deleted && !(x.amends && (byId(x.amends) || {}).archived)); if (l.length) pick(l).archived = false; }
                else if (a === 7 || a === 8) {                // Open, as db.js openPoll
                  const p = pick(live.filter((x) => x.status === 'draft')); if (!p) continue;
                  polls.filter((x) => x.status === 'open').forEach((x) => { x.status = 'closed'; });
                  const n = c.agendaNumbers(polls.map((x) => (x.id === p.id ? { ...x, archived: false } : x)))[p.id];
                  const wasArch = !!p.archived; p.archived = false; p.status = 'open'; p.voteCount = rnd(2); if (n) p.number = n; opened = [p.id, n, wasArch];
                }
                else if (a === 9) { polls.filter((x) => x.status === 'open').forEach((x) => { x.status = 'closed'; }); }
                else if (a === 10) {                          // Re-vote, same meeting
                  const p = pick(polls.filter((x) => x.status === 'closed' && !x.deleted && !x.supersededBy)); if (!p) continue;
                  p.supersededBy = 'p' + nid;
                  polls.push({ id: 'p' + (nid++), meetingId: 'm', status: 'draft', order: (Number(p.order) || 0) + 0.5, createdAt: ++t, ...(p.amends ? { amends: p.amends } : {}) });
                }
                const after = nums();
                const shown = Object.values(after);
                if (new Set(shown).size !== shown.length) fails.push(['duplicate', run, step, shown]);
                polls.forEach((p) => { if (!p.deleted && !p.archived && !(p.id in after)) fails.push(['dropped', run, step, p.id]); });
                polls.forEach((p) => { if (p.number && p.id in after && after[p.id] !== p.number) fails.push(['moved', run, step, p.id, p.number, after[p.id]]); });
                if (opened && !opened[2]) {
                  if (before[opened[0]] !== undefined && before[opened[0]] !== opened[1] && !byId(opened[0]).archived) fails.push(['open-label', run, step, opened, before[opened[0]]]);
                  Object.keys(before).forEach((id) => { if (id !== opened[0] && id in after && after[id] !== before[id]) fails.push(['open-moved', run, step, id, before[id], after[id]]); });
                }
              }
            }
            return fails;""" % (max_depth, first_seed))

    def test_own_ballot_state(self):
        """What a phone says about its own ballot (voting-21): gone, changed
        elsewhere, also used by another phone, or as sent."""
        got = self.unit("""
            const r = { choice: 'favour' }, p = { choice: 'pick', picks: ['o1'] };
            const b = (x) => ({ choice: 'favour', sessionIds: ['me'], ...x });
            return [
              c.ownBallotState(null, null, 'me'),
              c.ownBallotState(r, null, 'me'),
              c.ownBallotState(r, b({ choice: 'against', sessionIds: ['me', 'other'] }), 'me'),
              c.ownBallotState(r, b({ sessionIds: ['me', 'other'] }), 'me'),
              c.ownBallotState(r, b({ sessionIds: ['other'] }), 'me'),
              c.ownBallotState(r, b(), 'me'),
              c.ownBallotState(p, { choice: 'pick', picks: ['o2'], sessionIds: ['me'] }, 'me'),
              c.ownBallotState(p, { choice: 'pick', picks: ['o1'], sessionIds: ['me'] }, 'me'),
              c.ownBallotState({ choice: 'abstain', picks: [] }, { choice: 'abstain', picks: [], sessionIds: ['me'] }, 'me'),
            ];""")
        self.assertEqual(got, ["ok", "missing", "changed", "shared", "shared", "ok", "changed", "ok", "ok"])

    def test_clean_roster_keeps_what_the_console_writes_and_drops_odd_values(self):
        """config/roster as it arrives (voting-23, G88): every value the console
        writes passes unchanged; a value of the wrong kind (written by hand) is
        left out, so one bad entry never breaks the list, a count or a close.
        The maps have no built-in keys ("constructor" is not in them)."""
        got = self.unit("""
            const good = {
              groups: { 'pat-example': '1', 'sam-sample': '2', 'lee-locum': 'courtesy' },
              added: { 'zed-newdoc': { name: 'Zed Newdoc' } },
              removed: { 'pat-example': true, 'sam-sample': false },
              writeins: { 'jo-visitor': { name: 'Jo Visitor', firstPollId: 'p1', status: 'new' },
                          'al-guest': { name: 'Al Guest', firstPollId: 'p2', status: 'dismissed' } },
            };
            const same = JSON.stringify(c.cleanRoster(good)) === JSON.stringify(good);
            const bad = c.cleanRoster({
              groups: { 'pat-example': '1', 'x-num': 2, 'x-obj': { a: 1 }, 'x-long': 'y'.repeat(21), 'x-null': null },
              added: { 'zz-new': { name: 5 }, 'zz-empty': { name: '  ' }, 'zz-none': {}, 'zz-str': 'Zed', 'zed-newdoc': { name: '  Zed Newdoc ' },
                       'zz-long': { name: 'Q'.repeat(250) } },
              removed: { 'pat-example': true, 'x-str': 'yes', 'x-one': 1 },
              writeins: { 'jo-visitor': { name: 'Jo Visitor', status: 'new' }, 'x-str': 'Jo', 'x-num-name': { name: 7, status: 'new' },
                          'x-no-name': { status: 'dismissed' } },
            });
            const empty = c.cleanRoster(null), arr = c.cleanRoster({ groups: ['1'], added: 'x' });
            return { same, bad: JSON.parse(JSON.stringify(bad)), longName: bad.added['zz-long'].name.length,
              protoless: [bad.groups, bad.added, bad.removed, bad.writeins].every((m) => Object.getPrototypeOf(m) === null),
              ctor: [bad.groups.constructor, bad.added.constructor, bad.removed.constructor, bad.writeins.constructor],
              empty: JSON.parse(JSON.stringify(empty)), arr: JSON.parse(JSON.stringify(arr)) };""")
        self.assertTrue(got["same"])
        self.assertEqual(got["bad"]["groups"], {"pat-example": "1"})
        self.assertEqual(sorted(got["bad"]["added"]), ["zed-newdoc", "zz-long"])
        self.assertEqual(got["bad"]["added"]["zed-newdoc"], {"name": "Zed Newdoc"})
        self.assertEqual(got["longName"], 200)
        self.assertEqual(got["bad"]["removed"], {"pat-example": True})
        self.assertEqual(got["bad"]["writeins"], {
            "jo-visitor": {"name": "Jo Visitor", "status": "new"},
            "x-num-name": {"name": "7", "status": "new"},
            "x-no-name": {"name": "x-no-name", "status": "dismissed"}})
        self.assertTrue(got["protoless"])
        self.assertEqual(got["ctor"], [None, None, None, None])
        empty = {"groups": {}, "added": {}, "removed": {}, "writeins": {}}
        self.assertEqual(got["empty"], empty)
        self.assertEqual(got["arr"], empty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
