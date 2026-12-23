// @vitest-environment node
/**
 * Equivalence of the two ways the reader builds a topic page, its sources' texts, the popup on a name and the topics TOC, against a
 * live Django on the Postgres text model (docs/text-data-model/new-apis.md, rule 9). Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/topics/tm-topics.tm-live.test.ts
 *
 * The old page is built as readTopicPage builds it (the topic from `/api/v2/topics/<slug>` asked with the interface language's
 * cookie, the topics TOC, the catalogue for the sources' books, and whether the A–Z list (`/api/topics?limit=0`) lists it: `listed`),
 * the new one from `/api/tm/topic/<slug>?lang=&text=70` (tm-topics.ts). Differences handled here (listed in new-apis.md):
 *  - the new answer serves only the link groups the side column shows (`shouldDisplay`): the old groups are compared after that
 *    filter, which the page applies itself (topic-page.ts sideSections);
 *  - `hasOrder` of a related topic is true on the new path (every served link is ordered); see the assertion below;
 *  - of sources merged because they overlap, the ref shown can differ (alignMerged).
 */
import { beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest, tmGet } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { fetchCatalog } from "~/lib/catalog/toc";
import { entityQueryOptions } from "~/lib/connections/entity";
import { fetchTopicList, fetchTopicTocTree } from "./toc-source";
import { topicPoolQueryOptions } from "./topics-api";
import { bucketTabs, TOPIC_PAGE_SIZE, type SourceText, type TopicPageModel } from "./topic-page";
import { indexLookup, refLinkTypeFilters, sourceTextsQueryOptions, topicApiPath, topicPageModel } from "./topic-page-source";
import { shouldDisplayInModule, type TopicListItem } from "./topic-model";
import { topicTocCategoryPaths, type TopicTocNode } from "./topic-toc";
import { fetchTmTopicPage, topicPageFromTm, type TmTopicPage } from "./tm-topics";

const LIVE = process.env.TM_LIVE;

/** People, an author under Authors (Top Citations only), a parasha, a category, an ambiguous name, a portal, sources on whole
 * sections and nodes, a dictionary entry among the sources, no sources, a Hebrew slug and the largest topics. */
const SLUGS = [
  "moses",
  "shabbat",
  "torah-portions",
  "rashi",
  "rambam",
  "parashat-bereshit",
  "rav-adda-(ambiguous)",
  "jonathan-sacks",
  "prayer",
  "laws-of-judges-and-courts",
  "adam-and-eve",
  "halakhic-principles",
  "desire-(חשק-אבה)",
  "abraham",
];
const LANGS = ["en", "he"] as const;

let shared: Promise<{ toc: TopicTocNode[]; books: ReturnType<typeof indexLookup>["books"]; listed: Set<string> }> | undefined;
const context = () =>
  (shared ??= (async () => {
    setTextModelApiForTest(false);
    const [toc, catalog, list] = await Promise.all([fetchTopicTocTree(LIVE), fetchCatalog(), fetchTopicList(LIVE)]);
    return { toc, books: indexLookup(catalog.tree).books, listed: new Set(list.map((t) => t.slug)) };
  })());

async function oldPage(slug: string, lang: "en" | "he"): Promise<TopicPageModel> {
  const { toc, books, listed } = await context();
  const tocPaths = topicTocCategoryPaths(toc);
  const filters = refLinkTypeFilters(tocPaths[slug]?.at(-1)?.slug);
  const r = await fetch(`${LIVE}${topicApiPath(slug, filters)}`, { headers: { cookie: `interfaceLang=${lang === "he" ? "hebrew" : "english"}` } });
  expect(r.status).toBe(200);
  return topicPageModel(await r.json(), { slug, tocPaths, toc, books, listed: listed.has(slug) });
}

/** The page with the old path's extra link groups (never shown) left out. */
const shown = (p: TopicPageModel): TopicPageModel => ({ ...p, links: p.links.filter((g) => g.shouldDisplay) });

/**
 * The old page with the rows whose shown ref is the old code's arbitrary pick replaced by the new ones: of sources merged because
 * they overlap, the ref shown depends on the order the old code walks a set of segment-ref strings (Python's string hash seed,
 * `iterate_and_merge`). Such a row must be of the same book; at most three per page.
 */
function alignMerged(old: TopicPageModel, now: TopicPageModel): TopicPageModel {
  let picked = 0;
  const refs = old.refs.map((g, i) => ({
    ...g,
    refs: g.refs.map((r, j) => {
      const n = now.refs[i]?.refs[j];
      if (!n || n.ref === r.ref || n.index !== r.index) return r;
      picked++;
      return n;
    }),
  }));
  expect(picked).toBeLessThanOrEqual(3);
  return { ...old, refs };
}

/** The texts of refs the old way (`/api/bulktext`), or the new way without a topic answer (`/api/tm/texts`). */
async function texts(refs: readonly string[], translation: string | undefined, tm: boolean): Promise<Record<string, SourceText>> {
  setTextModelApiForTest(tm);
  return makeQueryClient().fetchQuery(sourceTextsQueryOptions(refs, translation));
}

describe.skipIf(!LIVE)("topics: /api/tm/topic against /api/v2/topics + /api/topics-toc + /api/index + /api/bulktext", () => {
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));

  it.each(SLUGS.flatMap((slug) => LANGS.map((lang) => [slug, lang] as const)))("%s (%s): the page model, and the texts that come with it", async (slug, lang) => {
    const old = await oldPage(slug, lang);
    const answer = await fetchTmTopicPage(slug, lang, undefined, TOPIC_PAGE_SIZE);
    const { page, texts: delivered } = topicPageFromTm(answer);
    // every link the new path serves is ordered, as every link of a shown group is on the old path
    for (const g of shown(old).links) for (const l of g.links) expect(l.hasOrder, `${g.title.en}: ${l.topic}`).toBe(true);
    expect(page).toEqual(alignMerged(shown(old), page));

    // the first 70 sources of each tab come with their text, the text `/api/bulktext` gives of them
    const tabs = bucketTabs(page.refs, lang, false);
    const first = [...new Set(Object.values(tabs).flatMap((t) => t.refs.slice(0, TOPIC_PAGE_SIZE).map((r) => r.ref)))];
    expect(Object.keys(delivered).sort()).toEqual([...first].sort());
    if (first.length) expect(delivered).toEqual(await texts(first, undefined, false));
  });

  it.each(["moses", "shabbat", "prayer"])("%s: the texts after the first 70, and in a translation language", async (slug) => {
    const answer = await fetchTmTopicPage(slug, "en", "fr", TOPIC_PAGE_SIZE);
    const { page, texts: delivered } = topicPageFromTm(answer);
    const sources = bucketTabs(page.refs, "en", false).sources!.refs.map((r) => r.ref);
    const first = sources.slice(0, TOPIC_PAGE_SIZE);
    expect(Object.values(delivered).filter((t) => first.includes(t.ref))).toHaveLength(new Set(first).size);
    expect(Object.fromEntries(first.map((r) => [r, delivered[r]]))).toEqual(await texts(first, "fr", false));
    const later = sources.slice(TOPIC_PAGE_SIZE, 2 * TOPIC_PAGE_SIZE);
    expect(later.length).toBeGreaterThan(0);
    for (const translation of [undefined, "fr"]) expect(await texts(later, translation, true)).toEqual(await texts(later, translation, false));
  });

  it.each([...SLUGS, "cahana-(ambiguous)", "rabbi-eliezer-b-hyrcanus"])("%s: the popup on a name", async (slug) => {
    const both = [];
    for (const tm of [false, true]) {
      setTextModelApiForTest(tm);
      both.push(await makeQueryClient().fetchQuery(entityQueryOptions(slug)));
    }
    // the old answer has every field of the topic; the popup reads these
    const read = (e: Record<string, unknown>): Record<string, unknown> => ({ slug: e.slug, primaryTitle: e.primaryTitle, description: e.description, timePeriod: e.timePeriod, possibilities: (e.possibilities as Record<string, unknown>[] | undefined)?.map(read) });
    expect(read(both[1] as never)).toEqual(read(both[0] as never));
  });

  it("the topics TOC: the same tree with the fields the reader reads", async () => {
    const { toc } = await context();
    const now = (await tmGet<{ toc: TopicTocNode[] }>("topics/toc")).toc;
    const keys = ["slug", "primaryTitle", "shouldDisplay", "displayOrder", "pools", "description", "categoryDescription"] as const;
    const read = (n: TopicTocNode): Record<string, unknown> => ({
      ...Object.fromEntries(keys.filter((k) => n[k] !== undefined).map((k) => [k, n[k]])),
      ...(n.children ? { children: n.children.map(read) } : {}),
    });
    expect(now.map(read)).toEqual(toc.map(read));
    setTextModelApiForTest(true);
    expect(await fetchTopicTocTree()).toEqual(now);
  });

  it("the A–Z list: the same topics in the same order, with what the reader reads; a pool's sample (general_en is empty)", async () => {
    const both = [];
    for (const tm of [false, true]) {
      setTextModelApiForTest(tm);
      both.push({ list: await fetchTopicList(LIVE), pool: await makeQueryClient().fetchQuery(topicPoolQueryOptions("general_en", 50)) });
    }
    const [old, now] = both as [(typeof both)[number], (typeof both)[number]];
    expect(old.list.length).toBeGreaterThan(1000);
    // the list's filter (shouldDisplayInModule), its cards and A–Z slices: the titles per language (new-apis.md, Topics)
    const read = (t: TopicListItem) => ({
      slug: t.slug,
      primaryTitle: t.primaryTitle,
      description: Object.fromEntries(Object.entries(t.description ?? {}).filter(([, v]) => v)),
      shown: shouldDisplayInModule(t),
      titlesEn: (t.titles ?? []).filter((x) => x.lang === "en").map((x) => x.text),
      titlesHe: (t.titles ?? []).filter((x) => x.lang === "he").map((x) => x.text),
    });
    expect(now.list.map(read)).toEqual(old.list.map(read));
    // the pools script fills the library, sheets and torah_tab pools only: the cloud's pool is empty on both paths
    expect(now.pool).toEqual(old.pool);
  });

  it("the spread has what is compared: groups of related topics, notable sources, texts in both lists, an author's works", async () => {
    const answers = await Promise.all(SLUGS.map((slug) => tmGet<TmTopicPage>(`topic/${encodeURIComponent(slug)}`)));
    expect(answers.filter((a) => a.linkGroups.length).length).toBeGreaterThan(5);
    expect(answers.filter((a) => a.sourceGroups.some((g) => g.linkType === "popular-writing-of")).length).toBeGreaterThan(1);
    expect(answers.filter((a) => a.sourceGroups.some((g) => g.sources.some((s) => s.descriptions?.en?.title))).length).toBeGreaterThan(1);
    expect(answers.filter((a) => a.works.length).length).toBeGreaterThan(0);
    expect(answers.filter((a) => a.timePeriod).length).toBeGreaterThan(2);
  });
});
