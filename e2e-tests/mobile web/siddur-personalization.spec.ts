import { test, expect } from '@playwright/test';
import { goToPageWithLang, hideAllModalsAndPopups } from '../utils';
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
 * URLs are matched with either a literal or an encoded comma: the app's own links encode it
 * (Sefaria.normRef gives /Siddur_Sefard%2C_Weekday_Mincha%2C_Korbanot).
 *
 * Tests run anonymously: a fresh browser context has no siddur_nusach cookie, so no nusach is
 * known when each test starts.
 *
 * Runs under playwright.mobileweb.config.ts (Pixel 5 / iPhone 13, < 843px).
 */

const SIDDUR_HOME = `${MODULE_URLS.EN.LIBRARY}/siddur`;
const SEFARD_PASSAGE = `${MODULE_URLS.EN.LIBRARY}/Siddur_Sefard,_Weekday_Mincha,_Amidah`;

test.describe('Siddur personalization (mobile web)', () => {
  test('SIDDUR-001: /siddur — pick a nusach and open Mincha in that nusach’s book', async ({ context }) => {
    const page = await goToPageWithLang(context, SIDDUR_HOME, LANGUAGES.EN);
    const pm = new PageManager(page, LANGUAGES.EN);
    test.skip(!(await pm.onSiddur().isFeatureOn()), 'siddur_personalization is off in this sandbox');

    await pm.onSiddur().chooseNusachOnHome('sefard');
    await pm.onSiddur().openStarterLink('mincha');

    await expect(page).toHaveURL(/\/Siddur_Sefard(,|%2C)_Weekday_Mincha(,|%2C)_Korbanot/, { timeout: t(20000) });
  });

  test('SIDDUR-002: picker over a Siddur Sefard passage — preselected, continue, gone on reload', async ({
    context,
  }) => {
    const page = await goToPageWithLang(context, SEFARD_PASSAGE, LANGUAGES.EN);
    const pm = new PageManager(page, LANGUAGES.EN);
    test.skip(!(await pm.onSiddur().isFeatureOn()), 'siddur_personalization is off in this sandbox');

    await expect(pm.onSiddur().picker).toBeVisible({ timeout: t(20000) });
    await expect(pm.onSiddur().pickerOption('sefard')).toBeChecked();
    await pm.onSiddur().continueInPicker();
    await expect(page).toHaveURL(/\/Siddur_Sefard(,|%2C)_Weekday_Mincha(,|%2C)_Amidah/);

    await page.reload();
    await hideAllModalsAndPopups(page);
    await expect(page.locator('.readerControlsOuter').first()).toBeVisible({ timeout: t(30000) });
    await expect(pm.onSiddur().picker).toHaveCount(0);
  });

  test('SIDDUR-003: switcher — Sefard Mincha Amidah to Edot HaMizrach lands on its Mincha link', async ({
    context,
  }) => {
    const page = await goToPageWithLang(context, SEFARD_PASSAGE, LANGUAGES.EN);
    const pm = new PageManager(page, LANGUAGES.EN);
    test.skip(!(await pm.onSiddur().isFeatureOn()), 'siddur_personalization is off in this sandbox');

    await expect(pm.onSiddur().picker).toBeVisible({ timeout: t(20000) });
    await pm.onSiddur().closePicker();
    await pm.onSiddur().switchNusach('edot');

    await expect(page).toHaveURL(/\/Siddur_Edot_HaMizrach(,|%2C)_Weekday_Mincha(,|%2C)_Offerings/, {
      timeout: t(20000),
    });
  });
});
