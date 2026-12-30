/**
 * The nudge for a signed-out reader who has signed in in this browser before: who gets it, once per session, and
 * never again after "Not Now".
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    _: (k) => k,
    _uid: null,
    show_was_signed_in_nudge: true,
    interfaceLang: 'english',
    breakpoints: { MOBILE: 'mobile', TABLET: 'tablet', DESKTOP: 'desktop' },
    getBreakpoint: jest.fn(() => 'desktop'),
  },
}));
jest.mock('../Misc', () => ({ InterfaceText: ({ children }) => children }));
jest.mock('../currentlyLearning/Prompts', () => ({
  SITE_MESSAGES: '#bannerMessage',
  useAnchorPosition: () => ({ anchor: 'header', side: 'right', style: {} }),
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import $ from '../sefaria/sefariaJquery';
import { isNudgeCandidate } from '../sefaria/wasSignedIn';
import WasSignedInNudge, { NUDGE_DELAY_MS } from '../WasSignedInNudge';

const MINUTE = 60 * 1000;
let container;
let now;
let openURL;

const load = (props = {}) => {
  ReactDOM.unmountComponentAtNode(container);
  act(() => {
    ReactDOM.render(<WasSignedInNudge onAuthPage={false} openURL={openURL} {...props} />, container);
  });
};
const wait = (ms = NUDGE_DELAY_MS) => {
  now += ms;
  act(() => jest.advanceTimersByTime(ms));
};
const card = () => document.querySelector('.wasSignedInNudge');
const click = (label) => {
  const button = Array.from(card().querySelectorAll('button')).find((b) => b.textContent === label);
  act(() => button.dispatchEvent(new MouseEvent('click', { bubbles: true })));
};

beforeEach(() => {
  jest.useFakeTimers();
  now = 1e12;
  jest.spyOn(Date, 'now').mockImplementation(() => now);
  localStorage.clear();
  $.cookie('was_signed_in', '1', { path: '/' });
  $.removeCookie('_user', { path: '/' });
  Sefaria._uid = null;
  Sefaria.show_was_signed_in_nudge = true;
  Sefaria.getBreakpoint.mockReturnValue('desktop');
  openURL = jest.fn();
  container = document.createElement('div');
  document.body.appendChild(container);
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  document.body.innerHTML = '';
  window.history.replaceState({}, '', '/');
  jest.restoreAllMocks();
  jest.useRealTimers();
});

test('shows after the delay, not before', () => {
  load();
  wait(NUDGE_DELAY_MS - 1);
  expect(card()).toBeNull();
  wait(1);
  expect(card()).not.toBeNull();
});

test('the older _user cookie counts too', () => {
  $.removeCookie('was_signed_in', { path: '/' });
  expect(isNudgeCandidate()).toBe(false);
  $.cookie('_user', '{"_uid":1}', { path: '/' });
  expect(isNudgeCandidate()).toBe(true);
});

test.each([
  ['signed in', () => (Sefaria._uid = 7)],
  ['switched off', () => (Sefaria.show_was_signed_in_nudge = false)],
  ['never signed in here', () => $.removeCookie('was_signed_in', { path: '/' })],
  ['not on desktop', () => Sefaria.getBreakpoint.mockReturnValue('tablet')],
])('no nudge: %s', (_, arrange) => {
  arrange();
  load();
  wait();
  expect(card()).toBeNull();
});

test('once per session: back only after 30 minutes away', () => {
  load();
  wait();
  load();
  wait();
  expect(card()).toBeNull();
  now += 30 * MINUTE;
  load();
  wait();
  expect(card()).not.toBeNull();
});

test('leaving before the delay keeps the session’s nudge for the next page', () => {
  load();
  wait(5000);
  load();
  wait();
  expect(card()).not.toBeNull();
});

test('"Not Now" is permanent, until ?reset_nudge=1', () => {
  load();
  wait();
  click('was_signed_in_nudge.not_now');
  expect(card()).toBeNull();
  now += 365 * 24 * 60 * MINUTE;
  load();
  wait();
  expect(card()).toBeNull();
  expect(isNudgeCandidate()).toBe(false);
  window.history.replaceState({}, '', '/texts?reset_nudge=1');
  load();
  wait();
  expect(card()).not.toBeNull();
});

test('"Sign In" opens the login page', () => {
  load();
  wait();
  click('was_signed_in_nudge.sign_in');
  expect(openURL.mock.calls[0][0]).toBe('/login');
  expect(card()).toBeNull();
});

test('gives way to another prompt for the rest of the session', () => {
  const banner = document.createElement('div');
  banner.id = 'bannerMessage';
  document.body.appendChild(banner);
  load();
  wait();
  banner.remove();
  load();
  wait();
  expect(card()).toBeNull();
});

test('not on the login page', () => {
  load({ onAuthPage: true });
  wait();
  expect(card()).toBeNull();
});
