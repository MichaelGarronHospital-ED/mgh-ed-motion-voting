# Changes — Motion Voting

Running log of what changed and why, newest first.

---

## Log out on the voting page (voting-24, Dec 2026)

Page only: no rules change (`RULES_NEEDED` stays 23).

- The voting page has **Log out** at the top right, on the name list and the ballot,
  like every ED tool. It says "Logging out…", waits a few seconds for a vote or check-in
  still on its way, and asks first (focus on Stay) only if something would be lost: a
  vote or check-in that has not arrived, or an Admin sign-in in the same browser (the
  console and projector would log out too). Then the password screen says "You are
  logged out."
- It ends the sign-in only. The name, the lock after voting and the receipts stay on
  the phone, so logging out and back in never lets one phone vote under a second name.
  That is still **Switch voter**, which Admin sees.
- Tests: `tests/test_voter_logout.py`.

---

## Names, counts you can trust, and safer sign-in (voting-23, Dec 2026)

Rules first, then the page. The rules accept a sign-in report labelled Admin password
only from the Admin account, and a report holds at most 30 failures (what a device
keeps). They answer `rulesVersion/N` up to 23. The live voting-22 page already obeys
both, so it keeps working under them. Tag the publish `rules-voting-23-<date>`.

This release also carries the serious fixes first planned for voting-24 and voting-25
(a wrong or lost result, a blocked vote, exposed data). Their smaller wording and
layout items are left for later.

**Names**
- Accents, titles, commas and order no longer make two people: "Hélène Côté",
  "Helene Cote", "Dr. Côté, Hélène" are one person. The phone's search matches each
  word, and a name that only looks like a listed one asks "Is this you?". Before, a
  physician could vote under a new name worth 0 points.
- The console refuses a name already listed however it is written, asks before adding
  a look-alike, and the Write-ins card offers "Same person as". A removed physician who
  comes back keeps their old category.
- Write-ins have one status each; a category tap adds them properly, and Full plus Half
  equals the eligible count everywhere. A write-in given a category before this release
  is still found.
- Paste a list reads CSV, the exported roster file, notes columns, titles and
  credentials, and asks "same person?" about near matches before anything is removed.
- Name boxes no longer autocorrect, and a page translator leaves names and wording as
  written. Names the database cannot take are refused at once with a plain reason.

**Results and records**
- A run-off includes everyone tied for second place.
- A vote that arrives in the last second is saved at the points it had when voting
  stopped; changing a category during a vote asks first.
- The pass rule resets after each Add, and a motion from before motions had their own
  rule is counted the way its screens always said ("more in favour").
- Re-open works only while the motion's own meeting is open, so a later meeting never
  changes an earlier meeting's count or minutes. Printed minutes show a re-open.
- Records, the meeting Excel and Print stop with a message when the laptop is offline or
  a list cannot be read, instead of leaving out ballots, attendance or history. Every
  record uses the saved result. The meeting Excel has a Roster sheet for a paper count,
  and every download with names says to clear it from a shared computer.
- Receipts have a two-part code (the first part is the old code), and "Check my
  recorded vote" also checks the picks.
- Every motion is on the agenda, however deep an amendment; the board check sees every
  motion. Elections refuse an Abstain option and a candidate typed twice; an option
  named "No vote" in a question is a real answer.

**The console**
- Every question appears in the console's own box (a browser can block pop-ups). A
  double tap does one thing; Close below quorum and End meeting ask first.
- Settings lists what Save will change and refuses blanks. Results wording for quorum is
  the same everywhere ("Quorum met: 30 voted, 24 needed").
- Log out lists what it would leave behind, waits for saves, and never sticks.
- The Results tab follows the motion just opened; the picker groups by meeting.
- A "Not saved" line stays until that same item saves.
- Sign-in problem reports show when failures happened and which ED account refused,
  with paging, and show only known reasons.

**Sign-in and startup**
- A password two ED accounts refused is not sent again from that device for 5 minutes,
  and the phone says why. The device id survives more browsers. The voting page no
  longer loads an unused Google helper that could stall iPhones, and a slow start says
  what to do.

Checks: 866 browser tests, 252 rules tests, the sign-in stress test (10 seeds) and the
Admin sign-in stress test all pass.

---

## Two laptops, slow answers and typed details (voting-22, Dec 2026)

Rules first, then the page. The rules refuse three things: opening a motion while the
voters' board shows another motion still open, archiving an open motion, and moving an
open motion that has a vote to the Trash. A write never leaves a motion both open and in
the Trash. They answer `rulesVersion/N` up to 22. The live voting-21 console never makes
the refused writes (its Open closes the open motion first; its Trash of an open motion
with no vote makes it a draft, which still passes), so it keeps working under them. Tag
the publish `rules-voting-22-<date>`.

**A laptop a step behind never undoes another laptop's change**
- Open, Re-open, Archive, Trash, Start meeting, Resume meeting, Fix it and Settings
  read the server first, in one transaction. If another laptop opened a motion or a
  meeting, changed this motion, or saved the voting rules in the meantime, the console
  says so and changes nothing ("Not opened: another laptop has a motion open. Close it
  first."). Each of these refuses at once when offline, so it is never saved up to land
  later. The console shows "No connection" whenever its lists come from the cache.
- Fix it rebuilds the voters' board from the server, not from this laptop's list, and
  stands down if the board changes while it reads.
- Phones and the projector never show a result entry with no text.

**A lost answer is not a failure**
- When a save's answer is lost and the change did land, the console says it worked.
  Close that finds the motion already closed saves its result and carries on. "Not
  closed: no connection" waits for Try again or Cancel, so End meeting, Open and Start
  finish or say what did not happen. One save per motion at a time; a slow save says
  "Still saving: the connection is slow. Keep this page open."
- A re-vote or run-off on a motion another laptop re-opened says so plainly.
- End meeting pressed right after Open waits for the Open to finish.

**Meetings**
- **Resume meeting** for a meeting ended by mistake today (not for an earlier day's
  meeting). Start and Resume check the server for another open meeting. Times from
  another day show the day ("Fri, Dec 11, 7:40 PM").
- A motion in a meeting moved to the Trash, but still open, is listed as "Still open"
  with Close. The meeting Trash question counts its motions. The projector never falls
  back to an older result.
- No Delete on an open motion that has a vote: Close is the way out. Trash or Archive
  of a saved result asks first.

**The console waits for its data and keeps what you type**
- Every change waits until the meetings and motions have arrived ("Still loading the
  meetings and motions."). A slow start never offers "Add your first meeting". Counts
  wait for the list of who votes, so a quorum is never worked out from the built-in list.
- Mover, Seconder, Notes, a new amendment's wording and a meeting's details are kept as
  you type, through redraws, until Save or Cancel ("Not saved yet. Press Save details.").
  Log out and closing the tab ask once if something typed is not saved.
- Lists do not redraw under the mouse while you aim at a button. Remove a vote names the
  vote ("Remove <name>'s vote (Against)?"); a category tap shows at once.

**Dates and amendments**
- Dates are Toronto dates on every device; history lines show the year.
- Open on a draft whose amendment passed asks whether the change is already in the
  wording. Opening an amendment while its main motion is open says that motion closes
  with a saved result. Re-open of an amendment whose main motion was voted asks first.

Moved to voting-23: double-tap guards on console buttons, the console's dialogs and
toasts, the Settings form save, the Log out safety checks and the Results tab motion
picker (groups G19, G71, G75, G56, G69 of the December review).

---

## Sending votes, meetings by date, kept agenda numbers (voting-21, Dec 2026)

Rules first, then the page. The rules add `remove-vote` to the change log's actions and
answer `rulesVersion/N` for N up to 21; nothing is taken away, so the live voting-20 page
keeps working under them. Tag the publish `rules-voting-21-<date>`.

**Voters' phones**
- **A tapped vote shows at once** ("Sending your vote... keep this page open.") and the
  last tap wins, so a quick correction is what is stored. No answer in 15 s says "Not
  confirmed yet" (the send keeps trying), never "not sent". When the whole room votes at
  once the phone says so ("many people are voting at once"), not "No connection", and a
  change refused because the ballot moved first tries again from a fresh read.
- **Messages belong to their motion**: a vote that reached a closed motion names it
  ("Motion 1 closed before your vote reached it. It was not counted."), and its result
  card keeps the note. A motion opened right after another holds its tiles 1.5 s under
  "New motion". Toasts name the motion, sit at the top and never block a tap.
- **One name per phone**: a tap on a name asks "Vote as <Name>?" (a double tap never
  answers it, and never votes). Switch voter says the vote already cast stays counted.
  The name cannot change while a vote is sending, every tab follows the phone's name, and
  a shared phone keeps each person's receipt and check-in.
- **The phone watches its own ballot while the motion is open** and says if Admin removed
  it, another device changed it, or another phone also voted under the name. It reads no
  one else's ballot. Coming back to the page reads the board once.
- **The saved name is checked against the list**: a removed or re-spelled name is asked
  to pick again; a write-in Admin added votes as the listed name. The name list waits for
  the server's list instead of showing the built-in one.
- Elections with several picks: ticks are marked "Not sent" until Submit vote, and the
  next person on a shared phone starts with nothing ticked.
- Check-in sits under the ballot, so it never moves the tiles. Skip can be undone; Change
  offers "Keep as is"; a check-in with no signal fails at once and is never queued.
- Wording: "You have not voted on this yet"; a re-vote or run-off says earlier votes do
  not carry over; "Latest result" first; a background tab's title says "Vote open".
- Redraws keep a typed name, an open amendment fold and the focus. Screen readers hear
  each message once, from one line outside the redrawn part; names are buttons.
- The database's free daily limit says "finish on paper". A minute of "No connection"
  while the site answers says the database is not answering (projector and console too).

**Projector**: the same database messages; a refused ED sign-in moves to another account
before asking for the password, and from the second refusal says the database needs an
update. Every page carries its version (`mv-version`): the voting page now also says when
a newer one is out, and a cached page running other code says "a mix of two versions".

**Console: meetings by date**
- The meeting on screen follows the date: today's pick, else the open one, else today's
  planned or ended one, else the next planned one. New meeting no longer replaces the open
  one; End keeps the ended one on screen; Start and End cannot be pressed twice.
- Adding, pasting, opening, starting or adding attendance asks first when the meeting has
  ended, is dated another day, or is "Still open from" an earlier day (by when it
  started, not its date). A new motion after an ended earlier meeting goes into today's.
- A motion can move to another meeting (More menu) unless its group was opened or voted
  where it is. A re-vote never goes into a meeting planned for a later day.

**Console: agenda numbers are kept**
- Once a motion opens, its saved number shows everywhere (rows, phones, projector,
  earlier results, "Amendment to motion N", Excel, print), whatever happens to the agenda.
  Every saved number in a meeting, Trash and Archived included, is reserved; motions not
  yet opened take the next free number, so an agenda may skip or read 1, 3, 2.
- Nothing about numbering is refused (earlier rounds of this release refused Up/Down,
  Trash, Restore and Move; that is gone). Up/Down always moves, Restore puts a motion back
  in its place, a re-vote copy goes right after the original.
- Archived drafts have no number and are left out of the Excel and print.
- On first sign-in the console saves the number shown for an opened motion that has
  none, or the second of a number saved twice, with a "catch-up" log entry. Old meetings
  may show the numbers they were voted under again: re-download the Excel of any meeting
  whose agenda changed after a vote.

**Console: Results, Trash, Archive**
- Remove ballot names the person, reads only that ballot (so it works during the opening
  rush), shows "Removing...", and is logged as "Vote removed".
- "Same phone as <name>" now looks across the whole meeting (ballots and check-ins): in
  Who voted, on the Attendance card and in the Excel. A reason to ask, not proof.
- Trash on an open motion with no vote makes it a draft in the Trash. Trash of a voted
  motion asks first and keeps its number reserved. Amendments go before their motion.
- Archive takes a motion's amendments with it; Up/Down steps over archived motions.
- "Needs a database update" now shows on load whenever the live rules are older than the
  page (the `rulesVersion` check). Long toasts stay up long enough to read. A Close still
  waiting also offers "Reload this page".

**Sign-in**: the sign-in token is checked before every transaction, so a device waking
with no Wi-Fi says "no connection" instead of hanging. The ED account list only grows
(a test refuses a shorter one).

**Tests, CI and tooling**
- `.nojekyll`: Pages copies the files as they are. Rules are published with the Firebase
  tool pinned by `tests/rules/package-lock.json`, never `npx`. The docs say never to
  rename the repo, the org or the old account.
- `set_version.py`: the snapshot fetches `origin/main` itself and follows `export *`;
  the version only goes up, so a rollback ships forward as the next number. One Firebase
  version everywhere, checked to exist.
- The test stub refuses an `undefined` value as Firestore does. New rules tests run every
  console write through the real `db.js` (`rules.writes`), break saved motions one check
  at a time (`rules.frozen`), and cover `rulesVersion`, sending and contention.
  `test_count` pins the counting rules.
- CI checks out the whole history, never cancels a run on `main`, and its two job names
  are the required checks. The smoke set first checks the site serves this folder.
- Public surface: noindex on every page, a neutral roster header, made-up names in
  tests, and a check that keeps spreadsheets, documents and personal addresses out.

## Forty ED accounts (voting-20, Dec 2026)

Rules and page. Alvin's decision (2026-12-12), from the voting-19 stress test.

- **The ED password now opens forty accounts**: ed@ and ed-1@ to ed-39@
  (`mgh-ed-voting.invalid`, uids `ed-pool-1` to `ed-pool-39`), up from twenty. Under the
  harsher guess at Google's limits, twenty accounts still let someone get locked out in 5
  of 30 simulated meetings the day after a password change (18 in 30 when everyone arrives
  at once); forty locked nobody out in any. Nothing else changes: a device still keeps one
  account and hands over to two others picked at random.
- Order of release: the rules first (they accept the new uids, harmless before the
  accounts exist), then the accounts (`add-ed-accounts.py --apply`, which sets the ED
  password on each and proves it signs in), then this page. A page listing an account
  that does not exist yet would tell some phones their right password is wrong.
- The cost: an outsider guessing the ED password gets about twice as many tries a day
  before Google pauses every account, so keep the ED password long (three or more random
  words); and a password change now sets forty accounts (the passwords page and
  `set-passwords.py` do it).

## A refused saved password goes once; sign-in stress test (voting-19, Dec 2026)

Page only: rules unchanged.

- **Stress test** (`tests/sim`, also in GitHub Actions): 70 simulated people sign in with
  the real page code against a simulated Google. Before voting-17 (one account, no guard)
  most of the room was locked out in every kind of meeting; with voting-18 nobody was,
  under the limits we measured. It also showed that phones filling in an old saved
  password were about half of the wrong tries the day after a password change.
- **A saved password the phone fills in goes to Google at most twice per phone**, not
  twice per page load: once, then once to the next ED account (the first may be the odd
  one out: refused by one account, a right saved password must still get in; review of
  this change). Refused twice, the device sends no filled-in password again until it has
  signed in, even after a reload, and says: "Your phone filled in a saved password, and it was refused before: it is
  probably an old one. Clear the box and type the ED password by hand." Typed by hand, a
  password goes as before. The page tells filled from typed the way browsers mark it
  (`:autofill`, and an input event without a typing `inputType`; `watchFilled` in
  `signin-guard.js`); only the time is kept, never the password. Voting page, projector
  and Admin console.
- In the stress test the gain is small (people rarely reload in the model): it stops the
  worst case, a phone reloaded again and again with an old saved password. What decides
  the worst case is the number of accounts: under the harsher guess at Google's limits,
  the day after a change, 5 meetings in 30 had someone locked out (18 in 30 when everyone
  arrives within 20 s); with 40 accounts none did (`node stress.mjs --pool 40`). Under the
  limits we measured, 20 accounts lock nobody out.
- Not done: blocking saved passwords outright. Safari and Chrome ignore
  `autocomplete="off"` on password boxes by design; the only way round it (a text box
  drawn as dots) would have screen readers read the password aloud and the keyboard learn
  it.
- Known limit, shown by the stress test: a browser that refuses storage, reloaded before
  every try, skips every wait; five people doing that for 20 minutes pause most of the
  twenty accounts. Nobody was locked out under the measured limits, but the last people
  waited up to 15 minutes. Only Google's own limits can stop that.

## Spare ED accounts picked at random; projector keeps what is typed (voting-18, Dec 2026)

Page only: rules unchanged. From an independent review of voting-17 (2026-12-12).

- **Spare accounts at random.** When a device's ED account is paused, `voterSignIn` now
  tries two others picked at random, not the next two in the list. Always using k+1 and
  k+2 piled one device's tries onto the same neighbours (a persistent wrong-typer could
  pause three in a row and lock out about 1 phone in 20) and gave k+1 twice its share of
  phones.
- **Paused accounts are left alone.** A device remembers for 5 minutes which accounts
  answered "paused" (`mv_ed_paused`) and skips them; each extra try can make a pause longer.
  A switched-off account (`auth/user-disabled`) is handed over the same way.
- **After a wrong password, the next try goes to another account** picked at random. One
  person's wrong tries are shared out over the twenty rather than all landing on one, and an
  account that somehow lost the ED password costs that device one try, not every try: the
  same password, typed again, goes once to the new account (`signin-guard.js` remembers
  which accounts refused it; two accounts, or the Admin account, and it is wrong).
- **"Paused" wins the message.** If any account tried answered "paused", that is what the
  phone says (with its 5-minute wait), not the last account's answer. `user-not-found` now
  means a missing account (hand over), never a wrong password.
- **A refused password is sent at most once more** from a page (refused twice, by any
  accounts, it is not sent again). In one browser with two pages open each page may send
  it once more; the shared wait still slows them.
- **Storage refused** (Safari "Block All Cookies", some in-app browsers): the voting page
  used to stop loading. It now keeps the name in memory and works; the name is asked each
  visit.
- **Projector:** signed out, its password screen is no longer redrawn every second while
  a timer runs (it emptied the box and lost the message).
- Wording: "many wrong tries pause sign-in" (no longer "for everyone").

## One person's wrong passwords no longer lock out the room (voting-17, Dec 2026)

Accounts first (`add-ed-accounts.py` in the workspace), then the rules, then the page: the
rules accept the twenty ED accounts and add the `signins` collection.

- **Twenty ED accounts.** Google pauses an account after about 10 wrong passwords in a row,
  and the pause is per account, not per network (tested 2026-12-12 with two throwaway
  accounts: 11 wrong tries paused one in 5 seconds, its right password was refused, and the
  other still signed in from the same Mac; left alone, the pause lifted within 4 minutes).
  The ED password now opens any of twenty accounts (`js/config.js` `ED_ACCOUNTS`: ed@ and
  ed-1@ to ed-19@, uids `ed-pool-1` to 19, chosen when made, so the rules list them).
  Each device picks one at random and keeps it (`mv_ed_slot`). If Google has paused it,
  `voterSignIn` tries up to two others with the same password and keeps the one that
  works; a wrong password is still answered "wrong" by the first account that is not
  paused. Phones already signed in stay on ed@. The Admin password stays one account.
  The passwords page and `set-passwords.py` change all twenty together. Twenty, not one per doctor (about 70): each
  password change signs in to every account, and much more than that risks Google pausing
  the device doing the change part way.

- **What happened on 2026-12-11** (Google Cloud's request counts for the sign-in service;
  Firebase keeps no sign-in log on the free plan): from 10:38 to 11:39 am about 120
  sign-ins were refused and about 15 worked, all on the one shared ED account. After 10:56
  none worked, though about 80 more were tried. That is Google pausing sign-in
  (auth/too-many-requests) after a pile of wrong passwords; a phone not yet signed in, on
  LTE too, could not get in. Phones already signed in were not affected. The key's address
  check was not involved (no 403s).
- **Fewer wrong tries reach Google** (`js/signin-guard.js`, on the voting page, the
  projector and the Admin console): a password Google refused as wrong is not sent again
  from that page (Safari offers to save a password before it knows it was wrong, then fills
  it in again); from the 2nd wrong try in a row the device waits 5 s, then 15 s, then 60 s
  ("Wait 12 s" on the button) and says to check the password with the chair, since many
  wrong tries pause sign-in for everyone; after "too many tries" it waits 5 minutes. Kept
  per account in localStorage, so a reload or the other page does not skip a wait. The
  ED password and the Admin password count separately.
- **Sign-in problem reports:** each device keeps its last 30 failed sign-ins (time, page,
  Firebase's code; never a password or a name) and sends them to `signins` once it is
  signed in. Admin only; never edited. The console's Settings shows them in plain words
  ("Voting page: 2 x wrong password, 1 x paused, too many tries", with the phone and
  browser). A device that never gets in sends nothing; RUNBOOK says how to read Google's
  counts, which see every try.
- The "too many tries" message now says the pause can come from the whole room and that
  each try can make it longer.

---

## Clearer sign-in errors (voting-16, Dec 2026)

Page only; the rules do not change.

- **Why:** a phone on LTE could not sign in and showed "Couldn't sign in. Check your
  connection and try again." That message covered every failure except a wrong password,
  including Firebase pausing sign-in after too many tries (a whole carrier or hospital
  network can share one address), so nobody could tell what had gone wrong.
- **Now** `signInErrorText` (db.js) names the cause and what to do, and ends with
  Firebase's error code, for example "(auth/too-many-requests)", so a screenshot says
  which failure it was: too many tries (wait 30 minutes, type it once), can't reach the
  sign-in service (signal, open in Safari or Chrome, content blockers, iCloud Private
  Relay), sign-in switched off, browser won't keep the sign-in, or anything else (try
  again, send a screenshot). A wrong password reads as before.
- On the voting page, the projector and the Admin console. `isWrongPassword` is still
  exported (the live release imports it).

---

## Log out (voting-15, Oct 2026)

The ED tools' Log out standard (2026-10-19). Page only; the rules do not change.

- **Admin console:** the grey lock icon at the top right is now a "Log out" button in
  words (blue, `ed-btn ed-btn-plain`), still the last item in the header. On a tap it
  reads "Logging out…" and is disabled, waits for a result being saved ("Saving the
  result first..."), and goes back to the Admin password screen, which says "You are
  logged out." in grey (once; a later reload of that screen does not repeat it).
- **A meeting is open:** it asks first, in the console's own dialog: "Log out?" / "A
  meeting is open. Logging out also logs out the projector screen and any voting page
  open in this browser." with **Log out anyway** and **Stay** (Stay has the focus, so
  Enter keeps you logged in, and puts the button back). One sign-in per browser is why.
- **Phones (320 to 430 px):** the name chip gives way first so Log out always fits on one
  line: it shrinks, and below 360 px shows only its person icon (the name is still read
  out) and the ED badge is hidden, so "Logging out…" fits too. The brand words and the Export word were already hidden at 430 px and below. The
  header no longer runs past the edge of a 320 px screen (it did a little with the lock
  icon, and would have by about 80 px with the words).
- **Wording:** "logged out" where people read about this: the projector's "This screen is
  logged out. Ask ED leadership, or enter the ED password." and the console's "You were
  logged out. Please log in again." (after the database refused a sign-in). The Continue
  button, the hidden password-manager name ("Leadership password") and every code name
  (`leaderSignOut`, `isLeader`, `LEADER_UID`) are unchanged.
- **The lock icon** now means only "saved / frozen" (Results). It stays in `util.js`.
- **No change, on purpose:** the voter page's "Switch voter" / "Not you?" (changes the
  person, not the sign-in) and the projector, which has no Log out (it follows the
  browser's sign-in).

Tests: `test_logout.py` (the words and place, one line at 320/390/430/1280 px, the
"Logging out…" wait for a save, the meeting-open dialog with Stay and Log out anyway, no
dialog for a planned meeting, the gate's "You are logged out." once and not on a first
visit); the projector and refused-sign-in wording updated.

## Closed ballots are Admin only (voting-14, Oct 2026)

Until now anyone with the ED password could read every ballot, names and choices, of
every motion, past ones included (no screen showed them, but the database allowed it).
Now, once a motion closes, only Admin can. Everyone still sees the saved result, which
is counted once at close and never changes (since R1).

- **Rules:** a ballot is readable by Admin always, and by the ED account only while its
  motion is open. While open nothing changes: voting reads the voter's own ballot, and the
  projector counts turnout (and the live count if Admin turns it on). A re-opened motion is
  readable again while it is open. Not a secret ballot: Admin sees names (V9 stays declined).
- **Check my recorded vote** is now on the ballot while the motion is open (where a wrong
  record can still be fixed by voting again), not on the closed result. After close the
  result card keeps the receipt code and says to show it to ED leadership (the Admin
  console's Who voted list shows the same code). A new vote clears an earlier check.
- **A vote that times out just as the motion closes** no longer says "not sent": the
  phone's own check is refused once closed, so it says "Voting closed before this phone
  heard back. Your vote may have been counted. Ask leadership to check under your name."
- **A late result:** phones and an ED projector no longer count a closed motion from its
  ballots after 30 seconds; they wait for the saved result and after 30 seconds say "The
  result will appear when leadership's laptop saves it." An Admin sign-in still counts it.
- **The projector is not signed out** when its open motion's ballots are refused (the close
  can reach it before the board says so): it stops listening and keeps the screen.
- **Not taken back:** a copy read while the motion was open (the projector, a phone that
  voted) stays where it was read. The rule stops new reads after the close.
- **Tests:** the test stand-in for Firebase now refuses ED reads of a motion's ballots
  unless it is open, as the rules do, so no ED page can come to depend on them.

Order: this page first, then the rules (an older projector page would show "signed out" on
the refusal). Reload the meeting-room projector before the next meeting.

Tests: rules (new `rules.privacy`: ED reads open ballots, not closed, draft or missing
ones; Admin reads all; re-open; a live listener across a close), browser (the ED phone
and projector wait without reading ballots, the refused-ballots screen stays signed in,
the receipt check while open, the closed receipt card).

## Upkeep (voting-13, Oct 2026)

Nothing about how voting works changed.

- **Firebase 10.12.2 to 12.19.0** (the newest 12.x; 13.0 came out 2026-10-07 and is too
  new). Only `js/db.js` imports Firebase, and every function it uses is unchanged between
  the two. The rules tests run the real `db.js` on the new version; the three pages were
  loaded with the real files from gstatic.com, without errors.
- **Keyboard focus shows in Windows high contrast.** The focus ring is a box shadow, which
  high-contrast mode removes. `outline: none` is now `outline: 2px solid transparent`:
  invisible normally, drawn in the system colour in high contrast (`css/ed-ui.css`, the
  same change in every tool's copy, and `css/styles.css`).
- **Test tools:** the rules tests use firebase 12.19.0, @firebase/rules-unit-testing 5 and
  firebase-tools 15, with npm overrides for `@grpc/grpc-js` (Firebase pins an old one, which
  is why GitHub's automatic security fix kept failing) and `uuid`. Two warnings remain, both
  inside firebase-tools and dev-only: `braces` (no fixed version exists yet) and
  `@opentelemetry/core` (needs a major version firebase-tools has not adopted).
- **Monthly Dependabot check** (`.github/dependabot.yml`): the workflow's actions and the
  two sets of test tools, one grouped pull request each.

## A simpler Admin console (voting-12, UX pass, Oct 2026)

Alvin asked for the console to be "as minimal and simple as possible, anyone can pick it
up". Only how it looks changed: every gate, confirm, saved result, change-log entry and
rule works exactly as before, and nothing stored changed.

- **Tabs in the order of the work:** Meeting, Physicians, Motions, Results. The old Voters
  tab is now **Who voted**, at the bottom of Results, using the same motion picker.
  **Records of this meeting** (Excel, Print) moved from Meeting to the bottom of Results.
- **Header:** a name chip ("Add your name" until you save one) replaces the big "Your name
  for the change history" card and the second name field in Settings. Same storage, same
  change-log name. Export has a download icon; Settings and Lock are icons with hover text.
- **Explanations behind (i) buttons:** long grey sentences moved behind small (i) buttons
  next to what they explain (hover, keyboard or tap; Escape or a tap elsewhere closes).
- **Meeting:** one Start or End button; title, date, chair, notes, check-in and "Move
  meeting to Trash" sit behind **Edit details**. A smaller QR code with the link beside it.
  Attendance hides when check-in is off and nobody checked in.
- **Physicians:** one line of counts (meanings and totals behind (i)), a filter box,
  **Add physician** and **Paste a list** open inline. The table is Name, Category, and a
  remove icon (the Category text and Points columns are gone). A long Removed list folds.
- **Motions:** **Add a motion** opens the form (open by default only on an empty agenda),
  with Paste an agenda inside it. Each row shows only what is needed now (Open and Edit,
  Close and Live results, or Results); Re-open, Re-vote, Add amendment, Archive and Delete
  are under the row's More (three dots) menu. Up and Down are arrow icons; the lock line
  is a lock icon with hover text.
- **Results:** an eye button on the result card hides the live count (for the projector).
  The footer shows write-ins and flagged only when there are some, and the pass rule is
  behind (i). The "nothing could have changed" catch-up note no longer shows.
- **Who voted:** Name, Category, Vote, Remove (Submissions only when someone is flagged).
  The Weight and Receipt columns are gone; the receipt code is the vote's hover text. The
  CSV and Excel files keep every column, receipts included. The line under the heading
  shows only what needs a look (to review, write-ins).
- **Settings** has its own heading and a **Done** button (or the gear again) that goes back
  to the tab you came from. "Points per vote" keeps its range on an (i).
- **Empty states:** the very first visit shows one step, "Add your first meeting" (the QR
  and projector appear once there is a meeting or a motion). Motions shows just the Add form
  until there is something to list. Results says "No results yet" in one line, a draft shows
  "Not open yet" with Open voting (never a verdict), and the records card appears once the
  meeting has a motion. Zero counts ("Checked in: 0", "0" on an empty agenda) are gone.
- The Results picker reads "Motion: The open motion, or the latest one".
- **Receipts on an iPad:** tap a vote in Who voted to show its receipt code under it (tap
  again to hide); the hover text stays on a laptop.
- **Keyboard and screen readers:** a row's More menu is a plain list of buttons; after an
  action (or a cancelled confirm) focus goes back to the three-dot button, and the menu
  closes when focus leaves it. Live redraws on Results keep keyboard focus and a tapped-open
  (i). The name chip is read out as "Your name for the change history: <name>", and text
  typed there without Save is dropped when it closes.
- Attendance stays (with "Add someone") while a meeting is open, even with check-in off.
- "Records of this meeting" follows the motion picked on Results. The Add form opens again
  for another empty meeting. The Physicians tab shows write-ins to review as a small badge.

---

## "Leadership" is now "Admin" (voting step 11, Oct 2026)

Alvin's decision (2026-10-18): the shared password and access level called "Leadership"
is now called "Admin" in every word people see. Nothing else changes.

- The console says **Admin console** and asks for the **Admin password** (heading, label,
  help text, browser tab title). The voters' wait message says "Voting starts once the
  Admin console has been opened." Someone added to attendance in the console shows as
  "added in the Admin console" (on the Meeting tab and in the Excel file).
- Words that mean the department's leaders as people stay, for example "Please tell
  leadership" and "Time is up. Leadership will close the vote."
- Not changed: the account email (`leadership@mgh-ed-voting.invalid`), the uids, the rules,
  everything stored (attendance still saves `by: "leadership"`), code names (`LEADER_UID`,
  `isLeader`), file names and addresses. The page's hidden name for password managers
  stays "Leadership password", so passwords phones already saved keep matching. Nobody is
  signed out and nobody types anything new: the password itself is the same.
- README, CLAUDE.md and the tests' notes say "Admin" too. Earlier entries below keep the
  old word, as history.

**Also in this update: the cleanup steps 8 and 10 planned for "the next update".**

- The old account emails (`*@ed-motion-voting.app`, `LEADER_EMAIL` and `ED_EMAIL`) are
  gone from `js/config.js`. Nothing has used them since step 10, and the live step-10
  files do not import them. The names in use (`LEADER_EMAIL_NEW`, `ED_EMAIL_NEW`) stay,
  because the live release imports them.
- The two old reading functions kept from the step-8 cleanup (`onOpenPolls`,
  `getClosedPollsOnce` in `js/db.js`) are gone too. No page has used them since then.
- Tests that checked "the right account with its old email stays in" now use another
  made-up email instead, so they still prove the pages and rules go by uid, never by email.

No rules change. After the update: check in a private window, or wait 10 minutes.

Tests: 235 browser tests (1 new: the console says "Admin" and never "Leadership" in any
word people see; the attendance card and the meeting's Excel file checked for the new
words), 131 rules tests (unchanged).

---

## Sign in with the new account emails only (voting step 10)

Cleanup after the account email move. Merge this **a few weeks after the emails were
changed** (`migrate-emails.py --apply`), not in the window: until then step 9 already
signs in with whichever email the account has.

- The voting page, the projector and the console sign in with
  `ed@mgh-ed-voting.invalid` and `leadership@mgh-ed-voting.invalid` only. The step-9
  fallback (try the email that last worked, then the other) is gone. Only the account's
  own uid is accepted, as before. The passwords are the same, and nobody is asked to sign
  in again by this update.
- The old emails stay in `js/config.js` for one more release (unused), so a cached step-9
  file still loads. Remove them in the next update.

No rules change. After the update: check in a private window, or wait 10 minutes.

Tests: 234 browser tests (the step-9 fallback tests replaced by six for signing in after the move), 131 rules tests (every test now signs in with the new
emails; the old emails are still let in by uid).

---

## Accounts are known by uid, not email (voting step 9, Oct 2026)

A safety change, the first half of moving the two account emails off a domain nobody
owns (`ed-motion-voting.app`: anyone could buy it and reset a password) to addresses that
can never be registered (`*.mgh-ed-voting.invalid`).

- **The rules and the pages now recognise the ED and Leadership accounts by their uid**
  (the account's fixed id), not by their email. A uid never changes, so the rules and the
  pages stay right before, during and after the email change (Firebase itself still asks
  each device for the password once after the change). Someone who made a new account
  with a freed old email would get a different uid and nothing else.
- Only a password sign-in counts (the rules also check the sign-in method).
- **The right password works before, during and after the email change, with no page
  update in the window.** The voting page, the projector and the console sign in with the
  email that last worked on this device (the old one on a new device); only if that is
  refused do they try the other email, once, at the moment Continue is tapped. So a
  password screen left open across the change, or a page still in the browser's cache,
  works too. Only the account's own uid is accepted. A wrong password still shows one
  "Incorrect password". The device remembers only "old" or "new", never an email or a
  password.
- **After the change, every phone and the console ask for the password once** (changing
  an account's email signs every device out): voters type the ED password, the console
  the Leadership password. Then it is back to normal.
- **The site's files now carry the version** (`?v=voting-9` on every module and
  stylesheet), so a browser never mixes a cached old file with a new one, which could
  leave the console blank for up to 10 minutes. Names older pages still use (such as
  `LEADER_EMAIL`) stay for one more release.
- Never delete either account: a new one has a new uid, which the rules and pages refuse.
- How to change the passwords now points to the ED tools passwords page.
- Tests only: the test stand-in for Firebase sign-in now answers a moment later, as
  Firebase does, and knows which emails the accounts have, so the move can be tested.

**Publish the rules before merging this page** (the step-8 page works with them, since
it signs in to the same two accounts).

After the update: check in a private window, or wait 10 minutes.

Tests: 240 browser tests (23 new), 131 rules tests (9 new: the right uid with the old or the
new email is let in; the right email with another uid, a non-password sign-in, or the ED
account acting as Leadership is refused).

---

## Phones read only the board (voting upgrade cleanup, Oct 2026)

Merge this only after the earlier steps are live **and** leadership has opened the
console once, so `config/live` and `config/history` exist (check: Firebase console >
Firestore > config has both documents, or the phones' Results tab shows results).

- Phones no longer fall back to reading the motions when the voters' board or past
  results are missing. Before the board exists, a phone says "Voting starts once
  leadership's console has been opened."
- A result that is late to save is still counted once by the phone after 30 seconds.
- The two old reading functions stay in `js/db.js` for one more release (unused), so a
  phone that still has the previous voting page in its cache does not fail to load.
  Remove them in the next update.

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console and projector tab.

No rules change. Tests: 217 browser tests (fallback tests replaced), 122 rules tests
(the two fallback reads removed from the list of what phones read).

## Check-in, remote, vote receipts (voting upgrade step 7, Oct 2026)

- **Check-in:** while a meeting is open, phones ask once "Where are you joining from?
  In the room / Remote" (or Skip). It is never needed to vote, and can be changed later.
  Settings has "Check-in at meetings"; each meeting has "Ask phones to check in".
- **Meeting tab → Attendance:** how many checked in (in the room, remote), the list,
  **Add someone** (for example "Present, did not use a phone") and **Remove** for a
  mistake (both in the change history). The projector shows "Checked in: 31 (in the room
  25, remote 6)" before voting starts. The Voters tab shows "Remote" next to those names.
- **Vote receipts:** after each vote a phone shows "Recorded: In favour. Receipt 7F3KQ.
  12:04." The Voters tab, the CSV and the meeting's Excel show the same code for that
  ballot (worked out from the stored ballot; nothing extra is saved). After a motion
  closes, a voter can tap **Check my recorded vote**: "It matches this phone's receipt",
  or "It does not match. Please tell leadership."
- The meeting's Excel now has check-ins in the Meeting and Attendance sheets (people who
  voted without checking in are listed as "Voted, did not check in"), and remote and
  receipt columns in Ballots.
- If a vote gets no answer within 15 seconds, the phone checks once what is recorded
  under the name: if the vote landed, it shows the receipt as normal instead of "not sent".
- **No proxy votes** (Alvin's decision): nothing about proxies was built.
- What these mean: a check-in or a receipt records what someone said or what was recorded
  under a name. Everyone shares the ED password, so neither proves who tapped.

**Publish the rules before merging this page** (they allow a phone's check-in only while
the meeting is open, under its own name, with nothing else). With the old rules the
console's Attendance card says "needs a database update" and phones say "Check-in is
not available yet."; votes are not affected.

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console and projector tab.

Tests: 217 browser tests (13 new), 124 rules tests (10 new).

## Questions and elections (voting upgrade step 6, Oct 2026)

- **Add a motion → Type:** Motion, **Question** or **Election**. A question has 2 to 20
  options and "How many can each person pick?"; for one pick, the winner needs "Most
  points" or "More than half of the points". An election has candidates and seats (fewer
  than the candidates). Options, seats and type lock once voting starts.
- **Voters** see one large tile per option plus Abstain. Picking one: a tap is the vote.
  Picking more: tap to choose, "Pick up to 2. You picked 1.", then **Submit vote**;
  changing picks later works until it closes.
- **Counting:** each pick adds the voter's points (full, half or none) to that option.
  Winners are the options with the most points, up to the seats; an option with no points
  never wins; a tie is reported ("Tie for the last seat: Dr A and Dr C"), never broken.
  "No option has more than half. Dr B leads." offers **Run-off with the top two** (a new
  linked question; the first one stays on record).
- Results, the projector, the Voters tab, the Excel files and the printouts show ranked
  bars with points and votes for each option.

**Publish the rules before merging this page** (they accept question and election
ballots and check their shape). With the old rules a question vote is refused with
"Your vote could not be recorded. Please tell leadership."; motions are unaffected.
**Once a question or election exists, never roll back to an earlier page.**

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console and projector tab.

Tests: 204 browser tests (16 new), 114 rules tests (9 new, with the real vote code for
one and several picks).

## A meeting screen for the projector (voting upgrade step 5, Oct 2026)

- **New page `screen.html`**, opened from the Meeting tab ("Open the projector screen").
  Before a vote: the meeting's name and a large QR code ("Scan to vote. You need the ED
  password."). While a motion is open: its number and wording, how many eligible
  voters have voted, quorum progress ("7 more needed"), and an optional timer. After it
  closes: the saved result, with the time it closed.
- **It never shows how the vote is going** (for and against) unless leadership ticks
  "Show the live count", and never a verdict before the result is saved.
- **It never signs anyone out:** it uses the browser's existing sign-in; signed out, it
  asks for the ED password only (never the Leadership one), so a shared room computer
  never holds the Leadership password.
- Console **Projector** card: show or hide the QR code, show the live count, timer 1, 2
  or 5 minutes, Stop. The timer never closes the vote. Results tab: **Hide the live count
  on this screen** for when the console itself is projected (this laptop only).

No new database rules. Phones do not read the projector's settings.

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console tab. The projector screen also says "A newer version is available. Reload." after
later updates.

Tests: 188 browser tests (15 new). Rules: no change; 105 rules tests (11 new rows checking the projector can read what it needs).

## Meetings and agendas (voting upgrade step 4, Oct 2026)

- **The Share tab is now Meeting.** Add a meeting (title and date), its chair and
  notes; **Start meeting** and **End meeting** (ending closes any open motion and saves
  its result first). Voters see the meeting's name, and its results under Results.
  **Download this meeting (Excel)** has five sheets: Meeting, Motions, Ballots,
  Attendance (who voted) and Changes; **Print this meeting** prints minutes without
  names. A meeting can go to the Trash and from there be deleted permanently (its
  motions and ballots too; the change history keeps a record of each result).
- **Agendas:** motions are numbered 1, 2, 2a, 2a.1; **Up** and **Down** reorder them
  (amendments move with their motion); **Add amendment** (two levels at most);
  **Paste an agenda** with a preview; **Details** for mover, seconder and notes, with the
  opening and closing times. Warnings before opening a motion whose amendment has not
  been voted, or an amendment whose motion already was. Voters see "Motion 2a" and, for
  an amendment, the wording of the motion it changes.
- Motions made before meetings are listed under "Earlier motions" and can be moved
  into a meeting (a result never changes when it moves).
- A re-vote of a motion from a meeting that has ended goes to the open meeting.
- **Settings → Delete history older than 7 years** (or the longer period set there):
  removes only entries past that period, and records that it did.

- Opening a motion in a meeting nobody has started starts that meeting (another open
  meeting is ended first, after asking), so phones and the projector always see it.

**Publish the rules before merging this page** (they add meetings, and let leadership
delete change-history entries only after the retention period, never under 7 years).
With the old rules this page says "needs a database update" and keeps Open and Close
off; voting itself is unaffected. **Once a meeting exists, never roll back to an earlier
page** (it would list motions out of order).

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console tab (an open step-3 console does not keep the voters' board up to date with
meetings).

Tests: 173 browser tests (28 new), 94 rules tests (19 new, including the real meeting
code and calendar-year retention with Feb 29).

## Voting rules in Settings; paste the physician list; write-ins always shown (voting upgrade step 3, Oct 2026)

- **Settings → Voting rules:** points per vote for Full, Half and No vote (0 to 1), the
  quorum percent, the default pass rule for new motions (more points in favour, or at
  least two-thirds of the points cast with abstentions not counted), whether a tie reads
  "Tie" or "Tie: does not pass", and how long the change history is kept (at least 7
  years). Saved changes apply only to motions opened afterwards: closed motions keep
  their results, the open motion keeps the rules it opened with, and old motions keep
  the old rules. The screen refuses invalid values, and so do the database rules.
- **Add a motion** has a pass rule (default from Settings), changeable while it is a draft.
  The ballot says "Needs two-thirds of the points cast to pass." when that applies.
- **Physicians tab:** a "Write-ins to review" card (kept in the database, so it survives
  a reload; the tab shows how many): Add as Full, Half or No vote, Not a physician, or
  Restore if they were removed. **Update the list by pasting** from Excel, with a
  preview of new names, category changes, unchanged names, names not in the paste
  (removed only if you tick the box) and problems ("Looks like Meg Reynolds: same
  person?"). Every change to the list is in the change history.
- The records said "(uncategorized)" after a dash; they now say "Uncategorized".
- No proxy votes, as decided: there is no proxy setting.
- **Re-vote is now also on the motion card** in the Motions list, next to Re-open. It
  shows only when the motion is closed, its result is saved and it has not been replaced
  by a re-vote already. Tapping it opens the Results tab with the re-vote reason box
  ready, the same as the Re-vote button there.

**Publish the rules before merging this page** (they add the settings checks; the
step-2 page never writes settings).

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console tab.

Tests: 145 browser tests (24 new), 75 rules tests (8 new).

## Phones read results from one small board; re-vote (voting upgrade step 2, Oct 2026)

**The big one: the free daily read limit.** Each phone used to read every ballot of
every closed motion again after each close. A meeting of 8 motions could pass the
50,000 free reads a day, and then voting would stop until the next day. Now phones
listen to two small documents only (the board and the name list) and never read
ballots. Our estimate for a 40-person, 8-motion meeting goes from about 150,000 reads
to about 6,700.

- **Voters:** the Results tab shows the latest results from the board; "Show earlier
  results" reads past results once. "You voted In favour" comes from what the phone sent.
  If a result is slow to save (a laptop went to sleep), the phone counts it once itself
  after 30 seconds and says so. Plain messages when the connection drops, when a vote is
  not sent, or when the ED sign-in has ended.
- **Leadership:** **Re-vote** on a saved result starts a clean copy (everyone votes
  again; the original stays on record, marked "Replaced by a re-vote"; voters see the
  reason). Each Results card has a **History** fold. **Settings** (top right) holds the
  change history and "Your name for the change history" (asked once per laptop).
- The board is updated inside each action. If it ever looks out of date, the console
  says "The voters' screen is out of date" with **Fix it**; it never rewrites it on its own.
- Closing now fails straight away when offline ("Not closed: no connection. Voting is
  still open. Try again") instead of waiting, so a late close can never land after a
  re-open.
- Archive, unarchive, trash and restore are now in the change history too.
- **Both password screens** (voters and the console) now say: "Not working on iPhone?
  Clear the box, type the password by hand, then tap Save when your phone offers."

**Publish the rules before merging this page** (they add the re-vote link only; the
step-1 page works the same with them). Until the first leadership sign-in creates the
board, phones fall back to reading the open motion directly.

After the update: check in a private window, or wait 10 minutes. Close and reopen every
console tab (an open step-1 console does not keep the voters' board up to date).
Voting with a keyboard keeps its place after each tap.

Tests: 121 browser tests (32 new), 67 rules tests (15 new, including the real close,
save, re-open, re-vote and history code writing the board in the emulator).

---

## Tests run on GitHub for every push (Oct 17 2026)

- `.github/workflows/tests.yml` runs the database rules tests and the browser tests on every
  push and pull request. No page, rule or test changed.

---

## Results are saved when a motion closes (voting upgrade step 1, Oct 2026)

Until now a result was worked out again from the ballots every time someone looked,
and leadership could remove a ballot from a closed motion, which quietly changed a
past result. Now:

- **Closing saves the result once.** A short "Saving the result..." box shows until it
  is saved (keep the page open; on an iPad or iPhone it cannot warn you). The Results tab
  then says "Result saved at 12:14. It can't be changed."
- **Old motions** are saved the first time leadership signs in, exactly as they show
  today ("Saved the results of N earlier motions. Nothing they show has changed.").
- **A bug is fixed:** a write-in who had been given a category but did not vote was
  left out when a motion closed, so the quorum needed could drop at close. Closing now
  keeps them. Old motions are checked: any motion where this could have changed whether
  quorum was met is listed under "Please check" and marked on its result; nothing is
  changed silently. Most likely none is listed.
- **Re-open needs a reason**, and keeps the earlier count. **Removing a ballot** of a
  closed motion is no longer possible, and a motion can be deleted only from the Trash.
- **Change history:** open, close, re-open and permanent delete are recorded with the
  reason (Results tab, "Change history").
- **No more silent waits:** if the connection drops, or the database rules are older
  than the page, the console says so in plain words and keeps Open and Close off.
- Each motion keeps a copy of the counting rules it opened with (today's rules), ready
  for the Settings screen in a later step.
- **No proxy votes** (Alvin's decision, Oct 16 2026): the voting upgrade has no proxies
  anywhere, in the data, the rules, the screens or the settings.

Voters see no change. **Publish the rules before merging this page**: the old page
keeps working with the new rules, except for removing a ballot of a closed motion and
"Re-open voting" (both now refused on purpose). Close any open motion before rolling
the page back.

After the update: check the live pages in a private window, or wait 10 minutes (files
are cached that long, and a page mixing old and new files shows "Starting... If this
message stays, reload the page."). Close and reopen every console tab; from this version
on, an open console says "A newer version is available. Reload." after each update.

Tests: 89 browser tests (34 new), 52 rules tests (31 new, including the real page code
run against the emulator: close, save, re-open, purge, catch-up).

## Console code split into parts; better test tools (voting upgrade step 0, Oct 2026)

Nothing changes for voters or leadership. This prepares the bigger voting upgrade
(saved results, meetings, projector screen and the rest), so each later change is
small and easy to check.

- The leadership console's code (one large file) is now one file per tab:
  `admin.js` (sign-in, tabs), `admin-motions.js`, `admin-results.js`, `admin-roster.js`,
  `records.js`, sharing state through `admin-state.js`. The counting moved to
  `count.js`; `board.js` is new and holds the helpers the voters' board will use.
- The test copy of Firebase now behaves more like the real one: server times appear
  only once a save is confirmed, saves can wait while offline, and a test can make a
  read or a save be refused, hold it back, or count how many documents a page read.
- The tests can run against the live site (with Firebase still replaced by the test
  copy, so no real data is touched): set `MV_BASE_URL`.
- **Security fix:** if Continue on the Leadership password screen was tapped before the
  page's code had loaded (slow network, or old and new cached files right after an
  update), the browser itself sent the form and the password showed in the address bar
  (and so in the history and server logs). The form now stays disabled until its code
  has taken over, and never sends itself.

Tests: the 42 existing browser tests and 21 rules tests pass unchanged; 13 new
(the test copy of Firebase, and a short live smoke set). Rules: unchanged.

## Leadership can add, remove and restore physicians (Oct 16 2026)

The Physicians tab now has **Add a physician** (name and category), **Remove** on each
row, and a **Removed** list with **Restore**. Changes are saved in Firebase
(`config/roster`) and reach every voter's name list straight away; no code change.

- **Past results never change.** Closed motions already froze everyone's category when
  they closed. Motions closed before that existed now get the same frozen copy just
  before any change to the list, so their results stay exactly as they are.
- **Removing hides, never deletes.** A removed physician leaves the name list and stops
  counting toward quorum. A vote they already cast on the open motion stops counting
  (the console warns first). Restore brings them back with the same category.
- Adding a name that is already listed changes nothing; adding a removed name restores it.

## Security fixes: safe console, stricter ballots, no open rollback (Oct 16 2026)

A security review found five things. All fixed; nothing changes for a voter except one
line of wording.

- **A crafted ballot could run code in the leadership console.** Voters' ballot fields
  (choice, submission count, ids, write-in names) were put into the page as HTML. They
  are now always shown as plain text. Both pages also carry a Content-Security-Policy,
  so even a slip in future code cannot run injected script: scripts only from this site,
  Firebase's SDK host and Google's sign-in helper (Safari loads it); connections only to
  Firestore and Firebase sign-in. Checked in Chrome and Safari engines at the real site
  address against real Firebase: no violations, and a wrong ED password still says
  "That's not the ED password."
- **Ballots could take any shape.** The rules only checked "signed in and motion open".
  Now a voter's ballot must sit under its own name (one name, one ballot), use one of
  the three real choices, have only the expected fields, keep every device id it already
  had, be flagged exactly when two or more devices used that name, use the server's
  clock, and arrive together with the +1 to the vote count. Changing your vote still
  works. Leadership can still do everything. The tally also counts each name only once,
  even if a second ballot for that name ever turns up.
- **The rollback opened the database to everyone.** `firestore.rules.open` is removed.
  To undo a bad rules publish: republish the previous version from Firebase console >
  Firestore > Rules (history), or `git revert` and deploy again.
- **"Live and anonymous to the group" was not true.** Names and choices are readable by
  anyone with the ED password. The line now says "Tap to cast your vote. Results update
  live."
- **Stale docs:** the rules header no longer describes anonymous voters; the test steps
  warn before touching the live database; "passcode" is now "Leadership password".

What the rules still cannot stop: everyone shares the ED account, so anyone with the ED
password can vote under any name (flagged for review, not blocked), and device ids are
made up by the browser. Written down under HONEST LIMITS in `firestore.rules`.

The rules must be published (`npx firebase-tools deploy --only firestore:rules`) for the
ballot checks to take effect. The old and new page code both work with both old and new
rules, so the order does not matter.

Tests: 36/36 (new: a name counts once; crafted ballot fields show as text). Rules tests
21/21 (new: duplicate ballot under another id, bad choice, extra or missing or wrongly
typed fields, flag not matching the device list, device list shrinking, faked counts and
times, a ballot without the count, and the real vote, change, re-tap and second device).

## iPhone Safari kept saying "wrong password" (Oct 16 2026)

Some physicians' iPhone Safari refused the right ED password while other browsers took
it. Every ED tool shares one web address, so Safari's saved passwords got mixed up and it
filled an old or other tool's password into the box. Both password screens now carry an
invisible username ("ED password" / "Leadership password"), so Safari keeps one saved
entry per password, and both ignore spaces before or after the password (the real ones
never have any). Nothing on screen changes; anyone signed in stays signed in.

## The shared ED tools look, for voters and leadership (Oct 15 2026)

Same look as every ED tool: `css/ed-ui.css` is an exact copy of the master in the
dashboard repo (`shared/ed-ui.css`) and loads before `css/styles.css`. Light and dark
follow the device; print stays light; every text colour reaches 7:1 (WCAG AAA).

- **One sign-in card** for both passwords (badge, title, a visible label, one button).
- **Voting:** three choice tiles with line icons; the chosen one gets the blue border and
  tint (no more heavy black ring). "Not you?" and "Switch voter" look like links.
- **Verdicts:** one size, with an icon, in sentence case ("Passed", "No quorum: cannot
  pass"), then one stacked result bar and a legend. Exports keep their old words.
- **No emoji** anywhere on screen: inline SVG icons instead.
- **Console:** all five tabs fit on a 375px phone (shorter names; a fade shows when a
  narrower screen has more to scroll). Archived and Trash headers are real buttons.
  Archived and trash pills are grey. The category picker is a segmented control. The
  quorum box is quiet grey with only its status in colour. On phones the Voters and
  Physicians tables become two-line rows, and the page scrolls instead of a 60vh box.
  The six-line Voters help is one hint line plus a "What the flags mean" fold. The
  voting link wraps in full, with a full-size "Copy link" button.
- Almost all inline styles moved into `css/styles.css` (the two left are result-bar widths).

Tests: 33/33 (verdict and flag strings updated to the new visible words). Rules tests
12/12. axe-core (WCAG A to AAA plus best practice) clean on every main screen, light and dark.

---

## Sign-in: the ED password to vote, the Leadership password for settings (Oct 14 2026)

The ED tools now share three passwords (Leadership, ED, Guest; MGH-ED-Tools/README.md).
For voting:

- **Voters enter the ED password once per device.** Firebase remembers the sign-in, so
  at later meetings they scan the QR code and go straight to the ballot. The password is
  the password of a shared Firebase account (`ED_EMAIL`), and `firestore.rules` now accept
  only that account and leadership's: an anonymous visitor with a forwarded link can no
  longer read or vote. Old anonymous sessions see the password screen.
- **Leadership enters the Leadership password**, checked by Firebase as the password of
  `LEADER_EMAIL`. The SHA-256 hash of the old passcode is gone from the public config,
  and the console no longer opens when the Firebase sign-in fails (it used to open with a
  warning, with writes then refused).
- A leadership session still counts on the voter page (a chair voting on the console
  laptop is not signed out of the console).

Tests: 33/33 (the anonymous-sign-in tests replaced: password screen, sign-in as ED,
password screen again after a sign-out elsewhere, an old anonymous session refused, a
wrong ED or Leadership password refused with a clear message). axe-core clean.

---

## Export: every motion, ballot and the roster in one Excel file; printable results (Oct 14 2026)

### Added: an Export menu in the leadership console header

- **Download Excel** saves `motion-voting-records-<date>.xlsx` with four sheets:
  Summary (counts, today's eligibility and quorum, the pass rule), Motions (every
  motion with its status, result, weighted and counted votes, quorum, write-ins and
  flags; motions in the trash are kept and marked), Ballots (every named ballot with
  category, weight, vote, submissions, flags), and Roster.
- **Print or save as PDF** prints each motion's result (verdict, quorum, points and
  votes) on a clean white page; the browser's print dialog saves it as a PDF. Named
  ballots stay out of the printout (voting is anonymous to the group) and are in
  the Excel file.
- Ballots are read fresh for every motion (`getVotesFor` in `js/db.js`), not only
  the motion on screen, so the file is complete. Results use the same `tally` and
  `quorumThreshold` as the console, so the file and the screen cannot disagree.
- `js/xlsx.js` writes the .xlsx with no library and no network; it is the same
  file as the hiring tool's. The per-motion and roster CSV buttons are unchanged.
- The menu is a native `<details>`: keyboard and screen-reader friendly, closes on
  Escape or a click outside. On phones the console subtitle hides so the header
  stays on one line of buttons.

Checked: 30/30 tests; axe-core clean on all 20 screens plus the open menu; Excel
opened with openpyxl (4 sheets; results, half-vote weights, trash all correct).

---

## Same look as the other ED tools; keyboard and screen-reader fixes (Oct 14 2026)

### Changed: the dark theme is gone; the tool now looks like the hiring tool and CPOE

One design language across the ED tools: light grey page, white cards, the
system font, one blue accent, soft shadows, the "ED" app badge, segmented tabs,
pill buttons, the dark toast. The token values are copied from the hiring tool
(`hiring-tool/css/styles.css`), so the two read as one family. Class names did
not change, so `js/` renders exactly as before; only `css/styles.css` was
rewritten, plus:

- Leadership sign-in is hiring's centred card (same ids: `#gate`, `#pass`,
  `#enter`, `#gate-err`).
- Header: "ED" badge + title on both pages.
- Repeated destructive actions (Delete, Remove) stay grey until hovered, and a
  selected vote category is simply filled blue instead of a heavy ring.
- On phones, the voters and physician tables drop columns the row already
  implies (weight, submissions; category, points), so nothing is cut off.

### Fixed: keyboard and screen-reader gaps (axe-core, WCAG 2 AA)

- The name list could only be clicked: names are now focusable and Enter or
  Space picks one (listbox/option roles).
- Tabs were `<div>`s; now real buttons, reachable by keyboard.
- The two "View motion" dropdowns and the voting-link box had no label.
- The voter page blocked pinch-zoom (`maximum-scale=1`); removed.
- Pages gained a `<main>` landmark; the toast is announced (`role="status"`).

Checked: 30/30 tests; axe-core clean on all 20 screens (voter picker, ballot,
results; gate and all five console tabs; 390 and 1280 px); keyboard voting
end to end.

---

## Voter page no longer signs leadership out (Oct 13 2026)

### Fixed — opening the voting page broke the leadership console in the same browser

Firebase keeps one sign-in per browser for the whole site, shared by every tab.
The voter page signed in anonymously on every load, which **replaced** a
leadership session: with the console open in another tab (or a chair voting on
the console laptop), the console's next close / delete / category change was
refused with "Missing or insufficient permissions". Found in the Oct 13
migration test: adding and opening a motion worked, closing it failed once the
voter tab had been opened.

The voter page now signs in anonymously only when nobody is signed in
(`ensureSignedIn` in `js/db.js`), and signs back in if the session is dropped
later (e.g. leadership clicks Lock in another tab). A leadership session can
vote — the rules already allow it. Three tests in `TestSignIn`; the
keep-the-session test fails against the old code. **30 tests, all passing.**

---

## Correctness pass + first test suite (Sept 21 2026)

This tool had shipped and been used without ever getting the adversarial review
the interviews tool had. This pass read every file, reproduced what it found in
a headless browser, fixed it, and left the reproductions behind as
[`tests/`](tests/) so they stay fixed. **27 tests, all passing.**

Verification note: everything below was reproduced and re-verified by driving
the real pages headlessly (Chromium) against an in-memory Firestore stub — see
[`tests/README.md`](tests/README.md). Each fix was then reverted one at a time to
confirm its own test failed, so the tests are known to be load-bearing rather
than merely green. **What is not covered here: `firestore.rules`.** Those need
the Firestore emulator (Java + `firebase-tools`), which this environment has
neither of; the rules were reviewed by reading only.

### Fixed — a closed motion could announce the wrong outcome
- **Why it mattered:** an empty tally scores as **"NO QUORUM — cannot pass"**.
  Firestore always delivers its first snapshot asynchronously, so both the voter
  Results tab and the leadership Live-results tab painted that verdict *before*
  the ballots arrived, then corrected themselves. On a projector in a meeting,
  the wrong answer appearing first is the answer people react to.
- Both views now show **"Counting votes…"** until that motion's ballots have
  actually arrived, and **Export CSV is refused** while they are still in flight
  (it would otherwise write a confident, empty, wrong result into a file someone
  circulates). The Voters table says "Loading ballots…" rather than "No votes yet."
- Reproduced at 26 in-favour ballots against a quorum of 24: first paint
  `NO QUORUM`, settled paint `PASSED ✅`.

### Fixed — re-opening an archived motion made it invisible to voters
- **Why it mattered:** voters only ever see motions that are **not archived**
  (`js/vote.js`), but leadership's live-motion filter ignored `archived`
  entirely. Re-opening an archived motion from the Results tab therefore left it
  `status: "open", archived: true` — leadership saw a live motion with a "Close
  voting" button and a quorum bar, while every voter saw "No motion open right
  now." Nothing in either UI explained the disagreement.
- `openPoll` now **unarchives** the motion it opens (an open motion must be
  visible to voters), and leadership's live-motion filter now excludes archived
  motions, matching the voter page exactly. Both sides agree by construction.

### Fixed — the distinct-voter count only ever went up
- **Why it mattered:** `voteCount` is the counter behind the "🔒 locked (voting
  started)" edit lock and behind the purge confirmation's "…and its N recorded
  vote(s)". `clearVote` deleted the ballot but never decremented it, so after
  leadership removed ballots the count drifted permanently high: a motion whose
  every ballot had been removed stayed locked against editing, and the permanent
  delete dialog over-reported how much it was about to destroy.
- `clearVote` is now a transaction that deletes the ballot and decrements
  `voteCount` together, floored at 0 so a double-removal cannot go negative.

### Smaller fixes
- A **draft** motion's button in Live results said "Re-open voting" for a motion
  that had never been open; it now says "Open voting".
- The voter page subscribed to roster category overrides with an empty callback,
  so a mid-meeting category fix did not reach a voter already looking at the
  results. It now re-renders.
- `js/roster.js` header said COURTESY was 26 people; it is 27. (GROUP1 = 34 and
  GROUP2 = 14 were correct, so eligible = 48 and quorum = 24 were never wrong.)

### Reviewed and deliberately left alone
- **Any anonymous voter can write any name's ballot while a motion is open.**
  The rules cannot prevent this — voters are anonymous, so there is no identity
  to check against. This is the documented trade-off in `CLAUDE.md` ("duplicate
  votes are flagged, not blocked"): the app *detects* it — same name from 2+
  devices, one device under 2+ names — and surfaces it to leadership for review,
  rather than blocking a legitimate vote change. Changing it would cost a voter
  who clears site data or switches phones the ability to fix their own vote.
  Now written down under **HONEST LIMITS** at the bottom of
  [`firestore.rules`](firestore.rules), with the recipe if it is ever wanted, so
  that it stays a decision rather than becoming an oversight.
- **Roster slugs were checked for collisions** — two people whose names slugify
  the same would silently share one ballot. There are none across all 75 names.
- `weightOverride` is guarded in the rules but written by no code. Kept: it
  stops a voter setting a future leadership-only weight field.

### Still needs a person
- **The admin passcode is stored as an unsalted single-round SHA-256**
  (`ADMIN_PASSCODE_SHA256` in `js/config.js`). The hash is public in this repo,
  so a short or guessable code falls to an offline brute-force in seconds — and
  because that same plaintext is the **Firebase leadership account password**
  (see `LEADER_EMAIL`), cracking it grants full write access to the database,
  not merely the admin screen. The interviews tool uses PBKDF2 for the same
  reason. Fixing this needs the plaintext code, which is deliberately not in the
  repo, so it is left for the operator: either move to PBKDF2 with a high
  iteration count, or ensure the code is long and random.
