import { memo, type KeyboardEvent, type MouseEvent } from "react";
import type { VocalizationMode } from "@vendor/sefaria-toolkit/text-transform/index";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { linkDotOpacity, numberLang, segmentNumber, segmentNumberLang, visibleSides, type LabelLang } from "~/lib/reader/labels";
import { isFullSegmentImage } from "~/lib/text/prepare";
import type { ContentLanguage } from "~/lib/reader/settings";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { SegmentText, type SegmentTextProps } from "../SegmentText/SegmentText";
import { VisuallyHidden } from "../VisuallyHidden/VisuallyHidden";
import styles from "./Segment.module.css";

export interface SegmentSide {
  html: string;
  /** Language code of the version (actualLanguage). */
  lang: string;
  dir: "rtl" | "ltr";
}

export interface SegmentProps {
  /** Full ref of this segment, e.g. "Genesis 1:3". Used for identity, scrolling and the accessible name. */
  segmentRef: string;
  /** Accessible name when it is not the ref itself (the Hebrew interface names a verse by its Hebrew ref). */
  label?: string;
  /** Last address component shown in the gutter ("3", "2a"). Omit to hide the number (e.g. liturgy). */
  address?: string;
  primary?: SegmentSide;
  translation?: SegmentSide;
  language: ContentLanguage;
  /** The panel's label language (lib/reader/label-language), which numbers follow. Omitted: the mode's, bilingual → interface. */
  labelLang?: LabelLang;
  vocalization?: VocalizationMode;
  /** Remove Talmud punctuation from the Hebrew side. */
  stripPunctuation?: boolean;
  highlighted?: boolean;
  /** The segment a link pointed at: the column scrolls it to the focus line on arrival. */
  isScrollTarget?: boolean;
  /** Number of connections; drives the dot's opacity. Omit to hide the dot. */
  linkCount?: number;
  itagCommentator?: string;
  /** Words a search matched, highlighted in this segment (SRC-058). */
  terms?: readonly string[];
  /** Activating the segment (click, Enter, Space) opens its connections. */
  onSelect?: (segmentRef: string) => void;
  onRefClick?: SegmentTextProps["onRefClick"];
  onEntityClick?: SegmentTextProps["onEntityClick"];
}

/**
 * One segment of a text: gutter number, connections dot, and one or both versions arranged by the
 * surrounding ReaderSurface (stacked, side by side, or continuous flow).
 *
 * Segments with no visible text render nothing. Replaces the old TextSegment / segment CSS cluster.
 *
 * @feature TXD-043 @feature TXD-045 @feature TXD-047 @feature TXD-049 @feature TXD-050 @feature SHL-095
 */
function SegmentImpl({
  segmentRef, label, address, primary, translation, language, labelLang, vocalization, stripPunctuation, highlighted, isScrollTarget, linkCount, itagCommentator, terms,
  onSelect, onRefClick, onEntityClick,
}: SegmentProps) {
  if (import.meta.env?.DEV && typeof window !== "undefined") {
    // renders per verse, read by e2e/scroll.spec.ts: adding a section must not re-render the verses already there
    const w = window as unknown as { __segmentRenders?: Record<string, number> };
    (w.__segmentRenders ??= {})[segmentRef] = (w.__segmentRenders[segmentRef] ?? 0) + 1;
  }
  const interfaceLang = useInterfaceLang();
  const hasP = Boolean(primary?.html.trim());
  const hasT = Boolean(translation?.html.trim());
  const sides = visibleSides(language, { primary: hasP, translation: hasT });
  // English-only and the translation has an EMPTY entry for this segment: the row stays, with its number and no text
  // (VERIFIED, Arukh HaShulchan 1:11). A segment past the end of the translation falls back to the Hebrew (1:13).
  // An entry that is an empty string is no entry: the translation stops before this segment, so the Hebrew shows (VERIFIED, Arukh
  // HaShulchan 5:1); only a whitespace entry is a deliberately blank row.
  const blank = language === "english" && translation !== undefined && translation.html !== "" && !hasT && hasP;
  if (blank) sides.primary = false;
  if (!blank && !sides.primary && !sides.translation) return null;

  const showPrimary = sides.primary && primary;
  const showTranslation = sides.translation && translation;
  // numbers follow the panel's label language; a source shown alone (no translation text here) keeps the exception in
  // segmentNumberLang
  const numLang = segmentNumberLang(language, labelLang ?? numberLang(language, interfaceLang), hasP && !hasT ? primary!.dir : undefined);

  // Both sides are a picture (e.g. a diagram and its translated copy): show one, the translation's (legacy VersionContent); the
  // source side stays as an empty column so the layout does not change.
  const oneImage = !!(showPrimary && showTranslation && isFullSegmentImage(primary.html) && isFullSegmentImage(translation.html));

  const activate = (e: MouseEvent | KeyboardEvent) => {
    // a surface's decoration beside the verse (SurfaceHost 1.3, lib/surfaces/segments.ts) is not the verse
    if ((e.target as Element).closest("a, [data-note], [data-decorations]")) return;
    // The click that ends a drag-selection is part of selecting words, not of choosing the verse (old TextRange).
    if (typeof window !== "undefined" && window.getSelection()?.type === "Range") return;
    onSelect?.(segmentRef);
  };

  const common = { vocalization, itagCommentator, terms, onRefClick, onEntityClick };
  return (
    <div
      className={styles.segment}
      role="group"
      aria-label={label ?? segmentRef}
      // every verse is a tab stop, as on sefaria.org: Tab reads down the text verse by verse (the links and note markers inside it
      // are not stops; the column reaches them with the arrow keys). The skip link and the panel's own controls come before the text.
      tabIndex={onSelect ? 0 : undefined}
      data-ref={segmentRef}
      data-highlighted={highlighted ? "true" : undefined}
      data-scroll-target={isScrollTarget ? "true" : undefined}
      data-selectable={onSelect ? "true" : undefined}
      data-sides={showPrimary && showTranslation ? "both" : showPrimary ? "primary" : "translation"}
      onClick={onSelect ? activate : undefined}
      onKeyDown={
        onSelect
          ? (e) => {
              if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) {
                e.preventDefault();
                onSelect(segmentRef);
              }
            }
          : undefined
      }
    >
      {address !== undefined ? (
        // the outer box has the first line's font and line height, so the 12px number inside sits on that line's baseline
        <span className={styles.number} aria-hidden="true" data-number="true" data-lang={numLang}>
          <span className={styles.numberInner}>{segmentNumber(address, numLang)}</span>
        </span>
      ) : null}
      {linkCount !== undefined ? (
        <span className={styles.dot} style={{ opacity: linkDotOpacity(linkCount) }} data-no-select="true">
          <span className={styles.dotInner} aria-hidden="true" />
          {linkCount > 0 ? (
            <VisuallyHidden>
              <InterfaceText en={`${linkCount} connections available`} he={`${linkCount} קישורים זמינים`} />
            </VisuallyHidden>
          ) : null}
        </span>
      ) : null}
      <p className={styles.body}>
        {showPrimary ? (
          <span className={`${styles.side} ${styles.primary}`} dir={primary.dir} data-side="primary">
            {oneImage ? null : <SegmentText {...common} stripPunctuation={stripPunctuation && primary.dir === "rtl"} html={primary.html} lang={primary.lang} dir={primary.dir} />}
          </span>
        ) : null}
        {showTranslation ? (
          <span className={`${styles.side} ${styles.translation}`} dir={translation.dir} data-side="translation">
            <SegmentText {...common} html={translation.html} lang={translation.lang} dir={translation.dir} />
          </span>
        ) : null}
        {" "}
      </p>
      {/* SurfaceHost 1.3: an empty slot in the gutter after the text for a surface's decorations (lib/surfaces/segments.ts fills it,
          outside React; React renders it with no children and never touches what is put in it). Not text: never selected or copied. */}
      <span className={styles.decorations} data-decorations="" data-no-select="true" />
      {/* SurfaceHost 1.4: a second empty slot, where the segment's own text starts (`inline-start`). Same rules. */}
      <span className={styles.decorationsStart} data-decorations="inline-start" data-no-select="true" />
    </div>
  );
}

/**
 * Memoised: when the reading focus moves, only the two segments whose props change re-render. The moving
 * focus highlight itself is applied as a DOM attribute by the column, outside React, so it costs nothing.
 */
export const Segment = memo(SegmentImpl);
