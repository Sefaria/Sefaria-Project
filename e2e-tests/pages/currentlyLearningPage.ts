import { Cookie, expect, Locator, Page } from '@playwright/test';
import { HelperBase } from './helperBase';
import { InterfaceStringsPage } from './interfaceStringsPage';
import { hideAllModalsAndPopups } from '../utils';
import { t } from '../globals';
// The Strapi suite's payload factory (plain JS): builds what /api/strapi/graphql-cache returns.
import * as strapiFactory from '../support/strapi-payload-factory.js';

// The factory is plain JS with no type declarations.
const { banner, modal, strapiPayload } = strapiFactory as any;

/** One read of a text: what the reader's client sends to history. `at` is epoch seconds. */
export interface Read {
  ref: string;
  at: number;
  versions?: Record<string, unknown>;
  secondary?: boolean;
}

/** A recent book as /api/profile/recent_books returns it. */
export interface RecentBook {
  book: string;
  ref: string;
  time_stamp: number;
  versions?: Record<string, unknown>;
}

/** The Currently Learning prompts' stored state (profile setting, or localStorage when logged out). */
export interface PromptState {
  welcomeDone?: boolean;
  welcomeShown?: number;
  firstReadShown?: boolean;
  welcomeShownOn?: Record<string, string>;
  signupStepShown?: boolean;
}

interface SavedItem {
  ref: string;
  versions?: Record<string, unknown>;
  time_stamp?: number;
}

/** How the server answers when the list asks for the account's recent books. */
export type HistoryAnswer = 'normal' | 'slow' | 'failing';

export type SignInProvider = 'google' | 'apple' | 'email';
export type StrapiMessage = 'banner' | 'modal';

const RECENT_BOOKS_API = '**/api/profile/recent_books*';
const PROMPTS_KEY = 'currently_learning_prompts';
const ANON_COOKIE = 'user_history';
const ANON_DAYS = 14;
const DAY = 24 * 60 * 60;
const ICONS = {
  star: 'lucide_star.svg',
  starFilled: 'lucide_star_filled.svg',
  history: 'lucide_history.svg',
  pen: 'lucide_square_pen.svg',
};
const PROVIDER_DESTINATIONS: Record<SignInProvider, RegExp> = {
  google: /accounts\.google\.com|\/accounts\/google\/login|\/api\/auth\/google/,
  apple: /appleid\.apple\.com|\/accounts\/apple\/login/,
  email: /\/register/,
};

const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const nowSeconds = () => Math.floor(Date.now() / 1000);

/**
 * Currently Learning (static/js/currentlyLearning/): the library
 * homepage's section, the header's history icon and its list, the History page's Texts view, and
 * the prompts that hang from the icon (first-read note, welcome back card, sign-up step).
 *
 * Also the test data behind them: a logged-in reader's history goes through the real endpoints
 * (/api/profile/sync, /api/profile), a logged-out reader's through the app's own
 * `Sefaria.saveUserHistory`, with the page clock moved to the time of each read.
 */
export class CurrentlyLearningPage extends HelperBase {
  private readonly strings: InterfaceStringsPage;
  private clockInstalled = false;
  private pendingProfileRequests = 0;
  private trackingProfileRequests = false;
  private nativeDialogs = 0;
  private releaseSlowHistory: () => void = () => {};
  private focusedControl?: Locator;

  constructor(page: Page, language: string) {
    super(page, language);
    this.strings = new InterfaceStringsPage(page, language);
  }

  // ---------------------------------------------------------------------------------------
  // Locators
  // ---------------------------------------------------------------------------------------

  private get homeSection() {
    return this.page.locator('section.currentlyLearning.clHome');
  }

  private get historyButton() {
    return this.page.locator('button.clHeaderButton').filter({ visible: true }).first();
  }

  private get dropdown() {
    return this.page.locator('.clDropdownPanel');
  }

  private get drawer() {
    return this.page.locator('.clDrawer[role="dialog"]');
  }

  private get panelBody() {
    return this.page.locator('.clPanelBody').filter({ visible: true }).first();
  }

  /** Real rows (not the pale samples) that are showing, wherever they are. */
  private get rows() {
    return this.page.locator('li.clRow:not(.clSample)').filter({ visible: true });
  }

  private get sampleRows() {
    return this.page.locator('ul.clSamples li.clSample');
  }

  private get interceptor() {
    return this.page.locator('.clInterceptor[role="dialog"]');
  }

  private get firstReadNote() {
    return this.page.locator('.clInterceptor.clFirstRead');
  }

  private get welcomeCard() {
    return this.page.locator('.clInterceptor.clWelcome');
  }

  private get signUpStep() {
    return this.page.locator('.clInterceptor.clSignUpStep');
  }

  private get allHistoryLink() {
    return this.page.locator('a.clAllHistory').filter({ visible: true }).first();
  }

  private get signUpLink() {
    return this.page.locator('a.clSignUpLink').filter({ visible: true }).first();
  }

  private get readerSaveButton() {
    return this.page.locator('.readerControls .rightButtons .saveButton').filter({ visible: true }).first();
  }

  private get saveToFavorites() {
    return this.page.locator('.saveToFavorites');
  }

  private get saveSignUpModal() {
    return this.page.locator('#interruptingMessageBox.sefariaModalBox');
  }

  private get languageToggle() {
    return this.page.locator('.languageToggle').filter({ visible: true });
  }

  private get translationBanner() {
    return this.page.locator('.readerControlsOuter .transLangPrefSuggBann').filter({ visible: true }).first();
  }

  private get readerBar() {
    return this.page.locator('.readerControls').filter({ visible: true }).first();
  }

  /** The row or homepage card for a text, by its index title. */
  private rowFor(book: string): Locator {
    return this.page
      .locator(`li.clRow[data-book="${book}"], li.clCard[data-book="${book}"]`)
      .filter({ visible: true })
      .first();
  }

  private providerButton(provider: SignInProvider): Locator {
    return this.page
      .locator('.clPanelBody, .clInterceptor')
      .locator(`.sefaria-signup-options [data-provider="${provider}"]`)
      .filter({ visible: true })
      .first();
  }

  private mainSegment(ref: string): Locator {
    return this.page.locator(`.readerPanelBox:not(.sidebar) .segment[data-ref="${ref}"]`).first();
  }

  // ---------------------------------------------------------------------------------------
  // Interface text (Weblate keys)
  // ---------------------------------------------------------------------------------------

  /** The wording of an interface-string key in this visitor's interface language, without markup. */
  text(key: string): string {
    return this.strings
      .localizedValue(key)
      .replace(/<[^>]+>/g, '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  /** Elements showing a key's wording: an element that is exactly it, or else one containing it. */
  private textLocator(key: string, scope: Page | Locator = this.page): Locator {
    const wording = this.text(key);
    return scope.getByText(wording, { exact: true }).or(scope.getByText(wording)).filter({ visible: true });
  }

  async expectTextVisible(key: string): Promise<void> {
    await expect(this.textLocator(key).first(), `interface text ${key} ("${this.text(key)}")`).toBeVisible({
      timeout: t(15000),
    });
  }

  /**
   * No element is exactly this wording: a tab's "Texts" is also a word in sentences. The site header's own links
   * ("Texts", "Topics") don't count: they are on every page.
   */
  async expectTextHidden(key: string): Promise<void> {
    const notHeaderLink = this.page.locator(':not(.header .textLink, .header .textLink *)');
    await expect(
      this.page.getByText(this.text(key), { exact: true }).and(notHeaderLink).filter({ visible: true }),
      `interface text ${key} ("${this.text(key)}") should not show`
    ).toHaveCount(0, { timeout: t(15000) });
  }

  /** The wording doesn't show until `seconds` after the page started to load. */
  async expectTextHiddenForFirst(key: string, seconds: number): Promise<void> {
    await this.expectTextHidden(key);
    const elapsed = await this.page.evaluate(() => performance.now());
    await this.page.waitForTimeout(Math.max(0, seconds * 1000 - elapsed));
    await this.expectTextHidden(key);
  }

  async expectTextWithin(key: string, seconds: number): Promise<void> {
    // The story's own number: TIMEOUT_MULTIPLIER may lengthen it for a slow machine, never shorten it.
    const ms = seconds * 1000;
    await expect(this.textLocator(key).first()).toBeVisible({ timeout: Math.max(ms, t(ms)) });
  }

  async clickText(key: string): Promise<void> {
    const target = this.textLocator(key).first();
    await expect(target).toBeVisible({ timeout: t(15000) });
    await target.click();
  }

  async expectTextAbove(upperKey: string, lowerKey: string): Promise<void> {
    const upper = this.textLocator(upperKey).first();
    const lower = this.textLocator(lowerKey).first();
    await expect(upper).toBeVisible({ timeout: t(15000) });
    await expect(lower).toBeVisible({ timeout: t(15000) });
    await expect
      .poll(async () => (await upper.boundingBox())!.y < (await lower.boundingBox())!.y, { timeout: t(10000) })
      .toBe(true);
  }

  /** The key's wording, then `value`, in one run of text ("You were last learning" + "Exodus 3:1"). */
  async expectTextFollowedBy(key: string, value: string): Promise<void> {
    const pattern = new RegExp(`${escapeRegExp(this.text(key))}\\s*${escapeRegExp(value)}`);
    await expect(this.page.getByText(pattern).filter({ visible: true }).first()).toBeVisible({ timeout: t(15000) });
  }

  async expectLinkWithText(key: string, href?: string): Promise<void> {
    const link = this.page
      .getByRole('link', { name: this.text(key) })
      .filter({ visible: true })
      .first();
    await expect(link).toBeVisible({ timeout: t(15000) });
    if (href) {
      await expect(link).toHaveAttribute('href', new RegExp(`${escapeRegExp(href)}/?$`));
    }
  }

  // ---------------------------------------------------------------------------------------
  // Clock
  // ---------------------------------------------------------------------------------------

  /**
   * Fake the page's timers (they keep running with real time). Must happen before the page under
   * test loads: a timer set before the clock is installed stays a real one.
   */
  async installClock(): Promise<void> {
    if (this.clockInstalled) return;
    await this.page.clock.install();
    this.clockInstalled = true;
    this.trackProfileRequests();
  }

  /** Move the page's clock to `time`, for this page and the ones that load after it. */
  async setToday(time: Date): Promise<void> {
    await this.installClock();
    await this.page.clock.setSystemTime(time);
  }

  /** Let `seconds` pass for the page, firing its timers, then let the saves they started finish. */
  async passSeconds(seconds: number): Promise<void> {
    if (!this.clockInstalled) {
      throw new Error(
        'The page clock is not installed: a Given step must call installClock() before the page under test loads.'
      );
    }
    await this.page.clock.runFor(Math.round(seconds * 1000));
    await this.waitForProfileRequests();
  }

  private trackProfileRequests(): void {
    if (this.trackingProfileRequests) return;
    this.trackingProfileRequests = true;
    const isProfile = (url: string) => url.includes('/api/profile');
    this.page.on('request', (request) => {
      if (isProfile(request.url())) this.pendingProfileRequests += 1;
    });
    const done = (request: { url(): string }) => {
      if (isProfile(request.url())) this.pendingProfileRequests = Math.max(0, this.pendingProfileRequests - 1);
    };
    this.page.on('requestfinished', done);
    this.page.on('requestfailed', done);
  }

  /** Saves of history and of the prompts' state go to /api/profile*: wait until none is in flight. */
  async waitForProfileRequests(): Promise<void> {
    await expect.poll(() => this.pendingProfileRequests, { timeout: t(15000) }).toBe(0);
  }

  // ---------------------------------------------------------------------------------------
  // The logged-in account (the shared test user: see the isolation note in the step file)
  // ---------------------------------------------------------------------------------------

  private async post(path: string, form: Record<string, string>): Promise<any> {
    const result = await this.page.evaluate(
      async ({ path, form }) => {
        const csrf =
          document.cookie
            .split('; ')
            .find((c) => c.startsWith('csrftoken='))
            ?.slice('csrftoken='.length) ?? '';
        const response = await fetch(path, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
          body: new URLSearchParams(form),
        });
        return { status: response.status, body: await response.text() };
      },
      { path, form }
    );
    if (result.status !== 200) throw new Error(`POST ${path} answered ${result.status}: ${result.body.slice(0, 300)}`);
    const data = JSON.parse(result.body);
    if (data?.error) throw new Error(`POST ${path} answered an error: ${JSON.stringify(data.error)}`);
    return data;
  }

  private async get(path: string): Promise<any> {
    return this.page.evaluate(async (path) => {
      const response = await fetch(path, { credentials: 'same-origin' });
      if (!response.ok) throw new Error(`GET ${path} answered ${response.status}`);
      return response.json();
    }, path);
  }

  async isLoggedIn(): Promise<boolean> {
    return this.page.evaluate(() => !!(window as any).Sefaria?._uid);
  }

  async expectLoggedIn(): Promise<void> {
    await expect.poll(() => this.isLoggedIn().catch(() => false), { timeout: t(30000) }).toBe(true);
  }

  private async updateProfile(update: Record<string, unknown>): Promise<void> {
    await this.post('/api/profile', { json: JSON.stringify(update) });
  }

  /** The account setting. Turning it off deletes the account's history and last places (the server does). */
  async setReadingHistory(enabled: boolean): Promise<void> {
    await this.updateProfile({ settings: { reading_history: enabled } });
  }

  /**
   * Empty the account's reading history and set its prompts' state. There is no delete endpoint:
   * turning the reading-history setting off is what wipes history, so it is turned off and back on
   * (or left off with `keepHistoryOff`).
   */
  async resetAccount(prompts: PromptState, { keepHistoryOff = false } = {}): Promise<void> {
    await this.setReadingHistory(false);
    const state = { welcomeDone: false, welcomeShown: 0, firstReadShown: true, ...prompts };
    await this.updateProfile({
      settings: { ...(keepHistoryOff ? {} : { reading_history: true }), [PROMPTS_KEY]: state },
    });
  }

  /** Reads as the reader's client reports them. The server keeps each read's own time. */
  async saveAccountReads(reads: Read[]): Promise<void> {
    const newestFirst = [...reads]
      .sort((a, b) => b.at - a.at)
      .map(({ ref, at, versions, secondary }) => ({
        ref,
        versions: versions ?? {},
        time_stamp: at,
        language: 'english',
        ...(secondary ? { secondary: true } : {}),
      }));
    await this.post('/api/profile/sync?no_return=1', { user_history: JSON.stringify(newestFirst), client: 'web' });
  }

  /** Reads of `count` different public sheets, a minute apart: what Voices history lists. */
  async saveSheetReads(count: number): Promise<void> {
    const { sheets } = await this.get(`/api/sheets/all-sheets/${count}/0`);
    if (sheets.length < count) throw new Error(`Only ${sheets.length} public sheets on this environment`);
    const now = nowSeconds();
    await this.saveAccountReads(
      sheets.map(({ id }: any, i: number) => ({ ref: `Sheet ${id}`, at: now - 60 * (i + 1) }))
    );
  }

  async recentBooks(limit = 20): Promise<{ items: RecentBook[]; total: number }> {
    return this.get(`/api/profile/recent_books?limit=${limit}`);
  }

  /** The account's recent books, once `ready` holds for them (the move into the account is asynchronous). */
  async expectRecentBooks(ready: (books: string[]) => boolean, message: string): Promise<RecentBook[]> {
    let items: RecentBook[] = [];
    await expect
      .poll(
        async () => {
          items = (await this.recentBooks()).items;
          return ready(items.map((item) => item.book));
        },
        { timeout: t(30000), message }
      )
      .toBe(true);
    return items;
  }

  /** From now on, answer requests for the account's recent books this way. 'slow' ones wait for the next call. */
  async answerHistoryRequests(answer: HistoryAnswer): Promise<void> {
    await this.page.unroute(RECENT_BOOKS_API);
    this.releaseSlowHistory();
    if (answer === 'failing') {
      await this.page.route(RECENT_BOOKS_API, (route) => route.fulfill({ status: 500, body: '' }));
    } else if (answer === 'slow') {
      const released = new Promise<void>((resolve) => {
        this.releaseSlowHistory = resolve;
      });
      await this.page.route(RECENT_BOOKS_API, async (route) => {
        await released;
        await route.continue().catch(() => {}); // the page may be gone by now
      });
    }
  }

  async savedItems(): Promise<SavedItem[]> {
    return this.get('/api/profile/user_history?saved=1&limit=500');
  }

  /** Remove everything the account has saved. */
  async unsaveEverything(): Promise<void> {
    await this.unsaveWhere(() => true);
  }

  /** Remove `ref` from the account's Saved. True when it was there. */
  async unsave(ref: string): Promise<boolean> {
    return this.unsaveWhere((item) => item.ref === ref);
  }

  /** Remove what the account saved at or after `since` (epoch seconds): a scenario's own saves. */
  async unsaveSince(since: number): Promise<boolean> {
    return this.unsaveWhere((item) => (item.time_stamp ?? 0) >= since);
  }

  private async unsaveWhere(matches: (item: SavedItem) => boolean): Promise<boolean> {
    const items = (await this.savedItems()).filter(matches);
    if (!items.length) return false;
    const at = nowSeconds();
    await this.post('/api/profile/sync?no_return=1', {
      user_history: JSON.stringify(
        items.map(({ ref, versions }) => ({ ref, versions: versions ?? {}, time_stamp: at, action: 'delete_saved' }))
      ),
      client: 'web',
    });
    return true;
  }

  async expectSaved(ref: string, saved: boolean): Promise<void> {
    await expect
      .poll(async () => (await this.savedItems()).some((item) => item.ref === ref), {
        timeout: t(20000),
        message: `${ref} should ${saved ? '' : 'not '}be in Saved`,
      })
      .toBe(saved);
  }

  /** The versions open in the main reader panel, as the app would save them. */
  async openVersions(): Promise<Record<string, any>> {
    return this.page.evaluate(() => {
      const params = new URLSearchParams(window.location.search);
      const versions: Record<string, any> = {};
      for (const lang of ['en', 'he']) {
        const value = params.get(`v${lang}`);
        if (value) versions[lang] = value;
      }
      return versions;
    });
  }

  async expectSavedInOpenVersions(ref: string): Promise<void> {
    const open = await this.openVersions();
    await expect
      .poll(
        async () => {
          const item = (await this.savedItems()).find((saved) => saved.ref === ref);
          if (!item) return 'not saved';
          const savedTitles = Object.values(item.versions ?? {})
            .map((v: any) => (typeof v === 'string' ? v : v?.versionTitle))
            .filter(Boolean)
            .map((title: string) => title.replace(/_/g, ' '));
          const openTitles = Object.values(open).map((v: string) => v.split('|').slice(1).join('|').replace(/_/g, ' '));
          return openTitles.every((title) => savedTitles.includes(title)) ? 'saved' : 'saved in other versions';
        },
        { timeout: t(20000), message: `${ref} should be saved in the versions open` }
      )
      .toBe('saved');
  }

  /** An English version of `ref`'s book that isn't the one the reader opens by default. */
  async nonDefaultEnglishVersion(ref: string): Promise<{ versionTitle: string; languageFamilyName: string }> {
    const version = await this.page.evaluate(async (ref) => {
      const text = await (await fetch(`/api/v3/texts/${encodeURIComponent(ref)}?version=english`)).json();
      const defaultTitle = text?.versions?.[0]?.versionTitle;
      const all = await (await fetch(`/api/v3/texts/${encodeURIComponent(ref)}?version=english|all`)).json();
      const other = (all?.versions ?? []).find(
        (v: any) => v.versionTitle !== defaultTitle && (v.actualLanguage ?? v.language) === 'en' && v.text?.length
      );
      return other
        ? { versionTitle: other.versionTitle, languageFamilyName: other.languageFamilyName ?? 'english' }
        : null;
    }, ref);
    if (!version) throw new Error(`No second English version of ${ref} on this environment`);
    return version;
  }

  /** The first of `refs` that this environment's library has. */
  async firstExistingRef(refs: string[]): Promise<{ ref: string; book: string }> {
    const found = await this.page.evaluate(async (refs) => {
      for (const ref of refs) {
        const response = await fetch(`/api/v3/texts/${encodeURIComponent(ref)}?return_format=text_only`);
        const data = response.ok ? await response.json() : null;
        if (data?.indexTitle && !data.error) return { ref, book: data.indexTitle as string };
      }
      return null;
    }, refs);
    if (!found) throw new Error(`None of these refs exist on this environment: ${refs.join('; ')}`);
    return found;
  }

  /** A public sheet's id, for a read of a sheet. Logged in, an environment with no sheets gets one. */
  async anySheetId(): Promise<number> {
    const id = (await this.get('/api/sheets/all-sheets/1/0'))?.sheets?.[0]?.id;
    if (id) return id;
    if (!(await this.isLoggedIn())) {
      throw new Error('No public sheet found on this environment (/api/sheets/all-sheets)');
    }
    const sheet = { title: 'Currently Learning test sheet', status: 'public', options: {}, sources: [] };
    return (await this.post('/api/sheets', { json: JSON.stringify(sheet) })).id;
  }

  // ---------------------------------------------------------------------------------------
  // The logged-out reader's browser (the `user_history` cookie and localStorage)
  // ---------------------------------------------------------------------------------------

  private async anonHistory(): Promise<{ ref: string; book: string; time_stamp: number }[]> {
    return this.page.evaluate((name) => {
      const raw = document.cookie
        .split('; ')
        .find((c) => c.startsWith(`${name}=`))
        ?.slice(name.length + 1);
      try {
        return raw ? JSON.parse(decodeURIComponent(raw)) : [];
      } catch {
        return [];
      }
    }, ANON_COOKIE);
  }

  async expectNoAnonHistory(): Promise<void> {
    await expect
      .poll(async () => (await this.anonHistory()).length, {
        timeout: t(20000),
        message: 'the user_history cookie should be gone',
      })
      .toBe(0);
  }

  /**
   * Replace the logged-out reader's kept places with what reading `reads` would have left: each read
   * is saved by the app itself (`Sefaria.saveUserHistory`), oldest first, with the page's clock set
   * to the time of the read. So the 5-text and 14-day limits applied are the app's, not the test's.
   */
  async saveAnonReads(reads: Read[]): Promise<void> {
    const ordered = [...reads].sort((a, b) => a.at - b.at);
    await expect
      .poll(() => this.page.evaluate(() => !!(window as any).Sefaria?.saveUserHistory), { timeout: t(20000) })
      .toBe(true);
    await this.page.evaluate((name) => {
      document.cookie = `${name}=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
      (window as any).Sefaria.userHistory = { loaded: false, items: [] };
    }, ANON_COOKIE);
    let shifted = false;
    for (const read of ordered) {
      const past = nowSeconds() - read.at > 60;
      if (past) {
        await this.installClock();
        await this.page.clock.setSystemTime(read.at * 1000);
        shifted = true;
      } else if (shifted) {
        await this.page.clock.setSystemTime(Date.now());
        shifted = false;
      } else if (read !== ordered[0]) {
        await this.page.waitForTimeout(1100); // places are saved to the second, and their order must show in it
      }
      await this.page.evaluate(
        async ({ ref, versions }) => {
          const S = (window as any).Sefaria;
          const oref = await S.getRef(ref);
          const book = oref?.indexTitle ?? S.parseRef(ref).index;
          S.saveUserHistory({ ref, book, versions, language: 'english' });
          await S._historySaved;
        },
        { ref: read.ref, versions: read.versions ?? {} }
      );
      // A cookie written more than 14 days ago has expired by now, as it would have for a real reader.
      if (nowSeconds() - read.at < ANON_DAYS * DAY) {
        await expect
          .poll(async () => (await this.anonHistory())[0]?.ref, {
            timeout: t(15000),
            message: `"${read.ref}" should reach the user_history cookie`,
          })
          .toBe(read.ref);
      }
    }
    if (shifted) await this.page.clock.setSystemTime(Date.now());
  }

  /** Take the logged-out places out of the browser, to put back with restoreCookies. */
  async takeAnonHistoryCookies(): Promise<Cookie[]> {
    const context = this.page.context();
    const cookies = (await context.cookies()).filter((cookie) => cookie.name === ANON_COOKIE);
    await context.clearCookies({ name: ANON_COOKIE });
    return cookies;
  }

  async restoreCookies(cookies: Cookie[]): Promise<void> {
    if (cookies.length) await this.page.context().addCookies(cookies);
  }

  async setAnonPrompts(prompts: PromptState): Promise<void> {
    await this.page.evaluate(
      ({ key, prompts }) => {
        let current = {};
        try {
          current = JSON.parse(localStorage.getItem(key) || '{}') || {};
        } catch {
          current = {};
        }
        localStorage.setItem(key, JSON.stringify({ ...current, ...prompts }));
      },
      { key: PROMPTS_KEY, prompts }
    );
  }

  async setAccountPrompts(prompts: PromptState): Promise<void> {
    await this.updateProfile({ settings: { [PROMPTS_KEY]: prompts } });
  }

  // ---------------------------------------------------------------------------------------
  // Native dialogs and site-wide messages
  // ---------------------------------------------------------------------------------------

  countNativeDialogs(): void {
    this.page.on('dialog', (dialog) => {
      this.nativeDialogs += 1;
      dialog.dismiss().catch(() => {});
    });
  }

  async expectNoDialogAsked(): Promise<void> {
    await this.waitForProfileRequests();
    expect(this.nativeDialogs, 'native dialogs shown').toBe(0);
    await expect(
      this.page.locator('[role="dialog"], [role="alertdialog"], .sefariaModalBox, #interruptingMessage').filter({
        visible: true,
      })
    ).toHaveCount(0);
  }

  /**
   * Make the next page loads get one Strapi campaign: a banner (#bannerMessage) or an interrupting
   * message (#interruptingMessage). Undoes the suite's overlay suppression for that one campaign.
   */
  async showStrapiMessageOnNextLoad(kind: StrapiMessage): Promise<void> {
    await this.installClock();
    const name = `currently-learning-${kind}`;
    const window = {
      start: new Date(Date.now() - DAY * 1000).toISOString(),
      end: new Date(Date.now() + DAY * 1000).toISOString(),
    };
    const published = new Date(Date.now() - DAY * 1000).toISOString();
    const dates = { createdAt: published, updatedAt: published, publishedAt: published };
    const locales = { en: {}, he: {} };
    const payload =
      kind === 'banner'
        ? strapiPayload({ banners: [banner({ window, shared: { internalBannerName: name, ...dates }, locales })] })
        : strapiPayload({ modals: [modal({ window, shared: { internalModalName: name, ...dates }, locales })] });
    const context = this.page.context();
    await context.addInitScript((key) => {
      const patched = Storage.prototype.getItem;
      const stored = new Map<string, string>();
      Storage.prototype.getItem = function (k: string) {
        return k === key ? (stored.get(k) ?? null) : patched.call(this, k);
      };
      const setItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function (k: string, v: string) {
        if (k === key) stored.set(k, v);
        return setItem.call(this, k, v);
      };
    }, `${kind}_${name}`);
    await context.route('**/api/strapi/graphql-cache*', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) })
    );
  }

  /** Wait out the campaign's show delay, see it, and close it. */
  /**
   * Any modal dialog, on the next page load. The spec's "sign-up modal" stands for any modal: the sign-up modal
   * itself only opens when a logged-out reader does something that needs an account.
   */
  async showModalOnNextLoad(): Promise<void> {
    await this.page.context().addInitScript(() => {
      document.addEventListener('DOMContentLoaded', () => {
        const dialog = document.createElement('div');
        dialog.setAttribute('role', 'dialog');
        dialog.setAttribute('aria-modal', 'true');
        dialog.setAttribute('aria-label', 'Test modal');
        dialog.style.cssText = 'position: fixed; top: 40%; left: 40%; z-index: 99999';
        const close = document.createElement('button');
        close.textContent = 'Close';
        close.addEventListener('click', () => dialog.remove());
        dialog.append(close);
        document.body.append(dialog);
      });
    });
  }

  async closeModal(): Promise<void> {
    const dialog = this.page.getByRole('dialog', { name: 'Test modal' });
    await expect(dialog).toBeVisible({ timeout: t(15000) });
    await dialog.getByRole('button', { name: 'Close' }).click();
    await expect(dialog).toBeHidden({ timeout: t(10000) });
  }

  async closeStrapiMessage(kind: StrapiMessage): Promise<void> {
    const box = this.page.locator(kind === 'banner' ? '#bannerMessage' : '#interruptingMessage');
    const close = this.page.locator(kind === 'banner' ? '#bannerMessageClose' : '#interruptingMessageClose');
    await expect(async () => {
      await this.page.clock.runFor(1000);
      await expect(box).toBeVisible({ timeout: t(1000) });
    }).toPass({ timeout: t(20000) });
    await close.click();
    await expect(box).toBeHidden({ timeout: t(10000) });
  }

  // ---------------------------------------------------------------------------------------
  // The history icon and its list
  // ---------------------------------------------------------------------------------------

  async expectHistoryIcon(): Promise<void> {
    await expect(this.historyButton).toBeVisible({ timeout: t(15000) });
    await expect(this.historyButton).toHaveAttribute('aria-label', this.text('currently_learning.title'));
    await expect(this.historyButton.locator(`img[src*="${ICONS.history}"], .clHistoryIcon`)).toBeVisible();
  }

  async expectNoHistoryIcon(): Promise<void> {
    await expect(this.page.locator('.headerInner, .readerControls').filter({ visible: true }).first()).toBeVisible({
      timeout: t(15000),
    });
    await expect(this.page.locator('button.clHeaderButton').filter({ visible: true })).toHaveCount(0);
  }

  /** Desktop: in the site header, right beside the Saved icon. */
  async expectHistoryIconNextToSaved(): Promise<void> {
    const header = this.page.locator('.header .desktopHeaderInner, .header .headerInner').first();
    const icon = header.locator('button.clHeaderButton');
    const saved = header.locator('a[href$="/saved"]').first();
    await expect(icon).toBeVisible({ timeout: t(15000) });
    await expect(saved).toBeVisible({ timeout: t(15000) });
    const [iconBox, savedBox] = [(await icon.boundingBox())!, (await saved.boundingBox())!];
    const gap = Math.max(iconBox.x, savedBox.x) - Math.min(iconBox.x + iconBox.width, savedBox.x + savedBox.width);
    expect(gap, 'horizontal gap between the history icon and the Saved icon').toBeLessThan(40);
    expect(Math.abs(iconBox.y - savedBox.y), 'the two icons are on one line').toBeLessThan(iconBox.height);
  }

  /** Phones: the last item of the mobile site header. */
  async expectHistoryIconEndsMobileHeader(): Promise<void> {
    const right = this.page.locator('.header .mobileHeaderRight');
    await expect(right.locator('button.clHeaderButton')).toBeVisible({ timeout: t(15000) });
    const lastIsIcon = await right.evaluate((el) => {
      const shown = Array.from(el.children).filter((child) => (child as HTMLElement).offsetParent !== null);
      return !!shown.length && shown[shown.length - 1].matches('button.clHeaderButton');
    });
    expect(lastIsIcon, 'the history icon is the last item in .mobileHeaderRight').toBe(true);
  }

  async expectNoLanguageToggleInSiteHeader(): Promise<void> {
    await expect(this.page.locator('.header .mobileHeaderRight')).toBeVisible({ timeout: t(15000) });
    await expect(
      this.page.locator('.header .headerInner').locator('.languageToggle, [class*="LanguageToggle"]').filter({
        visible: true,
      })
    ).toHaveCount(0);
  }

  async expectHistoryIconInReaderBar(): Promise<void> {
    await expect(this.readerBar.locator('button.clHeaderButton')).toBeVisible({ timeout: t(15000) });
  }

  async expectHistoryIconActive(): Promise<void> {
    await expect(this.historyButton).toHaveClass(/(^|\s)clActive(\s|$)/, { timeout: t(15000) });
  }

  async clickHistoryIcon(): Promise<void> {
    await hideAllModalsAndPopups(this.page);
    await expect(this.historyButton).toBeVisible({ timeout: t(15000) });
    await this.historyButton.click();
  }

  private async isListOpen(): Promise<boolean> {
    return (await this.page.locator('.clPanelBody').filter({ visible: true }).count()) > 0;
  }

  /** Open the list (dropdown or drawer), and unless `loaded` is false wait until it has loaded. */
  async openHistoryList({ loaded = true } = {}): Promise<void> {
    await this.recordListText();
    if (!(await this.isListOpen())) await this.clickHistoryIcon();
    await expect(this.panelBody).toBeVisible({ timeout: t(15000) });
    if (loaded) await expect(this.panelBody).not.toHaveAttribute('aria-busy', 'true', { timeout: t(30000) });
    await expect(this.historyButton).toHaveAttribute('aria-expanded', 'true');
  }

  /** Keep every text the list shows from now on, however briefly, for expectListNeverShowed. */
  private async recordListText(): Promise<void> {
    await this.page.evaluate(() => {
      const seen: string[] = ((window as any).historyListTexts = []);
      const record = () => {
        const text = document.querySelector<HTMLElement>('.clPanelBody')?.textContent;
        if (text && text !== seen[seen.length - 1]) seen.push(text);
      };
      new MutationObserver(record).observe(document.body, { childList: true, subtree: true, characterData: true });
    });
  }

  async expectListNeverShowed(key: string): Promise<void> {
    const seen: string[] = await this.page.evaluate(() => (window as any).historyListTexts ?? []);
    expect(seen.length, 'the list showed something since it opened').toBeGreaterThan(0);
    expect(
      seen.filter((text) => text.includes(this.text(key))),
      `the list never showed ${key}`
    ).toEqual([]);
  }

  /** The row is there as the list opens, before an answer from the server could bring it. */
  async expectListRowAtOnce(book: string): Promise<void> {
    await expect(this.panelBody.locator(`li.clRow[data-book="${book}"]`)).toBeVisible({ timeout: 1000 });
  }

  async closeHistoryList(): Promise<void> {
    if (await this.drawer.isVisible()) {
      await this.clickDrawerClose();
    } else {
      await this.page.keyboard.press('Escape');
    }
    await this.expectHistoryListClosed();
  }

  async expectHistoryListClosed(): Promise<void> {
    await expect(this.page.locator('.clPanelBody').filter({ visible: true })).toHaveCount(0, { timeout: t(10000) });
    await expect(this.drawer).toHaveCount(0);
  }

  async expectDropdownOpen(): Promise<void> {
    await expect(this.dropdown).toBeVisible({ timeout: t(15000) });
    await expect(this.dropdown.locator('.clPanelBody')).toBeVisible({ timeout: t(15000) });
    await expect(this.drawer).toHaveCount(0);
    await expect(this.historyButton).toHaveAttribute('aria-expanded', 'true');
  }

  /** Phones: a modal drawer on the trailing edge (right in English, left in Hebrew) over a dimmed page. */
  async expectDrawerOpen(edge: 'trailing' | 'left'): Promise<void> {
    await expect(this.drawer).toBeVisible({ timeout: t(15000) });
    await expect(this.drawer).toHaveAttribute('aria-modal', 'true');
    const scrim = this.page.locator('.clDrawerBox .clDrawerScrim');
    await expect(scrim).toBeVisible();
    const layout = await this.drawer.evaluate((el) => {
      const box = el.getBoundingClientRect();
      const scrimEl = el.parentElement!.querySelector('.clDrawerScrim')!;
      const scrimBox = scrimEl.getBoundingClientRect();
      const background = getComputedStyle(scrimEl).backgroundColor;
      const alpha = background.startsWith('rgba') ? parseFloat(background.split(',')[3]) : 1;
      return {
        left: Math.round(box.left),
        right: Math.round(box.right),
        viewport: document.documentElement.clientWidth,
        rtl: getComputedStyle(document.body).direction === 'rtl',
        scrimCoversPage: scrimBox.width >= window.innerWidth - 1 && scrimBox.height >= window.innerHeight - 1,
        dims: background !== 'transparent' && alpha > 0 && alpha < 1,
      };
    });
    const onLeft = edge === 'left' || layout.rtl;
    await expect
      .poll(
        async () => {
          const box = (await this.drawer.boundingBox())!;
          return onLeft ? Math.round(box.x) : Math.round(box.x + box.width);
        },
        { timeout: t(5000), message: `the drawer sits on the ${onLeft ? 'left' : 'right'} edge` }
      )
      .toBe(onLeft ? 0 : layout.viewport);
    if (edge === 'left') expect(layout.rtl, 'the page is right-to-left').toBe(true);
    expect(layout.scrimCoversPage, 'the scrim covers the page').toBe(true);
    expect(layout.dims, 'the scrim dims the page (a translucent background)').toBe(true);
  }

  async clickDrawerClose(): Promise<void> {
    const close = this.page.locator('button.clDrawerClose');
    await expect(close).toHaveAttribute('aria-label', this.text('common.close'));
    await close.click();
  }

  async tapOutsideDrawer(): Promise<void> {
    const box = (await this.drawer.boundingBox())!;
    const viewport = this.page.viewportSize()!;
    // The scrim is whatever the drawer leaves uncovered, on its other side.
    const x = box.x > viewport.width - (box.x + box.width) ? box.x / 2 : (box.x + box.width + viewport.width) / 2;
    await this.page.mouse.click(x, viewport.height / 2);
  }

  private drawerControls(): Locator {
    return this.drawer.locator('button:not([disabled]), a[href]').filter({ visible: true });
  }

  /** Focus the drawer's last control, then Tab once more. */
  async tabPastLastDrawerControl(): Promise<void> {
    await expect(this.drawer).toBeVisible({ timeout: t(15000) });
    await this.drawerControls().last().focus();
    await expect(this.drawerControls().last()).toBeFocused();
    await this.page.keyboard.press('Tab');
  }

  async expectFocusOnFirstDrawerControl(): Promise<void> {
    await expect(this.drawerControls().first()).toBeFocused({ timeout: t(5000) });
  }

  /** Every row is fully inside the list, and the list ends above All history. */
  async expectRowsFitAboveAllHistory(): Promise<void> {
    await expect(this.drawer.locator('li.clRow').first()).toBeVisible({ timeout: t(15000) });
    const link = this.drawer.locator('a.clAllHistory');
    await expect(link).toBeVisible();
    await expect(link).toBeInViewport();
    await expect
      .poll(
        async () => {
          const linkTop = (await link.boundingBox())!.y;
          const drawerBox = (await this.drawer.boundingBox())!;
          const boxes = await this.drawer.locator('li.clRow').evaluateAll((rows) =>
            rows.map((row) => {
              const box = row.getBoundingClientRect();
              return { top: box.top, bottom: box.bottom };
            })
          );
          const last = boxes[boxes.length - 1];
          const rowHeight = boxes[0].bottom - boxes[0].top;
          if (boxes.some((box) => box.bottom > linkTop + 1)) return 'a row overlaps All history';
          if (last.bottom > drawerBox.y + drawerBox.height + 1) return 'a row is cut off by the drawer';
          // "Fill": no room left for another whole row above All history.
          if (linkTop - last.bottom >= rowHeight * 2) return 'room is left for more rows';
          return 'fit';
        },
        { timeout: t(10000) }
      )
      .toBe('fit');
  }

  async rotateToLandscape(): Promise<void> {
    const { width, height } = this.page.viewportSize()!;
    await this.page.setViewportSize({ width: Math.max(width, height), height: Math.min(width, height) });
  }

  async setWindowWidth(width: number): Promise<void> {
    const height = this.page.viewportSize()?.height ?? 720;
    await this.page.setViewportSize({ width, height });
  }

  // ---------------------------------------------------------------------------------------
  // Rows and cards
  // ---------------------------------------------------------------------------------------

  async expectRowCount(count: number): Promise<void> {
    await expect(this.rows).toHaveCount(count, { timeout: t(20000) });
  }

  async rowBooks(): Promise<string[]> {
    return this.rows.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-book') ?? ''));
  }

  async expectRowBooks(books: string[]): Promise<void> {
    await expect.poll(() => this.rowBooks(), { timeout: t(20000) }).toEqual(books);
  }

  async expectFirstRow(book: string): Promise<void> {
    await expect(this.rows.first()).toHaveAttribute('data-book', book, { timeout: t(20000) });
  }

  async expectOneRowPerText(): Promise<void> {
    const books = await this.rowBooks();
    expect(new Set(books).size, 'each row is a different text').toBe(books.length);
  }

  async expectRowsFor(book: string, count: number): Promise<void> {
    await expect(this.rows.first()).toBeVisible({ timeout: t(20000) });
    await expect(this.page.locator(`li.clRow[data-book="${book}"]`).filter({ visible: true })).toHaveCount(count);
  }

  /** No row for a text whose title starts with `title` ("Rashi on Genesis"), once the rows are in. */
  async expectNoRowFor(title: string): Promise<void> {
    await expect(this.panelBody).toBeVisible({ timeout: t(15000) });
    await expect(this.page.locator(`li.clRow[data-book^="${title}"]`).filter({ visible: true })).toHaveCount(0);
    await expect(this.rows.filter({ hasText: title })).toHaveCount(0);
  }

  async expectRowPlace(book: string, place: string): Promise<void> {
    await expect(this.rowFor(book).locator('.clPlace')).toContainText(place, { timeout: t(20000) });
    await expect(this.rowFor(book).locator('.clTitle')).toHaveText(/\S/);
  }

  async expectRow(book: string): Promise<void> {
    await expect(this.rowFor(book)).toBeVisible({ timeout: t(20000) });
  }

  async expectRowDoesNotShow(book: string, text: string): Promise<void> {
    await this.expectRow(book);
    await expect(this.rowFor(book)).not.toContainText(text);
  }

  /** The row's place is in Hebrew letters, with no digits. */
  async expectRowPlaceInHebrew(book: string): Promise<void> {
    const place = this.rowFor(book).locator('.clPlace');
    await expect(place).toHaveText(/[א-ת]/, { timeout: t(20000) });
    await expect(place).not.toHaveText(/\d/);
  }

  async expectRowDay(book: string, day: string | RegExp): Promise<void> {
    const dayEl = this.rowFor(book).locator('.clDay');
    await expect(dayEl).toHaveText(day, { timeout: t(20000) });
    expect(await this.isVisuallyHidden(dayEl), 'the day is shown, not only read out').toBe(false);
  }

  async expectRowDayText(book: string, key: string): Promise<void> {
    await this.expectRowDay(book, this.text(key));
  }

  private async isVisuallyHidden(locator: Locator): Promise<boolean> {
    return locator.evaluate((el) => !!el.closest('.sr-only') || !(el as HTMLElement).offsetParent);
  }

  /** Phone homepage rows: the day and the "Left off at" label are there for screen readers only. */
  async expectRowHidesDayAndLabel(book: string, labelKey: string): Promise<void> {
    const row = this.rowFor(book);
    await expect(row).toBeVisible({ timeout: t(20000) });
    const visibleText = await row.evaluate((el) => {
      const clone = el.cloneNode(true) as HTMLElement;
      clone.querySelectorAll('.sr-only').forEach((hidden) => hidden.remove());
      return clone.textContent ?? '';
    });
    expect(visibleText).not.toContain(this.text(labelKey));
    expect(visibleText).not.toContain(this.text('currently_learning.today'));
    expect(await this.isVisuallyHidden(row.locator('.clDay')), 'the day is visually hidden').toBe(true);
  }

  async expectScreenReaderHearsDayAndLabel(book: string, labelKey: string): Promise<void> {
    const row = this.rowFor(book);
    await expect(row.locator('.clDay')).toHaveText(/\S/, { timeout: t(20000) });
    await expect(row.locator('a.clRowLink')).toContainText(this.text(labelKey));
    const hiddenFromReaders = await row
      .locator('.clDay')
      .evaluate((el) => !!el.closest('[aria-hidden="true"]') || getComputedStyle(el).display === 'none');
    expect(hiddenFromReaders, 'the day is exposed to screen readers').toBe(false);
  }

  /** The title is cut off by CSS with an ellipsis: on one line, or after its last line (line-clamp). */
  async expectRowTitleEllipsized(book: string): Promise<void> {
    const title = this.rowFor(book).locator('.clTitle');
    await expect(title).toBeVisible({ timeout: t(20000) });
    const style = await title.evaluate((el) => {
      const cutOff = (node: Element) => {
        const css = getComputedStyle(node);
        const oneLine = css.textOverflow === 'ellipsis' && node.scrollWidth > node.clientWidth;
        const lastLine = css.webkitLineClamp !== 'none' && node.scrollHeight > node.clientHeight;
        return oneLine || lastLine;
      };
      const clipped = [el, ...Array.from(el.querySelectorAll('*'))].find(cutOff);
      return { clipped: !!clipped, overflow: clipped ? getComputedStyle(clipped).overflow : '' };
    });
    expect(style.clipped, 'the title ends with an ellipsis and has more text than fits').toBe(true);
    expect(style.overflow).toContain('hidden');
  }

  async expectRowHasNoHoverText(book: string): Promise<void> {
    const row = this.rowFor(book);
    await expect(row).toBeVisible({ timeout: t(20000) });
    const titled = await row.evaluate(
      (el) => (el.hasAttribute('title') ? 1 : 0) + el.querySelectorAll('[title]').length
    );
    expect(titled, 'elements with a title attribute in the row').toBe(0);
  }

  async expectRowHasNoExpandControl(book: string): Promise<void> {
    const row = this.rowFor(book);
    await expect(row).toBeVisible({ timeout: t(20000) });
    await expect(row.locator('button, [aria-expanded], [role="button"]')).toHaveCount(0);
  }

  async clickRow(book: string): Promise<void> {
    // The open list covers the homepage's own row for the text.
    const row = (await this.isListOpen()) ? this.panelBody.locator(`[data-book="${book}"]`) : this.rowFor(book);
    await row.locator('a.clRowLink').click();
  }

  async expectNoRows(): Promise<void> {
    await expect(this.panelBody).toBeVisible({ timeout: t(15000) });
    await expect(this.page.locator('li.clRow').filter({ visible: true })).toHaveCount(0);
  }

  async expectSampleRowsHiddenFromScreenReaders(): Promise<void> {
    await expect(this.sampleRows.first()).toBeVisible({ timeout: t(15000) });
    await expect(this.page.locator('ul.clSamples')).toHaveAttribute('aria-hidden', 'true');
    await expect(this.sampleRows.locator('a[href], button')).toHaveCount(0);
  }

  // ---------------------------------------------------------------------------------------
  // Homepage section
  // ---------------------------------------------------------------------------------------

  private homeItems(kind: 'card' | 'row'): Locator {
    return this.homeSection.locator(kind === 'card' ? 'li.clCard[data-book]' : 'li.clRow').filter({ visible: true });
  }

  async expectHomeItems(kind: 'card' | 'row', count: number, book?: string): Promise<void> {
    await expect(this.homeItems(kind)).toHaveCount(count, { timeout: t(20000) });
    if (book) await expect(this.homeItems(kind).first()).toHaveAttribute('data-book', book);
  }

  async expectHomeCardsInOneRow(count: number): Promise<void> {
    await this.expectHomeItems('card', count);
    const tops = await this.homeItems('card').evaluateAll((cards) =>
      cards.map((card) => Math.round(card.getBoundingClientRect().top))
    );
    expect(new Set(tops).size, `the ${count} cards share one row`).toBe(1);
  }

  async expectHomeShows(books: string[]): Promise<void> {
    await expect
      .poll(
        () =>
          this.homeSection
            .locator('[data-book]')
            .filter({ visible: true })
            .evaluateAll((items) => items.map((item) => item.getAttribute('data-book') ?? '')),
        { timeout: t(30000) }
      )
      .toEqual(books);
  }

  async expectHomeDoesNotShow(book: string): Promise<void> {
    await expect(this.homeSection).toBeVisible({ timeout: t(20000) });
    await expect(this.homeSection.locator(`[data-book="${book}"]`).filter({ visible: true })).toHaveCount(0);
  }

  /** "All history (N)": the link's wording and its count. */
  async expectAllHistoryCount(key: string, count: string): Promise<void> {
    await expect(this.allHistoryLink).toContainText(this.text(key), { timeout: t(20000) });
    await expect(this.allHistoryLink.locator('.clCount')).toHaveText(count);
  }

  async expectSignUpLineStartsWith(key: string): Promise<void> {
    const line = this.homeSection.locator('.clSignUpLine');
    await expect(line).toBeVisible({ timeout: t(20000) });
    await expect(line).toHaveText(new RegExp(`^\\s*${escapeRegExp(this.text(key))}`));
  }

  async expectSignUpPromptHasNoCloseButton(): Promise<void> {
    const prompt = this.homeSection.locator('.clSignUpSlot, .clSignUpLine').filter({ visible: true }).first();
    await expect(prompt).toBeVisible({ timeout: t(20000) });
    await expect(prompt.getByRole('button')).toHaveCount(0);
    await expect(this.homeSection.getByRole('button', { name: this.text('common.close') })).toHaveCount(0);
  }

  // ---------------------------------------------------------------------------------------
  // Sign-up and sign-in
  // ---------------------------------------------------------------------------------------

  async expectOnSignUpPage(): Promise<void> {
    await expect(this.page).toHaveURL(/\/register(\?|$)/, { timeout: t(20000) });
  }

  /** The sign-up (or sign-in) page was told to come back to `path`, whatever display settings its address carries. */
  async expectNextIs(path: string): Promise<void> {
    await expect
      .poll(() => new URL(this.page.url()).searchParams.get('next')?.split('?')[0], {
        timeout: t(15000),
        message: `the address carries next=${path}`,
      })
      .toBe(path);
  }

  async expectSignInButtons(): Promise<void> {
    for (const provider of ['google', 'apple', 'email'] as SignInProvider[]) {
      await expect(this.providerButton(provider), `the ${provider} sign-in button`).toBeVisible({ timeout: t(20000) });
    }
  }

  /**
   * Click a sign-in button. Google's real button is an iframe laid over ours, so the click goes to
   * the button's position, not to the element.
   */
  async clickSignInButton(provider: SignInProvider): Promise<void> {
    const button = this.providerButton(provider);
    await expect(button, `the ${provider} sign-in button`).toBeVisible({ timeout: t(20000) });
    if (provider === 'email') {
      await button.click();
      return;
    }
    await expect(button).not.toHaveClass(/is-disabled/, { timeout: t(20000) });
    const box = (await button.boundingBox())!;
    await this.page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  }

  /** The provider's own log-in opened, in this tab or in a popup. Returns its address. */
  async expectProviderLogin(provider: SignInProvider): Promise<string> {
    const pattern = PROVIDER_DESTINATIONS[provider];
    let found = '';
    await expect
      .poll(
        () => {
          found =
            this.page
              .context()
              .pages()
              .map((page) => page.url())
              .find((url) => pattern.test(url)) ?? '';
          return found;
        },
        {
          timeout: t(20000),
          message: `no tab went to ${pattern}`,
        }
      )
      .toMatch(pattern);
    return found;
  }

  /**
   * As far as a test can follow a Google or Apple log-in without a real account: the path to come
   * back to was handed over, in the address (`next=`) or in the `sefaria_sso_next` cookie.
   */
  async expectProviderWillReturnTo(provider: SignInProvider, path: string): Promise<void> {
    const url = await this.expectProviderLogin(provider);
    const next = new URL(url).searchParams.get('next');
    const cookie = (await this.page.context().cookies()).find((c) => c.name === 'sefaria_sso_next');
    const handedOver = next ?? (cookie ? decodeURIComponent(cookie.value) : null);
    if (handedOver === null) {
      throw new Error(
        `needs a real ${provider} account in the test environment: in popup mode the page to return to ("${path}") ` +
          `is kept in the page's memory until ${provider} answers, so only finishing the log-in can show it.`
      );
    }
    expect(handedOver, `${provider} log-in returns to`).toBe(path);
  }

  // ---------------------------------------------------------------------------------------
  // History page
  // ---------------------------------------------------------------------------------------

  private get activityEntries() {
    return this.page.locator('.savedHistoryList .storyTitle, .savedHistoryList .sheetTitle').filter({ visible: true });
  }

  async expectHistoryTabSelected(key: string): Promise<void> {
    const tab = this.page.locator('.clHistoryTabs[role="tablist"]').getByRole('tab', { name: this.text(key) });
    await expect(tab).toHaveAttribute('aria-selected', 'true', { timeout: t(20000) });
  }

  async expectActivityEntryCount(count: number): Promise<void> {
    await expect(this.activityEntries).toHaveCount(count, { timeout: t(30000) });
  }

  async expectActivityEntries(refs: string[]): Promise<void> {
    await expect
      .poll(async () => (await this.activityEntries.allInnerTexts()).map((text) => text.trim()).slice(0, refs.length), {
        timeout: t(30000),
      })
      .toEqual(refs);
  }

  async expectNoActivityEntry(ref: string): Promise<void> {
    await expect(this.activityEntries.first()).toBeVisible({ timeout: t(30000) });
    await expect(this.activityEntries.filter({ hasText: new RegExp(`^\\s*${escapeRegExp(ref)}\\s*$`) })).toHaveCount(0);
  }

  async expectEmptyStateLine(): Promise<void> {
    const line = this.page.locator('p.clMessage').filter({ visible: true }).first();
    await expect(line).toHaveText(this.text('currently_learning.empty_state'), { timeout: t(20000) });
    await expect(this.rows).toHaveCount(0);
  }

  async expectAskedToLogIn(): Promise<void> {
    await expect(this.page).toHaveURL(/\/login\?/, { timeout: t(20000) });
    expect(new URL(this.page.url()).searchParams.get('next')).toBe('/history');
  }

  /** A Saved / History / Notes tab of the user pages carries the given icon. */
  async expectNavTabIcon(key: string, icon: keyof typeof ICONS): Promise<void> {
    const wording = this.text(key);
    const tab = this.page
      .locator('a.navTitleTab')
      .filter({ visible: true })
      .filter({ hasText: wording })
      .or(this.page.locator('a.navTitleTab').filter({ has: this.page.locator(`img[alt="${wording}"]`) }))
      .first();
    await expect(tab).toBeVisible({ timeout: t(20000) });
    await expect(tab.locator('img')).toHaveAttribute('src', new RegExp(`${escapeRegExp(ICONS[icon])}$`));
  }

  /** Voices history: one list (no tabs, no Show more) that gets longer when scrolled to its end. */
  async expectOneListThatLoadsOnScroll(): Promise<void> {
    const list = this.page.locator('.savedHistoryList');
    await expect(list).toHaveCount(1, { timeout: t(30000) });
    await expect(this.page.locator('.clHistoryTabs, .clShowMore')).toHaveCount(0);
    const items = list.locator(':scope > *');
    const before = await items.count();
    if (before < 20) {
      throw new Error(
        `needs a test account with more Voices history than one page (it has ${before} entries) to see more load on scroll`
      );
    }
    await items.last().scrollIntoViewIfNeeded();
    await expect.poll(() => items.count(), { timeout: t(30000) }).toBeGreaterThan(before);
  }

  // ---------------------------------------------------------------------------------------
  // Prompts: first-read note, welcome back card, sign-up step
  // ---------------------------------------------------------------------------------------

  private prompt(kind: 'note' | 'card' | 'step' | 'any'): Locator {
    return { note: this.firstReadNote, card: this.welcomeCard, step: this.signUpStep, any: this.interceptor }[kind];
  }

  async expectPromptVisible(kind: 'note' | 'card' | 'step'): Promise<void> {
    await expect(this.prompt(kind)).toBeVisible({ timeout: t(30000) });
  }

  /** An open prompt waits while the pointer is on it, as it is after clicking the prompt before it. */
  async movePointerOffPrompt(): Promise<void> {
    await this.page.mouse.move(5, this.page.viewportSize()!.height - 5);
  }

  async expectPromptHidden(kind: 'note' | 'card' | 'step' | 'any'): Promise<void> {
    await expect(this.prompt(kind).filter({ visible: true })).toHaveCount(0, { timeout: t(15000) });
  }

  /** The prompt hangs from the visible history icon: its pointer is under the icon, in line with it. */
  async expectPromptPointsToIcon(kind: 'note' | 'card' | 'step' | 'any', anchor?: 'header' | 'reader'): Promise<void> {
    const prompt = this.prompt(kind).filter({ visible: true }).first();
    const pointer = prompt.locator('.clInterceptorPointer');
    await expect(pointer).toBeVisible({ timeout: t(30000) });
    if (anchor) {
      await expect(prompt).toHaveAttribute('data-anchor', anchor);
      const icon = this.page
        .locator(anchor === 'header' ? '.header button.clHeaderButton' : '.readerControls button.clHeaderButton')
        .filter({ visible: true });
      await expect(icon).toHaveCount(1);
    }
    await expect
      .poll(
        async () => {
          const iconBox = (await this.historyButton.boundingBox())!;
          const pointerBox = (await pointer.boundingBox())!;
          const pointerCenter = pointerBox.x + pointerBox.width / 2;
          const inLine = pointerCenter >= iconBox.x - 4 && pointerCenter <= iconBox.x + iconBox.width + 4;
          const below = pointerBox.y >= iconBox.y + iconBox.height / 2;
          return inLine && below;
        },
        { timeout: t(10000), message: 'the pointer is under the history icon' }
      )
      .toBe(true);
  }

  async expectPromptHasCloseButton(): Promise<void> {
    const close = this.interceptor.filter({ visible: true }).locator('button.clInterceptorClose');
    await expect(close).toBeVisible({ timeout: t(15000) });
    await expect(close).toHaveAttribute('aria-label', this.text('common.close'));
  }

  async closePrompt(): Promise<void> {
    await this.interceptor.filter({ visible: true }).locator('button.clInterceptorClose').click();
    await this.waitForProfileRequests();
  }

  async hoverPrompt(kind: 'note' | 'card' | 'step'): Promise<void> {
    await this.prompt(kind).hover();
  }

  async focusInsidePrompt(kind: 'note' | 'card' | 'step'): Promise<void> {
    const control = this.prompt(kind).locator('button, a[href], [tabindex]').filter({ visible: true }).first();
    await control.focus();
    await expect(control).toBeFocused();
  }

  async expectHistoryIconInsideCard(): Promise<void> {
    await expect(this.welcomeCard.locator('.clHistoryIcon.clInlineIcon')).toBeVisible({
      timeout: t(15000),
    });
  }

  async expectWelcomeCardNames(ref: string): Promise<void> {
    await expect(this.welcomeCard).toBeVisible({ timeout: t(30000) });
    const shownRef = await this.page.evaluate(async (ref) => {
      const S = (window as any).Sefaria;
      return S.interfaceLang === 'hebrew' ? (await S.getRef(ref)).heRef : ref;
    }, ref);
    await expect(this.welcomeCard).toContainText(shownRef);
  }

  /** Right after Take me there: the card is gone and the reader shows the place. */
  async expectCardHiddenWhileReaderMovesTo(ref: string): Promise<void> {
    await expect(this.interceptor.filter({ visible: true })).toHaveCount(0, { timeout: t(5000) });
    await this.expectReaderAt(ref);
    await expect(this.signUpStep.filter({ visible: true })).toHaveCount(0);
  }

  /** The card is not covered where it shows: at its center, the topmost element is the card's. */
  async expectCardInFrontOfTranslationBanner(): Promise<void> {
    await expect(this.translationBanner).toBeVisible({ timeout: t(20000) });
    await expect(this.welcomeCard).toBeVisible({ timeout: t(30000) });
    const result = await this.welcomeCard.evaluate((card) => {
      const banner = document.querySelector('.readerControlsOuter .transLangPrefSuggBann')!;
      const [c, b] = [card.getBoundingClientRect(), banner.getBoundingClientRect()];
      const left = Math.max(c.left, b.left);
      const right = Math.min(c.right, b.right);
      const top = Math.max(c.top, b.top);
      const bottom = Math.min(c.bottom, b.bottom);
      const overlaps = right > left && bottom > top;
      const [x, y] = overlaps ? [(left + right) / 2, (top + bottom) / 2] : [c.left + c.width / 2, c.top + c.height / 2];
      return { overlaps, cardOnTop: card.contains(document.elementFromPoint(x, y)) };
    });
    expect(result.cardOnTop, 'the card is the topmost element where it shows').toBe(true);
  }

  async showTranslationBannerOnNextLoad(): Promise<void> {
    await this.page
      .context()
      .clearCookies({ name: /^(open_trans_banner_shown|translation_language_preference_suggested)$/ });
    // The site suggests the language of the reader's country, which Cloudflare names in this header.
    await this.page.route(
      (url) => url.origin === new URL(this.page.url()).origin,
      (route) => route.continue({ headers: { ...route.request().headers(), 'cf-ipcountry': 'FR' } }),
      { times: 1 }
    );
  }

  async expectTranslationBanner(): Promise<void> {
    await expect(this.translationBanner).toBeVisible({ timeout: t(20000) });
  }

  // ---------------------------------------------------------------------------------------
  // Reader
  // ---------------------------------------------------------------------------------------

  /** The reader is on `ref`: the address names it and its segment is in view. */
  async expectReaderAt(ref: string): Promise<void> {
    const urlRef = ref.replace(/[ :]/g, '.');
    await expect(this.page).toHaveURL(new RegExp(`/${escapeRegExp(urlRef)}([?&#.]|$)`), { timeout: t(20000) });
    await expect(this.mainSegment(ref)).toBeInViewport({ timeout: t(20000) });
  }

  async expectVersionOpen(versionTitle: string): Promise<void> {
    await expect
      .poll(() => (new URL(this.page.url()).searchParams.get('ven') ?? '').replace(/_/g, ' '), { timeout: t(15000) })
      .toContain(versionTitle.replace(/_/g, ' '));
  }

  /** Do `act`, which makes the reader save a read of `ref`, and wait until it's saved. */
  async untilReadSaved(ref: string, act: () => Promise<void>): Promise<void> {
    if (!(await this.isLoggedIn())) {
      await act();
      // A read of a whole section is kept as its first segment.
      await expect
        .poll(async () => (await this.anonHistory()).map((item) => item.ref), { timeout: t(45000) })
        .toContain(ref.includes(':') ? ref : `${ref}:1`);
      return;
    }
    const saved = this.page.waitForResponse(
      (response) => {
        const request = response.request();
        if (!response.url().includes('/api/profile/sync') || request.method() !== 'POST') return false;
        const body = decodeURIComponent((request.postData() ?? '').replace(/\+/g, ' '));
        return body.includes(`"ref":"${ref}"`);
      },
      { timeout: t(45000) }
    );
    await act();
    await saved;
  }

  /** On a book's page: open one of its chapters. */
  async openChapter(chapter: string): Promise<void> {
    await this.page
      .locator('a.sectionLink')
      .filter({ visible: true })
      .filter({ hasText: new RegExp(`^\\s*${escapeRegExp(chapter)}\\s*$`) })
      .first()
      .click();
    await expect(this.page.locator('.readerPanelBox .segment').first()).toBeVisible({ timeout: t(30000) });
  }

  async clickTextsInHeader(): Promise<void> {
    await this.page.locator('.header a.textLink[href$="/texts"]').filter({ visible: true }).click();
  }

  /** Arrive on a page from another site (a search result), not from inside Sefaria. */
  async arriveFrom(url: string, referer: string): Promise<void> {
    await this.page.goto(url, { referer, waitUntil: 'domcontentloaded' });
    await hideAllModalsAndPopups(this.page);
  }

  async reload(): Promise<void> {
    await this.page.reload({ waitUntil: 'domcontentloaded' });
    await hideAllModalsAndPopups(this.page);
  }

  async expectPath(path: string): Promise<void> {
    await expect.poll(() => new URL(this.page.url()).pathname, { timeout: t(20000) }).toBe(path);
  }

  /**
   * Scroll with the mouse wheel until a segment is on the reader's reading line (TextColumn's highlight threshold).
   * In several turns, as a reader does: the reader ignores one scroll event after it scrolls by itself.
   */
  async scrollToSegment(ref: string): Promise<void> {
    const segment = this.mainSegment(ref);
    await expect(segment).toBeAttached({ timeout: t(20000) });
    const column = segment.locator('xpath=ancestor::*[contains(concat(" ", @class, " "), " textColumn ")][1]');
    await column.hover();
    const pastReadingLine = 150; // px from the column's top: the reader is on the first segment under a line at 140
    await expect(async () => {
      const distance = (await segment.boundingBox())!.y - (await column.boundingBox())!.y - pastReadingLine;
      if (Math.abs(distance) > 5) await this.page.mouse.wheel(0, Math.abs(distance) > 200 ? distance / 2 : distance);
      expect(Math.abs(distance)).toBeLessThanOrEqual(5);
    }).toPass({ timeout: t(20000), intervals: [200] });
    await expect(segment).toBeInViewport();
  }

  /** The text in the left panel is `leftRef`'s and the one in the right panel is `rightRef`'s. */
  async expectPanelsSideBySide(leftRef: string, rightRef: string): Promise<void> {
    const panelOf = (ref: string) =>
      this.page
        .locator('.readerPanelBox')
        .filter({ has: this.page.locator(`.segment[data-ref^="${ref}"]`) })
        .first();
    await expect(panelOf(leftRef)).toBeVisible({ timeout: t(30000) });
    await expect(panelOf(rightRef)).toBeVisible({ timeout: t(30000) });
    const [left, right] = [(await panelOf(leftRef).boundingBox())!, (await panelOf(rightRef).boundingBox())!];
    expect(left.x, `${leftRef} is to the left of ${rightRef}`).toBeLessThan(right.x);
  }

  async expectComparePanelWithoutText(key: string): Promise<void> {
    const compare = this.page
      .locator('.readerPanelBox')
      .filter({ has: this.page.locator('.readerNavMenu') })
      .last();
    await expect(compare.locator('.readerNavCategory, .navBlockTitle').first()).toBeVisible({ timeout: t(20000) });
    await expect(compare.getByText(this.text(key))).toHaveCount(0);
    await expect(compare.locator('.clHome')).toHaveCount(0);
  }

  async expectMobileHeaderWithMultiPanelReader(): Promise<void> {
    await expect(this.page.locator('.header .mobileHeaderRight')).toBeVisible({ timeout: t(20000) });
    await expect(this.page.locator('.readerControls.fullPanel').first()).toBeVisible({ timeout: t(20000) });
    expect(await this.page.evaluate(() => (window as any).Sefaria.multiPanel)).toBe(true);
  }

  // ---------------------------------------------------------------------------------------
  // Saving: the star, Save to Favorites, the Save sign-up modal
  // ---------------------------------------------------------------------------------------

  async expectReaderSaveButton(state: 'outline' | 'filled'): Promise<void> {
    const file = state === 'filled' ? ICONS.starFilled : ICONS.star;
    await expect(this.readerSaveButton.locator('img')).toHaveAttribute('src', new RegExp(`${escapeRegExp(file)}$`), {
      timeout: t(20000),
    });
  }

  async clickReaderSaveButton(): Promise<void> {
    await hideAllModalsAndPopups(this.page);
    await expect(this.readerSaveButton).toBeVisible({ timeout: t(20000) });
    await this.readerSaveButton.click();
  }

  /** Leave the open passage unsaved, whatever an earlier run left. */
  async ensureReaderPassageUnsaved(): Promise<void> {
    await expect(this.readerSaveButton.locator('img')).toHaveAttribute('src', /lucide_star/, { timeout: t(20000) });
    if ((await this.readerSaveButton.locator('img').getAttribute('src'))?.endsWith(ICONS.starFilled)) {
      await this.readerSaveButton.click();
      await this.expectReaderSaveButton('outline');
    }
  }

  async expectHeaderSavedIconIsStar(): Promise<void> {
    const saved = this.page.locator('.header a[href$="/saved"]').filter({ visible: true }).first();
    await expect(saved.locator('img')).toHaveAttribute('src', new RegExp(`${escapeRegExp(ICONS.star)}$`), {
      timeout: t(15000),
    });
  }

  async expectMenuItemHasStar(key: string): Promise<void> {
    const item = this.page
      .locator('a[href$="/saved"]')
      .filter({ visible: true })
      .filter({ hasText: this.text(key) })
      .first();
    await expect(item).toBeVisible({ timeout: t(15000) });
    await expect(item.locator('img')).toHaveAttribute('src', new RegExp(`${escapeRegExp(ICONS.star)}$`));
  }

  async expectNoReaderBarSaveButton(): Promise<void> {
    await expect(this.readerBar).toBeVisible({ timeout: t(20000) });
    await expect(this.readerBar.locator('.saveButton').filter({ visible: true })).toHaveCount(0);
  }

  /** Phone reader bar: menu, title, history icon, display settings. */
  async expectPhoneReaderBarItems(): Promise<void> {
    const bar = this.readerBar;
    await expect(bar.locator('.leftButtons .readerNavMenuMenuButton')).toBeVisible({
      timeout: t(20000),
    });
    await expect(bar.locator('.readerControlsTitle')).toBeVisible();
    await expect(bar.locator('.rightButtons button.clHeaderButton')).toBeVisible();
    await expect(bar.locator('.rightButtons .readerDropdownMenu')).toBeVisible();
  }

  async expectSaveToFavoritesState(key: string, saved: boolean): Promise<void> {
    const button = this.saveToFavorites;
    await expect(button).toContainText(this.text(key), { timeout: t(20000) });
    await expect(button).toHaveAttribute('aria-pressed', String(saved));
    if (saved) {
      await expect(button.locator(`img[src$="${ICONS.starFilled}"]`)).toBeVisible();
      await expect(button.locator('.saveToFavoritesCheck')).toBeVisible();
    }
  }

  async expectSaveToFavoritesHasNoTooltip(): Promise<void> {
    await expect(this.saveToFavorites).toBeVisible({ timeout: t(20000) });
    const tooltips = await this.saveToFavorites.evaluate(
      (el) =>
        [el, ...Array.from(el.querySelectorAll('*'))].filter(
          (node) =>
            node.hasAttribute('title') || node.classList.contains('tooltip-toggle') || node.hasAttribute('data-tip')
        ).length
    );
    expect(tooltips, 'tooltip hooks on Save to Favorites').toBe(0);
  }

  async clickSaveToFavorites(): Promise<void> {
    await this.saveToFavorites.click();
  }

  async isSaveToFavoritesPressed(): Promise<boolean> {
    await expect(this.saveToFavorites).toBeVisible({ timeout: t(20000) });
    return (await this.saveToFavorites.getAttribute('aria-pressed')) === 'true';
  }

  async expectSaveSignUpModal({ withCurrentlyLearningPitch = false } = {}): Promise<void> {
    const modalBox = this.saveSignUpModal;
    await expect(modalBox).toBeVisible({ timeout: t(20000) });
    await expect(modalBox.locator('a[href^="/register"]')).toBeVisible();
    await expect(modalBox.locator('img[src$="lucide-star-white.svg"]')).toBeVisible();
    if (withCurrentlyLearningPitch) {
      const historyIcon = modalBox.locator('img[src$="history-white.svg"]');
      await expect(historyIcon).toBeVisible();
      // The pitch is the line beside the history icon; its copy is not in Weblate, so only its presence is checked.
      await expect(historyIcon.locator('xpath=..')).toHaveText(/\S/);
    }
  }

  private get modalSignInLine() {
    return this.saveSignUpModal.locator('.sefariaModalBottomContent');
  }

  /** WCAG contrast of the "already have an account" line, its link included, against the modal's background. */
  async expectModalSignInLineContrast(atLeast: number): Promise<void> {
    const texts = [this.modalSignInLine, this.modalSignInLine.locator('a')];
    for (const text of texts) expect(await this.contrastOf(text)).toBeGreaterThanOrEqual(atLeast);
  }

  private async contrastOf(text: Locator): Promise<number> {
    return text.evaluate((el) => {
      type Color = [number, number, number, number];
      const parse = (css: string): Color => {
        const [r, g, b, a = 1] = css.match(/[\d.]+/g)!.map(Number);
        return [r, g, b, a];
      };
      const over = (top: Color, under: Color): Color => {
        const mix = (i: number) => top[i] * top[3] + under[i] * (1 - top[3]);
        return [mix(0), mix(1), mix(2), 1];
      };
      const luminance = (color: Color) => {
        const [r, g, b] = color.slice(0, 3).map((value) => {
          const c = value / 255;
          return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const layers: Color[] = [];
      let opacity = 1;
      for (let node: Element | null = el; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        layers.unshift(parse(style.backgroundColor));
        opacity *= Number(style.opacity);
      }
      const background = layers.reduce((under, top) => over(top, under), [255, 255, 255, 1] as Color);
      const [r, g, b, a] = parse(getComputedStyle(el).color);
      const [light, dark] = [luminance(over([r, g, b, a * opacity], background)), luminance(background)].sort(
        (x, y) => y - x
      );
      return (light + 0.05) / (dark + 0.05);
    });
  }

  async expectModalSignInLinkUnderlined(): Promise<void> {
    await expect(this.modalSignInLine.locator('a')).toHaveCSS('text-decoration-line', 'underline');
  }

  /** The first save control of a topic page's sources, or of a Voices sheet. */
  async clickFirstSaveButton(): Promise<void> {
    await hideAllModalsAndPopups(this.page);
    const button = this.page.locator('.saveButton').filter({ visible: true }).first();
    await expect(button).toBeVisible({ timeout: t(30000) });
    await button.click();
  }

  // ---------------------------------------------------------------------------------------
  // Keyboard and screen readers
  // ---------------------------------------------------------------------------------------

  /** Focus as Tab does: the browser shows a focus ring only for focus that came from the keyboard. */
  private async moveKeyboardFocusTo(control: Locator): Promise<void> {
    await expect(control).toBeVisible({ timeout: t(20000) });
    await control.focus();
    await this.page.keyboard.press('Shift+Tab');
    await this.page.keyboard.press('Tab');
    await expect(control).toBeFocused();
    this.focusedControl = control;
  }

  async moveKeyboardFocusToHistoryIcon(): Promise<void> {
    await this.moveKeyboardFocusTo(this.historyButton);
  }

  async moveKeyboardFocusToText(key: string): Promise<void> {
    const control = this.page
      .locator('a[href], button')
      .filter({ visible: true })
      .filter({ hasText: this.text(key) });
    await this.moveKeyboardFocusTo(control.first());
  }

  /** The focused control's outline is the one the browser gives a control that no stylesheet touches. */
  async expectBrowserFocusRing(): Promise<void> {
    const { ring, browserRing } = await this.focusedControl!.evaluate((el) => {
      const outlineOf = (node: Element) => {
        const { outlineStyle, outlineColor } = getComputedStyle(node);
        return { outlineStyle, outlineColor };
      };
      const ring = outlineOf(el);
      const bare = document.createElement('button');
      bare.style.all = 'revert';
      document.body.append(bare);
      bare.focus();
      const browserRing = outlineOf(bare);
      bare.remove();
      return { ring, browserRing };
    });
    expect(browserRing.outlineStyle, "the browser's own ring").toBe('auto');
    expect(ring).toEqual(browserRing);
  }

  async expectAnnounced(key: string): Promise<void> {
    await expect(this.page.getByRole('status').filter({ hasText: this.text(key) })).toHaveCount(1, {
      timeout: t(15000),
    });
  }

  async expectFocusOutsidePrompts(): Promise<void> {
    await expect(this.interceptor.first()).toBeVisible();
    await expect(this.page.locator('.clInterceptor:focus-within')).toHaveCount(0);
  }

  // ---------------------------------------------------------------------------------------
  // Language toggle
  // ---------------------------------------------------------------------------------------

  async expectLanguageToggleBesideTitle(): Promise<void> {
    const title = this.page.locator('.navTitle h1, .tocTitle, h1').filter({ visible: true }).first();
    await expect(title).toBeVisible({ timeout: t(20000) });
    await expect(this.languageToggle).toHaveCount(1, { timeout: t(20000) });
    await expect(this.page.locator('.header .languageToggle').filter({ visible: true })).toHaveCount(0);
    const [titleBox, toggleBox] = [(await title.boundingBox())!, (await this.languageToggle.boundingBox())!];
    const sameLine = toggleBox.y < titleBox.y + titleBox.height && titleBox.y < toggleBox.y + toggleBox.height;
    expect(sameLine, 'the toggle is on the title’s line').toBe(true);
  }

  async expectNoLanguageToggle(): Promise<void> {
    await expect(this.page.locator('.navTitle').filter({ visible: true }).first()).toBeVisible({ timeout: t(20000) });
    await expect(this.languageToggle).toHaveCount(0);
  }
}
