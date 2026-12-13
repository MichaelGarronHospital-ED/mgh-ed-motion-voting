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
//    (5 s, then 15 s, then 60 s);
//  - after "too many tries" it waits 5 minutes: every extra try can make the
//    pause longer;
//  - a password the phone filled in by itself (a saved one, often from before a
//    password change) goes to Google at most twice (once to the next ED account,
//    as above); refused, the device sends no filled-in password again until it
//    has signed in, even after a reload, and asks for it
//    typed by hand (voting-19; a stress test showed saved old passwords were half
//    of a room's wrong tries the day after a change). Only the fact is kept, never
//    the password. Typed by hand, a password goes as before.
//  It also keeps a short list of this device's failed sign-ins (time, page,
//  Firebase's code; never a password) and sends it to the database once the
//  device is signed in (`signins`, Admin only; the console's Settings shows it),
//  so the next "I couldn't sign in" comes with its cause.
//
//  Kept per account in localStorage, so the voting page and the projector share
//  it and a reload does not skip a wait. Refused passwords are kept only in
//  memory, for the page that tried them, and only for 5 minutes.
// ============================================================================
import { isWrongPassword, signInErrorText, sendSignInReport, edSlot } from "./db.js?v=voting-21";

const WAIT_S = [0, 0, 5, 15, 60];   // seconds to wait after the nth wrong try in a row
const PAUSE_MS = 5 * 60 * 1000;     // after auth/too-many-requests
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

export function signInGuard(acct, page, now = () => Date.now()) {
  const refused = new Map();        // password -> { t: when refused, n: refusals, by: Set of the ED accounts that refused it ("any" if not known) }
  const me = Math.random().toString(36).slice(2);
  let sending = null;
  const left = () => {
    const ms = (Number(load(acct).until) || 0) - now();
    return ms > 0 && ms <= PAUSE_MS ? ms : 0;   // longer than any wait: the clock was set back, so it is over
  };
  // A password refused by one ED account goes once to the next (that account may
  // be the odd one out: a password change that stopped part way); refused by two,
  // or by the Admin account, it is wrong (review 2026-12-12).
  const wasRefused = (typed) => {
    const r = refused.get(typed);
    if (r && now() - r.t >= 0 && now() - r.t < FORGET_MS) return r.by.has("any") || r.n >= 2 || r.by.has(edSlot());
    refused.delete(typed);
    return false;
  };
  return {
    waitLeft: left,
    // What to say while a wait from an earlier try (this page or another) is still on.
    pending(words) {
      if (!left()) return null;
      const s = load(acct);
      return s.reason === "wrong" ? wrongText(words, s.wrong || 2) : signInErrorText({ code: s.reason || "" }, words.wrong);
    },
    // Sign in, or say why not (null when signed in). filled: the browser put the
    // password in the box, not the person (watchFilled).
    async attempt(typed, signIn, words, { filled = false } = {}) {
      if (left()) return this.pending(words) || "Please wait a moment, then try again.";
      if (filled && filledRefused()) return `Your phone filled in a saved password, and it was refused before: it is probably an old one. Clear the box and type ${words.name} by hand.`;
      if (wasRefused(typed)) return `That's the password that was just refused. Clear the box and type ${words.name} by hand.`;
      try { await signIn(typed); }
      catch (e) { return failed(e, typed, words, filled); }
      const s = load(acct);
      delete s.wrong; delete s.last; delete s.until; delete s.reason; delete s.filled;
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
  function filledRefused() {
    const at = Number(load(acct).filled) || 0, t = now();
    return at > 0 && t - at >= 0 && t - at < FILLED_MS;
  }
  async function send() {
    const s0 = load(acct), t = now();
    const sent = (Array.isArray(s0.log) ? s0.log : []).filter((e) => e && Number.isFinite(e.at));
    if (!sent.length) return;
    if (s0.claim && s0.claim.by !== me && Math.abs(t - (Number(s0.claim.at) || 0)) < CLAIM_MS) return;   // another tab is sending
    s0.claim = { by: me, at: t };
    save(acct, s0);
    try {
      const lines = sent.map((e) => `${new Date(e.at).toISOString()} ${String(e.page)} ${String(e.code)}`).join("\n");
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
  function failed(e, typed, words, filled) {
    const s = load(acct), t = now(), code = String((e && e.code) || "unknown").slice(0, 60);
    s.log = [...(Array.isArray(s.log) ? s.log : []), { at: t, page, code }].slice(-LOG_MAX);
    let msg;
    if (isWrongPassword(e)) {
      const r = refused.get(typed);
      const fresh = r && t - r.t >= 0 && t - r.t < FORGET_MS;
      const by = fresh ? r.by : new Set();
      by.add(e && Number.isInteger(e.edAccount) ? e.edAccount : "any");
      const n = (fresh ? r.n : 0) + 1;
      refused.set(typed, { t, n, by });   // refused twice, by any accounts: not sent again
      const recent = s.last && t >= s.last && t - s.last < RESET_MS;   // a clock set back starts again too
      s.wrong = (recent ? Number(s.wrong) || 0 : 0) + 1;
      s.last = t;
      s.until = t + WAIT_S[Math.min(s.wrong, WAIT_S.length - 1)] * 1000;
      s.reason = "wrong";
      msg = wrongText(words, s.wrong);
      if (filled) {
        // Refused by one ED account it may still be right (that account may be the odd
        // one out, db.js voterSignIn): it goes once to the next before the rule starts.
        if (n >= 2 || by.has("any")) s.filled = t;
        msg += ` Your phone filled it in: it may be an old saved password. Clear the box and type ${words.name} by hand.`;
      }
    } else {
      if (code.includes("too-many-requests")) { s.until = t + PAUSE_MS; s.reason = code; }
      msg = signInErrorText(e, words.wrong);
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
