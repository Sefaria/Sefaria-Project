/**
 * Community books: how the client reads a book's title off a ref, and what a related-links 404 does.
 * An unapproved book has no public related content, so for a book the preview endpoint served, a 404
 * completes the caller with an empty payload; every other 404 stays an error.
 */
import Sefaria from '../sefaria/sefaria';

const notFound = () => Promise.reject({ status: 404 });

describe('community book title from a ref', () => {
  test.each([
    ['Some Book 1', 'Some Book'],
    ['Some Book 1:2-3', 'Some Book'],
    ['Some Book 1-2', 'Some Book'],
    ['Some_Book_1:2', 'Some Book'],
    ['My-Book 1', 'My-Book'],
    ['My-Book 1:2-3:4', 'My-Book'],
    ['Alpha-Beta-Gamma 2a-3b', 'Alpha-Beta-Gamma'],
  ])('%s is the title %s', (ref, title) => {
    expect(Sefaria._communityTitleFromRef(ref)).toBe(title);
  });
});

describe('relatedApi on a 404', () => {
  beforeEach(() => {
    Sefaria._uid = 7;
    Sefaria.virtualBooks = [];
    Sefaria.booksDict = {};
    Sefaria._communityPreviewTitles = {};
    Sefaria._related = {};
    Sefaria._ajaxObjects = {};
    Sefaria._ApiPromise = jest.fn(notFound);
  });

  test('a book the preview served completes the caller with an empty related payload', async () => {
    Sefaria._communityPreviewTitles[Sefaria._communityPreviewKey('My-Book')] = true;
    const callback = jest.fn();

    await Sefaria.relatedApi('My-Book 1', callback);

    expect(callback).toHaveBeenCalledTimes(1);
    expect(callback.mock.calls[0][0]).toMatchObject({ links: [], notes: [], sheets: [], topics: [] });
  });

  test('any other ref keeps the error and never calls back', async () => {
    const callback = jest.fn();

    await expect(Sefaria.relatedApi('Genesis 1', callback)).rejects.toMatchObject({ status: 404 });

    expect(callback).not.toHaveBeenCalled();
  });

  test('a book the preview served for another user is not exempt', async () => {
    Sefaria._communityPreviewTitles['8|My-Book'] = true;
    const callback = jest.fn();

    await expect(Sefaria.relatedApi('My-Book 1', callback)).rejects.toMatchObject({ status: 404 });
  });
});
