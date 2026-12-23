/**
 * Shared GA4 events for what appears on a page and what people click there. Any feature can use them; Currently
 * Learning is the first.
 *
 *   message_presented / message_clicked / message_dismissed -- something that appears on its own (popup, toast...)
 *   section_viewed / section_clicked                        -- a block of a page
 *   nav_clicked                                             -- the header and the menus that open from it
 *
 * Each *_view_id is new every time the thing is shown, and pairs the clicks (and the dismissal) with that showing.
 *
 * Clicks: put itemProps() on the link or button. `item_type` + `item_id` say what the click goes to, opens or changes,
 * and which one. `element_type` + `element_value` say what was clicked: what a person would call it (card, button, link,
 * tab, icon), not how it's built, and which one: a fixed value, its English label in snake_case, never the text on
 * screen (Hebrew has to send the same). Leave elementValue out when it would only repeat `item_id` (a book, Show more).
 * Sign-in buttons (data-provider) need nothing. The hooks report clicks on those inside their element.
 *
 * `attributes` is a small JSON object. GA4 cuts text at 100 characters, so a longer one is dropped whole, not sent
 * broken: never put titles in it.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { makeUuid } from './auth/utils';

const MAX_ATTRIBUTES_LENGTH = 100;
const VIEWED_AFTER_MS = 1000;

/* Never throws: analytics failing must only lose the event. */
const send = (name, { attributes, ...fields }) => {
  try {
    if (typeof gtag !== 'function') return;
    const params = { transport_type: 'beacon' }; // some fire right before the page changes
    Object.entries(fields).forEach(([key, value]) => {
      if (value !== undefined && value !== null) params[key] = value;
    });
    const text = attributes && JSON.stringify(attributes);
    if (text && text.length <= MAX_ATTRIBUTES_LENGTH) params.attributes = text;
    gtag('event', name, params);
  } catch (e) {
    /* dropped */
  }
};

/* What a link or button is, for the click events. `position`: its place in its list, from 1. */
const itemProps = (itemType, itemId, { elementType, elementValue, contentType, position } = {}) => ({
  'data-element-type': elementType,
  'data-element-value': elementValue,
  'data-item-type': itemType,
  'data-item-id': itemId,
  'data-item-content-type': contentType || undefined,
  'data-item-position': position,
});

const readItem = (target) => {
  const element = target.closest?.('[data-item-type], [data-provider]');
  if (!element || element.closest(':disabled, .is-disabled')) return null;
  const { elementType, elementValue, itemType, itemId, itemContentType, itemPosition, provider } = element.dataset;
  const clicked = itemType
    ? { element_type: elementType, element_value: elementValue }
    : { element_type: 'button', element_value: `continue_with_${provider}` }; // its label, which only "standard" ones show
  const item = itemType
    ? {
        item_type: itemType,
        item_id: itemId,
        content_type: itemContentType,
        attributes: itemPosition ? { position: Number(itemPosition) } : undefined,
      }
    : { item_type: 'sign_in_method', item_id: provider };
  return { element, clicked, item };
};

// Element -> what to do with a click on an item in it.
const clickHandlers = new Map();
const onWindowClick = (event) => {
  if (event.type === 'auxclick' && event.button !== 1) return; // the middle button opens a new tab; the right doesn't
  const read = event.target && readItem(event.target);
  if (!read) return;
  clickHandlers.forEach((handler, container) => {
    if (container.contains(read.element)) handler(read.item, read.clicked);
  });
};
const onItemClick = (container, handler) => {
  // On `window`, capturing: ReaderApp stops cmd/ctrl-clicks at `document`, before React's handlers. This also reports
  // a click before whatever it does to the page.
  if (!clickHandlers.size) {
    window.addEventListener('click', onWindowClick, true);
    window.addEventListener('auxclick', onWindowClick, true);
  }
  clickHandlers.set(container, handler);
  return () => {
    clickHandlers.delete(container);
    if (!clickHandlers.size) {
      window.removeEventListener('click', onWindowClick, true);
      window.removeEventListener('auxclick', onWindowClick, true);
    }
  };
};

/* A message, from when its element is on the page until it's gone. Returns a ref for the element.
   `exitRef`: set its `current` to how the message is about to end ('close_button', 'timed_out'...). A click on an item
   sets the element_value of what was clicked; with nothing set, an element that goes away means the reader 'navigated'. */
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
    const stopClicks = onItemClick(element, (item, clicked) => {
      present();
      send('message_clicked', { ...fields, ...clicked, ...item });
      exitRef.current = clicked.element_value;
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

// "page type/section name" -> reports a click for the section now on that page
const shownSections = new Map();

/* A click that belongs to a section but isn't inside its element, e.g. the tabs above a list. */
const trackSectionClick = (pageType, sectionName, { elementType, elementValue, itemType, itemId }) =>
  shownSections.get(`${pageType}/${sectionName}`)?.(
    { item_type: itemType, item_id: itemId },
    { element_type: elementType, element_value: elementValue }
  );

/* A section of a page. Returns a ref for its element. section_viewed is sent once at least half of the section (or of
   the screen, for a tall one) has been visible for a second; a click sooner than that counts as seeing it.
   `attributes`: an object, or a function that returns it, called when section_viewed is sent.
   `ready`: false until the section shows its real content. */
const useSectionTracking = ({ pageType, sectionName, sectionPosition, attributes, ready = true }) => {
  const [element, setElement] = useState(null);
  const latestAttributes = useRef(attributes);
  latestAttributes.current = attributes;
  useEffect(() => {
    if (!element || !ready) return undefined;
    const fields = {
      page_type: pageType,
      section_name: sectionName,
      section_view_id: makeUuid(),
    };
    let viewed = false;
    let onScreen = false;
    let timer = null;
    let observer = null;
    const markViewed = () => {
      if (viewed) return;
      viewed = true;
      observer?.disconnect();
      clearTimeout(timer);
      const latest = latestAttributes.current;
      send('section_viewed', {
        ...fields,
        section_position: sectionPosition,
        attributes: typeof latest === 'function' ? latest() : latest,
      });
    };
    const update = () => {
      const visible = onScreen && document.visibilityState !== 'hidden';
      if (!visible) {
        clearTimeout(timer);
        timer = null;
      } else if (!timer && !viewed) {
        timer = setTimeout(markViewed, VIEWED_AFTER_MS);
      }
    };
    if (typeof IntersectionObserver === 'function') {
      observer = new IntersectionObserver(
        (entries) => {
          const { boundingClientRect, intersectionRect } = entries[entries.length - 1];
          const needed = Math.min(boundingClientRect.height, window.innerHeight) / 2;
          onScreen = intersectionRect.height > 0 && intersectionRect.height >= needed;
          update();
        },
        { threshold: Array.from({ length: 101 }, (_, i) => i / 100) }
      );
      observer.observe(element);
    }
    const click = (item, clicked) => {
      markViewed();
      send('section_clicked', { ...fields, ...clicked, ...item });
    };
    const key = `${pageType}/${sectionName}`;
    shownSections.set(key, click);
    const stopClicks = onItemClick(element, click);
    document.addEventListener('visibilitychange', update);
    return () => {
      observer?.disconnect();
      clearTimeout(timer);
      stopClicks();
      document.removeEventListener('visibilitychange', update);
      if (shownSections.get(key) === click) shownSections.delete(key);
    };
  }, [element, ready, sectionName]);
  return setElement;
};

/* A menu that opens from the header. Returns [ref for the menu's element, reportContents].
   Opening it is a nav_clicked in the header, on the icon `iconValue`, sent once the menu says what it shows:
   reportContents(attributes).
   A click in it, or its closing, sends the opening first if it's still waiting. */
const useMenuTracking = ({ menuName, iconValue, open }) => {
  const [element, setElement] = useState(null);
  const opening = useRef({ waiting: false, contents: undefined }).current;
  const sendOpening = useCallback(() => {
    if (!opening.waiting) return;
    opening.waiting = false;
    send('nav_clicked', {
      nav_location: 'header',
      element_type: 'icon',
      element_value: iconValue,
      item_type: 'menu',
      item_id: menuName,
      attributes: opening.contents,
    });
  }, []);
  const reportContents = useCallback((attributes) => {
    opening.contents = attributes;
    sendOpening();
  }, []);
  useEffect(() => {
    if (!open) return undefined;
    opening.waiting = true;
    if (opening.contents !== undefined) sendOpening(); // the menu's own effects run before this one
    return () => {
      sendOpening();
      opening.contents = undefined;
    };
  }, [open]);
  useEffect(() => {
    if (!element) return undefined;
    return onItemClick(element, (item, clicked) => {
      sendOpening();
      send('nav_clicked', { nav_location: menuName, ...clicked, ...item });
    });
  }, [element]);
  return [setElement, reportContents];
};

export { itemProps, trackSectionClick, useMenuTracking, useMessageTracking, useSectionTracking };
