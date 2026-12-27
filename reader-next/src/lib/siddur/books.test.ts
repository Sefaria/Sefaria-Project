import { describe, expect, it } from "vitest";
import { bookById, bookEntry, initialSelection, nickname, nusachName, nusachOfBook, nusachValue, pinnedVersions, saveChoicePath, siddurLabel, siddurUrl, siddurValue, versionTestId } from "./books";
import { SIDDUR_BOOKS as B } from "./fixture";

// @feature SHL-097
describe("the siddurim from the server", () => {
  it("nusachName in each language", () => {
    expect(nusachName(B, "edot", "en")).toBe("Edot HaMizrach");
    expect(nusachName(B, "edot", "he")).toBe("עדות המזרח");
    expect(nusachName(B, "nope", "en")).toBe("");
  });
  it("nickname: the book's own, and its title when the nickname is empty or the book is not offered", () => {
    expect(nickname(B, "Siddur Sefard", "en")).toBe("Standard");
    expect(nickname(B, "Siddur Sefard", "he")).toBe("רגיל");
    expect(nickname(B, "Weekday Siddur Chabad", "en")).toBe("Weekday Siddur Chabad");
    expect(nickname(B, "Genesis", "en")).toBe("Genesis");
  });
  it("nusachOfBook: the nusach a siddur is offered under, nothing for any other book", () => {
    expect(nusachOfBook(B, "Weekday Siddur Sefard Linear")?.key).toBe("sefard");
    expect(nusachOfBook(B, "Genesis")).toBeUndefined();
    expect(nusachOfBook(B, null)).toBeUndefined();
    expect(nusachOfBook(undefined, "Siddur Sefard")).toBeUndefined();
  });
  it("a stored choice is a siddur's id: one the server offers, and nothing else", () => {
    expect(bookById(B, "sefard-standard")?.title).toBe("Siddur Sefard");
    // still the saved siddur after its book is renamed: the id, not the title, is what is stored
    const renamed = { nusachim: B.nusachim.map((n) => ({ ...n, books: n.books.map((b) => (b.id === "sefard-standard" ? { ...b, title: "Siddur Sefard (new)" } : b)) })) };
    expect(bookById(renamed, "sefard-standard")?.title).toBe("Siddur Sefard (new)");
    for (const id of ["Siddur Sefard", "sefard", "", null, undefined]) expect(bookById(B, id)).toBeUndefined();
    expect(bookEntry(B, "Siddur Sefard")?.id).toBe("sefard-standard");
  });
});

// @feature SHL-097
describe("initialSelection", () => {
  it("the page's nusach and siddur", () => {
    expect(initialSelection(B, "Weekday Siddur Sefard Linear")).toEqual({ nusach: "sefard", book: "Weekday Siddur Sefard Linear" });
  });
  it("a book not offered falls back to the first nusach and its first book", () => {
    expect(initialSelection(B, "Genesis")).toEqual({ nusach: "ashkenaz", book: "The Koren Shalem Siddur; Ashkenaz" });
  });
  it("nothing when the server sent no siddurim", () => {
    expect(initialSelection({ nusachim: [] }, "Siddur Sefard")).toBeNull();
    expect(initialSelection(undefined, "Siddur Sefard")).toBeNull();
  });
});

// @feature SHL-100
describe("siddurLabel", () => {
  it("names the open book's nusach, and its siddur when the nusach has more than one", () => {
    expect(siddurLabel(B, "Siddur Sefard", "en")).toBe("Sefard · Standard");
    expect(siddurLabel(B, "Weekday Siddur Chabad", "en")).toBe("Chabad");
    expect(siddurLabel(B, "Genesis", "en")).toBe("");
  });
  it("in the interface language", () => {
    expect(siddurLabel(B, "Siddur Sefard", "he")).toBe("ספרד · רגיל");
    expect(siddurLabel(B, "Siddur Edot HaMizrach", "he")).toBe("עדות המזרח");
  });
});

// @feature SHL-099
describe("addresses", () => {
  it("siddurUrl pins the Edot HaMizrach English version", () => {
    const url = siddurUrl(B, "Siddur Edot HaMizrach, Weekday Mincha, Offerings", "Siddur Edot HaMizrach");
    expect(url.startsWith("/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Offerings")).toBe(true);
    expect(url).toContain("?ven=english|Sefaria_Community_Translation");
    expect(pinnedVersions(B, "Siddur Edot HaMizrach")).toEqual({ translation: "english|Sefaria Community Translation" });
  });
  it("leaves other books unpinned, keeping the Koren semicolon", () => {
    const url = siddurUrl(B, "The Koren Shalem Siddur; Ashkenaz, Weekdays, Minha for Weekdays", "The Koren Shalem Siddur; Ashkenaz");
    expect(url).toContain("/The_Koren_Shalem_Siddur;_Ashkenaz");
    expect(url).not.toContain("?");
    expect(pinnedVersions(B, "The Koren Shalem Siddur; Ashkenaz")).toEqual({});
  });
  it("saveChoicePath carries the siddur's id and where to come back to, each escaped once", () => {
    const path = saveChoicePath("ashkenaz-koren", "/The_Koren_Shalem_Siddur;_Ashkenaz,_Weekdays?ven=english|X");
    const url = new URL(path, "https://www.sefaria.org");
    expect(url.pathname).toBe("/api/siddur/save-choice");
    expect(url.searchParams.get("siddur")).toBe("ashkenaz-koren");
    expect(url.searchParams.get("next")).toBe("/The_Koren_Shalem_Siddur;_Ashkenaz,_Weekdays?ven=english|X");
  });
});

// @feature ANL-018
describe("analytics values", () => {
  it("an option's value is its English label in snake_case; a siddur's has its nusach first", () => {
    expect(nusachValue(B, "edot")).toBe("edot_hamizrach");
    expect(siddurValue(B, "ashkenaz", "Siddur Ashkenaz")).toBe("ashkenaz_metsuda");
    expect(siddurValue(B, "sefard", "Weekday Siddur Sefard Linear")).toBe("sefard_weekday_linear");
  });
  it("versionTestId", () => {
    expect(versionTestId("Weekday Siddur Sefard Linear")).toBe("version-weekday-siddur-sefard-linear");
  });
});
