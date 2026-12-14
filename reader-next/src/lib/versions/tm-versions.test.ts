import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { normaliseRequestKey } from "../../../test/msw/fixtures";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { versionsQueryOptions } from "./book-versions";
import { allTranslationsQueryOptions, bucketTranslations, previewHtml } from "./translations";

/** Answers of `/api/tm/versions/...` recorded from Django on the Postgres text model (scripts/record-tm-text-fixtures.mjs). */
const ROOT = path.resolve(import.meta.dirname, "../../../fixtures/api-tm/text");
const read = <T>(file: string): T => JSON.parse(readFileSync(path.join(ROOT, file), "utf8")) as T;
const recorded = new Map(Object.entries(read<Record<string, string>>("requests.json")).map(([k, v]) => [normaliseRequestKey(k), v]));

let requests: string[] = [];

beforeEach(() => {
  requests = [];
  setTextModelApiForTest(true);
  server.use(
    http.get("https://www.sefaria.org/api/tm/*", ({ request }) => {
      const url = new URL(request.url);
      requests.push(decodeURIComponent(url.pathname) + url.search);
      const file = recorded.get(normaliseRequestKey(url.pathname + url.search));
      return file ? HttpResponse.json(read(file)) : HttpResponse.json({ error: "no fixture", code: "not_found" }, { status: 404 });
    }),
  );
});
afterEach(() => setTextModelApiForTest(undefined));

// @feature VER-009 @feature VER-010
describe("versions through the text model's API", () => {
  it("lists the versions with text at a verse: metadata only", async () => {
    const versions = await makeQueryClient().fetchQuery(versionsQueryOptions("Genesis 1:1"));
    expect(requests).toEqual(["/api/tm/versions/Genesis_1:1"]);
    expect(versions.length).toBeGreaterThan(10);
    expect(versions.some((v) => v.isPrimary && v.languageFamilyName === "hebrew")).toBe(true);
    expect(versions.every((v) => typeof v.versionTitle === "string" && typeof v.language === "string" && !("key" in v) && !("text" in v))).toBe(true);
  });

  it("lists a book's versions", async () => {
    const versions = await makeQueryClient().fetchQuery(versionsQueryOptions("Berakhot"));
    expect(requests).toEqual(["/api/tm/versions/Berakhot"]);
    expect(versions.map((v) => v.versionTitle)).toContain("William Davidson Edition - English");
  });

  it("lists every translation of a verse with its text, for the Translations sidebar", async () => {
    const all = await makeQueryClient().fetchQuery(allTranslationsQueryOptions("Genesis 1:1"));
    expect(requests).toEqual(["/api/tm/versions/Genesis_1:1?role=translation&text=1"]);
    expect(all.every((v) => !v.isSource && !("key" in v))).toBe(true);
    const buckets = bucketTranslations(all);
    expect(buckets.en!.length).toBeGreaterThan(5);
    expect(previewHtml(buckets.en![0]!.text)).toMatch(/\S/);
  });
});
