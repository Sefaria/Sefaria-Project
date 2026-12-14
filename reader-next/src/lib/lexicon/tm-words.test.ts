import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { normaliseRequestKey, readFixture } from "../../../test/msw/fixtures";
import { fixtureHandlers } from "../../../test/msw/handlers";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { entriesForCategories, lexiconQueryOptions, type LexiconEntryData } from "./lookup";
import { entriesFromTm, type TmWordsResponse } from "./tm-words";

/** Answers of `/api/tm/words/...` recorded from Django on the Postgres text model (scripts/record-tm-lexicon-fixtures.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/lexicon");
const read = <T>(file: string): T => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as T;
const recorded = new Map(Object.entries(read<Record<string, string>>("requests.json")).map(([k, v]) => [normaliseRequestKey(k), v]));

let requests: string[] = [];

beforeEach(() => {
  requests = [];
  setTextModelApiForTest(true);
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      requests.push(decodeURIComponent(url.pathname + url.search));
      const file = recorded.get(normaliseRequestKey(url.pathname + url.search));
      return file ? HttpResponse.json(read(file)) : HttpResponse.json({ error: `No text model fixture for ${url.pathname}${url.search}`, code: "not_found" }, { status: 404 });
    }),
    // any request of the old API in these tests is a request the text model's path should not make
    http.get("https://www.sefaria.org/api/*", ({ request }) => {
      requests.push(`OLD ${decodeURIComponent(new URL(request.url).pathname)}`);
      return HttpResponse.json({ error: "old API asked" }, { status: 500 });
    }),
  );
});
afterEach(() => setTextModelApiForTest(undefined));

/** Of an entry of the old answer, the fields the reader reads (the old answer sends the whole stored entry and lexicon). */
const ENTRY = ["headword", "parent_lexicon", "content", "alt_headwords", "language_code", "language_reference", "notes", "derivatives", "peculiar", "all_cited", "ordinal", "occurrence", "occurrences", "brackets", "headword_suffix"] as const;
const DETAILS = ["name", "to_language", "text_categories", "index_title", "source", "source_url", "attribution", "attribution_url"] as const;
const pick = (o: object, keys: readonly string[]) => Object.fromEntries(keys.filter((k) => k in o).map((k) => [k, (o as Record<string, unknown>)[k]]));
const readPart = (e: LexiconEntryData) => ({ ...pick(e, ENTRY), parent_lexicon_details: pick(e.parent_lexicon_details, DETAILS) });

// @feature CON-043 @feature CON-044
describe("the words answer of the text model's API as the reader's entries", () => {
  it("names each entry's dictionary and its details, as the old answer repeats them in every entry", () => {
    const entries = entriesFromTm(read<TmWordsResponse>("words-bereshit-genesis-1-1.json"));
    expect(entries.map((e) => e.parent_lexicon)).toEqual(["BDB Augmented Strong", "Jastrow Dictionary", "BDB Dictionary"]);
    expect(entries[0]!.parent_lexicon_details).toMatchObject({ name: "BDB Augmented Strong", to_language: "eng", text_categories: ["Tanakh, Torah", "Tanakh, Prophets", "Tanakh, Writings"], source_url: "https://github.com/openscriptures/strongs" });
    expect(entries[1]!.parent_lexicon_details).toMatchObject({ index_title: "Jastrow", attribution: "Rabbi Marcus Jastrow", text_categories: [] });
    expect(entries[0]!.content.senses!.length).toBeGreaterThan(0);
  });

  it("equals the recorded old answer of the same lookup in every field the reader reads", () => {
    const old = readFixture<LexiconEntryData[]>("genesis-1/words-bereshit.json");
    const now = entriesFromTm(read<TmWordsResponse>("words-bereshit-genesis-1-1.json"));
    expect(now.map(readPart)).toEqual(old.map(readPart));
    // and holds nothing else: no citations, neighbours or numbers of the stored entry
    for (const e of now) expect(Object.keys(e).filter((k) => !(ENTRY as readonly string[]).includes(k))).toEqual(["parent_lexicon_details"]);
  });

  it("gives the fields beside the body their old names (BDB: other headwords, ordinal, all cited)", () => {
    const answer = read<TmWordsResponse>("words-hametz.json");
    const entries = entriesFromTm(answer);
    const names = (key: keyof LexiconEntryData) => entries.filter((e) => e[key] !== undefined).length;
    expect(names("all_cited")).toBe(answer.entries.filter((e) => e.allCited !== undefined).length);
    expect(names("all_cited")).toBeGreaterThan(0);
    expect(names("ordinal")).toBeGreaterThan(0);
    expect(entries.some((e) => /BDB/.test(e.parent_lexicon))).toBe(true);
    // a field the entry does not store is not a key of the model
    expect(entries.every((e) => !("notes" in e) || typeof e.notes === "string")).toBe(true);
  });

  it("keeps the order of the answer: the entry a form marks as primary first", () => {
    const entries = entriesFromTm(read<TmWordsResponse>("words-amar.json"));
    expect(entries[0]).toMatchObject({ headword: "אמר ᴵ", parent_lexicon: "Klein Dictionary" });
    expect(entries.length).toBeGreaterThan(1);
  });

  it("a word with no entry is an empty list", () => {
    expect(entriesFromTm(read<TmWordsResponse>("words-none.json"))).toEqual([]);
  });
});

describe("looking a word up through the text model's API", () => {
  it("asks one request, with the segment the word was selected in, and none of the old API", async () => {
    const all = await makeQueryClient().fetchQuery(lexiconQueryOptions("בְּרֵאשִׁ֖ית", "Genesis 1:1"));
    expect(requests).toEqual(["/api/tm/words/בְּרֵאשִׁ֖ית?ref=Genesis+1:1"]);
    expect(all.map((e) => e.parent_lexicon)).toEqual(["BDB Augmented Strong", "Jastrow Dictionary", "BDB Dictionary"]);
    expect(entriesForCategories(all, ["Tanakh", "Torah"])).toHaveLength(3);
    expect(entriesForCategories(all, ["Talmud", "Bavli"]).map((e) => e.parent_lexicon)).toEqual(["Jastrow Dictionary", "BDB Dictionary"]);
  });

  it("a typed search sends no ref; the word is NFC", async () => {
    const all = await makeQueryClient().fetchQuery(lexiconQueryOptions("אבא".normalize("NFD")));
    expect(requests).toEqual(["/api/tm/words/אבא"]);
    expect(new Set(all.map((e) => e.parent_lexicon))).toContain("Jastrow Dictionary");
    // every HTML field is a string (normalizeEntry runs on this path too)
    for (const e of all) expect(typeof (e.content.definition ?? "")).toBe("string");
  });

  it("with the switch off the old endpoint is asked, as before", async () => {
    setTextModelApiForTest(false);
    // the old request is answered by its recorded fixture (test/msw/fixtures.ts), not by the 500 of beforeEach: nothing of
    // the text model's API is asked
    server.use(...fixtureHandlers);
    const all = await makeQueryClient().fetchQuery(lexiconQueryOptions("בְּרֵאשִׁ֖ית", "Genesis 1:1"));
    expect(requests).toEqual([]);
    expect(all.map(readPart)).toEqual(readFixture<LexiconEntryData[]>("genesis-1/words-bereshit.json").map(readPart));
  });
});
