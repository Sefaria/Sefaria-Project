import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import { NUSACH_KEYS, nusachLoginPath } from './sefaria/siddur';

/**
 * The nusach switcher in the reader header: shows the open book's nusach and opens a list of the
 * four. Picking one hands it to `onSwitch` (ReaderPanel applies the switch rule). After a reader
 * has chosen a nusach without logging in, the open list also carries a quiet "Log in to keep it".
 */
const SiddurNusachSwitcher = ({ bookNusach, onSwitch, onAuthNavigate }) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const away = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', away);
    return () => document.removeEventListener('mousedown', away);
  }, [open]);

  const pick = (nusach) => {
    setOpen(false);
    onSwitch(nusach);
  };
  const keepLoginPath = () => nusachLoginPath('/login', Sefaria.siddurNusach, Sefaria.util.currentPath());
  const login = (e) => {
    // Through ReaderApp's auth page; stopped before the generic link handler would replace `next`.
    e.preventDefault();
    e.stopPropagation();
    setOpen(false);
    onAuthNavigate && onAuthNavigate(keepLoginPath(), 'nusach_picker');
  };
  const choseWithoutLogin = !Sefaria._uid && !!Sefaria.siddurNusach;

  return (
    <div className={classNames('siddurNusachSwitcher sans-serif', { open })} ref={wrapRef}>
      <button
        type="button"
        className="siddurNusachSwitcherButton"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={Sefaria._('siddur.switch_nusach')}
        onClick={() => setOpen(!open)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
      >
        <InterfaceText>{`siddur.nusach.${bookNusach}`}</InterfaceText>
        <span className="siddurNusachSwitcherChevron" aria-hidden="true">
          ▾
        </span>
      </button>
      {open ? (
        <ul className="siddurNusachSwitcherList" role="listbox" aria-label={Sefaria._('siddur.switch_nusach')}>
          {NUSACH_KEYS.map((nusach) => (
            <li key={nusach} role="option" aria-selected={nusach === bookNusach}>
              <button
                type="button"
                className={classNames('siddurNusachSwitcherItem', { current: nusach === bookNusach })}
                onClick={() => pick(nusach)}
                data-anl-event="nusach_switch:click"
                data-anl-text={nusach}
                data-anl-feature_name="nusach_switcher"
              >
                <InterfaceText>{`siddur.nusach.${nusach}`}</InterfaceText>
              </button>
            </li>
          ))}
          {choseWithoutLogin ? (
            <li className="siddurNusachSwitcherLogin" data-signup-source="nusach_picker">
              <a href={keepLoginPath()} onClick={login}>
                <InterfaceText>siddur.log_in_to_keep_it</InterfaceText>
              </a>
            </li>
          ) : null}
        </ul>
      ) : null}
    </div>
  );
};
SiddurNusachSwitcher.propTypes = {
  bookNusach: PropTypes.string.isRequired, // the open book's nusach
  onSwitch: PropTypes.func.isRequired,
  onAuthNavigate: PropTypes.func,
};

/**
 * One dismissible line under the reader header, when the reader's nusach differs from the open
 * book's: "Your nusach is X. Read this in X". Taking it opens the passage in the reader's nusach
 * without changing the saved nusach. Never redirects on its own.
 */
const SiddurNusachOffer = ({ nusach, onTake, onDismiss }) => {
  const name = <InterfaceText>{`siddur.nusach.${nusach}`}</InterfaceText>;
  return (
    <div className="siddurNusachOffer sans-serif" role="status">
      <button
        type="button"
        className="siddurNusachOfferTake"
        onClick={onTake}
        data-anl-event="nusach_offer_taken:click"
        data-anl-text={nusach}
        data-anl-feature_name="nusach_offer"
      >
        <InterfaceText>siddur.offer_your_nusach_is</InterfaceText> {name}.{' '}
        <span className="siddurNusachOfferLink">
          <InterfaceText>siddur.offer_read_this_in</InterfaceText> {name}
        </span>
      </button>
      <button
        type="button"
        className="siddurNusachOfferDismiss"
        aria-label={Sefaria._('common.close')}
        onClick={onDismiss}
      >
        ×
      </button>
    </div>
  );
};
SiddurNusachOffer.propTypes = {
  nusach: PropTypes.string.isRequired,
  onTake: PropTypes.func.isRequired,
  onDismiss: PropTypes.func.isRequired,
};

export { SiddurNusachSwitcher, SiddurNusachOffer };
