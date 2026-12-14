import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { normaliseRequestKey } from "../../../test/msw/fixtures";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { resetPersisters } from "~/lib/cache/persisters";
import { indexDetailsQueryOptions } from "~/lib/catalog/index-details";
import { lexiconNameOf } from "~/lib/lexicon/admin";
import { commentaryToBase, indexMetaQueryOptions } from "~/lib/text/commentary";
import { tocStructures, type TocIndexRecord } from "~/lib/toc/model";
import { composedLine, descriptionFor } from "~/lib/versions/about";
import { indexDraft, type EditableIndex } from "./index-editor";
import { detailsFromTm, metaFromTm, type TmBook, type TmBookMeta } from "./tm-book";

/** Answers of `/api/tm/book...` recorded from Django on the Postgres text model (scripts/record-tm-book-fixtures.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/book");
const read = <T>(file: string): T => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as T;
const recorded = new Map(Object.entries(read<Record<string, string>>("requests.json")).map(([k, v]) => [normaliseRequestKey(k), v]));

let requests: string[] = [];
beforeEach(() => {
  globalThis.indexedDB = new IDBFactory();
  resetPersisters();
  requests = [];
  setTextModelApiForTest(true);
  server.use(
    http.get("*/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      requests.push(url.pathname + url.search);
      const file = recorded.get(normaliseRequestKey(url.pathname + url.search));
      return file ? HttpResponse.json(read(file)) : HttpResponse.json({ error: "not recorded", code: "not_found" }, { status: 404 });
    }),
  );
});
afterEach(() => setTextModelApiForTest(undefined));

// @feature CON-039 @feature BOK-023
describe("a book's details from the text model", () => {
  it("reads as the old index record did: About's lines, the page's fields", () => {
    const d = detailsFromTm(read<TmBook>("book-genesis.json"));
    expect(d).toMatchObject({ title: "Genesis", heTitle: "בראשית", categories: ["Tanakh", "Torah"], heCategories: ['תנ"ך', "תורה"], firstSectionRef: "Genesis 1", corpora: ["Tanakh"] });
    expect(composedLine(d, "en")).toBe("Composed: Sinai/Canaan (c.1400 – c.400 BCE)");
    expect(descriptionFor(d, "en")).toMatch(/^Genesis \(“Bereshit”\) is the first book of the Torah/);
    expect(d.relatedTopics).toHaveLength(18);
    expect(d.relatedTopics![0]).toEqual({ slug: expect.any(String), title: { en: expect.any(String), he: expect.any(String) } });
    // a book without them has no such fields, as in the old record
    expect("dependence" in d || "lexiconName" in d || "authors" in d || "base_text_titles" in d).toBe(false);
  });

  it("a commentary names its base text and collective title in the old record's spelling (the index editor reads them)", () => {
    const d = detailsFromTm(read<TmBook>("book-rashi-on-genesis.json"));
    expect(d).toMatchObject({ dependence: "Commentary", base_text_mapping: "many_to_one", collective_title: { en: "Rashi", he: 'רש"י' }, base_text_titles: [{ en: "Genesis", he: "בראשית" }] });
    expect(d.authors).toEqual([{ en: "Rashi", he: expect.stringMatching(/^רש.י$/), slug: "rashi" }]);
    const draft = indexDraft(d as unknown as EditableIndex);
    expect(draft).toMatchObject({ title: "Rashi on Genesis", collectiveTitle: "Rashi", heCollectiveTitle: 'רש"י', baseTextTitles: ["Genesis"], dependence: "Commentary", sectionNames: ["Chapter", "Verse", "Comment"] });
    expect(draft.titleVariants).toContain("Rashi on Genesis");
  });

  it("a dictionary names its lexicon where the features look for it", () => {
    const d = detailsFromTm(read<TmBook>("book-jastrow.json"));
    expect(d.lexiconName).toBe("Jastrow Dictionary");
    expect(lexiconNameOf({ schema: d.schema })).toBe("Jastrow Dictionary");
    expect(d.firstSectionRef).toBe("Jastrow, א");
  });

  it("carries the resolved table of contents, which tocStructures lays out", () => {
    const d = detailsFromTm(read<TmBook>("book-berakhot.json"));
    expect(d.schema).toBeTruthy();
    const structures = tocStructures({ ...(d as unknown as TocIndexRecord), title: d.title }, { sectionRef: "Berakhot 2a" });
    expect(structures.map((s) => s.key)).toEqual(["Chapters"]);
  });

  // @feature BOK-023
  it("the details query asks /api/tm/book once and nothing else", async () => {
    const qc = makeQueryClient();
    const d = await qc.fetchQuery(indexDetailsQueryOptions("Rashi on Genesis"));
    expect(d.title).toBe("Rashi on Genesis");
    expect(requests).toEqual(["/api/tm/book/Rashi_on_Genesis"]);
  });
});

// @feature TXT-015
describe("the fields read of a book wherever a ref is opened", () => {
  it("are the raw index record's: corpus, dependence, base text, collective title", () => {
    expect(metaFromTm(read<TmBookMeta>("meta-genesis.json"))).toEqual({ title: "Genesis", corpora: ["Tanakh"] });
    const rashi = metaFromTm(read<TmBookMeta>("meta-rashi-on-genesis.json"));
    expect(rashi).toEqual({ title: "Rashi on Genesis", dependence: "Commentary", base_text_titles: ["Genesis"], base_text_mapping: "many_to_one", collective_title: "Rashi" });
    expect(commentaryToBase("Rashi on Genesis 1:1:4", rashi)).toEqual({ ref: "Genesis 1:1", filter: "Rashi" });
  });

  it("the index query asks /api/tm/book-meta once", async () => {
    const qc = makeQueryClient();
    const meta = await qc.fetchQuery(indexMetaQueryOptions("Genesis"));
    expect(meta.corpora?.[0]).toBe("Tanakh");
    expect(requests).toEqual(["/api/tm/book-meta/Genesis"]);
  });
});
