import { expect, test, type Page } from "@playwright/test";
import { open } from "./helpers";

/**
 * Assets on a phone (features/workspace/PhoneSheet.tsx, SHL-096): the asset takes the bottom of the screen, where the sidebar comes up;
 * a tapped verse brings the sidebar there, and a two-tab switch goes back and forth. The asset's frame is never reloaded by the
 * switch: a mark left in its window is still there after a round trip.
 */
const START = "/Genesis.1.1?lang=bi&a2=sample:seven-days&link=2-1";
const assetSection = (page: Page) => page.locator('section[data-panel-kind="asset"]');
const assetFrame = (page: Page) => page.frameLocator('section[data-panel-kind="asset"] iframe');
const verse = (page: Page, ref: string) => page.locator(`[role="group"][data-ref="${ref}"]`).first();
const tab = (page: Page, name: string) => page.getByRole("tab", { name });
const frameOf = (page: Page) => page.frames().find((f) => f !== page.mainFrame() && f.url() === "about:srcdoc")!;

test.describe("an asset on a phone", () => {
  test.beforeEach(({ page }) => test.skip((page.viewportSize()?.width ?? 0) > 600, "phone project only"));

  // @feature SHL-096 @feature SHL-093
  test("opens at the bottom of the screen, a tapped verse brings the sidebar there, the switch brings the asset back intact, and Back closes the sidebar @mobile", async ({ page }) => {
    await open(page, START);
    await expect(assetFrame(page).locator(".status")).toHaveText(/Day one/);
    const vh = page.viewportSize()!.height;
    // fixed to the bottom of the screen (its bottom edge is the screen's), about half of it; and still there after the page scrolls
    const bottomGap = async () => {
      const b = (await assetSection(page).boundingBox())!;
      return Math.abs(Math.round(b.y + b.height) - vh);
    };
    await expect.poll(bottomGap).toBeLessThanOrEqual(2);
    await page.evaluate(() => window.scrollBy(0, 400));
    await expect.poll(bottomGap).toBeLessThanOrEqual(2);
    const box = (await assetSection(page).boundingBox())!;
    expect(box.height).toBeGreaterThan(vh * 0.45);
    expect(box.height).toBeLessThan(vh * 0.6);
    await expect(page.getByRole("tablist")).toHaveCount(0); // nothing to switch between yet

    // leave a mark in the asset's own window: a reloaded frame would not have it
    await frameOf(page).evaluate(() => ((window as unknown as { __mark: number }).__mark = 7));

    await verse(page, "Genesis 1:3").tap({ position: { x: 20, y: 10 } });
    await expect(page).toHaveURL(/\/Genesis\.1\.3\?lang=bi&with=all&a3=sample:seven-days&link=2-1$/);
    await expect(tab(page, "Resources")).toHaveAttribute("aria-selected", "true");
    await expect(tab(page, "Interactive page")).toHaveAttribute("aria-selected", "false");
    await expect(page.getByText("About this Text")).toBeVisible();
    await expect(assetSection(page)).toBeHidden(); // behind the sidebar, still mounted
    expect(await assetSection(page).count()).toBe(1);

    // tap targets of at least 44px
    for (const name of ["Resources", "Interactive page"]) expect((await tab(page, name).boundingBox())!.height).toBeGreaterThanOrEqual(44);

    await tab(page, "Interactive page").tap();
    await expect(page).toHaveURL(/&sheet=asset$/);
    await expect(tab(page, "Interactive page")).toHaveAttribute("aria-selected", "true");
    await expect(assetSection(page)).toBeVisible();
    await expect(page.getByText("About this Text")).toBeHidden();
    expect(await frameOf(page).evaluate(() => (window as unknown as { __mark?: number }).__mark)).toBe(7);

    // a reload opens on the same tab
    await page.reload();
    await expect(tab(page, "Interactive page")).toHaveAttribute("aria-selected", "true");
    await expect(assetSection(page)).toBeVisible();
    await expect(assetFrame(page).locator(".status")).toHaveText(/Day/);
    await frameOf(page).evaluate(() => ((window as unknown as { __mark: number }).__mark = 8));

    // the switch is no history entry: Back undoes the chosen verse, so the sidebar closes and the asset is alone at the bottom
    await tab(page, "Resources").tap();
    await expect(page.getByText("About this Text")).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(/\/Genesis\.1\.1\?lang=bi(&aliyot=0)?&a2=sample:seven-days&link=2-1$/);
    await expect(page.getByRole("tablist")).toHaveCount(0);
    await expect(assetSection(page)).toBeVisible();
    expect(await frameOf(page).evaluate(() => (window as unknown as { __mark?: number }).__mark)).toBe(8);
  });
});

// @feature SHL-096
test("a wide screen keeps the asset beside its text, with no switch, whatever the address says", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 900, "desktop project only");
  await open(page, "/Genesis.1.3?lang=bi&with=all&a3=sample:seven-days&link=2-1&sheet=asset");
  await expect(assetSection(page)).toBeVisible();
  await expect(page.getByText("About this Text")).toBeVisible();
  await expect(page.getByRole("tablist", { name: "Bottom of the screen" })).toBeHidden();
  const text = (await page.locator('section[data-panel-id="p1"]').boundingBox())!;
  const asset = (await assetSection(page).boundingBox())!;
  expect(asset.x).toBeGreaterThan(text.x + text.width - 2); // beside, to the right
  expect(asset.height).toBeGreaterThan(page.viewportSize()!.height * 0.6);
});
