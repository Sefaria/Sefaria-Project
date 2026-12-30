/**
 * Interactive pages (Claude assets) on a passage, for the sidebar: one request per section, `GET {assets api}/ref/<section>`. The
 * API is Sefaria Social's (Social spec 062 AC-004) or, with PUBLIC_ASSETS_SOURCE=sefaria, Sefaria's; both answer alike. Only published assets of verified authors come
 * back (owner decision D6). Never waited for: a short timeout, and any failure is simply none (the findings row's pattern).
 *
 * @feature CON-075 Interactive pages on a passage
 */
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { PUBLIC_CONFIG } from "~/lib/config";

const assetSchema = z.object({
  id: z.string().min(1),
  title: z.string(),
  description: z.string().nullish(),
  author: z.object({ name: z.string(), profileId: z.union([z.string(), z.number()]).nullish(), verified: z.boolean().nullish() }).nullish(),
  anchorRefs: z.array(z.string()),
  refs: z.array(z.string()).default([]),
  versionId: z.string().nullish(),
  contentUrl: z.string().nullish(),
});
const answerSchema = z.object({ ref: z.string().optional(), assets: z.array(assetSchema) });
export type PassageAsset = z.infer<typeof assetSchema>;

/** How long the sidebar waits for the API before showing nothing. */
export const ASSETS_TIMEOUT_MS = 4000;

/** The address of the assets API, if this deployment has one: `<it>/<id>` is an asset, `<it>/ref/<ref>` a passage's assets. */
export function assetsApi(): string | undefined {
  if (PUBLIC_CONFIG.assetsSource === "sefaria") return `${PUBLIC_CONFIG.apiOrigin}/api/assets`;
  const social = PUBLIC_CONFIG.social?.apiOrigin;
  return social ? `${social}/api/v1/claude-assets` : undefined;
}

export async function fetchPassageAssets(sectionRef: string, signal?: AbortSignal): Promise<PassageAsset[]> {
  const api = assetsApi();
  if (!api) return [];
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), ASSETS_TIMEOUT_MS);
  signal?.addEventListener("abort", () => ctl.abort());
  try {
    const res = await fetch(`${api}/ref/${encodeURIComponent(sectionRef)}`, { signal: ctl.signal, headers: { accept: "application/json" } });
    if (!res.ok) return [];
    const parsed = answerSchema.safeParse(await res.json());
    return parsed.success ? parsed.data.assets : [];
  } catch {
    return [];
  } finally {
    clearTimeout(timer);
  }
}

export const assetsQueryOptions = (sectionRef: string) =>
  queryOptions({
    queryKey: ["claude-assets", "ref", sectionRef] as const,
    queryFn: ({ signal }) => fetchPassageAssets(sectionRef, signal),
    staleTime: 60_000,
    retry: false,
  });

/** The assets that cover any of the selected segments (all of the section's when nothing is selected). */
export function assetsForRefs(assets: readonly PassageAsset[] | undefined, segmentRefs: readonly string[]): PassageAsset[] {
  if (!assets?.length) return [];
  const wanted = new Set(segmentRefs);
  return assets.filter((a) => a.anchorRefs.some((r) => wanted.has(r)));
}
