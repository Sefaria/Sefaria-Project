/**
 * The reader shows one "Loading..." per loading section, in the section itself. The column around the
 * sections only adds empty space above and below them, and triggers infinite scroll.
 */
import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';

jest.mock('../Misc', () => ({
  __esModule: true,
  EnglishText: () => null,
  HebrewText: () => null,
  LoadingMessage: ({ message, className }) => (
    <div className={`loadingMessage ${className || ''}`}>{message || 'Loading...'}</div>
  ),
}));
jest.mock('../ContentText', () => ({ __esModule: true, ContentText: ({ text }) => <span>{text.en}</span> }));

import Sefaria from '../sefaria/sefaria';
import TextColumn from '../TextColumn';

const SECTION = {
  ref: 'Genesis 5',
  sectionRef: 'Genesis 5',
  prev: 'Genesis 4',
  next: 'Genesis 6',
  sections: ['5'],
  textDepth: 2,
  primary_category: 'Tanakh',
};

let cache;
let requests;
let container;

beforeEach(() => {
  cache = {};
  requests = {};
  container = document.createElement('div');
  document.body.appendChild(container);
  global.gtag = jest.fn();
  window.scrollTo = jest.fn();
  jest.spyOn(Sefaria, 'index').mockReturnValue({ categories: ['Tanakh'], primary_category: 'Tanakh' });
  jest.spyOn(Sefaria, 'parseRef').mockReturnValue({ index: 'Genesis' });
  jest.spyOn(Sefaria, 'ref').mockImplementation((ref) => cache[ref] || null);
  jest.spyOn(Sefaria, 'getRefFromCache').mockImplementation((ref) => cache[ref] || null);
  jest.spyOn(Sefaria, 'makeSegments').mockReturnValue([]);
  jest.spyOn(Sefaria, 'sectionString').mockReturnValue({
    en: { named: 'Genesis 5', numbered: '5' },
    he: { named: 'Genesis 5', numbered: '5' },
  });
  jest.spyOn(Sefaria, 'linksLoaded').mockReturnValue(true);
  jest.spyOn(Sefaria, 'getIndexDetails').mockResolvedValue({});
  // Text requests stay open until the test calls load()
  jest.spyOn(Sefaria, 'getTextFromCurrVersions').mockImplementation((ref, versions, preference, withContext) => ({
    then: (callback) => {
      // only the sections themselves pass withContext, prefetching doesn't
      if (withContext) (requests[ref] = requests[ref] || []).push(callback);
    },
  }));
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  jest.restoreAllMocks();
});

const column = (srefs, props = {}) => (
  <TextColumn
    srefs={srefs}
    currVersions={{ en: null, he: null }}
    bookTitle="Genesis"
    heBookTitle="Genesis"
    mode="Text"
    multiPanel={true}
    settings={{ language: 'english' }}
    showBaseText={jest.fn()}
    updateTextColumn={jest.fn()}
    setCurrentlyVisibleRef={jest.fn()}
    setTextListHighlight={jest.fn()}
    {...props}
  />
);

const render = (element) => act(() => void ReactDOM.render(element, container));

const loaders = () => [...container.querySelectorAll('.loadingMessage')].filter((el) => el.textContent.trim() !== '');

// Finishes the text request of a section
const load = (ref, data = {}) =>
  act(() => {
    cache[ref] = { ...SECTION, ref, sectionRef: ref, ...data };
    requests[ref].forEach((callback) => callback(cache[ref]));
  });

const expectOneSectionLoader = () => {
  expect(loaders()).toHaveLength(1);
  const [loader] = loaders();
  expect(loader.closest('.textRange.loading')).not.toBeNull();
  // it looks like a plain loader, not like the section's title
  expect(loader.closest('.title, [role="heading"]')).toBeNull();
  expect(loader.classList.contains('base')).toBe(true);
};

test('opening a text shows one loader', () => {
  render(column(['Genesis 5']));

  expectOneSectionLoader();
});

test('a dictionary entry, which has no title, shows a loader too', () => {
  Sefaria.index.mockReturnValue({ categories: ['Reference'], primary_category: 'Reference' });
  render(column(['Genesis 5']));

  expectOneSectionLoader();
});

test('once the text is loaded its title replaces the loader', () => {
  render(column(['Genesis 5']));
  load('Genesis 5');

  expect(container.querySelector('.textRange .titleBox').textContent).toBe('5');
  expect(loaders()).toHaveLength(0);
});

test.each([
  ['down', 'Genesis 6', ['Genesis 5', 'Genesis 6'], false],
  ['down', 'Genesis 6', ['Genesis 5', 'Genesis 6'], true],
  ['up', 'Genesis 4', ['Genesis 4', 'Genesis 5'], false],
  ['up', 'Genesis 4', ['Genesis 4', 'Genesis 5'], true],
])('scrolling %s to %s, while it is loading, shows one loader (%p, ref data cached: %p)', (_, ref, srefs, isCached) => {
  render(column(['Genesis 5']));
  load('Genesis 5');
  if (isCached) {
    cache[ref] = { ...SECTION, ref, sectionRef: ref };
  }
  render(column(srefs));

  expectOneSectionLoader();
});

describe('scroll events', () => {
  // A column whose scroll position can't go over 100. `layout.heightAbove` is the height of what is above the text.
  const makeColumn = () => {
    const textColumn = Object.create(TextColumn.prototype);
    const layout = { heightAbove: 200 };
    let position = 0;
    const text = { getBoundingClientRect: () => ({ top: layout.heightAbove - position }) };
    textColumn.layout = layout;
    textColumn.$container = { find: () => [text] };
    textColumn.props = { multiPanel: true };
    textColumn.node = {
      get scrollTop() {
        return position;
      },
      set scrollTop(value) {
        position = Math.min(value, 100);
      },
    };
    textColumn.debouncedAdjustHighlightedAndVisible = jest.fn();
    textColumn.adjustInfiniteScroll = jest.fn();
    return textColumn;
  };

  test('the scroll event setScrollTop causes does not trigger infinite scroll', () => {
    const textColumn = makeColumn();
    textColumn.setScrollTop(90);
    textColumn.handleScroll();

    expect(textColumn.adjustInfiniteScroll).not.toHaveBeenCalled();
  });

  test("when the position doesn't change, the user's next scroll still triggers infinite scroll", () => {
    const textColumn = makeColumn();
    textColumn.setScrollTop(90);
    textColumn.handleScroll();
    textColumn.setScrollTop(90); // no scroll event follows
    textColumn.node.scrollTop = 40; // the user's scroll
    textColumn.handleScroll();

    expect(textColumn.adjustInfiniteScroll).toHaveBeenCalledTimes(1);
  });

  test("the browser's own correction, which keeps the text in place, is not the reader scrolling", () => {
    const textColumn = makeColumn();
    textColumn.setScrollTop(90);
    textColumn.handleScroll();
    textColumn.layout.heightAbove -= 9; // a heading above the text got shorter...
    textColumn.node.scrollTop -= 9; // ...and the browser made up for it
    textColumn.handleScroll();

    expect(textColumn.debouncedAdjustHighlightedAndVisible).not.toHaveBeenCalled();
    expect(textColumn.adjustInfiniteScroll).not.toHaveBeenCalled();
  });

  test('a slow scroll of a pixel at a time still counts', () => {
    const textColumn = makeColumn();
    textColumn.setScrollTop(50);
    textColumn.handleScroll();
    for (let i = 0; i < 4; i++) {
      textColumn.node.scrollTop += 1;
      textColumn.handleScroll();
    }

    expect(textColumn.debouncedAdjustHighlightedAndVisible).toHaveBeenCalled();
  });
});
