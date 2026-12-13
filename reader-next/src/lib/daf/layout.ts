/**
 * Tzurat hadaf: the Vilna page's shape (docs/TZURAT_HADAF.md), as pure functions.
 *
 * The page: the gemara in a centre column; Rashi on the inner side (toward the binding: the right on amud a, the left on amud b) and
 * Tosafot on the outer side. The commentaries start above the gemara across the full width of their half, then narrow beside it, and
 * whichever text runs on after the others widens into the room they leave.
 *
 * The approach is the one the MIT-licensed daf-renderer (Dan Jutan and Shaun Regenbaum, github.com/TalmudLab/daf-renderer) describes:
 * three layers stacked on one another, each text wrapping around floated "spacers" that keep it out of the others' way. No code of it
 * is copied. Where daf-renderer estimates each text's height from its area to choose among three cases (double-wrap, stairs,
 * double-extend), this measures the rendered texts and moves the spacers until they agree (`nextSpacers`), so the case falls out of
 * the measurement and the texts never overlap.
 *
 * @feature TXD-071 Tzurat hadaf (lab)
 */

export type Amud = "a" | "b";
export type Side = "left" | "right";

/** Which physical side each commentary takes: Rashi toward the binding. */
export function sidesFor(amud: Amud): { inner: Side; outer: Side } {
  return amud === "a" ? { inner: "right", outer: "left" } : { inner: "left", outer: "right" };
}

/** Where each text ends, in px from the top of the page (the measurement a pass of layout produces). */
export interface Bottoms {
  main: number;
  left: number;
  right: number;
}

/**
 * The spacers, in px:
 *  - `top`: the band above the gemara where the commentaries run across their whole half;
 *  - `beside`: how far, below the band, each commentary stays narrow beside the gemara (the gemara's height there);
 *  - `left` / `right`: how far, below the band, the gemara stays narrow on that side (until that side's commentary has ended).
 */
export interface Spacers {
  top: number;
  beside: number;
  left: number;
  right: number;
}

/** The gap kept between a commentary's end and the gemara widening under it, px. */
export const WIDEN_GAP = 8;

/** The first pass: the gemara narrow all the way down, the commentaries beside it for as long as it is unknown. */
export function firstSpacers(top: number): Spacers {
  return { top, beside: Number.MAX_SAFE_INTEGER / 4, left: Number.MAX_SAFE_INTEGER / 4, right: Number.MAX_SAFE_INTEGER / 4 };
}

/**
 * The next pass from what the last one measured. Each text avoids where the others actually are:
 *  - the commentaries stay narrow for as long as the gemara is there (`beside` = the gemara's height below the band);
 *  - the gemara stays narrow on a side for as long as that side's commentary is there, then widens into it (an empty commentary: at
 *    once).
 * Repeated until nothing moves more than `tolerance` px (`settled`); every pass only shortens spacers, so it ends.
 */
export function nextSpacers(prev: Spacers, measured: Bottoms): Spacers {
  const below = (y: number) => Math.max(0, Math.ceil(y - prev.top));
  const widenAt = (bottom: number) => (bottom <= prev.top ? 0 : below(bottom) + WIDEN_GAP);
  return {
    top: prev.top,
    beside: Math.min(prev.beside, below(measured.main)),
    left: Math.min(prev.left, widenAt(measured.left)),
    right: Math.min(prev.right, widenAt(measured.right)),
  };
}

export function settled(a: Spacers, b: Spacers, tolerance = 2): boolean {
  return Math.abs(a.beside - b.beside) <= tolerance && Math.abs(a.left - b.left) <= tolerance && Math.abs(a.right - b.right) <= tolerance;
}

/** At most this many passes; a page that has not settled by then keeps the last (spacers only shrink, so it never overlaps). */
export const MAX_PASSES = 8;

export type DafCase = "double-wrap" | "stairs" | "double-extend";

/** daf-renderer's three cases, named from the result: both commentaries run past the gemara, one does, or neither. */
export function caseOf(measured: Bottoms): DafCase {
  const past = Number(measured.left > measured.main) + Number(measured.right > measured.main);
  return past === 2 ? "double-wrap" : past === 1 ? "stairs" : "double-extend";
}

/** The page's height: the lowest text. */
export const pageHeight = (measured: Bottoms): number => Math.ceil(Math.max(measured.main, measured.left, measured.right));
