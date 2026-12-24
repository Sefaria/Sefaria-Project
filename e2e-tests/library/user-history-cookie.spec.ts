import { test, expect, Page } from '@playwright/test';
import { goToPageWithLang, hideAllModalsAndPopups } from '../utils';
import { LANGUAGES, t } from '../globals';
import { PageManager } from '../pages/pageManager';
import { MODULE_URLS } from '../constants';

/**
 * UHC — logged-out `user_history` cookie size.
 *
 * A logged-out user's reading history is kept in a cookie rather than the
 * database. The browser sends that cookie on every request, sharing one
 * ~8kB `Cookie:` header with sessionid, csrftoken, _ga and the rest; overrunning
 * it returns `400 Request Header Or Cookie Too Large` from nginx before Django
 * runs. `Sefaria._trimUserHistoryForCookie` caps the value at
 * `Sefaria.MAX_ANON_HISTORY_BYTES` before writing it. It keeps one entry per
 * book, the latest place in it, for the newest `Sefaria.ANON_HISTORY_MAX_BOOKS` books.
 *
 * These tests must run logged OUT — `saveUserHistory` only touches the cookie
 * when `Sefaria._uid` is falsy; a logged-in user POSTs to /api/profile/sync
 * instead. Hence `goToPageWithLang`, not `goToPageWithUser`.
 */
test.describe('Library — logged-out user_history cookie', () => {
  let page: Page;
  let pm: PageManager;

  test.beforeEach(async ({ context }) => {
    page = await goToPageWithLang(context, MODULE_URLS.EN.LIBRARY, LANGUAGES.EN);
    pm = new PageManager(page, LANGUAGES.EN);
    await hideAllModalsAndPopups(page);

    // A stale webpack bundle serves the pre-fix code and every assertion below
    // becomes meaningless, so fail loudly and specifically instead.
    expect(
      await pm.onUserHistoryCookie().isTrimmingCodeLoaded(),
      'Sefaria._trimUserHistoryForCookie missing — the target is serving a bundle without the cookie-trimming fix'
    ).toBe(true);
    expect(await pm.onUserHistoryCookie().isLoggedOut()).toBe(true);

    // Independent ceiling. Every assertion below compares the cookie against the
    // app's own `MAX_ANON_HISTORY_BYTES`, which would keep passing if someone
    // raised that constant to 50000 — so pin the constant itself here, once.
    expect(
      await pm.onUserHistoryCookie().maxHistoryBytes(),
      'MAX_ANON_HISTORY_BYTES raised above 3000 — re-check the nginx 8kB header budget'
    ).toBeLessThanOrEqual(3000);

    await pm.onUserHistoryCookie().clearHistoryCookie();
  });

  // Seven books, oldest first: two more than the cookie keeps.
  const SEVEN_BOOKS = ['Genesis 3:1', 'Exodus 3:1', 'Leviticus 3:1', 'Numbers 3:1', 'Deuteronomy 3:1', 'Joshua 3:1', 'Judges 3:1'];

  test('UHC-001: cookie keeps one entry per book, for the newest books, within the byte budget', async () => {
    test.setTimeout(t(120000));

    await pm.onUserHistoryCookie().saveHistoryEntries(SEVEN_BOOKS);

    const books = await pm.onUserHistoryCookie().cookieBooks();
    const maxBooks = await pm.onUserHistoryCookie().maxBooks();
    // Upper bound is the contract: the trim must never let the value exceed the
    // budget. It is allowed to land exactly on it, so this is `<=`, not `<`.
    expect(await pm.onUserHistoryCookie().cookieBytes()).toBeLessThanOrEqual(
      await pm.onUserHistoryCookie().maxHistoryBytes()
    );
    expect(books).toHaveLength(maxBooks);
    expect(new Set(books).size).toBe(books.length);
  });

  test('UHC-002: a new place in a book replaces that book\'s entry and moves it to the front', async () => {
    test.setTimeout(t(120000));

    await pm.onUserHistoryCookie().saveHistoryEntries(['Genesis 1:1', 'Exodus 1:1', 'Genesis 40:1']);

    expect(await pm.onUserHistoryCookie().cookieRefs()).toEqual(['Genesis 40:1', 'Exodus 1:1']);
  });

  test('UHC-003: newest books are kept and oldest are evicted', async () => {
    test.setTimeout(t(120000));

    await pm.onUserHistoryCookie().saveHistoryEntries(SEVEN_BOOKS);
    const refs = await pm.onUserHistoryCookie().cookieRefs();
    const maxBooks = await pm.onUserHistoryCookie().maxBooks();

    expect(refs).toEqual(SEVEN_BOOKS.slice(-maxBooks).reverse());
  });
});
