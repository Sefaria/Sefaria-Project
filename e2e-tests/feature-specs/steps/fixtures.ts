// Fixtures and step functions for the BDD story suite (e2e-tests/feature-specs/README.md).
//
// Every *.steps.ts file imports Given / When / Then from HERE, never from playwright-bdd
// directly. The wrappers below refuse a step whose body is empty: bddgen prints snippets
// with empty bodies, and a pasted, unfilled snippet would otherwise pass while checking
// nothing.
import { Browser, BrowserContext, Page } from '@playwright/test';
import { test as base, createBdd } from 'playwright-bdd';
import { goToPageWithLang, goToPageWithUser, hideAllModalsAndPopups } from '../../utils';
import { BROWSER_SETTINGS, LANGUAGES } from '../../globals';
import { MODULE_URLS } from '../../constants';
import { PageManager } from '../../pages/pageManager';

export type Who = 'logged out' | 'logged in' | 'staff';
export type Module = 'Library' | 'Voices' | 'Developers';

/**
 * The person a story talks about ("I", "the visitor"). Given-steps describe the visitor
 * (logged in, interface language) and the browser page opens lazily the first time a step
 * needs one, so Given-steps can come in any order.
 */
export class Visitor {
  who: Who = 'logged out';
  lang: string = LANGUAGES.EN;
  /** Where the page opens when a step needs it before any step has gone anywhere (on the Library). */
  startPath = '/';
  /** Facts one step records for a later step. */
  readonly notes: Record<string, unknown> = {};
  private _page?: Page;
  private _pm?: PageManager;
  private readonly extraContexts: BrowserContext[] = [];

  constructor(
    public context: BrowserContext,
    private readonly browser?: Browser,
    private readonly contextOptions: Record<string, unknown> = {}
  ) {}

  urlFor(module: Module, path = '/'): string {
    // Where the environment serves Hebrew on the English host (the CI runner has no Hebrew domain;
    // local runs serve both languages on one host), HEBREW_ON_ENGLISH_HOST=1 keeps Hebrew there,
    // chosen by the interfaceLang cookie the entry helper sets.
    const hebrewHost = this.lang === LANGUAGES.HE && process.env.HEBREW_ON_ENGLISH_HOST !== '1';
    const site = hebrewHost ? MODULE_URLS.HE : MODULE_URLS.EN;
    // The developer portal is English only: EN and HE carry the same DEVELOPERS URL.
    const base = { Library: site.LIBRARY, Voices: site.VOICES, Developers: site.DEVELOPERS }[module];
    return new URL(path, base.endsWith('/') ? base : base + '/').toString();
  }

  /** The page if one is open, without opening one. */
  get openPage(): Page | undefined {
    return this._page;
  }

  /** The current page, opening the Library at `startPath` (the home page) if nothing is open yet. */
  async page(): Promise<Page> {
    if (!this._page) await this.goto(this.urlFor('Library', this.startPath));
    return this._page!;
  }

  /** The suite's page objects (e2e-tests/pages) bound to the current page. */
  async pm(): Promise<PageManager> {
    const page = await this.page();
    if (!this._pm) this._pm = new PageManager(page, this.lang);
    return this._pm;
  }

  /**
   * Continue as the same person in another browser: a fresh browser context (no cookies, no storage)
   * with this project's device settings. The next navigation enters the site afresh in it, logged in
   * through the suite's saved session when the visitor is logged in.
   */
  async newBrowser(): Promise<void> {
    if (!this.browser) throw new Error('No browser to open another context in');
    this.context = await this.browser.newContext(this.contextOptions);
    this.extraContexts.push(this.context);
    this._page = undefined;
    this._pm = undefined;
  }

  async close(): Promise<void> {
    await Promise.all(this.extraContexts.map((c) => c.close()));
  }

  /** Navigate, entering the site through the suite's helpers on first use. */
  async goto(url: string): Promise<Page> {
    if (this._page) {
      await this._page.goto(url, { waitUntil: 'domcontentloaded' });
      await hideAllModalsAndPopups(this._page);
      return this._page;
    }
    if (this.who === 'logged in') {
      const profile = this.lang === LANGUAGES.HE ? BROWSER_SETTINGS.heUser : BROWSER_SETTINGS.enUser;
      this._page = await goToPageWithUser(this.context, url, profile);
    } else if (this.who === 'staff') {
      // Staff = the admin test account (is_staff), e.g. for the developer portal's editor,
      // which is English only. BDD steps never write: editor saves and publishes are
      // intercepted. Note UMN-007 logs this account out every run (CLAUDE.md §2.21).
      this._page = await goToPageWithUser(this.context, url, BROWSER_SETTINGS.enAdmin);
    } else {
      this._page = await goToPageWithLang(this.context, url, this.lang);
    }
    return this._page;
  }
}

type Fixtures = { visitor: Visitor };

export const test = base.extend<Fixtures>({
  visitor: async ({ context, browser }, use, testInfo) => {
    // The device settings of this project, for a second browser context (Visitor.newBrowser).
    const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId, extraHTTPHeaders } =
      testInfo.project.use;
    const visitor = new Visitor(context, browser, {
      viewport,
      userAgent,
      deviceScaleFactor,
      isMobile,
      hasTouch,
      locale,
      timezoneId,
      extraHTTPHeaders,
    });
    await use(visitor);
    await visitor.close();
  },
});

export { expect } from '@playwright/test';

// ---------------------------------------------------------------------------------------
// Guarded step functions
// ---------------------------------------------------------------------------------------

const bdd = createBdd(test);

/** True when a step function's body has no code (comments only). */
function hasEmptyBody(fn: Function): boolean {
  const src = fn
    .toString()
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/[^\n]*/g, '');
  return /(=>|\))\s*\{\s*\}\s*$/.test(src);
}

function guarded<T extends (...args: any[]) => any>(keyword: string, register: T): T {
  return ((...args: any[]) => {
    const fn = args[args.length - 1];
    if (typeof fn === 'function' && hasEmptyBody(fn)) {
      throw new Error(
        `${keyword}(${JSON.stringify(String(args[0]))}) has an empty body. ` +
          `A pasted bddgen snippet must be filled in before it can run: an empty step ` +
          `passes without checking anything. See e2e-tests/feature-specs/README.md.`
      );
    }
    return register(...args);
  }) as T;
}

export const Given = guarded('Given', bdd.Given);
export const When = guarded('When', bdd.When);
export const Then = guarded('Then', bdd.Then);
export const Step = guarded('Step', bdd.Step);
export const { Before, After, BeforeAll, AfterAll, BeforeStep } = bdd;
