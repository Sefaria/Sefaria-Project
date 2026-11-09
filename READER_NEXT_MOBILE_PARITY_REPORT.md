# reader-next: mobile parity report

Date: 2026-11-18 (overnight run). Branch `reader-next`, from `2ad08f62a7` to the commits below. Plan: `READER_NEXT_MOBILE_PARITY_PLAN.md`.

Nothing is pushed. All commits are local on `reader-next` in the reader-next worktree.

## How it was checked

- **Reference:** www.sefaria.org, which is production. Production differs from master by six frontend commits, none of them in the
  areas touched. The new reader ran from the local dev server.
- **Harness:** one Playwright script drives both clients the same way: phone context, touch taps, the same cookies. It returns:
  - boxes and computed styles for every text on the page, paired by their text;
  - for every control, whether a tap at its centre reaches it (`elementFromPoint`, through shadow roots).
- **Viewports:** 375x812, 320x568 and 412x915; 700, 800 and 1280 where a rule also applies to larger screens.
- **Languages:** English and Hebrew interface; bilingual, Hebrew-only and English-only text.
- **Tests:** every fix has a test that asserts what is present, and each one was run once with the fix removed to see it fail.
  Phone tests carry `@mobile` so the phone project runs them.

## Results

| Surface | Verdict | Legacy → before (numbers at 375 unless noted) | Test |
| --- | --- | --- | --- |
| Library Assistant sheet over the reader | fixed `c7b7de063e` | Close, More options and history take a tap → covered by the reader bar (Close hit "Text display options") | `phone-assistant-menu.spec.ts` |
| Assistant opened from the menu | fixed `c7b7de063e` | above the bar → under it | same |
| Ask button | match | 98x56, 16px from the corner; hidden under the open menu | same |
| Reader bar Menu toggles the menu | fixed `c7b7de063e` | second tap closes → stayed open | same |
| Tapped verse and the sheet | fixed `f74e70abb2`, `9ba5ca8a61` | verse to 134px, bar hidden while open, verse stays on close → page did not move, verse under the sheet | `phone-reader-sheet.spec.ts` |
| Tap the verse again / sheet Close | fixed | closes, verse in place → moved 60px | same |
| Translation suggestion | fixed `c4c7e2293f`, `83fd52478c`, `630f6ddd7a` | pinned at 60–120; button on two lines; message centred → scrolled off-screen at load; button under the × | same |
| Display menu over the banner | fixed `dbf18ffe63` | menu above → banner covered Source and Translation | same |
| Reader bar layout | fixed `4d356b05e3` | 15px inset, 40x56 menu target at 15,6, bookmark at 302,24 → flush to the edges, thin icon | `reader-bar-phone.spec.ts` |
| Hebrew bar nudges (all widths) | fixed `4d356b05e3` | א at 306, bookmark at 338 (1280) → 294 and 330 | same |
| Site header on library pages | fixed `958371723e` | fixed at the top, menu at 15,18 after scrolling → scrolled away | `phone-site-header.spec.ts` |
| Sheet resources list | fixed `0cae92b770` | tool text 15px after its icon; EN tag 12px; title centred → 12px, 10px, off-centre | `sidebar-list-parity.spec.ts` |
| Sheet text list (all widths) | fixed `0cae92b770` | Hebrew 21.96px, black, Open 13px #666 → 20px, #121212, 14px | same |
| Sheet text list (phone) | fixed `0cae92b770`, `d51d890d05` | 45px inset, 6px under the source line, no title, number in #ccc past the text → 49px, 1px, title shown, number inline | same |
| Sheet sub-view header | fixed `d51d890d05` | 50px, chevron at 22, word at 41 → 60px, 41 and 64 | same |
| Search page (phone and desktop) | fixed `8453f55e1a` | bar 45px at 120/85, 76px sort row, Roboto 14px pill, 12px counts and versions, 22px filter headings, filter button at 240 → Arial pill, 13px, 24px, offsets up to 20px | `search-parity.spec.ts` |
| Book page (phone and desktop) | fixed `21dba85c44` | "Chapters" 16px, tiles 18px/100 with 3px margins, portions 24px and 60px apart, sidebar headings 22px/500 → 14px, 18.4px/400, 22.4px | `book-page-parity.spec.ts` |
| About this Text headings | fixed `21dba85c44` | 22px #666 over #ccc → 20px #707070 | `book-page-parity.spec.ts` |
| Footnotes | fixed `a6d0f9c320` | inline after the marker, 0.8em #666 → block under the verse, 0.7em | `phone-reader-sheet.spec.ts` |
| Reader text colours and titles (all widths) | fixed `630f6ddd7a` | source, numbers and titles #000; citation #333; book title 30px (36.6 Hebrew); Hebrew parashah 29.28px → #121212, 18px grey, 24px | `reader-text-parity.spec.ts` |
| /texts, /texts/Tanakh, /texts/Mishnah, /topics, topic page, /calendars, /translations/he | match | every text within 2px, same fonts and colours | existing specs |
| Display options menu | match | box 102,59,258 in both | `phone-reader-sheet.spec.ts` |
| Hebrew interface: menu, sheet, assistant | match | positions identical; toggle closes; sheet buttons take a tap | — |
| Sideways scroll at 320 | match | none on any page swept | — |

## Accepted differences (left as they are)

- **Sheet Close button.** The phone sheet keeps its Close button; legacy's has none, and there you close it with Back or the verse.
  The title is centred as in legacy.
- **Banner under an open menu.** The translation suggestion steps aside while the phone menu is open. In legacy it covers the
  menu's search box.
- **Start position.** At the start of a text the chapter number shows under the bar. Legacy scrolls it under its bar, so its first
  verse sits 41–52px higher.
- **Category names in a Hebrew sheet.** In the Hebrew interface the phone sheet names categories in Hebrew. Legacy's phone layout
  alone shows them in English for a bilingual text; its desktop shows Hebrew.
- **Search filter panel.** It pins its Show Results button. Legacy's sits at the end of a 4,700px panel.

## Not done, or only partly

- **Hebrew interface verse placement.** Legacy puts a tapped verse at 150 in Hebrew, against 134 in English. Next uses 134 for both.
- **About this Text view.** The headings now match, but the content under them still sits 14–25px off.
- **Desktop.** The sheet text list is inset 55px in legacy against 49px here, and it depends on the panel's width. The translation
  suggestion's content is 16px off at 1280.
- **Book page sidebar.** Legacy's download selects are custom dropdowns with visible labels; here they are native selects.
- **Book title above the first section.** It is 14–19px higher than legacy's.
- **Not reachable here:**
  - Signed-in views. The local legacy server wasn't running, and production can't be signed into from a test.
  - Google and Apple sign-in buttons. The dev server has no sign-in keys; the e2e auth server covers them.
  - /about. It comes from the content system, which the dev server doesn't have; `about-cms.spec.ts` covers it with recorded
    responses.

## Gate (on the final commit, `4c8f232397`)

| Step | Result |
| --- | --- |
| Typecheck | pass |
| Unit tests | 2,477 passed |
| Atlas | pass (434 of 922 features tagged) |
| Stories (light, Hebrew, dark) | 404 / 404 / 404 passed |
| `npm run lint` (reader-next and root) | pass |
| Build and budgets | pass, after re-baselining CSS (+8.5 kB raw, +1.2 kB gzip, from the ported rules; `269fac2a6c`) |
| Full desktop replay | 680 passed, 52 skipped (phone-only), exit 0 |
| Phone project | 53 passed, 1 skipped |

Problems the gate caught, each fixed and committed:

- The new search colours failed the dark theme's contrast check, and the architecture rule flagged new literal colours. Both now
  use tokens (`b6ff917b9c`).
- Hiding the banner under the open menu moved the text and broke Back from the menu. It is now hidden without taking it out of the
  page (`4c8f232397`).

One unit test, `storage-failure`, failed once under load. It passed three times on its own, and in the final run.

## Commits (17, oldest last)

```
4c8f232397 the translation suggestion is hidden, not removed, while the phone menu is open
269fac2a6c re-baseline the reader page's CSS budget for the phone parity rules
b6ff917b9c the search and sheet parity colours are tokens, with dark theme values; changelog
d51d890d05 a phone's sheet sub-views: their header, no list title, numbers out of the text
630f6ddd7a the reader's text black, its column-top title and Hebrew parashah sizes
a6d0f9c320 a footnote opens in place after its marker
83fd52478c the translation suggestion's phone layout, and it steps aside for the menu
dbf18ffe63 on a phone the text display menu opens over the translation suggestion
21dba85c44 the book page's contents and sidebar, and the sidebar's titled sections
8453f55e1a the search page's layout and type, on phones and desktop
958371723e on a phone the site header stays at the top as the page scrolls
0cae92b770 the sidebar's text list and resources rows
4d356b05e3 the reader's bar on a phone, and the Hebrew interface's button nudges
9ba5ca8a61 closing the sheet on a phone keeps the verse in place with the translation suggestion back too
c4c7e2293f on a phone the translation suggestion stays under the reader's bar
f74e70abb2 on a phone a tapped verse goes above the resources sheet
c7b7de063e on a phone the assistant's sheet is above the reader's bar, and the menu button closes the menu
```
