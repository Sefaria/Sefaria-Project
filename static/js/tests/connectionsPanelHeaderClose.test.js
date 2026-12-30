/**
 * The close button of the Resources panel on mobile web (the single-panel layout).
 * Multi-panel has its own close button, which removes the panel from the reader.
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    _: (key) => key,
    _siteSettings: { TORAH_SPECIFIC: false },
    palette: { categoryColor: () => '#000000' },
    util: {
      getScrollbarWidth: () => 0,
      removeUrlParam: () => '/Genesis.1.1',
      replaceUrlParam: () => '/Genesis.1.1?with=all',
    },
  },
}));
jest.mock('../sefaria/util', () => ({ __esModule: true, default: { handleKeyboardClick: () => {} } }));
jest.mock('../sefaria/sefariaJquery', () => ({ __esModule: true, default: () => ({ css: () => {} }) }));
jest.mock('../ConnectionFilters', () => ({
  __esModule: true,
  RecentFilterSet: () => <div className="recentFilterSet" />,
}));
jest.mock('../Misc', () => ({
  __esModule: true,
  InterfaceText: ({ text, children }) => (text ? text.en : children),
  EnglishText: ({ children }) => children,
  HebrewText: () => null,
  LanguageToggleButton: () => null,
  CloseButton: ({ onClick }) => <a className="multiPanelClose" onClick={onClick} />,
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import ConnectionsPanelHeader from '../ConnectionsPanelHeader';

let container;
let closePanel;
let closeConnectionsInPanel;

const renderHeader = (props) => {
  act(() => {
    ReactDOM.render(
      <ConnectionsPanelHeader
        connectionsMode="Resources"
        multiPanel={false}
        interfaceLang="english"
        setConnectionsMode={jest.fn()}
        setConnectionsCategory={jest.fn()}
        closePanel={closePanel}
        closeConnectionsInPanel={closeConnectionsInPanel}
        {...props}
      />,
      container
    );
  });
};
const closeButton = () => container.querySelector('button[aria-label="common.close"]');

beforeEach(() => {
  closePanel = jest.fn();
  closeConnectionsInPanel = jest.fn();
  container = document.createElement('div');
  document.body.appendChild(container);
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});

describe('ConnectionsPanelHeader close button on mobile web', () => {
  test.each([
    ['the top level', { connectionsMode: 'Resources' }],
    ['a tool', { connectionsMode: 'About' }],
    ['a list of connections', { connectionsMode: 'TextList', previousCategory: 'Commentary' }],
  ])('returns to the text from %s', (_, props) => {
    renderHeader(props);

    act(() => {
      closeButton().dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });

    expect(closeConnectionsInPanel).toHaveBeenCalledTimes(1);
    expect(closePanel).not.toHaveBeenCalled();
  });

  test('is not added to the multi-panel header, which has its own', () => {
    renderHeader({ multiPanel: true });

    expect(closeButton()).toBeNull();
    expect(container.querySelector('.multiPanelClose')).not.toBeNull();
  });
});
