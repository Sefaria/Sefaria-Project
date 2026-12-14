// "Currently learning": the reader's most recently read books, each at its last place, on the homepage and in the
// header, and the history page's Books view (the last 30 days, grouped by book).
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import Button from './common/Button';
import { DropdownMenu } from './common/DropdownMenu';
import { mountDemoPanel, readDemo, useDemoArm } from './CurrentlyLearningDemo';

// The interface's direction, for pieces shown inside the reader, which takes the text's direction (an English text
// made Hebrew cards read left to right) (Penina, 2026-12-13)
const uiDir = () => (Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr');

const HOMEPAGE_LIMIT = 3; // matches HOMEPAGE_RECENT_BOOKS on the server, which renders the homepage's first list
const PANEL_LIMIT = 5;
const DAY_MS = 24 * 60 * 60 * 1000;

// Mockup: ?cl_dot=1 shows the "something for you here" dot on the history icon.
const SHOW_DOT_MOCKUP =
  typeof window !== 'undefined' &&
  (new URLSearchParams(window.location.search).get('cl_dot') === '1' || !!readDemo().dot);

// Mockup: ?cl_firstread=1 shows the first-real-read toast ("We're keeping your place in this book").
const FIRST_READ_MOCKUP =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('cl_firstread') === '1';

// The dot on the history icon: "there's something for you here". Shown by the mockup flag, or once the first-real-read
// toast closes; cleared when the list is opened.
const SHOW_DOT_EVENT = 'currentlyLearning:showDot';
const useHistoryDot = () => {
  const [dot, setDot] = useState(SHOW_DOT_MOCKUP);
  useEffect(() => {
    const show = () => setDot(true);
    document.addEventListener(SHOW_DOT_EVENT, show);
    return () => document.removeEventListener(SHOW_DOT_EVENT, show);
  }, []);
  return [dot, () => setDot(false)];
};

const locale = () => (Sefaria.interfaceLang === 'hebrew' ? 'he-IL' : 'en-US');
const formatDate = (ts, opts = { month: 'short', day: 'numeric' }) =>
  new Date(ts * 1000).toLocaleDateString(locale(), opts);
const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();

// 'today' | 'yesterday' | null, in the reader's time zone
const relativeDay = (ts) => {
  const day = startOfDay(new Date(ts * 1000));
  const today = startOfDay(new Date());
  return day === today ? 'today' : day === today - DAY_MS ? 'yesterday' : null;
};

// The day only, no time: "Today", or as the Library Assistant's chat history: "Nov 28", with the year only when it
// isn't this year: "Dec 30, 2025"
const formatWhen = (ts) => {
  if (relativeDay(ts) === 'today') return Sefaria._('currently_learning.today');
  const opts = { month: 'short', day: 'numeric' };
  if (new Date(ts * 1000).getFullYear() !== new Date().getFullYear()) opts.year = 'numeric';
  return formatDate(ts, opts);
};

const bookInfo = (item) => {
  // Logged-in recent books come with their title and category; logged-out ones and history places don't.
  const index = Sefaria.index(item.book);
  const title = item.title || (index ? { en: index.title, he: index.heTitle } : { en: item.book, he: item.book });
  const category = item.category || index?.categories?.[0] || '';
  return { title, category };
};

// Through InterfaceText, so Hebrew gets the Hebrew font.
// No hover text for a cut title or place: Penina decided it's overkill (2026-11-30)
const BookTitle = ({ title }) => (
  <h3 className="clBook serif">
    <InterfaceText text={title} />
  </h3>
);
BookTitle.propTypes = { title: PropTypes.object.isRequired };

// The Library Assistant's location pin (Lucide map-pin), for "your place in this book"
const pinIcon = (
  <svg
    className="clPin"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" />
    <circle cx="12" cy="10" r="3" />
  </svg>
);

// The place without the book's name, e.g. "6:3" for "Genesis 6:3".
const PlaceInBook = ({ item }) => {
  const heBook = Sefaria.index(item.book)?.heTitle;
  // The place without the book: "Genesis 6:1" → "6:1". Books with named sections join them with a comma, so
  // "Zohar, Bereshit 102:448" → "Bereshit 102:448". TODO: check this with Yishai (design-notes pickup, Open).
  const strip = (ref, title) => {
    if (!ref || !title) return ref;
    for (const sep of [' ', ', ']) {
      if (ref.startsWith(title + sep)) return ref.slice(title.length + sep.length);
    }
    return ref;
  };
  // Logged-out places are stored in their URL form ("Pesachim.2a.1-9"); read them as "Pesachim 2a:1-9" first
  const ref = item.ref && Sefaria.humanRef(item.ref);
  return <InterfaceText text={{ en: strip(ref, item.book), he: strip(item.he_ref || ref, heBook) }} />;
};
const RefLabel = ({ item }) => <InterfaceText text={{ en: item.ref, he: item.he_ref || item.ref }} />;
RefLabel.propTypes = { item: PropTypes.object.isRequired };

const placeUrl = (item) => {
  const query = new URLSearchParams(Sefaria.util.getUrlVersionsParams(item.versions)).toString();
  return `/${Sefaria.normRef(item.ref)}${query ? `?${query}` : ''}`;
};

const signUpNext = (process = '') =>
  typeof window !== 'undefined' ? '?' + process + 'next=' + encodeURIComponent(Sefaria.util.currentPath()) : '';

const useRecentBooks = (limit, reloadKey = 0) => {
  // Up to `limit` recent books, or null while loading. Logged-out readers' books are in a cookie only the
  // browser reads, so they load after mount, as do logged-in books the page wasn't rendered with.
  const [books, setBooks] = useState(() => Sefaria.cachedRecentBooks(limit));
  const load = useCallback(() => {
    if (!limit) return; // nothing asked for
    Sefaria.recentBooks(limit).then(setBooks, () => setBooks([]));
  }, [limit]);
  useEffect(load, [load, reloadKey]);
  useEffect(() => Sefaria.onRecentBooksChange(load), [load]);
  return books;
};

// MOCKUP: how the card marks the place: ?cl_place=text (default, chosen) | pin | history. Read once, as the URL changes.
const PLACE_MARKER =
  typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('cl_place') || 'text' : 'text';
const historyPlaceIcon = (
  <svg className="clPin" viewBox="0 0 18 18" fill="none" aria-hidden="true" focusable="false">
    <path
      d="M2.25 9C2.25 10.335 2.64588 11.6401 3.38758 12.7501C4.12928 13.8601 5.18349 14.7253 6.41689 15.2362C7.65029 15.7471 9.00749 15.8808 10.3169 15.6203C11.6262 15.3599 12.829 14.717 13.773 13.773C14.717 12.829 15.3599 11.6262 15.6203 10.3169C15.8808 9.00749 15.7471 7.65029 15.2362 6.41689C14.7253 5.18349 13.8601 4.12928 12.7501 3.38758C11.6401 2.64588 10.335 2.25 9 2.25C7.11296 2.2571 5.30173 2.99342 3.945 4.305L2.25 6M6 6H2.25V2.25M9 5.25V9L12 10.5"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

// Homepage card: the title (up to 2 lines, the rest on hover), the place in the book, the day, and Continue. Each is
// one row of the row's grid, so they line up across the cards.
const CurrentlyLearningCard = ({ item }) => {
  const { title, category } = bookInfo(item);
  // The day is in the reader's time zone, which the server doesn't know, so it's shown once rendered in the browser.
  const [isMounted, setIsMounted] = useState(false);
  useEffect(() => setIsMounted(true), []);
  return (
    <li className="clCard" style={{ borderTopColor: Sefaria.palette.categoryColor(category) }}>
      <BookTitle title={title} />
      <p className="clPlace">
        {PLACE_MARKER === 'pin' && pinIcon}
        {PLACE_MARKER === 'history' && historyPlaceIcon}
        <span className={PLACE_MARKER === 'text' ? 'clPlaceLabel' : 'sr-only'}>
          <InterfaceText>currently_learning.place_label</InterfaceText>{' '}
        </span>
        <span className="clRef">
          <PlaceInBook item={item} />
        </span>
      </p>
      <p className="clCardWhen">{isMounted ? formatWhen(item.time_stamp) : '\u00a0'}</p>
      {/* A ghost button, "Continue →" (screen readers hear "Continue learning: {book}") (Mickey: three filled buttons were overwhelming). The link stretches over
          the whole card, so the card is the target. */}
      <a
        className="clCardContinue"
        href={placeUrl(item)}
        aria-label={`${Sefaria._('currently_learning.card_continue.aria')}: ${Sefaria._v(title)}`}
      >
        <InterfaceText>currently_learning.card_continue.label</InterfaceText>
        {arrowRightIcon}
      </a>
    </li>
  );
};
CurrentlyLearningCard.propTypes = { item: PropTypes.object.isRequired };

// Lucide arrow-right, in the link's color
const arrowRightIcon = (
  <svg
    className="clArrow"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path d="M5 12h14" />
    <path d="m12 5 7 7-7 7" />
  </svg>
);

// "See all history →", with how many more books there are beyond the ones shown: "See all history (4) →".
// The recent-books API returns at most 20, so past that it's "(17+)". Engineering: return the total from the server.
const RECENT_BOOKS_MAX = 20;
const AllHistoryLink = ({ shownCount = null }) => {
  const all = useRecentBooks(shownCount === null ? 0 : RECENT_BOOKS_MAX);
  // The total number of books in their history, not only those beyond the homepage (Penina, 2026-12-09)
  let total = shownCount !== null && all ? all.length : 0;
  // MOCKUP: ?cl_books=N stands for a history of N books, so the count matches
  if (BOOKS_CAP) total = BOOKS_CAP === -1 ? 0 : Math.min(total, BOOKS_CAP);
  const countLabel = `(${total}${total >= RECENT_BOOKS_MAX ? '+' : ''})`;
  return (
    <a className="clShowMore" href="/history">
      {/* "All history" on every screen (Penina, 2026-12-13; was "See all history" on desktop) */}
      <InterfaceText>currently_learning.all_history_link</InterfaceText>
      {/* In InterfaceText so Hebrew's count takes the Hebrew font and line height, not the English one (Penina,
          2026-12-13) */}
      {total > 0 && (
        <span className="clMoreCount">
          <InterfaceText text={{ en: countLabel, he: countLabel }} />
        </span>
      )}
    </a>
  );
};
AllHistoryLink.propTypes = { shownCount: PropTypes.number };

// MOCKUP: ?cl_history=off shows the reader as if they'd turned reading history off in settings. Read once at load.
const HISTORY_OFF_MOCKUP =
  typeof window !== 'undefined' &&
  (new URLSearchParams(window.location.search).get('cl_history') === 'off' || !!readDemo().historyOff);
const historyEnabled = () => Sefaria.is_history_enabled && !HISTORY_OFF_MOCKUP;

// What the history icon opens when reading history is off in settings; also the library's history page then
const HistoryOffMessage = () => (
  <p className="clMessage clHistoryOff">
    <InterfaceText>currently_learning.history_off.before_link</InterfaceText>{' '}
    <a href="/settings/account">
      <InterfaceText>currently_learning.history_off.link</InterfaceText>
    </a>{' '}
    <InterfaceText>currently_learning.history_off.after_link</InterfaceText>
  </p>
);

// MOCKUP: the homepage section on phones: ?cl_mobile=stack (default) | row (one swipeable row of cards). Read once.
const MOBILE_LAYOUT =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('cl_mobile') === 'row'
    ? 'row'
    : 'stack';

// Logged out, the homepage has no round sign-in buttons (phone or desktop), just a sign-up link; the buttons stay in
// the welcome back card. MOCKUP: ?cl_hp_buttons=on brings them back for comparison.
const HP_NO_BUTTONS =
  typeof window === 'undefined' || new URLSearchParams(window.location.search).get('cl_hp_buttons') !== 'on';

// MOCKUP: the logged-out sign-up under their one book on phones: ?cl_lo_phone=full (default) | notitle | inline | line
const LO_PHONE = (() => {
  if (typeof window === 'undefined') return 'full';
  if (HP_NO_BUTTONS) return 'line';
  const v = new URLSearchParams(window.location.search).get('cl_lo_phone');
  return ['notitle', 'inline', 'line'].includes(v) ? v : 'full';
})();

// Phone homepage rows are tinted (chosen). MOCKUP: ?cl_rows=plain | outline | card shows the others for comparison.
const PHONE_ROWS = (() => {
  if (typeof window === 'undefined') return 'tint';
  const v = new URLSearchParams(window.location.search).get('cl_rows');
  return ['plain', 'outline', 'card'].includes(v) ? v : 'tint';
})();

// Phone homepage: the section sits on a pale gray band, edge to edge (chosen). MOCKUP: ?cl_sep=none | line | card
// shows the others for comparison.
const PHONE_SEP = (() => {
  if (typeof window === 'undefined') return 'band';
  const v = new URLSearchParams(window.location.search).get('cl_sep');
  return ['none', 'line', 'card'].includes(v) ? v : 'band';
})();

// The rows on the gray band: inset (the design: hairlines between the books, each color stripe stopping short of them).
// MOCKUP ?cl_edge=none (white rows, light border) | border | darker | color | shadow | list | split
const ROW_EDGE = (() => {
  if (typeof window === 'undefined') return 'inset';
  const v = new URLSearchParams(window.location.search).get('cl_edge');
  return ['none', 'border', 'darker', 'color', 'shadow', 'list', 'split'].includes(v) ? v : 'inset';
})();

// MOCKUP: ?cl_gap=12 | 16 spaces the phone rows further apart (default 8px)
const ROW_GAP = (() => {
  if (typeof window === 'undefined') return '';
  const v = new URLSearchParams(window.location.search).get('cl_gap');
  return ['12', '16'].includes(v) ? v : '';
})();

// MOCKUP: ?cl_books=1|2 shows only that many of the reader's books on the homepage
const BOOKS_CAP = (() => {
  if (typeof window === 'undefined') return 0;
  const param = new URLSearchParams(window.location.search).get('cl_books');
  // Demo panel's "Texts in your history" when the URL doesn't say
  const n = parseInt(param ?? readDemo().books, 10);
  return n > 0 ? n : n === 0 ? -1 : 0; // -1: none
})();

// MOCKUP ?cl_test=edge | edge2: worst-case books from design-notes/currently-learning-edge-cases.md in place of the
// reader's own (titles, places and dates as the real data would give them)
const EDGE_BOOKS = (() => {
  if (typeof window === 'undefined') return null;
  const v = new URLSearchParams(window.location.search).get('cl_test');
  const now = Date.now() / 1000;
  const lastYear = new Date(new Date().getFullYear() - 1, 11, 28).getTime() / 1000;
  const sets = {
    edge: [
      {
        book: 'Annotations of Minchat Chinukh on Mishneh Torah, First Fruits and other Gifts to Priests Outside the Sanctuary',
        title: {
          en: 'Annotations of Minchat Chinukh on Mishneh Torah, First Fruits and other Gifts to Priests Outside the Sanctuary',
          he: 'חידושים ומקורים מבעל מנחת חינוך על משנה תורה, הלכות ביכורים ושאר מתנות כהונה שבגבולין',
        },
        category: 'Halakhah',
        ref: 'Annotations of Minchat Chinukh on Mishneh Torah, First Fruits and other Gifts to Priests Outside the Sanctuary 1:1:1',
        he_ref: 'חידושים ומקורים מבעל מנחת חינוך על משנה תורה, הלכות ביכורים ושאר מתנות כהונה שבגבולין א׳:א׳:א׳',
        time_stamp: now,
      },
      {
        book: 'Tosafot on Bava Batra',
        title: { en: 'Tosafot on Bava Batra', he: 'תוספות על בבא בתרא' },
        category: 'Talmud',
        ref: 'Tosafot on Bava Batra 175b:20:3-176a:16:1',
        he_ref: 'תוספות על בבא בתרא קע״ה ב:כ׳:ג׳-קע״ו א:ט״ז:א׳',
        time_stamp: now - 86400 * 3,
      },
      {
        book: 'Sefer HaMitzvot',
        title: { en: 'Sefer HaMitzvot', he: 'ספר המצוות' },
        category: 'Halakhah',
        ref: 'Sefer HaMitzvot, Negative Commandments 365',
        he_ref: 'ספר המצוות, מצוות לא תעשה שס״ה',
        time_stamp: lastYear,
      },
    ],
    edge2: [
      {
        book: 'Chafetz Chaim',
        title: { en: 'Chafetz Chaim', he: 'חפץ חיים' },
        category: 'Halakhah',
        ref: 'Chafetz Chaim, Introduction to the Laws of the Prohibition of Lashon Hara and Rechilut, Negative Commandments 17',
        he_ref: 'חפץ חיים, פתיחה להלכות לשון הרע ורכילות, לאוין י״ז',
        time_stamp: now,
      },
      {
        book: 'Job',
        title: { en: 'Job', he: 'איוב' },
        category: 'Tanakh',
        ref: 'Job 1:1',
        he_ref: 'איוב א׳:א׳',
        time_stamp: now - 86400,
      },
      {
        book: 'Zohar',
        title: { en: 'Zohar', he: 'ספר הזהר' },
        category: 'Kabbalah',
        ref: 'Zohar, Bereshit 102:448',
        he_ref: 'ספר הזהר, בראשית ק״ב:תמ״ח',
        time_stamp: lastYear,
      },
    ],
  };
  return sets[v] || null;
})();

const CurrentlyLearning = () => {
  const realBooks = useRecentBooks(HOMEPAGE_LIMIT);
  const allBooks = EDGE_BOOKS && realBooks ? EDGE_BOOKS : realBooks;
  const books = allBooks && BOOKS_CAP ? (BOOKS_CAP === -1 ? [] : allBooks.slice(0, BOOKS_CAP)) : allBooks;
  if (!historyEnabled() || books === null) return null;
  const loggedIn = !!Sefaria._uid;
  // The section appears once there's a book to continue; before that, Currently Learning is only in the menus.
  if (!books.length) return null;
  const shown = loggedIn ? books : books.slice(0, 1);
  return (
    <section
      className={`currentlyLearning sans-serif clMobile-${MOBILE_LAYOUT} clRows-${PHONE_ROWS} clSep-${PHONE_SEP} clEdge-${ROW_EDGE}${ROW_GAP ? ' clGap-' + ROW_GAP : ''}`}
      aria-labelledby="currentlyLearningHeading"
    >
      <div className="clHeader">
        <h2 className="clHeading" id="currentlyLearningHeading">
          <InterfaceText>currently_learning.title</InterfaceText>
        </h2>
        {loggedIn && <AllHistoryLink shownCount={shown.length} />}
      </div>
      {/* Phones: one compact row per book, like the menu's list, so the section doesn't push the library down.
          Both layouts are rendered because the server doesn't know the screen size; CSS shows one. */}
      <div className="clHomeCompact">
        <ul className="clCompactList">
          {shown.map((item) => (
            <CompactBookRow key={item.book} item={item} withContinue />
          ))}
          {/* No "What you learn next" row on phones: one row is already a whole list there (Penina, 2026-12-13). Desktop
              keeps the empty slot, which fills the card row. */}
        </ul>
        {!loggedIn && (LO_PHONE === 'full' || LO_PHONE === 'notitle') && (
          <div className={'clCompactSignUp' + (LO_PHONE === 'notitle' ? ' clCompactSignUpNoTitle' : '')}>
            {LO_PHONE === 'full' && (
              <p className="clEmptyTitle serif">
                <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
              </p>
            )}
            <CurrentlyLearningSignIn>
              <InterfaceText>currently_learning.signup_slot.body</InterfaceText>
            </CurrentlyLearningSignIn>
          </div>
        )}
        {/* Shorter: the line beside the round buttons, in one dashed row */}
        {!loggedIn && LO_PHONE === 'inline' && (
          <div className="clCompactSignUp clCompactSignUpInline">
            <p className="clSignInText">
              <InterfaceText>currently_learning.signup_slot.body</InterfaceText>
            </p>
            {signInButtons()}
          </div>
        )}
        {/* Shortest: one line of text with the sign-up link, no buttons */}
        {!loggedIn && LO_PHONE === 'line' && (
          <p className="clCompactSignUpLine">
            <SignUpOrLogIn /> <InterfaceText>currently_learning.signup_slot.after_link</InterfaceText>
          </p>
        )}
      </div>
      <ul className="clCards">
        {/* Logged out: their latest book and an invitation to sign up to keep the rest */}
        {shown.map((item) => (
          <CurrentlyLearningCard key={item.book} item={item} />
        ))}
        {/* Logged in with fewer than 3 books: one wide empty slot fills the rest of the row */}
        {loggedIn && shown.length < HOMEPAGE_LIMIT && (
          <li className="clCard clEmptySlot" style={{ gridColumn: `span ${HOMEPAGE_LIMIT - shown.length}` }}>
            <p className="clEmptySlotText">
              <InterfaceText>currently_learning.empty_slot</InterfaceText>
            </p>
          </li>
        )}
        {!loggedIn && (
          <li className="clCard clSignUpCard" style={{ gridColumn: `span ${HOMEPAGE_LIMIT - shown.length}` }}>
            <p className="clEmptyTitle serif">
              <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
            </p>
            {HP_NO_BUTTONS ? (
              <p className="clSignUpLine">
                <SignUpOrLogIn /> <InterfaceText>currently_learning.signup_slot.after_link</InterfaceText>
              </p>
            ) : (
              <CurrentlyLearningSignIn>
                <InterfaceText>currently_learning.signup_slot.body</InterfaceText>
              </CurrentlyLearningSignIn>
            )}
          </li>
        )}
      </ul>
    </section>
  );
};

const LoadingText = () => (
  <p className="clMessage">
    <InterfaceText>currently_learning.loading</InterfaceText>
  </p>
);

// Logged out: a line of text over the Library Assistant's round Google / Apple / email buttons. The buttons both
// sign up and log in, since each provider either finds the account or makes one.
const emailIcon = (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
    <rect width="20" height="16" x="2" y="4" rx="2" />
    <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" strokeLinecap="round" />
  </svg>
);
const SIGN_IN_OPTIONS = [
  {
    key: 'google',
    path: '/accounts/google/login/',
    process: 'process=login&', // as the Library Assistant's wall
    label: 'auth.continue_with_google',
    icon: '/static/icons/google.svg',
  },
  {
    key: 'apple',
    path: '/accounts/apple/login/',
    process: 'process=login&',
    label: 'auth.continue_with_apple',
    icon: '/static/icons/apple.svg',
  },
  { key: 'email', path: '/register', process: 'method=email&', label: 'auth.continue_with_email', icon: null },
];

const CurrentlyLearningSignIn = ({ align = 'center', children }) => (
  <div className={'clSignIn' + (align === 'start' ? ' clSignInStart' : '')}>
    <p className="clSignInText">{children}</p>
    <div className="clSignInOptions">
      {SIGN_IN_OPTIONS.map(({ key, path, process, label, icon }) => (
        <a key={key} className="clSignInOption" href={path + signUpNext(process)} aria-label={Sefaria._(label)}>
          <span className="clSignInCircle" aria-hidden="true">
            {icon ? <img src={icon} alt="" /> : emailIcon}
          </span>
        </a>
      ))}
    </div>
  </div>
);
CurrentlyLearningSignIn.propTypes = { align: PropTypes.oneOf(['center', 'start']), children: PropTypes.node };

// A book as one link: its title and "place · when". Used where space is tight: the mobile menu and the reader's sheet.
const CompactBookRow = ({ item, withContinue = false }) => {
  const { title, category } = bookInfo(item);
  return (
    <li
      className="clCompactRow"
      style={{
        '--cl-category-color': Sefaria.palette.categoryColor(category),
        // How many of the title's characters a very long place must leave room for: the whole title up to 8
        '--cl-title-keep': Math.min((Sefaria._v(title) || '').length, 8),
      }}
    >
      <a href={placeUrl(item)}>
        <span className="clStripe" style={{ background: Sefaria.palette.categoryColor(category) }} aria-hidden="true" />
        {/* Phone homepage: the arrow is the row's "Continue", so screen readers hear "Continue learning: {book}…" as on
            the desktop card */}
        {withContinue && (
          <span className="sr-only">
            <InterfaceText>currently_learning.card_continue.aria</InterfaceText>:{' '}
          </span>
        )}
        <span className="clCompactText">
          <span className="clCompactTitle serif">
            <InterfaceText text={title} />
          </span>
          {/* One line: "Left off at {place}" cut with "…" if needed; the day sits after it only when it fits on that
              line, otherwise it wraps onto a hidden second line */}
          <span className="clCompactPlace">
            <span className="clCompactPlaceText">
              <span className="clPlaceLabel">
                <InterfaceText>currently_learning.place_label</InterfaceText>{' '}
              </span>
              <PlaceInBook item={item} />
            </span>
            <span className="clWhen">
              <span aria-hidden="true">&nbsp;·&nbsp;</span>
              {formatWhen(item.time_stamp)}
            </span>
          </span>
        </span>
        {/* Homepage on phones: a ghost arrow button, the phone's "Continue learning" (the whole row is the link). Tried a
            "Continue →" label: too heavy. */}
        {withContinue && (
          <span className="clCompactContinue" aria-hidden="true">
            {arrowRightIcon}
          </span>
        )}
      </a>
    </li>
  );
};
CompactBookRow.propTypes = { item: PropTypes.object.isRequired, withContinue: PropTypes.bool };

const CompactAllHistoryLink = () => (
  <a className="clCompactAll" href="/history">
    <InterfaceText>currently_learning.all_history_link</InterfaceText>
  </a>
);

// The list in the mobile menu and the reader's sheet: up to 3 books logged in; logged out, the one book kept and
// the sign-in buttons.
// "Sign up or log in": two links, to the sign-up page and the log-in page; "or" stays plain text
// One link to the sign-up page, which also links to log in (two links side by side were too small to tap)
// Hebrew opens with an unlinked "אפשר" before the link ("אפשר להירשם או להתחבר"); English has no lead-in (Penina,
// 2026-12-13)
const SignUpOrLogIn = () => (
  <>
    {Sefaria.interfaceLang === 'hebrew' && (
      <>
        <InterfaceText>currently_learning.signup_link_lead</InterfaceText>{' '}
      </>
    )}
    <a className="clSignUpLink" href={'/register' + signUpNext()}>
      <InterfaceText>currently_learning.signup_link</InterfaceText>
    </a>
  </>
);

// Logged out, inside the entry point (phone sheet, desktop dropdown): the pitch, with room to breathe: a title, one
// line and the Library Assistant wall's round sign-in buttons at its sizes
const EntryPointPitch = () => (
  <div className="clEntryPitch">
    <p className="clEntryPitchTitle serif">
      <InterfaceText>currently_learning.signup_slot.title</InterfaceText>
    </p>
    <CurrentlyLearningSignIn>
      <InterfaceText>currently_learning.signup_slot.body</InterfaceText>
    </CurrentlyLearningSignIn>
  </div>
);

// Empty states (Penina, 2026-12-13): sample rows where books will go, shaped like real ones (stripe, title, "Left off
// at…") but pale and with placeholder words, so they read as "your texts go here", not as loading. Gray skeleton bars
// read as loading. Logged out: one (the one text kept without an account); logged in: three, all equally pale.
// Stripe colors avoid blue (the site has plenty) and maroon (reads as the Ask button on desktop).
// Decoration: hidden from screen readers, who get the line above.
const SAMPLE_ROWS = [
  { color: 'var(--kabbalah-purple)', title: 'currently_learning.sample_row.title_1' },
  { color: 'var(--talmud-gold)', title: 'currently_learning.sample_row.title_2' },
  { color: 'var(--midrash-green)', title: 'currently_learning.sample_row.title_3' },
];
const SampleRows = ({ count = 1 }) => (
  <ul className="clCompactList clSampleRows" aria-hidden="true">
    {SAMPLE_ROWS.slice(0, count).map(({ color, title }) => (
      <li key={color} className="clCompactRow clSampleRow">
        <span className="clSampleInner">
          <span className="clStripe" style={{ background: color }} />
          <span className="clCompactText">
            <span className="clCompactTitle serif">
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

// Logged out, in the entry point (phone sheet, desktop dropdown): one layout whether or not they've read anything yet
// (Penina, 2026-12-13): the one text kept (or, before any, a line and a sample row), the sign-up line and the buttons.
// No gray box.
const LoggedOutPanel = ({ item = null }) => {
  const every = Sefaria._('currently_learning.logged_out_panel.signup_prompt');
  return (
    <div className={'clLoggedOutEmpty' + (item ? ' clHasItem' : '')}>
      {/* The line explains the empty spot; once their text is there, it speaks for itself (Penina, 2026-12-13) */}
      {!item && (
        <p className="clEmptyLead">
          <InterfaceText>currently_learning.logged_out_panel.note</InterfaceText>
        </p>
      )}
      {item ? (
        <ul className="clCompactList">
          <CompactBookRow item={item} withContinue />
        </ul>
      ) : (
        <SampleRows />
      )}
      <div className="clEntryPitch clEntryPitchBare">
        <CurrentlyLearningSignIn>
          {/* html, not markdown: markdown wraps in a div, which can't sit in the line's <p> */}
          <InterfaceText html={{ en: every, he: every }} />
        </CurrentlyLearningSignIn>
      </div>
    </div>
  );
};
LoggedOutPanel.propTypes = { item: PropTypes.object };

// The header's list: in a dropdown on desktop and a sheet on mobile, both with the same body. Mounted when first
// opened, and reloaded (if the reader has read since) on each open, so the header doesn't load anything on every page.
// Built from the homepage section's pieces (Penina, 2026-12-13): its book rows (title, "Left off at 6:3 · Today", an
// arrow), its dashed box for what's to come; logged out, the pitch with the sign-in buttons.
// Desktop: up to 5 books (PANEL_LIMIT; may change). Phone sheet (`fill`): roomier rows, as many as fit above
// "All history" (Penina, 2026-12-13), measured after each render.
const CurrentlyLearningPanelBody = ({ openCount, fill = false }) => {
  const realBooks = useRecentBooks(fill ? RECENT_BOOKS_MAX : PANEL_LIMIT, openCount);
  const loggedIn = !!Sefaria._uid;
  const bodyRef = useRef(null);
  const [, setResizes] = useState(0); // a resize re-renders, so the rows are measured again
  useEffect(() => {
    if (!fill) return undefined;
    const onResize = () => setResizes((n) => n + 1);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [fill]);
  // Show every row, then hide those that end below the room left above the footer (always at least one)
  useLayoutEffect(() => {
    const body = bodyRef.current;
    const sheet = body?.closest('.clSheet');
    if (!fill || !sheet) return;
    const rows = [...body.querySelectorAll(':scope > .clCompactList > .clCompactRow')];
    rows.forEach((r) => (r.hidden = false));
    const footer = body.querySelector(':scope > .clPanelFooter');
    const bottom =
      sheet.getBoundingClientRect().bottom -
      parseFloat(getComputedStyle(sheet).paddingBottom) -
      (footer ? footer.getBoundingClientRect().height : 0);
    rows.forEach((r, i) => (r.hidden = i > 0 && r.getBoundingClientRect().bottom > bottom));
  });
  if (realBooks === null) return <LoadingText />;
  // MOCKUP: ?cl_books=N shows N books (0 for none), to see each state
  const books = BOOKS_CAP === -1 ? [] : BOOKS_CAP ? realBooks.slice(0, BOOKS_CAP) : realBooks;
  const shown = loggedIn ? books : books.slice(0, 1);
  return (
    <div className={'currentlyLearning clPanelBody sans-serif' + (fill ? ' clPanelFill' : '')} ref={bodyRef}>
      {loggedIn && shown.length > 0 && (
        <ul className="clCompactList">
          {shown.map((item) => (
            <CompactBookRow key={item.book} item={item} withContinue />
          ))}
        </ul>
      )}
      {/* Logged in with 1 book: the homepage's dashed box for what's to come */}
      {loggedIn && shown.length === 1 && (
        <div className="clEmptySlot clPanelBox">
          <p className="clEmptySlotText">
            <InterfaceText>currently_learning.empty_slot</InterfaceText>
          </p>
        </div>
      )}
      {/* Logged in, nothing read yet: a line and three skeleton rows, no box (a box with nothing beside it looked
          awkward, Penina 2026-12-13) */}
      {loggedIn && shown.length === 0 && (
        <div className="clLoggedInEmpty">
          <p className="clEmptyLead">
            <InterfaceText>currently_learning.empty_state</InterfaceText>
          </p>
          <SampleRows count={3} />
        </div>
      )}
      {!loggedIn && <LoggedOutPanel item={shown[0]} />}
      {loggedIn && shown.length > 0 && (
        <div className="clPanelFooter">
          <AllHistoryLink shownCount={shown.length} />
        </div>
      )}
    </div>
  );
};
CurrentlyLearningPanelBody.propTypes = { openCount: PropTypes.number.isRequired, fill: PropTypes.bool };

const headerIcon = (
  <img src="/static/icons/currently_learning_mdl.svg" className="button-icon" alt="" aria-hidden="true" />
);

// The mobile button's icon: drawn inline in currentColor so its size and color come from design-system tokens in CSS
// (--icon-large / --icon-medium, --icon-muted) instead of being baked into an image.
const mobileIcon = (
  <svg className="clMobileIcon" viewBox="0 0 18 18" fill="none" aria-hidden="true" focusable="false">
    <path
      d="M2.25 9C2.25 10.335 2.64588 11.6401 3.38758 12.7501C4.12928 13.8601 5.18349 14.7253 6.41689 15.2362C7.65029 15.7471 9.00749 15.8808 10.3169 15.6203C11.6262 15.3599 12.829 14.717 13.773 13.773C14.717 12.829 15.3599 11.6262 15.6203 10.3169C15.8808 9.00749 15.7471 7.65029 15.2362 6.41689C14.7253 5.18349 13.8601 4.12928 12.7501 3.38758C11.6401 2.64588 10.335 2.25 9 2.25C7.11296 2.2571 5.30173 2.99342 3.945 4.305L2.25 6M6 6H2.25V2.25M9 5.25V9L12 10.5"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

// Opening the history icon's list (dropdown or sheet) closes the welcome back card that points at it.
const ENTRY_OPENED_EVENT = 'currentlyLearning:entryOpened';
const announceEntryOpened = () => document.dispatchEvent(new Event(ENTRY_OPENED_EVENT));

const CurrentlyLearningHeaderDropdown = ({ inReader = false }) => {
  const [openCount, setOpenCount] = useState(0);
  const [dot, clearDot] = useHistoryDot();
  // Reading history off: the icon stays as usual and opens a note on turning it back on
  const off = !historyEnabled();
  const button = (
    <button
      type="button"
      className={'icon-only clHeaderButton' + (dot ? ' clHasDot' : '')}
      aria-label={Sefaria._('currently_learning.title')}
    >
      {headerIcon}
    </button>
  );
  const dropdown = (
    <DropdownMenu
      positioningClass="headerDropdownMenu clHeaderDropdown"
      buttonComponent={button}
      onOpen={() => {
        setOpenCount((n) => n + 1);
        announceEntryOpened();
        clearDot();
      }}
    >
      <div className="clDropdownPanel sans-serif" role="region" aria-labelledby="clDropdownTitle">
        <h2 className="clHeading" id="clDropdownTitle">
          <InterfaceText>currently_learning.title</InterfaceText>
        </h2>
        {off ? <HistoryOffMessage /> : openCount > 0 && <CurrentlyLearningPanelBody openCount={openCount} />}
      </div>
    </DropdownMenu>
  );
  // Desktop: while reading, the welcome back card hangs from this icon
  return (
    <span className="clHeaderDropdownWrap">
      {dropdown}
      {inReader && !off && <CurrentlyLearningWelcomeBack placement="desktop" />}
      {inReader && !off && <CurrentlyLearningFirstRead placement="desktop" />}
    </span>
  );
};
CurrentlyLearningHeaderDropdown.propTypes = { inReader: PropTypes.bool };

// Mobile: a sheet from the trailing edge over a dimmed page, with the list.
const CurrentlyLearningSheet = ({ onClose, off = false }) => {
  const sheetRef = useRef(null);

  useEffect(() => {
    const sheet = sheetRef.current;
    const previous = document.activeElement;
    const focusables = () => Array.from(sheet.querySelectorAll('button, a[href]')).filter((el) => !el.disabled);
    // Focus the sheet itself, not its first button, so the close button doesn't open with a focus ring
    sheet.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'Tab') {
        const els = focusables();
        const [first, last] = [els[0], els[els.length - 1]];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [onClose]);

  // Following a link navigates in-app, so close the sheet.
  const onClick = (e) => {
    if (e.target.closest('a[href]')) onClose();
  };

  return ReactDOM.createPortal(
    <div className="clSheetBox">
      <div className="clSheetScrim" onClick={onClose} />
      <div
        className="clSheet currentlyLearning sans-serif"
        role="dialog"
        dir={uiDir()}
        aria-modal="true"
        aria-labelledby="clSheetTitle"
        tabIndex={-1}
        ref={sheetRef}
        onClick={onClick}
      >
        <div className="clSheetHeader">
          <h2 className="clHeading" id="clSheetTitle">
            <InterfaceText>currently_learning.title</InterfaceText>
          </h2>
          <button
            type="button"
            className="clIconButton clSheetClose"
            aria-label={Sefaria._('common.close')}
            onClick={onClose}
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>
        {off ? <HistoryOffMessage /> : <CurrentlyLearningPanelBody openCount={1} fill />}
      </div>
    </div>,
    document.body
  );
};
CurrentlyLearningSheet.propTypes = { onClose: PropTypes.func.isRequired, off: PropTypes.bool };

// Mobile: in the site header (every page but the reader) and in the reader's bar on phones, where the site header is
// hidden while reading.
const CurrentlyLearningMobileButton = () => {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef(null);
  const [dot, clearDot] = useHistoryDot();
  const close = useCallback(() => setOpen(false), []);
  const off = !historyEnabled();
  return (
    <>
      <button
        type="button"
        ref={buttonRef}
        className={'clIconButton clHeaderButton clMobileButton' + (open ? ' open' : '') + (dot ? ' clHasDot' : '')}
        aria-label={Sefaria._('currently_learning.title')}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          if (!open) {
            announceEntryOpened();
            clearDot();
          }
          setOpen(!open);
        }}
      >
        {mobileIcon}
      </button>
      {open && <CurrentlyLearningSheet onClose={close} off={off} />}
    </>
  );
};

// Phone cards hang from the reader bar's history icon. The icon isn't always at the bar's end (a phone held sideways,
// a tablet, a widened window), so measure where it is and set the card's and caret's offsets from it, again on resize.
// Desktop cards sit inside the header icon's own wrapper, so they follow it without this.
const useLayoutEffectOnClient = typeof window !== 'undefined' ? useLayoutEffect : useEffect;
const CARET_HALF = 9; // half the caret's 18px
const useIconAnchor = (active) => {
  const ref = useRef(null);
  useLayoutEffectOnClient(() => {
    const card = ref.current;
    if (!active || !card) return undefined;
    const measure = () => {
      const bar = card.offsetParent;
      const icon = card.parentElement && card.parentElement.querySelector('.clMobileButton');
      if (!bar || !icon) return;
      const iconRect = icon.getBoundingClientRect();
      const center = iconRect.left + iconRect.width / 2;
      // The card's offset is in the bar's direction, the caret's in the card's own (they differ when the text's
      // direction isn't the interface's)
      const barRect = bar.getBoundingClientRect();
      const fromBarEnd = getComputedStyle(bar).direction === 'rtl' ? center - barRect.left : barRect.right - center;
      card.style.setProperty('--cl-icon-end', `${Math.round(fromBarEnd)}px`);
      const cardRect = card.getBoundingClientRect();
      const fromCardEnd = getComputedStyle(card).direction === 'rtl' ? center - cardRect.left : cardRect.right - center;
      card.style.setProperty('--cl-caret-end', `${Math.round(fromCardEnd - CARET_HALF)}px`);
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  });
  return ref;
};

// Welcome back interceptor: a card hanging from the history icon (Penina, 2026-12-13, over a strip under the reader's
// bar). Its real trigger (design-notes/currently-learning-welcome-back-rules.md) isn't built yet, so for now it shows
// only with ?cl_welcome in the URL (any value).
// Styled after the Library Assistant's personalization toast (ai-chatbot, design/la-chat-personalization).
// Read once, when the bundle loads: the reader rewrites the URL right after, dropping the parameter.
const SHOW_WELCOME_BACK = (() => {
  if (typeof window === 'undefined') return false;
  return new URLSearchParams(window.location.search).has('cl_welcome');
})();

const closeIcon = (
  <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
    <path d="M3 3L15 15M15 3L3 15" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
  </svg>
);

// The places as they were before this visit saved the new one: logged out, the history cookie as the page loaded;
// logged in, the recent books the server rendered the page with.
const PLACES_BEFORE_VISIT = (() => {
  if (!SHOW_WELCOME_BACK || typeof document === 'undefined') return null;
  try {
    const raw = document.cookie.split('; ').find((c) => c.startsWith('user_history='));
    return raw ? JSON.parse(decodeURIComponent(raw.slice('user_history='.length))) : null;
  } catch (e) {
    return null;
  }
})();

// Logged out, value first: "Take me there" takes them to their place, and the card then turns into the sign-up pitch.
// Kept outside the component so it survives the card remounting as the reader navigates (in-app, no reload).
// Mockup: compare logged-out versions. ?cl_lo=link (one card, "Sign up" link line), ?cl_lo=circles (one card, pitch and
// sign-in circles under the button). Default: two steps — the welcome card with the "Sign up" link line, then after
// "Take me there" the sign-up step with the circles.
const LOGGED_OUT_STYLE =
  typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('cl_lo') || 'twostep' : 'twostep';

const welcomeBackFlow = { step: 'welcome', done: false, signUpAt: 0 };
// After "Take me there", the card steps aside so they see they've arrived, then the sign-up step fades in.
const SIGN_UP_STEP_DELAY_MS = 1500;

// A function, not a module-level element: Sefaria._() needs Sefaria.interfaceLang, which the server sets only after
// this file loads (calling it at load crashed Node SSR).
const signInButtons = () => (
  <span className="clSignInOptions">
    {SIGN_IN_OPTIONS.map(({ key, path, process, label, icon }) => (
      <a key={key} className="clSignInOption" href={path + signUpNext(process)} aria-label={Sefaria._(label)}>
        <span className="clSignInCircle" aria-hidden="true">
          {icon ? <img src={icon} alt="" /> : emailIcon}
        </span>
      </a>
    ))}
  </span>
);

const CurrentlyLearningWelcomeBack = ({ book, placement = 'mobile' }) => {
  const anchorRef = useIconAnchor(placement === 'mobile');
  const [dismissed, setDismissed] = useState(welcomeBackFlow.done);
  const [step, setStep] = useState(welcomeBackFlow.step);
  const [booksBeforeVisit] = useState(() =>
    Sefaria._uid ? Sefaria.cachedRecentBooks(PANEL_LIMIT) : PLACES_BEFORE_VISIT
  );
  const loadedBooks = useRecentBooks(PANEL_LIMIT);
  const dismiss = useCallback(() => {
    welcomeBackFlow.done = true;
    setDismissed(true);
  }, []);
  // Demo panel: shown when armed, from the first step, even after ✕
  const [demoShown, setDemoShown] = useState(false);
  useDemoArm('welcome', () => {
    Object.assign(welcomeBackFlow, { step: 'welcome', done: false, signUpAt: 0 });
    setStep('welcome');
    setDismissed(false);
    setDemoShown(true);
  });
  useEffect(() => {
    // Tapping the icon it points at opens the list and closes this card (counts as interacting with it)
    document.addEventListener(ENTRY_OPENED_EVENT, dismiss);
    return () => document.removeEventListener(ENTRY_OPENED_EVENT, dismiss);
  }, [dismiss]);
  useEffect(() => {
    if (step !== 'pause') return undefined;
    const wait = Math.max(0, welcomeBackFlow.signUpAt - Date.now());
    const timer = setTimeout(() => {
      welcomeBackFlow.step = 'signup';
      setStep('signup');
    }, wait);
    return () => clearTimeout(timer);
  }, [step]);
  const books = booksBeforeVisit && booksBeforeVisit.length ? booksBeforeVisit : loadedBooks;
  // Never with reading history off (the phone reader mounts this without checking; desktop checks too)
  if (!historyEnabled() || !(SHOW_WELCOME_BACK || demoShown) || dismissed || !books || step === 'pause') return null;
  const found = books.find((b) => b.book === book) || books[0];
  if (!found) return null;
  // Mockup: always show a fixed place, so screenshots show a return to a different chapter
  const item = { ...found, book: 'Genesis', ref: 'Genesis 6:3', he_ref: 'בראשית ו׳:ג׳' };
  // Demo panel: "Welcome back card as: Logged out" shows the logged-out card while logged in
  const loggedIn = !!Sefaria._uid && !readDemo().welcomeLoggedOut;
  const takeMeThere = () => {
    if (loggedIn || LOGGED_OUT_STYLE !== 'twostep') {
      dismiss();
    } else {
      welcomeBackFlow.step = 'pause';
      welcomeBackFlow.signUpAt = Date.now() + SIGN_UP_STEP_DELAY_MS;
      setStep('pause');
    }
  };
  const close = (
    <button type="button" className="clWelcomeClose" aria-label={Sefaria._('common.close')} onClick={dismiss}>
      {closeIcon}
    </button>
  );

  // Step 2 (logged out, after "Take me there"): they're at their place; now the pitch
  if (step === 'signup') {
    return (
      <div
        ref={anchorRef}
        className={`clWelcome clWelcome-b clWelcome-${placement} clWelcomeSignUpStep sans-serif`}
        role="status"
        dir={uiDir()}
      >
        <span className="clWelcomeCaret" aria-hidden="true" />
        <div className="clWelcomeHead">
          <p className="clWelcomeTitle">
            <InterfaceText>currently_learning.welcome.signup_step_place</InterfaceText> <PlaceInBook item={item} />
          </p>
          {close}
        </div>
        <p className="clWelcomeBody">
          <InterfaceText>currently_learning.welcome.signup_step_title</InterfaceText>
        </p>
        <div className="clWelcomeSignIn">{signInButtons()}</div>
      </div>
    );
  }

  // Step 1: where they were, and the way back
  return (
    <div
      ref={anchorRef}
      className={`clWelcome clWelcome-b clWelcome-${placement} sans-serif`}
      role="status"
      dir={uiDir()}
    >
      <span className="clWelcomeCaret" aria-hidden="true" />
      <div className="clWelcomeHead">
        <p className="clWelcomeTitle">
          <InterfaceText>currently_learning.welcome.title</InterfaceText>
        </p>
        {close}
      </div>
      <p className="clWelcomeBody">
        <InterfaceText>currently_learning.welcome.book_lead</InterfaceText>{' '}
        <span className="clWelcomeRef">
          <RefLabel item={item} />
        </span>
        .
      </p>
      <a className="clWelcomeButton" href={placeUrl(item)} onClick={takeMeThere}>
        <InterfaceText>currently_learning.welcome.go_button</InterfaceText>
      </a>
      {!loggedIn && (LOGGED_OUT_STYLE === 'link' || LOGGED_OUT_STYLE === 'twostep') && (
        <p className="clWelcomeSub">
          <a href={'/register' + signUpNext()}>
            <InterfaceText>currently_learning.welcome.signup_link</InterfaceText>
          </a>{' '}
          <InterfaceText>currently_learning.welcome.signup_after_link</InterfaceText>
        </p>
      )}
      {!loggedIn && LOGGED_OUT_STYLE === 'circles' && (
        <p className="clWelcomeSub">
          <span className="clWelcomeSignIn">
            <span className="clWelcomeSignInText">
              <InterfaceText>currently_learning.welcome.signup_short</InterfaceText>
            </span>
            {signInButtons()}
          </span>
        </p>
      )}
      {loggedIn && (
        <p className="clWelcomeSub">
          <InterfaceText>currently_learning.welcome.icon_hint_before</InterfaceText>{' '}
          <svg
            className="clWelcomeInlineIcon"
            viewBox="0 0 18 18"
            fill="none"
            role="img"
            aria-label={Sefaria._('currently_learning.title')}
          >
            {mobileIcon.props.children}
          </svg>{' '}
          <InterfaceText>currently_learning.welcome.icon_hint_after</InterfaceText>
        </p>
      )}
    </div>
  );
};
CurrentlyLearningWelcomeBack.propTypes = {
  book: PropTypes.string,
  placement: PropTypes.oneOf(['mobile', 'desktop']),
};

// First real read (mockup): the first time ever that a place is saved (30+ seconds in a book), a short note from the
// history icon, whose navy circle shows meanwhile. It closes on its own after a few seconds (paused while hovered or
// focused), with ✕, or when the icon is tapped.
const FIRST_READ_SECONDS = 8;
const CurrentlyLearningFirstRead = ({ placement = 'mobile' }) => {
  const anchorRef = useIconAnchor(placement === 'mobile');
  const [visible, setVisible] = useState(FIRST_READ_MOCKUP);
  const [paused, setPaused] = useState(false);
  const [fading, setFading] = useState(false); // the timed close fades out; ✕ and the icon close at once
  // No dot afterwards: the toast is the one-time signal (shown once ever, in the real build)
  const close = useCallback(() => setVisible(false), []);
  useDemoArm('firstread', () => {
    setPaused(false);
    setFading(false);
    setVisible(true);
  });
  useEffect(() => {
    if (!visible || paused) return undefined;
    const timer = setTimeout(() => setFading(true), FIRST_READ_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [visible, paused, close]);
  useEffect(() => {
    // Opening the list it points at closes it too
    if (!visible) return undefined;
    const onOpen = () => setVisible(false);
    document.addEventListener(ENTRY_OPENED_EVENT, onOpen);
    return () => document.removeEventListener(ENTRY_OPENED_EVENT, onOpen);
  }, [visible]);
  if (!visible || !historyEnabled()) return null; // never with reading history off
  return (
    <div
      ref={anchorRef}
      className={`clWelcome clWelcome-b clWelcome-${placement} clToast sans-serif` + (fading ? ' clFading' : '')}
      onAnimationEnd={(e) => fading && e.animationName === 'cl-fade-out' && close()}
      role="status"
      dir={uiDir()}
      onMouseEnter={() => {
        setPaused(true);
        setFading(false); // hovering during the fade brings it back
      }}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <span className="clWelcomeCaret" aria-hidden="true" />
      <div className="clToastBody">
        <p className="clToastText">
          <InterfaceText>currently_learning.first_read.title</InterfaceText>
        </p>
        <p className="clToastSub">
          <InterfaceText>currently_learning.first_read.body</InterfaceText>
        </p>
      </div>
      <button type="button" className="clWelcomeClose" aria-label={Sefaria._('common.close')} onClick={close}>
        {closeIcon}
      </button>
    </div>
  );
};
CurrentlyLearningFirstRead.propTypes = { placement: PropTypes.oneOf(['mobile', 'desktop']) };

const groupPlacesByBook = (places) => {
  // `places` are newest first; so are the books (by their latest place) and each book's places.
  const byBook = new Map();
  for (const place of places) {
    if (!byBook.has(place.book)) byBook.set(place.book, []);
    byBook.get(place.book).push(place);
  }
  return Array.from(byBook.values());
};

// History page "Texts" view: the texts read, newest first, each at its last place; 10 at a time.
const HISTORY_PAGE_SIZE = 10; // texts shown at first and added by each "Show more", phone and desktop (Penina, 2026-12-13)

const CurrentlyLearningHistory = () => {
  const [places, setPlaces] = useState(null);
  const [older, setOlder] = useState(null);
  const [loading, setLoading] = useState(false);
  const [visible, setVisible] = useState(HISTORY_PAGE_SIZE);

  const loadPlaces = (before) => {
    setLoading(true);
    Sefaria.loadDailyPlaces(before).then(
      (data) => {
        // MOCKUP: ?cl_books=0 stands for no history here too
        const none = BOOKS_CAP === -1;
        setPlaces((current) => (current || []).concat(none ? [] : data.places || []));
        setOlder(none ? null : (data.older ?? null));
        setLoading(false);
      },
      () => {
        setPlaces((current) => current || []);
        setOlder(null);
        setLoading(false);
      }
    );
  };

  useEffect(() => loadPlaces(Sefaria.util.epoch_time() + 1), []);

  const books = places ? groupPlacesByBook(places) : [];
  // The server sends 30 days at a time: keep loading earlier days until there are enough texts to show
  useEffect(() => {
    if (places !== null && !loading && older !== null && books.length < visible) loadPlaces(older + 1);
  }, [places, loading, older, visible]);

  if (places === null) return <LoadingText />;
  if (!places.length) {
    return (
      <p className="clMessage">
        <InterfaceText>currently_learning.empty_state</InterfaceText>
      </p>
    );
  }
  const hasMore = books.length > visible || older !== null;
  return (
    <div className="currentlyLearning clHistory sans-serif">
      {/* The same rows as the header list: the whole row is the link, with an arrow, no "Continue learning" button
          (Penina, 2026-12-13) */}
      <ul className="clCompactList">
        {books.slice(0, visible).map((days) => (
          <CompactBookRow key={days[0].book} item={days[0]} withContinue />
        ))}
      </ul>
      {hasMore && (
        <div className="clLoadMore">
          {/* Primary, darker on hover (Penina, 2026-12-13; was secondary) */}
          <Button
            onClick={() => setVisible((v) => v + HISTORY_PAGE_SIZE)}
            disabled={loading && books.length <= visible}
            className="clContinue"
          >
            <InterfaceText>currently_learning.show_more</InterfaceText>
          </Button>
        </div>
      )}
    </div>
  );
};

export {
  CurrentlyLearning,
  CurrentlyLearningHistory,
  CurrentlyLearningHeaderDropdown,
  CurrentlyLearningMobileButton,
  CurrentlyLearningWelcomeBack,
  CurrentlyLearningFirstRead,
  HistoryOffMessage,
  groupPlacesByBook,
};

// DEMO ONLY: the Demo button on Cauldrons and localhost (CurrentlyLearningDemo.jsx)
if (typeof window !== 'undefined') mountDemoPanel();
