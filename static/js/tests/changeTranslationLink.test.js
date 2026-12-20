/**
 * The reader header's "Change translation" link, which replaced the "Want to change the
 * translation?" banner. It shows only when the header shows a translation's title, and opens
 * the Translations panel without also opening the connections panel from the title area.
 */
// ReaderPanel.jsx imports most of the app; nothing here renders those modules, so each is a stub
// whose every export is a no-op component.
function mockStub() {
  return new Proxy({ __esModule: true }, { get: (t, p) => (p in t ? t[p] : () => null) });
}
jest.mock('../BookPage', () => mockStub());
jest.mock('../CalendarsPage', () => mockStub());
jest.mock('../CollectionPage', () => mockStub());
jest.mock('../ConnectionsPanel', () => mockStub());
jest.mock('../ContentText', () => mockStub());
jest.mock('../EditCollectionPage', () => mockStub());
jest.mock('../ElasticSearchQuerier', () => mockStub());
jest.mock('../GuideOverlay', () => mockStub());
jest.mock('../LinkerEditorPage', () => mockStub());
jest.mock('../Misc', () => mockStub());
jest.mock('../ModeratorToolsPanel', () => mockStub());
jest.mock('../NotificationsPanel', () => mockStub());
jest.mock('../PublicCollectionsPage', () => mockStub());
jest.mock('../ReaderDisplayOptionsMenu', () => mockStub());
jest.mock('../SettingsPage', () => mockStub());
jest.mock('../TextColumn', () => mockStub());
jest.mock('../TextColumnBanner', () => mockStub());
jest.mock('../TextsPage', () => mockStub());
jest.mock('../TopicLandingPage/TopicsLandingPage', () => mockStub());
jest.mock('../TopicPage', () => mockStub());
jest.mock('../TopicPageAll', () => mockStub());
jest.mock('../TopicsPage', () => mockStub());
jest.mock('../TranslationsPage', () => mockStub());
jest.mock('../UserHistoryPanel', () => mockStub());
jest.mock('../UserProfile', () => mockStub());
jest.mock('../UserStats', () => mockStub());
jest.mock('../common/DropdownMenu', () => mockStub());
jest.mock('../context', () => mockStub());
jest.mock('../sefaria/sefariaJquery', () => mockStub());
jest.mock('../sefaria/sheetsUtils', () => mockStub());
jest.mock('../sheets/Sheet', () => mockStub());
jest.mock('../sheets/SheetsHomePage', () => mockStub());
jest.mock('../sheets/SheetsWithRefPage', () => mockStub());
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    _: (k) => k,
    interfaceLang: 'english',
    // Bavli has a category attribution ("The William Davidson Talmud"), so its version title shows in parentheses
    categoryAttribution: (categories) => (categories?.includes('Bavli') ? { english: 'attribution' } : null),
    isSiddur: (categories) => categories?.slice(-1)[0] === 'Siddur',
    normRef: (r) => r.replace(/ /g, '_'),
    hebrew: { isHebrew: () => false },
    sheets: { getSheetTitle: (t) => t },
    VOICES_MODULE: 'voices',
    LIBRARY_MODULE: 'library',
  },
}));

import fs from 'fs';
import React from 'react';
import ReactDOM from 'react-dom';
import { ReaderControls } from '../ReaderPanel';

const makeControls = ({
  language = 'english',
  versionTitle = 'Revised JPS, 2023',
  translationCount = 2,
  sheetID,
  categories = ['Tanakh', 'Torah'],
} = {}) => {
  const props = {
    data: {
      ref: 'Genesis 1',
      heRef: 'בראשית א',
      indexTitle: 'Genesis',
      heIndexTitle: 'בראשית',
      book: 'Genesis',
      categories,
      versionTitle,
      available_versions: [
        { versionTitle: 'Hebrew source', isSource: true },
        ...[versionTitle, 'Another translation'].slice(0, translationCount).map((title) => ({ versionTitle: title })),
      ].filter((version) => version.versionTitle),
    },
    sheetID,
    sheetTitle: sheetID ? 'My sheet' : undefined,
    settings: { language },
    currentRef: 'Genesis 1',
    currentMode: () => 'Text',
    currentCategory: () => 'Tanakh',
    multiPanel: true,
    hasSidebar: false,
    openConnectionsPanel: jest.fn(),
  };
  const controls = new ReaderControls(props);
  controls.props = props;
  controls.state = { ...controls.state, ...ReaderControls.getDerivedStateFromProps(props) };
  return controls;
};

// Depth-first search of a rendered element tree (components are not expanded)
const findElement = (node, predicate) => {
  if (!node || typeof node !== 'object') {
    return null;
  }
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = findElement(child, predicate);
      if (found) {
        return found;
      }
    }
    return null;
  }
  if (node.props && predicate(node)) {
    return node;
  }
  return node.props ? findElement(node.props.children, predicate) : null;
};
const findLink = (controls) => findElement(controls.render(), (el) => el.props.className === 'changeTranslationLink');

describe('Change translation link', () => {
  test('shows beside the version title in English and bilingual modes', () => {
    expect(findLink(makeControls({ language: 'english' }))).not.toBeNull();
    expect(findLink(makeControls({ language: 'bilingual' }))).not.toBeNull();
  });

  test('is hidden in Hebrew-only mode, on sheets, and when there is no translation title', () => {
    expect(findLink(makeControls({ language: 'hebrew' }))).toBeNull();
    expect(findLink(makeControls({ sheetID: 123 }))).toBeNull();
    expect(findLink(makeControls({ versionTitle: null }))).toBeNull();
  });

  test('is hidden in the Siddurim (Liturgy > Siddur), shown elsewhere in Liturgy', () => {
    expect(findLink(makeControls({ categories: ['Liturgy', 'Siddur'] }))).toBeNull();
    expect(findLink(makeControls({ categories: ['Liturgy', 'Haggadah'] }))).not.toBeNull();
  });

  test('is hidden when there is no other translation to change to', () => {
    expect(findLink(makeControls({ translationCount: 1 }))).toBeNull();
  });

  test('has the full label as its accessible name', () => {
    expect(findLink(makeControls()).props['aria-label']).toBe('reader_controls.change_translation');
  });

  test('opens the Translations panel and stops the click reaching the title area', () => {
    const controls = makeControls();
    const event = { stopPropagation: jest.fn() };
    findLink(controls).props.onClick(event);
    expect(event.stopPropagation).toHaveBeenCalled();
    expect(controls.props.openConnectionsPanel).toHaveBeenCalledWith(['Genesis 1'], {
      connectionsMode: 'Translations',
    });
  });

  // Runs the real analyticsEventTracker.js over the mounted header, with stand-ins for the
  // browser's observers, which this jsdom lacks
  describe('analytics', () => {
    let container, mutationObservers, visibilityObservers, text;

    const versions = (...titles) => titles.map((versionTitle) => ({ versionTitle, shortVersionTitle: 'Short name' }));
    const makeText = (book, section, versionTitle = `${book} translation`, categories = ['Tanakh', 'Torah']) => ({
      ref: `${book} ${section}`,
      heRef: `${book} ${section}`,
      indexTitle: book,
      heIndexTitle: book,
      book,
      categories,
      versionTitle,
      available_versions: versions(versionTitle, 'Another translation'),
    });
    const show = (data, { panels = 1, ...props } = {}) => {
      text = data || text;
      ReactDOM.render(
        Array.from({ length: panels }, (_, i) => (
          <ReaderControls
            key={i}
            data={data}
            settings={{ language: 'english' }}
            currentRef={text.ref}
            currentMode={() => 'Text'}
            currentCategory={() => 'Tanakh'}
            multiPanel={true}
            hasSidebar={false}
            openConnectionsPanel={jest.fn()}
            {...props}
          />
        )),
        container
      );
      mutationObservers.forEach((observer) => observer.check());
      visibilityObservers.forEach((observer) => observer.check());
    };
    const loadSection = (data, props) => {
      // as ReaderPanel does: the ref changes first, then `data` is null until the text arrives
      show(text, { currentRef: data.ref, ...props });
      show(null, { currentRef: data.ref, ...props });
      show(data, props);
    };
    const hide = () => show(text, { settings: { language: 'hebrew' } });
    const sent = (name) => gtag.mock.calls.filter((call) => call[1] === name).map((call) => call[2]);
    const button = () => container.querySelector('.changeTranslationLink');

    beforeAll(() => {
      jest.spyOn(console, 'error').mockImplementation(() => {}); // prop types this header doesn't need here
      mutationObservers = [];
      global.MutationObserver = class {
        constructor(callback) {
          this.callback = callback;
          this.seen = new Set();
          mutationObservers.push(this);
        }
        observe(root) {
          this.root = root;
        }
        check() {
          const addedNodes = [...this.root.querySelectorAll('*')].filter((el) => !this.seen.has(el));
          addedNodes.forEach((el) => this.seen.add(el));
          this.callback([{ addedNodes }]);
        }
      };
      visibilityObservers = [];
      global.IntersectionObserver = class {
        constructor(callback) {
          this.callback = callback;
          this.targets = new Set();
          visibilityObservers.push(this);
        }
        observe(el) {
          this.targets.add(el);
        }
        unobserve(el) {
          this.targets.delete(el);
        }
        check() {
          [...this.targets].forEach((target) =>
            this.callback([{ target, isIntersecting: document.contains(target) }], this)
          );
        }
      };
      global.gtag = jest.fn();
      container = document.createElement('div');
      container.id = 's2';
      document.body.appendChild(container);
      const source = fs.readFileSync('static/js/analyticsEventTracker.js', 'utf8');
      new Function(`${source}; return AnalyticsEventTracker;`)().attach('#s2', ['click', 'scrollIntoView']);
    });
    beforeEach(() => gtag.mockClear());
    afterEach(() => ReactDOM.unmountComponentAtNode(container));
    afterAll(() => {
      container.remove();
      console.error.mockRestore();
      delete global.MutationObserver;
      delete global.IntersectionObserver;
      delete global.gtag;
    });

    test('sends element_shown with the shared fields and the full version title', () => {
      show(makeText('Genesis', 1, 'Tanakh: The Holy Scriptures, published by JPS'));
      expect(sent('element_shown')).toEqual([
        {
          flow: 'reader',
          element_type: 'link',
          element_value: 'change_translation',
          item_type: 'translation',
          item_id: 'Tanakh: The Holy Scriptures, published by JPS',
          book: 'Genesis',
          category: 'Tanakh',
        },
      ]);
      expect(sent('element_clicked')).toEqual([]);
    });

    test('sends element_shown once per book: not for new chapters, a redrawn button, another panel or a return', () => {
      show(makeText('Exodus', 1));
      loadSection(makeText('Exodus', 2));
      hide();
      expect(button()).toBeNull();
      show(makeText('Exodus', 2));
      expect(button()).not.toBeNull();
      ReactDOM.unmountComponentAtNode(container); // a menu, or the mobile connections panel, replaces the header
      show(makeText('Exodus', 3));
      expect(sent('element_shown')).toHaveLength(1);

      loadSection(makeText('Leviticus', 1)); // another book in the same panel
      expect(sent('element_shown').map((fields) => fields.item_id)).toEqual([
        'Exodus translation',
        'Leviticus translation',
      ]);
      loadSection(makeText('Exodus', 1));
      expect(sent('element_shown')).toHaveLength(2);
    });

    test('sends element_shown once when two panels open together on the same book', () => {
      show(makeText('Joshua', 1), { panels: 2 });
      expect(container.querySelectorAll('.changeTranslationLink')).toHaveLength(2);
      expect(sent('element_shown')).toHaveLength(1);
    });

    test('does not send element_shown while the button is hidden, and sends it once the button appears', () => {
      const siddur = (section) => makeText('Siddur', section, 'Siddur translation', ['Liturgy', 'Siddur']);
      show(makeText('Numbers', 1), { settings: { language: 'hebrew' } });
      loadSection(siddur(1), { settings: { language: 'hebrew' } });
      show(siddur(1));
      show(null); // the next section is loading
      expect(button()).toBeNull();
      show(siddur(2));
      loadSection({ ...makeText('Ruth', 1), available_versions: versions('Ruth translation') });
      loadSection({ ...makeText('Ruth', 2), available_versions: versions('Ruth translation') });
      expect(sent('element_shown')).toEqual([]);
      loadSection(makeText('Numbers', 1));
      expect(sent('element_shown')).toHaveLength(1);
    });

    test('sends element_clicked on every click, with the translation on screen at the time', () => {
      show(makeText('Deuteronomy', 1, 'First translation'));
      button().click();
      button().click();
      loadSection(makeText('Deuteronomy', 1, 'Second translation'));
      button().click();
      const clicks = sent('element_clicked');
      expect(clicks.map((fields) => fields.item_id)).toEqual([
        'First translation',
        'First translation',
        'Second translation',
      ]);
      expect(clicks[0]).toEqual({
        flow: 'reader',
        element_type: 'link',
        element_value: 'change_translation',
        item_type: 'translation',
        item_id: 'First translation',
        book: 'Deuteronomy',
        category: 'Tanakh',
      });
      expect(sent('element_shown')).toHaveLength(1);
    });
  });

  test('stays while the next section loads, and goes when the new text has no translation or is a Siddur', () => {
    jest.spyOn(console, 'error').mockImplementation(() => {}); // prop types this header doesn't need here
    const container = document.createElement('div');
    const { props } = makeControls();
    const show = (data, currentRef) => {
      ReactDOM.render(<ReaderControls {...props} data={data} currentRef={currentRef} />, container);
    };
    // The order in the app: the ref changes first, then `data` is null until the new text arrives
    const goTo = (from, to) => {
      show(from, to.ref);
      show(null, to.ref);
      const whileLoading = !!container.querySelector('.changeTranslationLink');
      show(to, to.ref);
      return { whileLoading, loaded: !!container.querySelector('.changeTranslationLink') };
    };
    const chapter2 = { ...props.data, ref: 'Genesis 2' };
    const untranslated = { ...props.data, ref: 'Untranslated 1', versionTitle: undefined, available_versions: [] };
    const siddur = { ...props.data, ref: 'Siddur 1', categories: ['Liturgy', 'Siddur'] };

    show(props.data, 'Genesis 1');
    expect(goTo(props.data, chapter2)).toEqual({ whileLoading: true, loaded: true });
    expect(goTo(chapter2, untranslated)).toEqual({ whileLoading: true, loaded: false });
    expect(container.querySelector('.readerTextVersion')).toBeNull();
    expect(goTo(untranslated, siddur)).toEqual({ whileLoading: false, loaded: false });
    expect(goTo(siddur, { ...siddur, ref: 'Siddur 2' })).toEqual({ whileLoading: false, loaded: false });

    ReactDOM.unmountComponentAtNode(container);
    console.error.mockRestore();
  });

  describe('version name tooltip', () => {
    const withVersionLine = (controls, { cut }) => {
      controls.versionRef = {
        current: {
          scrollWidth: cut ? 400 : 200,
          clientWidth: 200,
          children: [{ textContent: 'The William Davidson Talmud' }, { textContent: ' (Koren - Steinsaltz) ' }],
        },
      };
      controls.setState = jest.fn((update) => Object.assign(controls.state, update));
      return controls;
    };

    test('shows the full name on hover only when it is cut off', () => {
      const cut = withVersionLine(makeControls(), { cut: true });
      cut.showVersionTooltip();
      expect(cut.state.versionTooltip).toBe('The William Davidson Talmud (Koren - Steinsaltz)');
      cut.hideVersionTooltip();

      const tapped = withVersionLine(makeControls(), { cut: true });
      tapped.showVersionTooltip({ pointerType: 'touch' });
      expect(tapped.setState).not.toHaveBeenCalled();

      const fits = withVersionLine(makeControls(), { cut: false });
      fits.showVersionTooltip();
      expect(fits.setState).not.toHaveBeenCalled();
    });

    test('Escape and mouse leave hide it', () => {
      const controls = withVersionLine(makeControls(), { cut: true });
      controls.showVersionTooltip();
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      expect(controls.state.versionTooltip).toBeNull();

      controls.showVersionTooltip();
      controls.hideVersionTooltip();
      expect(controls.state.versionTooltip).toBeNull();
    });
  });
});
