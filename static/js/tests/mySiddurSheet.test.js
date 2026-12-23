/**
 * My Siddur: the sheet's layout, preselection and buttons, and ReaderPanel's rules for when it
 * opens by itself, what its buttons do and the login link's `next`. ReaderPanel's methods are
 * called on the prototype with a stub `this`, so these are the real methods without mounting
 * the whole panel.
 */
// ReaderPanel pulls in most of the app: stub the heavy imports, with a working InterfaceText.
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
import MySiddurSheet, { initialSelection, mySiddurLabel, versionTestId } from '../MySiddurSheet';
import { trackChangeSiddur, trackPreferencesOpened } from '../mySiddurAnalytics';
import * as siddur from '../sefaria/siddur';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const ReaderPanel = require('../ReaderPanel').default;
const panel = ReaderPanel.prototype;

// The shape base_props sends as siddurBooks (sefaria/helper/siddur.py, siddur_books_prop).
const SIDDUR_BOOKS = {
  nusachim: [
    {
      key: 'ashkenaz',
      names: { en: 'Ashkenaz', he: 'אשכנז' },
      books: [
        { title: 'The Koren Shalem Siddur; Ashkenaz', nickname: { en: 'Koren', he: '' } },
        { title: 'Siddur Ashkenaz', nickname: { en: 'Metsuda', he: '' } },
      ],
    },
    {
      key: 'sefard',
      names: { en: 'Sefard', he: 'ספרד' },
      books: [
        { title: 'Siddur Sefard', nickname: { en: 'Standard', he: '' } },
        { title: 'Weekday Siddur Sefard Linear', nickname: { en: 'Weekday Linear', he: '' } },
        { title: 'Shabbat Siddur Sefard Linear', nickname: { en: 'Shabbat Linear', he: '' } },
      ],
    },
    {
      key: 'edot',
      names: { en: 'Edot HaMizrach', he: 'עדות המזרח' },
      books: [
        {
          title: 'Siddur Edot HaMizrach',
          nickname: { en: '', he: '' },
          versions: { en: 'Sefaria Community Translation' },
        },
      ],
    },
    {
      key: 'chabad',
      names: { en: 'Chabad', he: 'חב"ד' },
      books: [{ title: 'Weekday Siddur Chabad', nickname: { en: '', he: '' } }],
    },
  ],
};
const TAGGED = {
  'The Koren Shalem Siddur; Ashkenaz': 'ashkenaz',
  'Siddur Ashkenaz': 'ashkenaz',
  'Siddur Sefard': 'sefard',
  'Weekday Siddur Sefard Linear': 'sefard',
  'Shabbat Siddur Sefard Linear': 'sefard',
  'Siddur Edot HaMizrach': 'edot',
  'Weekday Siddur Chabad': 'chabad',
};

const saved = {};
let cookies;
beforeEach(() => {
  [
    'siddurBooks',
    'siddurNusach',
    'siddurBook',
    '_uid',
    'remoteConfig',
    'interfaceLang',
    'booksDict',
    'virtualBooks',
  ].forEach((k) => (saved[k] = Sefaria[k]));
  Sefaria.siddurBooks = SIDDUR_BOOKS;
  Sefaria.interfaceLang = 'english';
  Sefaria.remoteConfig = { siddur_personalization: true };
  Sefaria.siddurNusach = null;
  Sefaria.siddurBook = null;
  Sefaria._uid = null;
  Sefaria.booksDict = Object.fromEntries(Object.keys(TAGGED).map((t) => [t, 1]));
  Sefaria.virtualBooks = [];
  Object.entries(TAGGED).forEach(([title, nusach]) => (Sefaria._index[title] = { title, nusach }));
  Sefaria._index['Rabbi Sacks on Siddur'] = { title: 'Rabbi Sacks on Siddur' };
  cookies = {};
  $.cookie = jest.fn((k, v) => (v === undefined ? cookies[k] : (cookies[k] = v)));
  Sefaria.editProfileAPI = jest.fn(() => Promise.resolve());
});
afterEach(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
});

/* ---------------------------------------------------------------- the sheet */

describe('MySiddurSheet', () => {
  let container;
  const handlers = () => ({ onSave: jest.fn(), onContinue: jest.fn(), onLogin: jest.fn(), onClose: jest.fn() });
  const render = (props) => {
    const h = handlers();
    act(() => {
      ReactDOM.render(<MySiddurSheet currentBook="Siddur Sefard" loggedIn={false} {...h} {...props} />, container);
    });
    return h;
  };
  const byTestId = (id) => document.querySelector(`[data-testid="${id}"]`);
  const radioIn = (id) => byTestId(id).querySelector('input');
  const click = (el) => act(() => el.click());

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  });

  test('a labelled dialog with four nusach cards, each with its English and Hebrew name', () => {
    render();
    const dialog = byTestId('my-siddur-sheet');
    expect(dialog.getAttribute('role')).toBe('dialog');
    expect(document.querySelector('#' + dialog.getAttribute('aria-labelledby')).textContent).toBe('My Siddur');
    ['ashkenaz', 'sefard', 'edot', 'chabad'].forEach((key) => expect(byTestId(`nusach-${key}`)).not.toBeNull());
    expect(byTestId('nusach-edot').textContent).toContain('Edot HaMizrach');
    expect(byTestId('nusach-edot').textContent).toContain('עדות המזרח');
  });

  test("preselects the page's nusach and version", () => {
    render({ currentBook: 'Shabbat Siddur Sefard Linear' });
    expect(radioIn('nusach-sefard').checked).toBe(true);
    expect(radioIn(versionTestId('Shabbat Siddur Sefard Linear')).checked).toBe(true);
  });

  test('versions show only under the selected nusach, by nickname', () => {
    render({ currentBook: 'Siddur Sefard' });
    expect(byTestId('versions-sefard')).not.toBeNull();
    expect(byTestId('versions-ashkenaz')).toBeNull();
    expect(byTestId('versions-sefard').textContent).toBe('StandardWeekday LinearShabbat Linear');
  });

  test('selecting another nusach opens its versions and preselects its first', () => {
    render({ currentBook: 'Siddur Sefard' });
    click(radioIn('nusach-ashkenaz'));
    expect(byTestId('versions-sefard')).toBeNull();
    expect(byTestId('versions-ashkenaz').textContent).toBe('KorenMetsuda');
    expect(radioIn(versionTestId('The Koren Shalem Siddur; Ashkenaz')).checked).toBe(true);
  });

  test('a nusach with one version shows no list', () => {
    render({ currentBook: 'Siddur Sefard' });
    click(radioIn('nusach-chabad'));
    expect(byTestId('versions-chabad')).toBeNull();
    expect(document.querySelectorAll('input[name="mySiddurVersion"]')).toHaveLength(0);
  });

  test('a book with no nickname shows its title', () => {
    Sefaria.interfaceLang = 'hebrew';
    Sefaria._index['Siddur Ashkenaz'] = { title: 'Siddur Ashkenaz', heTitle: 'סידור אשכנז', nusach: 'ashkenaz' };
    render({ currentBook: 'Siddur Ashkenaz' });
    expect(byTestId(versionTestId('Siddur Ashkenaz')).textContent).toBe('סידור אשכנז');
  });

  // One sheet, the same two buttons wherever it opens and whoever opens it (Mickey and Penina, 2026-12-14).
  const twoButtons = () => {
    expect(byTestId('my-siddur-save').textContent).toBe('Save to my account');
    expect(byTestId('my-siddur-continue').textContent).toBe('Continue without saving');
    expect(byTestId('my-siddur-login')).toBeNull();
    expect(document.querySelector('.mySiddurNote')).toBeNull();
  };

  test('logged out: Save to my account goes through login; Continue without saving keeps nothing', () => {
    const h = render({ loggedIn: false });
    twoButtons();
    click(radioIn(versionTestId('Weekday Siddur Sefard Linear')));
    click(byTestId('my-siddur-save'));
    expect(h.onLogin).toHaveBeenCalledWith('sefard', 'Weekday Siddur Sefard Linear');
    click(byTestId('my-siddur-continue'));
    expect(h.onContinue).toHaveBeenCalledWith('sefard', 'Weekday Siddur Sefard Linear');
    expect(h.onSave).not.toHaveBeenCalled();
  });

  test('logged in: Save to my account saves; Continue without saving keeps nothing', () => {
    const h = render({ loggedIn: true });
    twoButtons();
    click(byTestId('my-siddur-save'));
    expect(h.onSave).toHaveBeenCalledWith('sefard', 'Siddur Sefard');
    click(byTestId('my-siddur-continue'));
    expect(h.onContinue).toHaveBeenCalledWith('sefard', 'Siddur Sefard');
    expect(h.onLogin).not.toHaveBeenCalled();
  });

  test('the same two buttons when opened from the menu', () => {
    render({ loggedIn: false });
    twoButtons();
  });

  test('× and Escape close', () => {
    const h = render();
    click(byTestId('my-siddur-close'));
    expect(h.onClose).toHaveBeenCalledTimes(1);
    act(() => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(h.onClose).toHaveBeenCalledTimes(2);
  });

  test('focus stays in the sheet: Shift+Tab from where it starts goes to its last control, Tab to its first', () => {
    render();
    const dialog = byTestId('my-siddur-sheet');
    const sheetKey = (init) => {
      const e = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true, ...init });
      act(() => {
        document.activeElement.dispatchEvent(e);
      });
      return e;
    };
    // Where it starts: the dialog itself.
    expect(document.activeElement).toBe(dialog);
    const back = sheetKey({ shiftKey: true });
    expect(back.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(byTestId('my-siddur-continue'));
    dialog.focus();
    sheetKey({});
    expect(document.activeElement).toBe(byTestId('my-siddur-close'));
  });

  test('rendered into <body>, outside the panel, so nothing on the page sits over it', () => {
    render();
    const root = document.querySelector('.mySiddur');
    expect(root.parentNode).toBe(document.body);
    expect(container.contains(root)).toBe(false);
  });

  test('leaving for login: every control off, and nothing closes it', () => {
    const h = render({ leaving: true });
    expect(byTestId('my-siddur-sheet').getAttribute('aria-busy')).toBe('true');
    ['my-siddur-save', 'my-siddur-continue', 'my-siddur-close'].forEach((id) =>
      expect(byTestId(id).disabled).toBe(true)
    );
    expect(radioIn('nusach-sefard').disabled).toBe(true);
    click(document.querySelector('.mySiddurOverlay'));
    act(() => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(h.onClose).not.toHaveBeenCalled();
    expect(h.onLogin).not.toHaveBeenCalled();
  });

  test("clicks do not reach the app's own click handler (ReaderApp.handleInAppLinkClick)", () => {
    const appClick = jest.fn();
    const h = handlers();
    act(() => {
      ReactDOM.render(
        <div onClick={appClick}>
          <MySiddurSheet currentBook="Siddur Sefard" loggedIn={false} {...h} />
        </div>,
        container
      );
    });
    click(byTestId('my-siddur-save'));
    click(radioIn('nusach-edot'));
    click(byTestId('my-siddur-continue'));
    expect(h.onLogin).toHaveBeenCalled();
    expect(appClick).not.toHaveBeenCalled();
  });

  test('focus moves to the dialog on open (no ring on a radio) and returns on close', () => {
    const opener = document.createElement('button');
    document.body.appendChild(opener);
    opener.focus();
    render();
    expect(document.activeElement).toBe(byTestId('my-siddur-sheet'));
    act(() => {
      ReactDOM.unmountComponentAtNode(container);
    });
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});

describe('initialSelection', () => {
  test('a book not offered falls back to the first nusach and its first book', () => {
    expect(initialSelection('Rabbi Sacks on Siddur')).toEqual({
      nusach: 'ashkenaz',
      book: 'The Koren Shalem Siddur; Ashkenaz',
    });
  });
});

/* ------------------------------------------------- ReaderPanel: when it opens */

/* A stub `this` for ReaderPanel methods: a Siddur Sefard passage, nothing covering the page. */
const stubPanel = ({ book = 'Siddur Sefard', state = {}, props = {} } = {}) => {
  const stub = {
    state: {
      mode: 'Text',
      menuOpen: null,
      mySiddurOpener: null,
      mySiddurDismissed: false,
      refs: [`${book}, Weekday Mincha, Korbanot`],
      // As the app sets them: scrolling gives the section, and the segment being read is highlighted.
      currentlyVisibleRef: `${book}, Weekday Mincha, Korbanot`,
      highlightedRefs: [`${book}, Weekday Mincha, Korbanot 3`],
      ...state,
    },
    props: { pageCovered: false, openURL: jest.fn(), onMySiddurLogin: jest.fn(), ...props },
    currentBook: () => book,
    setState(update) {
      stub.state = { ...stub.state, ...update };
    },
  };
  [
    'isSiddurText',
    'shouldAutoOpenMySiddur',
    'closeMySiddur',
    'mySiddurRef',
    'currentRef',
    'mySiddurButtonNusach',
    'openMySiddur',
    'openMySiddurFromButton',
    'switchMySiddurTo',
  ].forEach((m) => (stub[m] = panel[m].bind(stub)));
  return stub;
};
const opensByItself = (opts) => panel.shouldAutoOpenMySiddur.call(stubPanel(opts));

describe('ReaderPanel: when My Siddur opens by itself', () => {
  test('on a siddur text, with no choice, nothing covering, never closed', () => {
    expect(opensByItself()).toBe(true);
    expect(opensByItself({ state: { mode: 'TextAndConnections' } })).toBe(true);
  });

  test('never on a table of contents', () => {
    expect(opensByItself({ state: { menuOpen: 'book toc' } })).toBe(false);
    expect(opensByItself({ state: { mode: 'Menu', menuOpen: 'navigation' } })).toBe(false);
    expect(opensByItself({ state: { mode: 'Connections' } })).toBe(false);
  });

  test('not with the flag off', () => {
    Sefaria.remoteConfig = {};
    expect(opensByItself()).toBe(false);
    Sefaria.remoteConfig = undefined;
    expect(opensByItself()).toBe(false);
  });

  test('not on a book without a nusach', () => {
    expect(opensByItself({ book: 'Rabbi Sacks on Siddur' })).toBe(false);
    delete Sefaria._index['Siddur Sefard'].nusach;
    expect(opensByItself()).toBe(false);
  });

  test('not when a choice is known', () => {
    Sefaria.siddurNusach = 'sefard';
    Sefaria.siddurBook = 'Siddur Sefard';
    expect(opensByItself()).toBe(false);
  });

  test('not once closed this visit', () => {
    cookies.siddur_picker_seen = '1';
    expect(opensByItself()).toBe(false);
    delete cookies.siddur_picker_seen;
    expect(opensByItself({ state: { mySiddurDismissed: true } })).toBe(false);
  });

  test('not while the page is covered, nor before mount (server render)', () => {
    expect(opensByItself({ props: { pageCovered: true } })).toBe(false);
    expect(opensByItself({ props: { pageCovered: null } })).toBe(false);
  });

  test('not when already open', () => {
    expect(opensByItself({ state: { mySiddurOpener: 'button' } })).toBe(false);
  });
});

/* ------------------------------------------------- ReaderPanel: what it does */

describe('ReaderPanel: closing and choosing', () => {
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

  test('× marks it seen for the visit and keeps the page', () => {
    const stub = stubPanel({ state: { mySiddurOpener: 'auto' } });
    panel.handleMySiddurClose.call(stub);
    expect(cookies.siddur_picker_seen).toBe('1');
    expect(stub.state.mySiddurOpener).toBeNull();
    expect(stub.props.openURL).not.toHaveBeenCalled();
  });

  test('choosing the open siddur saves the choice and does not navigate', () => {
    const stub = stubPanel();
    Sefaria.switchApi = jest.spyOn(Sefaria, '_ApiPromise');
    panel.applyMySiddurChoice.call(stub, 'sefard', 'Siddur Sefard');
    expect(cookies.siddur_nusach).toBe('sefard');
    expect(cookies.siddur_book).toBe('Siddur Sefard');
    expect(Sefaria._ApiPromise).not.toHaveBeenCalled();
    expect(stub.props.openURL).not.toHaveBeenCalled();
    Sefaria._ApiPromise.mockRestore();
  });

  test('choosing another siddur asks the switch endpoint with the visible ref and navigates in-app', async () => {
    const api = jest
      .spyOn(Sefaria, '_ApiPromise')
      .mockImplementation(() =>
        Promise.resolve({ ref: 'Siddur Edot HaMizrach, Weekday Mincha, Offerings', how: 'prayer' })
      );
    const onSwitched = jest.fn();
    const stub = stubPanel({ props: { onMySiddurSwitched: onSwitched } });
    panel.applyMySiddurChoice.call(stub, 'edot', 'Siddur Edot HaMizrach');
    await flush();
    const asked = new URL(api.mock.calls[0][0], 'https://www.sefaria.org');
    expect(asked.pathname).toBe('/api/siddur/switch');
    expect(asked.searchParams.get('ref')).toBe('Siddur Sefard, Weekday Mincha, Korbanot 3');
    expect(asked.searchParams.get('book')).toBe('Siddur Edot HaMizrach');
    const [url, replace] = stub.props.openURL.mock.calls[0];
    expect(url.startsWith('/Siddur_Edot_HaMizrach')).toBe(true);
    expect(url).toContain('ven=english|Sefaria_Community_Translation');
    expect(replace).toBe(true);
    expect(onSwitched.mock.calls).toEqual([['prayer']]);
    api.mockRestore();
  });

  test('the switch starts from the segment being read, while it is inside the visible section', () => {
    const at = (state) => panel.mySiddurRef.call(stubPanel({ state }));
    expect(at({})).toBe('Siddur Sefard, Weekday Mincha, Korbanot 3');
    expect(at({ highlightedRefs: [] })).toBe('Siddur Sefard, Weekday Mincha, Korbanot');
    expect(at({ highlightedRefs: ['Siddur Sefard, Weekday Mincha, Ashrei 2'] })).toBe(
      'Siddur Sefard, Weekday Mincha, Korbanot'
    );
    expect(at({ highlightedRefs: ['Siddur Sefard, Weekday Mincha, Korbanot Extra 1'] })).toBe(
      'Siddur Sefard, Weekday Mincha, Korbanot'
    );
  });

  test('a `book` result opens that book’s table of contents', async () => {
    const api = jest
      .spyOn(Sefaria, '_ApiPromise')
      .mockImplementation(() => Promise.resolve({ ref: 'Weekday Siddur Chabad', how: 'book' }));
    const stub = stubPanel();
    panel.applyMySiddurChoice.call(stub, 'chabad', 'Weekday Siddur Chabad');
    await flush();
    expect(stub.props.openURL).toHaveBeenCalledWith('/Weekday_Siddur_Chabad', true);
    api.mockRestore();
  });

  test('logged in: saves to the profile', () => {
    Sefaria._uid = 7;
    panel.applyMySiddurChoice.call(stubPanel(), 'sefard', 'Siddur Sefard');
    expect(Sefaria.editProfileAPI).toHaveBeenCalledWith({
      settings: { siddur: { nusach: 'sefard', book: 'Siddur Sefard' } },
    });
  });
});

describe('ReaderPanel: Save to my account, logged in', () => {
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
  const save = () => {
    Sefaria._uid = 7;
    const stub = stubPanel();
    stub.applyMySiddurChoice = panel.applyMySiddurChoice.bind(stub);
    panel.saveMySiddurChoice.call(stub, 'sefard', 'Siddur Sefard');
  };
  const note = () => window.localStorage.getItem('mySiddurMenuNote');
  beforeEach(() => window.localStorage.clear());

  test('the menu note ("Your siddur is saved") waits for the save to go through', async () => {
    let saved;
    Sefaria.editProfileAPI = jest.fn(() => new Promise((resolve) => (saved = resolve)));
    save();
    await flush();
    expect(note()).toBeNull();
    saved({ settings: {} });
    await flush();
    expect(note()).toBe('pending');
  });

  test.each([
    ['fails', () => Promise.reject('Internal Server Error')],
    ['is refused', () => Promise.resolve({ error: 'You must be logged in to update your profile.' })],
  ])('no note when the save %s', async (_, response) => {
    const logged = jest.spyOn(console, 'error').mockImplementation(() => {});
    Sefaria.editProfileAPI = jest.fn(response);
    save();
    await flush();
    expect(note()).toBeNull();
    logged.mockRestore();
  });
});

describe('ReaderPanel: the login link', () => {
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
  // ReaderApp's in-app login page (tappable at once), opened with the whole chain.
  const loginNext = (stub) => {
    expect(stub.props.onMySiddurLogin).toHaveBeenCalledTimes(1);
    const url = new URL(stub.props.onMySiddurLogin.mock.calls[0][0], 'https://www.sefaria.org');
    expect(url.pathname).toBe('/login');
    const saveUrl = new URL(url.searchParams.get('next'), 'https://www.sefaria.org');
    expect(saveUrl.pathname).toBe('/api/siddur/save-choice');
    return saveUrl.searchParams;
  };

  test('same siddur: next is the current page; the sheet stays up, leaving', () => {
    const current = jest
      .spyOn(Sefaria.util, 'currentPath')
      .mockImplementation(() => '/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3');
    const stub = stubPanel({ state: { mySiddurOpener: 'auto' } });
    panel.loginWithMySiddurChoice.call(stub, 'sefard', 'Siddur Sefard');
    const params = loginNext(stub);
    expect(params.get('nusach')).toBe('sefard');
    expect(params.get('book')).toBe('Siddur Sefard');
    expect(params.get('next')).toBe('/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3');
    // No flash of the siddur on the way out.
    expect(stub.state.mySiddurOpener).toBe('auto');
    expect(stub.state.mySiddurLeaving).toBe(true);
    current.mockRestore();
  });

  test('another siddur: next is the switched ref, Koren semicolon included', async () => {
    const api = jest
      .spyOn(Sefaria, '_ApiPromise')
      .mockImplementation(() =>
        Promise.resolve({ ref: 'The Koren Shalem Siddur; Ashkenaz, Weekdays, Minha for Weekdays', how: 'prayer' })
      );
    const stub = stubPanel({ state: { mySiddurOpener: 'auto' } });
    panel.loginWithMySiddurChoice.call(stub, 'ashkenaz', 'The Koren Shalem Siddur; Ashkenaz');
    expect(stub.state.mySiddurOpener).toBe('auto');
    expect(stub.state.mySiddurLeaving).toBe(true);
    await flush();
    const params = loginNext(stub);
    expect(params.get('book')).toBe('The Koren Shalem Siddur; Ashkenaz');
    expect(params.get('next')).toContain('/The_Koren_Shalem_Siddur;_Ashkenaz');
    expect(stub.props.openURL).not.toHaveBeenCalled();
    api.mockRestore();
  });
});

/* --------------------------------------------------- the display menu's My Siddur line */

// The header's own My Siddur button is gone: on siddur pages a settings-2 button opens the display menu,
// whose My Siddur section names the open book's nusach and, when it has more than one, its siddur.
describe('ReaderPanel: Escape while My Siddur is open', () => {
  const escape = { keyCode: 27 };
  test('closes the sheet only: the panel stays', () => {
    const closePanel = jest.fn();
    panel.handleKeyPress.call(stubPanel({ state: { mySiddurOpener: 'auto' }, props: { closePanel } }), escape);
    expect(closePanel).not.toHaveBeenCalled();
  });
  test('with the sheet closed, Escape still closes the panel', () => {
    const closePanel = jest.fn();
    panel.handleKeyPress.call(stubPanel({ props: { closePanel } }), escape);
    expect(closePanel).toHaveBeenCalledTimes(1);
  });
});

describe('mySiddurLabel', () => {
  test("names the open book's nusach, and its siddur when the nusach has more than one", () => {
    expect(mySiddurLabel('sefard', 'Weekday Siddur Sefard Linear')).toBe('Sefard · Weekday Linear');
    expect(mySiddurLabel('edot', 'Siddur Edot HaMizrach')).toBe('Edot HaMizrach');
  });

  test('in the interface language', () => {
    Sefaria.interfaceLang = 'hebrew';
    expect(mySiddurLabel('chabad', 'Weekday Siddur Chabad')).toBe('חב"ד');
  });
});

describe('ReaderPanel: the header button', () => {
  const buttonNusach = (opts) => stubPanel(opts).mySiddurButtonNusach();

  test("shows on every siddur text page, with the book's nusach", () => {
    expect(buttonNusach()).toBe('sefard');
    expect(buttonNusach({ book: 'Siddur Ashkenaz' })).toBe('ashkenaz');
    expect(buttonNusach({ book: 'Weekday Siddur Chabad', state: { mode: 'TextAndConnections' } })).toBe('chabad');
  });

  test('shows whether or not a choice is saved', () => {
    Sefaria.siddurNusach = 'ashkenaz';
    Sefaria.siddurBook = 'Siddur Ashkenaz';
    Sefaria._uid = 7;
    expect(buttonNusach()).toBe('sefard');
  });

  test('stays after the sheet has been closed or a choice made', () => {
    cookies.siddur_picker_seen = '1';
    expect(buttonNusach({ state: { mySiddurDismissed: true } })).toBe('sefard');
  });

  test('not on a table of contents, nor any other page', () => {
    expect(buttonNusach({ state: { menuOpen: 'book toc' } })).toBeNull();
    expect(buttonNusach({ state: { mode: 'Menu', menuOpen: 'navigation' } })).toBeNull();
    expect(buttonNusach({ state: { mode: 'Connections' } })).toBeNull();
    expect(buttonNusach({ book: 'Rabbi Sacks on Siddur' })).toBeNull();
    expect(buttonNusach({ book: 'Genesis' })).toBeNull();
  });

  test('not with the flag off', () => {
    Sefaria.remoteConfig = {};
    expect(buttonNusach()).toBeNull();
  });

  test('opens the sheet from the button', () => {
    const stub = stubPanel({ state: { mySiddurDismissed: true } });
    stub.openMySiddurFromButton();
    expect(stub.state.mySiddurOpener).toBe('button');
  });

  test('the sheet it opens is preselected to the page, not to the saved choice', () => {
    Sefaria.siddurNusach = 'ashkenaz';
    Sefaria.siddurBook = 'Siddur Ashkenaz';
    expect(initialSelection('Weekday Siddur Sefard Linear')).toEqual({
      nusach: 'sefard',
      book: 'Weekday Siddur Sefard Linear',
    });
  });
});

/* ----------------------------------------------- two siddur panels side by side */

describe('ReaderPanel: two siddur panels open at once', () => {
  const { ReaderApp } = require('../ReaderApp.jsx');
  let container;
  const siteSettings = Sefaria._siteSettings;
  // The real panels' lifecycle, without rendering the text.
  class BarePanel extends ReaderPanel {
    render() {
      return <div data-opener={this.state.mySiddurOpener || ''} />;
    }
    currentBook() {
      return this.props.book;
    }
    conditionalSetTextData() {}
  }
  // The real ReaderApp, rendering only the two panels.
  class BareApp extends ReaderApp {
    componentDidMount() {
      this.setState({ pageCovers: {} }); // the page is known to be uncovered only after mount
    }
    componentDidUpdate() {}
    componentWillUnmount() {}
    render() {
      return ['Siddur Sefard', 'Siddur Ashkenaz'].map((book) => (
        <BarePanel
          key={book}
          ref={(p) => (this.panels = { ...this.panels, [book]: p })}
          book={book}
          initialState={{ mode: 'Text', menuOpen: null, refs: [book], settings: { language: 'english' } }}
          setCentralState={() => {}}
          multiPanel={true}
          pageCovered={this.isPageCovered()}
          claimMySiddur={this.claimMySiddur}
          onMySiddurChange={this.setMySiddurOpen}
        />
      ));
    }
  }
  const openers = () => [...container.querySelectorAll('[data-opener]')].map((el) => el.getAttribute('data-opener'));

  beforeEach(() => {
    Sefaria._siteSettings = { TORAH_SPECIFIC: true };
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    Sefaria._siteSettings = siteSettings;
  });

  test('My Siddur opens by itself in one of them only, and closing it does not open it in the other', () => {
    let app;
    act(() => {
      ReactDOM.render(
        <BareApp ref={(a) => (app = a)} initialPath="/Siddur_Sefard" initialSettings={{}} interfaceLang="english" />,
        container
      );
    });
    expect(openers()).toEqual(['auto', '']);
    expect(app.state.mySiddurOpen).toBe(true);
    act(() => app.panels['Siddur Sefard'].handleMySiddurClose());
    expect(openers()).toEqual(['', '']);
    expect(app.state.mySiddurOpen).toBe(false);
  });
});

/* ------------------------------------------------------------------ analytics */

describe('analytics', () => {
  let container;
  let h;
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
  const events = () =>
    global.gtag.mock.calls.map(([, name, { transport_type: _, ...fields }]) => ({ name, ...fields }));
  const named = (name) => events().filter((e) => e.name === name);
  const byTestId = (id) => document.querySelector(`[data-testid="${id}"]`);
  const click = (el) => act(() => void el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })));
  const key = (el, k) => act(() => void el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true })));
  const unmount = () => act(() => void ReactDOM.unmountComponentAtNode(container));
  const render = (props) => {
    h = { onSave: jest.fn(), onContinue: jest.fn(), onLogin: jest.fn(), onClose: jest.fn(unmount) };
    act(() => {
      ReactDOM.render(<MySiddurSheet currentBook="Siddur Sefard" loggedIn={true} {...h} {...props} />, container);
    });
  };

  beforeEach(() => {
    global.gtag = jest.fn();
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    unmount();
    container.remove();
    delete global.gtag;
  });

  test('the sheet is presented once, as a modal', () => {
    render();
    render();
    expect(events()).toEqual([
      {
        name: 'message_presented',
        project: 'my_siddur',
        message_name: 'siddur_picker',
        message_type: 'modal',
        message_view_id: expect.any(String),
      },
    ]);
  });

  test('every tap on an option is one click, and what gets selected on its own sends nothing', () => {
    render();
    const { message_view_id } = events()[0];
    click(byTestId('nusach-ashkenaz')); // also selects Koren
    click(byTestId(versionTestId('Siddur Ashkenaz')));
    click(byTestId('nusach-edot'));
    click(byTestId('nusach-chabad'));
    click(byTestId('nusach-sefard'));
    click(byTestId(versionTestId('Weekday Siddur Sefard Linear')));
    const clicks = named('message_clicked');
    expect(clicks[0]).toEqual({
      name: 'message_clicked',
      project: 'my_siddur',
      message_name: 'siddur_picker',
      message_view_id,
      element_type: 'radio_button',
      element_value: 'ashkenaz',
    });
    expect(clicks.map((e) => e.element_value)).toEqual([
      'ashkenaz',
      'ashkenaz_metsuda',
      'edot_hamizrach',
      'chabad',
      'sefard',
      'sefard_weekday_linear',
    ]);
    expect(named('message_dismissed')).toEqual([]);
  });

  test('values stay English in the Hebrew interface', () => {
    Sefaria.interfaceLang = 'hebrew';
    render();
    click(byTestId('nusach-edot'));
    expect(named('message_clicked')[0].element_value).toBe('edot_hamizrach');
  });

  test.each([
    ['my-siddur-save', 'save_to_my_account'],
    ['my-siddur-continue', 'continue_without_saving'],
  ])('%s is a click that ends the sheet', (testId, value) => {
    render();
    click(byTestId(testId));
    unmount();
    expect(named('message_clicked')).toEqual([
      expect.objectContaining({ element_type: 'button', element_value: value }),
    ]);
    const [dismissed] = named('message_dismissed');
    expect(dismissed).toEqual({
      name: 'message_dismissed',
      project: 'my_siddur',
      message_name: 'siddur_picker',
      message_view_id: events()[0].message_view_id,
      exit: value,
    });
  });

  test.each([
    ['close_button', () => click(byTestId('my-siddur-close'))],
    ['background_clicked', () => click(document.querySelector('.mySiddurOverlay'))],
    ['escape_key', () => key(byTestId('my-siddur-sheet'), 'Escape')],
    ['escape_key', () => key(document.body, 'Escape')],
    ['navigated', () => unmount()],
    ['page_closed', () => act(() => void window.dispatchEvent(new Event('pagehide')))],
  ])('exit = %s, also after tapping an option', (exit, leave) => {
    render();
    click(byTestId('nusach-edot'));
    leave();
    unmount();
    expect(named('message_dismissed').map((e) => e.exit)).toEqual([exit]);
    expect(named('message_clicked')).toHaveLength(1);
  });

  test('the preferences button and Change are clicks in the reader', () => {
    trackPreferencesOpened();
    trackChangeSiddur();
    expect(named('element_clicked')).toEqual([
      {
        name: 'element_clicked',
        flow: 'reader',
        element_type: 'icon',
        element_value: 'preferences',
        item_type: 'menu',
        item_id: 'preferences_menu',
      },
      {
        name: 'element_clicked',
        flow: 'reader',
        element_type: 'button',
        element_value: 'change_siddur',
        item_type: 'setting',
        item_id: 'my_siddur',
      },
    ]);
  });

  const save = async (answer) => {
    Sefaria._uid = 7;
    Sefaria.editProfileAPI = jest.fn(() => answer);
    const stub = stubPanel();
    stub.applyMySiddurChoice = panel.applyMySiddurChoice.bind(stub);
    panel.saveMySiddurChoice.call(stub, 'sefard', 'Siddur Sefard');
    expect(named('action_completed')).toEqual([]); // only once the server answers
    await flush();
    return named('action_completed');
  };
  const saved = { name: 'action_completed', flow: 'my_siddur', action: 'siddur_saved', item_type: 'book' };

  test('a save that worked', async () => {
    expect(await save(Promise.resolve({ slug: 'x' }))).toEqual([
      { ...saved, item_id: 'Siddur Sefard', status: 'success' },
    ]);
  });

  test.each([
    ['http_500', () => Promise.reject(Object.assign(new Error('x'), { status: 500 }))],
    ['network_error', () => Promise.reject(Object.assign(new Error('error'), { status: 0 }))],
    ['unknown', () => Promise.reject(new Error('x'))],
    ['unknown', () => Promise.resolve({ error: 'You must be logged in to update your profile.' })],
  ])('a save that failed: %s', async (error, answer) => {
    expect(await save(answer())).toEqual([{ ...saved, item_id: 'Siddur Sefard', status: 'failure', error }]);
  });

  test('Continue without saving never reports a save', async () => {
    const stub = stubPanel();
    stub.applyMySiddurChoice = panel.applyMySiddurChoice.bind(stub);
    panel.continueWithoutSaving.call(stub, 'sefard', 'Siddur Sefard');
    Sefaria._uid = 7;
    panel.continueWithoutSaving.call(stub, 'sefard', 'Siddur Sefard');
    await flush();
    expect(named('action_completed')).toEqual([]);
  });
});
