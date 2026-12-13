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

    def test_drafts_to_move_keep_a_voted_amendment_with_its_motion(self):
        """Which drafts of a group leave a meeting left open from an earlier
        day (voting-21): a draft goes with its parent, or alone under a voted
        one, but never while something below it was voted, and never away
        from a parent draft that stays."""
        got = self.unit("""
            const P = (id, status, amends) => ({ id, status, ...(amends ? { amends } : {}) });
            const polls = [
              P('m', 'draft'), P('ma', 'closed', 'm'), P('mb', 'draft', 'm'), P('mb1', 'draft', 'mb'),
              P('c', 'closed'), P('ca', 'draft', 'c'), P('ca1', 'closed', 'ca'), P('ca2', 'draft', 'ca'),
              P('cb', 'draft', 'c'), P('cb1', 'draft', 'cb'), P('cc', 'closed', 'c'), P('cc1', 'draft', 'cc'),
              P('d', 'draft'), P('da', 'draft', 'd')];
            return ['m', 'c', 'd'].map((t) => c.draftsToMove(polls, t).sort());""")
        self.assertEqual(got, [[], ["cb", "cb1", "cc1"], ["d", "da"]])

    def test_a_draft_before_a_voted_motion_stays_so_its_number_holds(self):
        """Voting-21, round 3: a draft placed before a voted motion on a
        meeting's agenda stays in that meeting. Taking it out would move the
        voted motion up a number in that day's records and earlier results."""
        got = self.unit("""
            const P = (id, status, order, amends) => ({ id, status, order, meetingId: 'old', ...(amends ? { amends } : {}) });
            const polls = [
              P('aa1', 'draft', 0), P('bb2', 'closed', 1),
              P('aa2a', 'draft', 0, 'bb2'), P('bb2b', 'closed', 1, 'bb2'), P('cc2c', 'draft', 2, 'bb2'),
              P('dd3', 'draft', 2), P('dd3a', 'draft', 0, 'dd3')];
            return {
              first: c.draftsToMove(polls, 'aa1'),
              under: c.draftsToMove(polls, 'bb2').sort(),
              last: c.draftsToMove(polls, 'dd3'),
              hit: c.renumbers(polls, ['aa1']).map((p) => p.id).sort(),
              hitAmend: c.renumbers(polls, ['aa2a']).map((p) => p.id),
              none: c.renumbers(polls, ['dd3', 'dd3a']),
              group: c.groupIds(polls, 'bb2'),
            };""")
        self.assertEqual(got["first"], [])                  # motion 2 was voted after it
        self.assertEqual(got["under"], ["cc2c"])            # 2a stays (2b was voted after it); 2c may go
        self.assertEqual(got["last"], ["dd3", "dd3a"])      # nothing voted after it
        self.assertEqual(got["hit"], ["bb2", "bb2b"])
        self.assertEqual(got["hitAmend"], ["bb2b"])
        self.assertEqual(got["none"], [])
        self.assertEqual(got["group"], ["bb2", "aa2a", "bb2b", "cc2c"])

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

    def test_a_revote_copy_never_renumbers_a_motion_voted_after_it(self):
        """Fix round 4: a re-vote copy goes right after the original, unless a
        motion voted after the original would change number; then last."""
        got = self.unit("""
            const P = (id, order, status, amends) => ({ id, order, status, meetingId: 'y', ...(amends ? { amends } : {}) });
            const voted = [P('a', 0, 'closed'), P('b', 1, 'closed')];
            const drafts = [P('a', 0, 'closed'), P('b', 1, 'draft')];
            const kids = [P('a', 0, 'closed'), P('a1', 0, 'closed', 'a'), P('a2', 1, 'closed', 'a'), P('b', 1, 'closed')];
            const copyOf = (p) => ({ meetingId: 'y', status: 'draft', ...(p.amends ? { amends: p.amends } : {}) });
            return [c.revoteOrder(voted, voted[0], copyOf(voted[0])), c.revoteOrder(drafts, drafts[0], copyOf(drafts[0])),
                    c.revoteOrder(kids, kids[1], copyOf(kids[1])), c.revoteOrder(voted, voted[1], copyOf(voted[1]))];""")
        self.assertEqual(got, [2, 0.5, 2, 1.5])

    def test_a_reorder_that_renumbers_a_voted_motion_is_found(self):
        """Voting-21, fix round 5: Up/Down never changes the number of a
        motion already voted (open or closed), nor of a voted amendment below
        a moved draft. reorderRenumbers names the voted motions that would."""
        got = self.unit("""
            const P = (id, status, order, amends) => ({ id, status, order, meetingId: 't', ...(amends ? { amends } : {}) });
            const polls = [P('c1', 'closed', 0), P('d2', 'draft', 1), P('d3', 'draft', 2), P('d3a', 'closed', 0, 'd3'),
              P('d4', 'draft', 3), P('o5', 'open', 4)];
            const ids = (list) => list.map((p) => p.id);
            return {
              pastVoted: ids(c.reorderRenumbers(polls, { d2: { order: 0 }, c1: { order: 1 } })),
              votedBelow: ids(c.reorderRenumbers(polls, { d2: { order: 2 }, d3: { order: 1 } })),
              open: ids(c.reorderRenumbers(polls, { d4: { order: 4 }, o5: { order: 3 } })),
              draftsOnly: ids(c.reorderRenumbers([P('x', 'draft', 0), P('y', 'draft', 1)], { x: { order: 1 }, y: { order: 0 } })),
              sameNumbers: ids(c.reorderRenumbers(polls, { c1: { order: -1 } })),
              nothing: ids(c.reorderRenumbers(polls, {})),
            };""")
        self.assertEqual(got, {"pastVoted": ["c1"], "votedBelow": ["d3a"], "open": ["o5"],
                               "draftsOnly": [], "sameNumbers": [], "nothing": []})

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
