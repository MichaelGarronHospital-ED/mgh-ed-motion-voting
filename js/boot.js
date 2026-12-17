// ============================================================================
//  BEFORE THE PAGE'S CODE RUNS (voting-23, G82)
// ============================================================================
// A plain script, not a module, loaded before each page's module. It needs
// nothing else, so it still runs when the Firebase files cannot load (a content
// blocker, a VPN or a network filter stops www.gstatic.com) and the page's own
// code never starts. It only changes the "Starting..." line (.boot-note), and
// only while that line is still in the page: vote.js and screen.js replace it
// and admin.js removes it as soon as they start, so a page that has started is
// never touched.
//   - A script that fails to load (a module whose imports could not be
//     fetched fails on its <script> element): "Could not load this page" and
//     what to try.
//   - 8 s: "Still loading", keep the page open (a reload starts over, slower).
//   - 45 s: the reload and mobile data advice as well.
(function () {
  "use strict";
  var COULD_NOT = "Could not load this page. Reload it. If it still does not load, turn off any content blocker " +
    "or VPN, or switch from Wi-Fi to mobile data. If you still cannot vote, tell the chair.";
  var SLOW = "Still loading. On a slow connection this can take a minute. Keep this page open.";
  var SLOWER = " If nothing changes, reload the page or switch to mobile data. A content blocker or VPN can also stop it.";
  var failed = false;
  function say(text) {
    var note = document.querySelector(".boot-note");
    if (note) note.textContent = text;
    return !!note;
  }
  window.addEventListener("error", function (e) {
    var t = e.target;
    if (!t || t.tagName !== "SCRIPT") return;
    if (say(COULD_NOT)) failed = true;
  }, true);
  setTimeout(function () { if (!failed) say(SLOW); }, 8000);
  setTimeout(function () { if (!failed) say(SLOW + SLOWER); }, 45000);
})();
