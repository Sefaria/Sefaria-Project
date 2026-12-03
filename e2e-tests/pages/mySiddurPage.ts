import { Locator, Page, expect } from '@playwright/test';
import { HelperBase } from './helperBase';
import { t } from '../globals';

/**
 * My Siddur (siddur personalization): the sheet that chooses a nusach and siddur, and the
 * header button that opens it. Every action a reader takes is a method here, named for what the
 * reader does, so the Gherkin steps product adds later can bind to them without rewriting.
 *
 * Locators use the data-testid values set in static/js/MySiddurSheet.jsx and ReaderPanel.jsx:
 * my-siddur-sheet, nusach-<key>, versions-<key>, version-<title slug>, my-siddur-save,
 * my-siddur-continue, my-siddur-login, my-siddur-close, my-siddur-button.
 */
export class MySiddurPage extends HelperBase {
  constructor(page: Page, language: string) {
    super(page, language);
  }

  /** The version test id for a book title (mirrors versionTestId in MySiddurSheet.jsx). */
  static versionTestId(title: string): string {
    return 'version-' + title.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  }

  get sheet(): Locator {
    return this.page.getByTestId('my-siddur-sheet');
  }

  get headerButton(): Locator {
    return this.page.getByTestId('my-siddur-button').first();
  }

  nusachCard(key: string): Locator {
    return this.page.getByTestId(`nusach-${key}`);
  }

  nusachRadio(key: string): Locator {
    return this.nusachCard(key).locator('input[type="radio"]');
  }

  versionList(key: string): Locator {
    return this.page.getByTestId(`versions-${key}`);
  }

  version(title: string): Locator {
    return this.page.getByTestId(MySiddurPage.versionTestId(title));
  }

  versionRadio(title: string): Locator {
    return this.version(title).locator('input[type="radio"]');
  }

  get saveButton(): Locator {
    return this.page.getByTestId('my-siddur-save');
  }

  get continueButton(): Locator {
    return this.page.getByTestId('my-siddur-continue');
  }

  /** Whether siddur_personalization is on in this environment's client remote config. */
  async isFeatureOn(): Promise<boolean> {
    await this.page.waitForFunction(() => typeof (window as any).Sefaria !== 'undefined', null, { timeout: t(30000) });
    return this.page.evaluate(() => !!(window as any).Sefaria?.remoteConfig?.siddur_personalization);
  }

  /** Whether `title` carries a nusach here (the tagging script has run in this environment). */
  async isTagged(title: string): Promise<boolean> {
    return this.page.evaluate((t) => !!(window as any).Sefaria?.index(t)?.nusach, title);
  }

  /** The reader's choice as the page knows it: [nusach, book]. */
  async knownChoice(): Promise<[string | null, string | null]> {
    return this.page.evaluate(() => [(window as any).Sefaria.siddurNusach, (window as any).Sefaria.siddurBook]);
  }

  /** Waits for the reader's header, so a sheet that would open by itself has had its chance. */
  async waitForReader(): Promise<void> {
    await expect(this.page.locator('.readerControlsOuter').first()).toBeVisible({ timeout: t(30000) });
  }

  /** Waits for a book's table of contents, with the same chance for the sheet to open. */
  async waitForTableOfContents(): Promise<void> {
    await expect(this.page.locator('.bookPage').first()).toBeVisible({ timeout: t(30000) });
  }

  async chooseNusach(key: string): Promise<void> {
    await this.nusachCard(key).tap();
  }

  async chooseVersion(title: string): Promise<void> {
    await this.version(title).tap();
  }

  async save(): Promise<void> {
    await this.saveButton.tap();
  }

  async continueWithoutSaving(): Promise<void> {
    await this.continueButton.tap();
  }

  async logInToKeep(): Promise<void> {
    await this.page.getByTestId('my-siddur-login').tap();
  }

  async close(): Promise<void> {
    await this.page.getByTestId('my-siddur-close').tap();
  }

  async openMySiddur(): Promise<void> {
    await this.headerButton.tap();
    await expect(this.sheet).toBeVisible({ timeout: t(10000) });
  }

  /** Ends the visit: drops the session cookies a browser loses when it closes. */
  async endVisit(): Promise<void> {
    await this.page
      .context()
      .clearCookies({ name: /^siddur_(nusach|book|picker_seen)$/ });
  }

  /** Saves a logged-in reader's choice directly (test set-up), through the profile API. */
  async saveChoice(nusach: string, book: string): Promise<void> {
    await this.page.evaluate(
      ([n, b]) => (window as any).Sefaria.editProfileAPI({ settings: { siddur: { nusach: n, book: b } } }),
      [nusach, book],
    );
  }

  /** Removes a logged-in reader's saved choice (test clean-up), through the profile API. */
  async clearSavedChoice(): Promise<void> {
    await this.page.evaluate(() => (window as any).Sefaria.editProfileAPI({ settings: { siddur: '' } }));
  }
}
