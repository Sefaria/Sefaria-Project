import { z } from "zod";

/** Exact, occurrence-aware source text. No HTML or arbitrary DOM selectors cross the port. */
export const mediaHighlight = z.discriminatedUnion("type", [
  z.object({ type: z.literal("clear-highlight") }),
  z.object({
    type: z.literal("highlight"), ref: z.string().min(1).max(500),
    quote: z.string().min(1).max(700),
    occurrence: z.number().int().min(0).max(100).default(0),
    word: z.number().int().min(0).max(150).optional(),
  }),
]);
export type MediaHighlight = z.infer<typeof mediaHighlight>;
type Point = { node: Text; offset: number };
type Token = { key: string; start: Point; end: Point };
const normal = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const words = (s: string) => [...s.matchAll(/[\p{L}\p{M}\p{N}]+/gu)];

/** Match visible source tokens across inline markup; retain the original text and vowel points. */
export function sourceRanges(root: Element, quote: string, occurrence = 0, word?: number): { phrase: Range; word?: Range } | null {
  const walker = root.ownerDocument.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => n.parentElement?.closest("[data-note],sup,[aria-hidden=true],script,style") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
  });
  let text = "";
  const points: Point[] = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const value = n.nodeValue ?? "";
    for (let offset = 0; offset < value.length; offset++) { text += value[offset]; points.push({ node: n as Text, offset }); }
  }
  const tokens: Token[] = words(text).map((m) => ({ key: normal(m[0]), start: points[m.index]!, end: { ...points[m.index + m[0].length - 1]!, offset: points[m.index + m[0].length - 1]!.offset + 1 } }));
  const wanted = words(quote).map((m) => normal(m[0]));
  if (!wanted.length || (word !== undefined && word >= wanted.length)) return null;
  for (let i = 0, found = 0; i <= tokens.length - wanted.length; i++) {
    if (!wanted.every((w, j) => tokens[i + j]!.key === w)) continue;
    if (found++ !== occurrence) continue;
    const range = (a: number, b: number) => {
      const r = root.ownerDocument.createRange();
      r.setStart(tokens[a]!.start.node, tokens[a]!.start.offset);
      r.setEnd(tokens[b]!.end.node, tokens[b]!.end.offset);
      return r;
    };
    return { phrase: range(i, i + wanted.length - 1), ...(word !== undefined ? { word: range(i + word, i + word) } : {}) };
  }
  return null;
}

type Ranges = { phrase: Range; word?: Range };
const active = new Map<symbol, Ranges>();
function paint() {
  if (typeof CSS === "undefined" || !CSS.highlights || typeof Highlight === "undefined") return;
  CSS.highlights.set("sefaria-song-phrase", new Highlight(...[...active.values()].map((r) => r.phrase)));
  const word = new Highlight(...[...active.values()].flatMap((r) => r.word ? [r.word] : []));
  word.priority = 1;
  CSS.highlights.set("sefaria-song-word", word);
}

export function createMediaHighlighter() {
  const id = Symbol();
  let current: Exclude<MediaHighlight, { type: "clear-highlight" }> | null = null;
  let lastRoot: Element | null = null;
  let lastKey = "";
  const clear = () => { current = null; lastRoot = null; lastKey = ""; active.delete(id); paint(); };
  return {
    clear,
    set(command: MediaHighlight) { if (command.type === "clear-highlight") clear(); else current = command; },
    refresh(panelId: string | undefined, allowedRefs: readonly string[]) {
      if (!current) return;
      if (!panelId || !allowedRefs.includes(current.ref)) { clear(); return; }
      const panel = document.querySelector(`section[data-panel-id="${CSS.escape(panelId)}"]`);
      const segment = [...(panel?.querySelectorAll("[role=group][data-ref]") ?? [])].find((el) => el.getAttribute("data-ref") === current!.ref);
      const root = segment?.querySelector('[data-side="primary"] [lang="he"], [data-side="primary"] [lang="hebrew"]') ?? null;
      if (!root) { active.delete(id); lastRoot = null; paint(); return; }
      const key = JSON.stringify(current);
      const previous = active.get(id);
      if (root === lastRoot && key === lastKey && previous?.phrase.startContainer.isConnected) return;
      lastRoot = root; lastKey = key;
      const ranges = sourceRanges(root, current.quote, current.occurrence, current.word);
      if (ranges) active.set(id, ranges); else active.delete(id);
      paint();
      // Long passages (e.g. Rambam's entire order of service) need an interior reading position.
      // Move only the linked column; never scroll the outer page away from its media player.
      const scroller = panel?.querySelector<HTMLElement>("[data-reader-scroller]");
      const focus = ranges?.word ?? ranges?.phrase;
      if (scroller && focus && /auto|scroll/.test(getComputedStyle(scroller).overflowY) && typeof focus.getBoundingClientRect === "function") {
        const bounds = scroller.getBoundingClientRect(), rect = focus.getBoundingClientRect();
        if (rect.height > 0 && (rect.top < bounds.top + 36 || rect.bottom > bounds.bottom - 36))
          scroller.scrollTop += rect.top - bounds.top - Math.min(120, bounds.height / 3);
      }
    },
  };
}
