// How fast the reader answers a tap, a click or a keystroke, measured on the production build with the same servers as measure.mjs.
//
//   node scripts/lighthouse/interactions.mjs                    phone profile, English interface, three runs of each (the median counts)
//   --desktop            1280x900 with a mouse and no CPU slowdown (the phone is a Pixel 7 with the CPU slowed four times)
//   --hebrew             the Hebrew interface
//   --only <text>        only the interactions whose name contains it        --runs <n>     runs of each (default 3)
//   --out <file>         write the numbers there as JSON                    --no-build     measure dist/ as it is
//
// For each interaction, on a freshly loaded page that has gone quiet:
//   INP        the slowest event of the interaction, input to next paint, as the browser's Event Timing API reports it (what Core Web
//              Vitals counts). Two frames is the floor.
//   blocking   the sum of what every long task took beyond 50 ms, from the input until the page went quiet again
//   longest    the longest of those tasks
//   shown      from the input until what was asked for is on screen
//
// Lighthouse measures loads only, so these numbers are not part of the baseline comparison. The API answers from recordings, so `shown`
// leaves out the network.
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { chromium, devices } from "playwright";
import { median } from "./compare.mjs";
import { build, serve, stopAll } from "./measure.mjs";

const verse = (ref) => `[role="group"][data-ref="${ref}"]`;
const ASIDE = "aside";
const BAR = "[data-panel-id] header";
const MENU = '[role="dialog"]';
const EITHER = (en, he) => new RegExp(`^(?:${en}|${he})`);
const display = (page) => page.locator(BAR).getByRole("button", { name: EITHER("Text display options", "אפשרויות תצוגת טקסט") }).first();
const scroller = `(() => { const c = document.querySelector("[data-reader-scroller]"); const o = getComputedStyle(c).overflowY; return o === "auto" || o === "scroll" ? c : document.scrollingElement; })()`;

/**
 * `on`: the address loaded. `first`: what is done before measuring starts. `act`: the interaction, given `press` (a tap on the phone, a
 * click on desktop). `shown`: a selector that appears, or a function run in the page that turns true, when it is done.
 * `only`: "phone" or "desktop" where the control exists on one of them.
 */
export const INTERACTIONS = [
  { name: "open the sidebar (choose a verse)", on: "/Genesis.1?lang=bi", act: (p, press) => press(p.locator(verse("Genesis 1:2"))), shown: `${ASIDE} a[href*="ConnectionsList"]` },
  { name: "choose another verse", on: "/Genesis.1.1?lang=bi&with=all", act: (p, press) => press(p.locator(verse("Genesis 1:2")), { position: { x: 30, y: 12 } }), shown: () => location.pathname === "/Genesis.1.2" },
  { name: "close the sidebar", on: "/Genesis.1.1?lang=bi&with=all", act: (p, press) => press(p.locator(ASIDE).getByRole("button", { name: EITHER("Close", "סגירה") }).first()), shown: () => !document.querySelector("aside") },
  { name: "open a connections category", on: "/Genesis.1.1?lang=bi&with=all", act: (p, press) => press(p.locator(`${ASIDE} a[href*="with=Commentary"]`).first()), shown: `${ASIDE} a[href*="with=Rashi"]` },
  { name: "open a connection", on: "/Genesis.1.1?lang=bi&with=Commentary%20ConnectionsList", act: (p, press) => press(p.locator(`${ASIDE} a[href*="with=Rashi&"], ${ASIDE} a[href$="with=Rashi"]`).first()), shown: `${ASIDE} li[data-ref]` },
  {
    name: "switch connection filter", on: "/Genesis.1.1?lang=bi&with=Commentary%20ConnectionsList",
    first: async (p, press) => {
      for (const name of ["Rashi", "Ramban"]) {
        await press(p.locator(`${ASIDE} a[href*="with=${name}&"], ${ASIDE} a[href$="with=${name}"]`).first());
        await p.locator(`${ASIDE} li[data-ref]`).first().waitFor();
        if (name === "Rashi") await press(p.locator(`${ASIDE} a[href*="with=Commentary"]`).first());
      }
    },
    act: (p, press) => press(p.locator(`${ASIDE} [data-recent-filters] a`).first()), shown: () => /with=Rashi/.test(location.search),
  },
  { name: "open the display menu", on: "/Genesis.1?lang=bi", act: (p, press) => press(display(p)), shown: MENU },
  { name: "change the language", on: "/Genesis.1?lang=bi", first: (p, press) => press(display(p)), act: (p, press) => press(p.locator(MENU).getByRole("radio", { name: "Source", exact: true })), shown: '[data-language="hebrew"]' },
  { name: "change the layout", on: "/Genesis.1?lang=bi", first: (p, press) => press(display(p)), act: (p, press) => press(p.locator(`${MENU} [aria-label="Layout"] [role="radio"][aria-checked="false"], ${MENU} [aria-label="Layout"] [role="radio"][data-state="unchecked"]`).first()) },
  { name: "change the font size", on: "/Genesis.1?lang=bi", first: (p, press) => press(display(p)), act: (p, press) => press(p.locator(MENU).getByRole("button", { name: "Larger text" })) },
  { name: "open the table of contents", on: "/Genesis.1.1?lang=bi&with=all", act: (p, press) => press(p.locator(`${ASIDE} a[href*="with=Navigation"]`).first()), shown: `${ASIDE} a[data-current]` },
  { name: "go to another chapter from the table of contents", on: "/Genesis.2.3?lang=bi&with=Navigation", act: (p, press) => press(p.locator(ASIDE).getByRole("link", { name: /^(?:5|ה׳|ה)$/ }).first()), shown: verse("Genesis 5:1") },
  { name: "scroll into the next chapter", on: "/Genesis.1?lang=bi", act: async (p) => void (await p.evaluate(`{ const s = ${scroller}; s.scrollTop = s.scrollHeight; }`)), shown: `section[data-ref="Genesis 2"]` },
  { name: "open a second panel", on: "/Genesis.1.1?lang=bi&with=Rashi", only: "desktop", act: (p, press) => press(p.locator(ASIDE).getByText(/^(?:Open|פתיחה)$/).first()), shown: 'section[data-panel-id="p2"] [role="group"][data-ref]' },
  { name: "open the history list", on: "/Genesis.1?lang=bi", act: (p, press) => press(p.locator("[data-history-icon]").locator("visible=true").first()), shown: MENU },
  { name: "type in search (autocomplete)", on: "/texts", act: async (p, press, phone) => {
      if (phone) await press(p.locator('[aria-controls="mobile-nav"]').locator("visible=true").first());
      const box = p.locator('[role="combobox"]').locator("visible=true").first();
      await press(box);
      // the answers for "light" are recorded; the shorter beginnings may not be, and the box shows nothing for those
      await box.pressSequentially("light", { delay: 60 });
    }, shown: '[role="listbox"] [role="option"]' },
  { name: "open the phone menu", on: "/Genesis.1?lang=bi", only: "phone", act: (p, press) => press(p.locator('[aria-controls="mobile-nav"]').locator("visible=true").first()), shown: "#mobile-nav:not([hidden])" },
  { name: "save a text (signed out: the sign-up prompt)", on: "/Genesis.1?lang=bi", only: "desktop", act: (p, press) => press(p.locator(BAR).getByRole("button", { name: EITHER("Save ", "שמירת ") }).first()), shown: `dialog[open], ${MENU}` },
  { name: "reader → library home", on: "/Genesis.1?lang=bi", only: "desktop", act: (p, press) => press(p.locator('header a[href="/texts"]').locator("visible=true").first()), shown: () => location.pathname === "/texts" && !document.querySelector("[data-reader-scroller]") },
  { name: "library home → category", on: "/texts", act: (p, press) => press(p.locator('main a[href="/texts/Tanakh"]').first()), shown: 'main a[href^="/Genesis"]' },
  { name: "book page → reader", on: "/Genesis", act: (p, press) => press(p.locator('main a[href^="/Genesis.2"]').first()), shown: verse("Genesis 2:1") },
];

/** Runs in the page before anything else: keeps every event and long task the browser reports. */
function watch() {
  window.__perf = { events: [], tasks: [] };
  new PerformanceObserver((l) => window.__perf.events.push(...l.getEntries().map((e) => ({ start: e.startTime, ms: e.duration, id: e.interactionId, type: e.name })))).observe({ type: "event", durationThreshold: 16, buffered: true });
  new PerformanceObserver((l) => window.__perf.tasks.push(...l.getEntries().map((e) => ({ start: e.startTime, ms: e.duration })))).observe({ type: "longtask", buffered: true });
}

/** Resolves once no long task has ended in the last `calm` ms (at most `max` ms). */
async function quiet(page, calm = 700, max = 10_000) {
  await page.evaluate(
    ([calm, max]) =>
      new Promise((done) => {
        const from = performance.now();
        const look = () => {
          const last = window.__perf.tasks.reduce((t, x) => Math.max(t, x.start + x.ms), from);
          const now = performance.now();
          if (now - last >= calm || now - from >= max) done();
          else setTimeout(look, 100);
        };
        look();
      }),
    [calm, max],
  );
}

async function once(browser, origin, it, { phone, hebrew }) {
  const context = await browser.newContext({ ...(phone ? devices["Pixel 7"] : { viewport: { width: 1280, height: 900 } }), ignoreHTTPSErrors: true });
  const { hostname } = new URL(origin);
  const cookie = (name, value) => ({ name, value, domain: hostname, path: "/" });
  await context.addCookies([cookie("cookiesNotificationAccepted", "1"), ...(hebrew ? [cookie("interfaceLang", "hebrew")] : [])]);
  await context.addInitScript(watch);
  // the Library Assistant is another team's script on a live server: whatever it does would be charged to the reader's own code
  await context.route("**/lc-chatbot.umd.cjs", (r) => r.fulfill({ contentType: "text/javascript", body: "" }));
  const page = await context.newPage();
  page.setDefaultTimeout(15_000);
  try {
    if (phone) await (await context.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: 4 });
    await page.goto(origin + it.on);
    await page.waitForSelector("html[data-hydrated='true']");
    await page.waitForLoadState("networkidle", { timeout: 5_000 }).catch(() => {});
    await quiet(page);
    const press = (target, o) => (phone ? target.tap(o) : target.click(o));
    if (it.first) {
      await it.first(page, press);
      await quiet(page);
    }
    // the target may need scrolling into view first, which is not part of the interaction
    const t0 = await page.evaluate(() => performance.now());
    await it.act(page, press, phone);
    let shown = null;
    if (it.shown) {
      if (typeof it.shown === "string") await page.locator(it.shown).first().waitFor({ state: "attached" });
      else await page.waitForFunction(it.shown);
      shown = await page.evaluate(() => performance.now());
    }
    await quiet(page);
    return await page.evaluate(
      ([t0, shown]) => {
        const events = window.__perf.events.filter((e) => e.start >= t0 && e.id);
        const first = Math.min(...events.map((e) => e.start), Infinity);
        const from = Number.isFinite(first) ? first : t0;
        const tasks = window.__perf.tasks.filter((t) => t.start + t.ms >= from);
        return {
          inp: events.length ? Math.max(...events.map((e) => e.ms)) : null,
          blocking: Math.round(tasks.reduce((n, t) => n + Math.max(0, t.ms - 50), 0)),
          longest: Math.round(Math.max(0, ...tasks.map((t) => t.ms))),
          shown: shown === null ? null : Math.round(shown - from),
        };
      },
      [t0, shown],
    );
  } finally {
    await context.close();
  }
}

async function main() {
  const { values: o } = parseArgs({
    options: { desktop: { type: "boolean", default: false }, hebrew: { type: "boolean", default: false }, "no-build": { type: "boolean", default: false }, only: { type: "string" }, runs: { type: "string", default: "3" }, out: { type: "string" } },
  });
  const phone = !o.desktop;
  const runs = Number(o.runs);
  if (!Number.isInteger(runs) || runs < 1) throw new Error("--runs takes a whole number");
  const list = INTERACTIONS.filter((i) => (!i.only || i.only === (phone ? "phone" : "desktop")) && (!o.only || i.name.includes(o.only)));
  if (!o["no-build"]) await build();
  const site = await serve();
  const browser = await chromium.launch();
  const results = {};
  try {
    for (const it of list) {
      const got = [];
      try {
        // the first is a rehearsal that warms the servers and is thrown away
        for (let i = 0; i <= runs; i++) {
          const r = await once(browser, site.origin, it, { phone, hebrew: o.hebrew });
          if (i) got.push(r);
        }
        const mid = (k) => (got.some((r) => r[k] === null) ? null : Math.round(median(got.map((r) => r[k]))));
        results[it.name] = { inp: mid("inp"), blocking: mid("blocking"), longest: mid("longest"), shown: mid("shown"), runs: got };
      } catch (e) {
        results[it.name] = { failed: e.message.split("\n")[0] };
      }
      const r = results[it.name];
      const ms = (n) => (n === null ? "–" : `${n} ms`);
      console.log(r.failed ? `| ${it.name} | not measured: ${r.failed} |` : `| ${it.name} | ${ms(r.inp)} | ${ms(r.blocking)} | ${ms(r.longest)} | ${ms(r.shown)} |`);
    }
    const misses = await site.misses();
    if (misses.length) console.log(`\nnot recorded, so answered with an error:\n  ${misses.join("\n  ")}`);
    if (o.out) writeFileSync(o.out, JSON.stringify({ profile: phone ? "phone" : "desktop", interface: o.hebrew ? "hebrew" : "english", results }, null, 2) + "\n");
  } finally {
    await browser.close();
    site.close();
    await stopAll();
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(signal, () => void stopAll().then(() => process.exit(1)));
  main().catch(async (e) => {
    console.error(`interactions: ${e.message}`);
    await stopAll();
    process.exit(1);
  });
}
