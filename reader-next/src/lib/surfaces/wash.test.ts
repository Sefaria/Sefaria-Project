/** @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild) */
import { describe, expect, it } from "vitest";
import { contrast, over, washOf, SEGMENT_STRENGTH, WORD_STRENGTH, type Rgb } from "./wash";

const TONES = ["#000000", "#ffffff", "#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff", "#ff00ff", "#808080", "#102040", "#d04040", "#2a7f62"];
/** The page and panel colours of each theme (src/ui/tokens/tokens.css, labs-skin.css), and its darkest or lightest text. */
const THEMES: { name: string; mode: "light" | "dark"; pages: Rgb[]; text: Rgb[] }[] = [
  { name: "light", mode: "light", pages: [[255, 255, 255], [251, 243, 217]], text: [[0, 0, 0], [11, 20, 38]] },
  { name: "sepia", mode: "light", pages: [[247, 247, 247], [251, 251, 250]], text: [[0, 0, 0]] },
  { name: "dark", mode: "dark", pages: [[28, 28, 27], [18, 18, 17], [11, 20, 38], [42, 38, 24]], text: [[255, 255, 255]] },
];

describe("a tone's wash", () => {
  it.each(THEMES)("keeps the text on it at WCAG AA in $name, for any tone and any overlap", ({ mode, pages, text }) => {
    for (const strength of [WORD_STRENGTH, SEGMENT_STRENGTH])
      for (const page of pages)
        for (const a of TONES)
          for (const b of TONES) {
            let bg = page;
            for (let i = 0; i < 6; i++) bg = over(washOf(i % 2 ? a : b)[mode], strength, bg);
            for (const t of text) expect(contrast(t, bg), `${a} over ${b}`).toBeGreaterThanOrEqual(4.5);
          }
  });
  it.each(THEMES)("is seen on the page in $name, black and white tones included", ({ mode, pages }) => {
    for (const page of pages) for (const t of TONES) expect(contrast(over(washOf(t)[mode], WORD_STRENGTH, page), page), t).toBeGreaterThan(1.15);
  });
});
