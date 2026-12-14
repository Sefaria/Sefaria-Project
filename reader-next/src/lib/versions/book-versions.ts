import { queryOptions } from "@tanstack/react-query";
import { text } from "@vendor/sefaria-toolkit/client/runtime";
import { getSefariaClient, unwrap } from "~/lib/api/client";
import { textModelApi, tmGet, tmRef } from "~/lib/api/tm";
import { withPolicy } from "~/lib/cache/query-options";
import type { VersionMeta } from "~/lib/text/model";

/** A version as `/api/tm/versions/<ref>` lists it: the metadata plus `key` (`<language family>|<version title>`), and its text when asked. */
export type TmListedVersion = VersionMeta & { key: string; text?: string[] };

/** The same list from the text model's API (`/api/tm/versions/<ref>`, text_model/api/text.py): the metadata the reader reads, no text. */
export async function fetchVersionsFromTextModel(ref: string, signal?: AbortSignal): Promise<VersionMeta[]> {
  const body = await tmGet<{ versions: TmListedVersion[] }>(`versions/${tmRef(ref)}`, {}, { signal });
  return body.versions.map(({ key: _key, ...meta }) => meta);
}

/**
 * The versions that have text for a ref (`/api/texts/versions/<ref>`): for a book title, every version of the
 * book (what the download form offers); for a verse, only those that cover it (what the Translations count shows:
 * Berakhot 2a:1 has 5 translations although the amud has 6).
 */
export const versionsQueryOptions = (ref: string) =>
  queryOptions<VersionMeta[]>({
    ...withPolicy("catalog", {
      queryKey: ["versions", ref] as const,
      queryFn: async ({ signal }: { signal: AbortSignal }): Promise<VersionMeta[]> => {
        if (textModelApi()) return fetchVersionsFromTextModel(ref, signal);
        const r = await text.getTextVersions({ client: getSefariaClient(), path: { tref: ref }, signal });
        const body = unwrap(r, `Versions of ${ref}`) as unknown;
        return Array.isArray(body) ? (body as VersionMeta[]) : Object.values(body as Record<string, VersionMeta[]>).flat();
      },
    }),
  });

/** Kept for the About box's download form, which asks for the whole book. */
export const bookVersionsQueryOptions = versionsQueryOptions;
