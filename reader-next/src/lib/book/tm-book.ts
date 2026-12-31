/**
 * A book from the relational text model: `GET /api/tm/book/<title>` and `GET /api/tm/book-meta/<title>` (Django
 * `text_model/api/book.py`; contract in docs/text-data-model/new-apis.md, "Book, catalog, names").
 *
 * One answer holds what the book page, the About box and the navigation pane read: the book's metadata, its related topics, its
 * first section with text and its table of contents already resolved (src/lib/toc/tm-toc.ts). {@link detailsFromTm} turns it into
 * the {@link IndexDetails} the old index record was read as, so nothing above `src/lib` knows which API answered.
 * {@link metaFromTm} does the same for the few fields read wherever a ref is opened ({@link CommentaryMeta}).
 */
import { tmGet, tmRef } from "~/lib/api/tm";
import type { IndexAuthor, IndexDetails, RelatedTopic } from "~/lib/catalog/index-details";
import type { CommentaryMeta } from "~/lib/text/commentary";
import type { TmToc } from "~/lib/toc/tm-toc";

interface Bi {
  en?: string;
  he?: string;
}

/** `GET /api/tm/book-meta/<title>`: the book's corpus and how a commentary maps to its base text. */
export interface TmBookMeta {
  title: string;
  corpus: string | null;
  dependence: string | null;
  baseTextTitles: string[];
  baseTextMapping: string | null;
  collectiveTitle: string | null;
}

/** `GET /api/tm/book/<title>`. Optional fields are absent when the book has none. */
export interface TmBook extends TmBookMeta {
  heTitle: string;
  categories: string[];
  heCategories?: string[];
  heCollectiveTitle?: string;
  heBaseTextTitles?: string[];
  authors?: IndexAuthor[];
  enDesc?: string;
  heDesc?: string;
  enShortDesc?: string;
  heShortDesc?: string;
  compPlace?: string;
  pubPlace?: string;
  compDate?: number[];
  pubDate?: number[];
  compDateString?: Bi;
  pubDateString?: Bi;
  compPlaceString?: Bi;
  pubPlaceString?: Bi;
  dedication?: Bi;
  lexiconName?: string;
  /** The section names of a book that is one jagged array (the index editor shows them). */
  sectionNames?: string[];
  titleVariants: string[];
  heTitleVariants: string[];
  relatedTopics?: RelatedTopic[];
  /** The first section with text; null for a book with none. */
  firstSectionRef?: string | null;
  toc?: TmToc;
}

/**
 * A book's details as the reader's features read them: {@link IndexDetails}, the fields the book page and the index editor read
 * beside it (in the old record's spelling), and the resolved table of contents for `tocStructures`.
 */
export interface TmIndexDetails extends IndexDetails {
  heCategories?: string[];
  dependence?: string;
  firstSectionRef?: string;
  dedication?: Bi;
  titleVariants: string[];
  heTitleVariants: string[];
  compDate?: number[];
  pubDate?: number[];
  sectionNames?: string[];
  corpora?: string[];
  collective_title?: Bi;
  base_text_titles?: Bi[];
  base_text_mapping?: string;
  tmToc?: TmToc;
}

/** GET a book (a 404 is a title the library does not know). A title variant or a node's title answers with its book. */
export const fetchTmBook = (title: string, signal?: AbortSignal): Promise<TmBook> => tmGet<TmBook>(`book/${tmRef(title)}`, {}, { signal });

/** GET the few fields of a book read wherever one of its refs is opened. Answered from memory: no database statement. */
export const fetchTmBookMeta = (title: string, signal?: AbortSignal): Promise<TmBookMeta> => tmGet<TmBookMeta>(`book-meta/${tmRef(title)}`, {}, { signal });

/** Copies the fields of `from` that are set (an absent field stays absent, as in the old record). */
function pick<T extends object, K extends keyof T>(from: T, keys: readonly K[]): Pick<T, K> {
  const out = {} as Pick<T, K>;
  for (const k of keys) if (from[k] !== undefined && from[k] !== null) out[k] = from[k];
  return out;
}

const SAME = [
  "title", "heTitle", "categories", "heCategories", "authors", "enDesc", "heDesc", "enShortDesc", "heShortDesc", "compPlace", "pubPlace", "compDate", "pubDate",
  "compDateString", "pubDateString", "compPlaceString", "pubPlaceString", "dedication", "lexiconName", "sectionNames", "titleVariants", "heTitleVariants", "relatedTopics",
] as const;

/** The reader's details of a book answer. */
export function detailsFromTm(book: TmBook): TmIndexDetails {
  const out: TmIndexDetails = { ...pick(book, SAME), title: book.title, heTitle: book.heTitle, categories: book.categories, titleVariants: book.titleVariants, heTitleVariants: book.heTitleVariants };
  if (book.dependence) out.dependence = book.dependence;
  if (book.firstSectionRef) out.firstSectionRef = book.firstSectionRef;
  if (book.corpus) out.corpora = [book.corpus];
  if (book.collectiveTitle) out.collective_title = { en: book.collectiveTitle, he: book.heCollectiveTitle };
  if (book.baseTextTitles.length) out.base_text_titles = book.baseTextTitles.map((en, i) => ({ en, he: book.heBaseTextTitles?.[i] }));
  if (book.baseTextMapping) out.base_text_mapping = book.baseTextMapping;
  if (book.toc) {
    out.tmToc = book.toc;
    // the features take a record with a schema as one that has a table of contents; a dictionary's lexicon is also looked up there
    out.schema = book.lexiconName ? { lexiconName: book.lexiconName } : {};
  }
  return out;
}

/** The commentary fields of a book-meta answer, in the raw index record's spelling. */
export function metaFromTm(meta: TmBookMeta): CommentaryMeta {
  const out: CommentaryMeta = { title: meta.title };
  if (meta.corpus) out.corpora = [meta.corpus];
  if (meta.dependence) out.dependence = meta.dependence;
  if (meta.baseTextTitles.length) out.base_text_titles = meta.baseTextTitles;
  if (meta.baseTextMapping) out.base_text_mapping = meta.baseTextMapping;
  if (meta.collectiveTitle) out.collective_title = meta.collectiveTitle;
  return out;
}
