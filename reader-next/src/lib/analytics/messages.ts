/**
 * GA4 events for what appears over a page and what people click there, as sefaria.org's uiAnalytics.js sends them:
 *
 *   message_presented / message_clicked / message_dismissed — something that appears over the page (a modal, a toast)
 *   nav_clicked                                             — the header and the menus that open from it
 *
 * `message_view_id` is new every time a message is shown, and pairs its clicks and its dismissal with that showing. Clicks in a
 * message: put `elementProps()` (src/lib/ui/element-props.ts) on the control, and `useMessageTracking` reports them. Every event
 * goes by beacon: some fire right before the page changes.
 *
 * @feature ANL-018 My Siddur analytics
 */
import { useEffect, useState, type RefObject } from "react";
import { makeUuid } from "~/lib/auth/utils";
import { gtagEvent, type AnalyticsParams } from "./core";

export const sendBeaconEvent = (name: string, fields: AnalyticsParams): void => {
  const params: AnalyticsParams = { transport_type: "beacon" };
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== null) params[k] = v;
  gtagEvent(name, params);
};

interface Clicked {
  element_type: string | undefined;
  element_value: string | undefined;
}
function readElement(target: EventTarget | null): { element: Element; clicked: Clicked; keepsOpen: boolean } | null {
  const element = target instanceof Element ? target.closest<HTMLElement>("[data-element-type]") : null;
  if (!element || element.closest(':disabled, [aria-disabled="true"]')) return null;
  const { elementType, elementValue, elementKeepsOpen } = element.dataset;
  return { element, clicked: { element_type: elementType, element_value: elementValue }, keepsOpen: elementKeepsOpen === "true" };
}

/** Clicks on declared controls inside `container`. On `window`, capturing: a click is reported before whatever it does to the page. */
function onElementClick(container: Element, handler: (clicked: Clicked, keepsOpen: boolean) => void): () => void {
  const onClick = (event: MouseEvent) => {
    if (event.type === "auxclick" && event.button !== 1) return; // the middle button opens a new tab; the right does not
    const read = readElement(event.target);
    if (read && container.contains(read.element)) handler(read.clicked, read.keepsOpen);
  };
  window.addEventListener("click", onClick, true);
  window.addEventListener("auxclick", onClick, true);
  return () => {
    window.removeEventListener("click", onClick, true);
    window.removeEventListener("auxclick", onClick, true);
  };
}

export interface MessageTracking {
  project: string;
  messageName: string;
  messageType: "modal" | "toast";
  /**
   * Set its `current` to how the message is about to end ("close_button", "timed_out"…). A click that ends it sets the value of what
   * was clicked; with nothing set, an element that goes away means the reader "navigated".
   */
  exitRef: RefObject<string | null>;
}

/** A message, from when its element is on the page until it is gone. Returns the ref callback for that element. */
export function useMessageTracking({ project, messageName, messageType, exitRef }: MessageTracking): (el: HTMLElement | null) => void {
  const [element, setElement] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (!element) return undefined;
    let fields: { project: string; message_name: string; message_view_id: string } | null = null; // set while the message is presented
    const present = () => {
      if (fields || document.visibilityState === "hidden") return; // a background tab: wait until it is looked at
      fields = { project, message_name: messageName, message_view_id: makeUuid() };
      sendBeaconEvent("message_presented", { ...fields, message_type: messageType });
    };
    const dismiss = (fallbackExit: string) => {
      if (fields) sendBeaconEvent("message_dismissed", { ...fields, exit: exitRef.current || fallbackExit });
      fields = null;
    };
    const onPageHide = () => dismiss("page_closed");
    const onPageShow = (e: PageTransitionEvent) => {
      if (e.persisted) present(); // back to this page, with the message still up
    };
    exitRef.current = null;
    present();
    const stopClicks = onElementClick(element, (clicked, keepsOpen) => {
      present();
      sendBeaconEvent("message_clicked", { ...fields, ...clicked });
      if (!keepsOpen) exitRef.current = clicked.element_value ?? null;
    });
    document.addEventListener("visibilitychange", present);
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      stopClicks();
      document.removeEventListener("visibilitychange", present);
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
      dismiss("navigated");
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one showing per element: the names are fixed for a message
  }, [element]);
  return setElement;
}

/**
 * A click in the site's navigation. `navLocation`: "header", or the menu the click is in. The item is what the click goes to, opens
 * or changes. Opening a menu is a click too (itemType "menu"); closing one is not.
 */
export const trackNavClick = (navLocation: string, itemType: string, itemId: string): void =>
  sendBeaconEvent("nav_clicked", { nav_location: navLocation, item_type: itemType, item_id: itemId });
