import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import Util from './sefaria/util';
import { InterfaceText } from './Misc';
import { nickname, nusachName, nusachOfBook, siddurNusachim } from './sefaria/siddur';
import { elementProps, useMessageTracking } from './uiAnalytics';
import { MY_SIDDUR, nusachValue, siddurValue } from './mySiddurAnalytics';

// My Siddur: one sheet to choose a nusach and, where the nusach has several, a siddur of it.
// MySiddur decides when it shows and what each button does; this component holds only the
// selection. The siddurim come from the server (Sefaria.siddurBooks).

const nusachKeys = () => siddurNusachim().map((n) => n.key);

function booksForNusach(key) {
  // Titles of the siddurim offered for `key`, in order. The first is preselected.
  const n = siddurNusachim().find((entry) => entry.key === key);
  return n ? n.books.map((b) => b.title) : [];
}

export const versionTestId = (title) => 'version-' + title.toLowerCase().replace(/[^a-z0-9]+/g, '-');

export function initialSelection(currentBook) {
  // The page's own nusach and siddur; a book that is not offered falls back to its nusach's first.
  const keys = nusachKeys();
  const pageNusach = nusachOfBook(currentBook);
  const nusach = keys.includes(pageNusach) ? pageNusach : keys[0] || null;
  const book = pageNusach ? currentBook : booksForNusach(nusach)[0] || null;
  return { nusach, book };
}

const lang = () => (Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en');

// Tab and Shift+Tab wrap inside the sheet (the shared Util.trapFocusWithTab, as DropdownMenu uses), and Escape
// closes. From the dialog itself (where focus starts) or from outside it, Tab goes to its first control and
// Shift+Tab to its last, so focus never leaves the sheet.
function handleKey(e, dialog, close) {
  const active = document.activeElement;
  if (e.key === 'Tab' && dialog && (active === dialog || !dialog.contains(active))) {
    const controls = Util.getFocusableElements(dialog);
    if (controls.length) {
      e.preventDefault();
      controls[e.shiftKey ? controls.length - 1 : 0].focus();
    }
    return;
  }
  Util.trapFocusWithTab(e, { container: dialog, onClose: close });
}

// The My Siddur line in the reader's display menu: a nusach, and its siddur's nickname when the nusach
// has more than one (e.g. "Sefard · Linear Weekday").
export function mySiddurLabel(book) {
  const l = lang();
  const nusach = nusachOfBook(book);
  const name = nusachName(nusach, l);
  return booksForNusach(nusach).length > 1 ? `${name} · ${nickname(book, l)}` : name;
}

const MySiddurSheet = ({ currentBook, loggedIn, onSave, onContinue, onLogin, onClose, leaving = false }) => {
  const [selection, setSelection] = useState(() => initialSelection(currentBook));
  const dialogRef = useRef(null);
  const exitRef = useRef(null); // how the sheet is about to end, for analytics
  const messageRef = useMessageTracking({
    project: MY_SIDDUR,
    messageName: 'siddur_picker',
    messageType: 'modal',
    exitRef,
  });
  // On the way to login, the sheet stays up with every control off until the browser leaves.
  const close = (exit) => {
    if (leaving) return;
    exitRef.current = exit;
    onClose();
  };
  const closeRef = useRef(close);
  closeRef.current = close;
  const { nusach, book } = selection;

  useEffect(() => {
    // Focus moves into the sheet on open, to the dialog itself: no ring (a radio focused on open drew one on phones,
    // though nobody had used the keyboard), and screen readers still announce the dialog by its title. Focus stays
    // inside while it's open: Tab and Shift+Tab wrap (the shared Util.trapFocusWithTab, as DropdownMenu uses), and
    // Escape closes. On close, focus goes back where it was; when that is gone or hidden (Change sits in the display
    // menu, which closes as the sheet opens) or was nowhere (the sheet opened by itself), it goes to the header's
    // settings-2 button, so keyboard and screen-reader users keep their place. Arrow keys move between the radios
    // natively (each group shares a name).
    const returnFocusTo = document.activeElement;
    dialogRef.current?.focus();
    // Capturing, on the document, so that Escape closes the sheet and never reaches ReaderPanel, whose Escape closes
    // the whole panel (the sheet is portaled, but React passes its events up to the panel all the same).
    const onKeyDown = (e) => {
      handleKey(e, dialogRef.current, () => closeRef.current('escape_key'));
      if (e.key === 'Escape') {
        e.stopPropagation();
      }
    };
    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('keydown', onKeyDown, true);
      const stillThere =
        returnFocusTo &&
        returnFocusTo !== document.body &&
        typeof returnFocusTo.focus === 'function' &&
        document.contains(returnFocusTo) &&
        !returnFocusTo.closest('.dropdownLinks-menu.closed'); // the closed display menu stays in the page, hidden
      const target = stillThere ? returnFocusTo : document.querySelector('.mySiddurSettingsButton');
      target?.focus();
    };
  }, []);

  const chooseNusach = (key) => setSelection({ nusach: key, book: booksForNusach(key)[0] || null });
  const chooseVersion = (title) => setSelection({ nusach, book: title });
  // Buttons are not links, and their clicks stop here: ReaderApp's in-app link handler must
  // never see them (it would call openURL and overwrite login's `next`).
  const act = (fn) => (e) => {
    e.preventDefault();
    e.stopPropagation();
    fn(book);
  };

  const l = lang();

  const sheet = (
    <div className="mySiddur sans-serif" ref={messageRef} onClick={(e) => e.stopPropagation()}>
      <div className="mySiddurOverlay" onClick={() => close('background_clicked')} />
      <div
        className="mySiddurSheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="mySiddurTitle"
        aria-busy={leaving}
        tabIndex="-1"
        ref={dialogRef}
        data-testid="my-siddur-sheet"
      >
        <div className="mySiddurHeader">
          <h2 id="mySiddurTitle">
            <InterfaceText>my_siddur.sheet_title</InterfaceText>
          </h2>
          <button
            type="button"
            className="mySiddurClose"
            aria-label={Sefaria._('common.close')}
            onClick={act(() => close('close_button'))}
            disabled={leaving}
            data-testid="my-siddur-close"
          >
            <span className="mySiddurCloseIcon" aria-hidden="true" />
          </button>
        </div>
        <div className="mySiddurPrompt" id="mySiddurPrompt">
          <InterfaceText>my_siddur.sheet_subtitle</InterfaceText>
        </div>
        <div className="mySiddurNusachim" role="radiogroup" aria-labelledby="mySiddurPrompt">
          {nusachKeys().map((key) => {
            const selected = key === nusach;
            const books = booksForNusach(key);
            return (
              <div key={key} className={classNames('mySiddurNusach', { selected })}>
                <label className="mySiddurNusachLabel" data-testid={`nusach-${key}`}>
                  <input
                    type="radio"
                    name="mySiddurNusach"
                    value={key}
                    checked={selected}
                    onChange={() => chooseNusach(key)}
                    disabled={leaving}
                    {...elementProps('radio_button', nusachValue(key), { keepsOpen: true })}
                  />
                  {/* The Hebrew interface shows only the Hebrew name; the English one shows both. */}
                  <span className="mySiddurNusachName">
                    {l === 'en' ? (
                      <span className="mySiddurNusachNameEn" lang="en">
                        {nusachName(key, 'en')}
                      </span>
                    ) : null}
                    <span className="mySiddurNusachNameHe" lang="he">
                      {nusachName(key, 'he')}
                    </span>
                  </span>
                </label>
                {selected && books.length > 1 ? (
                  <div
                    className="mySiddurVersions"
                    role="radiogroup"
                    aria-label={`${Sefaria._('my_siddur.versions')}: ${nusachName(key, l)}`}
                    data-testid={`versions-${key}`}
                  >
                    {books.map((title) => (
                      <label key={title} className="mySiddurVersion" data-testid={versionTestId(title)}>
                        <input
                          type="radio"
                          name="mySiddurVersion"
                          value={title}
                          checked={title === book}
                          onChange={() => chooseVersion(title)}
                          disabled={leaving}
                          {...elementProps('radio_button', siddurValue(key, title), { keepsOpen: true })}
                        />
                        <span>{nickname(title, l)}</span>
                      </label>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
        {/* One sheet, the same two buttons wherever it opens and whoever opens it (Mickey and Penina,
            2026-12-14). Save my preference keeps the nusach for next time: on the profile when logged in;
            logged out, it goes through login with the choice chained, since there is no saving without an
            account. Continue without saving opens the chosen siddur now and keeps nothing for next time. */}
        <div className="mySiddurButtons">
          <button
            type="button"
            className="sefaria-common-button auth-primary fullwidth mySiddurSave"
            onClick={act(loggedIn ? onSave : onLogin)}
            disabled={!book || leaving}
            data-testid="my-siddur-save"
            {...elementProps('button', 'save_to_my_account')}
            data-signup-source={loggedIn ? undefined : 'siddur_picker'}
          >
            <InterfaceText>my_siddur.save_to_my_account</InterfaceText>
          </button>
          <button
            type="button"
            className="mySiddurQuiet"
            onClick={act(onContinue)}
            disabled={!book || leaving}
            data-testid="my-siddur-continue"
            {...elementProps('button', 'continue_without_saving')}
          >
            <InterfaceText>my_siddur.continue_without_saving</InterfaceText>
          </button>
        </div>
      </div>
    </div>
  );
  // Rendered into <body>, above everything on the page (the Library Assistant's button, the cookie
  // notice, the header), so no reader-panel stacking context can put anything over it.
  return typeof document === 'undefined' ? sheet : createPortal(sheet, document.body);
};
MySiddurSheet.propTypes = {
  currentBook: PropTypes.string, // the siddur the reader is in; preselected
  loggedIn: PropTypes.bool.isRequired,
  onSave: PropTypes.func.isRequired, // (book): logged in, save to the profile
  onContinue: PropTypes.func.isRequired, // (book): open the chosen siddur, keep nothing for next time
  onLogin: PropTypes.func.isRequired, // (book): go to login or registration with the choice chained
  onClose: PropTypes.func.isRequired,
  leaving: PropTypes.bool, // on the way to login: everything off, nothing closes it
};

export default MySiddurSheet;
