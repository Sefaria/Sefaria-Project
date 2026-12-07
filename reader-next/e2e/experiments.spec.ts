import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { open, wheel } from "./helpers";
import { row, SLUG } from "./fixtures/experiments";

/**
 * Reader experiments, phase 0 (src/features/experiments): entering by a try-link (`?exp=`), the bar across navigation and reload,
 * Exit, Cancel, an invalid or unavailable link, ejection when the experiment is paused, the phone pill, the Hebrew interface and the
 * sample experiment's side panel. The catalogue (Django's GET /api/experiments) is answered here with page.route, in its shape
 * (experiments/views.py), from the fixture experiment e2e/fixtures/experiments.ts; nginx's routing by the cookie is tested by build/ci/reader-nginx-routing.py, not here.
 */
/** Answer the catalogue; `state.row` can be changed between requests (a pause). Returns how many times it was asked. */
async function serveCatalogue(page: Page, state: { row: Record<string, unknown> | null; disabled?: boolean }) {
  const calls = { n: 0 };
  await page.route("**/api/experiments*", (r) => {
    calls.n++;
    r.fulfill({ contentType: "application/json", body: JSON.stringify({ experiments: state.row ? [state.row] : [], disabled: !!state.disabled }) });
  });
  return calls;
}

/** Answer the write routes (enter, exit, feedback); returns what was posted. */
async function serveWrites(page: Page, status = 200) {
  const posts: { path: string; body: Record<string, unknown> }[] = [];
  await page.context().addCookies([{ name: "csrftoken", value: "test-csrf", domain: "localhost", path: "/" }]);
  await page.route("**/api/experiments/*/*", (r) => {
    posts.push({ path: new URL(r.request().url()).pathname, body: JSON.parse(r.request().postData() || "{}") });
    r.fulfill({ status, contentType: "application/json", body: JSON.stringify(status < 300 ? { ok: true } : { error: "not_live" }) });
  });
  return posts;
}
type Logged = { channel: string; name: string; params?: Record<string, unknown> };
const events = (page: Page) => page.evaluate(() => ((window as unknown as { __SEFARIA_ANALYTICS__?: Logged[] }).__SEFARIA_ANALYTICS__ ?? []).filter((e) => e.name.startsWith("experiment_")));

const expCookie = async (ctx: BrowserContext) => (await ctx.cookies()).find((c) => c.name === "reader_exp")?.value ?? null;
const bar = (page: Page) => page.getByRole("region", { name: "Active experiment" });

test.describe("reader experiments", () => {
  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("no cookie and no link: no catalogue request and no experiments code", async ({ page }) => {
    const asked: string[] = [];
    page.on("request", (r) => {
      const u = r.url();
      // the dev server serves each module by its path; the build names chunks after their module. Only the bar's small pieces
      // (ExperimentArea, active-slug, active-store) and the Experiments page's title (experiments-head) are in the page up front.
      // every module under these folders but the first-load ones (scripts/budgets/measure.mjs EXPERIMENT_UP_FRONT_ALLOWED, which
      // checks the production build by module)
      const code = /\/src\/features\/experiments\/(?!ExperimentArea|active-slug|active-store|experiments-head)|\/src\/experiments\/|\/src\/lib\/experiments\/(?!cookie|slug|param|sort\.)|\/src\/ui\/ExperimentBar\/|Experiment(?:Shell|Slot|Bar)-|sample_reading_time|sample_saved_place/;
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
    // a reload: the bar's place is in the server's render, before any script (the bar's own code is not: it loads after hydration)
    const html = await (await page.request.get("/Exodus.2", { headers: { cookie: `reader_exp=${SLUG}` } })).text();
    expect(html).toContain('data-testid="experiment-bar-placeholder"');
    expect(html).toContain('data-experiment="sample_reading_time"');
    await page.reload();
    await expect(bar(page)).toContainText("Reading time");

    await bar(page).getByRole("button", { name: "Exit" }).click();
    // the exit prompt first; leaving without answering is one click
    await page.getByTestId("experiment-exit-prompt").getByRole("button", { name: "Exit without answering" }).click();
    await page.waitForURL(/\/Exodus\.2/);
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

  /** In the sample experiment with its side panel open, then paused; the next check (every 30 s) ejects. */
  async function pauseWhileInside(page: Page, context: BrowserContext, guardHolds: boolean) {
    const state = { row: row() as Record<string, unknown> | null };
    await serveCatalogue(page, state);
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await page.setViewportSize({ width: 1400, height: 900 });
    await page.clock.install();
    await open(page, "/Genesis.1.1?with=Experiment&lang=bi");
    await expect(bar(page)).toContainText("Reading time");
    await expect(page.getByTestId("reading-time")).toBeVisible({ timeout: 20_000 });
    // a reload marker, and (guardHolds) an ejection a minute ago: the reload guard (lib/experiments/eject.ts) then holds the reload back
    await page.evaluate((hold) => {
      (window as unknown as { __noReload?: boolean }).__noReload = true;
      if (hold) sessionStorage.setItem("reader_exp_ejected", String(Date.now() - 60_000));
    }, guardHolds);
    state.row = row({ status: "paused", can_enter: false, reason: "not_live" });
    // the active experiment is asked again every 30 seconds (CATALOGUE_REFETCH_MS)
    await page.clock.fastForward(31_000);
    const notice = page.getByTestId("experiment-notice");
    await expect(notice).toContainText("has ended");
    // out at once, before OK: no bar, no side panel, no cookie
    await expect(bar(page)).toHaveCount(0);
    await expect(page.getByTestId("reading-time")).toHaveCount(0);
    expect(await expCookie(context)).toBeNull();
    await notice.getByRole("button", { name: "OK" }).click();
  }

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("a paused experiment ejects its readers within 30 seconds: out at once, a notice, then a reload without it", async ({ page, context }) => {
    await pauseWhileInside(page, context, false);
    await expect.poll(() => page.evaluate(() => (window as unknown as { __noReload?: boolean }).__noReload ?? false)).toBe(false);
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(bar(page)).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.dataset.experiment ?? null)).toBeNull();
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("ejected again within the reload guard: no reload, and still out of the experiment", async ({ page, context }) => {
    await pauseWhileInside(page, context, true);
    await expect(page.getByTestId("experiment-notice")).toHaveCount(0);
    expect(await page.evaluate(() => (window as unknown as { __noReload?: boolean }).__noReload)).toBe(true);
    await expect(bar(page)).toHaveCount(0);
    await expect(page.getByTestId("reading-time")).toHaveCount(0);
  });

  // @feature SHL-095 Reader experiments: active experiment and try-link
  test("a malformed reader_exp cookie is expired by the server and cleared, with one reload", async ({ page, context }) => {
    await context.addCookies([{ name: "reader_exp", value: "Not-A-Slug", domain: "localhost", path: "/" }]);
    const res = await page.goto("/Genesis.1");
    expect((await res!.allHeaders())["set-cookie"] ?? "").toContain("reader_exp=; Max-Age=0");
    await page.waitForSelector("html[data-hydrated='true']");
    await expect.poll(() => expCookie(context)).toBeNull();
    await expect(page.getByTestId("experiment-bar")).toHaveCount(0);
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
  for (const lang of ["english", "hebrew"] as const) {
    test(`on a phone, reading (${lang}): the bar, a pill after the first scroll, a tap opens it, a scroll folds it @mobile`, async ({ page, context }, info) => {
      await serveCatalogue(page, { row: row() });
      await context.addCookies([
        { name: "reader_exp", value: SLUG, domain: "localhost", path: "/" },
        ...(lang === "hebrew" ? [{ name: "interfaceLang", value: "hebrew", domain: "localhost", path: "/" }] : []),
      ]);
      await page.setViewportSize({ width: 390, height: 844 });
      await open(page, "/Genesis.1");
      const inPlace = page.locator('[data-testid="experiment-bar"]:not([data-floating])');
      const floating = page.locator('[data-testid="experiment-bar"][data-floating]');
      const pill = page.getByTestId("experiment-pill");
      await expect(inPlace).toBeVisible();
      await expect(pill).toHaveCount(0);
      await page.screenshot({ path: info.outputPath(`phone-${lang}-1-bar.png`) });

      await wheel(page, 600, 3);
      await expect(pill).toBeVisible();
      await expect(pill).toContainText(lang === "hebrew" ? "זמן קריאה" : "Reading time");
      await expect(inPlace).toBeHidden(); // never drawn twice
      await page.screenshot({ path: info.outputPath(`phone-${lang}-2-pill.png`) });

      await pill.click();
      await expect(floating).toBeVisible();
      await expect(floating.getByRole("button", { name: lang === "hebrew" ? "יציאה" : "Exit" })).toBeVisible();
      await page.screenshot({ path: info.outputPath(`phone-${lang}-3-expanded.png`) });

      await wheel(page, 300, 1);
      await expect(floating).toHaveCount(0);
      await expect(pill).toBeVisible();
    });
  }

  // @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
  test("the Experiments page: find, Try with the sheet, the bar; the card then offers Exit", async ({ page, context }) => {
    await serveCatalogue(page, { row: row({ live_at: new Date().toISOString() }) });
    await serveWrites(page);
    await open(page, "/experiments");
    await expect(page.getByRole("heading", { name: "Experiments", level: 1 })).toBeVisible();
    const card = page.getByRole("listitem").filter({ hasText: "Reading time" });
    await expect(card).toContainText("New");
    await card.getByRole("button", { name: "Try it" }).click();
    await page.getByTestId("experiment-confirm").getByRole("button", { name: "Start" }).click();
    // the experiment's start page
    await expect.poll(() => new URL(page.url()).pathname).toBe("/Genesis.1");
    await expect(bar(page)).toContainText("Reading time");
    expect(await expCookie(context)).toBe(SLUG);
    await page.goto("/experiments");
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(page.getByRole("listitem").filter({ hasText: "Reading time" }).getByRole("button", { name: "Exit" })).toBeVisible();
    const names = (await events(page)).map((e) => e.name);
    expect(names).toEqual(expect.arrayContaining(["experiment_catalogue_viewed"]));
  });

  // @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
  test("Feedback from the bar is sent with the page it came from; the exit prompt's answer goes with the exit", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    const posts = await serveWrites(page);
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await open(page, "/Genesis.1");
    await bar(page).getByRole("button", { name: "Feedback" }).click();
    const form = page.getByTestId("experiment-feedback");
    await form.getByLabel("What worked, what did not?").fill("The estimate seems long.");
    await form.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText("Thank you.", { exact: false })).toBeVisible();
    expect(posts.at(-1)).toEqual({ path: `/api/experiments/${SLUG}/feedback`, body: { text: "The estimate seems long.", path: expect.stringMatching(/^\/Genesis\.1(\?|$)/) } });
    expect((await events(page)).some((e) => e.name === "experiment_feedback_sent")).toBe(true);
    // every event while in the experiment carries its slug
    expect((await events(page)).every((e) => e.params?.experiment === SLUG)).toBe(true);
    await page.getByTestId("experiment-feedback-sent").getByRole("button", { name: "Close" }).click();

    // signed out, the exit prompt's comment is sent as feedback with the rating
    await bar(page).getByRole("button", { name: "Exit" }).click();
    const prompt = page.getByTestId("experiment-exit-prompt");
    await prompt.getByRole("button", { name: /Liked it/ }).click();
    await prompt.getByLabel("Anything to add? (optional)").fill("Useful.");
    await prompt.getByRole("button", { name: "Send and exit" }).click();
    await page.waitForLoadState("load");
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(bar(page)).toHaveCount(0);
    expect(posts.at(-1)).toEqual({ path: `/api/experiments/${SLUG}/feedback`, body: { text: "Useful.", rating: 1, path: expect.stringMatching(/^\/Genesis\.1(\?|$)/) } });
    expect(await expCookie(context)).toBeNull();
  });

  // @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
  test("the Experiments page in Hebrew, on a phone: stacked cards and full-width actions @mobile", async ({ page, context }) => {
    await serveCatalogue(page, { row: row() });
    await context.addCookies([{ name: "interfaceLang", value: "hebrew", domain: "localhost", path: "/" }]);
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/experiments");
    await expect(page.getByRole("heading", { name: "ניסויים", level: 1 })).toBeVisible();
    // a site page, not a text: the site header stays on a phone (src/lib/reader/paths.ts)
    expect((await page.locator("header").first().boundingBox())?.height ?? 0).toBeGreaterThan(0);
    const button = page.getByRole("listitem").filter({ hasText: "זמן קריאה" }).getByRole("button", { name: "לנסות" });
    const box = await button.boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44);
    expect(box!.width).toBeGreaterThan(300);
  });

  // ── phase 2: the leaderboard, votes, saving ────────────────────────────────────────────────────────────────────────────────

  // @feature SHL-099 Reader experiments: the leaderboard and votes
  test("the leaderboard: ranks with three live, counts below 10 hidden, the order in ?sort=, Vote signed out asks for an account", async ({ page }) => {
    const day = 86_400_000;
    const rows = [
      row({ slug: "aaa_one", title: { en: "Alpha", he: "אלפא" }, live_at: new Date(Date.now() - 40 * day).toISOString(), stats: { tried: 1200, came_back: 300, came_back_share: 0.25, votes: 80, votes_14d: 30, tried_14d: 400, loved_rank: 2 } }),
      row({ slug: "bbb_two", title: { en: "Beta", he: "בטא" }, live_at: new Date(Date.now() - 2 * day).toISOString(), stats: { tried: 40, came_back: null, came_back_share: null, votes: null, votes_14d: null, tried_14d: 40, loved_rank: null } }),
      row({ slug: "ccc_three", title: { en: "Gamma", he: "גמא" }, live_at: new Date(Date.now() - 20 * day).toISOString(), stats: { tried: 500, came_back: 90, came_back_share: 0.18, votes: 60, votes_14d: 12, tried_14d: 100, loved_rank: 1 } }),
    ];
    await page.route("**/api/experiments*", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ experiments: rows, disabled: false }) }));
    await page.route(/\/_allauth\/browser\/v1\/auth\/session$/, (r) => r.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ meta: { is_authenticated: false } }) }));
    await open(page, "/experiments");
    const names = () => page.getByRole("listitem").locator("h2").allInnerTexts();
    await expect.poll(names).toEqual([expect.stringContaining("Alpha"), expect.stringContaining("Beta"), expect.stringContaining("Gamma")]);
    const alpha = page.getByRole("listitem").filter({ hasText: "Alpha" });
    await expect(alpha).toContainText("1");
    await expect(alpha.getByTestId("experiment-stats")).toHaveText("Tried by 1,200 · 25% came back · 80 votes");
    const beta = page.getByRole("listitem").filter({ hasText: "Beta" });
    await expect(beta.getByTestId("experiment-stats")).toHaveText("Tried by 40");
    await expect(beta).toContainText("New");
    await expect(beta.getByTestId("experiment-vote")).toHaveText("Vote");
    await expect(alpha.getByTestId("experiment-vote")).toHaveText("Vote (80)");

    await page.getByRole("radio", { name: "Newest" }).click();
    await expect.poll(() => new URL(page.url()).searchParams.get("sort")).toBe("newest");
    await expect.poll(names).toEqual([expect.stringContaining("Beta"), expect.stringContaining("Gamma"), expect.stringContaining("Alpha")]);
    await page.getByRole("radio", { name: "Most loved" }).click();
    await expect.poll(names).toEqual([expect.stringContaining("Gamma"), expect.stringContaining("Alpha"), expect.stringContaining("Beta")]);
    expect(new URL(page.url()).pathname).toBe("/experiments"); // no trailing slash for the server to redirect on reload
    await page.goBack();
    await expect.poll(() => new URL(page.url()).searchParams.get("sort")).toBe("newest");
    await page.goto("/experiments?sort=loved");
    await page.waitForSelector("html[data-hydrated='true']");
    await expect.poll(names).toEqual([expect.stringContaining("Gamma"), expect.stringContaining("Alpha"), expect.stringContaining("Beta")]);

    await page.getByRole("listitem").filter({ hasText: "Alpha" }).getByTestId("experiment-vote").click();
    await expect(page.getByRole("dialog")).toBeVisible();
    // the vote rides along in the sign-up's return address
    const back = encodeURIComponent("/experiments?sort=loved&vote=aaa_one");
    await expect(page.getByRole("dialog").locator(`a[href*="${back}"]`).first()).toBeVisible();
  });

  // @feature SHL-099 Reader experiments: the leaderboard and votes
  test("back from sign-up with ?vote=: cast when enrolled, else told to try it first; the address is cleaned", async ({ page }) => {
    await signIn(page);
    const enrolled = { aaa_one: true, bbb_two: false };
    await page.route("**/api/experiments*", (r) =>
      r.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          experiments: [row({ slug: "aaa_one", title: { en: "Alpha", he: "אלפא" }, enrolled: enrolled.aaa_one }), row({ slug: "bbb_two", title: { en: "Beta", he: "בטא" }, enrolled: enrolled.bbb_two })],
          disabled: false,
        }),
      }),
    );
    const sent: string[] = [];
    await page.route("**/api/experiments/*/vote", (r) => {
      sent.push(`${r.request().method()} ${new URL(r.request().url()).pathname}`);
      r.fulfill({ contentType: "application/json", body: JSON.stringify({ voted: true }) });
    });
    await open(page, "/experiments?sort=newest&vote=aaa_one");
    await expect.poll(() => sent).toEqual(["POST /api/experiments/aaa_one/vote"]);
    await expect.poll(() => { const u = new URL(page.url()); return u.pathname + u.search; }).toBe("/experiments?sort=newest");

    await open(page, "/experiments?vote=bbb_two");
    await expect(page.getByTestId("experiment-notice")).toContainText("Try it to vote");
    expect(sent).toHaveLength(1);
    await expect.poll(() => new URL(page.url()).search).toBe("");
  });

  /** A signed-in reader (id 7), as compare.spec.ts does: the session and profile answers. */
  const signIn = async (page: Page) => {
    await page.route(/\/_allauth\/browser\/v1\/auth\/session$/, (r) =>
      r.fulfill({ status: 200, contentType: "application/json", headers: { "set-cookie": "csrftoken=e2e-csrf; Path=/" }, body: JSON.stringify({ data: { user: { id: 7, display: "Reader" } }, meta: { is_authenticated: true } }) }),
    );
    await page.route(/\/api\/user_stats\/7/, (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ name: "Reader", isStaff: false }) }));
  };

  // @feature SHL-099 Reader experiments: the leaderboard and votes
  test("enrolled: Vote is a toggle, sent to the server, the count from the refetched catalogue", async ({ page }) => {
    await signIn(page);
    const state = { voted: false, votes: 11 };
    await page.route("**/api/experiments*", (r) =>
      r.fulfill({ contentType: "application/json", body: JSON.stringify({ experiments: [row({ enrolled: true, voted: state.voted, stats: { tried: 30, came_back: 12, votes: state.votes } })], disabled: false }) }),
    );
    const sent: string[] = [];
    await page.route("**/api/experiments/*/vote", (r) => {
      sent.push(r.request().method());
      state.voted = r.request().method() === "POST";
      state.votes += state.voted ? 1 : -1;
      r.fulfill({ contentType: "application/json", body: JSON.stringify({ voted: state.voted }) });
    });
    await open(page, "/experiments");
    const vote = page.getByTestId("experiment-vote");
    await expect(vote).toHaveText("Vote (11)");
    await expect(vote).toHaveAttribute("aria-pressed", "false");
    await vote.click();
    await expect(vote).toHaveText("Voted (12)");
    await expect(vote).toHaveAttribute("aria-pressed", "true");
    await vote.click();
    await expect(vote).toHaveText("Vote (11)");
    expect(sent).toEqual(["POST", "DELETE"]);
    expect((await events(page)).filter((e) => e.name === "experiment_vote_changed").map((e) => e.params?.voted)).toEqual([true, false]);
  });

  // @feature SHL-100 Reader experiments: saving (the data store)
  test("the sample that saves: a marked place survives a reload and another browser", async ({ page, browser }) => {
    const SAVES = "sample_saved_place";
    const store = new Map<string, unknown>();
    const serve = async (p: Page) => {
      await signIn(p);
      await p.context().addCookies([
        { name: "reader_exp", value: SAVES, domain: "localhost", path: "/" },
        { name: "csrftoken", value: "e2e-csrf", domain: "localhost", path: "/" },
      ]);
      await p.route("**/api/experiments*", (r) =>
        r.fulfill({ contentType: "application/json", body: JSON.stringify({ experiments: [row({ slug: SAVES, title: { en: "Mark my place", he: "סימון המקום שלי" }, stores_data: true, requires_signin: true, enrolled: true })], disabled: false }) }),
      );
      await p.route(/\/api\/experiments\/sample_saved_place\/data(\/[^?]*)?(\?.*)?$/, (r) => {
        const key = decodeURIComponent(new URL(r.request().url()).pathname.split("/data/")[1] ?? "");
        const m = r.request().method();
        if (!key) return r.fulfill({ contentType: "application/json", body: JSON.stringify({ keys: [...store.keys()].sort() }) });
        if (m === "PUT") store.set(key, JSON.parse(r.request().postData() || "{}").value);
        if (m === "DELETE") store.delete(key);
        if (m === "GET" && !store.has(key)) return r.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: "not_found" }) });
        r.fulfill({ contentType: "application/json", body: JSON.stringify(m === "GET" ? { value: store.get(key) } : { ok: true }) });
      });
      await p.setViewportSize({ width: 1400, height: 900 });
    };
    await serve(page);
    await open(page, "/Genesis.1.1?with=Experiment&lang=bi");
    const panel = page.getByTestId("saved-place");
    await expect(panel).toContainText("No place marked yet.", { timeout: 20_000 });
    await panel.getByRole("button", { name: "Mark my place here" }).click();
    await expect(page.getByTestId("saved-place-ref")).toHaveText(/Genesis 1/);
    expect(store.get("place")).toMatchObject({ ref: expect.stringMatching(/^Genesis 1/), path: expect.stringMatching(/^\/Genesis\.1/) });

    await page.reload();
    await page.waitForSelector("html[data-hydrated='true']");
    await expect(page.getByTestId("saved-place-ref")).toHaveText(/Genesis 1/, { timeout: 20_000 });

    // another browser, the same account: the value comes from the server
    const other = await browser.newContext({ baseURL: page.url().split("/Genesis")[0] });
    const p2 = await other.newPage();
    await serve(p2);
    await open(p2, "/Exodus.1.1?with=Experiment&lang=bi");
    await expect(p2.getByTestId("saved-place-ref")).toHaveText(/Genesis 1/, { timeout: 20_000 });
    await p2.getByTestId("saved-place").getByRole("button", { name: "Go there" }).click();
    await expect.poll(() => new URL(p2.url()).pathname).toMatch(/^\/Genesis\.1/);
    await other.close();
  });

  // @feature SHL-097 Reader experiments: the experiment bar
  test("an experiment ending within 14 days says so on the bar", async ({ page, context }) => {
    const ends = new Date(Date.now() + 5 * 86_400_000);
    await serveCatalogue(page, { row: row({ ends_at: ends.toISOString() }) });
    await context.addCookies([{ name: "reader_exp", value: SLUG, domain: "localhost", path: "/" }]);
    await open(page, "/Genesis.1");
    await expect(bar(page)).toContainText(`Ends ${new Intl.DateTimeFormat("en-US", { day: "numeric", month: "long", year: "numeric" }).format(ends)}`);
  });
});
