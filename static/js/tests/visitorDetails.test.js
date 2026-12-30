import Sefaria from '../sefaria/sefaria';
import { getCsrfToken } from '../sefaria/csrf';
import { addVisitorDetails } from '../sefaria/visitorDetails';

const DETAILS = { csrfToken: 'abc', countryCode: 'fr', translation_language_preference_suggestion: 'fr' };

beforeEach(() => {
  document.head.innerHTML = '<meta name="csrf-token" content="">';
  Sefaria.countryCode = null;
});

test('adds the CSRF token and the details to the page', async () => {
  const props = { countryCode: null, interfaceLang: 'english' };
  await addVisitorDetails(Promise.resolve(DETAILS), props);
  expect(getCsrfToken()).toBe('abc');
  expect(props).toEqual({
    countryCode: 'fr',
    translation_language_preference_suggestion: 'fr',
    interfaceLang: 'english',
  });
  expect(Sefaria.countryCode).toBe('fr');
});

test('the page starts also when the request fails', async () => {
  const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
  await addVisitorDetails(Promise.reject(503), {});
  expect(warn).toHaveBeenCalled();
  warn.mockRestore();
});

test("a slow request doesn't hold the page, and its details are added when it ends", async () => {
  let respond;
  await addVisitorDetails(new Promise((resolve) => (respond = resolve)), {}, 1);
  expect(Sefaria.countryCode).toBeNull();
  respond(DETAILS);
  await new Promise((resolve) => setTimeout(resolve));
  expect(getCsrfToken()).toBe('abc');
  expect(Sefaria.countryCode).toBe('fr');
});
