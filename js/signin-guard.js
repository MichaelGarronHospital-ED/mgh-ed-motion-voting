// ============================================================================
//  SIGN-IN GUARD (voting-17): fewer wrong passwords reach Google.
//
//  Google pauses sign-in on an account after many wrong passwords
//  (auth/too-many-requests); then even the right password is refused. On
//  2026-12-11 every phone used ONE shared ED account, about 120 refused sign-ins
//  in 45 minutes paused it, and everyone not already signed in was locked out.
//  Since voting-17 the ED password opens many accounts (forty since voting-20;
//  db.js voterSignIn);
//  this keeps each device from adding wrong tries to any of them:
//  - a password Google refused as wrong is sent at most once more from the same
//    page, to the device's next ED account (the first may be an odd one out),
//    then not again (Safari offers to save a password before it knows it was
//    wrong, then fills it in again);
//  - from the 2nd wrong try in a row the device waits before the next one
//    (5 s, then 15 s, then 60 s; on the Admin page 30 s, then 2 and 5 minutes:
//    the Admin password opens ONE account, with no other to hand over to);
//  - after "too many tries" it waits 5 minutes (Admin: 10): every extra try can
//    make the pause longer;
//  - from the 2nd "couldn't reach the sign-in service" in a row it waits 5 s,
//    then 15 s (Google may have counted a try whose answer was lost);
//  - a password the phone filled in by itself (a saved one, often from before a
//    password change) goes to Google at most twice (once to the next ED account,
//    as above); refused, the device sends that saved password no more until it
//    has signed in, even after a reload, and asks for it
//    typed by hand (voting-19; a stress test showed saved old passwords were half
//    of a room's wrong tries the day after a change). Since voting-23 only the
//    refused saved value is held: another saved entry (the right one, after a
//    wrong pick) still goes. Typed by hand, a password goes as before.
//  It also keeps a short list of this device's failed sign-ins (time, page,
//  Firebase's code, and since voting-23 which ED account answered; never a
//  password) and sends it to the database once the
//  device is signed in (`signins`, Admin only; the console's Settings shows it),
//  so the next "I couldn't sign in" comes with its cause.
//
//  Kept per account in localStorage, so the voting page and the projector share
//  it and a reload does not skip a wait. A refused password is kept for 5 minutes,
//  so a reload does not send it again (voting-23: a password announced wrong, and
//  people reloading, paused most accounts in the stress test). It is never stored
//  itself: only a short tag, 8 hex characters of SHA-256 of a random salt made on
//  this device (mv_signin_salt) and the password, which cannot give the password
//  back. It is wiped at sign-in. Without crypto.subtle or storage the tag is
//  skipped and only the page that tried a password remembers it, as before.
// ============================================================================
import { isWrongPassword, signInErrorText, sendSignInReport, edSlot } from "./db.js?v=voting-24";

// Seconds to wait after the nth wrong try in a row, and the wait after
// auth/too-many-requests (also the longest wait: anything longer was a clock set
// back). The Admin password opens one account, so its device waits longer (voting-23).
const PROFILES = {
  ed: { WAIT_S: [0, 0, 5, 15, 60], PAUSE_MS: 5 * 60 * 1000 },
  leader: { WAIT_S: [0, 0, 30, 120, 300], PAUSE_MS: 10 * 60 * 1000 },
};
const NET_WAIT_S = [0, 0, 5, 15];   // after the nth "couldn't reach the sign-in service" in a row
const TAGS_MAX = 10;                // refused passwords kept (as tags) per account
const RESET_MS = 15 * 60 * 1000;    // wrong tries further apart than this start again at 1
const LOG_MAX = 30;
const FORGET_MS = 5 * 60 * 1000;    // a refused password may be tried again after this (it may have become right)
const CLAIM_MS = 20 * 1000;         // one tab sends the report; another waits this long before taking over
const FILLED_MS = 30 * 24 * 3600 * 1000;   // a refused filled-in password is remembered until a sign-in, or this long

const memory = {};                  // when localStorage is refused (some private modes)
const key = (acct) => `mv_signin_${acct}`;
function load(acct) {
  try { const s = JSON.parse(localStorage.getItem(key(acct)) || "null"); if (s && typeof s === "object") return s; }
  catch (e) { /* private mode */ }
  return { ...(memory[acct] || {}) };
}
function save(acct, s) {
  memory[acct] = s;
  try { localStorage.setItem(key(acct), JSON.stringify(s)); } catch (e) { /* private mode */ }
}

// The words each screen uses: the wrong-password sentence, the password's name,
// and who to check it with.
export const ED_WORDS = { wrong: "That's not the ED password.", name: "the ED password", ask: "Check it with the chair" };
export const ADMIN_WORDS = { wrong: "Incorrect password.", name: "the Admin password", ask: "Check it" };

// A refused password is kept across reloads only as this tag (see the header):
// SHA-256 of this device's random salt and the password, cut to 8 hex characters.
// null when the browser has no crypto.subtle or keeps no storage: then only the
// page that tried a password remembers it.
const SALT_KEY = "mv_signin_salt";
const hex = (bytes) => [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
async function tagOf(pw) {
  try {
    let salt = localStorage.getItem(SALT_KEY);
    if (!/^[0-9a-f]{32}$/.test(salt || "")) {
      salt = hex(crypto.getRandomValues(new Uint8Array(16)));
      localStorage.setItem(SALT_KEY, salt);
      if (localStorage.getItem(SALT_KEY) !== salt) return null;
    }
    const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(salt + "\n" + pw));
    return hex(new Uint8Array(d).slice(0, 4));
  } catch (e) { return null; }
}

export function signInGuard(acct, page, now = () => Date.now()) {
  const { WAIT_S, PAUSE_MS } = PROFILES[acct] || PROFILES.ed;
  const refused = new Map();        // password -> { t: when refused, n: refusals, by: Set of the ED accounts that refused it ("any" if not known) }
  const me = Math.random().toString(36).slice(2);
  let sending = null;
  const left = () => {
    const ms = (Number(load(acct).until) || 0) - now();
    return ms > 0 && ms <= PAUSE_MS ? ms : 0;   // longer than any wait: the clock was set back, so it is over
  };
  // A password refused by one ED account goes once to the next (that account may
  // be the odd one out: a password change that stopped part way); refused by two,
  // or by the Admin account, it is wrong (review 2026-12-12). This page's own list,
  // then the tags kept for this account (a reload in between).
  const fresh = (r) => !!r && now() - Number(r.t) >= 0 && now() - Number(r.t) < FORGET_MS;
  const blocks = (n, by) => by.includes("any") || n >= 2 || by.includes(edSlot());
  // The refusal that holds this password back ({ t, by }), or null.
  const wasRefused = (typed, h) => {
    const r = refused.get(typed);
    if (fresh(r) && blocks(r.n, [...r.by])) return { t: Number(r.t), by: [...r.by] };
    if (!fresh(r)) refused.delete(typed);
    const x = h ? tags(load(acct)).find((t) => t.h === h) : null;
    return x && tagBlocks(x) ? { t: Number(x.t), by: Array.isArray(x.by) ? x.by : ["any"] } : null;
  };
  const tagBlocks = (x) => blocks(Number(x.n) || 1, Array.isArray(x.by) ? x.by : ["any"]);
  const tags = (s) => (Array.isArray(s.refused) ? s.refused : []).filter((t) => t && typeof t.h === "string" && fresh(t));
  return {
    waitLeft: left,
    // What to say while a wait from an earlier try (this page or another) is still on.
    pending(words) {
      if (!left()) return null;
      const s = load(acct);
      return s.reason === "wrong" ? wrongText(words, s.wrong || 2) : errText({ code: s.reason || "" }, words);
    },
    // Sign in, or say why not (null when signed in). filled: the browser put the
    // password in the box, not the person (watchFilled).
    async attempt(typed, signIn, words, { filled = false } = {}) {
      if (left()) return this.pending(words) || "Please wait a moment, then try again.";
      const h = await tagOf(typed);
      if (filled && filledRefused(h)) return `Your phone filled in a saved password that was refused before. Clear the box and type ${words.name} by hand (pasting is fine).`;
      const held = wasRefused(typed, h);
      if (held) return heldText(held, words, filled);
      try { await signIn(typed); }
      catch (e) { return failed(e, typed, words, filled, h); }
      const s = load(acct);
      delete s.wrong; delete s.last; delete s.until; delete s.reason; delete s.filled;
      delete s.filledH; delete s.refused; delete s.net;
      save(acct, s);
      this.flush();
      return null;
    },
    // Send the failed sign-ins noted on this device (needs a sign-in). They stay
    // on the device until the database has them (offline, or rules not yet published).
    // One tab sends (a claim in localStorage), so two open tabs do not send the list
    // twice. Returns the send in progress, so a page can wait for it before reloading.
    flush() {
      if (!sending) sending = send().finally(() => { sending = null; });
      return sending;
    },
    // Before leaving the page mid-send: let the next page send it (a rare duplicate
    // beats a report held back).
    release() {
      const s = load(acct);
      if (s.claim && s.claim.by === me) { delete s.claim; save(acct, s); }
    },
    // This device's failed sign-ins, oldest first.
    log: () => (load(acct).log || []).slice(),
  };
  // Is this filled-in password one that was refused? `filled` is when; since
  // voting-23 `filledH` lists the refused saved values' tags. A `filled` with no
  // list was left by an older page: on the ED pages it still holds every saved
  // password until a sign-in, as that page said; on the Admin page it may be the
  // trap one wrong pick of a saved entry set, so it is not honoured there.
  function filledFresh(s) {
    const at = Number(s.filled) || 0, t = now();
    return at > 0 && t - at >= 0 && t - at < FILLED_MS;
  }
  function filledRefused(h) {
    const s = load(acct);
    if (!filledFresh(s)) return false;
    if (!Array.isArray(s.filledH)) return acct !== "leader";
    return !h || s.filledH.includes(h);
  }
  // Why a password is not sent again. Refused by two ED accounts, it says so, and
  // names the other likely cause: a password change that stopped part way left some
  // accounts on the old password (voting-23, G36). Someone who typed it by hand is
  // not told to type it by hand; a copy the phone filled in by itself is.
  function heldText(held, words, filled) {
    if (filled) return `Your phone filled in a saved password that was refused before. Clear the box and type ${words.name} by hand (pasting is fine).`;
    const eds = new Set(held.by.filter((k) => Number.isInteger(k)));
    if (acct !== "leader" && eds.size >= 2) {
      const min = Math.max(1, Math.ceil((FORGET_MS - (now() - held.t)) / 60000));
      return `Two ED accounts refused this password, so this phone won't send it again for ${min} min. ${words.ask}, and check Caps Lock. If the ED password was just changed, ask Admin to press Finish the change on the passwords page.`;
    }
    return `That's the password that was just refused. ${words.ask}, and check Caps Lock. Reloading does not help.`;
  }
  // The Admin password opens one account: its pause gets its own words.
  function errText(e, words) {
    const c = String((e && e.code) || "");
    if (acct === "leader" && c.includes("too-many-requests"))
      return `Sign-in is paused after too many wrong passwords. This device waits 10 minutes. Ask anyone else trying the Admin password to stop too: every extra try can make the pause longer. A console that is already signed in keeps working. (${c})`;
    return signInErrorText(e, words.wrong);
  }
  async function send() {
    const s0 = load(acct), t = now();
    // At most LOG_MAX in one report (the rules refuse more); any older ones go next time.
    const sent = (Array.isArray(s0.log) ? s0.log : []).filter((e) => e && Number.isFinite(e.at)).slice(-LOG_MAX);
    if (!sent.length) return;
    if (s0.claim && s0.claim.by !== me && Math.abs(t - (Number(s0.claim.at) || 0)) < CLAIM_MS) return;   // another tab is sending
    s0.claim = { by: me, at: t };
    save(acct, s0);
    try {
      // "time page code", and since voting-23 the ED account that answered ("ed-7"),
      // so one account without the ED password stands out in the console. The
      // previous console reads the fourth word as part of the code, and still
      // names the reason.
      const lines = sent.map((e) => `${new Date(e.at).toISOString()} ${String(e.page)} ${String(e.code)}`
        + (Number.isInteger(e.ed) && e.ed >= 0 ? ` ed-${e.ed}` : "")).join("\n");
      await sendSignInReport(acct, lines, (typeof navigator !== "undefined" && navigator.userAgent) || "");
      const s = load(acct);
      s.log = (Array.isArray(s.log) ? s.log : []).filter((e) => !sent.some((x) => x.at === e.at && x.page === e.page && x.code === e.code));
      save(acct, s);
    } catch (e) { /* kept for the next sign-in */ }
    finally {
      const s = load(acct);
      if (s.claim && s.claim.by === me) { delete s.claim; save(acct, s); }
    }
  }
  function failed(e, typed, words, filled, h) {
    const s = load(acct), t = now(), code = String((e && e.code) || "unknown").slice(0, 60);
    const entry = { at: t, page, code };
    if (e && Number.isInteger(e.edAccount)) entry.ed = e.edAccount;   // which ED account answered (voting-23)
    s.log = [...(Array.isArray(s.log) ? s.log : []), entry].slice(-LOG_MAX);
    let msg;
    if (isWrongPassword(e)) {
      const r = refused.get(typed);
      const live = r && t - r.t >= 0 && t - r.t < FORGET_MS;
      const by = live ? r.by : new Set();
      by.add(e && Number.isInteger(e.edAccount) ? e.edAccount : "any");
      const n = (live ? r.n : 0) + 1;
      refused.set(typed, { t, n, by });   // refused twice, by any accounts: not sent again
      if (h) {                            // and kept across a reload, as a tag only
        const all = tags(s), prev = all.find((x) => x.h === h);
        const byAll = [...new Set([...(prev && Array.isArray(prev.by) ? prev.by : []), ...by])];
        const nAll = Math.max(n, ((prev && Number(prev.n)) || 0) + 1);
        s.refused = [...all.filter((x) => x.h !== h), { h, t, n: nAll, by: byAll }].slice(-TAGS_MAX);
      }
      delete s.net;
      const recent = s.last && t >= s.last && t - s.last < RESET_MS;   // a clock set back starts again too
      s.wrong = (recent ? Number(s.wrong) || 0 : 0) + 1;
      s.last = t;
      s.until = t + WAIT_S[Math.min(s.wrong, WAIT_S.length - 1)] * 1000;
      s.reason = "wrong";
      msg = wrongText(words, s.wrong);
      if (filled) {
        // Refused by one ED account it may still be right (that account may be the odd
        // one out, db.js voterSignIn): it goes once to the next before the rule starts.
        // Held is this saved value (its tag), not every saved one: a browser with
        // both passwords saved still offers the right one after a wrong pick.
        // An older page's "hold every saved password" (a fresh `filled` with no
        // list) is kept as it is on the ED pages.
        const x = h ? tags(s).find((y) => y.h === h) : null;
        if (n >= 2 || by.has("any") || (x && tagBlocks(x))) {
          const holdAll = filledFresh(s) && !Array.isArray(s.filledH) && acct !== "leader";
          const list = filledFresh(s) && Array.isArray(s.filledH) ? s.filledH : [];
          s.filled = t;
          if (h && !holdAll) s.filledH = [...list.filter((y) => y !== h), h].slice(-TAGS_MAX);
        }
        msg += ` Your phone filled it in: it may be an old or the wrong saved password. Clear the box and type ${words.name} by hand.`;
      }
    } else if (code.includes("network-request-failed") || code.includes("timeout")) {
      // The answer was lost (Google may still have counted a wrong password): the
      // next try goes to another account (db.js), and from the 2nd in a row this
      // device waits. Never counted toward the saved-password rule: that would
      // hold a right saved password on a bad signal.
      s.net = (Number(s.net) || 0) + 1;
      const w = NET_WAIT_S[Math.min(s.net, NET_WAIT_S.length - 1)];
      if (w) { s.until = t + w * 1000; s.reason = code; }
      msg = errText(e, words);
    } else {
      delete s.net;
      if (code.includes("too-many-requests")) { s.until = t + PAUSE_MS; s.reason = code; }
      msg = errText(e, words);
    }
    save(acct, s);
    return msg;
  }
}
function wrongText(words, n) {
  return n >= 2 ? `${words.wrong} ${words.ask} before trying again: many wrong tries pause sign-in.` : words.wrong;
}

// Was the password in this box put there by the browser (a saved password) rather
// than typed? Browsers mark a box they filled (:autofill) until it is edited, and
// fill it with an input event that has no inputType (or insertReplacementText);
// typing, pasting and deleting each have their own inputType. Clearing the box
// and typing always reads as typed, so a person can never be stuck.
export function watchFilled(input) {
  let filled = false;
  input.addEventListener("input", (e) => {
    const t = (e && e.inputType) || "";
    filled = !!input.value && (t === "" || t === "insertReplacementText");
  });
  const marked = () => [":autofill", ":-webkit-autofill"].some((sel) => { try { return input.matches(sel); } catch (x) { return false; } });
  return () => !!input.value && (filled || marked());
}

// Shows a wait on the button ("Wait 12 s") and gives the button back when it ends.
export function holdButton(btn, guard, label) {
  clearInterval(btn._hold);
  const tick = () => {
    const ms = guard.waitLeft();
    if (!btn.isConnected || !ms) { clearInterval(btn._hold); btn.disabled = false; btn.textContent = label; return; }
    btn.disabled = true;
    const s = Math.ceil(ms / 1000);
    btn.textContent = s > 90 ? `Wait ${Math.ceil(s / 60)} min` : `Wait ${s} s`;
  };
  tick();
  if (btn.disabled) btn._hold = setInterval(tick, 1000);
}

// "Caps Lock is on." under a password box while it is (voting-23): a refused
// password typed with Caps Lock on looks right to the person who typed it.
// Does nothing when the hint is missing (an older page). There is no "Show
// password": the Admin console is often on the room's projector.
export function watchCapsLock(input, hint) {
  if (!input || !hint) return;
  const show = (e) => {
    if (e && typeof e.getModifierState === "function") hint.classList.toggle("hide", !e.getModifierState("CapsLock"));
  };
  input.addEventListener("keydown", show);
  input.addEventListener("keyup", show);
  input.addEventListener("blur", () => hint.classList.add("hide"));
}
