/**
 * The siddur nusach picker: when ReaderPanel shows it, what Continue and × do, and the login
 * link's `next`. ReaderPanel's methods are called on the prototype with a stub `this`, so these
 * are the real methods without mounting the whole panel.
 */
// ReaderPanel pulls in most of the app: the same heavy-import stubs as the ReaderApp prototype
// tests, with a working InterfaceText.
// (jest.mock factories may only reference variables named mock*.)
function mockStubModule(overrides = {}) {
  return new Proxy(overrides, {
    get: (target, prop) => (prop === '__esModule' ? true : prop in target ? target[prop] : () => null),
  });
}
jest.mock('../Misc', () => {
  const Sefaria = require('../sefaria/sefaria').default;
  return mockStubModule({
    InterfaceText: ({ text, children }) =>
      text ? text[Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en'] : Sefaria._(children),
  });
});
jest.mock('../ImageCropper', () => mockStubModule());
jest.mock('json-edit-react', () => mockStubModule());
jest.mock('react-simple-wysiwyg', () => mockStubModule({ createButton: () => () => null }));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import $ from '../sefaria/sefariaJquery';
import SiddurNusachPicker from '../SiddurNusachPicker';
import { NUSACH_KEYS, bookForNusach } from '../sefaria/siddur';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const ReaderPanel = require('../ReaderPanel').default;
const panel = ReaderPanel.prototype;

const saved = {};
let cookies;
beforeEach(() => {
  ['siddurNusach', '_uid', 'remoteConfig', 'interfaceLang', 'booksDict', 'virtualBooks'].forEach(
    (k) => (saved[k] = Sefaria[k])
  );
  Sefaria.interfaceLang = 'english';
  Sefaria.remoteConfig = { siddur_personalization: true };
  Sefaria.siddurNusach = null;
  Sefaria._uid = null;
  Sefaria.booksDict = Object.fromEntries(NUSACH_KEYS.map((n) => [bookForNusach(n), 1]));
  Sefaria.virtualBooks = [];
  Sefaria._index['Siddur Sefard'] = { title: 'Siddur Sefard', heTitle: 'סידור ספרד', nusach: 'sefard' };
  Sefaria._index['Siddur Edot HaMizrach'] = { title: 'Siddur Edot HaMizrach', nusach: 'edot' };
  Sefaria._index['Siddur Ashkenaz'] = { title: 'Siddur Ashkenaz' };
  cookies = {};
  $.cookie = jest.fn((k, v) => (v === undefined ? cookies[k] : (cookies[k] = v)));
  Sefaria.editProfileAPI = jest.fn(() => Promise.resolve());
});
afterEach(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
});

/* A stub `this` for ReaderPanel methods: a Siddur Sefard passage, nothing covering the page. */
const stubPanel = ({ book = 'Siddur Sefard', state = {}, props = {} } = {}) => {
  const stub = {
    state: {
      mode: 'Text',
      menuOpen: null,
      siddurPickerClosed: false,
      currentlyVisibleRef: 'Siddur Sefard, Weekday Mincha, Amidah 3',
      ...state,
    },
    props: { pageCovered: false, openURL: jest.fn(), ...props },
    currentBook: () => book,
    currentRef: () => stub.state.currentlyVisibleRef,
    setState: jest.fn((update) => Object.assign(stub.state, update)),
  };
  stub.openInNusach = panel.openInNusach.bind(stub);
  return stub;
};
const shows = (stub) => panel.shouldShowSiddurPicker.call(stub);

describe('when the picker shows', () => {
  test('on a siddur page with a nusach, no nusach known, not closed, nothing covering', () => {
    expect(shows(stubPanel())).toBe(true);
  });

  test('for any siddur with a nusach, not only the four named books', () => {
    Sefaria._index['Weekday Siddur Sefard Linear'] = { title: 'Weekday Siddur Sefard Linear', nusach: 'sefard' };
    expect(shows(stubPanel({ book: 'Weekday Siddur Sefard Linear' }))).toBe(true);
  });

  test.each([
    ['the flag is off', () => (Sefaria.remoteConfig = {})],
    ['the book has no nusach', null, { book: 'Siddur Ashkenaz' }],
    ['the book is not a siddur', null, { book: 'Genesis' }],
    ['a nusach is known', () => (Sefaria.siddurNusach = 'edot')],
    ['it was closed this visit', () => (cookies.siddur_picker_seen = '1')],
    ['it was answered in this panel', null, { state: { siddurPickerClosed: true } }],
    ['the promo modal or cookie notice covers the page', null, { props: { pageCovered: true } }],
    ['the covers are not known yet (server render)', null, { props: { pageCovered: null } }],
    ['a menu is open', null, { state: { menuOpen: 'book toc' } }],
    ['the panel is not showing text', null, { state: { mode: 'Connections' } }],
  ])('not when %s', (_, setup, stubArgs = {}) => {
    setup && setup();
    expect(shows(stubPanel(stubArgs))).toBe(false);
  });
});

describe('answering the picker', () => {
  test('Continue with the open book’s nusach saves it and stays on the page', () => {
    const stub = stubPanel();
    panel.handleSiddurPickerContinue.call(stub, 'sefard');
    expect($.cookie).toHaveBeenCalledWith('siddur_nusach', 'sefard', { path: '/' });
    expect(Sefaria.siddurNusach).toBe('sefard');
    expect(stub.props.openURL).not.toHaveBeenCalled();
    expect(shows(stub)).toBe(false);
  });

  test('Continue with another nusach saves it and applies the switch rule', () => {
    const stub = stubPanel();
    panel.handleSiddurPickerContinue.call(stub, 'edot');
    expect(Sefaria.siddurNusach).toBe('edot');
    // Amidah sits under Weekday Mincha, the Mincha link's parent: open Edot's Mincha link.
    expect(stub.props.openURL).toHaveBeenCalledWith(
      '/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Offerings?ven=english|Sefaria_Community_Translation',
      true
    );
  });

  test('logged in: Continue saves to the profile in one tap', () => {
    Sefaria._uid = 5;
    panel.handleSiddurPickerContinue.call(stubPanel(), 'sefard');
    expect(Sefaria.editProfileAPI).toHaveBeenCalledWith({ settings: { siddur: { nusach: 'sefard' } } });
  });

  test('× sets siddur_picker_seen and keeps the page', () => {
    const stub = stubPanel();
    panel.handleSiddurPickerClose.call(stub);
    expect(cookies.siddur_picker_seen).toBe('1');
    expect(Sefaria.siddurNusach).toBeNull();
    expect(stub.props.openURL).not.toHaveBeenCalled();
    expect(shows(stubPanel())).toBe(false); // nor on the next page this visit
  });
});

describe('SiddurNusachPicker', () => {
  let container;
  const appLinkHandler = jest.fn();
  const mount = (props) => {
    container = document.createElement('div');
    document.body.appendChild(container);
    act(() => {
      ReactDOM.render(
        <div onClick={appLinkHandler}>
          <SiddurNusachPicker onContinue={jest.fn()} onClose={jest.fn()} currentPath="/x" {...props} />
        </div>,
        container
      );
    });
  };
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    appLinkHandler.mockClear();
  });
  const checked = () => container.querySelector('input:checked').value;

  test('preselects the given nusach and lists the four', () => {
    mount({ initialNusach: 'sefard' });
    expect(checked()).toBe('sefard');
    expect([...container.querySelectorAll('input')].map((i) => i.value)).toEqual(NUSACH_KEYS);
  });

  test('Continue sends the chosen nusach', () => {
    const onContinue = jest.fn();
    mount({ initialNusach: 'sefard', onContinue });
    act(() => {
      container.querySelector('input[value="chabad"]').click();
    });
    act(() => {
      container.querySelector('.siddurNusachOk').click();
    });
    expect(onContinue).toHaveBeenCalledWith('chabad');
  });

  test('the login and sign-up links go through the auth page with next saving the choice', () => {
    const onAuthNavigate = jest.fn();
    const path = '/Siddur_Sefard,_Weekday_Mincha,_Amidah.3?lang=bi';
    mount({ initialNusach: 'sefard', onAuthNavigate, currentPath: path });
    const save = '/api/siddur/save-nusach?nusach=sefard&next=' + encodeURIComponent(path);
    const [login, register] = container.querySelectorAll('.siddurNusachLoginLinks a');
    expect(login.getAttribute('href')).toBe('/login?next=' + encodeURIComponent(save));
    expect(register.getAttribute('href')).toBe('/register?next=' + encodeURIComponent(save));
    act(() => {
      login.click();
    });
    expect(onAuthNavigate).toHaveBeenCalledWith('/login?next=' + encodeURIComponent(save), 'nusach_picker');
    // The generic link handler never sees the click, so it cannot replace `next` with this page.
    expect(appLinkHandler).not.toHaveBeenCalled();
    act(() => {
      register.click();
    });
    expect(onAuthNavigate).toHaveBeenLastCalledWith('/register?next=' + encodeURIComponent(save), 'nusach_picker');
  });

  test('the login links follow the current choice', () => {
    mount({ initialNusach: 'sefard', onAuthNavigate: jest.fn() });
    act(() => {
      container.querySelector('input[value="edot"]').click();
    });
    expect(container.querySelector('.siddurNusachLoginLinks a').getAttribute('href')).toContain(
      encodeURIComponent('nusach=edot')
    );
  });

  test('logged in: no login links', () => {
    Sefaria._uid = 3;
    mount({ initialNusach: 'sefard' });
    expect(container.querySelector('.siddurNusachLogin')).toBeNull();
  });
});
