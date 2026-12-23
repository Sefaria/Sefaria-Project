import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { readFixture } from "../../../test/msw/fixtures";
import { setTextModelApiForTest } from "~/lib/api/tm";
import type { TocNode } from "~/lib/catalog/toc";
import { buildTranslationsPage, fetchTranslations } from "./translations-page";
import { translationsFromTm, type TmTranslationsResponse } from "./tm-translations";

/** Answers of `/api/tm/translations/<lang>` recorded from Django on the Postgres text model (scripts/record-tm-text-pages.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/text");
const read = <T>(file: string): T => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as T;
const recorded = read<Record<string, string>>("requests-pages.json");
const tree = readFixture<TocNode[]>("_toc/toc.json");

let requests: string[] = [];
beforeEach(() => {
  requests = [];
  setTextModelApiForTest(true);
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      requests.push(url.pathname + url.search);
      const file = recorded[url.pathname + url.search];
      return file ? HttpResponse.json(read(file)) : HttpResponse.json({ error: `not recorded: ${url.pathname}`, code: "not_found" }, { status: 404 });
    }),
    http.get(/\/api\/texts\/translations\//, ({ request }) => {
      requests.push(`OLD ${new URL(request.url).pathname}`);
      return HttpResponse.json({});
    }),
  );
});
afterEach(() => setTextModelApiForTest(undefined));

const items = (answer: TmTranslationsResponse) => Object.values(answer.corpora).flatMap((c) => Object.values(c).flat());

// @feature LIB-020 @feature LIB-021
describe("the translations of a language from the text model's API", () => {
  it("are the old answer's shape: corpus → category → texts, each with its title, link and the first number of its order", () => {
    const answer = read<TmTranslationsResponse>("translations-de.json");
    const raw = translationsFromTm(answer);
    expect(Object.keys(raw)).toEqual(Object.keys(answer.corpora));
    for (const [corpus, categories] of Object.entries(answer.corpora))
      for (const [category, texts] of Object.entries(categories))
        expect(raw[corpus]![category]).toEqual(texts.map((t) => ({ title: t.title, url: t.url, ...(t.order === undefined ? {} : { order: [t.order] }) })));
    // a German text links to the reader at its first section in its German version, side by side
    for (const t of items(answer)) expect(t.url).toMatch(/^\/[^?]+\?ven=german%7C.+&lang=bi$/);
    for (const t of items(answer)) expect(Object.keys(t).every((k) => ["title", "url", "order"].includes(k))).toBe(true);
  });

  it("in English a commentator's commentaries are one link, to its category page", () => {
    const answer = read<TmTranslationsResponse>("translations-en.json");
    const bundled = items(answer).filter((t) => t.url.startsWith("/texts/"));
    expect(bundled.length).toBeGreaterThan(0);
    expect(bundled.map((t) => t.title)).toContain("Rashi");
    expect(new Set(bundled.map((t) => t.title)).size).toBeGreaterThan(1);
  });

  it("builds the page with the catalog as the old answer does", () => {
    const model = buildTranslationsPage(tree, translationsFromTm(read<TmTranslationsResponse>("translations-en.json")), "en", null);
    const tanakh = model.sections.find((s) => s.corpus.en === "Tanakh")!;
    expect(tanakh.groups.map((g) => g.category.en)).toContain("Torah");
    const torah = tanakh.groups.find((g) => g.category.en === "Torah")!;
    // the books in the order of their index (`order`), as the old page sorted them (here: the books complete in English)
    const torahOrder = ["Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy"];
    const titles = torah.items.map((i) => i.title.en);
    expect(titles[0]).toBe("Genesis");
    expect(titles).toEqual([...titles].sort((a, b) => torahOrder.indexOf(a) - torahOrder.indexOf(b)));
    expect(torah.items[0]!.title.he).toBe("בראשית");
    const yi = buildTranslationsPage(tree, translationsFromTm(read<TmTranslationsResponse>("translations-yi.json")), "yi", null);
    expect(yi.sections.length).toBeGreaterThan(0);
  });

  it("is one request of the text model's API, none of the old one", async () => {
    const raw = await fetchTranslations("de");
    expect(requests).toEqual(["/api/tm/translations/de"]);
    expect(raw).toEqual(translationsFromTm(read<TmTranslationsResponse>("translations-de.json")));
  });

  it("with the switch off the old endpoint is asked, as before", async () => {
    setTextModelApiForTest(false);
    await fetchTranslations("de");
    expect(requests).toEqual(["OLD /api/texts/translations/de"]);
  });
});
