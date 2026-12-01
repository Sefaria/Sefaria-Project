import { test, expect } from '@playwright/test';
import { goToPageWithLang } from '../utils';
import { LANGUAGES, t } from '../globals';
import { PageManager } from '../pages/pageManager';
import { MODULE_URLS } from '../constants';

/**
 * Siddur personalization, phase 1 (sc-49282), on a phone.
 *
 * Needs a sandbox with the `siddur_personalization` flag on in the client remote config and
 * scripts/set_siddur_nusach.py run there (it tags Siddur Sefard, Siddur Edot HaMizrach,
 * The Koren Shalem Siddur; Ashkenaz and Weekday Siddur Chabad). With the flag off every test
 * skips: the feature is not deployed in that environment, which is a harness condition.
 *
 * Tests run anonymously: a fresh browser context has no siddur_nusach cookie, so no nusach is
 * known when each test starts.
 *
 * Runs under playwright.mobileweb.config.ts (Pixel 5 / iPhone 13, < 843px).
 */

const SIDDUR_HOME = `${MODULE_URLS.EN.LIBRARY}/siddur`;

test.describe('Siddur personalization (mobile web)', () => {
  test('SIDDUR-001: /siddur — pick a nusach and open Mincha in that nusach’s book', async ({ context }) => {
    const page = await goToPageWithLang(context, SIDDUR_HOME, LANGUAGES.EN);
    const pm = new PageManager(page, LANGUAGES.EN);
    test.skip(!(await pm.onSiddur().isFeatureOn()), 'siddur_personalization is off in this sandbox');

    await pm.onSiddur().chooseNusachOnHome('sefard');
    await pm.onSiddur().openStarterLink('mincha');

    await expect(page).toHaveURL(/\/Siddur_Sefard,_Weekday_Mincha,_Korbanot/, { timeout: t(20000) });
  });
});
