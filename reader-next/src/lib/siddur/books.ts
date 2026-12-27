/**
 * My Siddur's siddurim: the list Django offers (sefaria/helper/siddur.py `siddur_books_prop`, served with the reader's choice at
 * /api/siddur/choice) and what the interface reads from it. Pure: every function takes the list, nothing here reads the page.
 *
 * A siddur has a permanent id (what a profile and the `siddur_choice` cookie store), its index title, and a nickname shown where its
 * nusach offers more than one.
 *
 * @feature SHL-097 My Siddur sheet
 */
import { encodeVtitle } from "~/lib/reader/url-state";
import { refToUrl } from "~/lib/ref/url";
import type { VersionSelection } from "~/lib/text/queries";

export type SiddurLang = "en" | "he";
export interface SiddurBook {
  id: string;
  title: string;
  nickname: Record<SiddurLang, string>;
  /** A version pinned whenever a link to the book is built (Edot HaMizrach's English: its merged text mixes in another language). */
  versions?: Partial<Record<SiddurLang, string>>;
}
export interface Nusach {
  key: string;
  names: Record<SiddurLang, string>;
  books: SiddurBook[];
}
export interface SiddurBooks {
  nusachim: Nusach[];
}
/** What /api/siddur/choice answers: the reader's choice (a siddur's id, from the profile or the visit's cookie) and the siddurim. */
export interface SiddurData {
  siddurId: string | null;
  siddurBooks: SiddurBooks;
}

export const nusachim = (books: SiddurBooks | null | undefined): Nusach[] => books?.nusachim ?? [];

export const bookEntry = (books: SiddurBooks | null | undefined, title: string | null | undefined): SiddurBook | undefined =>
  title ? nusachim(books).flatMap((n) => n.books).find((b) => b.title === title) : undefined;

/** The siddur a stored choice names; nothing for an id that is not offered (any more). */
export const bookById = (books: SiddurBooks | null | undefined, id: string | null | undefined): SiddurBook | undefined =>
  id ? nusachim(books).flatMap((n) => n.books).find((b) => b.id === id) : undefined;

/** The nusach a siddur is offered under; nothing for any other book. */
export const nusachOfBook = (books: SiddurBooks | null | undefined, title: string | null | undefined): Nusach | undefined =>
  title ? nusachim(books).find((n) => n.books.some((b) => b.title === title)) : undefined;

export const nusachName = (books: SiddurBooks | null | undefined, key: string, lang: SiddurLang): string =>
  nusachim(books).find((n) => n.key === key)?.names[lang] ?? "";

/** The book's nickname in `lang`; an empty or missing one shows the book's own title. */
export const nickname = (books: SiddurBooks | null | undefined, title: string, lang: SiddurLang): string =>
  bookEntry(books, title)?.nickname?.[lang] || title;

export interface SiddurSelection {
  nusach: string;
  book: string;
}
/** What the sheet has selected when it opens: the page's nusach and siddur; a book that is not offered, the first of the first. */
export function initialSelection(books: SiddurBooks | null | undefined, currentBook: string | null | undefined): SiddurSelection | null {
  const own = nusachOfBook(books, currentBook);
  if (own && currentBook) return { nusach: own.key, book: currentBook };
  const first = nusachim(books)[0];
  return first?.books[0] ? { nusach: first.key, book: first.books[0].title } : null;
}

/** How the display menu names the open siddur: its nusach, and its nickname too where the nusach has more than one siddur. */
export function siddurLabel(books: SiddurBooks | null | undefined, title: string, lang: SiddurLang): string {
  const nusach = nusachOfBook(books, title);
  if (!nusach) return "";
  return nusach.books.length > 1 ? `${nusach.names[lang]} · ${nickname(books, title, lang)}` : nusach.names[lang];
}

/** The versions a panel opens the siddur with: its pinned ones, in the workspace's form ("english|Title"). */
export function pinnedVersions(books: SiddurBooks | null | undefined, title: string): VersionSelection {
  const pinned = bookEntry(books, title)?.versions;
  return {
    ...(pinned?.he ? { primary: `hebrew|${pinned.he}` } : {}),
    ...(pinned?.en ? { translation: `english|${pinned.en}` } : {}),
  };
}

/** The address of `ref` in the siddur `title`, its pinned versions in the query (`ven=english|Sefaria_Community_Translation`). */
export function siddurUrl(books: SiddurBooks | null | undefined, ref: string, title: string): string {
  const pinned = bookEntry(books, title)?.versions;
  const query = [pinned?.en ? `ven=english|${encodeVtitle(pinned.en)}` : "", pinned?.he ? `vhe=hebrew|${encodeVtitle(pinned.he)}` : ""].filter(Boolean).join("&");
  return `/${refToUrl(ref)}${query ? `?${query}` : ""}`;
}

/**
 * Where login and registration send a reader who chose "Save to my account" while logged out: Django saves the siddur (only one
 * that matches the reader's own `siddur_choice` cookie) and redirects to `next`.
 */
export const saveChoicePath = (siddurId: string, next: string): string =>
  `/api/siddur/save-choice?${new URLSearchParams({ siddur: siddurId, next }).toString()}`;

const snakeCase = (label: string): string => label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
/** An option's analytics value: its English label in either interface ("edot_hamizrach"). */
export const nusachValue = (books: SiddurBooks | null | undefined, nusach: string): string => snakeCase(nusachName(books, nusach, "en"));
/** A siddur's label means little alone ("Standard"), so its nusach comes first: "sefard_standard". */
export const siddurValue = (books: SiddurBooks | null | undefined, nusach: string, title: string): string =>
  snakeCase(`${nusachName(books, nusach, "en")} ${nickname(books, title, "en")}`);

export const versionTestId = (title: string): string => `version-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
