/**
 * What an experiment is to the reader: the module an experiment's folder exports (src/experiments/<slug>/index.ts) and the host object
 * its slots receive. Experiments import only this file and ./react-slot.ts from the reader's lib (the experiment-boundary rule,
 * test/architecture/rules.ts), plus src/ui and their own folder.
 *
 * The host is the SurfaceHost an experiment needs (contract/surface-host.v1.ts), its own controls, a read of library text through the
 * reader's cache, and a per-user data store; a built-in experiment gets no identity token and no route to core writes.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import type { SurfaceHost } from "../../../contract/surface-host.v1";

export type Unmount = () => void;

/**
 * The ExperimentHost contract. 1.0: the SurfaceHost pieces an experiment needs, its controls and its data store. 1.1: `library.text`,
 * a read-only read of library text through the reader's query cache (the one library method; no writes, no prefetching).
 */
export const EXPERIMENT_HOST_CONTRACT = { major: 1, minor: 1 } as const;

/** One segment of library text as an experiment reads it: plain strings of HTML, as the API gives them. */
export interface ExperimentSegment {
  ref: string;
  primary?: string;
  translation?: string;
}

export interface ExperimentHost {
  contract: { major: 1; minor: number };
  experiment: {
    id: string;
    /** Leaves the experiment (the bar's Exit). */
    exit(): void;
    /** Opens the experiment's feedback form. */
    openFeedback(): void;
  };
  location: SurfaceHost["location"];
  navigate: SurfaceHost["navigate"];
  href: SurfaceHost["href"];
  /** The reader state API, the workspace commands and the reserved ctx. */
  reader: SurfaceHost["reader"];
  viewer: Pick<SurfaceHost["viewer"], "get" | "subscribe" | "requestSignIn">;
  ui: SurfaceHost["ui"];
  /** Library text, read-only, through the reader's own cache and API layer (no extra request for a section the reader already has). Since 1.1. */
  library: {
    text(ref: string): Promise<{ ref: string; sectionRef: string; segments: ExperimentSegment[] }>;
  };
  /** Per-user store for this experiment. Rejects when signed out or when the experiment does not store data. */
  data: {
    get(key: string): Promise<unknown | undefined>;
    set(key: string, value: unknown): Promise<void>;
    delete(key: string): Promise<void>;
    list(): Promise<string[]>;
  };
  report: SurfaceHost["report"];
}

export interface ExperimentModule {
  /** Equals the catalogue slug. */
  id: string;
  /** The ExperimentHost major it was built for. */
  contract: 1;
  slots: {
    /** A full page under /experiments/<slug>/… */
    page?(el: HTMLElement, host: ExperimentHost): Unmount;
    /** A side panel of a text panel, offered in the panel's Resources list. */
    sidePanel?: { titleEn: string; titleHe: string; mount(el: HTMLElement, host: ExperimentHost, panelId: string): Unmount };
    /** Survives navigation, beside <main>, like a surface's persistent mount. */
    persistent?(el: HTMLElement, host: ExperimentHost): Unmount;
    /** One button in the reader's toolbar. */
    toolbarButton?: { labelEn: string; labelHe: string; icon: string; onPress(host: ExperimentHost): void };
  };
}

export type SlotName = "page" | "sidePanel" | "persistent" | "toolbarButton";
