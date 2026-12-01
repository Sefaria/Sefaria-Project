// Siddur personalization: the nusach constant and pure helpers.
// This is the one frontend module that names a siddur title. The Python side keeps the same
// keys in NUSACH_KEYS (sefaria/constants/model.py); keep the two in step.
import Sefaria from './sefaria';
import $ from './sefariaJquery';
import { withNext } from '../auth/utils';

export const NUSACH_KEYS = ['ashkenaz', 'sefard', 'edot', 'chabad'];

export const NUSACH_COOKIE = 'siddur_nusach'; // session cookie, path /
export const PICKER_SEEN_COOKIE = 'siddur_picker_seen'; // session cookie, path /
export const FEATURE_FLAG = 'siddur_personalization'; // key inside Sefaria.remoteConfig
export const SAVE_NUSACH_PATH = '/api/siddur/save-nusach';

// Display names are interface strings (siddur.nusach.<key>); `book` is the book the nusach opens.
// `versions` pins a version when the book's merged default is wrong: Edot HaMizrach's merged
// English includes a Portuguese version.
export const NUSACHIM = {
  ashkenaz: { book: 'The Koren Shalem Siddur; Ashkenaz' },
  sefard: { book: 'Siddur Sefard' },
  edot: {
    book: 'Siddur Edot HaMizrach',
    versions: { en: { languageFamilyName: 'english', versionTitle: 'Sefaria Community Translation' }, he: null },
  },
  chabad: { book: 'Weekday Siddur Chabad' },
};

// The five starter links, in order. Each `ref` is the section path after the book title; every
// one is a leaf section, because /api/v3/texts/ refuses a parent node on in-app navigation.
// `parent` is the service's parent node, used by the switch rule; null when the link has none.
// Candidates from the Index records, not yet confirmed by content.
export const STARTER_LINKS = [
  {
    key: 'shacharit',
    refs: {
      ashkenaz: { ref: 'Weekdays, On Waking', parent: null },
      sefard: { ref: 'Weekday Shacharit, Morning Blessings', parent: 'Weekday Shacharit' },
      edot: { ref: 'Weekday Shacharit, Petichat Eliyahu', parent: 'Weekday Shacharit' },
      chabad: { ref: 'Shacharit, Upon Arising', parent: 'Shacharit' },
    },
  },
  {
    key: 'mincha',
    refs: {
      ashkenaz: { ref: 'Weekdays, Minha for Weekdays', parent: null },
      sefard: { ref: 'Weekday Mincha, Korbanot', parent: 'Weekday Mincha' },
      edot: { ref: 'Weekday Mincha, Offerings', parent: 'Weekday Mincha' },
      chabad: { ref: 'Mincha, Korbanot', parent: 'Mincha' },
    },
  },
  {
    key: 'maariv',
    refs: {
      ashkenaz: { ref: "Weekdays, Ma'ariv for Weekdays", parent: null },
      sefard: { ref: 'Weekday Maariv, The Shema', parent: 'Weekday Maariv' },
      edot: { ref: 'Weekday Arvit, Barchu', parent: 'Weekday Arvit' },
      chabad: { ref: 'Maariv', parent: null },
    },
  },
  {
    key: 'birkat_hamazon',
    refs: {
      ashkenaz: { ref: 'Giving Thanks, Birkat HaMazon; Grace after Meals', parent: null },
      sefard: { ref: 'Birchat HaMazon, Birchat HaMazon', parent: 'Birchat HaMazon' },
      edot: { ref: 'Post Meal Blessing', parent: null },
      chabad: { ref: 'Blessings, Birkat HaMazon', parent: null },
    },
  },
  {
    key: 'tefilat_haderech',
    refs: {
      ashkenaz: { ref: "Giving Thanks, The Traveler's Prayer", parent: null },
      sefard: { ref: "Blessings, Traveler's Prayer", parent: null },
      edot: { ref: "Assorted Blessings and Prayers, Traveler's Prayer", parent: null },
      chabad: { ref: "Blessings, The Travelers' Prayer", parent: null },
    },
  },
];

export const isNusach = (key) => NUSACH_KEYS.includes(key);

export function isSiddurCategoryPage(categories) {
  // Exactly Liturgy › Siddur (the category page /siddur replaces); deeper paths are untouched.
  const cats = (categories || []).filter(Boolean);
  return cats.length === 2 && cats[0] === 'Liturgy' && cats[1] === 'Siddur';
}

export const isSiddurPersonalizationOn = () => !!(Sefaria.remoteConfig && Sefaria.remoteConfig[FEATURE_FLAG]);

export const bookForNusach = (nusach) => (isNusach(nusach) ? NUSACHIM[nusach].book : null);

export const versionsForNusach = (nusach) => (isNusach(nusach) && NUSACHIM[nusach].versions) || null;

export function nusachOfBook(title) {
  // From the book's TOC entry. Nothing until the tagging script has run in this environment.
  const index = title ? Sefaria.index(title) : null;
  return index && isNusach(index.nusach) ? index.nusach : null;
}

export function defaultNusach(countryCode = Sefaria.countryCode) {
  // Used only when the reader has not chosen a nusach. Never saved.
  return (countryCode || '').toLowerCase() === 'il' ? 'edot' : 'ashkenaz';
}

export function starterLinks(nusach) {
  // [{key, ref, parent}] with full refs (book title, comma, path) for `nusach`.
  const book = bookForNusach(nusach);
  if (!book) {
    return [];
  }
  return STARTER_LINKS.map(({ key, refs }) => ({
    key,
    ref: `${book}, ${refs[nusach].ref}`,
    parent: refs[nusach].parent ? `${book}, ${refs[nusach].parent}` : null,
  }));
}

export function normalizeSiddurRef(ref) {
  // Section part of a ref, comparable as a string: underscores to spaces, the trailing spaces some
  // Siddur Sefard node titles carry removed, and any paragraph number or range dropped.
  return (ref || '')
    .replace(/_/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/ ,/g, ',')
    .trim()
    .replace(/ \d+(?:[-:]\d+)*$/, '');
}

export function isStarterRef(ref) {
  const norm = normalizeSiddurRef(ref);
  return NUSACH_KEYS.some((n) => starterLinks(n).some((link) => link.ref === norm));
}

export function switchTarget(ref, fromNusach, toNusach) {
  // The switch rule: from `ref` in a book of `fromNusach` to `toNusach`. If `ref` is a starter
  // link's ref for `fromNusach`, or sits under that link's recorded parent, the same link's ref in
  // the other book; otherwise the other book's table of contents (its title).
  const toBook = bookForNusach(toNusach);
  if (!toBook) {
    return null;
  }
  const norm = normalizeSiddurRef(ref);
  const i = starterLinks(fromNusach).findIndex(
    (link) => norm === link.ref || (link.parent && norm.startsWith(link.parent + ', '))
  );
  return i >= 0 ? starterLinks(toNusach)[i].ref : toBook;
}

export const isPickerSeen = () => !!$.cookie(PICKER_SEEN_COOKIE);

export const markPickerSeen = () => $.cookie(PICKER_SEEN_COOKIE, '1', { path: '/' }); // session cookie

export function siddurUrl(ref, nusach) {
  // In-app URL for `ref`, pinning the nusach's versions where needed.
  const versions = versionsForNusach(nusach);
  const query = versions ? Sefaria.util.getUrlVersionsParams(versions).replace(/^&/, '') : '';
  return '/' + Sefaria.normRef(ref) + (query ? '?' + query : '');
}

export function nusachLoginPath(flow, nusach, next) {
  // `flow` ('/login' or '/register') with `next` running through the save-on-login view, which
  // saves `nusach` once the reader is authenticated and then returns them to `next`.
  const save = `${SAVE_NUSACH_PATH}?nusach=${encodeURIComponent(nusach)}&next=${encodeURIComponent(next || '/')}`;
  return withNext(flow, save);
}

export function setNusach(key) {
  // Remember the reader's choice: on the profile when logged in, else in a session cookie.
  // An empty key clears a logged-in reader's saved nusach.
  if (key && !isNusach(key)) {
    return Promise.resolve();
  }
  Sefaria.siddurNusach = key || null;
  if (Sefaria._uid) {
    return Sefaria.editProfileAPI({ settings: { siddur: { nusach: key || '' } } });
  }
  if (key) {
    $.cookie(NUSACH_COOKIE, key, { path: '/' });
  } else {
    $.removeCookie && $.removeCookie(NUSACH_COOKIE, { path: '/' });
  }
  return Promise.resolve();
}
