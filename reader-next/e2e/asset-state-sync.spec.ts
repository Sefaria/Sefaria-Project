import { expect, test, type Browser, type BrowserContext, type FrameLocator, type Page } from "@playwright/test";
import { open, openLink } from "./helpers";

/**
 * An asset's own state in a room (SHL-097, docs/ASSET_STATE_SYNC.md): the sample `sample:steps` shares its slide with
 * SefariaLink.shareState and its narration with SefariaLink.syncMedia. A follower's copy shows the leader's slide and plays the
 * narration at the leader's point; someone who joins late lands on the current slide at once (the room's keyframe).
 *
 * Two runs of the same story:
 *  - in one browser context, through the in-browser room (BroadcastChannel): runs in every suite, like e2e/follow.spec.ts;
 *  - in two browser contexts (nothing shared), through the WebSocket room server, like e2e/follow-ws.spec.ts: skipped unless
 *    FOLLOW_WS_BASE names a reader started with PUBLIC_ROOM_URL (see that spec), e.g.
 *      npm run room:dev
 *      PUBLIC_LABS=follow_me,recording,linked_panels PUBLIC_ROOM_URL=ws://localhost:3199 npm run dev
 *      FOLLOW_WS_BASE=http://localhost:3100 npx playwright test e2e/asset-state-sync.spec.ts --project=desktop
 */
const ASSET_PAGE = "/Genesis.1?lang=en&a2=sample:steps&link=2-1";
const asset = (page: Page): FrameLocator => page.frameLocator('section[data-panel-kind="asset"] iframe');
const side = (page: Page) => page.getByRole("complementary");
const bar = (page: Page) => page.getByRole("region", { name: "Follow", exact: true });
const step = (page: Page) => asset(page).locator(".status");
const narration = (page: Page) =>
  asset(page)
    .locator("audio")
    .evaluate((a: HTMLAudioElement) => ({ playing: !a.paused, time: a.currentTime }));

/** Open the page with the asset, choose a verse, and start sharing from Share; returns the follow link. */
async function startSharing(page: Page, base = ""): Promise<string> {
  await open(page, `${base}${ASSET_PAGE}`);
  await expect(step(page)).toHaveText("Step 1");
  await page.locator('[role="group"][data-ref="Genesis 1:1"]').click();
  await side(page).getByRole("link", { name: "Share", exact: true }).click();
  const followMe = side(page).getByRole("region", { name: "Follow Me" });
  await followMe.getByRole("button", { name: "Start sharing" }).click();
  const linkBox = followMe.getByRole("textbox", { name: "Follow link" });
  await expect(linkBox).toHaveValue(/[?&]follow=[0-9A-Za-z]+/);
  await expect(bar(page)).toHaveAttribute("data-status", "leading");
  return linkBox.inputValue();
}

async function join(page: Page, link: string) {
  await openLink(page, link);
  await expect(bar(page)).toHaveAttribute("data-status", "live", { timeout: 20_000 });
}

/** The story, whichever room carries it. `newPage` opens another participant (a page, or a page in a context of its own). */
async function story(leader: Page, newPage: () => Promise<Page>, base = "") {
  const link = await startSharing(leader, base);
  const follower = await newPage();
  await join(follower, link);
  await expect(step(follower)).toHaveText("Step 1", { timeout: 15_000 });

  // ── The leader moves to the third slide: the follower's copy shows it ──────────────────────────────────────────
  await asset(leader).getByRole("button", { name: "Next →" }).click();
  await asset(leader).getByRole("button", { name: "Next →" }).click();
  await expect(step(leader)).toHaveText("Step 3");
  await expect(step(follower)).toHaveText("Step 3", { timeout: 10_000 });

  // ── The leader plays the narration and jumps to 20 s: the follower plays it too, within half a second ─────────────
  await asset(leader).locator("audio").evaluate((a: HTMLAudioElement) => a.play());
  await asset(leader).locator("audio").evaluate((a: HTMLAudioElement) => void (a.currentTime = 20));
  await expect.poll(async () => (await narration(follower)).playing, { message: "the follower's narration plays", timeout: 10_000 }).toBe(true);
  const drift = async () => {
    const [l, f] = await Promise.all([narration(leader), narration(follower)]);
    return Math.abs(l.time - f.time);
  };
  await expect.poll(drift, { message: "the follower's narration is at the leader's point", timeout: 10_000 }).toBeLessThan(0.5);
  expect((await narration(follower)).time).toBeGreaterThan(19);

  // ── The leader pauses: so does the follower, at the same point ──────────────────────────────────────────────────
  await asset(leader).locator("audio").evaluate((a: HTMLAudioElement) => a.pause());
  await expect.poll(async () => (await narration(follower)).playing, { timeout: 10_000 }).toBe(false);
  await expect.poll(drift, { timeout: 10_000 }).toBeLessThan(0.3);

  // ── Someone joins late: the room's keyframe brings them to the third slide at once ─────────────────────────────
  const late = await newPage();
  await join(late, link);
  await expect(step(late)).toHaveText("Step 3", { timeout: 15_000 });
  await expect.poll(async () => (await narration(late)).time, { timeout: 10_000 }).toBeGreaterThan(19);
  return { follower, late };
}

// @feature SHL-097 Asset state in a room
test("in one browser: a follower's asset shows the leader's slide and plays the narration at the leader's point; a late joiner lands on the current slide", async ({ context }) => {
  test.setTimeout(150_000);
  const leader = await context.newPage();
  await story(leader, () => context.newPage());
});

const BASE = process.env.FOLLOW_WS_BASE;

async function device(browser: Browser): Promise<BrowserContext> {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, baseURL: BASE });
  // reader_version=next: on a cauldron in nodejs.mode optin, page requests reach the new reader only with it (see follow-ws.spec.ts)
  await ctx.addCookies(["cookiesNotificationAccepted=1", "reader_version=next"].map((c) => ({ name: c.split("=")[0]!, value: c.split("=")[1]!, url: BASE! })));
  return ctx;
}

// @feature SHL-097 Asset state in a room
test("in separate browsers, through the WebSocket room: the same, with nothing shared between them but the room", async ({ browser }) => {
  test.skip(!BASE, "set FOLLOW_WS_BASE to a reader running with PUBLIC_ROOM_URL (see the comment above)");
  test.setTimeout(180_000);
  const contexts: BrowserContext[] = [];
  const newPage = async () => {
    const ctx = await device(browser);
    contexts.push(ctx);
    return ctx.newPage();
  };
  const leader = await newPage();
  const sockets: string[] = [];
  leader.on("websocket", (ws) => sockets.push(ws.url()));
  await story(leader, newPage, BASE);
  expect(sockets.some((u) => /\/r\/[0-9A-Za-z]+$/.test(u)), "the leader talks to the room server").toBe(true);
  await Promise.all(contexts.map((c) => c.close()));
});
