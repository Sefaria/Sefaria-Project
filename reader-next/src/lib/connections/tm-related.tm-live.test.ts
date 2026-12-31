// @vitest-environment node
/**
 * Equivalence of the two ways the reader gets a section's resources and a segment's web pages, against a live server on the Postgres
 * text model: the old path (`/api/related/<section>?with_links=0&sheets=count`, `/api/related/<segment>/websites`) and the text
 * model's (`/api/tm/related/...`, tm-related.ts). For a spread of book types the reader's types are built both ways and compared:
 * what is filed under each segment of the section, and what the views and the Resources counts make of it.
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/connections/tm-related.tm-live.test.ts
 *
 * Runs in the node environment: there the API origin is read from the environment (config.ts), as on the server. Skipped without
 * TM_LIVE. Differences that remain are listed in docs/text-data-model/new-apis.md; the ones handled here:
 *  - the old rows name every segment their anchor covers anywhere in the library, the new ones those of the section asked, so
 *    only what is filed under the section's segments is compared (nothing else is ever looked up);
 *  - a topic link on an address that has no text ("Ramban on Exodus 6:2:2") is filed by the old path under a segment no text has,
 *    and is absent from the new one;
 *  - the old endpoint gives every audio clip of a section the source and license of one recording (its last); the new one gives
 *    each clip its own, so those fields are compared only where the section has one recording.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest, tmGet, tmRef } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { manuscriptsForRefs, mediaForRefs } from "./media";
import { fetchSectionResources, resourceCounts, sectionSheetsQueryOptions, withSheets, type ByRef, type SectionResources } from "./related";
import type { TmRelatedResponse } from "./tm-related";
import { topicsForRefs } from "./topics";
import { sitesOf, sortPages, webPagesQueryOptions, type WebPageItem } from "./webpages";

const LIVE = process.env.TM_LIVE;

const SECTIONS = [
  "Genesis 1",
  "Genesis 22",
  "Exodus 20",
  "Psalms 23",
  "Berakhot 2a",
  "Shabbat 31a",
  "Mishnah Berakhot 1",
  "Pirkei Avot 1",
  "Rashi on Genesis 1:1",
  "Ramban on Exodus 6:2",
  "Shulchan Arukh, Orach Chayim 1",
  "Mishneh Torah, Foundations of the Torah 1",
  "Pesach Haggadah, Kadesh",
  "Zohar, Bereshit 1",
  "Bereshit Rabbah 1",
  "Jastrow, אַבָּא I",
  "Ben Yehuda Dictionary, אבה",
  "Sefer HaChinukh 1",
];

const SEGMENTS = [
  "Genesis 1:1",
  "Genesis 1:27",
  "Leviticus 19:18",
  "Deuteronomy 6:4",
  "Exodus 19:6",
  "Psalms 23:1",
  "Judges 1:1",
  "Berakhot 2a:1",
  "Mishnah Sanhedrin 4:5",
  "Midrash Tanchuma, Bereshit 1:1",
  "Zohar, Bereshit 1:1",
  "Rashi on Genesis 1:1:1",
  "Pesach Haggadah, Kadesh 2",
  "Jastrow, אַבָּא I 1",
];

type Row = Record<string, unknown> & { anchorRef?: string; anchorRefExpanded?: string[] };
const pick = (row: Row, keys: readonly string[]) => Object.fromEntries(keys.filter((k) => row[k] !== undefined && row[k] !== null).map((k) => [k, row[k]]));

/** What the reader reads of each kind of row (inventory 3.14). */
const TOPIC = ["topic", "title", "description", "anchorRef"] as const;
const MANUSCRIPT = ["manuscript_slug", "page_id", "image_url", "thumbnail_url", "anchorRef"] as const;
const MANUSCRIPT_RECORD = ["title", "he_title", "description", "he_description", "license", "source"] as const;
const CLIP = ["media_url", "start_time", "end_time", "anchorRef"] as const;
const RECORDING = ["source", "source_he", "source_site", "license", "description", "description_he"] as const;

function readTopic(row: Row) {
  const source = row.dataSource as { en: string; he: string } | undefined;
  return { ...pick(row, TOPIC), pr: (row.order as { pr?: number } | undefined)?.pr, dataSource: source ? { en: source.en, he: source.he } : undefined };
}
const readManuscript = (row: Row) => ({ ...pick(row, MANUSCRIPT), manuscript: pick(row.manuscript as Row, MANUSCRIPT_RECORD) });
const readClip = (withRecording: boolean) => (row: Row) => pick(row, withRecording ? [...CLIP, ...RECORDING] : CLIP);

/** One list of a section's resources as the reader can see it: under each segment of the section, the rows' read fields in order. */
function seen(by: ByRef<Row>, segments: readonly string[], read: (row: Row) => unknown) {
  const inSection = new Set(segments);
  return Object.fromEntries(
    segments.filter((ref) => by[ref]?.length).map((ref) => [ref, by[ref]!.map((row) => ({ row: read(row), under: row.anchorRefExpanded?.filter((r) => inSection.has(r)).sort() }))]),
  );
}

async function bothWays<T>(build: () => Promise<T>): Promise<{ old: T; now: T }> {
  setTextModelApiForTest(false);
  const old = await build();
  setTextModelApiForTest(true);
  const now = await build();
  return { old, now };
}

describe.skipIf(!LIVE)("related resources: /api/tm/related against /api/related", () => {
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));
  afterEach(() => setTextModelApiForTest(undefined));

  it.each(SECTIONS)("%s: what is filed under each segment, the views and the counts", async (section) => {
    const { old, now } = await bothWays<SectionResources>(() => fetchSectionResources(section));
    const answer = await tmGet<TmRelatedResponse>(`related/${tmRef(section)}`);
    const segments = answer.segments;
    expect(segments.length).toBeGreaterThan(0);

    // nothing of the new path lies outside the section
    for (const list of ["topics", "manuscripts", "media", "guides"] as const) {
      expect(Object.keys(now[list]).filter((ref) => !segments.includes(ref))).toEqual([]);
    }

    expect(seen(now.topics as unknown as ByRef<Row>, segments, readTopic)).toEqual(seen(old.topics as unknown as ByRef<Row>, segments, readTopic));
    expect(seen(now.manuscripts, segments, readManuscript)).toEqual(seen(old.manuscripts, segments, readManuscript));
    // the old clips carry no expanded anchors (the reader expands their anchor itself): compared by where they are filed
    const clip = (by: ByRef<Row>) => Object.fromEntries(segments.filter((ref) => by[ref]?.length).map((ref) => [ref, by[ref]!.map(readClip(answer.media.length <= 1))]));
    expect(clip(now.media)).toEqual(clip(old.media));
    const guides = (by: ByRef<Row>) => Object.fromEntries(segments.filter((ref) => by[ref]?.length).map((ref) => [ref, by[ref]!.map((g) => g.anchorRef)]));
    expect(guides(now.guides)).toEqual(guides(old.guides));

    // sheets come apart on the text model: put in, every count below is the old one
    const sheets = await makeQueryClient().fetchQuery(sectionSheetsQueryOptions(section));
    expect(sheets).toEqual(old.sheets);

    // the views and the Resources counts, for: each segment alone, a run of three, the whole section
    const mid = Math.floor(segments.length / 2);
    const selections = [...segments.map((s) => [s]), segments.slice(mid, mid + 3), segments];
    for (const refs of selections) {
      expect(topicsForRefs(now.topics, refs), `topics of ${refs[0]} (+${refs.length - 1})`).toEqual(topicsForRefs(old.topics, refs));
      expect(manuscriptsForRefs(now.manuscripts, refs).map((m) => readManuscript(m as unknown as Row))).toEqual(manuscriptsForRefs(old.manuscripts, refs).map((m) => readManuscript(m as unknown as Row)));
      const clips = (res: SectionResources) => mediaForRefs(res.media, refs).map((c) => readClip(answer.media.length <= 1)(c as unknown as Row));
      expect(clips(now)).toEqual(clips(old));
      const extra = { webpages: null, translations: 0 };
      expect(resourceCounts(withSheets(now, sheets), refs, extra)).toEqual(resourceCounts(old, refs, extra));
    }
  });

  it("the spread has topics, manuscripts, audio and guides to compare", async () => {
    setTextModelApiForTest(true);
    const totals = { topics: 0, manuscripts: 0, media: 0, guides: 0 };
    for (const section of SECTIONS) {
      const res = await fetchSectionResources(section);
      for (const list of Object.keys(totals) as (keyof typeof totals)[]) totals[list] += Object.keys(res[list]).length;
    }
    for (const n of Object.values(totals)) expect(n).toBeGreaterThan(0);
  });

  it.each(SEGMENTS)("%s: the web pages", async (ref) => {
    const { old, now } = await bothWays<WebPageItem[]>(() => makeQueryClient().fetchQuery(webPagesQueryOptions(ref)));
    expect(now).toEqual(old);
    for (const lang of ["english", "hebrew"] as const) {
      expect(sortPages(now, lang)).toEqual(sortPages(old, lang));
      expect(sitesOf(now, lang)).toEqual(sitesOf(old, lang));
    }
  });

  it("the spread has web pages to compare", async () => {
    setTextModelApiForTest(true);
    let withPages = 0;
    for (const ref of SEGMENTS) withPages += (await makeQueryClient().fetchQuery(webPagesQueryOptions(ref))).length ? 1 : 0;
    expect(withPages).toBeGreaterThan(7);
  });
});
