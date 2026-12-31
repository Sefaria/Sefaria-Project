/* Testing done using Jest */
import Sefaria from '../sefaria';

const BUDGET = Sefaria.MAX_ANON_HISTORY_BYTES;

const encodedLength = (items) => encodeURIComponent(JSON.stringify(items)).length;

// Mirrors what `saveUserHistory` stores for a logged out user: the fields set by
// `ReaderApp.getHistoryObject`, plus `time_stamp` and the `he_ref` looked up
// through `Sefaria.getRef`.
const historyItem = (i, { heavy = false } = {}) => ({
  ref: heavy ? `Mishneh Torah, Foundations of the Torah ${i}:1` : `Genesis ${i}:1`,
  book: heavy ? 'Mishneh Torah, Foundations of the Torah' : 'Genesis',
  he_ref: heavy ? `משנה תורה, הלכות יסודי התורה ${i}׳:א׳` : `בראשית ${i}׳:א׳`,
  versions: heavy
    ? {
        en: 'Mishneh Torah, trans. by Eliyahu Touger. Jerusalem, Moznaim Pub. c1986-c2007',
        he: 'Wikisource Mishneh Torah',
      }
    : {},
  language: 'bilingual',
  time_stamp: 1754300000 + i,
});

const makeItems = (n, opts) => Array.from({ length: n }, (_, i) => historyItem(i, opts));

describe('_trimUserHistoryForCookie', () => {
  test('returns an empty array for empty input', () => {
    expect(Sefaria._trimUserHistoryForCookie([])).toEqual([]);
  });

  test('keeps everything when the whole list already fits', () => {
    const items = makeItems(3);
    expect(encodedLength(items)).toBeLessThanOrEqual(BUDGET);
    expect(Sefaria._trimUserHistoryForCookie(items)).toEqual(items);
  });

  test('stays within the byte budget for short refs', () => {
    const items = makeItems(200);
    expect(encodedLength(items)).toBeGreaterThan(BUDGET);
    const trimmed = Sefaria._trimUserHistoryForCookie(items);
    expect(encodedLength(trimmed)).toBeLessThanOrEqual(BUDGET);
    expect(trimmed.length).toBeLessThan(items.length);
  });

  test('stays within the byte budget for long Hebrew refs with version titles', () => {
    const items = makeItems(200, { heavy: true });
    const trimmed = Sefaria._trimUserHistoryForCookie(items);
    expect(encodedLength(trimmed)).toBeLessThanOrEqual(BUDGET);
  });

  test('bulky items yield fewer entries than compact ones', () => {
    const light = Sefaria._trimUserHistoryForCookie(makeItems(200));
    const heavy = Sefaria._trimUserHistoryForCookie(makeItems(200, { heavy: true }));
    expect(heavy.length).toBeLessThan(light.length);
  });

  test('keeps the newest items and drops the oldest', () => {
    const items = makeItems(200);
    const trimmed = Sefaria._trimUserHistoryForCookie(items);
    // Items arrive newest first, so the survivors are a leading run in order.
    expect(trimmed).toEqual(items.slice(0, trimmed.length));
  });

  test('adding one more item would exceed the budget', () => {
    const items = makeItems(200);
    const trimmed = Sefaria._trimUserHistoryForCookie(items);
    const oneMore = items.slice(0, trimmed.length + 1);
    expect(encodedLength(oneMore)).toBeGreaterThan(BUDGET);
  });

  test('drops a single item that is larger than the whole budget', () => {
    const oversized = { ...historyItem(1), he_ref: 'א'.repeat(BUDGET) };
    expect(Sefaria._trimUserHistoryForCookie([oversized, historyItem(2)])).toEqual([]);
  });
});

describe('logged-out recent books', () => {
  const DAY = 24 * 60 * 60;
  const now = () => Sefaria.util.epoch_time();
  const item = (book, ageDays = 0) => ({ ref: `${book} 1:1`, book, time_stamp: now() - ageDays * DAY });
  const books = (items) => items.map((x) => x.book);

  beforeEach(() => Object.assign(Sefaria, { virtualBooks: [], booksDict: {} }));
  afterEach(() => {
    document.cookie = 'user_history=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT';
    jest.restoreAllMocks();
  });

  test('a new place replaces its book', () => {
    const items = [item('Exodus'), item('Genesis')];
    const added = Sefaria._addToAnonHistory(items, [{ ...item('Genesis'), ref: 'Genesis 2:1' }]);
    expect(added.map((x) => x.ref)).toEqual(['Genesis 2:1', 'Exodus 1:1']);
  });

  test('keeps the newest books, up to the maximum', () => {
    const items = ['A', 'B', 'C', 'D', 'E'].map((b) => item(b));
    expect(books(Sefaria._addToAnonHistory(items, [item('F')]))).toEqual(['F', 'A', 'B', 'C', 'D']);
  });

  test('reading the cookie drops places older than the limit', () => {
    const items = [item('Genesis', 1), item('Exodus', Sefaria.ANON_HISTORY_DAYS + 1)];
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify(items))}; path=/`;
    expect(books(Sefaria._readAnonHistory())).toEqual(['Genesis']);
  });

  test('sections of one complex text, kept under their own titles, are one book', () => {
    jest.spyOn(Sefaria, 'parseRef').mockImplementation((ref) => ({ index: ref.split(/,| \d/)[0] }));
    const items = [item('Pesach Haggadah, Urchatz'), item('Genesis'), item('Pesach Haggadah, Kadesh')];
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify(items))}; path=/`;
    expect(Sefaria._readAnonHistory().map((x) => [x.book, x.ref])).toEqual([
      ['Pesach Haggadah', 'Pesach Haggadah, Urchatz 1:1'],
      ['Genesis', 'Genesis 1:1'],
    ]);
  });

  test('logged out, recent books are the places kept in the cookie, without sheets', async () => {
    const items = [item('Sheet'), item('Genesis'), item('Siddur Ashkenaz')];
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify(items))}; path=/`;
    const { items: recent, total } = await Sefaria.getRecentBooks(3);
    expect(books(recent)).toEqual(['Genesis', 'Siddur Ashkenaz']);
    expect(total).toBe(2);
  });
});

describe('saved items', () => {
  const versions = { en: { versionTitle: 'A' } };
  beforeEach(() => {
    jest.spyOn(Sefaria, 'humanRef').mockImplementation((ref) => ref.replace(/^(\w+)\.(\d+)\./, '$1 $2:'));
    Sefaria.saved = { items: [{ ref: 'Genesis 1:4-6', versions }] };
  });
  afterEach(() => {
    jest.restoreAllMocks();
    Sefaria.saved = { loaded: false, items: [] };
  });

  test('a range is found and removed by the ref the reader sends', () => {
    const sent = { ref: 'Genesis.1.4-6', versions };
    expect(Sefaria.getSavedItem(sent)).toBeDefined();
    expect(Sefaria.getSavedItem({ ...sent, ref: 'Genesis.1.4-7' })).toBeUndefined();
    Sefaria.removeSavedItem(sent);
    expect(Sefaria.saved.items).toEqual([]);
  });
});

describe('isNearPlace', () => {
  const section = (ref, length, links = {}) => ({ sectionRef: ref, textDepth: 2, text: new Array(length), ...links });
  const sections = {
    'Exodus 2': section('Exodus 2', 25, { next: 'Exodus 3' }),
    'Exodus 3': section('Exodus 3', 22, { next: 'Exodus 4', prev: 'Exodus 2' }),
    'Exodus 4': section('Exodus 4', 31, { next: 'Exodus 5', prev: 'Exodus 3' }),
    'Exodus 5': section('Exodus 5', 23, { prev: 'Exodus 4' }),
  };
  beforeEach(() => {
    // Like the text API: a segment's data has its own text only, a string, with its section's links; `sections` are strings.
    jest.spyOn(Sefaria, 'getRef').mockImplementation((ref) => {
      const [sectionRef, segment] = ref.split(':');
      const data = sections[sectionRef];
      if (!data) return Promise.reject(new Error('no such text'));
      const number = sectionRef.split(' ')[1];
      if (!segment) return Promise.resolve({ ...data, sections: [number] });
      return Promise.resolve({ ...data, text: 'x'.repeat(80), sections: [number, segment] });
    });
  });
  afterEach(() => jest.restoreAllMocks());

  test('within a section, in either direction', async () => {
    expect(await Sefaria.isNearPlace('Exodus 3:10', 'Exodus 3:12', 3)).toBe(true);
    expect(await Sefaria.isNearPlace('Exodus 3:12', 'Exodus 3:9', 3)).toBe(false);
  });

  test('a section stands for its first segment', async () => {
    expect(await Sefaria.isNearPlace('Exodus 3:3', 'Exodus 3', 3)).toBe(true);
    expect(await Sefaria.isNearPlace('Exodus 3:4', 'Exodus 3', 3)).toBe(false);
  });

  test('across the next and the previous section', async () => {
    expect(await Sefaria.isNearPlace('Exodus 4:1', 'Exodus 3:21', 3)).toBe(true); // 22 segments in Exodus 3
    expect(await Sefaria.isNearPlace('Exodus 4:2', 'Exodus 3:20', 3)).toBe(false);
    expect(await Sefaria.isNearPlace('Exodus 2:24', 'Exodus 3:1', 3)).toBe(true); // 25 in Exodus 2
    expect(await Sefaria.isNearPlace('Exodus 2:23', 'Exodus 3:2', 3)).toBe(false);
  });

  test('a section further away, or a place that cannot be loaded, is far', async () => {
    expect(await Sefaria.isNearPlace('Exodus 5:1', 'Exodus 3:22', 3)).toBe(false);
    expect(await Sefaria.isNearPlace('Genesis 3:1', 'Exodus 3:1', 3)).toBe(false);
    expect(await Sefaria.isNearPlace('Exodus 3:1', 'Genesis 3:1', 3)).toBe(false);
  });
});

describe('recent books, logged in', () => {
  const books = Array.from({ length: 25 }, (_, i) => ({ book: `Book ${i}` }));
  beforeEach(() => {
    Sefaria._uid = 1;
    Sefaria._recentBooks = null;
    Sefaria._recentBooksStale = false;
    jest.spyOn(Sefaria, '_ApiPromise').mockImplementation((url) => {
      const params = new URL(url, 'https://x').searchParams;
      const skip = Number(params.get('skip') || 0);
      return Promise.resolve({ items: books.slice(skip, skip + Number(params.get('limit'))), total: 21 });
    });
  });
  afterEach(() => {
    jest.restoreAllMocks();
    Sefaria._uid = null;
    Sefaria._recentBooks = null;
  });

  test('the first books load once for every list, until the next save', async () => {
    expect((await Sefaria.getRecentBooks(5)).items).toEqual(books.slice(0, 5));
    expect((await Sefaria.getRecentBooks(20)).items).toEqual(books.slice(0, 20));
    expect((await Sefaria.getRecentBooks(10, { skip: 10 })).items).toEqual(books.slice(10, 20));
    expect(Sefaria._ApiPromise).toHaveBeenCalledTimes(1);
    Sefaria._recentBooksStale = true;
    await Sefaria.getRecentBooks(3);
    expect(Sefaria._ApiPromise).toHaveBeenCalledTimes(2);
  });

  test('fresh loads them again, for the other lists too', async () => {
    await Sefaria.getRecentBooks(5);
    await Sefaria.getRecentBooks(5, { fresh: true });
    await Sefaria.getRecentBooks(3);
    expect(Sefaria._ApiPromise).toHaveBeenCalledTimes(2);
  });

  test('books past the first ones are asked for each time', async () => {
    expect((await Sefaria.getRecentBooks(10, { skip: 20 })).items).toEqual(books.slice(20, 25));
    await Sefaria.getRecentBooks(10, { skip: 20 });
    expect(Sefaria._ApiPromise).toHaveBeenCalledTimes(2);
  });
});

describe('_sectionStart', () => {
  const oref = (ref, sections, textDepth, spanningRefs) => ({
    ref,
    sections,
    textDepth,
    isSpanning: !!spanningRefs,
    spanningRefs,
  });

  test.each([
    [oref('Genesis 6', [6], 2), 'Genesis 6:1'],
    [oref('Berakhot 2a', ['2a'], 2), 'Berakhot 2a:1'],
    [oref('Genesis 1-2', [1], 2, ['Genesis 1', 'Genesis 2']), 'Genesis 1:1'],
    [oref('Pesach Haggadah, Kadesh', [], 1), 'Pesach Haggadah, Kadesh 1'],
  ])('a whole section starts at its first segment: %s', (data, expected) => {
    expect(Sefaria._sectionStart(data)).toBe(expected);
  });

  test.each([oref('Genesis 6:3', [6, 3], 2), oref('Rashi on Genesis 1', [1], 3)])(
    'anything else has no start of its own: %s',
    (data) => {
      expect(Sefaria._sectionStart(data)).toBeNull();
    }
  );
});

describe('saveUserHistory, logged out', () => {
  beforeEach(() => {
    Sefaria.is_history_enabled = true;
    Object.assign(Sefaria, { virtualBooks: [], booksDict: {} });
    document.cookie = 'user_history=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT';
    jest.spyOn(Sefaria, 'getRef').mockImplementation((ref) => {
      const [section, segment] = ref.split(':');
      return Promise.resolve({
        ref,
        heRef: `he ${ref}`,
        sections: segment ? [6, 1] : [6],
        textDepth: 2,
        isSpanning: false,
        sectionRef: section,
      });
    });
  });
  afterEach(() => jest.restoreAllMocks());

  test('a whole chapter is saved at its first segment', async () => {
    Sefaria.saveUserHistory({ ref: 'Genesis 6', book: 'Genesis', versions: {} });
    await Sefaria._historySaved;
    expect(Sefaria._readAnonHistory().map((x) => [x.ref, x.he_ref])).toEqual([['Genesis 6:1', 'he Genesis 6:1']]);
  });
});
