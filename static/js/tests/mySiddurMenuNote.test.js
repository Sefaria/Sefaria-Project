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
  isSiddurPersonalizationOn: jest.fn(() => true),
  hasChoice: jest.fn(() => true),
  takeSavedAfterLogin: jest.fn(() => false),
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import MySiddurMenuNote, { markMySiddurMenuNotePending } from '../MySiddurMenuNote';
import { takeSavedAfterLogin } from '../sefaria/siddur';

let container;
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
  takeSavedAfterLogin.mockReturnValue(false);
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
  takeSavedAfterLogin.mockReturnValue(true);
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
  takeSavedAfterLogin.mockReturnValue(true);
  render();
  expect(noteShown()).toBe(false);
});
