/** Segments as src/ui/Segment and TextColumn put them on the page, for the tests of the selection and the word marks. */
import { noteSegmentSource } from "~/lib/text/segment-source";
import { prepareSegmentHtml, type PrepareOptions } from "~/lib/text/prepare";

export interface TestSide {
  side: "primary" | "translation";
  html: string;
  lang: string;
  opts?: PrepareOptions;
}

export function panel(): HTMLElement {
  const frame = document.createElement("div");
  frame.setAttribute("data-reader-frame", "");
  document.body.append(frame);
  return frame;
}

export function fillSide(el: HTMLElement, s: TestSide): void {
  el.innerHTML = prepareSegmentHtml(s.html, s.opts).html;
  noteSegmentSource(el, { html: s.html, lang: s.lang });
}

export function segment(frame: Element, ref: string, sides: TestSide[]): HTMLElement {
  const el = document.createElement("div");
  el.setAttribute("role", "group");
  el.setAttribute("data-ref", ref);
  el.innerHTML = `<span aria-hidden="true" data-number="true"><span>3</span></span><p></p><span data-decorations="" data-no-select="true"></span>`;
  for (const s of sides) {
    const side = document.createElement("span");
    side.setAttribute("data-side", s.side);
    const text = document.createElement("span");
    text.lang = s.lang;
    fillSide(text, s);
    side.append(text);
    el.querySelector("p")!.append(side);
  }
  frame.append(el);
  return el;
}

/** The text element of one side of a segment. */
export const textOf = (seg: Element, side: "primary" | "translation") => seg.querySelector<HTMLElement>(`[data-side="${side}"] > [lang]`)!;

/** The text node holding `word`, and where it starts there. */
export function findWord(root: Element, word: string): { node: Text; offset: number } {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
    const offset = n.data.indexOf(word);
    if (offset >= 0) return { node: n, offset };
  }
  throw new Error(`no "${word}"`);
}
