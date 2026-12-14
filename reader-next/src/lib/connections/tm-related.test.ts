import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { QueryClient } from "@tanstack/react-query";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import clientUrls from "../../../fixtures/varnish/related-client-urls.json";
import { manuscriptsForRefs, mediaForRefs } from "./media";
import { fetchSectionResources, resourceCounts, resourcesQueryOptions, sectionSheetsQueryOptions, sheetsAskedApart, withSheets } from "./related";
import { fetchTmWebPages, toSectionResources, toWebPages, type TmRelatedResponse, type TmWebPagesResponse } from "./tm-related";
import { topicsForRefs } from "./topics";
import { sitesOf, sortPages, webPagesQueryOptions } from "./webpages";
import { addLinkToResources } from "~/lib/user/topic-links";

/** Answers of a Django on the Postgres text model, recorded by scripts/record-tm-connections.mjs. */
const DIR = join(__dirname, "../../../fixtures/api-tm/connections");
const recorded = <T = unknown>(file: string): T => JSON.parse(readFileSync(join(DIR, file), "utf8")) as T;
const REQUESTS = recorded<Record<string, string>>("requests.json");

const asked: string[] = [];
beforeEach(() => {
  asked.length = 0;
  setTextModelApiForTest(true);
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      asked.push(url.pathname + url.search);
      const file = REQUESTS[url.pathname + url.search];
      return file ? HttpResponse.json(recorded(file)) : HttpResponse.json({ error: `not recorded: ${url.pathname}${url.search}`, code: "not_found" }, { status: 404 });
    }),
  );
});
afterEach(() => setTextModelApiForTest(undefined));

const genesis = recorded<TmRelatedResponse>("related-genesis-1.json");

// @feature CON-014 @feature CON-071
describe("a section's resources from the text model (/api/tm/related/<section>)", () => {
  it("asks one request, and none of the old endpoint", async () => {
    const old: string[] = [];
    server.use(http.get(/\/api\/related\//, ({ request }) => (old.push(request.url), HttpResponse.json({}))));
    const qc = new QueryClient();
    const res = await qc.fetchQuery(resourcesQueryOptions("Genesis 1"));
    await qc.ensureQueryData(resourcesQueryOptions("Genesis 1"));
    expect(asked).toEqual(["/api/tm/related/Genesis_1"]);
    expect(old).toEqual([]);
    expect(res).toEqual(toSectionResources(genesis));
  });

  it("files every item under the segments it is anchored to, in the answer's order", () => {
    const res = toSectionResources(genesis);
    for (const [list, items] of [
      ["topics", genesis.topicLinks],
      ["manuscripts", genesis.manuscriptPages],
      ["media", genesis.mediaClips],
      ["guides", genesis.guides],
    ] as const) {
      const filed = Object.values(res[list]).reduce((n, rows) => n + rows.length, 0);
      expect(filed).toBe(items.reduce((n, item) => n + item.segments.length, 0));
      for (const [ref, rows] of Object.entries(res[list])) {
        expect(genesis.segments).toContain(ref);
        for (const row of rows) expect(row.anchorRefExpanded).toContain(ref);
      }
    }
    expect(res.sheets).toEqual({});
    // a manuscript page anchored to a range of verses is under each of them
    const page = genesis.manuscriptPages.find((p) => p.segments.length > 1)!;
    expect(page.segments.every((i) => res.manuscripts[genesis.segments[i]!]!.some((m) => m.page_id === page.pageId))).toBe(true);
  });

  // @feature CON-046
  it("gives the Topics list what it reads: each topic once, with who connected it, most prominent first", () => {
    const res = toSectionResources(genesis);
    const topics = topicsForRefs(res.topics, ["Genesis 1:1"]);
    expect(topics[0]).toMatchObject({ slug: "creation", title: { en: "Creation", he: "בריאה" } });
    expect(topics[0]!.description?.en).toContain("six days");
    expect(topics[0]!.sources.map((s) => s.en)).toContain("Curation of the Sefaria Learning Team");
    expect(new Set(topics.map((t) => t.slug)).size).toBe(topics.length);
    expect(topics.length).toBe(new Set(res.topics["Genesis 1:1"]!.map((t) => t.topic)).size);
    // a topic with no published description has an empty one, as the old answer gives it
    const bare = genesis.topicLinks.find((l) => !genesis.topics[l.topic]!.description)!;
    expect(res.topics[genesis.segments[bare.segments[0]!]!]!.find((t) => t.topic === genesis.topics[bare.topic]!.slug)).toMatchObject({ description: {} });
  });

  // @feature CON-060 @feature CON-059
  it("gives the Manuscripts and Torah Readings views the old rows", () => {
    const res = toSectionResources(genesis);
    const pages = manuscriptsForRefs(res.manuscripts, ["Genesis 1:1"]);
    expect(pages[0]).toMatchObject({ manuscript_slug: "leningrad-codex-(1008-ce)", page_id: "LC_Folio_1v", manuscript: { title: "Leningrad Codex (1008 CE)", he_title: "כתב יד לנינגרד (1008)" } });
    expect(pages[0]!.image_url).toMatch(/^https:\/\/manuscripts\.sefaria\.org\/.+\.jpg$/);
    expect(pages[0]!.thumbnail_url).toMatch(/_thumbnail\.jpg$/);
    const clips = mediaForRefs(res.media, ["Genesis 1:1", "Genesis 1:2"]);
    expect(clips.map((c) => c.anchorRef)).toEqual(["Genesis 1:1", "Genesis 1:2"]);
    expect(clips[0]).toMatchObject({ media_url: expect.stringMatching(/Bereshit-1\.mp3$/), source: "PocketTorah", source_site: "http://www.pockettorah.com", license: "CC-BY-SA", start_time: "2.028362", end_time: "9.018015" });
  });

  it("counts the Resources rows; sheets are none until they are put in", () => {
    const res = toSectionResources(genesis);
    const counts = resourceCounts(res, ["Genesis 1:1"], { webpages: null, translations: 3 });
    expect(counts).toMatchObject({ sheets: 0, audio: 1, guides: 0, translations: 3, webpages: null });
    expect(counts.topics).toBeGreaterThan(3);
    expect(counts.manuscripts).toBeGreaterThan(0);
    const avot = toSectionResources(recorded<TmRelatedResponse>("related-pirkei-avot-1-1.json"));
    expect(resourceCounts(avot, ["Pirkei Avot 1:1"], { webpages: null, translations: 0 }).guides).toBe(1);
  });

  // @feature CON-046 a moderator's new topic link goes into the cached resources (lib/user/topic-links.ts)
  it("takes a topic link added by a moderator like the old cache does", async () => {
    const qc = new QueryClient();
    await qc.fetchQuery(resourcesQueryOptions("Berakhot 2a"));
    addLinkToResources(qc, "Berakhot 2a", { topic: "new-topic", title: { en: "New", he: "חדש" }, anchorRef: "Berakhot 2a:1", anchorRefExpanded: ["Berakhot 2a:1"] });
    const topics = topicsForRefs(qc.getQueryData(resourcesQueryOptions("Berakhot 2a").queryKey)!.topics, ["Berakhot 2a:1"]);
    expect(topics.map((t) => t.slug)).toContain("new-topic");
  });

  it("an error of the endpoint is the client's error (404 for a ref that does not exist)", async () => {
    await expect(fetchSectionResources("No Such Book 1")).rejects.toMatchObject({ status: 404 });
  });
});

// @feature CON-014 the Sheets count on the text model
describe("the sheets of a section, asked apart on the text model", () => {
  it("asks the old endpoint with its pinned URL and keeps only the sheets", async () => {
    const seen: string[] = [];
    server.use(
      http.get(/\/api\/related\//, ({ request }) => {
        const u = new URL(request.url);
        seen.push(u.pathname + u.search);
        return HttpResponse.json({ sheets: [{ id: 7, owner: 3, anchorRef: "Genesis 1:1-2" }], topics: [{ topic: "light", anchorRef: "Genesis 1:3" }], manuscripts: [], media: [], guides: [] });
      }),
    );
    expect(sheetsAskedApart()).toBe(true);
    const qc = new QueryClient();
    const sheets = await qc.fetchQuery(sectionSheetsQueryOptions("Genesis 1"));
    expect(seen).toEqual([clientUrls.urls["Genesis 1"]]);
    expect(sheets).toEqual({ "Genesis 1:1": [{ id: 7, anchorRef: "Genesis 1:1-2" }], "Genesis 1:2": [{ id: 7, anchorRef: "Genesis 1:1-2" }] });
    // put into the text model's resources, they are counted; the other lists are untouched
    const res = toSectionResources(genesis);
    const whole = withSheets(res, sheets)!;
    expect(resourceCounts(whole, ["Genesis 1:1"], { webpages: null, translations: 0 }).sheets).toBe(1);
    expect(whole.topics).toBe(res.topics);
    expect(withSheets(res, undefined)).toBe(res);
    expect(withSheets(undefined, sheets)).toBeUndefined();
  });

  it("is forgotten with the section's resources (same key prefix)", () => {
    expect(sectionSheetsQueryOptions("Genesis 1").queryKey.slice(0, 2)).toEqual([...resourcesQueryOptions("Genesis 1").queryKey]);
  });

  it("is not asked without the text model: the section's resources hold the sheets", () => {
    setTextModelApiForTest(false);
    expect(sheetsAskedApart()).toBe(false);
  });
});

// @feature CON-052 @feature CON-053
describe("web pages from the text model (/api/tm/related/<segment>/websites)", () => {
  const psalms = recorded<TmWebPagesResponse>("websites-psalms-23-1.json");

  it("asks one request and gives the reader's pages, each with its site", async () => {
    const pages = await new QueryClient().fetchQuery(webPagesQueryOptions("Psalms 23:1"));
    expect(asked).toEqual(["/api/tm/related/Psalms_23%3A1/websites?limit=1000"]);
    expect(pages).toEqual(toWebPages(psalms));
    expect(pages).toHaveLength(psalms.total);
    expect(pages.length).toBeGreaterThan(3);
    for (const p of pages) {
      expect(p.url).toMatch(/^https?:\/\//);
      expect(p.siteName).toBeTruthy();
      expect(p.favicon).toMatch(/^https:\/\/www\.google\.com\/s2\/favicons\?domain=/);
      expect(p.domain).toBe(new URL(p.url).host);
      expect(p.anchorRefExpanded).toEqual(["Psalms 23:1"]);
      expect(typeof p.linkerHits).toBe("number");
    }
  });

  it("feeds the sidebar's grouping and ordering", async () => {
    const pages = toWebPages(psalms);
    const sites = sitesOf(pages, "english");
    expect(sites.reduce((n, s) => n + s.count, 0)).toBe(pages.length);
    expect(new Set(sites.map((s) => s.name))).toEqual(new Set(psalms.sites.map((s) => s.name)));
    // every page is filed under the one verse asked, so the order is: the interface language first, single verses before ranges
    const sorted = sortPages(pages, "english");
    expect(sorted).toHaveLength(pages.length);
    const firstRange = sorted.findIndex((p) => p.anchorRef.includes("-"));
    expect(sorted.slice(0, firstRange).some((p) => !p.anchorRef.includes("-"))).toBe(true);
  });

  it("reads a long list a page at a time", async () => {
    const pages = await fetchTmWebPages("Mishnah Sanhedrin 4:5", undefined, 10);
    const first = recorded<TmWebPagesResponse>("websites-mishnah-sanhedrin-4-5-page-1.json");
    const second = recorded<TmWebPagesResponse>("websites-mishnah-sanhedrin-4-5-page-2.json");
    expect(first.total).toBeGreaterThan(10);
    expect(asked).toEqual(["/api/tm/related/Mishnah_Sanhedrin_4%3A5/websites?limit=10", "/api/tm/related/Mishnah_Sanhedrin_4%3A5/websites?offset=10&limit=10"]);
    expect(pages).toEqual([...toWebPages(first), ...toWebPages(second)]);
    expect(pages).toHaveLength(first.total);
    expect(new Set(pages.map((p) => `${p.url} ${p.anchorRef}`)).size).toBe(pages.length);
  });
});
