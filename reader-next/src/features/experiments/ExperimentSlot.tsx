/**
 * One slot of the active experiment, mounted into an element of its own (in the browser only, as a surface's mounts are). The mount
 * function gets the element and the ExperimentHost; a throw from it, or a render error the slot reports as `slot-crashed`
 * (src/lib/experiments/react-slot.ts), unmounts the slot, is reported with the slug, and makes the bar say something went wrong.
 * Nothing an experiment does here can break the reader.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { useEffect, useRef } from "react";
import { reportError } from "~/lib/monitoring/error-reporter";
import { experimentAnalytics } from "~/lib/analytics";
import { SLOT_CRASHED } from "~/lib/experiments/react-slot";
import type { ExperimentHost, SlotName, Unmount } from "~/lib/experiments/types";
import { getActiveExperiment, slotFailed, useActiveExperiment } from "./active-store";
import { useExperimentHost } from "./use-experiment-host";

export interface ExperimentSlotProps {
  slug: string;
  slot: SlotName;
  mount: (el: HTMLElement, host: ExperimentHost) => Unmount;
  className?: string;
}

export function ExperimentSlot({ slug, slot, mount, className }: ExperimentSlotProps) {
  const el = useRef<HTMLDivElement>(null);
  const { failed } = useActiveExperiment();
  const down = failed.includes(slot);
  const host = useExperimentHost(slug, {
    exit: () => getActiveExperiment().controls?.exit(),
    openFeedback: () => getActiveExperiment().controls?.openFeedback(),
  });
  useEffect(() => {
    if (!host || !el.current || down) return;
    const fail = (e: unknown) => {
      reportError("boundary", e instanceof Error ? e : new Error(String(e)), { boundary: `experiment:${slug}:${slot}` });
      experimentAnalytics.error(slug, slot);
      slotFailed(slug, slot);
    };
    // the slot's host: its own crash report also takes the slot down
    const slotHost: ExperimentHost = {
      ...host,
      report: (event) => {
        if (event?.kind === "error" && event.name === SLOT_CRASHED) {
          fail(new Error(`[experiment ${slug}] ${slot} crashed: ${String(event.data?.message ?? "")}`));
          return;
        }
        host.report(event);
      },
    };
    let unmount: Unmount | undefined;
    try {
      unmount = mount(el.current, slotHost);
    } catch (e) {
      fail(e);
    }
    return () => {
      try {
        unmount?.();
      } catch (e) {
        reportError("boundary", e instanceof Error ? e : new Error(String(e)), { boundary: `experiment:${slug}:${slot}:unmount` });
      }
    };
  }, [host, mount, slug, slot, down]);
  if (down) return null;
  return <div ref={el} className={className} data-experiment-slot={slot} />;
}
