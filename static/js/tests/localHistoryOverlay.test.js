import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import '../sefaria/sefaria';
import { LocalHistoryOverlay, isDemoHost, sampleHistory, summarize } from '../LocalHistoryOverlay';
import { addToLocalHistory, readLocalHistory } from '../sefaria/localHistory';

let container;
const button = (text) => [...container.querySelectorAll('button')].find((b) => b.textContent.startsWith(text));
const click = (text) => act(() => button(text).click());

beforeEach(() => {
  window.localStorage.clear();
  window.confirm = jest.fn(() => true);
  container = document.createElement('div');
  document.body.appendChild(container); // React 16 listens for clicks on document
  act(() => {
    ReactDOM.render(<LocalHistoryOverlay />, container);
  });
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});

test('shows only on Cauldrons and localhost', () => {
  expect(['local-history.cauldron.sefaria.org', 'localhost'].every(isDemoHost)).toBe(true);
  expect(['www.sefaria.org', 'voices.sefaria.org', 'www.sefaria.org.il'].some(isDemoHost)).toBe(false);
});

test('shows a reading as soon as it is saved', () => {
  click('Local history (0)');
  expect(container.textContent).toContain('Nothing yet');
  act(() =>
    addToLocalHistory([
      { ref: 'Rashi on Genesis 1:1:1', book: 'Rashi on Genesis', secondary: true, time_stamp: 1798056240 },
      { ref: 'Genesis 1:1', book: 'Genesis', versions: { en: { versionTitle: 'JPS' } }, time_stamp: 1798056000 },
    ])
  );
  expect(container.textContent).toContain('Readings: 2 of 3,000 · Days: 1 · Books: 2 · In the sidebar: 1');
  expect([...container.querySelectorAll('tbody td')].map((td) => td.textContent)).toEqual(
    expect.arrayContaining(['Rashi on Genesis 1:1:1', 'Sidebar', 'Genesis 1:1JPS', 'Main'])
  );
});

test('fills with a sample, then clears', () => {
  click('Local history (0)');
  click('5 days');
  expect(summarize(readLocalHistory()).readings).toBe(30);
  click('Clear');
  expect(readLocalHistory()).toEqual([]);
});

test('samples are newest first', () => {
  const times = sampleHistory(30, 2, 9).map((x) => x.time_stamp);
  expect(times).toEqual([...times].sort((a, b) => b - a));
});
