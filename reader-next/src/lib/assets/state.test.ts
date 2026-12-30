import { describe, expect, it } from "vitest";
import { fromAssetSchema, stateFromAssetSchema } from "./protocol";
import { cleanState, fitSlice, isAssetsValue, MAX_ASSETS, MAX_SLICE_BYTES, MAX_STATE_BYTES, shareableAsset } from "./state";

// @feature SHL-109 Asset state in a room
describe("an asset's shared state", () => {
  it("is a fresh copy of plain JSON", () => {
    const input = { step: 3, media: { main: { playing: true, time: 12.5, rate: 1, at: 1 } }, tags: ["a", null] };
    const out = cleanState(input);
    expect(out).toEqual(input);
    expect(out).not.toBe(input);
  });

  it("refuses what is not plain JSON, a prototype key, too deep or too long", () => {
    expect(cleanState(undefined)).toBeNull();
    expect(cleanState({ f: () => 1 })).toBeNull();
    expect(cleanState({ n: Number.NaN })).toBeNull();
    expect(cleanState(new Date())).toBeNull();
    expect(cleanState(JSON.parse('{"__proto__": {"x": 1}}'))).toBeNull();
    expect(cleanState({ a: { constructor: 1 } })).toBeNull();
    let deep: unknown = 1;
    for (let i = 0; i < 9; i++) deep = { d: deep };
    expect(cleanState(deep)).toBeNull();
    expect(cleanState({ s: "x".repeat(MAX_STATE_BYTES) })).toBeNull();
    expect(cleanState({ s: "x".repeat(MAX_STATE_BYTES - 20) })).not.toBeNull();
  });

  it("refuses at once a small value that unfolds into a huge one: the same array used twice at every level, or a sparse array", () => {
    // a structured clone keeps shared references, so 22 arrays stand for four million values
    let twice: unknown = [];
    for (let i = 0; i < 22; i++) twice = [twice, twice];
    const start = performance.now();
    expect(cleanState(structuredClone(twice))).toBeNull();
    expect(cleanState(new Array(50_000_000))).toBeNull();
    const cycle: unknown[] = [];
    cycle.push(cycle, cycle);
    expect(cleanState(cycle)).toBeNull();
    expect(performance.now() - start).toBeLessThan(100);
  });

  it("is shared only for assets everyone can load", () => {
    expect(shareableAsset("sample:steps")).toBe(true);
    expect(shareableAsset("abc123")).toBe(true);
    expect(shareableAsset("local:9f8e")).toBe(false);
    expect(shareableAsset("__proto__")).toBe(false);
    expect(shareableAsset("")).toBe(false);
  });

  it("the slice keeps the most recently changed assets that fit, and checks what arrives", () => {
    const big = { s: "x".repeat(3200) };
    const value = fitSlice([
      { asset: "sample:a", state: big, changedAt: 1 },
      { asset: "sample:b", state: big, changedAt: 3 },
      { asset: "sample:c", state: { step: 1 }, changedAt: 2 },
    ]);
    expect(Object.keys(value)).toEqual(["sample:b", "sample:c"]);
    expect(JSON.stringify(value).length).toBeLessThanOrEqual(MAX_SLICE_BYTES);
    expect(isAssetsValue(value)).toBe(true);
    const many = fitSlice(Array.from({ length: MAX_ASSETS + 3 }, (_, i) => ({ asset: `sample:${i}`, state: i, changedAt: i })));
    expect(Object.keys(many)).toHaveLength(MAX_ASSETS);
    expect(isAssetsValue({ "local:x": { state: 1 } })).toBe(false);
    expect(isAssetsValue({ "sample:a": { state: { f: "x".repeat(MAX_STATE_BYTES) } } })).toBe(false);
    expect(isAssetsValue({ "sample:a": {} })).toBe(false);
    expect(isAssetsValue([])).toBe(false);
  });
});

// @feature SHL-109 Asset state in a room
describe("the state messages", () => {
  it("are state and state-subscribe of their version, apart from the place messages", () => {
    expect(stateFromAssetSchema.safeParse({ type: "state", v: 1, state: { step: 2 } }).success).toBe(true);
    expect(stateFromAssetSchema.safeParse({ type: "state-subscribe", v: 1 }).success).toBe(true);
    expect(stateFromAssetSchema.safeParse({ type: "state", v: 2, state: {} }).success).toBe(false);
    expect(stateFromAssetSchema.safeParse({ type: "place", ref: "Genesis 1:3" }).success).toBe(false);
    expect(fromAssetSchema.safeParse({ type: "state", v: 1, state: {} }).success).toBe(false);
  });
});
