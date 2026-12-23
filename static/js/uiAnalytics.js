/**
 * Shared GA4 events for what appears on a page and what people click there.
 *
 *   message_presented / message_clicked / message_dismissed -- something that appears over the page (modal, toast...)
 *   nav_clicked                                             -- the header and the menus that open from it
 *
 * message_view_id is new every time a message is shown, and pairs its clicks and its dismissal with that showing.
 *
 * Clicks in a message: put elementProps() on the link or button, and useMessageTracking reports them.
 */
import { useEffect, useState } from 'react';
import { makeUuid } from './auth/utils';

/* Never throws: analytics failing must only lose the event. */
const send = (name, fields) => {
  try {
    if (typeof gtag !== 'function') return;
    const params = { transport_type: 'beacon' }; // some fire right before the page changes
    Object.entries(fields).forEach(([key, value]) => {
      if (value !== undefined && value !== null) params[key] = value;
    });
    gtag('event', name, params);
  } catch (e) {
    /* dropped */
  }
};

/* What was clicked, for message_clicked. `elementType`: what a person would call it (button, link, radio_button).
   `elementValue`: which one, a fixed value (its English label in snake_case), never the text on screen: Hebrew has to
   send the same. `keepsOpen`: the message stays up after the click (choosing an option in a form). */
const elementProps = (elementType, elementValue, { keepsOpen = false } = {}) => ({
  'data-element-type': elementType,
  'data-element-value': elementValue,
  'data-element-keeps-open': keepsOpen || undefined,
});

const readElement = (target) => {
  const element = target.closest?.('[data-element-type]');
  if (!element || element.closest(':disabled, .is-disabled')) return null;
  const { elementType, elementValue, elementKeepsOpen } = element.dataset;
  return {
    element,
    clicked: { element_type: elementType, element_value: elementValue },
    keepsOpen: elementKeepsOpen === 'true',
  };
};

const onElementClick = (container, handler) => {
  const onClick = (event) => {
    if (event.type === 'auxclick' && event.button !== 1) return; // the middle button opens a new tab; the right doesn't
    const read = event.target && readElement(event.target);
    if (read && container.contains(read.element)) handler(read.clicked, read.keepsOpen);
  };
  // On `window`, capturing: ReaderApp stops cmd/ctrl-clicks at `document`, before React's handlers. This also reports
  // a click before whatever it does to the page.
  window.addEventListener('click', onClick, true);
  window.addEventListener('auxclick', onClick, true);
  return () => {
    window.removeEventListener('click', onClick, true);
    window.removeEventListener('auxclick', onClick, true);
  };
};

/* A message, from when its element is on the page until it's gone. Returns a ref for the element.
   `exitRef`: set its `current` to how the message is about to end ('close_button', 'timed_out'...). A click that ends
   it sets the element_value of what was clicked; with nothing set, an element that goes away means the reader 'navigated'. */
const useMessageTracking = ({ project, messageName, messageType, exitRef }) => {
  const [element, setElement] = useState(null);
  useEffect(() => {
    if (!element) return undefined;
    let fields = null; // set while the message is presented
    const present = () => {
      if (fields || document.visibilityState === 'hidden') return; // a background tab: wait until it's looked at
      fields = { project, message_name: messageName, message_view_id: makeUuid() };
      send('message_presented', { ...fields, message_type: messageType });
    };
    const dismiss = (fallbackExit) => {
      if (fields) send('message_dismissed', { ...fields, exit: exitRef.current || fallbackExit });
      fields = null;
    };
    const onPageHide = () => dismiss('page_closed');
    const onPageShow = (e) => e.persisted && present(); // back to this page, with the message still up
    exitRef.current = null;
    present();
    const stopClicks = onElementClick(element, (clicked, keepsOpen) => {
      present();
      send('message_clicked', { ...fields, ...clicked });
      if (!keepsOpen) exitRef.current = clicked.element_value;
    });
    document.addEventListener('visibilitychange', present);
    window.addEventListener('pagehide', onPageHide);
    window.addEventListener('pageshow', onPageShow);
    return () => {
      stopClicks();
      document.removeEventListener('visibilitychange', present);
      window.removeEventListener('pagehide', onPageHide);
      window.removeEventListener('pageshow', onPageShow);
      dismiss('navigated');
    };
  }, [element]);
  return setElement;
};

/* A click in the site's navigation. `navLocation`: 'header', or the menu the click is in. The item is what the click
   goes to, opens or changes. Opening a menu is a click too (itemType 'menu'); closing one isn't. */
const trackNavClick = (navLocation, itemType, itemId) =>
  send('nav_clicked', { nav_location: navLocation, item_type: itemType, item_id: itemId });

export { elementProps, trackNavClick, useMessageTracking };
