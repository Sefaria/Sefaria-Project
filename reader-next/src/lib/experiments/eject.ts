/**
 * Leaving an experiment without being asked: it was paused, retired or switched off (the catalogue no longer lists it as enterable).
 * The cookie is cleared and the page reloads without `exp`, so nginx sends the next request to whichever reader the browser normally
 * has. The reload is guarded like the reader kill switch's (src/features/shell/reader-choice.ts applyKillSwitch): at most once per
 * EJECT_INTERVAL_MS per browser session, so a misconfiguration cannot reload forever.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { clearExperimentCookie, experimentCookieInvalid } from "./cookie";
import { withoutTryLink } from "./param";

const EJECTED_KEY = "reader_exp_ejected";
export const EJECT_INTERVAL_MS = 10 * 60_000;

export interface EjectDeps {
  doc?: Document;
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
  now?: () => number;
  /** Reloads `href` (location.replace). */
  reload?: (href: string) => void;
  location?: Pick<Location, "pathname" | "search" | "hash">;
}

function safeSession(): Storage | null {
  try {
    return sessionStorage;
  } catch {
    return null;
  }
}

/** Clears the cookie, then reloads the same address without `exp` unless a reload happened within EJECT_INTERVAL_MS. Returns whether it reloaded. */
export function ejectExperiment(deps: EjectDeps = {}): boolean {
  clearExperimentCookie(deps.doc ?? (typeof document === "undefined" ? null : document));
  const storage = deps.storage === undefined ? safeSession() : deps.storage;
  const now = (deps.now ?? Date.now)();
  try {
    const last = Number(storage?.getItem(EJECTED_KEY));
    if (last && now - last < EJECT_INTERVAL_MS) return false;
    storage?.setItem(EJECTED_KEY, String(now));
  } catch {
    /* storage blocked: still leave once */
  }
  const loc = deps.location ?? location;
  (deps.reload ?? ((href) => location.replace(href)))(withoutTryLink(`${loc.pathname}${loc.search}${loc.hash}`));
  return true;
}

/**
 * A malformed `reader_exp` (cookie.ts experimentCookieInvalid), seen by the server (`serverSaw`, it already expired it) or still in
 * document.cookie: cleared, and the page reloaded once under the same guard as an ejection. Returns whether it reloaded.
 */
export function clearInvalidExperimentCookie(serverSaw: boolean, deps: EjectDeps = {}): boolean {
  const doc = deps.doc ?? (typeof document === "undefined" ? null : document);
  if (!serverSaw && !(doc && experimentCookieInvalid(doc.cookie))) return false;
  return ejectExperiment(deps);
}
