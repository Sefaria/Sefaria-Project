/**
 * `reactSlot(Component)`: a React component as a slot's mount function (./types.ts). The component gets its own React root inside the
 * slot's element, with the host and (for a side panel) the panel's id as props, and the reader's interface language for
 * src/ui components (kept current through host.ui.subscribe). Unmounting removes the root.
 *
 * @feature SHL-096 Reader experiments: modules, slots and the host
 */
import { createElement, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import type { ExperimentHost, Unmount } from "./types";

export interface SlotProps {
  host: ExperimentHost;
  /** The text panel a side panel belongs to; undefined for other slots. */
  panelId?: string;
}

export function reactSlot(Component: ComponentType<SlotProps>): (el: HTMLElement, host: ExperimentHost, panelId?: string) => Unmount {
  return (el, host, panelId) => {
    const root = createRoot(el);
    const render = () => root.render(createElement(InterfaceLangProvider, { lang: host.ui.interfaceLang, children: createElement(Component, { host, panelId }) }));
    render();
    const off = host.ui.subscribe(render);
    return () => {
      off();
      // unmounting synchronously inside another root's render warns; the next task is soon enough
      queueMicrotask(() => root.unmount());
    };
  };
}
