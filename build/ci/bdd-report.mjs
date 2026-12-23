// Turn the merged BDD results into the run's summary page, and decide pass or fail.
//
//   node build/ci/bdd-report.mjs <results.json> [--expected <list.json>] [--shards <expected> --blobs <found>]
//                                [--report-url <url>]
//
// <list.json> is `playwright test --list --reporter=json`: every story there is. One that is in no machine's
// results (its machine failed before the stories began, say) is reported as not run, by name.
// <results.json> is Playwright's JSON report, merged from every shard. A story that never ran counts
// against the run just as a failure does: a green check has to mean that every story passed.
import fs from 'node:fs';

const [file, ...rest] = process.argv.slice(2);
const opt = (name) => (rest.includes(name) ? rest[rest.indexOf(name) + 1] : undefined);

const read = (path) => (path && fs.existsSync(path) ? JSON.parse(fs.readFileSync(path, 'utf8')) : { suites: [] });
const report = read(file);
const seen = new Set();
const groups = { failed: [], notRun: [], flaky: [], skipped: [], passed: [] };

const strip = (text) => (text ?? '').replace(/\u001b\[[0-9;]*m/g, '');
const cell = (text) => strip(text).replace(/\s+/g, ' ').replace(/\|/g, '\\|').replace(/</g, '&lt;').trim().slice(0, 220);

function visit(suite, feature) {
  for (const spec of suite.specs ?? []) {
    for (const test of spec.tests) {
      const key = [test.projectName, feature, spec.title, spec.line].join('|');
      if (seen.has(key)) continue;
      seen.add(key);
      const ran = test.results.filter((r) => r.status !== 'skipped' && r.status !== 'interrupted');
      const skippedOnPurpose = (test.annotations ?? []).some((a) => a.type === 'skip' || a.type === 'fixme');
      const last = ran[ran.length - 1];
      const entry = {
        title: feature && feature !== spec.title ? `${feature} › ${spec.title}` : spec.title,
        device: test.projectName.includes('mobile') ? 'phone' : 'desktop',
        seconds: test.results.reduce((sum, r) => sum + r.duration, 0) / 1000,
        error: ran.map((r) => r.errors?.[0]?.message ?? r.error?.message).find(Boolean),
        step: last?.steps?.find((s) => s.error)?.title,
      };
      if (!ran.length) groups[skippedOnPurpose ? 'skipped' : 'notRun'].push(entry);
      else if (test.status === 'unexpected') groups.failed.push(entry);
      else if (test.status === 'flaky') groups.flaky.push(entry);
      else groups.passed.push(entry);
    }
  }
  for (const child of suite.suites ?? []) visit(child, child.title.endsWith('.js') ? '' : child.title);
}
for (const suite of report.suites) visit(suite, '');
// Then the full list: anything not seen above has no result, so it lands in notRun.
if (opt('--expected') && !fs.existsSync(opt('--expected'))) throw new Error(`No story list at ${opt('--expected')}`);
for (const suite of read(opt('--expected')).suites) visit(suite, '');

const total = Object.values(groups).reduce((n, g) => n + g.length, 0);
const missing = Number(opt('--shards') ?? 0) - Number(opt('--blobs') ?? opt('--shards') ?? 0);
const ok = total > 0 && !report.errors?.length && !groups.failed.length && !groups.notRun.length && missing <= 0;

const out = [`## ${ok ? '✅' : '❌'} Behavior specs: ${groups.passed.length + groups.flaky.length} of ${total} passed`, ''];
out.push('| Passed | Failed | Not run | Passed on retry | Skipped |', '|---|---|---|---|---|');
out.push(`| ${groups.passed.length} | ${groups.failed.length} | ${groups.notRun.length} | ${groups.flaky.length} | ${groups.skipped.length} |`, '');
if (missing > 0) {
  out.push(`**${missing} of ${opt('--shards')} test machines sent no results**. Their stories are under "Not run" below. See their job logs.`, '');
}
for (const e of report.errors ?? []) out.push(`**A test machine stopped with an error:** ${cell(e.message)}`, '');
if (!total) out.push('**No story ran.** See the job logs.', '');
if (opt('--report-url')) {
  out.push(`[Download the full report](${opt('--report-url')}) with screenshots and traces: unzip it, then \`npx playwright show-report <folder>\`.`, '');
}
const table = (title, rows, note) => {
  if (!rows.length) return;
  out.push(`### ${title} (${rows.length})`, '', ...(note ? [note, ''] : []), '| Story | Device | Error |', '|---|---|---|');
  for (const r of rows) out.push(`| ${cell(r.title)}${r.step ? `<br>↳ ${cell(r.step)}` : ''} | ${r.device} | ${cell(r.error)} |`);
  out.push('');
};
table('Failed', groups.failed);
table('Passed on retry', groups.flaky, 'These failed once and then passed. Worth fixing before they start blocking people.');
if (groups.notRun.length) {
  out.push(`<details><summary>Not run, or cut off by the time limit (${groups.notRun.length})</summary>`, '');
  for (const r of groups.notRun) out.push(`- ${cell(r.title)} (${r.device})`);
  out.push('', '</details>', '');
}
const slow = [...groups.passed, ...groups.flaky, ...groups.failed].sort((a, b) => b.seconds - a.seconds).slice(0, 10);
if (slow.length) {
  out.push('<details><summary>Slowest stories</summary>', '', '| Story | Seconds |', '|---|---|');
  for (const r of slow) out.push(`| ${cell(r.title)} | ${r.seconds.toFixed(1)} |`);
  out.push('', '</details>', '');
}

const text = out.join('\n');
console.log(text);
if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, text + '\n');
process.exit(ok ? 0 : 1);
