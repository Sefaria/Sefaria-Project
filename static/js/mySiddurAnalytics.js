/**
 * My Siddur's GA4 events. The sheet and the menu note are messages, and the site menu is nav_clicked (uiAnalytics.js).
 * From flowAnalytics.js: whether a save worked is action_completed, with flow = my_siddur; the reader's preferences
 * button and Change are element_clicked, with flow = reader, like the reader's "Change translation" link.
 */
import FlowAnalytics from './sefaria/flowAnalytics';
import { nickname, nusachName } from './sefaria/siddur';

export const MY_SIDDUR = 'my_siddur';
const READER = 'reader';

const snakeCase = (label) =>
  label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '');

/* An option in the sheet, by its English label in either interface: 'edot_hamizrach'. */
export const nusachValue = (nusach) => snakeCase(nusachName(nusach, 'en'));

/* A siddur's label means little alone ("Standard"), so its nusach comes first: 'sefard_standard'. */
export const siddurValue = (nusach, book) => snakeCase(`${nusachName(nusach, 'en')} ${nickname(book, 'en')}`);

const errorCode = (error) => {
  if (!error || error.status === undefined) return 'unknown';
  return error.status ? `http_${error.status}` : 'network_error'; // 0: the request never got an answer
};

const siddurSaved = (book, status, error) =>
  FlowAnalytics.actionCompleted(MY_SIDDUR, {
    action: 'siddur_saved',
    status,
    error,
    itemType: 'book',
    itemId: book,
  });

/* The preferences button above a siddur text opened its menu (closing it isn't sent). */
export const trackPreferencesOpened = () =>
  FlowAnalytics.elementClicked(READER, {
    elementType: 'icon',
    elementValue: 'preferences',
    itemType: 'menu',
    itemId: 'preferences_menu',
  });

/* Change, in that menu: opens the sheet. */
export const trackChangeSiddur = () =>
  FlowAnalytics.elementClicked(READER, {
    elementType: 'button',
    elementValue: 'change_siddur',
    itemType: 'setting',
    itemId: MY_SIDDUR,
  });

/* Save to my account, logged in: reports the server's answer. `saving`: the request's promise. */
export const trackSave = (saving, book) =>
  saving.then(
    // The profile API answers 200 with an `error` when it refuses, e.g. when the session has ended.
    (answer) => (answer?.error ? siddurSaved(book, 'failure', 'unknown') : siddurSaved(book, 'success')),
    (error) => siddurSaved(book, 'failure', errorCode(error))
  );

/* Back from login with the choice saved. The server signals only a save that worked. */
export const trackSavedAfterLogin = (book) => siddurSaved(book, 'success');
