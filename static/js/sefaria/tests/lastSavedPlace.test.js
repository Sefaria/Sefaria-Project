/**
 * The welcome back card needs the place saved on an earlier visit, so the first save in a book on this page waits
 * until that place has been looked up.
 */
import Sefaria from '../sefaria';

const flush = () => new Promise((resolve) => setTimeout(resolve));
const save = (ref) => Sefaria.saveUserHistory({ ref, book: ref.split(' ')[0], versions: {} });

describe('saving a place, logged in', () => {
  let answerLookup;
  const original = {};
  const replaced = ['_uid', 'is_history_enabled', 'apiRequestWithBody', 'parseRef', 'currently_learning_prompts'];

  beforeEach(() => {
    replaced.forEach((key) => (original[key] = Sefaria[key]));
    Object.assign(Sefaria, {
      _uid: 1,
      is_history_enabled: true,
      currently_learning_prompts: { firstReadShown: true },
      parseRef: (ref) => ({ index: ref.split(' ')[0] }),
      apiRequestWithBody: jest.fn(() => new Promise((resolve, reject) => (answerLookup = { resolve, reject }))),
      _placeLookups: {},
      _booksSavedHere: new Set(),
    });
    original.post = $.post;
    $.post = jest.fn(() => Promise.resolve());
  });

  afterEach(() => {
    $.post = original.post;
    replaced.forEach((key) => (Sefaria[key] = original[key]));
  });

  test('the first save waits for the lookup, which the card shares', async () => {
    save('Exodus 3:12');
    const place = Sefaria.getLastSavedPlace('Exodus');
    await flush();
    expect($.post).not.toHaveBeenCalled();

    answerLookup.resolve([{ ref: 'Exodus 3:1' }]);
    expect((await place).ref).toBe('Exodus 3:1');
    await flush();
    expect($.post).toHaveBeenCalledTimes(1);
    expect(Sefaria.apiRequestWithBody).toHaveBeenCalledTimes(1);
  });

  test('a failed lookup does not lose the save', async () => {
    save('Exodus 3:12');
    answerLookup.reject(new Error('failed'));
    await flush();
    expect($.post).toHaveBeenCalledTimes(1);
  });

  test('later saves in the book, and saves when the card is stopped, look nothing up', () => {
    Sefaria._booksSavedHere.add('Exodus');
    save('Exodus 3:15');
    Sefaria.currently_learning_prompts = { firstReadShown: true, welcomeDone: true };
    save('Genesis 1:1');
    expect(Sefaria.apiRequestWithBody).not.toHaveBeenCalled();
    expect($.post).toHaveBeenCalledTimes(2);
  });
});
