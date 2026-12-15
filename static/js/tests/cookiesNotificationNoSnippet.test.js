/* Testing done using Jest */
// Googlebot renders the page without cookies, so it always sees the cookie banner. The banner is
// marked data-nosnippet so Google leaves its text out of search result snippets (sc-48451).
jest.mock('react-image-crop/dist/ReactCrop.css', () => ({}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import { CookiesNotification } from '../Misc';

describe('CookiesNotification', function () {
  let container, inBrowser;

  beforeEach(() => {
    inBrowser = Sefaria._inBrowser;
    Sefaria._inBrowser = true;
    // The privacy-policy link needs the site's domains, which this test has no use for
    jest.spyOn(Sefaria.util, 'fullURL').mockReturnValue('/privacy-policy');
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    Sefaria._inBrowser = inBrowser;
    jest.restoreAllMocks();
  });

  it('marks the banner data-nosnippet from its first render', function () {
    act(() => {
      ReactDOM.render(<CookiesNotification />, container);
    });
    const banner = container.querySelector('.cookiesNotification');
    expect(banner).not.toBeNull();
    // Google honours data-nosnippet only on div, span and section elements
    expect(banner.tagName).toBe('DIV');
    expect(banner.hasAttribute('data-nosnippet')).toBe(true);
  });
});
