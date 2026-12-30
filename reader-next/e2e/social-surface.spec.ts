import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import type { SegmentRange, SegmentRangeLayer, SegmentRangeMark, SurfaceHost } from "../contract/surface-host.v1";
import { focused, open, wheel } from "./helpers";

/**
 * The social surface seam (contract/surface-host.v1.ts): the reader loads a surface at run time and hands it a SurfaceHost. Runs
 * against the e2e dev server with the `social` lab on (E2E_SOCIAL_URL, playwright.config.ts), whose surface is configured on
 * E2E_SURFACE_ORIGIN: nothing listens there, these tests serve the reference surface (e2e/fixtures/social-surface) with page.route,
 * with a manifest whose integrity hashes they compute. A test can serve a broken surface instead (a 404, a throwing entry, a wrong
 * hash) and check the reader still works.
 */
const SOCIAL_URL = process.env.E2E_SOCIAL_URL!;
const SURFACE = process.env.E2E_SURFACE_ORIGIN!;
const FIXTURES = new URL("./fixtures/social-surface/", import.meta.url);
const CTX = "social.room.reference1";

const file = (name: string) => readFileSync(new URL(name, FIXTURES), "utf8");
const sri = (body: string) => `sha384-${createHash("sha384").update(body).digest("base64")}`;
const CORS = { "access-control-allow-origin": "*" };

/**
 * bad-integrity: the entry's hash does not match. bad-chunk-integrity: only a chunk's does — the loader never waits for a chunk's
 * preload, so this proves the browser's module map enforces the hash when the entry imports the chunk (src/lib/surfaces/load.ts).
 */
type Variant = "ok" | "manifest-404" | "entry-throws" | "bad-integrity" | "bad-chunk-integrity" | "wrong-contract";

/** Serve the reference surface (or a broken variant of it) on the surface origin, for this page. */
async function serveSurface(page: Page, variant: Variant = "ok") {
  const entry = variant === "entry-throws" ? `throw new Error("the reference surface failed on purpose");\nexport default {};\n` : file("entry.js");
  const chunk = file("chunk.js");
  const css = file("social.css");
  const manifest = {
    version: "e2e-1",
    contract: variant === "wrong-contract" ? 2 : 1,
    entry: "entry.js",
    integrity: variant === "bad-integrity" ? sri(`${entry}// not what is served`) : sri(entry),
    files: [
      { path: "chunk.js", integrity: variant === "bad-chunk-integrity" ? sri(`${chunk}// not what is served`) : sri(chunk) },
      { path: "social.css", integrity: sri(css) },
    ],
    css: ["social.css"],
  };
  const requests: string[] = [];
  await page.route(`${SURFACE}/social-surface/**`, (route) => {
    const path = new URL(route.request().url()).pathname.replace("/social-surface/", "");
    requests.push(path);
    if (path === "manifest.json")
      return variant === "manifest-404" ? route.fulfill({ status: 404, headers: CORS, body: "not here" }) : route.fulfill({ headers: CORS, contentType: "application/json", body: JSON.stringify(manifest) });
    const body = { "entry.js": entry, "chunk.js": chunk, "social.css": css }[path];
    if (body === undefined) return route.fulfill({ status: 404, headers: CORS, body: "" });
    return route.fulfill({ headers: CORS, contentType: path.endsWith(".css") ? "text/css" : "text/javascript", body });
  });
  return requests;
}

const surfaceUrl = (path: string) => `${SOCIAL_URL}${path}`;
const ctxOfPage = (page: Page) => new URL(page.url()).searchParams.get("ctx");

test.describe("the social surface (lab on)", () => {
  test.beforeEach(({ browserName }, info) => {
    test.skip(info.project.name !== "desktop" || browserName !== "chromium", "one browser is enough for the seam");
  });

  // @feature SHL-076 @feature SHL-077 @feature SHL-078
  test("the reference surface mounts at /social into a placeholder the server already sized", async ({ page, request }) => {
    const html = await (await request.get(surfaceUrl("/social"))).text();
    expect(html).toContain('data-surface-mount="page"');
    expect(html).not.toContain("Reference surface"); // the server renders the empty placeholder; the surface mounts in the browser
    const requests = await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    const mount = page.locator('[data-surface-mount="page"]');
    await expect(page.getByTestId("reference-surface")).toBeVisible();
    await expect(mount).toHaveAttribute("data-surface-state", "mounted");
    await expect(page.getByTestId("surface-where")).toHaveText("at /social");
    await expect(page.getByTestId("reference-surface")).toHaveAttribute("data-lang", "english");
    // the entry, its chunk and its stylesheet, each linked with its hash
    expect(requests).toEqual(expect.arrayContaining(["manifest.json", "entry.js", "chunk.js", "social.css"]));
    const integrity = await page.locator("link[data-surface=social]").evaluateAll((ls) => ls.map((l) => [l.getAttribute("rel"), (l as HTMLLinkElement).integrity.slice(0, 7)]));
    expect(integrity).toEqual(expect.arrayContaining([["modulepreload", "sha384-"], ["stylesheet", "sha384-"]]));
    // the persistent mount is beside <main>, empty without a context
    await expect(page.locator('main ~ [data-surface-mount="persistent"]')).toHaveCount(1);
    await expect(page.getByTestId("surface-persistent")).toHaveCount(0);
  });

  // @feature SHL-076
  test("a path under /social is the surface's too", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social/r/abcdefgh"));
    await expect(page.getByTestId("surface-where")).toHaveText("at /social/r/abcdefgh");
  });

  // @feature SHL-078 @feature RTE-066
  test("host.navigate opens a ref in a context, Back returns to the surface's page", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    await page.getByTestId("surface-open-room").click();
    await expect(page).toHaveURL(new RegExp(`/Genesis\\.1\\?.*ctx=${CTX.replace(/\./g, "\\.")}`));
    await expect(page.locator('[role="group"][data-ref="Genesis 1:1"]')).toBeVisible();
    // the persistent mount follows the context from the address alone
    await expect(page.getByTestId("surface-ctx")).toHaveText(`in ${CTX}`);
    await page.goBack();
    await expect(page).toHaveURL(/\/social$/);
    await expect(page.getByTestId("reference-surface")).toBeVisible();
    await expect(page.getByTestId("surface-persistent")).toHaveCount(0);
  });

  // @feature SHL-078 @feature RTE-066
  test("a snapshot applied from the surface moves the reader and keeps its context", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1?lang=bi&ctx=${CTX}`));
    await expect(page.getByTestId("surface-ctx")).toHaveText(`in ${CTX}`);
    await page.getByTestId("surface-persistent-apply").click();
    await expect(page).toHaveURL(/\/Genesis\.2\?/);
    await expect(page.locator('[role="group"][data-ref="Genesis 2:1"]')).toBeVisible();
    expect(ctxOfPage(page)).toBe(CTX);
    // and the snapshot the reader gives out never carries it
    const url = await page.evaluate(() => window.sefariaReaderState!.getSnapshot().url);
    expect(url).not.toContain("ctx");
  });

  // @feature SHL-078
  test("a snapshot applied from the page mount navigates the reader", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    await page.getByTestId("surface-apply").click();
    await expect(page).toHaveURL(/\/Genesis\.2\?/);
    await expect(page.locator('[role="group"][data-ref="Genesis 2:1"]')).toBeVisible();
  });

  // @feature RTE-066
  test("ctx survives scrolling, a panel change and a refresh", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1?lang=en&ctx=${CTX}`));
    await expect(page).toHaveURL(/aliyot=0&ctx=/); // the address completed, the context kept
    // scrolling: the address follows the verse being read (a replace), with the context
    await wheel(page, 300, 3);
    await expect.poll(() => new URL(page.url()).pathname).toMatch(/^\/Genesis\.1\.\d+$/);
    expect(ctxOfPage(page)).toBe(CTX);
    // a panel change: choosing a verse opens the sidebar
    const box = await page.locator(`[role="group"][data-ref="${await focused(page)}"]`).boundingBox();
    await page.mouse.click(box!.x + 80, box!.y + 10);
    await expect(page).toHaveURL(/with=all/);
    expect(ctxOfPage(page)).toBe(CTX);
    // a refresh: the address alone is the entry point
    await page.reload();
    await page.waitForSelector("html[data-hydrated='true']");
    expect(ctxOfPage(page)).toBe(CTX);
    await expect(page.getByTestId("surface-ctx")).toHaveText(`in ${CTX}`);
    // leaving the context is the surface's move
    await page.getByTestId("surface-leave").click();
    await expect(page).toHaveURL(/\/social$/);
  });

  // @feature RTE-066 @feature PLT-008
  test("the canonical link and og:url leave ctx out", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis?ctx=${CTX}`));
    const canonical = await page.locator('link[rel="canonical"]').getAttribute("href");
    expect(canonical).toMatch(/\/Genesis$/);
    expect(await page.locator('meta[property="og:url"]').getAttribute("content")).not.toContain("ctx");
  });

  // @feature RTE-066
  test("the share link leaves ctx out", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1.1?lang=en&with=all&ctx=${CTX}`));
    await page.getByRole("complementary").getByRole("link", { name: "Share", exact: true }).click();
    const box = page.getByRole("complementary").getByRole("textbox", { name: "Shareable link" });
    await expect(box).toHaveValue(/\/Genesis\.1\.1\?.*with=Share/, { timeout: 20_000 });
    expect(await box.inputValue()).not.toContain("ctx");
    expect(ctxOfPage(page)).toBe(CTX); // the address keeps it
  });

  // @feature SHL-079
  test("openBeside: the page narrows into a column, still mounted, and the text comes in beside it; the close control and Back return", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    await page.getByTestId("surface-kept").fill("kept while the text is open");
    await page.getByTestId("surface-open-beside").click();
    await expect(page).toHaveURL(/\/Genesis\.1\.3\?.*ctx=social\.beside/);
    await expect(page.locator('[role="group"][data-ref="Genesis 1:3"]')).toBeVisible();
    const pane = page.locator('[data-social-beside="pane"]');
    await expect(pane).toBeVisible();
    // the same element, moved: what was typed is still there, and the page still says it is at /social
    await expect(pane.getByTestId("surface-kept")).toHaveValue("kept while the text is open");
    await expect(pane.getByTestId("surface-where")).toHaveText("at /social");
    // the column is at the inline start, the text beside it
    const [p, m] = await Promise.all([pane.boundingBox(), page.locator("main").boundingBox()]);
    expect(p!.x).toBeLessThan(m!.x);
    expect(p!.width).toBeGreaterThanOrEqual(360);
    // the persistent mount sees the reader's address (and the context)
    await expect(page.getByTestId("surface-ctx")).toHaveText("in social.beside");
    // close: back to the page's own entry
    await page.getByRole("button", { name: "Close the text and go back to the feed" }).click();
    await expect(page).toHaveURL(/\/social$/);
    await expect(pane).toHaveCount(0);
    await expect(page.getByTestId("surface-kept")).toHaveValue("kept while the text is open");
    // Back from a text opened beside the page returns the same way; Forward opens it again
    await page.getByTestId("surface-open-beside").click();
    await expect(page).toHaveURL(/ctx=social\.beside/);
    await page.goBack();
    await expect(page).toHaveURL(/\/social$/);
    await expect(page.getByTestId("surface-kept")).toHaveValue("kept while the text is open");
    await page.goForward();
    await expect(pane).toBeVisible();
  });

  // @feature SHL-079
  test("openBeside: a refresh keeps the text beside the feed; Escape closes it to the feed", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/Genesis.1.3?lang=bi&ctx=social.beside"));
    const pane = page.locator('[data-social-beside="pane"]');
    await expect(pane.getByTestId("surface-where")).toHaveText("at /social");
    await expect(page.locator('[role="group"][data-ref="Genesis 1:3"]')).toBeVisible();
    await page.locator("main").click({ position: { x: 5, y: 5 } }).catch(() => undefined);
    await page.keyboard.press("Escape");
    await expect(page).toHaveURL(/\/social$/);
    await expect(page.getByTestId("surface-where")).toHaveText("at /social");
  });

  // @feature SHL-079
  test("openBeside refuses anything that is not a reader address", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    await expect(page.getByTestId("reference-surface")).toBeVisible();
    await page.evaluate(() => (window as unknown as { __socialHost: { openBeside: (to: string) => void } }).__socialHost.openBeside("/texts"));
    await page.waitForTimeout(300);
    await expect(page).toHaveURL(/\/social$/);
  });

  for (const variant of ["manifest-404", "entry-throws", "bad-integrity", "bad-chunk-integrity", "wrong-contract"] as const) {
    // @feature SHL-077
    test(`the reader works when the surface fails (${variant})`, async ({ page }) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await serveSurface(page, variant);
      await open(page, surfaceUrl(`/Genesis.1?lang=en&ctx=${CTX}`));
      await expect(page.locator('[role="group"][data-ref="Genesis 1:1"]')).toBeVisible();
      await expect(page.locator('[data-surface-mount="persistent"]')).toHaveAttribute("data-surface-state", "failed");
      await expect(page.getByTestId("surface-persistent")).toHaveCount(0);
      // the reader still navigates
      await page.locator('[role="group"][data-ref="Genesis 1:1"]').click();
      await expect(page).toHaveURL(/with=all/);
      // the surface's page shows its empty placeholder; the site around it works
      await open(page, surfaceUrl("/social"));
      await expect(page.locator('[data-surface-mount="page"]')).toHaveAttribute("data-surface-state", "failed");
      await expect(page.getByRole("banner")).toBeVisible();
      expect(errors.filter((e) => !/failed on purpose/.test(e))).toEqual([]);
    });
  }

  // @feature SHL-077
  test("when the surface does not load, /social says so and Try again mounts it once it is reachable", async ({ page }) => {
    await serveSurface(page, "manifest-404");
    await open(page, surfaceUrl("/social"));
    const failed = page.getByTestId("surface-load-failed");
    await expect(failed.getByRole("alert")).toContainText("Couldn't load Sefaria Social");
    await expect(page.locator('[data-surface-mount="page"]')).toBeHidden();
    // the surface comes back; the reader loads it again without a page reload
    await page.unrouteAll();
    const requests = await serveSurface(page, "ok");
    await failed.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator('[data-surface-mount="page"]')).toHaveAttribute("data-surface-state", "mounted");
    await expect(page.getByTestId("surface-load-failed")).toHaveCount(0);
    expect(requests).toContain("manifest.json");
  });
});

// @feature SHL-079
test.describe("a text beside the social page on a phone", () => {
  test.beforeEach(({ browserName }, info) => {
    test.skip(info.project.name !== "mobile" || browserName !== "chromium", "the phone layout");
  });
  test("the text covers the page and Back to feed returns to it @mobile", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl("/social"));
    await page.getByTestId("surface-kept").fill("kept on a phone");
    await page.getByTestId("surface-open-beside").click();
    await expect(page.locator('[role="group"][data-ref="Genesis 1:3"]')).toBeVisible();
    await expect(page.locator('[data-social-beside="pane"]')).toBeHidden();
    const back = page.getByRole("button", { name: "Close the text and go back to the feed" });
    await expect(back).toBeVisible();
    await expect(back).toHaveText("Back to feed");
    await back.click();
    await expect(page).toHaveURL(/\/social$/);
    await expect(page.getByTestId("surface-kept")).toHaveValue("kept on a phone");
  });
});

test.describe("a live room beside the social page (Sefaria Social spec 066)", () => {
  const ROOM_PAGE = "/social/r/reference1";

  // @feature SHL-079
  test("the room's text stays beside Social: its pages open in the column, reader links and Back stay in the room, Escape does nothing, Leave leaves", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1?lang=bi&ctx=${CTX}`));
    const pane = page.locator('[data-social-beside="pane"]');
    await expect(pane).toBeVisible();
    await expect(pane.getByTestId("surface-where")).toHaveText(`at ${ROOM_PAGE}`);
    await expect(page.locator('[role="group"][data-ref="Genesis 1:1"]')).toBeVisible();
    // Escape is not a way out of a room
    await page.locator("main").click({ position: { x: 5, y: 5 } }).catch(() => undefined);
    await page.keyboard.press("Escape");
    expect(ctxOfPage(page)).toBe(CTX);
    await expect(pane).toBeVisible();
    // another of Social's pages opens in the column: the reader stays on the room's text, in the room
    await pane.getByTestId("surface-open-profile").click();
    await expect(pane.getByTestId("surface-where")).toHaveText("at /social/u/reference");
    await expect(page).toHaveURL(/\/Genesis\.1\?/);
    expect(ctxOfPage(page)).toBe(CTX);
    // a reader link keeps the room
    await page.locator("header").getByRole("link", { name: "Texts", exact: true }).first().click();
    await expect(page).toHaveURL(/\/texts\?/);
    expect(ctxOfPage(page)).toBe(CTX);
    await expect(pane.getByTestId("surface-where")).toHaveText("at /social/u/reference");
    // Back steps through the reader's move and Social's page, still in the room
    await page.goBack();
    await expect(page).toHaveURL(/\/Genesis\.1\?/);
    await page.goBack();
    await expect(pane.getByTestId("surface-where")).toHaveText(`at ${ROOM_PAGE}`);
    expect(ctxOfPage(page)).toBe(CTX);
    // leaving is the surface's: the context comes off, then its page
    await page.getByTestId("surface-leave").click();
    await expect(page).toHaveURL(/\/social$/);
    await expect(pane).toHaveCount(0);
  });

  // @feature SHL-079 @feature SRC-011
  test("the header's search, its logo and a sidebar's link stay in the room, on the page that never reloads", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1?lang=bi&ctx=${CTX}`));
    const pane = page.locator('[data-social-beside="pane"]');
    await expect(pane).toBeVisible();
    await page.evaluate(() => ((window as unknown as { sameLoad?: boolean }).sameLoad = true));
    const inRoom = async () => {
      expect(ctxOfPage(page)).toBe(CTX);
      await expect(pane).toBeVisible();
      expect(await page.evaluate(() => (window as unknown as { sameLoad?: boolean }).sameLoad)).toBe(true);
    };
    const box = page.locator("header").getByRole("combobox").first();
    await box.fill("Exodus 2");
    await box.press("Enter");
    await expect(page).toHaveURL(/\/Exodus\.2\b/);
    await inRoom();
    await page.locator('header a[href="/"]').first().click();
    await expect(page).toHaveURL(/\/texts\?/);
    await inRoom();
    await page.locator('main a[href="/calendars"]').first().click();
    await expect(page).toHaveURL(/\/calendars\?/);
    await inRoom();
  });
});

test.describe("a live room beside the social page on a phone (Sefaria Social spec 066)", () => {
  const ROOM_PAGE = "/social/r/reference1";
  test.beforeEach(({ browserName }, info) => {
    test.skip(info.project.name !== "mobile" || browserName !== "chromium", "the phone layout");
  });

  // @feature SHL-079
  test("on a phone, Return to room shows Social over the room's text and Back to the text returns, in the room @mobile", async ({ page }) => {
    await serveSurface(page);
    await open(page, surfaceUrl(`/Genesis.1?lang=bi&ctx=${CTX}`));
    const pane = page.locator('[data-social-beside="pane"]');
    await expect(pane).toBeHidden();
    await page.getByRole("button", { name: "Return to room" }).click();
    await expect(pane).toBeVisible();
    await expect(pane.getByTestId("surface-where")).toHaveText(`at ${ROOM_PAGE}`);
    await expect(page.locator("main")).toBeHidden();
    await page.getByRole("button", { name: "Back to the text" }).click();
    await expect(page.locator('[role="group"][data-ref="Genesis 1:1"]')).toBeVisible();
    expect(ctxOfPage(page)).toBe(CTX);
  });
});

// @feature SHL-076
test("with the lab off by default, a /social link still opens and turns the lab on for that browser", async ({ page, context, request }) => {
  const res = await request.get("/social");
  expect(res.status()).toBe(200);
  expect(await res.text()).toContain('data-surface-mount="page"');
  expect(await (await request.get("/social/r/abcdefgh")).text()).toContain('data-surface-mount="page"');
  await open(page, "/social");
  await expect(page.locator('[data-surface-mount="page"]')).toHaveCount(1);
  // the Social cookie keeps the lab on for this browser on every later page (src/features/shell/social-optin.ts)
  await expect.poll(async () => (await context.cookies()).find((c) => c.name === "reader_social")?.value).toBe("1");
  await open(page, "/Genesis.1");
  await expect(page.locator('[data-surface-mount="persistent"]')).toHaveCount(1);
});

// @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
test.describe("the selection, and marks on words (SurfaceHost 1.4)", () => {
  test.beforeEach(({ browserName }, info) => {
    test.skip(info.project.name !== "desktop" || browserName !== "chromium", "one browser is enough for the seam");
  });

  type Host = Required<Pick<SurfaceHost["reader"], "selection" | "segments">>;
  type W = Window & { __socialHost: { reader: Host }; __layer?: SegmentRangeLayer; __heard?: number };
  const text = (page: Page, ref: string, side: "primary" | "translation") => page.locator(`[data-reader-frame] [role="group"][data-ref="${ref}"] [data-side="${side}"] > [lang]`);

  async function openText(page: Page, path: string, ref: string) {
    await serveSurface(page);
    await open(page, surfaceUrl(path));
    await expect(page.locator(`[role="group"][data-ref="${ref}"]`).first()).toBeVisible();
    await page.waitForFunction(() => !!(window as unknown as W).__socialHost?.reader.selection);
  }
  /** Drag the mouse across words `from` to `to` (counted from 0) of a text. */
  async function dragWords(page: Page, ref: string, side: "primary" | "translation", from: number, to: number) {
    const [a, b] = await text(page, ref, side).evaluate(
      (root, [from, to]) => {
        const words: { node: Node; s: number; e: number }[] = [];
        const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let n = w.nextNode(); n; n = w.nextNode()) if (!n.parentElement!.closest("[data-note], [role=note]")) for (const m of n.nodeValue!.matchAll(/[\p{L}\p{M}]+/gu)) words.push({ node: n, s: m.index, e: m.index + m[0].length });
        const rtl = getComputedStyle(root).direction === "rtl";
        const edge = (i: number, end: boolean) => {
          const r = document.createRange();
          r.setStart(words[i]!.node, words[i]!.s);
          r.setEnd(words[i]!.node, words[i]!.e);
          const b = r.getBoundingClientRect();
          return { x: end !== rtl ? b.right : b.left, y: b.top + b.height / 2 };
        };
        return [edge(from!, false), edge(to!, true)];
      },
      [from, to],
    );
    await page.mouse.move(a!.x, a!.y);
    await page.mouse.down();
    await page.mouse.move((a!.x + b!.x) / 2, b!.y, { steps: 4 });
    await page.mouse.move(b!.x, b!.y, { steps: 4 });
    await page.mouse.up();
  }
  const selected = (page: Page) => page.evaluate(() => (window as unknown as W).__socialHost.reader.selection.get());
  const nativeSelection = (page: Page) => page.evaluate(() => getSelection()!.toString());
  const setMarks = (page: Page, marks: SegmentRangeMark[]) =>
    page.evaluate(async (marks) => {
      const w = window as unknown as W;
      w.__layer ??= w.__socialHost.reader.segments.ranges!("social.highlights");
      w.__layer.set(marks);
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      return w.__layer.status();
    }, marks);
  /** The words painted now, by tone. */
  const painted = (page: Page) =>
    page.evaluate(() => Object.fromEntries([...CSS.highlights].filter(([n]) => n.startsWith("surface-mark-")).map(([n, h]) => [n.slice(13), [...h].map(String)])));
  const mark = (r: SegmentRange, tone = "#d04040"): SegmentRangeMark => ({ ...r, tone });
  const copied = (page: Page) =>
    page.evaluate(() => {
      let got = null as { html: string; text: string } | null;
      const on = (e: ClipboardEvent) => void (got = { html: e.clipboardData!.getData("text/html"), text: e.clipboardData!.getData("text/plain") });
      window.addEventListener("copy", on);
      document.execCommand("copy");
      window.removeEventListener("copy", on);
      return got;
    });

  test("a dragged selection is reported as positions; marking it changes neither the selection, the copy, the layout nor the text's rendering", async ({ page }) => {
    await openText(page, `/Genesis.1?lang=bi&ctx=${CTX}`, "Genesis 1:3");
    await page.evaluate(() => {
      const w = window as unknown as W;
      w.__heard = 0;
      w.__socialHost.reader.selection.subscribe(() => void w.__heard!++);
    });
    await dragWords(page, "Genesis 1:3", "primary", 1, 2);
    const parts = (await selected(page))!;
    expect(parts).toHaveLength(1);
    expect(parts[0]).toMatchObject({ ref: "Genesis 1:3", lang: "he" });
    expect(Object.keys(parts[0]!).sort()).toEqual(["end", "lang", "ref", "start", "versionKey"]);
    await expect.poll(() => page.evaluate(() => (window as unknown as W).__heard)).toBeGreaterThan(0);
    const words = await nativeSelection(page);
    const before = await copied(page);
    const seg = page.locator('[data-reader-frame] [role="group"][data-ref="Genesis 1:3"]');
    const [html, box, renders] = [await seg.innerHTML(), await seg.boundingBox(), await page.evaluate(() => JSON.stringify((window as unknown as { __segmentRenders: object }).__segmentRenders))];

    expect(await setMarks(page, [mark(parts[0]!)])).toEqual(["words"]);
    expect((await painted(page))["d04040"]!.join("")).toBe(words);
    expect(await nativeSelection(page)).toBe(words);
    expect(await selected(page)).toEqual(parts);
    expect(await copied(page)).toEqual(before);
    expect(await seg.innerHTML()).toBe(html);
    expect(await seg.boundingBox()).toEqual(box);
    expect(await page.evaluate(() => JSON.stringify((window as unknown as { __segmentRenders: object }).__segmentRenders))).toBe(renders);

    // clearing the selection says so; clearing the marks takes them away
    await page.evaluate(() => getSelection()!.removeAllRanges());
    expect(await selected(page)).toBeNull();
    expect(await setMarks(page, [])).toEqual([]);
    expect(await painted(page)).toEqual({});
  });

  test("the same place with the vowels hidden; the whole verse, lightly, in another language; the surface can tell", async ({ page }, info) => {
    await openText(page, `/Genesis.1?lang=bi&ctx=${CTX}`, "Genesis 1:3");
    await dragWords(page, "Genesis 1:3", "primary", 1, 2);
    const [he] = (await selected(page))!;
    await dragWords(page, "Genesis 1:3", "translation", 0, 2);
    const [en] = (await selected(page))!;
    expect(en).toMatchObject({ ref: "Genesis 1:3", lang: "en" });
    expect(en!.versionKey).not.toBe(he!.versionKey);
    const phrase = (await nativeSelection(page)).trim();
    await page.evaluate(() => getSelection()!.removeAllRanges());
    expect(await setMarks(page, [mark(he!), mark(en!, "#2040d0"), mark({ ...he!, ref: "Genesis 50:1" })])).toEqual(["words", "words", "absent"]);
    expect((await painted(page))["2040d0"]!.join("")).toBe(phrase);

    // vowels hidden, in running text: the same positions are the same words
    const seg = page.locator('[data-reader-frame] [role="group"][data-ref="Genesis 1:3"]');
    const words = await text(page, "Genesis 1:3", "primary").evaluate((el) => el.textContent!.match(/[\p{L}\p{M}]+/gu)!.slice(1, 3).join(" ").replace(/\p{M}/gu, ""));
    await page.context().addCookies([{ name: "vowels", value: "none", url: SOCIAL_URL }, { name: "layoutTanakh", value: "continuous", url: SOCIAL_URL }]);
    await openText(page, `/Genesis.1?lang=he&ctx=${CTX}`, "Genesis 1:3");
    await expect(text(page, "Genesis 1:3", "primary")).not.toContainText(/[\u05b0-\u05bc]/);
    expect(await setMarks(page, [mark(he!), mark({ ...he!, ref: "Genesis 1:4", versionKey: "another-version" }, "#2a7f62")])).toEqual(["words", "segment"]);
    expect((await painted(page))["d04040"]!.join("").replace(/\s+/g, " ")).toBe(words);
    await page.locator("[data-reader-frame]").first().screenshot({ path: info.outputPath("continuous.png") });
    await dragWords(page, "Genesis 1:3", "primary", 1, 2);
    expect(await selected(page)).toEqual([he]);

    await openText(page, `/Genesis.1?lang=en&ctx=${CTX}`, "Genesis 1:3");
    expect(await setMarks(page, [mark(he!)])).toEqual(["segment"]);
    expect(await painted(page)).toEqual({});
    expect(await seg.evaluate((el) => getComputedStyle(el).backgroundImage)).toContain("gradient");
    // a selection across the marked verse copies the words and nothing of the mark
    await page.evaluate(() => {
      const segs = ["Genesis 1:2", "Genesis 1:4"].map((r) => document.querySelector(`[data-reader-frame] [role="group"][data-ref="${r}"]`)!);
      getSelection()!.setBaseAndExtent(segs[0]!, 0, segs[1]!, segs[1]!.childNodes.length);
    });
    const withMark = await copied(page);
    expect(await setMarks(page, [])).toEqual([]);
    expect(await seg.evaluate((el) => getComputedStyle(el).backgroundImage)).toBe("none");
    expect(await copied(page)).toEqual(withMark);
    expect(withMark!.html).not.toMatch(/style|surface-mark/);
  });

  test("a selection outside the text is nothing: the header, the sidebar, an open footnote, a search box", async ({ page }) => {
    await openText(page, `/Genesis.1.1?lang=bi&with=all&ctx=${CTX}`, "Genesis 1:1");
    const selectAll = (selector: string) =>
      page.evaluate((s) => {
        getSelection()!.selectAllChildren(document.querySelector(s)!);
        return getSelection()!.toString().trim().length;
      }, selector);
    await expect(page.getByRole("complementary").first()).toBeVisible();
    for (const where of ["header", '[role="complementary"], aside']) {
      expect(await selectAll(where), where).toBeGreaterThan(0);
      expect(await selected(page), where).toBeNull();
    }
    const marker = page.locator('[data-reader-frame] [role="group"][data-ref="Genesis 1:1"] [data-note]').first();
    await marker.click();
    await expect(page.locator("[data-reader-frame] i.footnote").first()).toBeVisible();
    expect(await selectAll("[data-reader-frame] i.footnote")).toBeGreaterThan(0);
    expect(await selected(page)).toBeNull();
    // select all: its ends are in the site's header and footer
    await page.keyboard.press("ControlOrMeta+a");
    expect(await selected(page)).toBeNull();
    const search = page.getByRole("banner").locator("input").first();
    await search.fill("light");
    await search.selectText();
    expect(await selected(page)).toBeNull();
    // a triple click on a verse is that verse, though the browser ends it at the next one
    await text(page, "Genesis 1:3", "translation").click({ clickCount: 3, position: { x: 30, y: 8 } });
    expect((await selected(page))!.map((p) => [p.ref, p.lang, p.start])).toEqual([["Genesis 1:3", "en", 0]]);
  });

  for (const theme of ["light", "sepia", "dark"] as const)
    test(`marks are painted, and their text keeps its contrast, in ${theme}`, async ({ page }, info) => {
      await openText(page, `/Genesis.1?lang=bi&ctx=${CTX}`, "Genesis 1:4");
      await page.evaluate((t) => void (document.documentElement.dataset.theme = t), theme);
      const parts: SegmentRange[] = [];
      for (const side of ["primary", "translation"] as const) {
        await dragWords(page, "Genesis 1:3", side, 1, 2);
        parts.push(...(await selected(page))!);
      }
      await page.evaluate(() => getSelection()!.removeAllRanges());
      await page.mouse.move(2, 2);
      const seg = page.locator('[data-reader-frame] [role="group"][data-ref="Genesis 1:3"]');
      const plain = await seg.screenshot();
      const other = { ...parts[0]!, ref: "Genesis 1:4", versionKey: "another-version" };
      // the hardest tones for a theme are the ones nearest its text
      const near = theme === "dark" ? "#ffffff" : "#000000";
      await setMarks(page, [mark(parts[0]!), mark(parts[0]!, "#2040d0"), mark(parts[1]!, near), mark(other, "#2a7f62")]);
      const shot = await seg.screenshot();
      expect(shot.equals(plain)).toBe(false);
      await page.locator("[data-reader-frame]").first().screenshot({ path: info.outputPath(`marks-${theme}.png`) });
      // as painted: the lowest contrast between the marked ground and the text's colour
      const ratio = await page.evaluate(
        async ({ src, theme }) => {
          const img = new Image();
          img.src = src;
          await img.decode();
          const c = Object.assign(document.createElement("canvas"), { width: img.width, height: img.height });
          const g = c.getContext("2d")!;
          g.drawImage(img, 0, 0);
          const px = g.getImageData(0, 0, c.width, c.height).data;
          const count = new Map<string, number>();
          for (let i = 0; i < px.length; i += 4) {
            const k = `${px[i]},${px[i + 1]},${px[i + 2]}`;
            count.set(k, (count.get(k) ?? 0) + 1);
          }
          const lum = (k: string) => k.split(",").map((v) => (Number(v) / 255 <= 0.04045 ? Number(v) / 255 / 12.92 : ((Number(v) / 255 + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i]!, 0);
          // the grounds are the large flat areas: the page, the two overlapping tones, the near-text tone
          const grounds = [...count].filter(([, n]) => n > 300).map(([k]) => k).filter((k) => (theme === "dark" ? lum(k) < 0.25 : lum(k) > 0.25));
          const ink = theme === "dark" ? 1 : 0;
          return { grounds: grounds.length, worst: Math.min(...grounds.map((k) => (Math.max(lum(k), ink) + 0.05) / (Math.min(lum(k), ink) + 0.05))) };
        },
        { src: `data:image/png;base64,${shot.toString("base64")}`, theme },
      );
      expect(ratio.grounds).toBeGreaterThanOrEqual(3);
      expect(ratio.worst).toBeGreaterThanOrEqual(4.5);
    });
});
