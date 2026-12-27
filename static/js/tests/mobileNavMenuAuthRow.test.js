/**
 * The mobile menu's Sign up • Log in row: logged-out users get it at the top of the menu,
 * right under search; logged-in users get Log out as the last item instead.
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
    getLogoutUrl: () => '/logout',
    _siteSettings: { HELP_CENTER_URLS: { EN_US: '/help', HE: '/help' } },
  },
}));
jest.mock('../sefaria/util', () => ({ __esModule: true, default: { handleKeyboardClick: () => {} } }));
jest.mock('../HeaderAutocomplete', () => ({ HeaderAutocomplete: () => null }));
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));
jest.mock('../common/Button', () => ({ __esModule: true, default: ({ children }) => children ?? null }));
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

describe('MobileNavMenu Sign up • Log in row', () => {
  let container;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    Sefaria._uid = null;
  });

  const render = (props) =>
    act(() => {
      ReactDOM.render(
        <MobileNavMenu visible={true} module="library" openURL={() => {}} close={() => {}} {...props} />,
        container
      );
    });
  const row = () => container.querySelector('.mobileAuthRow');
  const links = () => [...row().querySelectorAll('a')];

  describe.each(['library', 'voices'])('logged out, %s module', (module) => {
    it('sits directly under the search line', () => {
      render({ module });
      expect(container.querySelector('.searchLine').nextElementSibling).toBe(row());
    });

    it('shows Sign up first, then Log in, with a hidden • between them', () => {
      render({ module });
      expect(links().map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
        ['common.sign_up', '/register'],
        ['auth.log_in_link', '/login'],
      ]);
      const separator = row().querySelector('.mobileAuthRowSeparator');
      expect(separator.textContent).toBe('•');
      expect(separator.getAttribute('aria-hidden')).toBe('true');
    });

    it('has no other Sign up / Log in links and no Log out', () => {
      render({ module });
      const authLinks = [...container.querySelectorAll('a[href="/register"], a[href="/login"]')];
      expect(authLinks).toEqual(links());
      expect(container.querySelector('a.logout')).toBeNull();
    });
  });

  it.each([
    ['Sign up', 0, '/register'],
    ['Log in', 1, '/login'],
  ])('%s opens %s in the app with the nav_bar source and closes the menu', (_, index, path) => {
    const openURL = jest.fn();
    const close = jest.fn();
    render({ openURL, close });

    const click = new MouseEvent('click', { bubbles: true, cancelable: true });
    act(() => {
      links()[index].dispatchEvent(click);
    });

    expect(openURL).toHaveBeenCalledWith(path, undefined, undefined, undefined, 'nav_bar');
    expect(close).toHaveBeenCalled();
    expect(click.defaultPrevented).toBe(true);
  });

  it('is not shown to logged-in users, who get Log out as the last menu item', () => {
    Sefaria._uid = 1;
    render({});
    expect(row()).toBeNull();
    const menuLinks = [...container.querySelectorAll('.mobileAccountLinks a')];
    expect(menuLinks[menuLinks.length - 1].className).toBe('logout');
  });
});
