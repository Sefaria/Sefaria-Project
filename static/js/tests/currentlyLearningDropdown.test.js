/**
 * The history dropdown stays open when "Try again" is clicked, so the reader sees whether it worked, and when a
 * sign-in button is, since signing in finishes in the button's own code.
 */
import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    _: (key) => key,
    _uid: 1,
    is_history_enabled: true,
    palette: { categoryColor: () => 'gray' },
    getCachedRecentBooks: () => null,
    getRecentBooks: jest.fn(),
    onRecentBooksChange: () => () => {},
    util: { currentPath: () => '/' },
  },
}));
jest.mock('../sefaria/util', () => ({
  __esModule: true,
  default: { handleKeyboardClick: () => {}, focusFirstElement: () => {}, trapFocusWithTab: () => {} },
}));
jest.mock('../Misc', () => ({ InterfaceText: ({ children }) => children || null, InterfaceHtml: () => null }));
jest.mock('../common/Button', () => ({ __esModule: true, default: () => null }));
jest.mock('../auth/SignupOptions', () => ({
  __esModule: true,
  default: () => require('react').createElement('button', { className: 'provider' }),
}));

import Sefaria from '../sefaria/sefaria';
import { CurrentlyLearningHeaderDropdown } from '../currentlyLearning/HistoryList';

let container;
const click = (selector) =>
  act(async () => {
    container.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  act(() => {
    ReactDOM.render(<CurrentlyLearningHeaderDropdown />, container);
  });
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  Sefaria._uid = 1;
});

test('"Try again" keeps the dropdown open and loads the list', async () => {
  Sefaria.getRecentBooks.mockRejectedValueOnce(new Error('failed'));
  await click('.clHeaderButton');
  expect(container.querySelector('.clLoadError')).not.toBeNull();

  Sefaria.getRecentBooks.mockResolvedValueOnce({ items: [], total: 0 });
  await click('.clTryAgain');
  expect(container.querySelector('.dropdownLinks-menu').classList.contains('open')).toBe(true);
  expect(container.querySelector('.clLoadError')).toBeNull();
  expect(container.querySelector('.clEmpty')).not.toBeNull();
});

test('a sign-in button keeps the dropdown open and stays on the page', async () => {
  Sefaria._uid = null;
  Sefaria.getRecentBooks.mockResolvedValueOnce({ items: [], total: 0 });
  await click('.clHeaderButton');
  await click('.provider');
  expect(container.querySelector('.dropdownLinks-menu').classList.contains('open')).toBe(true);
  expect(container.querySelector('.provider')).not.toBeNull();
});
