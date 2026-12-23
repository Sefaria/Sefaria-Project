// Logs in the accounts the BDD stories use, once, before any worker starts. With an account per worker
// (workerAccounts.ts) those are the only ones; otherwise the suite's own global setup does it.
import fs from 'fs';
import path from 'path';
import type { FullConfig } from '@playwright/test';
import suiteSetup, { loginAndCaptureState, stampVariant } from '../global-setup';
import { WORKER_ACCOUNTS, workerAccount, workerProfiles } from './workerAccounts';

declare const process: { env: { [key: string]: string | undefined } };

export default async function globalSetup(config: FullConfig) {
  if (!WORKER_ACCOUNTS) return suiteSetup(config);
  const baseURL = process.env.SANDBOX_URL;
  if (!baseURL) throw new Error('PLAYWRIGHT_WORKER_ACCOUNTS needs SANDBOX_URL: a site that has those accounts');
  await Promise.all(
    Array.from({ length: WORKER_ACCOUNTS }, async (_, index) => {
      const state = await loginAndCaptureState(baseURL, workerAccount(index));
      if (!state.cookies.some((c: any) => c.name === 'sessionid' && c.value)) {
        throw new Error(`Logging in ${workerAccount(index).email} gave no session cookie`);
      }
      for (const profile of workerProfiles(index)) {
        fs.writeFileSync(path.join(__dirname, '..', profile.file), JSON.stringify(stampVariant(state, profile)));
      }
    })
  );
  console.log(`[bdd-setup] Logged in ${WORKER_ACCOUNTS} worker accounts on ${baseURL}`);
}
