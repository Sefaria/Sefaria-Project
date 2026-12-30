# Reader Next: performance plan (Lighthouse)

Written 2026-12-27. Goal: the new reader (`reader-next/`) as fast as it can be, judged by the Lighthouse
performance score on a phone profile, with every reader interaction measured and no regression allowed back in.

Scope is optimization only. No feature work, no behaviour or wording changes, no visual changes a reader would
notice.

## 1. Where we stand (measured 2026-12-27)

Production build of `reader-next` at the tip of `reader-next` (after the master merge), served by
`node server/index.mjs` against the recorded API (`scripts/api-cassette.mjs`), Lighthouse 12, mobile profile
(simulated slow 4G, 4x CPU), one run per page.

| Page                   | Score | FCP   | LCP   | TBT    | CLS   | Transferred |
| ---------------------- | ----- | ----- | ----- | ------ | ----- | ----------- |
| `/Genesis.1`           | 62    | 5.1 s | 6.6 s | 180 ms | 0     | 7.3 MB      |
| `/Genesis.1.3?with=all`| 64    | 4.9 s | 6.4 s | 100 ms | 0     | 23.4 MB     |
| `/Berakhot.2a`         | 67    | 4.8 s | 5.5 s | 120 ms | 0.001 | 1.3 MB      |
| `/Genesis` (book page) | 69    | 4.8 s | 5.1 s | 30 ms  | 0.005 | 4.8 MB      |
| `/texts`               | 70    | 4.5 s | 5.0 s | 30 ms  | 0.005 | 4.8 MB      |

Caveat: the local server does not compress responses, and production sits behind nginx and Varnish. The byte
totals above are uncompressed and overstate what a real phone downloads. Step 0 fixes the measurement so it
matches production before anything is optimized against it.

The team's stated target (docs/DECISIONS.md, 2026-10-28) is Core Web Vitals "good" at p75 on real phones:
LCP <= 2.5 s, INP <= 200 ms, CLS <= 0.1, with a CI lab gate on a Pixel 7 profile. That lab gate does not exist
yet; only a bundle-size budget does.

## 2. Problems found

Ordered by how much they are likely to cost. Each needs confirming in Step 1 before it is fixed.

1. **First paint waits on about 24 stylesheets and two Typekit requests.** Lighthouse puts render-blocking
   at 800 to 920 ms. `use.typekit.net/aeg8div.css` and `p.typekit.net/p.css` are third-party and blocking
   (about 770 ms each on slow 4G); `fonts-*.css` (21 KB) blocks too. Route CSS for pages that are not on screen
   is linked on every page (`topic-page-route-*.css`, `NewsletterSignUp-*.css` on a reader page).
2. **About 93 script requests and 580 KB of JS per page**, 117 to 175 KB of it unused at load.
   `Workspace-*.js` (94 KB) and `index-*.js` (136 KB) are the largest. `schemas-*.js` (23 KB, zod) loads up
   front.
3. **The whole links payload loads on a plain reader page.** `/api/links/Genesis 1?with_text=0&with_sheet_links=1`
   (6.2 MB uncompressed) is fetched about 1.5 s into every reader page load, sidebar closed. With the sidebar
   open, `/api/related/Genesis 1` adds 12.1 MB and `/api/index` 3.9 MB.
4. **`/api/index` (3.9 MB) is fetched in the browser on `/texts` and the book page**, pages the server already
   rendered.
5. **The Library Assistant widget script** (`lc-chatbot.umd.cjs`, 118 KB, third origin) loads on every page
   about 1.5 s in, whether or not the reader opens it.
6. **Fonts.** Ten font files, about 200 KB. Taamey Frank ships as `.ttf` (30 KB + 24 KB preloaded), as do
   Cardo and the emoji-flags subset; none are `woff2`. Three Typekit Garamond files at 26 KB each. Lighthouse
   flags `font-display`.
7. **The HTML document is 144 KB** for `/Genesis.1` (dehydrated query data plus markup); Lighthouse estimates
   96 KB of it is avoidable latency.
8. **The bundle budget is already broken.** `node scripts/budgets/measure.mjs` on the current tip: JS gzip
   338,036 B against a 330,744 B limit (+4.2%), CSS gzip 72,831 B against 67,514 B (+10.0%). The ports merged
   on 2026-12-27 (Currently Learning, the save star, My Siddur) caused it. CI's `budgets` job on
   `reader-next` is expected to be red until this is fixed or the baseline is deliberately rewritten.
9. **LCP element render delay** of 430 to 680 ms after TTFB on reader pages: the LCP element is the first
   segment's text, which waits on CSS and fonts.

Not yet measured, and part of Step 1: interaction speed (INP) for every reader interaction, long tasks during
hydration, scroll and windowing cost, client-side navigation between sections, and the Hebrew interface.

## 3. The plan

### Step 0: a measurement that can be trusted

- A script, `reader-next/scripts/lighthouse/`, that builds, starts the production server against the cassette
  in replay mode on private ports, runs Lighthouse on a fixed page list with the mobile profile, takes the
  median of three runs per page, and writes one JSON summary (score, FCP, LCP, TBT, CLS, Speed Index, bytes,
  request counts).
- Serve as production does. Find out how production compresses (nginx in `helm-chart/sefaria`, Varnish) and
  make the measurement server match, or note in the output exactly what differs.
- A committed baseline (`scripts/lighthouse/baseline.json`) and a compare mode with a noise tolerance derived
  from measured run-to-run variance, not guessed.
- Lighthouse is not a dependency of `reader-next`, and the project rule is no new npm dependency. Run it with
  a pinned `npx lighthouse@<exact version>` and Playwright's installed Chromium. Adding it to `package.json`
  needs the owner's say-so.

### Step 0b: the hook (built in tandem with Step 0)

A Claude Code hook that runs the Lighthouse check and tells the agent when a score got worse.

- `Stop` hook in `.claude/settings.json`, script in `.claude/hooks/`. It runs when the agent finishes a turn,
  and only when files under `reader-next/src`, `reader-next/public`, `reader-next/server` or the build config
  changed since the last measured state (a content hash kept in a git-ignored state file). Otherwise it exits
  at once.
- It runs the Step 0 script on a short page list (reader page, sidebar open, library home), compares with the
  baseline, and on a degradation beyond tolerance exits with code 2 and a message on stderr naming the page,
  the metric, the before and after values, and the files changed since the last good run. Exit code 2 from a
  Stop hook hands that message back to the agent, which then keeps working.
- It must not loop: honour `stop_hook_active`, and report a given degradation once per changed state.
- It must fail open: if the build breaks, a port is taken or Lighthouse cannot start, it says so in one line
  and lets the turn end. It never blocks on its own failure.
- A time budget (a few minutes), and a way to switch it off (`READER_LIGHTHOUSE_HOOK=0`).
- The existing hook (`guard-feature-specs.sh`) stays as it is.
- The same script, run in CI as a lab gate, is a follow-up to propose, not to build here.

### Step 1: discover everything (no fixes yet)

Measure each of these on the phone profile and on desktop, English and Hebrew interface, and record numbers:

- Loads: reader page (Tanakh, Talmud, a commentary, a long section), sidebar open, two panels side by side,
  book page, category page, library home, search results, a topic page, `/history`, a static page.
- Interactions (INP and long tasks, with Playwright driving and the Performance API or a trace recording):
  open and close the sidebar, choose a segment, open a connection, switch connection filter, open the display
  menu and change layout, language and font size, open the table of contents, navigate to the next section by
  scroll and by link, open a second panel, open and close the header history list and the phone drawer, type
  in search and open autocomplete, open the phone menu, save a text, client-side route changes between page
  kinds.
- Bundle: what is in each up-front chunk and why (a visualizer run kept outside the repo), duplicated modules,
  what could be lazy.
- Network: every request a cold load makes, in order, with who started it and whether first paint needs it.
- Server: TTFB and render time per page kind, the size of dehydrated data, cache headers on HTML, assets and
  fonts.

Output: a findings table appended to this file (problem, evidence, estimated gain, risk), and a revised order
for Step 2. Stop and report at this point before fixing.

### Step 2: fixes, largest gain first

One change per commit, each with before and after numbers from the Step 0 script in the commit body.

- **Critical path CSS**: only the current page kind's CSS in the head; fewer, larger stylesheets or inlined
  critical CSS; non-critical CSS loaded without blocking.
- **Fonts**: `woff2` for Taamey Frank, Cardo and the flags subset; preload only what the first screen uses;
  Typekit made non-blocking or self-hosted (self-hosting Adobe fonts is a licence question: ask); correct
  `font-display` and fallback metrics so nothing shifts.
- **Defer what first paint does not need**: links for the link map only when a linked panel exists; `/api/index`
  only when something needs it and never when the server already answered; the assistant script on first open
  or on idle; analytics and monitoring after load.
- **JS**: split `Workspace` and the root chunk; lazy-load panels, menus, drawers, prompts, recording, follow,
  social surface, admin editors, zod schemas where they are not needed to hydrate; drop unused code; get back
  under the bundle budget and then lower the baseline.
- **Payload size**: ask the API for less (fields, counts instead of lists) where an endpoint already supports
  it. A change to a Django endpoint's default or shape is an architecture change: ask first.
- **HTML**: smaller dehydrated state (only what the first render reads), streaming where TanStack Start
  supports it.
- **Interactions**: fix whatever Step 1 shows above 200 ms; break up long hydration tasks.
- **Caching**: immutable cache headers on hashed assets and fonts, HTML caching as `server/cache-policy.ts`
  already intends, preconnect and early hints where they help.

### Step 3: lock it in

- Rewrite both baselines (Lighthouse and bundle budget) at the improved numbers.
- Final table: every page and interaction, before and after.
- Update `reader-next/docs/DEPLOYMENT.md` and `docs/DECISIONS.md` for anything that changed how the client
  loads.

## 4. Rules for whoever executes this

- Work on a branch cut from `reader-next`; one PR into `reader-next` per step is fine. Do not push or open a
  PR without being told to.
- `reader-next/CONTRIBUTING.md` and the root `AGENTS.md` apply: no new npm dependency, every colour a token,
  comments say what and why and never cite tickets, tests tagged `// @feature`, no Voices edits, opted-in
  readers never land in the legacy client.
- All existing checks stay green: typecheck, lint, unit tests, story tests in three modes, e2e, feature
  coverage, architecture rules.
- Ask before: changing a Django endpoint or its defaults, changing nginx, Varnish, the Helm chart or cache
  rules in production, adding or removing a third-party origin or script, changing CSP or any security header,
  self-hosting licensed fonts, adding a dependency, removing or visibly changing a feature, or anything that
  changes what data is sent where.
- A number is only reported if it was measured. Say what was not measured.

## 5. Open questions for the owner

1. May Lighthouse be added as a dev dependency of `reader-next`, or should it stay a pinned `npx` call?
2. Typekit: keep Adobe-hosted and make it non-blocking, or self-host (licence check needed)?
3. Is a target score wanted (for example 90 on the phone profile for the reader page), or "as high as it goes"?


## 6. Progress

### Step 0: the measurement (done 2026-12-27)

`node scripts/lighthouse/measure.mjs`. Median of ten runs per page, Lighthouse 12.8.2, phone profile:

| Page | Score | FCP | LCP | TBT | CLS | Transferred | JS | CSS | Requests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `/Genesis.1` | 68 | 4.30 s | 5.73 s | 123 ms | 0.0015 | 1,687 KB | 631 KB | 75 KB | 148 |
| `/Genesis.1.3?with=all` | 66 | 4.16 s | 5.58 s | 214 ms | 0 | 2,986 KB | 631 KB | 75 KB | 151 |
| `/Berakhot.2a` | 67 | 4.30 s | 5.73 s | 123 ms | 0.0027 | 1,096 KB | 631 KB | 75 KB | 148 |
| `/Genesis` | 69 | 4.16 s | 5.58 s | 37 ms | 0 | 1,240 KB | 521 KB | 60 KB | 143 |
| `/texts` | 69 | 4.23 s | 5.58 s | 19 ms | 0 | 1,245 KB | 509 KB | 56 KB | 149 |

These replace the table in section 1. What changed is the serving, which now matches production: HTTP/2, the API on the page's own origin,
and compressed responses. The reader's server and nginx send plain bodies; Cloudflare compresses them with brotli. The API's JSON arrives
gzipped, by Varnish or Cloudflare (`varnish.gzipJson` is off by default in the chart; production's own value was not checked). Seen on
www.sefaria.org: `/api/index` is 345 KB on the wire (gzip), Genesis 1's links 657 KB. So the megabyte figures in section 2 are about ten
times what a phone downloads; parsing them still costs the full size.

Lighthouse loads a page at full speed and works out the slow network's timings afterwards, counting towards LCP each request that
ended before the page really painted. On a cold server that added up to 4 s to `/Genesis.1`'s LCP, so the script loads every page twice first.

Range over the ten runs, and the tolerance taken from it (the furthest any three of the ten runs' median lands from the page's own, with
a floor per metric; milliseconds):

| Page | Score | FCP | LCP | TBT | Requests |
| --- | --- | --- | --- | --- | --- |
| `/Genesis.1` | 66 to 68 (±2) | 4230 to 4380 (±100) | 5580 to 5880 (±150) | 54 to 148 (±64) | 148 to 148 (±2) |
| `/Genesis.1.3?with=all` | 63 to 68 (±3) | 4155 to 4155 (±100) | 5580 to 6330 (±750) | 123 to 256 (±73) | 150 to 151 (±2) |
| `/Berakhot.2a` | 66 to 69 (±2) | 4200 to 4380 (±100) | 5580 to 5880 (±150) | 65 to 145 (±50) | 148 to 148 (±2) |
| `/Genesis` | 69 to 70 (±2) | 4128 to 4155 (±100) | 5553 to 5580 (±150) | 7 to 44 (±50) | 143 to 143 (±2) |
| `/texts` | 69 to 69 (±2) | 4200 to 4230 (±100) | 5550 to 5580 (±150) | 8 to 29 (±50) | 149 to 149 (±2) |

Transferred bytes varied by less than 0.1%; their tolerance is 1%.

### Step 0b: the hook (done 2026-12-27)

`.claude/hooks/reader-lighthouse.sh`, set in the shared `.claude/settings.json`: **it runs for everyone who uses Claude Code in a
checkout of the `reader-next` branch** (the owner's decision, 2026-12-29), and on no other branch: not `master`, and not a branch cut from
`reader-next`, where `node scripts/lighthouse/measure.mjs` does the same check by hand. It measures only when a turn changed the reader's
build inputs. To switch it off for yourself, put
`{ "env": { "READER_LIGHTHOUSE_HOOK": "0" } }` in `.claude/settings.local.json`.

**Accepted for now:** `scripts/lighthouse/accepted.json` lets blocking time (TBT) on the hook's three pages be worse than the baseline, up to
the number given there; beyond it, or on anything else, the check still reports. It is for the baseline of 2026-12-27 only, so writing a new
baseline ends it, and the file can then be deleted.

One run per page ends the check when nothing is beyond its tolerance. Otherwise up to three are run, and the median decides: one noisy
run raises no alarm. A page whose own baseline runs differ by more than 450 ms on FCP, LCP or Speed Index is not judged on that metric,
and the output says so. Today that is the sidebar page's LCP (±750 ms); it is still judged on score, FCP, TBT, sizes and requests.

Tried after those changes, on a scratch copy of this branch with a baseline measured on the same machine (a Linux container, slower than
the one the committed baseline comes from):

| Case | Result |
| --- | --- |
| The branch as it is | passes, 97 s; the first round was beyond tolerance, the median of two was not |
| Nothing changed since | passes, under 1 s |
| 200 KB of JS added to the root chunk | exit 2 after 136 s: `/Genesis.1` 61 to 58, sidebar 53 to 47, `/texts` 72 to 68, naming the changed file |
| The same state again | passes, not reported twice |
| The change undone | passes, under 1 s |
| A comment added | passes, 96 s |

A broken build and an exceeded time budget (one line, the turn ends) were tried before those changes only. The hook has been run as a
script, not yet by Claude Code itself.

On a machine much slower than the baseline's (CPU benchmark under 75% of it) only sizes and request counts are compared, and where
Typekit or the Library Assistant are blocked the sizes come out smaller than the baseline's.

### Step 1: findings, and the first fixes (2026-12-27)

Measured in a cloud container (4 CPUs, Lighthouse CPU benchmark about 1,750) with the API answering from recordings. Typekit, the Library
Assistant and Google Sheets are blocked there. These numbers compare with each other, not with `baseline.json` or section 1.

**Severity** = impact (1-5: how much a reader notices) x reach (1-5: how many page views), out of 25. The scores are a judgement from the
evidence beside them. Where this table and section 2 disagree, this table is the later measurement.

| # | Problem | Impact x reach | Severity | Evidence | Status |
|---|---|---|---|---|---|
| 1 | The server compressed every static file again on every request | 4 x 5 | **20** | main script: 880 ms before the first byte here, 1.1 s on the cauldron, the same on a repeat request | Fixed: about 1 ms |
| 2 | Scripts competed with the stylesheets that hold up the first paint | 4 x 5 | **20** | really throttled phone, `/Genesis.1`: first paint 2.8 s | Fixed: 1.8 s; usable at 5.9 s before and after |
| 3 | Slow taps in the sidebar on a phone | 4 x 4 | **16** | seven interactions over 200 ms | Partly fixed, see below |
| 4 | Too much script on a reader page | 3 x 5 | **15** | 339 KB gzip, 4.5% over the budget's baseline (2% allowed); page usable at 5.9 s | Partly fixed: 285 KB, 12% under the baseline; usable at 5.5 s |
| 5 | `/api/links` sends whole links to draw the dots | 3 x 5 | **15** | Genesis 1: 5.5 MB to parse, 643 KB gzip; the dots' fields alone 181 KB. No Lighthouse gain from removing it, but it costs data and memory | Not doing: needs a Django change, decided against |
| 6 | `/api/related` ignores `with_links=0&sheets=count` in production | 3 x 4 | **12** | 1.33 MB gzip in production; 141 KB before compression on the cauldron, which runs this branch's Django | Solved when this branch's Django is deployed |
| 7 | A two-panel link on a phone requested links without end | 5 x 2 | **10** | 329 requests in 5.4 s | Fixed |
| 8 | Typekit's stylesheet blocks the first paint | 2 x 5 | **10** | removing it: first paint 0.3 s sooner, score unchanged; blocked here, so its real cost is unknown | Open: measure where Typekit is reachable |
| 9 | `/api/index` (the whole catalog) on library, book, search and sidebar | 2 x 4 | **8** | 341 KB gzip, 3.6 MB to parse | Open |
| 10 | Large inlined page data | 2 x 3 | **6** | `/topics/moses` 293 KB, `/search` 248 KB, `/Genesis.1` 75 KB of inline script | Open |
| 11 | Stylesheets of other pages on a reader page | 1 x 5 | **5** | CSS 9.9% over baseline, but leaving them out changed no score or paint time | Partly fixed with (4): 73 -> 60 KB gzip, 9% under the baseline |

**Compression: cauldron against production.** The Hebrew fonts reported as uncompressed were a fault of the measuring front, not of
either site: it left out `.ttf` files. The cauldron sends the Medium file as 31 KB and production as 37 KB (105 KB uncompressed). The front is
fixed. There is a real difference elsewhere: the cauldron sends pages and API answers uncompressed, because it has no Cloudflare in front.

| | Cauldron | Production |
|---|---|---|
| `/Genesis.1` HTML (new reader there, old one here) | 145 KB, plain | 30 KB, brotli |
| `/api/links/Genesis 1` | 6.2 MB, plain | 657 KB, gzip |
| `/api/index` | 4.0 MB, plain | 345 KB, gzip |

So a cauldron feels slower than production will. The chart's `varnish.gzipJson` (off by default) would close the API part.

**Loads**, Lighthouse phone, median of 5, the two builds measured in turn:

| Page | Score | First paint | Largest paint | Blocking time |
|---|---|---|---|---|
| `/Genesis.1` | 68 → 66 | 3.7 → 2.1 s | 4.5 → 4.5 s | 352 → 642 ms |
| `/Genesis.1.3?with=all` | 56 → 57 | 3.6 → 2.1 s | 4.5 → 4.5 s | 884 → 1,399 ms |
| `/Berakhot.2a` | 62 → 62 | 4.2 → 2.6 s | 5.1 → 5.0 s | 371 → 644 ms |
| `/Genesis` | 78 → 81 | 3.6 → 2.3 s | 4.2 → 4.3 s | 6 → 165 ms |
| `/texts` | 76 → 82 | 3.6 → 2.1 s | 4.5 → 4.4 s | 108 → 146 ms |

Blocking time is counted from the first paint, so an earlier paint counts more of the same script work. That holds the reader pages' score
where it was; less script (4) is what will move it. The Stop hook compares with a baseline recorded before this and may report the blocking
time until the baseline is recorded again.

**Interactions**, phone, English, INP, median of 3 (goal 200 ms). "Before" is the first full run; runs vary by about 30 ms.

| Interaction | Before | After |
|---|---|---|
| open a connections category | 608 ms | 576 ms |
| open a connection | 568 ms | 424 ms |
| open the sidebar | 504 ms | 392 ms |
| open the table of contents | 296 ms | 296 ms |
| choose another verse | 288 ms | 208 ms |
| close the sidebar | 264 ms | 224 ms |
| change the language | 232 ms | 264 ms |

On desktop every interaction is under 200 ms (one run each); the slowest is book page → reader, 184 ms. What is left in a category is
spread over 203 rows and about 1,600 elements, with no single cause.

**Tried and dropped**, `/Genesis.1`, against a score of 67: preloading the main reader script made it worse (62); inlining the CSS, leaving out
other pages' CSS, not preloading the Hebrew fonts and answering links with nothing each stayed within a point.

**Not measured:** the Hebrew interface beyond three interactions, desktop page loads, Typekit and the Library Assistant, two phone interactions
(the layout control is not offered in bilingual mode on a phone; the connection filter could not be tapped), and load on a real server.

**Order from here:** measure Typekit (8), where it is reachable; then `/api/index` (9) and page data (10).

**Decided by the owner (2026-12-29):** no slimmer links answer in Django, so (5) stays as it is; `varnish.gzipJson` stays off; long sidebar
lists do not fill in in stages for now, so opening a category (3) stays near its present time.

### Step 2: the main script split (2026-12-29)

Five kinds of page (topics, history and saved, updates, notifications, Torah Tracker) were in every first load. Their routes imported a title,
a sign-in check or a loader from the same file as the page's component, and that kept the whole page. Those parts now have files of
their own. **When adding a route:** import from the component's file only the component; the bundle budget catches the rest.

| `/Genesis.1` | Before | After |
|---|---|---|
| JS, gzip | 338.7 KB | 284.9 KB |
| CSS, gzip | 72.8 KB | 60.1 KB |
| Usable, network and CPU really slowed (median of 5) | 5.9 s | 5.5 s |

Lighthouse, phone, median of 3, the builds measured in turn: `/Genesis.1` 68 → 68, `/Genesis.1.3?with=all` 60 → 60, `/Berakhot.2a` 64 → 67,
`/Genesis` 80 → 85, `/texts` 82 → 83; largest paint 0.15 to 0.5 s sooner on each. Screenshots of 17 pages, on phone and desktop, and of
eight moves inside the app match the build before, but for a 1-level shade in 25 pixels of `/search` and the topic cloud on `/topics`, which wraps
differently from load to load in the old build too.

Left in on purpose: zod (26 KB gzip) checks untrusted data in the reader's state and in the sidebar, so moving it means making those
checks wait for a download.
