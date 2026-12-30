import { createFileRoute, redirect } from "@tanstack/react-router";
import { keepSocialCtx } from "~/lib/reader/ctx";

/**
 * `/`: the library's home is Browse the Library, as on sefaria.org (VERIFIED 2026-10-29: `/` answers 302 → /texts, dropping any query;
 * the Social context the reader is in is kept).
 *
 * @feature LIB-001 Browse the Library category grid
 */
export const Route = createFileRoute("/")({
  beforeLoad: ({ location }) => {
    throw redirect({ href: keepSocialCtx("/texts", location.searchStr ?? ""), statusCode: 302 });
  },
});
