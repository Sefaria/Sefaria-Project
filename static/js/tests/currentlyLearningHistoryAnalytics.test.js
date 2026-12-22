/**
 * The history page's Texts list: what its section events say while it loads, when that fails, and after trying again.
 */
import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    RECENT_BOOKS_MAX: 20,
    getCachedRecentBooks: () => null,
    getRecentBooks: jest.fn(),
  },
}));
jest.mock('../Misc', () => ({ InterfaceText: () => null }));
jest.mock('../auth/SignupOptions', () => ({ __esModule: true, default: () => null }));
jest.mock('../currentlyLearning/parts', () => ({
  ...jest.requireActual('../currentlyLearning/parts'),
  CurrentlyLearningRow: () => null,
}));

import Sefaria from '../sefaria/sefaria';
import CurrentlyLearningHistory from '../currentlyLearning/HistoryPage';

const books = (n) => Array.from({ length: n }, (_, i) => ({ book: `Book ${i}` }));
const events = () => gtag.mock.calls.map(([, name, params]) => [name, params.item_id || params.attributes]);
const flush = () => act(async () => {});
const wait = (ms) => act(() => void jest.advanceTimersByTime(ms));
const clickButton = (selector) => act(() => container.querySelector(selector).click());
let container;
let load; // the latest load's {resolve, reject}

beforeEach(() => {
  jest.useFakeTimers();
  global.gtag = jest.fn();
  global.IntersectionObserver = class {
    constructor(callback) {
      this.callback = callback;
    }
    observe() {
      this.callback([{ boundingClientRect: { height: 100 }, intersectionRect: { height: 100 } }]);
    }
    disconnect() {}
  };
  Sefaria.getRecentBooks.mockImplementation(
    () =>
      new Promise((resolve, reject) => {
        load = { resolve, reject };
      })
  );
  container = document.body.appendChild(document.createElement('div'));
  act(() => void ReactDOM.render(<CurrentlyLearningHistory />, container));
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  jest.useRealTimers();
});

test('a slow failure is viewed as load_failed, only once it has failed', async () => {
  wait(5000);
  expect(events()).toEqual([]);
  load.reject();
  await flush();
  wait(1000);
  expect(events()).toEqual([['section_viewed', '{"state":"load_failed"}']]);
});

test('Try again is a click, and its success is not a second view', async () => {
  load.reject();
  await flush();
  wait(1000);
  clickButton('.clTryAgain');
  load.resolve({ items: books(2), total: 2 });
  await flush();
  wait(1000);
  expect(container.querySelector('.clList')).toBeTruthy();
  expect(events()).toEqual([
    ['section_viewed', '{"state":"load_failed"}'],
    ['section_clicked', 'try_again'],
  ]);
});

test('a failure after Show more is seen through Try again', async () => {
  load.resolve({ items: books(10), total: 13 });
  await flush();
  wait(1000);
  clickButton('.clShowMore');
  load.reject();
  await flush();
  clickButton('.clTryAgain');
  expect(events()).toEqual([
    ['section_viewed', '{"state":"has_books","books_shown":10,"books_total":13}'],
    ['section_clicked', 'show_more'],
    ['section_clicked', 'try_again'],
  ]);
});
