/**
 * The app's own navigations: every place that sends the reader to another of this client's pages by calling the router (the header
 * search, a tab, a filter, "Take me there") goes through navigateInApp, as every link goes through RouterLink. Inside Sefaria Social
 * the reader then stays inside it, in a live room in the session (spec 066): the reserved `ctx` is carried to the new address
 * (lib/reader/ctx.ts). Calling the router directly drops it, and the person is out of the room.
 *
 * Not for a surface's own navigation (lib/surfaces/host.ts), which must be able to leave: leaving a room is going to an address
 * without its context.
 *
 * @feature SHL-079 A text beside the social page
 */
import { keepSocialCtx, socialCtx, withSocialCtx } from "~/lib/reader/ctx";

/** What navigateInApp needs of TanStack's router (tests pass a fake). */
export interface InAppRouter {
  history: { location: { search: string } };
  navigate: (opts: never) => unknown;
}

export interface InAppDestination {
  /** A whole address ("/Genesis.1?lang=bi"), or `to` and `search`. */
  href?: string;
  to?: string;
  search?: Record<string, string>;
  replace?: boolean;
  resetScroll?: boolean;
  state?: unknown;
}

/** Go to one of this client's pages, keeping the Social context the reader is in now. */
export function navigateInApp(router: InAppRouter, dest: InAppDestination): void {
  const here = router.history.location.search;
  if (dest.href !== undefined) return void router.navigate({ ...dest, href: keepSocialCtx(dest.href, here) } as never);
  const search = withSocialCtx(dest.to ?? "", dest.search, socialCtx(here));
  void router.navigate({ ...dest, ...(search ? { search } : {}) } as never);
}

/**
 * Load a page this client does not serve. Inside Social (a live room, a text beside its page) a full page load would end the session:
 * the page opens in a new tab (spec 066).
 */
export function loadPage(href: string, opts: { replace?: boolean } = {}): void {
  if (socialCtx(window.location.search)) window.open(href, "_blank", "noopener");
  else if (opts.replace) window.location.replace(href);
  else window.location.assign(href);
}
