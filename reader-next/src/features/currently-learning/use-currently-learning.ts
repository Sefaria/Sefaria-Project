import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useLocation } from "@tanstack/react-router";
import { useCallback, useEffect } from "react";
import { useViewer } from "~/features/auth/viewer";
import type { Viewer } from "~/lib/auth/session";
import { indexMetaQueryOptions } from "~/lib/text/commentary";
import { carryAnonPrompts, historyEnabled, mergeAnonHistory, ownSettingsQuery, saveAccountPrompts, type OwnSettings } from "~/lib/user/currently-learning-prompts";
import { type BookInfo, type BookLookup, type RecentBooks } from "~/lib/user/recent-books";
import { recentBooksChanged, recentBooksQuery } from "~/lib/user/recent-books-query";

export interface CurrentlyLearning {
  /** The reader's recent books; undefined while none are on hand. */
  books: RecentBooks | undefined;
  /** The last load failed. */
  failed: boolean;
  /** Loads the list again (each opening of the history icon's list does). */
  reload: () => void;
  signedIn: boolean;
  /** The reader keeps a reading history (a signed-out reader always does). */
  historyOn: boolean;
  /** Names a book the list itself does not (a signed-out reader's, from the cookie). */
  lookup: BookLookup;
  /** The address the reader is on, to come back to after signing in. */
  next: string;
}

/** The signed-in reader's own settings (reading history on or off, prompts seen); undefined while loading or signed out. */
export function useOwnSettings(viewer: Viewer | null): OwnSettings | undefined {
  return useQuery({ ...ownSettingsQuery(viewer?.profileUrl), enabled: !!viewer }).data;
}

/**
 * The reader's recent books and what the Currently Learning lists need to draw them. A signed-out reader sees one book, named
 * only by the cookie: its record gives the title in both languages and the category for its colour.
 *
 * @feature USL-014 Currently learning: recent books
 */
export function useCurrentlyLearning(): CurrentlyLearning {
  const viewer = useViewer();
  const q = useQuery(recentBooksQuery(viewer?.id ?? null));
  const settings = useOwnSettings(viewer);
  const unnamed = q.data?.items.find((x) => !x.title)?.book;
  const meta = useQuery({ ...indexMetaQueryOptions(unnamed ?? ""), enabled: !!unnamed }).data as (BookInfo & { title: string }) | undefined;
  const lookup = useCallback<BookLookup>((title) => (meta && meta.title === title ? meta : undefined), [meta]);
  const next = useLocation({ select: (l) => l.pathname + (l.searchStr ?? "") });
  const { refetch } = q;
  return {
    books: q.data,
    failed: q.isError,
    reload: useCallback(() => void refetch(), [refetch]),
    signedIn: !!viewer,
    historyOn: !viewer || historyEnabled(settings),
    lookup,
    next,
  };
}

/** For a loader: the name of the one book a signed-out reader's list shows, so the page is drawn with it. Never fails the page. */
export async function ensureBookNames(qc: QueryClient, books: RecentBooks | undefined): Promise<void> {
  const unnamed = books?.items.find((x) => !x.title)?.book;
  if (unnamed) await qc.ensureQueryData(indexMetaQueryOptions(unnamed)).catch(() => undefined);
}

/**
 * Once signed in: what was read and seen while signed out in this browser moves into the account (the old Sefaria.mergeAnonHistory
 * and carryAnonPrompts, which ran as the signed-in page set up), and the lists show it.
 *
 * @feature USL-010 Reading history sync
 */
export function useCarryAnonReading(viewer: Viewer | null): void {
  const qc = useQueryClient();
  const settings = useOwnSettings(viewer);
  const ready = !!viewer && settings !== undefined;
  const enabled = historyEnabled(settings);
  useEffect(() => {
    if (!ready) return;
    const carried = carryAnonPrompts();
    if (carried) void saveAccountPrompts(carried).then(() => qc.invalidateQueries({ queryKey: ["user", "own-settings"] }));
    void mergeAnonHistory(enabled).then((sent) => {
      if (sent) void recentBooksChanged(qc);
    });
  }, [ready, enabled, qc]);
}
