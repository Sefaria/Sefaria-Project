/**
 * The sample experiment that saves: a side panel that keeps one place per reader ("Mark my place"), in the experiment's data store
 * (`host.data`). It proves the data routes, their rules and that a value survives a reload and another browser (Reader Experiments,
 * phase 2). Kept in `draft` in the catalogue; it needs an account (it stores data).
 *
 * @feature SHL-100 Reader experiments: saving (the data store)
 */
import type { ExperimentModule } from "~/lib/experiments/types";
import { reactSlot } from "~/lib/experiments/react-slot";
import { SavedPlace } from "./SavedPlace";

const experiment: ExperimentModule = {
  id: "sample_saved_place",
  contract: 1,
  slots: {
    sidePanel: { titleEn: "Mark my place", titleHe: "סימון המקום שלי", mount: reactSlot(SavedPlace) },
  },
};
export default experiment;
