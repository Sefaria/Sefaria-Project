import { Page, expect } from '@playwright/test';
import { HelperBase } from './helperBase';
import { t } from '../globals';

/**
 * Siddur personalization (phase 1): the /siddur home page, the nusach picker over a siddur
 * text, and the nusach switcher in the reader header.
 *
 * Source of truth: static/js/SiddurPage.jsx, static/js/SiddurNusachPicker.jsx,
 * static/js/SiddurNusachSwitcher.jsx and static/js/sefaria/siddur.js. Everything is behind the
 * `siddur_personalization` flag in the client remote config, and nothing shows for a book until
 * scripts/set_siddur_nusach.py has tagged it in the environment under test.
 *
 * Nusach options carry their English key in `data-anl-text` (ashkenaz, sefard, edot, chabad) and
 * starter links their link key (shacharit, mincha, maariv, birkat_hamazon, tefilat_haderech), so
 * locators are interface-language-invariant.
 */
export class SiddurPage extends HelperBase {
  constructor(page: Page, language: string) {
    super(page, language);
  }

  /** Whether siddur_personalization is on in this sandbox's client remote config. */
  async isFeatureOn(): Promise<boolean> {
    return this.page.evaluate(() => !!(window as any).Sefaria?.remoteConfig?.siddur_personalization);
  }

  // ---- /siddur ----

  nusachOption(nusach: string) {
    return this.page.locator(`.siddurPage .siddurNusachOption[data-anl-text="${nusach}"]`);
  }

  starterLink(key: string) {
    return this.page.locator(`.siddurPage .siddurStarterLink[data-anl-text="${key}"]`);
  }

  async chooseNusachOnHome(nusach: string) {
    await this.nusachOption(nusach).click();
    await expect(this.nusachOption(nusach)).toHaveAttribute('aria-checked', 'true', { timeout: t(10000) });
  }

  // ---- the nusach picker over a siddur text ----

  get picker() {
    return this.page.getByRole('dialog', { name: /nusach/i });
  }

  pickerOption(nusach: string) {
    return this.picker.locator(`input[name="siddurNusach"][value="${nusach}"]`);
  }

  async continueInPicker() {
    await this.picker.locator('.siddurNusachOk').click();
    await expect(this.picker).toBeHidden({ timeout: t(10000) });
  }

  async closePicker() {
    await this.picker.getByRole('button', { name: /close/i }).click();
    await expect(this.picker).toBeHidden({ timeout: t(10000) });
  }

  // ---- the switcher in the reader header ----

  get switcherButton() {
    return this.page.locator('.readerControls .siddurNusachSwitcherButton').first();
  }

  async switchNusach(nusach: string) {
    await this.switcherButton.click();
    await this.page.locator(`.siddurNusachSwitcherItem[data-anl-text="${nusach}"]`).click();
  }

  async openStarterLink(key: string) {
    await this.starterLink(key).click();
    await expect(this.page.locator('.readerControlsOuter').first()).toBeVisible({ timeout: t(30000) });
  }
}
