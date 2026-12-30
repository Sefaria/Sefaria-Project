/**
 * SurfaceHost 1.4 `reader.segments.ranges`: a surface's marks on the words of segments (contract/surface-host.v1.ts).
 *
 * For every place a marked segment is on the page, the mark goes on its words when that place shows the same text (language and version
 * key, ./positions.ts), and lightly on the whole segment when it does not: never on other words. The surface can read which (`status`).
 *
 * Words are marked with the CSS Custom Highlight API, as an asset's words are (src/features/assets/media-highlight.ts): ranges the
 * browser paints, with no change to the DOM, so the text's selection, copy, layout and React's rendering are untouched. That module finds
 * words by matching a quote; here the place is known, so the two share the mechanism and not the matching. A browser without the API
 * marks the whole segment instead. A whole segment is marked with an attribute and a wash its stylesheet draws
 * (src/ui/Segment/Segment.module.css), set outside React, as the column sets its reading focus.
 *
 * Like ./segments.ts it watches the document for segments coming, going and changing, once a frame, and only while a layer is open.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import type { SegmentRangeLayer, SegmentRangeMark, SegmentRangeStatus } from "../../../contract/surface-host.v1";
import { COLUMN, isLang, placedTexts, roundOut, type PlacedText } from "./positions";
import { isLayerId, isSegmentRef } from "./segments";
import { SEGMENT_STRENGTH, washCss, WORD_STRENGTH } from "./wash";

export const MARKS_ATTR = "data-surface-marks";
const MARKS_VAR = "--_surface-marks";
export const MAX_MARKS = 400;
const MAX_POSITION = 100_000;
/** Tones drawn on one whole segment: more would look the same, and cost the browser a layer each. */
const MAX_SEGMENT_TONES = 8;

/** Draws ranges in tones; replaces what it drew before. */
export interface Painter {
  supported(): boolean;
  paint(byTone: ReadonlyMap<string, Range[]>): void;
}

export interface SegmentRangesDeps {
  doc: Document;
  /** The surface's id: every layer id starts with it and a dot. */
  surfaceId: string;
  /** A refused call: reported once per name. */
  report: (name: string, message: string) => void;
  /** Runs `cb` before the next paint (requestAnimationFrame; tests pass their own). */
  schedule?: (cb: () => void) => void;
  painter?: Painter;
}

interface Layer {
  id: string;
  /** In the order given; null where the mark was refused. */
  marks: (SegmentRangeMark | null)[];
  status: readonly SegmentRangeStatus[];
  /** What the subscribers were last told. */
  told: readonly SegmentRangeStatus[];
  subs: Set<() => void>;
}

const NONE: readonly SegmentRangeStatus[] = [];
const NOOP_LAYER: SegmentRangeLayer = { set() {}, status: () => NONE, subscribe: () => () => {}, dispose() {} };

const KEY = /^[A-Za-z0-9._-]{1,64}$/;
const TONE = /^#[0-9a-f]{6}$/i;

/** The mark, copied, when it is one. */
function checked(m: unknown): SegmentRangeMark | null {
  if (!m || typeof m !== "object") return null;
  const { ref, lang, versionKey, start, end, tone } = m as Record<string, unknown>;
  if (!isSegmentRef(ref) || !isLang(lang) || typeof versionKey !== "string" || !KEY.test(versionKey) || typeof tone !== "string" || !TONE.test(tone)) return null;
  if (!Number.isInteger(start) || !Number.isInteger(end) || (start as number) < 0 || (start as number) >= (end as number) || (end as number) > MAX_POSITION) return null;
  return { ref, lang, versionKey, start: start as number, end: end as number, tone: tone.toLowerCase() };
}

/** The mark's words in one text on the page, as ranges that leave out the notes between them; null when it does not show them. */
function wordsIn(t: PlacedText, m: SegmentRangeMark): Range[] | null {
  if (t.lang !== m.lang || t.versionKey !== m.versionKey || m.end > t.plain.length || !t.shown) return null;
  const { at, nodes } = t.shown;
  const [start, end] = roundOut(t.plain, m.start, m.end);
  const out: Range[] = [];
  let current: Range | null = null;
  for (const { node, from, breakBefore } of nodes) {
    let s = -1;
    let e = -1;
    for (let i = 0; i < node.data.length; i++) {
      const p = at[from + i]!;
      if (p >= end) break;
      if (p < start) continue;
      if (s < 0) s = i;
      e = i + 1;
    }
    if (s < 0) continue;
    if (!current || breakBefore) {
      current = node.ownerDocument.createRange();
      current.setStart(node, s);
      out.push(current);
    }
    current.setEnd(node, e);
  }
  return out.length ? out : null;
}

export function createSegmentRanges(d: SegmentRangesDeps): { layer(id: string): SegmentRangeLayer } {
  const layers = new Map<string, Layer>();
  const washed = new Set<HTMLElement>();
  const reported = new Set<string>();
  const schedule = d.schedule ?? ((cb: () => void) => void (d.doc.defaultView?.requestAnimationFrame ?? setTimeout)(cb));
  const painter = d.painter ?? cssHighlightPainter(d.doc);
  let observer: MutationObserver | null = null;
  let pending = false;
  let dirty = false;
  let painted = false;

  const report = (name: string, message: string) => {
    if (reported.has(name)) return;
    reported.add(name);
    d.report(name, message);
  };

  /** Brings the page in line with every layer's marks, and works out each mark's status. */
  function draw(): void {
    dirty = false;
    const canMarkWords = painter.supported();
    const byTone = new Map<string, Range[]>();
    const segmentTones = new Map<HTMLElement, Set<string>>();
    const onPage = new Map<string, HTMLElement[]>();
    const placesOf = (ref: string) => {
      let had = onPage.get(ref);
      if (!had) onPage.set(ref, (had = [...d.doc.querySelectorAll<HTMLElement>(`${COLUMN} [role="group"][data-ref="${CSS.escape(ref)}"]`)]));
      return had;
    };
    for (const layer of layers.values()) {
      const status = layer.marks.map((m): SegmentRangeStatus => {
        if (!m) return "refused";
        const places = placesOf(m.ref);
        let onWords = false;
        for (const segment of places) {
          const words = canMarkWords ? placedTexts(segment).flatMap((t) => wordsIn(t, m) ?? []) : [];
          if (words.length) {
            onWords = true;
            const list = byTone.get(m.tone);
            if (list) list.push(...words);
            else byTone.set(m.tone, words);
          } else {
            const tones = segmentTones.get(segment) ?? new Set();
            segmentTones.set(segment, tones.add(m.tone));
          }
        }
        return onWords ? "words" : places.length ? "segment" : "absent";
      });
      if (status.length !== layer.status.length || status.some((s, i) => s !== layer.status[i])) layer.status = status;
    }
    if (byTone.size || painted) painter.paint(byTone);
    painted = byTone.size > 0;
    for (const el of washed) {
      if (segmentTones.has(el)) continue;
      el.removeAttribute(MARKS_ATTR);
      el.style.removeProperty(MARKS_VAR);
      if (!el.getAttribute("style")) el.removeAttribute("style");
      washed.delete(el);
    }
    for (const [el, tones] of segmentTones) {
      const wash = [...tones].slice(0, MAX_SEGMENT_TONES).map((t) => washCss(t, SEGMENT_STRENGTH)).map((c) => `linear-gradient(${c}, ${c})`).join(", ");
      if (el.style.getPropertyValue(MARKS_VAR) !== wash) el.style.setProperty(MARKS_VAR, wash);
      el.setAttribute(MARKS_ATTR, "");
      washed.add(el);
    }
  }

  function tick(): void {
    pending = false;
    if (dirty) draw();
    for (const layer of [...layers.values()]) {
      if (layer.told === layer.status) continue;
      layer.told = layer.status;
      for (const cb of [...layer.subs]) cb();
    }
  }

  function request(): void {
    dirty = true;
    if (pending) return;
    pending = true;
    schedule(tick);
  }

  function watch(): void {
    if (layers.size > 0 && !observer) {
      const Observer = d.doc.defaultView?.MutationObserver;
      if (!Observer) return;
      observer = new Observer(request);
      observer.observe(d.doc.body, { childList: true, subtree: true });
    } else if (layers.size === 0 && observer) {
      observer.disconnect();
      observer = null;
    }
  }

  function close(layer: Layer): void {
    if (layers.get(layer.id) !== layer) return;
    layers.delete(layer.id);
    layer.subs.clear();
    watch();
    request();
  }

  return {
    layer(id) {
      if (!isLayerId(id, d.surfaceId)) {
        report("ranges-layer-refused", "a layer id is the surface's id, a dot and a name");
        return NOOP_LAYER;
      }
      const before = layers.get(id);
      if (before) close(before);
      const layer: Layer = { id, marks: [], status: NONE, told: NONE, subs: new Set() };
      layers.set(id, layer);
      watch();
      const open = () => layers.get(id) === layer;
      return {
        set(marks) {
          if (!open()) return;
          if (!Array.isArray(marks)) {
            report("ranges-marks-refused", "marks is a list of marks");
            return;
          }
          let kept = 0;
          layer.marks = (marks as unknown[]).map((m) => {
            const mark = kept < MAX_MARKS ? checked(m) : null;
            if (mark) kept++;
            return mark;
          });
          if (kept < marks.length) report("ranges-marks-refused", `a mark is malformed, or there are more than ${MAX_MARKS}`);
          request();
        },
        status() {
          if (!open()) return NONE;
          if (dirty) draw();
          return layer.status;
        },
        subscribe(cb) {
          if (!open()) return () => {};
          const sub = () => cb();
          layer.subs.add(sub);
          return () => void layer.subs.delete(sub);
        },
        dispose: () => close(layer),
      };
    },
  };
}

/** The CSS Custom Highlight API: one named highlight per tone, and a stylesheet of this module's own with a rule for each. */
function cssHighlightPainter(doc: Document): Painter {
  const win = doc.defaultView as (Window & typeof globalThis) | null;
  const registry = () => win?.CSS?.highlights;
  const names = new Set<string>();
  let sheet: CSSStyleSheet | null = null;
  const nameOf = (tone: string) => `surface-mark-${tone.slice(1)}`;
  return {
    supported: () => !!win && !!registry() && typeof win.Highlight === "function" && "adoptedStyleSheets" in doc,
    paint(byTone) {
      const highlights = registry();
      if (!win || !highlights) return;
      const next = new Set([...byTone.keys()].map(nameOf));
      if (next.size !== names.size || [...next].some((n) => !names.has(n))) {
        if (!sheet) {
          sheet = new win.CSSStyleSheet();
          doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, sheet];
        }
        // on words the text takes the theme's strongest colour, as an asset's marked words do
        const rules = [...byTone.keys()].map((t) => `::highlight(${nameOf(t)}) { background-color: ${washCss(t, WORD_STRENGTH)}; color: var(--sefaria-color-text-strong); }`);
        sheet.replaceSync(`@media screen { ${rules.join("\n")} }`);
      }
      for (const n of names) if (!next.has(n)) highlights.delete(n);
      names.clear();
      for (const [tone, ranges] of byTone) {
        const h = new win.Highlight();
        for (const r of ranges) h.add(r);
        highlights.set(nameOf(tone), h);
        names.add(nameOf(tone));
      }
    },
  };
}
