/**
 * The mobile menu's "Texts • My Siddur" row: only for a logged-in reader who saved a siddur in the
 * My Siddur sheet, with My Siddur opening that siddur at its first section.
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

describe('MobileNavMenu Texts • My Siddur', () => {
  let container;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    Object.assign(Sefaria, {
      _uid: 7,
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

  it('opens the saved siddur at its first section, beside Texts', async () => {
    await render();
    const row = container.querySelector('.mobileTextsAndMySiddur');
    expect(row.textContent).toBe('header.texts•my_siddur.title');
    expect(row.querySelector('.separator').getAttribute('aria-hidden')).toBe('true');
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
  ])('shows Texts alone when %s', async (_, state) => {
    Object.assign(Sefaria, state);
    await render();
    expect(mySiddur()).toBeNull();
    expect(container.querySelector('.mobileTextsAndMySiddur')).toBeNull();
    expect(texts()).not.toBeNull();
    expect(Sefaria.getIndexDetails).not.toHaveBeenCalled();
  });
});
