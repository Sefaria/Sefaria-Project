/* Testing done using Jest */
import Sefaria from '../sefaria';
import $ from '../sefariaJquery';
import {
  NUSACH_KEYS,
  NUSACHIM,
  STARTER_LINKS,
  bookForNusach,
  defaultNusach,
  isNusach,
  isSiddurPersonalizationOn,
  isStarterRef,
  normalizeSiddurRef,
  nusachOfBook,
  setNusach,
  siddurUrl,
  starterLinks,
  switchTarget,
} from '../siddur';

describe('the nusach constant', () => {
  test('holds the four keys, each with a book', () => {
    expect(NUSACH_KEYS).toEqual(['ashkenaz', 'sefard', 'edot', 'chabad']);
    expect(Object.keys(NUSACHIM).sort()).toEqual([...NUSACH_KEYS].sort());
    expect(bookForNusach('ashkenaz')).toBe('The Koren Shalem Siddur; Ashkenaz');
    expect(bookForNusach('sefard')).toBe('Siddur Sefard');
    expect(bookForNusach('edot')).toBe('Siddur Edot HaMizrach');
    expect(bookForNusach('chabad')).toBe('Weekday Siddur Chabad');
    expect(bookForNusach('sfard')).toBeNull();
  });

  test('isNusach accepts only the four keys', () => {
    NUSACH_KEYS.forEach((n) => expect(isNusach(n)).toBe(true));
    ['sfard', '', null, undefined, 'Ashkenaz'].forEach((n) => expect(isNusach(n)).toBe(false));
  });
});

describe('starterLinks', () => {
  test('five links in order, twenty refs in all', () => {
    expect(STARTER_LINKS.map((l) => l.key)).toEqual([
      'shacharit',
      'mincha',
      'maariv',
      'birkat_hamazon',
      'tefilat_haderech',
    ]);
    const all = NUSACH_KEYS.flatMap((n) => starterLinks(n));
    expect(all).toHaveLength(20);
    expect(new Set(all.map((l) => l.ref)).size).toBe(20);
  });

  test.each(NUSACH_KEYS)('every %s starter ref starts with its book title', (nusach) => {
    const book = bookForNusach(nusach);
    starterLinks(nusach).forEach((link) => {
      expect(link.ref.startsWith(book + ', ')).toBe(true);
      if (link.parent) {
        expect(link.parent.startsWith(book + ', ')).toBe(true);
        expect(link.ref.startsWith(link.parent + ', ')).toBe(true);
      }
    });
  });

  test('records the parent of a nested link', () => {
    expect(starterLinks('sefard')[0]).toEqual({
      key: 'shacharit',
      ref: 'Siddur Sefard, Weekday Shacharit, Morning Blessings',
      parent: 'Siddur Sefard, Weekday Shacharit',
    });
    expect(starterLinks('ashkenaz')[0].parent).toBeNull();
    expect(starterLinks('chabad')[2]).toEqual({ key: 'maariv', ref: 'Weekday Siddur Chabad, Maariv', parent: null });
  });

  test('an unknown nusach has no links', () => {
    expect(starterLinks('sfard')).toEqual([]);
  });
});

describe('defaultNusach', () => {
  test.each([
    ['il', 'edot'],
    ['IL', 'edot'],
    ['us', 'ashkenaz'],
    ['fr', 'ashkenaz'],
    ['', 'ashkenaz'],
    [null, 'ashkenaz'],
  ])('country %p -> %s', (country, expected) => {
    expect(defaultNusach(country)).toBe(expected);
  });

  test('reads Sefaria.countryCode when no country is passed', () => {
    const saved = Sefaria.countryCode;
    Sefaria.countryCode = 'il';
    expect(defaultNusach()).toBe('edot');
    Sefaria.countryCode = undefined;
    expect(defaultNusach()).toBe('ashkenaz');
    Sefaria.countryCode = saved;
  });
});

describe('nusachOfBook', () => {
  afterEach(() => {
    delete Sefaria._index['Siddur Sefard'];
    delete Sefaria._index['Siddur Ashkenaz'];
  });

  test('reads the TOC entry', () => {
    Sefaria._index['Siddur Sefard'] = { title: 'Siddur Sefard', nusach: 'sefard' };
    expect(nusachOfBook('Siddur Sefard')).toBe('sefard');
  });

  test('returns nothing for a book without a nusach, an unknown book, or a bad value', () => {
    Sefaria._index['Siddur Ashkenaz'] = { title: 'Siddur Ashkenaz' };
    expect(nusachOfBook('Siddur Ashkenaz')).toBeNull();
    expect(nusachOfBook('No Such Book')).toBeNull();
    expect(nusachOfBook(null)).toBeNull();
    Sefaria._index['Siddur Sefard'] = { title: 'Siddur Sefard', nusach: 'sfard' };
    expect(nusachOfBook('Siddur Sefard')).toBeNull();
  });
});

describe('isStarterRef and normalizeSiddurRef', () => {
  test('matches a starter ref in any form', () => {
    expect(isStarterRef('Siddur Sefard, Weekday Mincha, Korbanot')).toBe(true);
    expect(isStarterRef('Siddur_Sefard,_Weekday_Mincha,_Korbanot')).toBe(true);
    expect(isStarterRef('Siddur Sefard, Weekday Mincha , Korbanot 3')).toBe(true);
    expect(isStarterRef("The Koren Shalem Siddur; Ashkenaz, Weekdays, Ma'ariv for Weekdays")).toBe(true);
  });

  test('does not match other refs', () => {
    expect(isStarterRef('Siddur Sefard, Weekday Mincha, Amidah')).toBe(false);
    expect(isStarterRef('Siddur Sefard, Weekday Mincha')).toBe(false);
    expect(isStarterRef('Genesis 1')).toBe(false);
  });

  test('normalization trims, drops underscores and paragraph numbers', () => {
    expect(normalizeSiddurRef(' Siddur_Sefard, Weekday Mincha , Amidah 3-5 ')).toBe(
      'Siddur Sefard, Weekday Mincha, Amidah'
    );
  });
});

describe('siddurUrl', () => {
  beforeAll(() => {
    // As in the app: the book titles are known; complex section refs fall back to title encoding.
    Sefaria.booksDict = Object.fromEntries(NUSACH_KEYS.map((n) => [bookForNusach(n), 1]));
    Sefaria.virtualBooks = [];
  });

  test('pins the Edot HaMizrach English version', () => {
    const url = siddurUrl('Siddur Edot HaMizrach, Weekday Mincha, Offerings', 'edot');
    expect(url.startsWith('/Siddur_Edot_HaMizrach')).toBe(true);
    expect(url).toContain('ven=english|Sefaria_Community_Translation');
  });

  test('leaves other books unpinned, keeping the Koren semicolon', () => {
    expect(siddurUrl('Siddur Sefard, Weekday Mincha, Korbanot', 'sefard')).not.toContain('?');
    const koren = siddurUrl("The Koren Shalem Siddur; Ashkenaz, Weekdays, Ma'ariv for Weekdays", 'ashkenaz');
    expect(koren).toContain('The_Koren_Shalem_Siddur;_Ashkenaz');
    expect(koren).not.toContain('?');
  });
});

describe('siddurUrl with the app’s real book list', () => {
  // In the app Sefaria.books also holds complex section titles, so normRef encodes the commas and
  // the Koren semicolon (checked against a local server on 2026-12-01; both forms return 200).
  beforeAll(() => {
    Sefaria.booksDict = Object.fromEntries(NUSACH_KEYS.flatMap((n) => starterLinks(n).map((l) => [l.ref, 1])));
    Sefaria.virtualBooks = [];
    Sefaria._parseRef = {};
  });
  afterAll(() => {
    Sefaria._parseRef = {};
  });

  test('encodes the Koren semicolons and the commas', () => {
    expect(
      siddurUrl('The Koren Shalem Siddur; Ashkenaz, Giving Thanks, Birkat HaMazon; Grace after Meals', 'ashkenaz')
    ).toBe('/The_Koren_Shalem_Siddur%3B_Ashkenaz%2C_Giving_Thanks%2C_Birkat_HaMazon%3B_Grace_after_Meals');
    expect(siddurUrl('Siddur Edot HaMizrach, Weekday Mincha, Offerings', 'edot')).toBe(
      '/Siddur_Edot_HaMizrach%2C_Weekday_Mincha%2C_Offerings?ven=english|Sefaria_Community_Translation'
    );
  });

  test.each(NUSACH_KEYS)('every %s starter URL parses back to its ref', (nusach) => {
    starterLinks(nusach).forEach((link) => {
      const path = decodeURI(siddurUrl(link.ref, nusach).split('?')[0]).slice(1);
      expect(Sefaria.humanRef(path)).toBe(link.ref);
    });
  });
});

describe('isSiddurPersonalizationOn', () => {
  const saved = Sefaria.remoteConfig;
  afterEach(() => {
    Sefaria.remoteConfig = saved;
  });

  test('reads the flag from the client remote config', () => {
    Sefaria.remoteConfig = { siddur_personalization: true };
    expect(isSiddurPersonalizationOn()).toBe(true);
    Sefaria.remoteConfig = {};
    expect(isSiddurPersonalizationOn()).toBe(false);
    Sefaria.remoteConfig = undefined;
    expect(isSiddurPersonalizationOn()).toBe(false);
  });
});

describe('setNusach', () => {
  const savedUid = Sefaria._uid;
  let editProfile;
  beforeEach(() => {
    editProfile = jest.spyOn(Sefaria, 'editProfileAPI').mockImplementation(() => Promise.resolve());
    $.cookie = jest.fn();
    $.removeCookie = jest.fn();
    Sefaria.siddurNusach = null;
  });
  afterEach(() => {
    editProfile.mockRestore();
    Sefaria._uid = savedUid;
  });

  test('logged in: saves to the profile, no cookie', () => {
    Sefaria._uid = 42;
    setNusach('chabad');
    expect(editProfile).toHaveBeenCalledWith({ settings: { siddur: { nusach: 'chabad' } } });
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBe('chabad');
  });

  test('logged in: an empty key sends the removal value', () => {
    Sefaria._uid = 42;
    setNusach('');
    expect(editProfile).toHaveBeenCalledWith({ settings: { siddur: { nusach: '' } } });
    expect(Sefaria.siddurNusach).toBeNull();
  });

  test('logged out: sets the session cookie, no profile call', () => {
    Sefaria._uid = null;
    setNusach('sefard');
    expect($.cookie).toHaveBeenCalledWith('siddur_nusach', 'sefard', { path: '/' });
    expect(editProfile).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBe('sefard');
  });

  test('an invalid key changes nothing', () => {
    Sefaria._uid = 42;
    setNusach('sfard');
    expect(editProfile).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBeNull();
  });
});

describe('switchTarget (the switch rule)', () => {
  const pairs = NUSACH_KEYS.flatMap((a) => NUSACH_KEYS.filter((b) => b !== a).map((b) => [a, b]));

  test.each(pairs)('%s -> %s: each starter ref opens the same link in the other book', (a, b) => {
    starterLinks(a).forEach((link, i) => {
      expect(switchTarget(link.ref, a, b)).toBe(starterLinks(b)[i].ref);
      // with a paragraph number, in URL form
      expect(switchTarget(link.ref.replace(/ /g, '_') + ' 2', a, b)).toBe(starterLinks(b)[i].ref);
    });
  });

  test.each(pairs)('%s -> %s: a section under a starter link’s parent opens that link', (a, b) => {
    starterLinks(a).forEach((link, i) => {
      if (link.parent) {
        expect(switchTarget(`${link.parent}, Some Other Section 3`, a, b)).toBe(starterLinks(b)[i].ref);
      }
    });
  });

  test.each(pairs)('%s -> %s: an unrelated ref opens the other book’s table of contents', (a, b) => {
    expect(switchTarget(`${bookForNusach(a)}, Shabbat, Kiddush`, a, b)).toBe(bookForNusach(b));
    expect(switchTarget(bookForNusach(a), a, b)).toBe(bookForNusach(b));
  });

  test('the plan’s example: Sefard Mincha Amidah to Edot HaMizrach', () => {
    expect(switchTarget('Siddur Sefard, Weekday Mincha, Amidah', 'sefard', 'edot')).toBe(
      'Siddur Edot HaMizrach, Weekday Mincha, Offerings'
    );
  });

  test('trailing spaces in Siddur Sefard node titles do not break the match', () => {
    expect(switchTarget('Siddur Sefard, Weekday Mincha , Amidah 4', 'sefard', 'chabad')).toBe(
      'Weekday Siddur Chabad, Mincha, Korbanot'
    );
  });

  test('a link with no parent matches only its own section', () => {
    expect(switchTarget('The Koren Shalem Siddur; Ashkenaz, Weekdays, On Waking', 'ashkenaz', 'sefard')).toBe(
      'Siddur Sefard, Weekday Shacharit, Morning Blessings'
    );
    expect(switchTarget('The Koren Shalem Siddur; Ashkenaz, Weekdays, Shaharit', 'ashkenaz', 'sefard')).toBe(
      'Siddur Sefard'
    );
  });

  test('a prefix that is not followed by ", " is not "under"', () => {
    expect(switchTarget('Siddur Sefard, Weekday Mincha Extra', 'sefard', 'edot')).toBe('Siddur Edot HaMizrach');
  });

  test('from a book with no known nusach, always the table of contents', () => {
    expect(switchTarget('Siddur Ashkenaz, Weekday, Shacharit', null, 'sefard')).toBe('Siddur Sefard');
  });
});
