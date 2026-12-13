import { describe, expect, it } from "vitest";
import { caseOf, firstSpacers, nextSpacers, pageHeight, settled, sidesFor, WIDEN_GAP } from "./layout";
import { baseOf, dafOf, piecesOf } from "./regions";
import type { Segment } from "~/lib/text/model";

const passage = (o: Partial<Parameters<typeof dafOf>[0]> = {}) => ({
  categories: ["Talmud", "Bavli", "Seder Zeraim"],
  sectionNames: ["Daf", "Line"],
  sections: ["2a"],
  isComplex: false,
  sectionRef: "Berakhot 2a",
  ...o,
});

// @feature TXD-071 Tzurat hadaf (lab)
describe("which page the layout draws", () => {
  it("a whole amud of the Bavli, with its side", () => {
    expect(dafOf(passage())).toEqual({ daf: "Berakhot 2a", amud: "a" });
    expect(dafOf(passage({ sections: ["2b"], sectionRef: "Berakhot 2b" }))).toEqual({ daf: "Berakhot 2b", amud: "b" });
  });
  it("nothing else: the Yerushalmi, Tanakh, a range, a complex text", () => {
    expect(dafOf(passage({ categories: ["Talmud", "Yerushalmi"] }))).toBeNull();
    expect(dafOf(passage({ categories: ["Tanakh", "Torah"], sectionNames: ["Chapter", "Verse"], sections: ["1"] }))).toBeNull();
    expect(dafOf(passage({ sections: ["2a", "2b"] }))).toBeNull();
    expect(dafOf(passage({ isComplex: true }))).toBeNull();
  });
  it("Rashi toward the binding: right on amud a, left on amud b; Tosafot outside", () => {
    expect(sidesFor("a")).toEqual({ inner: "right", outer: "left" });
    expect(sidesFor("b")).toEqual({ inner: "left", outer: "right" });
  });
});

// @feature TXD-071 Tzurat hadaf (lab)
describe("the refs behind the regions", () => {
  it("a commentary segment names the gemara segment it is on", () => {
    expect(baseOf("Rashi on Berakhot 2a:3:1", "Berakhot 2a")).toBe("Berakhot 2a:3");
    expect(baseOf("Tosafot on Berakhot 2a:12:4", "Berakhot 2a")).toBe("Berakhot 2a:12");
    expect(baseOf("Rashi on Berakhot 2b:3:1", "Berakhot 2a")).toBeNull();
    expect(baseOf("Ramban on Berakhot 2a:3:1", "Berakhot 2a")).toBeNull();
  });
  it("pieces keep each segment's ref and Hebrew, drop empty ones and the neighbouring daf", () => {
    const seg = (ref: string, sectionRef: string, primary?: string): Segment => ({ ref, sectionRef, address: [], primary });
    const main = [seg("Berakhot 2a:1", "Berakhot 2a", "מאימתי"), seg("Berakhot 2a:2", "Berakhot 2a", " "), seg("Berakhot 2b:1", "Berakhot 2b", "x")];
    expect(piecesOf(main, "Berakhot 2a", true)).toEqual([{ ref: "Berakhot 2a:1", base: "Berakhot 2a:1", html: "מאימתי" }]);
    const rashi = [seg("Rashi on Berakhot 2a:1:1", "Rashi on Berakhot 2a:1", "<b>מאימתי</b>")];
    expect(piecesOf(rashi, "Berakhot 2a", false)).toEqual([{ ref: "Rashi on Berakhot 2a:1:1", base: "Berakhot 2a:1", html: "<b>מאימתי</b>" }]);
  });
});

// @feature TXD-071 Tzurat hadaf (lab)
describe("the layout passes", () => {
  const top = 100;
  /** A toy page: a text's bottom given its spacers (the gemara shortens as it widens; the commentaries as the gemara ends sooner). */
  function measure(s: ReturnType<typeof firstSpacers>, gemara: number, left: number, right: number) {
    const mainNarrow = Math.min(gemara, Math.max(0, Math.min(s.left, s.right)));
    const main = top + (gemara <= mainNarrow ? gemara : mainNarrow + (gemara - mainNarrow) * 0.6);
    const beside = Math.min(s.beside, main - top);
    const side = (h: number) => (h <= beside ? top + h : top + beside + (h - beside) * 0.4);
    return { main, left: left ? side(left) : 0, right: right ? side(right) : 0 };
  }
  function run(gemara: number, left: number, right: number) {
    let s = firstSpacers(top);
    let m = measure(s, gemara, left, right);
    for (let i = 0; i < 8; i++) {
      const n = nextSpacers(s, m);
      if (settled(n, s)) break;
      s = n;
      m = measure(s, gemara, left, right);
    }
    return { s, m };
  }

  it("double-wrap: both commentaries run past the gemara, which stays narrow", () => {
    const { s, m } = run(300, 600, 500);
    expect(caseOf(m)).toBe("double-wrap");
    expect(s.beside).toBe(300);
    expect(m.main).toBe(top + 300);
  });
  it("stairs: the shorter commentary ends beside the gemara, which then widens into its side", () => {
    const { s, m } = run(400, 150, 800);
    expect(caseOf(m)).toBe("stairs");
    expect(s.left).toBe(150 + WIDEN_GAP);
    expect(m.main).toBeLessThan(top + 400);
  });
  it("double-extend: both end beside the gemara, which ends full width", () => {
    const { m } = run(600, 120, 200);
    expect(caseOf(m)).toBe("double-extend");
    expect(pageHeight(m)).toBe(Math.ceil(m.main));
  });
  it("a missing commentary leaves its side to the gemara at once", () => {
    const { s } = run(300, 400, 0);
    expect(s.right).toBe(0);
  });
  it("spacers only shrink, so a page never overlaps whatever it measures", () => {
    const s = firstSpacers(top);
    const n = nextSpacers({ ...s, beside: 50, left: 40, right: 30 }, { main: 900, left: 900, right: 900 });
    expect(n).toEqual({ top, beside: 50, left: 40, right: 30 });
  });
});
