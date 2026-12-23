/**
 * Overlays that cover the page take turns (PageCoverProvider and usePageCover in context.js): the promo modal
 * (InterruptingMessage) and My Siddur's sheet. While My Siddur is open the promo is held back, and shows once it
 * closes. The cookie notice is not a cover: My Siddur opens over it.
 */
function mockStubModule(overrides = {}) {
  return new Proxy(overrides, {
    get: (target, prop) => (prop === '__esModule' ? true : prop in target ? target[prop] : () => null),
  });
}
jest.mock('../ImageCropper', () => mockStubModule());
jest.mock('json-edit-react', () => mockStubModule());
jest.mock('react-simple-wysiwyg', () => mockStubModule({ createButton: () => () => null }));
jest.mock('react-image-crop/dist/ReactCrop.css', () => ({}));
jest.mock('../sefaria/strapiSelection', () => ({
  ...jest.requireActual('../sefaria/strapiSelection'),
  isEligible: () => true,
  isPathExcluded: () => false,
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import { InterruptingMessage } from '../Misc';
import { PageCoverProvider, StrapiDataContext, usePageCover } from '../context';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const { ReaderApp } = require('../ReaderApp.jsx');

/* An overlay that records what it is told about the others on each render. */
const Overlay = ({ source, covering, seen }) => {
  seen.push(usePageCover(source, covering));
  return null;
};
const last = (list) => list[list.length - 1];

describe('ReaderApp.handleAuthNavigate', () => {
  const siteSettings = Sefaria._siteSettings;
  beforeEach(() => (Sefaria._siteSettings = { TORAH_SPECIFIC: true }));
  afterEach(() => (Sefaria._siteSettings = siteSettings));

  test('opens the in-app login page, and closes the panels only when asked', () => {
    const app = new ReaderApp({ initialPath: '/', initialSettings: {}, interfaceLang: 'english' });
    app.setState = jest.fn();
    const login = {
      showAuth: true,
      authPath: '/login?next=x',
      authSource: 'src',
      authView: null,
      showSignUpModal: false,
    };
    app.handleAuthNavigate('/login?next=x', 'src');
    expect(app.setState).toHaveBeenLastCalledWith(login);
    app.handleAuthNavigate('/login?next=x', 'src', null, { closePanels: true });
    expect(app.setState).toHaveBeenLastCalledWith({ ...login, panels: [] });
  });
});

describe('usePageCover', () => {
  let container;
  let a;
  let b;
  let appRenders;
  const App = () => {
    appRenders += 1;
    return null;
  };
  const app = <App />;
  const render = (aCovering, bCovering) =>
    act(() => {
      ReactDOM.render(
        <PageCoverProvider>
          {app}
          <Overlay source="a" covering={aCovering} seen={a} />
          <Overlay source="b" covering={bCovering} seen={b} />
        </PageCoverProvider>,
        container
      );
    });
  beforeEach(() => {
    [a, b, appRenders] = [[], [], 0];
    container = document.createElement('div');
  });
  afterEach(() => ReactDOM.unmountComponentAtNode(container));

  test('unknown (null) on the first render, then known, with what covers the page at mount already counted', () => {
    render(false, true);
    expect(a[0]).toBeNull();
    expect(a.slice(1)).not.toContain(false);
    expect(last(a)).toBe(true);
  });

  test('each is told about the others and not itself', () => {
    render(false, false);
    expect([last(a), last(b)]).toEqual([false, false]);
    render(true, false);
    expect([last(a), last(b)]).toEqual([false, true]);
    render(true, true);
    expect([last(a), last(b)]).toEqual([true, true]);
    render(false, false);
    expect([last(a), last(b)]).toEqual([false, false]);
  });

  test('a cover coming and going renders only the overlays again', () => {
    render(false, false);
    render(true, false);
    render(false, false);
    expect(appRenders).toBe(1);
  });
});

describe('InterruptingMessage covers the page and waits its turn', () => {
  const modal = {
    internalModalName: 'test_modal',
    showDelay: 1,
    modalHeader: { en: 'A promo', he: '' },
    modalText: { en: 'Text', he: '' },
    buttonURL: { en: '/', he: '/' },
    buttonText: { en: 'Go', he: '' },
  };
  let container;
  let seen;
  const render = ({ sheetOpen = false } = {}) =>
    act(() => {
      ReactDOM.render(
        <StrapiDataContext.Provider value={{ modal }}>
          <PageCoverProvider>
            <InterruptingMessage />
            <Overlay source="mySiddur" covering={sheetOpen} seen={seen} />
          </PageCoverProvider>
        </StrapiDataContext.Provider>,
        container
      );
    });
  const modalShown = () => !!container.querySelector('#interruptingMessage');
  beforeEach(() => {
    seen = [];
    jest.useFakeTimers();
    Sefaria._inBrowser = true;
    Sefaria.interfaceLang = 'english';
    container = document.createElement('div');
    document.body.appendChild(container);
    global.IntersectionObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    global.gtag = jest.fn();
    global.sa_event = jest.fn();
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    jest.useRealTimers();
  });

  test('covers the page once its delay has passed, until it is closed', () => {
    render();
    expect(last(seen)).toBe(false);
    act(() => jest.advanceTimersByTime(1000));
    expect(modalShown()).toBe(true);
    expect(last(seen)).toBe(true);
    act(() => container.querySelector('#interruptingMessageClose').click());
    expect(modalShown()).toBe(false);
    expect(last(seen)).toBe(false);
  });

  test('hidden while My Siddur is open; shows once it closes', () => {
    render({ sheetOpen: true });
    act(() => jest.advanceTimersByTime(1000));
    expect(modalShown()).toBe(false);
    render({ sheetOpen: false });
    expect(modalShown()).toBe(true);
    expect(last(seen)).toBe(true);
  });
});
