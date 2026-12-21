// Developer Settings layout checks against staging. The specs are named *.staging.ts, so the repo's main config never
// picks them up; only this config runs them. They sign in as the staff developer account the behaviour specs use
// (PLAYWRIGHT_DEV_USER_EMAIL / PLAYWRIGHT_DEV_USER_PASSWORD: confirmed email, developer profile), make one project
// with a key, and delete it at the end.
//
//   PLAYWRIGHT_DEV_USER_EMAIL=… PLAYWRIGHT_DEV_USER_PASSWORD=… \
//     npx playwright test -c e2e-tests/developer-settings/staging/playwright.staging.config.ts
import { defineConfig, devices } from '@playwright/test';
import path from 'path';

const EN = process.env.STAGING_URL || 'https://www.sefariastaging.org';
const HE = process.env.STAGING_URL_IL || 'https://www.sefariastaging-il.org';
for (const url of [EN, HE]) {
  const { protocol, hostname } = new URL(url);
  if (
    protocol !== 'https:' ||
    !/^(www\.)?(sefariastaging(-il)?\.org|[a-z0-9-]+\.cauldron\.sefaria(-il)?\.org)$/.test(hostname)
  ) {
    throw new Error(`${url} is not staging or a dev cauldron; refusing`);
  }
}
process.env.STAGING_URL = EN;
process.env.STAGING_URL_IL = HE;

export default defineConfig({
  testDir: __dirname,
  testMatch: /.*\.staging\.ts$/,
  workers: 1,
  retries: 0,
  timeout: 180_000,
  reporter: [['list']],
  outputDir: path.join(__dirname, '../../e2e-test-logs/developer-settings-staging'),
  use: {
    ...devices['Desktop Chrome'],
    baseURL: EN,
    trace: 'off',
  },
});
