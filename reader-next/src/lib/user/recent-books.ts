/**
 * "Currently learning": the reader's most recently read books, each at its last place (the old static/js/currentlyLearning/books.js
 * and sefaria.js getRecentBooks; server reader/views.py recent_books_api, UserLastPlace.as_recent_book).
 *
 *  - Signed in: `GET /api/profile/recent_books?limit=<n>&skip=<n>` → `{items, total}`; `total` is counted only up to
 *    {@link RECENT_BOOKS_MAX} + 1. The first {@link RECENT_BOOKS_MAX} are read in one request and shared by the library home's
 *    section, the header's list and the history page's first rows; the history page's later pages are asked for one at a time.
 *  - Signed out: the `user_history` cookie's places (lib/user/history.ts), which carry no title or category: the library's table
 *    of contents names them. The old page could only show them after it loaded (its server never read the cookie); here the server
 *    reads the reader's own cookie, so the section is in the first paint.
 *
 * This file is what the lists are drawn from (it has no server code, so the UI library can use it); loading is in
 * recent-books-query.ts.
 *
 * @feature USL-014 Currently learning: recent books
 */
import { readAnonHistory, type HistoryItem } from "./history";
import { passageHref } from "./user-history-page";

/** A recent book as the server gives it; a signed-out reader's (from the cookie) has no title or category. */
export interface RecentBook {
  book: string;
  title?: { en: string; he: string };
  category?: string;
  ref: string;
  he_ref?: string;
  versions?: Partial<Record<"en" | "he", { versionTitle?: string; languageFamilyName?: string } | string | null>>;
  time_stamp: number;
}

export interface RecentBooks {
  items: RecentBook[];
  /** How many books the reader has a place in, counted up to {@link RECENT_BOOKS_MAX} + 1. */
  total: number;
}

/** How many books the shared list holds, and what the count goes up to (the server's MAX_RECENT_BOOKS). */
export const RECENT_BOOKS_MAX = 20;

export const recentBooksUrl = (limit: number, skip = 0) => `/api/profile/recent_books?${new URLSearchParams(skip ? { limit: String(limit), skip: String(skip) } : { limit: String(limit) })}`;

/** The cookie's places as recent books, sheets left out (the old _anonRecentBooks). */
export function anonRecentBooks(cookies?: string): RecentBooks {
  const items = readAnonHistory(cookies)
    .filter((x): x is HistoryItem & { book: string } => !!x.book && x.book !== "Sheet")
    .map((x) => ({ book: x.book, ref: x.ref, he_ref: x.he_ref, versions: x.versions, time_stamp: x.time_stamp ?? 0 }));
  return { items, total: items.length };
}

/** The first `limit` of the shared list, with the count. */
export const firstBooks = (books: RecentBooks, limit: number): RecentBooks => ({ items: books.items.slice(0, limit), total: books.total });

// ── how a book and its place are named, dated and linked ─────────────────────────────────────────────────

/** What the table of contents knows of a book (lib/catalog/toc.ts TocBook). */
export interface BookInfo {
  title?: string;
  heTitle?: string;
  categories?: string[];
  primary_category?: string;
}
export type BookLookup = (title: string) => BookInfo | undefined;

/** The book's title: the server's, else the table of contents', else the cookie's own name for it. */
export function bookTitle(item: RecentBook, lookup?: BookLookup): { en: string; he: string } {
  if (item.title) return item.title;
  const b = lookup?.(item.book);
  return { en: b?.title ?? item.book, he: b?.heTitle ?? b?.title ?? item.book };
}

/** The category whose colour the book's stripe takes. */
export const bookCategory = (item: RecentBook, lookup?: BookLookup): string => item.category || lookup?.(item.book)?.categories?.[0] || "";

const stripTitle = (ref: string | undefined, title: string): string | undefined =>
  title && ref?.startsWith(title) ? ref.slice(title.length).replace(/^[,\s]+/, "") : ref;

/** The place without the book's name: "6:3"; a complex text's "Zohar, Bereshit 102:448" is "Bereshit 102:448". */
export function placeInBook(item: RecentBook, lookup?: BookLookup): { en: string; he: string } {
  const title = bookTitle(item, lookup);
  const en = stripTitle(item.ref, title.en) ?? item.ref;
  return { en, he: stripTitle(item.he_ref, title.he) ?? en };
}

export const fullPlace = (item: RecentBook): { en: string; he: string } => ({ en: item.ref, he: item.he_ref || item.ref });

/** Where a row leads: the place, in the versions it was read in. */
export const placeHref = (item: RecentBook): string => passageHref(item);

/**
 * "Today", "Nov 29", or "Dec 30, 2025" once that month has come round again, so in January last month is "Dec 30" (the old
 * formatDay). `ts` in epoch seconds, read in the reader's own time zone.
 */
export function formatDay(ts: number, lang: "english" | "hebrew", now = new Date()): string {
  const date = new Date(ts * 1000);
  if (date.toDateString() === now.toDateString()) return lang === "hebrew" ? "היום" : "Today";
  const nextMonthLastYear = new Date(now.getFullYear() - 1, now.getMonth() + 1); // its 1st; month 12 rolls over
  return date.toLocaleDateString(lang === "hebrew" ? "he-IL" : "en-US", { month: "short", day: "numeric", ...(date < nextMonthLastYear ? { year: "numeric" } : {}) });
}

/** "12", or "20+" past what the count goes up to. */
export const formatCount = (total: number): string => (total > RECENT_BOOKS_MAX ? `${RECENT_BOOKS_MAX}+` : `${total}`);

/** What a list of books shows, for its analytics `attributes` tag. */
export const listAttributes = (shown: number, total: number): string =>
  JSON.stringify(total ? { state: "has_books", books_shown: shown, books_total: total } : { state: "empty" });
