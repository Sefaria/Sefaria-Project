import { afterEach, describe, expect, it, vi } from "vitest";
import { loadAssetSource } from "./source";

vi.mock("~/lib/config", () => ({ PUBLIC_CONFIG: { social: { apiOrigin: "https://assets.example" } } }));
afterEach(() => vi.unstubAllGlobals());

// @feature SHL-093 Asset panel
describe("stored asset highlight scope", () => {
  const manifest = { v: 1, title: "Song", refs: [{ ref: "Mishnah Yoma 5:3" }] };
  const asset = { currentVersionId: "new", manifest, versions: [{ id: "old", n: 1, contentUrl: "https://assets.example/old" }, { id: "new", n: 2, contentUrl: "https://assets.example/new" }] };
  const mock = (body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })));
  it("uses the current manifest for latest or current pinned content", async () => {
    mock(asset);
    expect(await loadAssetSource("abcde123")).toMatchObject({ kind: "url", manifest });
    expect(await loadAssetSource("abcde123@new")).toMatchObject({ kind: "url", manifest });
  });
  it("never applies today's refs to historical content or accepts a malformed manifest", async () => {
    mock(asset);
    expect(await loadAssetSource("abcde123@old")).not.toHaveProperty("manifest");
    mock({ ...asset, manifest: { ...manifest, refs: [{ ref: "" }] } });
    expect(await loadAssetSource("abcde123")).not.toHaveProperty("manifest");
  });
});
