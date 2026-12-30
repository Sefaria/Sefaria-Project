/**
 * An asset's own state, shared in a room (docs/ASSET_STATE_SYNC.md). An asset that opts in (the shim's SefariaLink.shareState /
 * onState / syncMedia) hands the reader a small JSON value: its step or slide, its scroll, its media's play state, anything it declares.
 * The reader keeps one value per asset in the `sefaria.assets` slice, so the value travels exactly as the reader's own place does: in
 * every participant's stream, the room's latest keyframe for a late joiner, a recording, and applied only from the stream being
 * followed (the spotlight's), so the rule for who wins is the rule segment following already has.
 *
 * Everything here is pure: the limits, the checks applied to what an asset (or a peer) sends, and the slice's value.
 *
 * @feature SHL-109 Asset state in a room
 */
import { isForbiddenKey, isJsonSafe } from "~/lib/reader-state/core/json";

/** The version of the state messages between an asset and the reader ({type: "state", v}). */
export const STATE_PROTOCOL_VERSION = 1;
export const ASSETS_SLICE_ID = "sefaria.assets";
export const ASSETS_SLICE_VERSION = 1;

/** One asset's state, as JSON text, at most this long. */
export const MAX_STATE_BYTES = 4096;
/** The whole slice at most this long, so a keyframe stays well under the room's 16 KB message limit with the reader's own slices. */
export const MAX_SLICE_BYTES = 6144;
/** Nested at most this deep. */
export const MAX_STATE_DEPTH = 8;
/** At most this many assets in the slice. */
export const MAX_ASSETS = 8;
/**
 * After the reader sends the asset a place or a state, the asset's own reports of it are ignored this long (its echo). Here and not in
 * protocol.ts, so the page's root (features/assets/asset-state.tsx) does not load zod on every page.
 */
export const ECHO_WINDOW_MS = 400;
/** An asset key (the panel's `a<n>` value) at most this long. */
const MAX_KEY_LENGTH = 300;

export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

/**
 * Does `x`, written out in full, stay within the size and depth limits? Runs before any other check, because a message from an asset is a
 * structured clone, which keeps shared references: a few arrays that hold each other twice stand for millions of values, and walking
 * them all would freeze the reader. The walk stops as soon as the budget is spent (every value takes at least one character of JSON).
 */
function withinBudget(x: unknown): boolean {
  let budget = MAX_STATE_BYTES;
  const spend = (v: unknown, depth: number): boolean => {
    budget -= typeof v === "string" ? v.length + 2 : 1;
    if (budget < 0) return false;
    if (!v || typeof v !== "object") return true;
    if (depth >= MAX_STATE_DEPTH) return false;
    if (Array.isArray(v)) return v.length <= budget && v.every((item) => spend(item, depth + 1));
    for (const key in v) {
      budget -= key.length + 3;
      if (budget < 0 || !spend((v as Record<string, unknown>)[key], depth + 1)) return false;
    }
    return true;
  };
  return spend(x, 0);
}

/**
 * The state an asset (or a peer) sent, as a fresh plain-JSON copy, or null when it is not one: not plain JSON, a forbidden key
 * (`__proto__`, `constructor`, `prototype`), deeper than MAX_STATE_DEPTH, or longer than MAX_STATE_BYTES as JSON text.
 */
export function cleanState(x: unknown): JsonValue | null {
  if (x === undefined || !withinBudget(x) || !isJsonSafe(x)) return null;
  let text: string;
  try {
    text = JSON.stringify(x);
  } catch {
    return null;
  }
  if (text === undefined || text.length > MAX_STATE_BYTES) return null;
  return JSON.parse(text) as JsonValue;
}

/** Which assets can be shared: those every participant can load (a sample, a stored asset), not a file opened in one tab (`local:`). */
export const shareableAsset = (asset: string): boolean => asset.length > 0 && asset.length <= MAX_KEY_LENGTH && !asset.startsWith("local:") && !isForbiddenKey(asset);

/** The slice's value: each shared asset's latest state, by its panel value (`sample:seven-days`, a stored asset's id). */
export type AssetsValue = Record<string, { state: JsonValue }>;

export function isAssetsValue(x: unknown): x is AssetsValue {
  if (!x || typeof x !== "object" || Array.isArray(x)) return false;
  const entries = Object.entries(x as Record<string, unknown>);
  if (entries.length > MAX_ASSETS) return false;
  for (const [key, entry] of entries) {
    if (!shareableAsset(key) || !entry || typeof entry !== "object" || Array.isArray(entry)) return false;
    if (cleanState((entry as { state?: unknown }).state) === null) return false;
  }
  return JSON.stringify(x).length <= MAX_SLICE_BYTES;
}

/**
 * The slice's value from the assets' states, the most recently changed first: the oldest are left out until it fits MAX_ASSETS and
 * MAX_SLICE_BYTES (an asset left out is simply not shared until it changes again).
 */
export function fitSlice(states: ReadonlyArray<{ asset: string; state: JsonValue; changedAt: number }>): AssetsValue {
  const out: AssetsValue = {};
  let bytes = 2;
  let count = 0;
  for (const s of [...states].sort((a, b) => b.changedAt - a.changedAt)) {
    if (count >= MAX_ASSETS) break;
    const size = JSON.stringify(s.asset).length + JSON.stringify({ state: s.state }).length + 2;
    if (bytes + size > MAX_SLICE_BYTES) continue;
    out[s.asset] = { state: s.state };
    bytes += size;
    count++;
  }
  return out;
}
