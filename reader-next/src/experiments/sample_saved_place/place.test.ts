// @feature SHL-100 Reader experiments: saving (the data store)
import { describe, expect, it } from "vitest";
import { parsePlace, placePath } from "./place";

describe("sample_saved_place", () => {
  it("keeps only a value it wrote", () => {
    expect(parsePlace({ ref: "Genesis 1", path: "/Genesis.1", at: "2026-12-03T00:00:00Z" })).toEqual({ ref: "Genesis 1", path: "/Genesis.1", at: "2026-12-03T00:00:00Z" });
    expect(parsePlace({ ref: "Genesis 1", path: "//evil.example" })).toBeNull();
    expect(parsePlace({ ref: "", path: "/x" })).toBeNull();
    expect(parsePlace("Genesis 1")).toBeNull();
    expect(parsePlace(undefined)).toBeNull();
  });
  it("drops the try-link parameter from the address", () => {
    expect(placePath({ pathname: "/Genesis.1", search: "?exp=sample_saved_place&lang=bi" })).toBe("/Genesis.1?lang=bi");
    expect(placePath({ pathname: "/Genesis.1", search: "" })).toBe("/Genesis.1");
  });
});
