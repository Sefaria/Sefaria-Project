import React, { useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import { NUSACH_KEYS, bookForNusach, isNusach, nusachLoginPath } from './sefaria/siddur';

// Ported from the siddur-nusach POC (origin/siddur-nusach), picker only. The reader's choice is
// remembered through setNusach (profile or session cookie), not localStorage.

const bookTitle = (nusach) => {
  const book = bookForNusach(nusach);
  const index = Sefaria.index(book);
  return { en: book, he: (index && index.heTitle) || book };
};

const SiddurNusachPicker = ({ initialNusach, onContinue, onClose, onAuthNavigate, currentPath }) => {
  const [choice, setChoice] = useState(isNusach(initialNusach) ? initialNusach : NUSACH_KEYS[0]);

  const authLink = (flow) => (e) => {
    // Through ReaderApp's auth page, returning through the save-on-login view. The click must not
    // reach the generic link handler, which would call openURL and replace `next` with this page.
    e.preventDefault();
    e.stopPropagation();
    onAuthNavigate && onAuthNavigate(nusachLoginPath(flow, choice, currentPath), 'nusach_picker');
  };
  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      onClose();
    }
  };

  return (
    <div className="siddurNusachPicker sans-serif" onKeyDown={onKeyDown}>
      <div className="siddurNusachPickerOverlay" onClick={onClose} />
      <div className="siddurNusachPickerBox" role="dialog" aria-modal="true" aria-labelledby="siddurNusachPickerTitle">
        <button
          className="siddurNusachPickerClose"
          aria-label={Sefaria._('common.close')}
          onClick={onClose}
          data-anl-event="picker_closed:click"
          data-anl-feature_name="nusach_picker"
        >
          ×
        </button>
        <h2 id="siddurNusachPickerTitle">
          <InterfaceText>siddur.choose_your_nusach</InterfaceText>
        </h2>
        <div className="siddurNusachOptions" role="radiogroup">
          {NUSACH_KEYS.map((n) => (
            <label key={n} className={classNames('siddurNusachOption', { selected: n === choice })}>
              <input type="radio" name="siddurNusach" value={n} checked={n === choice} onChange={() => setChoice(n)} />
              <span className="siddurNusachOptionText">
                <span className="siddurNusachName">
                  <InterfaceText>{`siddur.nusach.${n}`}</InterfaceText>
                </span>
                <span className="siddurNusachBook">
                  <InterfaceText text={bookTitle(n)} />
                </span>
              </span>
            </label>
          ))}
        </div>
        {!Sefaria._uid ? (
          <div className="siddurNusachLogin" data-signup-source="nusach_picker">
            <InterfaceText>siddur.log_in_to_keep_nusach</InterfaceText>
            <div className="siddurNusachLoginLinks">
              <a href={nusachLoginPath('/login', choice, currentPath)} onClick={authLink('/login')}>
                <InterfaceText>misc.sign_in</InterfaceText>
              </a>
              <span className="separator">·</span>
              <a href={nusachLoginPath('/register', choice, currentPath)} onClick={authLink('/register')}>
                <InterfaceText>common.sign_up</InterfaceText>
              </a>
            </div>
          </div>
        ) : null}
        <button
          className="button siddurNusachOk"
          onClick={() => onContinue(choice)}
          data-anl-event="nusach_picked:click"
          data-anl-text={choice}
          data-anl-feature_name="nusach_picker"
        >
          <InterfaceText>siddur.continue</InterfaceText>
        </button>
      </div>
    </div>
  );
};
SiddurNusachPicker.propTypes = {
  initialNusach: PropTypes.string,
  onContinue: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
  onAuthNavigate: PropTypes.func, // ReaderApp.handleAuthNavigate
  currentPath: PropTypes.string.isRequired, // where to return after login or registration
};

export default SiddurNusachPicker;
