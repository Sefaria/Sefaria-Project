/**
 * The active experiment's loaded module, for the places in the reader that offer its slots (the shell's persistent mount, a text
 * panel's Resources list and side panel). Kept small and outside the lazy experiments chunk: a reader with no experiment imports
 * only this. The shell (./ExperimentShell.tsx) is the only writer.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { useSyncExternalStore } from "react";
import type { ExperimentModule, SlotName } from "~/lib/experiments/types";

export interface ActiveExperimentState {
  slug: string | null;
  /** The experiment's title, once the catalogue answered (for the side panel's heading). */
  title: { en: string; he: string } | null;
  /** Loaded and confirmed enterable; null until then (no slot renders before the server said yes). */
  module: ExperimentModule | null;
  /** Slots that failed: unmounted, reported, and the bar says something went wrong. */
  failed: readonly SlotName[];
  /** The bar's controls, for the host (Exit, Feedback). */
  controls: { exit: () => void; openFeedback: () => void } | null;
}

const EMPTY: ActiveExperimentState = { slug: null, title: null, module: null, failed: [], controls: null };
let state = EMPTY;
const subs = new Set<() => void>();

export function getActiveExperiment(): ActiveExperimentState {
  return state;
}

export function setActiveExperiment(next: Partial<ActiveExperimentState>): void {
  const merged = { ...state, ...next };
  if (merged.slug !== state.slug && next.module === undefined) merged.module = null;
  if (merged.slug !== state.slug && next.failed === undefined) merged.failed = [];
  if (merged.slug === state.slug && merged.module === state.module && merged.failed === state.failed && merged.title === state.title && merged.controls === state.controls) return;
  state = merged;
  for (const cb of [...subs]) cb();
}

export function slotFailed(slug: string, slot: SlotName): void {
  if (state.slug !== slug || state.failed.includes(slot)) return;
  setActiveExperiment({ failed: [...state.failed, slot] });
}

export function resetActiveExperiment(): void {
  setActiveExperiment(EMPTY);
}

function subscribe(cb: () => void) {
  subs.add(cb);
  return () => void subs.delete(cb);
}

/** The active experiment's state; on the server always empty (slots render in the browser only). */
export function useActiveExperiment(): ActiveExperimentState {
  return useSyncExternalStore(subscribe, getActiveExperiment, () => EMPTY);
}
