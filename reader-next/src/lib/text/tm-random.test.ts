import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { randomLinkRedirect } from "~/server/redirects";
import { fetchTmRandomPath, randomPathFromTm, type TmRandomResponse } from "./tm-random";

/** An answer of `/api/tm/random` recorded from Django on the Postgres text model (scripts/record-tm-text-pages.mjs). */
const recorded = JSON.parse(readFileSync(path.resolve(import.meta.dirname, "../../../fixtures/api-tm/text/random.json"), "utf8")) as TmRandomResponse;

const serving = (asked: string[], answer: () => Response) =>
  (async (url: string) => {
    asked.push(String(url));
    return answer();
  }) as unknown as typeof fetch;

afterEach(() => setTextModelApiForTest(undefined));

// @feature RTE-012
describe("a random segment from the text model's API", () => {
  it("is the path the old Location gave: the normal ref, escaped as Django's iri_to_uri", () => {
    expect(randomPathFromTm({ ref: "II Chronicles 31:8", book: "II Chronicles", sections: ["31", "8"] })).toBe("/II%20Chronicles%2031:8");
    expect(randomPathFromTm({ ref: "Pesach Haggadah, Kadesh 1", book: "Pesach Haggadah", sections: ["1"] })).toBe("/Pesach%20Haggadah,%20Kadesh%201");
    // a ? or # is never the start of a query or fragment
    expect(randomPathFromTm({ ref: "What? 1", book: "x", sections: ["1"] })).toBe("/What%3F%201");
    expect(recorded.ref.length).toBeGreaterThan(0);
    expect(randomPathFromTm(recorded)).toBe(`/${encodeURI(recorded.ref)}`);
    expect(recorded.sections.length).toBeGreaterThan(0);
  });

  it("/random/link asks it once and redirects to the segment", async () => {
    setTextModelApiForTest(true);
    const asked: string[] = [];
    const r = (await randomLinkRedirect("/random/link", "GET", serving(asked, () => Response.json(recorded)))) as Response;
    expect(asked).toEqual(["https://www.sefaria.org/api/tm/random"]);
    expect([r.status, r.headers.get("location"), r.headers.get("cache-control")]).toEqual([302, randomPathFromTm(recorded), "private, no-store"]);
  });

  it("an error or an answer with no ref leaves it to Django", async () => {
    setTextModelApiForTest(true);
    const asked: string[] = [];
    expect(await randomLinkRedirect("/random/link", "GET", serving(asked, () => Response.json({ error: "x", code: "not_found" }, { status: 404 })))).toBe("fallback");
    expect(await randomLinkRedirect("/random/link", "GET", serving(asked, () => Response.json({})))).toBe("fallback");
    expect(await fetchTmRandomPath(serving(asked, () => new Response("", { status: 502 })))).toBeNull();
  });

  it("with the switch off the old redirect is asked, as before", async () => {
    setTextModelApiForTest(false);
    const asked: string[] = [];
    const old = serving(asked, () => new Response(null, { status: 302, headers: { location: "/api/texts/II%20Chronicles%2031:8?commentary=0&context=0" } }));
    expect(((await randomLinkRedirect("/random/link", "GET", old)) as Response).headers.get("location")).toBe("/II%20Chronicles%2031:8");
    expect(asked).toEqual(["https://www.sefaria.org/api/texts/random"]);
  });
});
