import { Locator, Page, expect } from '@playwright/test';
import { HelperBase } from './helperBase';
import { t } from '../globals';

/**
 * My Siddur (siddur personalization): the sheet that chooses a nusach and siddur, and how a reader
 * gets to it. On siddur text pages the header has one settings-2 button (in place of the bookmark and
 * the A/Aleph); it opens the display menu, whose My Siddur section names the current siddur and has a
 * Change button that opens the sheet. Every action a reader takes is a method here, named for what the
 * reader does, so the Gherkin steps product adds later can bind to them without rewriting.
 *
 * Locators use the data-testid values set in static/js/MySiddurSheet.jsx, ReaderDisplayOptionsMenu.jsx
 * and Header.jsx: my-siddur-sheet, nusach-<key>, versions-<key>, version-<title slug>, my-siddur-save,
 * my-siddur-continue, my-siddur-close, my-siddur-change, my-siddur-menu-link; and the class names
 * mySiddurSettingsButton (the settings-2 button, which has no test id) and mySiddurMenuValue.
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

  /** The header's settings-2 button, on siddur text pages only. Its label is the interface language's, so it is found by class. */
  get settingsButton(): Locator {
    return this.page.locator('.mySiddurSettingsButton').first();
  }

  /** The display menu's My Siddur section: the current siddur's name, and Change. */
  get currentSiddur(): Locator {
    return this.page.locator('.mySiddurMenuValue').first();
  }

  get changeButton(): Locator {
    return this.page.getByTestId('my-siddur-change').first();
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

  /** The note that points to My Siddur in the mobile menu, once, after the first Save to my account. */
  get menuNote(): Locator {
    return this.page.locator('.mySiddurMenuNote').first();
  }

  get saveButton(): Locator {
    return this.page.getByTestId('my-siddur-save');
  }

  get continueButton(): Locator {
    return this.page.getByTestId('my-siddur-continue');
  }

  /** How the last switch landed (prayer, fallback, service or book), from its announcement. */
  async lastSwitchLanding(): Promise<string | null> {
    const announcement = this.page.getByTestId('my-siddur-switched');
    await expect(announcement).toBeAttached({ timeout: t(30000) });
    return announcement.getAttribute('data-anl-action');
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

  async close(): Promise<void> {
    await this.page.getByTestId('my-siddur-close').tap();
  }

  /** Opens the display menu from the settings-2 button, as far as its My Siddur section. */
  async openDisplayMenu(): Promise<void> {
    await expect(this.settingsButton).toBeVisible({ timeout: t(15000) });
    await this.settingsButton.tap();
    await expect(this.changeButton).toBeVisible({ timeout: t(10000) });
  }

  /** Closes the display menu: the settings-2 button toggles it. */
  async closeDisplayMenu(): Promise<void> {
    await this.settingsButton.tap();
    await expect(this.changeButton).toBeHidden({ timeout: t(10000) });
  }

  /** The current siddur as the display menu names it, e.g. "Sefard · Siddur Shalem". Leaves the menu closed. */
  async currentSiddurName(): Promise<string> {
    await this.openDisplayMenu();
    const name = (await this.currentSiddur.innerText()).trim();
    await this.closeDisplayMenu();
    return name;
  }

  /** Opens the sheet the way a reader does: settings-2, then Change in the display menu. */
  async openMySiddur(): Promise<void> {
    await this.openDisplayMenu();
    await this.changeButton.tap();
    await expect(this.sheet).toBeVisible({ timeout: t(10000) });
  }

  /**
   * The header still fits on a siddur page: the settings-2 button, the title and every header control
   * are on screen, and the button does not cover the title. Read in one evaluate, so it is atomic.
   */
  async expectHeaderFits(): Promise<void> {
    await expect(this.settingsButton).toBeVisible({ timeout: t(15000) });
    const layout = await this.page.evaluate(() => {
      const box = (el: Element | null) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width };
      };
      const header = document.querySelector('.readerControls');
      const controls = header ? [...header.querySelectorAll('.leftButtons > *, .rightButtons > *')] : [];
      return {
        viewport: window.innerWidth,
        button: box(document.querySelector('.mySiddurSettingsButton')),
        title: box(header?.querySelector('.readerTextToc') ?? null),
        controls: controls.map(box).filter((b) => b && b.width > 0),
      };
    });
    expect(layout.button, 'the button is in the header').not.toBeNull();
    expect(layout.title, 'the title is in the header').not.toBeNull();
    const onScreen = (b: { left: number; right: number }) => b.left >= -1 && b.right <= layout.viewport + 1;
    expect(onScreen(layout.button!), 'the button is on screen').toBe(true);
    expect(onScreen(layout.title!), 'the title is on screen').toBe(true);
    expect(layout.title!.width, 'the title keeps some width').toBeGreaterThan(60);
    for (const c of layout.controls) {
      expect(onScreen(c!), 'every header control is on screen').toBe(true);
    }
    const b = layout.button!;
    const title = layout.title!;
    const overlaps = b.left < title.right - 1 && b.right > title.left + 1 && b.top < title.bottom && b.bottom > title.top;
    expect(overlaps, 'the button does not cover the title').toBe(false);
  }

  /**
   * Chooses another siddur through settings-2 and Change, part-way through a prayer, with Continue without
   * saving (a logged-out reader's Save goes through login).
   */
  async switchTo(nusach: string, book?: string): Promise<void> {
    await this.openMySiddur();
    await this.chooseNusach(nusach);
    if (book) {
      await this.chooseVersion(book);
    }
    await this.continueWithoutSaving();
    await expect(this.sheet).toHaveCount(0);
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
