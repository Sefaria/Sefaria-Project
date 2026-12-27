/**
 * Loading the reader's recent books (see recent-books.ts for what they are). A load first waits for the places still on their way
 * to the server (lib/user/history-pending.ts), so a list opened right after reading shows where the reader is, not where they were.
 *
 * @feature USL-014 Currently learning: recent books
 */
import { createServerFn } from "@tanstack/react-start";
import { getRequestHeader } from "@tanstack/react-start/server";
import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { sameOrigin } from "~/lib/auth/http";
import { hasSessionCookie } from "~/lib/auth/session";
import { POLICIES } from "~/lib/cache/policies";
import { API_ORIGIN } from "~/lib/config";
import { afterHistorySaved } from "./history-pending";
import { RECENT_BOOKS_MAX, anonRecentBooks, recentBooksUrl, type RecentBooks } from "./recent-books";

const EMPTY: RecentBooks = { items: [], total: 0 };

function asRecentBooks(data: unknown): RecentBooks {
  const d = data as Partial<RecentBooks> | null;
  if (!d || !Array.isArray(d.items)) throw new Error("Recent books: unexpected answer");
  return { items: d.items, total: typeof d.total === "number" ? d.total : d.items.length };
}

/** A page of the signed-in reader's recent books. Throws when the request fails, so a list can offer "Try again". */
export async function fetchRecentBooks(limit: number, skip = 0, signal?: AbortSignal): Promise<RecentBooks> {
  const r = await fetch(sameOrigin(recentBooksUrl(limit, skip)), { credentials: "same-origin", headers: { accept: "application/json" }, signal });
  if (!r.ok) throw new Error(`Recent books: HTTP ${r.status}`);
  return asRecentBooks(await r.json());
}

const recentBooksOnServer = createServerFn({ method: "GET" }).handler(async (): Promise<RecentBooks> => {
  const cookie = getRequestHeader("cookie") ?? "";
  if (!hasSessionCookie(cookie)) return anonRecentBooks(cookie);
  try {
    const r = await fetch(`${API_ORIGIN}${recentBooksUrl(RECENT_BOOKS_MAX)}`, { headers: { cookie, accept: "application/json" } });
    return r.ok ? asRecentBooks(await r.json()) : EMPTY;
  } catch {
    return EMPTY;
  }
});

/**
 * The reader's first {@link RECENT_BOOKS_MAX} recent books. Keyed by who is reading (uid, or null signed out). In the browser a
 * load waits for the places still being saved; a failed load throws (a list already shown stays, TanStack keeps the old data).
 */
export const recentBooksQuery = (uid: number | null) =>
  queryOptions({
    queryKey: ["user", "recent-books", uid] as const,
    queryFn: async ({ signal }): Promise<RecentBooks> => {
      if (typeof window === "undefined") return recentBooksOnServer();
      await afterHistorySaved();
      return uid === null ? anonRecentBooks() : fetchRecentBooks(RECENT_BOOKS_MAX, 0, signal);
    },
    staleTime: 60_000,
    gcTime: POLICIES.user.gcTime,
    retry: false,
  });

/** For a loader: the viewer first (the key is theirs), then their recent books; never fails the page. */
export async function ensureRecentBooks(qc: QueryClient, viewer: Promise<{ id?: number } | null>): Promise<unknown> {
  const v = await viewer.catch(() => null);
  return qc.ensureQueryData(recentBooksQuery(v?.id ?? null)).catch(() => EMPTY);
}

/** After a place was saved (or a signed-out reader's places moved into the account): the lists load again when next shown. */
export const recentBooksChanged = (qc: QueryClient) => qc.invalidateQueries({ queryKey: ["user", "recent-books"] });
