/* Testing done using Jest */
import Sefaria from '../sefaria';
import $ from '../sefariaJquery';
import {
  hasChoice,
  nickname,
  nusachName,
  nusachOfBook,
  offeredSiddur,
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
        { id: 'ashkenaz-koren', title: 'The Koren Shalem Siddur; Ashkenaz', nickname: { en: 'Koren', he: '' } },
        { id: 'ashkenaz-metsuda', title: 'Siddur Ashkenaz', nickname: { en: 'Metsuda', he: '' } },
      ],
    },
    {
      key: 'sefard',
      names: { en: 'Sefard', he: 'ספרד' },
      books: [
        { id: 'sefard-standard', title: 'Siddur Sefard', nickname: { en: 'Standard', he: '' } },
        {
          id: 'sefard-weekday-linear',
          title: 'Weekday Siddur Sefard Linear',
          nickname: { en: 'Weekday Linear', he: '' },
        },
        {
          id: 'sefard-shabbat-linear',
          title: 'Shabbat Siddur Sefard Linear',
          nickname: { en: 'Shabbat Linear', he: '' },
        },
      ],
    },
    {
      key: 'edot',
      names: { en: 'Edot HaMizrach', he: 'עדות המזרח' },
      books: [
        {
          id: 'edot-hamizrach',
          title: 'Siddur Edot HaMizrach',
          nickname: { en: '', he: '' },
          versions: { en: 'Sefaria Community Translation' },
        },
      ],
    },
    {
      key: 'chabad',
      names: { en: 'Chabad', he: 'חב"ד' },
      books: [{ id: 'chabad-weekday', title: 'Weekday Siddur Chabad', nickname: { en: '', he: '' } }],
    },
  ],
};

const saved = {};
beforeAll(() => {
  ['siddurBooks', 'siddurId', '_uid', 'remoteConfig'].forEach((k) => (saved[k] = Sefaria[k]));
  Sefaria.siddurBooks = SIDDUR_BOOKS;
});
afterAll(() => {
  Object.entries(saved).forEach(([k, v]) => (Sefaria[k] = v));
});

describe('the siddurim from the server', () => {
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
  test('the nusach a siddur is offered under', () => {
    expect(nusachOfBook('Siddur Sefard')).toBe('sefard');
    expect(nusachOfBook('The Koren Shalem Siddur; Ashkenaz')).toBe('ashkenaz');
  });

  test('nothing for any other book', () => {
    expect(nusachOfBook('Rabbi Sacks on Siddur')).toBeNull();
    expect(nusachOfBook('No Such Book')).toBeNull();
    expect(nusachOfBook(null)).toBeNull();
  });
});

describe('hasChoice', () => {
  test('a siddur id the server offers', () => {
    Sefaria.siddurId = 'chabad-weekday';
    expect(hasChoice()).toBe(true);
    ['no-such-siddur', 'Weekday Siddur Chabad', null, undefined].forEach((id) => {
      Sefaria.siddurId = id;
      expect(hasChoice()).toBe(false);
    });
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

describe('offeredSiddur and savedSiddur', () => {
  beforeEach(() => {
    Sefaria.remoteConfig = { siddur_personalization: true };
    Sefaria.multiPanel = false;
    Sefaria._uid = 7;
    Sefaria.siddurId = 'sefard-standard';
  });
  test('the siddur, when My Siddur is on and offers it', () => {
    expect(offeredSiddur('Siddur Sefard')).toBe('Siddur Sefard');
    expect(offeredSiddur('Genesis')).toBeNull();
    expect(offeredSiddur(null)).toBeNull();
    expect(savedSiddur()).toBe('Siddur Sefard');
  });

  test('still the saved siddur after its book is renamed', () => {
    const { nusachim } = SIDDUR_BOOKS;
    Sefaria.siddurBooks = {
      nusachim: nusachim.map((n) => ({
        ...n,
        books: n.books.map((b) => (b.id === 'sefard-standard' ? { ...b, title: 'Siddur Nusach Sefard' } : b)),
      })),
    };
    expect(savedSiddur()).toBe('Siddur Nusach Sefard');
    Sefaria.siddurBooks = SIDDUR_BOOKS;
  });

  test('a choice kept for the visit is not saved', () => {
    Sefaria._uid = null;
    expect(savedSiddur()).toBeNull();
  });

  afterAll(() => (Sefaria.multiPanel = false));

  test.each([
    ['the flag off', { remoteConfig: {} }],
    ['no remote config', { remoteConfig: undefined }],
    ['desktop', { multiPanel: true }],
  ])('nothing with %s', (_, state) => {
    Object.assign(Sefaria, state);
    expect(offeredSiddur('Siddur Sefard')).toBeNull();
    expect(savedSiddur()).toBeNull();
  });
});

describe('setChoice', () => {
  let editProfile;
  beforeEach(() => {
    editProfile = jest.spyOn(Sefaria, 'editProfileAPI').mockImplementation(() => Promise.resolve());
    $.cookie = jest.fn();
    Sefaria.siddurId = null;
  });
  afterEach(() => {
    editProfile.mockRestore();
  });

  test('logged in: saves the id to the profile, no cookie', () => {
    Sefaria._uid = 42;
    setChoice('Weekday Siddur Chabad');
    expect(editProfile).toHaveBeenCalledWith({ settings: { siddur: 'chabad-weekday' } });
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurId).toBe('chabad-weekday');
  });

  test('logged out: sets the session cookie, no profile call', () => {
    Sefaria._uid = null;
    setChoice('Shabbat Siddur Sefard Linear');
    expect($.cookie.mock.calls).toEqual([['siddur_choice', 'sefard-shabbat-linear', { path: '/' }]]);
    expect(editProfile).not.toHaveBeenCalled();
    expect(Sefaria.siddurId).toBe('sefard-shabbat-linear');
  });

  test('a book that is not offered changes nothing', () => {
    Sefaria._uid = 42;
    setChoice('Rabbi Sacks on Siddur');
    expect(editProfile).not.toHaveBeenCalled();
    expect($.cookie).not.toHaveBeenCalled();
    expect(Sefaria.siddurId).toBeNull();
  });
});
