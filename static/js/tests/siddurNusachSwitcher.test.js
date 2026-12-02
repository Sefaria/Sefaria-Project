/**
 * The nusach switcher and the "Read this in X" offer in the reader header, and the ReaderPanel
 * methods behind them (called on the prototype with a stub `this`).
 */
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
import { SiddurNusachSwitcher, SiddurNusachOffer } from '../SiddurNusachSwitcher';
import { NUSACH_KEYS, bookForNusach } from '../sefaria/siddur';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const panel = require('../ReaderPanel').default.prototype;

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
  NUSACH_KEYS.forEach((n) => (Sefaria._index[bookForNusach(n)] = { title: bookForNusach(n), nusach: n }));
  cookies = {};
  $.cookie = jest.fn((k, v) => (v === undefined ? cookies[k] : (cookies[k] = v)));
  Sefaria.editProfileAPI = jest.fn(() => Promise.resolve());
});
afterEach(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
});

const stubPanel = ({ book = 'Siddur Sefard', ref = 'Siddur Sefard, Weekday Mincha, Amidah', state = {} } = {}) => {
  const stub = {
    state: { mode: 'Text', currentlyVisibleRef: ref, refs: [ref], siddurOfferDismissedFor: null, ...state },
    props: { openURL: jest.fn(), onAuthNavigate: jest.fn() },
    currentBook: () => book,
    currentRef: () => ref,
    setState: jest.fn((update) => Object.assign(stub.state, update)),
    forceUpdate: jest.fn(),
  };
  stub.openInNusach = panel.openInNusach.bind(stub);
  stub.handleSiddurSwitch = panel.handleSiddurSwitch.bind(stub);
  return stub;
};
const controls = (stub) => panel.siddurHeaderControls.call(stub);

describe('siddurHeaderControls: where the switcher shows', () => {
  test('on a siddur with a nusach, with the flag on', () => {
    expect(controls(stubPanel()).bookNusach).toBe('sefard');
  });

  test.each([
    ['the flag is off', () => (Sefaria.remoteConfig = {}), {}],
    [
      'the book has no nusach',
      () => (Sefaria._index['Siddur Ashkenaz'] = { title: 'Siddur Ashkenaz' }),
      { book: 'Siddur Ashkenaz' },
    ],
    ['the book is not a siddur', null, { book: 'Genesis' }],
    ['the panel is a sheet', null, { state: { mode: 'Sheet' } }],
  ])('not when %s', (_, setup, args) => {
    setup && setup();
    expect(controls(stubPanel(args))).toBeNull();
  });
});

describe('switching', () => {
  test('to another nusach saves it and opens the same starter link in that book', () => {
    const stub = stubPanel();
    stub.handleSiddurSwitch('edot');
    expect(Sefaria.siddurNusach).toBe('edot');
    expect($.cookie).toHaveBeenCalledWith('siddur_nusach', 'edot', { path: '/' });
    expect(stub.props.openURL).toHaveBeenCalledWith(
      '/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Offerings?ven=english|Sefaria_Community_Translation',
      true
    );
  });

  test('from an unrelated section opens the other book’s table of contents', () => {
    const stub = stubPanel({ ref: 'Siddur Sefard, Shabbat Mincha, Amidah' });
    stub.handleSiddurSwitch('chabad');
    expect(stub.props.openURL).toHaveBeenCalledWith('/Weekday_Siddur_Chabad', true);
  });

  test('to the open book’s own nusach saves it and stays', () => {
    const stub = stubPanel();
    stub.handleSiddurSwitch('sefard');
    expect(Sefaria.siddurNusach).toBe('sefard');
    expect(stub.props.openURL).not.toHaveBeenCalled();
  });
});

describe('the offer', () => {
  test('shows when the reader’s nusach differs from the book’s', () => {
    Sefaria.siddurNusach = 'ashkenaz';
    expect(controls(stubPanel()).offerNusach).toBe('ashkenaz');
  });

  test.each([
    ['no nusach is known', null],
    ['the nusach matches the book', 'sefard'],
  ])('not when %s', (_, nusach) => {
    Sefaria.siddurNusach = nusach;
    expect(controls(stubPanel()).offerNusach).toBeNull();
  });

  test('taking it opens the passage in the reader’s nusach without changing the saved one', () => {
    Sefaria.siddurNusach = 'chabad';
    const stub = stubPanel();
    controls(stub).onTakeOffer();
    expect(stub.props.openURL).toHaveBeenCalledWith('/Weekday_Siddur_Chabad,_Mincha,_Korbanot', true);
    expect(Sefaria.siddurNusach).toBe('chabad');
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.editProfileAPI).not.toHaveBeenCalled();
  });

  test('dismissing it hides it for that book only', () => {
    Sefaria.siddurNusach = 'chabad';
    const stub = stubPanel();
    controls(stub).onDismissOffer();
    expect(controls(stub).offerNusach).toBeNull();
    expect(
      controls(stubPanel({ book: 'Siddur Edot HaMizrach', ref: 'Siddur Edot HaMizrach, Post Meal Blessing' }))
        .offerNusach
    ).toBe('chabad');
  });
});

describe('SiddurNusachSwitcher', () => {
  let container;
  const appLinkHandler = jest.fn();
  const mount = (props) => {
    container = document.createElement('div');
    document.body.appendChild(container);
    act(() => {
      ReactDOM.render(
        <div onClick={appLinkHandler}>
          <SiddurNusachSwitcher bookNusach="sefard" onSwitch={jest.fn()} {...props} />
        </div>,
        container
      );
    });
  };
  const openList = () =>
    act(() => {
      container.querySelector('.siddurNusachSwitcherButton').click();
    });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    appLinkHandler.mockClear();
  });

  test('shows the open book’s nusach and opens a list of the four', () => {
    mount();
    expect(container.querySelector('.siddurNusachSwitcherButton').textContent).toContain('Sefard');
    expect(container.querySelector('.siddurNusachSwitcherList')).toBeNull();
    openList();
    expect(
      [...container.querySelectorAll('.siddurNusachSwitcherItem')].map((b) => b.getAttribute('data-anl-text'))
    ).toEqual(NUSACH_KEYS);
    expect(container.querySelector('.siddurNusachSwitcherItem.current').getAttribute('data-anl-text')).toBe('sefard');
  });

  test('picking one hands it on and closes the list', () => {
    const onSwitch = jest.fn();
    mount({ onSwitch });
    openList();
    act(() => {
      container.querySelector('.siddurNusachSwitcherItem[data-anl-text="edot"]').click();
    });
    expect(onSwitch).toHaveBeenCalledWith('edot');
    expect(container.querySelector('.siddurNusachSwitcherList')).toBeNull();
  });

  test('after a choice without login, a quiet "Log in to keep it" through the save view', () => {
    Sefaria.siddurNusach = 'edot';
    const onAuthNavigate = jest.fn();
    mount({ onAuthNavigate });
    openList();
    appLinkHandler.mockClear(); // opening the list was an ordinary click
    const link = container.querySelector('.siddurNusachSwitcherLogin a');
    expect(link.closest('[data-signup-source]').getAttribute('data-signup-source')).toBe('nusach_picker');
    expect(decodeURIComponent(link.getAttribute('href'))).toContain(
      '/login?next=/api/siddur/save-nusach?nusach=edot&next='
    );
    act(() => {
      link.click();
    });
    expect(onAuthNavigate).toHaveBeenCalledWith(link.getAttribute('href'), 'nusach_picker');
    expect(appLinkHandler).not.toHaveBeenCalled();
  });

  test('no login link before a choice, or when logged in', () => {
    mount();
    openList();
    expect(container.querySelector('.siddurNusachSwitcherLogin')).toBeNull();
    ReactDOM.unmountComponentAtNode(container);
    Sefaria._uid = 4;
    Sefaria.siddurNusach = 'edot';
    mount();
    openList();
    expect(container.querySelector('.siddurNusachSwitcherLogin')).toBeNull();
  });
});

describe('SiddurNusachOffer', () => {
  test('reads "Your nusach is X. Read this in X", takes and dismisses', () => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    const onTake = jest.fn();
    const onDismiss = jest.fn();
    act(() => {
      ReactDOM.render(<SiddurNusachOffer nusach="ashkenaz" onTake={onTake} onDismiss={onDismiss} />, container);
    });
    expect(container.querySelector('.siddurNusachOfferTake').textContent).toBe(
      'Your nusach is Ashkenaz. Read this in Ashkenaz'
    );
    act(() => {
      container.querySelector('.siddurNusachOfferTake').click();
    });
    act(() => {
      container.querySelector('.siddurNusachOfferDismiss').click();
    });
    expect(onTake).toHaveBeenCalledTimes(1);
    expect(onDismiss).toHaveBeenCalledTimes(1);
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  });
});
