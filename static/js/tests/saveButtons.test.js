/**
 * Saving a passage: the reader's star (SaveButton) and the resources panel's "Save to Favorites" share one piece of
 * logic, and both open the Save sign-up modal for a logged-out reader.
 */
// Stylesheets imported by the component tree cannot be parsed by Jest; they carry no logic.
jest.mock('react-image-crop/dist/ReactCrop.css', () => ({}));
// The component tree pulls in editors and widgets that touch DOM APIs jsdom lacks at import time. Nothing here renders
// them, so each import is stubbed with a module whose every export is a no-op component.
function mockStubModule() {
  return new Proxy({ __esModule: true }, { get: (t, p) => (p in t ? t[p] : () => null) });
}
jest.mock('../ContentText', () => mockStubModule());
jest.mock('../ConnectionFilters', () => mockStubModule());
jest.mock('../SidebarSearch', () => mockStubModule());
jest.mock('../TextList', () => mockStubModule());
jest.mock('../ConnectionsPanelHeader', () => mockStubModule());
jest.mock('../AddToSourceSheet', () => mockStubModule());
jest.mock('../LexiconBox', () => mockStubModule());
jest.mock('../AboutBox', () => mockStubModule());
jest.mock('../GuideBox', () => mockStubModule());
jest.mock('../TranslationsBox', () => mockStubModule());
jest.mock('../LinkerAdminBox', () => mockStubModule());
jest.mock('../LexiconHeadwordEditBox', () => mockStubModule());
jest.mock('../LexiconContentEditBox', () => mockStubModule());
jest.mock('../ExtendedNotes', () => mockStubModule());
jest.mock('../BookPage', () => mockStubModule());
jest.mock('../CollectionsWidget', () => mockStubModule());
jest.mock('../TopicSearch', () => mockStubModule());
jest.mock('../TopicPage', () => mockStubModule());
jest.mock('../TopicEditor', () => mockStubModule());
jest.mock('../SourceEditor', () => mockStubModule());
jest.mock('../CategoryEditor', () => mockStubModule());
jest.mock('../AdminEditor', () => mockStubModule());
jest.mock('../WebPage', () => mockStubModule());
jest.mock('../Media', () => mockStubModule());
jest.mock('../ProfilePic', () => mockStubModule());
jest.mock('../ReaderDisplayOptionsMenu', () => mockStubModule());
jest.mock('../common/DropdownMenu', () => mockStubModule());
jest.mock('../common/Button', () => mockStubModule());
jest.mock('../LexiconEntryEditBox', () => mockStubModule());
jest.mock('../LexiconWysiwygValue', () => mockStubModule());
jest.mock('../sefaria/strapiSelection', () => mockStubModule());
jest.mock('../sefaria/launcherOffset', () => mockStubModule());
jest.mock('../sefaria/sefariaJquery', () => mockStubModule());
jest.mock('react-image-crop', () => mockStubModule());
jest.mock('react-tag-autocomplete', () => mockStubModule());
jest.mock('react-simple-wysiwyg', () => mockStubModule());
jest.mock('react-markdown', () => mockStubModule());
jest.mock('dompurify', () => mockStubModule());
jest.mock('json-edit-react', () => mockStubModule());
jest.mock('../sefaria/trackG4', () => ({ __esModule: true, default: { gtagClick: (e, onClick) => onClick(e) } }));
jest.mock('../sefaria/util', () => ({ __esModule: true, default: { handleKeyboardClick: () => {} } }));
jest.mock('../sefaria/sefaria', () => {
  const saved = { items: [] };
  return {
    __esModule: true,
    default: {
      _: (k) => k,
      _r: (ref) => ref,
      interfaceLang: 'english',
      saved,
      track: { event: jest.fn() },
      getSavedItem: ({ ref }) => saved.items.find((item) => item.ref === ref),
      toggleSavedItem: jest.fn(),
    },
  };
});

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import { SaveButton } from '../Misc';
import { SaveToFavoritesButton } from '../ConnectionsPanel';
import { generateContentForModal, SignUpModalKind } from '../sefaria/signupModalContent';

const historyObject = { ref: 'Genesis 1:3', versions: {} };
const OUTLINE_STAR = '/static/icons/lucide_star.svg';
const FILLED_STAR = '/static/icons/lucide_star_filled.svg';

describe.each([
  ['SaveButton', SaveButton, '.saveButton'],
  ['SaveToFavoritesButton', SaveToFavoritesButton, 'button.saveToFavorites'],
])('%s', (name, SaveControl, selector) => {
  let container, toggleSignUpModal;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    toggleSignUpModal = jest.fn();
    Sefaria.saved.items = [];
    // Like the server: saves the passage when it is not saved, removes it when it is.
    Sefaria.toggleSavedItem.mockImplementation(async ({ ref }) => {
      Sefaria.saved.items = Sefaria.getSavedItem({ ref }) ? [] : [{ ref }];
    });
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  });

  const render = () =>
    act(() => {
      ReactDOM.render(<SaveControl historyObject={historyObject} toggleSignUpModal={toggleSignUpModal} />, container);
    });
  const click = () =>
    act(async () => {
      container.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
  const star = () => container.querySelector(`${selector} img`).getAttribute('src');

  it('is an outline star that fills when the passage is saved, and empties when it is removed', async () => {
    render();
    expect(star()).toBe(OUTLINE_STAR);
    await click();
    expect(Sefaria.toggleSavedItem).toHaveBeenCalledWith(historyObject);
    expect(star()).toBe(FILLED_STAR);
    await click();
    expect(star()).toBe(OUTLINE_STAR);
  });

  it('opens the Save sign-up modal for a logged-out reader', async () => {
    Sefaria.toggleSavedItem.mockRejectedValue('notSignedIn');
    render();
    await click();
    expect(toggleSignUpModal).toHaveBeenCalledWith(SignUpModalKind.Save);
    expect(star()).toBe(OUTLINE_STAR);
  });
});

describe('SaveToFavoritesButton', () => {
  let container;
  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
  });
  afterEach(() => {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  });

  const render = (items) => {
    Sefaria.saved.items = items;
    act(() => {
      ReactDOM.render(<SaveToFavoritesButton historyObject={historyObject} toggleSignUpModal={() => {}} />, container);
    });
    return container.querySelector('button.saveToFavorites');
  };

  it('says "Save to Favorites", with no check, when the passage is not saved', () => {
    const button = render([]);
    expect(button.textContent).toBe('connections_panel.save_to_favorites');
    expect(button.querySelector('.saveToFavoritesCheck')).toBeNull();
  });

  it('says "Saved to Favorites", with a check and no tooltip, when the passage is saved', () => {
    const button = render([{ ref: historyObject.ref }]);
    expect(button.textContent).toBe('connections_panel.saved_to_favorites');
    expect(button.querySelector('.saveToFavoritesCheck')).not.toBeNull();
    expect(button.classList.contains('tooltip-toggle')).toBe(false);
  });
});

describe('the Save sign-up modal', () => {
  it('pitches Currently Learning with the white star and history icons', () => {
    const icons = generateContentForModal(SignUpModalKind.Save).contentList.map((bullet) => bullet.icon);
    expect(icons).toEqual(expect.arrayContaining(['lucide-star-white.svg', 'history-white.svg']));
  });
});
