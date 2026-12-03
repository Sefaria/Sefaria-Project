/**
 * The sample experiment: a side panel with an estimated reading time for the section open in the panel. Read-only and stores nothing;
 * it exists to prove a slot, the host and the lazy chunk (Reader Experiments, phase 0). Kept in `draft` in the catalogue.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import type { ExperimentModule } from "~/lib/experiments/types";
import { reactSlot } from "~/lib/experiments/react-slot";
import { ReadingTime } from "./ReadingTime";

const experiment: ExperimentModule = {
  id: "sample_reading_time",
  contract: 1,
  slots: {
    sidePanel: { titleEn: "Reading time", titleHe: "זמן קריאה", mount: reactSlot(ReadingTime) },
  },
};
export default experiment;
