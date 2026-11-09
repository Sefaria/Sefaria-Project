# reader-next: review and plan before merging to master

Written by Fable on 2026-11-11 for the owner, to hand to Opus. It reviews the work on branch `reader-next` (waves 0–4, HEAD
`e0e8a0d39b`, PR [Sefaria/Sefaria-Project#3788](https://github.com/Sefaria/Sefaria-Project/pull/3788), draft) and lists what to do
before it merges into `master`.

## 1. Verdict

**The application work is in good shape; the branch is not ready to merge.** Nothing found is a defect in the legacy site: with the
chart in `legacy` mode the Django changes are near-inert and the rendered chart and nginx config are identical to master's. The
blockers are about what the merge would put into a public repo and what CI has never checked:

1. The repo's standard gates have never run on this branch (the PR is a draft): Sandbox Deploy, PyTest, legacy Playwright, Jest and
   all four linters. Linting will fail as soon as they do.
2. 85% of the diff is recorded API data, screenshots and internal working documents that should not land in a public `master`.
3. After the merge, nothing tests `reader-next/` on master: its workflow triggers only on the branch `reader-next`.

There is also a set of fixes that should go in before the merge (section 4), and a separate set that gates **turning the opt-in on**
in any environment but not the merge (section 5).

### How the work was done, and what that means for you

- Each lane had an independent reviewer. In wave 4 the reviewers sent back 3 of 5 lanes with a real must-fix (a production rate
  limit keyed on the gateway's address; a CI budget failure; a stale-cookie gap), and approved the other two with nits that also
  needed fixing. So single-pass output was often wrong in ways only a second reader caught. Keep the reviewer step for every task below.
- Lanes repeatedly edited files outside their assigned lists, and several tests were loosened to get green (section 6, T-3). Each
  case was reviewed, but treat "the gate is green" as weaker evidence than it sounds.
- Two Linux-only CI failures were carried across pushes before being fixed. Three reviewers here found things four waves of
  parity-focused work never looked at (repo hygiene, lint, CI on master). The earlier plans had no "is this fit to merge" lane.

## 2. Rules for this work

- Work only in `/Users/akiva/Sefaria/dev/Sefaria-Project-reader-next` (branch `reader-next`) or worktrees cut from it. Everything
  lands on `reader-next`; no other PRs. Read `/Users/akiva/Sefaria/dev/rn-shared/LANE_RULES.md` first: it still binds.
- **Do not edit Voices code** (pages, host logic, nginx server block). Behaviour legacy already has that reaches Voices is matched
  (DECISIONS.md, 2026-11-10).
- Do not push, mark the PR ready, upload release assets, or change any cluster without the owner's yes for that action.
- Every fix: reproduce with a failing test, fix, break it once to see the test fail. Independent reviewer per task group. Full gate
  before each push: `quick-gate.sh`, full Playwright in replay mode (`E2E_API_MODE=replay CI=1`), `npm run test:e2e:prod`,
  `node scripts/budgets/measure.mjs`, `pytest-gate.sh` for Django changes, helm in three modes plus `build/ci/reader-nginx-routing.py`.
  Space Playwright base ports at least 30 apart (the scripts also use base+12 and base+20).
- Evidence for every finding below, with file:line and commands, is in `/Users/akiva/Sefaria/dev/rn-shared/reports/`:
  `premaster-django.md`, `premaster-infra.md`, `premaster-client.md`. Read the relevant section before starting a task.

## 3. Blockers: before the PR leaves draft

| ID | Task | Done when |
|---|---|---|
| **M-1** | **Lint.** With CI's pinned Ruff (`uvx ruff@0.17.0`): `ruff check .` has 3 errors (`Q003`, auto-fixable) and `ruff format --check .` wants 15 files reformatted (one is `reader/tests/password_reset_confirm_view_test.py`; most are `reader-next/docs/features/tools/*.py`). Prettier rejects 4 Markdown files under `reader-next/`. Fix them; then run the root `npm run lint` (ESLint, Prettier, Stylelint, Ruff) on the whole tree. | `npm run lint` and `npm run lint:py` exit 0 at the repo root. |
| **M-2** | **Remove recorded data from the tree.** `reader-next/fixtures` is 1,068,984 lines (36 MB, 345 files of pretty-printed API answers) with 897 distinct sheet-owner names and third-party email addresses. 27 source files read it (stories, unit tests). Keep a small scrubbed subset in the repo (names and emails replaced, minified; aim under 2 MB) and move the rest to the release-asset mechanism the e2e cassette already uses (`scripts/cassette/bundle.mjs`, pinned by a lock file). Scan the cassette bundle for the same names and emails. | No real third-party names or emails under `reader-next/`; stories and unit tests pass offline; the diff against master is under ~250k lines. |
| **M-3** | **Remove screenshots.** 169 PNGs (17.8 MB) are committed: 108 in `reader-next/docs/parity/` (which `reader-next/.gitignore` already says is never committed), 31 in `docs/reference`, 25 in `docs/compare`. Delete them from the tree (keep the 5 real assets under `reader-next/public/`), and make `.gitignore` actually cover the three folders. | `git ls-files 'reader-next/docs/**/*.png'` is empty. |
| **M-4** | **Internal material** (owner decides what stays: section 7, Q1). Found: `/Users/akiva/...` paths in 12 files (incl. a code default in `reader-next/docs/features/tools/build.py:22`), 373 links into the Sefaria Slack, staff names and one staff email, agent-orchestration docs (`PARALLEL_PLAN.md`, `HANDOFF.md`, `SETUP.md`, `docs/reader-future/claude-tag/`, `reader-next/.claude/launch.json`), a GCP project id, a Cloudflare account id, and ~140 code comments citing "wave 4", "lane d-shell", "review nit 3". No secrets were found. Default: move planning and agent-process docs out of the repo (to the wiki), strip local paths and Slack links from what stays, rewrite the process comments to say what the code does. | `grep -rn '/Users/akiva\|sefaria.slack.com' reader-next docs` is empty; no doc in the tree is addressed to an AI agent. |
| **M-5** | **CI on master.** `reader-next-client.yaml` triggers only on `branches: [reader-next]` (push and pull_request); `reader-next-exits.yaml`'s cron checks out the branch `reader-next`. Make both work from master: trigger on PRs and pushes to `master` filtered to the existing `paths:` list, cron on the default branch. Keep the path filter so contributors who never touch the reader never wait on a 23-minute e2e job. | A PR to master that touches `reader-next/` runs checks, budgets, e2e; one that doesn't, doesn't. |
| **M-6** | **Run the real gates.** After M-1…M-5: merge `origin/master` into `reader-next` (6 commits, no conflicts today), then, with the owner's yes, mark the PR ready so Sandbox Deploy, PyTest, legacy Playwright, Jest and Linting run. 35 Python files and 3 migrations have never run in CI; `sefaria/helper/tests/topic_test.py` (changed) cannot run locally at all (needs library data). Known pre-existing PyTest failures are listed in the summary of earlier work (strapi_cache_test, topic_test min_sources, lexicon bible_lookup, text_test TestModifyVersion): prove any failure is on master too before dismissing it. A red `continuous-branch-protection` after a queue eviction is a false failure: `gh run rerun --failed`. | Every required check green, or each red one shown to fail identically on master. |

## 4. Fix before the merge

Group these into file-disjoint lanes as before (suggested lanes in brackets).

**Server and security [lane: server]**
- **M-7** `readSegmentHistory` (`reader-next/src/lib/activity/segment-history.ts:198-205`) builds an internal-origin path from an
  unchecked `ref`: `ref="../../x"` survives `encodeURIComponent` per segment, so the server fetches another Django path with the
  visitor's cookie. Four `/_serverFn` endpoints have identity "validators" (types only). Give every server function a real runtime
  validator (reject `.`/`..` segments, bound lengths, enumerate `lang`), with tests.
- **M-8** `lib/html/sanitize.ts` keeps `href="/\evil.org"` when no `baseUrl` is passed (browsers read it as `//evil.org`). Reject
  backslash and protocol-relative forms everywhere a link or redirect target is accepted (the house review rules call this blocking).
- **M-9** `npm audit --omit=dev` still shows 4 high (js-yaml via `@hey-api/openapi-ts`, which stays in the runtime image). Fix with
  the smallest lockfile change, or move the generator out of the production dependency graph.

**Django [lane: django]**
- **M-10** Password reset "Request New Link" (`sefaria/views.py`, `CustomPasswordResetConfirmView`): a new email now goes only to
  the holder of a genuine expired token, at most 3 an hour; an already-used or otherwise invalid link gets `200 {}` and no email,
  while the page says it was sent. This is deliberate hardening, but it changes the live site for everyone on the first production
  deploy. Verify the **legacy** page's resend still works for a genuinely expired link (it must still carry the proof the new code
  needs), and get the owner's decision on the used-link case (section 7, Q3).
- **M-11** Varnish hashes `/api/related` on URL only, but the answer for `?with_links=0&sheets=count` now depends on the host: a
  Voices-host request can fill the Library reader's cache entry with the full legacy answer. Make the answer independent of host
  for that parameter set (preferred: it is our new parameter), without editing Voices code or the Voices nginx block.
- **M-12** In `invalidate_ref` (`sefaria/system/varnish/wrapper.py`) the new purge loop runs before the existing bans inside one
  `graceful_exception`: an exception there skips the legacy bans. Run the existing bans first, or guard the new loop separately.
- **M-13** Update `agent_docs` (AGENTS.md requires it in the same PR; do not bump `.stamp`): middleware, `ensure_indices`, Varnish
  invalidation, reader views, topic helper, remote-config keys, routing. About seven pages; list in `premaster-django.md` D5.
- **M-14** Record in DECISIONS.md, or gate, the three additive changes that reach the Voices host: `pools` on
  `/api/v2/topics/<slug>`, the resend change, four new shared routes (section 7, Q2).

**CI and chart [lane: infra]**
- **M-15** `continuous.yaml` job `images`, line ~53: `git diff --name-only $range | grep -q '^reader-next/'` under `pipefail` is a
  SIGPIPE race; when it fires the reader image is silently not built (reproduced 3 of 3 locally). Capture the diff to a variable
  or use `grep -c`.
- **M-16** `reader-next/docs/DEPLOYMENT.md`: kill-switch lever 1 names `feature.reader.optin.enabled`, which nothing reads; the code
  reads `feature.reader.next.disabled`. It also omits that a remote-config save reaches only the pod that saved it, so web pods must
  be restarted, and it names a variable that does not exist (`$page_upstream`; it is `$reader_page`).
- **M-17** An unknown `nodejs.mode` (a typo such as `opt-in`) silently renders legacy. Make the chart `fail` on any value other than
  `legacy`, `reader`, `optin`.
- **M-18** `.dockerignore`: the web and node images grow ~68 MB because `COPY . /app/` now includes `reader-next/`; the reader's own
  build context includes `fixtures/`, `docs/`, `e2e/` (~55 MB). Exclude them. (Much of this disappears with M-2 and M-3.)
- **M-19** Make `Reader nginx paths are current` robust for everyone else: a stale `_reader-django-paths.tpl` on master would fail
  Helm lint for any contributor who touches `helm-chart/`. Either make the check required, or have Helm lint not depend on it.

**Tests and tooling [lane: tests]**
- **M-20** A cassette miss in replay answers 504 and is only logged; nothing fails. The current green CI run has one
  (`GET /api/texts/translations/he`), and `e2e/translations.spec.ts:140-148` passes *because* of it. Add a `globalTeardown` that
  fails unless the misses equal an explicit allowlist; stub that test's failure with `page.route`; use `fetch --strict` for PRs too
  (today a PR that cannot fetch the bundle silently records from live sefaria.org).
- **M-21** No ESLint or Prettier covers `reader-next/` (root globs are `static/js/**`); 43 `eslint-disable
  react-hooks/exhaustive-deps` comments refer to a rule that never runs. Add ESLint with `react-hooks` to `reader-next` and its CI
  `checks` job; fix or justify what it finds (the 16 suppressed dependency arrays in `TextColumn.tsx` are the risky ones).
- **M-22** CI never runs: the `mobile` Playwright project, the 10 signed-in tests (env-gated off), and all but 13 tests against the
  production build. Add the mobile project and the signed-in stand-in server to CI, or record in the README exactly what is not
  covered and why.
- **M-23** Atlas honesty: 4 features are marked `done` while their note states a gap; 2 `todo` notes are stale; the L1 gate "no
  `todo` in rendered areas" fails as written (19 `todo`). Correct the statuses; restate the gate or close the items.

**Docs for a human maintainer [lane: docs, after M-4]**
- **M-24** `reader-next/README.md` is stale and wrong in places (says e2e hits the live API; 941 features; points to a 14-line
  `PROGRESS.md`). Rewrite it for a developer who was not here: run, test, cassette, budgets, architecture rules, how to add a
  route (including the hand-kept page-kind CSS map and `e2e/ssr-styles.spec.ts` route list). Add CONTRIBUTING notes.
- **M-25** Delete the 71 one-off `apply_*.py` atlas scripts (their effect is already in `features.json`) and stop committing the
  generated 1.36 MB `FEATURES.md` (build it in CI or on demand). Add licence files for `Cardo-Regular.ttf` and
  `NotoColorEmoji-flags.ttf`, and the `GNU-GPL` file Taamey Frank's `LICENSE.txt` points to.

## 5. Before turning the opt-in on anywhere (not merge blockers)

These do not block the merge, because production stays in `legacy` mode. They block `nodejs.mode: optin` on staging and beyond.

- **O-1** The reader Rollout has no `prePromotionAnalysis` but reads from the *new* stack's Varnish (`varnish-<env>-<revision>`): on
  every deploy, opted-in visitors are moved to an unready, ungated web release and get the reader's 503. Gate it like the other
  tiers, or point it at the active service.
- **O-2** No pipeline builds or pins a reader image for an environment: `release-prepare.sh` builds web/node/asset only,
  `deploy-static.yaml` bumps only those three tags, and the chart default is the dev-project registry. `sha-<short>` tags are
  treated as immutable but a workflow re-run overwrites them; pin by digest. Pin the `node:22-slim` base image.
- **O-3** Write the ordered staging → preprod → prod procedure and its rollback in DEPLOYMENT.md: values to set per environment,
  image pinning, remote-config keys and the pod restart they need, a kill-switch drill, what opted-in visitors see when the reader
  pod is down. Preprod shares production's data services: it needs an explicit decision.
- **O-4** Reader pod hardening: 1 replica, no PDB or preStop, KEDA reuses the node tier's site-wide RPS trigger, no Datadog
  annotations, sizing unmeasured (keep memory limit at least heap + ~200 Mi). The load test is still owed.
- **O-5** **Was the chart ever exercised?** A cauldron runs the latest *published* chart, not the branch's `helm-chart/` edits,
  unless a prerelease chart was pinned (`create-cauldron.sh --chart <version>`). Check how `reader-next.cauldron.sefaria.org` was
  created. If no chart was pinned, the opt-in nginx routing has only ever run in `nginx -t` and the local routing script.
- **O-6** `/api/reader-errors` is public and CSRF-exempt from the first deploy, before any reader exists (up to 600 log lines a
  minute to Datadog). Gate it on the reader being enabled, or accept it.
- **O-7** The shared pre-deploy list (SB-01…SB-09): run it on staging, record the run in the wiki log, announce in
  `#reader-future`. SB-03 only passes after the reader-next Django is deployed; re-record the `?with_links=0&sheets=count`
  cassette then. Still owed from before: Strapi `showToDonor`/`showToNonDonor` fields on production, Adobe Fonts hosts, the first
  real Compare and Feedback writes.

## 6. Follow-ups after the merge

- **T-3** Loosened assertions to revisit: the recording compare went from per-channel to brightness; redact-path timing from 5 ms
  to best-of-five 50 ms; `panels.spec` has an 80 px tolerance; 77 `waitForTimeout`; 131 explicit timeouts over 10 s.
- **Q-3** `ConnectionsPane.tsx` (1,011 lines), `TextPanel.tsx` (825), `TextColumn.tsx` (608) need splitting; first-load positioning
  is correct as far as it can be read, and is the least maintainable code in the tree.
- **Q-6** The architecture baseline tolerates 58 existing violations (19 ui-boundary, 29 literal-colour files, 6 writes, 3
  lang/dir, 1 adapter): burn it down.
- **A-2** 88 features marked `done` have no tagged test (28 of them core tier); admin tools: 12 built, 0 tagged.
- **D-7** The remote-config kill switch is not instant (per-pod). The chart switch is the real one; consider making the remote
  switch reach every pod.
- **D-10/D-11** Migration 0005 rewrites the live `feature.client.remote_config_json` row and its reverse is a no-op; the resend
  rate limit keys on a client-chosen header (the per-account limit still holds).
- 44 wave-4 nits are still open at HEAD: list in `premaster-client.md` section 5 (includes the Library Assistant missing on phones
  and in search's no-results text).

## 7. Owner decisions (answered 2026-11-11; do not ask again)

**Answers:** Q1 move internal docs out (the default). Q2 accept and record. Q3 keep the hardening, fix the wording. Q4 squash.
**Q5: keep the `reader-next` branch** (not the default). Consequence: M-2 and M-3 take the recorded data and screenshots out of
the branch tip and out of master, but the branch's earlier commits stay public with the 897 owner names and the third-party
emails. Do not delete the branch and do not rewrite or force-push its history; if the owner later wants that data gone, it is a
separate decision (history rewrite plus a GitHub support request).

| # | Question | Default (see answers above) | Gates |
|---|---|---|---|
| Q1 | Which docs go to public `master`? | Move planning, decisions-with-names, agent-process docs and the Claude Tag plugin to the wiki; keep README, ARCHITECTURE, DEPLOYMENT, the atlas JSON. | M-4, M-24 |
| Q2 | Accept the three additive changes that reach the Voices host? | Accept and record. | M-14 |
| Q3 | Password reset: a used or invalid link gets "sent" but no email. Keep? | Keep the hardening; change the page's wording so it does not promise an email. | M-10 |
| Q4 | Squash-merge or merge commit? | Squash: 497 commits, and the fixtures and screenshots stay out of master's history only if squashed after M-2/M-3. The squash title must be a conventional commit (e.g. `feat(reader): …`), or no chart release is cut and staging does not deploy. | section 8 |
| Q5 | The branch `reader-next` is public and already contains the recorded names and emails. Delete it after the merge? | Yes, after the squash lands and CI on master is confirmed (M-5). | section 8 |

## 8. Merge sequence

1. Owner's answers to Q1–Q5 are in section 7 (done).
2. M-1…M-5 (hygiene, lint, CI triggers) → full local gate → push → CI green on the branch.
3. Section 4 lanes in parallel (server, django, infra, tests; docs after M-4) → reviewers → merge to `reader-next` → full gate → push.
4. M-6: merge `origin/master`, mark the PR ready (owner's yes), get every required check green.
5. Final read-through of the squashed diff for anything from M-2…M-4 that crept back.
6. Owner merges with a conventional-commit squash title, when no other PR is merging into master at the same time (two close
   merges can leave a published chart nothing references). Confirm the chart release was cut and staging deployed in `legacy` mode;
   verify the deployed content, not the version string.
7. Section 5 before `optin` is set anywhere. Section 6 afterwards.
