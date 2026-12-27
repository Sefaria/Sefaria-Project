import { useEffect, useLayoutEffect, useState, type AnimationEvent, type CSSProperties, type HTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { withNext } from "~/lib/auth/utils";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { updateHistoryIconState } from "~/lib/user/history-icon-state";
import { fullPlace, placeInBook, type BookLookup, type RecentBook } from "~/lib/user/recent-books";
import { Button } from "../Button/Button";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { Link } from "../Link/Link";
import { SignInLinks, bookTags, cx } from "./parts";
import styles from "./CurrentlyLearning.module.css";

/**
 * The Currently Learning prompts, which hang from the history icon: the first-read note, the welcome back card and, signed out,
 * its sign-up step (the old static/js/currentlyLearning/Prompts.jsx). When each shows is decided by
 * features/currently-learning/CurrentlyLearningPrompts.
 *
 * @feature USL-016 Currently learning: welcome back and first-read prompts
 */

/** A prompt that closes by itself does so after this long, unless the pointer or keyboard focus is on it. */
export const AUTO_CLOSE_MS = 8_000;

interface AnchorPosition {
  anchor: "reader" | "header";
  side: "left" | "right";
  style: CSSProperties;
}

/** The history icon on screen: the reader bar's (phones) or the site header's. */
function findAnchorIcon(): HTMLElement | null {
  const visible = (el: HTMLElement) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  const icons = Array.from(document.querySelectorAll<HTMLElement>("[data-history-icon]")).filter(visible);
  return icons.find((el) => el.dataset.historyIcon === "bar") ?? icons[0] ?? null;
}

/**
 * Where the history icon is, for the prompt's CSS to hang it there: which icon, the window side it is nearer, and as CSS variables
 * its middle's distance from that side and the bottom of what the prompt hangs under (the reader bar, or the header's icon).
 */
function useAnchorPosition(): AnchorPosition | null {
  const [position, setPosition] = useState<AnchorPosition | null>(null);
  useLayoutEffect(() => {
    const place = () => {
      const icon = findAnchorIcon();
      if (!icon) return setPosition(null);
      const readerBar = icon.dataset.historyIcon === "bar" ? icon.closest<HTMLElement>("[data-reader-bar], header") : null;
      const rect = icon.getBoundingClientRect();
      const middle = rect.left + rect.width / 2;
      const side = middle < window.innerWidth / 2 ? "left" : "right";
      setPosition({
        anchor: icon.dataset.historyIcon === "bar" ? "reader" : "header",
        side,
        style: {
          "--cl-icon-middle": `${Math.round(side === "left" ? middle : window.innerWidth - middle)}px`,
          "--cl-anchor-bottom": `${(readerBar ?? icon).getBoundingClientRect().bottom}px`,
        } as CSSProperties,
      });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, []);
  return position;
}

/**
 * Closes after a few seconds with a fade, waiting while the pointer or keyboard focus is on the prompt. `keepOpen()`: from now on
 * only the reader closes it.
 */
function useAutoClose(onClose: () => void) {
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
  return {
    fading,
    keepOpen: () => {
      setKeptOpen(true);
      setFading(false);
    },
    handlers: {
      onMouseEnter: pause,
      onMouseLeave: () => setPaused(false),
      onFocus: pause,
      onBlur: () => setPaused(false),
      // the fade is the only animation the prompt itself runs while it is fading
      onAnimationEnd: (e: AnimationEvent<HTMLDivElement>) => {
        if (fading && e.target === e.currentTarget) onClose();
      },
    } satisfies HTMLAttributes<HTMLDivElement>,
  };
}

interface InterceptorProps {
  variant: "clFirstRead" | "clWelcome" | "clSignUpStep";
  labelledBy: string;
  /** For analytics. */
  messageName: string;
  messageType?: "popup" | "toast";
  fading?: boolean;
  handlers?: HTMLAttributes<HTMLDivElement>;
  /** Under the reader bar (phones), run from gutter to gutter. */
  spansPhone?: boolean;
  onClose: () => void;
  children: ReactNode;
}

function Interceptor({ variant, labelledBy, messageName, messageType = "popup", fading = false, handlers, spansPhone, onClose, children }: InterceptorProps) {
  const lang = useInterfaceLang();
  const position = useAnchorPosition();
  // the icon's circle shows while a prompt does, and fades out with it
  useEffect(() => {
    updateHistoryIconState({ prompt: !fading });
  }, [fading]);
  useEffect(() => () => updateHistoryIconState({ prompt: false }), []);
  if (!position) return null;
  return createPortal(
    <div
      className={cx(styles.currentlyLearning, styles.clInterceptor, styles[variant], fading && styles.clFading, spansPhone && styles.clSpans)}
      role="dialog"
      aria-labelledby={labelledBy}
      data-testid={`cl-prompt-${messageName}`}
      data-anchor={position.anchor}
      data-side={position.side}
      lang={lang === "hebrew" ? "he" : "en"}
      dir={lang === "hebrew" ? "rtl" : "ltr"}
      style={position.style}
      data-anl-event="message_presented:scrollIntoView"
      data-anl-project="currently_learning"
      data-anl-message_name={messageName}
      data-anl-message_type={messageType}
      {...handlers}
    >
      <span className={styles.clInterceptorPointer} aria-hidden="true" />
      {children}
      <button type="button" className={styles.clInterceptorClose} aria-label={lang === "hebrew" ? "סגירה" : "Close"} onClick={onClose} data-anl-event="message_dismissed:click" data-anl-exit="close_button">
        <span className={cx(styles.clIcon, styles.clCloseIcon)} aria-hidden="true" />
      </button>
    </div>,
    document.body,
  );
}

const InterceptorTitle = ({ id, children }: { id: string; children: ReactNode }) => (
  <div className={styles.clInterceptorHead}>
    <p className={styles.clInterceptorTitle} id={id}>
      {children}
    </p>
  </div>
);

/** Once ever, when the reader's first place has been saved: "Saving your place as you learn." */
export function FirstReadNote({ onClose }: { onClose: () => void }) {
  const { fading, handlers } = useAutoClose(onClose);
  return (
    <Interceptor variant="clFirstRead" labelledBy="cl-first-read-title" messageName="first_read" messageType="toast" fading={fading} handlers={handlers} onClose={onClose}>
      <div className={styles.clInterceptorText}>
        <p className={styles.clInterceptorTitle} id="cl-first-read-title">
          <InterfaceText en="Saving your place as you learn." he="המקום שלך נשמר תוך כדי לימוד." />
        </p>
        <p className={styles.clInterceptorHint}>
          <InterfaceText en="Tap here anytime to get back to it." he="אפשר להקיש כאן בכל עת כדי לחזור אליו." />
        </p>
      </div>
    </Interceptor>
  );
}

export interface WelcomeBackCardProps {
  /** The reader's saved place in the text they have opened. */
  place: RecentBook;
  signedIn: boolean;
  /** The address to come back to after signing up. */
  next: string;
  onGo: () => void;
  onClose: () => void;
  lookup?: BookLookup;
}

/** Back in a text, away from where they were: "You were last learning {place}. Take me there". */
export function WelcomeBackCard({ place, signedIn, next, onGo, onClose, lookup }: WelcomeBackCardProps) {
  const he = useInterfaceLang() === "hebrew";
  const full = fullPlace(place);
  return (
    <Interceptor variant="clWelcome" labelledBy="cl-welcome-title" messageName="welcome_back" spansPhone onClose={onClose}>
      <InterceptorTitle id="cl-welcome-title">
        <InterfaceText en="Welcome back" he="שמחים שחזרת" />
      </InterceptorTitle>
      <p className={styles.clInterceptorBody}>
        <InterfaceText en="You were last learning" he="לאחרונה למדת" />{" "}
        <span className={styles.clInterceptorPlace}>
          <InterfaceText en={full.en} he={full.he} />
        </span>
        .
      </p>
      <Button variant="primary" block className={styles.clGo} onClick={onGo} data-testid="cl-take-me-there" data-anl-event="message_clicked:click" data-anl-element_type="button" data-anl-element_value="take_me_there" {...bookTags(place, lookup)}>
        <InterfaceText en="Take me there" he="קחו אותי לשם" />
      </Button>
      {signedIn ? (
        <p className={styles.clInterceptorHint}>
          <InterfaceText en="Tap" he="אפשר להקיש על" /> <span className={cx(styles.clIcon, styles.clHistoryIcon, styles.clInlineIcon)} role="img" aria-label={he ? "בלימוד כעת" : "Currently Learning"} />{" "}
          <InterfaceText en="anytime to see the texts you're currently learning." he="בכל עת כדי לראות את הטקסטים שלך." />
        </p>
      ) : (
        <p className={styles.clInterceptorHint}>
          <Link className={styles.clSignUpLink} href={withNext("/register", next)} onClick={onClose} data-signup-source="currently_learning_welcome_back" data-anl-event="message_clicked:click" data-anl-item_type="page" data-anl-item_id="register" data-anl-element_type="link" data-anl-element_value="sign_up">
            <InterfaceText en="Sign up" he="אפשר להירשם" />
          </Link>{" "}
          <InterfaceText en="to keep your place in every text." he="כדי לשמור את המקום שלך בכל טקסט." />
        </p>
      )}
    </Interceptor>
  );
}

/** Signed out, back at their place after "Take me there": signing up keeps it in every text. */
export function SignUpStep({ place, next, onClose, lookup }: { place: RecentBook; next: string; onClose: () => void; lookup?: BookLookup }) {
  const { fading, handlers } = useAutoClose(onClose);
  const where = placeInBook(place, lookup);
  return (
    <Interceptor variant="clSignUpStep" labelledBy="cl-sign-up-step-title" messageName="welcome_back_followup_signup" fading={fading} handlers={handlers} spansPhone onClose={onClose}>
      <InterceptorTitle id="cl-sign-up-step-title">
        <InterfaceText en="Back at" he="חזרת ל־" /> <InterfaceText en={where.en} he={where.he} />
      </InterceptorTitle>
      <p className={styles.clInterceptorBody}>
        <InterfaceText en="Sign up or log in to do this in every text" he="אפשר להירשם או להתחבר כדי לעשות את זה בכל טקסט" />
      </p>
      <SignInLinks source="currently_learning_welcome_back_followup_signup" next={next} clickEvent="message_clicked" />
    </Interceptor>
  );
}
