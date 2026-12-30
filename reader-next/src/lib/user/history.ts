/**
 * Reading history and saved items ("Save", the star), as the old client keeps them (static/js/sefaria/sefaria.js
 * saveUserHistory / toggleSavedItem / getSavedItem; server reader/views.py profile_sync_api, user_history_api).
 *
 * Signed in, both go to `POST /api/profile/sync?no_return=1` with one form field, `user_history` = a JSON array of items:
 *  - a history item: {ref, versions, book, language, time_stamp[, secondary]} (with `annotate=1` in the query, no `client`);
 *  - a save toggle: {ref, versions, time_stamp, action: "add_saved" | "delete_saved"} plus `client=web`; the answer's `created`
 *    holds the saved record.
 * The saved list is read with `GET /api/profile/user_history?saved=1&secondary=0&annotate=0` (the old page had it in its props).
 * Signed out, history goes to the `user_history` cookie: the last place in each of the reader's five most recent books, newest
 * first, kept 14 days (at most 3000 bytes encoded); the server reads it for anonymous history requests, and it moves into the
 * account when the reader signs in (mergeAnonHistory). Saving opens the sign-up modal.
 *
 * A place is a segment: a read of a whole section is kept as a read of its first segment, as the server keeps it.
 *
 * Writes carry the session cookie and `X-CSRFToken` (src/lib/auth/http.ts), same origin.
 *
 * @feature USL-010 Reading history logging
 * @feature USL-002 @feature USL-012
 * @feature USL-011 Save (star) button
 * @feature USL-001 @feature USL-009
 */
import { queryOptions } from "@tanstack/react-query";
import { getCsrfToken } from "~/lib/auth/csrf";
import { postForm, sameOrigin } from "~/lib/auth/http";
import { POLICIES } from "~/lib/cache/policies";
import { urlToRef } from "~/lib/ref/url";

/** The old `currVersions` shape: per pseudo-language (he = the source, en = the translation), or null. */
export interface LegacyVersion {
  versionTitle: string;
  languageFamilyName: string;
}
export type LegacyVersions = { en: LegacyVersion | null; he: LegacyVersion | null };

export interface HistoryItem {
  ref: string;
  versions: LegacyVersions;
  book?: string;
  language?: "bilingual" | "english" | "hebrew";
  time_stamp?: number;
  secondary?: boolean;
  he_ref?: string;
}

/** A saved record as the server returns it. */
export interface SavedRecord {
  ref: string;
  he_ref?: string;
  book?: string;
  versions?: Partial<Record<"en" | "he", LegacyVersion | string | null>>;
  time_stamp?: number;
  saved?: boolean;
}

const one = (api: string | undefined): LegacyVersion | null => {
  if (!api) return null;
  const i = api.indexOf("|");
  return i < 0 ? null : { versionTitle: api.slice(i + 1), languageFamilyName: api.slice(0, i) };
};

/** This client's versions ("family|Title" per side) → the old currVersions. */
export const legacyVersions = (v: { primary?: string; translation?: string } = {}): LegacyVersions => ({ en: one(v.translation), he: one(v.primary) });

const now = () => Math.floor(Date.now() / 1000);

/** The old areVersionsEqual: versionTitle and languageFamilyName per side; a version may be an old-style string; missing = "". */
export function versionsEqual(a: SavedRecord["versions"] | LegacyVersions | undefined, b: SavedRecord["versions"] | LegacyVersions | undefined): boolean {
  const norm = (v: LegacyVersion | string | null | undefined) =>
    typeof v === "string" ? { versionTitle: v, languageFamilyName: "" } : { versionTitle: v?.versionTitle ?? "", languageFamilyName: v?.languageFamilyName ?? "" };
  return (["en", "he"] as const).every((l) => {
    const x = norm(a?.[l]), y = norm(b?.[l]);
    return x.versionTitle === y.versionTitle && x.languageFamilyName === y.languageFamilyName;
  });
}

/**
 * The old _isSavedItemOf: a saved record is this item's when its versions are these and its ref is the item's, as given or in its
 * normal form. The server saves a ref in its normal form, so an item named "Genesis.1.4-6" is saved as "Genesis 1:4-6".
 */
export const isSavedItemOf = (saved: SavedRecord, item: { ref: string; versions: LegacyVersions }) =>
  (saved.ref === item.ref || saved.ref === urlToRef(item.ref)) && versionsEqual(saved.versions, item.versions);

/** The old getSavedItem: the saved record for this ref in these versions. */
export const findSaved = (saved: readonly SavedRecord[], item: { ref: string; versions: LegacyVersions }) => saved.find((s) => isSavedItemOf(s, item));

// ── signed in ────────────────────────────────────────────────────────────────────────────────────────────

const SYNC_PATH = "/api/profile/sync?no_return=1";
const stamp = (items: HistoryItem[]) => items.map((i) => ({ ...i, time_stamp: i.time_stamp ?? now() }));

/**
 * Record history items (the old saveUserHistory → _syncHistoryItems, signed in). `askFirstPlace`: have the server say whether this
 * is the reader's first saved place ever (`first_place=1`); resolves to that answer, false when not asked.
 */
export async function syncHistory(items: HistoryItem[], { askFirstPlace = false }: { askFirstPlace?: boolean } = {}): Promise<{ firstPlace: boolean }> {
  const res = await postForm(`${SYNC_PATH}&annotate=1${askFirstPlace ? "&first_place=1" : ""}`, new URLSearchParams({ user_history: JSON.stringify(stamp(items)) }));
  return { firstPlace: (res.data as { first_place?: boolean }).first_place === true };
}

/**
 * The same save while the page is being left, with `navigator.sendBeacon` (a fetch started then may never be sent). A beacon cannot
 * set the CSRF header, so the token goes in the form body. False when the browser has no beacon or refused it.
 */
export function beaconHistory(items: HistoryItem[]): boolean {
  if (typeof navigator === "undefined" || !navigator.sendBeacon) return false;
  return navigator.sendBeacon(sameOrigin(SYNC_PATH), new URLSearchParams({ user_history: JSON.stringify(stamp(items)), csrfmiddlewaretoken: getCsrfToken() }));
}

/** Save or un-save (the old toggleSavedItem). Resolves to the server's record when one was created, else null. Throws on failure. */
export async function setSaved(item: { ref: string; versions: LegacyVersions }, saved: boolean): Promise<SavedRecord | null> {
  const body = { ref: item.ref, versions: item.versions, time_stamp: now(), action: saved ? "add_saved" : "delete_saved" };
  const res = await postForm("/api/profile/sync?no_return=1", new URLSearchParams({ user_history: JSON.stringify([body]), client: "web" }));
  const data = res.data as { error?: string; created?: SavedRecord[] };
  if (!res.ok || data.error) throw new Error(data.error ?? `Could not ${saved ? "save" : "remove"} (HTTP ${res.status})`);
  return saved && data.created?.length ? data.created[0]! : null;
}

/** The reader's saved items (signed in only; `enabled` decides). */
export const savedItemsQuery = (uid: number | null) =>
  queryOptions({
    queryKey: ["user", "saved", uid] as const,
    queryFn: async ({ signal }): Promise<SavedRecord[]> => {
      const r = await fetch(sameOrigin("/api/profile/user_history?saved=1&secondary=0&annotate=0&limit=1000"), { credentials: "same-origin", signal });
      if (!r.ok) throw new Error(`Saved items: HTTP ${r.status}`);
      const data = (await r.json()) as SavedRecord[] | { error?: string };
      return Array.isArray(data) ? data : [];
    },
    enabled: uid !== null,
    staleTime: 60_000,
    gcTime: POLICIES.user.gcTime,
  });

// ── signed out ───────────────────────────────────────────────────────────────────────────────────────────

export const ANON_HISTORY_COOKIE = "user_history";
export const MAX_ANON_HISTORY_BYTES = 3000;
/** The cookie keeps the last place in this many books, for this many days (the old ANON_HISTORY_MAX_BOOKS / _DAYS). */
export const ANON_HISTORY_MAX_BOOKS = 5;
export const ANON_HISTORY_DAYS = 14;

/** The old _trimUserHistoryForCookie: newest first, the longest prefix whose encoded JSON fits the budget. */
export function trimForCookie(items: HistoryItem[]): HistoryItem[] {
  let n = items.length;
  while (n > 0 && encodeURIComponent(JSON.stringify(items.slice(0, n))).length > MAX_ANON_HISTORY_BYTES) n--;
  return items.slice(0, n);
}

/**
 * The cookie's items, newest first, without those older than {@link ANON_HISTORY_DAYS} and with one item a book (the old
 * _readAnonHistory): cookies written before the cookie kept one place a book hold several items of one text.
 */
export function readAnonHistory(cookies: string = typeof document === "undefined" ? "" : document.cookie, nowSeconds = now()): HistoryItem[] {
  const m = cookies.split("; ").find((c) => c.startsWith(`${ANON_HISTORY_COOKIE}=`));
  if (!m) return [];
  let items: unknown;
  try {
    items = JSON.parse(decodeURIComponent(m.slice(ANON_HISTORY_COOKIE.length + 1)));
  } catch {
    return [];
  }
  if (!Array.isArray(items)) return [];
  const oldest = nowSeconds - ANON_HISTORY_DAYS * 24 * 60 * 60;
  const seen = new Set<string>();
  return (items as (HistoryItem | null)[]).filter((x): x is HistoryItem => {
    if (!x || !x.book || !x.ref || (x.time_stamp ?? 0) < oldest || seen.has(x.book)) return false;
    seen.add(x.book);
    return true;
  });
}

/** The old _addToAnonHistory: both newest first; a new item replaces its book's item; the newest books are kept. */
export function addToAnonHistory(items: readonly HistoryItem[], fresh: readonly HistoryItem[]): HistoryItem[] {
  const books = new Set(fresh.map((x) => x.book));
  return [...fresh, ...items.filter((x) => !books.has(x.book))].slice(0, ANON_HISTORY_MAX_BOOKS);
}

/**
 * Signed out: the reader's place in each of their newest books, in the `user_history` cookie (secondary items are not kept).
 * Resolves nothing; returns whether these were the first places this browser kept (the first-read note waits for that).
 */
export function saveAnonHistory(items: HistoryItem[]): boolean {
  if (typeof document === "undefined") return false;
  const fresh = items.filter((i) => !i.secondary).map((i) => ({ ...i, time_stamp: i.time_stamp ?? now() }));
  if (!fresh.length) return false;
  const kept = readAnonHistory();
  const all = trimForCookie(addToAnonHistory(kept, fresh));
  document.cookie = `${ANON_HISTORY_COOKIE}=${encodeURIComponent(JSON.stringify(all))}; path=/; max-age=${ANON_HISTORY_DAYS * 24 * 60 * 60}`;
  return !kept.length;
}

/** Forget the cookie (after its places moved into the account). */
export function clearAnonHistory(): void {
  if (typeof document !== "undefined") document.cookie = `${ANON_HISTORY_COOKIE}=; path=/; max-age=0`;
}
