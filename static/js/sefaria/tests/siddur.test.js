/* Testing done using Jest */
import Sefaria from '../sefaria';
import $ from '../sefariaJquery';
import {
  booksForNusach,
  findInSiddur,
  hasChoice,
  isSiddurPersonalizationOn,
  isValidChoice,
  nickname,
  nusachKeys,
  nusachName,
  nusachOfBook,
  offeredSiddur,
  saveChoicePath,
  savedSiddur,
  setChoice,
  siddurUrl,
} from '../siddur';

// The shape base_props sends as siddurBooks (sefaria/helper/siddur.py, siddur_books_prop).
const SIDDUR_BOOKS = {
  nusachim: [
    {
      key: 'ashkenaz',
      names: { en: 'Ashkenaz', he: 'אשכנז' },
      books: [
        { title: 'The Koren Shalem Siddur; Ashkenaz', nickname: { en: 'Koren', he: '' } },
        { title: 'Siddur Ashkenaz', nickname: { en: 'Metsuda', he: '' } },
      ],
    },
    {
      key: 'sefard',
      names: { en: 'Sefard', he: 'ספרד' },
      books: [
        { title: 'Siddur Sefard', nickname: { en: 'Standard', he: '' } },
        { title: 'Weekday Siddur Sefard Linear', nickname: { en: 'Weekday Linear', he: '' } },
        { title: 'Shabbat Siddur Sefard Linear', nickname: { en: 'Shabbat Linear', he: '' } },
      ],
    },
    {
      key: 'edot',
      names: { en: 'Edot HaMizrach', he: 'עדות המזרח' },
      books: [
        {
          title: 'Siddur Edot HaMizrach',
          nickname: { en: '', he: '' },
          versions: { en: 'Sefaria Community Translation' },
        },
      ],
    },
    {
      key: 'chabad',
      names: { en: 'Chabad', he: 'חב"ד' },
      books: [{ title: 'Weekday Siddur Chabad', nickname: { en: '', he: '' } }],
    },
  ],
};

const saved = {};
beforeAll(() => {
  ['siddurBooks', 'siddurNusach', 'siddurBook', '_uid', 'remoteConfig'].forEach((k) => (saved[k] = Sefaria[k]));
  Sefaria.siddurBooks = SIDDUR_BOOKS;
});
afterAll(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
});

describe('the siddurim from the server', () => {
  test('four nusachim in order', () => {
    expect(nusachKeys()).toEqual(['ashkenaz', 'sefard', 'edot', 'chabad']);
  });

  test('booksForNusach lists the books in order, first first', () => {
    expect(booksForNusach('ashkenaz')).toEqual(['The Koren Shalem Siddur; Ashkenaz', 'Siddur Ashkenaz']);
    expect(booksForNusach('sefard')).toEqual([
      'Siddur Sefard',
      'Weekday Siddur Sefard Linear',
      'Shabbat Siddur Sefard Linear',
    ]);
    expect(booksForNusach('chabad')).toEqual(['Weekday Siddur Chabad']);
    expect(booksForNusach('sfard')).toEqual([]);
  });

  test('nothing when the server sent no siddurBooks', () => {
    Sefaria.siddurBooks = undefined;
    expect(nusachKeys()).toEqual([]);
    expect(booksForNusach('sefard')).toEqual([]);
    Sefaria.siddurBooks = SIDDUR_BOOKS;
  });

  test('nusachName in each language', () => {
    expect(nusachName('edot')).toBe('Edot HaMizrach');
    expect(nusachName('edot', 'he')).toBe('עדות המזרח');
    expect(nusachName('sfard')).toBe('');
  });
});

describe('nickname', () => {
  afterEach(() => {
    delete Sefaria._index['Weekday Siddur Chabad'];
  });

  test('the English nickname', () => {
    expect(nickname('Siddur Ashkenaz')).toBe('Metsuda');
    expect(nickname('The Koren Shalem Siddur; Ashkenaz', 'en')).toBe('Koren');
  });

  test('falls back to the English title when the nickname is empty', () => {
    expect(nickname('Weekday Siddur Chabad')).toBe('Weekday Siddur Chabad');
  });

  test('falls back to the Hebrew title when the Hebrew nickname is empty', () => {
    Sefaria._index['Weekday Siddur Chabad'] = { title: 'Weekday Siddur Chabad', heTitle: 'סידור חב"ד לימות החול' };
    expect(nickname('Weekday Siddur Chabad', 'he')).toBe('סידור חב"ד לימות החול');
    expect(nickname('Siddur Ashkenaz', 'he')).toBe('Siddur Ashkenaz');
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

  test('returns nothing for a tagged book My Siddur does not offer under that nusach', () => {
    Sefaria._index['Siddur Sefard'] = { title: 'Siddur Sefard', nusach: 'ashkenaz' };
    expect(nusachOfBook('Siddur Sefard')).toBeNull();
    Sefaria._index['Some Other Siddur'] = { title: 'Some Other Siddur', nusach: 'ashkenaz' };
    expect(nusachOfBook('Some Other Siddur')).toBeNull();
    delete Sefaria._index['Some Other Siddur'];
  });
});

describe('isValidChoice and hasChoice', () => {
  test('a book listed under its nusach', () => {
    expect(isValidChoice('sefard', 'Weekday Siddur Sefard Linear')).toBe(true);
    expect(isValidChoice('ashkenaz', 'Siddur Sefard')).toBe(false);
    expect(isValidChoice('sefard', 'Rabbi Sacks on Siddur')).toBe(false);
    expect(isValidChoice('sefard', null)).toBe(false);
  });

  test('hasChoice reads the globals', () => {
    Sefaria.siddurNusach = 'chabad';
    Sefaria.siddurBook = 'Weekday Siddur Chabad';
    expect(hasChoice()).toBe(true);
    Sefaria.siddurBook = 'Siddur Sefard';
    expect(hasChoice()).toBe(false);
    Sefaria.siddurNusach = null;
    Sefaria.siddurBook = null;
    expect(hasChoice()).toBe(false);
  });
});

describe('siddurUrl', () => {
  beforeAll(() => {
    // As in the app: the book titles are known; complex section refs fall back to title encoding.
    Sefaria.booksDict = Object.fromEntries(SIDDUR_BOOKS.nusachim.flatMap((n) => n.books.map((b) => [b.title, 1])));
    Sefaria.virtualBooks = [];
  });

  test('pins the Edot HaMizrach English version', () => {
    const url = siddurUrl('Siddur Edot HaMizrach, Weekday Mincha, Offerings', 'Siddur Edot HaMizrach');
    expect(url.startsWith('/Siddur_Edot_HaMizrach')).toBe(true);
    expect(url).toContain('ven=english|Sefaria_Community_Translation');
  });

  test('leaves other books unpinned, keeping the Koren semicolon', () => {
    expect(siddurUrl('Siddur Sefard, Weekday Mincha, Korbanot', 'Siddur Sefard')).not.toContain('?');
    const koren = siddurUrl(
      "The Koren Shalem Siddur; Ashkenaz, Weekdays, Ma'ariv for Weekdays",
      'The Koren Shalem Siddur; Ashkenaz'
    );
    expect(koren).toContain('The_Koren_Shalem_Siddur;_Ashkenaz');
    expect(koren).not.toContain('?');
  });
});

describe('saveChoicePath', () => {
  test('encodes the Koren semicolon and the next path', () => {
    const path = saveChoicePath('ashkenaz', 'The Koren Shalem Siddur; Ashkenaz', '/Siddur_Sefard,_Weekday_Mincha?x=1');
    expect(path.startsWith('/api/siddur/save-choice?')).toBe(true);
    const params = new URLSearchParams(path.split('?').slice(1).join('?'));
    expect(params.get('nusach')).toBe('ashkenaz');
    expect(params.get('book')).toBe('The Koren Shalem Siddur; Ashkenaz');
    expect(params.get('next')).toBe('/Siddur_Sefard,_Weekday_Mincha?x=1');
    expect(path).not.toContain(';');
  });
});

describe('isSiddurPersonalizationOn', () => {
  test('reads the flag from the client remote config', () => {
    Sefaria.remoteConfig = { siddur_personalization: true };
    expect(isSiddurPersonalizationOn()).toBe(true);
    Sefaria.remoteConfig = {};
    expect(isSiddurPersonalizationOn()).toBe(false);
    Sefaria.remoteConfig = undefined;
    expect(isSiddurPersonalizationOn()).toBe(false);
  });

  test('is off on desktop whatever the flag says', () => {
    Sefaria.remoteConfig = { siddur_personalization: true };
    Sefaria.multiPanel = true;
    expect(isSiddurPersonalizationOn()).toBe(false);
    Sefaria.multiPanel = false;
    expect(isSiddurPersonalizationOn()).toBe(true);
  });
});

describe('offeredSiddur and savedSiddur', () => {
  beforeEach(() => {
    Sefaria.remoteConfig = { siddur_personalization: true };
    Sefaria.multiPanel = false;
    Sefaria._uid = 7;
    Sefaria.siddurNusach = 'sefard';
    Sefaria.siddurBook = 'Siddur Sefard';
    Sefaria._index['Siddur Sefard'] = { title: 'Siddur Sefard', nusach: 'sefard' };
  });
  afterEach(() => {
    delete Sefaria._index['Siddur Sefard'];
  });

  test('the siddur, when My Siddur is on and offers it', () => {
    expect(offeredSiddur('Siddur Sefard')).toBe('Siddur Sefard');
    expect(offeredSiddur('Genesis')).toBeNull();
    expect(offeredSiddur(null)).toBeNull();
    expect(savedSiddur()).toBe('Siddur Sefard');
  });

  test('a choice kept for the visit is not saved', () => {
    Sefaria._uid = null;
    expect(savedSiddur()).toBeNull();
  });

  test.each([
    ['the flag off', { remoteConfig: {} }],
    ['desktop', { multiPanel: true }],
  ])('nothing with %s', (_, state) => {
    Object.assign(Sefaria, state);
    expect(offeredSiddur('Siddur Sefard')).toBeNull();
    expect(savedSiddur()).toBeNull();
  });
});

describe('findInSiddur', () => {
  let api;
  const answer = (value) => (api = jest.spyOn(Sefaria, '_ApiPromise').mockImplementation(() => value));
  afterEach(() => api.mockRestore());

  test('how the ref lands, and the URL that opens it', async () => {
    answer(Promise.resolve({ ref: 'Siddur Sefard, Weekday Mincha, Korbanot', how: 'prayer' }));
    const landing = await findInSiddur('Siddur Ashkenaz, Weekday, Minchah', 'Siddur Sefard');
    expect(landing.how).toBe('prayer');
    expect(landing.url.startsWith('/Siddur_Sefard')).toBe(true);
  });

  test('`book` opens the table of contents', async () => {
    answer(Promise.resolve({ ref: 'Siddur Sefard', how: 'book' }));
    expect(await findInSiddur('Genesis 1:1', 'Siddur Sefard')).toEqual({ how: 'book', url: '/Siddur_Sefard' });
  });

  test('null when it is refused or fails', async () => {
    answer(Promise.resolve({ error: 'no' }));
    expect(await findInSiddur('x', 'Siddur Sefard')).toBeNull();
    api.mockRestore();
    answer(Promise.reject(new Error('offline')));
    expect(await findInSiddur('x', 'Siddur Sefard')).toBeNull();
  });
});

describe('setChoice', () => {
  let editProfile;
  beforeEach(() => {
    editProfile = jest.spyOn(Sefaria, 'editProfileAPI').mockImplementation(() => Promise.resolve());
    $.cookie = jest.fn();
    Sefaria.siddurNusach = null;
    Sefaria.siddurBook = null;
  });
  afterEach(() => {
    editProfile.mockRestore();
  });

  test('logged in: saves to the profile, no cookie', () => {
    Sefaria._uid = 42;
    setChoice('chabad', 'Weekday Siddur Chabad');
    expect(editProfile).toHaveBeenCalledWith({
      settings: { siddur: { nusach: 'chabad', book: 'Weekday Siddur Chabad' } },
    });
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBe('chabad');
    expect(Sefaria.siddurBook).toBe('Weekday Siddur Chabad');
  });

  test('logged out: sets both session cookies, no profile call', () => {
    Sefaria._uid = null;
    setChoice('sefard', 'Shabbat Siddur Sefard Linear');
    expect($.cookie).toHaveBeenCalledWith('siddur_nusach', 'sefard', { path: '/' });
    expect($.cookie).toHaveBeenCalledWith('siddur_book', 'Shabbat Siddur Sefard Linear', { path: '/' });
    expect(editProfile).not.toHaveBeenCalled();
    expect(Sefaria.siddurBook).toBe('Shabbat Siddur Sefard Linear');
  });

  test('an invalid choice changes nothing', () => {
    Sefaria._uid = 42;
    setChoice('ashkenaz', 'Siddur Sefard');
    setChoice('sfard', 'Siddur Sefard');
    expect(editProfile).not.toHaveBeenCalled();
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurNusach).toBeNull();
  });
});
