import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { QueryClient } from "@tanstack/react-query";
import { server } from "../../../test/msw/server";
import { essaysFor, topLevelSummary } from "./summary";
import { baseToDependent, type DependentMeta } from "~/lib/text/link-map";
import {
  countsBySegment,
  fetchLinkCounts,
  fetchLinkList,
  fetchLinksIntoBook,
  filterParams,
  linkCountsQueryOptions,
  linkListQueryKey,
  refOfSelection,
  representativeLinks,
  selectionScope,
  summaryForSelection,
  toLinkCounts,
} from "./tm-links";
import { makeIndexLookup } from "./links";

/** Answers of a Django on the Postgres text model, recorded by scripts/record-tm-connections.mjs. */
const DIR = join(__dirname, "../../../fixtures/api-tm/connections");
const recorded = <T = unknown>(file: string): T => JSON.parse(readFileSync(join(DIR, file), "utf8")) as T;
const REQUESTS = recorded<Record<string, string>>("requests.json");

const asked: string[] = [];
beforeEach(() => {
  asked.length = 0;
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      asked.push(url.pathname + url.search);
      const file = REQUESTS[url.pathname + url.search];
      return file ? HttpResponse.json(recorded(file)) : HttpResponse.json({ error: `not recorded: ${url.pathname}${url.search}`, code: "not_found" }, { status: 404 });
    }),
  );
});

const berakhot = toLinkCounts(recorded("links-summary-berakhot-2a.json"));
const range = toLinkCounts(recorded("links-summary-berakhot-2a-1-3.json"));
const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);

// @feature CON-071
describe("link counts of a section (/api/tm/links/<ref>/summary)", () => {
  it("asks one small request per section and is cached", async () => {
    const qc = new QueryClient();
    const counts = await qc.ensureQueryData(linkCountsQueryOptions("Berakhot 2a"));
    await qc.ensureQueryData(linkCountsQueryOptions("Berakhot 2a"));
    expect(asked).toEqual(["/api/tm/links/Berakhot_2a/summary"]);
    expect(counts.ref).toBe("Berakhot 2a");
    expect(counts.book).toBe("Berakhot");
    expect(counts.segments[0]).toBe("Berakhot 2a:1");
    expect(counts.books.length).toBeGreaterThan(20);
  });

  it("is kept under the links key, so a link written or removed forgets it", () => {
    expect(linkCountsQueryOptions("Berakhot 2a").queryKey[0]).toBe("links");
    expect(linkListQueryKey({ ref: "Berakhot 2a:1", name: "Rashi" })[0]).toBe("links");
  });

  it("a ref that does not exist is the API's 404", async () => {
    await expect(fetchLinkCounts("No Such Book 1")).rejects.toMatchObject({ status: 404 });
  });
});

// @feature CON-029
describe("countsBySegment", () => {
  it("counts every link on its segment", () => {
    const all = countsBySegment(berakhot, []);
    expect(Object.keys(all).every((ref) => berakhot.segments.includes(ref))).toBe(true);
    expect(all["Berakhot 2a:1"]).toBeGreaterThan(50);
    const cells = berakhot.bySegment.get("Berakhot 2a:1")!;
    expect(all["Berakhot 2a:1"]).toBe(cells.reduce((n, c) => n + c[3], 0));
  });

  it("follows the sidebar's filter: a category, a commentator (its commentary only), a quoting commentator, an essay (no dots)", () => {
    const all = countsBySegment(berakhot, []);
    const commentary = countsBySegment(berakhot, ["Commentary"]);
    const rashi = countsBySegment(berakhot, ["Rashi"]);
    expect(sum(commentary)).toBeLessThan(sum(all));
    expect(sum(rashi)).toBeGreaterThan(0);
    expect(sum(rashi)).toBeLessThan(sum(commentary));
    // "Rashi" is a commentator here, so the filter leaves out the places where another Rashi merely quotes the page
    const quoting = countsBySegment(berakhot, ["Rashi|Quoting"]);
    const rashiBooks = berakhot.books.map((b, i) => [b, i] as const).filter(([b]) => b.collectiveTitle.en === "Rashi");
    const of = (category: string) => new Set(rashiBooks.filter(([b]) => b.category === category).map(([, i]) => i));
    const total = (wanted: Set<number>) => [...berakhot.bySegment.values()].flat().filter((c) => wanted.has(c[0])).reduce((n, c) => n + c[3], 0);
    expect(sum(rashi)).toBe(total(of("Commentary")));
    expect(sum(quoting)).toBe(total(of("Quoting Commentary")));
    expect(countsBySegment(berakhot, ["Anything|Essay"])).toEqual({});
  });
});

// @feature CON-019 @feature CON-020
describe("summaryForSelection", () => {
  const ctx = { catalog: undefined, baseCategory: "Talmud", hebrew: false };

  it("one verse: its own counts, Commentary first, the section's other commentators greyed (count 0)", () => {
    const summary = summaryForSelection(berakhot, ["Berakhot 2a:1"], { ...ctx, narrowerThanSection: true });
    expect(summary[0]!.category).toBe("Commentary");
    const cells = berakhot.bySegment.get("Berakhot 2a:1")!;
    expect(summary.reduce((n, c) => n + c.count, 0)).toBe(cells.reduce((n, c) => n + c[1], 0));
    const names = new Set(cells.filter((c) => berakhot.books[c[0]]!.category === "Commentary").map((c) => berakhot.books[c[0]]!.collectiveTitle.en));
    const greyed = summary[0]!.books.filter((b) => b.count === 0);
    expect(greyed.every((b) => !names.has(b.book))).toBe(true);
    expect(summary[0]!.books.filter((b) => b.count > 0).map((b) => b.book).sort()).toEqual([...names].sort());
    expect(summary[0]!.books.find((b) => b.book === "Rashi")?.fullTitle).toBe("Rashi on Berakhot");
  });

  it("the whole section: the totals of the answer", () => {
    const summary = summaryForSelection(berakhot, berakhot.segments, { ...ctx, narrowerThanSection: false });
    expect(summary.reduce((n, c) => n + c.count, 0)).toBe(berakhot.totals.reduce((n, t) => n + t.count, 0));
    expect(topLevelSummary(summary).categories.some((c) => c.category === "Quoting Commentary")).toBe(false);
  });

  it("several verses: the server's count of their range, where a link on a range of verses is one", () => {
    const selected = ["Berakhot 2a:1", "Berakhot 2a:2", "Berakhot 2a:3"];
    expect(selectionScope(berakhot, selected).kind).toBe("range");
    expect(refOfSelection(berakhot, selected, "Berakhot 2a")).toBe("Berakhot 2a:1-3");
    expect(refOfSelection(berakhot, ["Berakhot 2a:2"], "Berakhot 2a")).toBe("Berakhot 2a:2");
    expect(refOfSelection(berakhot, berakhot.segments, "Berakhot 2a")).toBe("Berakhot 2a");
    const exact = summaryForSelection(berakhot, selected, { ...ctx, narrowerThanSection: true }, range);
    const added = summaryForSelection(berakhot, selected, { ...ctx, narrowerThanSection: true });
    const count = (s: typeof exact) => s.reduce((n, c) => n + c.count, 0);
    expect(count(exact)).toBe(range.totals.reduce((n, t) => n + t.count, 0));
    expect(count(added)).toBeGreaterThanOrEqual(count(exact)); // until the range arrives: each verse's links added up
  });

  it("essays and book names come from one link per book", () => {
    const links = representativeLinks(berakhot);
    expect(links.length).toBe(berakhot.books.length + berakhot.essays.length);
    expect(essaysFor(links, {}).every((e) => e.title.en && e.sourceRef)).toBe(true);
    expect(makeIndexLookup(undefined, links)("Rashi")?.categories).toEqual(["Commentary"]);
  });
});

// @feature CON-027 @feature CON-032
describe("link lists (/api/tm/links/<ref>?name=…)", () => {
  it("asks for a filter as filterLinks reads it", () => {
    const lookup = makeIndexLookup(undefined, berakhot.books);
    expect(filterParams("Rashi", lookup)).toEqual({ name: "Rashi", category: "Commentary" });
    expect(filterParams("Rashi|Quoting", lookup)).toEqual({ name: "Rashi", category: "Quoting Commentary" });
    expect(filterParams("Tanakh", lookup)).toEqual({ name: "Tanakh" });
    expect(filterParams("On the Page|Essay", lookup)).toEqual({ essay: "On the Page" });
  });

  it("a page of links comes sorted, as the reader's links, with the text of each linked passage", async () => {
    const list = await fetchLinkList({ ref: "Berakhot 2a:1", name: "Rashi", category: "Commentary", limit: 20, text: true });
    expect(asked).toEqual(["/api/tm/links/Berakhot_2a%3A1?name=Rashi&category=Commentary&limit=20&text=1"]);
    expect(list.total).toBe(list.links.length);
    const first = list.links[0]!;
    expect(first).toMatchObject({ category: "Commentary", index_title: "Rashi on Berakhot", collectiveTitle: { en: "Rashi" }, anchorRef: "Berakhot 2a:1", anchorVerse: 1 });
    expect(first.sourceRef).toMatch(/^Rashi on Berakhot 2a:1:\d+$/);
    expect(first.sourceSectionRef).toBe("Rashi on Berakhot 2a:1");
    expect(first.sourceHeRef).toMatch(/[א-ת]/);
    expect(list.links.map((l) => l.commentaryNum)).toEqual([...list.links.map((l) => l.commentaryNum)].sort((a, b) => a - b));
    expect(first.text?.primary?.parts[0]).toMatch(/[א-ת]/);
    expect(first.text?.primary).toMatchObject({ lang: "he", dir: "rtl" });
  });

  it("Hebrew order and a small page", async () => {
    const list = await fetchLinkList({ ref: "Psalms 23:1", name: "Midrash", hebrew: true, limit: 5, text: true });
    expect(asked).toEqual(["/api/tm/links/Psalms_23%3A1?name=Midrash&sort=he&limit=5&text=1"]);
    expect(list.links).toHaveLength(5);
    expect(list.total).toBeGreaterThan(5);
    expect(list.links.every((l) => l.category === "Midrash")).toBe(true);
  });

  // @feature SHL-090
  it("linked panels: a section's links into one book place the commentary beside its verse", async () => {
    const links = await fetchLinksIntoBook("Berakhot 2a", "Rashi on Berakhot");
    expect(asked).toEqual(["/api/tm/links/Berakhot_2a?index=Rashi+on+Berakhot&limit=1000"]);
    expect(links.length).toBeGreaterThan(5);
    const rashi = { title: "Rashi on Berakhot", dependence: "Commentary", base_text_titles: ["Berakhot"], base_text_mapping: "many_to_one" } as DependentMeta;
    expect(baseToDependent("Berakhot 2a:1", rashi, links)).toBe("Rashi on Berakhot 2a:1:1");
  });
});
