/**
 * The /social routes (src/routes/social.index.tsx, social.$.tsx): the social surface's own pages. With the `social` lab on, the
 * server renders the shell with an empty, sized page mount and the surface mounts into it in the browser (SurfaceMount.tsx); every
 * path under /social is the surface's, which renders its own not-found page for one it does not know. Opening a /social link turns
 * the lab on for that browser (shell/social-optin.ts), so a link opens for anyone, whatever the deployment's default. Only remote
 * config's `feature.reader.labs.social` false (the kill switch) makes /social the reader's not-found page, as any address nobody has.
 *
 * @feature SHL-076 Social lab and /social routes
 */
import { notFound } from "@tanstack/react-router";
import type { QueryClient } from "@tanstack/react-query";
import { PUBLIC_CONFIG } from "~/lib/config";
import { labEnabled } from "~/lib/labs";
import { remoteConfigQueryOptions } from "~/lib/shell/remote-config";
import { optInToSocialLab } from "~/features/shell/social-optin";

/**
 * The visit opts this browser in to the lab; the remote config can still say no (the root loads it too; awaited here so the server and
 * the client agree). The opt-in goes in the query cache at once (on the server it is dehydrated into the page), so the shell's social
 * pieces are on from this page's first render; the page sets the cookie that keeps it (SurfaceMount.tsx SurfacePage).
 */
export async function socialLoader({ context }: { context: { queryClient: QueryClient } }): Promise<{ lab: true }> {
  const remote = await context.queryClient.ensureQueryData(remoteConfigQueryOptions()).catch(() => undefined);
  if (!labEnabled("social", remote, PUBLIC_CONFIG.labs, ["social"])) throw notFound();
  optInToSocialLab(context.queryClient);
  return { lab: true };
}
