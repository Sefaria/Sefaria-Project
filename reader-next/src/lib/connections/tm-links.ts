/**
 * Links read from the text model's APIs (`/api/tm/links/...`; docs/text-data-model/new-apis.md in the repository root), used instead
 * of `/api/links/<section>` when {@link textModelApi} is on.
 *
 * The old endpoint lists every link of a section (megabytes for a chapter of Genesis) and the reader counts and filters them. These
 * endpoints answer what the reader shows:
 *  - `links/<ref>/summary`: how many links each segment has into each book ({@link LinkCounts}). The dots beside the verses
 *    ({@link countsBySegment}) and the sidebar's categories and books ({@link summaryForSelection}) are sums of it;
 *  - `links/<ref>?name=…`: the links of the selection for one category, book or essay, sorted as the sidebar lists them, a page at a
 *    time, each with the text of the linked passage ({@link linkListQueryOptions}), so a list is one request instead of one per
 *    linked section.
 *
 * Everything here gives the reader's own types (`RelatedLink`, `CategorySummary`, counts by segment), built so that they equal
 * what the old path gives (`tm-links.tm-live.test.ts` compares the two against a server).
 *
 * Sheets are not part of these answers: the old endpoint's `with_sheet_links=1` mixes in sheets of collections listed in the
 * library, which is sheets data (MongoDB). With the text model on, connections are texts only.
 *
 * @feature CON-019 @feature CON-027 @feature CON-029 @feature CON-032 @feature CON-071
 */
import { queryOptions } from "@tanstack/react-query";
import { textModelApi, tmGet, tmRef } from "~/lib/api/tm";
import { withPolicy } from "~/lib/cache/query-options";
import { filterLinks, makeIndexLookup, type IndexLookup, type RelatedLink } from "./links";
import { summaryOfCounts, type CategorySummary, type SummaryContext } from "./summary";
import { selectionRange } from "~/lib/user/topic-links";

/** Whether connections are read from `/api/tm/links` (the text model flag); the features ask here, not the API layer. */
export const linksOnTextModel = (): boolean => textModelApi();

/** A book links lead to, as the API names it. */
interface TmBook {
  category: string;
  collectiveTitle: { en: string; he: string };
  indexTitle: string;
  /** Links of the whole ref into this book. */
  count: number;
  hasEn: boolean;
}

/** One side (primary or translation) of a linked passage: the version shown and the HTML of each of its segments that has text. */
export interface LinkedTextSide {
  versionTitle: string;
  lang: string;
  dir: "ltr" | "rtl";
  parts: string[];
}

/** A link as `/api/tm/links` lists it. */
interface TmLinkRow {
  id: string;
  type: string;
  category: string;
  collectiveTitle: { en: string; he: string };
  indexTitle: string;
  anchorRef: string;
  anchorRefExpanded?: string[];
  anchorVerse: number;
  sourceRef: string;
  sourceHeRef: string;
  /** The source's ref in parts: its book, its address (and the end of a range), the section it lies in. */
  source: { book: string; sections: number[]; toSections: number[]; sectionRef: string };
  commentaryNum: number;
  sourceHasEn: boolean;
  displayedText?: { en: string; he: string };
  anchorVersion?: { language: string; title: string };
  /** With `text=1`: the linked passage's text. Null: the server could not give it (a dictionary entry); ask the text API. */
  text?: { primary?: LinkedTextSide; translation?: LinkedTextSide } | null;
}

interface TmSummaryResponse {
  ref: string;
  heRef: string;
  book: string;
  segments: string[];
  books: TmBook[];
  /** [segment index, book index, links, has English (0/1), links counted for the dot when that differs]. */
  cells: number[][];
  essays: TmLinkRow[];
}

interface TmListResponse {
  ref: string;
  total: number;
  offset: number;
  limit: number;
  links: TmLinkRow[];
}

/** A link of a list, with the text of the passage it leads to when the answer carried it. */
export type LinkWithText = RelatedLink & {
  /** The section the source lies in, from the server (never parsed out of the ref). */
  sourceSectionRef: string;
  /** Undefined: not asked for. Null: the server has none to give (ask the text API for the source's section). */
  text?: { primary?: LinkedTextSide; translation?: LinkedTextSide } | null;
};

/** The link counts of a ref (a section, or a range of segments). */
export interface LinkCounts {
  ref: string;
  /** The title of the ref's book. */
  book: string;
  /** The ref's segment refs, in reading order. */
  segments: string[];
  /**
   * One link standing for each book links lead to, in the order their first links come: enough to name a book, find its category
   * and build a filter lookup ({@link makeIndexLookup}), which is all the sidebar reads of "the section's links" beyond counting.
   */
  books: RelatedLink[];
  /** Links of the whole ref per book (same order as `books`), and whether any leads to English text. */
  totals: { count: number; hasEn: boolean }[];
  /** Per segment ref: [book index, links, has English, links for the dot]. */
  bySegment: Map<string, [book: number, count: number, hasEn: boolean, dots: number][]>;
  /** The ref's essay links. */
  essays: RelatedLink[];
}

function toRelatedLink(row: TmLinkRow): LinkWithText {
  return {
    _id: row.id,
    index_title: row.indexTitle,
    category: row.category,
    type: row.type,
    ref: row.sourceRef,
    anchorRef: row.anchorRef,
    anchorRefExpanded: row.anchorRefExpanded ?? [],
    sourceRef: row.sourceRef,
    sourceHeRef: row.sourceHeRef,
    anchorVerse: row.anchorVerse,
    sourceHasEn: row.sourceHasEn,
    commentaryNum: row.commentaryNum,
    collectiveTitle: row.collectiveTitle,
    ...(row.displayedText ? { displayedText: row.displayedText } : {}),
    ...(row.anchorVersion ? { anchorVersion: row.anchorVersion } : {}),
    sourceSectionRef: row.source.sectionRef,
    ...(row.text !== undefined ? { text: row.text } : {}),
  };
}

/** The reader's model of a `links/<ref>/summary` answer. */
export function toLinkCounts(raw: TmSummaryResponse): LinkCounts {
  const books: RelatedLink[] = raw.books.map((b, i) => ({
    _id: `book-${i}`,
    index_title: b.indexTitle,
    category: b.category,
    type: b.category === "Commentary" ? "commentary" : "",
    ref: "",
    anchorRef: "",
    anchorRefExpanded: [],
    sourceRef: "",
    sourceHeRef: "",
    anchorVerse: 0,
    sourceHasEn: b.hasEn,
    commentaryNum: 0,
    collectiveTitle: b.collectiveTitle,
  }));
  const bySegment: LinkCounts["bySegment"] = new Map();
  for (const [seg, book, count, hasEn, dots] of raw.cells) {
    const ref = raw.segments[seg!]!;
    let cells = bySegment.get(ref);
    if (!cells) bySegment.set(ref, (cells = []));
    cells.push([book!, count!, Boolean(hasEn), dots ?? count!]);
  }
  return {
    ref: raw.ref,
    book: raw.book,
    segments: raw.segments,
    books,
    totals: raw.books.map((b) => ({ count: b.count, hasEn: b.hasEn })),
    bySegment,
    essays: raw.essays.map(toRelatedLink),
  };
}

export async function fetchLinkCounts(ref: string, signal?: AbortSignal): Promise<LinkCounts> {
  return toLinkCounts(await tmGet<TmSummaryResponse>(`links/${tmRef(ref)}/summary`, {}, { signal }));
}

/** Under `["links", …]`, so a write that changes links (cache/invalidate.ts) forgets these too. */
export const linkCountsQueryKey = (ref: string) => ["links", ref, "tm-counts"] as const;

export const linkCountsQueryOptions = (ref: string) =>
  queryOptions<LinkCounts, Error, LinkCounts, ReturnType<typeof linkCountsQueryKey>>({
    ...withPolicy("connections", {
      queryKey: linkCountsQueryKey(ref),
      queryFn: ({ signal }: { signal: AbortSignal }): Promise<LinkCounts> => fetchLinkCounts(ref, signal),
    }),
  });

/** What the sidebar treats as "the section's links" when it only names books and finds essays: one link per book, then the essays. */
export const representativeLinks = (counts: LinkCounts): RelatedLink[] => [...counts.books, ...counts.essays];

/**
 * Connection counts for every segment under the active filter: the dot beside each verse. The text model's twin of
 * `linkCountsBySegment` (queries.ts), with the same filter semantics (a commentator's name counts its commentary only).
 *
 * @feature CON-029 Sidebar filter mirrored to base text link dots
 */
export function countsBySegment(counts: LinkCounts, filter: readonly string[], lookup: IndexLookup = makeIndexLookup(undefined, counts.books)): Record<string, number> {
  const wanted = new Set(filterLinks(counts.books, filter, lookup));
  const out: Record<string, number> = {};
  for (const [ref, cells] of counts.bySegment) {
    let n = 0;
    for (const [book, , , dots] of cells) if (wanted.has(counts.books[book]!)) n += dots;
    if (n) out[ref] = n;
  }
  return out;
}

/**
 * Which counts answer a selection of segments of a section: the section's own for one segment or for all of them; for several, the
 * range from the first to the last has to be asked for (`rangeRef`), because a link attached to a range of verses is counted on each
 * of them and must be counted once.
 */
export function selectionScope(section: LinkCounts, selectedRefs: readonly string[]): { kind: "segment"; ref: string } | { kind: "whole" } | { kind: "range"; segments: string[] } {
  if (selectedRefs.length === 1) return { kind: "segment", ref: selectedRefs[0]! };
  const selected = new Set(selectedRefs);
  if (section.segments.every((r) => selected.has(r))) return { kind: "whole" };
  return { kind: "range", segments: [...selectedRefs] };
}

/**
 * The ref whose links are the selection's: the segment, the section, or the range from the first selected segment to the last
 * (the old normRef of a selection). The reader selects runs of verses; were the selection to skip some, the range would include them.
 */
export function refOfSelection(section: LinkCounts, selectedRefs: readonly string[], sectionRef: string): string {
  const scope = selectionScope(section, selectedRefs);
  if (scope.kind === "segment") return scope.ref;
  return scope.kind === "whole" ? sectionRef : selectionRange(selectedRefs, sectionRef);
}

/**
 * The sidebar's summary (categories and their books, counted and ordered) for the selected segments: `linkSummary` of the old path.
 * `range` is the counts of the selection's own ref, needed when {@link selectionScope} says "range"; until it arrives the selected
 * segments' counts are added up (a link on a range of verses is then counted once per verse).
 */
export function summaryForSelection(section: LinkCounts, selectedRefs: readonly string[], ctx: Omit<SummaryContext, "sectionLinks">, range?: LinkCounts): CategorySummary[] {
  const scope = selectionScope(section, selectedRefs);
  const entries: { link: RelatedLink; count: number; hasEn: boolean }[] = [];
  if (scope.kind === "whole" || (scope.kind === "range" && range)) {
    const from = scope.kind === "whole" ? section : range!;
    from.books.forEach((link, i) => entries.push({ link, count: from.totals[i]!.count, hasEn: from.totals[i]!.hasEn }));
  } else {
    for (const ref of scope.kind === "segment" ? [scope.ref] : scope.segments) {
      for (const [book, count, hasEn] of section.bySegment.get(ref) ?? []) entries.push({ link: section.books[book]!, count, hasEn });
    }
  }
  return summaryOfCounts(entries, { ...ctx, sectionLinks: section.books });
}

/** How a connections filter ("Rashi", "Rashi|Quoting", "The Title|Essay") is asked of the API: the same rules as `filterLinks`. */
export function filterParams(filter: string, lookup: IndexLookup): { name?: string; category?: string; essay?: string } {
  const [name = "", suffix] = filter.split("|");
  if (suffix === "Essay") return { essay: name };
  if (suffix === "Quoting") return { name, category: "Quoting Commentary" };
  const info = lookup(name);
  const isCommentary = Boolean(info) && (info!.categories[0] === "Commentary" || info!.primary_category === "Commentary");
  return isCommentary ? { name, category: "Commentary" } : { name };
}

export interface LinkListRequest {
  /** A segment, a range of segments or a section. */
  ref: string;
  /** As {@link filterParams} gives them; `index` lists the links into one book by its title. */
  name?: string;
  category?: string;
  essay?: string;
  index?: string;
  /** Sources in Hebrew ref order. */
  hebrew?: boolean;
  offset?: number;
  limit?: number;
  /** With the text of each linked passage. */
  text?: boolean;
}

export interface LinkList {
  total: number;
  links: LinkWithText[];
}

export async function fetchLinkList(req: LinkListRequest, signal?: AbortSignal): Promise<LinkList> {
  const raw = await tmGet<TmListResponse>(
    `links/${tmRef(req.ref)}`,
    { name: req.name, category: req.category, essay: req.essay, index: req.index, sort: req.hebrew ? "he" : undefined, offset: req.offset || undefined, limit: req.limit, text: req.text },
    { signal },
  );
  return { total: raw.total, links: raw.links.map(toRelatedLink) };
}

export const linkListQueryKey = (req: LinkListRequest) =>
  ["links", req.ref, "tm-list", req.name ?? "", req.category ?? "", req.essay ?? "", req.index ?? "", req.hebrew ? "he" : "en", req.offset ?? 0, req.limit ?? 0, Boolean(req.text)] as const;

export const linkListQueryOptions = (req: LinkListRequest) =>
  queryOptions<LinkList, Error, LinkList, ReturnType<typeof linkListQueryKey>>({
    ...withPolicy("connections", {
      queryKey: linkListQueryKey(req),
      queryFn: ({ signal }: { signal: AbortSignal }): Promise<LinkList> => fetchLinkList(req, signal),
    }),
  });

/** The most links one list request returns (the server's limit). */
export const LINK_LIST_MAX = 1000;

/**
 * Every link of a section into one book ("Rashi on Genesis"), with the segments each attaches to: what linked panels need to follow a
 * base text into its commentary (`baseToDependent`, text/link-map.ts), in place of the whole section's links.
 */
export async function fetchLinksIntoBook(sectionRef: string, indexTitle: string, signal?: AbortSignal): Promise<RelatedLink[]> {
  return (await fetchLinkList({ ref: sectionRef, index: indexTitle, limit: LINK_LIST_MAX }, signal)).links;
}

export const linksIntoBookQueryOptions = (sectionRef: string, indexTitle: string) =>
  queryOptions<RelatedLink[], Error, RelatedLink[], readonly ["links", string, "tm-book", string]>({
    ...withPolicy("connections", {
      queryKey: ["links", sectionRef, "tm-book", indexTitle] as const,
      queryFn: ({ signal }: { signal: AbortSignal }): Promise<RelatedLink[]> => fetchLinksIntoBook(sectionRef, indexTitle, signal),
    }),
  });
