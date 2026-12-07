# Reader experiments: build log

What was built for each phase of the Reader Experiments build plan, the checks run and their results, and what differs from the
plan. Newest phase last.

## Phase 0: routing, the active experiment, the bar, the host (branch `claude/reader-experiments-c8baf2`)

### Built

- **Reserved parameters.** `ctx` and the new `exp` share one module (`src/lib/reader/reserved-params.ts`): kept by the reader's
  search validation and the workspace address, never in a canonical, og:url, share link, reader-state snapshot or surface location.
- **Django `experiments/` app.** The `Experiment` model (Postgres; slug, bilingual texts, status, dates, owner, flags), the admin,
  `may_enter` / `visible`, `GET /api/experiments` (`?slug=` adds a row the viewer may not see listed), the kill switch key
  `READER_EXPERIMENTS_DISABLED` (seeded off), a draft sample row `sample_reading_time`. 29 tests.
- **nginx.** `$reader_page` sends a page request with the `reader_exp` cookie, `?exp=` or `/experiments` to the new reader
  (`helm-chart`), covered by `build/ci/reader-nginx-routing.py` (17 new cases).
- **Reader lib** (`src/lib/experiments/`): slug, cookie, try-link parameter, catalogue client, ejection, the ExperimentHost (SurfaceHost
  v1 + `exit`, `openFeedback`, `library.text`, `data`), `reactSlot` with a crash boundary; the `experiment-boundary` architecture rule.
- **Reader features** (`src/features/experiments/`): the active slug in the query cache (stored by the root from the cookie on every
  navigation), the active-module store, the lazy shell (catalogue poll, ejection, try-link sheet, Exit, phone pill), the slot mount,
  the side panel in the text's Resources (`with=Experiment`).
- **The bar** (`src/ui/ExperimentBar`, stories in English, Hebrew, dark), in the server's render under the header.
- **The sample experiment** `src/experiments/sample_reading_time/` (side panel: reading time of the section).
- Kill switch and Back to classic clear `reader_exp` too; a page rendered with `reader_exp` is `private, no-store`.

### Checks (all local)

| Check                                                                                     | Result                                                                                                     |
| ----------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `pytest ./experiments` (SQLite, mock Mongo)                                               | 29 passed                                                                                                  |
| `python build/ci/reader-nginx-routing.py` (real helm + nginx)                             | all cases pass, 17 new                                                                                     |
| `node --experimental-strip-types build/ci/reader-nginx-paths.mjs --check`                 | up to date                                                                                                 |
| `npm run typecheck`, `npm run lint` (reader-next), `npm run lint` (root)                  | clean                                                                                                      |
| `npm test` (unit + architecture)                                                          | 3083 passed, 1 failed: `legacy-css.test.ts` fails the same on the base commit (static/css drift), not ours |
| Stories `src/ui/ExperimentBar`, `src/ui/ConnectionsPanel` in English, Hebrew, dark        | 18 passed each                                                                                             |
| `npm run features:coverage -- --unknown`                                                  | no unknown IDs                                                                                             |
| `E2E_API_MODE=replay CI=1 npx playwright test e2e/experiments.spec.ts --project=desktop`  | 7 passed                                                                                                   |
| same, `--project=mobile --grep @mobile`                                                   | 1 passed                                                                                                   |
| `e2e/routing.spec.ts`, `routing-server.spec.ts`, `routing-pass-through.spec.ts` (desktop) | 27 passed, 1 skipped (as before)                                                                           |
| `npm run build` + `node scripts/budgets/measure.mjs`                                      | CSS raw over (+7.4 kB): 2.4 kB is the bar, the rest was already on the base; re-baselined, see below       |

### Differs from the plan

- The kill switch is read from the database with a 30 s in-process cache (`experiments/live.py`): remote config has no propagation
  between servers.
- nginx routing is tested by `build/ci/reader-nginx-routing.py`, not by e2e routing specs (the e2e suite has no nginx).
- A malformed `exp` is dropped by the router's search validation; the shell reads the address the browser loaded to say the link
  is not valid.
- Budget: the experiment bar's stylesheet is up front (the bar is in the first paint). The baseline was rewritten; it also absorbs
  about 5 kB of CSS growth already on the base commit.

### Follow-ups after the master's rulings (commits 983810b174, c155d2cd09)

- No clash on `/experiments`, `/api/experiments` (Django: only `api/experiments` in experiments/urls.py; legacy is
  `/api/profile/experiments/opt-in`), tables (`experiments_experiment` vs legacy `reader_userexperimentsettings`) or the admin
  (section now "Reader Experiments catalogue"; legacy is under Reader).
- ExperimentHost contract 1.1: `library.text` (read-only). The surface-boundary exception is narrowed to `lib/experiments/host.ts`,
  `types.ts` and the type-only import in `features/experiments/use-experiment-host.ts`.
- The side-panel slot is a lazy chunk: with no cookie and no `exp`, a page makes no `/api/experiments` request and fetches no
  experiments code (`e2e/experiments.spec.ts`, dev server, 8/8; production manifest lists no experiments chunk up front; budgets PASS).
- Cache policy: pages without `reader_exp` (none, empty, look-alike name) keep `no-cache` (unit test).
- The kill-switch flip is seen within 30 s without a reload (`experiments/tests/access_test.py`, already present).

### Review fixes (after the independent review of phase 0)

- **Ejection unmounts at once.** The shell's `eject` empties the active slug and the active module store before the notice, so
  slots unmount whether or not the reload runs; the 10-minute guard only limits the reload. e2e: the reload path and the
  guard-blocked path (`pauseWhileInside`).
- **Pause to eject under 60 s.** Poll every 30 s while active with `?slug=` (Django: `no-store`, signed in `private, no-store`);
  server cache 15 s (`experiments/live.py`); `public, max-age=60` only for the signed-out list. Tests updated.
- **No experiment code up front.** The bar and its CSS are lazy now; the server renders an inline-styled placeholder of the bar's
  token height, so there is no layout shift. `vite-plugins/chunk-modules.ts` writes the build's module map and
  `scripts/budgets/measure.mjs` fails if any experiment module other than `cookie.ts`, `slug.ts`, `param.ts`, `ExperimentArea.tsx`,
  `active-slug.ts`, `active-store.ts` is in the first load. Up front today: ExperimentArea, active-slug, cookie, param, slug (about
  12.6 kB of source before minifying). Against the baseline: JS −2351 B raw, CSS −2449 B raw (−407 B gzip). Baseline not rewritten.
- **Drafts do not leak through `?slug=`.** The `?slug=` row has no title or catalogue fields; for non-staff a draft answers
  exactly like an unknown slug; paused answers the reason only.
- **Malformed `reader_exp`** is expired by the server's response (`src/start.ts`) and by the browser, with one reload under the
  guard. Unit and e2e tests.
- **Phone bar:** full bar, pill (bottom corner) after the first scroll, tap to expand floating, collapse on scroll. Screenshots at
  phone width in English and Hebrew were checked.
- `<html data-experiment="<slug>">`; the e2e fixture experiment is `e2e/fixtures/experiments.ts`.
- The nginx `/experiments` rule moved to phase 1 (with its page); on phase 0 alone `/experiments` stays with Django's catch-all.

## Phase 1: the public page (branch `reader-experiments-phase-1`)

### Built

- **Django.** `POST /api/experiments/<slug>/enter` (signed in; upserts the enrolment, adds today to `days_entered`; 403 with the reason),
  `…/exit` (signed in; counts the exit, keeps the optional rating and comment as feedback), `…/feedback` (anyone; rate-limited per
  session and per address, 429 with Retry-After). Collections `experiment_enrollments` and `experiment_feedback` (`experiments/store.py`),
  their indexes in `ensure_indices`. The catalogue fills `enrolled`. 34 new tests.
- **Classic reader.** Experiments in the account menu (desktop and phone) and a line in account settings, while the new reader is
  available (`experiments/access.py` `page_linked`, passed as `experimentsPageLinked` in the base props).
- **Reader.** The `/experiments` route (`ExperimentsPage`, cards from `ExperimentCard`, Try through the confirmation sheet, Sign in to
  try for one that saves, Exit for the active one); Experiments in the new reader's account menu; the bar's Feedback (a form in a
  Modal, `ExperimentFeedback`); the exit prompt (thumbs up or down, a comment, or leave without answering); `startExperiment`
  (`src/features/experiments/actions.ts`) shared by the page and the try-link; the write client `src/lib/experiments/api.ts`; the
  analytics dimension (`setAnalyticsDimension`): every event carries `experiment: <slug>` while one is active.

### Checks (all local)

| Check                                                                                       | Result                                                                              |
| ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `pytest ./experiments`                                                                      | 63 passed                                                                           |
| `ruff check`, `ruff format --check` (experiments, reader/views.py, settings, database.py)   | clean                                                                               |
| `mongo_indexes_test`                                                                        | 1 failed, 9 passed: the same failure on the base commit (`webpages-expandedRefs_1`) |
| `npm run lint` (root), `npm run typecheck`, `npm run lint` (reader-next)                    | clean                                                                               |
| `npm test` (unit project)                                                                   | 2671 passed, 1 failed: `legacy-css.test.ts`, as on the base                         |
| Stories `ExperimentCard`, `ExperimentFeedback`, `ExperimentBar`, `SiteHeader`: en, he, dark | 24 passed each                                                                      |
| `npm run features:coverage -- --unknown`                                                    | no unknown IDs                                                                      |
| `e2e/experiments.spec.ts` desktop / mobile `@mobile`                                        | 11 passed / 2 passed                                                                |
| routing specs (desktop)                                                                     | 27 passed, 1 skipped                                                                |
| `reader-nginx-paths.mjs --check`                                                            | up to date                                                                          |
| `npm run build` + `scripts/budgets/measure.mjs`                                             | PASS (reader page js +2.7 kB raw, css +0.1 kB gzip)                                 |

(The phase 0 table's 3083 counted more than the unit project; no test file was removed since.)

### Differs from the plan

- The classic reader links to `/experiments` whenever the new reader is offered and not switched off, not only for its opt-in
  audience (`may_use_next` is staff-only by default and would hide the page from almost everyone).
  What it reads: `READER_OPTIN` (chart: set only in `nodejs.mode: optin`, from `reader.optin.enabled`, default true) and remote config
  `feature.reader.next.disabled`. Legacy mode: no link; optin: linked while `reader.optin.enabled` and the switch is off; reader mode: no
  classic link (no classic pages are served).
- Signed out, the exit prompt's comment is kept through `…/feedback`; a rating alone is not sent (there is no enrolment to count).
- `…/exit` and `…/feedback` also answer 413 `too_large` for an oversized body; the feedback rate limit counts valid submissions only.
- Signed-out writes need a `csrftoken`; the reader's `ensureCsrfToken` bootstraps one through allauth's session endpoint.
- The first-load module check (phase 0 review fixes) also allows `src/features/experiments/experiments-head.ts`, the `/experiments`
  route's title and description (817 B of source, strings only): TanStack's route tree holds every route's head up front.

### Review fixes (after the independent review of phases 1 and 2)

- **Return visits.** `days_entered` only grows on `POST /enter`, which the reader called only when an experiment started, so a reader
  who stayed inside through the cookie never added a day (`came_back`, `tried_14d` and Trending undercounted). The shell now enters
  again while an experiment is active and the reader is signed in, at most once per UTC day per browser and account
  (`actions.ts` `enterOncePerDay`, remembered in `localStorage` only after a 200). The same call enrols a reader who started signed
  out and signed in later, so Vote and `host.data` work for them.
- **Drafts are not detectable.** `enter`, `exit` and `feedback` answer a draft as an unknown slug (404 `unknown_experiment`) for
  anyone but staff (`views._experiment_for`); the vote and data routes do the same in phase 2.
- **`/exit` feedback.** Stored under the `/feedback` rate limit (429; the exit is still counted), refused for a draft as above, and a
  rating is kept only from a user enrolled in the experiment.
- **The feedback limit.** Per user id when signed in (an office behind one address is not capped together); per address (IPv6 by
  its /64) and session when signed out; then `EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL` (500 per window) for everyone together, as
  `reader/browser_errors.py` caps its beacons.
- **Signed-out link, new reader.** The account menu (signed out: after New Additions) and the phone menu (now outside the signed-in
  block) link to `/experiments`.
- **Analytics.** The `experiment` dimension now also goes with Simple Analytics events (`saEvent`), onto GA4 page views
  (`gtag("set", …)`) and onto Simple Analytics page views (`window.sa_metadata`, kept when `setSaMetadata` rewrites it). A full
  load's first page view can go out before the lazy shell sets it.

**Classic reader, signed out: where a link to `/experiments` could go (an open product question for the owner; nothing added).**
Every classic link today is in a signed-in branch (`static/js/Header.jsx` account menu and phone menu, `static/js/SettingsPage.jsx`).
Candidate spots, each already listing site links to a signed-out visitor:

| Spot                                | Where                                            | Note                                                                   |
| ----------------------------------- | ------------------------------------------------ | ---------------------------------------------------------------------- |
| Account menu, signed out            | `static/js/Header.jsx:93` (`LoggedOutDropdown`)  | after New Additions, as the new reader now has it; Library module only |
| Phone menu                          | `static/js/Header.jsx:631`                       | move the existing link out of the `Sefaria._uid &&` block              |
| Library sidebar, "Resources" module | `static/js/NavSidebar.jsx:338` (`Resources`)     | beside Mobile Apps, Teach with Sefaria, Visualizations, Torah Tab      |
| Sidebar footer links                | `static/js/NavSidebar.jsx:362` (`SidebarFooter`) | the About / Help / Terms row shown on most library pages               |

Each would still be gated by `Sefaria.experimentsPageLinked` (`experiments/access.py` `page_linked`), as the signed-in links are.

## Phase 2: the leaderboard, votes and saving (branch `reader-experiments-phase-2`)

### Built

- **Django.** Votes (`POST`/`DELETE /api/experiments/<slug>/vote`, enrolled viewers only), the per-user data routes
  (`/api/experiments/<slug>/data[/<key>]`: list, read, write, delete, with size, key-count and rate limits), the hourly stats
  (`experiments/stats.py` → `experiment_stats`), the catalogue's `voted`, `stats`, `new` and trending order, purge and export
  (`ending.py`, commands `purge_experiment`, `purge_retired_experiments`, `export_experiment_data`, `compute_experiment_stats`),
  account-deletion cleanup, Helm CronJobs (off by default), the second sample row `sample_saved_place` (draft).
- **Reader.** The leaderboard on `/experiments` (Trending / Most loved / Newest as `?sort=`, ranks, counts, Vote), the data store
  in the host (`host.data`: `src/lib/experiments/data.ts`), the sample experiment `sample_saved_place` (mark, go to, clear a place;
  survives reload and another browser), the ending notice.

### Checks (all local, after the rebase on the phase 0 fixes)

| Check                                                                 | Result                                                      |
| --------------------------------------------------------------------- | ----------------------------------------------------------- |
| `pytest ./experiments`                                                | 115 passed                                                  |
| `ruff check`, `ruff format --check`                                   | clean                                                       |
| `npm run lint` (root), `npm run typecheck`, `npm run lint`            | clean                                                       |
| `npm test` (unit project)                                             | 2686 passed, 1 failed: `legacy-css.test.ts`, as on the base |
| Stories ExperimentBar, ExperimentCard, ExperimentFeedback, SiteHeader | 30 passed in English, Hebrew and dark                       |
| `npm run features:coverage -- --unknown`                              | no unknown IDs                                              |
| `e2e/experiments.spec.ts` desktop / mobile `@mobile`                  | 18 passed / 3 passed                                        |
| routing specs (desktop), `reader-nginx-routing.py`, nginx paths       | 27 passed, 1 skipped; PASS; up to date                      |
| `npm run build` + budgets (with the first-load module check)          | PASS, after moving the sort names out of `leaderboard.ts`   |

### Differs from the plan

- A vote needs an enrolment; signed in but not enrolled is covered by a story, not e2e (the viewer the reader's server renders
  into the page cannot be faked from the browser).
- No Celery beat in the project: the schedule is two Helm CronJobs running management commands; an extra command purges retired
  experiments daily.
- Data values are stored as JSON text; the key limit can be exceeded by one under concurrent writes.

### Review fixes (after the independent review of phases 1 and 2)

- **Hidden counts:** non-staff get `loved_rank` (null under 20 tries) instead of `loved`; the client sorts by it. A test
  checks that two experiments with 3 and 4 votes and the same tries answer non-staff identically. Staff keep `loved`, `up`,
  `down`; the card shows "Staff: N up, M down".
- **Card:** came back as a share of those who tried; "New" when every count is hidden.
- **Drafts** answer as unknown slugs on vote and data too (enter, exit and feedback were fixed in phase 1).
- **Paused:** withdrawing a vote, reading, listing and deleting one's own data work; casting and writing stay gated.
- **Ending:** the model sets `ends_at` on retire/graduate; `purge_retired_experiments` purges the rest and then fails
  naming any retired row with no `ends_at`.
- **Account deletion** logs with `logger.exception` and re-raises, like its neighbours; new command
  `purge_experiment_user <uid>`.
- **Pending vote:** the sign-up modal returns to `/experiments?vote=<slug>`; e2e covers the vote being sent and the
  "Try it to vote" notice.
- **Staff feedback:** `GET /api/experiments/<slug>/feedback?page=N`, staff only (403 before the slug is looked at), 50 a
  page, `private, no-store`.
- **Helm:** both CronJobs have `concurrencyPolicy: Forbid`, as the neighbouring cronjob templates do.

### "Enrolled or voted counts as signed in": what is cached, and why no reader sees another's state

DECISIONS.md said the page treats an enrolled or voted viewer as signed in "because the server caches the viewer". That wording
was loose. What it means:

- **The viewer.** `useViewer()` reads the query `["user", "viewer"]` (`src/features/auth/viewer.ts`). On the reader's server it
  forwards this request's own Cookie to Django's session endpoint (only when it holds a `sessionid`) and the answer is dehydrated
  into this page. The server makes a new QueryClient per request (`getRouter()` → `makeQueryClient()`, `src/router.tsx`), so nothing
  is kept between requests or readers. In the browser the answer stays fresh for 5 minutes (`staleTime`) in that tab's QueryClient.
  "Cached" means this copy in one tab, not a cache on the server shared by readers.
- **Why the page does not rely on it alone.** That copy can say "signed out" while the session is signed in: `fetchViewer` answers
  null on any error or non-200 (a slow Django while the page was rendered), with no retry, for up to 5 minutes; or the reader
  signed in in another tab and came back (the catalogue refetches on focus, the viewer waits until stale). The catalogue's
  `enrolled` and `voted` come from `GET /api/experiments`, asked by the browser on each visit with the session cookie
  (`cache: "no-cache"`, refetched on focus), and Django sets them only for `request.user` when signed in. So a true `enrolled` or
  `voted` is proof of a signed-in session at least as fresh as the viewer, and the page shows that reader the Vote button instead
  of the sign-up dialog. It only picks what to show: the vote itself is checked by Django (401 signed out, 403 `not_enrolled`), and
  a 401 opens the sign-up dialog.

**One reader's `enrolled`/`voted` cannot be served to another.** Checked layer by layer:

1. **Django** (`experiments/views.py`). `_enrolled` and `_voted` look up `request.user` only and return an empty set when nobody is
   signed in. A signed-in answer is `private, no-store`; any `?slug=` answer is `no-store`; the only cacheable answer is the
   signed-out list (`public, max-age=60`), and every row there has `enrolled` and `voted` false. Every answer says `Vary: Cookie`.
   Test: `experiments/tests/votes_test.py::CatalogueStatsTest::test_one_readers_enrolment_and_vote_reach_only_that_reader`.
2. **Varnish** (`helm-chart/sefaria/templates/configmap/varnish-config.yaml`). `/api/experiments` is not among the API URLs whose
   cookies are stripped for caching, so it falls to `return (pass)`; Varnish would also refuse to store a `private` or `no-store`
   answer.
3. **The reader's server.** The catalogue is never fetched while rendering (the route's loader returns the interface language
   only; `fetchCatalogue` runs in the browser), so no reader's `enrolled`/`voted` is in any HTML. The viewer that is in the HTML is
   the requester's own, and a page for a signed-in reader or one with `reader_exp` is `private, no-store`
   (`src/server/cache-policy.ts`); a signed-out page holds viewer null.
4. **The browser.** Each tab has its own QueryClient; sign-in and sign-out are full page loads, which start a new one.

## Manual run against a local stack (2026-12-03, phase 2 tip)

Django (`runserver`) on Postgres 16, Mongo 4.4 and Redis in throwaway Docker containers; Mongo seeded from
`sefaria/tests/fixtures/mongo` with placeholder Genesis 1–3 text; the reader's dev server with `SEFARIA_PASS_THROUGH=1` in front;
`READER_OPTIN = True`. Passed: staff enters a draft by `?exp=`, non-staff (signed in) refused; the bar across navigation, reload and
`/texts`; feedback stored in Mongo; enrolment row written, `exits` counted; the exit prompt (rating and comment stored, Stay keeps
the experiment); a pause in the admin ejected the open page 28.9 s later (polls 30 s apart with `?slug=`); `/experiments` in English
and Hebrew at desktop and phone width; the classic account menu and settings link to `/experiments`. Found and fixed: on a phone
`/experiments` hid the site header (phase 1, `src/lib/reader/paths.ts`). Not covered: classic `/texts` and text pages crash on the
fixture data (calendars, version state), so the classic links were checked on `/settings/account`.

## Manual run 2 against a local stack (2026-12-03, after the review fixes, phase 2 tip)

The same throwaway stack (Django `runserver`, Postgres 16, Mongo 4.4 seeded as above, Redis; placeholder accounts
user1@example.com, user2@example.com, staff1@example.com). API flows by script, 31 of 31 passed:

- a draft answers 404 to non-staff on enter, exit, feedback, vote and data; staff enter it;
- vote, then withdraw, each seen from the same account's second browser;
- data saved in one browser is read and listed in another;
- feedback stored (201); signed-out `/exit` is 401; `/exit` by a signed-in reader not in the experiment stores the text
  without the rating; staff list feedback (text returned as text), non-staff 403, signed out 401;
- `compute_experiment_stats` output equals the enrolment and vote counts in Mongo for each live experiment; non-staff
  stats carry `loved_rank` and `came_back_share` and never `loved`, `up` or `down`; staff get them; counts under 10 null;
- paused (after the 15 s cache): writing data and casting a vote refused, reading data, withdrawing the vote and deleting
  data work;
- retiring sets `ends_at`; with `ends_at` 31 days back, `purge_retired_experiments` leaves no row of that slug in any of
  the five collections;
- `delete_user_account` removes the account's experiment rows; `purge_experiment_user <uid>` removes one account's rows.

In the browser (the reader's dev server with `SEFARIA_PASS_THROUGH=1`): the signed-out account menu links to
`/experiments`; cards show "Tried by 1,200 · 25% came back · 80 votes" and "New" where every count is hidden; signed-out
Vote opens sign-up with `next=/experiments?sort=loved&vote=voter`, and coming back signed in and enrolled casts the vote
and removes `vote` from the address; `?vote=` for an experiment the account has not tried shows "Try it to vote"; Start
marks the day, a reload the same day sends no `enter`, and a reload with yesterday's mark adds today to `days_entered`.
Found and fixed: the page rewrote the address to `/experiments/` (trailing slash, which the server redirects on reload);
it now writes `/experiments`, and e2e checks the path.
