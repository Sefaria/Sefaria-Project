import { readFileSync } from "node:fs";
import { devices, expect, test, type Page } from "@playwright/test";
import { open } from "./helpers";

/**
 * Tzurat hadaf (TXD-071, the `tzurat_hadaf` lab; docs/TZURAT_HADAF.md). The lab is on only on the e2e server E2E_SOCIAL_URL
 * (playwright.config.ts). Rashi and Tosafot on Berakhot 2a are answered from fixtures (e2e/fixtures/daf, fetched from sefaria.org's
 * /api/v3/texts on 2026-12-14), so the run never needs a recording for them.
 */
const LAB_URL = process.env.E2E_SOCIAL_URL!;
const fixture = (name: string) => readFileSync(new URL(`./fixtures/daf/${name}-on-Berakhot-2a.json`, import.meta.url), "utf8");
const CORS = { "access-control-allow-origin": "*", "content-type": "application/json" };

async function serveCommentaries(page: Page) {
  for (const c of ["Rashi", "Tosafot"]) {
    await page.route(new RegExp(`/api/v3/texts/${c}%20on%20Berakhot%202a\\?`), (r) => r.fulfill({ body: fixture(c), headers: CORS }));
  }
  // the sidebar's version list for a chosen line (the cassette has only some lines of this daf): none is enough here
  await page.route(/\/api\/texts\/versions\/Berakhot%202a%3A\d+$/, (r) => r.fulfill({ body: "[]", headers: CORS }));
}

type Box = { x: number; y: number; width: number; height: number };
const overlaps = (a: Box, b: Box) => a.x < b.x + b.width - 1 && b.x < a.x + a.width - 1 && a.y < b.y + b.height - 1 && b.y < a.y + a.height - 1;

// @feature TXD-071
test.describe("tzurat hadaf (lab on)", () => {
  test.use({ baseURL: LAB_URL });

  test("Berakhot 2a is drawn as the Vilna page: gemara in the middle, Rashi inside, Tosafot outside, every piece a ref", async ({ page }) => {
    await serveCommentaries(page);
    await open(page, "/Berakhot.2a?lang=he");
    const daf = page.locator("[data-daf='Berakhot 2a']");
    await expect(daf).toHaveAttribute("data-daf-ready", "true", { timeout: 30_000 });

    const main = daf.locator("[data-daf-region=main]");
    const rashi = daf.locator("[data-daf-region=rashi]");
    const tosafot = daf.locator("[data-daf-region=tosafot]");
    expect(await main.count()).toBeGreaterThan(5);
    expect(await rashi.count()).toBeGreaterThan(5);
    expect(await tosafot.count()).toBeGreaterThan(3);
    // every piece names its own ref and its line of gemara
    for (const [loc, re] of [[main, /^Berakhot 2a:\d+$/], [rashi, /^Rashi on Berakhot 2a:\d+:\d+$/], [tosafot, /^Tosafot on Berakhot 2a:\d+:\d+$/]] as const) {
      const refs = await loc.evaluateAll((els) => els.map((e) => e.getAttribute("data-ref") ?? ""));
      for (const r of refs) expect(r).toMatch(re);
      const bases = await loc.evaluateAll((els) => els.map((e) => e.getAttribute("data-base") ?? ""));
      for (const b of bases) expect(b).toMatch(/^Berakhot 2a:\d+$/);
    }

    // amud a: Rashi (toward the binding) on the right, Tosafot on the left; the gemara's start in the middle, below the band
    const pageBox = (await daf.boundingBox())!;
    const mid = pageBox.x + pageBox.width / 2;
    const rashiFirst = (await rashi.first().boundingBox())!;
    const tosafotFirst = (await tosafot.first().boundingBox())!;
    const mainFirst = (await main.first().boundingBox())!;
    expect(rashiFirst.x).toBeGreaterThan(mid);
    expect(tosafotFirst.x + tosafotFirst.width).toBeLessThan(mid);
    expect(mainFirst.y).toBeGreaterThan(Math.min(rashiFirst.y, tosafotFirst.y) + 20);
    expect(mainFirst.x).toBeGreaterThan(pageBox.x + pageBox.width * 0.2);
    expect(mainFirst.x + mainFirst.width).toBeLessThan(pageBox.x + pageBox.width * 0.8);

    // no text lies on another: the rectangles of each line of the three texts never cross
    const lines = async (sel: string) =>
      page.evaluate((s) => {
        const out: { x: number; y: number; width: number; height: number }[] = [];
        for (const el of document.querySelectorAll(s)) for (const r of el.getClientRects()) if (r.width > 2) out.push({ x: r.x, y: r.y, width: r.width, height: r.height });
        return out;
      }, sel);
    const [m, l, r] = await Promise.all([lines("[data-daf-region=main]"), lines("[data-daf-region=tosafot]"), lines("[data-daf-region=rashi]")]);
    const clashes = [...m.flatMap((a) => [...l, ...r].filter((b) => overlaps(a, b))), ...l.flatMap((a) => r.filter((b) => overlaps(a, b)))];
    expect(clashes).toEqual([]);
    // the page is as tall as its lowest text, so what follows it is not drawn over it
    const lowest = Math.max(...[...m, ...l, ...r].map((b) => b.y + b.height));
    expect(pageBox.y + pageBox.height).toBeGreaterThanOrEqual(lowest - 1);
  });

  test("choosing a Rashi chooses its line of gemara: the address, the sidebar, and the highlight follow", async ({ page }) => {
    await serveCommentaries(page);
    await open(page, "/Berakhot.2a?lang=he");
    const daf = page.locator("[data-daf='Berakhot 2a']");
    await expect(daf).toHaveAttribute("data-daf-ready", "true", { timeout: 30_000 });
    const piece = daf.locator("[data-daf-region=rashi]").first();
    const base = (await piece.getAttribute("data-base"))!;
    await piece.click();
    await expect(page).toHaveURL(new RegExp(`/Berakhot\\.2a\\.${base.split(":")[1]}(\\?|$)`));
    await expect(page.getByRole("complementary")).toBeVisible();
    await expect(daf.locator(`[data-daf-region=main][data-ref='${base}']`)).toHaveAttribute("data-selected", "true");
    await expect(piece).toHaveAttribute("data-selected", "true");
    // a piece is a button for the keyboard too
    await daf.locator("[data-daf-region=main]").nth(3).focus();
    await page.keyboard.press("Enter");
    const next = await daf.locator("[data-daf-region=main]").nth(3).getAttribute("data-ref");
    await expect(page).toHaveURL(new RegExp(`/Berakhot\\.2a\\.${next!.split(":")[1]}(\\?|$)`));
  });

  test("Running text goes back to the reader's own text; the page layout button returns", async ({ page }) => {
    await serveCommentaries(page);
    await open(page, "/Berakhot.2a?lang=he");
    await expect(page.locator("[data-daf-ready=true]")).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Running text" }).click();
    await expect(page.locator("[data-daf]")).toHaveCount(0);
    await expect(page.locator("[data-ref='Berakhot 2a:2']").first()).toBeVisible();
    await page.getByRole("button", { name: /Page layout/ }).click();
    await expect(page.locator("[data-daf-ready=true]")).toBeVisible();
  });

  test("not a daf of the Bavli: Genesis reads as ever", async ({ page }) => {
    await open(page, "/Genesis.1?lang=en");
    await expect(page.locator("[data-ref='Genesis 1:1']").first()).toBeVisible();
    await expect(page.locator("[data-daf]")).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Page layout/ })).toHaveCount(0);
  });
});

// @feature TXD-071
test.describe("tzurat hadaf on a phone @mobile", () => {
  test.use({ baseURL: LAB_URL, viewport: { width: 412, height: 839 }, userAgent: devices["Pixel 7"].userAgent, isMobile: true, hasTouch: true });

  test("too narrow for three columns: the daf opens as running text, and the layout is one tap away", async ({ page }) => {
    await serveCommentaries(page);
    await open(page, "/Berakhot.2a?lang=he");
    await expect(page.locator("[data-ref='Berakhot 2a:2']").first()).toBeVisible();
    await expect(page.locator("[data-daf]")).toHaveCount(0);
    // the button is in the server's page before the app has hydrated: tap until the app answers
    await expect(async () => {
      await page.getByRole("button", { name: /Page layout/ }).click();
      await expect(page.locator("[data-daf]")).toHaveCount(1, { timeout: 2_000 });
    }).toPass({ timeout: 30_000 });
    await expect(page.locator("[data-daf-ready=true]")).toBeVisible({ timeout: 30_000 });
  });
});

// @feature TXD-071
test("lab off (the main e2e server): a daf reads as running text, with no way into the layout", async ({ page }) => {
  await open(page, "/Berakhot.2a?lang=he");
  await expect(page.locator("[data-ref='Berakhot 2a:2']").first()).toBeVisible();
  await expect(page.locator("[data-daf]")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Page layout/ })).toHaveCount(0);
});
