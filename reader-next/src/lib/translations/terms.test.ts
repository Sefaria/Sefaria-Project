import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { resetServerTermsForTest, serverTerms, termsFromTm, type TmTerms } from "./terms";

/** The answer of `/api/tm/terms` recorded from Django on the Postgres text model (scripts/record-tm-book-fixtures.mjs). */
const recorded = JSON.parse(readFileSync(path.resolve(import.meta.dirname, "../../../fixtures/api-tm/book/terms.json"), "utf8")) as TmTerms;

let requests: string[] = [];
beforeEach(() => {
  requests = [];
  resetServerTermsForTest();
  server.use(
    http.get("*/api/tm/terms", ({ request }) => {
      requests.push(new URL(request.url).pathname);
      return HttpResponse.json(recorded);
    }),
    http.get("*/data.js", ({ request }) => {
      requests.push(new URL(request.url).pathname);
      return new HttpResponse('var DJANGO_DATA_VARS = {\n  terms: {"Exodus": {"en": "Exodus", "he": "ספר שמות"}},\n};');
    }),
  );
});
afterEach(() => {
  setTextModelApiForTest(undefined);
  resetServerTermsForTest();
});

// @feature LIB-021
describe("the terms dictionary from the text model", () => {
  it("gives each term its Hebrew name, as the page's lookup reads it", () => {
    const terms = termsFromTm(recorded);
    expect(terms["Exodus"]?.he).toBe("ספר שמות");
    expect(terms["Tanakh"]?.he).toBe('תנ"ך');
    expect(Object.keys(terms).length).toBeGreaterThan(1000);
  });

  it("asks /api/tm/terms once and shares the answer, and never fetches /data.js", async () => {
    setTextModelApiForTest(true);
    const first = await serverTerms(1000);
    const again = await serverTerms(2000);
    expect(first?.["Exodus"]?.he).toBe("ספר שמות");
    expect(again).toBe(first);
    expect(requests).toEqual(["/api/tm/terms"]);
  });

  it("with the switch off reads the terms line of /data.js, as before", async () => {
    const terms = await serverTerms(1000);
    expect(terms).toEqual({ Exodus: { en: "Exodus", he: "ספר שמות" } });
    expect(requests).toEqual(["/data.js"]);
  });

  it("a failure is not kept: the next request asks again", async () => {
    setTextModelApiForTest(true);
    server.use(http.get("*/api/tm/terms", () => HttpResponse.json({ error: "down", code: "error" }, { status: 500 })));
    expect(await serverTerms(1000)).toBeNull();
    server.resetHandlers();
    server.use(http.get("*/api/tm/terms", () => HttpResponse.json(recorded)));
    expect((await serverTerms(1001))?.["Exodus"]?.he).toBe("ספר שמות");
  });
});
