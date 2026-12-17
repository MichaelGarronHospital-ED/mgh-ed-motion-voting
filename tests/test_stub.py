"""Checks of the Firestore stand-in itself (tests/stubs/firebase-firestore.js).

The browser tests are only as good as the stub, so the behaviours they lean on
are pinned here: server times appear only at commit, writes wait while
offline, refusals and reads can be forced, and counts are kept.
"""
import unittest

import harness as h
from base import Base, FIRESTORE


class TestStub(Base):
    def setUp(self):
        super().setUp()
        self.voter()

    def test_server_time_is_null_while_pending_and_real_after_commit(self):
        r = self.fs("""
            const db = fs.getFirestore();
            const ref = fs.doc(db, 'x', 'a');
            const seen = [];
            fs.onSnapshot(ref, { includeMetadataChanges: true }, (s) => seen.push([s.metadata.hasPendingWrites, s.exists() ? s.data().t : 'none']));
            await new Promise((r) => setTimeout(r, 10));
            await fs.setDoc(ref, { t: fs.serverTimestamp() });
            await new Promise((r) => setTimeout(r, 10));
            return seen;""")
        self.assertIn([True, None], r)
        self.assertFalse(r[-1][0])
        self.assertIsInstance(r[-1][1]["seconds"], int)

    def test_server_time_inside_an_array_is_refused(self):
        r = self.fs("""
            try { await fs.setDoc(fs.doc(fs.getFirestore(), 'x/b'), { list: [{ t: fs.serverTimestamp() }] }); return 'ok'; }
            catch (e) { return e.code; }""")
        self.assertEqual(r, "invalid-argument")

    def test_a_missing_value_is_refused_like_the_real_sdk(self):
        """Real Firestore (js/db.js uses a plain getFirestore, no
        ignoreUndefinedProperties) refuses a write holding undefined anywhere,
        at once (the call itself throws, before anything is sent), and a batch
        or transaction holding one such write changes nothing. The stub used to
        drop the key and store the rest, so a page bug that only fails live
        passed every test."""
        h.seed(self.page, "x/keep", {"a": 1})
        r = self.fs("""
            const db = fs.getFirestore();
            const ref = fs.doc(db, 'x/keep');
            const out = {};
            const tryIt = async (name, f) => {
              let sync = true, code = 'ok';
              try { const p = f(); sync = false; await p; } catch (e) { code = e.code + (sync ? ' (at once)' : ''); }
              out[name] = code;
            };
            await tryIt('top', () => fs.setDoc(ref, { a: undefined }));
            await tryIt('nested', () => fs.setDoc(ref, { m: { x: undefined } }));
            await tryIt('arrayOfMaps', () => fs.setDoc(ref, { entries: [{ id: 'p1', result: undefined }] }));
            await tryIt('array', () => fs.setDoc(ref, { list: [1, undefined] }));
            await tryIt('merge', () => fs.setDoc(ref, { m: { x: undefined } }, { merge: true }));
            await tryIt('update', () => fs.updateDoc(ref, { a: undefined }));
            await tryIt('updatePair', () => fs.updateDoc(ref, new fs.FieldPath('m', 'y'), { z: undefined }));
            await tryIt('addDoc', () => fs.addDoc(fs.collection(db, 'x'), { a: undefined }));
            await tryIt('batch', () => {
              const b = fs.writeBatch(db);
              b.set(fs.doc(db, 'x/other'), { ok: 1 });
              b.set(ref, { a: 2, bad: undefined });
              return b.commit();
            });
            await tryIt('tx', () => fs.runTransaction(db, async (t) => {
              await t.get(ref);
              t.set(fs.doc(db, 'x/other'), { ok: 1 });
              t.update(ref, { a: undefined });
            }));
            await new Promise((r) => setTimeout(r, 20));
            out.store = { keep: window.__store.get('x/keep'), other: window.__store.get('x/other'),
                          added: window.__store.dump() };
            out.store.added = Object.keys(out.store.added).filter((p) => p.startsWith('x/') && p !== 'x/keep');
            out.fine = await fs.setDoc(ref, { a: 3, n: null }).then(() => 'ok', (e) => e.code);
            return out;""")
        at_once = "invalid-argument (at once)"
        for k in ("top", "nested", "arrayOfMaps", "array", "merge", "update", "updatePair", "addDoc", "batch"):
            self.assertEqual(r[k], at_once, k)
        self.assertEqual(r["tx"], "invalid-argument")     # thrown inside the transaction: it rejects
        self.assertEqual(r["store"], {"keep": {"a": 1}, "other": None, "added": []})
        self.assertEqual(r["fine"], "ok")                 # null is a real value
        self.assertEqual(h.get(self.page, "x/keep"), {"a": 3, "n": None})

    def test_field_path_update_and_delete_field(self):
        h.seed(self.page, "config/live", {"results": {"a-b.c": {"pos": 0}, "z": {"pos": 1}}})
        self.fs("""
            const ref = fs.doc(fs.getFirestore(), 'config/live');
            await fs.updateDoc(ref, new fs.FieldPath('results', 'a-b.c', 'result'), { ok: 1 }, new fs.FieldPath('results', 'z'), fs.deleteField());""")
        self.assertEqual(h.get(self.page, "config/live"), {"results": {"a-b.c": {"pos": 0, "result": {"ok": 1}}}})

    def test_update_of_a_missing_document_is_not_found(self):
        r = self.fs("""
            try { await fs.updateDoc(fs.doc(fs.getFirestore(), 'config/nope'), { a: 1 }); return 'ok'; }
            catch (e) { return e.code; }""")
        self.assertEqual(r, "not-found")

    def test_offline_batch_waits_and_transaction_fails(self):
        self.page.evaluate("window.__store.offline(true)")
        r = self.fs("""
            const db = fs.getFirestore();
            const b = fs.writeBatch(db); b.set(fs.doc(db, 'x/c'), { a: 1 });
            let done = false; b.commit().then(() => { done = true; });
            await new Promise((r) => setTimeout(r, 30));
            let tx; try { await fs.runTransaction(db, async (t) => { await t.get(fs.doc(db, 'x/c')); }); tx = 'ok'; } catch (e) { tx = e.code; }
            let srv; try { await fs.getDocFromServer(fs.doc(db, 'x/c')); srv = 'ok'; } catch (e) { srv = e.code; }
            return { done, tx, srv, local: window.__store.local('x/c'), server: window.__store.get('x/c') };""")
        self.assertEqual(r, {"done": False, "tx": "unavailable", "srv": "unavailable", "local": {"a": 1}, "server": None})
        self.page.evaluate("window.__store.offline(false)")
        self.page.wait_for_function("() => window.__store.get('x/c') !== null")

    def test_fail_refuses_listeners_reads_and_writes(self):
        self.page.evaluate("window.__store.fail('log', 'permission-denied')")
        r = self.fs("""
            const db = fs.getFirestore();
            const out = {};
            try { await fs.getDocs(fs.collection(db, 'log')); out.read = 'ok'; } catch (e) { out.read = e.code; }
            const b = fs.writeBatch(db); b.set(fs.doc(db, 'polls/q'), { a: 1 }); b.set(fs.doc(db, 'log/1'), { a: 1 });
            try { await b.commit(); out.write = 'ok'; } catch (e) { out.write = e.code; }
            out.listen = await new Promise((res) => fs.onSnapshot(fs.collection(db, 'log'), () => res('ok'), (e) => res(e.code)));
            out.poll = window.__store.get('polls/q');
            return out;""")
        self.assertEqual(r, {"read": "permission-denied", "write": "permission-denied", "listen": "permission-denied", "poll": None})

    def test_queries_and_read_counts(self):
        for i in range(5):
            h.seed(self.page, f"polls/q{i}", {"status": "open" if i == 3 else "closed", "order": i})
        self.page.wait_for_timeout(100)   # let the page's own listeners settle first
        self.page.evaluate("window.__store.resetCounts()")
        r = self.fs("""
            const db = fs.getFirestore();
            const s = await fs.getDocs(fs.query(fs.collection(db, 'polls'), fs.where('status', '==', 'open')));
            const t = await fs.getDocs(fs.query(fs.collection(db, 'polls'), fs.orderBy('order', 'desc'), fs.limit(2)));
            return [s.docs.map((d) => d.id), t.docs.map((d) => d.id), window.__store.reads('polls/')];""")
        self.assertEqual(r, [["q3"], ["q4", "q3"], 3])

    def test_stall_holds_one_time_reads_too(self):
        h.seed(self.page, "polls/s1", {"status": "open"})     # ballots are readable as ED only while open
        h.seed(self.page, "polls/s1/votes/a", {"slug": "a"})
        self.page.evaluate("window.__store.stall('polls/s1/votes')")
        self.page.evaluate("""() => { window.__got = null; import('%s').then((fs) =>
            fs.getDocsFromServer(fs.collection(fs.getFirestore(), 'polls/s1/votes')).then((s) => { window.__got = s.size; })); }""" % FIRESTORE)
        self.page.wait_for_timeout(100)
        self.assertIsNone(self.page.evaluate("window.__got"))
        self.page.evaluate("window.__store.release('polls/s1/votes')")
        self.page.wait_for_function("() => window.__got === 1")

    def test_stale_cache_freezes_cache_reads_but_not_server_reads(self):
        """staleCache(prefix): getDocs under it returns what the cache held at that
        moment; getDocsFromServer, listeners and transactions read the server."""
        h.seed(self.page, "polls/s1", {"status": "open"})
        h.seed(self.page, "polls/s1/votes/a", {"slug": "a"})
        self.page.evaluate("window.__store.staleCache('polls/s1/votes')")
        h.seed(self.page, "polls/s1/votes/b", {"slug": "b"})
        r = self.fs("""
            const db = fs.getFirestore();
            const col = fs.collection(db, 'polls/s1/votes');
            const ids = (s) => s.docs.map((d) => d.id);
            const out = { cache: ids(await fs.getDocs(col)), server: ids(await fs.getDocsFromServer(col)) };
            out.listen = await new Promise((res) => { const off = fs.onSnapshot(col, (s) => { off(); res(ids(s)); }); });
            out.tx = await fs.runTransaction(db, async (t) => (await t.get(fs.doc(db, 'polls/s1/votes/b'))).exists());
            out.other = ids(await fs.getDocs(fs.collection(db, 'polls')));
            window.__store.staleCache(null);
            out.after = ids(await fs.getDocs(col));
            return out;""")
        self.assertEqual(r, {"cache": ["a"], "server": ["a", "b"], "listen": ["a", "b"], "tx": True,
                             "other": ["s1"], "after": ["a", "b"]})

    def test_wait_for_pending_writes_waits_for_the_writes_queued_then(self):
        """waitForPendingWrites (voting-23, G56): resolves once the writes
        waiting at the call have reached the server; offline it waits."""
        r = self.fs("""
            const db = fs.getFirestore();
            window.__store.offline(true);
            fs.setDoc(fs.doc(db, 'config/w1'), { a: 1 });
            let done = false;
            fs.waitForPendingWrites(db).then(() => { done = true; });
            await new Promise((res) => setTimeout(res, 50));
            const offline = done;
            window.__store.offline(false);
            await new Promise((res) => setTimeout(res, 50));
            const nothing = await Promise.race([fs.waitForPendingWrites(db).then(() => 'resolved'),
              new Promise((res) => setTimeout(() => res('waiting'), 50))]);
            return { offline, after: done, landed: window.__store.get('config/w1'), nothing };""")
        self.assertEqual(r, {"offline": False, "after": True, "landed": {"a": 1}, "nothing": "resolved"})

    def test_fail_tx_and_before_commit(self):
        """failTx: the next n transactions fail with that code, then they work.
        beforeCommit: another device's write lands inside every attempt, so a
        transaction that read that document is re-run until it gives up."""
        h.seed(self.page, "x/c", {"n": 0})
        r = self.fs("""
            const db = fs.getFirestore();
            const ref = fs.doc(db, 'x/c');
            const run = (read) => fs.runTransaction(db, async (t) => { if (read) await t.get(ref); t.update(ref, { n: fs.increment(1) }); })
              .then(() => 'ok', (e) => e.code);
            const out = {};
            window.__store.failTx('aborted', 2);
            out.failed = [await run(true), await run(true), await run(true)];
            window.__store.beforeCommit(() => { const d = window.__store.get('x/c'); window.__store.set('x/c', { n: d.n + 100 }); });
            out.reader = await run(true);
            out.blind = await run(false);
            window.__store.beforeCommit(null);
            out.n = window.__store.get('x/c').n;
            return out;""")
        # 1 (third run) + 5 x 100 (the reader's attempts, all stale) + 100 + 1 (the blind one)
        self.assertEqual(r, {"failed": ["aborted", "aborted", "ok"], "reader": "aborted", "blind": "ok", "n": 602})

    def test_lose_reply_and_apply_then_fail(self):
        """loseReply: a transaction lands, its answer is lost, and it runs again
        seeing what it wrote (as the SDK does after "unavailable").
        applyThenFail: a batch lands, but its promise fails with that code (the
        copy sent again after a lost answer was refused)."""
        h.seed(self.page, "x/d", {"n": 0})
        r = self.fs("""
            const db = fs.getFirestore();
            const ref = fs.doc(db, 'x/d');
            const out = { runs: [] };
            window.__store.loseReply();
            out.tx = await fs.runTransaction(db, async (t) => {
              const s = await t.get(ref);
              out.runs.push(s.data().n);
              if (s.data().n > 0) return 'already';
              t.update(ref, { n: 1 });
              return 'wrote';
            });
            window.__store.applyThenFail('permission-denied');
            const b = fs.writeBatch(db);
            b.update(ref, { n: 2 });
            out.batch = await b.commit().then(() => 'ok', (e) => e.code);
            const b2 = fs.writeBatch(db);
            b2.update(ref, { n: 3 });
            out.next = await b2.commit().then(() => 'ok', (e) => e.code);
            out.n = window.__store.get('x/d').n;
            return out;""")
        self.assertEqual(r, {"runs": [0, 1], "tx": "already", "batch": "permission-denied", "next": "ok", "n": 3})

    def test_closed_ballots_are_refused_to_ed_like_the_rules(self):
        """firestore.rules (voting-14): ED reads a motion's ballots only while it is
        open; the stub refuses the rest so no ED page can come to depend on them."""
        h.seed(self.page, "polls/s1", {"status": "closed"})
        h.seed(self.page, "polls/s1/votes/a", {"slug": "a"})
        read = """async () => { const fs = await import('%s');
            try { await fs.getDocs(fs.collection(fs.getFirestore(), 'polls/s1/votes')); return 'ok'; }
            catch (e) { return e.code; } }""" % FIRESTORE
        self.page.evaluate("window.__auth.force({ uid: '%s', isAnonymous: false, email: '%s' })" % (h.ED_UID, h.ED_EMAIL))
        self.assertEqual(self.page.evaluate(read), "permission-denied")
        self.page.evaluate("window.__auth.force({ uid: '%s', isAnonymous: false, email: '%s' })" % (h.LEADER_UID, h.LEADER_EMAIL))
        self.assertEqual(self.page.evaluate(read), "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
