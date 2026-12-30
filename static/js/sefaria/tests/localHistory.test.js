/* Testing done using Jest */
import Sefaria from '../sefaria';
import {
  LOCAL_HISTORY_KEY,
  LOCAL_HISTORY_MAX_ITEMS,
  addToLocalHistory,
  clearLocalHistory,
  readLocalHistory,
} from '../localHistory';

const item = (ref, extra = {}) => ({ ref, book: 'Genesis', versions: {}, language: 'bilingual', ...extra });
const refs = () => readLocalHistory().map((x) => x.ref);

beforeEach(() => {
  window.localStorage.clear();
  Sefaria.is_history_enabled = true;
  Sefaria._uid = null;
  Sefaria.last_place = [];
  Sefaria.virtualBooks = []; // saving parses the ref for its book
  Sefaria.booksDict = { Genesis: 1, 'Rashi on Genesis': 1 };
  Sefaria.getRef = jest.fn(() => Promise.resolve({ heRef: 'x' }));
});
afterEach(() => jest.restoreAllMocks());

describe('saveUserHistory, logged out', () => {
  test('keeps the fields the server syncs, newest first', () => {
    Sefaria.saveUserHistory(item('Genesis 1:1', { versions: { en: 'JPS', he: null } }));
    Sefaria.saveUserHistory(item('Genesis 2:1'));
    expect(refs()).toEqual(['Genesis 2:1', 'Genesis 1:1']);
    expect(readLocalHistory()[1]).toEqual({
      ref: 'Genesis 1:1',
      book: 'Genesis',
      versions: { en: 'JPS', he: null },
      language: 'bilingual',
      time_stamp: expect.any(Number),
    });
  });

  test('keeps sidebar reads', () => {
    Sefaria.saveUserHistory(item('Rashi on Genesis 1:1:1', { book: 'Rashi on Genesis', secondary: true }));
    expect(readLocalHistory()[0]).toMatchObject({ ref: 'Rashi on Genesis 1:1:1', secondary: true });
  });

  test('skips a sidebar read with no ref', () => {
    Sefaria.getRef = jest.fn(() => new Promise(() => {}));
    Sefaria.saveUserHistory(item(null, { book: false, secondary: true }));
    expect(refs()).toEqual([]);
  });

  test('saves nothing when history is off', () => {
    Sefaria.is_history_enabled = false;
    Sefaria.saveUserHistory(item('Genesis 1:1'));
    expect(refs()).toEqual([]);
  });
});

test('saveUserHistory, logged in, leaves local history alone', () => {
  Sefaria._uid = 1;
  const beacon = jest.fn();
  Object.defineProperty(navigator, 'sendBeacon', { value: beacon, configurable: true });
  Sefaria.saveUserHistory(item('Genesis 1:1'), { beacon: true });
  expect(beacon).toHaveBeenCalled();
  expect(refs()).toEqual([]);
});

describe('storage', () => {
  test('drops the oldest past the maximum', () => {
    addToLocalHistory(Array.from({ length: LOCAL_HISTORY_MAX_ITEMS }, (_, i) => item(`old ${i}`)));
    addToLocalHistory([item('new')]);
    expect(refs()).toHaveLength(LOCAL_HISTORY_MAX_ITEMS);
    expect(refs()[0]).toBe('new');
    expect(refs()).not.toContain(`old ${LOCAL_HISTORY_MAX_ITEMS - 1}`);
  });

  test('keeps the newer half when the browser is out of room', () => {
    const real = Storage.prototype.setItem;
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(function (key, value) {
      if (JSON.parse(value).length > 2) throw new Error('QuotaExceededError');
      real.call(this, key, value);
    });
    addToLocalHistory(['a', 'b', 'c', 'd'].map((r) => item(r)));
    expect(refs()).toEqual(['a', 'b']);
  });

  test('never throws when storage is blocked', () => {
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    expect(() => addToLocalHistory([item('a')])).not.toThrow();
  });

  test('starts over from unreadable data', () => {
    window.localStorage.setItem(LOCAL_HISTORY_KEY, '{oops');
    addToLocalHistory([item('a')]);
    expect(refs()).toEqual(['a']);
  });

  test('clears', () => {
    addToLocalHistory([item('a')]);
    clearLocalHistory();
    expect(refs()).toEqual([]);
  });
});
