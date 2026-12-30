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
const { WORKER_ACCOUNTS } = require('./e2e-tests/feature-specs/workerAccounts');

// Scenarios tagged @manual are documentation only and are never generated.
const ALWAYS_EXCLUDED = 'not @manual';

// Features whose scenarios start from a clean test account (they reset their account's history, prompts
// and saved items). With one account per worker (WORKER_ACCOUNTS, in CI) they run in parallel like the
// rest. On the shared test user they run one scenario at a time, desktop first and then mobile.
const RESETS_ACCOUNT = ['@sc-49385'].join(' or ');
const SHARED_ACCOUNT = !WORKER_ACCOUNTS;

const bdd = (device: 'desktop' | 'mobile', oneAtATime: boolean) =>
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
      ...(SHARED_ACCOUNT ? [oneAtATime ? `(${RESETS_ACCOUNT})` : `not (${RESETS_ACCOUNT})`] : []),
    ].join(' and '),
  });

export default defineConfig({
  outputDir: './e2e-tests/e2e-test-logs/bdd-results',
  globalSetup: './e2e-tests/feature-specs/global-setup.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  timeout: t(50000),
  expect: { timeout: t(10000) },
  // One retry in CI: a story that only passes on the third try is not a trustworthy gate.
  retries: process.env.CI ? 1 : 0,
  workers: WORKER_ACCOUNTS || (process.env.CI ? 2 : undefined),
  // Stops the run cleanly, so it still writes its report, with what didn't get to run listed. (A CI step
  // timeout kills Playwright, and the report with it.) 0: no limit.
  globalTimeout: Number(process.env.BDD_TIME_LIMIT_SECONDS || 0) * 1000,
  // A shard writes a blob; build/ci/bdd-report.mjs's job merges them into one report.
  reporter: process.env.BDD_SHARD
    ? [['github'], ['blob']]
    : process.env.CI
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
      testDir: bdd('desktop', false),
      use: { ...devices['Desktop Chrome'] },
    },
    {
      // Sefaria's mobile chrome mounts below 843px; tag a scenario @mobile to run it here.
      name: 'chrome-bdd-mobile',
      testDir: bdd('mobile', false),
      use: { ...devices['Pixel 5'] },
    },
    ...(SHARED_ACCOUNT
      ? [
          {
            name: 'chrome-bdd-one-at-a-time',
            testDir: bdd('desktop', true),
            use: { ...devices['Desktop Chrome'] },
            fullyParallel: false,
            workers: 1,
          },
          {
            name: 'chrome-bdd-mobile-one-at-a-time',
            testDir: bdd('mobile', true),
            use: { ...devices['Pixel 5'] },
            fullyParallel: false,
            workers: 1,
            dependencies: ['chrome-bdd-one-at-a-time'],
          },
        ]
      : []),
  ],
});
