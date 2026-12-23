import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import { hasChoice, isSiddurPersonalizationOn, takeSavedAfterLogin } from './sefaria/siddur';
import { useMessageTracking } from './uiAnalytics';
import { MY_SIDDUR, trackSavedAfterLogin } from './mySiddurAnalytics';

// After the first "Save to my account" (logged in already, or back from login or registration), a note hangs from
// the mobile menu button once: My Siddur now lives in that menu. It shows wherever the reader is, hanging from the
// reader's own menu button on a text page and from the site header's anywhere else. It closes by itself after a few
// seconds (paused while touched or focused), with ✕, or when the menu button is tapped, and never shows again.
// Look and behavior: Currently Learning's first-read note (CurrentlyLearning.jsx, CurrentlyLearningFirstRead).
//
// localStorage holds 'pending' from a save until the note has shown, then 'done'. A logged-in Save arms it once saved.
// A logged-out Save arms nothing until the save goes through: /api/siddur/save-choice sets a short cookie after
// login, and the page it lands on arms the note from it, so backing out of login leaves nothing behind. It shows only
// to a logged-in reader with a saved siddur, the same rule as the menu item it points at.

const NOTE_KEY = 'mySiddurMenuNote'; // 'pending' | 'done'
const NOTE_EVENT = 'mysiddur-menu-note';
const SHOW_SECONDS = 8; // as Currently Learning's first-read note
const CARET_HALF = 9; // half the 18px caret

const readNote = () => {
  try {
    return window.localStorage.getItem(NOTE_KEY);
  } catch {
    return null;
  }
};
const writeNote = (value) => {
  try {
    window.localStorage.setItem(NOTE_KEY, value);
  } catch {
    return;
  }
  window.dispatchEvent(new Event(NOTE_EVENT));
};

// Save to my account: arm the note, unless it has already shown in this browser.
export const markMySiddurMenuNotePending = () => {
  if (readNote() !== 'done') writeNote('pending');
};

const shouldShow = () => isSiddurPersonalizationOn() && !!Sefaria._uid && hasChoice() && readNote() === 'pending';

// The menu item's own icon (static/icons/book-bookmark.svg), so it's familiar when the menu opens. The bold name
// follows, so screen readers skip the icon. Sized as Currently Learning's clWelcomeInlineIcon.
const menuIcon = (
  <svg
    className="mySiddurMenuNoteIcon"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M10 2v7.751a.25.25 0 0 0 .407.195l2.28-1.834a.5.5 0 0 1 .627 0l2.28 1.834A.25.25 0 0 0 16 9.751V2" />
    <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20" />
  </svg>
);

// One string per language with {name} where the icon and the bold menu-item name go, so each language puts it
// where its sentence needs it (Hebrew starts with it).
const subtitle = () => {
  const [before, after] = Sefaria._('my_siddur.menu_note_body').split('{name}');
  return (
    <>
      {before}
      <span className="mySiddurMenuNoteName">
        {menuIcon} <InterfaceText>my_siddur.title</InterfaceText>
      </span>
      {after}
    </>
  );
};

const MySiddurMenuNote = ({ anchorSelector }) => {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);
  const [fading, setFading] = useState(false);
  const exitRef = useRef(null); // how the note is about to end, for analytics
  const messageRef = useMessageTracking({
    project: MY_SIDDUR,
    messageName: 'siddur_saved_note',
    messageType: 'toast',
    exitRef,
  });
  const setCard = useCallback(
    (card) => {
      ref.current = card;
      messageRef(card);
    },
    [messageRef]
  );

  useEffect(() => {
    const check = () => setVisible(shouldShow());
    if (takeSavedAfterLogin()) {
      markMySiddurMenuNotePending(); // back from login with the choice saved
      trackSavedAfterLogin(Sefaria.siddurBook);
    }
    check();
    window.addEventListener(NOTE_EVENT, check);
    return () => window.removeEventListener(NOTE_EVENT, check);
  }, []);

  const close = useCallback((exit) => {
    exitRef.current = exit;
    setVisible(false);
    setFading(false);
    writeNote('done');
  }, []);

  // Closes by itself after a few seconds, fading out; touching or focusing it holds it
  useEffect(() => {
    if (!visible || paused) return undefined;
    const timer = setTimeout(() => setFading(true), SHOW_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [visible, paused]);

  // The caret points at the middle of the menu button, measured as Currently Learning's useIconAnchor does
  useLayoutEffect(() => {
    const card = ref.current;
    if (!visible || !card) return undefined;
    const icon = card.parentElement && card.parentElement.querySelector(anchorSelector);
    if (!icon) return undefined;
    const measure = () => {
      const iconRect = icon.getBoundingClientRect();
      const center = iconRect.left + iconRect.width / 2;
      const cardRect = card.getBoundingClientRect();
      const fromCardStart =
        getComputedStyle(card).direction === 'rtl' ? cardRect.right - center : center - cardRect.left;
      card.style.setProperty('--my-siddur-caret-start', `${Math.round(fromCardStart - CARET_HALF)}px`);
    };
    measure();
    // Tapping the menu button it points at closes it too
    const onMenuOpened = () => close('menu_opened');
    icon.addEventListener('click', onMenuOpened);
    window.addEventListener('resize', measure);
    return () => {
      icon.removeEventListener('click', onMenuOpened);
      window.removeEventListener('resize', measure);
    };
  }, [visible, anchorSelector, close]);

  if (!visible) return null;
  return (
    <div
      ref={setCard}
      className={'mySiddurMenuNote sans-serif' + (fading ? ' mySiddurMenuNoteFading' : '')}
      role="status"
      dir={Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'}
      onAnimationEnd={(e) => fading && e.animationName === 'my-siddur-note-fade-out' && close('timed_out')}
      onMouseEnter={() => {
        setPaused(true);
        setFading(false); // touching it during the fade brings it back
      }}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => {
        setPaused(true);
        setFading(false);
      }}
      onBlur={() => setPaused(false)}
    >
      <span className="mySiddurMenuNoteCaret" aria-hidden="true" />
      <div className="mySiddurMenuNoteBody">
        <p className="mySiddurMenuNoteTitle">
          <InterfaceText>my_siddur.menu_note_title</InterfaceText>
        </p>
        <p className="mySiddurMenuNoteSub">{subtitle()}</p>
      </div>
      <button
        type="button"
        className="mySiddurMenuNoteClose"
        aria-label={Sefaria._('common.close')}
        onClick={() => close('close_button')}
      >
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
          <path d="M3 3L15 15M15 3L3 15" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      </button>
    </div>
  );
};
MySiddurMenuNote.propTypes = {
  anchorSelector: PropTypes.string.isRequired, // the menu button it hangs from, a sibling inside the same bar
};

export default MySiddurMenuNote;
