// @vitest-environment node
/**
 * Equivalence of the two paths against a live Django on the Postgres text model: for a spread of refs over every book type, the
 * reader's model built from the old endpoints equals the one built from `/api/tm/` (docs/text-data-model/new-apis.md, rule 9).
 * Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/text/tm-passage.tm-live.test.ts
 *
 * What is not compared, and why (each is listed in new-apis.md, "Differences from the old answers"):
 *  - a segment with no text on either side: the old answer pads a version's array up to its last string, the new one lists segments
 *    with text ("" and a missing side are the same thing to every reader of a segment: `hasContent`, the renderers);
 *  - version fields the reader does not read (the old answer sends every field of the Mongo document);
 *  - `corpus`, which only the new answer carries;
 *  - for a ranged ref, the available versions with no text inside the range (the old answer lists those with text anywhere in the
 *    sections the range touches).
 *
 * It runs in the node environment: there the API origin comes from the environment (src/lib/config.ts), as on the server.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { beforeAll, beforeEach, describe, expect, it } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { resetPersisters } from "~/lib/cache/persisters";
import { RefIndex } from "~/lib/cache/ref-index";
import { isRangedRef } from "~/lib/ref/url";
import { versionsQueryOptions } from "~/lib/versions/book-versions";
import { allTranslationsQueryOptions, previewHtml } from "~/lib/versions/translations";
import type { Segment, TextPassage, VersionMeta } from "./model";
import { fetchPassage, loadReaderPassage, type VersionSelection } from "./queries";

const LIVE = process.env.TM_LIVE;

/** One ref per book type (fixtures/api/manifest.json), at the level the reader loads: a display section or a range of segments. */
const manifest = JSON.parse(readFileSync(path.resolve(import.meta.dirname, "../../../fixtures/api/manifest.json"), "utf8")) as { entries: { ref: string | null; bookType: string }[] };
const MANIFEST_REFS = manifest.entries.filter((e) => e.ref && e.bookType !== "global").map((e) => e.ref!);
/** Manifest refs above section level (a daf or a siman of a commentary with comment groups): compared as the reader opens them. */
const ABOVE_SECTION = new Set(["Rashi on Genesis 1", "Ramban on Genesis 1", "Rashi on Berakhot 2a", "Tosafot on Berakhot 2a", "Peri Megadim on Orach Chayim, Mishbezot Zahav 1"]);
const SECTION_REFS = [
  ...MANIFEST_REFS.filter((r) => !ABOVE_SECTION.has(r)),
  "Rashi on Genesis 1:1",
  "Ramban on Genesis 1:1",
  "Rashi on Berakhot 2a:1",
  "Tosafot on Berakhot 2a:1",
  "Peri Megadim on Orach Chayim, Mishbezot Zahav 1:1",
  "Genesis 1:30-2:3",
  "Rashi on Genesis 1:31:1-2:2:1",
  "Berakhot 2",
  "Genesis 50",
  "Genesis 1:3",
  "Zohar, Bereshit 2",
  "Pesach Haggadah, Magid, Ha Lachma Anya",
  "Shulchan Arukh, Orach Chayim 2",
  "Mishnah Berakhot 9",
];
/** Refs the reader opens somewhere else: above section level, a node, an address with no text, a span, an unknown address. */
const OPENED_REFS = [
  ...ABOVE_SECTION,
  "Genesis",
  "Rashi on Genesis",
  "Arukh HaShulchan, Orach Chaim",
  "Zohar",
  "Rashi on Genesis 1:3",
  "Genesis 1:35",
  "Genesis 50:27",
  "Rashi on Genesis 50:26:1",
  "Berakhot 2",
  "Genesis 1:5",
  "Genesis 1:1-5",
  "Genesis 1:30-2:3",
  "Rashi on Genesis 1:31:1-2:2:1",
  "Genesis 51",
  "No Such Book 3",
];
const SELECTIONS: [string, VersionSelection][] = [
  ["Genesis 1", { translation: "english|The Koren Jerusalem Bible" }],
  ["Genesis 1", { primary: "hebrew|Tanach with Ta'amei Hamikra", translation: "german" }],
  ["Genesis 1", { translation: "english|No Such Version" }],
  ["Berakhot 2a", { translation: "english|William Davidson Edition - English" }],
];

/** The version fields the reader reads (`VersionMeta` in ./model, less `formatAsPoetry`, which the text model does not store). */
const VERSION_FIELDS = ["versionTitle", "versionTitleInHebrew", "shortVersionTitle", "shortVersionTitleInHebrew", "language", "actualLanguage", "languageFamilyName", "direction", "isSource", "isPrimary", "license", "versionSource", "versionNotes", "versionNotesInHebrew", "digitizedBySefaria", "priority", "status", "purchaseInformationURL", "purchaseInformationImage"] as const;
/** What the Translations sidebar reads of a version (`TranslationVersion`), besides its text. */
const TRANSLATION_FIELDS = ["versionTitle", "versionTitleInHebrew", "shortVersionTitle", "shortVersionTitleInHebrew", "language", "languageFamilyName", "direction", "isSource", "versionSource", "digitizedBySefaria", "license", "purchaseInformationURL"] as const;
const readFields = (v: VersionMeta | undefined) => (v ? Object.fromEntries(VERSION_FIELDS.map((f) => [f, (v as unknown as Record<string, unknown>)[f]])) : undefined);
const segmentRead = (s: Segment) => ({ ...s, primary: s.primary || undefined, translation: s.translation || undefined });

/** A passage as its readers see it (see the list at the top of this file). */
function comparable(p: TextPassage, keepVersions?: Set<string>) {
  const { corpus: _corpus, ...rest } = p;
  const available = p.availableVersions.map(readFields).filter((v) => !keepVersions || keepVersions.has(`${v!.languageFamilyName}|${v!.versionTitle}`));
  const segments = p.segments.map(segmentRead).filter((s) => s.primary !== undefined || s.translation !== undefined);
  return {
    ...rest,
    sectionRefs: [...new Set(segments.map((s) => s.sectionRef))],
    primaryVersion: readFields(p.primaryVersion),
    translationVersion: readFields(p.translationVersion),
    availableVersions: available,
    segments,
    warnings: p.warnings.length,
  };
}

async function both<T>(run: () => Promise<T>): Promise<{ old: T | { error: number | undefined }; now: T | { error: number | undefined } }> {
  const settle = (p: Promise<T>) => p.catch((e: unknown) => ({ error: (e as { status?: number }).status }));
  const fresh = () => {
    globalThis.indexedDB = new IDBFactory();
    resetPersisters();
  };
  fresh();
  setTextModelApiForTest(false);
  const old = await settle(run());
  fresh();
  setTextModelApiForTest(true);
  const now = await settle(run());
  setTextModelApiForTest(undefined);
  return { old, now };
}

describe.skipIf(!LIVE)("text model API vs the old API, live", () => {
  beforeAll(() => {
    if (!process.env.PUBLIC_API_ORIGIN) throw new Error("set PUBLIC_API_ORIGIN and SEFARIA_API_ORIGIN to the TM_LIVE origin");
  });
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));

  it.each(SECTION_REFS)("passage %s", async (ref) => {
    const { old, now } = await both(() => fetchPassage(ref, {}));
    expect("error" in old).toBe(false);
    expect("error" in now).toBe(false);
    const n = now as TextPassage;
    // a ranged ref: the old answer also lists versions with text elsewhere in its sections
    const inRange = isRangedRef(n.ref) ? new Set(n.availableVersions.map((v) => `${v.languageFamilyName}|${v.versionTitle}`)) : undefined;
    expect(comparable(n)).toEqual(comparable(old as TextPassage, inRange));
    expect(n.segments.length).toBeGreaterThan(0);
  });

  it.each(SELECTIONS)("passage %s in %o", async (ref, sel) => {
    const { old, now } = await both(() => fetchPassage(ref, sel));
    expect(comparable(now as TextPassage)).toEqual(comparable(old as TextPassage));
  });

  it.each(OPENED_REFS)("opening %s", async (ref) => {
    const { old, now } = await both(async () => {
      const opened = await loadReaderPassage(makeQueryClient(), new RefIndex(), ref);
      return { canonicalRef: opened.canonicalRef, highlight: opened.highlight, sections: opened.sections.map((s) => comparable(s)) };
    });
    expect(now).toEqual(old);
  });

  // The one opening that differs, for the better: a complex book whose first node is one section with no address (depth 1). The old
  // path gets "Pesach Haggadah, Kadesh" from /api/ref, takes a ref without sections for "no section", asks the texts API for the
  // book and is refused (400, "a complex book-level ref"): the reader shows "not found". The passage API opens that first node, as
  // sefaria.org does.
  it("opening Pesach Haggadah: its first node (the old path answers 'not found')", async () => {
    const { old, now } = await both(async () => (await loadReaderPassage(makeQueryClient(), new RefIndex(), "Pesach Haggadah")).canonicalRef);
    expect(old).toEqual({ error: 400 });
    expect(now).toBe("Pesach Haggadah, Kadesh");
  });

  it.each(["Genesis", "Genesis 1:1", "Berakhot", "Berakhot 2a:1", "Rashi on Genesis", "Rashi on Genesis 1:1:1", "Pesach Haggadah", "Zohar, Bereshit 1"])("versions of %s", async (ref) => {
    const { old, now } = await both(() => makeQueryClient().fetchQuery(versionsQueryOptions(ref)));
    expect((now as VersionMeta[]).map(readFields)).toEqual((old as VersionMeta[]).map(readFields));
  });

  it.each(["Genesis 1:1", "Genesis 1:1-3", "Berakhot 2a:1", "Rashi on Genesis 1:1"])("translations of %s", async (ref) => {
    const { old, now } = await both(async () => {
      const all = await makeQueryClient().fetchQuery(allTranslationsQueryOptions(ref));
      return all.map((v) => ({ ...Object.fromEntries(TRANSLATION_FIELDS.map((f) => [f, v[f]])), preview: previewHtml(v.text) }));
    });
    expect(now).toEqual(old);
  });
});
