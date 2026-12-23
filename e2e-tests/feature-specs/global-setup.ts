// Logs in the accounts the BDD stories use, once, before any worker starts. With an account per worker
// (workerAccounts.ts) those are the only ones; otherwise the suite's own global setup does it.
import fs from 'fs';
import path from 'path';
import type { FullConfig } from '@playwright/test';
import suiteSetup, { loginAndCaptureState, loginAndCaptureStateIL, stampVariant } from '../global-setup';
import { LANGUAGES } from '../globals';
import { WORKER_ACCOUNTS, workerProfiles } from './workerAccounts';

declare const process: { env: { [key: string]: string | undefined } };

export default async function globalSetup(config: FullConfig) {
  if (!WORKER_ACCOUNTS) return suiteSetup(config);
  const { SANDBOX_URL: site, SANDBOX_URL_IL: hebrewSite } = process.env;
  if (!site || !hebrewSite) {
    throw new Error('PLAYWRIGHT_WORKER_ACCOUNTS needs SANDBOX_URL and SANDBOX_URL_IL: a site that has those accounts');
  }
  await Promise.all(
    workerProfiles().map(async (profile) => {
      const logIn = () =>
        profile.lang === LANGUAGES.HE
          ? loginAndCaptureStateIL(hebrewSite, profile.user)
          : loginAndCaptureState(site, profile.user);
      // Tried twice, as stories are: one slow page here would cost every story of this machine.
      const state = await logIn().catch((error) => {
        console.warn(`[bdd-setup] ${profile.user.email}: ${error.message}\nTrying once more.`);
        return logIn();
      });
      if (!state.cookies.some((c: any) => c.name === 'sessionid' && c.value)) {
        throw new Error(`Logging in ${profile.user.email} gave no session cookie`);
      }
      fs.writeFileSync(path.join(__dirname, '..', profile.file), JSON.stringify(stampVariant(state, profile)));
    })
  );
  console.log(`[bdd-setup] Logged in ${WORKER_ACCOUNTS} English and ${WORKER_ACCOUNTS} Hebrew accounts on ${site}`);
}
