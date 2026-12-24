import { isViewingText } from '../panelMode';

describe('isViewingText', () => {
  test('a text, alone or with its connections', () => {
    expect(isViewingText({ mode: 'Text', menuOpen: null })).toBe(true);
    expect(isViewingText({ mode: 'TextAndConnections', menuOpen: null })).toBe(true);
  });

  test('not a table of contents or a menu over it, another kind of panel, or no panel', () => {
    expect(isViewingText({ mode: 'Text', menuOpen: 'book toc' })).toBe(false);
    expect(isViewingText({ mode: 'Menu', menuOpen: 'navigation' })).toBe(false);
    expect(isViewingText({ mode: 'Connections' })).toBe(false);
    expect(isViewingText(undefined)).toBe(false);
  });
});
