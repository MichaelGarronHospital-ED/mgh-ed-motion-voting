# Behaviour tests for Motion Voting

These drive the **real** pages in `../index.html` and `../admin-9f4k2x7q.html` in
a headless browser, with the Firebase CDN modules swapped for in-memory stubs.
No Firebase project, no credentials, no network, nothing to clean up.

**The tool itself still has no build step and no dependencies.** Everything here
is dev-only and never shipped: GitHub Pages serves the static files regardless
of what lives in this folder.

## Run it

Needs Python 3.11+ and one dependency (Playwright, for the headless browser).

```bash
cd tests
pip install -r requirements.txt
python3 -m playwright install chromium     # ~120 MB, once
python3 -m unittest -v
```

GitHub Actions runs these and the rules tests on every push and pull request
(`../.github/workflows/tests.yml`), with the same commands as above.

On Linux the browser also needs system libraries:
`sudo python3 -m playwright install-deps chromium`.

## What it asserts

Each group maps to a promise the tool makes to someone in a meeting room.

| Group | Guarantee |
|---|---|
| `TestRosterAndQuorum` | Weights are 1 / ½ / 0, quorum is half the eligible roster, and the pass rule really is *weighted favour > weighted against*. A courtesy member's ballot never moves the result. |
| `TestCastingAVote` | A ballot lands under the right name with the right weight; changing your mind replaces your ballot instead of adding one; re-tapping the same choice is not a new submission; a write-in lands at zero weight for review; a device is bound to one person after voting. A tap on a name asks "Vote as <Name>?" first (keyboard too; a write-in too); Switch voter says the old vote stays counted; the name cannot change while a vote is sending; Switch voter back to the same name shows the vote and locks again; an older tab follows the phone's name, and one that missed the change sends nothing. |
| `TestResultsAreNeverWrong` | No verdict is ever shown (to a voter, in the Admin console, or in a CSV) before that motion's ballots have arrived. |
| `TestLeadershipActions` (the Admin console) | Only one motion is open at a time; opening one makes it visible to voters; removing a ballot brings the voter count down; closing freezes the weights so a later category change cannot rewrite a past result. |
| `TestVoterReview` | Duplicate signals surface for review: the same name from two devices, and one device used for two names, on one motion or across the meeting (`count.js sharedDevices`, Who voted and the meeting Excel's "Same phone as"); Switch voter keeps the device id; Not you? works only before a vote. |
| `test_voter_board.py` | Phones never read ballots of closed motions and listen to two documents only; a late result is counted once after 30 s of the phone's own time with an Admin sign-in only (with the ED password it waits for the saved result, since closed ballots are Admin only); the console patches the board in each action, never rewrites it by itself, offers "Fix it" when it is out of date, and keeps a closed time on the board; re-vote keeps the original and links both; every phone wait (offline, refused) has a plain message. `TestVoterRedraw` (voting-21): a board or roster change keeps what is typed in the name picker, the open amendment fold, the scroll place and keyboard focus; a screen reader hears voting open and close, and each message once, from the line outside the redrawn page; the names are buttons and the count of matches is said. |
| `test_settings_roster.py` | Settings change only motions opened afterwards (closed results, the open motion and old motions keep their rules); two-thirds and tie rules; invalid values refused on screen; paste preview (new, changed, unchanged, missing, problems), nobody removed unless ticked; the paste (voting-23, G73 and G74) reads quoted CSV, the exported roster file, notes columns, titles and credentials, asks "same person?" about middle names, second given names and one-letter surname slips (only about people not already matched), never lists a physician on a problem line or an unanswered question as missing, waits for the saved list, needs a new Preview after an edit or a list change, keeps "Also remove" ticked through an answer, names who is removed, and keeps the lines it left out in the box and the log; write-ins survive a reload, can be added (counting for quorum) or dismissed (0 points), and a double click on one write-in's button never acts on the next one; a double click on the change history's Show more lists the next page once. An odd roster entry (an added name that is not text) leaves every name listed and Close working; a name respelled through `SLUG_KEPT` keeps its category, count and phones (voting-23, G88). |
| `test_second_laptop.py` | A second console laptop a step behind, or offline (voting-22): the console says "No connection" when it goes offline after loading; an Open pressed offline is never saved up to land later; an Open on a laptop that missed another laptop's Open is refused (and one whose board names a motion already closed goes ahead); a late Archive or Trash of a draft opened meanwhile is refused; Fix it stands down when the board changes while it reads, and the heal builds from the server's motions; Save in Settings from an out-of-date form, or before the saved rules arrive, saves nothing; phones and the projector never show a results entry with no wording. The same on the Firestore emulator with the real page code and rules: `rules.results`, "a laptop a step behind (G13)". |
| `test_lost_replies.py` | Lost answers and saves at once (voting-22, G59): before the console says an action was refused it looks at the server. End meeting, Re-vote and Open whose change landed but whose answer was lost say they worked (one change-log entry each); a Close whose answer was lost, or that another laptop made first, saves the result and End meeting carries on; Try again in "Not closed: no connection" finishes End meeting and Open, and Cancel says what was not done; End meeting right after Open waits for the Open and closes that vote; a save slower than 20 s says "Still saving" and then "Result saved", and Try again joins it instead of starting a second save; a re-vote refused because another laptop re-opened the motion says so (not "needs a database update"); End, Start and Trash meeting (transactions since G70) whose answer was lost say "Meeting ended.", "Meeting started." or "Meeting moved to Trash." (not "on another laptop"), with one log entry. The same on the emulator: `rules.results`, "saves at once, and refusals checked against the server (G59)". |
| `test_meetings.py` | A motion added with no meeting makes today's; start and end record times and End closes the open motion with its result, asking first (naming the open vote and check-in); mover, seconder and notes stay editable; old motions sit under "Earlier motions"; the meeting export has five sheets from saved results; a trashed meeting is deleted permanently with a record; agenda paste, amendments (two levels), Up and Down with keyboard focus kept; kept numbers (voting-21): Up/Down, Trash, Restore and Move never change a number shown, checked at every step on the console's rows, phones' board and the meeting's Excel (a voted motion in the Trash keeps its number reserved, the next motion opens as the number after it; Restore always goes back to the old place; Move is offered only for a group not opened or voted in its meeting, and a motion voted before meetings gets its number saved when moved in; an open motion before its first vote goes to the Trash as a draft, so it is never closed with a result or put back live from the Trash, and a vote that lands first keeps it open; amendments go before their motion; an archived draft has no number, and opening it saves the number it shows; in a meeting left open from an earlier day a group of drafts moves to today whole, and a group voted there opens there after one question); Up and Down step over an archived motion, Archive takes the motion's amendments with it (and an amendment comes back only with its motion), and the Excel gives a draft no Opened time; the voter sees "Motion 2a" and the motion it amends; Start and End checks (voting-22, G97): an ended meeting is resumed the same day only, never one started on an earlier day (same start time, phones' board open again), Start reads the server and refuses while another meeting is open, two open meetings are named, a vote left open overnight is flagged on every tab with a "Last change" column in Who voted and named with its day in Start's question, and `dayTime` shows the day only when it was not today. |
| `test_screen.py` | The projector screen reuses an existing sign-in and never signs in over it, asks for the ED password only when signed out, hides the for and against split by default, shows turnout and quorum progress, the saved result after close and never a verdict before it, a timer that says "Time is up" but never closes the vote, and "May be out of date" when offline. |
| `test_count.py` | The counting rules in `js/count.js`, called directly: a name counts once and its own ballot wins; odd point values add in exact hundredths; abstentions add no points for or against; a tie under "tie does not pass" says so; motions sort by agenda order, then closing time; a trashed motion takes no agenda number; kept agenda numbers (voting-21): a table of agenda changes after a vote, opening each draft in turn changes no other number, the number catch-up (`numbersToSave`), whole groups or nothing (`draftsToMove`, `groupOpened`), and a seeded random chair (about 300 agendas) that never shows a number twice or moves a saved one. |
| `test_choice.py` | Questions and elections: weighted points per pick, two seats, level options inside the winners are not a tie, a tie for the last seat is reported, 0 points never wins, fewer scoring options than seats, exactly as many as seats, more-than-half (one seat only) and run-off, a run-off keeps everyone tied for second (runoffPick), options locked after the first vote, the same picks in another order are not a new submission. |
| `test_attendance.py` | Check-in is offered once per meeting on a phone and never needed to vote; skip and off work, and after Skip the phone can still check in; the card sits under the ballot and never moves the vote tiles (a double tap on Skip casts nothing; small screens show the ballot first); Change offers Keep as is, not Skip; refused and offline check-ins say so and an offline one is never queued; a late answer is shown; a failed message does not carry to the next meeting; the Admin console adds and removes (logged); "Remote" shows in Who voted (Results tab); the projector counts check-ins; the phone's receipt equals the console's code from the stored ballot, and "Check my recorded vote" spots a changed ballot; a shared phone keeps each name's receipt and check-in; Not you? after a check-in warns that it stays; the Attendance card and the meeting Excel mark two names checked in from one phone. |
| `test_accounts.py` | The two accounts are known by uid, never by email: the uids in `js/config.js` equal the rules' (and every test copy); no page code compares an email; a voter, the projector and the console signed in stay in when the account's email changes and after a reload, with the account's email or another one; the right email with another uid gets nothing; the pages sign in with the new `.invalid` emails only (one try, whatever step 9 remembered), say a wrong password once, and never accept another account under that email. The ED account list never shrinks: every uid any earlier `js/config.js` in git history listed is still listed (skips in a shallow clone). |
| `test_signin_guard.py` | The sign-in guard (voting-23): a password refused by two ED accounts (or the Admin account) is not sent again after a reload, kept only as an 8-character salted tag (never the password) for 5 minutes, while one refused by a single account still goes once more; refused by two ED accounts, the phone says so, for how many minutes, and that Admin may need to press Finish the change on the passwords page (G36), and only a copy the phone filled in by itself is told to type it by hand; the saved-password rule holds only the refused saved value (an older page's flag still holds every saved ED password, not the Admin one); Admin waits 30 s, then 2 minutes, and 10 minutes after a pause, with words that ask anyone else to stop; the shared error texts are unchanged for older pages; a device moves off accounts it found paused and remembers them 12 minutes (in memory when storage is refused); a lost answer moves to another account and a second one in a row waits; new devices spread over the forty; "Caps Lock is on." under every password box. |
| `test_roster_slugs.py` | Every name's key in `js/roster.js` stays put (voting-23, G88): each key of voting-22, pinned in `roster-slugs.json` as a SHA-256 prefix (no names), is still produced, so a removal or a bare respelling fails ("use the console's Remove"); keys are unique; each `SLUG_KEPT` entry maps a listed spelling to a pinned key; `ROSTER_BY_SLUG` has no built-in keys. `--pin` adds the key of a newly added name. |
| `test_text_entry.py` | The browser does not rewrite names or wording (voting-23, G94): every name box (voter search and write-in, Add physician, pasted list, candidate lines, the Admin's name, roster filter, chair, mover, seconder, attendance name) has autocorrect, spell check and sentence capitals off, and wording boxes keep spell check; on the voting page the motion and amendment text, option labels, picker names, "Voting as", receipt codes and result cards are marked not to translate while the words around them (and Abstain) stay translatable; the projector and the console are not translated at all. |
| `test_boot.py` | Before the page's code runs (voting-23, G82): each page shows only "Starting..." and loads `js/boot.js` before its module; with the Firebase files blocked every page says "Could not load this page" with what to try; on a slow load the voting page says "Still loading ... Keep this page open." at 8 s and the reload and mobile data advice only at 45 s; a started page is never changed. |
| `test_real_auth_init.py` | The real Firebase 12.19.0 files from `tests/rules/node_modules` (skipped when missing), an iPhone user agent, a made-up project and `apis.google.com` hanging: the voting page and the projector still offer the password within 5 s and never ask that host (voting-23, G82). Nothing reaches Google. |
| `test_gate_safety.py` | The Admin password form cannot be sent before its code runs; both password screens say what to do on iPhone; the console says "Admin" (title, heading, label, help) and never "Leadership" in any word people see. |
| `test_versions.py` | `TestVersionFiles` (file reads only, no browser): every module import and each page's script and stylesheet carry `?v=` the version in `js/version.js` (same as `version.txt`, and each page's `mv-version`); the version is higher than the live one (`origin/main`) and not lower than any version in this branch's git history (skips in a shallow clone), and `previous-imports.json` is a snapshot of the live release, following `export *` and naming each page's script; one Firebase version everywhere. `TestVersions` (in the browser): a page loads nothing unversioned, every name the live release's modules import (`previous-imports.json`, from `set_version.py --snapshot`) is still exported, the live pages work with this release's scripts (and say they are a mix), and the stubs refuse another Firebase version. |
| `test_ci.py` | The workflow (file read only): a run on `main` is never cancelled by a later merge, and the two job names are the required checks named in `../CLAUDE.md`. |
| `test_smoke.py` | The short set for after a deploy (see Running against the live site): the site serves exactly this folder's release, then a vote, a close and the projector's sign-in card. |
| `test_repo_hygiene.py` | No browser. Pages copies the files as they are (`.nojekyll` is committed); the docs publish the rules with the lockfile's Firebase tool, never `npx`; the docs warn against renaming the repo, the org or DrAlvinYang; the committed Claude settings do not allow every shell command (marked expected to fail until Alvin applies that change). |
| `test_public_surface.py` | No browser. What the public repo and pages show: no tracked spreadsheet or document (.xlsx, .docx, .csv); `js/roster.js` comments give no reason for a category (shifts, status) and no staff-sheet spellings; no test file types a name from the roster (browser tests read `harness.GROUP1` etc., rules tests `rosterPerson` or made-up names); no tracked file names a personal mail address; every page carries `<meta name="robots" content="noindex">`; the notes never call the Admin address a protection. |
| `test_console_layout.py` | The console after the UX pass: tabs Meeting, Physicians, Motions, Results; Who voted is in Results under the one picker; no Receipt or Weight column but the receipt code is the vote's hover text; Submissions only when someone is flagged; the name chip saves the name the change log uses; each motion row shows only what is needed now and the More menu's actions still work; (i) buttons open on hover, focus and tap and close on Escape; every icon button has a name and hover text; no long hint text left on a tab; the catch-up shows no card when there is nothing to report; Settings has a heading and Done goes back; the first visit shows one obvious step; a draft shows no verdict; tapping a vote shows its receipt code; focus returns to a row's More button after an item (or a cancelled confirm) and Tab out closes the menu; an open menu closes after a redraw only if its items changed; attendance stays while a meeting is open; live redraws keep focus and a tapped (i); the name chip's spoken name; records follow the picked motion; the write-ins badge. |
| `test_console_redraw.py` | The console while votes come in (voting-22, G63): a mouse click on Close voting (Motions and Results) or End meeting is never lost to a redraw during the opening rush; a ballot arriving while the mouse aims at a Remove (Who voted) or a category button (Physicians) does not move the row under it, and the question or toast names the person (and the vote); the Results and Meeting pickers keep focus; after the first vote, more votes do not rebuild the Motions or Meeting tab; a folded meeting builds no rows; the warnings line is not rewritten when nothing changed, and a pressed Fix it stays off until it finishes. |
| `test_double_tap.py` | Double taps on the console's buttons (voting-23), with taps at a fixed point or on the button wherever the redraw put it, on slow Wi-Fi (`latency`): a second tap on Open never closes the vote (Close asks, at a phone's width); Close asks first below quorum (turnout only, also with the count hidden) and before the ballots arrive, and not with quorum met; a double tap on Start meeting never ends it; a double click on Add motion or Add meeting adds one (the form keeps what was typed while it saves, and the next motion goes into the meeting named); a refused Add motion keeps the text. |
| `test_logout.py` | Log out in the Admin console is the word "Log out", last in the header and on one line from 320 px up; it reads "Logging out…", waits for a result being saved, asks first (Log out anyway or Stay) only while a meeting is open, and lands on the Admin password screen saying "You are logged out." once. |
| `test_typed_drafts.py` | Typed details kept until saved (voting-22, G70): a motion's Details, the meeting's Edit details and Add someone keep what is typed through redraws and say "Not saved yet"; Log out and closing the tab ask first, and after "Log out anyway" the reload goes to the password screen without a second question; a motion moved to the Trash, an Add amendment form replaced by another, or Add someone for a meeting no longer on screen is not asked about; the Meeting card stays current while its form has focus. |
| `test_saved_results.py` | Closing saves the result once, counted from the server (never a cache that has fallen behind), and it matches the live count; old motions are saved on sign-in exactly as they show (and only after the roster arrives); the write-in quorum check flags only motions whose outcome could differ; re-open needs a reason and keeps the earlier count; closed ballots are locked; every wait (offline, refused, slow) shows a plain message. |
| `test_records.py` | The records (voting-23): Export > Download Excel, Export > Print all, the meeting's Excel and the meeting's Print. Offline or refused, each stops with a message and makes no file (G27), and the meeting's Excel names a list it could not read. A closed motion shows its saved result and points in all four, never a fresh count of the ballots on hand, even when those ballots would count differently or are missing (G68, F415). |

A console error in any test is a failure, even when the assertions pass.

**Time zone.** The tests and the browser run in the ED's zone, America/Toronto
(`harness.py` sets `TZ` and `LAUNCH`; every `chromium.launch` passes `**h.LAUNCH`),
so a test's "today" is the page's on any machine, including GitHub's, which runs in
UTC. Tests about dates (`TestDatesInAnyZone` in `test_voter_board.py`, the records
file name in `test_meetings.py`, the year in `test_settings_roster.py`) open pages in
other zones (`timezone_id`) at fixed evening times and never rely on the clock, so a
date taken in UTC or in the device's own zone fails wherever they run.

## Why the stubs exist

`../js/db.js` imports Firestore straight from `gstatic.com`. `stubs/` provides
module-compatible stand-ins for the slice it uses, backed by a `Map`. Only the
Firebase version `base.py` names is stubbed (the same as `js/db.js`); any other
version is refused, so a mistyped version fails here instead of on the live site.
Two details are deliberate, because both are where bugs hide:

- **The first snapshot is asynchronous**, exactly as real Firestore's is. A page
  therefore renders once with no data before any arrives. That ordering is what
  made a closed motion briefly announce "NO QUORUM".
- **`setDoc(…, {merge:true})` deep-merges nested maps** while `updateDoc`
  replaces each top-level field. The roster overrides in `config/roster` rely on
  the difference.

The stub keeps two copies, like the real SDK: the server's and the page's local
view (server plus writes not yet confirmed). A `serverTimestamp()` reads as null
until its write commits, and is refused inside an array, as in real Firestore.
A value of `undefined` anywhere in a write (a map at any depth, an array, a map in an
array) is refused at once with `invalid-argument`, thrown by the call itself, as the
real SDK refuses it (`js/db.js` does not turn on `ignoreUndefinedProperties`), so a
batch holding one never commits.
Listeners get `metadata.fromCache` and `metadata.hasPendingWrites`; transactions
read from the server and fail at once when offline; batches wait for the
connection. `where`, `orderBy`, `limit`, `startAfter`, `writeBatch`,
`deleteField`, `FieldPath`, `getDocFromServer` and `getDocsFromServer` work.

`window.__store` is a test-only hook on the stub:

| Hook | What it does |
|---|---|
| `dump()`, `get(path)`, `local(path)` | read the server copy (or the page's local view) |
| `set(path, data)`, `del(path)` | write straight to the server, as another device would |
| `latency(ms)` | slow Wi-Fi: plain writes and batches are confirmed, and transactions commit, this many ms later (default 2 ms for writes, none for transactions) |
| `stall(prefix)`, `release(prefix)` | hold back snapshots AND one-time reads under a path, to pin the "no data yet" state |
| `holdTxRead(prefix)`, `releaseTxRead(prefix)` | hold back only the NEXT transaction read under a path (one send of several on its way) while later ones go through; on release it reads what the server holds then |
| `order([prefixes])` | deliver first snapshots of those paths in that order |
| `fail(prefix, code, kinds)` | make listeners, reads and writes under a path fail (e.g. `permission-denied`) |
| `offline(true/false)` | cache-only snapshots; server reads and transactions fail; writes wait |
| `failTx(code, n)` | the next n transactions fail at once with that code (`aborted`, `failed-precondition`, ...), as Firebase throws after its own retries |
| `loseReply(n)` | the next n transactions that write land on the server but their answer is lost, so they run again (as Firebase does after "unavailable") and see what they wrote |
| `applyThenFail(code)` | the next batch lands on the server, but its promise fails with that code (default `permission-denied`): the copy Firebase sends again after a lost answer is refused, because its change-log entry already exists |
| `beforeCommit(fn)`, `beforeCommit(null)` | run `fn` inside every transaction attempt after its reads (another device's write landing meanwhile), so a transaction that read the written document is re-run, and gives up after 5 |
| `staleCache(prefix)`, `staleCache(null)` | a cache that has fallen behind: `getDoc` and `getDocs` under the path return what the page held at that moment, while server reads, listeners and transactions see the server |
| `reads(prefix)`, `writes(prefix)`, `resetCounts()` | how many documents the page read or wrote |
| `ts(ms)` | a stored server time, for seeding |

`test_stub.py` pins these behaviours. `base.py` holds the shared test base.

Each browser page owns its own store, so Admin console and voter state cannot be
driven from two pages at once: tests seed the store directly instead (see the
`seed_*` helpers in `harness.py`).

The console asks its questions on its own sheet (`R.ask`, voting-23), never with
`confirm()`. Every page the harness opens passes each sheet question's text to
`window.confirm` (`ASK_BRIDGE`): OK presses the first button, Cancel the last, so a
test's `window.confirm` stub or `dialog` handler still answers it. A test that presses
the buttons itself calls `h.by_hand(page)`, then `h.answer(page, "Close 1 and open 2")`
(it waits the 0.4 s the sheet ignores taps); `h.asked(page)` gives the title, text and
buttons. `h.switch_voter(page)` taps Switch voter and then "Yes, switch" on the voting page.

## Running against the live site

`MV_BASE_URL=https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting` makes the
harness load pages from that address instead of this folder. Firebase is still routed
to the stubs, so nothing real is read or written. `test_smoke.py` is the short set to
run after a deploy or an emergency revert:

```bash
git checkout main && git pull
MV_BASE_URL=https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting \
  ~/.venvs/mgh-ed-tools/bin/python -m unittest discover -s tests -p "test_smoke.py" -v
```

Its first test, `test_the_site_serves_this_folder`, proves the site serves this folder's
release: it reads `version.txt` past every cache and says "the site still serves voting-N,
this folder is voting-M: wait for Pages (up to 10 minutes) and run again" until it does,
then compares the three pages, `version.txt` and every file in `js/` and `css/` byte for
byte with this folder (a half-finished Pages build, a push to the wrong branch, or a
changed `js/config.js` fails). So run it from `main` after `git pull`, never from a
feature branch. Against this folder it always passes.

## Sign-in stress test (`sim/`)

`cd sim && node stress.mjs` (Node 22, nothing to install, about a minute): 70 people
sign in at a meeting, many with the wrong password (an old saved one the phone fills
in, typos, guesses, and up to five people hammering wrong guesses from a browser that
refuses storage, which skips every wait). It runs the REAL `js/signin-guard.js` and
`js/db.js` sign-in, one fresh copy per page load, each phone with its own localStorage,
against a simulated Google that pauses an account after too many wrong passwords
("measured": 10 within 10 minutes pauses it 4 minutes, as on 2026-12-11 and 12; "harsh":
5 within an hour pauses it 10, a guess at worse). Time is simulated. It also runs the page
as it was before voting-17 (one account, no guard) for comparison. `--check` (in CI)
fails if anyone with the right password stays locked out under the measured rules, and
also (voting-23) when "normal", "change" or "rush" pause more than 0.3 accounts on
average or take over 4 minutes to get 95% in, when "mis" (the password announced with
one letter wrong, corrected after 5 minutes, some people reloading) pauses more than 3,
or when "early+2" (two hammers long before the room arrives) has more than 8 paused at
once. `node admin.mjs --check` (in CI) does the same for the one Admin account: one
person makes 10 wrong guesses, then two laptops with the right password must get in
within 20 minutes. `node mutants.mjs` (in CI) breaks the page code on purpose in the
simulated pages (every phone on ed@; refusals forgotten on reload) and fails unless the
check catches each break.
Google's real limits are not published: this shows how the page behaves under each
guess, not what Google will do.

## Scope: what these do NOT cover

- **`../firestore.rules`.** These tests stub Firestore, so they say nothing
  about the server-side rules. The rules have their own tests in `rules/`, run
  against the Firestore emulator (needs Java): `cd rules && npm install && npm test`.
  One file per topic; `rules/rules.frozen.test.mjs` pins the locks on saved,
  re-opened and re-voted motions, results and ballots one check at a time (each
  refused write has a twin, the same write without its bad part, that must pass).
  The limits the rules deliberately do *not* enforce are written down at the
  bottom of `../firestore.rules`.
- **Write rules.** The stub checks no rule on any write: a write the rules
  would refuse passes here. Instead `rules/rules.writes.test.mjs` runs every
  console write through the real `js/db.js` on the emulator, as Admin, and
  checks what was stored. Its last test fails when an exported `db.js` function
  that writes is not called by name in any `rules/` file, so a new write needs
  an emulator test before it can ship.
- **Two of one phone's sends at once, and the sign-in token.** The stub runs one
  transaction at a time, so a quick correction racing the first tap is tested in
  `rules/rules.sending.test.mjs` (the real `castVote` on the emulator, 30 rounds;
  last tap wins). The same name changed from two or three devices at once, and
  Remove while first votes keep arriving, are in `rules/rules.contention.test.mjs`
  (the rules refuse a change checked against an older ballot; the stub checks
  no rule). Both auth stand-ins have `currentUser.getIdToken()`, which
  `db.js` calls before every transaction: `window.__tokenFail = true` (browser) or
  `globalThis.__tokenFail = "network"` or `"hang"` (rules tests) makes it fail.
- **The real password check.** `harness.open_admin` gets past the Admin
  password screen through the auth watcher, and the stub accepts any ED password.
  The passwords are not in the repo at all: each is the password of a Firebase
  Auth account, checked by Firebase.
- **The Content-Security-Policy against real Firebase.** The stubs stand in for
  Firebase, so the hosts it really talks to are not exercised here.
- **Real-time behaviour between two live browsers.** The stub is per-page.

## Keeping them honest

The roster, quorum and slug helpers in `harness.py` are read out of
`../js/roster.js` at import time, so the tests cannot drift from the roster the
app ships.

If you change a fix these pin, the matching test should fail. That was checked
by reverting each fix and confirming exactly its own test broke; worth redoing
if you refactor `paintResults`, `clearVote`, or `openPoll`.
