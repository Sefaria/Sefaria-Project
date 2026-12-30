/**
 * The reader's reserved query parameters: values that say where the reader is or what it was asked to do, not which page it shows.
 *
 *  - `ctx`: an opaque context a surface put the reader in (./ctx.ts, RTE-066).
 *  - `exp`: a try-link naming an experiment to enter (src/lib/experiments/param.ts), kept until the reader has resolved it.
 *
 * Each is kept through the reader's own address rewrites (validateReaderSearch, the workspace codec) and left out of `rel=canonical`,
 * og:url, the reader state API's snapshot `url` and the share links the reader writes. Each has its own grammar; a malformed value is
 * treated as absent.
 *
 * @feature RTE-066 Reserved ctx parameter
 * @feature SHL-102 Reader experiments: active experiment and try-link
 */
import { EXPERIMENT_SLUG_RE } from "~/lib/experiments/slug";

/** A surface namespace (lowercase letters and digits, starting with a letter), a dot, then 1–160 of `A-Za-z0-9_.-`. */
export const CTX_RE = /^[a-z][a-z0-9]*\.[A-Za-z0-9_.-]{1,160}$/;

export const RESERVED_PARAMS = { ctx: CTX_RE, exp: EXPERIMENT_SLUG_RE } as const;
export type ReservedParam = keyof typeof RESERVED_PARAMS;
const ALL = Object.keys(RESERVED_PARAMS) as ReservedParam[];

/** The value when it is well formed for `name`, else undefined. */
export function parseReserved(name: ReservedParam, v: unknown): string | undefined {
  return typeof v === "string" && RESERVED_PARAMS[name].test(v) ? v : undefined;
}

/** Split an address into what comes before its query, the query's parts (without "?"), and its fragment (with "#"). */
export function splitHref(href: string): { base: string; parts: string[]; hash: string } {
  const hashAt = href.indexOf("#");
  const hash = hashAt >= 0 ? href.slice(hashAt) : "";
  const noHash = hashAt >= 0 ? href.slice(0, hashAt) : href;
  const q = noHash.indexOf("?");
  if (q < 0) return { base: noHash, parts: [], hash };
  return { base: noHash.slice(0, q), parts: noHash.slice(q + 1).split("&").filter(Boolean), hash };
}

const keyOf = (part: string) => part.split("=", 1)[0]!;
const isPart = (names: readonly ReservedParam[]) => (part: string) => {
  const key = keyOf(part);
  return names.some((n) => key === n || key === encodeURIComponent(n));
};

const decode = (s: string) => {
  try {
    return decodeURIComponent(s.replace(/\+/g, " "));
  } catch {
    return s;
  }
};

const asQuery = (href: string) => (href.startsWith("?") || href.includes("?") ? href : `?${href}`);

/** The raw value of `name` in an address (or a bare query string), well formed or not; null when absent. */
export function rawReservedOf(href: string, name: ReservedParam): string | null {
  for (const p of splitHref(asQuery(href)).parts) if (isPart([name])(p)) return decode(p.includes("=") ? p.slice(p.indexOf("=") + 1) : "");
  return null;
}

/** The well-formed value of `name` an address (or a bare query string, "?a=b") carries, else null. */
export function reservedOf(href: string, name: ReservedParam): string | null {
  const raw = rawReservedOf(href, name);
  return raw === null ? null : (parseReserved(name, raw) ?? null);
}

/** The address without the named reserved parameters (all of them by default); every other byte is kept. */
export function withoutReserved(href: string, names: readonly ReservedParam[] = ALL): string {
  const { base, parts, hash } = splitHref(href);
  const drop = isPart(names);
  if (!parts.some(drop)) return href;
  const kept = parts.filter((p) => !drop(p));
  return `${base}${kept.length ? `?${kept.join("&")}` : ""}${hash}`;
}

/** The address with `name=<value>` last (replacing any it had); a malformed value leaves the address without one. */
export function withReserved(href: string, name: ReservedParam, value: string | null | undefined): string {
  const bare = withoutReserved(href, [name]);
  const v = parseReserved(name, value);
  if (!v) return bare;
  const { base, parts, hash } = splitHref(bare);
  return `${base}?${[...parts, `${name}=${v}`].join("&")}${hash}`;
}
