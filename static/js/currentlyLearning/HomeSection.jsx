// The library homepage's "Currently learning" section, above "Browse the Library": the reader's last texts.
import React from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import { useIsPhone } from '../Hooks';
import { useRecentBooks } from './books';
import { AllHistoryLink, CurrentlyLearningCard, CurrentlyLearningRow, EmptySlot, SignUpInvitation } from './parts';

const HOMEPAGE_LIMIT = 3;

// Desktop and tablet: a card per text, then the empty slot, or a sign-up card when logged out
const HomeCards = ({ items, loggedIn }) => (
  <ul className="clCards">
    {items.map((item) => (
      <CurrentlyLearningCard key={item.book} item={item} />
    ))}
    {loggedIn ? (
      items.length < HOMEPAGE_LIMIT && <EmptySlot as="li" />
    ) : (
      <li className="clSignUpSlot">
        <p className="clSignUpSlotTitle serif">
          <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
        </p>
        <p>
          <SignUpInvitation />
        </p>
      </li>
    )}
  </ul>
);

// Phones: a compact row per text, then a sign-up line when logged out
const HomeRows = ({ items, loggedIn }) => (
  <>
    <ul className="clList">
      {items.map((item) => (
        <CurrentlyLearningRow key={item.book} item={item} compact />
      ))}
    </ul>
    {!loggedIn && (
      <p className="clSignUpLine">
        <SignUpInvitation />
      </p>
    )}
  </>
);
const homeItemsPropTypes = {
  items: PropTypes.arrayOf(PropTypes.object).isRequired,
  loggedIn: PropTypes.bool.isRequired,
};
HomeCards.propTypes = homeItemsPropTypes;
HomeRows.propTypes = homeItemsPropTypes;

const CurrentlyLearning = () => {
  const books = useRecentBooks(HOMEPAGE_LIMIT);
  const isPhone = useIsPhone();
  if (!Sefaria.is_history_enabled || !books?.items.length) return null;
  const loggedIn = !!Sefaria._uid;
  // Logged out: only the most recent text, and an invitation to sign up to keep the rest
  const items = loggedIn ? books.items : books.items.slice(0, 1);
  const Items = isPhone ? HomeRows : HomeCards;
  return (
    <section className="currentlyLearning clHome sans-serif" aria-labelledby="currentlyLearningHeading">
      <h2 className="clHeading" id="currentlyLearningHeading">
        <InterfaceText>currently_learning.title</InterfaceText>
      </h2>
      <Items items={items} loggedIn={loggedIn} />
      {loggedIn && (
        <div className="clFooter">
          <AllHistoryLink total={books.total} />
        </div>
      )}
    </section>
  );
};

export default CurrentlyLearning;
