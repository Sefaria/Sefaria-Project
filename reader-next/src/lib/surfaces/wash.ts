/**
 * The colour a surface's mark is drawn in (SurfaceHost 1.4 `SegmentRangeMark.tone`): a wash of the tone's hue whose lightness the reader
 * sets, so that text on it passes WCAG AA in every theme whatever tone it is given, and however many marks overlap. Any stack of
 * washes tends to the wash itself, never past it, and the wash is far from the text's colour.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
export type Rgb = readonly [number, number, number];

/** How much of the wash covers the page: on words, and on a whole segment (lightly). */
export const WORD_STRENGTH = 0.6;
export const SEGMENT_STRENGTH = 0.25;

/** The relative luminance every wash is brought to. Light and sepia have black text, dark has white. */
const LUMINANCE = { light: 0.6, dark: 0.1 };

const BLACK: Rgb = [0, 0, 0];
const WHITE: Rgb = [255, 255, 255];

const linear = (c: number) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
const luminance = ([r, g, b]: Rgb) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);

export function contrast(a: Rgb, b: Rgb): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** `top` at `alpha` over `under`, as the browser paints it. */
export const over = (top: Rgb, alpha: number, under: Rgb): Rgb => [0, 1, 2].map((i) => top[i]! * alpha + under[i]! * (1 - alpha)) as unknown as Rgb;

function atLuminance(tone: Rgb, target: number): Rgb {
  const to = luminance(tone) < target ? WHITE : BLACK;
  let [lo, hi] = [0, 1];
  for (let i = 0; i < 20; i++) {
    const mid = (lo + hi) / 2;
    const reached = to === WHITE ? luminance(over(to, mid, tone)) >= target : luminance(over(to, mid, tone)) <= target;
    if (reached) hi = mid;
    else lo = mid;
  }
  return over(to, hi, tone).map(Math.round) as unknown as Rgb;
}

const parse = (tone: string): Rgb => [1, 3, 5].map((i) => parseInt(tone.slice(i, i + 2), 16)) as unknown as Rgb;

/** The wash of a tone (`#rrggbb`) in the light (and sepia) theme and in the dark one. */
export const washOf = (tone: string): { light: Rgb; dark: Rgb } => ({ light: atLuminance(parse(tone), LUMINANCE.light), dark: atLuminance(parse(tone), LUMINANCE.dark) });

/** The wash as CSS; `light-dark()` follows the page's theme as the reader's colour tokens do. */
export function washCss(tone: string, strength: number): string {
  const { light, dark } = washOf(tone);
  return `light-dark(rgb(${light.join(" ")} / ${strength}), rgb(${dark.join(" ")} / ${strength}))`;
}
