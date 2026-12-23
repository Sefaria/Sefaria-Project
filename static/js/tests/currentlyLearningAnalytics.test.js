/**
 * Currently Learning's GA4 events, from the components that send them.
 */
import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    RECENT_BOOKS_MAX: 20,
    LIBRARY_MODULE: 'library',
    activeModule: 'library',
    interfaceLang: 'english',
    palette: { categoryColor: () => 'gray' },
    userHistory: { loaded: true, items: [{ is_sheet: true }] },
    saved: {},
    util: {
      focusFirstElement: () => {},
      localeDate: () => '',
      currentPath: () => '/',
      getUrlVersionsParams: () => ({}),
      epoch_time: () => 1e9,
      localDate: () => 'today',
    },
    _: (key) => key,
    _v: ({ en }) => en,
    humanRef: (ref) => ref,
    normRef: (ref) => ref,
    parseRef: (ref) => ({ index: ref?.split(' ')[0] }),
    index: (title) => ({ title, heTitle: title, categories: ['Tanakh'], primary_category: 'Tanakh' }),
    getCachedRecentBooks: () => null,
    getRecentBooks: jest.fn(),
    onRecentBooksChange: () => () => {},
    getCurrentlyLearningPrompts: () => ({}),
    updateCurrentlyLearningPrompts: () => {},
    isWelcomeBackAllowed: () => true,
    isNearPlace: () => Promise.resolve(false),
    getLastSavedPlace: jest.fn(),
    onFirstPlaceSaved: jest.fn(),
  },
}));
jest.mock('../sefaria/util', () => ({
  __esModule: true,
  default: { handleKeyboardClick: () => {}, focusFirstElement: () => {}, trapFocusWithTab: () => {} },
}));
jest.mock('../Misc', () => ({
  InterfaceText: ({ children }) => children || null,
  InterfaceHtml: () => null,
  LoadingMessage: () => null,
}));
jest.mock('../Hooks', () => ({
  useIsPhone: () => false,
  useMounted: () => true,
  useScrollToLoad: () => ({ isAtEnd: true }),
}));
jest.mock('../NavSidebar', () => ({ NavSidebar: () => null }));
jest.mock('../NoteListing', () => ({ NotesList: () => null }));
jest.mock('../Story', () => ({ SheetBlock: () => null, TextPassage: () => null }));
jest.mock('../auth/SignupOptions', () => ({
  __esModule: true,
  default: ({ source }) => {
    const { createElement } = require('react');
    return createElement(
      'div',
      { className: 'sefaria-signup-options', 'data-source': source },
      createElement('button', { 'data-provider': 'google' }),
      createElement('button', { 'data-provider': 'apple', disabled: true })
    );
  },
}));

import Sefaria from '../sefaria/sefaria';
import CurrentlyLearning from '../currentlyLearning/HomeSection';
import CurrentlyLearningHistory, { HistoryPageOff } from '../currentlyLearning/HistoryPage';
import { CurrentlyLearningHeaderDropdown, CurrentlyLearningMobileButton } from '../currentlyLearning/HistoryList';
import CurrentlyLearningPrompts from '../currentlyLearning/Prompts';
import UserHistoryPanel from '../UserHistoryPanel';

const BOOK = { item_type: 'book', content_type: 'Tanakh' };
const TAKE_ME_THERE = { ...BOOK, element_type: 'button', element_value: 'take_me_there', item_id: 'Genesis' };
const getBooks = (count, total = count) => ({
  items: Array.from({ length: count }, (_, i) => ({ book: `Book${i + 1}`, ref: `Book${i + 1} 1:1`, time_stamp: 1 })),
  total,
});

let container;
let observers;
let onPageChange; // what a MutationObserver was given
let visibility;
let sectionRects; // what the observer says: the section's height, and how much of it is visible
let loading; // the latest load's { resolve, reject }

// [name, fields], without the view ids and the fields every event has
const getEvents = () =>
  gtag.mock.calls.map(([, name, params]) => {
    const { transport_type, message_view_id, section_view_id, attributes, ...fields } = params;
    return [name, { ...fields, ...(attributes && { attributes: JSON.parse(attributes) }) }];
  });
const getSummary = () =>
  getEvents().map(([name, fields]) => [name, fields.item_id || fields.exit || fields.attributes]);
const getViewIds = () => gtag.mock.calls.map(([, , params]) => params.message_view_id || params.section_view_id);
const flush = () => act(async () => {});
const wait = async (ms) => {
  act(() => void jest.advanceTimersByTime(ms));
  await flush();
};
const render = async (element) => {
  act(() => void ReactDOM.render(element, container));
  await flush();
};
const load = async (books) => {
  if (books) loading.resolve(books);
  else loading.reject(new Error('failed'));
  await flush();
};
const click = (selector, type = 'click', options = {}) =>
  act(async () => {
    document.querySelector(selector).dispatchEvent(new MouseEvent(type, { bubbles: true, ...options }));
  });
const showSection = (height, visible) => {
  sectionRects = [{ boundingClientRect: { height }, intersectionRect: { height: visible } }];
  act(() => observers.forEach((callback) => callback(sectionRects)));
};
const setVisibility = (value) => {
  visibility = value;
  act(() => void document.dispatchEvent(new Event('visibilitychange')));
};
const leavePage = () => act(() => void window.dispatchEvent(new Event('pagehide')));

beforeEach(() => {
  jest.useFakeTimers();
  global.gtag = jest.fn();
  observers = new Set();
  sectionRects = [{ boundingClientRect: { height: 100 }, intersectionRect: { height: 100 } }];
  global.IntersectionObserver = class {
    constructor(callback) {
      this.callback = callback;
    }
    observe() {
      observers.add(this.callback);
      this.callback(sectionRects);
    }
    disconnect() {
      observers.delete(this.callback);
    }
  };
  global.MutationObserver = class {
    constructor(callback) {
      onPageChange = callback;
    }
    observe() {}
    disconnect() {}
  };
  visibility = 'visible';
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
  window.innerHeight = 800;
  Element.prototype.getClientRects = () => [{}];
  Sefaria._uid = 1;
  Sefaria.is_history_enabled = true;
  Sefaria.getRecentBooks.mockImplementation(
    () =>
      new Promise((resolve, reject) => {
        loading = { resolve, reject };
      })
  );
  container = document.body.appendChild(document.createElement('div'));
  container.addEventListener('click', (e) => e.preventDefault()); // jsdom can't follow links
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  delete Element.prototype.getClientRects;
  jest.useRealTimers();
});

describe('homepage section', () => {
  const VIEWED = { page_type: 'home', section_name: 'currently_learning', section_position: 1 };
  const showHome = async (books) => {
    await render(<CurrentlyLearning />);
    await load(books);
  };

  test('is viewed after a second, and its clicks carry the same id', async () => {
    await showHome(getBooks(3, 12));
    await wait(999);
    expect(getEvents()).toEqual([]);
    await wait(1);
    await click('[data-book="Book2"] a');
    await click('.clAllHistory');
    const section = { page_type: 'home', section_name: 'currently_learning' };
    expect(getEvents()).toEqual([
      ['section_viewed', { ...VIEWED, attributes: { state: 'has_books', books_shown: 3, books_total: 12 } }],
      ['section_clicked', { ...section, ...BOOK, element_type: 'card', item_id: 'Book2', attributes: { position: 2 } }],
      [
        'section_clicked',
        { ...section, element_type: 'link', element_value: 'all_history', item_type: 'page', item_id: 'history' },
      ],
    ]);
    expect(new Set(getViewIds()).size).toBe(1);
  });

  test('a card hidden on narrow screens is not counted', async () => {
    Element.prototype.getClientRects = function () {
      return this.closest('[data-book="Book3"]') ? [] : [{}];
    };
    await showHome(getBooks(3));
    await wait(1000);
    expect(getEvents()[0][1].attributes).toEqual({ state: 'has_books', books_shown: 2, books_total: 3 });
  });

  test('a click in the first second counts as a view', async () => {
    await showHome(getBooks(1));
    await click('.clContinue');
    await wait(1000);
    expect(getSummary().map(([name]) => name)).toEqual(['section_viewed', 'section_clicked']);
  });

  test('is not viewed when it is empty, scrolled past, less than half visible or in a background tab', async () => {
    await render(<CurrentlyLearning />);
    await wait(2000);
    await load(getBooks(2));
    await wait(500);
    showSection(200, 99);
    await wait(2000);
    showSection(4000, 399); // taller than the screen: half the screen
    await wait(2000);
    setVisibility('hidden');
    showSection(4000, 400);
    await wait(2000);
    expect(getEvents()).toEqual([]);
    setVisibility('visible');
    await wait(1000);
    showSection(4000, 0);
    showSection(4000, 400);
    await wait(2000);
    expect(getSummary()).toHaveLength(1);
  });

  test('cmd-clicks and middle clicks are reported, right clicks are not', async () => {
    const stop = (e) => e.stopImmediatePropagation(); // as ReaderApp does
    document.addEventListener('click', stop, true);
    await showHome(getBooks(1));
    await click('.clContinue', 'click', { metaKey: true });
    await click('.clContinue', 'auxclick', { button: 1 });
    await click('.clContinue', 'auxclick', { button: 2 });
    document.removeEventListener('click', stop, true);
    expect(getEvents().filter(([name]) => name === 'section_clicked')).toHaveLength(2);
  });

  test('logged out, the sign-up link carries its source', async () => {
    Sefaria._uid = null;
    await showHome(getBooks(3));
    await click('.clSignUpLink');
    expect(document.querySelector('.clSignUpLink').dataset.signupSource).toBe('currently_learning_home');
    expect(getEvents()).toMatchObject([
      ['section_viewed', { attributes: { books_shown: 1, books_total: 3 } }],
      ['section_clicked', { element_type: 'link', element_value: 'sign_up_or_log_in', item_id: 'register' }],
    ]);
  });
});

describe('history page', () => {
  test('a slow failure is viewed only once it has failed, and trying again is not a second view', async () => {
    await render(<CurrentlyLearningHistory />);
    await wait(5000);
    expect(getEvents()).toEqual([]);
    await load(null);
    await wait(1000);
    await click('.clTryAgain');
    await load(getBooks(2));
    await wait(1000);
    expect(document.querySelectorAll('.clRow')).toHaveLength(2);
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'load_failed' }],
      ['section_clicked', 'try_again'],
    ]);
  });

  test('"Show more" is reported', async () => {
    await render(<CurrentlyLearningHistory />);
    await load(getBooks(10, 13));
    await wait(1000);
    await click('.clShowMore');
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'has_books', books_shown: 10, books_total: 13 }],
      ['section_clicked', 'show_more'],
    ]);
  });

  test('with nothing read, and with history off', async () => {
    await render(<CurrentlyLearningHistory />);
    await load(getBooks(0));
    await wait(1000);
    await render(<HistoryPageOff />);
    await wait(1000);
    await click('.clHistoryOff a');
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'empty' }],
      ['section_viewed', { state: 'history_off' }],
      ['section_clicked', 'account_settings'],
    ]);
  });

  test('a click on a tab belongs to the list it leaves, and each list is a new view', async () => {
    const noop = () => {};
    await render(<UserHistoryPanel menuOpen="history" toggleLanguage={noop} openDisplaySettings={noop} />);
    await load(getBooks(1));
    await wait(1000);
    await click('.clHistoryTab:first-child'); // already there
    await click('.clHistoryTab:last-child');
    await wait(1000);
    await click('.clHistoryTab:first-child');
    expect(getEvents().map(([name, f]) => [name, f.section_name, f.element_type, f.element_value, f.item_id])).toEqual([
      ['section_viewed', 'history_texts', undefined, undefined, undefined],
      ['section_clicked', 'history_texts', 'tab', 'all_activity', 'activity_view'],
      ['section_viewed', 'history_activity', undefined, undefined, undefined],
      ['section_clicked', 'history_activity', 'tab', 'texts', 'texts_view'],
    ]);
    const ids = getViewIds();
    expect([ids[0] === ids[1], ids[1] === ids[2], ids[2] === ids[3]]).toEqual([true, false, true]);
  });
});

describe('history menu', () => {
  const OPENED = {
    nav_location: 'header',
    element_type: 'icon',
    element_value: 'history',
    item_type: 'menu',
    item_id: 'history_menu',
  };
  const openMenu = async () => {
    await render(<CurrentlyLearningHeaderDropdown />);
    await click('.clHeaderButton');
  };

  test('its opening waits for what it shows, and its clicks follow', async () => {
    await openMenu();
    expect(getEvents()).toEqual([]);
    await load(getBooks(5, 21));
    await click('[data-book="Book3"] a');
    const attributes = { state: 'has_books', books_shown: 5, books_total: 21 };
    expect(getEvents()).toEqual([
      ['nav_clicked', { ...OPENED, attributes }],
      [
        'nav_clicked',
        { nav_location: 'history_menu', ...BOOK, element_type: 'card', item_id: 'Book3', attributes: { position: 3 } },
      ],
    ]);
  });

  test('a click or a closing before that sends the opening first, once per opening', async () => {
    await openMenu();
    await click('.clAllHistory'); // closes it too
    await click('.clHeaderButton');
    await click('.clHeaderButton');
    expect(getSummary()).toEqual([
      ['nav_clicked', 'history_menu'],
      ['nav_clicked', 'history'],
      ['nav_clicked', 'history_menu'],
    ]);
    expect(getEvents()[0][1]).toEqual(OPENED);
  });

  test('when loading fails, and with history off', async () => {
    await openMenu();
    await load(null);
    await click('.clTryAgain');
    await click('.clHeaderButton');
    Sefaria.is_history_enabled = false;
    await click('.clHeaderButton');
    expect(getEvents()).toMatchObject([
      ['nav_clicked', { attributes: { state: 'load_failed' } }],
      ['nav_clicked', { nav_location: 'history_menu', item_id: 'try_again' }],
      ['nav_clicked', { attributes: { state: 'history_off' } }],
    ]);
  });

  test('logged out, sign-in buttons are reported unless disabled', async () => {
    Sefaria._uid = null;
    await openMenu();
    await load(getBooks(4));
    await click('[data-provider="apple"]');
    await click('[data-provider="google"]');
    expect(document.querySelector('[data-source]').dataset.source).toBe('currently_learning_history_menu');
    expect(getEvents()).toEqual([
      ['nav_clicked', { ...OPENED, attributes: { state: 'has_books', books_shown: 1, books_total: 4 } }],
      [
        'nav_clicked',
        {
          nav_location: 'history_menu',
          element_type: 'button',
          element_value: 'continue_with_google',
          item_type: 'sign_in_method',
          item_id: 'google',
        },
      ],
    ]);
  });

  test('the phone drawer counts only the rows that fit', async () => {
    const getRect = Element.prototype.getBoundingClientRect;
    Element.prototype.getBoundingClientRect = function () {
      const row = this.closest('.clRow');
      return { bottom: row ? 100 * (Array.from(row.parentNode.children).indexOf(row) + 1) : 400 };
    };
    await render(<CurrentlyLearningMobileButton />);
    await click('.clHeaderButton');
    await load(getBooks(9));
    Element.prototype.getBoundingClientRect = getRect;
    await click('.clDrawer [data-book="Book4"] a');
    expect(getEvents()).toMatchObject([
      ['nav_clicked', { attributes: { state: 'has_books', books_shown: 4, books_total: 9 } }],
      ['nav_clicked', { nav_location: 'history_menu', item_id: 'Book4' }],
    ]);
  });
});

describe('prompts', () => {
  const page = (
    <>
      <CurrentlyLearningHeaderDropdown />
      <CurrentlyLearningPrompts panel={{ mode: 'Text', refs: ['Genesis 1:1'] }} openURL={() => {}} />
    </>
  );
  const showWelcome = async () => {
    Sefaria.getLastSavedPlace.mockResolvedValue({ book: 'Genesis', ref: 'Genesis 6:3', time_stamp: 1 });
    await render(page);
    await wait(3000);
  };
  const showFirstRead = async () => {
    Sefaria.getLastSavedPlace.mockResolvedValue(undefined);
    Sefaria.onFirstPlaceSaved.mockImplementation((listener) => void listener());
    await render(page);
    await wait(30 * 1000);
  };
  const getExit = () => getEvents().pop()[1].exit;

  test('"Take me there", then the sign-up step', async () => {
    Sefaria._uid = null;
    await showWelcome();
    await click('.clGo');
    await wait(1500);
    expect(document.querySelector('[data-source]').dataset.source).toBe(
      'currently_learning_welcome_back_followup_signup'
    );
    await click('[data-provider="google"]');
    await click('.clInterceptorClose');
    const message = { project: 'currently_learning', message_name: 'welcome_back' };
    const step = { project: 'currently_learning', message_name: 'welcome_back_followup_signup' };
    const google = { element_type: 'button', element_value: 'continue_with_google' };
    expect(getEvents()).toEqual([
      ['message_presented', { ...message, message_type: 'popup' }],
      ['message_clicked', { ...message, ...TAKE_ME_THERE }],
      ['message_dismissed', { ...message, exit: 'take_me_there' }],
      ['message_presented', { ...step, message_type: 'popup' }],
      ['message_clicked', { ...step, ...google, item_type: 'sign_in_method', item_id: 'google' }],
      ['message_dismissed', { ...step, exit: 'close_button' }],
    ]);
    const ids = getViewIds();
    expect([new Set(ids.slice(0, 3)).size, new Set(ids.slice(3)).size, new Set(ids).size]).toEqual([1, 1, 2]);
  });

  test('the sign-up link', async () => {
    Sefaria._uid = null;
    await showWelcome();
    expect(document.querySelector('.clSignUpLink').dataset.signupSource).toBe('currently_learning_welcome_back');
    await click('.clSignUpLink');
    expect(getSummary()).toEqual([
      ['message_presented', undefined],
      ['message_clicked', 'register'],
      ['message_dismissed', 'sign_up'],
    ]);
  });

  test('the first-read note closes by itself', async () => {
    await showFirstRead();
    await wait(8000);
    const fadedOut = new Event('animationend', { bubbles: true });
    fadedOut.animationName = 'cl-fade-out';
    await act(async () => void document.querySelector('.clInterceptor').dispatchEvent(fadedOut));
    expect(getEvents()).toEqual([
      ['message_presented', { project: 'currently_learning', message_name: 'first_read', message_type: 'toast' }],
      ['message_dismissed', { project: 'currently_learning', message_name: 'first_read', exit: 'timed_out' }],
    ]);
  });

  test('closed by the menu, a site popup, going elsewhere or leaving the page', async () => {
    await showWelcome();
    await click('.clHeaderButton');
    expect(getEvents().find(([name]) => name === 'message_dismissed')[1].exit).toBe('menu_opened');
    ReactDOM.unmountComponentAtNode(container);

    await showWelcome();
    const popup = document.body.appendChild(document.createElement('div'));
    popup.id = 'bannerMessage';
    act(() => onPageChange());
    popup.remove();
    expect(getExit()).toBe('site_popup_shown');
    ReactDOM.unmountComponentAtNode(container);

    await showWelcome();
    ReactDOM.unmountComponentAtNode(container);
    expect(getExit()).toBe('navigated');

    await showWelcome();
    leavePage();
    expect(getExit()).toBe('page_closed');
    const { length } = getEvents();
    ReactDOM.unmountComponentAtNode(container);
    expect(getEvents()).toHaveLength(length);
  });

  test('in a background tab, presented once the tab is looked at', async () => {
    visibility = 'hidden';
    await showWelcome();
    expect(getEvents()).toEqual([]);
    ['visible', 'hidden', 'visible'].forEach(setVisibility);
    expect(getSummary()).toHaveLength(1);
  });

  test('back with the Back button, it is presented again, and how it ended before is forgotten', async () => {
    Sefaria._uid = null;
    await showWelcome();
    await click('.clGo');
    await wait(1500);
    gtag.mockClear();
    await click('[data-provider="google"]');
    leavePage();
    const back = new Event('pageshow');
    back.persisted = true;
    act(() => void window.dispatchEvent(back));
    leavePage();
    expect(getSummary()).toEqual([
      ['message_clicked', 'google'],
      ['message_dismissed', 'continue_with_google'],
      ['message_presented', undefined],
      ['message_dismissed', 'page_closed'],
    ]);
  });
});

test('a broken gtag never breaks the page', async () => {
  global.gtag = () => {
    throw new Error('blocked');
  };
  await render(<CurrentlyLearning />);
  await load(getBooks(1));
  await click('.clContinue');
  expect(document.querySelector('.clCard')).not.toBeNull();
});
