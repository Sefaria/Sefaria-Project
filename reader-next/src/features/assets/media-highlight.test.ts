import { describe, expect, it, vi } from "vitest";
import { createMediaHighlighter, mediaHighlight, sourceRanges } from "./media-highlight";

// @feature SHL-093 Asset panel
describe("song source highlights", () => {
  const root = (html: string) => { const el = document.createElement("div"); el.innerHTML = html; return el; };
  it("selects one occurrence of a repeated count and keeps its nikud", () => {
    const el = root("אַחַת, אַחַת וְאַחַת, אַחַת וּשְׁתַּיִם");
    const r = sourceRanges(el, "אחת אחת ואחת אחת ושתים", 0, 2)!;
    expect(r.word!.toString()).toBe("וְאַחַת");
    expect(r.phrase.toString()).toBe(el.textContent);
    expect(sourceRanges(el, "אחת", 2)!.phrase.toString()).toBe("אַחַת");
    expect(sourceRanges(el, "אחת", 3)).toBeNull();
  });
  it("matches across tags and maqaf without changing the source DOM", () => {
    const el = root('בָּרוּךְ <b>שֵׁם</b> כְּבוֹד־מַלְכוּתוֹ'); const before = el.innerHTML;
    expect(sourceRanges(el, "שם כבוד מלכותו", 0, 1)!.word!.toString()).toBe("כְּבוֹד");
    expect(el.innerHTML).toBe(before);
  });
  it("does not match partial words, footnotes, or out-of-bounds word positions", () => {
    const el = root('וְאַחַת <sup>אחת</sup> <span data-note="1">אחת</span> אחת');
    expect(sourceRanges(el, "אחת", 0)!.phrase.toString()).toBe("אחת");
    expect(sourceRanges(el, "אחת", 1)).toBeNull();
    expect(sourceRanges(el, "אחת", 0, 1)).toBeNull();
  });
  it("accepts bounded text instructions and a clear command", () => {
    expect(mediaHighlight.safeParse({ type: "highlight", ref: "Mishnah Yoma 5:3", quote: "אחת", word: 0 }).success).toBe(true);
    expect(mediaHighlight.safeParse({ type: "clear-highlight" }).success).toBe(true);
    for (const extra of [{ quote: "" }, { quote: "א".repeat(701) }, { word: -1 }, { occurrence: 101 }])
      expect(mediaHighlight.safeParse({ type: "highlight", ref: "Mishnah Yoma 5:3", quote: "אחת", ...extra }).success).toBe(false);
  });
  it("limits highlights to the linked panel and manifest, clearing only its own ranges", () => {
    const registry = new Map<string, Set<Range>>();
    vi.stubGlobal("CSS", { highlights: registry, escape: (s: string) => s });
    vi.stubGlobal("Highlight", class extends Set<Range> { priority = 0; constructor(...ranges: Range[]) { super(ranges); } });
    document.body.innerHTML = ['p1', 'p2'].map(id => `<section data-panel-id="${id}"><div role="group" data-ref="Mishnah Yoma 5:3"><span data-side="primary"><span lang="he">אַחַת וְאַחַת</span></span></div></section>`).join('');
    const a = createMediaHighlighter(), b = createMediaHighlighter();
    const command = mediaHighlight.parse({ type: "highlight", ref: "Mishnah Yoma 5:3", quote: "אחת ואחת", word: 1 });
    try {
      a.set(command); a.refresh("p1", ["Mishnah Yoma 5:3"]);
      const ranges = registry.get("sefaria-song-word")!;
      expect(ranges.size).toBe(1);
      expect([...ranges][0]!.toString()).toBe("וְאַחַת");
      expect([...ranges][0]!.startContainer.parentElement!.closest('section')!.dataset.panelId).toBe("p1");
      b.set(command); b.refresh("p2", ["Mishnah Yoma 5:3"]);
      expect(registry.get("sefaria-song-word")!.size).toBe(2);
      a.refresh("p1", []);
      expect(registry.get("sefaria-song-word")!.size).toBe(1);
      b.refresh(undefined, ["Mishnah Yoma 5:3"]);
      expect(registry.get("sefaria-song-word")!.size).toBe(0);
    } finally { a.clear(); b.clear(); document.body.replaceChildren(); vi.unstubAllGlobals(); }
  });
  it("scrolls the linked column to a new command once, not again when the segment remounts", () => {
    vi.stubGlobal("CSS", { highlights: new Map(), escape: (s: string) => s });
    vi.stubGlobal("Highlight", class extends Set<Range> { priority = 0; constructor(...ranges: Range[]) { super(ranges); } });
    const segment = '<div role="group" data-ref="Genesis 1:1"><span data-side="primary"><span lang="he">בְּרֵאשִׁית בָּרָא</span></span></div>';
    document.body.innerHTML = `<section data-panel-id="p1"><div data-reader-scroller style="overflow-y: auto">${segment}</div></section>`;
    const scroller = document.querySelector<HTMLElement>("[data-reader-scroller]")!;
    scroller.getBoundingClientRect = () => ({ top: 0, bottom: 300, height: 300 }) as DOMRect;
    const rect = vi.fn(() => ({ top: 900, bottom: 920, height: 20 }) as DOMRect);
    const original = document.createRange.bind(document);
    document.createRange = () => Object.assign(original(), { getBoundingClientRect: rect });
    const h = createMediaHighlighter();
    try {
      h.set(mediaHighlight.parse({ type: "highlight", ref: "Genesis 1:1", quote: "בראשית ברא", word: 1 }));
      h.refresh("p1", ["Genesis 1:1"]);
      const first = scroller.scrollTop;
      expect(first).toBeGreaterThan(0);
      scroller.scrollTop = 0; // the reader scrolls away
      scroller.innerHTML = segment; // and the segment remounts
      h.refresh("p1", ["Genesis 1:1"]);
      expect(scroller.scrollTop).toBe(0);
      h.set(mediaHighlight.parse({ type: "highlight", ref: "Genesis 1:1", quote: "בראשית ברא", word: 0 }));
      h.refresh("p1", ["Genesis 1:1"]);
      expect(scroller.scrollTop).toBe(first);
    } finally { h.clear(); document.createRange = original; document.body.replaceChildren(); vi.unstubAllGlobals(); }
  });
});
