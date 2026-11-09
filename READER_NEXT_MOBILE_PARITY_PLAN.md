# reader-next: mobile parity plan

Written 2026-11-18 for an executing agent (Opus). Branch `reader-next`, at `2ad08f62a7`. Work happens in the reader-next worktree, under `reader-next/`.

## Goal

On a phone, every view and every interaction of the new reader behaves and measures the same as the legacy client. Each one is proven by a Playwright comparison against legacy and then locked by a `@mobile` e2e test that fails when the behaviour is broken.

Done means:

1. Every row of the surface table (section 4) has a verdict: `match`, `fixed`, `accepted difference` (with the owner's reason), or `cannot reach` (with the reason).
2. Every `match` and `fixed` row has a `@mobile` test, and each new test was seen to fail with the fix or behaviour removed.
3. The two confirmed bugs (section 2) are fixed and tested.
4. The full gate (section 7) passes.
5. One report exists (section 8).

## 1. Standing rules

- Never edit Voices code. Keep parity with legacy effects that reach Voices.
- No exits from reader-next to legacy.
- Everything lands on `reader-next` only. Do not fix master's bugs here.
- Ask the owner before each push. Nothing else in this plan needs a yes.
- The repo is public: no names, local paths, Slack links or process ids in committed files.
- Legacy reference is `https://www.sefaria.org` for signed-out views and the local legacy server for signed-in views. Do not use a cauldron.
- Stop the `reader` preview server before any e2e run: the two share a vite cache and the e2e servers break.
- The Playwright MCP reads scripts only from `.playwright-mcp/` in the main checkout, and long scripts time out. Split comparisons into batches.

## 2. Confirmed bugs (reproduced at 375x812, signed out, `/Genesis.1?lang=bi`)

### 2.1 The Library Assistant opens under the reader's top bar and cannot be closed

- Seen: the full-screen chat sheet is 375x812 at 0,0, but the reader's top bar is painted over its first 60px. The point at the centre of the sheet's Close button (319,20, 44x44) hits the reader's display-options button instead.
- Cause: `src/features/shell/App.module.css`, in the `max-width: 842px` block, sets `.body > lc-chatbot { position: sticky; top: 0 }`. A sticky element is its own stacking context, so the widget's inner `z-index: 10000` no longer competes with the page. The reader's panel header is sticky with `z-index: 100` and wins. This came in with the docking fix (`2ad08f62a7`).
- Direction: the sticky column is needed only for the docked mode at 601–842px. Apply it only while the widget is docked (the widget marks that state inside its shadow root, so check what the host exposes; `:has()` cannot see into a shadow root), or give the host a z-index above every page layer. Legacy has neither problem, so measure legacy's `lc-chatbot` computed `position` and `z-index` at 375, 700 and 1400 first and match them.
- Keep green: `e2e/assistant-docked.spec.ts` (docked at 800px stays in view while the page scrolls).

### 2.2 The menu toggle does not close the phone menu on a reader page

- Seen: tapping the reader bar's Menu button opens the menu. Tapping the same spot again leaves it open (`#mobile-nav` stays not hidden).
- Cause: with the menu open, the site header is shown sticky with `z-index: 70` (`.app[data-reading="true"][data-menu="open"] .header`). The reader's own sticky header has `z-index: 100` and stays on top, so the visible button is the reader bar's Menu button, which only opens. The site header's real toggle (`aria-controls="mobile-nav"`, `aria-expanded="true"`) sits underneath and is never hit.
- Direction: check what legacy shows in the top bar while the menu is open over a reader (which bar, which icons) and match it. Then either the site header must be the top layer while the menu is open, or the reader bar's button must toggle.
- Also check on the same screen: in the open menu, "Log in" has no icon and starts at x=0, unlike "Sign up". Compare with legacy.

Both bugs passed the current phone suite (31 tests), so that suite does not cover these flows. Add the tests before fixing, and watch them fail.

## 3. Method

For each surface and interaction:

1. **Measure legacy and next the same way.** Drive both with one Playwright script that performs the interaction and returns numbers: bounding boxes, computed styles (`position`, `z-index`, `display`, font size, padding), scroll position, the URL, focus, and what `elementFromPoint` returns at the centre of each control. Numbers decide parity. Screenshots are kept as supporting evidence only.
2. **Check that controls can actually be hit.** For every button and link in a sheet, menu or bar, assert that `elementFromPoint` at its centre is the control or a descendant. Both confirmed bugs are of this kind and box positions alone missed them.
3. **Use a phone context.** `hasTouch: true`, `isMobile: true`, a phone user agent. Use taps, not mouse clicks, where the code listens for touch.
4. **Wait for the feature to render** before measuring. An empty result usually means the page was still loading.
5. **Record each difference** in the surface table before fixing anything, so the size of the work is known first.
6. **Fix, then lock.** One fix per commit with its `@mobile` test. Break the fix on purpose once to see the test fail.

Viewports:

| Size | Why |
| --- | --- |
| 375x812 | main phone size; the size the bugs were seen at |
| 320x568 | smallest supported; overflow and wrapping |
| 412x915 | the suite's Pixel 7 project |
| 600 and 601 wide | the widget switches between full-screen sheet and floating/docked |
| 842 and 843 wide | the shell switches between phone and desktop layout |
| 812x375 | landscape phone |

Run each surface in the English and the Hebrew interface (`interfaceLang` cookie), and the reader in English, Hebrew and bilingual text.

States to cover where they apply: signed out, signed in, cookie notice showing and dismissed, the opt-in banner, a long page scrolled to the middle, and the Library Assistant open.

## 4. Surface table

Fill in a verdict for each row. Add rows for anything found on the way.

### Shell

| Surface | Interactions to verify |
| --- | --- |
| Site header bar (GUI-001) | menu button, logo link, page action slot (content-language toggle), sticky behaviour on scroll |
| Navigation menu (GUI-011) | open, close with the toggle, close with Escape, close by choosing an item, search box and its suggestions (SRC-024), each item's target, language switch, Sign up / Log in or the signed-in items, opt-in items, focus on open and on close, page scroll locked or not as legacy |
| Cookie notice | position, dismiss, page end stays above it (`--bottom-bar-height`) |
| Opt-in banner and "back to classic" | shown, dismissed, both menu entries |

### Reader (SHL-061, SHL-062, PLT-019)

| Surface | Interactions to verify |
| --- | --- |
| Reader top bar | menu button opens and closes the menu (2.2), title opens the book's table of contents, bookmark, display-options button, hide and show on scroll if legacy does |
| Text column | gutters, font sizes, stacked bilingual, section titles, scroll through chapter boundaries (next and previous section load), ranges, aliyot, footnotes open and close |
| Segment tap | opens the connections sheet; URL change; tap again or tap elsewhere |
| Connections sheet (CON-002, CON-004, CON-009) | height and split with the text, header variant, back, close, each mode (connections list, a category, a text list, translations, sheets, topics, notes, about, tools, share, feedback, dictionary lookup), opening a connection, compare, scroll inside the sheet without scrolling the text, no language button |
| Display options | text language, layout (none in bilingual on a phone), font size, vowels and cantillation, aliyot, each change applied and kept after reload |
| Book table of contents and book page | open from the title, section grid, versions, jump to a section, back |
| Second panel on a phone | `p2` in the address: what legacy does with it |
| Back and forward | from menu pages, from the sheet, after reload; scroll position restored |

### Library Assistant (AI-011)

| Surface | Interactions to verify |
| --- | --- |
| Ask button | position 261,639 (98x56) at 375; above the cookie notice; hidden while the menu is open |
| Full-screen sheet (≤600) | opens from the Ask button, the menu item and a `chatbot:open` event; Close, More options and history buttons can be hit (2.1); input and Send; keyboard open; closes back to the same scroll position |
| On each page type | reader, `/texts`, a topic page, search, static page: same sheet, same reachability |
| Search no-results | link in the body asks the question; launcher label; browse button when the widget is unavailable |
| 601–842 wide | floating and docked; page narrows; column stays in view on scroll |
| Signed out | login prompt and sign-up options inside the widget |

### Library and other pages

| Surface | Interactions to verify |
| --- | --- |
| `/texts` and categories (LIB-004) | one column, category cards, sidebar modules under the list, content-language toggle |
| Book page | header, contents, versions, sidebar |
| Topics landing, category, topic page, all-topics by letter | tabs, source list, sidebar under the list, filters |
| Search (SRC-049, SRC-062, SRC-063) | tab strip, filter panel, sort panel, result tap, no results |
| Calendars, Torah Tracker, translations page, updates, compare | layout and their own controls |
| Saved, history, notes, notifications | signed in: lists, empty states, signed-out redirect |
| Login, register, password reset | card layout, field focus, errors, social buttons |
| Static pages and error pages | header kept, one column, no sideways scroll |

On every page: no horizontal page scroll at 320, and no control under a fixed or sticky layer.

## 5. Stages

Each stage ends when its condition is true.

1. **Harness ready.** One script in `.playwright-mcp/` takes a path, a viewport and an interface language, runs against legacy and next, and returns the measurement object for both. Proven by reproducing 2.1 and 2.2 as measured differences.
2. **Bugs 2.1 and 2.2 tested and fixed.** New `@mobile` tests fail before the fix and pass after. `assistant-docked.spec.ts` still passes. Measurements match legacy at 375, 700 and 1400.
3. **Sweep done.** Every row of section 4 has been measured in both clients and has a verdict. Differences are listed with numbers, most severe first: blocked interaction, wrong behaviour, layout over 2px off, cosmetic.
4. **Differences fixed.** Each in its own commit with its test, most severe first. Anything that needs an owner decision is listed, not guessed.
5. **Coverage locked.** Every `match` row has a `@mobile` test too. Shared hit-testing lives in one helper in `e2e/helpers.ts` (for example `expectHittable(page, locator)`), used by every sheet, menu and bar test.
6. **Gate and report.** Section 7 passes; section 8 is written; `docs/features/CHANGELOG.md` has one entry; `features.json` coverage tags (`// @feature ID`) are on the new tests.

The sweep (stage 3) splits cleanly into shell, reader, assistant and library pages. These can be measured in parallel by subagents. Fixes go in one at a time, since they share `App.module.css` and the header.

## 6. Test rules

- Tag `@mobile` in the title so the phone project runs it; add `// @feature ID`.
- Tests run in replay mode against the cassette. The real widget is another team's script and is not loaded: extend the stand-in in `assistant-docked.spec.ts` with a full-screen mode that carries the widget's real rules (fixed container, `z-index: 10000`, a Close button at the measured position), and note the date and the legacy numbers in the comment as that file does.
- Every assertion checks something that is present: a button that can be hit, a menu that is hidden after the tap, a box at measured coordinates. Do not assert only that something is absent.
- Each new test is run once with the behaviour broken, and the failure is noted in the report.
- No fixed sleeps; wait on the state.

## 7. Gate

- quick gate: typecheck, unit, atlas, stories x3
- `npm run lint` in `reader-next/`, and root `npm run lint`
- `npm run build` then the budgets check (re-baseline only for a real, explained increase)
- full desktop replay e2e
- phone e2e (`--project=mobile`)
- root `npx jest` if anything outside `reader-next/` changed

Known and not ours: CI PyTest times out at 45 minutes and the `/powered-by` test fails on master too. Four Voices tests fail in CI only, cause unknown.

## 8. Report

One table, a row per surface: verdict, the legacy and next numbers, the test that locks it, and the screenshot pair. Then three lists:

- fixed differences, with commit ids
- differences left for the owner to decide
- not tested, with the reason (for example a signed-in view that the local legacy server could not show)

A row that failed and then passed on a rerun is reported as such, with the cause.

## 9. Owner decisions that may come up

- Whether `/api-terms` stays a Django exit (still open from the merge).
- Any place where legacy's phone behaviour looks like a bug: copy it, or differ on purpose.
- Each push.
