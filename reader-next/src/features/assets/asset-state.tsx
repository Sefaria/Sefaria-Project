/**
 * The `sefaria.assets` slice (moment): each open asset's own shared state (lib/assets/state.ts, docs/ASSET_STATE_SYNC.md).
 *
 * Registered once for the whole page (not by the asset panels), so a snapshot that carries it — a room's keyframe for a late joiner, a
 * recording — is applied even before the asset panel has loaded its page: the value waits here and is handed to the asset when it
 * subscribes. The asset panels report their asset's own state with `local`, and `attach` to receive what is applied from outside.
 *
 * @feature SHL-097 Asset state in a room
 */
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { ApplyContext, StateSlice } from "~/lib/reader-state/core/types";
import { ASSETS_SLICE_ID, ASSETS_SLICE_VERSION, cleanState, fitSlice, isAssetsValue, shareableAsset, type AssetsValue, type JsonValue } from "~/lib/assets/state";
import { useRegisterSlice } from "~/features/reader-state/context";

export type StateCause = "follow" | "replay";
type Deliver = (state: JsonValue, cause: StateCause) => void;

/** A burst of the asset's own changes notifies the stream at most this often (the last change is never dropped). */
export const LOCAL_NOTIFY_MS = 250;

export interface AssetStateStore {
  /** The asset in a panel reported its own state. */
  local(asset: string, state: JsonValue): void;
  /** A connected, subscribed asset receives what is applied from outside; the state applied before it subscribed comes at once. */
  attach(asset: string, deliver: Deliver): () => void;
  slice: StateSlice<AssetsValue>;
}

export function createAssetStateStore(now: () => number = () => Date.now(), timers: Pick<typeof globalThis, "setTimeout" | "clearTimeout"> = globalThis): AssetStateStore {
  const states = new Map<string, { state: JsonValue; changedAt: number }>();
  /** The latest state applied from outside, per asset, for an asset that subscribes later. */
  const applied = new Map<string, { state: JsonValue; cause: StateCause }>();
  const receivers = new Map<string, Set<Deliver>>();
  const listeners = new Set<() => void>();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let notifiedAt = -Infinity;

  const notify = () => listeners.forEach((l) => l());
  const notifySoon = () => {
    if (timer !== null) return;
    const wait = Math.max(0, notifiedAt + LOCAL_NOTIFY_MS - now());
    timer = timers.setTimeout(() => {
      timer = null;
      notifiedAt = now();
      notify();
    }, wait);
  };

  const slice: StateSlice<AssetsValue> = {
    id: ASSETS_SLICE_ID,
    version: ASSETS_SLICE_VERSION,
    scope: "moment",
    get: () => fitSlice([...states].map(([asset, s]) => ({ asset, ...s }))),
    apply(value: AssetsValue, ctx: ApplyContext) {
      const cause: StateCause = ctx.origin === "playback" ? "replay" : "follow";
      for (const [asset, entry] of Object.entries(value)) {
        const state = cleanState(entry.state);
        if (state === null || !shareableAsset(asset)) continue;
        // the followed person's state becomes this reader's own too: if it is followed next, it shows what everyone sees
        states.set(asset, { state, changedAt: now() });
        applied.set(asset, { state, cause });
        receivers.get(asset)?.forEach((deliver) => deliver(state, cause));
      }
      notify();
    },
    subscribe(onChange) {
      listeners.add(onChange);
      return () => void listeners.delete(onChange);
    },
    validate: isAssetsValue,
  };

  return {
    slice,
    local(asset, raw) {
      const state = cleanState(raw);
      if (state === null || !shareableAsset(asset)) return;
      const before = states.get(asset);
      if (before && JSON.stringify(before.state) === JSON.stringify(state)) return;
      states.set(asset, { state, changedAt: now() });
      notifySoon();
    },
    attach(asset, deliver) {
      let set = receivers.get(asset);
      if (!set) receivers.set(asset, (set = new Set()));
      set.add(deliver);
      const waiting = applied.get(asset);
      if (waiting) deliver(waiting.state, waiting.cause);
      return () => {
        set!.delete(deliver);
        if (set!.size === 0) receivers.delete(asset);
      };
    },
  };
}

const AssetStateContext = createContext<AssetStateStore | null>(null);

/** Inside ReaderStateProvider: one store for the page, its slice registered for as long as the page lives. */
export function AssetStateProvider({ children }: { children: ReactNode }) {
  const store = useMemo(() => createAssetStateStore(), []);
  useRegisterSlice(store.slice);
  return <AssetStateContext.Provider value={store}>{children}</AssetStateContext.Provider>;
}

export const useAssetStateStore = (): AssetStateStore | null => useContext(AssetStateContext);
