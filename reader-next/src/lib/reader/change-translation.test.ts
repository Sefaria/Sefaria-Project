// @feature TXD-064
import { describe, expect, it } from "vitest";
import { canChangeTranslation } from "./change-translation";

const v = (versionTitle: string, isSource = false) => ({ versionTitle, isSource });
const genesis = { categories: ["Tanakh", "Torah"], availableVersions: [v("Miqra", true), v("JPS"), v("Koren")], translationVersion: v("JPS") };

describe("canChangeTranslation", () => {
  it("offers the link where the text has another translation", () => expect(canChangeTranslation(genesis)).toBe(true));
  it("not with one translation, however many source versions", () => {
    expect(canChangeTranslation({ ...genesis, availableVersions: [v("Miqra", true), v("Tanach", true), v("JPS")] })).toBe(false);
  });
  it("not without a translation on screen, or with one that is not among the text's own", () => {
    expect(canChangeTranslation({ ...genesis, translationVersion: undefined })).toBe(false);
    expect(canChangeTranslation({ ...genesis, translationVersion: v("merged") })).toBe(false);
  });
  it("not in the Siddurim, but in the rest of Liturgy", () => {
    expect(canChangeTranslation({ ...genesis, categories: ["Liturgy", "Siddur"] })).toBe(false);
    expect(canChangeTranslation({ ...genesis, categories: ["Liturgy", "Haggadah"] })).toBe(true);
  });
});
