/**
 * Related resources read from the text model's APIs (`/api/tm/related/...`; docs/text-data-model/new-apis.md in the repository
 * root), used instead of `/api/related/<section>` and `/api/related/<segment>/websites` when {@link textModelApi} is on.
 *
 *  - `related/<ref>`: the topics, manuscript pages, audio clips and guides of a section. Each item comes once, with the indexes of
 *    the section's segments it is anchored to, and what many items share (a topic, who connected it, a manuscript, a recording)
 *    comes once in a table. {@link toSectionResources} files them under their segments as the old path's `groupByRef` does.
 *  - `related/<ref>/websites`: the web pages citing a segment, a page of them at a time ({@link fetchTmWebPages} reads them all).
 *
 * Both give the reader's own types (`SectionResources`, `WebPageItem[]`), built so that they equal what the old path gives
 * (`tm-related.tm-live.test.ts` compares the two against a server).
 *
 * Sheets are not part of these answers (they did not move to the text model): `SectionResources.sheets` is empty here, and the
 * sheets of a section are asked of the old endpoint on their own (`sectionSheetsQueryOptions` in related.ts).
 *
 * @feature CON-014 @feature CON-046 @feature CON-052 @feature CON-059 @feature CON-060 @feature CON-071
 */
import { tmGet, tmRef } from "~/lib/api/tm";
import type { ByRef, RelatedItem, RelatedTopic, SectionResources } from "./related";
import type { WebPageItem } from "./webpages";

interface Bilingual {
  en: string;
  he: string;
}

/** What every item of a `/api/tm/related` answer says of its place: the ref it is anchored to, and the segments of the ref asked that it covers. */
interface TmAnchored {
  anchorRef: string;
  /** Indexes into the answer's `segments`. */
  segments: number[];
}

interface TmTopicLink extends TmAnchored {
  /** Index into `topics`. */
  topic: number;
  /** Index into `dataSources`: who made the connection. */
  dataSource?: number;
  /** The link's rank: the most prominent topics first. */
  pr?: number;
}

interface TmManuscriptPage extends TmAnchored {
  /** Index into `manuscripts`. */
  manuscript: number;
  pageId: string;
  image: string;
  thumbnail: string;
}

interface TmMediaClip extends TmAnchored {
  /** Index into `media`. */
  media: number;
  /** Seconds, as strings. */
  start: string;
  end: string;
}

/** `GET /api/tm/related/<ref>`. */
export interface TmRelatedResponse {
  ref: string;
  heRef: string;
  book: string;
  /** The segment refs of the ref, in reading order. */
  segments: string[];
  topics: { slug: string; title: Bilingual; description?: { en?: string; he?: string } }[];
  dataSources: Bilingual[];
  topicLinks: TmTopicLink[];
  manuscripts: { slug: string; title?: string; heTitle?: string; description?: string; heDescription?: string; license?: string; source?: string }[];
  manuscriptPages: TmManuscriptPage[];
  media: { url: string; source?: string; sourceHe?: string; sourceSite?: string; license?: string; description?: string; descriptionHe?: string }[];
  mediaClips: TmMediaClip[];
  guides: TmAnchored[];
}

/** `GET /api/tm/related/<ref>/websites`. */
export interface TmWebPagesResponse {
  ref: string;
  heRef: string;
  book: string;
  /** The segment refs asked about. */
  segments: string[];
  /** Pages in all; `pages` holds those from `offset`, `limit` at most. */
  total: number;
  offset: number;
  limit: number;
  /** The sites of the pages listed. */
  sites: { name: string; domain: string; favicon: string | null }[];
  pages: (TmAnchored & {
    /** Index into `sites`. */
    site: number;
    url: string;
    title: string;
    description: string | null;
    linkerHits: number;
    authors?: string[];
    articleSource?: { title: string; related_parts?: string };
  })[];
}

/** Old `_saveItemsByRef` on the new answer: each item under every segment it covers, in the answer's order. */
function fileBySegment<T extends TmAnchored, R>(segments: readonly string[], items: readonly T[], build: (item: T, expanded: string[]) => R): ByRef<R> {
  const out: ByRef<R> = {};
  for (const item of items) {
    const expanded = item.segments.map((i) => segments[i]!);
    const built = build(item, expanded);
    for (const ref of expanded) (out[ref] ??= []).push(built);
  }
  return out;
}

/** Only the keys that have a value: the old answers leave out what a record does not have. */
const present = <T extends Record<string, unknown>>(o: T): T => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null)) as T;

/**
 * The reader's section resources from a `/api/tm/related` answer. The rows have the shape the old answer's have (the fields the
 * reader reads of them), so `topicsForRefs`, `manuscriptsForRefs`, `mediaForRefs`, `resourceCounts` and a topic link added by a
 * moderator (`addLinkToResources`) work on either. `sheets` is empty: see the file comment.
 */
export function toSectionResources(answer: TmRelatedResponse): SectionResources {
  const { segments } = answer;
  return {
    sheets: {},
    topics: fileBySegment<TmTopicLink, RelatedTopic>(segments, answer.topicLinks, (link, anchorRefExpanded) => {
      const topic = answer.topics[link.topic]!;
      const source = link.dataSource === undefined ? undefined : answer.dataSources[link.dataSource];
      return present({
        topic: topic.slug,
        title: topic.title,
        order: present({ pr: link.pr }),
        description: topic.description ?? {},
        dataSource: source,
        anchorRef: link.anchorRef,
        anchorRefExpanded,
      }) as RelatedTopic;
    }),
    manuscripts: fileBySegment<TmManuscriptPage, RelatedItem>(segments, answer.manuscriptPages, (page, anchorRefExpanded) => {
      const m = answer.manuscripts[page.manuscript]!;
      return {
        manuscript_slug: m.slug,
        page_id: page.pageId,
        image_url: page.image,
        thumbnail_url: page.thumbnail,
        manuscript: present({ title: m.title, he_title: m.heTitle, description: m.description, he_description: m.heDescription, license: m.license, source: m.source }),
        anchorRef: page.anchorRef,
        anchorRefExpanded,
      };
    }),
    media: fileBySegment<TmMediaClip, RelatedItem>(segments, answer.mediaClips, (clip, anchorRefExpanded) => {
      const m = answer.media[clip.media]!;
      return {
        media_url: m.url,
        start_time: clip.start,
        end_time: clip.end,
        ...present({ source: m.source, source_he: m.sourceHe, source_site: m.sourceSite, license: m.license, description: m.description, description_he: m.descriptionHe }),
        anchorRef: clip.anchorRef,
        anchorRefExpanded,
      };
    }),
    guides: fileBySegment<TmAnchored, RelatedItem>(segments, answer.guides, (guide, anchorRefExpanded) => ({ anchorRef: guide.anchorRef, anchorRefExpanded })),
  };
}

/** The topics, manuscripts, audio and guides of a section from the text model: one request. */
export async function fetchTmSectionResources(sectionRef: string, signal?: AbortSignal): Promise<SectionResources> {
  return toSectionResources(await tmGet<TmRelatedResponse>(`related/${tmRef(sectionRef)}`, {}, { signal }));
}

/** The reader's web pages from one `/api/tm/related/<ref>/websites` answer, in the answer's order. */
export function toWebPages(answer: TmWebPagesResponse): WebPageItem[] {
  return answer.pages.map((page) => {
    const site = answer.sites[page.site]!;
    return {
      url: page.url,
      title: page.title,
      description: page.description,
      linkerHits: page.linkerHits,
      domain: site.domain,
      siteName: site.name,
      // a page is only listed when its site is known, and a known site has an icon
      favicon: site.favicon ?? "",
      authors: page.authors ?? null,
      articleSource: page.articleSource ?? null,
      anchorRef: page.anchorRef,
      anchorRefExpanded: page.segments.map((i) => answer.segments[i]!),
    };
  });
}

/** How many web pages one request asks for: the most the endpoint gives. A verse with more (Genesis 1:1) takes a second request. */
export const WEB_PAGES_PER_REQUEST = 1000;

/** Every web page citing a segment (or a range of segments) from the text model: one request, more only past `perRequest` pages. */
export async function fetchTmWebPages(ref: string, signal?: AbortSignal, perRequest = WEB_PAGES_PER_REQUEST): Promise<WebPageItem[]> {
  const out: WebPageItem[] = [];
  for (let offset = 0; ; ) {
    const answer = await tmGet<TmWebPagesResponse>(`related/${tmRef(ref)}/websites`, { offset: offset || undefined, limit: perRequest }, { signal });
    out.push(...toWebPages(answer));
    offset = answer.offset + answer.pages.length;
    if (!answer.pages.length || offset >= answer.total) return out;
  }
}
