// The library homepage's "Currently learning" section, above "Browse the Library": the reader's last texts.
import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import { useIsPhone } from '../Hooks';
import { useSectionTracking } from '../uiAnalytics';
import { getListAttributes, useRecentBooks } from './books';
import { AllHistoryLink, CurrentlyLearningCard, CurrentlyLearningRow, EmptySlot, SignUpInvitation } from './parts';

const HOMEPAGE_LIMIT = 3;
const SIGNUP_SOURCE = 'currently_learning_home';

// Desktop and tablet: a card per text, then one wide slot over the columns left: the empty slot, or the sign-up card
// when logged out
const HomeCards = ({ items, loggedIn }) => {
  const columnsLeft = HOMEPAGE_LIMIT - items.length;
  return (
    <ul className="clCards">
      {items.map((item, i) => (
        <CurrentlyLearningCard key={item.book} item={item} position={i + 1} />
      ))}
      {loggedIn ? (
        columnsLeft > 0 && <EmptySlot as="li" className="clCard" columns={columnsLeft} />
      ) : (
        <li className="clCard clSignUpSlot" style={{ '--cl-columns': columnsLeft }}>
          <p className="clSignUpSlotTitle serif">
            <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
          </p>
          <p className="clSignUpSlotLine">
            <SignUpInvitation source={SIGNUP_SOURCE} />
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
      {items.map((item, i) => (
        <CurrentlyLearningRow key={item.book} item={item} position={i + 1} compact />
      ))}
    </ul>
    {!loggedIn && (
      <p className="clSignUpLine">
        <SignUpInvitation source={SIGNUP_SOURCE} />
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

// Narrow screens hide the third card with CSS, so ask the page
const countBooksShown = () =>
  Array.from(document.querySelectorAll('.clHome [data-item-type="book"]')).filter((el) => el.getClientRects().length)
    .length;

const CurrentlyLearning = () => {
  const { books } = useRecentBooks(HOMEPAGE_LIMIT);
  const isPhone = useIsPhone();
  const loggedIn = !!Sefaria._uid;
  // Logged out: only the most recent text, and an invitation to sign up to keep the rest
  const items = (loggedIn ? books?.items : books?.items.slice(0, 1)) || [];
  const sectionRef = useSectionTracking({
    pageType: 'home',
    sectionName: 'currently_learning',
    sectionPosition: 1,
    attributes: () => getListAttributes(countBooksShown(), books?.total),
  });
  if (!Sefaria.is_history_enabled || !items.length) return null;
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
