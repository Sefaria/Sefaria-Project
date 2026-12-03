import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { open } from "./helpers";

/**
 * Reader experiments, phase 0 (src/features/experiments): entering by a try-link (`?exp=`), the bar across navigation and reload,
 * Exit, Cancel, an invalid or unavailable link, ejection when the experiment is paused, the phone pill, the Hebrew interface and the
 * sample experiment's side panel. The catalogue (Django's GET /api/experiments) is answered here with page.route, in its shape
 * (experiments/views.py); nginx's routing by the cookie is tested by build/ci/reader-nginx-routing.py, not here.
 */
const SLUG = "sample_reading_time";
const row = (over: Record<string, unknown> = {}) => ({
  slug: SLUG,
  title: { en: "Reading time", he: "זמן קריאה" },
  pitch: { en: "How long a section takes to read.", he: "כמה זמן לוקח לקרוא פרק." },
  description: { en: "Shows an estimated reading time beside the text.", he: "מציג זמן קריאה משוער ליד הטקסט." },
  data_notice: { en: "Nothing.", he: "דבר." },
  image_url: null,
  owner: { name: "Sefaria Labs" },
  status: "live",
  requires_signin: false,
  stores_data: false,
  start_path: "/Genesis.1",
  kind: "builtin",
  live_at: null,
  ends_at: null,
  can_enter: true,
  reason: null,
  enrolled: false,
  voted: false,
  stats: null,
  listed: true,
  ...over,
});

/** Answer the catalogue; `state.row` can be changed between requests (a pause). Returns how many times it was asked. */
async function serveCatalogue(page: Page, state: { row: Record<string, unknown> | null; disabled?: boolean }) {
  const calls = { n: 0 };
  await page.route("**/api/experiments*", (r) => {
    calls.n++;
    r.fulfill({ contentType: "application/json", body: JSON.stringify({ experiments: state.row ? [state.row] : [], disabled: !!state.disabled }) });
  });
  return calls;
}

const expCookie = async (ctx: BrowserContext) => (await ctx.cookies()).find((c) => c.name === "reader_exp")?.value ?? null;
const bar = (page: Page) => page.getByRole("region", { name: "Active experiment" });

test.describe("reader experiments", () => {
  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("no cookie and no link: no catalogue request and no experiments code", async ({ page }) => {
    const asked: string[] = [];
    page.on("request", (r) => {
      const u = r.url();
      // the dev server serves each module by its path; the build names chunks after their module. Only the bar's small pieces
      // (ExperimentArea, active-slug, active-store) are in the page up front.
      const code = /\/features\/experiments\/(?!ExperimentArea|active-slug|active-store)|\/src\/experiments\/|\/lib\/experiments\/(?:host|react-slot|eject)|Experiment(?:Shell|Slot)-|sample_reading_time/;
      if (/\/api\/experiments/.test(u) || code.test(u)) asked.push(u);
    });
    await open(page, "/Genesis.1?lang=bi");
    await page.goto("/Exodus.2");
    await page.waitForSelector("html[data-hydrated='true']");
    await page.waitForLoadState("networkidle");
    expect(asked).toEqual([]);
    await expect(page.getByTestId("experiment-bar")).toHaveCount(0);
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  // @feature SHL-097 Reader experiments: the experiment bar
  test("a try-link asks first; Start enters, the bar stays across navigation and reload, Exit leaves to the same text", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await open(page, `/Genesis.1?exp=${SLUG}`);
    const sheet = page.getByTestId("experiment-confirm");
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText("Reading time");
    expect(await expCookie(context)).toBeNull(); // never a silent entry
    await sheet.getByRole("button", { name: "Start" }).click();
    await expect(bar(page)).toContainText("Reading time");
    await expect.poll(() => new URL(page.url()).searchParams.has("exp")).toBe(false);
    expect(await expCookie(context)).toBe(SLUG);
    expect(new URL(page.url()).pathname).toBe("/Genesis.1");

    // navigation within the reader
    await page.goto("/Exodus.2");
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(bar(page)).toContainText("Reading time");
    // a reload: the bar is in the server's render, before any script
    const html = await (await page.request.get("/Exodus.2", { headers: { cookie: `reader_exp=${SLUG}` } })).text();
    expect(html).toContain('data-testid="experiment-bar"');
    await page.reload();
    await expect(bar(page)).toContainText("Reading time");

    await bar(page).getByRole("button", { name: "Exit" }).click();
    await page.waitForLoadState("load");
    await page.waitForSelector("html[data-hydrated='true']");
    expect(new URL(page.url()).pathname).toBe("/Exodus.2");
    await expect(bar(page)).toHaveCount(0);
    expect(await expCookie(context)).toBeNull();
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("Cancel leaves the reader as it was, without the link", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await open(page, `/Genesis.1?exp=${SLUG}&lang=bi`);
    await page.getByTestId("experiment-confirm").getByRole("button", { name: "Cancel" }).click();
    await expect.poll(() => new URL(page.url()).searchParams.has("exp")).toBe(false);
    await page.waitForSelector("html[data-hydrated='true']");
    expect(new URL(page.url()).searchParams.get("lang")).toBe("bi");
    await expect(page.getByTestId("experiment-confirm")).toHaveCount(0);
    await expect(bar(page)).toHaveCount(0);
    expect(await expCookie(context)).toBeNull();
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("a malformed or unavailable link says so and enters nothing", async ({ page, context }) => {
    await serveCatalogue(page, { row: null });
    await open(page, "/Genesis.1?exp=Not-A-Slug");
    await expect(page.getByTestId("experiment-notice")).toContainText("not valid");
    await page.getByTestId("experiment-notice").getByRole("button", { name: "OK" }).click();
    await expect.poll(() => new URL(page.url()).searchParams.has("exp")).toBe(false);

    await open(page, "/Genesis.1?exp=no_such_thing");
    await expect(page.getByTestId("experiment-notice")).toContainText("not available");
    await page.getByTestId("experiment-notice").getByRole("button", { name: "OK" }).click();
    await expect.poll(() => new URL(page.url()).searchParams.has("exp")).toBe(false);
    expect(await expCookie(context)).toBeNull();
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("a paused experiment ejects its readers: a notice, the cookie cleared, the page reloaded without it", async ({ page, context }) => {
    const state = { row: row() as Record<string, unknown> | null };
    await serveCatalogue(page, state);
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await page.clock.install();
    await open(page, "/Genesis.1");
    await expect(bar(page)).toContainText("Reading time");
    state.row = row({ status: "paused", can_enter: false, reason: "not_live" });
    // the catalogue is asked again every minute (CATALOGUE_REFETCH_MS)
    await page.clock.fastForward(61_000);
    await expect(page.getByTestId("experiment-notice")).toContainText("has ended");
    expect(await expCookie(context)).toBeNull();
    await page.getByTestId("experiment-notice").getByRole("button", { name: "OK" }).click();
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(bar(page)).toHaveCount(0);
  });

  // @feature SHL-096 Reader experiments: modules, slots and the host
  test("the sample experiment's side panel: a Tools row, and the section's reading time", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await page.setViewportSize({ width: 1400, height: 900 });
    await open(page, "/Genesis.1.1?with=all&lang=bi");
    const link = page.getByRole("link", { name: /Reading time/ });
    await expect(link).toBeVisible({ timeout: 20_000 });
    await link.click();
    await expect.poll(() => new URL(page.url()).searchParams.get("with")).toBe("Experiment");
    await expect(page.getByTestId("reading-time")).toContainText(/About \d+ min/);
  });

  // @feature SHL-097 Reader experiments: the experiment bar
  test("in the Hebrew interface the bar and the sheet are in Hebrew", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await context.addCookies([{ name: "interfaceLang", value: "hebrew", domain: "localhost", path: "/" }]);
    await open(page, `/Genesis.1?exp=${SLUG}`);
    const sheet = page.getByTestId("experiment-confirm");
    await expect(sheet).toContainText("זמן קריאה");
    await sheet.getByRole("button", { name: "התחלה" }).click();
    const he = page.getByRole("region", { name: "ניסוי פעיל" });
    await expect(he).toContainText("זמן קריאה");
    await expect(he.getByRole("button", { name: "יציאה" })).toBeVisible();
  });

  // @feature SHL-097 Reader experiments: the experiment bar
  test("on a phone, reading: a pill that opens the bar @mobile", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/Genesis.1");
    const pill = page.getByTestId("experiment-pill");
    await expect(pill).toBeVisible();
    await expect(pill).toContainText("Reading time");
    await pill.click();
    await expect(page.locator('[data-testid="experiment-bar"][data-floating]')).toBeVisible();
    await expect(page.locator('[data-testid="experiment-bar"][data-floating]').getByRole("button", { name: "Exit" })).toBeVisible();
  });
});
