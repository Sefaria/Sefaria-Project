// The pieces the homepage section, the history list, the history page and the prompts are built from.
import React from 'react';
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

const HistoryIcon = ({ className = '' }) => <img src={HISTORY_ICON} className={className} alt="" aria-hidden="true" />;
HistoryIcon.propTypes = { className: PropTypes.string };

const HistoryIconButton = React.forwardRef(({ open, className = '', ...props }, ref) => {
  const { prompt } = useIconState();
  return (
    <button
      type="button"
      ref={ref}
      className={classNames('clHeaderButton', className, { clActive: open || prompt })}
      aria-label={Sefaria._('currently_learning.title')}
      aria-expanded={open}
      {...props}
    >
      <HistoryIcon className="button-icon" />
    </button>
  );
});
HistoryIconButton.displayName = 'HistoryIconButton';
HistoryIconButton.propTypes = { open: PropTypes.bool.isRequired, className: PropTypes.string };

const Stripe = ({ color }) => <span className="clStripe" style={{ background: color }} aria-hidden="true" />;
Stripe.propTypes = { color: PropTypes.string };

// A text as one link: its title, then its place and day. `compact` (the phone homepage) leaves the day to screen
// readers.
const CurrentlyLearningRow = ({ item, compact = false }) => {
  const mounted = useMounted(); // the day is in the reader's time zone, which the server doesn't know
  return (
    <li className="clRow" data-book={item.book}>
      <a className="clRowLink" href={getPlaceUrl(item)}>
        <Stripe color={Sefaria.palette.categoryColor(getBookCategory(item))} />
        <span className="clRowText">
          <span className="clTitle serif">
            <InterfaceText text={getBookTitle(item)} />
          </span>
          <span className="clMeta">
            <span className="clPlace">
              <span className="sr-only">
                <InterfaceText>currently_learning.place_label</InterfaceText>{' '}
              </span>
              <InterfaceText text={getPlaceInBook(item)} />
            </span>
            <span className={classNames('clDay', { 'sr-only': compact })}>{mounted && formatDay(item.time_stamp)}</span>
          </span>
        </span>
      </a>
    </li>
  );
};
CurrentlyLearningRow.propTypes = { item: PropTypes.object.isRequired, compact: PropTypes.bool };

const CurrentlyLearningCard = ({ item }) => {
  const mounted = useMounted(); // the day is in the reader's time zone, which the server doesn't know
  return (
    <li
      className="clCard"
      data-book={item.book}
      style={{ borderTopColor: Sefaria.palette.categoryColor(getBookCategory(item)) }}
    >
      <a className="clRowLink" href={getPlaceUrl(item)}>
        <span className="clTitle serif">
          <InterfaceText text={getBookTitle(item)} />
        </span>
        <span className="clPlace">
          <InterfaceText>currently_learning.place_label</InterfaceText> <InterfaceText text={getPlaceInBook(item)} />
        </span>
        <span className="clDay">{mounted && formatDay(item.time_stamp)}</span>
        <span className="clContinue" aria-hidden="true">
          <InterfaceText>currently_learning.card_continue.label</InterfaceText>
        </span>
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
            <span className="clMeta">
              <span className="clPlace">
                <InterfaceText>currently_learning.sample_row.place</InterfaceText>
              </span>
            </span>
          </span>
        </span>
      </li>
    ))}
  </ul>
);
SampleRows.propTypes = { count: PropTypes.number };

const EmptySlot = ({ as: Tag = 'div' }) => (
  <Tag className="clEmptySlot">
    <InterfaceText>currently_learning.empty_slot</InterfaceText>
  </Tag>
);
EmptySlot.propTypes = { as: PropTypes.string };

const AllHistoryLink = ({ total }) => (
  <a className="clAllHistory" href="/history">
    <InterfaceText>currently_learning.all_history_link</InterfaceText>{' '}
    <span className="clCount">({formatCount(total)})</span>
  </a>
);
AllHistoryLink.propTypes = { total: PropTypes.number.isRequired };

const Message = ({ id }) => (
  <p className="clMessage">
    <InterfaceText>{id}</InterfaceText>
  </p>
);
Message.propTypes = { id: PropTypes.string.isRequired };

const HistoryOffNote = () => (
  <p className="clHistoryOff">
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
  CurrentlyLearningCard,
  CurrentlyLearningRow,
  EmptySlot,
  HistoryIcon,
  HistoryIconButton,
  HistoryOffNote,
  Message,
  SampleRows,
  ShowMoreButton,
  SignInButtons,
  SignUpInvitation,
};
