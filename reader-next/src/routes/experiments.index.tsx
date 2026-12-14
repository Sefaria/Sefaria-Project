import { createFileRoute } from "@tanstack/react-router";
import { ExperimentsPage } from "~/features/experiments/ExperimentsPage";
import { experimentsHead } from "~/features/experiments/experiments-head";
import { parseSlug } from "~/lib/experiments/slug";
import { SORTS, type Sort } from "~/lib/experiments/sort";

/**
 * /experiments: the reader experiments anyone may try (Django's catalogue, GET /api/experiments, asked from the browser: it depends
 * on who is signed in). New in this reader; Library host only (django-paths.ts LIBRARY_ONLY_PREFIXES).
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
export const Route = createFileRoute("/experiments/")({
  // ?sort=loved | newest (the leaderboard's tab); trending is the default and has no parameter
  // ?vote=<slug>: a vote to cast on return from sign-up (ExperimentsPage)
  validateSearch: (raw: Record<string, unknown>): { sort?: Sort; vote?: string } => {
    const vote = parseSlug(raw.vote);
    return {
      ...(raw.sort !== "trending" && SORTS.includes(raw.sort as Sort) ? { sort: raw.sort as Sort } : {}),
      ...(vote ? { vote } : {}),
    };
  },
  loader: ({ context }) => ({
    lang: (context as { interfaceLang?: string }).interfaceLang === "hebrew" ? ("hebrew" as const) : ("english" as const),
  }),
  head: ({ loaderData }) => experimentsHead(loaderData?.lang ?? "english"),
  component: ExperimentsPage,
});
