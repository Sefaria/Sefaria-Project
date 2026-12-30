// A section's text is saved in the cache also under each of its segments, so that one can be shown without the API.
import Sefaria from '../sefaria/sefaria';

const makeSection = (length) => ({
  ref: 'Genesis 1',
  heRef: 'בראשית א',
  sectionRef: 'Genesis 1',
  heSectionRef: 'בראשית א',
  sections: ['1'],
  toSections: ['1'],
  sectionNames: ['Chapter', 'Verse'],
  textDepth: 2,
  book: 'Genesis',
  next: 'Genesis 2',
  prev: null,
  text: Array.from({ length }, (_, i) => `verse ${i + 1}`),
  he: Array.from({ length }, (_, i) => `פסוק ${i + 1}`),
  available_versions: [{ versionTitle: 'JPS', language: 'en' }],
});

beforeEach(() => {
  Sefaria.resetCache();
  Sefaria.booksDict = { Genesis: 1 };
});
afterEach(() => jest.restoreAllMocks());

test('each segment has its own text and refs, and the details of the section', () => {
  const section = makeSection(3);
  const original = JSON.parse(JSON.stringify(section));
  Sefaria._saveText(section, { context: 1 });
  expect(Sefaria.ref('Genesis 1:2')).toMatchObject({
    ref: 'Genesis 1:2',
    text: 'verse 2',
    he: 'פסוק 2',
    sections: ['1', 2],
    nextSegment: 'Genesis 1:3',
    prevSegment: 'Genesis 1:1',
    available_versions: section.available_versions,
  });
  expect(Sefaria.ref('Genesis 1:3').text).toBe('verse 3');
  expect(section).toEqual(original);
});

test('the number of copies does not grow with the number of segments', () => {
  const copiesOfSections = (length) => {
    const clone = jest.spyOn(Sefaria.util, 'clone');
    Sefaria._saveText(makeSection(length), {});
    const count = clone.mock.calls.filter(([obj]) => obj?.available_versions).length;
    clone.mockRestore();
    return count;
  };
  expect(copiesOfSections(50)).toBe(copiesOfSections(2));
});
