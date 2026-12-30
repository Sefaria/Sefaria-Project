/**
 * SurfaceHost 1.4 `reader.selection`: what the viewer selected, as positions.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { plainTextOf, versionKeyOf } from "./positions";
import { createSegmentSelection, MAX_SELECTION_PARTS } from "./selection";
import { findWord, panel, segment, textOf } from "./test-segments";

afterEach(() => {
  getSelection()?.removeAllRanges();
  document.body.replaceChildren();
});

const HE = "וַאֲבָֽרְכָה֙ מְבָ֣רְכֶ֔יךָ וּמְקַלֶּלְךָ֖ אָאֹ֑ר";
const EN = 'I will <b>bless</b><sup class="footnote-marker">a</sup><i class="footnote">A note.</i> those who bless you';
const both = (ref: string, frame: Element) =>
  segment(frame, ref, [
    { side: "primary", html: HE, lang: "he" },
    { side: "translation", html: EN, lang: "en" },
  ]);

function select(a: { node: Node; offset: number }, b: { node: Node; offset: number }) {
  getSelection()!.setBaseAndExtent(a.node, a.offset, b.node, b.offset);
}
const after = (root: Element, word: string) => {
  const p = findWord(root, word);
  return { node: p.node, offset: p.offset + word.length };
};
function setup() {
  const queue: (() => void)[] = [];
  const api = createSegmentSelection({ doc: document, schedule: (cb) => queue.push(cb) });
  const flush = async () => {
    await new Promise((r) => setTimeout(r)); // selectionchange and the observer are delivered as tasks
    while (queue.length) queue.shift()!();
  };
  return { api, flush };
}

describe("reader.selection", () => {
  it("reports the ref, language, version key and positions of the words, and never the words", () => {
    const { api } = setup();
    const seg = both("Genesis 12:3", panel());
    const he = textOf(seg, "primary");
    expect(api.get()).toBeNull();
    select(findWord(he, "מְבָ֣רְכֶ֔יךָ"), after(he, "וּמְקַלֶּלְךָ֖"));
    const got = api.get()!;
    const plain = plainTextOf(HE);
    expect(got).toEqual([{ ref: "Genesis 12:3", lang: "he", versionKey: versionKeyOf(plain), start: plain.indexOf("מְבָ"), end: plain.indexOf(" אָאֹ֑ר") }]);
    expect(Object.keys(got[0]!).sort()).toEqual(["end", "lang", "ref", "start", "versionKey"]);
    expect(api.get()).toBe(got); // the same answer is the same object
  });

  it("gives the same positions with the vowels hidden, hidden marks included", () => {
    const { api } = setup();
    const seg = segment(panel(), "Genesis 12:3", [{ side: "primary", html: HE, lang: "he", opts: { vocalization: "none" } }]);
    const he = textOf(seg, "primary");
    select(findWord(he, "מברכיך"), after(he, "ומקללך"));
    const plain = plainTextOf(HE);
    expect(api.get()).toMatchObject([{ start: plain.indexOf("מְבָ"), end: plain.indexOf(" אָאֹ֑ר") }]);
  });

  it("reads a backwards selection the same way", () => {
    const { api } = setup();
    const en = textOf(both("Genesis 12:3", panel()), "translation");
    select(after(en, "bless you"), findWord(en, "those"));
    const plain = plainTextOf(EN);
    expect(api.get()).toMatchObject([{ lang: "en", start: plain.indexOf("those"), end: plain.length }]);
  });

  it("gives one part per segment and language, in reading order, leaving a note between the words out", () => {
    const { api } = setup();
    const frame = panel();
    const a = both("Genesis 12:3", frame);
    const b = both("Genesis 12:4", frame);
    a.querySelector("[data-note]")!.insertAdjacentHTML("afterend", '<i class="footnote" role="note">A note.</i>');
    select(findWord(textOf(a, "primary"), "אָאֹ֑ר"), after(textOf(b, "primary"), "וַאֲבָֽרְכָה֙"));
    expect(api.get()!.map((p) => [p.ref, p.lang, p.end - p.start])).toEqual([
      ["Genesis 12:3", "he", "אָאֹ֑ר".length],
      ["Genesis 12:3", "en", plainTextOf(EN).length],
      ["Genesis 12:4", "he", "וַאֲבָֽרְכָה֙".length],
    ]);
  });

  it("reads a triple click, whose end is at the start of what follows, as that verse", () => {
    const { api } = setup();
    const frame = panel();
    const a = both("Genesis 12:3", frame);
    const b = both("Genesis 12:4", frame);
    select(findWord(textOf(a, "translation"), "I will"), { node: b.querySelector("[data-number] span")!.firstChild!, offset: 0 });
    expect(api.get()).toMatchObject([{ ref: "Genesis 12:3", lang: "en", start: 0, end: plainTextOf(EN).length }]);
  });

  it("reads ends given as places between elements: whole verses selected are whole verses reported", () => {
    const { api } = setup();
    const frame = panel();
    const [a, b, c] = ["Genesis 12:3", "Genesis 12:4", "Genesis 12:5"].map((r) => both(r, frame));
    const refs = () => api.get()!.map((p) => `${p.ref} ${p.lang}`);
    select({ node: a!, offset: 0 }, { node: b!, offset: b!.childNodes.length });
    expect(refs()).toEqual(["Genesis 12:3 he", "Genesis 12:3 en", "Genesis 12:4 he", "Genesis 12:4 en"]);
    select({ node: frame, offset: 1 }, { node: frame, offset: 2 });
    expect(refs()).toEqual(["Genesis 12:4 he", "Genesis 12:4 en"]);
    select({ node: frame, offset: 0 }, { node: frame, offset: 3 });
    expect(refs()).toHaveLength(6);
    getSelection()!.selectAllChildren(textOf(c!, "translation"));
    expect(refs()).toEqual(["Genesis 12:5 en"]);
  });

  it("is null when either end is outside segment text: the header, a side panel, an open note, another panel", () => {
    const { api } = setup();
    const header = document.createElement("header");
    header.textContent = "Texts Topics";
    document.body.append(header);
    const frame = panel();
    const seg = both("Genesis 12:3", frame);
    const other = both("Genesis 12:3", panel());
    const aside = document.createElement("aside");
    document.body.append(aside);
    const inAside = segment(aside, "Rashi on Genesis 12:3:1", [{ side: "primary", html: HE, lang: "he" }]);
    seg.querySelector("[data-note]")!.insertAdjacentHTML("afterend", '<i class="footnote" role="note">A note.</i>');
    const en = textOf(seg, "translation");
    select(findWord(header, "Topics"), after(header, "Topics"));
    expect(api.get()).toBeNull();
    select(findWord(header, "Topics"), after(en, "will"));
    expect(api.get()).toBeNull();
    select(findWord(en, "will"), after(aside, "אָאֹ֑ר"));
    expect(api.get()).toBeNull();
    select(findWord(inAside, "אָאֹ֑ר"), after(inAside, "אָאֹ֑ר"));
    expect(api.get()).toBeNull();
    select(findWord(en, "note"), after(en, "note"));
    expect(api.get()).toBeNull();
    select(findWord(en, "will"), after(en, "note"));
    expect(api.get()).toBeNull();
    select(findWord(en, "will"), after(textOf(other, "translation"), "will"));
    expect(api.get()).toBeNull();
    select(findWord(en, "will"), after(en, "will"));
    expect(api.get()).not.toBeNull();
  });

  it("is null for a selection of spaces only, and for one of too many parts", () => {
    const { api } = setup();
    const frame = panel();
    const segs = Array.from({ length: MAX_SELECTION_PARTS + 1 }, (_, i) => segment(frame, `Genesis 1:${i + 1}`, [{ side: "primary", html: "one two", lang: "en" }]));
    select({ node: findWord(segs[0]!, "one two").node, offset: 3 }, { node: findWord(segs[0]!, "one two").node, offset: 4 });
    expect(api.get()).toBeNull();
    select(findWord(segs[1]!, "one"), after(segs.at(-1)!, "two"));
    expect(api.get()).toHaveLength(MAX_SELECTION_PARTS);
    select(findWord(segs[0]!, "one"), after(segs.at(-1)!, "two"));
    expect(api.get()).toBeNull();
  });

  it("tells subscribers only when the answer changes, and also when the text goes away", async () => {
    const { api, flush } = setup();
    const seg = both("Genesis 12:3", panel());
    const en = textOf(seg, "translation");
    const cb = vi.fn();
    const off = api.subscribe(cb);
    select(findWord(en, "will"), after(en, "will"));
    await flush();
    expect(cb).toHaveBeenCalledTimes(1);
    document.dispatchEvent(new Event("selectionchange"));
    await flush();
    expect(cb).toHaveBeenCalledTimes(1);
    seg.remove();
    await flush();
    expect(cb).toHaveBeenCalledTimes(2);
    expect(api.get()).toBeNull();
    off();
    const seg2 = both("Genesis 12:4", panel());
    select(findWord(textOf(seg2, "translation"), "will"), after(textOf(seg2, "translation"), "will"));
    await flush();
    expect(cb).toHaveBeenCalledTimes(2);
  });
});
