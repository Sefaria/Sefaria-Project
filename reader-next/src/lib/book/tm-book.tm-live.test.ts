// @vitest-environment node
/**
 * Equivalence of the two paths against a live Django on the Postgres text model: for a spread of books over every book type, what
 * the reader builds from the old index endpoints equals what it builds from `/api/tm/book` (docs/text-data-model/new-apis.md,
 * rule 9). Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/book/tm-book.tm-live.test.ts
 *
 * Compared: the table of contents (`TocStructure[]`, with nothing current, at the book's first section, and at a link in the middle
 * of each structure, as a section and as a segment of it); the fields the book page, the About box and the index editor read; the
 * commentary fields of the raw index record; the terms dictionary.
 *
 * What is not compared, and why (each is listed in new-apis.md, "Differences from the old answers"):
 *  - an optional field the old record holds as null or as an empty list is absent in the new one (the readers treat the three alike);
 *  - related topics with equal votes: the old list orders them by the order its links happened to be sorted in, the new one by the
 *    number of links and the slug, so the topics at the cut of 18 can differ. Topics in both lists must have equal titles; that the
 *    new list is a top list of the same votes is asserted by the backend test (text_model/api/tests/book_api_test.py).
 *
 * It runs in the node environment: there the API origin comes from the environment (src/lib/config.ts), as on the server.
 */
import { beforeAll, beforeEach, describe, expect, it } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { resetPersisters } from "~/lib/cache/persisters";
import { indexDetailsQueryOptions, type IndexDetails } from "~/lib/catalog/index-details";
import { lexiconNameOf } from "~/lib/lexicon/admin";
import { indexMetaQueryOptions } from "~/lib/text/commentary";
import { tocStructures, type Current, type TocIndexRecord, type TocItem, type TocStructure } from "~/lib/toc/model";
import { resetServerTermsForTest, serverTerms } from "~/lib/translations/terms";
import { indexDraft, type EditableIndex } from "./index-editor";

const LIVE = process.env.TM_LIVE;

/** One book per book type (the books of fixtures/api/manifest.json) and the shapes the table of contents has rules for. */
const BOOKS = [
  "Genesis", // Torah: chapters with the portions beside them
  "Exodus",
  "Psalms",
  "Isaiah",
  "Song of Songs",
  "Onkelos Genesis",
  "Berakhot", // the schema excluded, Chapters the default structure
  "Jerusalem Talmud Berakhot",
  "Mishnah Berakhot",
  "Tosefta Berakhot",
  "Pirkei Avot",
  "Rashi on Genesis", // three levels deep
  "Rashi on Berakhot", // three levels over dafs, with an alternate structure that lists its sections
  "Tosafot on Berakhot",
  "Ramban on Genesis",
  "Mishneh Torah, Foundations of the Torah",
  "Shulchan Arukh, Orach Chayim",
  "Mishnah Berurah",
  "Kitzur Shulchan Arukh",
  "Arukh HaShulchan",
  "Siddur Ashkenaz", // a deep complex schema
  "Pesach Haggadah",
  "Zohar", // complex, two large alternate structures
  "Sefer Yetzirah",
  "Bereshit Rabbah",
  "Sefer HaChinukh",
  "Guide for the Perplexed",
  "Kuzari",
  "Teshuvot haRashba part I",
  "Ben Sira",
  "On the Account of the World's Creation",
  "Peri Megadim on Orach Chayim",
  "Jastrow", // a dictionary
  "Klein Dictionary",
  "Amudei Yerushalayim on Jerusalem Talmud Berakhot", // four levels with toc_zoom
  "Talmud Eser HaSefirot", // index_offsets_by_depth at the first level
  "Orot HaKodesh", // four levels
  "Sulam on Zohar",
];

/** The fields of the record that the book page, the About box and the category label read (as they are, null and [] as absent). */
const READ = ["title", "heTitle", "categories", "heCategories", "authors", "enDesc", "heDesc", "enShortDesc", "heShortDesc", "compPlaceString", "compDateString", "pubPlaceString", "pubDateString", "compPlace", "pubPlace", "firstSectionRef", "dedication", "dependence"] as const;
const absent = (v: unknown) => (v === null || (Array.isArray(v) && v.length === 0) ? undefined : v);
const read = (d: IndexDetails) => ({
  ...Object.fromEntries(READ.map((k) => [k, absent((d as unknown as Record<string, unknown>)[k])])),
  lexiconName: lexiconNameOf(d),
  hasToc: !!d.schema,
  editor: indexDraft(d as unknown as EditableIndex),
});

const flat = (items: TocItem[]): TocItem[] => items.flatMap((i) => [i, ...("children" in i ? flat(i.children) : [])]);
const linkRefs = (s: TocStructure) => flat(s.items).flatMap((i) => (i.kind === "links" || i.kind === "letters" ? i.links.map((l) => l.ref) : i.kind === "link" ? [i.ref] : []));

async function both<T>(run: () => Promise<T>): Promise<{ old: T; now: T }> {
  const fresh = () => {
    globalThis.indexedDB = new IDBFactory();
    resetPersisters();
    resetServerTermsForTest();
  };
  fresh();
  setTextModelApiForTest(false);
  const old = await run();
  fresh();
  setTextModelApiForTest(true);
  try {
    return { old, now: await run() };
  } finally {
    setTextModelApiForTest(undefined);
  }
}

describe.skipIf(!LIVE)("text model book API vs the old index API, live", () => {
  beforeAll(() => {
    if (!process.env.PUBLIC_API_ORIGIN) throw new Error("set PUBLIC_API_ORIGIN and SEFARIA_API_ORIGIN to the TM_LIVE origin");
  });
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));

  it.each(BOOKS)("book %s", async (title) => {
    const { old, now } = await both(() => makeQueryClient().fetchQuery(indexDetailsQueryOptions(title)));
    expect(read(now)).toEqual(read(old));

    const record = (d: IndexDetails) => ({ ...(d as unknown as TocIndexRecord), title: d.title });
    const plain = tocStructures(record(old));
    expect(tocStructures(record(now))).toEqual(plain);
    expect(plain.length).toBeGreaterThan(0);
    // somewhere current: the first section, and a link in the middle of each structure, as the section on screen and as a segment in it
    const first = (old as { firstSectionRef?: string }).firstSectionRef;
    const places: Current[] = first ? [{ ref: first, sectionRef: first }] : [];
    for (const s of plain) {
      const refs = linkRefs(s);
      const mid = refs[Math.floor(refs.length / 2)];
      if (mid) places.push({ ref: mid, sectionRef: mid }, { ref: `${mid}:1`, sectionRef: mid });
    }
    for (const at of places) expect(tocStructures(record(now), at), JSON.stringify(at)).toEqual(tocStructures(record(old), at));

    // related topics: as many, and the same title for a topic both lists hold (see the note on ties at the top of this file)
    const [oldTopics, nowTopics] = [old.relatedTopics ?? [], now.relatedTopics ?? []];
    expect(nowTopics).toHaveLength(oldTopics.length);
    const titles = new Map(oldTopics.map((t) => [t.slug, t.title]));
    for (const t of nowTopics) if (titles.has(t.slug)) expect(t.title).toEqual(titles.get(t.slug));
  });

  it.each(BOOKS)("commentary fields of %s", async (title) => {
    const { old, now } = await both(() => makeQueryClient().fetchQuery(indexMetaQueryOptions(title)));
    const fields = (m: typeof old) => ({ title: m.title, corpus: m.corpora?.[0], dependence: m.dependence || undefined, base: absent(m.base_text_titles), mapping: m.base_text_mapping ?? undefined, collective: m.collective_title ?? undefined });
    expect(fields(now)).toEqual(fields(old));
  });

  it("a title variant and a node's title answer with the book; an unknown title is an error on both", async () => {
    for (const asked of ["Gen", "Pesach Haggadah, Kadesh"]) {
      const { old, now } = await both(() => makeQueryClient().fetchQuery(indexDetailsQueryOptions(asked)));
      expect(now.title).toBe(old.title);
    }
    const failed = await both(() => makeQueryClient().fetchQuery({ ...indexDetailsQueryOptions("No Such Book"), retry: false }).then(() => "found", () => "error"));
    expect(failed).toEqual({ old: "error", now: "error" });
  });

  it("the terms dictionary gives every term the same Hebrew name", async () => {
    const { old, now } = await both(() => serverTerms(Date.now()));
    expect(old && now).toBeTruthy();
    const hebrew = (t: NonNullable<typeof old>) => Object.fromEntries(Object.entries(t).flatMap(([name, v]) => (v.he ? [[name, v.he]] : [])));
    expect(hebrew(now!)).toEqual(hebrew(old!));
    expect(Object.keys(now!).length).toBeGreaterThan(1000);
  });
});
