/**
 * The regions of a daf and the Sefaria refs behind them (docs/TZURAT_HADAF.md). Every piece of text on the page is a segment with its
 * own ref: the gemara's ("Berakhot 2a:3"), Rashi's and Tosafot's ("Rashi on Berakhot 2a:3:1"), each commentary segment also naming
 * the gemara segment it comments on, so choosing a comment chooses its line of gemara and a chosen line lights up its comments.
 *
 * @feature TXD-071 Tzurat hadaf (lab)
 */
import type { Segment, TextPassage } from "~/lib/text/model";
import type { Amud } from "./layout";

export const COMMENTARIES = ["Rashi", "Tosafot"] as const;
export type Commentary = (typeof COMMENTARIES)[number];

/** Is this section a whole amud of the Babylonian Talmud ("Berakhot 2a"), the page the layout draws? */
export function dafOf(p: Pick<TextPassage, "categories" | "sectionNames" | "sections" | "isComplex" | "sectionRef">): { daf: string; amud: Amud } | null {
  if (p.isComplex || p.categories[0] !== "Talmud" || !p.categories.includes("Bavli")) return null;
  if (p.sectionNames[0] !== "Daf" || p.sections.length !== 1) return null;
  const m = /^(\d+)([ab])$/.exec(p.sections[0] ?? "");
  return m ? { daf: p.sectionRef, amud: m[2] as Amud } : null;
}

/** The commentary's text for a daf: "Rashi on Berakhot 2a". */
export const commentaryRef = (c: Commentary, daf: string): string => `${c} on ${daf}`;

/** The gemara segment a commentary segment is on: "Rashi on Berakhot 2a:3:1" → "Berakhot 2a:3"; null when it is not one. */
export function baseOf(ref: string, daf: string): string | null {
  for (const c of COMMENTARIES) {
    const prefix = `${c} on ${daf}:`;
    if (!ref.startsWith(prefix)) continue;
    const m = /^(\d+):\d+$/.exec(ref.slice(prefix.length));
    return m ? `${daf}:${m[1]}` : null;
  }
  return null;
}

export interface DafPiece {
  ref: string;
  /** The gemara segment it belongs to (itself for the gemara). */
  base: string;
  /** Hebrew HTML, as the API gives it (sanitised when rendered). */
  html: string;
}

/** The pieces of one text on the page, in order: its Hebrew (primary) side, segments without text left out. */
export function piecesOf(segments: readonly Segment[], daf: string, own: boolean): DafPiece[] {
  return segments.flatMap((s) => {
    if (!s.primary || !s.primary.trim()) return [];
    if (own) return s.sectionRef === daf ? [{ ref: s.ref, base: s.ref, html: s.primary }] : [];
    const base = baseOf(s.ref, daf);
    return base ? [{ ref: s.ref, base, html: s.primary }] : [];
  });
}
