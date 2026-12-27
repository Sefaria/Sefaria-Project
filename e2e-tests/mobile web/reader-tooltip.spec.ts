import { test } from '@playwright/test';
import { goToPageWithLang, hideAllModalsAndPopups } from '../utils';
import { LANGUAGES } from '../globals';
import { PageManager } from '../pages/pageManager';
import { MODULE_URLS } from '../constants';

/**
 * SC-48394: hover tooltips never show on touch screens.
 * Runs under playwright.mobileweb.config.ts (Pixel 5 / iPhone 13).
 */
test('MW-026: tapping the "A" opens the display menu with no tooltip', async ({ context, browserName }) => {
  test.skip(browserName !== 'chromium', 'Harness limitation: only checked that Chromium emulates (hover: none) and post-tap :hover');
  const page = await goToPageWithLang(context, `${MODULE_URLS.EN.LIBRARY}/Genesis.1`, LANGUAGES.EN);
  await hideAllModalsAndPopups(page);
  await new PageManager(page, LANGUAGES.EN).onReaderScroll().tapDisplaySettingsAndExpectNoTooltip();
});
