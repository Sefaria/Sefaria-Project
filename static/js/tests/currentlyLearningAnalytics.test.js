/**
 * Currently Learning's GA4 events: its data-anl-* tags, read by the site's real tracker.
 */
import fs from 'fs';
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
    userHistory: { loaded: true, items: [{ book: 'Genesis', is_sheet: true }] },
    saved: {},
    following: [],
    util: {
      focusFirstElement: () => {},
      localeDate: () => '',
      naturalTime: () => '',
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
const getBooks = (count, total = count) => ({
  items: Array.from({ length: count }, (_, i) => ({ book: `Book${i + 1}`, ref: `Book${i + 1} 1:1`, time_stamp: 1 })),
  total,
});

let container;
let loading; // the latest load's { resolve, reject }
let pageObservers;
let viewObserver;

// What the browser would tell the tracker: nodes were added, and they are on the screen
const observePage = () => {
  pageObservers.forEach((observer) => observer.check());
  viewObserver.check();
};
// [name, fields]
const getEvents = () => {
  observePage();
  return gtag.mock.calls.map(([, name, { attributes, ...fields }]) => [
    name,
    { ...fields, ...(attributes && { attributes: JSON.parse(attributes) }) },
  ]);
};
const getSummary = () =>
  getEvents().map(([name, fields]) => [
    name,
    fields.item_id || fields.exit || fields.message_name || fields.attributes,
  ]);
const wait = (ms) =>
  act(async () => {
    jest.advanceTimersByTime(ms);
  });
const render = (element) => act(async () => void ReactDOM.render(element, container));
const load = (books) =>
  act(async () => {
    if (books) loading.resolve(books);
    else loading.reject(new Error('failed'));
  });
const click = async (selector) => {
  observePage();
  await act(async () => document.querySelector(selector).click());
};

beforeAll(() => {
  pageObservers = [];
  global.MutationObserver = class {
    constructor(callback) {
      this.callback = callback;
      this.seen = new Set();
      pageObservers.push(this);
    }
    observe(root) {
      this.root = root;
    }
    disconnect() {
      pageObservers = pageObservers.filter((observer) => observer !== this);
    }
    check() {
      const addedNodes = [...this.root.querySelectorAll('*')].filter((node) => !this.seen.has(node));
      addedNodes.forEach((node) => this.seen.add(node));
      this.callback([{ addedNodes }]);
    }
  };
  global.IntersectionObserver = class {
    constructor(callback) {
      this.callback = callback;
      this.targets = new Set();
      viewObserver = this;
    }
    observe(target) {
      this.targets.add(target);
    }
    unobserve(target) {
      this.targets.delete(target);
    }
    check() {
      this.targets.forEach((target) => this.callback([{ target, isIntersecting: target.isConnected }], this));
    }
  };
  document.body.addEventListener('click', (e) => e.preventDefault()); // jsdom can't follow links
  const [, selector] = fs.readFileSync('templates/base.html', 'utf8').match(/AnalyticsEventTracker\.attach\("([^"]+)"/);
  const tracker = fs.readFileSync('static/js/analyticsEventTracker.js', 'utf8');
  new Function(`${tracker}; return AnalyticsEventTracker;`)().attach(selector, ['click', 'scrollIntoView']);
});
beforeEach(() => {
  jest.useFakeTimers();
  global.gtag = jest.fn();
  jest.spyOn(console, 'warn'); // the tracker warns of a field it doesn't know, and drops it
  Sefaria._uid = 1;
  Sefaria.is_history_enabled = true;
  Sefaria.getRecentBooks.mockImplementation(
    () =>
      new Promise((resolve, reject) => {
        loading = { resolve, reject };
      })
  );
  container = document.body.appendChild(document.createElement('div'));
});
afterEach(() => {
  expect(console.warn).not.toHaveBeenCalled();
  console.warn.mockRestore();
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  jest.useRealTimers();
});

describe('homepage section', () => {
  const HOME = { page_type: 'home', section_name: 'currently_learning', section_position: '1' };

  test('its view, a book and "All history"', async () => {
    await render(<CurrentlyLearning />);
    expect(getEvents()).toEqual([]);
    await load(getBooks(3, 12));
    await click('[data-book="Book2"] a');
    await click('.clAllHistory');
    const books = { state: 'has_books', books_shown: 3, books_total: 12 };
    const allHistory = {
      element_type: 'link',
      element_value: 'all_history',
      item_type: 'page',
      item_id: 'history',
    };
    expect(getEvents()).toEqual([
      ['section_viewed', { ...HOME, attributes: books }],
      ['section_clicked', { ...HOME, ...BOOK, element_type: 'card', item_id: 'Book2', attributes: { position: 2 } }],
      ['section_clicked', { ...HOME, ...allHistory, attributes: books }],
    ]);
  });

  test('logged out, the sign-up link', async () => {
    Sefaria._uid = null;
    await render(<CurrentlyLearning />);
    await load(getBooks(3));
    await click('.clSignUpLink');
    expect(document.querySelector('.clSignUpLink').dataset.signupSource).toBe('currently_learning_home');
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'has_books', books_shown: 1, books_total: 3 }],
      ['section_clicked', 'register'],
    ]);
  });
});

describe('history page', () => {
  test('is viewed once it shows something, and again when trying again works', async () => {
    await render(<CurrentlyLearningHistory />);
    expect(getEvents()).toEqual([]);
    await load(null);
    await click('.clTryAgain');
    await load(getBooks(10, 13));
    await click('.clShowMore');
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'load_failed' }],
      ['section_clicked', 'try_again'],
      ['section_viewed', { state: 'has_books', books_shown: 10, books_total: 13 }],
      ['section_clicked', 'show_more'],
    ]);
  });

  test('with nothing read', async () => {
    await render(<CurrentlyLearningHistory />);
    await load(getBooks(0));
    expect(getSummary()).toEqual([['section_viewed', { state: 'empty' }]]);
  });

  test('with history off', async () => {
    await render(<HistoryPageOff />);
    await click('.clHistoryOff a');
    expect(getSummary()).toEqual([
      ['section_viewed', { state: 'history_off' }],
      ['section_clicked', 'account_settings'],
    ]);
  });

  test('a click on a tab belongs to the list it leaves', async () => {
    const noop = () => {};
    await render(<UserHistoryPanel menuOpen="history" toggleLanguage={noop} openDisplaySettings={noop} />);
    await load(getBooks(1));
    await click('.clHistoryTab:first-child'); // already there
    await click('.clHistoryTab:last-child');
    await click('.clHistoryTab:first-child');
    expect(getEvents().map(([name, f]) => [name, f.section_name, f.element_value, f.item_id])).toEqual([
      ['section_viewed', 'history_texts', undefined, undefined],
      ['section_clicked', 'history_texts', 'all_activity', 'activity_view'],
      ['section_viewed', 'history_activity', undefined, undefined],
      ['section_clicked', 'history_activity', 'texts', 'texts_view'],
    ]);
  });
});

describe('history menu', () => {
  test('its opening, but not its closing, and a book in it', async () => {
    await render(<CurrentlyLearningHeaderDropdown />);
    await click('.clHeaderButton');
    await load(getBooks(5, 21));
    await click('[data-book="Book3"] a');
    await click('.clHeaderButton');
    const icon = { element_type: 'icon', element_value: 'history', item_type: 'menu', item_id: 'history_menu' };
    const card = { ...BOOK, element_type: 'card', item_id: 'Book3', attributes: { position: 3 } };
    expect(getEvents().slice(0, 2)).toEqual([
      ['nav_clicked', { nav_location: 'header', ...icon }],
      ['nav_clicked', { nav_location: 'history_menu', ...card }],
    ]);
  });

  test('when loading fails, and with history off', async () => {
    await render(<CurrentlyLearningHeaderDropdown />);
    await click('.clHeaderButton');
    await load(null);
    await click('.clTryAgain');
    await click('.clHeaderButton');
    Sefaria.is_history_enabled = false;
    await click('.clHeaderButton');
    await click('.clHistoryOff a');
    expect(getSummary()).toEqual(
      ['history_menu', 'try_again', 'history_menu', 'account_settings'].map((id) => ['nav_clicked', id])
    );
  });

  test('logged out, its sign-in buttons carry their source', async () => {
    Sefaria._uid = null;
    await render(<CurrentlyLearningHeaderDropdown />);
    await click('.clHeaderButton');
    await load(getBooks(4));
    expect(document.querySelector('[data-source]').dataset.source).toBe('currently_learning_history_menu');
  });

  test('the phone drawer', async () => {
    await render(<CurrentlyLearningMobileButton />);
    await click('.clHeaderButton');
    await load(getBooks(9));
    await click('.clDrawer [data-book="Book4"] a');
    expect(getEvents().map(([name, f]) => [name, f.nav_location, f.item_id])).toEqual([
      ['nav_clicked', 'header', 'history_menu'],
      ['nav_clicked', 'history_menu', 'Book4'],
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
  const WELCOME = { project: 'currently_learning', message_name: 'welcome_back', message_type: 'popup' };
  beforeAll(() => {
    Element.prototype.getClientRects = () => [{}]; // the history icon, which the prompts point at, is visible
  });
  afterAll(() => {
    delete Element.prototype.getClientRects;
  });

  const showWelcome = async () => {
    Sefaria._uid = null;
    Sefaria.getLastSavedPlace.mockResolvedValue({ book: 'Genesis', ref: 'Genesis 6:3', time_stamp: 1 });
    await render(page);
    await wait(3000);
  };

  test('"Take me there", then the sign-up step', async () => {
    await showWelcome();
    await click('.clGo');
    await wait(1500);
    expect(document.querySelector('[data-source]').dataset.source).toBe(
      'currently_learning_welcome_back_followup_signup'
    );
    await click('.clInterceptorClose');
    const go = { ...BOOK, element_type: 'button', element_value: 'take_me_there', item_id: 'Genesis' };
    const step = { ...WELCOME, message_name: 'welcome_back_followup_signup' };
    expect(getEvents()).toEqual([
      ['message_presented', WELCOME],
      ['message_clicked', { ...WELCOME, ...go }],
      ['message_presented', step],
      ['message_dismissed', { ...step, exit: 'close_button' }],
    ]);
  });

  test('the sign-up link', async () => {
    await showWelcome();
    expect(document.querySelector('.clSignUpLink').dataset.signupSource).toBe('currently_learning_welcome_back');
    await click('.clSignUpLink');
    expect(getSummary()).toEqual([
      ['message_presented', 'welcome_back'],
      ['message_clicked', 'register'],
    ]);
  });

  test('the first-read note', async () => {
    Sefaria.getLastSavedPlace.mockResolvedValue(undefined);
    Sefaria.onFirstPlaceSaved.mockImplementation((listener) => void listener());
    await render(page);
    await wait(30 * 1000);
    expect(getEvents()).toEqual([
      ['message_presented', { project: 'currently_learning', message_name: 'first_read', message_type: 'toast' }],
    ]);
  });
});
