/**
 * A random segment read from the text model's API (`GET /api/tm/random`; docs/text-data-model/new-apis.md in the repository
 * root, "Text"), used by `/random/link` (src/server/redirects.ts) instead of the Location of `/api/texts/random` when
 * {@link textModelApi} is on.
 *
 * The old endpoint answers with a redirect to `/api/texts/<ref>` whose path names the ref; this one answers the ref as data:
 * {@link randomPathFromTm} gives the same path the old Location yields (`/II%20Chronicles%2031:8`).
 *
 * @feature RTE-012 Random text URLs
 */
import { tmUrl } from "~/lib/api/tm";

/** `GET /api/tm/random`. */
export interface TmRandomResponse {
  /** A segment with text, in its normal form ("II Chronicles 31:8"). */
  ref: string;
  book: string;
  sections: string[];
}

/** The reader's path of the segment, escaped as Django's `iri_to_uri` escapes it in the old Location (a `?` or `#` too). */
export const randomPathFromTm = (answer: TmRandomResponse): string => `/${encodeURI(answer.ref).replace(/[?#]/g, encodeURIComponent)}`;

/** The path of a random segment, or null when the API cannot say (no answer, an error, no ref). */
export async function fetchTmRandomPath(fetcher: typeof fetch = fetch): Promise<string | null> {
  const r = await fetcher(tmUrl("random"));
  if (!r.ok) {
    await r.body?.cancel().catch(() => undefined);
    return null;
  }
  const answer = (await r.json()) as Partial<TmRandomResponse>;
  return typeof answer.ref === "string" && answer.ref ? randomPathFromTm(answer as TmRandomResponse) : null;
}
