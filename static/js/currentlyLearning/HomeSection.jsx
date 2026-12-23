// The library homepage's "Currently learning" section, above "Browse the Library": the reader's last texts.
import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import { useIsPhone } from '../Hooks';
import { getListAttributes, useSectionTracking } from './analytics';
import { useRecentBooks } from './books';
import { AllHistoryLink, CurrentlyLearningCard, CurrentlyLearningRow, EmptySlot, SignUpInvitation } from './parts';

const HOMEPAGE_LIMIT = 3;

// Desktop and tablet: a card per text, then one wide slot over the columns left: the empty slot, or the sign-up card
// when logged out
const HomeCards = ({ items, loggedIn }) => {
  const columnsLeft = HOMEPAGE_LIMIT - items.length;
  return (
    <ul className="clCards">
      {items.map((item) => (
        <CurrentlyLearningCard key={item.book} item={item} />
      ))}
      {loggedIn ? (
        columnsLeft > 0 && <EmptySlot as="li" className="clCard" columns={columnsLeft} />
      ) : (
        <li className="clCard clSignUpSlot" style={{ '--cl-columns': columnsLeft }}>
          <p className="clSignUpSlotTitle serif">
            <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
          </p>
          <p className="clSignUpSlotLine">
            <SignUpInvitation />
          </p>
        </li>
      )}
    </ul>
  );
};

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

// Narrow screens hide the third card with CSS
const countBooksShown = (section) =>
  Array.from(section.querySelectorAll('.clRowLink')).filter((link) => link.getClientRects().length).length;

const CurrentlyLearning = () => {
  const { books } = useRecentBooks(HOMEPAGE_LIMIT);
  const isPhone = useIsPhone();
  const sectionRef = useSectionTracking({
    pageType: 'home',
    sectionName: 'currently_learning',
    getAttributes: (section) => getListAttributes(countBooksShown(section), books.total),
  });
  if (!Sefaria.is_history_enabled || !books?.items.length) return null;
  const loggedIn = !!Sefaria._uid;
  // Logged out: only the most recent text, and an invitation to sign up to keep the rest
  const items = loggedIn ? books.items : books.items.slice(0, 1);
  const Items = isPhone ? HomeRows : HomeCards;
  return (
    <section
      className={classNames('currentlyLearning clHome sans-serif', { clHomePhone: isPhone })}
      aria-labelledby="currentlyLearningHeading"
      ref={sectionRef}
    >
      <div className="clHeader">
        <h2 className="clHeading" id="currentlyLearningHeading">
          <InterfaceText>currently_learning.title</InterfaceText>
        </h2>
        {loggedIn && <AllHistoryLink total={books.total} />}
      </div>
      <Items items={items} loggedIn={loggedIn} />
    </section>
  );
};

export default CurrentlyLearning;
