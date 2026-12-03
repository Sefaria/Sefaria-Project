/**
 * Where the experiments shell sits in the page (src/routes/__root.tsx), outside its chunk: nothing at all while no experiment is
 * active and the address has no `exp`. While one is active, the server render and the first paint already hold the bar (its title
 * fills in once the catalogue answers), so nothing shifts when the shell (./ExperimentShell.tsx) arrives after hydration.
 *
 * @feature SHL-097 Reader experiments: the experiment bar
 */
import { lazy, Suspense, useEffect, useState } from "react";
import { useLocation } from "@tanstack/react-router";
import { ExperimentBar } from "~/ui/ExperimentBar/ExperimentBar";
import { tryLinkOf } from "~/lib/experiments/param";
import { useActiveSlug } from "./active-slug";

const ExperimentShell = lazy(() => import("./ExperimentShell"));

/**
 * The address the browser loaded, read before the router starts: the reader's search validation drops a malformed `exp`
 * (lib/reader/url-state.ts), and the reader must still be told the link was not valid.
 */
const LOADED_SEARCH = typeof window === "undefined" ? "" : window.location.search;
let loadedMalformed = tryLinkOf(LOADED_SEARCH).kind === "malformed";

export function ExperimentArea({ reading }: { reading: boolean }) {
  const active = useActiveSlug();
  const loc = useLocation();
  const [malformed, setMalformed] = useState(false);
  const link = tryLinkOf(loc.searchStr ?? "").kind !== "none" || malformed;
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
    if (loadedMalformed) {
      loadedMalformed = false;
      setMalformed(true);
    }
  }, []);
  if (!active && !link) return null;
  const placeholder = active ? <ExperimentBar title={null} onExit={() => undefined} leaving /> : null;
  if (!hydrated) return placeholder;
  return (
    <Suspense fallback={placeholder}>
      <ExperimentShell reading={reading} malformedLink={malformed} onMalformedShown={() => setMalformed(false)} />
    </Suspense>
  );
}
