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

| Check                                                                                            | Result                                                                                                   |
| ------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| `pytest ./experiments` (SQLite, mock Mongo)                                                      | 29 passed                                                                                                |
| `python build/ci/reader-nginx-routing.py` (real helm + nginx)                                    | all cases pass, 17 new                                                                                   |
| `node --experimental-strip-types build/ci/reader-nginx-paths.mjs --check`                        | up to date                                                                                               |
| `npm run typecheck`, `npm run lint` (reader-next), `npm run lint` (root)                         | clean                                                                                                    |
| `npm test` (unit + architecture)                                                                 | 3083 passed, 1 failed: `legacy-css.test.ts` fails the same on the base commit (static/css drift), not ours |
| Stories `src/ui/ExperimentBar`, `src/ui/ConnectionsPanel` in English, Hebrew, dark               | 18 passed each                                                                                           |
| `npm run features:coverage -- --unknown`                                                         | no unknown IDs                                                                                           |
| `E2E_API_MODE=replay CI=1 npx playwright test e2e/experiments.spec.ts --project=desktop`         | 7 passed                                                                                                 |
| same, `--project=mobile --grep @mobile`                                                          | 1 passed                                                                                                 |
| `e2e/routing.spec.ts`, `routing-server.spec.ts`, `routing-pass-through.spec.ts` (desktop)        | 27 passed, 1 skipped (as before)                                                                         |
| `npm run build` + `node scripts/budgets/measure.mjs`                                             | CSS raw over (+7.4 kB): 2.4 kB is the bar, the rest was already on the base; re-baselined, see below     |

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
