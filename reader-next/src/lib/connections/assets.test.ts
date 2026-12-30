import { afterEach, describe, expect, it, vi } from "vitest";
import { loadAssetSource } from "~/features/assets/source";
import { assetsApi, assetsForRefs, fetchPassageAssets, type PassageAsset } from "./assets";

const config = vi.hoisted((): { PUBLIC_CONFIG: { apiOrigin: string; assetsSource?: "sefaria"; social?: { apiOrigin: string } } } => ({
  PUBLIC_CONFIG: { apiOrigin: "", social: { apiOrigin: "https://social.example.org" } },
}));
vi.mock("~/lib/config", () => config);

const asset = (id: string, anchorRefs: string[]): PassageAsset => ({ id, title: id, anchorRefs, refs: [] });

// @feature CON-075 Interactive pages on a passage
describe("interactive pages on a passage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    config.PUBLIC_CONFIG = { apiOrigin: "", social: { apiOrigin: "https://social.example.org" } };
  });

  it("keeps the pages that cover a selected segment", () => {
    const all = [asset("a", ["Genesis 1:1", "Genesis 1:2"]), asset("b", ["Genesis 1:20"])];
    expect(assetsForRefs(all, ["Genesis 1:2"]).map((a) => a.id)).toEqual(["a"]);
    expect(assetsForRefs(all, ["Genesis 1:5"])).toEqual([]);
    expect(assetsForRefs(undefined, ["Genesis 1:5"])).toEqual([]);
  });

  it("asks Social for the section, and validates the answer", async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ ref: "Genesis 1", assets: [asset("a", ["Genesis 1:1"])] })));
    vi.stubGlobal("fetch", fetch);
    expect((await fetchPassageAssets("Genesis 1")).map((a) => a.id)).toEqual(["a"]);
    expect(String((fetch.mock.calls[0] as unknown[])[0])).toBe("https://social.example.org/api/v1/claude-assets/ref/Genesis%201");
  });

  it("reads the passage and the page from Sefaria where the deployment says so, on the page's own origin", async () => {
    config.PUBLIC_CONFIG.assetsSource = "sefaria";
    const id = "457875fe-06e6-4e6e-8517-470b1a0a2b83";
    const fetch = vi.fn(async (url: string) =>
      url.includes("/ref/")
        ? new Response(JSON.stringify({ ref: "Genesis 1", assets: [asset(id, ["Genesis 1:1"])] }))
        : new Response(JSON.stringify({ id, title: "Days", currentVersionId: "v1", versions: [{ id: "v1", n: 1, contentUrl: "https://content.example/v1" }] })),
    );
    vi.stubGlobal("fetch", fetch);
    expect((await fetchPassageAssets("Genesis 1")).map((a) => a.id)).toEqual([id]);
    expect(await loadAssetSource(id)).toMatchObject({ kind: "url", url: "https://content.example/v1" });
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(["/api/assets/ref/Genesis%201", `/api/assets/${id}`]);
  });

  it("is off where neither is configured", () => {
    config.PUBLIC_CONFIG.social = undefined;
    expect(assetsApi()).toBeUndefined();
  });

  it("a failure, an error status or a malformed answer is simply none", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    expect(await fetchPassageAssets("Genesis 1")).toEqual([]);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 503 })));
    expect(await fetchPassageAssets("Genesis 1")).toEqual([]);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ assets: [{ title: 3 }] }))));
    expect(await fetchPassageAssets("Genesis 1")).toEqual([]);
  });
});
