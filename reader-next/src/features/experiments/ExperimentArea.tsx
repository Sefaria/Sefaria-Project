/**
 * Where the experiments shell sits in the page (src/routes/__root.tsx), outside its chunk, and all a page with no experiment loads of
 * reader experiments besides the cookie and slug checks (src/lib/experiments/cookie.ts, slug.ts, param.ts): nothing at all while no
 * experiment is active and the address has no `exp`. While one is active, the server render and the first paint reserve the bar's
 * place with a plain box in its colours (tokens only, no stylesheet of its own), so nothing shifts when the shell (./ExperimentShell.tsx)
 * and the bar arrive after hydration. Once the shell has loaded it stays mounted, so a notice it shows outlives the experiment it
 * ejected. A malformed `reader_exp` is cleared here, with one guarded reload (lib/experiments/eject.ts).
 *
 * @feature SHL-097 Reader experiments: the experiment bar
 */
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useLocation } from "@tanstack/react-router";
import { tryLinkOf } from "~/lib/experiments/param";
import { useActiveSlug } from "./active-slug";

const ExperimentShell = lazy(() => import("./ExperimentShell"));
const clearInvalidCookie = (serverSaw: boolean) => import("~/lib/experiments/eject").then((m) => m.clearInvalidExperimentCookie(serverSaw));

/**
 * The address the browser loaded, read before the router starts: the reader's search validation drops a malformed `exp`
 * (lib/reader/url-state.ts), and the reader must still be told the link was not valid.
 */
const LOADED_SEARCH = typeof window === "undefined" ? "" : window.location.search;
let loadedMalformed = tryLinkOf(LOADED_SEARCH).kind === "malformed";

/** The bar's place before the shell arrives: its height and night colour, from tokens (src/ui/tokens/tokens.css). */
const PLACEHOLDER = (
  <div
    aria-hidden="true"
    data-testid="experiment-bar-placeholder"
    style={{ flex: "none", blockSize: "var(--sefaria-experiment-bar-height)", background: "var(--sefaria-labs-night)", borderBlockEnd: "2px solid var(--sefaria-labs-live-bright)", boxSizing: "border-box" }}
  />
);

export function ExperimentArea({ reading }: { reading: boolean }) {
  const active = useActiveSlug();
  const loc = useLocation();
  const [malformed, setMalformed] = useState(false);
  const link = tryLinkOf(loc.searchStr ?? "").kind !== "none" || malformed;
  const [hydrated, setHydrated] = useState(false);
  const loaded = useRef(false);
  useEffect(() => {
    setHydrated(true);
    if (loadedMalformed) {
      loadedMalformed = false;
      setMalformed(true);
    }
    // a malformed reader_exp: the server saw it (and expired it: src/start.ts) or it is still here; the chunk loads only then
    const serverSaw = !!(window as unknown as { __SEFARIA_REQUEST__?: { expInvalid?: boolean } }).__SEFARIA_REQUEST__?.expInvalid;
    if (serverSaw || (!active && /(?:^|;\s*)reader_exp=/.test(document.cookie))) void clearInvalidCookie(serverSaw);
    // once, for the page the browser loaded
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (active || link) loaded.current = true;
  if (!loaded.current) return null;
  const placeholder = active ? PLACEHOLDER : null;
  if (!hydrated) return placeholder;
  return (
    <Suspense fallback={placeholder}>
      <ExperimentShell reading={reading} malformedLink={malformed} onMalformedShown={() => setMalformed(false)} />
    </Suspense>
  );
}
