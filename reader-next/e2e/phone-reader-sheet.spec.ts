import { expect, test, type Page } from "@playwright/test";
import { covering, open } from "./helpers";

/*
 * A verse tapped on a phone opens the resources sheet over the bottom of the screen. Measured on www.sefaria.org (2026-11-18,
 * Playwright, Genesis 1 bilingual, at 320x568, 375x812 and 412x915): the tapped verse goes to 134px from the top of the screen,
 * above the sheet, wherever it was, and the reader's top bar is not shown while the sheet is open (ReaderPanel leaves ReaderControls
 * out in its phone mode TextAndConnections; TextColumn.scrollToHighlighted). Tapping the verse again closes the sheet: the bar comes
 * back and the verse stays where it is.
 */
const seg = (page: Page, ref: string) => page.locator(`[role="group"][data-ref="${ref}"]`).first();
const top = async (page: Page, ref: string) => Math.round((await seg(page, ref).boundingBox())!.y);
const bar = (page: Page) => page.locator("[data-panel-id] header").first();
const sheet = (page: Page) => page.locator('[data-panel-id][data-has-aside="true"]');

async function verseAt(page: Page, ref: string, y: number) {
  const b = (await seg(page, ref).boundingBox())!;
  await page.evaluate((d) => window.scrollBy(0, d), b.y - y);
  await expect.poll(() => top(page, ref)).toBe(y);
}

test.describe("the resources sheet on a phone", () => {
  test.beforeEach(({ page }) => test.skip((page.viewportSize()?.width ?? 0) > 600, "phone project only"));

  // @feature CON-009 @feature SHL-061
  test("a tapped verse goes to 134px from the top, above the sheet, and the reader's bar gives way @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    await expect(seg(page, "Genesis 1:3")).toBeVisible();
    await expect(bar(page)).toBeVisible();
    // low on the screen, where the sheet will be
    await verseAt(page, "Genesis 1:3", 560);
    await seg(page, "Genesis 1:3").tap({ position: { x: 20, y: 10 } });
    await expect(page).toHaveURL(/\/Genesis\.1\.3\?lang=bi&with=all$/);
    await expect(sheet(page)).toHaveCount(1);
    await expect.poll(() => top(page, "Genesis 1:3")).toBe(134);
    await expect(bar(page)).toBeHidden();
    // the verse takes a tap where it now is (nothing over it)
    expect(await covering(page, `[document.querySelector('[role="group"][data-ref="Genesis 1:3"]')]`)).toEqual([null]);
  });

  // @feature CON-009 @feature SHL-061
  test("tapping the verse again closes the sheet: the bar comes back and the verse stays where it is @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    await verseAt(page, "Genesis 1:3", 300);
    await seg(page, "Genesis 1:3").tap({ position: { x: 20, y: 10 } });
    await expect.poll(() => top(page, "Genesis 1:3")).toBe(134);
    await seg(page, "Genesis 1:3").tap({ position: { x: 20, y: 10 } });
    await expect(sheet(page)).toHaveCount(0);
    await expect(bar(page)).toBeVisible();
    await expect(page).toHaveURL(/\/Genesis\.1\.3\?lang=bi/);
    expect(await top(page, "Genesis 1:3")).toBe(134);
  });

  // @feature CON-009
  test("with the sheet open, another verse tapped above it goes to the same place @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    await verseAt(page, "Genesis 1:4", 300);
    await seg(page, "Genesis 1:4").tap({ position: { x: 20, y: 10 } });
    await expect.poll(() => top(page, "Genesis 1:4")).toBe(134);
    // Genesis 1:3 ends just above it
    const b = (await seg(page, "Genesis 1:3").boundingBox())!;
    expect(b.y + b.height).toBeGreaterThan(20);
    await page.touchscreen.tap(b.x + 20, Math.max(5, b.y + b.height - 15));
    await expect(page).toHaveURL(/\/Genesis\.1\.3\?lang=bi&with=all$/);
    await expect.poll(() => top(page, "Genesis 1:3")).toBe(134);
    await expect(bar(page)).toBeHidden();
  });

  // @feature CON-009
  test("the sheet's Close brings the bar back and leaves the verse where it is @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    await verseAt(page, "Genesis 1:3", 300);
    await seg(page, "Genesis 1:3").tap({ position: { x: 20, y: 10 } });
    await expect.poll(() => top(page, "Genesis 1:3")).toBe(134);
    await sheet(page).getByRole("button", { name: "Close", exact: true }).tap();
    await expect(sheet(page)).toHaveCount(0);
    await expect(bar(page)).toBeVisible();
    expect(await top(page, "Genesis 1:3")).toBe(134);
  });
});

/* "Change" beside the version's name on a phone: a 44px tap area inside the reader's bar, and the bar's menu opens over it. */
test.describe("Change translation on a phone", () => {
  test.beforeEach(({ page }) => test.skip((page.viewportSize()?.width ?? 0) > 600, "phone project only"));

  // @feature TXD-064
  test("reads Change, takes a tap 44px tall, and opens the translations in the sheet @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    const change = page.getByRole("button", { name: "Change translation" });
    await expect(change).toBeVisible();
    expect(await change.evaluate((el) => (el as HTMLElement).innerText.trim())).toBe("Change");
    const box = (await change.boundingBox())!;
    const hits = await page.evaluate(([x, y, h]) => [y! - 11, y! + h! + 11].map((at) => !!document.elementFromPoint(x!, at)?.closest('button[aria-label="Change translation"]')), [box.x + box.width / 2, box.y, box.height]);
    expect(hits).toEqual([true, true]);
    await change.tap();
    await expect(page).toHaveURL(/with=Translations/);
    await expect(sheet(page)).toHaveCount(1);
  });

  // @feature SHL-061 @feature TXD-001
  test("the bar's text display menu: every option takes a tap @mobile", async ({ page }) => {
    await open(page, "/Genesis.1?lang=bi");
    await page.getByRole("button", { name: "Text display options" }).tap();
    const menu = page.locator('[class*="displayMenu"]');
    await expect(menu).toBeVisible();
    const n = await menu.locator("button").count();
    expect(n).toBeGreaterThan(4);
    expect(await covering(page, `[...document.querySelector('[class*="displayMenu"]').querySelectorAll("button")]`)).toEqual(Array(n).fill(null));
  });
});

/*
 * A footnote opens in place, inside the sentence right after its marker, as sefaria.org's .segment i.footnote (0.8em, #666, upright;
 * measured 2026-11-18 on Genesis 1:1, 375 and 1280: the note 17.6px, its first line beside the marker). Here it opened as a smaller
 * block under the whole verse.
 */
// @feature TXD-021
test("a footnote opens in place after its marker, 0.8em #666, and closes again", async ({ page }) => {
  await open(page, "/Genesis.1?lang=bi");
  const marker = page.locator('[role="group"][data-ref="Genesis 1:1"] sup[data-note]').first();
  await expect(marker).toBeVisible();
  await marker.click();
  const note = page.locator('[role="group"][data-ref="Genesis 1:1"] [role="note"]');
  await expect(note).toBeVisible();
  // in the sentence, right after the marker
  expect(await marker.evaluate((m) => m.nextElementSibling?.getAttribute("role"))).toBe("note");
  expect(await note.evaluate((n) => getComputedStyle(n).display)).toBe("inline");
  expect(await note.evaluate((n) => getComputedStyle(n).color)).toBe("rgb(102, 102, 102)");
  expect(await note.evaluate((n) => parseFloat(getComputedStyle(n).fontSize) / parseFloat(getComputedStyle(n.parentElement!).fontSize))).toBeCloseTo(0.8, 2);
  await page.locator('[role="group"][data-ref="Genesis 1:1"] sup[data-note]').first().click();
  await expect(note).toHaveCount(0);
});
