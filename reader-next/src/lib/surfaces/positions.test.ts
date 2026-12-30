/**
 * Positions in a segment's plain text, whatever the reader's display settings show of it.
 *
 * @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
 */
import { describe, expect, it } from "vitest";
import { prepareSegmentHtml, type PrepareOptions } from "~/lib/text/prepare";
import { alignRendering, plainTextOf, roundOut, versionKeyOf } from "./positions";

/** The segment as SegmentText renders it, with these display settings. */
function rendered(html: string, opts: PrepareOptions = {}) {
  const el = document.createElement("span");
  el.innerHTML = prepareSegmentHtml(html, opts).html;
  return el;
}
const HE = 'בְּרֵאשִׁ֖ית <big>בָּרָ֣א</big> אֱלֹהִ֑ים אֵ֥ת ׀ הַשָּׁמַ֖יִם׃';
const NOTE = 'In the <b>beginning</b><sup class="footnote-marker">a</sup><i class="footnote">Or "When".</i> God &amp; <a class="refLink" href="/Job.1.1" data-ref="Job 1:1">Job</a><i data-overlay="Vilna Pages" data-value="2a"></i> end';

describe("plain text", () => {
  it("is the stored text without markup, notes or page marks", () => {
    expect(plainTextOf(NOTE)).toBe("In the beginning God & Job end");
    expect(plainTextOf(HE)).toBe("בְּרֵאשִׁ֖ית בָּרָ֣א אֱלֹהִ֑ים אֵ֥ת ׀ הַשָּׁמַ֖יִם׃");
  });
  it("gives one key for one text and another for any other", () => {
    const key = versionKeyOf(plainTextOf(HE));
    expect(key).toMatch(/^[A-Za-z0-9._-]{1,64}$/);
    expect(versionKeyOf(plainTextOf(HE.replace("<big>", "<b>").replace("</big>", "</b>")))).toBe(key); // markup is not text
    expect(versionKeyOf(plainTextOf(HE.replace("אֵ֥ת", "את")))).not.toBe(key);
    expect(versionKeyOf("")).not.toBe(versionKeyOf(" "));
  });
});

describe("a rendering against the plain text", () => {
  it.each(["taamim_and_nikkud", "nikkud", "none"] as const)("maps every character shown with vocalization %s", (vocalization) => {
    const plain = plainTextOf(HE);
    const a = alignRendering(rendered(HE, { vocalization }), plain)!;
    expect(a.at.length).toBe(a.text.length);
    for (let i = 0; i < a.text.length; i++) expect(plain[a.at[i]!]).toBe(a.text[i]);
    // the same word has the same place in every setting
    const word = [...a.text.matchAll(/[\p{L}\p{M}]+/gu)][2]!;
    expect(plain.indexOf("אֱלֹהִ֑ים")).toBe(a.at[word.index]);
  });
  it("maps through hidden Talmud punctuation", () => {
    const html = "אָמַר רַבִּי, מֵאֵימָתַי? קוֹרִין — אֶת שְׁמַע.";
    const plain = plainTextOf(html);
    const a = alignRendering(rendered(html, { vocalization: "none", stripPunctuation: true }), plain)!;
    expect(a.text).not.toMatch(/[,?—.]/);
    expect(a.at[a.text.indexOf("קורין")]).toBe(plain.indexOf("קוֹרִין"));
  });
  it("leaves out note markers, an open note, page marks and search marks' markup", () => {
    const el = rendered(NOTE);
    el.querySelector("[data-note]")!.insertAdjacentHTML("afterend", '<i class="footnote" role="note">Or "When".</i>');
    const a = alignRendering(el, plainTextOf(NOTE))!;
    expect(a.text).toBe("In the beginning God & Job end");
    // the note breaks the run: what is drawn over the words is never drawn over the note
    expect(a.nodes.filter((n) => n.breakBefore).map((n) => n.node.data)).toEqual([" God & ", " end"]);
  });
  it("refuses a rendering that is not of this text", () => {
    expect(alignRendering(rendered("one two three"), "one three")).toBeNull();
    expect(alignRendering(rendered("one three"), "one two three")).toBeNull(); // letters are never hidden
  });
});

describe("roundOut", () => {
  it("never splits a letter from its vowels, or a surrogate pair", () => {
    const plain = "בְּרָא 𝔸b";
    expect(roundOut(plain, 0, 1)).toEqual([0, 3]);
    expect(roundOut(plain, 2, 4)).toEqual([0, 5]);
    const pair = plain.indexOf("𝔸");
    expect(roundOut(plain, pair + 1, pair + 2)).toEqual([pair, pair + 2]);
    expect(roundOut(plain, pair, pair + 1)).toEqual([pair, pair + 2]);
  });
});
