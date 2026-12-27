import { useInfiniteQuery } from "@tanstack/react-query";
import { infiniteQueryOptions } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { POLICIES } from "~/lib/cache/policies";
import { afterHistorySaved } from "~/lib/user/history-pending";
import { RECENT_BOOKS_MAX, listAttributes, type RecentBooks } from "~/lib/user/recent-books";
import { fetchRecentBooks } from "~/lib/user/recent-books-query";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { CurrentlyLearningRow, EmptyStateMessage, HistoryOffNote, LoadError, ShowMoreButton, cx } from "~/ui/CurrentlyLearning/parts";
import styles from "~/ui/CurrentlyLearning/CurrentlyLearning.module.css";

/** The history page shows its texts, and its activity, this many at a time. */
export const HISTORY_PAGE_SIZE = 10;

/** The history page's texts, a page at a time; `total` is counted only up to {@link RECENT_BOOKS_MAX} + 1. */
export const historyTextsQuery = (uid: number | null) =>
  infiniteQueryOptions({
    queryKey: ["user", "recent-books", uid, "pages"] as const,
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }): Promise<RecentBooks> => {
      await afterHistorySaved();
      return fetchRecentBooks(HISTORY_PAGE_SIZE, pageParam, signal);
    },
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return last.items.length === HISTORY_PAGE_SIZE && (last.total > RECENT_BOOKS_MAX || loaded < last.total) ? loaded : undefined;
    },
    enabled: uid !== null,
    staleTime: 0,
    gcTime: POLICIES.user.gcTime,
    retry: false,
  });

const Body = ({ attributes, children }: { attributes: string; children: ReactNode }) => (
  <div className={cx(styles.currentlyLearning, styles.clHistory)} data-testid="history-texts" data-anl-event="section_viewed:scrollIntoView" data-anl-page_type="history" data-anl-section_name="history_texts" data-anl-section_position="1" data-anl-attributes={attributes}>
    {children}
  </div>
);

/** Reading history is off: the note, with its link to turn it back on. */
export const HistoryPageOff = () => (
  <Body attributes={JSON.stringify({ state: "history_off" })}>
    <HistoryOffNote />
  </Body>
);

/**
 * The history page's Texts view: one row per text, newest first, ten at a time (the old
 * static/js/currentlyLearning/HistoryPage.jsx).
 *
 * @feature USL-015 History page: Texts and All activity
 */
export function CurrentlyLearningHistory({ uid }: { uid: number | null }) {
  const q = useInfiniteQuery(historyTextsQuery(uid));
  const items = q.data?.pages.flatMap((p) => p.items);
  const tryAgain = q.isError ? <LoadError onRetry={() => void (items ? q.fetchNextPage() : q.refetch())} /> : null;
  if (!items) {
    // nothing on hand yet: no "Loading…" to flash
    return tryAgain ? <Body attributes={JSON.stringify({ state: "load_failed" })}>{tryAgain}</Body> : null;
  }
  if (!items.length) {
    return (
      <Body attributes={listAttributes(0, 0)}>
        <EmptyStateMessage />
      </Body>
    );
  }
  const total = q.data?.pages[q.data.pages.length - 1]?.total ?? items.length;
  return (
    <Body attributes={listAttributes(items.length, total)}>
      <ul className={styles.clList}>
        {items.map((item, i) => (
          <CurrentlyLearningRow key={item.book} item={item} position={i + 1} />
        ))}
      </ul>
      {tryAgain ?? (q.hasNextPage ? <ShowMoreButton onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage} /> : null)}
    </Body>
  );
}

export type HistoryView = "texts" | "activity";

const TABS: { view: HistoryView; en: string; he: string; anl: string }[] = [
  { view: "texts", en: "Texts", he: "טקסטים", anl: "texts" },
  { view: "activity", en: "All activity", he: "כל הפעילות", anl: "all_activity" },
];

/** Texts / All activity. In analytics, a click on a tab belongs to the list it leaves. */
export function HistoryTabs({ current, onSelect }: { current: HistoryView; onSelect: (view: HistoryView) => void }) {
  const he = useInterfaceLang() === "hebrew";
  return (
    <div className={cx(styles.currentlyLearning, styles.clHistoryTabs)} role="tablist" aria-label={he ? "היסטוריה" : "History"} data-anl-page_type="history" data-anl-section_name={`history_${current}`}>
      {TABS.map(({ view, en, he: hebrew, anl }) => (
        <button
          key={view}
          type="button"
          role="tab"
          className={cx(styles.clHistoryTab, current === view && styles.current)}
          aria-selected={current === view}
          onClick={() => onSelect(view)}
          data-anl-event={current === view ? undefined : "section_clicked:click"}
          data-anl-item_type="control"
          data-anl-item_id={`${view}_view`}
          data-anl-element_type="tab"
          data-anl-element_value={anl}
        >
          <InterfaceText en={en} he={hebrew} />
        </button>
      ))}
    </div>
  );
}
