// Concept a2 client state shared between slots (no window/document here: the server bundle imports it).
// readingLang: what the reader last showed ('hebrew' | 'english' | 'bilingual'), so the book page's
//   reading chips start from it even when "Book info" shows Hebrew.
// translationsOpen: how many Translations sidebars are mounted, so the bar's translation chip shows "open".
import { useEffect, useState } from 'react';

export const a2 = { readingLang: null, translationsOpen: 0 };
const listeners = new Set();

export function setA2(patch) {
  Object.assign(a2, patch);
  listeners.forEach((fn) => fn({ ...a2 }));
}

export function useA2() {
  const [state, setState] = useState(() => ({ ...a2 }));
  useEffect(() => {
    listeners.add(setState);
    setState({ ...a2 });
    return () => {
      listeners.delete(setState);
    };
  }, []);
  return state;
}
