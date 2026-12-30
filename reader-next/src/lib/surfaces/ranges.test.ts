/**
 * SurfaceHost 1.4 `reader.segments.ranges`: marks on the words of segments.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SegmentRangeMark } from "../../../contract/surface-host.v1";
import { plainTextOf, versionKeyOf } from "./positions";
import { createSegmentRanges, MARKS_ATTR, MAX_MARKS } from "./ranges";
import { fillSide, panel, segment, textOf } from "./test-segments";

const HE = "וַאֲבָֽרְכָה֙ מְבָ֣רְכֶ֔יךָ וּמְקַלֶּלְךָ֖ אָאֹ֑ר";
const EN = 'I will <b>bless</b><sup class="footnote-marker">a</sup><i class="footnote">A note.</i> those who bless you';
const TONE = "#d04040";

/** What is drawn on words now: per tone, the text of each range. */
let words: Map<string, Range[]>;
const drawn = (tone = TONE) => (words.get(tone) ?? []).map(String);
let supported = true;

function setup() {
  const queue: (() => void)[] = [];
  const report = vi.fn();
  const ranges = createSegmentRanges({
    doc: document,
    surfaceId: "social",
    report,
    schedule: (cb) => queue.push(cb),
    painter: { supported: () => supported, paint: (m) => void (words = new Map(m)) },
  });
  const flush = async () => {
    await Promise.resolve();
    while (queue.length) queue.shift()!();
  };
  return { ranges, report, flush };
}
const mark = (html: string, lang: string, from: string, to = from, over: Partial<SegmentRangeMark> = {}): SegmentRangeMark => {
  const plain = plainTextOf(html);
  return { ref: "Genesis 12:3", lang, versionKey: versionKeyOf(plain), start: plain.indexOf(from), end: plain.indexOf(to) + to.length, tone: TONE, ...over };
};
const he = { side: "primary", html: HE, lang: "he" } as const;
const en = { side: "translation", html: EN, lang: "en" } as const;

beforeEach(() => {
  words = new Map();
  supported = true;
});
afterEach(() => document.body.replaceChildren());

describe("reader.segments.ranges", () => {
  it("marks exactly the words, in every rendering of that text, and changes nothing in it", async () => {
    const { ranges, flush } = setup();
    const a = segment(panel(), "Genesis 12:3", [he, en]);
    const b = segment(panel(), "Genesis 12:3", [{ ...he, opts: { vocalization: "none" } }]);
    const before = document.body.innerHTML;
    const layer = ranges.layer("social.highlights");
    layer.set([mark(HE, "he", "מְבָ֣רְכֶ֔יךָ", "וּמְקַלֶּלְךָ֖")]);
    await flush();
    expect(drawn()).toEqual(["מְבָ֣רְכֶ֔יךָ וּמְקַלֶּלְךָ֖", "מברכיך ומקללך"]);
    expect(layer.status()).toEqual(["words"]);
    expect(document.body.innerHTML).toBe(before);
    expect([a, b].some((s) => s.hasAttribute(MARKS_ATTR))).toBe(false);
  });

  it("draws around a note, never on it", async () => {
    const { ranges, flush } = setup();
    segment(panel(), "Genesis 12:3", [en]);
    ranges.layer("social.highlights").set([mark(EN, "en", "will", "those")]);
    await flush();
    expect(drawn()).toEqual(["will bless", " those"]);
  });

  it("marks the whole segment lightly where the rendering is another language, version or length, never other words", async () => {
    const { ranges, flush } = setup();
    const enOnly = segment(panel(), "Genesis 12:3", [en]);
    const layer = ranges.layer("social.highlights");
    for (const m of [
      mark(HE, "he", "אָאֹ֑ר"),
      mark(EN, "en", "will", "will", { versionKey: "another" }),
      mark(EN, "fr", "will"),
      mark(EN, "en", "will", "will", { end: plainTextOf(EN).length + 1 }),
    ]) {
      layer.set([m]);
      await flush();
      expect(words.size).toBe(0);
      expect(enOnly.hasAttribute(MARKS_ATTR)).toBe(true);
      expect(layer.status()).toEqual(["segment"]);
    }
    layer.set([]);
    await flush();
    expect(enOnly.hasAttribute(MARKS_ATTR)).toBe(false);
    expect(enOnly.getAttribute("style") ?? "").toBe("");
  });

  it("decides per rendering, and says words when any rendering shows them", async () => {
    const { ranges, flush } = setup();
    const heOnly = segment(panel(), "Genesis 12:3", [he]);
    const enOnly = segment(panel(), "Genesis 12:3", [en]);
    const layer = ranges.layer("social.highlights");
    layer.set([mark(HE, "he", "אָאֹ֑ר"), { ...mark(HE, "he", "אָאֹ֑ר"), ref: "Genesis 12:9" }]);
    await flush();
    expect(drawn()).toEqual(["אָאֹ֑ר"]);
    expect(heOnly.hasAttribute(MARKS_ATTR)).toBe(false);
    expect(enOnly.hasAttribute(MARKS_ATTR)).toBe(true);
    expect(layer.status()).toEqual(["words", "absent"]);
  });

  it("follows the page: a segment arriving, a setting that redraws the text, a version swap; and tells the surface", async () => {
    const { ranges, flush } = setup();
    const layer = ranges.layer("social.highlights");
    const cb = vi.fn();
    layer.subscribe(cb);
    layer.set([mark(HE, "he", "אָאֹ֑ר")]);
    await flush();
    expect(layer.status()).toEqual(["absent"]);
    cb.mockClear();
    const seg = segment(panel(), "Genesis 12:3", [he]);
    await flush();
    expect(drawn()).toEqual(["אָאֹ֑ר"]);
    expect(cb).toHaveBeenCalledTimes(1);
    fillSide(textOf(seg, "primary"), { ...he, opts: { vocalization: "none" } });
    await flush();
    expect(drawn()).toEqual(["אאר"]);
    expect(cb).toHaveBeenCalledTimes(1); // still on its words
    fillSide(textOf(seg, "primary"), { ...he, html: HE.replace("אָאֹ֑ר", "אָאֹר") });
    await flush();
    expect(words.size).toBe(0);
    expect(layer.status()).toEqual(["segment"]);
    expect(cb).toHaveBeenCalledTimes(2);
  });

  it("falls back to the whole segment where the browser cannot mark words, and says so", async () => {
    supported = false;
    const { ranges, flush } = setup();
    const seg = segment(panel(), "Genesis 12:3", [he]);
    const layer = ranges.layer("social.highlights");
    layer.set([mark(HE, "he", "אָאֹ֑ר")]);
    await flush();
    expect(words.size).toBe(0);
    expect(seg.hasAttribute(MARKS_ATTR)).toBe(true);
    expect(layer.status()).toEqual(["segment"]);
  });

  it("keeps every tone where marks overlap, and layers apart", async () => {
    const { ranges, flush } = setup();
    segment(panel(), "Genesis 12:3", [he]);
    const a = ranges.layer("social.highlights");
    const b = ranges.layer("social.other");
    a.set([mark(HE, "he", "אָאֹ֑ר"), mark(HE, "he", "אָאֹ֑ר", "אָאֹ֑ר", { tone: "#2040D0" })]);
    b.set([mark(HE, "he", "מְבָ֣רְכֶ֔יךָ")]);
    await flush();
    expect(drawn("#2040d0")).toEqual(["אָאֹ֑ר"]);
    expect(drawn().sort()).toEqual(["מְבָ֣רְכֶ֔יךָ", "אָאֹ֑ר"].sort());
    a.dispose();
    await flush();
    expect([...words.keys()]).toEqual([TONE]);
    expect(drawn()).toEqual(["מְבָ֣רְכֶ֔יךָ"]);
    b.dispose();
    await flush();
    expect(words.size).toBe(0);
  });

  it("leaves out and reports what is malformed, keeping the rest", async () => {
    const { ranges, report, flush } = setup();
    segment(panel(), "Genesis 12:3", [he]);
    const layer = ranges.layer("social.highlights");
    const good = mark(HE, "he", "אָאֹ֑ר");
    const bad: unknown[] = [null, 3, { ...good, ref: "" }, { ...good, ref: "x".repeat(201) }, { ...good, ref: "a\u0000" }, { ...good, lang: "<b>" }, { ...good, versionKey: "a b" }, { ...good, start: -1 }, { ...good, start: 1.5 }, { ...good, start: 5, end: 5 }, { ...good, end: 100_001 }, { ...good, tone: "red" }, { ...good, tone: "#d0404080" }];
    layer.set([...bad, good] as SegmentRangeMark[]);
    await flush();
    expect(layer.status()).toEqual([...bad.map(() => "refused"), "words"]);
    expect(drawn()).toEqual(["אָאֹ֑ר"]);
    expect(report).toHaveBeenCalledTimes(1);
    layer.set("nope" as never);
    layer.set(Array.from({ length: MAX_MARKS + 1 }, () => good));
    expect(layer.status().filter((s) => s === "words")).toHaveLength(MAX_MARKS);
    expect(layer.status().at(-1)).toBe("refused");
  });

  it("gives a bad id a layer that does nothing, and closes a layer opened again", async () => {
    const { ranges, report, flush } = setup();
    segment(panel(), "Genesis 12:3", [he]);
    const none = ranges.layer("other.highlights");
    none.set([mark(HE, "he", "אָאֹ֑ר")]);
    expect(none.status()).toEqual([]);
    expect(report).toHaveBeenCalledTimes(1);
    const first = ranges.layer("social.highlights");
    first.set([mark(HE, "he", "אָאֹ֑ר")]);
    ranges.layer("social.highlights");
    first.set([mark(HE, "he", "אָאֹ֑ר")]);
    await flush();
    expect(words.size).toBe(0);
  });
});
