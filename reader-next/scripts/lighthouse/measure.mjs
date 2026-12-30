// Lighthouse on the production build, held against a committed baseline (scripts/lighthouse/baseline.json).
//
//   node scripts/lighthouse/measure.mjs                       build, measure every page three times, compare; exit 1 when one got worse
//   node scripts/lighthouse/measure.mjs --write --runs 10     measure and write the baseline, with each page's tolerance taken
//                                                             from how much its own runs differ
//   --pages /Genesis.1,/texts    only these pages             --runs <n>     runs per page (default 3; the median counts)
//   --no-build                   measure dist/ as it is       --out <file>   write the JSON summary there
//   --desktop                    Lighthouse's desktop preset (not comparable with the baseline: prints only)
//   --hebrew                     the Hebrew interface (likewise prints only)
//   --reports <dir>              keep each run's full Lighthouse report
//
// The pages are served by server/index.mjs with the API replayed from e2e/.cassette (node scripts/cassette/bundle.mjs fetch), behind
// front.mjs, which speaks HTTP/2 and compresses as production does. Phone profile: Lighthouse's own (simulated slow 4G, CPU slowed
// four times). Runs go one after another; two at once would slow each other down. Lighthouse is not a dependency: npx runs the exact
// version below (the first run on a machine downloads it). The browser is the Chromium that Playwright installed.
//
// Every process is started through supervise.mjs, so none is left behind when this script ends, fails or is killed.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs, stripVTControlCharacters } from "node:util";
import { compare, describe, medianRun, readReport, table, tolerances } from "./compare.mjs";
import { DIFFERENCES, startFront } from "./front.mjs";

export const LIGHTHOUSE = "12.8.2";
export const PAGES = ["/Genesis.1", "/Genesis.1.3?with=all", "/Berakhot.2a", "/Genesis", "/texts"];

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "../..");
export const BASELINE = join(HERE, "baseline.json");
const ACCEPTED = join(HERE, "accepted.json");
/** The baseline, with the worse numbers accepted for it (accepted.json names the baseline it is for, so a new one starts with none). */
export function readBaseline() {
  const baseline = JSON.parse(readFileSync(BASELINE, "utf8"));
  const accepted = existsSync(ACCEPTED) ? JSON.parse(readFileSync(ACCEPTED, "utf8")) : null;
  return accepted?.baseline === baseline.measured ? { ...baseline, accepted: accepted.pages } : baseline;
}

const live = new Set();

/** Starts a command that cannot outlive this process. `output` keeps the tail of what it printed, for error messages. */
function start(command, args, env = {}) {
  const child = spawn(process.execPath, [join(HERE, "supervise.mjs"), command, ...args], {
    cwd: ROOT,
    detached: true, // its own process group, which supervise.mjs kills as a whole
    stdio: ["pipe", "pipe", "pipe"],
    env: { ...process.env, ...env },
  });
  const p = { output: "", stop: () => child.stdin.end() };
  child.stdin.on("error", () => {});
  for (const s of [child.stdout, child.stderr]) s.on("data", (d) => (p.output = (p.output + d).slice(-20_000)));
  live.add(p);
  p.done = new Promise((resolve) =>
    child.on("close", (code) => {
      live.delete(p);
      p.exited = true;
      resolve(code);
    }),
  );
  return p;
}

const plain = (text) => stripVTControlCharacters(text).trim().split("\n");
const lastLines = (text, n = 8) => plain(text).slice(-n).join("\n");
/** The line that names the error, which a stack trace may bury; the last lines when there is none. */
const errorLine = (text) => plain(text).find((l) => /^\w*Error: /.test(l)) ?? lastLines(text);

async function run(what, command, args, env) {
  const p = start(command, args, env);
  if ((await p.done) !== 0) throw new Error(`${what} failed:\n${errorLine(p.output)}`);
}

const freePort = () =>
  new Promise((resolve, reject) => {
    const s = createServer();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });

async function answers(p, url, what) {
  for (let i = 0; i < 150; i++) {
    if (p.exited) break;
    if (await fetch(url).then((r) => r.ok, () => false)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`${what} did not start:\n${lastLines(p.output)}`);
}

/** The cassette, the reader's server and the front, on free ports. */
export async function serve() {
  if (!existsSync(join(ROOT, "e2e/.cassette"))) throw new Error("no recordings in e2e/.cassette: run `node scripts/cassette/bundle.mjs fetch`");
  const apiPort = await freePort();
  const appPort = await freePort();
  const api = `http://127.0.0.1:${apiPort}`;
  const cassette = start(process.execPath, ["scripts/api-cassette.mjs"], { E2E_API_PORT: String(apiPort), E2E_API_MODE: "replay" });
  const app = start(process.execPath, ["server/index.mjs"], {
    NODE_ENV: "production",
    HOST: "127.0.0.1",
    PORT: String(appPort),
    SEFARIA_API_ORIGIN: api,
    PUBLIC_API_ORIGIN: "", // the page's own origin, as in production
  });
  await Promise.all([answers(cassette, `${api}/__cassette/health`, "the API cassette"), answers(app, `http://127.0.0.1:${appPort}/healthz-reader`, "the reader's server")]);
  const front = await startFront({ appPort, apiPort });
  return { origin: front.origin, close: front.close, misses: () => fetch(`${api}/__cassette/misses`).then((r) => r.json()) };
}

async function chromium() {
  const { chromium: c } = await import("playwright");
  const path = c.executablePath();
  if (!existsSync(path)) throw new Error("Playwright's Chromium is not installed: run `npx playwright install chromium`");
  return path;
}

/**
 * Loads each page twice before anything is measured, as production's servers have long been warm. Lighthouse loads a page at full speed
 * and then works out a slow network's timings, counting towards LCP every request that ended before the page really painted. A cold
 * server paints late, so it would charge LCP with requests a reader's first paint never waits for.
 */
async function warmUp(origin, pages) {
  const { chromium: c } = await import("playwright");
  const browser = await c.launch();
  try {
    for (const page of [...pages, ...pages]) {
      const tab = await browser.newPage({ ignoreHTTPSErrors: true });
      await tab.goto(origin + page, { waitUntil: "load", timeout: 30_000 });
      await tab.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {}); // a third party may never go quiet
      await tab.close();
    }
  } finally {
    await browser.close();
  }
}

const CHROME_FLAGS = [
  "--headless=new",
  "--ignore-certificate-errors", // the front's throwaway certificate
  "--no-first-run",
  "--no-default-browser-check",
  "--disable-extensions",
  "--disable-component-extensions-with-background-pages",
  "--disable-component-update",
  "--disable-background-networking",
  "--disable-sync",
  "--disable-default-apps",
  "--mute-audio",
  "--use-mock-keychain",
  "--password-store=basic",
  // Chromium refuses to start as root with its sandbox on, and containers usually run as root. It only ever loads this build's pages.
  ...(process.getuid?.() === 0 ? ["--no-sandbox"] : []),
];

/** Sets the interface-language cookie in the browser Lighthouse is about to use (it clears caches before a run, not cookies). */
async function hebrewInterface(port, url) {
  const { chromium: c } = await import("playwright");
  const browser = await c.connectOverCDP(`http://127.0.0.1:${port}`);
  await browser.contexts()[0].addCookies([{ name: "interfaceLang", value: "hebrew", url: new URL(url).origin }]);
  await browser.close(); // disconnects; the browser stays
}

/** One Lighthouse run in a fresh browser with an empty profile. */
async function lighthouse(chromePath, url, { desktop, hebrew, report }) {
  const dir = mkdtempSync(join(tmpdir(), "reader-lighthouse-"));
  const port = await freePort();
  const chrome = start(chromePath, [...CHROME_FLAGS, `--remote-debugging-port=${port}`, `--user-data-dir=${join(dir, "profile")}`, "about:blank"]);
  try {
    await answers(chrome, `http://127.0.0.1:${port}/json/version`, "Chromium");
    if (hebrew) await hebrewInterface(port, url);
    const out = join(dir, "report.json");
    await run(`Lighthouse on ${url}`, "npx", [
      "-y",
      `lighthouse@${LIGHTHOUSE}`,
      url,
      `--port=${port}`,
      "--only-categories=performance",
      desktop ? "--preset=desktop" : "--form-factor=mobile",
      "--output=json",
      `--output-path=${out}`,
      "--quiet",
      "--no-enable-error-reporting",
    ]);
    const json = readFileSync(out, "utf8");
    if (report) writeFileSync(report, json);
    return readReport(JSON.parse(json));
  } finally {
    chrome.stop();
    await chrome.done;
    rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}

const summarize = (results) => Object.fromEntries(Object.entries(results).map(([page, r]) => [page, { median: medianRun(r), runs: r }]));

/**
 * Up to `runs` rounds of `runPage(page, round)` over the pages. Round by round, so a busy spell on the machine touches every page once
 * instead of one page three times. `enough` is asked after each round, with the pages so far, whether the remaining ones can be skipped.
 */
export async function rounds({ pages, runs, runPage, enough = () => false }) {
  const results = Object.fromEntries(pages.map((p) => [p, []]));
  for (let i = 1; i <= runs; i++) {
    for (const page of pages) results[page].push(await runPage(page, i));
    if (enough({ pages: summarize(results) })) break;
  }
  return summarize(results);
}

export const build = () => run("the build", "npm", ["run", "build"]);

/** Builds (unless told not to), serves and measures; resolves to the summary. `enough`: see {@link rounds}. */
export async function measure({ pages = PAGES, runs = 3, build: fresh = true, desktop = false, hebrew = false, reports, log = () => {}, enough } = {}) {
  if (fresh) {
    log("building");
    await build();
  }
  if (!existsSync(join(ROOT, "dist/server/server.js"))) throw new Error("no build in dist/: run `npm run build`");
  const chromePath = await chromium();
  if (reports) mkdirSync(reports, { recursive: true });
  const site = await serve();
  try {
    log("warming up");
    await warmUp(site.origin, pages);
    const measured = await rounds({
      pages,
      runs,
      enough,
      runPage: async (page, i) => {
        const report = reports && join(reports, `${page.replace(/\W+/g, "_")}-${i}.json`);
        const r = await lighthouse(chromePath, site.origin + page, { desktop, hebrew, report });
        log(`run ${i}/${runs}  ${page}  score ${r.score}  LCP ${r.lcp} ms  TBT ${r.tbt} ms`);
        return r;
      },
    });
    const misses = await site.misses();
    if (misses.length) throw new Error(`the pages asked for API answers that are not recorded, so their numbers are not real:\n  ${misses.join("\n  ")}`);
    return {
      lighthouse: LIGHTHOUSE,
      profile: desktop ? "desktop" : "mobile",
      measured: new Date().toISOString().slice(0, 10),
      differsFromProduction: DIFFERENCES,
      pages: measured,
    };
  } finally {
    site.close();
    await stopAll();
  }
}

/** Stops everything this script started and waits until it is gone. */
export async function stopAll() {
  const all = [...live];
  for (const p of all) p.stop();
  await Promise.all(all.map((p) => p.done));
}

async function main() {
  const { values: o } = parseArgs({
    options: {
      pages: { type: "string" },
      runs: { type: "string", default: "3" },
      out: { type: "string" },
      reports: { type: "string" },
      write: { type: "boolean", default: false },
      desktop: { type: "boolean", default: false },
      hebrew: { type: "boolean", default: false },
      "no-build": { type: "boolean", default: false },
    },
  });
  const runs = Number(o.runs);
  if (!Number.isInteger(runs) || runs < 1) throw new Error("--runs takes a whole number");
  if (o.write && (o.desktop || o.hebrew || o.pages || runs < 5)) throw new Error("--write needs every page on the phone profile in the English interface and --runs 5 or more (the tolerance comes from the runs)");
  const summary = await measure({ pages: o.pages?.split(","), runs, build: !o["no-build"], desktop: o.desktop, hebrew: o.hebrew, reports: o.reports, log: (m) => console.error(m) });
  if (o.out) writeFileSync(o.out, JSON.stringify(summary, null, 2) + "\n");
  console.log(`\n${table(summary.pages)}\n\nDiffers from production: ${DIFFERENCES.join("; ")}.`);
  if (o.write) {
    for (const p of Object.values(summary.pages)) p.tolerance = tolerances(p.runs);
    writeFileSync(BASELINE, JSON.stringify(summary, null, 2) + "\n");
    console.log(`\nwrote ${BASELINE}`);
  } else if (!o.desktop && !o.hebrew && existsSync(BASELINE)) {
    const { worse, better, notes } = compare(readBaseline(), summary);
    for (const n of notes) console.log(`note: ${n}`);
    if (better.length) console.log(`\nbetter than the baseline:\n  ${better.map(describe).join("\n  ")}`);
    if (worse.length) {
      console.error(`\nworse than the baseline:\n  ${worse.map(describe).join("\n  ")}`);
      process.exitCode = 1;
    } else console.log("\nlighthouse: PASS");
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"])
    process.on(signal, () => void stopAll().then(() => process.exit(1)));
  main().catch(async (e) => {
    console.error(`lighthouse: ${e.message}`);
    await stopAll();
    process.exit(1);
  });
}
