// The pieces the homepage section, the history list, the history page and the prompts are built from.
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import Button from '../common/Button';
import SignupOptions from '../auth/SignupOptions';
import { useMounted } from '../Hooks';
import {
  formatCount,
  formatDay,
  getBookCategory,
  getBookTitle,
  getCurrentPath,
  getPlaceInBook,
  getPlaceUrl,
  getSignUpUrl,
} from './books';
import { useIconState } from './iconState';

const HISTORY_ICON = '/static/icons/lucide_history.svg';
const SIGNUP_SOURCE = 'currently_learning';
const TITLE_CHARACTERS_KEPT = 8; // of a title cut short to make room for a long place

// The longest start of `text` that fits `room` px once it ends in "…", with no space or comma left before the "…"
const fitWithEllipsis = (context, text, room) => {
  const cut = (n) => `${text.slice(0, n).replace(/[\s,;:]+$/u, '')}…`;
  let [low, high] = [0, text.length - 1];
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (context.measureText(cut(mid)).width <= room) low = mid;
    else high = mid - 1;
  }
  return cut(low);
};

// A place that's cut short ends right after its last letter: CSS's own "…" keeps a space before it when the cut
// falls after one (Penina, design QA). The full place stays for screen readers; CSS's "…" is the fallback.
const TrimmedPlace = ({ text }) => {
  const isHebrew = Sefaria.interfaceLang === 'hebrew';
  const full = (isHebrew ? text.he || text.en : text.en || text.he) || '';
  const ref = useRef(null);
  const [shown, setShown] = useState(full);
  const [measures, setMeasures] = useState(0); // each one measures again from the full place
  useEffect(() => {
    // Measured again whenever the room for the place changes width, and once the fonts are in
    const area = ref.current?.closest('.clPlace')?.parentElement;
    const measureAgain = () => {
      setShown(full);
      setMeasures((count) => count + 1);
    };
    measureAgain();
    document.fonts?.ready.then(measureAgain);
    if (!area || typeof ResizeObserver === 'undefined') return undefined;
    let width = area.getBoundingClientRect().width;
    const observer = new ResizeObserver(([entry]) => {
      if (Math.abs(entry.contentRect.width - width) < 1) return;
      width = entry.contentRect.width;
      measureAgain();
    });
    observer.observe(area);
    return () => observer.disconnect();
  }, [full]);
  useLayoutEffect(() => {
    const span = ref.current;
    const box = span?.closest('.clPlace');
    if (shown !== full || !box || box.scrollWidth <= box.clientWidth) return;
    const style = getComputedStyle(span);
    const boxStyle = getComputedStyle(box);
    const context = document.createElement('canvas').getContext('2d');
    context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const [outer, inner] = [box.getBoundingClientRect(), span.getBoundingClientRect()];
    const room =
      boxStyle.direction === 'rtl'
        ? inner.right - outer.left - parseFloat(boxStyle.paddingLeft)
        : outer.right - parseFloat(boxStyle.paddingRight) - inner.left;
    setShown(fitWithEllipsis(context, full, room - 1));
  }, [shown, full, measures]);
  return (
    <>
      {shown !== full && <span className="sr-only">{full}</span>}
      <span className={isHebrew ? 'int-he' : 'int-en'} ref={ref} aria-hidden={shown !== full || undefined}>
        {shown}
      </span>
    </>
  );
};
TrimmedPlace.propTypes = { text: PropTypes.shape({ en: PropTypes.string, he: PropTypes.string }).isRequired };

// The history icon as a button. `inSiteHeader`: the desktop site header's, an image like the header's other icons.
const HistoryIconButton = React.forwardRef(({ open, inSiteHeader = false, ...props }, ref) => {
  const { prompt } = useIconState();
  return (
    <button
      type="button"
      ref={ref}
      className={classNames('clHeaderButton', { 'icon-only': inSiteHeader, clOpen: open, clActive: prompt })}
      aria-label={Sefaria._('currently_learning.title')}
      aria-expanded={open}
      {...props}
    >
      {inSiteHeader ? (
        <img src={HISTORY_ICON} className="button-icon" alt="" aria-hidden="true" />
      ) : (
        <span className="clIcon clHistoryIcon" aria-hidden="true" />
      )}
    </button>
  );
});
HistoryIconButton.displayName = 'HistoryIconButton';
HistoryIconButton.propTypes = { open: PropTypes.bool.isRequired, inSiteHeader: PropTypes.bool };

const Stripe = ({ color }) => <span className="clStripe" style={{ background: color }} aria-hidden="true" />;
Stripe.propTypes = { color: PropTypes.string };

// A text as one link: its title, then "Left off at {place} · {day}", and an arrow. `compact` (the phone homepage)
// is one line, "{title} {place}", and leaves the rest to screen readers.
const CurrentlyLearningRow = ({ item, compact = false }) => {
  const mounted = useMounted(); // the day is in the reader's time zone, which the server doesn't know
  const title = getBookTitle(item);
  const titleKept = Math.min(Sefaria._v(title)?.length || 0, TITLE_CHARACTERS_KEPT);
  return (
    <li className="clRow" data-book={item.book} style={{ '--cl-title-kept': titleKept }}>
      <a className="clRowLink" href={getPlaceUrl(item)}>
        <Stripe color={Sefaria.palette.categoryColor(getBookCategory(item))} />
        <span className="clRowText">
          <span className="clTitle serif">
            <InterfaceText text={title} />
          </span>
          <span className="clMeta">
            <span className="clPlace">
              <span className={classNames('clPlaceLabel', { 'sr-only': compact })}>
                <InterfaceText>currently_learning.place_label</InterfaceText>{' '}
              </span>
              <TrimmedPlace text={getPlaceInBook(item)} />
            </span>
            <span className={classNames('clDay', { 'sr-only': compact })}>{mounted && formatDay(item.time_stamp)}</span>
          </span>
        </span>
        <span className="clRowArrow" aria-hidden="true">
          <span className="clIcon clArrow" aria-hidden="true" />
        </span>
      </a>
    </li>
  );
};
CurrentlyLearningRow.propTypes = { item: PropTypes.object.isRequired, compact: PropTypes.bool };

// A homepage card: the title, the place, the day and "Continue →", whose link covers the whole card.
const CurrentlyLearningCard = ({ item }) => {
  const mounted = useMounted(); // the day is in the reader's time zone, which the server doesn't know
  const title = getBookTitle(item);
  return (
    <li
      className="clCard"
      data-book={item.book}
      style={{ borderTopColor: Sefaria.palette.categoryColor(getBookCategory(item)) }}
    >
      <h3 className="clTitle serif">
        <InterfaceText text={title} />
      </h3>
      <p className="clPlace">
        <InterfaceText>currently_learning.place_label</InterfaceText> <TrimmedPlace text={getPlaceInBook(item)} />
      </p>
      <p className="clDay">{mounted ? formatDay(item.time_stamp) : ' '}</p>
      <a
        className="clRowLink clContinue"
        href={getPlaceUrl(item)}
        aria-label={`${Sefaria._('currently_learning.card_continue.aria')}: ${Sefaria._v(title)}`}
      >
        <InterfaceText>currently_learning.card_continue.label</InterfaceText>
        <span className="clIcon clArrow" aria-hidden="true" />
      </a>
    </li>
  );
};
CurrentlyLearningCard.propTypes = { item: PropTypes.object.isRequired };

// Pale rows where texts will go, shaped like real ones, so an empty list reads as "your texts go here".
const SAMPLE_ROWS = [
  { category: 'Kabbalah', title: 'currently_learning.sample_row.title_1' },
  { category: 'Talmud', title: 'currently_learning.sample_row.title_2' },
  { category: 'Midrash', title: 'currently_learning.sample_row.title_3' },
];
const SampleRows = ({ count = SAMPLE_ROWS.length }) => (
  <ul className="clList clSamples" aria-hidden="true">
    {SAMPLE_ROWS.slice(0, count).map(({ category, title }) => (
      <li key={title} className="clRow clSample">
        <span className="clRowLink">
          <Stripe color={Sefaria.palette.categoryColor(category)} />
          <span className="clRowText">
            <span className="clTitle serif">
              <InterfaceText>{title}</InterfaceText>
            </span>
            <span className="clSamplePlace">
              <InterfaceText>currently_learning.sample_row.place</InterfaceText>
            </span>
          </span>
        </span>
      </li>
    ))}
  </ul>
);
SampleRows.propTypes = { count: PropTypes.number };

// The dashed placeholder for the next text. `columns`: how many of the homepage's card columns it fills.
const EmptySlot = ({ as: Tag = 'div', className = '', columns }) => (
  <Tag className={classNames('clEmptySlot', className)} style={columns && { '--cl-columns': columns }}>
    <p className="clEmptySlotText">
      <InterfaceText>currently_learning.empty_slot</InterfaceText>
    </p>
  </Tag>
);
EmptySlot.propTypes = { as: PropTypes.string, className: PropTypes.string, columns: PropTypes.number };

const AllHistoryLink = ({ total }) => {
  const count = `(${formatCount(total)})`;
  return (
    <a className="clAllHistory" href="/history">
      {/* One run of text with a real space, so the underline runs unbroken from "All" through ")" (Penina, design QA) */}
      <span>
        <InterfaceText>currently_learning.all_history_link</InterfaceText>{' '}
        <span className="clCount">
          <InterfaceText text={{ en: count, he: count }} />
        </span>
      </span>
    </a>
  );
};
AllHistoryLink.propTypes = { total: PropTypes.number.isRequired };

// Shown when the reader's history can't load: a short message and Try again (Penina, design QA)
const LoadError = ({ onRetry }) => (
  <div className="clLoadError" role="status">
    <p className="clLoadErrorText">
      <InterfaceText>currently_learning.load_error</InterfaceText>
    </p>
    <button type="button" className="clTryAgain" onClick={onRetry}>
      <InterfaceText>currently_learning.try_again</InterfaceText>
    </button>
  </div>
);
LoadError.propTypes = { onRetry: PropTypes.func.isRequired };

const Message = ({ id }) => (
  <p className="clMessage">
    <InterfaceText>{id}</InterfaceText>
  </p>
);
Message.propTypes = { id: PropTypes.string.isRequired };

const HistoryOffNote = () => (
  <p className="clMessage clHistoryOff">
    <InterfaceText>currently_learning.history_off.before_link</InterfaceText>{' '}
    <a href="/settings/account">
      <InterfaceText>currently_learning.history_off.link</InterfaceText>
    </a>{' '}
    <InterfaceText>currently_learning.history_off.after_link</InterfaceText>
  </p>
);

// "Sign up or log in": one link to sign-up, which links to log in too. Hebrew opens with a lead-in before the link.
const SignUpLink = () => (
  <>
    {Sefaria.interfaceLang === 'hebrew' && (
      <>
        <InterfaceText>currently_learning.signup_link_lead</InterfaceText>{' '}
      </>
    )}
    <a className="clSignUpLink" href={getSignUpUrl()}>
      <InterfaceText>currently_learning.signup_link</InterfaceText>
    </a>
  </>
);

// "Sign up or log in for free to save your spot in all your texts."
const SignUpInvitation = () => (
  <>
    <SignUpLink /> <InterfaceText>currently_learning.signup_slot.after_link</InterfaceText>
  </>
);

// Google and Apple log in or create an account; email goes to registration. All come back to this page.
const SignInButtons = () => (
  <SignupOptions
    source={SIGNUP_SOURCE}
    featureName={SIGNUP_SOURCE}
    next={getCurrentPath()}
    onEmailClick={() => {
      window.location.href = getSignUpUrl();
    }}
  />
);

const ShowMoreButton = ({ onClick, disabled }) => (
  <div className="clLoadMore">
    <Button onClick={onClick} disabled={disabled} className="clShowMore">
      <InterfaceText>currently_learning.show_more</InterfaceText>
    </Button>
  </div>
);
ShowMoreButton.propTypes = { onClick: PropTypes.func.isRequired, disabled: PropTypes.bool };

export {
  AllHistoryLink,
  LoadError,
  CurrentlyLearningCard,
  CurrentlyLearningRow,
  EmptySlot,
  HistoryIconButton,
  HistoryOffNote,
  Message,
  SampleRows,
  ShowMoreButton,
  SignInButtons,
  SignUpInvitation,
};
