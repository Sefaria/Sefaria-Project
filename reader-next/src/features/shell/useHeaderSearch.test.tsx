import { afterEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { nameQueryOptions, type NameResponse } from "~/lib/search/autocomplete";
import type { HeaderSearchProps } from "~/ui/SiteHeader/HeaderSearch";
import { ROOM, addressAfter, showAt } from "../../../test/room-router";
import { useHeaderSearch } from "./useHeaderSearch";

const answers: Record<string, NameResponse> = {
  "Temurah 10": { is_ref: true, is_book: false, ref: "Temurah 10", completions: [], completion_objects: [] },
  love: { is_ref: false, completions: [], completion_objects: [] },
};

async function searchAt(href: string) {
  let search!: Omit<HeaderSearchProps, "mobile">;
  const Probe = () => {
    search = useHeaderSearch();
    return null;
  };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const [q, d] of Object.entries(answers)) qc.setQueryData(nameQueryOptions(q).queryKey, d);
  await showAt(href, <Probe />, { qc });
  return search;
}

afterEach(() => vi.unstubAllGlobals());

// @feature SRC-011 @feature SHL-079
describe("the header search inside a Sefaria Social room", () => {
  it("a typed citation opens in the room", async () => {
    const search = await searchAt(`/Genesis.1?lang=bi&ctx=${ROOM}`);
    expect(await addressAfter(() => search.onSmartSubmit!("Temurah 10"))).toMatchObject({ path: "/Temurah.10", ctx: ROOM });
  });

  it("a full-text search and a chosen suggestion stay in the room", async () => {
    const search = await searchAt(`/Genesis.1?lang=bi&ctx=${ROOM}`);
    const results = await addressAfter(() => search.onSmartSubmit!("love"));
    expect(results).toMatchObject({ path: "/search", ctx: ROOM });
    expect(results.search.get("q")).toBe("love");
    expect(await addressAfter(() => search.onChoose!({ type: "Topic", label: "Love", url: "/topics/love" } as never))).toMatchObject({ path: "/topics/love", ctx: ROOM });
  });

  it("outside a room the address carries none", async () => {
    const search = await searchAt("/Genesis.1?lang=bi");
    expect(await addressAfter(() => search.onSmartSubmit!("Temurah 10"))).toMatchObject({ path: "/Temurah.10", ctx: null });
  });
});
