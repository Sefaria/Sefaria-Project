// The server sends the text of the page along with it. It should be shown as is, without asking the API for it again,
// but only when it's the text (ref and versions) that the reader needs.
import React from 'react';
import ReactDOMServer from 'react-dom/server';

jest.mock('react-image-crop/dist/ReactCrop.css', () => ({}));

import Sefaria from '../sefaria/sefaria';
import TextRange from '../TextRange';
import { ReaderPanelContext } from '../context';

const HEBREW = { versionTitle: 'Miqra', languageFamilyName: 'hebrew', language: 'he', isPrimary: true, isSource: true };
const ENGLISH = { versionTitle: 'JPS', languageFamilyName: 'english', language: 'en', isPrimary: false };
const FRENCH = { versionTitle: 'Rabbinat', languageFamilyName: 'french', language: 'fr', isPrimary: false };
const withPriority = (version, priority) => ({ ...version, isSource: !!version.isSource, priority });
const AVAILABLE = [withPriority(HEBREW, 2), withPriority(ENGLISH, 2), withPriority(FRENCH, 1)];
const NO_VERSION = { languageFamilyName: '', versionTitle: '' };
const DEFAULTS = { en: NO_VERSION, he: NO_VERSION };
const CHOSEN = {
  en: { languageFamilyName: 'english', versionTitle: 'JPS' },
  he: { languageFamilyName: 'hebrew', versionTitle: 'Miqra' },
};

const makePanel = ({ currVersions = DEFAULTS } = {}) => ({
  currVersions,
  text: {
    ref: 'Genesis 1',
    heRef: 'בראשית א',
    sectionRef: 'Genesis 1',
    heSectionRef: 'בראשית א',
    sections: ['1'],
    toSections: ['1'],
    sectionNames: ['Chapter', 'Verse'],
    textDepth: 2,
    indexTitle: 'Genesis',
    heIndexTitle: 'בראשית',
    heTitle: 'בראשית',
    book: 'Genesis',
    categories: ['Tanakh', 'Torah'],
    primary_category: 'Tanakh',
    type: 'Tanakh',
    isSpanning: false,
    alts: [],
    next: 'Genesis 2',
    prev: null,
    versions: [
      { ...HEBREW, text: ['בראשית', 'והארץ'], direction: 'rtl' },
      { ...ENGLISH, text: ['In the beginning', 'And the earth'], direction: 'ltr' },
    ],
    he: ['בראשית', 'והארץ'],
    text: ['In the beginning', 'And the earth'],
    available_versions: AVAILABLE,
    updateFromAPI: true,
  },
});

const load = (panel) => Sefaria.unpackDataFromProps({ initialPanels: [panel], remoteConfig: {} });
const renderText = (props) =>
  ReactDOMServer.renderToString(
    <ReaderPanelContext.Provider value={{ language: 'bilingual', panelMode: 'Text' }}>
      <TextRange
        sref="Genesis 1"
        currVersions={DEFAULTS}
        withContext={true}
        basetext={true}
        settings={{ language: 'bilingual', vowels: 'all' }}
        {...props}
      />
    </ReaderPanelContext.Provider>
  );

beforeEach(() => {
  Sefaria.resetCache();
  Sefaria.virtualBooks = [];
  Sefaria.booksDict = { Genesis: 1 };
  jest.spyOn(Sefaria, 'getBackgroundData').mockImplementation(() => {});
  jest.spyOn(Sefaria, '_ApiPromise').mockImplementation(() => Promise.reject(new Error('API was called')));
});
afterEach(() => jest.restoreAllMocks());

describe('text sent with the page', () => {
  test('is in the server rendered HTML', () => {
    load(makePanel());
    const html = renderText();
    expect(html).toContain('In the beginning');
    expect(html).toContain('בראשית');
    expect(html).not.toContain('loading');
  });

  test('is rendered on the server also when a segment is an image', () => {
    const domParser = global.DOMParser;
    delete global.DOMParser; // doesn't exist in Node
    const panel = makePanel();
    panel.text.versions[1].text[0] =
      '<img src="https://example.org/a.png?b=1&amp;c=2" alt="A &quot;map&quot; &#8211; &#x5D0;">';
    load(panel);
    const html = renderText();
    global.DOMParser = domParser;
    expect(html).toContain('<img src="https://example.org/a.png?b=1&amp;c=2" alt="A &quot;map&quot; – א"/>');
  });

  test('is used without calling the API, also once the default versions are named explicitly', async () => {
    load(makePanel());
    for (const currVersions of [DEFAULTS, { en: null, he: null }, { en: null, he: CHOSEN.he }, CHOSEN]) {
      const data = await Sefaria.getTextFromCurrVersions('Genesis 1', currVersions, null, true);
      expect(data.text).toEqual(['In the beginning', 'And the earth']);
      expect(data.he).toEqual(['בראשית', 'והארץ']);
    }
  });

  test('is shown when both versions are chosen in the address', () => {
    load(makePanel({ currVersions: CHOSEN }));
    expect(renderText({ currVersions: CHOSEN })).toContain('In the beginning');
  });

  test('serves a verse with its section as context, highlighting only the verse', () => {
    load(makePanel());
    const data = Sefaria.getTextFromStore('Genesis 1:2', DEFAULTS, null, true);
    expect(data.ref).toBe('Genesis 1:2');
    expect(Sefaria.makeSegments(data, true).map((s) => [s.ref, s.highlight])).toEqual([
      ['Genesis 1:1', false],
      ['Genesis 1:2', true],
    ]);
    const range = Sefaria.getTextFromStore('Genesis 1:1-2', DEFAULTS, null, true);
    expect(range.toSections).toEqual(['1', '2']);
    expect(Sefaria.makeSegments(range, true).map((s) => s.highlight)).toEqual([true, true]);
  });

  test('is not used for a verse without its context, or for another section', () => {
    load(makePanel());
    expect(Sefaria.getTextFromStore('Genesis 1:2', DEFAULTS, null, false)).toBeNull();
    expect(Sefaria.getTextFromStore('Genesis 2', DEFAULTS, null, true)).toBeNull();
  });

  test('is not used when another version is needed', () => {
    load(makePanel());
    const french = { languageFamilyName: 'french', versionTitle: 'Rabbinat' };
    expect(Sefaria.getTextFromStore('Genesis 1', { en: french, he: null }, null, true)).toBeNull();
    // preferred translation language
    expect(Sefaria.getTextFromStore('Genesis 1', DEFAULTS, 'fr', true)).toBeNull();
    // default translation is needed, but the server was asked for a specific one
    Sefaria.resetCache();
    load(makePanel({ currVersions: CHOSEN }));
    expect(Sefaria.getTextFromStore('Genesis 1', { en: null, he: CHOSEN.he }, null, true)).toBeNull();
  });

  test("gives a segment's Hebrew ref as the API does", () => {
    load(makePanel());
    const heRef = (ref) => Sefaria.getTextFromStore(ref, DEFAULTS, null, true).heRef;
    expect(heRef('Genesis 1:2')).toBe('בראשית א:ב׳');
    expect(heRef('Genesis 1:15-16')).toBe('בראשית א:ט״ו-ט״ז');
  });

  test('asking for many verses does not grow the stored text, and asking again returns the same object', () => {
    load(makePanel());
    const get = (ref) => Sefaria.getTextFromStore(ref, DEFAULTS, null, true);
    const size = JSON.stringify(get('Genesis 1')).length;
    const verse = get('Genesis 1:1');
    get('Genesis 1:2');
    get('Genesis 1:1-2');
    expect(get('Genesis 1:1')).toBe(verse);
    expect(JSON.stringify(get('Genesis 1')).length).toBe(size);
  });

  test('is not used for linker debugging, which needs extra data from the API', () => {
    Sefaria._debug_mode = 'linker';
    load(makePanel());
    const text = Sefaria.getTextFromStore('Genesis 1', DEFAULTS, null, true);
    Sefaria._debug_mode = null;
    expect(text).toBeNull();
  });

  test('does not leak to the next page rendered by the server', () => {
    load(makePanel());
    Sefaria.resetCache();
    expect(Sefaria.getTextFromStore('Genesis 1', DEFAULTS, null, true)).toBeNull();
  });
});

test('a verse with context that was loaded from the API has its whole section also when asked for again', async () => {
  const section = makePanel().text;
  const verse = {
    ...section,
    ref: 'Genesis 1:2',
    sections: ['1', '2'],
    toSections: ['1', '2'],
    versions: section.versions.map((v) => ({ ...v, text: v.text[1] })),
  };
  Sefaria._ApiPromise.mockImplementation((url) =>
    Promise.resolve(url.includes('/versions/') ? AVAILABLE : { ...(url.includes('Genesis.1.2') ? verse : section) })
  );
  for (let i = 0; i < 2; i++) {
    const data = await Sefaria.getTextFromCurrVersions('Genesis 1:2', DEFAULTS, null, true);
    expect(data.ref).toBe('Genesis 1:2');
    expect(data.text).toEqual(['In the beginning', 'And the earth']);
  }
});
