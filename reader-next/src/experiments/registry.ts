/**
 * The built-in experiments: each slug to a lazy import of its folder, so an experiment's code is its own chunk and loads only for a
 * browser that has it active. A module is selected only by lookup in this object, never by building an import path. Only the
 * experiments shell imports this file (the experiment-boundary rule). Adding an experiment: a folder `src/experiments/<slug>/` whose
 * index.ts default-exports an ExperimentModule, a line here, and a catalogue row in Django admin (experiments.Experiment).
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import type { ExperimentModule } from "~/lib/experiments/types";

export const EXPERIMENTS: Record<string, () => Promise<{ default: ExperimentModule }>> = {
  sample_reading_time: () => import("./sample_reading_time"),
  sample_saved_place: () => import("./sample_saved_place"),
};
