import { expect, test, type Page } from "@playwright/test";
import { SHIM_SOURCE } from "../src/lib/assets/shim";
import { open } from "./helpers";

/**
 * The YouTube player above an asset (features/assets/AssetVideo.tsx), behind the `asset_video` lab. localhost is one of the hosts where
 * the lab is on by default, so these tests open the servers as song.localhost, which is not. YouTube is stubbed: no test reaches it.
 */
const PORT = Number(process.env.E2E_PORT) || 3100;
const SITE = `http://song.localhost:${PORT}`;
/** The suite's fourth server, whose PUBLIC_LABS has the lab on (playwright.config.ts). */
const SITE_ON = `http://song.localhost:${new URL(process.env.E2E_SOCIAL_URL ?? `http://localhost:${PORT + 7}`).port}`;
const VIDEO = "_Rzp6vC-cgI";
const PATH = "/Genesis.1.1?lang=bi&a2=local:song&link=2-1";

/** A song asset: three sources, moved by the video's clock or by its own Next button. */
const SONG = `<!doctype html><html><head>
  <script type="application/json" id="sefaria-asset">{"v":1,"title":"A song","refs":[{"ref":"Genesis 1:1"},{"ref":"Genesis 1:3"},{"ref":"Genesis 1:5"}]}</script>
  <script>${SHIM_SOURCE}</script></head><body><p class="stop"></p><button>Next</button><script>
  var stops = ["Genesis 1:1", "Genesis 1:3", "Genesis 1:5"], at = 0;
  function go(i) { if (i === at || !stops[i]) return; at = i; SefariaLink.setPlace(stops[i]); draw(); }
  function draw() { document.querySelector(".stop").textContent = stops[at]; }
  document.querySelector("button").onclick = function () { go(at + 1); };
  draw();
  addEventListener("message", function (e) {
    if (!e.data || e.data.type !== "sefaria:media-connect") return;
    e.ports[0].onmessage = function (m) { if (m.data.type === "clock" && m.data.state === "playing") go(Math.min(2, Math.floor(m.data.time / 10))); };
  });
  parent.postMessage({ type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: "${VIDEO}", duration: 234 }, "*");
  </script></body></html>`;

/** YouTube's API as the reader uses it; the test sets the time (window.__video.time) and raises errors (window.__video.error). */
const API = `window.__video = { time: 0 };
  window.YT = { Player: function (el, o) {
    window.__video.error = function (code) { o.events.onError({ data: code }); };
    this.getCurrentTime = function () { return window.__video.time; };
    this.getDuration = function () { return 234; };
    this.getPlayerState = function () { return 1; };
    this.getVideoUrl = function () { return "https://www.youtube.com/watch?v=${VIDEO}"; };
    this.seekTo = this.destroy = function () {};
    setTimeout(o.events.onReady, 0);
  } };
  window.onYouTubeIframeAPIReady();`;

/** Opens the song with the lab on or off, and returns the addresses asked of YouTube and Google's video hosts. */
async function openSong(page: Page, on: boolean, path = PATH): Promise<string[]> {
  const asked: string[] = [];
  await page.context().route(/^https?:\/\/([^/]+\.)?(youtube(-nocookie)?\.com|ytimg\.com|googlevideo\.com|doubleclick\.net)\//, (r) => {
    asked.push(r.request().url());
    return r.request().url().endsWith("/iframe_api") ? r.fulfill({ contentType: "text/javascript", body: API }) : r.fulfill({ contentType: "text/html", body: "<p>player</p>" });
  });
  await page.addInitScript((html) => {
    if (window.parent === window) sessionStorage.setItem("sefaria.asset.local:song", html);
  }, SONG);
  await open(page, (on ? SITE_ON : SITE) + path);
  await expect(song(page).locator(".stop")).toHaveText("Genesis 1:1");
  return asked;
}
const panel = (page: Page) => page.locator('section[data-panel-kind="asset"]');
const song = (page: Page) => page.frameLocator('section[data-panel-kind="asset"] iframe[sandbox]');
/** Next, once the shim listens to the viewer again: it ignores the page's own moves for half a second after the reader placed it. */
async function stepByHand(page: Page) {
  await page.waitForTimeout(700);
  await song(page).getByRole("button", { name: "Next" }).click();
}
const at = (page: Page) => decodeURIComponent(new URL(page.url()).pathname);

// @feature SHL-093 Asset panel
test.describe("the video above a song asset, on a site outside the test hosts", () => {
  test("switched off: a line and a link, nothing from YouTube, and the sources are stepped by hand", async ({ page }) => {
    const asked = await openSong(page, false);
    await expect(panel(page).getByText("The video cannot play here.")).toBeVisible();
    await expect(panel(page).getByRole("link", { name: "Watch on YouTube" })).toHaveAttribute("href", `https://www.youtube.com/watch?v=${VIDEO}`);
    await expect(panel(page).getByRole("button", { name: "Load YouTube video" })).toHaveCount(0);
    await stepByHand(page);
    await expect.poll(() => at(page)).toBe("/Genesis.1.3");
    expect(asked).toEqual([]);
  });

  test("switched on: nothing from YouTube before the button, then the text follows the video", async ({ page }) => {
    const asked = await openSong(page, true);
    const load = panel(page).getByRole("button", { name: "Load YouTube video" });
    await expect(load).toBeVisible();
    await page.waitForTimeout(500);
    expect(asked).toEqual([]);
    await load.click();
    await expect(panel(page).getByText("Sources follow the song")).toBeVisible();
    expect(asked[0]).toBe("https://www.youtube.com/iframe_api");
    expect(asked[1]).toMatch(`https://www.youtube.com/embed/${VIDEO}?`);
    await page.evaluate(() => ((window as unknown as { __video: { time: number } }).__video.time = 22));
    await expect.poll(() => at(page)).toBe("/Genesis.1.5");
    await expect(panel(page).locator("iframe[sandbox]")).toHaveAttribute("sandbox", "allow-scripts");
  });

  test("a removed video, and one that may not play here, each say so; the sources still step", async ({ page }) => {
    await openSong(page, true);
    await panel(page).getByRole("button", { name: "Load YouTube video" }).click();
    await expect(panel(page).getByText("Sources follow the song")).toBeVisible();
    const fail = (code: number) => page.evaluate((c) => (window as unknown as { __video: { error(c: number): void } }).__video.error(c), code);
    await fail(100);
    await expect(panel(page).getByRole("status")).toHaveText("This video was removed from YouTube or is private.");
    await fail(150);
    await expect(panel(page).getByRole("status")).toHaveText("This video was removed, or plays only on YouTube.");
    await expect(panel(page).getByRole("link", { name: "Watch on YouTube" })).toBeVisible();
    await stepByHand(page);
    await expect.poll(() => at(page)).toBe("/Genesis.1.3");
  });
});

// @feature SHL-093 @feature SHL-096
test("on a phone the line and its link fit, and the link is easy to tap @mobile", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openSong(page, false);
  const link = panel(page).getByRole("link", { name: "Watch on YouTube" });
  await expect(link).toBeVisible();
  const box = (await link.boundingBox())!;
  expect(box.height).toBeGreaterThanOrEqual(44);
  expect(box.x + box.width).toBeLessThanOrEqual(375);
  expect((await panel(page).getByRole("region", { name: "Video" }).boundingBox())!.height).toBeLessThan(60);
});
