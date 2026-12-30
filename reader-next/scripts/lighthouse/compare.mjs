// The arithmetic of the Lighthouse check, apart from the running of it: reading a report, the median run, the tolerance a page's own
// noise calls for, and what counts as worse than the baseline.

/**
 * What is compared, and the least change worth reporting (`floor`). A tolerance is never below its floor, however quiet the page was
 * when the baseline was measured. `timing` metrics depend on the machine; the others count what the page asks for. A page whose own runs
 * differ by more than `ceiling` is not judged on that metric: a tolerance that wide would only hide regressions behind a pass.
 */
export const METRICS = {
  score: { label: "score", floor: 2, timing: true, higherIsBetter: true, unit: "" },
  fcp: { label: "FCP", floor: 100, ceiling: 450, timing: true, unit: " ms" },
  lcp: { label: "LCP", floor: 150, ceiling: 450, timing: true, unit: " ms" },
  tbt: { label: "TBT", floor: 50, timing: true, unit: " ms" },
  si: { label: "Speed Index", floor: 150, ceiling: 450, timing: true, unit: " ms" },
  cls: { label: "CLS", floor: 0.01, timing: true, unit: "" },
  bytes: { label: "bytes transferred", floor: 5_000, relativeFloor: 0.01, unit: " B" },
  jsBytes: { label: "JS transferred", floor: 2_000, relativeFloor: 0.01, unit: " B" },
  cssBytes: { label: "CSS transferred", floor: 1_000, relativeFloor: 0.01, unit: " B" },
  requests: { label: "requests", floor: 2, unit: "" },
};

/**
 * Lighthouse's CPU benchmark below this share of the baseline's means a slower or busier machine. Its timings would read as a
 * regression nobody made, so only sizes and request counts are compared.
 */
export const MIN_CPU_RATIO = 0.75;

const round = (n, digits = 0) => Number(n.toFixed(digits));

/** One Lighthouse report (its JSON) as the numbers this check keeps. */
export function readReport(lhr) {
  if (lhr.runtimeError) throw new Error(`Lighthouse: ${lhr.runtimeError.code} ${lhr.runtimeError.message}`);
  const value = (id) => {
    const v = lhr.audits[id]?.numericValue;
    if (typeof v !== "number") throw new Error(`Lighthouse reported no ${id}`);
    return v;
  };
  const score = lhr.categories.performance.score;
  if (typeof score !== "number") throw new Error("Lighthouse reported no performance score");
  const items = lhr.audits["network-requests"].details.items;
  const size = (list) => list.reduce((n, i) => n + (i.transferSize || 0), 0);
  return {
    score: Math.round(score * 100),
    fcp: round(value("first-contentful-paint")),
    lcp: round(value("largest-contentful-paint")),
    tbt: round(value("total-blocking-time")),
    si: round(value("speed-index")),
    cls: round(value("cumulative-layout-shift"), 4),
    bytes: size(items),
    jsBytes: size(items.filter((i) => i.resourceType === "Script")),
    cssBytes: size(items.filter((i) => i.resourceType === "Stylesheet")),
    requests: items.length,
    cpu: round(lhr.environment.benchmarkIndex),
  };
}

export function median(values) {
  const s = [...values].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

/** The median of each number over a page's runs (each on its own: no single run need hold all of them). */
export function medianRun(runs) {
  if (!runs.length) throw new Error("no runs to summarize");
  return Object.fromEntries(Object.keys(runs[0]).map((k) => [k, round(median(runs.map((r) => r[k])), k === "cls" ? 4 : 0)]));
}

const combinations = (list, k) =>
  k === 0 ? [[]] : list.flatMap((x, i) => combinations(list.slice(i + 1), k - 1).map((rest) => [x, ...rest]));

/**
 * How far a check of `sample` runs can land from the page's own median by noise alone: the furthest any `sample` of these runs lands,
 * and never less than the metric's floor.
 */
export function tolerances(runs, sample = 3) {
  const mid = medianRun(runs);
  const picks = combinations(runs, Math.min(sample, runs.length)).map(medianRun);
  return Object.fromEntries(
    Object.entries(METRICS).map(([k, m]) => {
      const noise = Math.max(...picks.map((p) => Math.abs(p[k] - mid[k])));
      return [k, round(Math.max(noise, m.floor, (m.relativeFloor ?? 0) * mid[k]), k === "cls" ? 4 : 0)];
    }),
  );
}

/**
 * Each metric of each measured page against the baseline: `worse` (beyond the tolerance), `better` (beyond it the other way) and
 * `notes` (what could not be compared). A page the baseline does not have is a note, not a failure. `unsure` is true when a page's timings
 * were left out because the machine was busy: more runs may settle it. A number in `baseline.accepted` is a known cost: up to it, a worse
 * result is a note.
 */
export function compare(baseline, current) {
  const worse = [];
  const better = [];
  const notes = [];
  let unsure = false;
  for (const [page, { median: now }] of Object.entries(current.pages)) {
    const base = baseline.pages[page];
    if (!base) {
      notes.push(`${page}: not in the baseline`);
      continue;
    }
    const slow = now.cpu < base.median.cpu * MIN_CPU_RATIO;
    unsure ||= slow;
    if (slow) notes.push(`${page}: this machine is slower or busier than the baseline's (CPU benchmark ${now.cpu}, was ${base.median.cpu}); only sizes and request counts were compared`);
    for (const [metric, m] of Object.entries(METRICS)) {
      if (slow && m.timing) continue;
      const before = base.median[metric];
      const after = now[metric];
      const tolerance = base.tolerance[metric];
      if (tolerance > m.ceiling) {
        notes.push(`${page}: not judged on ${m.label}, which differs by up to ${tolerance}${m.unit} between runs of the same build`);
        continue;
      }
      const loss = m.higherIsBetter ? before - after : after - before;
      const row = { page, metric, before, after, tolerance };
      const accepted = baseline.accepted?.[page]?.[metric];
      if (loss > tolerance && accepted !== undefined && (m.higherIsBetter ? after >= accepted : after <= accepted)) {
        notes.push(`${describe(row)}, accepted up to ${accepted}${m.unit} (accepted.json)`);
      } else if (loss > tolerance) worse.push(row);
      else if (-loss > tolerance) better.push(row);
    }
  }
  return { worse, better, notes, unsure };
}

export const describe = ({ page, metric, before, after, tolerance }) => {
  const { label, unit } = METRICS[metric];
  return `${page}  ${label}: ${before}${unit} → ${after}${unit} (tolerance ${tolerance}${unit})`;
};

/** The measured pages as a Markdown table. */
export function table(pages) {
  const s = (ms) => `${(ms / 1000).toFixed(2)} s`;
  const kb = (b) => `${Math.round(b / 1024)} KB`;
  const rows = Object.entries(pages).map(
    ([page, { median: m }]) => `| \`${page}\` | ${m.score} | ${s(m.fcp)} | ${s(m.lcp)} | ${m.tbt} ms | ${m.cls} | ${s(m.si)} | ${kb(m.bytes)} | ${kb(m.jsBytes)} | ${kb(m.cssBytes)} | ${m.requests} |`,
  );
  return ["| Page | Score | FCP | LCP | TBT | CLS | Speed Index | Transferred | JS | CSS | Requests |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |", ...rows].join("\n");
}
