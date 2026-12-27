/**
 * What covers the page: things that appear over it by themselves (My Siddur's sheet; a promo modal, when this client has one) say
 * so here, and each is told whether another is up, so two never cover each other. sefaria.org's PageCoverProvider / usePageCover.
 *
 * `usePageCover(name, covering)` answers whether something ELSE covers the page: `null` in the server's render and in a component's
 * first render (what covers the page is not known yet, so nothing opens by itself in that render), then true or false.
 *
 * @feature SHL-098 My Siddur opens by itself, once
 */
import { useEffect, useState, useSyncExternalStore } from "react";

const covers = new Set<string>();
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());
const subscribe = (cb: () => void) => (listeners.add(cb), () => void listeners.delete(cb));

export function usePageCover(name: string, covering: boolean): boolean | null {
  // Known only once this component has mounted: by then everything that covered the page at mount has said so (effects of one
  // commit all run before the next render), so nothing opens by itself over a cover that was merely registered a moment later.
  const [known, setKnown] = useState(false);
  useEffect(() => setKnown(true), []);
  useEffect(() => {
    if (!covering) return;
    covers.add(name);
    notify();
    return () => {
      covers.delete(name);
      notify();
    };
  }, [name, covering]);
  const covered = useSyncExternalStore(
    subscribe,
    () => [...covers].some((n) => n !== name),
    () => false,
  );
  return known ? covered : null;
}

/** Tests: nothing covers the page. */
export function resetPageCovers(): void {
  covers.clear();
  notify();
}
