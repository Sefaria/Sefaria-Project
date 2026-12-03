/**
 * `reactSlot(Component)`: a React component as a slot's mount function (./types.ts). The component gets its own React root inside the
 * slot's element, with the host and (for a side panel) the panel's id as props, and the reader's interface language for
 * src/ui components (kept current through host.ui.subscribe). A render error inside it is caught there, reported through the host
 * as `slot-crashed` (the reader then unmounts the slot and the bar says something went wrong), and leaves the element empty.
 * Unmounting removes the root.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { Component as ReactComponent, createElement, type ComponentType, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import type { ExperimentHost, Unmount } from "./types";

export interface SlotProps {
  host: ExperimentHost;
  /** The text panel a side panel belongs to; undefined for other slots. */
  panelId?: string;
}

/** The name a slot's own crash is reported under (src/features/experiments/ExperimentSlot.tsx listens for it). */
export const SLOT_CRASHED = "slot-crashed";

class SlotBoundary extends ReactComponent<{ host: ExperimentHost; children: ReactNode }, { crashed: boolean }> {
  override state = { crashed: false };
  static getDerivedStateFromError() {
    return { crashed: true };
  }
  override componentDidCatch(error: unknown) {
    this.props.host.report({ kind: "error", name: SLOT_CRASHED, data: { message: error instanceof Error ? error.message : String(error) } });
  }
  override render() {
    return this.state.crashed ? null : this.props.children;
  }
}

export function reactSlot(Component: ComponentType<SlotProps>): (el: HTMLElement, host: ExperimentHost, panelId?: string) => Unmount {
  return (el, host, panelId) => {
    // a box of its own per mount: the old root's unmount waits a microtask, and a quick remount (React's strict mode, a slot moved)
    // must not hand the same element to a second root meanwhile
    const box = el.ownerDocument.createElement("div");
    el.appendChild(box);
    const root = createRoot(box);
    const render = () =>
      root.render(createElement(InterfaceLangProvider, { lang: host.ui.interfaceLang, children: createElement(SlotBoundary, { host, children: createElement(Component, { host, panelId }) }) }));
    render();
    const off = host.ui.subscribe(render);
    return () => {
      off();
      // unmounting synchronously inside another root's commit warns; the next microtask is soon enough
      queueMicrotask(() => {
        root.unmount();
        box.remove();
      });
    };
  };
}
