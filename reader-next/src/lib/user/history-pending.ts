/**
 * The reading places on their way to the server, so that a look at recent reading can wait for them (the old ReaderApp's
 * flushPendingHistorySaves and sefaria.js `_historySaved` / `_afterHistorySaved`).
 *
 * A panel records a place only after the reader has stayed on it for a few seconds. A place still waiting out that delay is
 * recorded early when the reader opens a list of their recent reading (so the list shows where they are) and when the page is
 * left (with a beacon, so the last place is not lost). Each panel registers how to record its own waiting place.
 *
 * @feature USL-010 Reading history logging
 */

/** Records a panel's waiting place now, if it has one. `beacon`: the page is being left. */
export type PendingFlusher = (how: { beacon: boolean }) => void;

const flushers = new Set<PendingFlusher>();
let latest: Promise<unknown> = Promise.resolve();

export function registerPendingHistory(flush: PendingFlusher): () => void {
  flushers.add(flush);
  return () => void flushers.delete(flush);
}

/** The latest save, which loads of recent reading wait for (a failed save is not their concern). */
export function trackHistorySave<T>(save: Promise<T>): Promise<T> {
  latest = save.catch(() => undefined);
  return save;
}

/** Resolves once the places read so far are saved. */
export function afterHistorySaved(): Promise<unknown> {
  flushers.forEach((flush) => flush({ beacon: false }));
  return latest;
}

/** The page is being left: every waiting place goes out with a beacon. */
export function flushHistoryOnPageHide(): void {
  flushers.forEach((flush) => flush({ beacon: true }));
}

if (typeof window !== "undefined") window.addEventListener("pagehide", flushHistoryOnPageHide);

// ── the reader's first place ever ────────────────────────────────────────────────────────────────────────

const firstPlaceListeners = new Set<() => void>();

/** Calls `listener` when the reader's first place ever is saved (the first-read note waits for it). */
export function onFirstPlaceSaved(listener: () => void): () => void {
  firstPlaceListeners.add(listener);
  return () => void firstPlaceListeners.delete(listener);
}

export const firstPlaceSaved = (): void => firstPlaceListeners.forEach((listener) => listener());

/** Test helper: forget every registration and the latest save. */
export function resetPendingHistory(): void {
  flushers.clear();
  firstPlaceListeners.clear();
  latest = Promise.resolve();
}
