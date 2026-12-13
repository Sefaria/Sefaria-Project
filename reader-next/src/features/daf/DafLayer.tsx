/**
 * Tzurat hadaf as a base text layer (lab `tzurat_hadaf`; docs/TZURAT_HADAF.md): a page of the Babylonian Talmud drawn in the Vilna
 * shape — the gemara in the centre, Rashi toward the binding, Tosafot outside, wrapping around it — in place of the running text.
 *
 * Every piece of text is a Sefaria segment with its ref (`data-ref`), and each commentary piece names its line of gemara
 * (`data-base`). Choosing any piece chooses that line of gemara through the panel's own `onSelectSegment`, so the address, the
 * sidebar, linked panels and assets, and a room's followers see exactly what they see when a verse is chosen in the running text;
 * the chosen line and its comments are highlighted.
 *
 * The shape comes from measuring: each pass renders the three layers with their spacers, measures where each text ends, and moves the
 * spacers (lib/daf/layout.ts), until they agree. It is the structure of the Vilna page, not its line breaks: those are not in
 * Sefaria's data (see the doc).
 *
 * @feature TXD-071 Tzurat hadaf (lab)
 */
import { useQuery } from "@tanstack/react-query";
import { useCallback, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { caseOf, firstSpacers, MAX_PASSES, nextSpacers, pageHeight, settled, sidesFor, type Bottoms, type DafCase, type Spacers } from "~/lib/daf/layout";
import { commentaryRef, dafOf, piecesOf, type DafPiece } from "~/lib/daf/regions";
import { sanitizeHtml } from "~/lib/html/sanitize";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { TextPassage } from "~/lib/text/model";
import { textQueryOptions } from "~/lib/text/queries";
import styles from "./DafLayer.module.css";

/** A spacer that is still "all the way down" is drawn this tall (CSS has no infinity). */
const TALL = 100_000;
const px = (n: number) => `${Math.min(n, TALL)}px`;

/** Lines of commentary above the gemara, as on the printed page. */
const BAND_LINES = 4;

interface Props {
  passage: TextPassage;
  /** The chosen gemara segments (the panel's selection). */
  selected: readonly string[];
  onSelectSegment: (ref: string) => void;
  /** Back to the running text. */
  onRunningText: () => void;
}

function Pieces({ pieces, region, selected, choose }: { pieces: DafPiece[]; region: string; selected: ReadonlySet<string>; choose: (p: DafPiece) => void }) {
  return (
    <>
      {pieces.map((p) => (
        <span
          key={p.ref}
          className={styles.piece}
          role="button"
          tabIndex={0}
          data-ref={p.ref}
          data-base={p.base}
          data-daf-region={region}
          data-selected={selected.has(p.base) ? "true" : undefined}
          onClick={() => choose(p)}
          onKeyDown={(e: KeyboardEvent) => {
            if (e.key !== "Enter" && e.key !== " ") return;
            e.preventDefault();
            choose(p);
          }}
          // the API's Hebrew, through the same sanitiser as every segment (lib/html/sanitize.ts)
          dangerouslySetInnerHTML={{ __html: `${sanitizeHtml(p.html)} ` }}
        />
      ))}
    </>
  );
}

export function DafLayer({ passage, selected, onSelectSegment, onRunningText }: Props) {
  const he = useInterfaceLang() === "hebrew";
  const info = dafOf(passage)!;
  const rashi = useQuery(textQueryOptions(commentaryRef("Rashi", info.daf)));
  const tosafot = useQuery(textQueryOptions(commentaryRef("Tosafot", info.daf)));
  const main = useMemo(() => piecesOf(passage.segments, info.daf, true), [passage.segments, info.daf]);
  const rashiPieces = useMemo(() => (rashi.data ? piecesOf(rashi.data.segments, info.daf, false) : []), [rashi.data, info.daf]);
  const tosafotPieces = useMemo(() => (tosafot.data ? piecesOf(tosafot.data.segments, info.daf, false) : []), [tosafot.data, info.daf]);
  const sides = sidesFor(info.amud);
  const bySide = {
    [sides.inner]: { region: "rashi", name: he ? "רש״י" : "Rashi", pieces: rashiPieces },
    [sides.outer]: { region: "tosafot", name: he ? "תוספות" : "Tosafot", pieces: tosafotPieces },
  } as Record<"left" | "right", { region: string; name: string; pieces: DafPiece[] }>;
  const chosen = useMemo(() => new Set(selected), [selected]);
  const choose = useCallback((p: DafPiece) => onSelectSegment(p.base), [onSelectSegment]);

  const page = useRef<HTMLDivElement>(null);
  const mainEnd = useRef<HTMLSpanElement>(null);
  const leftEnd = useRef<HTMLSpanElement>(null);
  const rightEnd = useRef<HTMLSpanElement>(null);
  const band = useRef<HTMLDivElement>(null);
  const [layout, setLayout] = useState<{ spacers: Spacers; passes: number; bottoms: Bottoms | null; width: number }>({ spacers: firstSpacers(0), passes: 0, bottoms: null, width: 0 });
  const loading = rashi.isPending || tosafot.isPending;
  const content = `${main.length}/${rashiPieces.length}/${tosafotPieces.length}`;

  // start again whenever the texts or the width change
  useLayoutEffect(() => {
    const el = page.current;
    if (!el) return;
    const restart = () => {
      const lineHeight = parseFloat(getComputedStyle(band.current ?? el).lineHeight) || 19;
      setLayout({ spacers: firstSpacers(Math.round(lineHeight * BAND_LINES)), passes: 0, bottoms: null, width: el.clientWidth });
    };
    restart();
    const ro = new ResizeObserver(() => {
      if (Math.abs(el.clientWidth - layoutWidth.current) > 1) restart();
    });
    ro.observe(el);
    // the web fonts change every text's height when they arrive
    let live = true;
    void document.fonts?.ready.then(() => live && restart());
    return () => {
      live = false;
      ro.disconnect();
    };
  }, [content]);
  const layoutWidth = useRef(0);
  layoutWidth.current = layout.width;

  // one pass: measure where each text ends, move the spacers, until they agree
  const counts = { main: main.length, left: bySide.left.pieces.length, right: bySide.right.pieces.length };
  useLayoutEffect(() => {
    const el = page.current;
    if (!el || loading || layout.passes >= MAX_PASSES || layout.spacers.top === 0) return;
    const top = el.getBoundingClientRect().top;
    const endOf = (r: { current: HTMLSpanElement | null }, count: number) => (count === 0 || !r.current ? 0 : r.current.getBoundingClientRect().bottom - top);
    const bottoms: Bottoms = { main: endOf(mainEnd, counts.main), left: endOf(leftEnd, counts.left), right: endOf(rightEnd, counts.right) };
    const next = nextSpacers(layout.spacers, bottoms);
    if (layout.bottoms && settled(next, layout.spacers)) return;
    setLayout((l) => ({ ...l, spacers: next, passes: l.passes + 1, bottoms }));
  }, [loading, layout, counts.main, counts.left, counts.right]);

  const s = layout.spacers;
  const done = !loading && !!layout.bottoms;
  const dafCase: DafCase | undefined = layout.bottoms ? caseOf(layout.bottoms) : undefined;
  const height = layout.bottoms ? pageHeight(layout.bottoms) + 8 : undefined;
  const failed = rashi.isError || tosafot.isError;

  const commentary = (side: "left" | "right") => {
    const c = bySide[side];
    const toCentre = side === "left" ? "Right" : "Left";
    return (
      <div className={`${styles.layer} ${styles.commentary} ${styles[side]}`} data-daf-layer={c.region} ref={side === sides.inner ? band : undefined}>
        <span className={styles.label}>{c.name}</span>
        <span className={`${styles.spacer} ${styles[`float${toCentre}`]}`} style={{ width: 0, height: px(s.top) }} aria-hidden />
        <span className={`${styles.spacer} ${styles[`float${toCentre}`]} ${styles[`clear${toCentre}`]}`} style={{ width: "53%", height: px(s.beside) }} aria-hidden />
        <Pieces pieces={c.pieces} region={c.region} selected={chosen} choose={choose} />
        <span ref={side === "left" ? leftEnd : rightEnd} />
      </div>
    );
  };

  return (
    <div className={styles.wrap}>
      <div className={styles.tools}>
        <button type="button" onClick={onRunningText}>{he ? "טקסט רציף" : "Running text"}</button>
      </div>
      {loading ? <p className={styles.status} role="status">{he ? "טוען את רש״י ותוספות…" : "Loading Rashi and Tosafot…"}</p> : null}
      {failed ? <p className={styles.status} role="status">{he ? "לא ניתן לטעון חלק מהפירושים" : "Some commentary could not be loaded"}</p> : null}
      <div
        ref={page}
        className={styles.page}
        dir="rtl"
        lang="he"
        role="region"
        aria-label={he ? `צורת הדף: ${passage.heSectionRef}` : `Page layout: ${passage.sectionRef}`}
        data-daf={info.daf}
        data-daf-case={done ? dafCase : undefined}
        data-daf-ready={done ? "true" : undefined}
        style={{ height }}
      >
        <div className={`${styles.layer} ${styles.main}`} data-daf-layer="main" style={{ paddingTop: px(s.top) }}>
          <span className={styles.label}>{he ? "גמרא" : "Gemara"}</span>
          <span className={`${styles.spacer} ${styles.floatLeft}`} style={{ width: "25%", height: px(s.left) }} aria-hidden />
          <span className={`${styles.spacer} ${styles.floatRight}`} style={{ width: "25%", height: px(s.right) }} aria-hidden />
          <Pieces pieces={main} region="main" selected={chosen} choose={choose} />
          <span ref={mainEnd} />
        </div>
        {commentary("left")}
        {commentary("right")}
      </div>
    </div>
  );
}
