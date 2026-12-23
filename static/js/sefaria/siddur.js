// Siddur personalization ("My Siddur"): the reader's choice and pure helpers.
// The siddurim offered come from the server as Sefaria.siddurBooks (SIDDUR_BOOKS in
// sefaria/helper/siddur.py, the one list); this module names no siddur title of its own.
import Sefaria from './sefaria';
import $ from './sefariaJquery';

const NUSACH_COOKIE = 'siddur_nusach'; // session cookie, path /
const BOOK_COOKIE = 'siddur_book'; // session cookie, path /
const PICKER_SEEN_COOKIE = 'siddur_picker_seen'; // session cookie, path /
// Set by /api/siddur/save-choice once a save after login went through (sefaria/helper/siddur.py, SAVED_COOKIE).
const SAVED_COOKIE = 'siddur_saved';
const FEATURE_FLAG = 'siddur_personalization'; // key inside Sefaria.remoteConfig
const SAVE_CHOICE_PATH = '/api/siddur/save-choice';
const SWITCH_PATH = '/api/siddur/switch';

// Mobile web only (product, 2026-12-23): on desktop (Sefaria.multiPanel, decided by the server from the User-Agent, so
// the server render agrees) My Siddur is off whatever the flag says: no sheet, settings button, menu item or saving.
export const isSiddurPersonalizationOn = () =>
  !Sefaria.multiPanel && !!(Sefaria.remoteConfig && Sefaria.remoteConfig[FEATURE_FLAG]);

// [{key, names: {en, he}, books: [{title, nickname: {en, he}, versions?}]}], nusachim in order.
const siddurNusachim = () => (Sefaria.siddurBooks && Sefaria.siddurBooks.nusachim) || [];

export const nusachKeys = () => siddurNusachim().map((n) => n.key);

const isNusach = (key) => nusachKeys().includes(key);

const nusachEntry = (key) => siddurNusachim().find((n) => n.key === key) || null;

const bookEntry = (title) => {
  for (const n of siddurNusachim()) {
    const book = n.books.find((b) => b.title === title);
    if (book) {
      return { nusach: n.key, ...book };
    }
  }
  return null;
};

export function nusachOfBook(title) {
  // From the book's TOC entry (the Index's `nusach`). Nothing until the tagging script has run in
  // this environment, so nothing shows before then. Only a book My Siddur offers under that same
  // nusach counts, so a tag on any other Index cannot open the sheet or a switch from it.
  const index = title ? Sefaria.index(title) : null;
  const nusach = index && isNusach(index.nusach) ? index.nusach : null;
  return nusach && bookEntry(title)?.nusach === nusach ? nusach : null;
}

export function booksForNusach(key) {
  // Titles of the siddurim offered for `key`, in order. The first is preselected.
  const n = nusachEntry(key);
  return n ? n.books.map((b) => b.title) : [];
}

export function nusachName(key, lang = 'en') {
  const n = nusachEntry(key);
  return n ? n.names[lang] || n.names.en : '';
}

export function nickname(title, lang = 'en') {
  // The book's nickname in `lang`; an empty or missing one shows the book's own title.
  const book = bookEntry(title);
  const nick = book && book.nickname && book.nickname[lang];
  if (nick) {
    return nick;
  }
  if (lang === 'he') {
    const index = Sefaria.index(title);
    return (index && index.heTitle) || title;
  }
  return title;
}

export function isValidChoice(nusach, book) {
  const entry = bookEntry(book);
  return !!entry && entry.nusach === nusach;
}

export const hasChoice = () => isValidChoice(Sefaria.siddurNusach, Sefaria.siddurBook);

// `title` when My Siddur is on and offers it, else null.
export const offeredSiddur = (title) => (isSiddurPersonalizationOn() && nusachOfBook(title) ? title : null);

// The siddur a logged-in reader saved to their account, when My Siddur is on, else null.
export const savedSiddur = () =>
  isSiddurPersonalizationOn() && Sefaria._uid && hasChoice() ? Sefaria.siddurBook : null;

export function siddurUrl(ref, book) {
  // In-app URL for `ref`, pinning the book's versions where needed: Edot HaMizrach's merged
  // English includes a Portuguese version.
  const entry = bookEntry(book);
  const pinned = entry && entry.versions;
  let query = '';
  if (pinned) {
    const versions = {};
    if (pinned.en) {
      versions.en = { languageFamilyName: 'english', versionTitle: pinned.en };
    }
    if (pinned.he) {
      versions.he = { languageFamilyName: 'hebrew', versionTitle: pinned.he };
    }
    query = Sefaria.util.getUrlVersionsParams(versions).replace(/^&/, '');
  }
  return '/' + Sefaria.normRef(ref) + (query ? '?' + query : '');
}

export function saveChoicePath(nusach, book, next) {
  // The save-on-login view, as login's or registration's `next`.
  const params = new URLSearchParams({ nusach, book, next });
  return `${SAVE_CHOICE_PATH}?${params.toString()}`;
}

export function setChoice(nusach, book) {
  // Remember the reader's choice: on the profile when logged in, else in session cookies.
  if (!isValidChoice(nusach, book)) {
    return Promise.resolve();
  }
  Sefaria.siddurNusach = nusach;
  Sefaria.siddurBook = book;
  if (Sefaria._uid) {
    return Sefaria.editProfileAPI({ settings: { siddur: { nusach, book } } });
  }
  $.cookie(NUSACH_COOKIE, nusach, { path: '/' });
  $.cookie(BOOK_COOKIE, book, { path: '/' });
  return Promise.resolve();
}

export function findInSiddur(ref, book) {
  // Where `ref` lands in `book`: {how, url}, `how` one of same, prayer, fallback, service, book, and `url` the in-app
  // URL that opens it: the text, or for `book` the book's table of contents. Null when it can't be looked up.
  const params = new URLSearchParams({ ref, book });
  return Sefaria._ApiPromise(`${Sefaria.apiHost}${SWITCH_PATH}?${params.toString()}`).then(
    (result) =>
      result && !result.error
        ? { how: result.how, url: result.how === 'book' ? '/' + Sefaria.normRef(book) : siddurUrl(result.ref, book) }
        : null,
    () => null
  );
}

export const isPickerSeen = () => !!$.cookie(PICKER_SEEN_COOKIE);

export const markPickerSeen = () => $.cookie(PICKER_SEEN_COOKIE, '1', { path: '/' });

// True once, on the page a save after login lands on: reads and clears the server's signal.
export function takeSavedAfterLogin() {
  if (!$.cookie(SAVED_COOKIE)) {
    return false;
  }
  $.removeCookie(SAVED_COOKIE, { path: '/' });
  return true;
}
