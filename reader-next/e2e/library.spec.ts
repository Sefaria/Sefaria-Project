import { expect, test } from "@playwright/test";
import { open } from "./helpers";

// @feature LIB-001 @feature LIB-008 @feature LIB-009 @feature LIB-011 @feature LIB-012 @feature LIB-014 @feature LIB-023 @feature LIB-031 @feature LIB-069 @feature RTE-009
test.describe("the library (verified against sefaria.org)", () => {
  test("/texts: Browse the Library; a category card goes to its page; a book to its page", async ({ page }) => {
    await open(page, "/texts");
    await expect(page.getByRole("heading", { level: 1, name: "Browse the Library" })).toBeVisible();
    await expect(page.getByRole("complementary").getByText("A Living Library of Torah")).toBeVisible();
    await page.getByRole("link", { name: "Tanakh", exact: true }).click();
    await expect(page).toHaveURL(/\/texts\/Tanakh$/);
    await expect(page.getByRole("heading", { level: 2, name: /^Torah/ })).toBeVisible();
    await page.getByRole("link", { name: "Genesis", exact: true }).first().click();
    await expect(page).toHaveURL(/\/Genesis$/);
    await expect(page.getByRole("heading", { level: 1, name: "Genesis" })).toBeVisible();
  });

  test("Talmud: Babylonian is the default; Jerusalem switches by link; the footer is there", async ({ page }) => {
    await open(page, "/texts/Talmud");
    await expect(page.getByRole("link", { name: "Babylonian", exact: true })).toHaveAttribute("data-current", "true");
    await expect(page.getByRole("link", { name: "The William Davidson Edition" })).toBeVisible();
    await page.getByRole("link", { name: "Jerusalem", exact: true }).click();
    await expect(page).toHaveURL(/\/texts\/Talmud\/Yerushalmi$/);
    await expect(page.getByRole("navigation", { name: "Footer links" }).getByRole("link", { name: "Privacy Policy" })).toBeVisible();
  });

  test("the old spelling Tanach goes to Tanakh; an unknown category shows the library home", async ({ page, request }) => {
    const r = await request.get("/texts/Tanach/Torah", { maxRedirects: 0 });
    expect(r.status()).toBe(301);
    expect(r.headers().location).toMatch(/\/texts\/Tanakh\/Torah$/);
    await open(page, "/texts/Nope");
    await expect(page.getByRole("heading", { level: 1, name: "Browse the Library" })).toBeVisible();
    // /texts/history (where Django's /texts/recent goes) is the library home with its own title, as on sefaria.org (not "history | …")
    await open(page, "/texts/history");
    await expect(page.getByRole("heading", { level: 1, name: "Browse the Library" })).toBeVisible();
    await expect(page).toHaveTitle("Sefaria: a Living Library of Jewish Texts Online");
    // PLT-006: the title the reader sees on sefaria.org and the description its server writes (VERIFIED 2026-11-10)
    await open(page, "/texts/Tanakh/Torah");
    await expect(page).toHaveTitle("Tanakh, Torah | The Sefaria Library");
    await expect(page.locator('meta[name="description"]')).toHaveAttribute("content", "Five Books of Moses");
    await open(page, "/Genesis");
    await expect(page).toHaveTitle("Genesis | The Sefaria Library");
    await expect(page.locator('meta[property="og:description"]')).toHaveAttribute("content", /^Genesis \(“Bereshit”\).* Read the text of Genesis online with commentaries and connections\.$/);
    // PLT-008: og:url, canonical and alternates as base.html (configured canonical origin: www.sefaria.org)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", /^https:\/\/www\.sefaria\.org\/Genesis$/);
    await expect(page.locator('link[rel="alternate"][hreflang="he"]')).toHaveAttribute("href", /\/\/www\.sefaria\.org\.il\/Genesis$/);
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute("content", /\/Genesis$/);
    await open(page, "/search?q=moses");
    await expect(page).toHaveTitle("moses | The Sefaria Library");
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(0);
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute("content", /\/search\?q=moses$/);
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
  });
});

// @feature LIB-004
test.describe("library home on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test("the About blurb sits under 'Browse the Library', above the categories (verified with a phone User-Agent)", async ({ page }) => {
    await open(page, "/texts");
    const blurb = page.getByText("Sefaria is home to 3,000 years of Jewish texts.").first();
    await expect(blurb).toBeVisible();
    const h = await page.getByRole("heading", { name: "Browse the Library" }).boundingBox();
    const b = await blurb.boundingBox();
    const t = await page.getByRole("link", { name: "Tanakh" }).first().boundingBox();
    expect(b!.y).toBeGreaterThan(h!.y);
    expect(b!.y).toBeLessThan(t!.y);
  });
  test("not on a wide screen (the sidebar has it)", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, "/texts");
    const visible = await page.evaluate(() => [...document.querySelectorAll("p")].filter((p) => p.textContent?.includes("Sefaria is home to 3,000 years") && p.getClientRects().length > 0).length);
    expect(visible).toBe(1); // the sidebar's only
  });
});

// CODE_REVIEW R-14: the whole catalog (3.5 MB) was in the HTML of every library and search page
test("library and search pages carry their slice of the catalog, not all of it", async ({ request, page }) => {
  for (const [path, max] of [["/texts", 300_000], ["/texts/Tanakh/Torah", 400_000], ["/search?q=light&tab=text&search_tab=sources&tvar=1&tsort=relevance", 400_000]] as const) {
    const html = await (await request.get(path)).text();
    expect(html.length, path).toBeLessThan(max);
  }
  // the search filters arrive once the catalog is on the client
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/search?q=light&tab=text&search_tab=sources&tvar=1&tsort=relevance");
  await expect(page.getByRole("checkbox", { name: "Tanakh", exact: true })).toBeVisible({ timeout: 15_000 });
});

// @feature USL-014 @feature LIB-004: the reader's last texts above "Browse the Library" (it took Recently Viewed's place). Signed out
// they are the user_history cookie's, which the server reads: only the latest text shows, with the invitation to sign up
test.describe("Currently Learning on the library home", () => {
  const now = Math.floor(Date.now() / 1000);
  const HISTORY = [
    { ref: "Genesis 1:3", he_ref: "בראשית א׳:ג׳", book: "Genesis", versions: { en: null, he: null }, time_stamp: now },
    { ref: "Berakhot 2a:1", book: "Berakhot", versions: { en: null, he: null }, time_stamp: now - 60 },
  ];
  const withHistory = (context: import("@playwright/test").BrowserContext) =>
    context.addCookies([{ name: "user_history", value: encodeURIComponent(JSON.stringify(HISTORY)), domain: "localhost", path: "/" }]);

  test("signed out: the latest text as a card, a link to its place, and the invitation to sign up; the page is never shared", async ({ page, context }) => {
    await withHistory(context);
    const res = await open(page, "/texts");
    expect(res!.headers()["cache-control"]).toBe("private, no-store");
    const section = page.getByTestId("currently-learning");
    await expect(section.getByRole("heading", { level: 2, name: "Currently Learning" })).toBeVisible();
    await expect(section.getByRole("heading", { level: 3 })).toHaveText(["Genesis"]);
    await expect(section.getByText("Left off at 1:3")).toBeVisible();
    await expect(section.getByRole("link", { name: "Continue learning: Genesis" })).toHaveAttribute("href", "/Genesis.1.3");
    await expect(section.getByRole("link", { name: "Sign up or log in" })).toHaveAttribute("href", /^\/register\?next=/);
    // above the page's title
    const [box, title] = await Promise.all([section.boundingBox(), page.getByRole("heading", { level: 1, name: "Browse the Library" }).boundingBox()]);
    expect(box!.y).toBeLessThan(title!.y);
    await expect(page.getByRole("heading", { name: "Recently Viewed" })).toHaveCount(0);
  });

  test("nothing when nothing was read", async ({ page }) => {
    await open(page, "/texts");
    await expect(page.getByRole("heading", { level: 1, name: "Browse the Library" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Currently Learning" })).toHaveCount(0);
  });

  test("the header's history icon lists the latest text, and offers Sign up and Log in", async ({ page, context }) => {
    await withHistory(context);
    await open(page, "/texts");
    await page.getByTestId("history-menu").click();
    const list = page.getByRole("dialog", { name: "Currently Learning" });
    await expect(list.getByRole("listitem")).toHaveCount(1);
    await expect(list.getByRole("listitem").getByRole("link")).toHaveAttribute("href", "/Genesis.1.3");
    await expect(list.getByRole("link", { name: "Sign up" })).toHaveAttribute("href", /^\/register\?next=%2Ftexts/);
    await expect(list.getByRole("link", { name: "Log in" })).toHaveAttribute("href", /^\/login\?next=%2Ftexts/);
    await page.keyboard.press("Escape");
    await expect(list).toHaveCount(0);
  });

  test.describe("on a phone", () => {
    test.use({ viewport: { width: 390, height: 844 } });
    test("a band of rows above the title; the header's history icon opens a drawer", async ({ page, context }) => {
      await withHistory(context);
      await open(page, "/texts");
      const band = page.getByTestId("currently-learning-phone");
      await expect(band).toBeVisible();
      await expect(page.getByTestId("currently-learning")).toBeHidden();
      await expect(band.getByRole("listitem")).toHaveCount(1);
      expect((await band.boundingBox())!.x).toBe(0); // to the screen's edges
      await page.getByTestId("history-drawer-button-phone").click();
      const drawer = page.getByTestId("history-drawer");
      await expect(drawer.getByRole("heading", { name: "Currently Learning" })).toBeVisible();
      await expect(drawer.getByRole("listitem")).toHaveCount(1);
      await drawer.getByRole("button", { name: "Close" }).click();
      await expect(drawer).toHaveCount(0);
    });
  });
});

// @feature LIB-005: the old TextsPage Dedication (a Google Sheet by date; the day turns at 6 pm local time). Today's sheet rows are
// empty on sefaria.org (2026-11-10), so the band is shown here from a stand-in answer
test("the daily dedication: today's row of the sheet, under the title; nothing for an empty day", async ({ page }) => {
  const date = await page.evaluate(() => {
    const d = new Date(Date.now() + 6 * 3_600_000);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  });
  let answer = "";
  await page.route(/docs\.google\.com\/spreadsheets\/d\/11c9Yw9FdfLnfbIWqvUztCt-QICW5790dfFGgXH7IB1k\/gviz/, (r) => r.fulfill({ status: 200, contentType: "text/plain", body: answer, headers: { "access-control-allow-origin": "*" } }));
  answer = `/*O_o*/\ngoogle.visualization.Query.setResponse({"table":{"rows":[{"c":[{"v":"Date()","f":"${date}"},{"v":"Today's learning is dedicated by [the Levi family](https://example.org)"},{"v":"הלימוד היום מוקדש"}]}]}});`;
  await open(page, "/texts");
  const band = page.locator("[data-dedication]");
  await expect(band).toHaveText("Today's learning is dedicated by the Levi family");
  await expect(band.getByRole("link")).toHaveAttribute("href", "https://example.org");
  const [title, box, grid] = await Promise.all([page.getByRole("heading", { level: 1 }).boundingBox(), band.boundingBox(), page.locator("[data-cat='Tanakh']").boundingBox()]);
  expect(box!.y).toBeGreaterThan(title!.y);
  expect(grid!.y).toBeGreaterThan(box!.y + box!.height);
  expect(await band.evaluate((e) => [getComputedStyle(e).paddingTop, getComputedStyle(e).fontSize, getComputedStyle(e.firstElementChild!).fontStyle])).toEqual(["26px", "18px", "italic"]);
  answer = `google.visualization.Query.setResponse({"table":{"rows":[{"c":[{"f":"${date}"},null,{"v":null}]}]}});`;
  await page.evaluate(() => sessionStorage.clear());
  await page.context().clearCookies();
  const fresh = await page.context().newPage();
  await fresh.route(/docs\.google\.com/, (r) => r.fulfill({ status: 200, contentType: "text/plain", body: answer }));
  await open(fresh, "/texts");
  await expect(fresh.getByRole("heading", { level: 1, name: "Browse the Library" })).toBeVisible();
  await fresh.waitForTimeout(500);
  await expect(fresh.locator("[data-dedication]")).toHaveCount(0);
});
