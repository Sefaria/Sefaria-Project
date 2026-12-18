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

import { CTX_RE, parseReserved, reservedOf, withoutReserved, withReserved } from "./reserved-params";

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
