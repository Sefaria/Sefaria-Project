// The pieces the homepage section, the history list, the history page and the prompts are built from.
import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import Button from '../common/Button';
import SignupOptions from '../auth/SignupOptions';
import { useMounted } from '../Hooks';
import { persistSignupSource } from '../auth/authAnalytics';
import { itemProps } from '../uiAnalytics';
import {
  formatCount,
  formatDay,
  getBookCategory,
  getBookContentType,
  getBookTitle,
  getCurrentPath,
  getPlaceInBook,
  getPlaceUrl,
  getSignUpUrl,
} from './books';
import { useIconState } from './iconState';

const HISTORY_ICON = '/static/icons/lucide_history.svg';
const FEATURE_NAME = 'currently_learning';
const TITLE_CHARACTERS_KEPT = 8; // of a title cut short to make room for a long place

// For analytics: a link or button to a book at the reader's place. `element`: its elementType and elementValue.
// `position`: its place in the list, from 1.
const bookItemProps = (item, element, position) =>
  itemProps('book', item.book, { ...element, contentType: getBookContentType(item), position });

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
const CurrentlyLearningRow = ({ item, position, compact = false }) => {
  const mounted = useMounted(); // the day is in the reader's time zone, which the server doesn't know
  const title = getBookTitle(item);
  const titleKept = Math.min(Sefaria._v(title)?.length || 0, TITLE_CHARACTERS_KEPT);
  return (
    <li className="clRow" data-book={item.book} style={{ '--cl-title-kept': titleKept }}>
      <a className="clRowLink" href={getPlaceUrl(item)} {...bookItemProps(item, { elementType: 'card' }, position)}>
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
              <InterfaceText text={getPlaceInBook(item)} />
            </span>
            <span className={classNames('clDay', { 'sr-only': compact })}>
              {mounted ? formatDay(item.time_stamp) : ' '}
            </span>
          </span>
        </span>
        <span className="clRowArrow" aria-hidden="true">
          <span className="clIcon clArrow" aria-hidden="true" />
        </span>
      </a>
    </li>
  );
};
CurrentlyLearningRow.propTypes = {
  item: PropTypes.object.isRequired,
  position: PropTypes.number.isRequired,
  compact: PropTypes.bool,
};

// A homepage card: the title, the place, the day and "Continue →", whose link covers the whole card.
const CurrentlyLearningCard = ({ item, position }) => {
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
        <InterfaceText>currently_learning.place_label</InterfaceText> <InterfaceText text={getPlaceInBook(item)} />
      </p>
      <p className="clDay">{mounted ? formatDay(item.time_stamp) : ' '}</p>
      <a
        className="clRowLink clContinue"
        href={getPlaceUrl(item)}
        aria-label={`${Sefaria._('currently_learning.card_continue.aria')}: ${Sefaria._v(title)}`}
        {...bookItemProps(item, { elementType: 'card' }, position)}
      >
        <InterfaceText>currently_learning.card_continue.label</InterfaceText>
        <span className="clIcon clArrow" aria-hidden="true" />
      </a>
    </li>
  );
};
CurrentlyLearningCard.propTypes = { item: PropTypes.object.isRequired, position: PropTypes.number.isRequired };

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

// `total`: left out while it's not known yet
const AllHistoryLink = ({ total }) => {
  const count = total !== undefined && `(${formatCount(total)})`;
  return (
    <a
      className="clAllHistory"
      href="/history"
      {...itemProps('page', 'history', { elementType: 'link', elementValue: 'all_history' })}
    >
      {/* One run of text, so the underline runs unbroken through the count */}
      <span>
        <InterfaceText>currently_learning.all_history_link</InterfaceText>
        {count && (
          <>
            {' '}
            <span className="clCount">
              <InterfaceText text={{ en: count, he: count }} />
            </span>
          </>
        )}
      </span>
    </a>
  );
};
AllHistoryLink.propTypes = { total: PropTypes.number };

// When the reader's history can't load
const LoadError = ({ onRetry }) => (
  <div className="clLoadError" role="status">
    <p className="clLoadErrorText">
      <InterfaceText>currently_learning.load_error</InterfaceText>
    </p>
    <button
      type="button"
      className="clTryAgain"
      data-prevent-close="true"
      onClick={onRetry}
      {...itemProps('control', 'try_again', { elementType: 'button' })}
    >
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
    <a
      href="/settings/account"
      {...itemProps('page', 'account_settings', { elementType: 'link', elementValue: 'turn_it_back_on' })}
    >
      <InterfaceText>currently_learning.history_off.link</InterfaceText>
    </a>{' '}
    <InterfaceText>currently_learning.history_off.after_link</InterfaceText>
  </p>
);

// "Sign up or log in": one link to sign-up, which links to log in too. Hebrew opens with a lead-in before the link.
// `source`: where the link is, for sign-up analytics.
const SignUpLink = ({ source }) => (
  <>
    {Sefaria.interfaceLang === 'hebrew' && (
      <>
        <InterfaceText>currently_learning.signup_link_lead</InterfaceText>{' '}
      </>
    )}
    <a
      className="clSignUpLink"
      href={getSignUpUrl()}
      data-signup-source={source}
      {...itemProps('page', 'register', { elementType: 'link', elementValue: 'sign_up_or_log_in' })}
    >
      <InterfaceText>currently_learning.signup_link</InterfaceText>
    </a>
  </>
);
SignUpLink.propTypes = { source: PropTypes.string.isRequired };

// "Sign up or log in for free to save your spot in all your texts."
const SignUpInvitation = ({ source }) => (
  <>
    <SignUpLink source={source} /> <InterfaceText>currently_learning.signup_slot.after_link</InterfaceText>
  </>
);
SignUpInvitation.propTypes = { source: PropTypes.string.isRequired };

// Google and Apple log in or create an account; email goes to registration. All come back to this page.
// `source`: where the buttons are, for sign-up analytics.
const SignInButtons = ({ source }) => (
  <SignupOptions
    source={source}
    featureName={FEATURE_NAME}
    next={getCurrentPath()}
    onEmailClick={() => {
      persistSignupSource(source); // a full page load, which would lose it
      window.location.href = getSignUpUrl();
    }}
  />
);
SignInButtons.propTypes = { source: PropTypes.string.isRequired };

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
  bookItemProps,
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
