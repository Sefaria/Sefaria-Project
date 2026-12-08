/**
 * The try-link: `exp=<slug>` on any reader address (`/Genesis.1?exp=sample_reading_time`). A link never enters an experiment by
 * itself: the reader shows a confirmation sheet first (src/features/experiments/ExperimentProvider.tsx). It is a reserved parameter
 * (src/lib/reader/reserved-params.ts): kept through the reader's own rewrites until resolved, left out of canonical and share links.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { rawReservedOf, withoutReserved } from "~/lib/reader/reserved-params";
import { parseSlug } from "./slug";

export const EXPERIMENT_PARAM = "exp";

/**
 * What an address asks of the experiments: nothing (no `exp`, or an empty one), a well-formed slug, or a malformed value (shown a
 * notice and removed).
 */
export type TryLink = { kind: "none" } | { kind: "slug"; slug: string } | { kind: "malformed" };

export function tryLinkOf(search: string): TryLink {
  const raw = rawReservedOf(search, "exp");
  if (raw === null || raw === "") return { kind: "none" };
  const slug = parseSlug(raw);
  return slug ? { kind: "slug", slug } : { kind: "malformed" };
}

/** The address without `exp`; every other byte kept. */
export const withoutTryLink = (href: string): string => withoutReserved(href, ["exp"]);
