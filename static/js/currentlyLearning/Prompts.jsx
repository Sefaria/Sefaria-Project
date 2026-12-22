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
import { itemProps, useMessageTracking } from '../uiAnalytics';
import { getFullPlace, getPlaceInBook, getPlaceUrl, getSignUpUrl } from './books';
import { updateIconState, useIconState } from './iconState';
import { bookItemProps, SignInButtons } from './parts';

const FIRST_READ_AFTER_MS = 30 * 1000; // in a text
const RETURN_AFTER_SECONDS = 30 * 60; // the saved place's age
const SEGMENTS_AWAY = 3;
const WELCOME_DELAY_MS = 3000; // so it doesn't land as the page does
const AUTO_CLOSE_MS = 8 * 1000;
const SIGN_UP_STEP_DELAY_MS = 1500;
const ANNOUNCED = {
  welcome: 'currently_learning.welcome.title',
  signUp: 'currently_learning.welcome.signup_step_title',
  firstRead: 'currently_learning.first_read.title',
};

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

const useAutoClose = (exitRef, onClose) => {
  // Closes after a few seconds with a fade, waiting while the pointer or keyboard focus is on the prompt.
  // `keepOpen()`: from now on only the reader closes it.
  const [paused, setPaused] = useState(false);
  const [keptOpen, setKeptOpen] = useState(false);
  const [fading, setFading] = useState(false);
  useEffect(() => {
    if (paused || keptOpen) return undefined;
    const timer = setTimeout(() => setFading(true), AUTO_CLOSE_MS);
    return () => clearTimeout(timer);
  }, [paused, keptOpen]);
  const pause = () => {
    setPaused(true);
    setFading(false);
  };
  const keepOpen = () => {
    setKeptOpen(true);
    setFading(false);
  };
  return {
    fading,
    keepOpen,
    handlers: {
      onMouseEnter: pause,
      onMouseLeave: () => setPaused(false),
      onFocus: pause,
      onBlur: () => setPaused(false),
      onAnimationEnd: (e) => {
        if (!fading || e.animationName !== 'cl-fade-out') return;
        exitRef.current = 'timed_out';
        onClose();
      },
    },
  };
};

const CloseButton = ({ onClick }) => (
  <button type="button" className="clInterceptorClose" aria-label={Sefaria._('common.close')} onClick={onClick}>
    <span className="clIcon clCloseIcon" aria-hidden="true" />
  </button>
);
CloseButton.propTypes = { onClick: PropTypes.func.isRequired };

// `message` names the prompt for analytics, and `exitRef` holds how it's about to end (see useMessageTracking).
const Interceptor = ({
  variant,
  labelledBy,
  message,
  exitRef,
  fading = false,
  handlers = {},
  spansPhone = false,
  onClose,
  children,
}) => {
  const position = useAnchorPosition();
  const messageRef = useMessageTracking({ project: 'currently_learning', ...message, exitRef });
  // The icon's circle shows while a prompt does, and fades out with it
  useEffect(() => {
    updateIconState({ prompt: !fading });
  }, [fading]);
  useEffect(() => () => updateIconState({ prompt: false }), []);
  if (!position) return null;
  return ReactDOM.createPortal(
    <div
      className={classNames('currentlyLearning clInterceptor sans-serif', variant, {
        clFading: fading,
        clSpans: spansPhone,
      })}
      role="dialog"
      aria-labelledby={labelledBy}
      data-anchor={position.anchor}
      data-side={position.side}
      dir={Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'}
      style={position.style}
      ref={messageRef}
      {...handlers}
    >
      <span className="clInterceptorPointer" aria-hidden="true" />
      {children}
      <CloseButton
        onClick={() => {
          exitRef.current = 'close_button';
          onClose();
        }}
      />
    </div>,
    document.body
  );
};
Interceptor.propTypes = {
  variant: PropTypes.string.isRequired,
  labelledBy: PropTypes.string.isRequired,
  message: PropTypes.shape({ messageName: PropTypes.string, messageType: PropTypes.string }).isRequired,
  exitRef: PropTypes.object.isRequired,
  fading: PropTypes.bool,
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

const FirstReadNote = ({ exitRef, onClose }) => {
  const { fading, handlers } = useAutoClose(exitRef, onClose);
  return (
    <Interceptor
      variant="clFirstRead"
      labelledBy="clFirstReadTitle"
      message={{ messageName: 'first_read', messageType: 'toast' }}
      exitRef={exitRef}
      fading={fading}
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
FirstReadNote.propTypes = { exitRef: PropTypes.object.isRequired, onClose: PropTypes.func.isRequired };

const WelcomeBackCard = ({ place, exitRef, onGo, onClose }) => (
  <Interceptor
    variant="clWelcome"
    labelledBy="clWelcomeTitle"
    message={{ messageName: 'welcome_back', messageType: 'popup' }}
    exitRef={exitRef}
    spansPhone
    onClose={onClose}
  >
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
    <button
      type="button"
      className="sefaria-common-button auth-primary fullwidth clGo"
      onClick={onGo}
      {...bookItemProps(place, { elementType: 'button', elementValue: 'take_me_there' })}
    >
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
        <a
          className="clSignUpLink"
          href={getSignUpUrl()}
          onClick={onClose}
          data-signup-source="currently_learning_welcome_back"
          {...itemProps('page', 'register', { elementType: 'link', elementValue: 'sign_up' })}
        >
          <InterfaceText>currently_learning.welcome.signup_link</InterfaceText>
        </a>{' '}
        <InterfaceText>currently_learning.welcome.signup_after_link</InterfaceText>
      </p>
    )}
  </Interceptor>
);
WelcomeBackCard.propTypes = {
  place: PropTypes.object.isRequired,
  exitRef: PropTypes.object.isRequired,
  onGo: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
};

// Logged out, back at their place after "Take me there": signing up keeps it in every text.
const SignUpStep = ({ place, exitRef, onClose }) => {
  const { fading, keepOpen, handlers } = useAutoClose(exitRef, onClose);
  // Signing in finishes in the buttons' own code, so they stay on the page while it goes on in its popup.
  const onClick = (e) => e.target.closest('.sefaria-signup-options') && keepOpen();
  return (
    <Interceptor
      variant="clSignUpStep"
      labelledBy="clSignUpStepTitle"
      message={{ messageName: 'welcome_back_followup_signup', messageType: 'popup' }}
      exitRef={exitRef}
      fading={fading}
      handlers={{ ...handlers, onClick }}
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
      <SignInButtons source="currently_learning_welcome_back_followup_signup" />
    </Interceptor>
  );
};
SignUpStep.propTypes = {
  place: PropTypes.object.isRequired,
  exitRef: PropTypes.object.isRequired,
  onClose: PropTypes.func.isRequired,
};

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

const recordWelcomeShown = (book) => {
  const prompts = Sefaria.getCurrentlyLearningPrompts();
  Sefaria.updateCurrentlyLearningPrompts(
    Sefaria._uid
      ? { welcomeShown: (prompts.welcomeShown || 0) + 1 }
      : { welcomeShownOn: { ...prompts.welcomeShownOn, [book]: Sefaria.util.localDate() } }
  );
};

const useWelcomeBack = (panel, skip) => {
  // The saved place to welcome the reader back to when the text they open has one they aren't near, else null.
  const [welcome, setWelcome] = useState(null);
  const checkedBooks = useRef(new Set());
  const book = panel?.mode === 'Text' ? Sefaria.parseRef(panel.refs?.[0]).index : null;
  useEffect(() => {
    if (!book || skip || checkedBooks.current.has(book) || !Sefaria.isWelcomeBackAllowed(book)) return;
    checkedBooks.current.add(book);
    const landed = getLandingRef(panel);
    let cancelled = false;
    let timer;
    Sefaria.getLastSavedPlace(book)
      .then(async (place) => {
        if (!place || place.time_stamp > Sefaria.util.epoch_time() - RETURN_AFTER_SECONDS) return;
        if ((await Sefaria.isNearPlace(place.ref, landed, SEGMENTS_AWAY)) || cancelled) return;
        timer = setTimeout(() => {
          recordWelcomeShown(book);
          setWelcome(place);
        }, WELCOME_DELAY_MS);
      })
      .catch((error) => console.error('Could not check for a place to welcome the reader back to', error));
    return () => {
      cancelled = true;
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
  const exitRef = useRef(null); // for analytics: how the prompt on screen is about to end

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
    exitRef.current = 'menu_opened';
    if (welcome) stopWelcome();
    setSignUpStep(null);
    closeFirstRead();
  }, [listOpen]);

  // A site-wide modal or banner that shows after the card takes the rest of the page load.
  useEffect(() => {
    if (!siteMessage || !welcome) return;
    exitRef.current = 'site_popup_shown';
    setWelcome(null);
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

  const shown =
    Sefaria.is_history_enabled && ((welcome && 'welcome') || (signUpStep && 'signUp') || (firstRead && 'firstRead'));
  const prompts = {
    welcome: () => (
      <WelcomeBackCard key={welcome.ref} place={welcome} exitRef={exitRef} onGo={go} onClose={stopWelcome} />
    ),
    signUp: () => <SignUpStep place={signUpStep} exitRef={exitRef} onClose={() => setSignUpStep(null)} />,
    firstRead: () => <FirstReadNote exitRef={exitRef} onClose={closeFirstRead} />,
  };
  return (
    <>
      {/* A live region is announced only once it's on the page, so this one always is */}
      <p className="sr-only" role="status">
        {shown && Sefaria._(ANNOUNCED[shown])}
      </p>
      {shown && prompts[shown]()}
    </>
  );
};
CurrentlyLearningPrompts.propTypes = {
  panel: PropTypes.object, // the main panel: the left one, or the right in Hebrew
  openURL: PropTypes.func.isRequired,
};

export default CurrentlyLearningPrompts;
