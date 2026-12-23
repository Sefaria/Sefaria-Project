/**
 * The "something covers the page" signal My Siddur waits on: the promo modal
 * (InterruptingMessage) reports itself to ReaderApp, which passes `pageCovered` down to each
 * ReaderPanel. While My Siddur is open the promo is held back, and shows once it closes. The
 * cookie notice is not a cover: My Siddur opens over it.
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
import { StrapiDataContext } from '../context';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const { ReaderApp } = require('../ReaderApp.jsx');

/* A stub `this` whose setState applies functional updates the way React does. */
const stubApp = (pageCovers = null) => {
  const stub = { state: { pageCovers } };
  stub.setState = (update) => {
    const next = typeof update === 'function' ? update(stub.state) : update;
    if (next) {
      stub.state = { ...stub.state, ...next };
    }
  };
  return stub;
};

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

describe('ReaderApp page covers', () => {
  const siteSettings = Sefaria._siteSettings;
  beforeEach(() => (Sefaria._siteSettings = { TORAH_SPECIFIC: true }));
  afterEach(() => (Sefaria._siteSettings = siteSettings));

  const covered = (stub) => ReaderApp.prototype.isPageCovered.call(stub);

  test('unknown (null) until mounted', () => {
    expect(covered(stubApp())).toBeNull();
  });

  test('a source that covers nothing changes no state, so the app does not render again', () => {
    // InterruptingMessage reports on every page load, nearly always "not covering".
    const app = new ReaderApp({ initialPath: '/', initialSettings: {}, interfaceLang: 'english' });
    const updates = [];
    app.setState = (update) => updates.push(update(app.state));
    app.setModalCover(false);
    app.state = { ...app.state, pageCovers: {} };
    app.setModalCover(false);
    expect(updates).toEqual([null, null]);
    app.setModalCover(true);
    expect(updates[2]).toEqual({ pageCovers: { modal: true } });
  });

  test('covered while any source covers, uncovered when all have cleared', () => {
    const stub = stubApp({});
    expect(covered(stub)).toBe(false);
    const set = (source, value) => {
      const covers = stub.state.pageCovers || {};
      stub.setState({ pageCovers: { ...covers, [source]: value } });
    };
    set('other', true);
    expect(covered(stub)).toBe(true);
    set('modal', true);
    set('other', false);
    expect(covered(stub)).toBe(true);
    set('modal', false);
    expect(covered(stub)).toBe(false);
  });

  test('leaving out one source: what holds the promo modal back is any cover but itself', () => {
    const but = (covers) => ReaderApp.prototype.isPageCovered.call(stubApp(covers), 'modal');
    expect(but(null)).toBeNull();
    expect(but({ modal: true })).toBe(false);
    expect(but({ modal: true, mySiddur: true })).toBe(true);
  });
});

describe('InterruptingMessage reports itself and waits while held', () => {
  const modal = {
    internalModalName: 'test_modal',
    showDelay: 1,
    modalHeader: { en: 'A promo', he: '' },
    modalText: { en: 'Text', he: '' },
    buttonURL: { en: '/', he: '/' },
    buttonText: { en: 'Go', he: '' },
  };
  let container;
  const render = (props) =>
    act(() => {
      ReactDOM.render(
        <StrapiDataContext.Provider value={{ modal }}>
          <InterruptingMessage {...props} />
        </StrapiDataContext.Provider>,
        container
      );
    });
  beforeEach(() => {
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

  test('covering once its delay has passed', () => {
    const onCoverChange = jest.fn();
    render({ onCoverChange });
    expect(onCoverChange).toHaveBeenLastCalledWith(false);
    act(() => jest.advanceTimersByTime(1000));
    expect(container.querySelector('#interruptingMessage')).not.toBeNull();
    expect(onCoverChange).toHaveBeenLastCalledWith(true);
  });

  test('held: hidden and not covering; shows once released', () => {
    const onCoverChange = jest.fn();
    render({ onCoverChange, held: true });
    act(() => jest.advanceTimersByTime(1000));
    expect(container.querySelector('#interruptingMessage')).toBeNull();
    expect(onCoverChange).toHaveBeenLastCalledWith(false);
    render({ onCoverChange, held: false });
    expect(container.querySelector('#interruptingMessage')).not.toBeNull();
    expect(onCoverChange).toHaveBeenLastCalledWith(true);
  });
});
