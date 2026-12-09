import { Link as TanstackLink, useLocation, useNavigate } from "@tanstack/react-router";
import { forwardRef, type MouseEvent } from "react";
import { PUBLIC_CONFIG } from "~/lib/config";
import { CTX_PARAM, ctxOf } from "~/lib/reader/ctx";
import { browserHost, leavesClient } from "~/lib/routing/django-paths";
import type { LinkProps } from "~/lib/ui-link";

/**
 * Must a plain click on this internal href load the page from the server rather than navigate in the app? When the path is one this
 * client does not serve on the current host: Django's pages, and on the Voices host the Library-only pages (/topics…), which Django
 * answers there. Decided at click time, so the server-rendered markup is the same on every host (no hydration mismatch).
 */
export function fullLoadOnClick(href: string, onClick?: (e: MouseEvent<HTMLAnchorElement>) => void) {
  return (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (!leavesClient(new URL(href, "http://x").pathname, browserHost(), PUBLIC_CONFIG.voicesOrigin)) return;
    e.preventDefault();
    // inside Social (a live room, a text beside its page), a full page load would end the session: the page opens in a new tab
    // (Sefaria Social spec 066)
    if (socialCtx(window.location.search)) window.open(href, "_blank", "noopener");
    else window.location.assign(href);
  };
}

/** The context of a surface loaded into the reader that reader links keep (Sefaria Social's `social.*`), else null. */
export function socialCtx(search: string): string | null {
  const ctx = ctxOf(search);
  return ctx && ctx.startsWith("social.") ? ctx : null;
}

/**
 * The search of a reader link with the current Social context added (spec 066): inside Social, moving to another text, the library
 * or a topic stays inside Social and, in a live room, in the session. Social's own pages, and links that carry a context of their
 * own, are left as they are.
 */
export function withSocialCtx(to: string, search: Record<string, string> | undefined, current: string | null): Record<string, string> | undefined {
  if (!current || to === "/social" || to.startsWith("/social/") || (search && CTX_PARAM in search)) return search;
  return { ...(search ?? {}), [CTX_PARAM]: current };
}

const isExternal = (href: string) => /^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(href) || href.startsWith("mailto:");

/**
 * Split an internal href ("/Genesis.1.1?with=all") into what the typed router needs. The path goes as it is written, encoded: given as
 * the `$` route's splat param it would be encoded again (`%3F` → `%253F`), and a `/` inside a title (`%2F`, #3790) would become a real
 * slash.
 */
export function toRouterLocation(href: string): { to: string; search?: Record<string, string> } {
  const url = new URL(href, "http://x");
  const search = Object.fromEntries(url.searchParams.entries());
  return { to: url.pathname, ...(Object.keys(search).length > 0 ? { search } : {}) };
}

/**
 * Adapts TanStack Router's Link to the library's Link contract. Internal hrefs navigate on the client
 * (and preload on intent); external ones stay plain anchors.
 */
export const RouterLink = forwardRef<HTMLAnchorElement, LinkProps>(function RouterLink({ href, children, ...rest }, ref) {
  if (isExternal(href) || href.startsWith("#")) {
    return (
      <a ref={ref} href={href} {...rest}>
        {children}
      </a>
    );
  }
  return <InternalRouterLink ref={ref} href={href} {...rest}>{children}</InternalRouterLink>;
});

const InternalRouterLink = forwardRef<HTMLAnchorElement, LinkProps>(function InternalRouterLink({ href, children, ...rest }, ref) {
  const current = socialCtx(useLocation({ select: (l) => l.searchStr ?? "" }));
  const loc = toRouterLocation(href);
  const search = withSocialCtx(loc.to, loc.search, current);
  const { onClick, ...others } = rest;
  return (
    <TanstackLink ref={ref} to={loc.to as never} search={search as never} preload="intent" {...(others as object)} onClick={fullLoadOnClick(href, onClick)}>
      {children}
    </TanstackLink>
  );
});

/**
 * A link whose `href` is written exactly as given — an address sefaria.org's server wrote (`/Genesis.1?ven=german%7CDie+f%C3%BCnf…`),
 * which the router's Link would re-serialise (`ven=german|Die+fünf…`) — and which still navigates on the client: a plain click goes
 * through the router; a modified or middle click, a target, or an external address is left to the browser.
 */
export const VerbatimRouterLink = forwardRef<HTMLAnchorElement, LinkProps>(function VerbatimRouterLink({ href, onClick, children, ...rest }, ref) {
  const navigate = useNavigate();
  const external = isExternal(href) || href.startsWith("#");
  return (
    <a
      ref={ref}
      href={href}
      onClick={(e) => {
        onClick?.(e);
        if (external || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || (rest.target && rest.target !== "_self")) return;
        e.preventDefault();
        const loc = toRouterLocation(href);
        void navigate({ to: loc.to as never, search: withSocialCtx(loc.to, loc.search, socialCtx(window.location.search)) as never });
      }}
      {...rest}
    >
      {children}
    </a>
  );
});
