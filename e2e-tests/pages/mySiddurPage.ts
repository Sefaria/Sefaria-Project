import { BrowserContext, Locator, Page, expect } from '@playwright/test';
import { HelperBase } from './helperBase';
import { LANGUAGES, t } from '../globals';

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
    return announcement.getAttribute('data-switch-how');
  }

  /** Whether siddur_personalization is on in this environment's client remote config. */
  async isFeatureOn(): Promise<boolean> {
    await this.page.waitForFunction(() => typeof (window as any).Sefaria !== 'undefined', null, { timeout: t(30000) });
    return this.page.evaluate(() => !!(window as any).Sefaria?.remoteConfig?.siddur_personalization);
  }

  /** The reader's choice as the page knows it: [nusach, book]. */
  async knownChoice(): Promise<[string | null, string | null]> {
    const id = await this.page.evaluate(() => (window as any).Sefaria.siddurId as string | null);
    return this.choiceOf(id);
  }

  /** [nusach, book] of a siddur id, from the server's list; nulls for none. */
  private async choiceOf(id: string | null): Promise<[string | null, string | null]> {
    for (const n of await this.catalog()) {
      const b = n.books.find((x) => x.id === id);
      if (b) return [n.key, b.title];
    }
    return [null, null];
  }

  /** The permanent id of an offered siddur, which is what a saved choice holds. */
  private async idOf(book: string): Promise<string> {
    const b = (await this.catalog()).flatMap((n) => n.books).find((x) => x.title === book);
    if (!b) throw new Error(`My Siddur offers no siddur titled "${book}"`);
    return b.id;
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

  /** The current siddur as the display menu names it, e.g. "Sefard · Standard". Leaves the menu closed. */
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
    await this.choose(nusach, book);
    await this.continueWithoutSaving();
    await expect(this.sheet).toHaveCount(0);
  }

  /** Ends the visit: drops the session cookies a browser loses when it closes. */
  async endVisit(): Promise<void> {
    await this.page
      .context()
      .clearCookies({ name: /^siddur_(choice|picker_seen)$/ });
  }

  /** Saves a logged-in reader's choice directly (test set-up), through the profile API. */
  async saveChoice(book: string): Promise<void> {
    await this.page.evaluate(
      (id) => (window as any).Sefaria.editProfileAPI({ settings: { siddur: id } }),
      await this.idOf(book),
    );
  }

  /** Removes a logged-in reader's saved choice (test clean-up), through the profile API. */
  async clearSavedChoice(): Promise<void> {
    await this.page.evaluate(() => (window as any).Sefaria.editProfileAPI({ settings: { siddur: '' } }));
  }

  // ---- Names: the siddurim offered, as the server sends them (Sefaria.siddurBooks) ------------------

  /** The nusachim and siddurim the page offers, from the one server list (SIDDUR_BOOKS). */
  async catalog(): Promise<SiddurNusach[]> {
    await this.page.waitForFunction(() => !!(window as any).Sefaria?.siddurBooks, null, { timeout: t(30000) });
    return this.page.evaluate(() => (window as any).Sefaria.siddurBooks.nusachim);
  }

  /** A nusach's key from any of its names (English or Hebrew), e.g. "Edot HaMizrach" or "ספרד" -> "edot"/"sefard". */
  async nusachKey(name: string): Promise<string> {
    const n = (await this.catalog()).find((x) => x.key === name || Object.values(x.names).includes(name));
    if (!n) throw new Error(`My Siddur offers no nusach named "${name}"`);
    return n.key;
  }

  /** A siddur's book title and nusach from its title or a nickname in either language, e.g. "Metsuda". */
  async book(name: string): Promise<{ title: string; nusach: string }> {
    for (const n of await this.catalog()) {
      const b = n.books.find((x) => x.title === name || Object.values(x.nickname).includes(name));
      if (b) return { title: b.title, nusach: n.key };
    }
    throw new Error(`My Siddur offers no siddur named "${name}"`);
  }

  // ---- The sheet ------------------------------------------------------------------------------------

  async expectOpen(): Promise<void> {
    await expect(this.sheet).toBeVisible({ timeout: t(30000) });
  }

  /**
   * Waits until React has taken over the server-rendered page. My Siddur and the menu note decide whether to
   * show by themselves as ReaderApp mounts, in the same task, so once this returns both have decided: a check
   * that one is absent is then a real check, with no fixed wait.
   */
  async waitForMount(): Promise<void> {
    await this.page.waitForFunction(() => {
      const el = document.querySelector('.readerControlsOuter, .bookPage');
      return !!el && Object.keys(el).some((k) => /^__react(Props|EventHandlers|Fiber|InternalInstance)\$/.test(k));
    }, null, { timeout: t(30000) });
  }

  /** The sheet stays closed on the page just loaded. */
  async expectStaysClosed(): Promise<void> {
    await this.waitForMount();
    await expect(this.sheet).toHaveCount(0);
  }

  /** No note points to My Siddur in the menu on the page just loaded. */
  async expectNoMenuNote(): Promise<void> {
    await this.waitForMount();
    await expect(this.menuNote).toHaveCount(0);
  }

  /** The nusachim offered, by the name the interface language shows, in order. */
  async offeredNusachNames(): Promise<string[]> {
    const cls = this.language === LANGUAGES.HE ? '.mySiddurNusachNameHe' : '.mySiddurNusachNameEn';
    await expect(this.sheet.locator('.mySiddurNusachLabel').first()).toBeVisible({ timeout: t(15000) });
    return (await this.sheet.locator(`.mySiddurNusachLabel ${cls}`).allInnerTexts()).map((s) => s.trim());
  }

  /** How many English nusach names the sheet shows (the Hebrew interface shows none). */
  englishNusachNames(): Locator {
    return this.sheet.locator('.mySiddurNusachNameEn');
  }

  /** The siddurim listed under the selected nusach, by the nickname the interface language shows. */
  async listedSiddurim(): Promise<string[]> {
    await expect(this.sheet.locator('.mySiddurVersion').first()).toBeVisible({ timeout: t(10000) });
    return (await this.sheet.locator('.mySiddurVersion span').allInnerTexts()).map((s) => s.trim());
  }

  /** Every list of siddurim in the sheet (shown only for a selected nusach with more than one). */
  get siddurLists(): Locator {
    return this.sheet.locator('.mySiddurVersions');
  }

  /** Closes the sheet with ✕ and waits for it to go. */
  async closeSheet(): Promise<void> {
    await this.close();
    await expect(this.sheet).toHaveCount(0, { timeout: t(10000) });
  }

  /** Chooses a nusach and, when it has more than one siddur, the siddur, by title. */
  async choose(nusach: string, book?: string): Promise<void> {
    await this.chooseNusach(nusach);
    if (book && (await this.catalog()).find((n) => n.key === nusach)!.books.length > 1) {
      await this.chooseVersion(book);
    }
  }

  // ---- Where the reader is --------------------------------------------------------------------------

  /** The ref (or book) in the address bar, as text: "/Siddur_Sefard,_Weekday_Mincha,_Amidah.3" -> "Siddur Sefard, Weekday Mincha, Amidah.3". */
  currentRefText(): string {
    return decodeURIComponent(new URL(this.page.url()).pathname).replace(/^\//, '').replace(/_/g, ' ');
  }

  /** The reader is on `ref` or a section or segment inside it (not a longer title that starts the same). */
  async expectReading(ref: string): Promise<void> {
    await expect
      .poll(
        () => {
          const here = this.currentRefText();
          return here === ref || (here.startsWith(ref) && /^[.:\s]/.test(here.slice(ref.length)));
        },
        { message: `reading "${ref}"`, timeout: t(30000) },
      )
      .toBe(true);
    await this.waitForReader();
  }

  /** The book's first section, where My Siddur in the menu opens it. */
  async firstSectionRef(book: string): Promise<string> {
    return this.page.evaluate(async (b) => (await (window as any).Sefaria.getIndexDetails(b)).firstSectionRef, book);
  }

  async expectTableOfContents(book: string): Promise<void> {
    await expect.poll(() => this.currentRefText(), { timeout: t(30000) }).toBe(book);
    await this.waitForTableOfContents();
  }

  // ---- The reader's choice --------------------------------------------------------------------------

  /** Remembers a choice for this visit only, as Continue without saving does: the session cookies (test set-up). */
  async chooseForVisit(book: string): Promise<void> {
    const url = this.page.url();
    await this.page.context().addCookies(
      [
        ['siddur_choice', await this.idOf(book)],
        ['siddur_picker_seen', '1'],
      ].map(([name, value]) => ({ name, value: encodeURIComponent(value), url })),
    );
  }

  /** The siddur saved on the account, as the server reads it on a fresh request (the profile, not this page's copy). */
  async savedBookOnServer(): Promise<string | null> {
    const html = await (await this.page.request.get(new URL('/texts', this.page.url()).toString())).text();
    const m = html.match(/"siddurId":\s*("(?:[^"\\]|\\.)*"|null)/);
    if (!m) throw new Error('The page has no siddurId prop');
    return (await this.choiceOf(JSON.parse(m[1])))[1];
  }

  // ---- The page header ------------------------------------------------------------------------------

  /** The reader header's Save (bookmark) button (the left buttons hold only a hidden placeholder for balance). */
  get bookmarkButton(): Locator {
    return this.page.locator('.readerControls .rightButtons .saveButton').first();
  }

  /** The reader header's usual text display (A/Aleph) button. */
  get displaySettingsButton(): Locator {
    return this.page.locator('.readerControls .readerOptionsTooltip').first();
  }

  // ---- The mobile menu ------------------------------------------------------------------------------

  get menuLink(): Locator {
    return this.page.getByTestId('my-siddur-menu-link');
  }

  /**
   * Taps My Siddur in the open mobile menu, once its link points at the book's first section (it points at the
   * book until that is looked up).
   */
  async openFromMenu(): Promise<void> {
    await expect(this.menuLink).toBeVisible({ timeout: t(10000) });
    const [, book] = await this.knownChoice();
    await expect
      .poll(
        () =>
          this.page.evaluate((title) => {
            const href = document.querySelector('[data-testid="my-siddur-menu-link"]')?.getAttribute('href') ?? '';
            return href !== '/' + (window as any).Sefaria.normRef(title);
          }, book),
        { timeout: t(15000) },
      )
      .toBe(true);
    await this.menuLink.tap();
  }

  async closeMenuNote(): Promise<void> {
    await expect(this.menuNote).toBeVisible({ timeout: t(10000) });
    await this.page.locator('.mySiddurMenuNoteClose').first().tap();
    await expect(this.menuNote).toHaveCount(0, { timeout: t(10000) });
  }

  // ---- The feature flag in the test browser ---------------------------------------------------------

  /**
   * Turns siddur_personalization on or off in every page this browser context loads, by rewriting the remote
   * config in the page's props. Nothing on the server changes. Turning it off also drops the server-rendered
   * markup's hydration marker, so the client renders the page afresh with the flag as given (React 16 would
   * otherwise keep the server's markup, rendered with the flag on).
   */
  static async forceFeature(context: BrowserContext, on: boolean): Promise<void> {
    await context.route('**/*', async (route) => {
      if (route.request().resourceType() !== 'document') return route.fallback();
      const response = await route.fetch();
      let body = await response.text();
      if (!body.includes('var DJANGO_VARS')) return route.fulfill({ response, body });
      const value = `"siddur_personalization": ${on}`;
      if (/"siddur_personalization":\s*(true|false)/.test(body)) {
        body = body.replace(/"siddur_personalization":\s*(true|false)/, value);
      } else {
        body = body.replace(/"remoteConfig":\s*\{(\s*\})?/, (m, empty) => `"remoteConfig": {${value}${empty ? '}' : ', '}`);
      }
      if (!on) {
        body = body.replace(/ data-reactroot=""/g, '').replace('</body>', '<div id="appLoading"></div></body>');
      }
      return route.fulfill({ response, body });
    });
  }
}

export type SiddurNusach = {
  key: string;
  names: Record<string, string>;
  books: { id: string; title: string; nickname: Record<string, string> }[];
};
