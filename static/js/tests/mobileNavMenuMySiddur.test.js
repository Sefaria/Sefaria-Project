/**
 * The mobile menu's My Siddur item, under Texts: only for a logged-in reader who saved a siddur in the
 * My Siddur sheet, opening that siddur at its first section.
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    LIBRARY_MODULE: 'library',
    VOICES_MODULE: 'voices',
    _: (k) => k,
    _v: ({ en }) => en,
    _uid: null,
    interfaceLang: 'english',
    _siteSettings: { HELP_CENTER_URLS: { EN_US: '/help', HE: '/help' } },
    getLogoutUrl: () => '/logout',
    normRef: (ref) => ref.replace(/ /g, '_'),
  },
}));
jest.mock('../sefaria/util', () => ({ __esModule: true, default: { handleKeyboardClick: () => {} } }));
jest.mock('../HeaderAutocomplete', () => ({ HeaderAutocomplete: () => null }));
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));
jest.mock('../common/Button', () => ({ __esModule: true, default: ({ children }) => children }));
jest.mock('../common/DropdownMenu', () => ({ NextRedirectAnchor: ({ children }) => children }));
jest.mock('../Misc', () => ({
  InterfaceText: ({ children }) => children,
  DonateLink: ({ children }) => children,
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import { MobileNavMenu } from '../Header';

const SIDDUR_BOOKS = {
  nusachim: [
    {
      key: 'sefard',
      names: { en: 'Sefard', he: 'ספרד' },
      books: [{ title: 'Siddur Sefard', nickname: { en: 'Siddur Sefard', he: 'סידור ספרד' } }],
    },
  ],
};

describe('MobileNavMenu My Siddur item', () => {
  let container;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    Object.assign(Sefaria, {
      _uid: 7,
      multiPanel: false,
      remoteConfig: { siddur_personalization: true },
      siddurBooks: SIDDUR_BOOKS,
      siddurNusach: 'sefard',
      siddurBook: 'Siddur Sefard',
      getIndexDetails: jest.fn(() => Promise.resolve({ firstSectionRef: 'Siddur Sefard, Upon Arising, Modeh Ani' })),
    });
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  });

  const render = async (props = {}) => {
    await act(async () => {
      ReactDOM.render(
        <MobileNavMenu visible={true} module="library" openURL={() => {}} close={() => {}} {...props} />,
        container
      );
    });
  };
  const mySiddur = () => container.querySelector('[data-testid="my-siddur-menu-link"]');
  const texts = () => container.querySelector('a.textsPageLink');

  it('sits under Texts, with the book-bookmark icon', async () => {
    await render();
    const labels = [...container.querySelectorAll('a')].map((a) => a.textContent);
    expect(labels.indexOf('my_siddur.title')).toBe(labels.indexOf('header.texts') + 1);
    expect(mySiddur().querySelector('img').getAttribute('src')).toBe('/static/icons/book-bookmark.svg');
  });

  it('opens the saved siddur at its first section', async () => {
    await render();
    expect(mySiddur().getAttribute('href')).toBe('/Siddur_Sefard,_Upon_Arising,_Modeh_Ani');
    expect(Sefaria.getIndexDetails).toHaveBeenCalledWith('Siddur Sefard');
    expect(texts().getAttribute('href')).toBe('/texts');
  });

  it("opens the siddur's table of contents until its first section is known", async () => {
    Sefaria.getIndexDetails = jest.fn(() => new Promise(() => {}));
    await render();
    expect(mySiddur().getAttribute('href')).toBe('/Siddur_Sefard');
  });

  it('looks the first section up only once the menu is open', async () => {
    await render({ visible: false });
    expect(Sefaria.getIndexDetails).not.toHaveBeenCalled();
    await render({ visible: true });
    expect(Sefaria.getIndexDetails).toHaveBeenCalledTimes(1);
  });

  it('closes the menu when My Siddur is tapped', async () => {
    const close = jest.fn();
    await render({ close });
    act(() => {
      mySiddur().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    });
    expect(close).toHaveBeenCalled();
  });

  it.each([
    ['logged out, even with a choice kept for the visit', { _uid: null }],
    ['logged in, never saved', { siddurNusach: null, siddurBook: null }],
    ['siddur_personalization off', { remoteConfig: {} }],
    ['on desktop, in a narrow window', { multiPanel: true }],
  ])('is absent when %s', async (_, state) => {
    Object.assign(Sefaria, state);
    await render();
    expect(mySiddur()).toBeNull();
    expect(texts()).not.toBeNull();
    expect(Sefaria.getIndexDetails).not.toHaveBeenCalled();
  });

  it('reports the click, then closes the menu', async () => {
    global.gtag = jest.fn();
    const close = jest.fn();
    await render({ close });
    act(() => {
      mySiddur().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    });
    expect(global.gtag.mock.calls.map(([, name, { transport_type: _, ...fields }]) => [name, fields])).toEqual([
      ['nav_clicked', { nav_location: 'mobile_menu', item_type: 'page', item_id: 'my_siddur' }],
    ]);
    expect(close).toHaveBeenCalledTimes(1);
    delete global.gtag;
  });
});
