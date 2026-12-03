import { createFileRoute } from "@tanstack/react-router";
import { ExperimentsPage } from "~/features/experiments/ExperimentsPage";
import { experimentsHead } from "~/features/experiments/experiments-head";

/**
 * /experiments: the reader experiments anyone may try (Django's catalogue, GET /api/experiments, asked from the browser: it depends
 * on who is signed in). New in this reader; Library host only (django-paths.ts LIBRARY_ONLY_PREFIXES).
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
export const Route = createFileRoute("/experiments/")({
  loader: ({ context }) => ({ lang: (context as { interfaceLang?: string }).interfaceLang === "hebrew" ? ("hebrew" as const) : ("english" as const) }),
  head: ({ loaderData }) => experimentsHead(loaderData?.lang ?? "english"),
  component: ExperimentsPage,
});
