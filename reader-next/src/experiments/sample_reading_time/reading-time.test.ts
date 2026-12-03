import { describe, expect, it } from "vitest";
import { estimate, wordCount } from "./reading-time";

// @feature SHL-096
describe("the sample experiment's estimate", () => {
  it("counts words, not tags, entities or cantillation", () => {
    expect(wordCount("In the <b>beginning</b>&nbsp;God")).toBe(4);
    expect(wordCount("בְּרֵאשִׁ֖ית בָּרָ֣א אֱלֹהִ֑ים")).toBe(3);
    expect(wordCount("<sup>1</sup>")).toBe(1);
    expect(wordCount(undefined)).toBe(0);
  });
  it("gives whole minutes, at least one, and none for a side with no text", () => {
    const e = estimate([{ primary: "א ".repeat(300), translation: "word ".repeat(440) }, {}]);
    expect(e).toEqual({ primaryWords: 300, translationWords: 440, primaryMinutes: 2, translationMinutes: 2 });
    expect(estimate([{ primary: "one" }]).translationMinutes).toBeNull();
    expect(estimate([{ primary: "one" }]).primaryMinutes).toBe(1);
  });
});
