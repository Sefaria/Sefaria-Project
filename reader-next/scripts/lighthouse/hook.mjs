// The Claude Code Stop hook's work (.claude/hooks/reader-lighthouse.sh starts it): when a turn that changed the reader ends, measure
// three pages and hand the agent a message if one got worse than scripts/lighthouse/baseline.json.
//
// Exit codes, as Claude Code reads them from a Stop hook: 2 = stderr goes to the agent, which carries on; 0 = the turn ends, and a
// JSON object on stdout with `systemMessage` is shown to the user. Everything that goes wrong here ends in 0: a check that cannot run
// says so in one line and holds nobody up.
//
// It measures only when the files that make the build changed since the last state it measured. The state file (git-ignored) holds
// that content hash, each file's own hash as of the last good run (to name what changed since) and nothing else, so a degradation is
// reported once per state of the files. After a report the agent's next stop has `stop_hook_active` set and passes at once; whatever
// the agent changed is measured when the following turn ends.
//
// It runs only in a checkout of the reader-next branch itself: other branches, and a detached HEAD, are left alone.
//
// READER_LIGHTHOUSE_HOOK=0 switches it off. READER_LIGHTHOUSE_HOOK_BUDGET=<seconds> changes how long it may take (default 300).
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { compare, describe } from "./compare.mjs";
import { measure, readBaseline, stopAll } from "./measure.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "../..");
const STATE = join(ROOT, "node_modules/.cache/reader-lighthouse/state.json");
export const HOOK_PAGES = ["/Genesis.1", "/Genesis.1.3?with=all", "/texts"];

/** What a page load depends on: the client, its public files, the server and the build's configuration. */
const INPUTS = ["src", "public", "server", "vendor", "vite-plugins", "vite.config.ts", "tsconfig.json", "package.json", "package-lock.json"];
/** Files in those folders that no build contains. */
const NOT_BUILT = /\.(?:test|stories)\.[jt]sx?$|\.md$/;

const git = (...args) => execFileSync("git", args, { cwd: ROOT, encoding: "utf8", maxBuffer: 64 << 20, stdio: ["ignore", "pipe", "ignore"] });

/** Every input file with its content's hash, tracked or not (ignored files left out). */
export function inputHashes() {
  const names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ...INPUTS).split("\0");
  const files = [...new Set(names)].filter((f) => f && !NOT_BUILT.test(f) && existsSync(join(ROOT, f))).sort();
  return Object.fromEntries(files.map((f) => [f, createHash("sha1").update(readFileSync(join(ROOT, f))).digest("hex")]));
}

export const hashOf = (files) => createHash("sha1").update(JSON.stringify(Object.entries(files).sort())).digest("hex");

/** The files added, removed or edited between two sets of hashes. */
export const changedFiles = (before, after) => [...new Set([...Object.keys(before), ...Object.keys(after)])].filter((f) => before[f] !== after[f]).sort();

/**
 * For a checkout this hook has never measured: does it differ from the branch it was cut from? If not there is nothing of the agent's
 * to measure, and someone working on another part of the repository is not kept waiting for a build.
 */
function differsFromUpstream() {
  for (const branch of ["origin/reader-next", "origin/master"]) {
    let base;
    try {
      base = git("merge-base", "HEAD", branch).trim();
    } catch {
      continue; // this clone does not have that branch
    }
    const changed = git("diff", "--name-only", "--relative", base, "--", ...INPUTS).split("\n");
    const untracked = git("ls-files", "--others", "--exclude-standard", "--", ...INPUTS).split("\n");
    if (![...changed, ...untracked].some((f) => f && !NOT_BUILT.test(f))) return false;
  }
  return true;
}

const readState = () => {
  try {
    return JSON.parse(readFileSync(STATE, "utf8"));
  } catch {
    return null;
  }
};
function writeState(state) {
  mkdirSync(dirname(STATE), { recursive: true });
  writeFileSync(STATE, JSON.stringify(state));
}

const list = (files, max = 20) => files.slice(0, max).map((f) => `  reader-next/${f}`).join("\n") + (files.length > max ? `\n  and ${files.length - max} more` : "");

/**
 * One run per page settles it when nothing got worse beyond its tolerance and the machine was quiet enough to say so. Otherwise all
 * three are run and their median decides, so neither one noisy run nor one busy moment gives the verdict.
 */
export const settled = (baseline) => (soFar) => {
  const { worse, unsure } = compare(baseline, soFar);
  return !worse.length && !unsure;
};

/** What the agent is told. Claude Code ignores exit code 2 when stderr holds "No such file" or "can't open", so no tool output goes in here. */
export function message(worse, files) {
  return [
    "Reader Lighthouse check: this turn's changes made the reader slower to load than scripts/lighthouse/baseline.json allows.",
    "",
    ...worse.map((w) => `  ${describe(w)}`),
    "",
    `Files changed since the last good run:\n${list(files)}`,
    "",
    "Find which change caused it and fix it, or tell the user why the cost is worth it. To measure again, in reader-next/:",
    "  node scripts/lighthouse/measure.mjs",
    "Do not rewrite the baseline to make this pass unless the user agrees. This state of the files is reported once.",
  ].join("\n");
}

/** Shown to the user; the turn ends. */
function pass(note) {
  if (note) console.log(JSON.stringify({ systemMessage: `Reader Lighthouse check: ${note}` }));
  return 0;
}

/** Is this the branch the check is for? ("" is a detached HEAD.) */
export const runsOn = (branch) => branch === "reader-next";

async function main() {
  if (process.env.READER_LIGHTHOUSE_HOOK === "0") return 0;
  const input = JSON.parse(readFileSync(0, "utf8") || "{}");
  if (input.stop_hook_active) return 0;
  if (!runsOn(git("branch", "--show-current").trim())) return 0;

  const files = inputHashes();
  const hash = hashOf(files);
  const state = readState();
  if (state ? state.hash === hash : !differsFromUpstream()) {
    if (!state) writeState({ hash, good: files });
    return 0;
  }
  // Written before measuring, so a state that cannot be measured is not tried again at every stop
  const good = state?.good ?? null;
  writeState({ hash, good });
  if (good && hashOf(good) === hash) return 0; // back to files already found good (a slow change was undone)

  if (!existsSync(join(ROOT, "node_modules/vite"))) return pass("skipped, reader-next's packages are not installed (npm ci).");
  const budget = Number(process.env.READER_LIGHTHOUSE_HOOK_BUDGET) || 300;
  let timer;
  try {
    const baseline = readBaseline();
    const summary = await Promise.race([
      measure({ pages: HOOK_PAGES, enough: settled(baseline) }),
      new Promise((_, reject) => (timer = setTimeout(() => reject(new Error(`it took longer than ${budget} s`)), budget * 1000))),
    ]);
    const { worse, notes } = compare(baseline, summary);
    if (!worse.length) {
      writeState({ hash, good: files });
      const runs = summary.pages[HOOK_PAGES[0]].runs.length;
      const scores = HOOK_PAGES.map((p) => `${p} ${summary.pages[p].median.score}`).join(", ");
      return pass([`no page got slower (scores: ${scores}; ${runs === 1 ? "one run each" : `median of ${runs} runs`}).`, ...notes.map((n) => `Note: ${n}.`)].join(" "));
    }
    console.error(message(worse, good ? changedFiles(good, files) : branchFiles()));
    return 2;
  } finally {
    clearTimeout(timer);
  }
}

/** With no good run on record: what this branch changed. */
function branchFiles() {
  for (const branch of ["origin/reader-next", "origin/master"]) {
    try {
      const base = git("merge-base", "HEAD", branch).trim();
      return git("diff", "--name-only", "--relative", base, "--", ...INPUTS).split("\n").filter((f) => f && !NOT_BUILT.test(f));
    } catch {
      continue;
    }
  }
  return [];
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const end = (code) => stopAll().then(() => process.exit(code));
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(signal, () => void end(0));
  main().then(end, (e) => {
    pass(`could not run, so nothing was compared: ${e.message.split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 2).join(" ").slice(0, 300)}`);
    return end(0);
  });
}
