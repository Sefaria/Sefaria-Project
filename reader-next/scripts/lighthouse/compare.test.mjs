// node --test scripts/lighthouse/*.test.mjs — the Lighthouse check's arithmetic, the hook's bookkeeping and what the front compresses.
import { test } from "node:test";
import assert from "node:assert/strict";
import { compare, describe, median, medianRun, METRICS, readReport, tolerances } from "./compare.mjs";
import { encodingFor } from "./front.mjs";
import { changedFiles, hashOf, message, runsOn, settled } from "./hook.mjs";
import { rounds } from "./measure.mjs";

const run = (over = {}) => ({ score: 67, fcp: 4400, lcp: 5900, tbt: 100, si: 4400, cls: 0.001, bytes: 1_700_000, jsBytes: 640_000, cssBytes: 76_000, requests: 148, cpu: 3000, ...over });
const baseline = (runs = [run(), run(), run()]) => ({ pages: { "/a": { median: medianRun(runs), tolerance: tolerances(runs) } } });
const now = (over, page = "/a") => ({ pages: { [page]: { median: run(over) } } });
const metrics = (rows) => rows.map((r) => r.metric);

test("the median is the middle run, or the mean of the middle two", () => {
  assert.equal(median([9, 1, 5]), 5);
  assert.equal(median([4, 1, 2, 9]), 3);
  assert.deepEqual(medianRun([run({ lcp: 1 }), run({ lcp: 9, tbt: 50 }), run({ lcp: 5 })]), run({ lcp: 5 }));
  assert.throws(() => medianRun([]), /no runs/);
});

test("a quiet page's tolerance is the floor; a noisy page's is what its own runs show", () => {
  const quiet = tolerances([run(), run(), run()]);
  assert.equal(quiet.lcp, METRICS.lcp.floor);
  assert.equal(quiet.bytes, 17_000); // 1% of the page, above the fixed floor
  assert.equal(quiet.cls, 0.01);
  // three of these five can all be slow ones: a check may honestly land 900 ms off
  const noisy = tolerances([run(), run(), run(), run({ lcp: 6800 }), run({ lcp: 6800 })]);
  assert.equal(noisy.lcp, 900);
  // one slow run in five never moves a median of three
  assert.equal(tolerances([run(), run(), run(), run(), run({ lcp: 9000 })]).lcp, METRICS.lcp.floor);
});

test("worse only beyond the tolerance, and in the metric's own direction", () => {
  const base = baseline();
  assert.deepEqual(compare(base, now({ lcp: 6050, score: 65 })).worse, []);
  assert.deepEqual(metrics(compare(base, now({ lcp: 6051, score: 64 })).worse), ["score", "lcp"]);
  const better = compare(base, now({ lcp: 3000, score: 90 }));
  assert.deepEqual(better.worse, []);
  assert.deepEqual(metrics(better.better), ["score", "lcp"]);
});

test("a slower or busier machine is compared on sizes and request counts only, and says so", () => {
  const { worse, notes } = compare(baseline(), now({ cpu: 2000, score: 40, lcp: 9000, jsBytes: 700_000, requests: 160 }));
  assert.deepEqual(metrics(worse), ["jsBytes", "requests"]);
  assert.match(notes.join(), /slower or busier/);
});

test("a page whose own runs differ too much on a metric is not judged on it, and the output says so", () => {
  const wild = baseline([run(), run(), run(), run({ lcp: 6650 }), run({ lcp: 6650 })]);
  assert.equal(wild.pages["/a"].tolerance.lcp, 750);
  const { worse, notes } = compare(wild, now({ lcp: 9000, bytes: 1_800_000 }));
  assert.deepEqual(metrics(worse), ["bytes"]);
  assert.match(notes.join(), /not judged on LCP, which differs by up to 750 ms/);
});

/** What the hook does with a page whose runs come out as given: how many it took, and what it reports. */
async function hookOn(...outcomes) {
  const base = baseline();
  const pages = await rounds({ pages: ["/a"], runs: 3, runPage: async (_page, i) => run(outcomes[i - 1]), enough: settled(base) });
  return { runs: pages["/a"].runs.length, worse: metrics(compare(base, { pages }).worse) };
}

test("the hook's early exit: one clean run ends it", async () => {
  assert.deepEqual(await hookOn({}), { runs: 1, worse: [] });
});

test("the hook's early exit: one noisy run brings the other two, and their median raises no alarm", async () => {
  assert.deepEqual(await hookOn({ lcp: 8000, score: 55 }, {}, {}), { runs: 3, worse: [] });
  // two different kinds of noise in two runs still leave each metric's middle run a normal one
  assert.deepEqual(await hookOn({ tbt: 400 }, { lcp: 8000 }, {}), { runs: 3, worse: [] });
});

test("the hook's early exit: a real regression is judged on three runs and reported", async () => {
  const slow = { lcp: 6500, score: 62 };
  assert.deepEqual(await hookOn(slow, slow, slow), { runs: 3, worse: ["score", "lcp"] });
});

test("the hook's early exit: a busy first run settles nothing, though its timings were left out of the comparison", async () => {
  const slow = { lcp: 6500, score: 62 };
  assert.deepEqual(await hookOn({ ...slow, cpu: 1000 }, slow, slow), { runs: 3, worse: ["score", "lcp"] });
  assert.deepEqual(await hookOn({ lcp: 9000, score: 40, cpu: 1000 }, {}, {}), { runs: 3, worse: [] });
});

test("an accepted cost is a note up to its number, and worse beyond it", () => {
  const base = { ...baseline(), accepted: { "/a": { tbt: 600, score: 60 } } };
  const within = compare(base, now({ tbt: 600, score: 60 }));
  assert.deepEqual(within.worse, []);
  assert.match(within.notes.join(), /TBT: 100 ms → 600 ms .*accepted up to 600 ms/);
  assert.deepEqual(metrics(compare(base, now({ tbt: 601, score: 59 })).worse), ["score", "tbt"]);
  assert.deepEqual(metrics(compare(base, now({ tbt: 600, lcp: 8000 })).worse), ["lcp"]);
});

test("the hook runs on the reader-next branch only", () => {
  assert.equal(runsOn("reader-next"), true);
  for (const other of ["master", "claude/reader-next-fix", ""]) assert.equal(runsOn(other), false);
});

test("a page the baseline does not have is a note, not a failure", () => {
  const { worse, notes } = compare(baseline(), now({}, "/new"));
  assert.deepEqual(worse, []);
  assert.match(notes.join(), /\/new: not in the baseline/);
});

test("a report: the numbers kept, and an error for one that did not measure", () => {
  const audits = Object.fromEntries(["first-contentful-paint", "largest-contentful-paint", "total-blocking-time", "speed-index", "cumulative-layout-shift"].map((id) => [id, { numericValue: 12.34567 }]));
  audits["network-requests"] = { details: { items: [{ resourceType: "Script", transferSize: 10 }, { resourceType: "Stylesheet", transferSize: 5 }, { resourceType: "Font", transferSize: 3 }] } };
  const lhr = { categories: { performance: { score: 0.666 } }, audits, environment: { benchmarkIndex: 3000.5 } };
  assert.deepEqual(readReport(lhr), { score: 67, fcp: 12, lcp: 12, tbt: 12, si: 12, cls: 12.3457, bytes: 18, jsBytes: 10, cssBytes: 5, requests: 3, cpu: 3001 });
  assert.throws(() => readReport({ ...lhr, runtimeError: { code: "NO_FCP", message: "nothing painted" } }), /NO_FCP/);
  assert.throws(() => readReport({ ...lhr, categories: { performance: { score: null } } }), /no performance score/);
});

test("the front compresses what production does: gzip for JSON, brotli for other text, nothing for images and woff2", () => {
  assert.equal(encodingFor("application/json; charset=utf-8", "gzip, br"), "gzip");
  assert.equal(encodingFor("text/javascript", "gzip, br"), "br");
  assert.equal(encodingFor("text/css", "gzip"), "gzip");
  assert.equal(encodingFor("image/png", "gzip, br"), null);
  assert.equal(encodingFor("font/woff2", "gzip, br"), null);
  assert.equal(encodingFor(undefined, "br"), null);
});

test("the hook names the files that changed, and the page, metric, before and after", () => {
  const before = { "src/a.ts": "1", "src/b.ts": "1", "src/gone.ts": "1" };
  const after = { "src/a.ts": "1", "src/b.ts": "2", "src/new.ts": "1" };
  assert.deepEqual(changedFiles(before, after), ["src/b.ts", "src/gone.ts", "src/new.ts"]);
  assert.equal(hashOf(before), hashOf({ "src/gone.ts": "1", "src/b.ts": "1", "src/a.ts": "1" }));
  assert.notEqual(hashOf(before), hashOf(after));
  const { worse } = compare(baseline(), now({ lcp: 8000 }));
  assert.equal(describe(worse[0]), "/a  LCP: 5900 ms → 8000 ms (tolerance 150 ms)");
  const text = message(worse, ["src/b.ts"]);
  assert.match(text, /\/a {2}LCP: 5900 ms → 8000 ms/);
  assert.match(text, /reader-next\/src\/b\.ts/);
  assert.doesNotMatch(text, /No such file|can't open/i); // Claude Code would ignore exit code 2
});
