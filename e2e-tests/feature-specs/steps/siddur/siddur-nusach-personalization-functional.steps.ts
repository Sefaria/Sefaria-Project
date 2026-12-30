// Steps for features/siddur/siddur-nusach-personalization-functional.feature (My Siddur, sc-49312).
//
// They need My Siddur on in the environment under test. CI turns it on in its throwaway database
// (build/ci/start-e2e-app.sh); anywhere else, see the e2e README.
//
// Every logged-in scenario uses the suite's one test account, and several change the siddur saved on
// it. Those take a lock shared by all workers for the whole scenario (accountLock below), so two of
// them never run at once; the rest still run in parallel.
import { mkdir, rmdir, stat } from 'fs/promises';
import { tmpdir } from 'os';
import { join } from 'path';
import { DataTable } from 'playwright-bdd';
import { Given, When, Then, After, expect, test, Visitor } from '../fixtures';
import { MySiddurPage } from '../../../pages/mySiddurPage';
import { LANGUAGES, t, testUser } from '../../../globals';

// ---- The test account's saved siddur ---------------------------------------------------------------

const LOCK = join(tmpdir(), 'sefaria-bdd-my-siddur-account.lock');
const STALE_LOCK_MS = 5 * 60 * 1000; // longer than any scenario: a lock this old was left by a killed run

/**
 * Holds the test account for the rest of this scenario, waiting for any other worker that holds it.
 * The time spent waiting is added to this scenario's timeout. Released by the After hook below.
 */
async function accountLock(visitor: Visitor): Promise<void> {
  if (visitor.notes.accountLock) return;
  const start = Date.now();
  for (;;) {
    try {
      await mkdir(LOCK);
      break;
    } catch (e: any) {
      if (e.code !== 'EEXIST') throw e;
      const age = await stat(LOCK).then(
        (s) => Date.now() - s.mtimeMs,
        () => 0
      );
      if (age > STALE_LOCK_MS) await rmdir(LOCK).catch(() => {});
      await new Promise((r) => setTimeout(r, 250));
    }
  }
  visitor.notes.accountLock = true;
  test.info().setTimeout(test.info().timeout + (Date.now() - start));
}

After(async ({ visitor }) => {
  if (visitor.notes.accountLock) await rmdir(LOCK).catch(() => {});
});

async function mySiddur(visitor: Visitor): Promise<MySiddurPage> {
  return (await visitor.pm()).onMySiddur();
}

/** The interface language's key for names in the siddur list: 'he' or 'en'. */
const nameLang = (visitor: Visitor) => (visitor.lang === LANGUAGES.HE ? 'he' : 'en');

// ---- Who the reader is and what they chose -------------------------------------------------------

Given('I have never chosen a siddur', async ({ visitor }) => {
  // A logged-out visitor starts in a fresh browser, with no choice. The test account may have one
  // saved from an earlier scenario, so it is removed.
  if (visitor.who === 'logged in') {
    await accountLock(visitor);
    await (await mySiddur(visitor)).clearSavedChoice();
  }
});

Given('I am logged in with {string} saved as my siddur', async ({ visitor }, name: string) => {
  visitor.who = 'logged in';
  await accountLock(visitor);
  const my = await mySiddur(visitor);
  const book = await my.book(name);
  await my.saveChoice(book.title);
});

Given('I have chosen {string} for this visit', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  const book = await my.book(name);
  await my.chooseForVisit(book.title);
});

Given('I continued without saving {string} on an earlier visit', async ({ visitor }, name: string) => {
  // Through My Siddur itself, on the book's first page, then the visit ends (its session cookies go).
  const my = await mySiddur(visitor);
  const book = await my.book(name);
  await visitor.goto(visitor.urlFor('Library', '/' + (await my.firstSectionRef(book.title)).replace(/ /g, '_')));
  await my.expectOpen();
  await my.choose(book.nusach, book.title);
  await my.continueWithoutSaving();
  await expect(my.sheet).toHaveCount(0, { timeout: t(10000) });
  await my.expectReading(await my.firstSectionRef(book.title));
  await my.endVisit();
});

Given('My Siddur is turned off', async ({ visitor }) => {
  await MySiddurPage.forceFeature(visitor.context, false);
});

// ---- The sheet -----------------------------------------------------------------------------------

Then('My Siddur opens', async ({ visitor }) => {
  await (await mySiddur(visitor)).expectOpen();
});

Then('My Siddur does not open', async ({ visitor }) => {
  await (await mySiddur(visitor)).expectStaysClosed();
});

Then('{string} is the selected nusach', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  await my.expectOpen();
  await expect(my.nusachRadio(await my.nusachKey(name))).toBeChecked();
});

Then('{string} is the selected siddur', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  await my.expectOpen();
  await expect(my.versionRadio((await my.book(name)).title)).toBeChecked();
});

Then('My Siddur offers these nusachim:', async ({ visitor }, table: DataTable) => {
  const my = await mySiddur(visitor);
  await my.expectOpen();
  expect(await my.offeredNusachNames()).toEqual(table.raw().map((row) => row[0]));
  if (visitor.lang === LANGUAGES.HE) {
    await expect(my.englishNusachNames()).toHaveCount(0);
  }
});

When('I choose the nusach {string}', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  await my.expectOpen();
  const key = await my.nusachKey(name);
  await my.chooseNusach(key);
  await expect(my.nusachRadio(key)).toBeChecked();
});

When('I choose the siddur {string}', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  const { title } = await my.book(name);
  await my.chooseVersion(title);
  await expect(my.versionRadio(title)).toBeChecked();
});

Then('My Siddur lists the siddurim {string}', async ({ visitor }, names: string) => {
  const my = await mySiddur(visitor);
  expect(await my.listedSiddurim()).toEqual(names.split(',').map((s) => s.trim()));
});

Then('My Siddur lists no siddurim', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await expect(my.siddurLists).toHaveCount(0);
  await expect(my.sheet.locator('.mySiddurVersion')).toHaveCount(0);
});

When('I continue without saving', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await my.continueWithoutSaving();
  await expect(my.sheet).toHaveCount(0, { timeout: t(15000) });
});

When('I close My Siddur', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await my.expectOpen();
  await my.closeSheet();
});

When('I change my siddur from the text display settings', async ({ visitor }) => {
  await (await mySiddur(visitor)).openMySiddur();
});

When('I switch to {string} using My Siddur', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  const book = await my.book(name);
  await my.switchTo(book.nusach, book.title);
});

// ---- Saving --------------------------------------------------------------------------------------

When('I save to my account', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await expect(my.saveButton).toBeEnabled({ timeout: t(10000) });
  await my.save();
});

Then('I am asked to log in or sign up', async ({ visitor }) => {
  const page = await visitor.page();
  await expect.poll(() => new URL(page.url()).pathname, { timeout: t(15000) }).toBe('/login');
  // The login page, with its ways to log in or sign up.
  await expect(page.getByRole('button', { name: /continue with email|המשך עם דוא״ל/i }).first()).toBeVisible({
    timeout: t(15000),
  });
});

// Currently Learning also says "I log in", going to the login page itself, so each feature has its own by tag.
When('I log in', { tags: '@sc-49312' }, async ({ visitor }) => {
  // The login My Siddur asked for: it saves the choice on the test account, so this holds the account.
  await accountLock(visitor);
  const pm = await visitor.pm();
  await pm.onLoginPage().submitEmailLogin(testUser);
  visitor.who = 'logged in';
  await expect
    .poll(async () => new URL((await visitor.page()).url()).pathname, { timeout: t(30000) })
    .not.toMatch(/^\/(login|api\/)/);
});

When('I log in on another browser', async ({ visitor }) => {
  await visitor.newBrowser();
  visitor.who = 'logged in';
});

Then("my account's saved siddur is {string}", async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  const { title } = await my.book(name);
  await expect.poll(() => my.savedBookOnServer(), { timeout: t(15000) }).toBe(title);
});

// ---- The note and the menu -----------------------------------------------------------------------

Then('a note points to My Siddur in the menu', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await expect(my.menuNote).toBeVisible({ timeout: t(15000) });
  await expect(my.menuNote).toContainText(await my.page.evaluate(() => (window as any).Sefaria._('my_siddur.title')));
});

When('I close the note about My Siddur in the menu', async ({ visitor }) => {
  await (await mySiddur(visitor)).closeMenuNote();
});

Then('no note points to My Siddur in the menu', async ({ visitor }) => {
  await (await mySiddur(visitor)).expectNoMenuNote();
});

When('I open My Siddur from the menu', async ({ visitor }) => {
  const pm = await visitor.pm();
  await pm.onMobileHamburger().waitForHeaderReady();
  await pm.onMobileHamburger().openMenu();
  await pm.onMySiddur().openFromMenu();
});

Then('the menu has no My Siddur', async ({ visitor }) => {
  const pm = await visitor.pm();
  await pm.onMobileHamburger().waitForHeaderReady();
  await pm.onMobileHamburger().openMenu();
  await expect(pm.onMySiddur().menuLink).toHaveCount(0);
});

// ---- Where the reader is -------------------------------------------------------------------------

Then('I am reading {string}', async ({ visitor }, ref: string) => {
  await (await mySiddur(visitor)).expectReading(ref);
});

Then('I am reading the start of {string}', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  const { title } = await my.book(name);
  await my.expectReading(await my.firstSectionRef(title));
});

Then('I see the table of contents of {string}', async ({ visitor }, name: string) => {
  const my = await mySiddur(visitor);
  await my.expectTableOfContents((await my.book(name)).title);
});

// ---- The page header and the text display settings ------------------------------------------------

Then('the page header has the usual bookmark and text display buttons', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await my.waitForReader();
  await expect(my.bookmarkButton).toBeVisible({ timeout: t(15000) });
  await expect(my.displaySettingsButton).toBeVisible();
  await expect(my.page.locator('.mySiddurSettingsButton')).toHaveCount(0);
});

Then('the page header has the siddur settings button', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await expect(my.settingsButton).toBeVisible({ timeout: t(15000) });
  await my.expectHeaderFits();
});

Then('the page header has no siddur settings button', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await my.waitForTableOfContents();
  await expect(my.page.locator('.mySiddurSettingsButton')).toHaveCount(0);
});

Then('the page header has no bookmark button', async ({ visitor }) => {
  const my = await mySiddur(visitor);
  await expect(my.settingsButton).toBeVisible({ timeout: t(15000) });
  await expect(my.bookmarkButton).toBeHidden();
});

When('I open the text display settings', async ({ visitor }) => {
  await (await mySiddur(visitor)).openDisplayMenu();
});

Then('the current siddur is {string}', async ({ visitor }, name: string) => {
  await expect((await mySiddur(visitor)).currentSiddur).toHaveText(name);
});

// Stubs added by CI (build/ci/bdd-stubs) for e2e-tests/feature-specs/features/siddur/siddur-nusach-personalization-functional.feature.
Then('the page header has the usual text display button', async ({ visitor }) => {
  // Step: And the page header has the usual text display button
  // From: e2e-tests/feature-specs/features/siddur/siddur-nusach-personalization-functional.feature:47:5
  throw new Error('Step not implemented yet: And the page header has the usual text display button');
});
