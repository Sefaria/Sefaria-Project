/**
 * The reserved `ctx` query parameter: an opaque context a surface loaded into the reader puts on a reader address ("this reader is
 * showing room X"), so that a refresh, a shared link or Back reopens the reader in that context. The value is a surface namespace,
 * a dot and an opaque rest (`social.room.abc123`); the reader checks only that shape.
 *
 * The reader keeps it through its own address rewrites (validateReaderSearch, the workspace codec, canonicalize, a scroll's or a
 * panel's replace) and otherwise ignores it. It is not part of what the page is: it is left out of `rel=canonical` and og:url, out of
 * the reader state API's snapshot `url`, and out of the share links the reader writes.
 *
 * The grammar and the address helpers are shared with the other reserved parameters (./reserved-params.ts).
 *
 * @feature RTE-066 Reserved ctx parameter
 */

import { CTX_RE, parseReserved, reservedOf, splitHref, withoutReserved, withReserved } from "./reserved-params";

export const CTX_PARAM = "ctx";

/** A surface namespace (lowercase letters and digits, starting with a letter), a dot, then 1–160 of `A-Za-z0-9_.-`. */
export { CTX_RE };

/** The value when it is a well-formed context, else undefined. */
export const parseCtx = (v: unknown): string | undefined => parseReserved("ctx", v);

/** The well-formed context an address (or a bare query string, "?a=b") carries, else null. */
export const ctxOf = (href: string): string | null => reservedOf(href, "ctx");

/** The address without any `ctx` parameter; every other byte (other parameters' encoding, their order, the fragment) is kept. */
export const withoutCtx = (href: string): string => withoutReserved(href, ["ctx"]);

/** The address with `ctx=<value>` last (replacing any it had); a malformed value leaves the address without one. */
export const withCtx = (href: string, ctx: string | null | undefined): string => withReserved(href, "ctx", ctx);

/** The context of a surface loaded into the reader that the reader's own navigations keep (Sefaria Social's `social.*`), else null. */
export function socialCtx(href: string): string | null {
  const ctx = ctxOf(href);
  return ctx && ctx.startsWith("social.") ? ctx : null;
}

const isSocialPage = (pathname: string) => pathname === "/social" || pathname.startsWith("/social/");

/**
 * The search of a reader link with the current Social context added (Sefaria Social spec 066): inside Social, moving to another text,
 * the library or a topic stays inside Social and, in a live room, in the session. Social's own pages, and links that carry a context
 * of their own, are left as they are.
 */
export function withSocialCtx(to: string, search: Record<string, string> | undefined, current: string | null): Record<string, string> | undefined {
  if (!current || isSocialPage(to) || (search && CTX_PARAM in search)) return search;
  return { ...(search ?? {}), [CTX_PARAM]: current };
}

/** {@link withSocialCtx} for a whole address: `href` in the Social context `from` (an address or a query string) is in, if any. */
export function keepSocialCtx(href: string, from: string): string {
  const current = socialCtx(from);
  if (!current || isSocialPage(splitHref(href).base) || withoutCtx(href) !== href) return href;
  return withCtx(href, current);
}
