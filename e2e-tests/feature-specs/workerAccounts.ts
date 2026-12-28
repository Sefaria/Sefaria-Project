// One test account per parallel worker, so stories that change their account (reading history,
// settings, saved items) can run beside each other.
//
// On only where the site under test has the accounts: PLAYWRIGHT_WORKER_ACCOUNTS=<n>, which
// build/ci/start-e2e-app.sh reads too and creates e2e-worker-0@example.com ... for, each with a Hebrew
// twin (e2e-worker-0-he@example.com): a logged-in reader is sent to the domain of the language saved in
// their account, so one account can't serve both. Unset (a run
// against staging or a cauldron), every logged-in story uses the suite's shared test user and those
// stories run one at a time (see playwright.bdd.config.ts).
import { AUTH_PATHS, LANGUAGES, testUser } from '../globals';

declare const process: { env: { [key: string]: string | undefined } };

export type Account = { email: string; password: string };

export const WORKER_ACCOUNTS = Number(process.env.PLAYWRIGHT_WORKER_ACCOUNTS || 0);

export const workerAccount = (index: number, lang: string = LANGUAGES.EN): Account => ({
  email: `e2e-worker-${index}${lang === LANGUAGES.HE ? '-he' : ''}@example.com`,
  password: process.env.PLAYWRIGHT_USER_PASSWORD ?? '',
});

const authFile = (index: number, lang: string) => `auth_${lang}_worker_${index}.json`;

/** Every saved session to make: each worker's English and Hebrew accounts, as goToPageWithUser takes them. */
export const workerProfiles = () =>
  Array.from({ length: WORKER_ACCOUNTS }, (_, index) =>
    [LANGUAGES.EN, LANGUAGES.HE].map((lang) => ({
      file: authFile(index, lang),
      lang,
      user: workerAccount(index, lang),
    }))
  ).flat();

/** The account a story run by this worker logs in with, and its saved session for an interface language. */
export function accountFor(parallelIndex: number) {
  if (!WORKER_ACCOUNTS) {
    return {
      credentials: testUser as Account,
      profile: (lang: string) => ({
        file: lang === LANGUAGES.HE ? AUTH_PATHS.heUserFile : AUTH_PATHS.enUserFile,
        lang,
      }),
    };
  }
  if (parallelIndex >= WORKER_ACCOUNTS) {
    throw new Error(`Worker ${parallelIndex} has no account: PLAYWRIGHT_WORKER_ACCOUNTS is ${WORKER_ACCOUNTS}`);
  }
  return {
    credentials: workerAccount(parallelIndex),
    profile: (lang: string) => ({ file: authFile(parallelIndex, lang), lang }),
  };
}
