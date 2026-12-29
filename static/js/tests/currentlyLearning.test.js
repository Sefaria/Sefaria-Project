/**
 * Currently Learning rows show a text's place without the book's name.
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: { humanRef: (ref) => ref, index: () => null },
}));
jest.mock('../Misc', () => ({ InterfaceText: () => null }));
jest.mock('../common/DropdownMenu', () => ({ DropdownMenu: () => null }));
jest.mock('../common/Button', () => ({ __esModule: true, default: () => null }));
jest.mock('../auth/SignupOptions', () => ({ __esModule: true, default: () => null }));

import { getPlaceInBook } from '../currentlyLearning/books';

const item = (book, ref, he_ref, he = book) => ({ book, ref, he_ref, title: { en: book, he } });

describe('getPlaceInBook', () => {
  test('drops the book name', () => {
    expect(getPlaceInBook(item('Genesis', 'Genesis 6:3', 'בראשית ו׳:ג׳', 'בראשית'))).toEqual({
      en: '6:3',
      he: 'ו׳:ג׳',
    });
  });

  test("drops a complex text's name before the comma", () => {
    expect(getPlaceInBook(item('Zohar', 'Zohar, Bereshit 102:448')).en).toBe('Bereshit 102:448');
  });

  test('keeps a place that does not start with the book name', () => {
    expect(getPlaceInBook(item('Genesis', 'Bereshit 1:1')).en).toBe('Bereshit 1:1');
  });
});
