/**
 * SurfaceHost 1.4 `reader.selection`: what the viewer has selected in the text, as positions (./positions.ts) and never as words.
 *
 * Only a selection whose first and last characters are both text of segments in one reading column is reported. The ends are judged by
 * the characters selected, not by the browser's boundary points: a triple click ends at the start of whatever follows the verse. It
 * listens to the document only while someone is subscribed, and answers once a frame at most.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import type { SegmentRange, SegmentSelectionApi } from "../../../contract/surface-host.v1";
import { COLUMN, NOT_SEGMENT_TEXT, placedTexts, roundOut, SEGMENT, type PlacedText } from "./positions";

export const MAX_SELECTION_PARTS = 50;

/** Things on the page that are not anyone's text: a selection's end in one is not an end anywhere. An open note is text, not the segment's. */
const NOT_TEXT = '[data-no-select], [aria-hidden="true"], [data-note], sup.itag, .page-marker, script, style';

export interface SegmentSelectionDeps {
  doc: Document;
  /** Runs `cb` before the next paint (requestAnimationFrame; tests pass their own). */
  schedule?: (cb: () => void) => void;
}

/** The first (or last) text node with a selected character that is not a space. */
function endOf(range: Range, last: boolean): Text | null {
  const root = range.commonAncestorContainer;
  const read = (n: Node): Text | null => {
    if (n.nodeType !== 3 || !range.intersectsNode(n)) return null;
    const [s, e] = selectedIn(range, n as Text);
    return s < e && /\S/.test((n as Text).data.slice(s, e)) && !n.parentElement?.closest(NOT_TEXT) ? (n as Text) : null;
  };
  if (root.nodeType === 3) return read(root);
  const walker = root.ownerDocument!.createTreeWalker(root, 4 /* NodeFilter.SHOW_TEXT */);
  // start from the end asked for, not from the top of what may be a long column
  const { startContainer, startOffset, endContainer, endOffset } = range;
  let from: Node = last ? endContainer : startContainer;
  const child = from.childNodes[last ? endOffset : startOffset];
  if (child) from = child;
  // an end after a container's last child: start from the last thing inside it
  else if (last) while (from.lastChild) from = from.lastChild;
  walker.currentNode = from;
  let n: Node | null = from;
  while (n) {
    const got = read(n);
    if (got) return got;
    n = last ? walker.previousNode() : walker.nextNode();
    if (n && !last && range.comparePoint(n, 0) > 0) return null;
    if (n && last && !range.intersectsNode(n)) return null;
  }
  return null;
}

/** The characters of a text node inside the range. */
function selectedIn(range: Range, node: Text): [number, number] {
  return [node === range.startContainer ? range.startOffset : 0, node === range.endContainer ? range.endOffset : node.data.length];
}

/** The segment a text node is the text of, and its column. */
function segmentTextAt(node: Text): { segment: Element; column: Element } | null {
  const at = node.parentElement;
  const segment = at?.closest(SEGMENT);
  const column = segment?.closest(COLUMN);
  if (!at || !segment || !column || at.closest(NOT_SEGMENT_TEXT)) return null;
  return placedTexts(segment).some((t) => t.root.contains(node)) ? { segment, column } : null;
}

function partOf(ref: string, t: PlacedText, range: Range): SegmentRange | null {
  if (!t.shown || !range.intersectsNode(t.root)) return null;
  let first = -1;
  let last = -1;
  for (const { node, from } of t.shown.nodes) {
    if (!range.intersectsNode(node)) continue;
    const [s, e] = selectedIn(range, node);
    if (s >= e) continue;
    if (first < 0) first = from + s;
    last = from + e - 1;
  }
  if (first < 0 || !/\S/.test(t.shown.text.slice(first, last + 1))) return null;
  const [start, end] = roundOut(t.plain, t.shown.at[first]!, t.shown.at[last]! + 1);
  return { ref, lang: t.lang, versionKey: t.versionKey, start, end };
}

function read(doc: Document): SegmentRange[] | null {
  const sel = doc.getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
  const range = sel.getRangeAt(0);
  const firstNode = endOf(range, false);
  const a = firstNode && segmentTextAt(firstNode);
  if (!a) return null;
  const lastNode = endOf(range, true);
  const b = lastNode && segmentTextAt(lastNode);
  if (!b || a.column !== b.column) return null;
  const segments = [...a.column.querySelectorAll<HTMLElement>(SEGMENT)];
  const parts: SegmentRange[] = [];
  for (let i = segments.indexOf(a.segment as HTMLElement); i >= 0 && i < segments.length; i++) {
    const segment = segments[i]!;
    for (const t of placedTexts(segment)) {
      const part = partOf(segment.dataset.ref!, t, range);
      if (part) parts.push(part);
    }
    if (parts.length > MAX_SELECTION_PARTS) return null;
    if (segment === b.segment) break;
  }
  return parts.length ? parts : null;
}

export function createSegmentSelection(d: SegmentSelectionDeps): SegmentSelectionApi {
  const schedule = d.schedule ?? ((cb: () => void) => void (d.doc.defaultView?.requestAnimationFrame ?? setTimeout)(cb));
  const subs = new Set<() => void>();
  let answer: readonly SegmentRange[] | null = null;
  let sig = "null";
  let told = "null";
  let pending = false;
  let observer: MutationObserver | null = null;

  const get = () => {
    const now = read(d.doc);
    const s = JSON.stringify(now);
    if (s !== sig) {
      sig = s;
      answer = now;
    }
    return answer;
  };
  const tick = () => {
    pending = false;
    if (!subs.size) return;
    get();
    watch();
    if (sig === told) return;
    told = sig;
    for (const cb of [...subs]) cb();
  };
  const request = () => {
    if (pending) return;
    pending = true;
    schedule(tick);
  };
  /** Text that goes away or is swapped under a selection changes the answer, and browsers do not all say so: watched only while there is one. */
  const watch = () => {
    const wanted = subs.size > 0 && answer !== null;
    if (wanted && !observer) {
      const Observer = d.doc.defaultView?.MutationObserver;
      if (!Observer) return;
      observer = new Observer(request);
      observer.observe(d.doc.body, { childList: true, subtree: true });
    } else if (!wanted && observer) {
      observer.disconnect();
      observer = null;
    }
  };

  return {
    get,
    subscribe(cb) {
      // each subscription is its own, even for one function subscribed twice
      const sub = () => cb();
      if (!subs.size) {
        get();
        told = sig;
        d.doc.addEventListener("selectionchange", request);
      }
      subs.add(sub);
      watch();
      return () => {
        if (!subs.delete(sub) || subs.size) return;
        d.doc.removeEventListener("selectionchange", request);
        watch();
      };
    },
  };
}
