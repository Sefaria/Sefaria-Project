// @feature SHL-099 Reader experiments: the leaderboard and votes
// @feature SHL-100 Reader experiments: saving (the data store)
import { describe, expect, it, vi } from "vitest";
import { adaptExperiment, type Experiment } from "./catalogue";
import { createDataStore, DATA_MAX_VALUE_BYTES, ExperimentDataError } from "./data";
import { isNew, parseSort, sortExperiments, trendingOrder } from "./leaderboard";

const exp = (slug: string, liveAt: string | null, stats: Record<string, number | null> | null = null): Experiment =>
  adaptExperiment({ slug, live_at: liveAt, status: "live", can_enter: true, stats }) as Experiment;

describe("leaderboard orders", () => {
  const a = exp("aaa", "2026-11-01T00:00:00Z", { votes_14d: 5, tried_14d: 50, loved_rank: 2 });
  const b = exp("bbb", "2026-11-20T00:00:00Z", { votes_14d: 5, tried_14d: 80, loved_rank: null });
  const c = exp("ccc", "2026-10-01T00:00:00Z", { votes_14d: 9, tried_14d: 10, loved_rank: 1 });
  const d = exp("ddd", null, null);

  it("trending: votes in 14 days, then tried in 14 days, then newest; a hidden count is 0", () => {
    expect(trendingOrder([a, b, c, d]).map((e) => e.slug)).toEqual(["ccc", "bbb", "aaa", "ddd"]);
  });
  it("trending on the page keeps the server's order", () => {
    expect(sortExperiments([d, a], "trending").map((e) => e.slug)).toEqual(["ddd", "aaa"]);
  });
  it("most loved: the server's rank, unranked last in newest order", () => {
    expect(sortExperiments([a, b, c, d], "loved").map((e) => e.slug)).toEqual(["ccc", "aaa", "bbb", "ddd"]);
  });
  it("newest: live_at descending, none last", () => {
    expect(sortExperiments([a, b, c, d], "newest").map((e) => e.slug)).toEqual(["bbb", "aaa", "ccc", "ddd"]);
  });
  it("?sort= falls back to trending", () => {
    expect(parseSort("loved")).toBe("loved");
    expect(parseSort("<script>")).toBe("trending");
    expect(parseSort(undefined)).toBe("trending");
  });
  it("New for 14 days after going live", () => {
    const now = Date.parse("2026-12-03T00:00:00Z");
    expect(isNew({ liveAt: "2026-11-20T00:00:00Z" }, now)).toBe(true);
    expect(isNew({ liveAt: "2026-11-01T00:00:00Z" }, now)).toBe(false);
    expect(isNew({ liveAt: null }, now)).toBe(false);
    expect(isNew({ liveAt: "2027-01-01T00:00:00Z" }, now)).toBe(false);
  });
});

const json = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

describe("the data store (host.data)", () => {
  it("reads a value, and undefined for a missing key", async () => {
    const fetchImpl = vi.fn((url: RequestInfo | URL) => (String(url).endsWith("/data/place") ? json(200, { value: { ref: "Genesis 1" } }) : json(404, { error: "not_found" })));
    const store = createDataStore("sample_saved_place", { fetchImpl: fetchImpl as unknown as typeof fetch });
    await expect(store.get("place")).resolves.toEqual({ ref: "Genesis 1" });
    await expect(store.get("other")).resolves.toBeUndefined();
    expect(String(fetchImpl.mock.calls[0]?.[0])).toContain("/api/experiments/sample_saved_place/data/place");
  });
  it("lists keys", async () => {
    const store = createDataStore("sample_saved_place", { fetchImpl: (() => json(200, { keys: ["a", 1, "b"] })) as unknown as typeof fetch });
    await expect(store.list()).resolves.toEqual(["a", "b"]);
  });
  it("writes with PUT {value} and rejects with the server's code", async () => {
    const put = vi.fn().mockResolvedValueOnce({ ok: true, status: 200, data: { ok: true }, networkError: false }).mockResolvedValueOnce({ ok: false, status: 403, data: { error: "not_enrolled" }, networkError: false });
    const store = createDataStore("sample_saved_place", { put });
    await store.set("place", { ref: "Genesis 1" });
    expect(put).toHaveBeenCalledWith("/api/experiments/sample_saved_place/data/place", { value: { ref: "Genesis 1" } });
    await expect(store.set("place", 1)).rejects.toMatchObject({ code: "not_enrolled", status: 403 });
  });
  it("refuses a bad key or an oversized value without a request", async () => {
    const put = vi.fn();
    const store = createDataStore("sample_saved_place", { put });
    await expect(store.set("bad key", 1)).rejects.toBeInstanceOf(ExperimentDataError);
    await expect(store.set("k", "x".repeat(DATA_MAX_VALUE_BYTES))).rejects.toMatchObject({ code: "too_large" });
    await expect(store.set("k", undefined)).rejects.toMatchObject({ code: "bad_value" });
    expect(put).not.toHaveBeenCalled();
  });
  it("deletes; a network failure rejects as network", async () => {
    const del = vi.fn().mockResolvedValueOnce({ ok: true, status: 200, data: {}, networkError: false }).mockResolvedValueOnce({ ok: false, status: 0, data: {}, networkError: true });
    const store = createDataStore("sample_saved_place", { del });
    await store.delete("place");
    await expect(store.delete("place")).rejects.toMatchObject({ code: "network" });
  });
});
