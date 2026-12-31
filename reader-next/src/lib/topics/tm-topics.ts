/**
 * Topics read from the text model's APIs (`/api/tm/topic/<slug>`, `/api/tm/topics`, `/api/tm/topics/toc`, `/api/tm/topics/pool/<pool>`, `/api/tm/texts`;
 * contract: docs/text-data-model/new-apis.md): the answers' shapes (here only) and the reader-owned types built from them, the same
 * types the old endpoints' adapters build (topic-page-source.ts, toc-source.ts, topics-api.ts). The named-entity popup's read
 * (`/api/tm/topic/<slug>/brief`) is in connections/entity.ts.
 *
 * One topic answer carries what the old page gathered from five places: the topic (`/api/v2/topics/<slug>`), its category and the
 * category's subtopics (the topics TOC), whether it is listed (the A–Z list), each source's book (the catalogue) and the text of the
 * first sources (`/api/bulktext`).
 *
 * @feature TOP-015 Topic page data loading
 * @feature TOP-021 Topic source incremental loading
 * @feature TOP-014 All Topics A-Z index
 */
import type { QueryClient } from "@tanstack/react-query";
import { tmGet } from "~/lib/api/tm";
import { sanitizeHtml } from "~/lib/html/sanitize";
import type { Bilingual, TopicListItem, TopicSummary } from "./topic-model";
import type { TopicTocNode } from "./topic-toc";
import { LEARN_MORE_KEYS, type IndexMeta, type LinkDescription, type RefOrder, type SourceText, type TopicPageModel, type TopicSource } from "./topic-page";

type Partly = { en?: string; he?: string };

// ----------------------------------------------------------------------------------------------------------------- answer shapes

interface TmDescription {
  title?: string;
  prompt?: string;
  aiTitle?: string;
  published?: boolean;
  reviewState?: string;
  hasAiContext?: boolean;
}
interface TmOrder {
  availableLangs: string[];
  numDatasource: number;
  tfidf: number;
  pr: number;
  curatedPrimacy: { en: number; he: number };
  compDate?: number;
  orderId?: string;
}
interface TmText {
  heRef?: string;
  he?: string;
  en?: string;
}
interface TmSource {
  ref: string;
  /** Index into `books`. */
  book?: number;
  order?: TmOrder;
  descriptions?: { en?: TmDescription; he?: TmDescription };
  text?: TmText;
}
/** `GET /api/tm/topic/<slug>`. */
export interface TmTopicPage {
  slug: string;
  primaryTitle: Bilingual;
  description?: Partly;
  timePeriod?: { name: Partly; yearRange: Partly };
  image?: { uri: string; caption: Partly };
  ref?: { en: string; he: string; url: string };
  parasha?: string;
  portalSlug?: string;
  learnMore: Record<string, string>;
  pools: string[];
  noindex: boolean;
  /** The categories above the topic in the topics TOC, outermost first. */
  categories: { slug: string; en: string; he: string }[];
  siblings: { slug: string; en: string; he: string }[];
  linkGroups: { slug: string; title: Bilingual; pluralTitle?: Bilingual; links: { topic: string; title: Bilingual; tfidf?: number; shouldDisplay: boolean; pools: string[] }[] }[];
  sourceGroups: { linkType: string; sources: TmSource[] }[];
  books: { title: string; categories: string[]; primaryCategory?: string; heCategory?: string }[];
  works: { url: string; title: Bilingual; description: Partly }[];
}

/** `GET /api/tm/topics`: rows `[slug, en, he, titlesEn, titlesHe, description]`. */
export interface TmTopicList {
  columns: string[];
  topics: [string, string, string, string[], string[], Partly | null][];
}

/** `GET /api/tm/texts?ref=…`. */
export interface TmTexts {
  texts: ({ asked: string; error?: boolean; ref?: string } & TmText)[];
}

// --------------------------------------------------------------------------------------------------------------- the topic page

/** The texts' HTML through the allowlist sanitizer; a span keeps its class (poetry lines: `poetry indentAll`). */
const TEXT_HTML = { keepAttributes: { span: ["class"] } } as const;

/** A source's text as the reader holds it (the old `/api/bulktext` row, sanitized). */
export function sourceTextFromTm(ref: string, t: TmText): SourceText {
  const en = t.en ? sanitizeHtml(t.en, TEXT_HTML) : "", he = t.he ? sanitizeHtml(t.he, TEXT_HTML) : "";
  return { ref, ...(t.heRef ? { heRef: t.heRef } : {}), ...(en ? { en } : {}), ...(he ? { he } : {}) };
}

const orderFromTm = (o: TmOrder): RefOrder => ({
  ...(o.compDate !== undefined ? { comp_date: o.compDate } : {}),
  ...(o.orderId !== undefined ? { order_id: o.orderId } : {}),
  availableLangs: o.availableLangs,
  numDatasource: o.numDatasource,
  tfidf: o.tfidf,
  pr: o.pr,
  curatedPrimacy: { he: o.curatedPrimacy.he, en: o.curatedPrimacy.en },
});

const descriptionFromTm = (d: TmDescription | undefined): LinkDescription | undefined =>
  d
    ? {
        ...(d.title ? { title: d.title } : {}),
        ...(d.prompt ? { prompt: d.prompt } : {}),
        ...(d.aiTitle ? { ai_title: d.aiTitle } : {}),
        ...(d.published !== undefined ? { published: d.published } : {}),
        ...(d.reviewState ? { review_state: d.reviewState } : {}),
        ...(d.hasAiContext ? { hasAiContext: true } : {}),
      }
    : undefined;

/** The page model and the texts that came with it (by ref), from one `/api/tm/topic/<slug>` answer. */
export function topicPageFromTm(t: TmTopicPage): { page: TopicPageModel; texts: Record<string, SourceText> } {
  const texts: Record<string, SourceText> = {};
  const indexes: Record<string, IndexMeta> = {};
  const refs = t.sourceGroups.map((g) => ({
    linkType: g.linkType,
    refs: g.sources.map((s): TopicSource => {
      const book = s.book === undefined ? undefined : t.books[s.book];
      if (book && !indexes[book.title]) {
        indexes[book.title] = { categories: book.categories, ...(book.primaryCategory ? { primaryCategory: book.primaryCategory } : {}), ...(book.heCategory ? { heCategory: book.heCategory } : {}) };
      }
      if (s.text) texts[s.ref] = sourceTextFromTm(s.ref, s.text);
      const en = descriptionFromTm(s.descriptions?.en), he = descriptionFromTm(s.descriptions?.he);
      return {
        ref: s.ref,
        ...(s.order ? { order: orderFromTm(s.order) } : {}),
        ...(en || he ? { descriptions: { ...(en ? { en } : {}), ...(he ? { he } : {}) } } : {}),
        ...(book ? { index: book.title } : {}),
      };
    }),
  }));
  const category = t.categories.at(-1);
  const page: TopicPageModel = {
    slug: t.slug,
    primaryTitle: t.primaryTitle,
    ...(t.description ? { description: t.description } : {}),
    ...(t.image ? { image: t.image } : {}),
    ...(t.ref ? { ref: t.ref } : {}),
    ...(t.parasha ? { parasha: t.parasha } : {}),
    ...(t.portalSlug ? { portalSlug: t.portalSlug } : {}),
    learnMore: LEARN_MORE_KEYS.map((k) => ({ title: k.title, titleHe: k.titleHe, ...(t.learnMore[k.en] ? { en: t.learnMore[k.en] } : {}), ...(t.learnMore[k.he] ? { he: t.learnMore[k.he] } : {}) })),
    ...(t.timePeriod ? { timePeriod: t.timePeriod } : {}),
    // only the link types the side column shows are served
    links: t.linkGroups.map((g) => ({
      title: g.title,
      ...(g.pluralTitle ? { pluralTitle: g.pluralTitle } : {}),
      shouldDisplay: true,
      links: g.links.map((l) => ({ topic: l.topic, title: l.title, hasOrder: true, ...(l.tfidf !== undefined ? { tfidf: l.tfidf } : {}), shouldDisplay: l.shouldDisplay, pools: l.pools })),
    })),
    refs,
    works: t.works,
    ...(category ? { category } : {}),
    siblings: t.siblings,
    panelCategory: t.categories.map((c) => c.slug).join("|"),
    indexes,
    noindex: t.noindex,
  };
  return { page, texts };
}

/** The topic page's request: the sources ordered for the interface language, the first 70 of each list with their text. */
export const fetchTmTopicPage = (slug: string, lang: "en" | "he", translation: string | undefined, texts: number, init?: RequestInit): Promise<TmTopicPage> =>
  tmGet<TmTopicPage>(`topic/${encodeURIComponent(slug)}`, { lang, text: texts || undefined, translation }, init);

// ------------------------------------------------------------------------------------------------------- texts that came with a page

/**
 * The texts a topic answer carried, kept beside the query client that asked (one per request on the server, one in the browser)
 * until the page's lists ask for their texts: a list's first request is then answered without the network. Keyed by translation
 * language and ref (a ref's text does not depend on the topic).
 */
const delivered = new WeakMap<QueryClient, Map<string, SourceText>>();
const MAX_KEPT = 2000;
const keptKey = (translation: string | undefined, ref: string) => `${translation ?? ""}|${ref}`;

export function keepDeliveredTexts(client: QueryClient, translation: string | undefined, texts: Record<string, SourceText>): void {
  let kept = delivered.get(client);
  if (!kept || kept.size > MAX_KEPT) delivered.set(client, (kept = new Map()));
  for (const [ref, text] of Object.entries(texts)) kept.set(keptKey(translation, ref), text);
}

export const deliveredText = (client: QueryClient | undefined, translation: string | undefined, ref: string): SourceText | undefined =>
  client ? delivered.get(client)?.get(keptKey(translation, ref)) : undefined;

// ---------------------------------------------------------------------------------------------------------------- texts of refs

const MAX_QUERY_LENGTH = 3500;

/** The refs split so that each request's query string stays short (long book names: seventy refs can pass a server's line limit). */
export function partitionRefs(refs: readonly string[], limit = MAX_QUERY_LENGTH): string[][] {
  const out: string[][] = [];
  let current: string[] = [];
  let length = 0;
  for (const ref of refs) {
    const cost = encodeURIComponent(ref).length + 5; // "&ref="
    if (current.length && length + cost > limit) {
      out.push(current);
      current = [];
      length = 0;
    }
    current.push(ref);
    length += cost;
  }
  if (current.length) out.push(current);
  return out;
}

/** `/api/tm/texts` rows → the reader's texts by the ref asked (a ref the library does not know: `error`). */
export function sourceTextsFromTm(a: TmTexts): Record<string, SourceText> {
  const out: Record<string, SourceText> = {};
  for (const t of a.texts) out[t.asked] = t.error ? { ref: t.asked, error: true } : sourceTextFromTm(t.ref ?? t.asked, t);
  return out;
}

/** The sized texts of refs (`GET /api/tm/texts?ref=…&ref=…[&translation=…]`), in as few requests as their length allows. */
export async function fetchTmSourceTexts(refs: readonly string[], translation: string | undefined, init?: RequestInit): Promise<Record<string, SourceText>> {
  const answers = await Promise.all(partitionRefs(refs).map((part) => tmGet<TmTexts>("texts", { ref: part, translation }, init)));
  return Object.assign({}, ...answers.map(sourceTextsFromTm)) as Record<string, SourceText>;
}

// ------------------------------------------------------------------------------------------------------------------------ lists

/** `/api/tm/topics` → the A–Z list's items. Every listed topic is displayable and in the Library's pool (that is what lists it). */
export function topicListFromTm(a: TmTopicList): TopicListItem[] {
  return a.topics.map(([slug, en, he, titlesEn, titlesHe, description]) => ({
    slug,
    primaryTitle: { en, he },
    ...(description ? { description } : {}),
    shouldDisplay: true,
    pools: ["library"],
    titles: [...titlesEn.map((text) => ({ text, lang: "en" })), ...titlesHe.map((text) => ({ text, lang: "he" }))],
  }));
}

export const fetchTmTopicList = async (init?: RequestInit): Promise<TopicListItem[]> => topicListFromTm(await tmGet<TmTopicList>("topics", {}, init));

export const fetchTmTopicToc = async (init?: RequestInit): Promise<TopicTocNode[]> => (await tmGet<{ toc: TopicTocNode[] }>("topics/toc", {}, init)).toc;

/** `/api/tm/topics/pool/<pool>?n=`: a random sample of a pool's topics, with their titles (all the landing page's cloud reads). */
export const fetchTmTopicPool = async (pool: string, n: number, init?: RequestInit): Promise<TopicSummary[]> =>
  (await tmGet<{ topics: { slug: string; primaryTitle: Bilingual }[] }>(`topics/pool/${encodeURIComponent(pool)}`, { n }, init)).topics;
