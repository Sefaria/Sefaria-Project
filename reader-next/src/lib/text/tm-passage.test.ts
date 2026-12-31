import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { normaliseRequestKey } from "../../../test/msw/fixtures";
import { SefariaApiError } from "~/lib/api/client";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { resetPersisters } from "~/lib/cache/persisters";
import { RefIndex } from "~/lib/cache/ref-index";
import { fetchPassage, loadReaderPassage, passageUrl, textQueryOptions } from "./queries";
import { emptyAnswerOf, passageFromTm, type TmEmptyPassage, type TmPassage } from "./tm-passage";

/** Answers of `/api/tm/passage/...` recorded from Django on the Postgres text model (scripts/record-tm-text-fixtures.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/text");
const read = <T>(file: string): T => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as T;
const recorded = new Map(Object.entries(read<Record<string, string>>("requests.json")).map(([k, v]) => [normaliseRequestKey(k), v]));

let requests: string[] = [];
let fullUrls: string[] = [];

beforeEach(() => {
  globalThis.indexedDB = new IDBFactory();
  resetPersisters();
  requests = [];
  fullUrls = [];
  setTextModelApiForTest(true);
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      requests.push(decodeURIComponent(url.pathname));
      fullUrls.push(request.url);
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

// @feature TXD-010 @feature TXD-043
describe("the passage answer of the text model's API as the reader's model", () => {
  it("lists every segment with its ref, its address, its section and the HTML of both sides", () => {
    const p = passageFromTm(read<TmPassage>("passage-genesis-1.json"));
    expect(p.ref).toBe("Genesis 1");
    expect(p.segments).toHaveLength(31);
    expect(p.segments[2]).toMatchObject({ ref: "Genesis 1:3", address: ["1", "3"], sectionRef: "Genesis 1" });
    expect(p.segments[2]!.primary).toMatch(/^[\u0591-\u05ea\u05be \u05c3]+$/);
    expect(p.segments[2]!.translation).toMatch(/light/i);
    expect(p.sectionRefs).toEqual(["Genesis 1"]);
    expect(p.next).toBe("Genesis 2");
    expect(p.prev).toBeNull();
    expect(p.firstAvailableSectionRef).toBe("Genesis 1");
  });

  it("keeps the book's shape and gives the corpus, so no index request is needed for it", () => {
    const p = passageFromTm(read<TmPassage>("passage-genesis-1.json"));
    expect(p).toMatchObject({ book: "Genesis", indexTitle: "Genesis", textDepth: 2, addressTypes: ["Perek", "Pasuk"], sectionNames: ["Chapter", "Verse"], isComplex: false, primaryCategory: "Tanakh" });
    expect(p.categories).toEqual(["Tanakh", "Torah"]);
    expect(p.corpus).toBe("Tanakh");
  });

  it("names the two versions shown and those available, without the API's `key`", () => {
    const p = passageFromTm(read<TmPassage>("passage-genesis-1.json"));
    expect(p.primaryVersion).toMatchObject({ isPrimary: true, languageFamilyName: "hebrew", direction: "rtl" });
    expect(p.translationVersion).toMatchObject({ isSource: false, languageFamilyName: "english" });
    expect(p.availableVersions.length).toBeGreaterThan(10);
    expect(p.primaryVersion).not.toHaveProperty("key");
    expect(p.availableVersions.every((v) => !("key" in v))).toBe(true);
  });

  it("carries the parasha marker on the segment it starts at", () => {
    const p = passageFromTm(read<TmPassage>("passage-genesis-1.json"));
    expect(p.segments[0]!.alt).toMatchObject({ en: ["Bereshit"], whole: true, aliyah_en: "First" });
    expect(p.segments.filter((s) => s.alt).length).toBeGreaterThan(0);
  });

  it("numbers a section that continues its predecessor's count from the server's addresses (Zohar)", () => {
    const p = passageFromTm(read<TmPassage>("passage-zohar-bereshit-2.json"));
    expect(Number(p.segments[0]!.address.at(-1))).toBeGreaterThan(1);
    expect(p.segments[0]!.ref).toBe(`Zohar, Bereshit ${p.segments[0]!.address.join(":")}`);
  });

  it("gives a complex text's node its own title in every ref", () => {
    const p = passageFromTm(read<TmPassage>("passage-pesach-haggadah-kadesh.json"));
    expect(p.isComplex).toBe(true);
    expect(p.segments[1]).toMatchObject({ ref: "Pesach Haggadah, Kadesh 2", address: ["2"], sectionRef: "Pesach Haggadah, Kadesh" });
  });

  it("throws the 'no text' error for an empty address, with the answer as its payload", () => {
    const answer = read<TmEmptyPassage>("passage-rashi-on-genesis-1-3.json");
    expect(answer.empty).toBe(true);
    let thrown: unknown;
    try {
      passageFromTm(answer);
    } catch (e) {
      thrown = e;
    }
    expect(thrown).toBeInstanceOf(SefariaApiError);
    expect((thrown as SefariaApiError).status).toBe(404);
    expect((thrown as SefariaApiError).message).toMatch(/We have no text/);
    expect(emptyAnswerOf(thrown)).toMatchObject({ ref: "Rashi on Genesis 1:3", next: "Rashi on Genesis 1:4" });
    expect(emptyAnswerOf(new SefariaApiError("Text x: HTTP 404", 404, { error: "no" }))).toBeUndefined();
  });
});

// @feature TXD-003
describe("opening a text through the text model's API: one request", () => {
  it("asks the passage endpoint, with the versions named as the reader's URLs name them", async () => {
    const p = await fetchPassage("Genesis 1", { translation: "english|The Koren Jerusalem Bible" });
    expect(requests).toEqual(["/api/tm/passage/Genesis_1"]);
    expect(new URL(fullUrls[0]!).searchParams.get("translation")).toBe("english|The Koren Jerusalem Bible");
    expect(p.translationVersion?.versionTitle).toBe("The Koren Jerusalem Bible");
  });

  it("preloads the very URL it fetches", async () => {
    await fetchPassage("Genesis 1", { translation: "english|The Koren Jerusalem Bible" });
    expect(passageUrl("Genesis 1", { translation: "english|The Koren Jerusalem Bible" })).toBe(fullUrls[0]);
    await fetchPassage("Genesis 2", {});
    expect(passageUrl("Genesis 2")).toBe(fullUrls[1]);
  });

  it("opens a book at its first section with one request, and remembers where it opens", async () => {
    const qc = makeQueryClient();
    const idx = new RefIndex();
    const opened = await loadReaderPassage(qc, idx, "Genesis");
    expect(requests).toEqual(["/api/tm/passage/Genesis"]);
    expect(opened.canonicalRef).toBe("Genesis 1");
    expect(opened.sections.map((s) => s.ref)).toEqual(["Genesis 1"]);
    // the section it opened is cached under its own ref too
    expect(qc.getQueryData(textQueryOptions("Genesis 1", {}).queryKey)).toBeDefined();
  });

  it("opens a complex text's node at its first section without asking /api/ref", async () => {
    const opened = await loadReaderPassage(makeQueryClient(), new RefIndex(), "Arukh HaShulchan, Orach Chaim");
    expect(requests).toEqual(["/api/tm/passage/Arukh_HaShulchan,_Orach_Chaim"]);
    expect(opened.canonicalRef).toBe("Arukh HaShulchan, Orach Chaim 1");
  });

  it("opens the next section with text for an address that has none: the empty answer names it (no /api/texts request)", async () => {
    const opened = await loadReaderPassage(makeQueryClient(), new RefIndex(), "Rashi on Genesis 1:3");
    expect(requests).toEqual(["/api/tm/passage/Rashi_on_Genesis_1:3", "/api/tm/passage/Rashi_on_Genesis_1:4"]);
    expect(opened.canonicalRef).toBe("Rashi on Genesis 1:4");
  });

  it("opens the next chapter for a verse past the end of its chapter", async () => {
    const opened = await loadReaderPassage(makeQueryClient(), new RefIndex(), "Genesis 1:35");
    expect(requests).toEqual(["/api/tm/passage/Genesis_1:35", "/api/tm/passage/Genesis_2"]);
    expect(opened.canonicalRef).toBe("Genesis 2");
  });

  it("shows a daf without its amud as its two amudim", async () => {
    const opened = await loadReaderPassage(makeQueryClient(), new RefIndex(), "Berakhot 2");
    expect(opened.canonicalRef).toBe("Berakhot 2a-2b");
    expect(opened.sections.map((s) => s.ref)).toEqual(["Berakhot 2a", "Berakhot 2b"]);
    expect(requests.filter((r) => r.startsWith("OLD"))).toEqual([]);
  });

  it("answers 'no such text' for an address the library does not know", async () => {
    await expect(loadReaderPassage(makeQueryClient(), new RefIndex(), "Genesis 51")).rejects.toMatchObject({ status: 404 });
    expect(requests).toEqual(["/api/tm/passage/Genesis_51"]);
  });
});
