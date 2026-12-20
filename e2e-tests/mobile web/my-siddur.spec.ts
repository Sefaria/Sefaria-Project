import { test, expect, Page, BrowserContext } from '@playwright/test';
import { goToPageWithLang, goToPageWithUser, hideAllModalsAndPopups } from '../utils';
import { BROWSER_SETTINGS, LANGUAGES, t, testUser } from '../globals';
import { PageManager } from '../pages/pageManager';
import { MODULE_URLS } from '../constants';

/**
 * My Siddur (siddur personalization), mobile web.
 *
 * One test per behaviour in the implementation plan's "Behaviours" list, named in the same
 * words, so the Gherkin scenarios product writes later can bind to the page object
 * (pm.onMySiddur()) without rewriting.
 *
 * The feature shows nothing until two things hold in the environment under test: the
 * `siddur_personalization` flag is on in the client remote config, and the tagging script
 * (scripts/set_siddur_nusach.py) has given the siddurim a nusach. That is deployment state,
 * not data a test can adapt to, so the feature tests skip when either is missing and
 * behaviour 12 runs only when the flag is off. All refs are Siddur Sefard: the local dump may
 * lack Koren.
 *
 * The logged-in tests share one account's saved choice, so they run in series and each one
 * clears the choice it made.
 */

const LIBRARY = MODULE_URLS.EN.LIBRARY;
const SEFARD = 'Siddur Sefard';
// Ma Tovu, the first prayer of the morning; Siddur Ashkenaz has it too.
const PRAYER_PATH = '/Siddur_Sefard%2C_Upon_Arising%2C_Upon_Entering_Synagogue';
const PRAYER_URL = `${LIBRARY}${PRAYER_PATH}`;
const PRAYER_URL_PATTERN = /Siddur_Sefard(%2C|,)_Upon_Arising(%2C|,)_Upon_Entering_Synagogue/;
const TOC_URL = `${LIBRARY}/Siddur_Sefard`;
// Part-way through Ma Tovu: its second paragraph.
const MID_PRAYER_URL = `${PRAYER_URL}.2`;
// A prayer Weekday Siddur Chabad lacks; the map sends it to Chabad's Tefillin (its fallback).
const INTRODUCTORY_PRAYERS_URL = `${LIBRARY}/Siddur_Sefard%2C_Upon_Arising%2C_Introductory_Prayers`;
// A prayer Shabbat Siddur Sefard Linear lacks, with no fallback: the start of the morning service.
const TEFILIN_URL = `${LIBRARY}/Siddur_Sefard%2C_Upon_Arising%2C_Tefilin`;

async function skipUnlessFeatureIsLive(pm: PageManager): Promise<void> {
  const mySiddur = pm.onMySiddur();
  test.skip(!(await mySiddur.isFeatureOn()), 'siddur_personalization is off in this environment');
  test.skip(!(await mySiddur.isTagged(SEFARD)), 'the siddurim have no nusach here; run scripts/set_siddur_nusach.py');
}

async function openAnonymous(context: BrowserContext, url: string, toc = false): Promise<[Page, PageManager]> {
  const page = await goToPageWithLang(context, url, LANGUAGES.EN);
  const pm = new PageManager(page, LANGUAGES.EN);
  await hideAllModalsAndPopups(page);
  await (toc ? pm.onMySiddur().waitForTableOfContents() : pm.onMySiddur().waitForReader());
  return [page, pm];
}

async function openLoggedIn(context: BrowserContext, url: string): Promise<[Page, PageManager]> {
  const page = await goToPageWithUser(context, url, BROWSER_SETTINGS.enUser);
  const pm = new PageManager(page, LANGUAGES.EN);
  await hideAllModalsAndPopups(page);
  await pm.onMySiddur().waitForReader();
  return [page, pm];
}

test.describe('My Siddur — logged out', () => {
  test('First siddur text, never chosen', async ({ context }) => {
    const [, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();

    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });
    await expect(mySiddur.nusachRadio('sefard')).toBeChecked();
    await expect(mySiddur.versionRadio(SEFARD)).toBeChecked();
  });

  test('Table of contents', async ({ context }) => {
    const [, pm] = await openAnonymous(context, TOC_URL, true);
    await skipUnlessFeatureIsLive(pm);

    await expect(pm.onMySiddur().sheet).toHaveCount(0);
  });

  test('Versions', async ({ context }) => {
    const [, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    await mySiddur.chooseNusach('ashkenaz');
    await expect(mySiddur.versionList('ashkenaz')).toBeVisible();
    await expect(mySiddur.version('Siddur Ashkenaz')).toContainText('Metsuda');
    await expect(mySiddur.version('The Koren Shalem Siddur; Ashkenaz')).toContainText('Koren');

    await mySiddur.chooseNusach('edot');
    await expect(mySiddur.versionList('edot')).toHaveCount(0);
    await expect(mySiddur.versionList('ashkenaz')).toHaveCount(0);
  });

  test('Continue without saving', async ({ context }) => {
    const [page, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    await mySiddur.continueWithoutSaving();
    await expect(mySiddur.sheet).toHaveCount(0);

    // The choice holds for the visit: the next siddur page knows it and does not ask again.
    await page.goto(PRAYER_URL);
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    expect(await mySiddur.knownChoice()).toEqual(['sefard', SEFARD]);
    await expect(mySiddur.sheet).toHaveCount(0);

    // A later visit: the session cookies are gone, and My Siddur opens again.
    await mySiddur.endVisit();
    await page.goto(PRAYER_URL);
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });
  });

  test('Closing', async ({ context }) => {
    const [page, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    await mySiddur.close();
    await expect(mySiddur.sheet).toHaveCount(0);
    await expect(page).toHaveURL(PRAYER_URL_PATTERN);

    await page.goto(PRAYER_URL);
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    await expect(mySiddur.sheet).toHaveCount(0);
  });
});

test.describe('My Siddur — the settings button', () => {
  test('The settings button', async ({ context }) => {
    const [, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    // With no choice yet: the display menu names the open book's siddur.
    await mySiddur.close();
    await expect(mySiddur.sheet).toHaveCount(0);
    expect(await mySiddur.currentSiddurName()).toMatch(/^Sefard/);

    // Change opens the sheet; with a choice, the menu still names it.
    await mySiddur.openMySiddur();
    await mySiddur.continueWithoutSaving();
    await expect(mySiddur.sheet).toHaveCount(0);
    expect(await mySiddur.currentSiddurName()).toMatch(/^Sefard/);
    await mySiddur.expectHeaderFits();
  });

  test('Switch to the same prayer', async ({ context }) => {
    const [page, pm] = await openAnonymous(context, MID_PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });
    await mySiddur.close();

    await mySiddur.switchTo('ashkenaz', 'Siddur Ashkenaz');

    // The start of Ma Tovu in Siddur Ashkenaz: the section, with no paragraph.
    await expect(page).toHaveURL(
      /Siddur_Ashkenaz(%2C|,)_Weekday(%2C|,)_Shacharit(%2C|,)_Preparatory_Prayers(%2C|,)_Ma_Tovu(\?|$)/,
      { timeout: t(30000) }
    );
    expect(await mySiddur.lastSwitchLanding()).toBe('prayer');
    await expect.poll(() => mySiddur.currentSiddurName(), { timeout: t(30000) }).toMatch(/^Ashkenaz/);
  });

  test('Switch, prayer missing', async ({ context }) => {
    // To the mapped fallback.
    const [page, pm] = await openAnonymous(context, INTRODUCTORY_PRAYERS_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });
    await mySiddur.close();

    await mySiddur.switchTo('chabad');
    await expect(page).toHaveURL(/Weekday_Siddur_Chabad(%2C|,)_Shacharit(%2C|,)_Tefillin/, { timeout: t(30000) });
    expect(await mySiddur.lastSwitchLanding()).toBe('fallback');

    // To the start of the same service.
    await page.goto(TEFILIN_URL);
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    await mySiddur.switchTo('sefard', 'Shabbat Siddur Sefard Linear');
    await expect(page).toHaveURL(
      /Shabbat_Siddur_Sefard_Linear(%2C|,)_The_Morning_Prayers(%2C|,)_Upon_Arising_in_the_Morning/,
      { timeout: t(30000) }
    );
    expect(await mySiddur.lastSwitchLanding()).toBe('service');
  });
});

test.describe('My Siddur — the settings button, Hebrew interface', () => {
  // Not a behaviour: the plan's check that the header still fits on a phone in Hebrew.
  test('the header fits with the settings button, in Hebrew', async ({ context }) => {
    const page = await goToPageWithLang(context, `${MODULE_URLS.HE.LIBRARY}${PRAYER_PATH}`, LANGUAGES.HE);
    const pm = new PageManager(page, LANGUAGES.HE);
    await hideAllModalsAndPopups(page);
    const mySiddur = pm.onMySiddur();
    await mySiddur.waitForReader();
    await skipUnlessFeatureIsLive(pm);

    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });
    await mySiddur.close();
    expect(await mySiddur.currentSiddurName()).toMatch(/^ספרד/);
    await mySiddur.expectHeaderFits();
  });
});

test.describe('My Siddur — one account', () => {
  // These tests read and write the same account's saved choice.
  test.describe.configure({ mode: 'serial' });

  test('Save, logged out', async ({ context }) => {
    // The return trip through login is checked here with email login only; Google, Apple and a
    // new registration are checked by hand.
    test.slow();
    const [page, pm] = await openAnonymous(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    await mySiddur.chooseNusach('ashkenaz');
    await mySiddur.chooseVersion('Siddur Ashkenaz');
    await mySiddur.save();

    // Login, then the save-choice step, then back to the prayer in the chosen siddur.
    await expect(page).toHaveURL(/\/login\?next=.*save-choice/, { timeout: t(20000) });
    await pm.onLoginPage().loginAs(testUser);
    await expect(page).toHaveURL(/Siddur_Ashkenaz(%2C|,)_Weekday(%2C|,)_Shacharit/, { timeout: t(30000) });
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    expect(await mySiddur.knownChoice()).toEqual(['ashkenaz', 'Siddur Ashkenaz']);

    await mySiddur.clearSavedChoice();
  });

  test('Save, logged in', async ({ context }) => {
    const [page, pm] = await openLoggedIn(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await mySiddur.clearSavedChoice();
    await page.reload();
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    await expect(mySiddur.sheet).toBeVisible({ timeout: t(15000) });

    await mySiddur.save();
    await expect(mySiddur.sheet).toHaveCount(0);
    await expect(page).toHaveURL(PRAYER_URL_PATTERN);
    // The first save points out My Siddur's place in the menu.
    await expect(mySiddur.menuNote).toBeVisible({ timeout: t(10000) });

    await page.reload();
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    expect(await mySiddur.knownChoice()).toEqual(['sefard', SEFARD]);

    await mySiddur.clearSavedChoice();
  });

  test('A returning reader', async ({ context }) => {
    const [page, pm] = await openLoggedIn(context, PRAYER_URL);
    await skipUnlessFeatureIsLive(pm);
    const mySiddur = pm.onMySiddur();
    await mySiddur.saveChoice('sefard', SEFARD);

    // A later visit: no session cookies, and the choice comes from the account.
    await mySiddur.endVisit();
    await page.goto(PRAYER_URL);
    await hideAllModalsAndPopups(page);
    await mySiddur.waitForReader();
    expect(await mySiddur.knownChoice()).toEqual(['sefard', SEFARD]);
    await expect(mySiddur.sheet).toHaveCount(0);

    await mySiddur.clearSavedChoice();
  });
});

test.describe('My Siddur — flag off', () => {
  test('Flag off', async ({ context }) => {
    const [, pm] = await openAnonymous(context, PRAYER_URL);
    const mySiddur = pm.onMySiddur();
    test.skip(await mySiddur.isFeatureOn(), 'siddur_personalization is on in this environment');

    await expect(mySiddur.sheet).toHaveCount(0);
    await expect(mySiddur.settingsButton).toHaveCount(0);
  });
});
