/**
 * My Siddur: the sheet's layout, preselection and buttons (MySiddurSheet); when it opens by itself, what its
 * buttons do and the login link's `next` (MySiddur); and its analytics.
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
import { renderToString } from 'react-dom/server';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import $ from '../sefaria/sefariaJquery';
import MySiddur, { MySiddurMenuSection } from '../MySiddur';
import { PageCoverProvider, usePageCover } from '../context';
import MySiddurSheet, { initialSelection, mySiddurLabel, versionTestId } from '../MySiddurSheet';
import { trackChangeSiddur, trackPreferencesOpened } from '../mySiddurAnalytics';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const ReaderPanel = require('../ReaderPanel').default;

// The shape base_props sends as siddurBooks (sefaria/helper/siddur.py, siddur_books_prop).
const SIDDUR_BOOKS = {
  nusachim: [
    {
      key: 'ashkenaz',
      names: { en: 'Ashkenaz', he: 'אשכנז' },
      books: [
        { id: 'ashkenaz-koren', title: 'The Koren Shalem Siddur; Ashkenaz', nickname: { en: 'Koren', he: '' } },
        { id: 'ashkenaz-metsuda', title: 'Siddur Ashkenaz', nickname: { en: 'Metsuda', he: '' } },
      ],
    },
    {
      key: 'sefard',
      names: { en: 'Sefard', he: 'ספרד' },
      books: [
        { id: 'sefard-standard', title: 'Siddur Sefard', nickname: { en: 'Standard', he: '' } },
        {
          id: 'sefard-weekday-linear',
          title: 'Weekday Siddur Sefard Linear',
          nickname: { en: 'Weekday Linear', he: '' },
        },
        {
          id: 'sefard-shabbat-linear',
          title: 'Shabbat Siddur Sefard Linear',
          nickname: { en: 'Shabbat Linear', he: '' },
        },
      ],
    },
    {
      key: 'edot',
      names: { en: 'Edot HaMizrach', he: 'עדות המזרח' },
      books: [
        {
          id: 'edot-hamizrach',
          title: 'Siddur Edot HaMizrach',
          nickname: { en: '', he: '' },
          versions: { en: 'Sefaria Community Translation' },
        },
      ],
    },
    {
      key: 'chabad',
      names: { en: 'Chabad', he: 'חב"ד' },
      books: [{ id: 'chabad-weekday', title: 'Weekday Siddur Chabad', nickname: { en: '', he: '' } }],
    },
  ],
};
const OFFERED = SIDDUR_BOOKS.nusachim.flatMap((n) => n.books.map((b) => b.title));

const saved = {};
let cookies;
beforeEach(() => {
  [
    'siddurBooks',
    'siddurId',
    '_uid',
    'remoteConfig',
    'interfaceLang',
    'multiPanel',
    'booksDict',
    'virtualBooks',
  ].forEach((k) => (saved[k] = Sefaria[k]));
  Sefaria.siddurBooks = SIDDUR_BOOKS;
  Sefaria.interfaceLang = 'english';
  Sefaria.remoteConfig = { siddur_personalization: true };
  Sefaria.siddurId = null;
  Sefaria._uid = null;
  Sefaria.booksDict = Object.fromEntries(OFFERED.map((t) => [t, 1]));
  Sefaria.virtualBooks = [];
  OFFERED.forEach((title) => (Sefaria._index[title] = { title }));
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
    Sefaria._index['Siddur Ashkenaz'] = { title: 'Siddur Ashkenaz', heTitle: 'סידור אשכנז' };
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
    expect(h.onLogin).toHaveBeenCalledWith('Weekday Siddur Sefard Linear');
    click(byTestId('my-siddur-continue'));
    expect(h.onContinue).toHaveBeenCalledWith('Weekday Siddur Sefard Linear');
    expect(h.onSave).not.toHaveBeenCalled();
  });

  test('logged in: Save to my account saves; Continue without saving keeps nothing', () => {
    const h = render({ loggedIn: true });
    twoButtons();
    click(byTestId('my-siddur-save'));
    expect(h.onSave).toHaveBeenCalledWith('Siddur Sefard');
    click(byTestId('my-siddur-continue'));
    expect(h.onContinue).toHaveBeenCalledWith('Siddur Sefard');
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

  test('nothing when the server sent no siddurim', () => {
    Sefaria.siddurBooks = undefined;
    expect(initialSelection('Siddur Sefard')).toEqual({ nusach: null, book: null });
  });
});

/* ------------------------------------------------------- MySiddur in a panel */

const KORBANOT = 'Siddur Sefard, Weekday Mincha, Korbanot';
const flush = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));

/* Another overlay, such as the promo modal: covers the page while `covering`, and sees what else does. */
let seenByOther;
const Other = ({ covering }) => {
  seenByOther = usePageCover('modal', covering);
  return null;
};

describe('MySiddur', () => {
  let container;
  let props;
  let covered;
  const byTestId = (id) => document.querySelector(`[data-testid="${id}"]`);
  const sheet = () => byTestId('my-siddur-sheet');
  const click = (el) => act(() => el.click());
  const page = () => (
    <PageCoverProvider>
      <MySiddur {...props} />
      <Other covering={covered} />
    </PageCoverProvider>
  );
  /* A reader part-way through a Siddur Sefard passage, nothing covering the page. */
  const render = (update = {}) => {
    props = {
      book: 'Siddur Sefard',
      currentRef: `${KORBANOT} 3`,
      openURL: jest.fn(),
      onAuthNavigate: jest.fn(),
      ...props,
      ...update,
    };
    act(() => {
      ReactDOM.render(page(), container);
    });
  };
  const choose = (nusach, book) => {
    click(byTestId(`nusach-${nusach}`).querySelector('input'));
    if (book) click(byTestId(versionTestId(book)).querySelector('input'));
  };
  const lands = (result) => jest.spyOn(Sefaria, '_ApiPromise').mockImplementation(() => Promise.resolve(result));

  beforeEach(() => {
    props = {};
    covered = false;
    window.localStorage.clear();
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    jest.restoreAllMocks();
  });

  describe('when it opens by itself', () => {
    test('on a siddur text, with no choice, nothing covering, never closed', () => {
      render();
      expect(sheet()).not.toBeNull();
    });

    test('not where no siddur text is showing, and then on the first one', () => {
      render({ book: null });
      expect(sheet()).toBeNull();
      render({ book: 'Siddur Sefard' });
      expect(sheet()).not.toBeNull();
    });

    test('not when a choice is known', () => {
      Sefaria.siddurId = 'sefard-standard';
      render();
      expect(sheet()).toBeNull();
    });

    test('not once closed this visit', () => {
      cookies.siddur_picker_seen = '1';
      render();
      expect(sheet()).toBeNull();
    });

    test('not while something else covers the page; then once it is uncovered', () => {
      covered = true;
      render();
      expect(sheet()).toBeNull();
      covered = false;
      render();
      expect(sheet()).not.toBeNull();
    });

    test('not in the server render, where what covers the page is unknown', () => {
      jest.spyOn(console, 'error').mockImplementation(() => {}); // React: useLayoutEffect does nothing on the server
      props = { book: 'Siddur Sefard', openURL: jest.fn(), onAuthNavigate: jest.fn() };
      expect(renderToString(page())).toBe('');
    });
  });

  test('covers the page while it shows, so the promo modal waits, and lets go when it closes or its panel goes away', () => {
    render();
    expect(seenByOther).toBe(true);
    click(byTestId('my-siddur-close'));
    expect(seenByOther).toBe(false);
    act(() => {
      window.dispatchEvent(new Event('mysiddur-open'));
    });
    expect(seenByOther).toBe(true);
    act(() => {
      ReactDOM.render(
        <PageCoverProvider>
          {null}
          <Other covering={false} />
        </PageCoverProvider>,
        container
      );
    });
    expect(seenByOther).toBe(false);
  });

  test('× marks it seen for the visit, keeps the page, and it stays closed even without cookies', () => {
    render();
    click(byTestId('my-siddur-close'));
    expect(cookies.siddur_picker_seen).toBe('1');
    expect(props.openURL).not.toHaveBeenCalled();
    cookies = {};
    render({ book: 'Siddur Ashkenaz' });
    expect(sheet()).toBeNull();
  });

  test('Change in the display menu opens it, preselected to the page and not to the saved choice', () => {
    Sefaria.siddurId = 'ashkenaz-metsuda';
    render({ book: 'Weekday Siddur Sefard Linear' });
    expect(sheet()).toBeNull();
    const menu = document.createElement('div');
    document.body.appendChild(menu);
    const closeMenu = jest.fn();
    act(() => {
      ReactDOM.render(<MySiddurMenuSection book="Weekday Siddur Sefard Linear" closeMenu={closeMenu} />, menu);
    });
    expect(menu.querySelector('.mySiddurMenuValue').textContent).toBe('Sefard · Weekday Linear');
    act(() => {
      menu.querySelector('button').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(closeMenu).toHaveBeenCalled();
    expect(byTestId(versionTestId('Weekday Siddur Sefard Linear')).querySelector('input').checked).toBe(true);
    ReactDOM.unmountComponentAtNode(menu);
    menu.remove();
  });

  test('Escape closes the sheet only: it never reaches the panel, whose own Escape closes the panel', () => {
    const panelKey = jest.fn();
    act(() => {
      ReactDOM.render(
        <div onKeyDown={panelKey}>
          <button data-testid="in-panel" />
          <PageCoverProvider>
            <MySiddur book="Siddur Sefard" openURL={jest.fn()} onAuthNavigate={jest.fn()} />
          </PageCoverProvider>
        </div>,
        container
      );
    });
    const escapeOn = (el) =>
      act(() => {
        el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      });
    escapeOn(sheet());
    expect(sheet()).toBeNull();
    expect(panelKey).not.toHaveBeenCalled();
    act(() => {
      window.dispatchEvent(new Event('mysiddur-open'));
    });
    escapeOn(byTestId('in-panel')); // focus left in the panel
    expect(sheet()).toBeNull();
    expect(panelKey).not.toHaveBeenCalled();
    escapeOn(byTestId('in-panel')); // with the sheet closed, Escape is the panel's again
    expect(panelKey).toHaveBeenCalledTimes(1);
  });

  describe('choosing', () => {
    test('Continue on the open siddur keeps the choice for the visit and does not navigate', () => {
      const api = lands({});
      render();
      click(byTestId('my-siddur-continue'));
      expect(cookies.siddur_choice).toBe('sefard-standard');
      expect(sheet()).toBeNull();
      expect(api).not.toHaveBeenCalled();
      expect(props.openURL).not.toHaveBeenCalled();
    });

    test('Continue while logged in opens the chosen siddur and leaves the profile as it is', async () => {
      Sefaria._uid = 7;
      lands({ ref: 'Weekday Siddur Chabad, Mincha', how: 'prayer' });
      render();
      choose('chabad');
      click(byTestId('my-siddur-continue'));
      await flush();
      expect(Sefaria.editProfileAPI).not.toHaveBeenCalled();
      expect(Sefaria.siddurId).toBeNull();
      expect(cookies).toEqual({ siddur_picker_seen: '1' });
      expect(props.openURL).toHaveBeenCalledTimes(1);
    });

    test('another siddur: asks where the ref being read lands, navigates in-app, and announces it', async () => {
      const api = lands({ ref: 'Siddur Edot HaMizrach, Weekday Mincha, Offerings', how: 'prayer' });
      render();
      choose('edot');
      click(byTestId('my-siddur-continue'));
      expect(sheet()).toBeNull();
      await flush();
      const asked = new URL(api.mock.calls[0][0], 'https://www.sefaria.org');
      expect(asked.pathname).toBe('/api/siddur/switch');
      expect(asked.searchParams.get('ref')).toBe(`${KORBANOT} 3`);
      expect(asked.searchParams.get('book')).toBe('Siddur Edot HaMizrach');
      const [url, replace] = props.openURL.mock.calls[0];
      expect(url.startsWith('/Siddur_Edot_HaMizrach')).toBe(true);
      expect(url).toContain('ven=english|Sefaria_Community_Translation');
      expect(replace).toBe(true);
      expect(byTestId('my-siddur-switched').getAttribute('data-switch-how')).toBe('prayer');
    });

    test('a `book` result opens the table of contents, and is still announced there', async () => {
      lands({ ref: 'Weekday Siddur Chabad', how: 'book' });
      render();
      choose('chabad');
      click(byTestId('my-siddur-continue'));
      await flush();
      expect(props.openURL).toHaveBeenCalledWith('/Weekday_Siddur_Chabad', true);
      render({ book: null });
      expect(byTestId('my-siddur-switched').getAttribute('data-switch-how')).toBe('book');
    });

    test.each([
      ['fails', () => Promise.reject(new Error('offline'))],
      ['is refused', () => Promise.resolve({ error: 'no' })],
    ])('when the lookup %s, the reader stays where they are', async (_, answer) => {
      jest.spyOn(Sefaria, '_ApiPromise').mockImplementation(answer);
      render();
      choose('chabad');
      click(byTestId('my-siddur-continue'));
      await flush();
      expect(props.openURL).not.toHaveBeenCalled();
      expect(byTestId('my-siddur-switched')).toBeNull();
    });
  });

  describe('Save to my account, logged in', () => {
    const note = () => window.localStorage.getItem('mySiddurMenuNote');
    const save = () => {
      Sefaria._uid = 7;
      render();
      click(byTestId('my-siddur-save'));
    };

    test('saves to the profile, and the menu note ("Your siddur is saved") waits for the answer', async () => {
      let saved;
      Sefaria.editProfileAPI = jest.fn(() => new Promise((resolve) => (saved = resolve)));
      save();
      expect(Sefaria.editProfileAPI).toHaveBeenCalledWith({
        settings: { siddur: 'sefard-standard' },
      });
      expect(sheet()).toBeNull();
      await flush();
      expect(note()).toBeNull();
      saved({ settings: {} });
      await flush();
      expect(note()).toBe('pending');
    });

    test.each([
      ['fails', () => Promise.reject(new Error('Internal Server Error'))],
      ['is refused', () => Promise.resolve({ error: 'You must be logged in to update your profile.' })],
    ])('no note when the save %s', async (_, response) => {
      jest.spyOn(console, 'error').mockImplementation(() => {});
      Sefaria.editProfileAPI = jest.fn(response);
      save();
      await flush();
      expect(note()).toBeNull();
    });
  });

  describe('Save to my account, logged out', () => {
    // The in-app login page (tappable at once), opened with the whole chain and the panels closed.
    const loginNext = () => {
      expect(props.onAuthNavigate).toHaveBeenCalledTimes(1);
      const [path, source, view, options] = props.onAuthNavigate.mock.calls[0];
      expect([source, view, options]).toEqual(['siddur_picker', null, { closePanels: true }]);
      const url = new URL(path, 'https://www.sefaria.org');
      expect(url.pathname).toBe('/login');
      const saveUrl = new URL(url.searchParams.get('next'), 'https://www.sefaria.org');
      expect(saveUrl.pathname).toBe('/api/siddur/save-choice');
      return saveUrl.searchParams;
    };
    beforeEach(() => {
      jest.spyOn(Sefaria.util, 'currentPath').mockImplementation(() => '/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3');
    });

    test('same siddur: next is the current page; the sheet stays up, its buttons off', async () => {
      render();
      click(byTestId('my-siddur-save'));
      expect(byTestId('my-siddur-save').disabled).toBe(true); // no flash of the siddur on the way out
      await flush();
      const params = loginNext();
      expect(params.get('siddur')).toBe('sefard-standard');
      expect(params.get('next')).toBe('/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3');
      expect(cookies.siddur_choice).toBe('sefard-standard'); // what save-choice checks the link against
    });

    test('another siddur: next is where the reader lands in it, Koren semicolon included', async () => {
      lands({ ref: 'The Koren Shalem Siddur; Ashkenaz, Weekdays, Minha for Weekdays', how: 'prayer' });
      render();
      choose('ashkenaz');
      click(byTestId('my-siddur-save'));
      await flush();
      const params = loginNext();
      expect(params.get('siddur')).toBe('ashkenaz-koren');
      expect(params.get('next')).toContain('/The_Koren_Shalem_Siddur;_Ashkenaz');
      expect(props.openURL).not.toHaveBeenCalled();
    });

    test('when the lookup fails, login still opens, and leads back to the current page', async () => {
      jest.spyOn(Sefaria, '_ApiPromise').mockImplementation(() => Promise.reject(new Error('offline')));
      render();
      choose('chabad');
      click(byTestId('my-siddur-save'));
      await flush();
      expect(loginNext().get('next')).toBe('/Siddur_Sefard,_Weekday_Mincha,_Korbanot.3');
    });
  });
});

describe('ReaderPanel.refBeingRead: where a switch starts from', () => {
  const at = (state) =>
    ReaderPanel.prototype.refBeingRead.call({
      state: { currentlyVisibleRef: KORBANOT, highlightedRefs: [`${KORBANOT} 3`], ...state },
    });
  test('the segment being read, while it is inside the visible section; else the section', () => {
    expect(at({})).toBe(`${KORBANOT} 3`);
    expect(at({ highlightedRefs: [] })).toBe(KORBANOT);
    expect(at({ highlightedRefs: ['Siddur Sefard, Weekday Mincha, Ashrei 2'] })).toBe(KORBANOT);
    expect(at({ highlightedRefs: [`${KORBANOT} Extra 1`] })).toBe(KORBANOT);
  });
});

describe('mySiddurLabel', () => {
  test("names the open book's nusach, and its siddur when the nusach has more than one", () => {
    expect(mySiddurLabel('Weekday Siddur Sefard Linear')).toBe('Sefard · Weekday Linear');
    expect(mySiddurLabel('Siddur Edot HaMizrach')).toBe('Edot HaMizrach');
  });

  test('in the interface language', () => {
    Sefaria.interfaceLang = 'hebrew';
    expect(mySiddurLabel('Weekday Siddur Chabad')).toBe('חב"ד');
  });
});

/* ------------------------------------------------------------------ analytics */

describe('analytics', () => {
  let container;
  let h;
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

  const renderPanel = () =>
    act(() => {
      ReactDOM.render(
        <PageCoverProvider>
          <MySiddur book="Siddur Sefard" openURL={jest.fn()} onAuthNavigate={jest.fn()} />
        </PageCoverProvider>,
        container
      );
    });
  const save = async (answer) => {
    Sefaria._uid = 7;
    Sefaria.editProfileAPI = jest.fn(() => answer);
    renderPanel();
    click(byTestId('my-siddur-save'));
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

  test.each([null, 7])('Continue without saving never reports a save (uid %s)', async (uid) => {
    Sefaria._uid = uid;
    renderPanel();
    click(byTestId('my-siddur-continue'));
    await flush();
    expect(named('action_completed')).toEqual([]);
  });
});
