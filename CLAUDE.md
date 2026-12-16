# Motion Voting

Live, mobile-friendly **weighted voting** for meeting motions. Static frontend +
Firebase Firestore for real-time vote storage. See `README.md` for full setup.

## This repo

- **Lives in the `MichaelGarronHospital-ED` org as `mgh-ed-motion-voting`**, served by GitHub
  Pages from `main` (root folder) at
  `https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting/`. No build step: the
  empty `.nojekyll` file (since voting-21) makes Pages copy the files as they are, so no
  Markdown note becomes a web page and no `{%` in a note can stop a deploy. Keep it.
- **Never rename the repo, the org or DrAlvinYang.** The org name and the repo name are
  part of every shared link, QR code and saved password: renaming either breaks them all,
  because GitHub does not redirect Pages sites, and it frees the old name for anyone, who
  could then publish a copy of the voting page at the old address. The same holds for the
  `DrAlvinYang` account until its redirect repo is retired (2027-06-30). If a rename is
  ever forced, register the old name again at once as an empty placeholder org or account.
- **Split out of the old `DrAlvinYang/ED-motion-voting` repo in Oct 2026.**
  That repo now holds only redirect pages pointing here. Its history was
  filtered to this tool, so paths in old commits and in `CHANGES.md` may still
  say `tools/...`; that is history, not a bug.
- **Firebase project id `ed-motion-voting-99b96` is immutable.** It does not track the repo name;
  don't "fix" it to match.
- **Relative paths only.** Nothing in the code should hardcode the repo name.
- **Org rules:** public repo (free-plan Pages), GitHub-authored Actions only,
  feature branches merge to `main`, merged branches auto-delete.

## Commands, deploy and accounts

- **Local folder:** `MGH-ED-Tools/motion-voting` (short name; the repo name stays
  `mgh-ed-motion-voting`). `../README.md` maps every ED tool.
- **Run locally:** `python3 -m http.server 8000`, then open http://localhost:8000
  (it talks to the live Firebase project, so don't open or close real motions).
- **Tests:** `cd tests && python3 -m unittest -v` (needs Playwright; see `tests/README.md`).
  `MV_BASE_URL=<site address>` runs them against another copy of the site (for example
  the live one after a deploy or a revert, `-p "test_smoke.py"`), still with Firebase
  stubbed. Run that from `main` after `git pull`: its first test fails until the site
  serves exactly this folder's release (pages, scripts, stylesheets, `version.txt`).
  On Alvin's Mac the test tools live outside iCloud in `~/.venvs/mgh-ed-tools`:
  `~/.venvs/mgh-ed-tools/bin/python -m unittest discover -s tests -v`.
- **Database rules tests:** `cd tests/rules && npm install && npm test` (Firestore emulator;
  needs Java). One file per topic (`rules.core`, `rules.results`, `rules.listeners`, ...),
  run one after another. `app-loader.mjs` lets them run the REAL page code (`js/db.js`)
  against the emulator, with Firebase swapped for the npm SDK (never the live project).
  `rules.listeners` checks every source each page reads is readable under these rules.
  `rules.writes` runs every console write (run-off, Edit details, Up/Down, Trash, Remove
  ballot, paste agenda, physicians, meeting details, projector, healBoard, ...) through the
  real `db.js` as Admin; its guard fails when an exported `db.js` function that writes is
  called in no `tests/rules` file, so a new write needs a test there. The browser tests'
  stub checks no write rules (it does refuse `undefined` values, as the real SDK does).
  `rules.frozen` breaks one thing at a time on saved, re-opened and re-voted motions, ballots
  and results: every refused write there has a twin without the bad part that must pass, so
  dropping any one check from `firestore.rules` fails a test. Keep that pattern for new
  refusals. `rules.version` checks the `rulesVersion` answer and runs the real
  `rulesNeedUpdate()` under older rules read from git (voting-19, voting-20, R9). Run after
  any change to `firestore.rules`.
- **GitHub Actions:** `.github/workflows/tests.yml` runs both sets (rules on the emulator,
  browser tests in Chromium) on every push to any branch and every pull request. Free on a
  public repo. Actions are pinned by commit hash; runner image `ubuntu-24.04`. A run on
  `main` is never cancelled by a later merge (a branch's older run is). Both jobs check
  out the whole history (`fetch-depth: 0`): `test_accounts` (the ED list never shrinks),
  `test_versions` (no version below one in history) and `rules.version` read git, and
  skip in a shallow clone.
  Required checks: `Database rules (Firestore emulator)` and `Browser tests (Playwright, Firebase stubbed)`.
  These are the two job names; a branch ruleset on `main` requires both to pass before a
  pull request merges, so renaming a job blocks every merge (`tests/test_ci.py` checks the
  names). Org admins (`MGH-ED-Admin`) may bypass it, so an emergency `git revert` pushed
  straight to `main` during a meeting is never held up by the 4 to 5 minutes the tests take.
  Pages keeps publishing from the branch (no Actions deploy) for the same reason.
- **Deploy the site:** push to `main`; GitHub Pages is live about a minute later. Rules
  first, then the page. Every update: `python3 tests/set_version.py --snapshot` before
  changing `js/` (it fetches `origin/main` itself, then records what the live release
  imports, every name a live module passes on with `export *` under the file that
  defines it, and the js/ file each page loads), then
  `python3 tests/set_version.py voting-N` (refuses a number not higher than the live one;
  writes `version.txt`, `js/version.js`, `<meta name="mv-version">` in each page and
  `?v=voting-N` on every module import and each page's script and stylesheet tags;
  `tests/test_versions.py` checks, and loads the live pages with this release's
  scripts). Open consoles, projectors and voting pages then say "A newer version is
  available. Reload." (`util.js watchRelease`; `version.js watchVersion` stays for the
  voting-20 pages that import it). Never remove an export in the release that stops using
  it (a cached module of the live release may still import it); a name passed on with
  `export *` stays in its own file for one release too. GitHub Pages ignores `?v=`, so a
  cached page of the live release can run this release's scripts for up to 10 minutes:
  page code must not assume a new element is in the page (check for null), and a page
  whose `mv-version` differs from its code says "This page is a mix of two versions.
  Reload." Pages are cached up to 10 minutes: check a deploy in a private window, or wait
  10 minutes.
- **Tag every rules publish** `rules-voting-<release>-<date>` (for example
  `rules-voting-21-2026-12-14`) on the commit whose `firestore.rules` was published, and
  push the tag; then run the workspace's `check-all.sh` (its "Voting: live rules match
  GitHub" line, once the workspace adds it). The older `rules-voting-R1` to `R9` tags are
  the upgrade steps 1 to 9 only: never publish them now (they refuse 39 of the 40 ED
  accounts and let ED read closed ballots again).
- **Rollback goes forward** (since voting-21): revert the merge on a branch, run
  `set_version.py --snapshot` and `set_version.py voting-N+1`, keep any export the live
  release imports (a harmless stub is fine) until `test_versions` passes, merge by PR,
  then reload open consoles and projectors. The version never goes down: a bare
  `git revert` fails CI, and open pages would not be told. An emergency revert pushed
  straight to `main` still publishes; follow it at once with the forward version.
  `git revert -m 1` goes through cleanly only for the newest release: every release
  rewrites every `?v=` line and the version files. For an older one, on a branch:
  `git revert -m 1 --no-commit <merge>`, take either side of any `?v=` line or version
  file (`set_version.py` rewrites them all), resolve real code by hand, then
  `set_version.py --snapshot` and `set_version.py voting-<one above live>`, and a PR.
  `test_versions` refuses a number below any already in history. Never undo by shrinking
  the ED account list (see the ED password below).
- **Firebase SDK version** lives in `js/db.js` (three imports) and `tests/base.py`, one
  x.y.z everywhere (`test_versions` checks); the browser harness, the rules loader and the
  stress-test loader refuse any other version, and CI asks gstatic that it exists.
- **Accounts:** repo owned by the `MichaelGarronHospital-ED` org (department login
  `MGH-ED-Admin`). Firebase project `ed-motion-voting-99b96` is owned by the Google
  account on MGHEmergencyDepartmentAdministration@tehn.ca (and a second Owner, named in the
  private mgh-ed-ops README, until another ED person is added). Free Spark plan. Publish rules with the Firebase tool
  pinned by `tests/rules/package-lock.json` (`cd tests/rules && npm install` first), from the
  repo root: `./tests/rules/node_modules/.bin/firebase deploy --only firestore:rules`
  (department login; `login` the same way). Never through `npx`: that runs whatever
  version npm has newest that day with the department login, outside the lockfile and
  Dependabot's 14-day wait. Live rules matched the repo on 2026-10-14. No other services
  or keys.

## Files

- `index.html` → voter view (loads `js/vote.js`).
- `screen.html` → the meeting screen for the projector (loads `js/screen.js`). Display
  only: turnout, quorum, timer, the saved result, the QR code. It reuses the browser's
  existing sign-in and never signs in over it (one sign-in per browser for every tab);
  signed out, it asks for the ED password only. Controls are in the console's Meeting
  tab and live in `config/screen`.
- `admin-9f4k2x7q.html` → the Admin console (loads `js/admin.js`). Admin-password-gated (Firebase sign-in).
  Its address is public (the dashboard, README and the repo's file list link it): the
  Admin password and the uid checks in `firestore.rules` are the only fences. Never
  rename the file to hide it: that hides nothing and breaks the chair's bookmarks and
  the dashboard link. All three pages carry `<meta name="robots" content="noindex">`.
  Its header ends with **Log out** (words, the ED tools' standard since voting-15; it was
  a lock icon): "Logging out…", waits for a save, asks first while a meeting is open
  (one sign-in per browser: the projector and voting pages go too) or details typed are
  not saved yet (voting-22), then the gate says "You are logged out." The `lock` icon now only means saved or frozen.
- **"Admin" is the word people see** (since step 11, Oct 2026; it was "Leadership"): the
  Admin password, the Admin console, Admin only. Code and data keep the old names: the
  account `leadership@mgh-ed-voting.invalid`, `LEADER_UID`, `isLeader`, `by: "leadership"`
  on attendance, and the hidden password-manager name "Leadership password" (phones saved
  the password under it). Keep "ED leadership" where it means the people. Don't rename
  the code names: a stored value or a cached page may still use them.
- `js/config.js` → Firebase config, `LEADER_UID` + `ED_UID` (the two shared accounts, by
  uid, the same as `firestore.rules`), `ED_ACCOUNTS` (the forty accounts the ED password opens), `LEADER_EMAIL_NEW` + `ED_EMAIL_NEW` (used only to sign in;
  the passwords live only in Firebase Auth), `ORG_NAME`.
- `js/roster.js` → the starting roster and GROUP1 / GROUP2 / COURTESY weight assignments.
  Changes made in the Admin console live in Firestore `config/roster` (`groups`, `added`, `removed`);
  `currentRoster()` in db.js is the list in use (roster.js + added − removed).
  The file is public (repo and site): names and lists only, never a reason for a
  category (shifts, status) or notes copied from a staff sheet. Tests never type a name
  from it: browser tests use `harness.GROUP1` etc., rules tests `rosterPerson` or made-up
  names (`tests/test_public_surface.py` checks, with no tracked spreadsheets or documents,
  no personal mail address, and the noindex tags).
- `js/db.js` → Firestore + Auth wiring and who is in which category. `js/count.js` → the
  counting itself (pure, no Firebase; re-exported by db.js). `js/board.js` → builds the
  voters' board and past results from the motions, and the field-path patch between two
  boards (pure).
- `js/vote.js` → the voter page. The console is `js/admin.js` (sign-in, tabs, listeners)
  plus one module per tab. Tabs, in the order of the work (UX pass, voting-12):
  **Meeting** (`admin-meeting.js`: pick or add, Start/End, Edit details, QR and link,
  attendance, projector, meetings in Trash; it also fills Results' "Records of this
  meeting"), **Physicians** (`admin-roster.js`; `data-tab="roster"`), **Motions**
  (`admin-motions.js`: Add form, agenda rows with a per-row More menu), **Results**
  (`admin-results.js`: the count, then "Who voted", the old Voters tab, sharing the one
  motion picker; then the meeting's records). The gear opens Settings (`admin-settings.js`:
  voting rules, change history; its Done button, or the gear again, returns to the tab you
  came from; also the header's name chip, your name for the change history). `records.js` → Excel and print, all or one meeting. They share state and redraw
  each other only through `admin-state.js`, so no module imports another. `admin-state.js`
  also holds the console's small controls: `infoButton` (the (i) button; text on hover,
  focus and tap, Escape closes; one `wireInfo` for the page), `iconBtn` (icon-only buttons
  always get `aria-label` and `title`) and `wireMenus` (`<details class="menu">` drop-downs).
  In the page, `data-icon` and `<span data-info>` are filled in by `admin.js`.
  `admin-state.js` also keeps what is typed and not saved yet (voting-22, G70: `setDraft`, `draftOf`,
  `clearDraft`, `hasDrafts`): the meeting's Edit details (`meeting:<id>`), a motion's
  Details (mover, seconder, notes: `row:<id>`), a new amendment (`amend:<id>`) and
  Attendance's Add someone (`att:<id>`) are recorded as they are typed, so a redraw from
  the stored values (a vote arriving, a tab switch, focus leaving) never drops them. The
  form is drawn from the draft, stays open (a Details fold too; open folds are kept
  through redraws anyway) and says "Not saved yet. Press Save details." A field typed
  back to what is stored is no longer a draft; Save details clears it. Log out asks
  first while there is one ("Details you typed are not saved yet.", focus on Stay), and
  so does closing the tab; once "Log out anyway" is chosen the reload that follows does
  not ask again (`leaving` in `admin.js`). A draft counts (`hasDrafts`) only while its
  form can still be reached, as each module says for its prefix (`draftReachable`): a
  motion not archived or in the Trash, a meeting not in the Trash, the Add amendment or
  Add someone form that is open for it. One moved to the Trash or replaced by another
  form is not asked about (restored, its typed words come back). While a field in the Motions list has focus the list is not
  redrawn, but each row's Open, Close, Re-open and Re-vote buttons follow the console's
  state in place, so a Close waiting for an opening to reach the server works as soon
  as it does.
  `js/util.js` → helpers shared by both pages (and the line icons), and since voting-21
  the version checks every page runs: `watchRelease` (another version on the site) and
  `sayIfMixedPage` (the page's `mv-version` differs from its code).
- `js/signin-guard.js` → every password screen's sign-in (voting-17): holds a device back
  after wrong tries (one shared account: a room's wrong passwords make Google pause
  sign-in for everyone, as on 2026-12-11), and keeps the device's failed sign-ins (time,
  page, code; never a password) to send to `signins` once it is signed in. Console:
  Settings, "Sign-in problems". Since voting-19 a saved password the browser filled in
  (`watchFilled`) goes to Google at most twice per device (the second to another account,
  for an odd one out); then no filled-in password is sent from that device until it signs
  in, even after a reload (typed by hand still goes). Saved passwords cannot be blocked:
  browsers ignore `autocomplete="off"` on password boxes.
- `tests/sim/` → sign-in stress test: the real sign-in code, 70 simulated people, a
  simulated Google (`node stress.mjs`; `--check` runs in CI). Run it after any change to
  `signin-guard.js` or `voterSignIn`.
- `js/xlsx.js` → dependency-free .xlsx writer behind the console's Export menu
  (identical copy in the hiring tool; keep the two the same).
- `firestore.rules` (locked-down, auth-gated). To roll back a bad publish, republish the
  previous version from Firebase console > Firestore > Rules (history), or `git revert`
  and deploy again. Never open the database to everyone. Never go below the rules the
  live page needs (its `RULES_NEEDED`): the console then says "needs a database update" on
  load. The last published rules are the newest `rules-voting-<release>-<date>` tag.
- `tests/` → headless behaviour tests (dev-only, never shipped). See its README.
- `CHANGES.md` → what changed and why, newest first.

## Rules of the road

- **The ED password opens forty accounts** (twenty since voting-17, forty since voting-20;
  ed@ and ed-1@ to ed-39@, uids `ed-pool-1` to `ed-pool-39`; `js/config.js` `ED_ACCOUNTS`, the same
  list in `firestore.rules` `isEdAccount`, the workspace's `role-accounts.json`
  `voting_ed_pool` and the dashboard's `passwords/config.js`; `tests/test_accounts.py`
  checks the voting copies). Google pauses an account after about 10 wrong passwords, per
  account; forty accounts and `voterSignIn`'s hand-over keep one person's wrong tries from
  locking out the room. A device keeps one account (`mv_ed_slot`); if it is paused or switched
  off it tries two others at random and skips, for 5 minutes, any that answered paused
  (`mv_ed_paused`); after a wrong password its next try goes to another account at random, and the same password may go there once (`signin-guard.js` blocks it after two accounts refuse it). Every one must have the ED password: change it only on the
  passwords page or with `set-passwords.py` (both set all forty); `add-ed-accounts.py` makes
  or repairs the thirty-nine. Never delete one. Adding more: the accounts must exist (the
  script) before a page that lists them goes live; a missing account reads as a wrong
  password. The rules may go first (a uid nobody can sign in as is harmless).
  **The account lists only grow** (`config.js`, the rules, `role-accounts.json`,
  `passwords/config.js`): a device signed in on a dropped account is asked for the ED
  password again, and a dropped account keeps the old password after the next password
  change while the rules may still let it in. To undo a release, undo its behaviour
  (revert or fix forward the code), never the lists; repair one misbehaving account with
  `add-ed-accounts.py --apply`. `tests/test_accounts.py` refuses a list shorter than any
  earlier one.
  Never put back rules older than a release that added accounts (voting-17, voting-20)
  while its page is live: roll the page back first. Since voting-21 a page whose ED sign-in
  the database refuses moves the device to ed@ (`leaveRefusedAccount`, listed by every
  rules version) before asking again, and from the second refusal in a tab says the
  database needs an update (`mv_ed_refused`, cleared by the first board from the server).
- **Voter messages for refused or silent writes (voting-21).** A refused vote or "Check my
  recorded vote" reads the motion once (`pollStatusNow`) and, if it closed, says so instead
  of "tell leadership". `isLimit` (code resource-exhausted, the free daily limit) is
  checked before `classify` and says "finish on paper" (`LIMIT_MSG`). "No connection" for
  60 s while `siteAnswers()` (a no-cache fetch of version.txt, no database read) succeeds
  becomes `DB_SILENT_MSG` on phones, the projector and the console.
- **A role is known by uid, never by email.** Rules (`isAccount`) and pages (`isMember`,
  `isLeader` in `js/db.js`) compare `uid` with `LEADER_UID` / `ED_UID`; emails are only for
  `signInWithEmailAndPassword`. `tests/test_accounts.py` keeps config and rules equal and
  refuses any `.email ===` check in page code. `signInAs` signs in with the `.invalid`
  emails (`*_EMAIL_NEW`; step 9's old/new fallback is gone since step 10) and accepts only
  the pinned uid. The old emails are gone from the code since step 11. **Never delete a role
  account** (a new one has a new uid).
- **Weights:** GROUP1 = 1 pt, GROUP2 = ½ pt, COURTESY = 0. A motion passes when
  weighted *In favour* > weighted *Against*; abstentions count toward quorum only.
  Quorum = 50% of eligible voters, computed automatically. These are `LEGACY_RULE` in
  `count.js` and the defaults. The Admin console can change them in **Settings** (points per
  vote 0 to 1, quorum %, default pass rule "more in favour" or "two-thirds of points cast",
  tie wording, how long the change history is kept: at least 7 years); saved in
  `config/settings`, checked by the rules (R3). Each motion keeps a copy of the rules it
  opened with (`rule`), and any motion without one is counted with `LEGACY_RULE`, never
  with later settings. A draft follows today's settings with its own pass rule.
- **No proxy votes** (Alvin's decision, Oct 2026): nothing in the data, rules or screens.
- **Write-ins** are kept in `config/roster.writeins` (gathered at close and catch-up), so
  the Physicians tab's "Write-ins to review" card survives a reload. "Update the list by
  pasting" previews every change (`count.js parseRoster`) and removes nobody unless
  ticked. Every roster change writes a `roster`, `roster-bulk` or `writein` log entry.
  A phone's saved name is checked against the list from the server (`checkMe` in
  `vote.js`, voting-21): a write-in Admin has since added becomes the listed name; one
  marked "Not a physician" is told so, with a "Find my name" button (never cleared: a real
  non-physician would only type it again); a new one sees "ED leadership will review it".
- **Results are saved once, at close, and never change** (`polls/{id}.result`). Close
  has two steps: `closeMotion` freezes the motion (the rules then refuse every ballot
  write), then `saveResult` counts the ballots read from the server and saves inside a
  transaction. Screens and records show the saved result for closed motions. Motions
  closed before this existed are saved by the console's catch-up on sign-in, exactly as
  they showed, and checked for the write-in quorum bug (flagged with `quorumNote`).
- **Re-open needs a reason** and a saved result first: the result moves to
  `priorResults`, the frozen categories go into the change log. Ballots of a closed
  motion are locked (no Remove), and a motion is deleted only from the Trash.
- **Sign-in problem reports (`signins/`)**: written only by a signed-in ED or Admin device
  about its own earlier failures (`at`, `acct`, `lines`, `device`; bounded plain text);
  Admin reads; nobody edits or deletes. A claim, like a ballot (HONEST LIMITS).
- **Change log (`log/`)**: open, close, catch-up, re-open, permanent delete and removing
  a ballot (`remove-vote`, with whose vote and what it said; voting-21) write an entry in
  the same batch or transaction. Admin only; never edited.
- **Phones read two small documents, and no ballot but their own while it is open**
  (voting, "Check my recorded vote"). `config/live` (the board: what
  is open and this meeting's results) and `config/roster`; past results are one read of
  `config/history` on a tap. "You voted" comes from the phone's own record
  (`ed_receipts`). Since voting-21 a phone also listens to its own ballot, only while that
  motion is open and the phone holds a receipt for it (`onOwnBallot`, compared by
  `count.js ownBallotState`): it says when Admin removed the vote, another phone changed
  it, or another phone also voted under the name. Snapshots from the cache or during its
  own vote are ignored; a refusal only stops the watch (never a sign-out). Coming back to
  the page (visible again, back online) reads `config/live` once (`getLiveOnce`, at most
  every 5 s, 8 s timeout); used only if the listener said nothing meanwhile. An answer
  that comes after the 8 s still clears "No connection", and so does a vote the server
  confirms (it reads `config/live` again): after a reconnect the listener says nothing
  while the board is unchanged (fix round 6).
  Both documents are built from the motions alone (`board.js`), patched
  by field path inside every action that changes them (`boardPatch`), and written whole
  only by `healBoard` (on console load, "Save result now", and "Fix it"; never while
  writes are pending; at most every 30 s). Since voting-22 `healBoard` builds from the
  motions and meetings read from the server just then (never this laptop's list, which
  may be a step behind another laptop's Open) and writes, in a transaction, only if the
  board's `changedAt` did not move while it read; otherwise it writes nothing and returns
  "moved" ("The board changed on another laptop. Check again in a moment."). A console
  never rewrites the board on its own: if it is out of date for 10 s it shows "Fix it".
  **A laptop a step behind never undoes another's change (voting-22, G13).** Open,
  Re-open, Archive and Trash are transactions that read the server first (`db.js
  boardTx`): the motion must still have the status this console saw (why `changed`), and
  Open and Re-open refuse while the board names another motion still open on the server
  (why `other-open`; a board naming a motion already closed is no reason). Offline they
  fail at once instead of waiting to land later, and of two laptops pressing Open at
  once only one wins. The rules back this: an open motion is never archived, nor moved to
  the Trash once it has a vote, and a draft or closed motion opens only while the board,
  as it was before the write, names no other motion still open (`noOtherOpen`). The
  console says "No connection" whenever its motions come from the cache after loading.
  Settings' Save is a transaction that refuses (why `settings-moved`) when the saved
  rules changed since the form was filled (its `updatedAt`), and says "Still loading"
  before they arrive. Wording edits, Unarchive, Restore, agenda moves, meetings, re-vote
  and run-off stay batches. Phones and the projector skip a results entry with no
  `text` (a part-entry a laptop a step behind can leave). Never put a server time inside an
  array (Firestore refuses it): `results` is a map keyed by motion id. Phones have no
  fallback: until the console first creates `config/live`, nothing is open for them.
- **Sending a vote (voting-21, `vote.js` submit).** A tap shows at once: the tile gets
  `sending` and `aria-busy`, with "Sending your vote... keep this page open." The tiles
  stay live, so a correction works. **Last tap wins**: every tap is numbered and
  `castVote(..., { isLatest })` makes an older send give up ("superseded") before and after
  its read and on every retry (the page's part is pinned by
  `test_a_first_tap_that_lands_late_never_replaces_the_second`). A send the rules refused tries up to twice more from a fresh
  read, because an older send, or the same name on another device, changed the ballot first
  (`rules.sending`, `rules.contention`); a closed motion refuses every time. A database that
  gave up under the room's votes ("aborted", "failed-precondition": `isBusy` in db.js) says
  "Not sent: many people are voting at once. Wait a few seconds and tap again.", never "No
  connection"; the console's `actionFailed` says the database is busy. The receipt follows the newest tap the server
  confirmed; only the newest tap shows a message or toast. No answer in 15 s and no
  answer to the check: "Not confirmed yet" (never "not sent": the send keeps trying, and if
  it lands it counts, receipt and lock included). **Messages belong to a motion**
  (`voteMsg.pollId`): under another motion they name theirs ("Motion 1 closed before your
  vote reached it..."). `ed_attempts` (pollId -> late or unknown, last 50) keeps the outcome
  for that motion's result card; a receipt replaces it; "unknown" also sets `ed_bound`. A
  new motion drawn where another's tiles were (within 5 s) holds its tiles 1.5 s under "New
  motion"; toasts and the "Recorded" line name the motion. The voter toast sits at the top
  (`toast-top`) and no toast takes taps (`pointer-events: none`). **The sign-in token is
  checked before every transaction** (`runTx` in `db.js`, 8 s): Firebase SDK 12.19.0 can
  hang a transaction for good if the token refresh fails inside it (a device waking with no
  Wi-Fi yet), so the action fails as "no connection" instead. A Close still waiting after
  the second "Still waiting" also offers "Reload this page".
- **Re-vote** is the normal way to contest a saved result: a draft copy linked both
  ways (`revoteOf`, `supersededBy`), with a reason voters see. The copy (and a run-off)
  goes right after the original (`order` + 0.5), into another meeting last at the main
  level (`agendaEnd`); the copy never carries a `number`. Re-open is for "closed by
  mistake".
- **Amendments are voted before their motion** (voting-22, console prompts only).
  `count.js passedAmendments` (amendments with a saved "pass", not trashed or replaced;
  for a re-vote copy also the original's that passed after it opened) drives the
  "An amendment to this motion passed" hint (Motions row, Results draft card) and Open's
  question "Is its change already in this motion's wording?". Opening an amendment of an
  open motion, or any close-to-open, says the closed motion's result is saved; an
  amendment passed (or re-opened) after its motion was voted points to Re-vote.
- **Agenda numbers are kept** (voting-21, `count.js agendaOrder`). Once a motion opens,
  the number saved then (`number`, written by `openPoll`) is its number everywhere, for
  good: console rows and questions, phones, the projector, voters' earlier results,
  "Amendment to motion N", Excel and print. A motion that has not opened, but has an
  opened amendment, keeps that amendment's number cut to its own level (3a gives 3).
  Every saved number in a meeting, Trash and Archived included, is reserved. Drafts are
  numbered in agenda order: each takes the next number at its level that no motion holds
  and no earlier row shows, so a draft may skip a number or show out of sequence (1, 3,
  2). An archived draft has no number (and is left out of the meeting's records).
  Older data with one number saved twice keeps it for the first on the agenda; the
  console's catch-up (`db.js saveMissingNumbers`, `count.js numbersToSave`, after the
  results catch-up, behind the load gate, never with writes pending) saves the number
  shown for such a motion and for an opened motion with none, in one batch with a
  `catch-up` log entry. **Every caller of `agendaOrder` / `agendaNumbers` must pass the
  meeting's full list, Trash and Archived included**: without them a reserved number
  would go to a draft. Nothing about numbering is refused: Up/Down, Trash, Restore (always
  in its old place) and re-votes change no number shown. One rule remains, and it is about
  where results belong: a group (a motion and its amendments, Trash included) with a
  motion opened or voted in a meeting never moves to another meeting (`moveToMeeting`
  refuses, why `voted`; the More menu does not offer it; `count.js groupOpened`). A
  moved draft leaves any number behind (`deleteField`); a motion voted before meetings
  (Earlier motions) moved in gets its number saved there. Trash of a voted motion asks
  first ("Number N stays reserved for it"); a permanent delete frees the number (the
  purge log keeps it).
- **Meetings** (`meetings/{id}`: title, date as local text YYYY-MM-DD, planned / open /
  closed, chair, notes). Motions carry `meetingId`; agenda numbers (1, 2, 2a, 2a.1) come
  from `order` and `amends` (`count.js agendaOrder`, kept as above) and are saved as
  `number` when a motion opens. The board shows the open meeting, else the one that ended
  last (never a trashed or archived one). One meeting open at a time; End meeting closes
  the open motion with its result first. **The one open meeting is checked against the
  server** (voting-22, G97): Start, Resume and an Open that starts its meeting are
  transactions that read the board (`db.js refuseOtherMeeting`); if it names another
  meeting still open on the server they refuse before writing (why `meeting-open`,
  "Another meeting is still open. End it first."), so two laptops never leave two
  meetings open. A board a step behind (naming a meeting already ended) is no reason to
  refuse. Start fails at once offline, as Close does. **End and Trash read the meeting on
  the server too** (voting-22, G70): End meeting leaves a meeting another laptop already
  ended as it is (its `endedAt` and the change history do not change; `endMeeting`
  returns false), Start leaves one already started or ended (`startMeeting` returns false;
  only Resume opens an ended meeting again), and an open meeting never goes to the Trash
  (`setMeetingDeleted` refuses with why `meeting-open`, from the console's list and again
  in the transaction: "End the meeting first."). End and Trash, like Start, fail at once
  offline; Restore is one write as before. While someone types in Edit details the
  Meeting card's status, Start or End and Trash are redrawn in place (the fields are not),
  and Start, End and Trash look at the meeting again when pressed: if another laptop
  changed it, they say so ("This meeting was started on another laptop.") instead of
  acting. The Meeting tab names every open
  meeting when two or more are open (older pages, leftovers). **Resume meeting**
  (`resumeMeeting`): a meeting that started and ended today and is not in the Trash can be opened
  again after a question (an End pressed by mistake or too early), ending any other open
  meeting first as Start does; it keeps its first `startedAt`, clears `endedAt`, logs
  "Meeting resumed", and phones get check-in back. An earlier day's meeting is never
  offered. **A vote left open past its meeting** (opened before today and more than 8
  hours ago, `admin-state.js voteLeftOpenAt`) keeps taking votes from anyone with the ED
  password: a line at the top of every tab says since when, Who voted adds "Last change"
  (the ballot's `lastAt`, the server's time) so a late vote can be removed before Close,
  and Start, Open and Add motion name that vote with the day it opened before ending its
  meeting. Nothing counts only the votes before a time (that would change how votes are
  counted). Motion rows and those questions show the day with a time that was not today
  (`count.js dayTime`; `clockTime` stays as it is for the modules that import it). "Delete meeting permanently" works only from the
  Trash: motions first, the meeting last, so running it again finishes a half-done delete.
  Motions made before meetings stay under "Earlier motions" and can be moved in.
  **Trashing a meeting hides its motions with it** (voting-22, G20), except one still
  open, which stays under "Earlier motions" with Close and "Its meeting is in the Trash".
  The motions are not written: Restore brings them all back as they were. The confirm and
  the Meetings in Trash row count them; Open and Re-open refuse a motion whose meeting is
  in the Trash ("Restore the meeting first"), and the Results picker leaves them out.
  Stored and compared dates are Toronto dates (`count.js localDate`, `ED_TIME_ZONE`),
  whatever the device's zone (voting-22): past results, the board's day, today's
  meeting, "Earlier motions" and file names agree on every laptop; times on screen are
  the device's own. Change history and sign-in problem lines always show the year.
  **The console's meeting on screen follows the date** (voting-21, `selectedMeeting`):
  this laptop's pick (`pinMeeting`, kept for that day only), else the open one, else a
  planned one dated today, else one that ended today, else the next planned one, else the
  latest. New meeting does not pick itself while another is open; End keeps the ended
  meeting on screen. Every write into a meeting asks first through `confirmMeetingDate`
  (ended, planned for another day, or still open from an earlier day); a new motion after
  an ended earlier meeting goes into today's meeting (made for it). A main motion can be
  moved to another meeting (More menu) unless its group was opened or voted in its
  meeting (above). An open motion before its first vote (opened by mistake) goes to the
  Trash and back to a draft in the same write (`db.js trashPoll`, a transaction, fix
  round 10): a motion is never left open in the Trash, where the next Open or End meeting
  would close it with a result nobody voted and Restore would put the vote back on
  phones. It keeps its `number`, so that number is not handed on. A first vote that lands
  meanwhile refuses it (why `voted`). One an older console left open in the Trash with no
  vote comes back from Restore as a draft, and Open, Re-open and End meeting make it a
  draft first (`admin.js draftTrashedOpen`) instead of closing it. **An open motion with
  a vote cannot go to the Trash; close it first** (voting-22, G20): no Delete on its row,
  `trashPoll` refuses (why `voted`), `purgePoll` refuses any open motion (why `open`), and
  the rules never let a write leave a motion open in the Trash (`openInTrash`: no Trash
  while open, no Open or Re-open while in the Trash; one an older page left so can still
  be closed, restored or edited). Such a leftover shows in the Trash as "Still open" with
  Close and no Delete permanently, Open and Re-open name it ("A motion in the Trash is
  still open"), and a meeting holding one is not trashed. Delete of a motion refuses while
  one of its amendments is being voted, so nothing in the group goes. Amendments go to the
  Trash before their motion, deepest first, so none stands alone as a motion on the way.
  **The projector shows the last closed motion's verdict only while that motion is
  visible** (`board.js buildBoard`, voting-22): `lastClosedId` is the motion closed last,
  Trash and Archived included, or null when that one is hidden, so the projector waits
  (QR code) and never puts up the motion before it as the latest; phones drop the "Latest
  result" tag the same way. `closeMotion` writes null for a motion closed in the Trash.
  Trash and Archive of a saved result ask first and say when the projector goes back to
  the QR code. Known limit: once that motion is deleted permanently, the board falls back
  to the one before (nothing remembers the newer close).
  Archived and Trash rows show the saved number and meeting. Console toasts stay up as
  long as it takes to read them (`util.js toastMs`: about 2 s for a short one, up to
  12 s). Up/Down steps over an archived motion (fix round 11: it keeps its place and
  number); Archive takes the motion's amendments with it in one write, after asking, and
  refuses while one is open; Unarchive offers to bring them back, and an amendment whose
  motion is archived is not unarchived alone (one left behind by an older console names
  its archived motion on its row). The meeting's Excel gives a draft no Opened time, as
  the console does (a motion put back to a draft keeps its `openedAt`). **"Still open
  from an earlier day"** goes by when the meeting started, never by its date
  (`admin-state.js leftOpenFrom`): started before today and more than 8 hours ago. A
  meeting dated yesterday but started today, or one running past midnight, is the live
  meeting. Opening a motion in a meeting left open moves its whole group to today's
  meeting when nothing in it was opened (`moveToMeeting(..., { draftsOnly: true })`,
  `count.js draftsToMove`: whole group or nothing); a group with a motion opened or voted
  there opens in the earlier meeting, after one question, so its results stay together.
  An amendment that moved on without its motion (older data) is a main motion of its new
  agenda: Add, paste, Move to a meeting and Up/Down put it on the main level, so nothing
  added later goes before it (`count.js agendaEnd`). Ending a meeting left open says
  first when a vote in it is open (`STALE_ASK`): ending closes that vote and saves its
  result.
- **Questions and elections** (`kind: "choice"`, `style` question or election, `options`
  [{id, label}], `optionIds`, `seats`, `threshold` plurality or majority). A ballot has
  `choice` "pick" (with `picks`, in option order) or "abstain" (empty picks); a motion
  ballot never has picks (R6). Each pick adds the voter's points; winners are the top
  `seats` with points; a tie only when an option outside the winners equals the last
  winner; 0 points never wins; "more than half" (one pick) can end in a run-off of the
  top two (`runoffMotion`, logged as "runoff"). Options lock once voting starts.
  On the phone, one pick is one tap. With several picks (voting-21) the tiles and
  Abstain only choose and Submit vote sends; ticks not yet sent are marked "Not sent"
  and a bar at the bottom of the screen says so and names what is recorded; the ballot
  is locked while a send is on its way. The ticks are a draft (`draft` in `vote.js`)
  that belongs to one motion and one name: Switch voter or Not you? starts the next
  person with nothing ticked.
- **Attendance, remote and receipts are claims, not proof** (everyone shares the ED
  password). A check-in (`meetings/{m}/attendance/{slug}`: in the room or remote) is one
  optional tap while the meeting is open (R7) and never needed to vote; the Admin console can
  add or remove someone. Only Admin can take a name off attendance: the phone's Change
  offers In the room, Remote or Keep as is (no Skip there), and after Skip the phone keeps a
  "Not checked in. Check in" line. While a motion is open the check-in card sits under the
  ballot, so it never moves the vote tiles. `checkIn` is a transaction (voting-21): offline
  it fails at once and is never queued. A vote receipt (`count.js receiptCode`: the motion, the name,
  what was recorded and how many times it changed) shows what was recorded under a
  name, not who tapped; the Admin console shows the same code from the stored ballot, so nothing
  extra is stored. Since voting-21 a phone keeps a receipt and a check-in per motion (or
  meeting) AND per name (`bySlug` in `ed_receipts` and `ed_checkin`; the top level stays the
  newest, in the old shape, for a tab of the previous release; read through `receiptFor` and
  `checkInOf`), so on a shared phone the next person's vote never hides the first one's.
  A result card with no receipt under the name on screen says "This phone sent no vote
  under your name" when another name on the phone voted (never which name).
  "Not you?" after a check-in asks first: the check-in stays, tell the chair. There are no
  proxy votes. Say these limits plainly; HONEST LIMITS in `firestore.rules` lists them.
- **The projector never shows the for and against split** unless the Admin console ticks "Show
  the live count", and never a verdict before the result is saved (or, with an Admin
  sign-in only, counted once after 30 s; with the ED password it waits). Its timer never
  closes a vote.
- **The console waits for its data (the load gate).** No change in the console runs
  until roster, settings, motions and meetings have each arrived from the server: not
  only saving a result, Open and Close, but every meeting action (Save details, Trash,
  Restore, Delete permanently, Add meeting) and every new motion or pasted agenda
  (voting-22; before it, a Restore in the first seconds rebuilt the voters' screen from
  an empty list). Their buttons stay off until then, and `assertLoaded()` in `db.js`
  (called by `withBoard`, `healBoard`, `writeHistory`, `purgeMeeting`, `createMeeting`,
  `addPoll`, `addPolls`) refuses with `why: "loading"` on a page that declared a gate;
  the voter page, the projector and the rules tests declare none, so it does nothing
  there. The Meeting card says "Loading meetings and motions…" (never "Add your first
  meeting" before the server has said there are none), and an unsaved count (Results,
  Who voted, the projector) says "Counting votes" until the list of who votes has
  arrived (`R.rosterKnown`, `db.js rosterKnown`). After 15 s the banner says the
  connection is slow, or "No connection" only when the browser reports being offline.
  Every wait has a plain message for refused, offline and timeout (no bare
  "Loading"). A page newer than the published rules says it "needs a database update"
  (`DB_UPDATE_MSG`): on load, and after any refusal, `rulesNeedUpdate()` reads the change
  log and gets `rulesVersion/<RULES_NEEDED>` (`js/config.js`); the rules answer that only
  for numbers up to their own, so rules not yet published or rolled back show the banner
  even when the Admin account can still read everything.
- **A lost answer is not a failure (voting-22, G59).** A change can land on the server
  while its answer is lost (Wi-Fi drops, the laptop roams); Firebase then sends a batch
  again (the rules refuse the copy: its change-log entry already exists) or runs a
  transaction again (that run sees its own change: Open says "changed", Close "already
  closed"). Before the console says an action failed, it looks for that action's log
  entry on the server (`db.js commitLogged` for batches, `loggedTx` for transactions:
  the entry's id is made once on the laptop and every run writes the same one, so a run
  again never adds a second entry). A batch or transaction is all or nothing, so if the
  entry is there the action worked. Every write that logs goes through one of the two.
  Start and End meeting (transactions since G70) find the meeting already started or
  ended on the run after a lost answer: `ownMeetingTx` checks the log entry, so this
  laptop is told "Meeting started." or "Meeting ended.", not "on another laptop". Trash
  writes nothing when the meeting is already in the Trash, so it never logs twice.
  `saveResult` refused because another save of the same result won returns "skipped";
  the console runs one save per motion (`admin.js runSave`): Try again, Save result now
  and the retry join a save still running, and after 20 s the sheet says "Still saving"
  and later how it ended (End meeting does not wait for it). A motion found already
  closed (another laptop, or this one's lost answer) is the goal reached: its result is
  saved and End meeting, Open and Start carry on. "Not closed: no connection" waits for
  Try again or Cancel inside the same action, so Try again finishes it; a cancelled or
  failed close says what did not happen ("The meeting was not ended."). End meeting
  waits for an Open or Re-open from this laptop still on its way (`openingDone`), so it
  never ends the meeting with that vote left open. Re-vote and Run-off refused because
  another laptop re-opened or replaced the motion say so (why `reopened`, `replaced`);
  "needs a database update" only when `rulesNeedUpdate()` says so.
- **Rules first, then the page.** Each upgrade step's rules are published before its page
  is merged, and are written so the previous page still works with them. One exception,
  voting-14 (closed ballots Admin only): a rule that takes a read away goes the other way,
  page first, because an older projector page treated the refusal as a sign-out.
  A release whose page needs a rules change raises the number in the rules'
  `rulesVersion` match and `RULES_NEEDED` in `js/config.js` (both 22 since voting-22),
  the rules first.
- **All asset paths are relative**: never hardcode `/mgh-ed-motion-voting/`, so
  the app keeps working wherever it's served.
- **Firestore rules are the source of truth for access.** If you change data
  shape in `db.js`, change `firestore.rules` and its tests with it: the rules
  accept only the exact ballot shape `castVote` writes, so a new ballot field is
  refused until the rules allow it. Roll back by republishing the previous rules
  version (Firebase console history) or `git revert`, never by opening the database.
- **The voter page redraws `#app` on every board or roster change** (voting-21): a redraw
  that changes nothing is skipped, the name picker is drawn once and then only its list and
  meeting line change (what is typed stays), the amendment fold stays open, and focus is
  restored without scrolling (or lands on the heading, never the page body). Nothing inside
  `#app` is a live region (`role=alert`, `role=status`, `aria-live`): it would be read again
  on each redraw. Each message is said once, when it is new, through `announce` /
  `notify` in `vote.js` (the `#sr-say` line outside `#app`); the voter page's toast is
  hidden from screen readers so nothing is read twice. Names in the picker are buttons.
- **The console's redraws wait for the mouse** (voting-22, `admin-state.js holdable`).
  Listener redraws go through `R.*`, at most once per frame (`admin.js soon`). While a
  click is pressed (`pointerdown` to `pointerup`, at most 3 s) they wait and run once
  right after it, so a click on Close voting or End meeting is never lost to a vote
  arriving. Who voted (with the count above it) and the Physicians tab also wait while
  the mouse is in them and moved in the last 1.5 s (at most 10 s): a new ballot or
  write-in never moves the row being aimed at. Remove a vote names the person and the
  vote; a category tap shows at once and its toast names the person. A redraw that
  would draw the same thing is skipped (`renderMotions`, `renderMeeting`, the Results
  picker, `setBanner`, a live region), and past the first vote a vote count going up
  does not redraw the Motions or Meeting tab or recheck the board. Redraws from a
  listener or an answer go through `R.*`, never a module's own render function, or they
  would not wait; a click's own handler may draw at once.
- **Everything stored is shown as text.** Ballot fields are typed by voters, so any
  value put into `innerHTML` goes through `escapeHtml` (js/util.js). Both pages
  also carry a Content-Security-Policy `<meta>`: a new script host or Firebase
  service has to be added there, and inline scripts and `onclick=` handlers are blocked.
- Duplicate votes are **flagged, not blocked** (a genuine vote change must still
  work); write-ins land at 0 weight with a *NEW* tag until the Admin console assigns one.
  **One name per phone** (voting-21): a tap on a name asks "Vote as <Name>?" first (only
  "Yes, that's me" sets it, and the ballot's tiles then wait 0.7 s, so a double tap on
  Yes never votes; `holdTiles`, without "New motion"). For 0.5 s after the question
  appears, taps on Yes, on the name list and on the write-in Continue are ignored
  (`justAsked`, by the clock): the question pushes the list down about two rows, and the
  second tap of a double tap would otherwise answer it or ask about the name above. No
  `aria-disabled` (a screen reader would read Yes as dimmed); `data-wait` on Yes only tells
  the tests when the wait is over. After a vote the phone is locked to that name; "Switch voter"
  says the vote already cast stays counted and to tell the chair if it was not theirs, and
  keeps the device id (`ed_session_id`). Neither Not you? nor Switch voter works while a
  vote is sending, and every tab follows the phone's name (`storage`, `pageshow`,
  `visibilitychange`; a tab whose name moved sends nothing). Back to a name this phone
  voted under on the open motion, the vote shows again and the phone is locked to it.
  The console checks one phone (device id) under 2+ names across the whole meeting, its
  ballots and check-ins (`count.js sharedDevices`): "Same phone as" in Who voted (counted
  in "to review"; closed motions' ballots read once and kept), on the Attendance card,
  and a column in the meeting's Excel (the print says how many).
  The rules *cannot* enforce one-ballot-per-person: every voter signs in as the
  same ED account, so anyone with the ED password can write any name's ballot.
  That is the accepted trade-off; the limits are spelled out under **HONEST
  LIMITS** at the bottom of `firestore.rules`. Voting is not secret: while a motion
  is open everyone with the ED password can read its names and choices, and Admin
  always can, so never call it anonymous. **Closed ballots are Admin only**
  (voting-14): the rules refuse ED reads of a motion that is not open, so phones and an
  ED projector never count a late result themselves (they wait for the saved one),
  "Check my recorded vote" is offered only while the motion is open (after close the
  voter shows the receipt code to Admin), and a refused ballot listener on the
  projector is not a sign-out (`ballotsFailed` in `screen.js`).
- **Never show a verdict before that motion's ballots have arrived.** An empty
  tally scores as "NO QUORUM", so painting it early announces a wrong outcome on
  a shared screen. Both results views and the CSV export gate on a `loaded` flag
  fed by the first snapshot; `tests/` pins this.
- **The Admin console and voters must agree on what is open.** Voters only see motions
  that are neither archived nor deleted, so the console's live-motion filter uses
  the *same* predicate and `openPoll` unarchives what it opens. A motion that is
  `open` but `archived` is invisible to voters; don't reintroduce that state.
- **`voteCount` is the distinct-voter counter**, not a ballot log: it drives the
  edit lock and the purge confirmation, so anything that removes a ballot must
  bring it down too. `clearVote` takes the count down with `increment(-1)`, reading only
  the ballot, so the room's votes never block a removal (voting-21); the floor at 0 comes
  from the console's copy of the motion (`knownPolls`), and a motion it has not heard of
  is read as before. Remove shows "Removing…" with its X off until the answer.
- **Names are keyed by `slugify(name)`**, so two people whose names slugify
  identically would share one ballot. Checked clean today across all 75 names;
  the console's Add refuses a name whose slug is already listed.
- **Closed results never move.** Closing freezes every category into the motion
  (`lockedGroups`), including write-ins who were given a category (they count toward
  quorum while it is open), and saves the result. Removing hides a physician (no vote on
  open or future motions); it never deletes. A phone whose saved name is no longer listed
  is asked to pick again, and loses its lock if it was that name's (voting-21). The voter's
  name list waits for `config/roster` from the server (`onRosterOverrides` `meta`): the
  built-in list alone may hold a removed name and miss an added one.
