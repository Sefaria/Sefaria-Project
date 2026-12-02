/**
 * The /siddur page: nusach choice, the five starter links, the login line and "All siddurim".
 */
jest.mock('../Misc', () => {
  const Sefaria = require('../sefaria/sefaria').default;
  return {
    __esModule: true,
    InterfaceText: ({ text, children }) =>
      text ? text[Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en'] : Sefaria._(children),
  };
});

import React from 'react';
import ReactDOM from 'react-dom';
import ReactDOMServer from 'react-dom/server';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import $ from '../sefaria/sefariaJquery';
import SiddurPage, { siddurBooks } from '../SiddurPage';
import { NUSACH_KEYS, bookForNusach } from '../sefaria/siddur';

const SIDDUR_TOC = [
  {
    category: 'Liturgy',
    contents: [
      {
        category: 'Siddur',
        contents: [
          { title: 'Siddur Ashkenaz', heTitle: 'סידור אשכנז' },
          { title: 'Siddur Sefard', heTitle: 'סידור ספרד', nusach: 'sefard' },
          { category: 'Linear', contents: [{ title: 'Weekday Siddur Sefard Linear', heTitle: 'סידור ספרד לינארי' }] },
        ],
      },
    ],
  },
];

let container = null;
const saved = {};
// ReaderApp's generic link handler (handleInAppLinkClick) is a React onClick on an ancestor div.
const appLinkHandler = jest.fn();
const mount = (props = {}) => {
  container = document.createElement('div');
  document.body.appendChild(container);
  act(() => {
    ReactDOM.render(
      <div onClick={appLinkHandler}>
        <SiddurPage {...props} />
      </div>,
      container
    );
  });
};
const links = () => [...container.querySelectorAll('.siddurStarterLink')].map((a) => a.getAttribute('href'));
const selected = () => container.querySelector('.siddurNusachOption.selected').getAttribute('data-anl-text');

beforeEach(() => {
  ['toc', 'booksDict', 'virtualBooks', 'siddurNusach', 'countryCode', '_uid', 'interfaceLang'].forEach(
    (k) => (saved[k] = Sefaria[k])
  );
  Sefaria.interfaceLang = 'english';
  Sefaria.toc = SIDDUR_TOC;
  Sefaria.booksDict = Object.fromEntries(NUSACH_KEYS.map((n) => [bookForNusach(n), 1]));
  Sefaria.virtualBooks = [];
  Sefaria.siddurNusach = null;
  Sefaria.countryCode = 'us';
  Sefaria._uid = null;
  $.cookie = jest.fn();
  Sefaria.editProfileAPI = jest.fn(() => Promise.resolve());
});
afterEach(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
  if (container) {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    container = null;
  }
});

describe('SiddurPage', () => {
  test('server-renders the five links for the reader’s nusach', () => {
    Sefaria.siddurNusach = 'sefard';
    const html = ReactDOMServer.renderToString(<SiddurPage />);
    [
      'Weekday_Shacharit,_Morning_Blessings',
      'Weekday_Mincha,_Korbanot',
      'Weekday_Maariv,_The_Shema',
      'Birchat_HaMazon,_Birchat_HaMazon',
      'Blessings,_Traveler&#x27;s_Prayer',
    ].forEach((path) => expect(html).toContain(`href="/Siddur_Sefard,_${path}"`));
    expect(html.match(/class="siddurStarterLink"/g)).toHaveLength(5);
  });

  test('shows the title, the four nusachim with the saved one marked, and its links in order', () => {
    Sefaria.siddurNusach = 'chabad';
    mount();
    expect(container.querySelector('h1').textContent).toBe('Siddur');
    expect([...container.querySelectorAll('.siddurNusachOption')].map((b) => b.textContent)).toEqual([
      'Ashkenaz',
      'Sefard',
      'Edot HaMizrach',
      'Chabad (Nusach Ari)',
    ]);
    expect(selected()).toBe('chabad');
    expect(links()).toEqual([
      '/Weekday_Siddur_Chabad,_Shacharit,_Upon_Arising',
      '/Weekday_Siddur_Chabad,_Mincha,_Korbanot',
      '/Weekday_Siddur_Chabad,_Maariv',
      '/Weekday_Siddur_Chabad,_Blessings,_Birkat_HaMazon',
      "/Weekday_Siddur_Chabad,_Blessings,_The_Travelers'_Prayer",
    ]);
    expect([...container.querySelectorAll('.siddurStarterLink')].map((a) => a.textContent)).toEqual([
      'Shacharit',
      'Mincha',
      'Maariv',
      'Birkat HaMazon',
      'Tefilat HaDerech',
    ]);
  });

  test('with no nusach known, shows the country default selected but does not save it', () => {
    Sefaria.countryCode = 'il';
    mount();
    expect(selected()).toBe('edot');
    expect(links()[1]).toBe(
      '/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Offerings?ven=english|Sefaria_Community_Translation'
    );
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBeNull();
  });

  test('choosing a nusach saves it and switches the links', () => {
    mount();
    act(() => {
      container.querySelector('.siddurNusachOption[data-anl-text="sefard"]').click();
    });
    expect($.cookie).toHaveBeenCalledWith('siddur_nusach', 'sefard', { path: '/' });
    expect(Sefaria.siddurNusach).toBe('sefard');
    expect(selected()).toBe('sefard');
    expect(links()[0]).toBe('/Siddur_Sefard,_Weekday_Shacharit,_Morning_Blessings');
  });

  test('anonymous: a login line whose next saves the nusach, through the auth page', () => {
    const onAuthNavigate = jest.fn();
    Sefaria.siddurNusach = 'sefard';
    mount({ onAuthNavigate });
    const link = container.querySelector('.siddurLoginLine a');
    expect(link.closest('[data-signup-source]').getAttribute('data-signup-source')).toBe('siddur_home');
    const expected = '/login?next=' + encodeURIComponent('/api/siddur/save-nusach?nusach=sefard&next=%2Fsiddur');
    expect(link.getAttribute('href')).toBe(expected);
    appLinkHandler.mockClear();
    act(() => {
      link.click();
    });
    expect(onAuthNavigate).toHaveBeenCalledWith(expected, 'siddur_home');
    expect(appLinkHandler).not.toHaveBeenCalled();
  });

  test('logged in: no login line', () => {
    Sefaria._uid = 7;
    mount();
    expect(container.querySelector('.siddurLoginLine')).toBeNull();
  });

  test('"All siddurim" lists every book under Liturgy › Siddur from the TOC', () => {
    expect(siddurBooks().map((b) => b.title)).toEqual([
      'Siddur Ashkenaz',
      'Siddur Sefard',
      'Weekday Siddur Sefard Linear',
    ]);
    mount();
    expect([...container.querySelectorAll('.siddurAllBooks a')].map((a) => a.getAttribute('href'))).toEqual([
      '/Siddur_Ashkenaz',
      '/Siddur_Sefard',
      '/Weekday_Siddur_Sefard_Linear',
    ]);
  });
});
