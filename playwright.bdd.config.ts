/**
 * Behavior-driven (BDD) story tests: Product's Gherkin `.feature` files, run by playwright-bdd.
 *
 * Separate from playwright.config.ts on purpose: its own projects, its own outputDir, and a
 * generation step (`bddgen`) that must run first. Always run it through npm:
 *
 *   npm run test:bdd          # bddgen, then playwright test with this config
 *   npm run bddgen            # generate only (prints snippets for any missing steps)
 *
 * Layout and process: e2e-tests/feature-specs/README.md
 */
import { defineConfig, devices } from '@playwright/test';
import { defineBddConfig } from 'playwright-bdd';

// Same env handling as playwright.config.ts: outside CI, e2e-tests/.env is loaded.
if (!process.env.CI) {
  const env = require('dotenv').config({ path: './e2e-tests/.env' }).parsed;
  process.env = { ...process.env, ...env };
}

// Required after the env is loaded: these modules read process.env at import time.
const { t } = require('./e2e-tests/globals');
const { MODULE_URLS } = require('./e2e-tests/constants');

// Scenarios tagged @manual are documentation only and are never generated.
const ALWAYS_EXCLUDED = 'not @manual';

// Features whose scenarios can't overlap, because each one resets data they share (the test
// account's history, say). List the feature's tag here, e.g. '@sc-12345'. Their projects have
// `workers: 1`, so a project's scenarios never overlap, and desktop and mobile never overlap each
// other: in CI the whole run has one worker, elsewhere mobile waits for desktop.
const ONE_AT_A_TIME: string[] = ['@sc-49385'];
const ONE_AT_A_TIME_TAGS = `(${ONE_AT_A_TIME.join(' or ')})`;

const bdd = (device: 'desktop' | 'mobile', oneAtATime = false) =>
  defineBddConfig({
    features: 'e2e-tests/feature-specs/features/**/*.feature',
    steps: 'e2e-tests/feature-specs/steps/**/*.ts',
    outputDir: `.features-gen/${device}${oneAtATime ? '-one-at-a-time' : ''}`,
    // A feature line with no step definition fails generation and prints a ready-to-paste
    // snippet. That is the "red" state an engineer starts from (see feature-specs/README.md).
    missingSteps: 'fail-on-gen',
    tags: [
      ALWAYS_EXCLUDED,
      device === 'mobile' ? '@mobile' : 'not @mobile',
      ...(ONE_AT_A_TIME.length ? [oneAtATime ? ONE_AT_A_TIME_TAGS : `not ${ONE_AT_A_TIME_TAGS}`] : []),
    ].join(' and '),
  });

const oneAtATimeProjects = () => [
  {
    name: 'chrome-bdd-one-at-a-time',
    testDir: bdd('desktop', true),
    use: { ...devices['Desktop Chrome'] },
    workers: 1,
  },
  {
    name: 'chrome-bdd-mobile-one-at-a-time',
    testDir: bdd('mobile', true),
    use: { ...devices['Pixel 5'] },
    workers: 1,
    // Not in CI: a dependency runs in full in every shard, which would undo the sharding.
    dependencies: process.env.CI ? [] : ['chrome-bdd-one-at-a-time'],
  },
];

export default defineConfig({
  outputDir: './e2e-tests/e2e-test-logs/bdd-results',
  globalSetup: './e2e-tests/global-setup.ts',
  // Also what lets --shard split one feature's scenarios; without it a feature is never split.
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  timeout: t(50000),
  expect: { timeout: t(10000) },
  // One retry in CI: a story that only passes on the third try is not a trustworthy gate.
  retries: process.env.CI ? 1 : 0,
  // Keep this at 1: CI gets its parallelism from shards (e2e-job in continuous.yaml), each with its
  // own database, and one worker is what keeps ONE_AT_A_TIME features from overlapping there.
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI
    ? [['github'], ['html', { outputFolder: 'playwright-report-bdd', open: 'never' }]]
    : [['list', { printSteps: true }]],
  use: {
    baseURL: MODULE_URLS.EN.LIBRARY,
    locale: 'en-US',
    timezoneId: 'America/New_York',
    extraHTTPHeaders: { 'Accept-Language': 'en-US,en;q=0.9' },
    screenshot: 'only-on-failure',
    trace: 'on-first-retry',
  },
  projects: [
    {
      name: 'chrome-bdd',
      testDir: bdd('desktop'),
      use: { ...devices['Desktop Chrome'] },
    },
    {
      // Sefaria's mobile chrome mounts below 843px; tag a scenario @mobile to run it here.
      name: 'chrome-bdd-mobile',
      testDir: bdd('mobile'),
      use: { ...devices['Pixel 5'] },
    },
    ...(ONE_AT_A_TIME.length ? oneAtATimeProjects() : []),
  ],
});
