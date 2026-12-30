/**
 * The account's developer state as the Developer tab holds it: every API answer replaces it, a lost session clears it, a restored page
 * checks with the server before showing anything, and while a confirmation email is out the page looks for the click.
 *
 * It lives in this component's memory only — never in TanStack Query, whose cache this app keeps on disk.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { accountVerified, CONFIRMATION_LINK_MS, CONFIRMATION_SIGNAL_KEY, DeveloperApiError, emptyState, readState, sessionGone, type DeveloperState } from "~/lib/settings/developer/api";
import { useErrorMessage } from "./text";

const CONNECTED_MS = 8000;
const POLL_MS = 3000;
const FAST_POLL_MS = 60_000;
const MAX_POLL_MS = 60_000;
/** A short pause before developer settings appear, so the change doesn't read as a reload. */
const SETUP_MS = 1200;

/**
 * Sends a request whose answer is the developer state (or, for a key's value, a string, which is passed through and kept nowhere).
 * A failure shows as the page's notice unless `quiet`, and rejects either way.
 */
export type Run = <T extends DeveloperState | string>(request: Promise<T>, options?: { quiet?: boolean }) => Promise<T>;

/** loading: nothing may show yet. failed: the check itself failed. ended: the reader is no longer logged in. */
export type Status = "loading" | "ready" | "failed" | "ended";

/** Has this page shown the tab before? Then the shell's `initial` may be older than what was done here. */
let shownBefore = false;
/** Tests only: the next mount is a page's first again. */
export const resetShownForTests = () => void (shownBefore = false);

/** A new key's value belongs to the one screen that shows it, so it isn't kept with the state. */
function withoutKeyValue(data: DeveloperState & { keyValue?: string }): DeveloperState {
  const state = { ...data };
  delete state.keyValue;
  return state;
}

export interface DeveloperStore {
  state: DeveloperState;
  status: Status;
  run: Run;
  notice: string;
  dismissNotice: () => void;
  /** The email was just confirmed: a message for a few seconds. */
  justConfirmed: boolean;
}

export function useDeveloperState(initial: DeveloperState | null, onSessionEnded: () => void): DeveloperStore {
  const errorMessage = useErrorMessage();
  const [state, setState] = useState<DeveloperState>(() => ({ ...emptyState(), ...initial }));
  const [status, setStatus] = useState<Status>(() => (initial && !shownBefore ? "ready" : "loading"));
  const [notice, setNotice] = useState("");
  const [justConfirmed, setJustConfirmed] = useState(false);
  const live = useRef({ onSessionEnded, errorMessage });
  useEffect(() => void (live.current = { onSessionEnded, errorMessage }));

  const endSession = useCallback(() => {
    setState(emptyState());
    setStatus("ended");
    live.current.onSessionEnded();
  }, []);

  /** Asks the server whether the session still matches; developer content appears only after an answer. */
  const revalidate = useCallback(async () => {
    setStatus("loading");
    try {
      setState(await readState());
      setStatus("ready");
    } catch (err) {
      // a 404 is the answer in staff-only mode once the visitor is no longer staff or no longer logged in
      if (err instanceof DeveloperApiError && [401, 403, 404].includes(err.status)) endSession();
      else setStatus("failed");
    }
  }, [endSession]);

  const firstStatus = useRef(status);
  useEffect(() => {
    shownBefore = true;
    if (firstStatus.current === "loading") void revalidate();
  }, [revalidate]);

  // The back/forward cache keeps a page as it was, keys and all: leaving clears the developer content, and a restored page checks with
  // the server before showing it again.
  useEffect(() => {
    const hide = () => {
      setState(emptyState());
      setStatus("loading");
    };
    const show = (e: PageTransitionEvent) => {
      if (!e.persisted) return;
      developerAnalytics.setNextSource("back_click");
      hide();
      void revalidate();
    };
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    return () => {
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
    };
  }, [revalidate]);

  const run = useCallback<Run>(
    async (request, { quiet } = {}) => {
      try {
        const data = await request;
        if (typeof data !== "string") setState(withoutKeyValue(data));
        return data;
      } catch (err) {
        if (sessionGone(err)) endSession();
        else if (!quiet) setNotice(live.current.errorMessage(err));
        throw err;
      }
    },
    [endSession],
  );

  const waitingFor = status === "ready" && !accountVerified(state) ? state.confirmationSentAt : null;
  const timers = useRef<{ setup?: ReturnType<typeof setTimeout>; connected?: ReturnType<typeof setTimeout> }>({});
  useEffect(() => {
    const t = timers.current;
    return () => {
      clearTimeout(t.setup);
      clearTimeout(t.connected);
    };
  }, []);
  const confirmed = useCallback((server: DeveloperState) => {
    setNotice("");
    clearTimeout(timers.current.setup);
    timers.current.setup = setTimeout(() => {
      setState(server);
      setJustConfirmed(true);
      clearTimeout(timers.current.connected);
      timers.current.connected = setTimeout(() => setJustConfirmed(false), CONNECTED_MS);
    }, SETUP_MS);
  }, []);
  useConfirmationPoll(waitingFor, confirmed);

  return { state, status, run, notice, dismissNotice: () => setNotice(""), justConfirmed };
}

/**
 * The confirmation link may be opened anywhere, so a waiting page checks every few seconds for the first minute, less often after, and
 * at once on a signal from another tab. It pauses while hidden and stops when the session ends or the link expires.
 */
function useConfirmationPoll(sentAt: string | null, onConfirmed: (state: DeveloperState) => void) {
  useEffect(() => {
    if (!sentAt) return;
    const expiresAt = Date.parse(sentAt) + CONFIRMATION_LINK_MS;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let waitingSince = Date.now();
    let delay = POLL_MS;
    const stop = () => {
      active = false;
      clearTimeout(timer);
    };
    const schedule = () => {
      clearTimeout(timer);
      if (!active || document.hidden) return;
      if (Date.now() >= expiresAt) return stop();
      timer = setTimeout(check, delay);
      if (Date.now() - waitingSince >= FAST_POLL_MS) delay = Math.min(delay * 2, MAX_POLL_MS);
    };
    const check = async () => {
      if (!active) return;
      if (Date.now() >= expiresAt) return stop();
      try {
        const server = await readState();
        if (!active) return;
        if (!server.emailVerified) return schedule();
        stop();
        onConfirmed(server);
      } catch (err) {
        if (!active) return;
        if (err instanceof DeveloperApiError && err.status === 401) stop();
        else schedule();
      }
    };
    const onStorage = (e: StorageEvent) => {
      if (e.key === CONFIRMATION_SIGNAL_KEY) void check();
    };
    const onVisibility = () => {
      if (document.hidden) return clearTimeout(timer);
      waitingSince = Date.now();
      delay = POLL_MS;
      void check();
    };
    window.addEventListener("storage", onStorage);
    document.addEventListener("visibilitychange", onVisibility);
    schedule();
    return () => {
      stop();
      window.removeEventListener("storage", onStorage);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [sentAt, onConfirmed]);
}
