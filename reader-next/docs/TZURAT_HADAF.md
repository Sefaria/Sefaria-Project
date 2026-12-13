# Tzurat hadaf — the Vilna page as a base text layer (lab)

Atlas **TXD-071**. Behind the `tzurat_hadaf` lab (src/lib/labs.ts; off by default), an amud of the Babylonian Talmud opens in the printed
page's shape instead of running text. The gemara is in the centre, with Rashi toward the binding (the right on amud a, the left on amud
b) and Tosafot on the outer side. Both commentaries run across the top of their half, then narrow beside the gemara. Whichever text runs
on after the others widens into the room they leave.

## What is built

- **Which pages.** A section that is one amud of a Bavli tractate (`dafOf` in src/lib/daf/regions.ts): categories Talmud and Bavli,
  section name Daf, and an address like `2a`. Anything else reads as ever. A panel narrower than 600px opens on running text, because
  three columns would be too thin to read there; the "Page layout" button opens the layout anyway.
- **Every region is refs.** Each piece of text on the page is a Sefaria segment, and its ref is on it as `data-ref`:
  - the gemara's `Berakhot 2a:3`;
  - Rashi's `Rashi on Berakhot 2a:3:1`;
  - Tosafot's `Tosafot on Berakhot 2a:3:2`.

  Every piece also names the gemara segment it belongs to (`data-base`). A commentary's segment address starts with its base segment
  (`baseOf`), so this needs no link lookup.
- **Choosing.** Clicking a piece, or pressing Enter or Space on it (each is a button), chooses its line of gemara. It does so through the
  panel's own `onSelectSegment`, so the address, the sidebar, linked panels and assets, and a room's followers behave exactly as when a
  verse is chosen in running text. The chosen line and its comments are highlighted.
- **Data.** The panel's own text, plus `Rashi on <daf>` and `Tosafot on <daf>` through the same `/api/v3/texts` query as any text. The
  layout uses the Hebrew (primary) side only. If a commentary fails to load, the page says so and lays out without it.

## How the shape is made

There are three absolutely positioned layers on one another: the gemara across the whole width, and each commentary in its own half.
Each text wraps around invisible floated *spacers*:

| Layer      | Spacers                                                                                                                                      |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| gemara     | a top padding (the band of commentary above it); a float on each side, as tall as that side's commentary is beside it                         |
| commentary | a zero-width float as tall as the band, then a float toward the centre (cleared under it) as tall as the gemara is below the band             |

The heights are not estimated; they are **measured**:

1. Render with the gemara narrow all the way down and the commentaries narrow beside it all the way down.
2. Measure where each text ends.
3. Shorten the spacers to match (`nextSpacers` in src/lib/daf/layout.ts):
   - each commentary stays narrow only as far as the gemara reaches;
   - the gemara stays narrow on a side only as far as that side's commentary reaches.
4. Repeat until nothing moves more than 2px (at most 8 passes).

Spacers only ever shrink, so the texts never overlap, whatever a pass measures. The page is as tall as its lowest text. It starts again
when the width or the texts change.

The approach — layers and floated spacers — is the one the **daf-renderer** library describes ([TalmudLab/daf-renderer](https://github.com/TalmudLab/daf-renderer),
**MIT License**, © 2020 Dan Jutan and Shaun Regenbaum). **None of its code is copied**: it was read for the idea only, and this is written
for the reader's own components, refs and selection. daf-renderer first estimates each text's height from its area to pick one of three
cases (double-wrap, stairs, double-extend), then sets the spacers from that case. Here the case falls out of the measurement and is only
reported (`data-daf-case`). If code from it is ever copied, the MIT notice must go with it.

**talmud.dev** was also looked at. Its site is a JavaScript app that served no readable content to a fetch. No source repository,
licence or terms were found, so nothing of it is used or relied on.

## What is not built (the gaps)

- **The printed page's line breaks and page boundaries.** Sefaria's data has the Vilna text by segment, not by printed line. So this is
  the page's *structure*, reflowed to the window, not a facsimile: a line here is not a line of the Vilna page, and the gemara of an amud
  may run a few lines longer or shorter than the printed one. A line-level dataset of the Vilna edition would be needed, and none was
  found with a known licence.
- **The page's fonts.** The Vilna page sets Rashi and Tosafot in "Rashi script". This uses the reader's Hebrew text font for all three,
  at a smaller size for the commentaries. daf-renderer bundles fonts, but their licences were not checked, so none were taken.
- **The other texts on the page.** Ein Mishpat / Ner Mitzvah, Torah Or, the Rif, Mesoret HaShas and the marginal glosses are not drawn.
- **The first pages of a tractate**, whose shape differs (the decorated opening word, a large first line), are drawn like any other.
- **Translation.** Only the Hebrew and Aramaic. An English or bilingual reader still sees the original in the layout; "Running text"
  gives their language.
- **Printing** and saving the layout as an image.

## Files

- src/lib/daf/layout.ts — the pure layout steps (sides, spacers, cases).
- src/lib/daf/regions.ts — which sections, and the refs behind each piece.
- src/features/daf/DafLayer.tsx — the component.
- src/features/reader/TextPanel.tsx — the switch.
- Tests: src/lib/daf/daf.test.ts and e2e/daf.spec.ts. The lab is on only on the E2E_SOCIAL_URL server. Rashi and Tosafot on Berakhot 2a
  come from e2e/fixtures/daf, fetched from www.sefaria.org's `/api/v3/texts` on 2026-12-14.
