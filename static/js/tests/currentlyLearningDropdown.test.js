/**
 * The history dropdown stays open when "Try again" is clicked, so the reader sees whether it worked.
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
  },
}));
jest.mock('../sefaria/util', () => ({
  __esModule: true,
  default: { handleKeyboardClick: () => {}, focusFirstElement: () => {}, trapFocusWithTab: () => {} },
}));
jest.mock('../Misc', () => ({ InterfaceText: ({ children }) => children || null, InterfaceHtml: () => null }));
jest.mock('../common/Button', () => ({ __esModule: true, default: () => null }));
jest.mock('../auth/SignupOptions', () => ({ __esModule: true, default: () => null }));

import Sefaria from '../sefaria/sefaria';
import { CurrentlyLearningHeaderDropdown } from '../currentlyLearning/HistoryList';

test('"Try again" keeps the dropdown open and loads the list', async () => {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const click = (selector) =>
    act(async () => {
      container.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
  act(() => {
    ReactDOM.render(<CurrentlyLearningHeaderDropdown />, container);
  });

  Sefaria.getRecentBooks.mockRejectedValueOnce(new Error('failed'));
  await click('.clHeaderButton');
  expect(container.querySelector('.clLoadError')).not.toBeNull();

  Sefaria.getRecentBooks.mockResolvedValueOnce({ items: [], total: 0 });
  await click('.clTryAgain');
  expect(container.querySelector('.dropdownLinks-menu').classList.contains('open')).toBe(true);
  expect(container.querySelector('.clLoadError')).toBeNull();
  expect(container.querySelector('.clEmpty')).not.toBeNull();

  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});
