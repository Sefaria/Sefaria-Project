/**
 * Loading the active experiment's module from the registry (src/experiments/registry.ts): by lookup in the registry object only,
 * never an import path built from the slug. A catalogue row with no module, or a module that is not what it claims (another id, an
 * ExperimentHost major this reader does not serve), is not enterable; the mismatch is reported once per page.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { EXPERIMENTS } from "~/experiments/registry";
import { reportError } from "~/lib/monitoring/error-reporter";
import type { ExperimentModule } from "~/lib/experiments/types";

const reported = new Set<string>();
function reportOnce(slug: string, what: string) {
  if (reported.has(slug)) return;
  reported.add(slug);
  reportError("error", new Error(`[experiment ${slug}] ${what}`));
}

/** Is there a module for this slug in this build? */
export const hasModule = (slug: string): boolean => Object.prototype.hasOwnProperty.call(EXPERIMENTS, slug);

export async function loadExperimentModule(slug: string): Promise<ExperimentModule | null> {
  if (!hasModule(slug)) {
    reportOnce(slug, "the catalogue lists it but the reader has no module for it");
    return null;
  }
  try {
    const m = (await EXPERIMENTS[slug]!()).default;
    if (!m || m.id !== slug || m.contract !== 1 || typeof m.slots !== "object") {
      reportOnce(slug, "its module does not match the catalogue (id or contract)");
      return null;
    }
    return m;
  } catch (e) {
    reportOnce(slug, `its module failed to load: ${e instanceof Error ? e.message : String(e)}`);
    return null;
  }
}
