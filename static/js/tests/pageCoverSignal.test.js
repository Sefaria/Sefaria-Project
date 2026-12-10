/**
 * The "something covers the page" signal My Siddur waits on: the promo modal
 * (InterruptingMessage) and the cookie notice (CookiesNotification) report themselves to
 * ReaderApp, which passes `pageCovered` down to each ReaderPanel. While My Siddur is open the
 * promo is held back, and shows once it closes.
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
import { CookiesNotification, InterruptingMessage } from '../Misc';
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

describe('ReaderApp page covers', () => {
  const covered = (stub) => ReaderApp.prototype.isPageCovered.call(stub);

  test('unknown (null) until mounted', () => {
    expect(covered(stubApp())).toBeNull();
  });

  test('covered while any source covers, uncovered when all have cleared', () => {
    const stub = stubApp({});
    expect(covered(stub)).toBe(false);
    const set = (source, value) => {
      const covers = stub.state.pageCovers || {};
      stub.setState({ pageCovers: { ...covers, [source]: value } });
    };
    set('cookies', true);
    expect(covered(stub)).toBe(true);
    set('modal', true);
    set('cookies', false);
    expect(covered(stub)).toBe(true);
    set('modal', false);
    expect(covered(stub)).toBe(false);
  });
});

describe('CookiesNotification reports itself', () => {
  let container;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    Sefaria._inBrowser = true;
    Sefaria.interfaceLang = 'english';
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
    document.cookie = 'cookiesNotificationAccepted=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  test('covering when shown, uncovered once accepted', () => {
    const onCoverChange = jest.fn();
    act(() => {
      ReactDOM.render(<CookiesNotification onCoverChange={onCoverChange} />, container);
    });
    expect(onCoverChange).toHaveBeenLastCalledWith(true);
    act(() => {
      container.querySelector('.cookiesNotification .button').click();
    });
    expect(onCoverChange).toHaveBeenLastCalledWith(false);
  });

  test('not covering when already accepted', () => {
    document.cookie = 'cookiesNotificationAccepted=1; path=/';
    const onCoverChange = jest.fn();
    act(() => {
      ReactDOM.render(<CookiesNotification onCoverChange={onCoverChange} />, container);
    });
    expect(onCoverChange).toHaveBeenLastCalledWith(false);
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
