/**
 * The reader's passage from the relational text model: `GET /api/tm/passage/<ref>` (Django `text_model/api/text.py`; contract in
 * docs/text-data-model/new-apis.md, "Text").
 *
 * One answer holds what opening a text needed four requests for: the passage as a flat list of addressed segments (each with its
 * ref, its address and the HTML of the two versions shown), the two versions and those available, the book's shape, the previous and
 * next sections with text, the book's corpus, and, for an address with no text, an explicit `empty` answer naming where to go
 * instead. {@link passageFromTm} turns it into the same {@link TextPassage} the old answer normalises to, so nothing above
 * `src/lib/text` knows which API answered.
 */
import { SefariaApiError } from "~/lib/api/client";
import { API_ORIGIN, PUBLIC_CONFIG } from "~/lib/config";
import { tmGet, tmRef, tmUrl } from "~/lib/api/tm";
import type { AltMarker, Segment, TextPassage, VersionMeta } from "./model";

/** A version as `/api/tm/` names it: its metadata plus `key`, the `<language family>|<version title>` form of requests and URLs. */
export type TmVersion = VersionMeta & { key: string };

interface TmSegment {
  ref: string;
  address: string[];
  sectionRef: string;
  primary?: string;
  translation?: string;
  alt?: AltMarker;
}

/** What every passage answer says about the ref, with text or without. */
interface TmPassageRef {
  ref: string;
  heRef: string;
  sectionRef: string;
  heSectionRef: string;
  sections: string[];
  toSections: string[];
  isSpanning: boolean;
  /** The ref as asked, when the answer is for another one: a ref above section level is answered with its first section with text. */
  asked?: string;
  prev: string | null;
  next: string | null;
}

/** An address the library knows that has no text in any version. */
export interface TmEmptyPassage extends TmPassageRef {
  empty: true;
  /** Whether the display section of the address has text (a verse past the end of its chapter) or is itself empty. */
  sectionHasText: boolean;
}

export interface TmPassage extends TmPassageRef {
  empty?: undefined;
  book: string;
  indexTitle: string;
  heIndexTitle: string;
  categories: string[];
  primaryCategory: string;
  corpus: string | null;
  isComplex: boolean;
  isDependant: boolean;
  collectiveTitle: string;
  textDepth: number;
  sectionNames: string[];
  addressTypes: string[];
  versions: { primary?: TmVersion; translation?: TmVersion };
  availableVersions: TmVersion[];
  segments: TmSegment[];
  warnings: unknown[];
}

export type TmPassageAnswer = TmPassage | TmEmptyPassage;

/** The versions to ask for: a `<language family>|<version title>`, or nothing for Sefaria's default of that side. */
interface Sides {
  primary?: string;
  translation?: string;
}

const params = (sel: Sides) => ({ primary: sel.primary, translation: sel.translation });

/** GET the passage answer for a ref (a 404 is a book or address the library does not know). */
export const fetchTmPassage = (ref: string, sel: Sides, signal?: AbortSignal): Promise<TmPassageAnswer> =>
  tmGet<TmPassageAnswer>(`passage/${tmRef(ref)}`, params(sel), { signal });

/** The URL {@link fetchTmPassage} requests, against the public origin: what the browser preloads (it must match byte for byte). */
export const tmPassageUrl = (ref: string, sel: Sides): string =>
  PUBLIC_CONFIG.apiOrigin + tmUrl(`passage/${tmRef(ref)}`, params(sel)).slice(API_ORIGIN.length);

const withoutKey = ({ key: _key, ...meta }: TmVersion): VersionMeta => meta;

/**
 * The error for an address with no text. It reads as the old API's 404 "We have no text for …" so every caller treats the two alike;
 * its payload is the answer itself, which names the neighbouring sections (the old path asked `/api/texts/<ref>` for them).
 */
export const emptySectionError = (answer: TmEmptyPassage): SefariaApiError => new SefariaApiError(`Text ${answer.ref}: We have no text for ${answer.ref}.`, 404, answer);

/** The empty answer an error carries, when it is one made by {@link emptySectionError}. */
export function emptyAnswerOf(e: unknown): TmEmptyPassage | undefined {
  const p = e instanceof SefariaApiError ? (e.payload as Partial<TmEmptyPassage> | undefined) : undefined;
  return p && p.empty === true && typeof p.ref === "string" ? (p as TmEmptyPassage) : undefined;
}

/** The reader's model of a passage answer; an `empty` one throws {@link emptySectionError}. */
export function passageFromTm(answer: TmPassageAnswer): TextPassage {
  if (answer.empty) throw emptySectionError(answer);
  const segments: Segment[] = answer.segments.map((s) => {
    const seg: Segment = { ref: s.ref, address: s.address, sectionRef: s.sectionRef };
    if (s.primary !== undefined) seg.primary = s.primary;
    if (s.translation !== undefined) seg.translation = s.translation;
    if (s.alt) seg.alt = s.alt;
    return seg;
  });
  const sectionRefs = [...new Set(segments.map((s) => s.sectionRef))];
  return {
    ref: answer.ref,
    heRef: answer.heRef,
    sectionRef: answer.sectionRef,
    heSectionRef: answer.heSectionRef,
    sectionRefs: sectionRefs.length ? sectionRefs : [answer.sectionRef],
    book: answer.book,
    indexTitle: answer.indexTitle,
    heIndexTitle: answer.heIndexTitle,
    categories: answer.categories,
    primaryCategory: answer.primaryCategory,
    isComplex: answer.isComplex,
    isDependant: answer.isDependant,
    isSpanning: answer.isSpanning,
    collectiveTitle: answer.collectiveTitle || undefined,
    textDepth: answer.textDepth,
    sectionNames: answer.sectionNames,
    addressTypes: answer.addressTypes,
    sections: answer.sections,
    toSections: answer.toSections,
    next: answer.next,
    prev: answer.prev,
    // the answer is for a ref with text at or below section level: it is its own first available section
    firstAvailableSectionRef: answer.ref,
    primaryVersion: answer.versions.primary && withoutKey(answer.versions.primary),
    translationVersion: answer.versions.translation && withoutKey(answer.versions.translation),
    availableVersions: answer.availableVersions.map(withoutKey),
    segments,
    warnings: answer.warnings ?? [],
    corpus: answer.corpus,
  };
}
