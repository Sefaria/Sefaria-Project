/**
 * Positions in a segment's text that two readers agree on whatever their display settings (SurfaceHost 1.4 `SegmentRange`).
 *
 * They count over the segment's **plain text**: the version's stored text with markup, footnotes and page marks removed and nothing
 * else changed. What is on the page can show less of it (vowels, cantillation or Talmud punctuation hidden) and more (note markers, an
 * open note, page marks). `alignRendering` maps one to the other: the display settings only ever leave marks, punctuation and spaces
 * out, so walking both texts together finds each shown character's place. A letter or digit missing, or a character that is not
 * there, means the page shows some other text: no mapping, and the caller marks or reports nothing on words.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import { isTag, isText, type ChildNode } from "domhandler";
import { parseHtml } from "@vendor/sefaria-toolkit/text-transform/html";
import { normalizeText } from "@vendor/sefaria-toolkit/text-transform/index";
import { repairHtml } from "~/lib/html/repair";
import { segmentSourceOf } from "~/lib/text/segment-source";

/** What the reader adds to a segment's text: note markers and open notes, commentary markers, page marks, an image's caption. */
export const NOT_SEGMENT_TEXT = '[data-note], [role="note"], sup.itag, .page-marker, .image-in-text-title';

export function plainTextOf(html: string): string {
  let out = "";
  const walk = (nodes: ChildNode[]) => {
    for (const n of nodes) {
      if (isText(n)) out += n.data;
      else if (isTag(n)) walk(n.children);
    }
  };
  // normalizeText leaves notes, page marks, commentary markers and images as empty placeholders: what is left is the text
  walk(parseHtml(normalizeText(repairHtml(html)).bodyHtml));
  return out.replace(/\r\n?/g, "\n"); // as the browser's own parser does
}

/**
 * A key for a plain text: 106 bits of hash and its length. "p1" names this recipe and the rule for plain text above: change either, and
 * change it, so that two readers of different releases never take each other's positions for the same.
 */
export function versionKeyOf(plain: string): string {
  return `p1-${plain.length.toString(36)}-${hash53(plain, 0)}-${hash53(plain, 0x9e3779b9)}`;
}

/** cyrb53: a fast, well-mixed 53-bit string hash (not for secrets). */
function hash53(s: string, seed: number): string {
  let a = 0xdeadbeef ^ seed;
  let b = 0x41c6ce57 ^ seed;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761);
    b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}

export interface ShownText {
  node: Text;
  /** Where the node's first character is in `Alignment.text`. */
  from: number;
  /** Something that is not the segment's text (a note marker, an open note) stands between the node before and this one. */
  breakBefore: boolean;
}

export interface Alignment {
  /** The segment's text as the page shows it. */
  text: string;
  /** For each character of `text`, its position in the plain text. */
  at: Int32Array;
  nodes: ShownText[];
}

const LETTER = /[\p{L}\p{N}\p{Cs}]/u;

export function alignRendering(root: Element, plain: string): Alignment | null {
  const nodes: ShownText[] = [];
  let text = "";
  let broken = false;
  const walk = (parent: Node) => {
    for (const n of parent.childNodes) {
      if (n.nodeType === 3) {
        const node = n as Text;
        if (!node.data) continue;
        nodes.push({ node, from: text.length, breakBefore: broken && nodes.length > 0 });
        text += node.data;
        broken = false;
      } else if (n.nodeType === 1) {
        if (!(n as Element).matches(NOT_SEGMENT_TEXT)) walk(n);
        else if (n.textContent) broken = true;
      }
    }
  };
  walk(root);
  const at = new Int32Array(text.length);
  let p = 0;
  for (let i = 0; i < text.length; i++) {
    while (p < plain.length && plain[p] !== text[i]) if (LETTER.test(plain[p++]!)) return null;
    if (p >= plain.length) return null;
    at[i] = p++;
  }
  while (p < plain.length) if (LETTER.test(plain[p++]!)) return null;
  return { text, at, nodes };
}

const MARK = /\p{M}/u;
const LOW = /[\udc00-\udfff]/;
/** A range moved outwards so that it starts and ends between whole letters (a letter with its vowels, a surrogate pair). */
export function roundOut(plain: string, start: number, end: number): [number, number] {
  const inside = (i: number) => i > 0 && i < plain.length && (MARK.test(plain[i]!) || LOW.test(plain[i]!));
  while (inside(start)) start--;
  while (inside(end)) end++;
  return [start, end];
}

/** One version's text of one segment on the page: what it is, and where its characters are. `shown` is null when they cannot be placed. */
export interface PlacedText {
  root: Element;
  lang: string;
  versionKey: string;
  plain: string;
  shown: Alignment | null;
}

const LANG = /^[A-Za-z0-9-]{1,16}$/;
export const isLang = (lang: unknown): lang is string => typeof lang === "string" && LANG.test(lang);

/** By element, for as long as it shows the same text through the same nodes (React replaces them all when the shown text changes). */
const placed = new WeakMap<Element, { html: string; first: Node | null; count: number; value: PlacedText }>();

/** The segment texts (a source, a translation) inside a segment's element, in reading order. */
export function placedTexts(segment: Element): PlacedText[] {
  const out: PlacedText[] = [];
  for (const root of segment.querySelectorAll("[data-side] > [lang]")) {
    const source = segmentSourceOf(root);
    if (!source) continue;
    const lang = isLang(source.lang) ? source.lang : "und";
    const had = placed.get(root);
    if (had && had.html === source.html && had.value.lang === lang && had.first === root.firstChild && had.count === root.childNodes.length) {
      out.push(had.value);
      continue;
    }
    const plain = plainTextOf(source.html);
    const value: PlacedText = { root, lang, versionKey: versionKeyOf(plain), plain, shown: alignRendering(root, plain) };
    placed.set(root, { html: source.html, first: root.firstChild, count: root.childNodes.length, value });
    out.push(value);
  }
  return out;
}

/** A segment in a reading column (not the sidebar's own lists of texts). */
export const COLUMN = "[data-reader-frame]";
export const SEGMENT = '[role="group"][data-ref]';
