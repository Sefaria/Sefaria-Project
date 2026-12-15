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
    categoryAttribution: () => null,
    isSiddur: (categories) => categories?.slice(-1)[0] === 'Siddur',
    normRef: (r) => r.replace(/ /g, '_'),
    hebrew: { isHebrew: () => false },
    sheets: { getSheetTitle: (t) => t },
    VOICES_MODULE: 'voices',
    LIBRARY_MODULE: 'library',
  },
}));

import { ReaderControls } from '../ReaderPanel';

const makeControls = ({
  language = 'english',
  versionTitle = 'Revised JPS, 2023',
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
  controls.state = {
    ...controls.state,
    displayVersionTitle: versionTitle ? { en: versionTitle, he: versionTitle } : {},
  };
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

  test('sends a click analytics event with the current version title', () => {
    const { props } = findLink(makeControls());
    expect(props['data-anl-event']).toBe('change_translation_click:click');
    expect(props['data-anl-from']).toBe('Revised JPS, 2023');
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

    test('holds the full name only when it is cut off', () => {
      const cut = withVersionLine(makeControls(), { cut: true });
      cut.updateVersionTooltip();
      expect(cut.state.versionTooltip).toBe('The William Davidson Talmud (Koren - Steinsaltz)');

      const fits = withVersionLine(makeControls(), { cut: false });
      fits.updateVersionTooltip();
      expect(fits.setState).not.toHaveBeenCalled();
    });

    test('Escape hides it until the pointer leaves', () => {
      const controls = withVersionLine(makeControls(), { cut: true });
      controls.updateVersionTooltip();
      controls.onVersionMouseEnter();
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      expect(controls.state.versionTooltipDismissed).toBe(true);

      controls.onVersionMouseLeave();
      expect(controls.state.versionTooltipDismissed).toBe(false);
      // No longer listening once the pointer has left
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      expect(controls.state.versionTooltipDismissed).toBe(false);
    });
  });
});
