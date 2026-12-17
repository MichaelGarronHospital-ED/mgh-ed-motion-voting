# ED Motion Voting

A free, mobile-friendly weighted-voting site for live meeting motions.
Static frontend on **GitHub Pages** + **Firebase Firestore** for real-time vote storage.

- **Voters:** `index.html`: pick your name (the phone asks "Vote as <Name>?"), tap *In favour / Against / Abstain*.
- **Admin console:** `admin-9f4k2x7q.html`: manage motions, see live weighted tally,
  quorum meter, per-person table + CSV export. Protected by the Admin password
  (the address itself is public; the pages ask search engines not to list them).

The starting rules: **Group 1 = 1 pt**, **Group 2 = ½ pt**, **Courtesy = 0**; a motion
passes when weighted *In favour* > weighted *Against*; abstentions count toward quorum
only; quorum is **50% of eligible voters**, rounded up. They can be changed in the Admin
console's **Settings** (they apply to motions opened afterwards; closed motions keep
their saved results).

Quorum counts **ballots**, Abstain included: someone in the room who taps nothing is not
counted, even if they checked in. Near the quorum line, ask the room to vote or tap
**Abstain**; the console says so when enough people checked in but too few voted. A tie
does not pass. If your rules give the chair a casting vote, write it in the motion's
**Details, Notes** (it prints in the minutes). Screens and records say "Quorum met: 30
voted, 24 needed"; points show up to two decimals (4.05).

## Where it lives

| | |
|---|---|
| Voters | https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting/ |
| Admin console | https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting/admin-9f4k2x7q.html |
| Repo | https://github.com/MichaelGarronHospital-ED/mgh-ed-motion-voting |
| Owner | Alvin Yang |
| Firebase project | `ed-motion-voting-99b96` (config in [`js/config.js`](js/config.js), public by design) |

- **Deploys:** GitHub Pages, from `main`, root folder, no build step (the empty
  `.nojekyll` file tells Pages to copy the files as they are; keep it). A push to
  `main` is live about a minute later.
- **Passwords (since Oct 14 2026):** the ED tools' shared **ED password** (voters, once per
  device) and **Admin password** (the Admin console). Nothing about either is in
  the repo: each is the password of one Firebase Auth account, checked by Firebase, and
  the rules and pages accept only those two accounts, by uid (see Sign-in below).
  To change them, use the ED tools passwords page,
  https://michaelgarronhospital-ed.github.io/mgh-ed-hiring/passwords.html (sign in with the
  Admin password). `set-passwords.py` in the `MGH-ED-Tools` folder is the break-glass way.
- **Old address:** this tool used to live at
  `https://dralvinyang.github.io/ED-motion-voting/tools/motion-voting/`. That
  old repo is archived and only redirects: old `/tools/motion-voting/…` links
  land here with the path, query string and #hash kept, so printed QR codes
  still work. The old top-level address goes to the ED tools dashboard
  (https://michaelgarronhospital-ed.github.io/).
  The hiring tool that shared that repo is now `mgh-ed-hiring`.

---

## Setup (~15 minutes)

### 1. Create the Firebase project
1. Go to <https://console.firebase.google.com> → **Add project** (any free Google account). Skip Google Analytics.
2. Left menu → **Build → Firestore Database → Create database** → **Start in *production* mode** → pick a location → Enable.
3. Firestore → **Rules** tab → paste the contents of [`firestore.rules`](firestore.rules) → **Publish**.
4. Project settings (gear icon) → scroll to **Your apps** → click the **`</>`** (Web) icon → register an app → copy the `firebaseConfig` object.

### 2. Configure the app
Edit [`js/config.js`](js/config.js):
- Paste your `firebaseConfig`.
- Passwords are not in this file: see "Sign-in" below.
- Quorum and points per vote are set in the console's Settings (50% of eligible voters and 1 / 0.5 / 0 to start); nothing to configure here.

The starting list of physicians is in [`js/roster.js`](js/roster.js) (**GROUP1 / GROUP2 / COURTESY**).
Day to day, change the list in the Admin console instead, with no code change:
**Physicians** tab → **Add a physician** (name and category), **Remove** on a row, or
**Restore** under Removed. A category button changes someone's category. These changes
are saved in Firebase and reach every phone straight away. Removing never deletes
anything, and closed motions always keep their results.

### 3. Publish on GitHub Pages
Pages is already enabled (`main` / root), so a `git push` to `main` deploys it.
About a minute later:
   - Voters: https://michaelgarronhospital-ed.github.io/mgh-ed-motion-voting/
   - Admin console: `.../mgh-ed-motion-voting/admin-9f4k2x7q.html`

[`voter-qr.png`](voter-qr.png) encodes that voter URL. QR codes printed before
the move point at the old address, which redirects here. Never rename the repo, the org
or DrAlvinYang (until its redirect repo is retired on 2027-06-30): the name is part of the
address in every QR code, link and saved password, GitHub Pages does not redirect, and a
renamed org or account frees its old name for anyone to claim. If a rename is ever
forced, register the old name again at once as an empty placeholder org or account.

### 4. Test (30 seconds)
**This uses the live database that real meetings use.** For most checks, run the
local tests instead (`tests/README.md`): they need no Firebase at all. To try the
real site, never during a meeting:

Open `admin-9f4k2x7q.html`, enter the Admin password → **Meeting** → add a meeting
named clearly, e.g. "TEST, please ignore" → **Motions** → add a motion → **Open**. Open
`index.html` in another tab/phone, enter the ED password, pick a name, vote. Confirm the
tally and quorum meter update live in the admin **Live results** tab. Then **Close** the
test motion, end the test meeting, move it to the Trash (Meeting tab) and **Delete meeting
permanently**, so no test ballot is left in the record. A voted motion moved to the
Trash on its own keeps its number reserved there until it is deleted permanently.

---

## Running the meeting
1. **Before the meeting:** Meeting tab → **New meeting** (title and date), or just add a
   motion and today's meeting is made for you (when there is none for today, and last
   meeting has ended). The Add form says which meeting a motion goes into. On the
   Motions tab, add the motions, or
   **Paste an agenda** (one per line; lines starting "Amendment" become amendments).
   To prepare a later meeting, pick it in the Meeting tab's list first; a pick lasts
   until the end of the day. The console asks before it adds to, opens in or starts a
   meeting that has ended or is dated another day, and before it adds attendance to a
   meeting that has not started. A motion filed under the wrong meeting: its **More**
   menu → **Move to a meeting** (not once it or one of its amendments was opened or voted
   in its meeting: its results belong there; re-vote it in the other meeting instead).
   Use **Up** and **Down** to reorder; **Add amendment** on a motion; **Details** for the
   mover, seconder and notes (editable any time, even after the vote).
   **Amendments are voted before their motion.** When one passes, **Edit** the motion's
   wording to include it before you open the motion (the wording locks at the first
   vote); Open asks first. Opening an amendment while its motion is open closes that
   motion and saves its result. If the motion was already voted, use **Re-vote** on it
   and edit the re-vote's wording before opening it.
   **Numbers are kept:** once a motion opens, its number never changes, wherever it
   moves on the agenda, in the Trash, or archived. A motion not yet opened takes the next
   free number, so the agenda may skip a number or read out of order (1, 3, 2). An
   archived motion that was never opened has no number.
2. **At the start:** Meeting tab → **Start meeting**. On the computer connected to the
   projector, open **Open the projector screen** (Meeting tab): it shows the QR code,
   then turnout and quorum while a vote is open, and the result after. Under
   **Projector** you can hide the QR code, show the live count (off by default), and run
   a 1, 2 or 5 minute timer (it never closes the vote). Voters see the meeting's name
   and its results. If the console itself is projected, tick **Hide the live count on
   this screen** (Results tab).
   Run the console on your own laptop, not the shared room computer: the room computer
   runs only the projector screen. Records you download (the Excel files, a motion's CSV,
   the physician list) hold names and votes and land in Downloads; the console says so
   each time.
3. For each motion: **Open** → say "voting is open" aloud, in the room and on the call →
   let people vote → watch the quorum meter fill and turnout settle → **Close**. A phone
   with the voting page behind another app (Zoom, say) cannot be alerted; a laptop tab in
   the background shows "Vote open" in its title.
   Closing shows "Saving the result..." for a moment: keep the page open until it says
   **Result saved** (on an iPad or iPhone especially).
4. The result appears to everyone the moment you close the motion; voters can also review all past results under their **Results** tab.
   A saved result never changes, even if someone's category is changed later.
5. Move to the next motion. If a motion was closed by mistake, **Re-open** it (on its
   motion card or the Results tab) and type the reason (kept in the change history; no health or private
   details). The earlier count is kept. Re-open works only while that motion's meeting is
   open; once the meeting has ended, use **Re-vote** (it starts a fresh vote in today's
   meeting). If a result is contested after it was announced,
   use **Re-vote** (same two places) instead: everyone votes again on a copy, the original stays on record
   marked "Replaced by a re-vote", and voters see the reason. **Settings** (top right)
   has the change history and your name for it.
   A motion opened by mistake: before anyone votes, **More** → **Delete** puts it in the
   Trash as a draft. Once someone has voted there is no Delete: **Close** it (its result
   is saved), then delete it if it should not stand. Deleting or archiving the result on
   the projector sends the projector back to the QR code, never to the motion before.
   A meeting moved to the Trash takes its motions with it; **Restore** brings them all back.
6. If the console says "The voters' screen is out of date", tap **Fix it**.
   If the console shows a yellow line at the top, read it: "No connection" fixes itself
   when the connection is back (until then Open, Re-open, Archive, Trash and Save in
   Settings say "no connection" at once and save nothing, so nothing lands later); "needs a database update" means the live rules are older
   than the page (not published yet, or rolled back; see below): some phones may not be
   able to vote, and Open and Close stay off until the right rules are published.
   **Phones cannot vote?** Carry on on paper, counted with the same weighted rule. Before
   the meeting, Physicians tab → **Export the list (CSV)** and print it (names with
   categories and points). On paper, write each voter's name and vote, give each the
   points of their category (Full vote 1, Half vote 0.5, No vote 0, unless Settings says
   otherwise), and check quorum: the Full and Half members who voted must reach half of
   all Full and Half members, rounded up (the percent is in Settings). A show of hands counts everyone as one, No vote members
   included: use it only when the result is clear whatever the weights. Afterwards the
   meeting's Excel has a **Roster** sheet (each person's category and points as frozen
   when the meeting's last motion closed, or today's list if none closed, with the
   eligible count and quorum), so a paper count can be checked from the records.
   **Check-in:** when a meeting is open, phones ask "In the room or Remote?" (one tap,
   optional, never needed to vote; turn it off for one meeting in Edit details, or for
   meetings added later in Settings). While a
   motion is open the question sits under the vote buttons. A phone can change its answer,
   or check in after Skip, but only Admin can take a name off. The
   Meeting tab's **Attendance** card lists who checked in; **Add someone** for a person
   without a phone, **Remove** for a mistake or when someone asks to come off. After each vote a phone shows a short
   **receipt** code; Results → **Who voted** shows the same code (hover over the vote; pick
   the motion by the number the phone shows: the Results picker groups motions by meeting
   and starts each line with its number), and
   a voter can tap **Check my recorded vote** while the motion is open. Once it closes,
   only Admin can read the ballots (names and choices; everyone sees the saved result), so
   a voter who wants a check then shows Admin the code. Since voting-23 the code has two
   parts (`7F3KQ-M2XHC`); a phone that voted before that update shows only the first five
   characters, which are the same as the first five of the code on the console. A receipt shows what was recorded
   under a name, not who tapped. While a motion is open, a phone that voted also says by
   itself if its vote was removed, changed from another device, or if the name was also
   used from another device or browser (the same person in two browsers looks the same). **Removing a vote** (Who voted, the x on a row) names the person in its question,
   is kept in the change history ("Vote removed"), and that person's phone asks them to
   vote again. A phone says "Sending your vote..." until the vote is saved; the last tap
   is the one that counts, so a quick correction is safe. If the whole room taps at the
   same moment and the database cannot keep up, a phone says "Not sent: many people are
   voting at once. Wait a few seconds and tap again." (it is not the Wi-Fi). If a vote reached the server
   after Close, or the phone could not confirm it before Close, that motion's result on the
   phone says so: the voter can ask you to check under their name (Who voted). When the
   next motion opens right after another, its buttons wait 1.5 seconds under "New motion",
   so a tap meant for the last one does not land on it; after "Yes, that's me" they wait a
   moment too, so a double tap does not vote, and "Yes, that's me" itself waits half a
   second, so a double tap on a name does not answer the question.
7. **At the end:** Meeting tab → **End meeting** (it closes any open motion first), then
   **Download this meeting (Excel)** for the record, or **Print this meeting** (minutes,
   without names). Both need the connection: if a ballot, the attendance list or the
   change history cannot be read, no file is made and a message says which; try again
   once the Wi-Fi is back. Save the file to OneDrive; on a shared computer then delete it
   from Downloads and from the browser's download list. The ended meeting stays on screen for the rest of the day. If End was
   forgotten, the Meeting tab says "Still open from" that day; adding a motion then asks
   to end it and start a meeting for today (saying first if a vote in it is open: ending
   closes that vote and saves its result), and opening a motion moves it there with its
   amendments (a motion of which anything was opened or voted that day stays and opens in
   that meeting, asked first, so its results stay together). This goes by when the meeting started:
   one started today, whatever its date, or one running past midnight, is not asked about.
   **Close the open motion and End meeting the same day**, even after the meeting went to
   paper: a motion left open keeps taking votes from anyone with the ED password. If one
   was left open overnight, the console says so at the top ("has been open since" that
   day), Results → **Who voted** shows when each vote last changed, so a late vote can be
   removed before you close it, and Start, Open and Add motion name that vote before they
   end its meeting (ending it saves its result from every vote it has then).
   A vote still open after its meeting ended shows on
   the Meeting tab with a **Close voting** button, Log out names it first, and Start
   meeting offers to close it and save its result before the new meeting starts.
   **Log out** asks first about anything it would leave behind (a vote or meeting open, a
   result or typing not saved). With no connection it waits up to 8 seconds for changes
   to reach the database, then says "Not saved yet: no connection" and lets you Stay.
   **Ended too early or by mistake?** The same day, Meeting tab → **Resume meeting**: phones
   and the projector show it open again (check-in comes back), it keeps its first start
   time, and saved results do not change. An earlier day's meeting cannot be resumed,
   even one left open and ended today.
   Only one meeting is open at a time: Start and Resume check with the database first and
   say "Another meeting is still open. End it first." if another laptop started one.
   Start, End and Move meeting to Trash also check the meeting itself: pressed on a
   meeting another laptop just started or ended, they say so and change nothing, and an
   open meeting cannot go to the Trash ("End the meeting first.").
   **Typed notes are kept until you press Save details** (meeting notes and chair, a
   motion's mover, seconder and notes): the form says "Not saved yet", stays open while
   votes come in, and Log out or closing the tab asks first.
8. A test meeting: move it to the Trash (Meeting tab), then **Delete meeting permanently**
   from the Trash. A few lines stay in the change history, which is intended.

## Changing the rules or the list (no code needed)

- **Settings** (top right of the console) → **Voting rules**: points per vote for each
  category, quorum percent, the default pass rule for new motions, how a tie is shown
  ("Tie" or "Tie: does not pass"; either way a tie does not pass), and how long the
  change history is kept (7 years at least). A change applies only to motions opened
  afterwards; closed motions keep their results. The Add a motion form goes back to the
  default pass rule after each motion is added, so pick "At least two-thirds" again for
  each motion that needs it. "New meetings ask phones to check in"
  is for meetings added afterwards (a meeting already added keeps its own
  setting: Meeting tab, Edit details). Save lists what changes ("Quorum 50% to 60%") and
  asks first; with nothing changed it saves nothing. A blank box, or 0 points for every
  category, is refused. Leaving Settings with changes not saved asks, and OK throws them
  away. If another laptop saved the rules after your form was filled in, Save says so,
  shows their values and saves nothing: make your change again.
- **Physicians** tab → **Write-ins to review**: people who typed their own name. Add them
  with a category (**Add as**, or a category in the list), match them to a listed physician
  with **Same person**, or mark "Not a physician" (their votes stay at 0 points). That phone
  then says the name is not on the list, with a **Find my name** button. Names marked
  "Not a physician" fold under **Marked not a physician**, each with **Undo**; one that
  votes again on a later day comes back to the card ("voted again on ..."). A physician
  you removed who votes by typing their name comes to the card too ("Taken off the list,
  voted at 0 points"), with **Restore** or **Keep off the list**; their phone tells them
  to tell the chair. A write-in whose name does not match its record is shown with a
  warning and is never added. A phone whose name you remove asks its owner to find their
  name again.
- **Physicians** tab → **Update the list by pasting**: paste the voting sheet from Excel
  (name and category columns), check the preview, then **Apply changes**. Nobody is removed
  unless you tick the box, and the question before a removal names them. Titles like Dr.
  and MD are left out, and the roster file you export can be pasted back. A name spelled
  a little differently asks "same person?"; until you answer, that physician is kept. If
  you change the box after Preview, press Preview again. Lines with a problem are not
  applied and stay in the box for you to fix.
- **Questions and elections:** on the Motions tab choose **Question** or **Election**,
  type the options (or candidates), one per line, and how many each person can pick (or
  how many seats). Do not type an Abstain line: every ballot has Abstain already. The
  form refuses one candidate typed twice ("Dr. Smith" and "Dr Smith"). The winner is the option with the most points; for a one-pick
  question you can require more than half, and if nobody gets it, the Results tab offers
  **Run-off with the top two**. If two or more are level in second place, all of them
  go into the run-off, and the button and the question before it say so. Ties are
  reported, never broken by the app.
  On a phone, a one-pick question is voted with one tap. When people can pick more
  than one, they tick their choices (or Abstain) and then tap **Submit vote**; until
  they do, the ticks are marked "Not sent".
- There are no proxy votes.

## Notes
- **Duplicate detection:** one row per name. If the same name votes from two
  different devices it's **flagged for review** (highlighted in Who voted):
  votes are not silently blocked, so a genuine vote change still works. One phone
  used for more than one name anywhere in the meeting (a vote on any motion, or a
  check-in) shows "Same phone as" in Who voted, on the Attendance card and in the
  meeting's Excel file. A flag is a reason to ask, not proof. A browser that keeps
  nothing between visits (Safari "Block All Cookies", some in-app browsers) gets a new
  device id on each reload; its flag also shows "Browser keeps nothing": probably the
  same phone, so ask before removing anything.
- **Write-ins:** new/unlisted members can add their name; they're recorded with
  **0 weight** and a *NEW* tag until they are added with a category on the Admin console's
  Physicians tab. A write-in added there is on the list everywhere (the table with Remove,
  the roster file, the Excel Roster and Summary sheets); Who voted and the records then
  say "Full vote (write-in)".
- Identity is trust-based (anyone with the link can pick a name). Appropriate for
  a known group; the structure supports adding per-person PINs later if wanted.
- **Device lock:** once someone votes on a device, it's locked to that name. "Switch
  voter" lets a colleague borrow the phone; it says the vote already cast stays counted,
  and to tell the chair if it was not theirs (only Admin can remove a vote). Each name
  keeps its own receipt and check-in on the phone. Voters **can still change their own
  choice** until the motion closes.

## Sign-in (Firebase Auth): the ED and Admin passwords

Firestore only answers two shared accounts (see `firestore.rules`):

| Account | uid (`js/config.js`) | Signs in with (`js/config.js`) | Password |
|---|---|---|---|
| ED | `ED_UID` = `CXyo7yciWpc78J1TQYRzrPpu77C3` | `ED_EMAIL_NEW` | the **ED password**. Voters enter it on the voting page; Firebase remembers the sign-in for a while, in that browser only. iPhones forget after about 7 days without a visit, and a link opened inside Outlook, Teams or Gmail keeps its own sign-in, so most voters type it again at each meeting. |
| Admin | `LEADER_UID` = `3eigCLaK0RQ5PmVhxfDgI0qoYzQ2` | `LEADER_EMAIL_NEW` | the **Admin password**. Opens the Admin console (`admin-9f4k2x7q.html`). |

- **"Admin" was called "Leadership" until voting step 11 (Oct 2026).** Only the words
  people see changed. The account email (`leadership@mgh-ed-voting.invalid`), the uid,
  the code names (`LEADER_UID`, `isLeader`), the stored values (`by: "leadership"`) and the
  page's hidden password-manager name ("Leadership password", so saved passwords keep
  matching) stay as they were.
- **An account is recognised by its uid, never by its email** (since voting step 9). The
  rules (`isAccount`) and the pages (`isMember`, `isLeader` in `js/db.js`) compare the uid,
  which never changes, so the rules and pages stay right when an account's email is changed
  (Firebase itself signs every device out then, so each asks for the password once), and a stranger who makes an account with a freed old email gets nothing. The emails are
  used only to sign in. The uids are public (they are in the rules too); a test keeps
  `js/config.js` and `firestore.rules` the same.
- **Never delete either account.** A new account gets a new uid, and the rules and pages
  refuse it until both are updated with the new uid (rules first, then the page).
- Both accounts live in Firebase → Authentication (Email/Password provider), and only a
  password sign-in counts. Anonymous sign-in is not accepted by the rules.
- The emails are `*.mgh-ed-voting.invalid` (reserved, can never be registered), since
  Oct 2026. The earlier ones were on a domain nobody owned, so anyone could have bought it
  and reset a password; since step 11 they are gone from the code (see `CHANGES.md`).

**Rollback:** if newly published rules misbehave, put the previous version back:
Firebase console → Firestore Database → **Rules** lists every published version, so
pick the one before and publish it again. Or `git revert` the change here and deploy
again (below). Never open the database to everyone as a fix: the ballots carry names.
Never go below the rules the live page needs: if you do, the console says "needs a
database update" when it loads. Every publish is tagged `rules-voting-<release>-<date>`
(the newest tag is what is live); the old `rules-voting-R1` to `R9` tags are the October
upgrade steps only and must never be published now.
**Close any open motion before rolling the page back**, then roll back one step at a time:
the page first, then its rules. **A page rollback goes forward** (since voting-21): on a
branch, `python3 tests/set_version.py --snapshot`, then `git revert -m 1 <merge>`, then
`python3 tests/set_version.py voting-N+1` (the next number after the live one; it refuses a
lower one). Run the tests: if `test_versions` says a name the live release imports is
missing, keep it (a harmless stub is fine) until it passes. Merge by pull request, then
reload open consoles and projectors (they also say "A newer version is available" by
themselves). A bare `git revert` of a release fails CI: the number would go down, and open
pages would never be told, and a browser could mix the two releases' files.
`git revert -m 1` goes through cleanly only for the newest release (every release rewrites
every `?v=` line and the version files). For an older one use
`git revert -m 1 --no-commit <merge>`, take either side of each `?v=` line and version file,
resolve real code by hand, then run the two `set_version.py` steps above.
**Never undo a release by shrinking the ED account list**: phones signed in on a dropped
account would be asked for the ED password again, and the password tools would stop
changing that account's password. The account lists only grow.
**Never put back rules older than a release that added ED accounts (voting-17, voting-20)
while that release's page is live**: the older rules do not know the newer accounts, so
phones saved on them are refused. Roll the page back first. (Since voting-21 a refused
phone moves to ed@, which every rules version lists, and says "The voting database is
needs an update. Tell the chair" if it is refused again.)

### Publishing the rules from the command line

`firebase.json` and `.firebaserc` point the Firebase CLI at this project
(`ed-motion-voting-99b96`) and at `firestore.rules`, so the console paste can be replaced by:

```bash
cd tests/rules && npm install && cd ../..   # the Firebase tool the lockfile pins
./tests/rules/node_modules/.bin/firebase login     # once, as the department Google account
./tests/rules/node_modules/.bin/firebase deploy --only firestore:rules
```

Run them from the repo root (where `firebase.json` is). Use this pinned copy, never
`npx`: `npx` runs whatever version npm has newest that day with the department login,
while the lockfile's version has passed Dependabot's 14-day wait and the tests.

`--only firestore:rules` publishes the rules and nothing else. Never publish during a
live meeting. Run `cd tests/rules && npm install && npm test` first (Firestore emulator).
The page code and the rules work in pairs: **publish the rules first**, then merge the
page change they belong to (see `CHANGES.md`). The previous page keeps working with
the new rules, so nothing breaks in between.

### After an update

- Close and reopen every console and projector tab after an update reaches the site.
  An open console, projector or voting page also says "A newer version is available.
  Reload." (since voting-21 the voting page too; it reloads by itself when someone comes
  back to the tab with no motion open and no vote being sent).
- After the account email change, every phone and the console ask for the password
  once: the ED password for voters, the Admin password for the console. Then it is
  back to normal.
- Browsers keep the site's files for up to 10 minutes, so for a short time a page can
  mix old and new files and stay on "Starting...": reload it. Since voting-21 a page
  whose code is of another release says "This page is a mix of two versions. Reload."
  and keeps working. To check a new version straight away, use a private window, or
  wait 10 minutes.
- What the "Starting..." line means (since voting-23): "Still loading. ... Keep this page
  open." is a slow connection (a reload starts over and takes longer); after 45 seconds it
  adds to reload or switch to mobile data. "Could not load this page" means the phone
  could not fetch the Firebase files: switch from Wi-Fi to mobile data, or turn off a
  content blocker or VPN. Once the page is running, "Still connecting..." means it is
  online and waiting for the voting database, and "No connection" means the phone is
  offline or lost the connection.
