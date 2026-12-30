/**
 * Where a visit is in Developer Settings, kept in browser history: every full-screen step adds an entry at the same address, so Back
 * steps through Developer Settings like the steps' own back links, and a reload comes back to the step. The loader, a sent form's result
 * and a failed key's retry replace their entry, and going home goes back to the home entry, so Back from home leaves the page.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useRouter } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Place, View } from "./steps";

/** What an entry carries, with the router's own state. The names are the old page's. */
interface EntryState {
  devIdx?: number;
  devView?: View | null;
  devStarted?: boolean;
  /** The entries below this one, so after a reload going home can still find the home or welcome entry. */
  devKeys?: string[];
}

const placeKey = ({ view, started }: Place) => JSON.stringify([view ? { ...view, keyFailure: undefined, keyLabel: undefined } : null, started]);
const viewOf = (key: string | undefined): View | null => (key ? (JSON.parse(key) as [View | null, boolean])[0] : null);
const HOME: Place = { view: null, started: false };

/** The step after which `next` takes over the entry instead of adding one. */
function replaces(prev: View | null, next: View): boolean {
  if (next.screen === "wait" || next.screen === "submitted" || prev?.screen === "wait") return true;
  if (prev?.screen === "share" && next.screen === "share") return true;
  // the project now exists, so Back must not reopen the empty form that created it
  return !!next.projectId && !prev?.projectId && (prev?.screen === "newproj" || prev?.screen === "firstkey");
}

export interface PlaceOptions {
  /** From the email-confirmed page: a new visit picks up at About you. */
  startAtSetup: boolean;
  /** Changes when the reader asks for the tab's home. */
  homeSignal: number;
  /** Back or Forward moved to another step. */
  onMoved: () => void;
}

export function usePlace({ startAtSetup, homeSignal, onMoved }: PlaceOptions): { place: Place; go: (next: Partial<Place>) => void } {
  const router = useRouter();
  const { history } = router;
  const [place, setPlace] = useState<Place>({ view: null, started: startAtSetup });
  const track = useRef({ idx: 0, keys: [] as string[], fromHistory: false, ready: false });
  const live = useRef({ place, onMoved });
  useEffect(() => void (live.current = { place, onMoved }));

  const write = useCallback(
    (method: "push" | "replace", idx: number, p: Place) => {
      const { href, state } = history.location;
      const entry: EntryState = { devIdx: idx, devView: p.view, devStarted: p.started, devKeys: track.current.keys.slice(0, idx) };
      // a new entry takes its own key from the router; a replaced one keeps the router's state
      history[method](href, (method === "push" ? entry : { ...state, ...entry }) as typeof state);
      history.flush(); // now, not at the end of the task: a replace and a push made together would otherwise become one push
    },
    [history],
  );

  useEffect(() => {
    const t = track.current;
    const entry = history.location.state as EntryState;
    if (!t.ready) {
      t.ready = true;
      const step: Place | null = typeof entry.devIdx === "number" && entry.devView?.screen !== "wait" ? { view: entry.devView ?? null, started: !!entry.devStarted } : null;
      if (step) {
        t.idx = entry.devIdx!;
        t.keys = (Array.isArray(entry.devKeys) ? entry.devKeys : []).slice(0, t.idx);
        t.keys[t.idx] = placeKey(step);
        if (placeKey(step) !== placeKey(live.current.place)) {
          t.fromHistory = true;
          setPlace(step);
        }
      } else {
        t.keys = [placeKey(live.current.place)];
        write("replace", 0, live.current.place);
      }
    }
    return history.subscribe(({ location, action }) => {
      if (action.type === "PUSH" || action.type === "REPLACE") return;
      const st = location.state as EntryState;
      if (typeof st.devIdx !== "number") return; // an entry from outside Developer Settings: the page is leaving
      const next: Place = { view: st.devView ?? null, started: !!st.devStarted };
      if (placeKey(next) !== placeKey(live.current.place)) t.fromHistory = true;
      t.idx = st.devIdx;
      t.keys[t.idx] = placeKey(next);
      setPlace(next);
      live.current.onMoved();
    });
  }, [history, write]);

  useEffect(() => {
    const t = track.current;
    const key = placeKey(place);
    if (t.fromHistory) {
      t.fromHistory = false;
      return;
    }
    const here = t.keys[t.idx];
    if (here === key) return;
    const add = () => {
      t.idx += 1;
      t.keys = [...t.keys.slice(0, t.idx), key];
      write("push", t.idx, place);
    };
    const replace = () => {
      t.keys[t.idx] = key;
      write("replace", t.idx, place);
    };
    const { view, started } = place;
    if (!view) {
      if (started && here === placeKey(HOME)) return add(); // Get started: Back from the first step returns to the welcome screen
      // Home: back to the first home or welcome entry below, if there is one, so Back from home then leaves
      const j = t.keys.findIndex((k, i) => i < t.idx && !!k && viewOf(k) === null);
      if (j < 0) return replace();
      const steps = j - t.idx;
      t.idx = j;
      return history.go(steps);
    }
    const prev = viewOf(here);
    if (replaces(prev, view)) return replace();
    if (prev?.screen === "setupProject" && view.projectId) {
      // in setup the form that created the project becomes the step that edits it
      const edit: Place = { view: { screen: "setupProjectEdit", projectId: view.projectId, inSetup: true, withConfirm: prev.withConfirm }, started };
      t.keys[t.idx] = placeKey(edit);
      write("replace", t.idx, edit);
    }
    add();
  }, [place, history, write]);

  const lastSignal = useRef(homeSignal);
  useEffect(() => {
    if (lastSignal.current === homeSignal) return;
    lastSignal.current = homeSignal;
    track.current = { idx: 0, keys: [placeKey(HOME)], fromHistory: false, ready: true };
    setPlace(HOME);
    write("replace", 0, HOME);
  }, [homeSignal, write]);

  const go = useCallback((next: Partial<Place>) => setPlace((p) => ({ ...p, ...next })), []);
  return { place, go };
}
