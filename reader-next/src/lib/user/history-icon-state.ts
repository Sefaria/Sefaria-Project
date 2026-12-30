/**
 * The history icon's state, shared by the icons (the site header's and the reader bar's) and the prompts that hang from them: its
 * list is open, or a prompt points at it (the old static/js/currentlyLearning/iconState.js).
 *
 * @feature USL-014 Currently learning: recent books
 */
import { useCallback, useState, useSyncExternalStore } from "react";

export interface HistoryIconState {
  listOpen: boolean;
  prompt: boolean;
}

const CLOSED: HistoryIconState = { listOpen: false, prompt: false };
let state = CLOSED;
const listeners = new Set<() => void>();

export function updateHistoryIconState(changes: Partial<HistoryIconState>): void {
  const next = { ...state, ...changes };
  if (next.listOpen === state.listOpen && next.prompt === state.prompt) return;
  state = next;
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

export const useHistoryIconState = (): HistoryIconState => useSyncExternalStore(subscribe, () => state, () => CLOSED);

/** An icon's own list: [open, setOpen], keeping the shared state in step. */
export function useHistoryListOpen(): [boolean, (open: boolean) => void] {
  const [open, setOpen] = useState(false);
  const setListOpen = useCallback((isOpen: boolean) => {
    setOpen(isOpen);
    updateHistoryIconState({ listOpen: isOpen });
  }, []);
  return [open, setListOpen];
}

/** Test helper. */
export function resetHistoryIconState(): void {
  state = CLOSED;
}
