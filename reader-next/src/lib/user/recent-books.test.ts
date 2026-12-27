// @feature USL-014
import { describe, expect, it } from "vitest";
import { RECENT_BOOKS_MAX, anonRecentBooks, bookCategory, bookTitle, firstBooks, formatCount, formatDay, listAttributes, placeHref, placeInBook, recentBooksUrl, type RecentBook } from "./recent-books";

const cookie = (items: unknown[]) => `csrftoken=x; user_history=${encodeURIComponent(JSON.stringify(items))}`;
const now = Math.floor(Date.now() / 1000);
const book = (over: Partial<RecentBook> = {}): RecentBook => ({ book: "Genesis", title: { en: "Genesis", he: "בראשית" }, category: "Tanakh", ref: "Genesis 6:3", he_ref: "בראשית ו׳:ג׳", time_stamp: now, ...over });

describe("recent books", () => {
  it("asks for a page: limit, and skip past the first", () => {
    expect(recentBooksUrl(20)).toBe("/api/profile/recent_books?limit=20");
    expect(recentBooksUrl(10, 20)).toBe("/api/profile/recent_books?limit=10&skip=20");
  });

  it("signed out: the cookie's places, one a book, sheets left out", () => {
    const books = anonRecentBooks(cookie([
      { ref: "Genesis 6:3", he_ref: "בראשית ו׳:ג׳", book: "Genesis", versions: {}, time_stamp: now },
      { ref: "Sheet 12", book: "Sheet", versions: {}, time_stamp: now },
      { ref: "Genesis 2:1", book: "Genesis", versions: {}, time_stamp: now - 60 },
      { ref: "Berakhot 2a:1", book: "Berakhot", versions: {}, time_stamp: now - 120 },
    ]));
    expect(books.items.map((x) => x.ref)).toEqual(["Genesis 6:3", "Berakhot 2a:1"]);
    expect(books.total).toBe(2);
    expect(anonRecentBooks("csrftoken=x")).toEqual({ items: [], total: 0 });
  });

  it("names a book from the server, else from the lookup, else as the cookie does", () => {
    expect(bookTitle(book())).toEqual({ en: "Genesis", he: "בראשית" });
    const anon = book({ title: undefined, category: undefined });
    expect(bookTitle(anon)).toEqual({ en: "Genesis", he: "Genesis" });
    const lookup = () => ({ title: "Genesis", heTitle: "בראשית", categories: ["Tanakh", "Torah"] });
    expect(bookTitle(anon, lookup)).toEqual({ en: "Genesis", he: "בראשית" });
    expect(bookCategory(anon, lookup)).toBe("Tanakh");
  });

  it("shows the place without the book's name", () => {
    expect(placeInBook(book())).toEqual({ en: "6:3", he: "ו׳:ג׳" });
    expect(placeInBook(book({ book: "Zohar", title: { en: "Zohar", he: "זוהר" }, ref: "Zohar, Bereshit 102:448", he_ref: "זוהר, בראשית ק״ב:תמ״ח" }))).toEqual({ en: "Bereshit 102:448", he: "בראשית ק״ב:תמ״ח" });
  });

  it("links a row to the place", () => {
    expect(placeHref(book())).toBe("/Genesis.6.3");
  });

  it("dates a place: Today, then the day, with the year once that month has come round again", () => {
    const at = (iso: string) => new Date(iso).getTime() / 1000;
    const today = new Date("2026-01-15T12:00:00");
    expect(formatDay(at("2026-01-15T08:00:00"), "english", today)).toBe("Today");
    expect(formatDay(at("2026-01-15T08:00:00"), "hebrew", today)).toBe("היום");
    expect(formatDay(at("2025-12-30T08:00:00"), "english", today)).toBe("Dec 30");
    expect(formatDay(at("2025-01-10T08:00:00"), "english", today)).toBe("Jan 10, 2025");
  });

  it("counts up to 20, then 20+", () => {
    expect(formatCount(12)).toBe("12");
    expect(formatCount(RECENT_BOOKS_MAX + 1)).toBe("20+");
  });

  it("tags a list for analytics", () => {
    expect(listAttributes(3, 12)).toBe('{"state":"has_books","books_shown":3,"books_total":12}');
    expect(listAttributes(0, 0)).toBe('{"state":"empty"}');
  });

  it("takes the first of the shared list, keeping the count", () => {
    const all = { items: [book(), book({ book: "Exodus" }), book({ book: "Berakhot" })], total: 7 };
    expect(firstBooks(all, 2)).toEqual({ items: all.items.slice(0, 2), total: 7 });
  });
});
