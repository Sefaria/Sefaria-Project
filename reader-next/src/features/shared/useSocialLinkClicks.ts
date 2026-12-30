import { useCallback, type MouseEvent } from "react";
import { PUBLIC_CONFIG } from "~/lib/config";
import { socialCtx } from "~/lib/reader/ctx";
import { browserHost, leavesClient } from "~/lib/routing/django-paths";
import { loadPage } from "~/lib/routing/in-app";
import { useAppNavigate } from "./useAppNavigate";

/**
 * For the shell's outermost element: inside Sefaria Social, a plain click on a plain `<a href>` to this site (the logo, a sidebar's
 * links, a link in a text's HTML) is what RouterLink makes of it, a navigation that keeps the context, or a new tab for a page this
 * client does not serve. Left to the browser it is a full page load at an address without the context, which ends the session.
 *
 * Outside Social nothing changes. Left alone inside it: clicks a link already handled, new windows, downloads, this page's anchors,
 * other sites, the surface's own links (it may be leaving), and links with a `next` (sign in, log out, the interface language), which
 * the server answers and which carry where to come back to.
 *
 * @feature SHL-079 A text beside the social page
 */
export function useSocialLinkClicks() {
  const navigate = useAppNavigate();
  return useCallback(
    (e: MouseEvent<HTMLElement>) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (!socialCtx(window.location.search)) return;
      const a = (e.target as Element).closest<HTMLAnchorElement>("a[href]");
      if (!a || a.hasAttribute("download") || (a.target && a.target !== "_self") || a.getAttribute("href")!.startsWith("#")) return;
      if (a.closest("[data-surface-mount]")) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin || url.searchParams.has("next")) return;
      e.preventDefault();
      if (leavesClient(url.pathname, browserHost(), PUBLIC_CONFIG.voicesOrigin)) loadPage(url.href);
      else navigate({ href: `${url.pathname}${url.search}${url.hash}` });
    },
    [navigate],
  );
}
