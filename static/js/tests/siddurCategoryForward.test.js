/**
 * Liturgy › Siddur forwards to the siddur page in the client too: tapping the category
 * (ReaderPanel.setNavigationCategories) and other links and back/forward (ReaderApp.showLibrary,
 * which openURL's /texts/… branch calls). Methods run on the prototype with a stub `this`.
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

import Sefaria from '../sefaria/sefaria';
import { isSiddurCategoryPage } from '../sefaria/siddur';

global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const panel = require('../ReaderPanel').default.prototype;
const app = require('../ReaderApp.jsx').ReaderApp.prototype;

const savedConfig = Sefaria.remoteConfig;
const savedSiteSettings = Sefaria._siteSettings;
beforeEach(() => {
  Sefaria._siteSettings = { TORAH_SPECIFIC: true };
});
afterEach(() => {
  Sefaria.remoteConfig = savedConfig;
  Sefaria._siteSettings = savedSiteSettings;
});
const flag = (on) => (Sefaria.remoteConfig = on ? { siddur_personalization: true } : {});

test('isSiddurCategoryPage matches exactly Liturgy › Siddur', () => {
  expect(isSiddurCategoryPage(['Liturgy', 'Siddur'])).toBe(true);
  expect(isSiddurCategoryPage(['Liturgy', 'Siddur', ''])).toBe(true);
  expect(isSiddurCategoryPage(['Liturgy'])).toBe(false);
  expect(isSiddurCategoryPage(['Liturgy', 'Siddur', 'Linear'])).toBe(false);
  expect(isSiddurCategoryPage(['Liturgy', 'Piyutim'])).toBe(false);
  expect(isSiddurCategoryPage(null)).toBe(false);
});

describe('tapping a category (ReaderPanel.setNavigationCategories)', () => {
  const stub = () => ({ openMenu: jest.fn(), conditionalSetState: jest.fn() });

  test('flag on: Liturgy › Siddur opens the siddur page', () => {
    flag(true);
    const s = stub();
    panel.setNavigationCategories.call(s, ['Liturgy', 'Siddur']);
    expect(s.openMenu).toHaveBeenCalledWith('siddur');
    expect(s.conditionalSetState).not.toHaveBeenCalled();
  });

  test('flag off, or another category: the category page as before', () => {
    flag(false);
    const s = stub();
    panel.setNavigationCategories.call(s, ['Liturgy', 'Siddur']);
    expect(s.conditionalSetState).toHaveBeenCalledWith({ navigationCategories: ['Liturgy', 'Siddur'] });
    flag(true);
    panel.setNavigationCategories.call(s, ['Liturgy']);
    expect(s.conditionalSetState).toHaveBeenLastCalledWith({ navigationCategories: ['Liturgy'] });
    expect(s.openMenu).not.toHaveBeenCalled();
  });
});

describe('links and back/forward (ReaderApp.showLibrary)', () => {
  const stub = () => ({
    showSiddur: jest.fn(),
    setSinglePanelState: jest.fn(),
    makePanelState: (state) => ({ ...state, settings: {} }),
  });

  test('flag on: /texts/Liturgy/Siddur shows the siddur page', () => {
    flag(true);
    const s = stub();
    app.showLibrary.call(s, 'Liturgy/Siddur'.split('/'));
    expect(s.showSiddur).toHaveBeenCalled();
    expect(s.setSinglePanelState).not.toHaveBeenCalled();
  });

  test('flag off: the category page as before', () => {
    flag(false);
    const s = stub();
    app.showLibrary.call(s, ['Liturgy', 'Siddur']);
    expect(s.showSiddur).not.toHaveBeenCalled();
    expect(s.setSinglePanelState).toHaveBeenCalledWith(
      expect.objectContaining({ menuOpen: 'navigation', navigationCategories: ['Liturgy', 'Siddur'] })
    );
  });

  test('flag on: deeper paths are untouched', () => {
    flag(true);
    const s = stub();
    app.showLibrary.call(s, ['Liturgy', 'Siddur', 'Linear']);
    expect(s.showSiddur).not.toHaveBeenCalled();
  });
});
