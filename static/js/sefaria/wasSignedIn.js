// Whether to nudge a signed-out reader who has signed in in this browser before (WasSignedInNudge.jsx).
import Sefaria from './sefaria';
import $ from './sefariaJquery';

const DISMISSED_KEY = 'was_signed_in_nudge_dismissed';
const SESSION_KEY = 'was_signed_in_nudge_session'; // {lastActive, done}: done once the nudge had its chance
const NEW_SESSION_AFTER_MS = 30 * 60 * 1000; // away from the site

// `was_signed_in` is set by the server (sefaria/utils/was_signed_in.py). `_user`, set by Util.handleUserCookie,
// covers readers who signed out before that cookie existed.
const wasSignedIn = () => !Sefaria._uid && !!($.cookie('was_signed_in') || $.cookie('_user'));

const readSession = () => {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY)) || {};
  } catch {
    return {};
  }
};

const saveSession = (changes) => {
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify({ ...readSession(), lastActive: Date.now(), ...changes }));
  } catch {
    // no storage: every page load is a new session
  }
};

// Marks the reader as here now, and starts a new session if they were away long enough.
export const touchNudgeSession = () => {
  const { lastActive = 0 } = readSession();
  saveSession(Date.now() - lastActive >= NEW_SESSION_AFTER_MS ? { done: false } : {});
};

export const isNudgeDoneThisSession = () => !!readSession().done;
export const markNudgeDoneThisSession = () => saveSession({ done: true });

export const dismissNudgeForGood = () => {
  try {
    localStorage.setItem(DISMISSED_KEY, '1');
  } catch {
    // no storage: it shows again next session
  }
};

// For testing: ?reset_nudge=1 forgets "Not Now" and starts a new session.
export const resetNudgeIfAsked = () => {
  if (new URLSearchParams(window.location.search).get('reset_nudge') !== '1') return;
  try {
    localStorage.removeItem(DISMISSED_KEY);
    localStorage.removeItem(SESSION_KEY);
  } catch {
    // no storage: nothing to forget
  }
};

// Whether this reader is one the nudge is for. While they are, Google One Tap stays away (GoogleOneTap.jsx).
export const isNudgeCandidate = () => {
  if (!Sefaria.show_was_signed_in_nudge || !wasSignedIn()) return false;
  if (Sefaria.getBreakpoint() !== Sefaria.breakpoints.DESKTOP) return false;
  try {
    return !localStorage.getItem(DISMISSED_KEY);
  } catch {
    return true;
  }
};
