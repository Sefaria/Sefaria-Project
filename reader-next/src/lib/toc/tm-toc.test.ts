import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import type { TmBook } from "~/lib/book/tm-book";
import { tocStructures, type TocItem } from "./model";
import { tocStructuresFromTm, type TmToc } from "./tm-toc";

/** Answers of `/api/tm/book/<title>` recorded from Django on the Postgres text model (scripts/record-tm-book-fixtures.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/book");
const book = (file: string): TmBook => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as TmBook;
const toc = (file: string): TmToc => book(file).toc!;
const flat = (items: TocItem[]): TocItem[] => items.flatMap((i) => [i, ...("children" in i ? flat(i.children) : [])]);
const links = (items: TocItem[]) => flat(items).flatMap((i) => (i.kind === "links" || i.kind === "letters" ? i.links : []));

// @feature BOK-018 @feature BOK-011
describe("resolved table of contents: Genesis (Torah: chapters and portions together)", () => {
  const [s, ...rest] = tocStructuresFromTm(toc("book-genesis.json"), "Genesis", { ref: "Genesis 2:3", sectionRef: "Genesis 2" });
  it("has one structure, no toggle", () => expect(rest).toEqual([]));
  it("lists fifty chapters under a Chapters heading, current one marked", () => {
    expect(s!.label).toEqual({ en: "Chapters", he: "פרקים" });
    const grid = s!.items.find((i) => i.kind === "links");
    expect(grid && grid.kind === "links" && grid.heading?.en).toBe("Chapters");
    const chapters = links(s!.items.filter((i) => i.kind === "links"));
    expect(chapters).toHaveLength(50);
    expect(chapters[1]).toEqual({ label: { en: "2", he: "ב" }, ref: "Genesis 2", current: true });
    expect(chapters.filter((c) => c.current)).toHaveLength(1);
  });
  // @feature BOK-015
  it("then the Torah Portions, each with its aliyot, never collapsible", () => {
    const portions = s!.items.find((i) => i.kind === "group" && i.title.en === "Torah Portions");
    expect(portions && portions.kind === "group" && portions.collapsible).toBe(false);
    const bereshit = flat(s!.items).find((i) => i.kind === "group" && i.title.en === "Bereshit");
    expect(bereshit).toMatchObject({ kind: "group", id: "parasha/0", collapsible: false, collapsed: false, ref: "Genesis 1:1" });
    const aliyot = bereshit && bereshit.kind === "group" ? links(bereshit.children) : [];
    expect(aliyot.map((a) => a.label.en)).toEqual(["1", "2", "3", "4", "5", "6", "7"]);
    expect(aliyot[0]).toMatchObject({ ref: "Genesis 1:1-2:3", current: true }); // 2:3 closes the first aliyah
    expect(aliyot.filter((a) => a.current)).toHaveLength(1);
  });
});

// @feature BOK-015 @feature BOK-017
describe("resolved table of contents: Berakhot (Chapters is the default structure, Talmud dafs inside)", () => {
  const structures = tocStructuresFromTm(toc("book-berakhot.json"), "Berakhot", { ref: "Berakhot 3b:2", sectionRef: "Berakhot 3b" });
  it("offers only Chapters: the index excludes the plain schema, and the answer does not carry it", () => {
    expect(structures.map((s) => s.key)).toEqual(["Chapters"]);
    expect(toc("book-berakhot.json").structures.map((s) => s.key)).toEqual(["Chapters"]);
  });
  it("chapter one's dafs are 2a … 13a with the current one marked, ranges kept as links", () => {
    const ch1 = structures[0]!.items[0]!;
    expect(ch1.kind === "group" && ch1.title).toEqual({ en: "Chapter 1; MeEimatai", he: "מאימתי" });
    const l = ch1.kind === "group" ? links(ch1.children) : [];
    expect(l[0]).toMatchObject({ label: { en: "2a", he: "ב." }, ref: "Berakhot 2a:1-14" });
    expect(l.at(-1)).toMatchObject({ label: { en: "13a" } });
    expect(l.filter((x) => x.current).map((x) => x.label.en)).toEqual(["3b"]);
  });
});

// @feature BOK-010
describe("resolved table of contents: a complex text (Pesach Haggadah)", () => {
  const at = { ref: "Pesach Haggadah, Kadesh 3", sectionRef: "Pesach Haggadah, Kadesh" };
  it("one link per titled section, the one the reader is in marked", () => {
    const [s] = tocStructuresFromTm(toc("book-pesach-haggadah.json"), "Pesach Haggadah", at);
    expect(s!.label).toEqual({ en: "Contents", he: "תוכן" });
    const titles = s!.items.filter((i) => i.kind === "link");
    expect(titles.length).toBeGreaterThanOrEqual(10);
    expect(titles[0]).toEqual({ kind: "link", id: "schema/0", title: { en: "Kadesh", he: "קדש" }, ref: "Pesach Haggadah, Kadesh", current: true });
    expect(titles.filter((t) => t.kind === "link" && t.current)).toHaveLength(1);
  });
  it("a heading with nodes is open at the top, and its own headings collapse unless they hold the current place", () => {
    const [s] = tocStructuresFromTm(toc("book-pesach-haggadah.json"), "Pesach Haggadah", { ref: "Pesach Haggadah, Magid, Ha Lachma Anya 1", sectionRef: "Pesach Haggadah, Magid, Ha Lachma Anya" });
    const magid = s!.items.find((i) => i.kind === "group" && i.title.en === "Magid");
    expect(magid).toMatchObject({ kind: "group", collapsed: false, collapsible: true });
    const inside = magid && magid.kind === "group" ? magid.children : [];
    expect(inside.find((i) => i.kind === "link" && i.current)).toMatchObject({ ref: "Pesach Haggadah, Magid, Ha Lachma Anya" });
  });
});

// @feature BOK-011 @feature BOK-016
describe("resolved table of contents: single-schema books", () => {
  it("Mishneh Torah: a Chapter grid, no heading drop without a toggle", () => {
    const title = "Mishneh Torah, Foundations of the Torah";
    const [s, ...rest] = tocStructuresFromTm(toc("book-mishneh-torah-foundations.json"), title, { ref: `${title} 2:1`, sectionRef: `${title} 2` });
    expect(rest).toEqual([]);
    const l = links(s!.items);
    expect(l).toHaveLength(10);
    expect(l[1]).toEqual({ label: { en: "2", he: "ב" }, ref: `${title} 2`, current: true });
    expect(s!.items[0]).toMatchObject({ kind: "links", id: "schema", heading: { en: "Chapter", he: "פרק" } });
  });
  it("Jastrow: browse by letter, the current letter marked, then its titled sections", () => {
    const [s] = tocStructuresFromTm(toc("book-jastrow.json"), "Jastrow", { sectionRef: "Jastrow, א" });
    const letters = flat(s!.items).find((i) => i.kind === "letters");
    expect(letters).toMatchObject({ kind: "letters", heading: { en: "Browse By Letter" } });
    expect(letters && letters.kind === "letters" && letters.links[0]).toEqual({ label: { en: "א", he: "א" }, ref: "Jastrow, א", current: true });
    expect(s!.items.filter((i) => i.kind === "link").map((i) => i.kind === "link" && i.title.en)).toContain("Preface");
  });
});

// @feature BOK-012
describe("resolved table of contents: three levels deep", () => {
  it("Rashi on Genesis: a heading per chapter with text, the verses with comments beneath, none current elsewhere", () => {
    const [s] = tocStructuresFromTm(toc("book-rashi-on-genesis.json"), "Rashi on Genesis", { ref: "Rashi on Genesis 1:2:1", sectionRef: "Rashi on Genesis 1:2" });
    const top = s!.items[0]!;
    const sections = top.kind === "section" ? top.children : [];
    expect(sections).toHaveLength(50);
    expect(sections[0]).toMatchObject({ kind: "section", id: "schema/0", name: { en: "Chapter 1", he: "פרק א" } });
    const l = links(s!.items);
    expect(l[0]).toEqual({ label: { en: "1", he: "א" }, ref: "Rashi on Genesis 1:1", current: false });
    expect(l.filter((x) => x.current).map((x) => x.ref)).toEqual(["Rashi on Genesis 1:2"]);
    // verses without a comment are not listed (Rashi has none on Genesis 1:3)
    expect(l.map((x) => x.ref)).not.toContain("Rashi on Genesis 1:3");
    expect(l.map((x) => x.ref)).toContain("Rashi on Genesis 1:4");
  });
  it("Rashi on Berakhot: sections over dafs, runs of numbers written out, and Chapters listing the sections each spans", () => {
    const structures = tocStructuresFromTm(toc("book-rashi-on-berakhot.json"), "Rashi on Berakhot", { ref: "Rashi on Berakhot 3a:3:1", sectionRef: "Rashi on Berakhot 3a:3" });
    expect(structures.map((s) => s.key)).toEqual(["schema", "Chapters"]);
    const top = structures[0]!.items[0]!;
    const dafs = top.kind === "section" ? top.children : [];
    expect(dafs[0]).toMatchObject({ kind: "section", name: { en: "Daf 2a", he: "דף ב." } });
    const l = links(structures[0]!.items);
    expect(l.filter((x) => x.current)).toEqual([{ label: { en: "3", he: "ג" }, ref: "Rashi on Berakhot 3a:3", current: true }]);
    expect(l.length).toBeGreaterThan(1000);
    const ch1 = structures[1]!.items[0]!;
    expect(ch1).toMatchObject({ kind: "group", ref: "Rashi on Berakhot 2a:1", collapsed: false });
    // the old record numbers these by the level above the segments of the whole ref (the lines of a daf), and so does the answer
    expect(ch1.kind === "group" && links(ch1.children)[0]).toMatchObject({ label: { en: "1", he: "א" }, ref: expect.stringMatching(/^Rashi on Berakhot 2a:1/) });
  });
});

describe("tocStructures takes a record that carries the resolved tree", () => {
  it("lays out the tree and reads nothing else of the record", () => {
    const answer = book("book-genesis.json");
    const at = { ref: "Genesis 2:3", sectionRef: "Genesis 2" };
    expect(tocStructures({ title: "Genesis", schema: {}, tmToc: answer.toc }, at)).toEqual(tocStructuresFromTm(answer.toc!, "Genesis", at));
  });
});
