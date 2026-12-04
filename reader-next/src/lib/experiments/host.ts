/**
 * The ExperimentHost (./types.ts) a slot receives, built from the same pieces as the SurfaceHost (src/lib/surfaces/host.ts: the
 * router, the reader state API, the workspace commands, the viewer, the interface language), plus the experiment's own controls, a
 * read of library text through the reader's cache, and its data store. Everything React-specific is passed in
 * (src/features/experiments/ExperimentSlot.tsx builds the dependencies), so this module is plain and testable.
 *
 * Differences from a surface: no identity token (a built-in experiment gets none), and reports are tagged with the experiment's slug
 * (errors as `[experiment <slug>]`, events as `experiment_event` with `slug` and `name`).
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { createSurfaceHost, type SurfaceHostDeps } from "~/lib/surfaces/host";
import { EXPERIMENT_HOST_CONTRACT, type ExperimentHost } from "./types";

export interface ExperimentHostDeps extends Omit<SurfaceHostDeps, "kind" | "identityToken" | "config" | "version"> {
  slug: string;
  exit: () => void;
  openFeedback: () => void;
  library: ExperimentHost["library"];
  /** The data store (src/lib/experiments/data.ts); left out, every call rejects. */
  data?: ExperimentHost["data"];
}

const NO_DATA = () => Promise.reject(new Error("experiment data store not available"));
export const NO_DATA_STORE: ExperimentHost["data"] = { get: NO_DATA, set: NO_DATA, delete: NO_DATA, list: NO_DATA };

/** Analytics parameters: primitives only (a nested value is dropped, a long string cut). */
function flat(data: Record<string, unknown> | undefined): Record<string, string | number | boolean | null> {
  const out: Record<string, string | number | boolean | null> = {};
  for (const [k, v] of Object.entries(data ?? {})) {
    if (typeof v === "string") out[k] = v.slice(0, 200);
    else if (typeof v === "number" || typeof v === "boolean" || v === null) out[k] = v;
  }
  return out;
}

export function createExperimentHost(d: ExperimentHostDeps): ExperimentHost {
  const report: ExperimentHost["report"] = (event) => {
    const name = typeof event?.name === "string" ? event.name.slice(0, 100) : "unnamed";
    if (event?.kind === "error") {
      const detail = flat(event.data);
      const msg = typeof detail.message === "string" ? `: ${detail.message}` : "";
      d.reportError(new Error(`[experiment ${d.slug}] ${name}${msg}`), `experiment:${d.slug}`);
    } else d.event("experiment_event", { ...flat(event?.data), slug: d.slug, name });
  };
  // the surface host's location, navigation, links, reader and ui: the persistent kind (its location is always the reader's)
  const base = createSurfaceHost({
    ...d,
    kind: "persistent",
    identityToken: () => Promise.reject(new Error("experiments get no identity token")),
    config: undefined,
    version: d.slug,
    reportError: (error, where) => d.reportError(new Error(error.message.replace(/^\[surface social@[^\]]*\]/, `[experiment ${d.slug}]`)), where.replace(/^surface:social@[^:]*/, `experiment:${d.slug}`)),
  });
  return {
    contract: { major: EXPERIMENT_HOST_CONTRACT.major, minor: EXPERIMENT_HOST_CONTRACT.minor },
    experiment: { id: d.slug, exit: () => d.exit(), openFeedback: () => d.openFeedback() },
    location: base.location,
    navigate: base.navigate,
    href: base.href,
    reader: base.reader,
    viewer: { get: base.viewer.get, subscribe: base.viewer.subscribe, requestSignIn: base.viewer.requestSignIn },
    ui: base.ui,
    library: d.library,
    data: d.data ?? NO_DATA_STORE,
    report,
  };
}
