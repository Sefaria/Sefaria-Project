/**
 * A project's website: how a typed address is read, checked and shown.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i;
const WEBSITE_HOST = /^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$/i;

export function websiteHost(url: string | null | undefined): string {
  if (!url) return "";
  try {
    return new URL(/^https?:\/\//.test(url) ? url : `https://${url}`).host;
  } catch {
    return url;
  }
}

/** A website as typed: a bare domain gets https://, and anything that isn't an http(s) address on a dotted host is invalid. Empty is valid. */
export function parseWebsite(input: string | null | undefined): { valid: boolean; url: string } {
  const raw = (input || "").trim();
  if (!raw) return { valid: true, url: "" };
  if (/\s/.test(raw)) return { valid: false, url: raw };
  const url = HAS_SCHEME.test(raw) ? raw : `https://${raw}`;
  try {
    const parsed = new URL(url);
    const valid = /^https?:$/.test(parsed.protocol) && WEBSITE_HOST.test(parsed.hostname);
    return { valid, url: valid ? url : raw };
  } catch {
    return { valid: false, url: raw };
  }
}

/**
 * The domain a website is matched on: no scheme, path, port or leading "www.". Anything that isn't a web address is left as typed, so
 * its error still shows.
 */
export function toDomain(raw: string | null | undefined): string {
  const text = (raw || "").trim();
  if (!text || /\s/.test(text)) return raw || "";
  try {
    const host = new URL(HAS_SCHEME.test(text) ? text : `https://${text}`).hostname.toLowerCase();
    return host.includes(".") ? host.replace(/^www\./, "") : raw || "";
  } catch {
    return raw || "";
  }
}

/** Did cleaning a website drop more than the scheme and "www." (a path, a query or a port)? Then the form says what will be saved. */
export function droppedPath(raw: string, domain: string): boolean {
  const text = (raw || "").trim().replace(HAS_SCHEME, "").replace(/^www\./i, "").replace(/\/+$/, "").toLowerCase();
  return !!domain && domain !== raw && text !== domain;
}
