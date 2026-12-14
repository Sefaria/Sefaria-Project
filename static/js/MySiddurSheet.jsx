import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import { booksForNusach, isValidChoice, nickname, nusachKeys, nusachName, nusachOfBook } from './sefaria/siddur';

// My Siddur: one sheet to choose a nusach and, where the nusach has several, a siddur of it.
// ReaderPanel decides when it shows and what each button does; this component holds only the
// selection. The siddurim come from the server (Sefaria.siddurBooks).

export const versionTestId = (title) => 'version-' + title.toLowerCase().replace(/[^a-z0-9]+/g, '-');

export function initialSelection(currentBook) {
  // The page's own nusach and siddur; a book that is not offered falls back to its nusach's first.
  const keys = nusachKeys();
  const pageNusach = nusachOfBook(currentBook);
  const nusach = keys.includes(pageNusach) ? pageNusach : keys[0] || null;
  const book = isValidChoice(nusach, currentBook) ? currentBook : booksForNusach(nusach)[0] || null;
  return { nusach, book };
}

const lang = () => (Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en');

const PersonIcon = () => (
  <svg className="mySiddurPersonIcon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
    <circle cx="8" cy="5" r="3" fill="none" stroke="currentColor" strokeWidth="1.5" />
    <path d="M2.5 14.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5" fill="none" stroke="currentColor" strokeWidth="1.5" />
  </svg>
);

// The header button: on every siddur text page (ReaderPanel decides), labelled with the open
// book's nusach, whether or not a choice is saved. It opens the sheet.
export const MySiddurButton = ({ nusach, onClick }) => (
  <button
    type="button"
    className="mySiddurButton sans-serif"
    onClick={(e) => {
      e.preventDefault();
      e.stopPropagation();
      onClick();
    }}
    aria-haspopup="dialog"
    aria-label={`${Sefaria._('my_siddur.title')}: ${nusachName(nusach, lang())}`}
    data-testid="my-siddur-button"
    data-anl-event="my_siddur_button:click"
    data-anl-feature_name="my_siddur"
    data-anl-text={nusach}
  >
    {nusachName(nusach, lang())}
  </button>
);
MySiddurButton.propTypes = {
  nusach: PropTypes.string.isRequired, // the open book's nusach key
  onClick: PropTypes.func.isRequired,
};

const MySiddurSheet = ({
  currentBook,
  opener,
  hasChoice,
  loggedIn,
  onSave,
  onContinue,
  onLogin,
  onClose,
  leaving = false,
}) => {
  const [selection, setSelection] = useState(() => initialSelection(currentBook));
  const dialogRef = useRef(null);
  // On the way to login, the sheet stays up with every control off until the browser leaves.
  const close = leaving ? () => {} : onClose;
  const closeRef = useRef(close);
  closeRef.current = close;
  const { nusach, book } = selection;

  useEffect(() => {
    // Focus moves into the sheet on open and back to where it was on close; Escape closes.
    const returnFocusTo = document.activeElement;
    const checked = dialogRef.current && dialogRef.current.querySelector('input[type="radio"]:checked');
    (checked || dialogRef.current)?.focus();
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        closeRef.current();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      if (returnFocusTo && typeof returnFocusTo.focus === 'function' && document.contains(returnFocusTo)) {
        returnFocusTo.focus();
      }
    };
  }, []);

  const chooseNusach = (key) => setSelection({ nusach: key, book: booksForNusach(key)[0] || null });
  const chooseVersion = (title) => setSelection({ nusach, book: title });
  // Buttons are not links, and their clicks stop here: ReaderApp's in-app link handler must
  // never see them (it would call openURL and overwrite login's `next`).
  const act = (fn) => (e) => {
    e.preventDefault();
    e.stopPropagation();
    fn(nusach, book);
  };

  // Logged out with no choice yet, Save goes through login or registration; otherwise it keeps
  // the choice (on the profile when logged in, for the visit when not).
  const saveLogsIn = !loggedIn && !hasChoice;
  const l = lang();

  const sheet = (
    <div
      className="mySiddur sans-serif"
      data-anl-feature_name="my_siddur"
      data-anl-from={opener}
      onClick={(e) => e.stopPropagation()}
    >
      <div className="mySiddurOverlay" onClick={close} />
      <div
        className="mySiddurSheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="mySiddurTitle"
        aria-busy={leaving}
        tabIndex="-1"
        ref={dialogRef}
        data-testid="my-siddur-sheet"
        data-anl-event="my_siddur_shown:scrollIntoView"
      >
        <div className="mySiddurHeader">
          <h2 id="mySiddurTitle">
            <InterfaceText>my_siddur.title</InterfaceText>
          </h2>
          <button
            type="button"
            className="mySiddurClose"
            aria-label={Sefaria._('common.close')}
            onClick={act(() => close())}
            disabled={leaving}
            data-testid="my-siddur-close"
            data-anl-event="my_siddur_closed:click"
          >
            ×
          </button>
        </div>
        <div className="mySiddurPrompt" id="mySiddurPrompt">
          <InterfaceText>my_siddur.choose_nusach</InterfaceText>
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
                    data-anl-event="my_siddur_nusach_selected:click"
                    data-anl-text={key}
                  />
                  <span className="mySiddurNusachName">
                    <span className="mySiddurNusachNameEn" lang="en">
                      {nusachName(key, 'en')}
                    </span>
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
                          data-anl-event="my_siddur_version_selected:click"
                          data-anl-text={title}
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
        <div className="mySiddurButtons">
          <button
            type="button"
            className="button mySiddurSave"
            onClick={act(saveLogsIn ? onLogin : loggedIn ? onSave : onContinue)}
            disabled={!book || leaving}
            data-testid="my-siddur-save"
            data-anl-event="my_siddur_save:click"
            data-anl-text={book || ''}
            data-signup-source={saveLogsIn ? 'my_siddur' : undefined}
          >
            {saveLogsIn ? <PersonIcon /> : null}
            <InterfaceText>my_siddur.save</InterfaceText>
          </button>
          {saveLogsIn ? (
            <button
              type="button"
              className="mySiddurQuiet"
              onClick={act(onContinue)}
              disabled={!book || leaving}
              data-testid="my-siddur-continue"
              data-anl-event="my_siddur_continue:click"
              data-anl-text={book || ''}
            >
              <InterfaceText>my_siddur.continue_without_saving</InterfaceText>
            </button>
          ) : null}
          {hasChoice && !loggedIn ? (
            <button
              type="button"
              className="mySiddurQuiet"
              onClick={act(onLogin)}
              disabled={!book || leaving}
              data-testid="my-siddur-login"
              data-anl-event="my_siddur_login:click"
              data-signup-source="my_siddur"
            >
              <InterfaceText>my_siddur.log_in_to_keep</InterfaceText>
            </button>
          ) : null}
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
  opener: PropTypes.oneOf(['auto', 'button']).isRequired, // opened by itself, or from the header button
  hasChoice: PropTypes.bool.isRequired, // the reader already has a saved or visit choice
  loggedIn: PropTypes.bool.isRequired,
  onSave: PropTypes.func.isRequired, // (nusach, book): logged in, save to the profile
  onContinue: PropTypes.func.isRequired, // (nusach, book): keep for this visit
  onLogin: PropTypes.func.isRequired, // (nusach, book): go to login or registration with the choice chained
  onClose: PropTypes.func.isRequired,
  leaving: PropTypes.bool, // on the way to login: everything off, nothing closes it
};

export default MySiddurSheet;
