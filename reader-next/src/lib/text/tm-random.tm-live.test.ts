// @vitest-environment node
/**
 * `/random/link` against a live Django on the Postgres text model, through the old redirect (`/api/texts/random`) and through
 * `/api/tm/random` (docs/text-data-model/new-apis.md, rule 9). A random answer cannot be compared with another one: what is
 * compared is the kind of answer. Both paths redirect to a path of the same form (the normal ref, escaped as Django's iri_to_uri),
 * naming a segment of the library that has text. Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/text/tm-random.tm-live.test.ts
 */
import { get } from "node:http";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { randomLinkRedirect } from "~/server/redirects";

const LIVE = process.env.TM_LIVE;
const TRIES = 8;

/**
 * The old request as the server makes it (`redirect: "manual"`), answered by node:http: through msw's passthrough a fetch with
 * `redirect: "manual"` never settles in this test runner, so the old redirect is read here and handed to randomLinkRedirect.
 */
const manualFetch = (async (url: string) =>
  new Promise<Response>((resolve, reject) => {
    get(String(url), (res) => {
      res.resume();
      const headers = new Headers();
      if (res.headers.location) headers.set("location", res.headers.location);
      resolve(new Response(null, { status: res.statusCode ?? 500, headers }));
    }).on("error", reject);
  })) as unknown as typeof fetch;

interface Name {
  is_ref?: boolean;
  is_segment?: boolean;
  ref?: string;
}

/** The segment a redirect names, checked: a segment ref in normal form, with text in some version. */
async function segmentOf(r: Response | null | "fallback"): Promise<string> {
  expect(r).toBeInstanceOf(Response);
  const location = (r as Response).headers.get("location")!;
  expect((r as Response).status).toBe(302);
  const ref = decodeURI(location.slice(1));
  // the path is the ref escaped as iri_to_uri escapes it (encodeURI, for the refs of the library)
  expect(location).toBe(`/${encodeURI(ref)}`);
  const name = (await (await fetch(`${LIVE}/api/name/${encodeURIComponent(ref)}?ref_only=1&limit=0`)).json()) as Name;
  expect(name, ref).toMatchObject({ is_ref: true, is_segment: true, ref });
  const passage = (await (await fetch(`${LIVE}/api/tm/passage/${encodeURIComponent(ref.replace(/ /g, "_"))}?spans=0`)).json()) as { empty?: boolean; segments?: unknown[] };
  expect(passage.empty, ref).toBeUndefined();
  expect(passage.segments?.length, ref).toBeGreaterThan(0);
  return ref;
}

describe.skipIf(!LIVE)("/random/link: /api/tm/random against /api/texts/random", () => {
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));
  afterEach(() => setTextModelApiForTest(undefined));

  it(`${TRIES} redirects each way name segments with text, in the same form`, async () => {
    const old: string[] = [];
    const now: string[] = [];
    for (let i = 0; i < TRIES; i++) {
      setTextModelApiForTest(false);
      old.push(await segmentOf(await randomLinkRedirect("/random/link", "GET", manualFetch)));
      setTextModelApiForTest(true);
      now.push(await segmentOf(await randomLinkRedirect("/random/link", "GET")));
    }
    // random: many books (a book is picked first, then a segment of it, on both paths)
    expect(new Set(now).size).toBeGreaterThan(TRIES / 2);
    expect(new Set(old).size).toBeGreaterThan(TRIES / 2);
  }, 300_000);
});
