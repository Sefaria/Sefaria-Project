// Currently Learning's GA4 events:
//   message_presented / message_clicked / message_dismissed: the prompts
//   section_viewed / section_clicked: the homepage section and the history page's two lists
//   nav_clicked: the history icon and its menu
// A *_view_id is new every time the thing is shown, and pairs its clicks and dismissal with that showing.
//
// `data-analytics` on a link or button (or around it) names its entry in ITEMS, and the hooks below report its clicks.
// Sign-in buttons need nothing.
import { useEffect, useRef, useState } from 'react';
import Sefaria from '../sefaria/sefaria';
import FlowAnalytics, { encodeAttributes, send } from '../sefaria/flowAnalytics';
import { makeUuid } from '../auth/utils';

const PROJECT = 'currently_learning';
const VIEWED_AFTER_MS = 1000;
const VISIBILITY_STEPS = Array.from({ length: 101 }, (_, i) => i / 100);

FlowAnalytics.defineAttributes(PROJECT, {
  state: ['has_books', 'empty', 'load_failed', 'history_off'],
  books_shown: 'count',
  books_total: 'count',
  position: 'count',
});

const sendEvent = (name, { attributes, ...fields }) =>
  send(name, { ...fields, attributes: encodeAttributes(PROJECT, attributes) });

// `item_*`: what a click goes to or changes. `element_*`: what was clicked; no value when it would repeat `item_id`.
const ITEMS = {
  book: { item_type: 'book', element_type: 'card' },
  take_me_there: { item_type: 'book', element_type: 'button', element_value: 'take_me_there' },
  all_history: { item_type: 'page', item_id: 'history', element_type: 'link', element_value: 'all_history' },
  sign_up: { item_type: 'page', item_id: 'register', element_type: 'link', element_value: 'sign_up' },
  sign_up_or_log_in: {
    item_type: 'page',
    item_id: 'register',
    element_type: 'link',
    element_value: 'sign_up_or_log_in',
  },
  turn_history_on: {
    item_type: 'page',
    item_id: 'account_settings',
    element_type: 'link',
    element_value: 'turn_it_back_on',
  },
  try_again: { item_type: 'control', item_id: 'try_again', element_type: 'button' },
  show_more: { item_type: 'control', item_id: 'show_more', element_type: 'button' },
  texts_tab: { item_type: 'control', item_id: 'texts_view', element_type: 'tab', element_value: 'texts' },
  activity_tab: { item_type: 'control', item_id: 'activity_view', element_type: 'tab', element_value: 'all_activity' },
};

// `shown`: how many books are on screen. `total`: how many the reader has read, up to RECENT_BOOKS_MAX + 1; logged out,
// how many the cookie keeps.
const getListAttributes = (shown, total) =>
  total ? { state: 'has_books', books_shown: shown, books_total: total } : { state: 'empty' };

// Also the book, for one that opens a book: its position in the list, and its category as select_content sends it when
// the book opens, so the two can be joined
const describeBook = (element) => {
  const { book } = element.closest('[data-book]').dataset;
  const index = Sefaria.index(book);
  const listItem = element.closest('li');
  return {
    item_id: book,
    content_type: index?.primary_category || index?.categories?.[0],
    attributes: listItem && { position: Array.from(listItem.parentNode.children).indexOf(listItem) + 1 },
  };
};

const describeClick = (target) => {
  // What was clicked, for an event; null for anything we don't report
  const element = target.closest('a, button, [data-provider]');
  if (!element || element.closest(':disabled, .is-disabled')) return null;
  const { provider } = element.dataset;
  if (provider) {
    return {
      item_type: 'sign_in_method',
      item_id: provider,
      element_type: 'button',
      element_value: `continue_with_${provider}`,
    };
  }
  const item = ITEMS[element.closest('[data-analytics]')?.dataset.analytics];
  return item ? { ...item, ...(item.item_type === 'book' && describeBook(element)) } : null;
};

const listen = (target, types, listener) => {
  types.forEach((type) => target.addEventListener(type, listener, true));
  return () => types.forEach((type) => target.removeEventListener(type, listener, true));
};

// On `window`, capturing: ReaderApp stops cmd/ctrl-clicks at `document`, before React's handlers.
const onItemClick = (isMine, report) =>
  listen(window, ['click', 'auxclick'], (event) => {
    if (event.type === 'auxclick' && event.button !== 1) return; // only the middle button opens the link
    const { target } = event;
    const item = target instanceof Element && isMine(target) && describeClick(target);
    if (item) report(item);
  });

// How the prompt on screen is about to end. Unless set, one that goes away means the reader navigated.
let promptExit = null;
const setPromptExit = (exit) => {
  promptExit = exit;
};

const usePromptTracking = (name, onScreen) => {
  useEffect(() => {
    if (!onScreen) return undefined;
    let fields = null; // set while the prompt is presented
    const present = () => {
      if (fields || document.visibilityState === 'hidden') return; // a background tab: wait until it's looked at
      promptExit = null;
      fields = { project: PROJECT, message_name: name, message_view_id: makeUuid() };
      sendEvent('message_presented', { ...fields, message_type: name === 'first_read' ? 'toast' : 'popup' });
    };
    const dismiss = (defaultExit) => {
      if (fields) sendEvent('message_dismissed', { ...fields, exit: promptExit || defaultExit });
      fields = null;
    };
    present();
    const stopListening = [
      onItemClick(
        (target) => target.closest('.clInterceptor'),
        (item) => {
          present();
          sendEvent('message_clicked', { ...fields, ...item });
          setPromptExit(item.element_value);
        }
      ),
      listen(document, ['visibilitychange'], present),
      listen(window, ['pagehide'], () => dismiss('page_closed')),
      listen(window, ['pageshow'], (e) => e.persisted && present()), // back to this page, with the prompt still up
    ];
    return () => {
      stopListening.forEach((stop) => stop());
      dismiss('navigated');
    };
  }, [onScreen]);
};

// Returns a ref for the section's element. It's viewed once half of it (or of the screen, for a tall one) has been
// visible for a second, or on a click before that.
// `getAttributes(element)`: called when it's viewed. `ready`: false until the section first has something to show.
// `controls`: a selector for controls outside the element whose clicks are the section's.
const useSectionTracking = ({ pageType, sectionName, getAttributes, ready = true, controls }) => {
  const [element, setElement] = useState(null);
  const wasReady = useRef(false);
  wasReady.current = wasReady.current || ready;
  const latestGetAttributes = useRef();
  latestGetAttributes.current = getAttributes;
  useEffect(() => {
    if (!element || !wasReady.current) return undefined;
    const fields = { page_type: pageType, section_name: sectionName, section_view_id: makeUuid() };
    let viewed = false;
    let onScreen = false;
    let timer = null;
    const markViewed = () => {
      if (viewed) return;
      viewed = true;
      sendEvent('section_viewed', {
        ...fields,
        section_position: 1,
        attributes: latestGetAttributes.current?.(element),
      });
    };
    const updateTimer = () => {
      if (onScreen && document.visibilityState !== 'hidden') {
        timer = timer || setTimeout(markViewed, VIEWED_AFTER_MS);
      } else {
        clearTimeout(timer);
        timer = null;
      }
    };
    const observer = new IntersectionObserver(
      (entries) => {
        const { boundingClientRect, intersectionRect } = entries[entries.length - 1];
        const needed = Math.min(boundingClientRect.height, window.innerHeight) / 2;
        onScreen = intersectionRect.height > 0 && intersectionRect.height >= needed;
        updateTimer();
      },
      { threshold: VISIBILITY_STEPS }
    );
    observer.observe(element);
    const stopListening = [
      onItemClick(
        (target) => element.contains(target) || (controls && target.closest(controls)),
        (item) => {
          markViewed();
          sendEvent('section_clicked', { ...fields, ...item });
        }
      ),
      listen(document, ['visibilitychange'], updateTimer),
    ];
    return () => {
      observer.disconnect();
      clearTimeout(timer);
      stopListening.forEach((stop) => stop());
    };
  }, [element, wasReady.current]);
  return setElement;
};

// For the menu's content, which is on the page only while the menu is open. The opening is reported once `attributes`
// say what the menu shows, or on a click or a closing before that.
const useMenuTracking = (attributes) => {
  const latestAttributes = useRef();
  latestAttributes.current = attributes;
  const reported = useRef(false);
  const reportOpening = () => {
    if (reported.current) return;
    reported.current = true;
    sendEvent('nav_clicked', {
      nav_location: 'header',
      element_type: 'icon',
      element_value: 'history',
      item_type: 'menu',
      item_id: 'history_menu',
      attributes: latestAttributes.current,
    });
  };
  useEffect(() => {
    if (attributes) reportOpening();
  });
  useEffect(() => {
    const stopClicks = onItemClick(
      (target) => target.closest('.clDropdownPanel, .clDrawer'),
      (item) => {
        reportOpening();
        sendEvent('nav_clicked', { nav_location: 'history_menu', ...item });
      }
    );
    return () => {
      stopClicks();
      reportOpening();
    };
  }, []);
};

export { getListAttributes, setPromptExit, useMenuTracking, usePromptTracking, useSectionTracking };
