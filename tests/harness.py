"""Test harness for the Motion Voting tool.

Serves the repo over localhost and swaps the Firebase CDN modules for the
in-memory stubs in `stubs/`, so the real app code in `js/` runs unmodified
against a fake Firestore. No Firebase project, no credentials, no network.

Why localhost rather than file://: ES modules and the stubbed CDN imports need
a real http origin; 127.0.0.1 is one.
"""
import contextlib
import functools
import html
import http.server
import math
import os
import pathlib
import re
import socketserver
import threading
import time
import unicodedata

# The ED's time zone (js/count.js ED_TIME_ZONE). The tests and the browser run
# in it on every machine (GitHub's runs in UTC), so "today" in a test is the
# same day as the page's. Tests about dates set their own page zone
# (timezone_id) and fixed times, and never rely on the clock.
ED_TZ = "America/Toronto"
os.environ["TZ"] = ED_TZ
time.tzset()
# chromium.launch(**LAUNCH): the browser in the ED's zone too.
LAUNCH = {"env": {**os.environ, "TZ": ED_TZ}}

HERE = pathlib.Path(__file__).parent
TOOL = HERE.parent
REPO = TOOL
STUBS = HERE / "stubs"

# The two shared accounts. The pages recognise them by uid (js/config.js
# LEADER_UID, ED_UID, the same as firestore.rules; test_accounts.py checks all
# copies agree). The emails are only what the page signs in with.
LEADER_UID = "3eigCLaK0RQ5PmVhxfDgI0qoYzQ2"
ED_UID = "CXyo7yciWpc78J1TQYRzrPpu77C3"
LEADER_EMAIL = "leadership@mgh-ed-voting.invalid"   # must match LEADER_EMAIL_NEW in js/config.js
ED_EMAIL = "ed@mgh-ed-voting.invalid"               # must match ED_EMAIL_NEW in js/config.js
# Some other email on the right account (as after any email change): the pages
# and the rules go by uid, so the person stays in.
OTHER_LEADER_EMAIL = "leadership@another-address.invalid"
OTHER_ED_EMAIL = "ed@another-address.invalid"


def uid_for(email):
    return LEADER_UID if email and email.startswith("leadership") else ED_UID


def auth_init(email, uid=None):
    """Init script: the page starts already signed in (another tab, or a reload)."""
    return ("window.__authInitial = { uid: '%s', isAnonymous: false, email: '%s' };"
            % (uid or uid_for(email), email))


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    # A page loads many module files at once; one thread per request so none
    # is dropped.
    daemon_threads = True
    request_queue_size = 64


# Set MV_BASE_URL to run the tests against another copy of the site, for
# example the LIVE one after a deploy:
#   MV_BASE_URL=https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting
# Firebase is still routed to the stubs (see wire), so no real data is touched.
BASE_URL = os.environ.get("MV_BASE_URL", "").rstrip("/")


@contextlib.contextmanager
def serve():
    """Serve the repo root on an ephemeral localhost port (or use MV_BASE_URL)."""
    if BASE_URL:
        yield BASE_URL
        return
    handler = functools.partial(_Quiet, directory=str(REPO))
    with _Server(("127.0.0.1", 0), handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            httpd.shutdown()


def version():
    """The site version (js/version.js); every module URL carries ?v=<it>."""
    return re.search(r'export const VERSION = "([^"]+)";', (REPO / "js/version.js").read_text()).group(1)


# The one Firebase version the pages may ask for: the one in tests/base.py
# (test_versions.py checks js/ names the same one everywhere). Read as text, as
# base.py imports this file.
SDK = re.search(r"gstatic\.com/firebasejs/([^/]+)/", (HERE / "base.py").read_text()).group(1)


# The console asks every question on its own sheet (admin.js R.ask, voting-23,
# G71), never with the browser's confirm(). The tests written for confirm()
# still steer it: unless a test answers by hand (by_hand, then answer), each
# question the sheet shows is passed to window.confirm (a test's stub, or the
# browser's dialog, which Playwright dismisses unless the test handles it, as
# before) with its text (not its title), and the answer is pressed on the
# sheet: OK the first button, Cancel the last. So the page's own question,
# buttons and flow run. (A click from code is never held back as the second
# tap of a double tap: only a pointer tap is.)
ASK_BRIDGE = """(() => {
  const go = () => {
    const s = document.getElementById("sheet");
    if (!s || window.__askByHand || s.dataset.ask !== "1" || s.classList.contains("hide")) return;
    const btns = [...document.querySelectorAll("#sheet-actions button")];
    if (!btns.length || btns[0].__bridged) return;
    btns[0].__bridged = true;
    const msg = document.getElementById("sheet-status").textContent;
    const ok = window.confirm(msg);
    (ok ? btns[0] : btns[btns.length - 1]).click();
  };
  new MutationObserver(go).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "data-ask"] });
})();"""


def by_hand(page):
    """This test answers the console's questions itself (answer), not window.confirm."""
    page.evaluate("window.__askByHand = true")


def answer(page, label):
    """Press the button named `label` on the console's question sheet (after
    by_hand), once the sheet takes taps (0.4 s after it appears)."""
    page.wait_for_selector("#sheet:not(.hide) #sheet-actions:not([data-wait])")
    page.locator("#sheet-actions button", has_text=re.compile("^" + re.escape(label) + "$")).click()


def asked(page):
    """The question on the console's sheet now: (title, text, button labels)."""
    page.wait_for_selector("#sheet:not(.hide)")
    return (page.inner_text("#sheet-title"), page.inner_text("#sheet-status"),
            page.locator("#sheet-actions button").all_inner_texts())


def switch_voter(page):
    """Switch voter on the voting page: the link, then "Yes, switch" in the
    question it shows on the page (voting-23: never a browser box)."""
    page.click("#switch-voter")
    page.click("#name-ask-yes")


def wire(page, errors):
    """Route the Firebase CDN to the stubs; collect console/page errors.

    Anything under gstatic that is NOT stubbed, or of another Firebase version
    than SDK, is aborted rather than fetched, so a new Firebase import or a
    mistyped version shows up as a test failure instead of silently reaching
    the network (or, live, stopping every page).
    """
    # voting-17: a device picks one of forty ED accounts (twenty before voting-20) at random; tests start on the
    # first (ed@) unless they choose another, so the existing checks stay exact.
    page.add_init_script("try { if (localStorage.getItem('mv_ed_slot') === null) localStorage.setItem('mv_ed_slot', '0'); } catch (e) {}")
    def route(r):
        name = r.request.url.rsplit("/", 1)[-1]
        stub = STUBS / name
        got = r.request.url.split("/firebasejs/", 1)[1].split("/", 1)[0]
        if got != SDK:
            errors.append(f"firebase version {got} is not the pinned {SDK}: {name}")
            r.abort()
        elif stub.is_file():
            r.fulfill(status=200, content_type="application/javascript",
                      body=stub.read_text())
        else:
            errors.append(f"unstubbed firebase import: {name}")
            r.abort()

    page.route("https://www.gstatic.com/firebasejs/**", route)
    # Tests import page modules with the same ?v= as the page, so they share its
    # module instances (a different URL is a separate copy with its own state).
    page.add_init_script("window.__V = '%s';" % version())
    page.add_init_script(ASK_BRIDGE)
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
            if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))


def open_voter(page, base):
    """Load the voter page and get past the ED-password screen (the stub accepts
    any non-empty password; the real check is Firebase's, enforced by the rules)."""
    page.goto(f"{base}/index.html")
    page.wait_for_function("() => window.__store !== undefined")
    page.wait_for_selector("#app .card")
    if page.query_selector("#edpw"):
        page.fill("#edpw", "test-ed-password")
        page.click("#edgo")
        page.wait_for_selector("#search, #app .tabs")


def open_screen(page, base):
    """Load the projector screen (meeting screen)."""
    page.goto(f"{base}/screen.html")
    page.wait_for_function("() => window.__store !== undefined")


def load_admin(page, base):
    """Load the admin page but leave it locked, so the store can be seeded
    before the console boots and subscribes."""
    page.goto(f"{base}/admin-9f4k2x7q.html")
    page.wait_for_function("() => window.__auth !== undefined")


def unlock_admin(page, read=None, then=None):
    """Unlock the console and, in the SAME tick, read a selector's text (or run
    `then`), i.e. observe the very first paint, before any snapshot arrives.

    The Admin password screen is bypassed via the auth watcher rather than
    by typing a password: the password is not in the repo (it lives only in
    Firebase Auth), and these tests are about behaviour, not the gate.
    """
    body = then or (f"return document.querySelector('{read}').innerText;"
                    if read else "return null;")
    return page.evaluate(
        "() => { window.__auth.force({ uid: '%s', isAnonymous: false, email: '%s' });"
        " %s }" % (LEADER_UID, LEADER_EMAIL, body))


def open_admin(page, base):
    """Load and unlock the Admin console, settled and ready to drive."""
    load_admin(page, base)
    unlock_admin(page)
    page.wait_for_selector("#console:not(.hide)")


def tab(page, name):
    page.click(f'.tab[data-tab="{name}"]')
    page.wait_for_timeout(50)


def motion_act(page, act, pid=None):
    """Click a motion row's action, opening the row's More menu first when the
    action lives there (Re-open, Re-vote, Add amendment, Archive, Delete)."""
    sel = f'#motion-list button[data-act="{act}"]' + (f'[data-id="{pid}"]' if pid else "")
    page.wait_for_selector(sel, state="attached")
    # Found and opened in one step: listener redraws come a frame later
    # (voting-22), so a handle kept across two calls could be a replaced menu.
    # A redraw after this keeps an open menu open.
    page.evaluate("""s => { const d = document.querySelector(s).closest('details.row-more');
      if (d && !d.open) d.querySelector('summary').click(); }""", sel)
    page.click(sel)


def open_add_motion(page):
    """Open the Motions tab's Add form (open by default only on an empty agenda)."""
    if page.is_hidden("#add-motion-card"):
        page.click("#add-motion-toggle")


def edit_meeting(page):
    """Open the Meeting card's "Edit details" (collapsed once the meeting has a title)."""
    if page.is_hidden("#meeting-form"):
        page.click("#meeting-edit")


# ---- roster helpers --------------------------------------------------------
# Read straight from js/roster.js so the tests can never drift from the roster
# the app actually ships.

def _names(group):
    src = (TOOL / "js" / "roster.js").read_text()
    body = re.search(group + r"\s*=\s*\[(.*?)\]", src, re.S).group(1)
    return re.findall(r'"([^"]+)"', body)


_FOLD = {"ß": "ss", "ẞ": "SS", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O",
         "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "TH", "ı": "i"}


def legacy_slug(name):
    """Mirror of legacySlug() in js/roster.js (the key before voting-23)."""
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", name.strip().lower()))


def slugify(name):
    """Mirror of slugify() in js/roster.js: accents folded first (voting-23)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.category(c).startswith("M"))
    return legacy_slug("".join(_FOLD.get(c, c) for c in s))


GROUP1 = _names("GROUP1")
GROUP2 = _names("GROUP2")
COURTESY = _names("COURTESY")
ELIGIBLE = len(GROUP1) + len(GROUP2)
QUORUM = -(-ELIGIBLE // 2)          # ceil(eligible / 2)


# ---- seeding --------------------------------------------------------------
# Each browser page owns its own in-memory store, so cross-page state is seeded
# directly rather than driven through a second page.

def seed_poll(page, pid="p1", text="Test motion", status="open",
              vote_count=0, archived=False, deleted=False, order=0):
    page.evaluate(
        "([p, d]) => window.__store.set('polls/' + p, d)",
        [pid, {"text": text, "order": order, "status": status,
               "voteCount": vote_count, "archived": archived, "deleted": deleted}],
    )


def seed_ballots(page, pid, names, choice="favour", group="1", weight=1):
    rows = [{"name": n, "slug": slugify(n), "choice": choice, "group": group,
             "weight": weight, "flagged": False, "submissionCount": 1}
            for n in names]
    page.evaluate(
        "([p, rows]) => rows.forEach(r => window.__store.set('polls/' + p + '/votes/' + r.slug, r))",
        [pid, rows],
    )


def seed(page, path, data):
    """Write one document straight into the stub's server copy."""
    page.evaluate("([p, d]) => window.__store.set(p, d)", [path, data])


def ts(ms):
    """A stored server time as the stub makes them (milliseconds since 1970)."""
    ms = int(ms)
    return {"__ts": ms, "seconds": ms // 1000, "nanoseconds": (ms % 1000) * 1000000}


def seed_roster(page, groups=None, added=None, removed=None, **extra):
    data = {"groups": groups or {}, "added": added or {}, "removed": removed or {}}
    data.update(extra)
    seed(page, "config/roster", data)


def reads(page, prefix=""):
    """Documents the page has read so far under a path (snapshots and reads)."""
    return page.evaluate("p => window.__store.reads(p)", prefix)


def writes(page, prefix=""):
    """Documents the page has written so far under a path."""
    return page.evaluate("p => window.__store.writes(p)", prefix)


def build_board(page):
    """Write config/live and config/history as the console builds them (the
    voter page and the projector read only these, never the motions)."""
    page.evaluate("""async () => {
        const b = await import('./js/board.js?v=' + window.__V);
        const st = window.__store.dump();
        const list = (re) => Object.entries(st).filter(([k]) => re.test(k)).map(([k, v]) => ({ id: k.split('/')[1], ...v }));
        const polls = list(/^polls[/][^/]+$/), ms = list(/^meetings[/][^/]+$/);
        const bd = b.buildBoard(polls, ms);
        window.__store.set('config/live', bd);
        window.__store.set('config/history', b.buildHistory(polls, ms, bd));
    }""")


def store(page):
    return page.evaluate("window.__store.dump()")


def get(page, path):
    return page.evaluate("p => window.__store.get(p)", path)


def pick_voter(page, name):
    """Choose a name in the voter picker and confirm it (voting-21: a tap on a
    name asks "Vote as <Name>?" first; only "Yes, that's me" sets it)."""
    page.fill("#search", name.split()[0])
    page.click(f'#namelist li[data-slug="{slugify(name)}"]')
    # "Yes, that's me" ignores a tap for half a second (a double tap on the
    # name must not answer); data-wait goes when it takes one.
    page.click("#name-yes:not([data-wait])")
    # The ballot's tiles wait a moment after "Yes, that's me" (a double tap
    # must not vote); a test that focuses a tile needs them on.
    page.wait_for_function("() => !document.querySelector('#app .votes button[disabled]')")


# Every verdict line either results view can show (voter: past tense; leadership:
# present tense). Icons are SVG, so the visible line is the words alone.
OUTCOMES = ("Passed", "Did not pass", "Passes", "Does not pass",
            "No quorum", "No quorum: cannot pass", "Tie")


def outcomes(text):
    """The verdict lines present in a rendered results view."""
    return [l.strip() for l in text.split("\n") if l.strip() in OUTCOMES]


def fmt(n):
    """Mirror of fmt() in js/util.js: whole numbers bare, else up to two decimals."""
    if float(n).is_integer():
        return str(int(n))
    r = math.floor(float(n) * 100 + 0.5) / 100      # Math.round: halves go up
    return str(int(r)) if r.is_integer() else repr(r)


def sheet_rows(z, n):
    """The rows of sheet n (1 = the first) of an .xlsx from js/xlsx.js, as lists of cell text
    (empty cells as "")."""
    xml = z.read(f"xl/worksheets/sheet{n}.xml").decode()
    out = []
    for row in re.findall(r"<row r=\"\d+\">(.*?)</row>", xml):
        cells = {}
        for col, v, t in re.findall(r'<c r="([A-Z]+)\d+"[^>]*>(?:<v>(.*?)</v>|<is><t[^>]*>(.*?)</t></is>)</c>', row):
            cells[col] = html.unescape(t or v)
        width = max((col_index(c) for c in cells), default=-1) + 1
        out.append([cells.get(col_name(i), "") for i in range(width)])
    return [r + [""] * (len(out[0]) - len(r)) for r in out]


def col_index(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n - 1


def col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s
