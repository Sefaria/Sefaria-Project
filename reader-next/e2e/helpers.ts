import type { Page } from "@playwright/test";

const hydrationErrors = new WeakMap<Page, string[]>();

/**
 * Navigate and wait until React has hydrated, so clicks are never swallowed by server-rendered markup. A hydration mismatch (the
 * server and the browser rendering different text: a Node-only value, an ICU difference) fails the test: React silently re-renders
 * the client's version, so the page "works" while the server render was wrong.
 */
export async function open(page: Page, path: string, opts: { cookieNotice?: boolean; assistantScript?: boolean } = {}) {
  // The cookie notice is a bar over the bottom left of the page: tests that are not about it have already accepted it
  if (!opts.cookieNotice) await page.context().addCookies([{ name: "cookiesNotificationAccepted", value: "1", domain: "localhost", path: "/" }]);
  // The Library Assistant's widget is the AI team's script from another server (chat-dev): the suite never loads it, so a signed-out
  // page (which gets <lc-chatbot>, as on sefaria.org) is not covered by a live third-party window. The element stays undefined.
  if (!opts.assistantScript) await page.context().route("**/lc-chatbot.umd.cjs", (r) => r.fulfill({ contentType: "text/javascript", body: "" }));
  if (!hydrationErrors.has(page)) {
    const seen: string[] = [];
    hydrationErrors.set(page, seen);
    page.on("console", (m) => {
      if (m.type() === "error" && /hydrat/i.test(m.text())) seen.push(m.text().slice(0, 600));
    });
  }
  const res = await page.goto(path);
  await page.waitForSelector("html[data-hydrated='true']");
  // React reports a recoverable hydration error after the commit: give it two frames to arrive before looking
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const seen = hydrationErrors.get(page)!;
  if (seen.length) throw new Error(`hydration mismatch on ${path}:\n${seen.join("\n---\n")}`);
  return res;
}

/** The element that scrolls the text: the column on desktop, the page on phones. */
const SCROLLER = `(() => { const c = document.querySelector("[data-reader-scroller]"); const o = getComputedStyle(c).overflowY; return o === "auto" || o === "scroll" ? c : document.scrollingElement; })()`;

/** Scroll the text programmatically (no reading intent: the URL does not follow). */
export const setScrollTop = (page: Page, y: number | "bottom") =>
  page.evaluate(`(() => { const s = ${SCROLLER}; s.scrollTop = ${y === "bottom" ? "s.scrollHeight" : y}; })()`);

export const scrollTop = (page: Page) => page.evaluate(`${SCROLLER}.scrollTop`) as Promise<number>;

/** Scroll like a reader: wheel events over the text (marks reading intent, so the URL follows). */
export async function wheel(page: Page, dy: number, steps = 1) {
  const box = await page.locator("[data-reader-scroller]").boundingBox();
  await page.mouse.move(box!.x + box!.width / 2, box!.y + Math.min(400, box!.height / 2));
  for (let i = 0; i < steps; i++) await page.mouse.wheel(0, dy);
}

/** On-screen top of a segment. */
export const segmentTop = (page: Page, ref: string) =>
  page.locator(`[role="group"][data-ref="${ref}"]`).evaluate((el) => el.getBoundingClientRect().top);

export const sectionRefs = (page: Page) =>
  page.locator("[data-language] section[data-ref]").evaluateAll((els) => els.map((e) => e.getAttribute("data-ref")));

export const focused = (page: Page) => page.locator('[data-focused="true"]').getAttribute("data-ref");

/**
 * Whether a tap at the centre of each element reaches it: the element (or something inside it, through shadow roots) is what
 * the point hits, not a bar or sheet painted over it. Returns, per element, null when reachable or what covers it. A box at the
 * right place is not enough on a phone: a sticky bar or a stacking context can sit on top of a button and swallow the tap.
 */
export const covering = (page: Page, js: string) =>
  page.evaluate((code) => {
    const els = new Function(`return ${code}`)() as Element[];
    const deepAt = (x: number, y: number) => {
      let e = document.elementFromPoint(x, y);
      while (e?.shadowRoot) {
        const inner = e.shadowRoot.elementFromPoint(x, y);
        if (!inner || inner === e) break;
        e = inner;
      }
      return e;
    };
    const within = (a: Element, b: Element | null) => {
      for (let n: Node | null = b; n; n = n.parentNode ?? (n as unknown as ShadowRoot).host ?? null) if (n === a) return true;
      return false;
    };
    return els.map((el) => {
      const b = el.getBoundingClientRect();
      const at = deepAt(b.x + b.width / 2, b.y + b.height / 2);
      if (within(el, at)) return null;
      return at ? `${at.tagName.toLowerCase()}${at.getAttribute("aria-label") ? `[${at.getAttribute("aria-label")}]` : ""}` : "nothing";
    });
  }, js);

/**
 * Open a follow link in a page. A follow link is the leader's address, and the leader is on Share, so it always carries `with=Share`; the
 * server renders Share's Facebook, X and email links from a relative address and the browser from an absolute one, a hydration mismatch
 * that predates follow me (src/features/reader/ConnectionsPane.tsx, the Share view's url). Like open() above, this fails on a
 * mismatch — every one but that known one, so the follow code itself is still held to a clean hydration.
 */
export async function openLink(page: Page, link: string) {
  await page.context().addCookies([{ name: "cookiesNotificationAccepted", value: "1", domain: "localhost", path: "/" }]);
  const seen: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && /hydrat/i.test(m.text())) seen.push(m.text());
  });
  await page.goto(link);
  await page.waitForSelector("html[data-hydrated='true']");
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  // React prints each differing attribute as a "+ client" and a "- server" line (`+   href="…"`): known when every one of them is a Share
  // target's href. (The message's own bullet list also starts with "- ", but has no attribute in it.)
  const knownShareHrefs = (t: string) => {
    const diffs = t.split("\n").filter((l) => /^\s*[+-]\s+[\w-]+=/.test(l));
    return t.includes('<ConnectionsPanel label="Share"') && diffs.length > 0 && diffs.every((l) => /href=\{?"(https:\/\/www\.facebook\.com\/sharer|https:\/\/twitter\.com\/share|mailto:)/.test(l));
  };
  const unexpected = seen.filter((t) => !knownShareHrefs(t));
  if (unexpected.length) throw new Error(`hydration mismatch on ${link}:\n${unexpected.map((t) => t.slice(0, 1500)).join("\n---\n")}`);
}
