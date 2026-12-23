import React, { useEffect, useLayoutEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import $ from './sefaria/sefariaJquery';
import { usePageCover } from './context';
import { InterfaceText } from './Misc';
import MySiddurSheet, { mySiddurLabel } from './MySiddurSheet';
import { markMySiddurMenuNotePending } from './MySiddurMenuNote';
import { trackChangeSiddur, trackSave } from './mySiddurAnalytics';
import { withNext } from './auth/utils';
import { bookEntry, hasChoice, setChoice, siddurUrl } from './sefaria/siddur';

const OPEN_EVENT = 'mysiddur-open';
const PICKER_SEEN_COOKIE = 'siddur_picker_seen'; // session cookie, path /
const SAVE_CHOICE_PATH = '/api/siddur/save-choice';
const SWITCH_PATH = '/api/siddur/switch';

const isPickerSeen = () => !!$.cookie(PICKER_SEEN_COOKIE);

const markPickerSeen = () => $.cookie(PICKER_SEEN_COOKIE, '1', { path: '/' });

function saveChoicePath(book, next) {
  // The save-on-login view, as login's or registration's `next`.
  const params = new URLSearchParams({ siddur: bookEntry(book).id, next });
  return `${SAVE_CHOICE_PATH}?${params.toString()}`;
}

function findInSiddur(ref, book) {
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

// My Siddur in a reader panel: when the sheet opens, and what each of its buttons does. The sheet itself is
// MySiddurSheet. A panel always renders this, with `book` null when no siddur text is showing, so that a switch
// that lands on a table of contents is still announced.
const MySiddur = ({ book, currentRef, openURL, onAuthNavigate }) => {
  const [open, setOpen] = useState(false);
  const [dismissed, setDismissed] = useState(false); // the reader closed or answered the sheet
  const [leaving, setLeaving] = useState(false); // Save is on its way to the login page
  const [lastSwitch, setLastSwitch] = useState(null); // {how, n}: how the last switch landed, and which one it was
  const showing = open && !!book;
  const pageCovered = usePageCover('mySiddur', showing); // while the sheet shows, the promo modal waits

  // Opens by itself the first time a reader with no choice views a siddur text, once nothing covers the page.
  // `pageCovered` is null until the app mounts, so this never happens in the server render. A layout effect, so
  // that it is decided in the same task as the mount.
  const shouldOpen = !!book && !open && !dismissed && pageCovered === false && !hasChoice() && !isPickerSeen();
  useLayoutEffect(() => {
    if (shouldOpen) setOpen(true);
  }, [shouldOpen]);

  // Change, in the display menu (MySiddurMenuSection)
  useEffect(() => {
    if (!book) return undefined;
    const onOpen = () => setOpen(true);
    window.addEventListener(OPEN_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_EVENT, onOpen);
  }, [!book]);

  const finish = () => {
    setOpen(false);
    setDismissed(true);
  };

  // Opens the chosen siddur at the reader's place, through the app's own navigation. When the place can't be looked
  // up the reader stays where they are, with no message (accepted by product for now, 2026-12-23).
  const switchTo = (chosen) => {
    if (chosen === book) return;
    findInSiddur(currentRef, chosen).then((landing) => {
      if (!landing) return;
      setLastSwitch((last) => ({ how: landing.how, n: (last?.n || 0) + 1 }));
      openURL(landing.url, true);
    });
  };

  // ×, Escape or the overlay: the reader keeps the page, and it does not open by itself again this visit.
  const close = () => {
    markPickerSeen();
    finish();
  };

  // Logged in: save to the profile, then point out My Siddur's new place in the menu, only once the save went
  // through: the note says "Your siddur is saved". /api/profile reports a refusal as {error} with a 200.
  const save = (chosen) => {
    const saving = setChoice(chosen);
    trackSave(saving, chosen);
    saving.then(
      (response) => !response?.error && markMySiddurMenuNotePending(),
      (error) => console.error('My Siddur: the choice was not saved', error)
    );
    finish();
    switchTo(chosen);
  };

  // Open the chosen siddur now and keep nothing for next time. Logged in, the profile is left as it is; logged out,
  // the choice lives only in this visit's session cookies. Either way the sheet doesn't open by itself again.
  const continueWithoutSaving = (chosen) => {
    markPickerSeen();
    if (!Sefaria._uid) {
      setChoice(chosen);
    }
    finish();
    switchTo(chosen);
  };

  // Logged out: login or registration, with the choice chained. Login's `next` is the save-on-login view, whose own
  // `next` is where the reader lands (their place in the chosen siddur). The sheet stays up, its buttons off, while
  // that is looked up, so the siddur does not show again in between.
  const login = (chosen) => {
    setChoice(chosen);
    setLeaving(true);
    const here = Sefaria.util.currentPath();
    const lookup = chosen === book ? Promise.resolve(null) : findInSiddur(currentRef, chosen);
    lookup.then((landing) => {
      const next = saveChoicePath(chosen, landing ? landing.url : here);
      onAuthNavigate(withNext('/login', next), 'siddur_picker', null, { closePanels: true });
    });
  };

  return (
    <>
      {showing ? (
        <MySiddurSheet
          currentBook={book}
          loggedIn={!!Sefaria._uid}
          onSave={save}
          onContinue={continueWithoutSaving}
          onLogin={login}
          onClose={close}
          leaving={leaving}
        />
      ) : null}
      {lastSwitch ? (
        <div
          key={lastSwitch.n}
          className="sr-only"
          role="status"
          data-testid="my-siddur-switched"
          data-switch-how={lastSwitch.how}
        >
          {Sefaria._('my_siddur.switched')}
        </div>
      ) : null}
    </>
  );
};
MySiddur.propTypes = {
  book: PropTypes.string, // the siddur whose text is showing (offeredSiddur), or null
  currentRef: PropTypes.string, // what the reader is looking at: a switch starts from it
  openURL: PropTypes.func.isRequired,
  onAuthNavigate: PropTypes.func.isRequired, // ReaderApp.handleAuthNavigate
};

// The My Siddur section at the bottom of the reader's display menu, on siddur text pages. Change opens the sheet.
export const MySiddurMenuSection = ({ book, closeMenu }) => {
  const label = mySiddurLabel(book);
  return (
    <div className="mySiddurMenuSection">
      <div className="mySiddurMenuTitle">
        <InterfaceText>my_siddur.menu_title</InterfaceText>
      </div>
      {/* The version and Change share a row; when the version wraps, Change stays on its first line. */}
      <div className="mySiddurMenuRow">
        <div className="mySiddurMenuValue">{label}</div>
        <button
          type="button"
          className="mySiddurMenuChange"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            trackChangeSiddur();
            closeMenu();
            window.dispatchEvent(new Event(OPEN_EVENT));
          }}
          aria-haspopup="dialog"
          aria-label={`${Sefaria._('my_siddur.change')}: ${Sefaria._('my_siddur.menu_title')}, ${label}`}
          data-testid="my-siddur-change"
        >
          <InterfaceText>my_siddur.change</InterfaceText>
        </button>
      </div>
    </div>
  );
};
MySiddurMenuSection.propTypes = {
  book: PropTypes.string.isRequired, // the open siddur
  closeMenu: PropTypes.func.isRequired,
};

export default MySiddur;
