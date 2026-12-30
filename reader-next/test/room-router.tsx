import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, waitFor } from "@testing-library/react";
import { Outlet, RouterProvider, createBrowserHistory, createRootRouteWithContext, createRoute, createRouter } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { parseSearch, stringifySearch } from "~/lib/reader/search-serializer";

/** Test helper: the room the navigation tests are in. */
export const ROOM = "social.room.abcdefgh";

/**
 * Test helper: `page` on the app's own kind of router (its query strings, the browser's history) at `href`, so a test reads where a
 * navigation went from the address bar. `frame` wraps every page (the shell).
 */
export async function showAt(href: string, page: ReactNode, opts: { qc?: QueryClient; frame?: (outlet: ReactNode) => ReactNode } = {}) {
  window.history.replaceState(null, "", href);
  const qc = opts.qc ?? new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const root = createRootRouteWithContext<{ diaspora: boolean }>()({ component: () => (opts.frame ? opts.frame(<Outlet />) : <Outlet />) });
  const splat = createRoute({ getParentRoute: () => root, path: "$", component: () => page });
  const router = createRouter({ routeTree: root.addChildren([splat]), history: createBrowserHistory(), context: { diaspora: true }, parseSearch, stringifySearch, trailingSlash: "preserve" });
  const view = render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
  await waitFor(() => {
    if (router.state.status !== "idle") throw new Error("the router is still loading");
  });
  return { router, view, qc };
}

/** Test helper: the path and the room of the address bar, once `act`ed navigation has settled. */
export async function addressAfter(move: () => unknown): Promise<{ path: string; ctx: string | null; search: URLSearchParams }> {
  await act(async () => {
    await move();
    await new Promise((r) => setTimeout(r, 0));
  });
  const search = new URLSearchParams(window.location.search);
  return { path: decodeURIComponent(window.location.pathname), ctx: search.get("ctx"), search };
}
