// The reader's Currently Learning prompts, which hang from the history icon: the first-read note (once ever, when
// the reader's first place is saved), the welcome back card (back in a text, away from where they were) and, logged
// out, its sign-up step after "Take me there". One instance, mounted by ReaderApp, points at whichever history icon
// is on screen. Which prompts the reader has seen or stopped is kept by Sefaria.getCurrentlyLearningPrompts.
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import { getFullPlace, getPlaceInBook, getPlaceUrl, getSignUpUrl } from './books';
import { updateIconState, useIconState } from './iconState';
import { SignInButtons } from './parts';

const FIRST_READ_AFTER_MS = 30 * 1000; // in a text
const RETURN_AFTER_SECONDS = 30 * 60; // the saved place's age
const SEGMENTS_AWAY = 3;
const WELCOME_MAX_IGNORED = 3; // logged in
const WELCOME_DELAY_MS = 3000; // after the page has fully loaded, so it doesn't land as the page does (Penina, design QA)
const AUTO_CLOSE_MS = 8 * 1000;
const SIGN_UP_STEP_DELAY_MS = 1500;
const getToday = () => new Date().toLocaleDateString('en-CA'); // YYYY-MM-DD, in the reader's time zone

const findAnchorIcon = () => {
  // The history icon on screen: the reader bar's (phones) or the site header's.
  const visible = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const icons = Array.from(document.querySelectorAll('.clHeaderButton')).filter(visible);
  return icons.find((el) => el.closest('.readerControls')) || icons[0] || null;
};

const useAnchorPosition = () => {
  // Where the history icon is, for the prompt's CSS to hang it there: which icon (`anchor`), the window side it is
  // nearer (`side`), and as CSS variables its middle's distance from that side and the bottom of what the prompt hangs
  // under (the reader bar, or the header's icon).
  const [position, setPosition] = useState(null);
  useLayoutEffect(() => {
    const place = () => {
      const icon = findAnchorIcon();
      if (!icon) {
        setPosition(null);
        return;
      }
      const readerBar = icon.closest('.readerControls');
      const rect = icon.getBoundingClientRect();
      const middle = rect.left + rect.width / 2;
      const side = middle < window.innerWidth / 2 ? 'left' : 'right';
      setPosition({
        anchor: readerBar ? 'reader' : 'header',
        side,
        style: {
          '--cl-icon-middle': `${Math.round(side === 'left' ? middle : window.innerWidth - middle)}px`,
          '--cl-anchor-bottom': `${(readerBar || icon).getBoundingClientRect().bottom}px`,
        },
      });
    };
    place();
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => {
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
    };
  }, []);
  return position;
};

const useAutoClose = (shown, onClose) => {
  // Closes after a few seconds with a fade, waiting while the pointer or keyboard focus is on the prompt.
  const [paused, setPaused] = useState(false);
  const [fading, setFading] = useState(false);
  useEffect(() => {
    if (!shown || paused) return undefined;
    const timer = setTimeout(() => setFading(true), AUTO_CLOSE_MS);
    return () => clearTimeout(timer);
  }, [shown, paused]);
  // The icon's circle fades out with the prompt, not after it (Penina, design QA)
  useEffect(() => {
    if (shown) updateIconState({ prompt: !fading });
  }, [shown, fading]);
  const pause = () => {
    setPaused(true);
    setFading(false);
  };
  return {
    fading,
    handlers: {
      onMouseEnter: pause,
      onMouseLeave: () => setPaused(false),
      onFocus: pause,
      onBlur: () => setPaused(false),
      onAnimationEnd: (e) => fading && e.animationName === 'cl-fade-out' && onClose(),
    },
  };
};

const CloseButton = ({ onClick }) => (
  <button type="button" className="clInterceptorClose" aria-label={Sefaria._('common.close')} onClick={onClick}>
    <span className="clIcon clCloseIcon" aria-hidden="true" />
  </button>
);
CloseButton.propTypes = { onClick: PropTypes.func.isRequired };

const Interceptor = ({ variant, labelledBy, className, handlers = {}, spansPhone = false, onClose, children }) => {
  const position = useAnchorPosition();
  if (!position) return null;
  return ReactDOM.createPortal(
    <div
      className={classNames('currentlyLearning clInterceptor sans-serif', variant, className, { clSpans: spansPhone })}
      // Announced politely without moving focus, as in the design: a status, not a dialog (Penina, design QA)
      role="status"
      aria-labelledby={labelledBy}
      data-anchor={position.anchor}
      data-side={position.side}
      dir={Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'}
      style={position.style}
      {...handlers}
    >
      <span className="clInterceptorPointer" aria-hidden="true" />
      {children}
      <CloseButton onClick={onClose} />
    </div>,
    document.body
  );
};
Interceptor.propTypes = {
  variant: PropTypes.string.isRequired,
  labelledBy: PropTypes.string.isRequired,
  className: PropTypes.object, // classNames() conditions
  handlers: PropTypes.object,
  spansPhone: PropTypes.bool, // under the reader bar (phones), run from gutter to gutter
  onClose: PropTypes.func.isRequired,
  children: PropTypes.node,
};

const InterceptorTitle = ({ id, children }) => (
  <div className="clInterceptorHead">
    <p className="clInterceptorTitle" id={id}>
      {children}
    </p>
  </div>
);
InterceptorTitle.propTypes = { id: PropTypes.string.isRequired, children: PropTypes.node };

const FirstReadNote = ({ onClose }) => {
  const { fading, handlers } = useAutoClose(true, onClose);
  return (
    <Interceptor
      variant="clFirstRead"
      labelledBy="clFirstReadTitle"
      className={{ clFading: fading }}
      handlers={handlers}
      onClose={onClose}
    >
      <div className="clInterceptorText">
        <p className="clInterceptorTitle" id="clFirstReadTitle">
          <InterfaceText>currently_learning.first_read.title</InterfaceText>
        </p>
        <p className="clInterceptorHint">
          <InterfaceText>currently_learning.first_read.body</InterfaceText>
        </p>
      </div>
    </Interceptor>
  );
};
FirstReadNote.propTypes = { onClose: PropTypes.func.isRequired };

const WelcomeBackCard = ({ place, onGo, onClose }) => (
  <Interceptor variant="clWelcome" labelledBy="clWelcomeTitle" spansPhone onClose={onClose}>
    <InterceptorTitle id="clWelcomeTitle">
      <InterfaceText>currently_learning.welcome.title</InterfaceText>
    </InterceptorTitle>
    <p className="clInterceptorBody">
      <InterfaceText>currently_learning.welcome.book_lead</InterfaceText>{' '}
      <span className="clInterceptorPlace">
        <InterfaceText text={getFullPlace(place)} />
      </span>
      .
    </p>
    <button type="button" className="sefaria-common-button auth-primary fullwidth clGo" onClick={onGo}>
      <InterfaceText>currently_learning.welcome.go_button</InterfaceText>
    </button>
    {Sefaria._uid ? (
      <p className="clInterceptorHint">
        <InterfaceText>currently_learning.welcome.icon_hint_before</InterfaceText>{' '}
        <span
          className="clIcon clHistoryIcon clInlineIcon"
          role="img"
          aria-label={Sefaria._('currently_learning.title')}
        />{' '}
        <InterfaceText>currently_learning.welcome.icon_hint_after</InterfaceText>
      </p>
    ) : (
      <p className="clInterceptorHint">
        {/* Going to sign up closes the card for good, as the other ways of using it do (Penina, design QA) */}
        <a className="clSignUpLink" href={getSignUpUrl()} onClick={onClose}>
          <InterfaceText>currently_learning.welcome.signup_link</InterfaceText>
        </a>{' '}
        <InterfaceText>currently_learning.welcome.signup_after_link</InterfaceText>
      </p>
    )}
  </Interceptor>
);
WelcomeBackCard.propTypes = {
  place: PropTypes.object.isRequired,
  onGo: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
};

// Logged out, back at their place after "Take me there": signing up keeps it in every text.
const SignUpStep = ({ place, onClose }) => {
  const { fading, handlers } = useAutoClose(true, onClose);
  return (
    <Interceptor
      variant="clSignUpStep"
      labelledBy="clSignUpStepTitle"
      className={{ clFading: fading }}
      handlers={handlers}
      spansPhone
      onClose={onClose}
    >
      <InterceptorTitle id="clSignUpStepTitle">
        <InterfaceText>currently_learning.welcome.signup_step_place</InterfaceText>{' '}
        <InterfaceText text={getPlaceInBook(place)} />
      </InterceptorTitle>
      <p className="clInterceptorBody">
        <InterfaceText>currently_learning.welcome.signup_step_title</InterfaceText>
      </p>
      {/* Choosing a way to sign in closes the step (Penina, design QA) */}
      <div onClickCapture={onClose}>
        <SignInButtons />
      </div>
    </Interceptor>
  );
};
SignUpStep.propTypes = { place: PropTypes.object.isRequired, onClose: PropTypes.func.isRequired };

// Every Sefaria modal (sign-up included) and the banner, plus any other modal dialog but our own list.
const SITE_MESSAGES = '#interruptingMessageBox, #bannerMessage, [aria-modal="true"]:not(.currentlyLearning)';

const useSiteMessageOnThisLoad = () => {
  // Whether a modal or a site-wide banner has shown on this page load: the welcome back card skips the load then.
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (shown) return undefined;
    if (document.querySelector(SITE_MESSAGES)) {
      setShown(true);
      return undefined;
    }
    const observer = new MutationObserver(() => {
      if (document.querySelector(SITE_MESSAGES)) {
        setShown(true);
        observer.disconnect();
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [shown]);
  return shown;
};

const getLandingRef = (panel) => (panel.highlightedRefs?.length ? panel.highlightedRefs[0] : panel.refs?.[0]);

const isWelcomeAllowed = (book) => {
  const prompts = Sefaria.getCurrentlyLearningPrompts();
  if (prompts.welcomeDone) return false;
  return Sefaria._uid
    ? (prompts.welcomeShown || 0) < WELCOME_MAX_IGNORED
    : prompts.welcomeShownOn?.[book] !== getToday();
};

const recordWelcomeShown = (book) => {
  const prompts = Sefaria.getCurrentlyLearningPrompts();
  Sefaria.updateCurrentlyLearningPrompts(
    Sefaria._uid
      ? { welcomeShown: (prompts.welcomeShown || 0) + 1 }
      : { welcomeShownOn: { ...prompts.welcomeShownOn, [book]: getToday() } }
  );
};

const useWelcomeBack = (panel, skip) => {
  // The saved place to welcome the reader back to when the text they open has one they aren't near, else null.
  const [welcome, setWelcome] = useState(null);
  const checkedBooks = useRef(new Set());
  const book = panel?.mode === 'Text' ? Sefaria.parseRef(panel.refs?.[0]).index : null;
  useEffect(() => {
    if (!book || skip || checkedBooks.current.has(book) || !isWelcomeAllowed(book)) return;
    checkedBooks.current.add(book);
    const landed = getLandingRef(panel);
    let cancelled = false;
    let timer;
    let stopWaiting = () => {};
    Sefaria.getLastSavedPlace(book)
      .then(async (place) => {
        if (!place || place.time_stamp > Sefaria.util.epoch_time() - RETURN_AFTER_SECONDS) return;
        if ((await Sefaria.isNearPlace(place.ref, landed, SEGMENTS_AWAY)) || cancelled) return;
        const show = () => {
          timer = setTimeout(() => {
            recordWelcomeShown(book);
            setWelcome(place);
          }, WELCOME_DELAY_MS);
        };
        if (document.readyState === 'complete') show();
        else {
          window.addEventListener('load', show, { once: true });
          stopWaiting = () => window.removeEventListener('load', show);
        }
      })
      .catch((error) => console.error('Could not check for a place to welcome the reader back to', error));
    return () => {
      cancelled = true;
      stopWaiting();
      clearTimeout(timer);
    };
  }, [book, skip]);
  return [welcome, setWelcome];
};

const useFirstRead = (panel) => {
  // Whether to show the first-read note: the reader's first place ever has been saved, and they've been in a text
  // for FIRST_READ_AFTER_MS.
  const [firstPlaceSaved, setFirstPlaceSaved] = useState(false);
  const [readLongEnough, setReadLongEnough] = useState(false);
  const inText = panel?.mode === 'Text';
  const [wanted] = useState(() => !Sefaria.getCurrentlyLearningPrompts().firstReadShown);
  useEffect(() => (wanted ? Sefaria.onFirstPlaceSaved(() => setFirstPlaceSaved(true)) : undefined), [wanted]);
  useEffect(() => {
    if (!wanted || !inText) return undefined;
    const timer = setTimeout(() => setReadLongEnough(true), FIRST_READ_AFTER_MS);
    return () => clearTimeout(timer);
  }, [wanted, inText]);
  return wanted && firstPlaceSaved && readLongEnough;
};

const CurrentlyLearningPrompts = ({ panel, openURL }) => {
  const siteMessage = useSiteMessageOnThisLoad();
  const [welcome, setWelcome] = useWelcomeBack(panel, siteMessage);
  const [signUpStep, setSignUpStep] = useState(null); // logged out: the place "Take me there" went to
  const [firstReadClosed, setFirstReadClosed] = useState(false);
  const firstRead = useFirstRead(panel) && !firstReadClosed;
  const { listOpen } = useIconState();

  const stopWelcome = useCallback(() => {
    Sefaria.updateCurrentlyLearningPrompts({ welcomeDone: true });
    setWelcome(null);
  }, [setWelcome]);

  const closeFirstRead = useCallback(() => setFirstReadClosed(true), []);
  useEffect(() => {
    if (firstRead) Sefaria.updateCurrentlyLearningPrompts({ firstReadShown: true });
  }, [firstRead]);

  // Opening the list closes every prompt, and counts as using the welcome back card.
  useEffect(() => {
    if (!listOpen) return;
    if (welcome) stopWelcome();
    setSignUpStep(null);
    closeFirstRead();
  }, [listOpen]);

  // A site-wide modal or banner that shows after the card takes the rest of the page load.
  useEffect(() => {
    if (siteMessage) setWelcome(null);
  }, [siteMessage]);

  const timers = useRef([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const go = () => {
    const place = welcome;
    stopWelcome();
    openURL(getPlaceUrl(place));
    if (!Sefaria._uid) {
      timers.current.push(setTimeout(() => setSignUpStep(place), SIGN_UP_STEP_DELAY_MS));
    }
  };

  const showing = !!(welcome || signUpStep || firstRead) && Sefaria.is_history_enabled;
  useEffect(() => {
    updateIconState({ prompt: showing });
  }, [showing]);
  if (!showing) return null;
  if (welcome) return <WelcomeBackCard place={welcome} onGo={go} onClose={stopWelcome} />;
  if (signUpStep) return <SignUpStep place={signUpStep} onClose={() => setSignUpStep(null)} />;
  return <FirstReadNote onClose={closeFirstRead} />;
};
CurrentlyLearningPrompts.propTypes = {
  panel: PropTypes.object, // the main panel: the left one, or the right in Hebrew
  openURL: PropTypes.func.isRequired,
};

export default CurrentlyLearningPrompts;
