"""Versioned files (since voting step 9). Every relative import in js/, and
each page's script and stylesheet tags, carry ?v=<the version in js/version.js>,
the same as version.txt. Set them all with: python3 tests/set_version.py voting-N

GitHub Pages ignores ?v=, so for up to 10 minutes after a deploy a browser can
still run files of the live release next to this one's. The checks here make
that safe (voting-21): the record of what the live release imports is fresh,
the version number only goes up, the live pages work with this release's
scripts, and every page asks for one Firebase version.
"""
import json
import re
import subprocess
import unittest

import harness as h
import set_version

ROOT = h.REPO
PAGES = ("index.html", "screen.html", "admin-9f4k2x7q.html")
LIVE = "origin/main"


def version():
    return re.search(r'export const VERSION = "([^"]+)";', (ROOT / "js/version.js").read_text()).group(1)


def num(v):
    m = re.fullmatch(r"voting-(\d+)", v or "")
    return int(m.group(1)) if m else None


def live(path):
    """A file as the live release (origin/main) has it."""
    try:
        return subprocess.run(["git", "-C", str(ROOT), "show", f"{LIVE}:{path}"],
                              capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError as e:
        raise AssertionError(f"cannot read {LIVE}:{path} (run: git fetch origin main): {e.stderr.strip()}")


def live_has(path):
    """Whether the live release has this file at all (a file new in this release has no live copy)."""
    return subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{LIVE}:{path}"],
                          capture_output=True).returncode == 0


def snapshot():
    return json.loads((h.HERE / "previous-imports.json").read_text())


def sdk_versions(texts):
    """Every Firebase version named in a gstatic URL in these texts."""
    return [v for t in texts for v in re.findall(r"gstatic\.com/firebasejs/([^/\"']+)/", t)]


class TestVersionFiles(unittest.TestCase):
    """File reads only, no browser (check-all.sh --quick runs these)."""

    def test_version_txt_and_version_js_agree(self):
        self.assertRegex(version(), r"^voting-\d+$")
        self.assertEqual((ROOT / "version.txt").read_text().strip(), version())

    def test_every_relative_import_carries_the_version(self):
        v = version()
        n = 0
        for f in sorted((ROOT / "js").glob("*.js")):
            src = f.read_text()
            specs = re.findall(r'''(?:from|import)\s*\(?\s*["'](\.[^"']+)["']''', src)
            for s in specs:
                n += 1
                self.assertEqual(s.split("?v=")[-1] if "?v=" in s else None, v, f"{f.name}: {s}")
        self.assertGreater(n, 40)

    def test_pages_load_their_script_and_stylesheets_with_the_version(self):
        v = version()
        for p in PAGES:
            html = (ROOT / p).read_text()
            refs = re.findall(r'(?:src|href)="((?:js|css)/[^"]+)"', html)
            self.assertTrue(any(r.startswith("js/") for r in refs), p)
            self.assertEqual(sorted(r.split("?")[0] for r in refs if r.startswith("css/")),
                             ["css/ed-ui.css", "css/styles.css"], p)
            for r in refs:
                self.assertEqual(r.split("?v=")[-1] if "?v=" in r else None, v, f"{p}: {r}")


    def test_snapshot_is_from_the_live_release(self):
        """previous-imports.json records the release that is live now. A skipped
        or early snapshot (from the release before) would let this release drop
        a name the live pages still import, and every other check would pass."""
        prev, here, site = snapshot(), version(), live("version.txt").strip()
        if here != site:     # a branch: the snapshot must be of what is live now
            self.assertEqual(prev["from"], site,
                             "run: python3 tests/set_version.py --snapshot (it fetches origin/main first)")
        self.assertIsNotNone(num(prev["from"]), prev["from"])
        self.assertLess(num(prev["from"]), num(here),
                        "the snapshot must be of an earlier release: run python3 tests/set_version.py voting-N")

    def test_version_is_higher_than_live(self):
        """Versions only go up. A rollback goes forward too (revert, then the
        next number), so open consoles and projectors are told to reload and
        the export check runs on it. A bare git revert of a release fails here."""
        here, site = version(), live("version.txt").strip()
        if here != site:
            self.assertGreater(num(here), num(site),
                               f"{here} is not higher than the live {site}: a rollback goes forward too")

    def test_version_is_higher_than_every_earlier_release(self):
        """No version in this branch's history is above this one. The check
        above compares with origin/main only; this one also catches a rollback
        made on main itself (git revert of an older release, taking the
        reverted side of each ?v= line): a site that is a mix of two releases,
        labelled with the older number, which open pages never reload for.
        Equal is fine (a branch not yet numbered). Reads git history; skips in
        a shallow clone (CI fetches the whole history)."""
        try:
            shallow = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--is-shallow-repository"],
                                     capture_output=True, text=True, check=True).stdout.strip() != "false"
        except (subprocess.CalledProcessError, OSError):
            shallow = True
        if shallow:
            self.skipTest("shallow clone: no history to compare with")
        here = num(version())
        log = subprocess.run(["git", "-C", str(ROOT), "log", "-p", "--format=", "HEAD", "--", "version.txt"],
                             capture_output=True, text=True, check=True).stdout
        earlier = [int(n) for n in re.findall(r"^[+-]voting-(\d+)\s*$", log, re.M)]
        self.assertGreaterEqual(len(earlier), 2)
        self.assertGreaterEqual(here, max(earlier),
                                f"voting-{here} is lower than voting-{max(earlier)}, already in this branch's history: "
                                f"a rollback goes forward too (python3 tests/set_version.py voting-{max(earlier) + 1})")

    def test_snapshot_follows_export_star(self):
        """A name the live release passes on with export * (db.js passes on
        count.js) is recorded under the file that defines it, so moving it out
        of that file is caught too."""
        if version() == live("version.txt").strip():
            self.skipTest("this is the live release itself (main after a merge): nothing to compare")
        prev = snapshot()["imports"]
        n = 0
        for f in sorted((ROOT / "js").glob("*.js")):
            if not live_has(f"js/{f.name}"):
                continue   # new in this release (voting-23: boot.js): no browser has a live copy of it
            for target in re.findall(r'export\s*\*\s*from\s*["\']\./([a-z0-9-]+\.js)', live(f"js/{f.name}")):
                n += 1
                missing = sorted(set(set_version.exports_of(live(f"js/{target}"))) - set(prev.get(target, [])))
                self.assertEqual(missing, [], f"{f.name} passes on {target}; run: python3 tests/set_version.py --snapshot")
        self.assertGreaterEqual(n, 1)   # db.js passes on count.js

    def test_the_live_pages_scripts_still_exist(self):
        """Each live page (cached in a browser) loads one js/ file by name; it must still be there."""
        pages = snapshot().get("pages")
        self.assertEqual(sorted(pages or {}), sorted(PAGES), "run: python3 tests/set_version.py --snapshot")
        for page, js in pages.items():
            self.assertTrue((ROOT / js).is_file(), f"the live {page} loads {js}, which this release removes")

    def test_one_firebase_sdk_version(self):
        """Every Firebase import names one version, and it exists as x.y.z (CI
        also asks gstatic for each one). The tests stub Firebase whatever the
        version, so a typo would otherwise pass everything and stop every page."""
        texts = [f.read_text() for f in sorted((ROOT / "js").glob("*.js"))] + [(h.HERE / "base.py").read_text()]
        texts += [(ROOT / p).read_text() for p in PAGES]   # the pages' modulepreload links (voting-23)
        found = sdk_versions(texts)
        self.assertGreaterEqual(len(found), 4)   # db.js three times, base.py once
        self.assertEqual(len(set(found)), 1, f"more than one Firebase version: {sorted(set(found))}")
        self.assertRegex(found[0], r"^\d+\.\d+\.\d+$")
        self.assertEqual(sdk_versions(["gstatic.com/firebasejs/1.2.3/a.js gstatic.com/firebasejs/1.2.4/b.js"]),
                         ["1.2.3", "1.2.4"])   # the check itself sees a mix

    def test_each_page_says_its_version(self):
        """<meta name="mv-version">: the page's code compares it with its own
        version and says when a cached page is running another release's code."""
        v = version()
        for p in PAGES:
            m = re.findall(r'<meta name="mv-version" content="([^"]*)"\s*/?>', (ROOT / p).read_text())
            self.assertEqual(m, [v], p)

    def test_set_version_refuses_a_number_not_higher_than_live(self):
        with self.assertRaises(SystemExit):
            set_version.check_higher("voting-20", "voting-20")
        with self.assertRaises(SystemExit):
            set_version.check_higher("voting-19", "voting-20")
        with self.assertRaises(SystemExit):
            set_version.check_higher("voting-9", "voting-20")
        set_version.check_higher("voting-21", "voting-20")
        set_version.check_higher("voting-100", "voting-20")

    def test_set_version_writes_the_page_meta(self):
        old = '<head>\n  <meta charset="UTF-8" />\n  <title>x</title>\n</head>'
        once = set_version.with_meta(old, "voting-21")
        self.assertIn('<meta charset="UTF-8" />\n  <meta name="mv-version" content="voting-21" />', once)
        twice = set_version.with_meta(once, "voting-22")
        self.assertEqual(twice.count("mv-version"), 1)
        self.assertIn('content="voting-22"', twice)

    def test_exports_of_reads_every_kind_of_export(self):
        src = ('export function a() {}\nexport async function b() {}\nexport const c = 1;\nexport let d;\n'
               'export class E {}\nexport { f, g as h };\nexport * from "./x.js";\nconst f = 1, g = 2;')
        self.assertEqual(sorted(set_version.exports_of(src)), ["E", "a", "b", "c", "d", "f", "h"])


class TestVersions(unittest.TestCase):
    """In the browser: what a page really loads and imports."""

    def test_every_name_the_live_release_imports_is_still_exported(self):
        """A browser may run a cached module of the live release next to this
        release's files for up to 10 minutes; every name it imports must exist."""
        import json
        from playwright.sync_api import sync_playwright
        prev = json.loads((h.HERE / "previous-imports.json").read_text())
        self.assertNotEqual(prev["from"], version(), "run: python3 tests/set_version.py --snapshot")
        with h.serve() as base, sync_playwright() as p:
            b = p.chromium.launch(**h.LAUNCH)
            pg = b.new_page()
            errs = []
            h.wire(pg, errs)
            pg.goto(f"{base}/screen.html")
            for mod, names in prev["imports"].items():
                have = pg.evaluate("async (m) => Object.keys(await import('./js/' + m + '?v=' + window.__V))", mod)
                self.assertEqual(sorted(set(names) - set(have)), [], f"{mod} no longer exports these")
            b.close()

    def test_live_pages_work_with_this_release_js(self):
        """For up to 10 minutes after a deploy a browser may hold the live
        release's page (HTML) and fetch this release's scripts (Pages ignores
        ?v=). The live pages must still work: the console opens a draft, the
        voter page reaches the name picker, the projector draws. Each says it
        is a mix (util.js sayIfMixedPage) when the page's version differs."""
        from playwright.sync_api import sync_playwright
        if h.BASE_URL:
            self.skipTest("checks this folder's scripts, not a deployed site")
        with h.serve() as base, sync_playwright() as p:
            b = p.chromium.launch(**h.LAUNCH)

            def with_live_page(name, signed_in=None):
                pg = b.new_page()
                errs = []
                h.wire(pg, errs)
                if signed_in:
                    pg.add_init_script(h.auth_init(signed_in))
                html = live(name)
                pg.route(f"**/{name}", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
                pg.on("dialog", lambda d: d.accept())
                return pg, errs

            mixed = any(f'<meta name="mv-version" content="{version()}"' not in live(n) for n in PAGES)
            pg, errs = with_live_page("admin-9f4k2x7q.html")
            h.load_admin(pg, base)
            pg.evaluate("""() => window.__store.set('polls/d1', { text: 'Approve the schedule', order: 0, status: 'draft',
                voteCount: 0, archived: false, deleted: false, threshold: 'majority' })""")
            h.unlock_admin(pg)
            pg.wait_for_selector("#console:not(.hide)")
            h.tab(pg, "motions")
            self.assertTrue(pg.is_visible("#tab-motions"))
            pg.click('#motion-list button[data-act="open"][data-id="d1"]')
            pg.wait_for_function("() => window.__store.get('polls/d1').status === 'open'")
            self.assertEqual(pg.is_visible(".mix-note"), mixed)
            self.assertEqual(errs, [], "the live console page with this release's scripts")
            pg.close()

            pg, errs = with_live_page("index.html")
            h.open_voter(pg, base)
            pg.wait_for_selector("#search")
            self.assertEqual(pg.is_visible(".mix-note"), mixed)
            self.assertEqual(errs, [], "the live voter page with this release's scripts")
            pg.close()

            pg, errs = with_live_page("screen.html", h.ED_EMAIL)
            h.open_screen(pg, base)
            pg.wait_for_selector(".screen-head")
            self.assertEqual(pg.is_visible(".mix-note"), mixed)
            self.assertEqual(errs, [], "the live projector page with this release's scripts")
            pg.close()
            b.close()

    def test_the_tests_refuse_another_firebase_version(self):
        """The stubs answer only the pinned version (tests/base.py, the same as
        js/db.js), so a page asking for another one fails here too."""
        from playwright.sync_api import sync_playwright
        with h.serve() as base, sync_playwright() as p:
            b = p.chromium.launch(**h.LAUNCH)
            pg = b.new_page()
            errs = []
            h.wire(pg, errs)
            pg.goto(f"{base}/screen.html")
            pg.wait_for_function("() => window.__store !== undefined")
            self.assertEqual(errs, [])
            ok = pg.evaluate("() => import('https://www.gstatic.com/firebasejs/9.9.9/firebase-app.js').then(() => true, () => false)")
            self.assertFalse(ok)
            self.assertTrue(any("9.9.9" in e for e in errs), errs)
            b.close()

    def test_a_new_page_loads_with_nothing_unversioned(self):
        """Load each page and check every file of the site it fetched was versioned."""
        from playwright.sync_api import sync_playwright
        v = version()
        with h.serve() as base, sync_playwright() as p:
            b = p.chromium.launch(**h.LAUNCH)
            for page in PAGES:
                pg = b.new_page()
                errs, urls = [], []
                h.wire(pg, errs)
                pg.add_init_script(h.auth_init(h.LEADER_EMAIL))
                pg.on("request", lambda r: urls.append(r.url))
                pg.goto(f"{base}/{page}")
                pg.wait_for_timeout(800)
                own = [u for u in urls if u.startswith(base) and re.search(r"\.(js|css)(\?|$)", u)]
                self.assertTrue(own, page)
                for u in own:
                    self.assertTrue(u.endswith("?v=" + v), f"{page}: {u}")
                self.assertEqual(errs, [], page)
                pg.close()
            b.close()


if __name__ == "__main__":
    unittest.main()
