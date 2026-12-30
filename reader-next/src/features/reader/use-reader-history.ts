import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { uaEvent } from "~/lib/analytics";
import type { Viewer } from "~/lib/auth/session";
import { beforeFirstSave, ownSettingsQuery, readAnonPrompts, welcomeBackAllowed, type PromptsSeen } from "~/lib/user/currently-learning-prompts";
import { firstPlaceSaved, registerPendingHistory, trackHistorySave } from "~/lib/user/history-pending";
import { beaconHistory, findSaved, isSavedItemOf, saveAnonHistory, savedItemsQuery, setSaved, syncHistory, type HistoryItem, type LegacyVersions, type SavedRecord } from "~/lib/user/history";
import { recentBooksChanged } from "~/lib/user/recent-books-query";

/** What a panel is on, as the old getHistoryObject: the chosen verse while the sidebar is open, else the section being read. */
export interface PanelPlace {
  ref: string;
  heRef?: string;
  versions: LegacyVersions;
  book: string;
  language: "bilingual" | "english" | "hebrew";
}

const INTENT_MS = 3000;
const key = (p: PanelPlace) => `${p.ref}|${JSON.stringify(p.versions)}`;

/** Which prompts this reader has seen: the account's (as far as this page has read them), else this browser's. */
const promptsSeen = (qc: QueryClient, viewer: Viewer | null): PromptsSeen =>
  viewer ? (qc.getQueryData(ownSettingsQuery(viewer.profileUrl).queryKey)?.currently_learning_prompts ?? {}) : readAnonPrompts();

/**
 * Records `place` (the old saveUserHistory). Signed in it goes to the server — with a beacon while the page is being left — and
 * signed out to the `user_history` cookie. This page's first save in a book first waits for the place saved there before (the
 * welcome back card compares the two), and until the first-read note has shown, the save asks whether it was the reader's first
 * place ever. Afterwards the lists of recent books are stale.
 */
function record(qc: QueryClient, viewer: Viewer | null, place: PanelPlace, { beacon = false }: { beacon?: boolean } = {}) {
  const item: HistoryItem = { ref: place.ref, versions: place.versions, book: place.book, language: place.language };
  const seen = promptsSeen(qc, viewer);
  const askFirstPlace = !seen.firstReadShown;
  if (!viewer) {
    if (saveAnonHistory([{ ...item, ...(place.heRef ? { he_ref: place.heRef } : {}) }]) && askFirstPlace) firstPlaceSaved();
    void recentBooksChanged(qc);
    return;
  }
  if (beacon && beaconHistory([item])) return;
  const after = beforeFirstSave(viewer.id, place.book, welcomeBackAllowed(seen, place.book, true));
  const save = (after ?? Promise.resolve()).then(() => syncHistory([item], { askFirstPlace }));
  void trackHistorySave(save).then(
    ({ firstPlace }) => {
      if (firstPlace) firstPlaceSaved();
      void recentBooksChanged(qc);
    },
    () => undefined,
  );
}

/**
 * Reading history for one panel, as the old ReaderApp.saveLastPlace and checkPanelScrollIntentAndSaveRecent: recorded at once when
 * the panel opens and when its sidebar opens, and after 3 s on the same place when the place or the version changes. A place still
 * waiting out those seconds is recorded early when the reader opens a list of their recent reading and when the page is left
 * (lib/user/history-pending.ts). The server skips it when the reader turned reading history off.
 *
 * `place` is the segment at the reading line (the chosen verses while the sidebar is open); a place that is a whole section is
 * kept by the server as its first segment.
 *
 * @feature USL-010
 */
export function useReaderHistory(viewer: Viewer | null, place: PanelPlace | null, hasSidebar: boolean) {
  const qc = useQueryClient();
  const viewerRef = useRef(viewer);
  viewerRef.current = viewer;
  const last = useRef<string | null>(null);
  const hadSidebar = useRef(hasSidebar);
  useEffect(() => {
    if (!place) return;
    const k = key(place);
    const openedSidebar = hasSidebar && !hadSidebar.current;
    hadSidebar.current = hasSidebar;
    if (last.current === null || openedSidebar) {
      // the panel just opened, or its sidebar did: recorded at once
      last.current = k;
      record(qc, viewerRef.current, place);
      return;
    }
    if (last.current === k) return;
    const save = (how: { beacon?: boolean } = {}) => {
      clearTimeout(t);
      unregister();
      if (last.current === k) return;
      last.current = k;
      record(qc, viewerRef.current, place, how);
    };
    const t = setTimeout(save, INTENT_MS);
    const unregister = registerPendingHistory(save);
    return () => {
      clearTimeout(t);
      unregister();
    };
  }, [place?.ref, place && JSON.stringify(place.versions), hasSidebar]); // eslint-disable-line react-hooks/exhaustive-deps -- keyed on the place's content (ref, versions); `place` is a new object each render
}

/**
 * The Save button's state and action (the old SaveButton + Sefaria.toggleSavedItem): saved when the reader's saved items hold
 * this ref in these versions; a click saves or removes it on the server and updates the list. Signed out → `onSignedOut`.
 *
 * @feature USL-011
 */
export function useSaved(viewer: Viewer | null, place: PanelPlace | null, onSignedOut: () => void) {
  const qc = useQueryClient();
  const uid = viewer?.id ?? null;
  const saved = useQuery(savedItemsQuery(uid));
  const record = place && saved.data ? findSaved(saved.data, place) : undefined;
  const toggle = useMutation({
    mutationFn: async (vars: { place: PanelPlace; save: boolean }) => setSaved(vars.place, vars.save),
    onSuccess: (created, { place: p, save }) => {
      qc.setQueryData<SavedRecord[]>(savedItemsQuery(uid).queryKey, (list = []) =>
        save
          ? [created ?? { ref: p.ref, versions: p.versions, saved: true }, ...list]
          : list.filter((s) => !isSavedItemOf(s, p)), // the old removeSavedItem
      );
    },
  });
  return {
    isSaved: !!record,
    pending: toggle.isPending,
    error: toggle.error,
    click: () => {
      if (!place) return;
      if (!viewer) return onSignedOut();
      if (toggle.isPending) return; // the old isPosting guard
      uaEvent("Saved", "saving", place.ref);
      toggle.mutate({ place, save: !record });
    },
  };
}
