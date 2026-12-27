// Siddur personalization ("My Siddur"): the reader's choice, and the helpers its components share.
// The siddurim offered come from the server as Sefaria.siddurBooks (SIDDUR_BOOKS in
// sefaria/helper/siddur.py, the one list); this module names no siddur title of its own.
import Sefaria from './sefaria';
import $ from './sefariaJquery';

const CHOICE_COOKIE = 'siddur_choice'; // session cookie, path /
const FEATURE_FLAG = 'siddur_personalization'; // key inside Sefaria.remoteConfig

// Mobile web only (product, 2026-12-23): on desktop (Sefaria.multiPanel, decided by the server from the User-Agent, so
// the server render agrees) My Siddur is off whatever the flag says: no sheet, settings button, menu item or saving.
const isSiddurPersonalizationOn = () =>
  !Sefaria.multiPanel && !!(Sefaria.remoteConfig && Sefaria.remoteConfig[FEATURE_FLAG]);

// [{key, names: {en, he}, books: [{id, title, nickname: {en, he}, versions?}]}], nusachim in order.
export const siddurNusachim = () => (Sefaria.siddurBooks && Sefaria.siddurBooks.nusachim) || [];

const nusachEntry = (key) => siddurNusachim().find((n) => n.key === key) || null;

const books = () => siddurNusachim().flatMap((n) => n.books.map((book) => ({ nusach: n.key, ...book })));

export const bookEntry = (title) => books().find((b) => b.title === title) || null;

// The nusach of a siddur My Siddur offers, or null for any other book.
export const nusachOfBook = (title) => bookEntry(title)?.nusach || null;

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

// The title of the siddur the reader chose, for this visit or on their account, or null. The choice is kept as the
// siddur's permanent id (Sefaria.siddurId), so it survives a change of title.
const chosenSiddur = () => books().find((b) => b.id === Sefaria.siddurId)?.title || null;

export const hasChoice = () => !!chosenSiddur();

// `title` when My Siddur is on and offers it, else null.
export const offeredSiddur = (title) => (isSiddurPersonalizationOn() && nusachOfBook(title) ? title : null);

// The siddur a logged-in reader saved to their account, when My Siddur is on, else null.
export const savedSiddur = () => (isSiddurPersonalizationOn() && Sefaria._uid ? chosenSiddur() : null);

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

export function setChoice(book) {
  // Remember the reader's choice: on the profile when logged in, else in a session cookie.
  const id = bookEntry(book)?.id;
  if (!id) {
    return Promise.resolve();
  }
  Sefaria.siddurId = id;
  if (Sefaria._uid) {
    return Sefaria.editProfileAPI({ settings: { siddur: id } });
  }
  $.cookie(CHOICE_COOKIE, id, { path: '/' });
  return Promise.resolve();
}
