// API keys for Try It and the code samples (contract C10 `try_it.api_key`). A visitor's own key lives in
// sessionStorage only, per security scheme, and goes nowhere but the API origin: not to the developers host, a URL,
// Recent Requests or analytics. The demo key (DEVPORTAL_DEMO_API_KEY, `site.demoApiKey`) is sent when the visitor
// has entered none; while it is empty, an operation that requires no key sends none.
import type { OperationSecurity, OperationSpec } from '../../contracts';
import type { HeaderEntry } from '../request/request';

/** sessionStorage key: `{ "<scheme>": "<key>" }`. */
export const API_KEYS_STORAGE_KEY = 'dp:api-keys:v1';
/** The header the demo key goes in on operations that declare no scheme (C10 `api_key.header`). */
export const DEMO_KEY_HEADER = 'X-API-Key';
/** What the code samples and the request headers show in place of a key until the visitor reveals it (live). */
export const MASKED_KEY = '••••';

function storage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

export function readApiKeys(): Record<string, string> {
  try {
    const parsed: unknown = JSON.parse(storage()?.getItem(API_KEYS_STORAGE_KEY) ?? 'null');
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return {};
    return Object.fromEntries(
      Object.entries(parsed as Record<string, unknown>).filter((e): e is [string, string] => typeof e[1] === 'string')
    );
  } catch {
    return {};
  }
}

export function writeApiKeys(keys: Record<string, string>): void {
  try {
    const kept = Object.fromEntries(Object.entries(keys).filter(([, v]) => v !== ''));
    if (Object.keys(kept).length === 0) storage()?.removeItem(API_KEYS_STORAGE_KEY);
    else storage()?.setItem(API_KEYS_STORAGE_KEY, JSON.stringify(kept));
  } catch {
    // Storage blocked: the key lasts for this page view.
  }
}

/** The scheme the Credentials field fills: the operation's first (the Sefaria API declares one). */
export function primaryScheme(op: OperationSpec): OperationSecurity | null {
  // `?.`: a spec file cached from before operations listed their security has no such field.
  return op.security?.[0] ?? null;
}

/**
 * The key header a request carries: the visitor's key for the operation's scheme, else the demo key (in the scheme's
 * header, or X-API-Key on an operation that declares none); null when there is no key to send.
 */
export function apiKeyHeader(
  op: OperationSpec,
  visitorKeys: Record<string, string>,
  demoKey: string
): HeaderEntry | null {
  const scheme = primaryScheme(op);
  const visitor = scheme === null ? '' : (visitorKeys[scheme.scheme] ?? '').trim();
  const value = visitor !== '' ? visitor : demoKey.trim();
  if (value === '') return null;
  return { name: scheme?.name ?? DEMO_KEY_HEADER, value };
}

/** The headers with the key header's value masked (header names compare case-insensitively). */
export function maskKeyHeader(headers: HeaderEntry[], key: HeaderEntry | null): HeaderEntry[] {
  if (key === null) return headers;
  const name = key.name.toLowerCase();
  return headers.map((h) => (h.name.toLowerCase() === name ? { name: h.name, value: MASKED_KEY } : h));
}
