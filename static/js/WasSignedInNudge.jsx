// Points at the account icon and suggests signing in, to a signed-out reader who has signed in in this browser before.
// Once per session, NUDGE_DELAY_MS into it, and never again after "Not Now". Desktop only (a POC).
import React, { useEffect, useLayoutEffect, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import Button from './common/Button';
import { SITE_MESSAGES, useAnchorPosition } from './currentlyLearning/Prompts';
import {
  dismissNudgeForGood,
  isNudgeCandidate,
  isNudgeDoneThisSession,
  markNudgeDoneThisSession,
  resetNudgeIfAsked,
  touchNudgeSession,
} from './sefaria/wasSignedIn';

export const NUDGE_DELAY_MS = 10 * 1000;

// Anything already asking for the reader's attention: the nudge then waits for the next session.
const OTHER_PROMPTS = `${SITE_MESSAGES}, .cookiesNotification, .clInterceptor, .header .dropdownLinks-menu.open`;

const findAccountIcon = () => {
  const image = document.querySelector('.header-icons img[src*="profile_loggedout"]');
  return image && image.closest('button');
};

const NudgeCard = ({ onSignIn, onNotNow, onAccountMenuOpened }) => {
  const position = useAnchorPosition(findAccountIcon);
  useEffect(() => {
    const icon = findAccountIcon();
    icon?.addEventListener('click', onAccountMenuOpened);
    return () => icon?.removeEventListener('click', onAccountMenuOpened);
  }, []);
  if (!position) return null;
  return ReactDOM.createPortal(
    <div
      className="currentlyLearning clInterceptor wasSignedInNudge sans-serif"
      role="dialog"
      aria-labelledby="wasSignedInNudgeText"
      data-anchor={position.anchor}
      data-side={position.side}
      dir={Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'}
      style={position.style}
    >
      <span className="clInterceptorPointer" aria-hidden="true" />
      <p id="wasSignedInNudgeText">
        <InterfaceText>was_signed_in_nudge.body</InterfaceText>
      </p>
      <div className="wasSignedInNudgeButtons">
        <Button size="small" onClick={onSignIn}>
          <InterfaceText>was_signed_in_nudge.sign_in</InterfaceText>
        </Button>
        <Button size="small" variant="secondary sefaria-common-button" onClick={onNotNow}>
          <InterfaceText>was_signed_in_nudge.not_now</InterfaceText>
        </Button>
      </div>
    </div>,
    document.body
  );
};
NudgeCard.propTypes = {
  onSignIn: PropTypes.func.isRequired,
  onNotNow: PropTypes.func.isRequired,
  onAccountMenuOpened: PropTypes.func.isRequired,
};

const WasSignedInNudge = ({ onAuthPage, openURL }) => {
  const [visible, setVisible] = useState(false);

  // Before ReaderApp mounts, which drops unknown parameters from the URL
  useLayoutEffect(resetNudgeIfAsked, []);

  useEffect(() => {
    touchNudgeSession();
    // Time spent on one page counts as being here
    window.addEventListener('pagehide', touchNudgeSession);
    return () => window.removeEventListener('pagehide', touchNudgeSession);
  }, []);

  useEffect(() => {
    if (onAuthPage) {
      setVisible(false);
      return undefined;
    }
    if (!isNudgeCandidate() || isNudgeDoneThisSession()) return undefined;
    const timer = setTimeout(() => {
      // Checked again: another tab may have shown or dismissed it, and the window may be narrower
      if (!isNudgeCandidate() || isNudgeDoneThisSession()) return;
      markNudgeDoneThisSession();
      if (!document.querySelector(OTHER_PROMPTS)) setVisible(true);
    }, NUDGE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [onAuthPage]);

  const close = () => setVisible(false);
  const signIn = () => {
    close();
    openURL('/login', undefined, undefined, undefined, 'was_signed_in_nudge');
  };
  const notNow = () => {
    close();
    dismissNudgeForGood();
  };

  return (
    <>
      {/* A live region is announced only once it's on the page, so this one always is */}
      <p className="sr-only" role="status">
        {visible && Sefaria._('was_signed_in_nudge.body')}
      </p>
      {visible && <NudgeCard onSignIn={signIn} onNotNow={notNow} onAccountMenuOpened={close} />}
    </>
  );
};
WasSignedInNudge.propTypes = {
  onAuthPage: PropTypes.bool.isRequired,
  openURL: PropTypes.func.isRequired,
};

export default WasSignedInNudge;
