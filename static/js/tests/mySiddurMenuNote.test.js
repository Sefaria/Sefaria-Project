/**
 * My Siddur's menu note ("Your siddur is saved"): armed by a logged-in Save, or, after a logged-out Save, only by
 * the server's signal that the save went through after login. Backing out of login arms nothing.
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    _: (k) => (k === 'my_siddur.menu_note_body' ? 'Tap {name} in the menu.' : k),
    _uid: 7,
    interfaceLang: 'english',
  },
}));
jest.mock('../Misc', () => ({ InterfaceText: ({ children }) => children }));
jest.mock('../sefaria/siddur', () => ({
  savedSiddur: jest.fn(() => 'Siddur Sefard'),
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import MySiddurMenuNote, { markMySiddurMenuNotePending } from '../MySiddurMenuNote';
import $ from '../sefaria/sefariaJquery';

let container;
// The cookie /api/siddur/save-choice sets once a save after login went through
const savedAfterLogin = () => $.cookie('siddur_saved', '1', { path: '/' });
const render = () =>
  act(() => {
    ReactDOM.render(
      <div>
        <button className="menuButton" />
        <MySiddurMenuNote anchorSelector=".menuButton" />
      </div>,
      container
    );
  });
const noteShown = () => !!container.querySelector('.mySiddurMenuNote');

beforeEach(() => {
  window.localStorage.clear();
  $.removeCookie('siddur_saved', { path: '/' });
  container = document.createElement('div');
  document.body.appendChild(container);
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});

test('nothing armed, no note: backing out of login leaves nothing behind', () => {
  render();
  expect(noteShown()).toBe(false);
  expect(window.localStorage.getItem('mySiddurMenuNote')).toBeNull();
});

test('back from login with the choice saved, the note shows', () => {
  savedAfterLogin();
  render();
  expect(noteShown()).toBe(true);
});

test('a logged-in Save arms it at once', () => {
  render();
  act(() => markMySiddurMenuNotePending());
  expect(noteShown()).toBe(true);
});

test('once it has shown, the server signal does not bring it back', () => {
  window.localStorage.setItem('mySiddurMenuNote', 'done');
  savedAfterLogin();
  render();
  expect(noteShown()).toBe(false);
});

describe('analytics', () => {
  beforeEach(() => {
    global.gtag = jest.fn();
  });
  afterEach(() => {
    delete global.gtag;
  });
  const events = () => global.gtag.mock.calls.map(([, name, fields]) => ({ name, ...fields }));
  const exits = () =>
    events()
      .filter((e) => e.name === 'message_dismissed')
      .map((e) => e.exit);
  const click = (selector) =>
    act(() => void container.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles: true })));
  const show = () => {
    render();
    act(() => markMySiddurMenuNotePending());
  };

  test('the note is presented as a toast', () => {
    show();
    expect(events()).toEqual([
      expect.objectContaining({
        name: 'message_presented',
        project: 'my_siddur',
        message_name: 'siddur_saved_note',
        message_type: 'toast',
      }),
    ]);
  });

  test('closed with the X', () => {
    show();
    click('.mySiddurMenuNoteClose');
    expect(exits()).toEqual(['close_button']);
    expect(events()).toHaveLength(2); // not a message_clicked
  });

  test('closed by tapping the menu button', () => {
    show();
    click('.menuButton');
    expect(exits()).toEqual(['menu_opened']);
  });

  test('closed by itself', () => {
    jest.useFakeTimers();
    show();
    act(() => void jest.advanceTimersByTime(8000));
    const end = new Event('animationend', { bubbles: true });
    end.animationName = 'my-siddur-note-fade-out';
    act(() => void container.querySelector('.mySiddurMenuNote').dispatchEvent(end));
    jest.useRealTimers();
    expect(exits()).toEqual(['timed_out']);
  });

  test('back from login with the choice saved: the save is reported once', () => {
    savedAfterLogin();
    render();
    expect($.cookie('siddur_saved')).toBeUndefined(); // read once, then cleared
    ReactDOM.unmountComponentAtNode(container);
    render();
    expect(events().filter((e) => e.name === 'action_completed')).toEqual([
      expect.objectContaining({
        flow: 'my_siddur',
        action: 'siddur_saved',
        status: 'success',
        item_type: 'book',
        item_id: 'Siddur Sefard',
      }),
    ]);
  });
});
