import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { http, HttpResponse } from "msw";
import { QueryClient } from "@tanstack/react-query";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";

// server functions run in place (their validator, then their handler), as on the server
vi.mock("@tanstack/react-start", async (importOriginal) => {
  const createServerFn = () => {
    let validate: (d: unknown) => unknown = (d) => d;
    const chain = {
      validator: (v: (d: unknown) => unknown) => ((validate = v), chain),
      handler: (h: (a: { data: unknown }) => unknown) => (args: { data: unknown }) => h({ data: validate(args?.data) }),
    };
    return chain;
  };
  return { ...(await importOriginal<object>()), createServerFn };
});
vi.mock("~/lib/versions/prefs-source", () => ({ readVersionPrefs: () => Promise.resolve({}) }));

const { entityQueryOptions } = await import("~/lib/connections/entity");
const { fetchTopicList } = await import("./toc-source");
const { topicPoolQueryOptions } = await import("./topics-api");
const { bucketTabs, TOPIC_PAGE_SIZE } = await import("./topic-page");
const { sourceTextsQueryOptions, topicPageQueryOptions } = await import("./topic-page-source");
const { keepDeliveredTexts, partitionRefs, sourceTextsFromTm, topicListFromTm, topicPageFromTm } = await import("./tm-topics");
type TmTopicPage = import("./tm-topics").TmTopicPage;

/** Answers of a Django on the Postgres text model, recorded by scripts/record-tm-topics.mjs. */
const DIR = join(__dirname, "../../../fixtures/api-tm/topics");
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

const bereshit = recorded<TmTopicPage>("topic-parashat-bereshit-en.json");
const rashi = recorded<TmTopicPage>("topic-rashi-he.json");
const portions = recorded<TmTopicPage>("topic-torah-portions-en-fr.json");

// @feature TOP-015 @feature TOP-021
describe("a topic page from the text model (/api/tm/topic/<slug>)", () => {
  it("is one request: the topic, its sources and the first texts (no TOC, A–Z list, catalogue or bulktext read)", async () => {
    const old: string[] = [];
    server.use(http.get(/\/api\/(v2\/topics|topics|topics-toc|index|bulktext)\b/, ({ request }) => (old.push(request.url), HttpResponse.json({}))));
    const result = await new QueryClient().fetchQuery(topicPageQueryOptions("parashat-bereshit", "en"));
    expect(asked).toEqual(["/api/tm/topic/parashat-bereshit?lang=en&text=70"]);
    expect(old).toEqual([]);
    // the local database has no topic pools: a topic outside the Library's pool is Django's 404, as on the old path
    expect(bereshit.pools).not.toContain("library");
    expect(result).toEqual({ kind: "missing" });
  });

  it("a topic that does not exist is missing", async () => {
    expect(await new QueryClient().fetchQuery(topicPageQueryOptions("no-such-topic", "en"))).toEqual({ kind: "missing" });
  });

  it("keeps the sources in the answer's order, each with its book, order and curation", () => {
    for (const answer of [bereshit, rashi, portions]) {
      const { page } = topicPageFromTm(answer);
      expect(page.refs.map((g) => g.linkType)).toEqual(answer.sourceGroups.map((g) => g.linkType));
      page.refs.forEach((g, i) => {
        const sources = answer.sourceGroups[i]!.sources;
        expect(g.refs.map((r) => r.ref)).toEqual(sources.map((s) => s.ref));
        g.refs.forEach((r, j) => {
          const s = sources[j]!;
          if (s.book !== undefined) {
            expect(r.index).toBe(answer.books[s.book]!.title);
            expect(page.indexes[r.index!]!.categories).toEqual(answer.books[s.book]!.categories);
          }
          expect(r.order?.tfidf).toBe(s.order?.tfidf);
          expect(r.order?.curatedPrimacy).toEqual(s.order?.curatedPrimacy);
        });
      });
      expect(Object.keys(page.indexes).sort()).toEqual([...new Set(answer.books.map((b) => b.title))].sort());
    }
  });

  it("a parasha: its ref and portion; an author: Top Citations only, works, a period", () => {
    const { page } = topicPageFromTm(bereshit);
    expect(page.ref?.en).toBe("Genesis 1:1-6:8");
    expect(page.parasha).toBe("Bereshit");
    expect(page.category?.slug).toBe("torah-portions");
    expect(page.panelCategory).toBe(bereshit.categories.map((c) => c.slug).join("|"));
    expect(page.siblings[0]!.slug).toBe("parashat-bereshit");
    const r = topicPageFromTm(rashi).page;
    expect(r.refs.map((g) => g.linkType)).toEqual(["popular-writing-of"]);
    expect(r.works.length).toBeGreaterThan(0);
    expect(r.timePeriod?.yearRange.en).toBeTruthy();
    expect(r.learnMore.some((l) => l.en)).toBe(true);
    expect(r.links.every((g) => g.shouldDisplay && g.links.every((l) => l.hasOrder))).toBe(true);
  });

  it("the texts that came with it are the first 70 of each tab, sanitized, keyed by ref", () => {
    for (const [answer, lang] of [[bereshit, "en"], [rashi, "he"], [portions, "en"]] as const) {
      const { page, texts } = topicPageFromTm(answer);
      const tabs = bucketTabs(page.refs, lang, false);
      const first = new Set(Object.values(tabs).flatMap((t) => t.refs.slice(0, TOPIC_PAGE_SIZE).map((r) => r.ref)));
      expect(new Set(Object.keys(texts))).toEqual(first);
      for (const [ref, t] of Object.entries(texts)) {
        expect(t.ref).toBe(ref);
        expect(`${t.en ?? ""}${t.he ?? ""}`).not.toMatch(/<script|onerror=/i);
      }
      expect(Object.values(texts).some((t) => t.he)).toBe(true);
    }
  });

  it("a list's first request is answered from the texts that came with the page; the next ones ask /api/tm/texts", async () => {
    const qc = new QueryClient();
    const { page, texts } = topicPageFromTm(bereshit);
    keepDeliveredTexts(qc, undefined, texts);
    const first = bucketTabs(page.refs, "en", false).sources!.refs.slice(0, TOPIC_PAGE_SIZE).map((r) => r.ref);
    const got = await qc.fetchQuery(sourceTextsQueryOptions(first, undefined));
    expect(asked).toEqual([]);
    expect(Object.keys(got)).toEqual(first);
    // in another translation language they are not the same texts: asked
    expect(Object.keys(await qc.fetchQuery(sourceTextsQueryOptions(first.slice(0, 1), "fr")).catch(() => ({})))).toEqual([]);
    expect(asked).toHaveLength(1);
    asked.length = 0;
    // without a page (another query client: what a server request or another tab holds), every ref is asked
    const refs = ["Genesis 1:1", "Berakhot 2a:1-3", "Psalms 23", "Not A Book 3:4"];
    const other = await new QueryClient().fetchQuery(sourceTextsQueryOptions(refs, undefined));
    expect(asked).toHaveLength(1);
    expect(asked[0]).toMatch(/^\/api\/tm\/texts\?ref=Genesis\+1%3A1&ref=/);
    expect(other).toEqual(sourceTextsFromTm(recorded("texts.json")));
    expect(other["Not A Book 3:4"]).toEqual({ ref: "Not A Book 3:4", error: true });
    expect(other["Genesis 1:1"]!.he).toBeTruthy();
    expect(other["Genesis 1:1"]!.heRef).toBeTruthy();
  });

  it("splits the refs of a texts request where its query would grow too long", () => {
    const refs = Array.from({ length: 70 }, (_, i) => `Contemporary Halakhic Problems, Vol V, Chapter V Use of Automatic Telephone ${i}`);
    const parts = partitionRefs(refs);
    expect(parts.flat()).toEqual(refs);
    expect(parts.length).toBeGreaterThan(1);
    for (const p of parts) expect(p.map((r) => encodeURIComponent(r).length + 5).reduce((a, b) => a + b)).toBeLessThanOrEqual(3500);
  });
});

// @feature CON-045
describe("the popup on a name (/api/tm/topic/<slug>/brief)", () => {
  it("one request, the fields the popup reads", async () => {
    const e = await new QueryClient().fetchQuery(entityQueryOptions("moses"));
    expect(asked).toEqual(["/api/tm/topic/moses/brief"]);
    expect(e.slug).toBe("moses");
    expect(e.primaryTitle?.en).toBe("Moses");
  });
  it("an ambiguous name lists what it may mean", async () => {
    const e = await new QueryClient().fetchQuery(entityQueryOptions("rav-adda-(ambiguous)"));
    expect(e.possibilities!.length).toBeGreaterThan(1);
    for (const p of e.possibilities!) expect(p.primaryTitle?.en).toBeTruthy();
  });
});

// @feature TOP-014
describe("the A–Z list (/api/tm/topics)", () => {
  it("asks the slim list, never the old one; the local database has no pool, so it is empty there", async () => {
    const list = await fetchTopicList();
    expect(asked).toEqual(["/api/tm/topics"]);
    expect(list).toEqual(topicListFromTm(recorded("topics.json")));
    expect(list).toEqual([]);
  });
  it("rows become the reader's items: every title, displayable, in the Library's pool", () => {
    // the answer's shape, as the backend test compares it with get_all_topics (text_model/api/tests/topics_api_test.py)
    const items = topicListFromTm({ columns: ["slug", "en", "he", "titlesEn", "titlesHe", "description"], topics: [["moses", "Moses", "משה", ["Moses", "Moshe"], ["משה"], { en: "Prophet" }]] });
    expect(items).toEqual([
      {
        slug: "moses",
        primaryTitle: { en: "Moses", he: "משה" },
        description: { en: "Prophet" },
        shouldDisplay: true,
        pools: ["library"],
        titles: [
          { text: "Moses", lang: "en" },
          { text: "Moshe", lang: "en" },
          { text: "משה", lang: "he" },
        ],
      },
    ]);
  });
});

// @feature TOP-005
describe("the landing page's cloud (/api/tm/topics/pool/<pool>)", () => {
  it("asks the slim sample; the local database has no pool, so it is empty there", async () => {
    const sample = await new QueryClient().fetchQuery(topicPoolQueryOptions("general_en", 50));
    expect(asked).toEqual(["/api/tm/topics/pool/general_en?n=50"]);
    expect(sample).toEqual(recorded<{ topics: unknown[] }>("pool-general-en.json").topics);
  });
});
