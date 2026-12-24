import { BrowserContext, expect, Locator, Page } from '@playwright/test';
import { HelperBase } from './helperBase';
import { LANGUAGES, t } from '../globals';

/** A name given as text or as a pattern (see support/interfaceText.ts). */
type Name = string | RegExp;

const SETTINGS_URL = /\/settings\/(account|library-assistant|developer)/;

/**
 * The page with its server-rendered markup (templates/base.html's <div id="s2">) swapped for the loading
 * placeholder the site serves when server-side rendering is down, so static/js/client.jsx draws the page in the
 * browser (ReactDOM.render) instead of hydrating the server's markup.
 */
function withoutServerMarkup(html: string): string {
  const open = '<div id="s2">';
  const start = html.indexOf(open);
  if (start < 0) throw new Error('The settings page has no server-rendered markup (<div id="s2">)');
  // The end of the div that opened at `start`: count the divs opened and closed inside it.
  const tags = /<div\b|<\/div>/g;
  tags.lastIndex = start + open.length;
  let depth = 1;
  let match: RegExpExecArray | null;
  while ((match = tags.exec(html))) {
    depth += match[0] === '</div>' ? -1 : 1;
    if (depth === 0) {
      return html.slice(0, start) + open + '<div id="appLoading"></div></div>' + html.slice(match.index + 6);
    }
  }
  throw new Error("The settings page's server-rendered markup is not closed");
}

/**
 * The Settings page, mainly its Library Assistant tab (static/js/LibraryAssistantSettings.jsx,
 * tabs in static/js/SettingsPage.jsx). Every method takes interface text already looked up in
 * the interface language; the steps do the lookup (support/interfaceText.ts).
 */
export class LibraryAssistantSettingsPage extends HelperBase {
  constructor(page: Page, language: string) {
    super(page, language);
  }

  /**
   * Gives the Settings page the props of an account the test account is not, so the page can be
   * seen as that account sees it, with nothing changed on the account:
   *  - `developerTab`: the test account has no developer access, so the server sends no developer
   *    state and the Developer tab is missing; give the page an empty state (the tab is listed,
   *    nothing in it is opened).
   *  - `language`: the account's interface language is English and decides the page's language
   *    for a logged-in user; give the page the language asked for.
   */
  static async adjustSettingsPage(
    context: BrowserContext,
    options: { developerTab?: boolean; language?: () => string }
  ): Promise<void> {
    await context.route(SETTINGS_URL, async (route) => {
      if (route.request().resourceType() !== 'document') return route.fallback();
      const response = await route.fetch();
      let html = await response.text();
      if (options.developerTab) {
        // An account with developer access already has a state: only a missing one is filled in.
        if (!/"initialDeveloper":\s*/.test(html)) throw new Error('The settings page has no initialDeveloper prop');
        html = html.replace(/"initialDeveloper":\s*null/, '"initialDeveloper": {}');
      }
      if (options.language && options.language() === LANGUAGES.HE) {
        if (!/"interfaceLang":\s*"(english|hebrew)"/.test(html))
          throw new Error('The settings page has no interfaceLang prop');
        // The props, and the classes the server puts on the page (the css that shows Hebrew text hangs on them).
        html = html
          .replace(/"interfaceLang":\s*"english"/, '"interfaceLang": "hebrew"')
          .replace(/interface-english/g, 'interface-hebrew');
        // The server drew the page (server-side rendering) in the account's English. Hydrating that markup with
        // Hebrew props keeps its English text (React does not patch text that differs), so the markup goes and the
        // browser draws the page itself in Hebrew.
        html = withoutServerMarkup(html);
      }
      await route.fulfill({ response, body: html });
    });
  }

  // ---- Locators -------------------------------------------------------------------------

  private get nav(): Locator {
    return this.page.locator('nav.settingsNav');
  }
  private tabLink(name: Name): Locator {
    return this.nav.getByRole('link', { name });
  }
  private get panel(): Locator {
    return this.page.locator('.settingsPanel:not([hidden])');
  }
  private get group(): Locator {
    return this.panel.locator('#personalization');
  }
  private get profileCard(): Locator {
    return this.panel.locator('#profile');
  }
  private get dialog(): Locator {
    return this.page.getByRole('alertdialog');
  }
  private switchNamed(name: Name): Locator {
    return this.panel.getByRole('switch', { name, exact: typeof name === 'string' });
  }
  /** The drawn switch (track and knob) of a checkbox: its label. */
  private async knobOf(toggle: Locator): Promise<Locator> {
    const id = await toggle.getAttribute('id');
    expect(id, 'the switch has an id for its label').toBeTruthy();
    return this.panel.locator(`label.toggle-switch-label[for="${id}"]`);
  }
  private field(name: Name): Locator {
    return this.panel.getByRole('textbox', { name, exact: typeof name === 'string' });
  }
  private button(name: Name, within: Locator = this.panel): Locator {
    return within.getByRole('button', { name, exact: typeof name === 'string' });
  }
  private heading(name: Name): Locator {
    return this.panel.getByRole('heading', { name, exact: typeof name === 'string' });
  }

  private lastField?: Locator;

  async reload(): Promise<void> {
    await this.page.reload({ waitUntil: 'domcontentloaded' });
  }

  // ---- Opening ----------------------------------------------------------------------------

  /** The tab has drawn its first card: the assistant's switch, with the assistant on. */
  async expectLoaded(assistantSwitch: Name): Promise<void> {
    // The checkbox itself is drawn as a zero-size box; the knob is its label.
    const toggle = this.switchNamed(assistantSwitch);
    await expect(toggle).toBeAttached({ timeout: t(30000) });
    await expect(await this.knobOf(toggle)).toBeVisible();
  }

  async expectAssistantOn(assistantSwitch: Name): Promise<void> {
    await expect(this.switchNamed(assistantSwitch)).toBeChecked({ timeout: t(15000) });
  }

  // ---- Tabs -------------------------------------------------------------------------------

  async expectTab(label: Name): Promise<void> {
    const tab = this.tabLink(label);
    await expect(tab).toBeVisible({ timeout: t(15000) });
    await expect(tab.locator('.settingsNavLong')).toBeVisible();
  }

  /** Each short label is shown, and the tabs share one row: the same top, none under another. */
  async expectTabsOnOneRow(labels: Name[]): Promise<void> {
    const tops: number[] = [];
    let previousRight = -Infinity;
    for (const label of labels) {
      const tab = this.tabLink(label);
      await expect(tab.locator('.settingsNavShort')).toBeVisible({ timeout: t(15000) });
      const box = (await tab.boundingBox())!;
      tops.push(box.y);
      expect(box.x, 'tabs run left to right, none under another').toBeGreaterThanOrEqual(previousRight - 1);
      previousRight = box.x + box.width;
    }
    expect(Math.max(...tops) - Math.min(...tops), 'all tabs start at the same height').toBeLessThanOrEqual(2);
    expect(previousRight, 'the last tab ends inside the screen').toBeLessThanOrEqual(this.page.viewportSize()!.width);
    expect(
      await this.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
      'the page does not scroll sideways'
    ).toBe(true);
  }

  async expectStar(label: Name): Promise<void> {
    await expect(this.tabLink(label).locator('svg.libraryAssistantStarIcon')).toBeVisible({ timeout: t(15000) });
  }

  // ---- Sections and switches ----------------------------------------------------------------

  async expectSectionInView(title: Name): Promise<void> {
    const heading = this.heading(title).first();
    await expect(heading).toBeVisible({ timeout: t(30000) });
    await expect
      .poll(
        async () => {
          const box = await heading.boundingBox();
          return box !== null && box.y >= 0 && box.y + box.height <= this.page.viewportSize()!.height;
        },
        { timeout: t(10000), message: 'the section heading is inside the screen' }
      )
      .toBe(true);
  }

  /** Clicks the switch's label (the checkbox itself is drawn as a knob), after checking it was on. */
  async turnOff(name: Name): Promise<void> {
    const toggle = this.switchNamed(name);
    await expect(toggle, 'the switch is on before it is turned off').toBeChecked({ timeout: t(15000) });
    await (await this.knobOf(toggle)).click();
    await expect(toggle).not.toBeChecked({ timeout: t(10000) });
  }

  /** "Personalized Answers" is dimmed and out of reach: every control in it is inert. */
  async expectGroupUnusable(title: Name): Promise<void> {
    await expect(this.group.getByRole('heading', { name: title, exact: typeof title === 'string' })).toBeAttached({
      timeout: t(15000),
    });
    await expect(this.group).toHaveAttribute('inert', /.*/);
    await expect(this.group).toHaveClass(/laGroupOff/);
    await expect
      .poll(() => this.group.evaluate((e) => Number(getComputedStyle(e).opacity)), { message: 'the section is dimmed' })
      .toBeLessThan(1);
    // Inert means its controls cannot take focus: trying to focus the first one does nothing.
    const control = this.group.locator('button, a[href], input, textarea').first();
    await expect(control).toBeAttached();
    expect(
      await control.evaluate((el: HTMLElement) => {
        el.focus();
        return document.activeElement === el;
      }),
      'a control in the section cannot be focused'
    ).toBe(false);
  }

  // ---- The Profile ---------------------------------------------------------------------------

  async expectProfileHeading(text: string): Promise<void> {
    await expect(this.profileCard.locator('h4.laProfileHeading', { hasText: text }).first()).toBeVisible({
      timeout: t(15000),
    });
  }

  async expectProfileGrayedOut(): Promise<void> {
    const body = this.profileCard.locator('.laBody');
    await expect(body).toHaveClass(/laBodyOff/, { timeout: t(10000) });
    await expect.poll(() => body.evaluate((e) => Number(getComputedStyle(e).opacity))).toBeLessThan(1);
  }

  async expectProfileShown(heading: string): Promise<void> {
    await expect(this.profileCard.locator('.laProfileItem').first()).toBeVisible({ timeout: t(10000) });
    await expect(this.profileCard.locator('h4.laProfileHeading', { hasText: heading }).first()).toBeVisible();
  }

  /** A button or field that is there but out of use: disabled, or marked aria-disabled. */
  async expectButtonUnusable(name: Name): Promise<void> {
    const button = this.button(name);
    await expect(button).toBeVisible({ timeout: t(15000) });
    // Playwright's disabled covers both the disabled attribute and aria-disabled="true".
    await expect(button).toBeDisabled();
  }

  async clickDisabledButton(name: Name): Promise<void> {
    await this.button(name).click({ force: true });
  }

  // ---- Clear profile dialog -------------------------------------------------------------------

  async expectDialog(title: Name): Promise<void> {
    await expect(this.dialog.getByRole('heading', { name: title })).toBeVisible({ timeout: t(10000) });
  }

  async expectFocus(buttonName: Name): Promise<void> {
    await expect(this.button(buttonName, this.dialog)).toBeFocused({ timeout: t(5000) });
  }

  async pressEscape(): Promise<void> {
    await this.page.keyboard.press('Escape');
  }

  async expectDialogClosed(): Promise<void> {
    await expect(this.dialog).toHaveCount(0, { timeout: t(5000) });
  }

  async clickInDialog(buttonName: Name): Promise<void> {
    await this.button(buttonName, this.dialog).click();
  }

  // ---- Fields -----------------------------------------------------------------------------------

  async type(text: string, fieldName: Name): Promise<void> {
    const field = this.field(fieldName);
    await expect(field).toBeVisible({ timeout: t(15000) });
    await field.fill(text);
    this.lastField = field;
  }

  async clear(fieldName: Name): Promise<void> {
    await this.type('', fieldName);
  }

  async leaveField(): Promise<void> {
    if (!this.lastField) throw new Error('No field was typed in yet');
    await this.lastField.blur();
  }

  /** Clicks the Instructions card's Update, which sends the typed Instructions. */
  async updateInstructions(): Promise<void> {
    await this.panel.locator('#laInstructionsUpdate').click();
  }

  /** The Instructions card's Update, named `name` and out of use (natively disabled, so no click can send). */
  async expectInstructionsUpdateDisabled(name: Name): Promise<void> {
    const update = this.panel.locator('#laInstructionsUpdate');
    await expect(update).toHaveAccessibleName(name, { timeout: t(15000) });
    await expect(update).toBeDisabled();
  }

  async expectFieldValue(fieldName: Name, text: string): Promise<void> {
    await expect(this.field(fieldName)).toHaveValue(text, { timeout: t(15000) });
  }

  async expectCannotType(fieldName: Name): Promise<void> {
    const field = this.field(fieldName);
    await expect(field).toBeDisabled({ timeout: t(10000) });
    await expect(field).not.toBeEditable();
  }

  /** The counter's text for a screen reader (the visible "14 / 300" is hidden from it). */
  async expectCounterSpokenLabel(text: Name): Promise<void> {
    const spoken = this.panel.locator('.laCount .sr-only');
    await expect(spoken.filter({ hasText: text }).first()).toBeAttached({ timeout: t(10000) });
  }

  // ---- Text on the page ---------------------------------------------------------------------------

  /** None of the patterns appears in the Profile card. */
  async expectNoTextInProfile(patterns: RegExp[]): Promise<void> {
    await expect(this.profileCard).toBeVisible({ timeout: t(15000) });
    for (const pattern of patterns) {
      await expect(this.profileCard.getByText(pattern)).toHaveCount(0, { timeout: t(5000) });
    }
  }

  /** The time in the last-updated line is written in Hebrew, not in English letters. */
  async expectLastUpdatedTimeInHebrew(line: RegExp, timeOf: (line: string) => string | null): Promise<void> {
    const shown = (await this.panel.locator('.laMeta', { hasText: line }).first().innerText()).trim();
    const time = timeOf(shown);
    expect(time, `the line "${shown}" is a last-updated sentence`).not.toBeNull();
    expect(time, 'the date has Hebrew letters').toMatch(/[\u0590-\u05FF]/);
    expect(time, 'the date has no English month or weekday').not.toMatch(/[A-Za-z]/);
  }

  /** In Hebrew the page runs right to left and a switch that is on has its knob on the left. */
  async expectOnSwitchKnobOnLeft(): Promise<void> {
    const on = this.panel.locator('input.toggle-switch-checkbox:checked').first();
    await expect(on).toBeAttached({ timeout: t(15000) });
    const track = await this.knobOf(on);
    const knob = track.locator('.toggle-switch-switch');
    await expect
      .poll(
        async () => {
          const t0 = await track.boundingBox();
          const k = await knob.boundingBox();
          if (!t0 || !k) return false;
          return k.x + k.width / 2 < t0.x + t0.width / 2;
        },
        { timeout: t(10000), message: 'the knob of a switch that is on sits in the left half of its track' }
      )
      .toBe(true);
  }
}
