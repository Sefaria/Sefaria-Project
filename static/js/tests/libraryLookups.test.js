// The Node server resets Sefaria's state on every request. The lookups made from the library data are the same for all
// requests, so they should be built once, and still not carry anything from one request to the next.
import Sefaria from '../sefaria/sefaria';

const makeData = (heTitle = 'בראשית') => ({
  toc: [
    {
      category: 'Tanakh',
      heCategory: 'תנ״ך',
      contents: [{ title: 'Genesis', heTitle, categories: ['Tanakh'], primary_category: 'Tanakh' }],
    },
  ],
  topic_toc: [],
  terms: { Rashi: { en: 'Rashi', he: 'רש״י' } },
  books: ['Genesis'],
  virtualBooks: [],
});
const request = (data) => Sefaria.setup(data, {}, true);

beforeEach(() => jest.spyOn(Sefaria, '_cacheFromToc'));
afterEach(() => jest.restoreAllMocks());

const expectLookups = (heTitle) => {
  expect('Genesis' in Sefaria.booksDict).toBe(true);
  expect(Sefaria.index('Genesis').heTitle).toBe(heTitle);
  expect(Sefaria.hebrewTerm('Rashi')).toBe('רש״י');
  expect(Sefaria.hebrewTerm('Tanakh')).toBe('תנ״ך');
  expect(Sefaria._tocOrderLookup['Tanakh/Genesis']).toEqual([0, 0]);
  expect(Sefaria.parseRef('Genesis 1:2').index).toBe('Genesis');
};

test('the lookups are built once for requests with the same data', () => {
  const data = makeData();
  request(data);
  expectLookups('בראשית');
  Sefaria._cacheFromToc.mockClear();
  request(data);
  expectLookups('בראשית');
  expect(Sefaria._cacheFromToc).not.toHaveBeenCalled();
});

test.each(['toc', 'terms', 'books'])('the lookups are built again when %s is replaced', (key) => {
  const data = makeData();
  request(data);
  Sefaria._cacheFromToc.mockClear();
  request({ ...data, [key]: makeData()[key] });
  expect(Sefaria._cacheFromToc).toHaveBeenCalled();
});

test('new data replaces the old lookups', () => {
  request(makeData());
  const data = makeData('חדש');
  data.books = ['Genesis', 'Exodus'];
  data.terms = { ...data.terms, Ramban: { en: 'Ramban', he: 'רמב״ן' } };
  request(data);
  expectLookups('חדש');
  expect('Exodus' in Sefaria.booksDict).toBe(true);
  expect(Sefaria.hebrewTerm('Ramban')).toBe('רמב״ן');
  request(makeData());
  expect('Exodus' in Sefaria.booksDict).toBe(false);
  expect('Ramban' in Sefaria._translateTerms).toBe(false);
});

test('entries that one request adds do not reach the next one', () => {
  const data = makeData();
  request(data);
  Sefaria.index('Added', { title: 'Added' });
  Sefaria._translateTerms.Added = { en: 'Added', he: 'נוסף' };
  Sefaria.booksDict.Added = 1;
  Sefaria._tocOrderLookup.Added = [9];
  expect(Sefaria.index('Added')).toEqual({ title: 'Added' });
  request(data);
  expect(Sefaria.index('Added')).toBeUndefined();
  for (const lookup of [Sefaria._translateTerms, Sefaria.booksDict, Sefaria._tocOrderLookup]) {
    expect('Added' in lookup).toBe(false);
  }
});
